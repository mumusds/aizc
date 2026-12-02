"""The worker loop on a real PostgreSQL 17 (T019, J08): heartbeat, step time, crash recovery, late results.

Real worker processes run tests/integration/worker_launch.py, which registers the test job types and handlers.
"""

import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from conftest import LiveDatabase
from sqlalchemy import Connection, Engine, text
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


@pytest.fixture
def workspace(live_db: LiveDatabase) -> uuid.UUID:
    with live_db.admin() as su:
        created = su.execute("INSERT INTO workspaces(name) VALUES ('worker') RETURNING id").fetchone()
    assert created
    return created[0]  # type: ignore[no-any-return]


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


def start(live_db: LiveDatabase, *, lease: float = 2, step: float = 60) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, str(LAUNCH), live_db.app_url, str(lease), str(step)], stderr=subprocess.PIPE, text=True
    )


def stop(proc: subprocess.Popen[str]) -> tuple[int, str]:
    if proc.poll() is None:
        proc.send_signal(signal.SIGTERM)
    try:
        _, err = proc.communicate(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    return proc.returncode, err


def no_running_jobs(live_db: LiveDatabase, ws: uuid.UUID) -> bool:
    with live_db.admin() as su:
        found = su.execute("SELECT count(*) FROM jobs WHERE workspace_id = %s AND state = 'running'", (ws,)).fetchone()
    return found == (0,)


# ---------------------------------------------------------------- real worker processes


def test_a_job_whose_worker_is_killed_is_taken_over_after_its_lease(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    job_id = put(engine, workspace, "hang_first")
    first = start(live_db)
    try:
        wait_for(lambda: state_of(live_db, job_id) == ("running", 1), "the first worker to take the job")
    finally:
        first.kill()  # kill -9: no chance to give the job back
        first.communicate(timeout=15)
    second = start(live_db)
    try:
        wait_for(lambda: state_of(live_db, job_id)[0] == "succeeded", "the second worker to finish the job")
    finally:
        code, _ = stop(second)
    assert code == 0
    assert state_of(live_db, job_id) == ("succeeded", 2)
    assert marks(live_db, workspace) == [2]
    assert no_running_jobs(live_db, workspace)


def test_a_paused_workers_late_result_is_refused(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    job_id = put(engine, workspace, "slow_first")
    first = start(live_db)
    try:
        wait_for(lambda: state_of(live_db, job_id) == ("running", 1), "the first worker to take the job")
        first.send_signal(signal.SIGSTOP)  # paused mid-job: no heartbeat, no result
        wait_for(lambda: lease_passed(live_db, job_id), "its lease to run out")
        second = start(live_db)
        try:
            wait_for(lambda: state_of(live_db, job_id)[0] == "succeeded", "the second worker to finish the job")
        finally:
            second_code, _ = stop(second)
        first.send_signal(signal.SIGCONT)  # wakes up, finishes attempt 1 and tries to write it back
        time.sleep(4)
    finally:
        first.send_signal(signal.SIGCONT)
        first_code, first_err = stop(first)
    assert (first_code, second_code) == (0, 0)
    assert "lease lost, result dropped" in first_err
    assert state_of(live_db, job_id) == ("succeeded", 2)
    assert marks(live_db, workspace) == [2]


def test_the_heartbeat_keeps_a_long_job_past_its_first_lease(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    job_id = put(engine, workspace, "slow_first")  # 3 s of work under a 1 s lease
    proc = start(live_db, lease=1)
    try:
        wait_for(lambda: state_of(live_db, job_id)[0] == "succeeded", "the job to finish")
    finally:
        code, _ = stop(proc)
    assert code == 0
    assert state_of(live_db, job_id) == ("succeeded", 1)
    assert marks(live_db, workspace) == [1]


def test_a_handler_past_its_step_time_ends_the_worker_and_the_job_goes_back(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    job_id = put(engine, workspace, "hang")
    proc = start(live_db, lease=1, step=1)
    try:
        code = proc.wait(timeout=20)
    finally:
        _, err = stop(proc)
    assert code == worker.EXIT_STUCK
    assert "overran its step time" in err
    wait_for(lambda: lease_passed(live_db, job_id), "its lease to run out once nobody renews it", timeout=5)
    assert jobs.reap(engine, workspace) == [job_id]
    assert state_of(live_db, job_id) == ("retry_wait", 1)


def test_a_stop_signal_lets_the_running_job_finish(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    job_id = put(engine, workspace, "slow_first")
    proc = start(live_db)
    wait_for(lambda: state_of(live_db, job_id) == ("running", 1), "the worker to take the job")
    code, err = stop(proc)
    assert code == 0
    assert "worker received SIGTERM" in err
    assert state_of(live_db, job_id) == ("succeeded", 1)


# ---------------------------------------------------------------- one job in this process


def claim_one(engine: Engine, ws: uuid.UUID, lease: timedelta = timedelta(seconds=2)) -> jobs.Claimed:
    job = jobs.claim(engine, ws, ["test_step"], lease=lease)
    assert job is not None
    return job


def error_code(live_db: LiveDatabase, job_id: uuid.UUID) -> str | None:
    with live_db.admin() as su:
        found = su.execute("SELECT error_code FROM jobs WHERE id = %s", (job_id,)).fetchone()
    assert found
    return found[0]  # type: ignore[no-any-return]


def raises(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    raise RuntimeError("a handler bug")


@pytest.mark.parametrize(
    ("outcome", "state", "code"),
    [
        (lambda job, lost: worker.Retry("upstream_timeout"), "retry_wait", "upstream_timeout"),
        (lambda job, lost: worker.Fail("unsupported"), "failed", "unsupported"),
        (raises, "retry_wait", worker.HANDLER_ERROR),
    ],
    ids=["retry", "fail", "raises"],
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
    worker.run_job(engine, claim_one(engine, workspace), worker.Handler(outcome), timedelta(seconds=2))
    assert (state_of(live_db, job_id)[0], error_code(live_db, job_id)) == (state, code)


def test_a_block_records_what_it_waits_for(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    job_id = put(engine, workspace, "finish")

    def waits(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        def write(conn: Connection) -> None:
            jobs.enqueue(conn, workspace, "test_mark", {"attempt": 0}, dedupe_key="waiting-for")

        return worker.Block("awaiting_connector", write)

    worker.run_job(engine, claim_one(engine, workspace), worker.Handler(waits), timedelta(seconds=2))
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

    worker.run_job(
        engine,
        claim_one(engine, workspace, timedelta(seconds=1)),
        worker.Handler(cancelled_meanwhile),
        timedelta(seconds=1),
    )
    assert noticed == [True]
    assert state_of(live_db, job_id)[0] == "cancelled"
    assert marks(live_db, workspace) == []


def test_a_cycle_takes_one_job_from_each_workspace(engine: Engine, live_db: LiveDatabase) -> None:
    spaces = []
    for _ in range(2):
        with live_db.admin() as su:
            created = su.execute("INSERT INTO workspaces(name) VALUES ('fair') RETURNING id").fetchone()
        assert created
        spaces.append(created[0])
    queued = {ws: [put(engine, ws, "finish", key=f"fair-{n}") for n in range(2)] for ws in spaces}
    finish = worker.Handler(lambda job, lost: worker.Done())
    assert worker.cycle(engine, {"test_step": finish}, timedelta(seconds=2))
    for ws in spaces:
        assert sorted(state_of(live_db, job)[0] for job in queued[ws]) == ["queued", "succeeded"]


def test_a_cycle_reaps_before_it_claims(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    job_id = put(engine, workspace, "finish")
    claim_one(engine, workspace)
    with live_db.admin() as su:
        su.execute("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s", (job_id,))
    finish = worker.Handler(lambda job, lost: worker.Done())
    worker.cycle(engine, {"test_step": finish}, timedelta(seconds=2))
    assert state_of(live_db, job_id) == ("succeeded", 2)
