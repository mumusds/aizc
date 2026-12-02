"""The worker loop on a real PostgreSQL 17 (T019, J08): heartbeat, step time, crash recovery, late results.

Real worker processes run tests/integration/worker_launch.py, which registers the test job types and handlers.
Their handlers wait on files in a gate directory, so each test decides when an attempt may go on.
"""

import contextlib
import random
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

import pytest
from conftest import LiveDatabase
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import OperationalError
from worker_launch import MARK, STEP

from app import jobs, worker
from app.db import create_db_engine

LAUNCH = Path(__file__).with_name("worker_launch.py")
jobs.register(STEP)
jobs.register(MARK)


@pytest.fixture(scope="module")
def engine(live_db: LiveDatabase) -> Iterator[Engine]:
    engine = create_db_engine(live_db.app_url, pool_size=4)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def leave_no_test_jobs(live_db: LiveDatabase) -> Iterator[None]:
    """No test job is left for the next test's worker to pick up."""
    yield
    with live_db.admin() as su:
        su.execute(
            "UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL"
            " WHERE type = 'test_step' AND state IN ('queued', 'retry_wait', 'running', 'blocked')"
        )


def new_workspace(live_db: LiveDatabase) -> uuid.UUID:
    with live_db.admin() as su:
        created = su.execute("INSERT INTO workspaces(name) VALUES ('worker') RETURNING id").fetchone()
    assert created
    return created[0]  # type: ignore[no-any-return]


@pytest.fixture
def workspace(live_db: LiveDatabase) -> uuid.UUID:
    return new_workspace(live_db)


def put(engine: Engine, ws: uuid.UUID, mode: str, key: str = "step") -> uuid.UUID:
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(ws)})
        return jobs.enqueue(conn, ws, "test_step", {"mode": mode}, dedupe_key=key)


def state_of(live_db: LiveDatabase, job_id: uuid.UUID) -> tuple[str, int]:
    with live_db.admin() as su:
        found = su.execute("SELECT state, attempt FROM jobs WHERE id = %s", (job_id,)).fetchone()
    assert found
    return found[0], found[1]


def marks(live_db: LiveDatabase, ws: uuid.UUID) -> list[int]:
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT (payload->>'attempt')::int FROM jobs WHERE workspace_id = %s AND type = 'test_mark' ORDER BY 1",
            (ws,),
        ).fetchall()
    return [attempt for (attempt,) in rows]


def lease_passed(live_db: LiveDatabase, job_id: uuid.UUID) -> bool:
    with live_db.admin() as su:
        passed = su.execute("SELECT lease_expires_at <= clock_timestamp() FROM jobs WHERE id = %s", (job_id,))
        return bool(passed.fetchone()[0])  # type: ignore[index]


def wait_for(condition: Callable[[], bool], what: str, timeout: float = 20) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.05)
    pytest.fail(f"timed out waiting for {what}")


class Worker:
    """A real worker process; its log goes to a file the test can read while it runs."""

    def __init__(self, live_db: LiveDatabase, gates: Path, *, lease: float, step: float) -> None:
        self.log = gates / f"worker-{uuid.uuid4().hex[:8]}.log"
        self.log_file = self.log.open("w")
        self.proc = subprocess.Popen(
            [sys.executable, str(LAUNCH), live_db.app_url, str(lease), str(step), str(gates)], stderr=self.log_file
        )

    def logged(self, text: str) -> bool:
        return text in self.log.read_text()

    def stop(self) -> int:
        """SIGTERM (resumed first if paused), then a bounded wait; killed if it does not end."""
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGCONT)
            self.proc.send_signal(signal.SIGTERM)
        try:
            return self.proc.wait(timeout=15)
        finally:
            if self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait()
            self.log_file.close()


@pytest.fixture
def gates(tmp_path: Path) -> Path:
    return tmp_path


@contextmanager
def running(live_db: LiveDatabase, gates: Path, *, lease: float = 2, step: float = 60) -> Iterator[Worker]:
    started = Worker(live_db, gates, lease=lease, step=step)
    try:
        yield started
    finally:
        started.stop()


def entered(gates: Path, job_id: uuid.UUID, attempt: int) -> Callable[[], bool]:
    return lambda: (gates / f"entered-{job_id}-{attempt}").exists()


def release(gates: Path, name: str) -> None:
    (gates / name).touch()


# ---------------------------------------------------------------- real worker processes


def test_a_job_whose_worker_is_killed_is_taken_over_after_its_lease(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    job_id = put(engine, workspace, "hang_first")
    with running(live_db, gates) as first:
        wait_for(lambda: state_of(live_db, job_id) == ("running", 1), "the first worker to take the job")
        first.proc.kill()  # kill -9: no chance to give the job back
        first.proc.wait()
    with running(live_db, gates) as second:
        wait_for(lambda: state_of(live_db, job_id)[0] == "succeeded", "the second worker to finish the job")
        assert second.stop() == 0
    assert state_of(live_db, job_id) == ("succeeded", 2)
    assert marks(live_db, workspace) == [2]


def test_a_paused_workers_late_result_is_refused_by_its_token(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    job_id = put(engine, workspace, "gated")
    with running(live_db, gates) as first:
        wait_for(entered(gates, job_id, 1), "the first attempt to start")
        first.proc.send_signal(signal.SIGSTOP)  # paused mid-job: no heartbeat, no result
        wait_for(lambda: lease_passed(live_db, job_id), "its lease to run out")
        with running(live_db, gates) as second:
            wait_for(entered(gates, job_id, 2), "a second worker to take the job over")
            release(gates, f"release-{job_id}-1")
            first.proc.send_signal(signal.SIGCONT)  # wakes up and writes attempt 1 back
            wait_for(lambda: first.logged("lease lost, result dropped"), "the late result to be refused")
            assert state_of(live_db, job_id) == ("running", 2)  # refused by the token alone: the job still runs
            assert marks(live_db, workspace) == []
            release(gates, f"release-{job_id}-2")
            wait_for(lambda: state_of(live_db, job_id)[0] == "succeeded", "the second attempt to finish")
            assert second.stop() == 0
        assert first.stop() == 0
    assert state_of(live_db, job_id) == ("succeeded", 2)
    assert marks(live_db, workspace) == [2]


def test_a_worker_stuck_inside_its_write_back_does_not_hold_the_job(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    job_id = put(engine, workspace, "gated_write")
    with running(live_db, gates) as first:
        wait_for(lambda: (gates / f"writing-{job_id}").exists(), "the first write-back to hold the job's row")
        with running(live_db, gates) as second:  # the database ends the idle write-back; the lease runs out
            wait_for(lambda: state_of(live_db, job_id)[0] == "succeeded", "a second worker to finish the job")
            assert second.stop() == 0
        release(gates, f"release-write-{job_id}")
        wait_for(lambda: first.logged("result not written"), "the first write-back to fail")
        assert first.stop() == 0
    assert state_of(live_db, job_id) == ("succeeded", 2)
    assert marks(live_db, workspace) == [2]


def test_the_heartbeat_keeps_a_long_job_past_its_first_lease(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    job_id = put(engine, workspace, "slow_first")  # 3 s of work under a 1 s lease
    with running(live_db, gates, lease=1) as proc:
        wait_for(lambda: state_of(live_db, job_id)[0] == "succeeded", "the job to finish")
        assert proc.stop() == 0
    assert state_of(live_db, job_id) == ("succeeded", 1)
    assert marks(live_db, workspace) == [1]


def test_a_handler_past_its_step_time_ends_the_worker_and_the_job_goes_back(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    job_id = put(engine, workspace, "hang")
    with running(live_db, gates, lease=1, step=1) as proc:
        assert proc.proc.wait(timeout=20) == worker.EXIT_STUCK
        assert proc.logged("overran its step time")
    wait_for(lambda: lease_passed(live_db, job_id), "its lease to run out once nobody renews it", timeout=5)
    assert jobs.reap(engine, workspace) == [job_id]
    assert state_of(live_db, job_id) == ("retry_wait", 1)


def test_a_write_back_past_the_step_time_ends_the_worker(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    job_id = put(engine, workspace, "gated_write")  # the write-back waits for a gate nobody opens
    with running(live_db, gates, lease=6, step=1) as proc:
        assert proc.proc.wait(timeout=5) == worker.EXIT_STUCK  # the step time covers the write-back too
    assert marks(live_db, workspace) == []
    assert state_of(live_db, job_id) == ("running", 1)  # until its lease runs out


def test_a_renewal_stuck_on_the_row_does_not_delay_the_step_time(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    job_id = put(engine, workspace, "hang")
    with running(live_db, gates, lease=6, step=3) as proc:  # renewals every 2 s, each may wait up to 6 s
        wait_for(lambda: state_of(live_db, job_id) == ("running", 1), "the worker to take the job")
        with live_db.admin() as holder:  # the next renewal waits for this row
            holder.autocommit = False
            holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (job_id,))
            assert proc.proc.wait(timeout=6) == worker.EXIT_STUCK  # well before that renewal gives up
            holder.rollback()


def test_a_stop_signal_lets_the_running_job_finish_and_claims_nothing_more(
    engine: Engine, live_db: LiveDatabase, gates: Path
) -> None:
    first_ws, second_ws = new_workspace(live_db), new_workspace(live_db)
    queued = [put(engine, first_ws, "gated"), put(engine, second_ws, "gated")]
    with running(live_db, gates) as proc:
        wait_for(lambda: any(entered(gates, job, 1)() for job in queued), "the worker to start a job")
        started = next(job for job in queued if entered(gates, job, 1)())
        other = next(job for job in queued if job != started)
        proc.proc.send_signal(signal.SIGTERM)
        release(gates, f"release-{started}-1")
        assert proc.proc.wait(timeout=15) == 0
        assert proc.logged("worker received SIGTERM")
    assert state_of(live_db, started) == ("succeeded", 1)
    assert state_of(live_db, other) == ("queued", 0)


# ---------------------------------------------------------------- one job in this process


def claim_one(engine: Engine, ws: uuid.UUID, lease: timedelta = timedelta(seconds=2)) -> tuple[jobs.Claimed, float]:
    claimed_at = time.monotonic()
    job = jobs.claim(engine, ws, ["test_step"], lease=lease)
    assert job is not None
    return job, claimed_at


def error_code(live_db: LiveDatabase, job_id: uuid.UUID) -> str | None:
    with live_db.admin() as su:
        found = su.execute("SELECT error_code FROM jobs WHERE id = %s", (job_id,)).fetchone()
    assert found
    return found[0]  # type: ignore[no-any-return]


def run_one(engine: Engine, ws: uuid.UUID, handler: worker.Handler, lease: timedelta = timedelta(seconds=2)) -> None:
    job, claimed_at = claim_one(engine, ws, lease)
    worker.run_job(engine, job, handler, lease, claimed_at)


def raises(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    raise RuntimeError("a handler bug")


def write_raises(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    def write(conn: Connection) -> None:
        jobs.enqueue(conn, job.workspace_id, "test_mark", {"attempt": job.attempt}, dedupe_key="never")
        raise RuntimeError("a write-back bug")

    return worker.Done(write)


@pytest.mark.parametrize(
    ("outcome", "state", "code"),
    [
        (lambda job, lost: worker.Retry("upstream_timeout"), "retry_wait", "upstream_timeout"),
        (lambda job, lost: worker.Fail("unsupported"), "failed", "unsupported"),
        (raises, "retry_wait", worker.HANDLER_ERROR),
        (write_raises, "retry_wait", worker.HANDLER_ERROR),
    ],
    ids=["retry", "fail", "raises", "write-raises"],
)
def test_a_handlers_outcome_is_recorded(
    engine: Engine,
    live_db: LiveDatabase,
    workspace: uuid.UUID,
    outcome: Callable[[jobs.Claimed, threading.Event], worker.Outcome],
    state: str,
    code: str,
) -> None:
    job_id = put(engine, workspace, "finish")
    run_one(engine, workspace, worker.Handler(outcome))
    assert (state_of(live_db, job_id)[0], error_code(live_db, job_id)) == (state, code)
    assert marks(live_db, workspace) == []


def test_a_block_records_what_it_waits_for(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    job_id = put(engine, workspace, "finish")

    def waits(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        def write(conn: Connection) -> None:
            jobs.enqueue(conn, workspace, "test_mark", {"attempt": 0}, dedupe_key="waiting-for")

        return worker.Block("awaiting_connector", write)

    run_one(engine, workspace, worker.Handler(waits))
    assert state_of(live_db, job_id)[0] == "blocked"
    assert marks(live_db, workspace) == [0]


def test_a_handler_learns_its_lease_is_lost_and_its_result_is_dropped(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    job_id = put(engine, workspace, "finish")
    noticed: list[bool] = []

    def cancelled_meanwhile(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        with engine.begin() as conn:  # an administrator cancels the running job (ADR-011)
            conn.execute(text("SELECT set_config('app.instance_admin', 'on', true)"))
            conn.execute(text("SELECT * FROM admin_job_action(:id, 'cancel')"), {"id": job.id})
        noticed.append(lost.wait(5))  # the next heartbeat finds the lease gone
        return worker.Done(lambda conn: jobs.enqueue(conn, workspace, "test_mark", {"attempt": 9}, dedupe_key="x"))

    run_one(engine, workspace, worker.Handler(cancelled_meanwhile), timedelta(seconds=1))
    assert noticed == [True]
    assert state_of(live_db, job_id)[0] == "cancelled"
    assert marks(live_db, workspace) == []


def test_a_handler_learns_its_lease_may_be_gone_when_renewals_keep_failing(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(engine, workspace, "finish")
    waited: list[float] = []

    def unreachable(*_: object, **__: object) -> None:
        raise OperationalError("renew", {}, ConnectionError("this worker lost the database"))

    def watches(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        begun = time.monotonic()
        assert lost.wait(5)
        waited.append(time.monotonic() - begun)
        return worker.Retry("lease_unconfirmed")

    monkeypatch.setattr(jobs, "renew", unreachable)
    run_one(engine, workspace, worker.Handler(watches), timedelta(seconds=1))
    assert waited and waited[0] <= 1.5  # told within about one lease of the claim


def test_a_cycle_takes_one_job_from_each_workspace(engine: Engine, live_db: LiveDatabase) -> None:
    spaces = [new_workspace(live_db) for _ in range(2)]
    queued = {ws: [put(engine, ws, "finish", key=f"fair-{n}") for n in range(2)] for ws in spaces}
    finish = worker.Handler(lambda job, lost: worker.Done())
    assert worker.cycle(engine, {"test_step": finish}, timedelta(seconds=2))
    for ws in spaces:
        assert sorted(state_of(live_db, job)[0] for job in queued[ws]) == ["queued", "succeeded"]


def test_a_workspace_whose_jobs_keep_getting_stuck_does_not_starve_the_next(
    engine: Engine, live_db: LiveDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    pair = [new_workspace(live_db) for _ in range(2)]
    with live_db.admin() as su:  # the one an ordered walk reaches first
        first = su.execute("SELECT id FROM workspaces WHERE id = ANY(%s) ORDER BY id LIMIT 1", (pair,)).fetchone()
    assert first
    stuck_ws, waiting_ws = first[0], next(ws for ws in pair if ws != first[0])
    for n in range(40):
        put(engine, stuck_ws, "finish", key=f"stuck-{n}")
    waiting = put(engine, waiting_ws, "finish")
    real_run_job = worker.run_job

    def run_job(engine: Engine, job: jobs.Claimed, *rest: object) -> None:
        if job.workspace_id == stuck_ws:
            raise worker._Stuck(job.id)  # as if its handler hung and the worker restarted
        real_run_job(engine, job, *rest)  # type: ignore[arg-type]

    monkeypatch.setattr(worker, "run_job", run_job)
    random.seed(19)
    finish = worker.Handler(lambda job, lost: worker.Done())
    for _ in range(30):
        with contextlib.suppress(worker._Stuck):
            worker.cycle(engine, {"test_step": finish}, timedelta(seconds=2))
        if state_of(live_db, waiting)[0] == "succeeded":
            break
    assert state_of(live_db, waiting)[0] == "succeeded"


def test_a_cycle_reaps_before_it_claims(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    job_id = put(engine, workspace, "finish")
    claim_one(engine, workspace)
    with live_db.admin() as su:
        su.execute("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s", (job_id,))
    finish = worker.Handler(lambda job, lost: worker.Done())
    worker.cycle(engine, {"test_step": finish}, timedelta(seconds=2))
    assert state_of(live_db, job_id) == ("succeeded", 2)
