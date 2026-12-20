"""The worker loop on a real PostgreSQL 17 (T019, J08): heartbeat, step time, crash recovery, late results.

Real worker processes run tests/integration/worker_launch.py, which registers the test job types and handlers.
Their handlers wait on files in a gate directory, so each test decides when an attempt may go on.
"""

import contextlib
import fcntl
import os
import random
import select
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit, urlunsplit

import pytest
from conftest import LiveDatabase
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from worker_launch import MARK, RESULT, STAGE, STEP

from app import jobs, worker
from app.db import RuntimeRoleError, create_db_engine

LAUNCH = Path(__file__).with_name("worker_launch.py")
for declared in (STEP, MARK, STAGE, RESULT):
    jobs.register(declared)


@pytest.fixture(scope="module")
def engine(live_db: LiveDatabase) -> Iterator[Engine]:
    engine = create_db_engine(live_db.app_url, pool_size=4)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def leave_no_test_jobs(live_db: LiveDatabase) -> Iterator[None]:
    """No test job is left for the next test's worker to pick up, and no fatal flag for the next test's cycle."""
    yield
    worker._Fatal.found.clear()
    with live_db.admin() as su:
        su.execute(
            "UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL"
            " WHERE type IN ('test_step', 'test_stage') AND state IN ('queued', 'retry_wait', 'running', 'blocked')"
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

    def __init__(self, url: str, gates: Path, *, lease: float, step: float, listings: Path | None = None) -> None:
        self.log = gates / f"worker-{uuid.uuid4().hex[:8]}.log"
        self.log_file = self.log.open("w")
        env = {**os.environ, "TECHVAULT_TEST_WORKER_URL": url}  # never on the command line
        if listings is not None:  # a line per listing of the workspaces (worker_launch.py)
            env["TECHVAULT_TEST_WORKER_LISTINGS"] = str(listings)
        self.proc = subprocess.Popen(
            [sys.executable, str(LAUNCH), str(lease), str(step), str(gates)], stderr=self.log_file, env=env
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
def running(
    live_db: LiveDatabase,
    gates: Path,
    *,
    lease: float = 2,
    step: float = 60,
    url: str | None = None,
    listings: Path | None = None,
) -> Iterator[Worker]:
    started = Worker(url or live_db.app_url, gates, lease=lease, step=step, listings=listings)
    try:
        yield started
    finally:
        started.stop()


def entered(gates: Path, job_id: uuid.UUID, attempt: int) -> Callable[[], bool]:
    return lambda: (gates / f"entered-{job_id}-{attempt}").exists()


def release(gates: Path, name: str) -> None:
    (gates / name).touch()


# ---------------------------------------------------------------- real worker processes


def jobs_of(live_db: LiveDatabase, ws: uuid.UUID, job_type: str) -> list[tuple[uuid.UUID, str, int, dict[str, str]]]:
    with live_db.admin() as su:
        return [
            (row[0], row[1], row[2], row[3])
            for row in su.execute(
                "SELECT id, state, attempt, payload FROM jobs"
                " WHERE workspace_id = %s AND type = %s ORDER BY created_at",
                (ws, job_type),
            )
        ]


def test_a_killed_worker_is_taken_over_from_the_last_stage_it_committed(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    """J08: the first stage committed its artifact and queued the second; the worker dies inside the second."""
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
        first = jobs.enqueue(conn, workspace, "test_stage", {"stage": "first"}, dedupe_key="first")

    def second_entered() -> bool:
        stage = [job for job in jobs_of(live_db, workspace, "test_stage") if job[0] != first]
        return bool(stage) and (gates / f"entered-{stage[0][0]}-1").exists()

    with running(live_db, gates) as dying:
        wait_for(second_entered, "the second stage to start")
        dying.proc.kill()  # kill -9 inside the second stage
        dying.proc.wait()
    with running(live_db, gates) as taking_over:
        wait_for(lambda: bool(jobs_of(live_db, workspace, "test_result")), "the second stage to finish elsewhere")
        assert taking_over.stop() == 0
    artifacts = jobs_of(live_db, workspace, "test_mark")
    stages = {job[0]: job for job in jobs_of(live_db, workspace, "test_stage")}
    second = next(job for job in stages.values() if job[0] != first)
    results = jobs_of(live_db, workspace, "test_result")
    assert len(artifacts) == 1  # the first stage ran once: its committed artifact was not made again
    assert stages[first][1:3] == ("succeeded", 1)
    assert second[1:3] == ("succeeded", 2)  # resumed at the second stage, by the other worker
    assert second[3]["artifact_id"] == str(artifacts[0][0])
    assert len(results) == 1 and results[0][3]["artifact_id"] == str(artifacts[0][0])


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


def test_a_worker_paused_inside_its_write_back_does_not_hold_the_job(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    job_id = put(engine, workspace, "gated_write")
    with running(live_db, gates) as first:
        wait_for(lambda: (gates / f"writing-{job_id}").exists(), "the first write-back to begin")
        first.proc.send_signal(signal.SIGSTOP)  # paused inside its write-back transaction
        with running(live_db, gates) as second:
            wait_for(lambda: state_of(live_db, job_id)[0] == "succeeded", "a second worker to finish the job")
            assert second.stop() == 0
        release(gates, f"release-write-{job_id}")
        first.proc.send_signal(signal.SIGCONT)
        wait_for(lambda: first.logged("lease lost, result dropped"), "the first write-back to be refused")
        assert first.stop() == 0
    assert state_of(live_db, job_id) == ("succeeded", 2)
    assert marks(live_db, workspace) == [2]


def test_a_busy_write_back_ends_with_its_transaction_after_one_lease(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    job_id = put(engine, workspace, "busy_write")  # short statements forever, inside one transaction
    with running(live_db, gates, lease=2) as proc:
        wait_for(lambda: state_of(live_db, job_id)[0] == "retry_wait", "the write-back to be ended", timeout=10)
        assert proc.logged("handler raised")
        assert proc.stop() == 0
    assert error_code(live_db, job_id) == worker.HANDLER_ERROR
    assert marks(live_db, workspace) == []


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
        wait_for(lambda: proc.logged("overran its step time"), "the watchdog to write the stuck note", timeout=5)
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


def test_a_handler_waiting_on_a_thread_pool_does_not_keep_the_worker_from_exiting(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    put(engine, workspace, "hang_in_pool")  # a normal interpreter exit would wait for the pool's thread
    with running(live_db, gates, lease=2, step=1) as proc:
        assert proc.proc.wait(timeout=6) == worker.EXIT_STUCK


def test_a_handler_stuck_in_native_code_holding_the_gil_is_killed_by_the_watchdog(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    job_id = put(engine, workspace, "hold_gil")  # no Python thread runs while it does
    with running(live_db, gates, lease=1, step=1) as proc:
        limit = 1 + 2 * worker.CONNECT_TIMEOUT + 8  # step time, the watchdog's margin, slack
        assert proc.proc.wait(timeout=limit) == -signal.SIGKILL
        wait_for(lambda: proc.logged("worker watchdog:"), "the watchdog's note, written after its SIGKILL", timeout=5)
    assert marks(live_db, workspace) == []
    assert state_of(live_db, job_id) == ("running", 1)  # until its lease is reaped


def test_a_handler_back_from_native_code_after_its_step_time_writes_nothing_back(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    job_id = put(engine, workspace, "hold_gil_briefly")  # holds the GIL past its 1 s step, then succeeds
    with running(live_db, gates, lease=6, step=1) as proc:
        assert proc.proc.wait(timeout=1 + 2 * worker.CONNECT_TIMEOUT + 8) == worker.EXIT_STUCK
    assert marks(live_db, workspace) == []
    assert state_of(live_db, job_id) == ("running", 1)  # until its lease is reaped


def spy_on_writes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Names of the jobs write calls (complete, fail, block) that start from now on."""
    started: list[str] = []
    for name in ("complete", "fail", "block"):
        real = getattr(jobs, name)

        def spy(*args: Any, _name: str = name, _real: Callable[..., Any] = real, **kwargs: Any) -> Any:
            started.append(_name)
            return _real(*args, **kwargs)

        monkeypatch.setattr(jobs, name, spy)
    return started


@pytest.mark.parametrize("outcome", ["done", "retry"])
def test_a_handler_back_after_its_step_time_has_its_result_dropped(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, outcome: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check behind the process test above: the worker exits on _Stuck, so here the handler thread outlives it."""
    job_id = put(engine, workspace, "finish")

    def slow(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        time.sleep(1.5)  # past its 1 s step, well within its 6 s lease
        if outcome == "retry":  # no write-back of its own: only the handler thread's check drops it
            return worker.Retry("upstream_timeout")

        def write(conn: jobs.Writes) -> None:
            jobs.enqueue(conn, job.workspace_id, "test_mark", {"attempt": job.attempt}, dedupe_key="late")

        return worker.Done(write)

    job, claimed_at = claim_one(engine, workspace, timedelta(seconds=6))
    started = spy_on_writes(monkeypatch)
    with pytest.raises(worker._Stuck):
        worker.run_job(engine, job, worker.Handler(slow, step=timedelta(seconds=1)), timedelta(seconds=6), claimed_at)
    handler_thread = next(t for t in threading.enumerate() if t.name == f"job-{job.id}")
    handler_thread.join(5)
    assert not handler_thread.is_alive()
    assert started == []  # dropped before any write-back starts
    assert marks(live_db, workspace) == []
    assert state_of(live_db, job_id) == ("running", 1)
    assert error_code(live_db, job_id) is None


def test_a_handler_that_came_back_late_before_the_main_thread_ran_still_ends_the_worker(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(engine, workspace, "finish")
    real_join = threading.Thread.join

    def held_back(self: threading.Thread, timeout: float | None = None) -> None:
        if self.name.startswith("job-"):
            time.sleep(2)  # no time for the main thread (native code holds the GIL) until the handler is back
        real_join(self, timeout)

    monkeypatch.setattr(threading.Thread, "join", held_back)

    def slow(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        time.sleep(1.3)  # past its 1 s step
        return worker.Done()

    with pytest.raises(worker._Stuck):
        run_one(engine, workspace, worker.Handler(slow, step=timedelta(seconds=1)), timedelta(seconds=6))


@pytest.mark.parametrize("outcome", ["done", "fail"])  # a success's write-back, a failure's write (T007 S9 R6-F04)
def test_a_write_back_that_reaches_its_final_statements_past_the_step_time_is_rolled_back(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, outcome: str
) -> None:
    job_id = put(engine, workspace, "finish")

    def slow_write(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        def write(conn: jobs.Writes) -> None:
            jobs.enqueue(conn, job.workspace_id, "test_mark", {"attempt": job.attempt}, dedupe_key="late")
            time.sleep(1.5)  # past its 1 s step, well within its 6 s lease

        return worker.Done(write) if outcome == "done" else worker.Fail("x", write=write)

    job, claimed_at = claim_one(engine, workspace, timedelta(seconds=6))
    with pytest.raises(worker._Stuck):
        worker.run_job(
            engine, job, worker.Handler(slow_write, step=timedelta(seconds=1)), timedelta(seconds=6), claimed_at
        )
    handler_thread = next(t for t in threading.enumerate() if t.name == f"job-{job.id}")
    handler_thread.join(5)
    assert not handler_thread.is_alive()
    assert marks(live_db, workspace) == []
    assert state_of(live_db, job_id) == ("running", 1)
    assert error_code(live_db, job_id) is None  # nothing recorded after the step time either


@pytest.mark.parametrize("outcome", ["done", "fail"])  # a success's write-back, a failure's write (T007 S9 R6-F04)
def test_the_final_statements_of_a_write_back_wait_no_longer_than_the_step_time(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    job_id = put(engine, workspace, "finish")
    job, claimed_at = claim_one(engine, workspace, timedelta(seconds=6))

    def no_lock_timeout(conn: jobs.Writes) -> None:  # in the waiting transaction: only the statement timeout ends it
        conn.execute(text("SET LOCAL lock_timeout = 0"))

    with live_db.admin() as holder:  # the write-back's final row lock waits for this
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (job_id,))
        ended = worker.Done(no_lock_timeout) if outcome == "done" else worker.Fail("x", write=no_lock_timeout)
        handler = worker.Handler(lambda claimed, lost: ended, step=timedelta(seconds=1))
        started = spy_on_writes(monkeypatch)
        with contextlib.suppress(worker._Stuck):
            worker.run_job(engine, job, handler, timedelta(seconds=6), claimed_at)
        handler_thread = next((t for t in threading.enumerate() if t.name == f"job-{job.id}"), None)
        if handler_thread is not None:
            handler_thread.join(1)  # the statement timeout ends its wait at the step time, not at the release
            assert not handler_thread.is_alive()
        time.sleep(1)  # still held past the step time, within the lease
        holder.rollback()
    assert started == [{"done": "complete", "fail": "fail"}[outcome]]  # no second transaction: no handler_error
    assert state_of(live_db, job_id) == ("running", 1)  # cancelled at the step time, not committed once released
    assert error_code(live_db, job_id) is None


@pytest.mark.parametrize("stderr", ["full", "closed"])
def test_the_watchdog_kills_even_when_stderr_is_blocked_or_gone(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path, stderr: str
) -> None:
    put(engine, workspace, "hold_gil")
    read_end, write_end = os.pipe()
    env = {**os.environ, "TECHVAULT_TEST_WORKER_URL": live_db.app_url}
    proc = subprocess.Popen([sys.executable, str(LAUNCH), "1", "1", str(gates)], stderr=write_end, env=env)
    try:
        seen = b""
        while b"worker started" not in seen:
            assert select.select([read_end], [], [], 15)[0], "no start-up line"
            seen += os.read(read_end, 65536)
        while select.select([read_end], [], [], 0.3)[0]:  # drain what is left
            seen += os.read(read_end, 65536)
        if stderr == "full":
            capacity = fcntl.fcntl(write_end, fcntl.F_GETPIPE_SZ)
            assert os.write(write_end, b"x" * capacity) == capacity  # nobody reads it any more
        else:
            os.close(read_end)
            read_end = -1
        assert proc.wait(timeout=1 + 2 * worker.CONNECT_TIMEOUT + 8) == -signal.SIGKILL
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        os.close(write_end)
        if read_end != -1:
            os.close(read_end)


def test_a_full_log_pipe_cannot_keep_the_worker_from_ending(live_db: LiveDatabase, gates: Path) -> None:
    read_end, write_end = os.pipe()
    env = {**os.environ, "TECHVAULT_TEST_WORKER_URL": live_db.app_url}
    proc = subprocess.Popen([sys.executable, str(LAUNCH), "1", "1", str(gates)], stderr=write_end, env=env)
    try:
        seen = b""
        while b"worker started" not in seen:
            assert select.select([read_end], [], [], 15)[0], "no start-up line"
            seen += os.read(read_end, 65536)
        while select.select([read_end], [], [], 0.3)[0]:  # drain what is left
            seen += os.read(read_end, 65536)
        capacity = fcntl.fcntl(write_end, fcntl.F_GETPIPE_SZ)
        assert os.write(write_end, b"x" * capacity) == capacity  # nobody reads it any more
        proc.send_signal(signal.SIGTERM)  # the stop is logged: that write blocks
        assert proc.wait(timeout=worker.LOG_BOUND + 8) == -signal.SIGKILL  # the watchdog ends it
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        os.close(write_end)
        os.close(read_end)


class Freezer:
    """A TCP relay to the database that can stop passing bytes while keeping every connection open."""

    def __init__(self, target: tuple[str, int]) -> None:
        self.target, self.frozen = target, threading.Event()
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            upstream = socket.create_connection(self.target)
            for source, sink in ((client, upstream), (upstream, client)):
                threading.Thread(target=self._pipe, args=(source, sink), daemon=True).start()

    def _pipe(self, source: socket.socket, sink: socket.socket) -> None:
        try:
            while data := source.recv(65536):
                while self.frozen.is_set():
                    time.sleep(0.05)
                sink.sendall(data)
        except OSError:
            pass

    def close(self) -> None:
        self.listener.close()


def test_a_database_that_stops_answering_an_open_connection_ends_the_worker(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, gates: Path
) -> None:
    # The server stops answering once the loop has listed the workspaces again after the job: the job, its write-back
    # and its last renewal are over then, and every database call left is the loop's, bounded by db_bound. Freezing as
    # soon as the job read succeeded could land before the reply to its COMMIT, or its session reset, came through the
    # relay: the job's bound (step time plus a margin) held then (CI, 2026-12-16). The worker's process counts its own
    # listings, as each begins; the relay reads nothing of what it passes on (TLS or not).
    parts = urlsplit(live_db.app_url)
    relay = Freezer((parts.hostname or "127.0.0.1", parts.port or 5432))
    listings = gates / "listings"

    def listed() -> int:
        return listings.read_text().count("\n") if listings.exists() else 0

    try:
        through = urlunsplit(parts._replace(netloc=f"{parts.netloc.rsplit('@', 1)[0]}@127.0.0.1:{relay.port}"))
        job_id = put(engine, workspace, "finish")
        with running(live_db, gates, lease=2, url=through, listings=listings) as proc:
            wait_for(lambda: state_of(live_db, job_id)[0] == "succeeded", "the worker to work through the relay")
            seen = listed()  # the first cycle's included; none begins while the job is still in hand
            # the first cycle goes on through every other workspace first, however many earlier tests made
            wait_for(lambda: listed() > seen, "the loop to list the workspaces again", timeout=120)
            relay.frozen.set()  # the server now answers nothing on the open connections
            assert proc.proc.wait(timeout=worker.db_bound(timedelta(seconds=2)) + 8) == -signal.SIGKILL
            notes = [f"worker watchdog: {call} took too long" for call in ("listing workspaces", "reaping", "claiming")]
            wait_for(lambda: any(proc.logged(note) for note in notes), "the watchdog's note on the loop", timeout=5)
    finally:
        relay.frozen.clear()
        relay.close()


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
    def write(conn: jobs.Writes) -> None:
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
        def write(conn: jobs.Writes) -> None:
            jobs.enqueue(conn, workspace, "test_mark", {"attempt": 0}, dedupe_key="waiting-for")

        return worker.Block("awaiting_connector", write)

    run_one(engine, workspace, worker.Handler(waits))
    assert state_of(live_db, job_id)[0] == "blocked"
    assert marks(live_db, workspace) == [0]


@pytest.mark.parametrize("outcome", ["done", "block"])
def test_a_write_back_that_is_not_a_plain_function_is_refused_through_the_worker(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, outcome: str
) -> None:
    job_id = put(engine, workspace, "finish")

    def generated(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        def write(conn: jobs.Writes) -> Iterator[None]:  # calling it runs nothing
            jobs.enqueue(conn, workspace, "test_mark", {"attempt": 0}, dedupe_key="never-runs")
            yield

        writes = cast(jobs.WriteBack, write)
        return worker.Done(writes) if outcome == "done" else worker.Block("awaiting_connector", writes)

    run_one(engine, workspace, worker.Handler(generated))
    assert state_of(live_db, job_id) == ("retry_wait", 1)  # not succeeded or blocked with nothing written
    assert error_code(live_db, job_id) == "handler_error"
    assert marks(live_db, workspace) == []


def test_a_handler_learns_its_lease_is_lost_and_its_result_is_dropped(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    job_id = put(engine, workspace, "finish")
    noticed: list[bool] = []

    def cancelled_meanwhile(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        with engine.begin() as conn:  # an administrator cancels the running job (ADR-011)
            conn.execute(text("SELECT set_config('app.instance_admin', 'on', true)"))
            conn.execute(text("SELECT * FROM admin_job_action(:id, 'cancel')"), {"id": job.id})
        # The next renewal (a second away) is refused; the lease itself would last 3 s.
        noticed.append(lost.wait(2))

        def write(conn: jobs.Writes) -> None:  # a write-back returns None (slice 1)
            jobs.enqueue(conn, workspace, "test_mark", {"attempt": 9}, dedupe_key="x")

        return worker.Done(write)

    run_one(engine, workspace, worker.Handler(cancelled_meanwhile), timedelta(seconds=3))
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


def test_a_handler_is_told_before_a_blocked_renewal_returns(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(engine, workspace, "finish")
    waited: list[float] = []

    def stalls(*_: object, **__: object) -> None:
        time.sleep(5)  # a renewal stuck on a lock or a silent connection

    def watches(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        begun = time.monotonic()
        assert lost.wait(5)
        waited.append(time.monotonic() - begun)
        return worker.Retry("lease_unconfirmed")

    monkeypatch.setattr(jobs, "renew", stalls)
    with pytest.raises(worker._Stuck):  # and the stalled renewal is not left behind: the worker ends (R3-03)
        run_one(engine, workspace, worker.Handler(watches), timedelta(seconds=1))
    assert waited and waited[0] <= 1.5


def test_a_constraint_error_in_the_write_back_is_recorded_as_a_handler_error(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    job_id = put(engine, workspace, "finish", key="taken-key")

    def collides(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        def write(conn: jobs.Writes) -> None:  # the dedupe key is already the running job's: a unique violation
            conn.execute(
                text("INSERT INTO jobs(workspace_id, type, payload, dedupe_key) VALUES (:ws, 'test_mark', '{}', :key)"),
                {"ws": job.workspace_id, "key": "taken-key"},
            )

        return worker.Done(write)

    run_one(engine, workspace, worker.Handler(collides))
    assert (state_of(live_db, job_id)[0], error_code(live_db, job_id)) == ("retry_wait", worker.HANDLER_ERROR)
    assert marks(live_db, workspace) == []


def test_a_stop_signal_that_arrives_while_reaping_prevents_the_claim(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = put(engine, workspace, "finish")
    real_reap = jobs.reap

    def reap_then_stop(engine: Engine, ws: uuid.UUID) -> list[uuid.UUID]:
        reaped = real_reap(engine, ws)
        if ws == workspace:
            signal.pthread_kill(threading.get_ident(), signal.SIGTERM)  # blocked below: stays pending
        return reaped

    monkeypatch.setattr(jobs, "reap", reap_then_stop)
    before = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
    try:
        worker.cycle(engine, {"test_step": worker.Handler(lambda job, lost: worker.Done())}, timedelta(seconds=2))
    finally:
        signal.sigtimedwait({signal.SIGTERM}, 0)
        signal.pthread_sigmask(signal.SIG_SETMASK, before)
    assert state_of(live_db, job_id) == ("queued", 0)


@pytest.mark.parametrize(
    "query",
    ["options=-c%20lock_timeout%3D1234", "options=-c+lock_timeout%3D1234", "%6Fptions=-c%20lock_timeout%3D1234"],
    ids=["percent-20", "plus", "encoded-name"],
)
def test_the_worker_keeps_the_options_of_its_connection_string(live_db: LiveDatabase, query: str) -> None:
    joiner = "&" if urlsplit(live_db.app_url).query else "?"
    engine = worker.worker_engine(f"{live_db.app_url}{joiner}{query}", timedelta(seconds=2))
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SHOW lock_timeout")).scalar_one() == "1234ms"
            assert conn.execute(text("SHOW transaction_timeout")).scalar_one() == "2s"
    finally:
        engine.dispose()


@pytest.mark.parametrize("where", ["write-back", "heartbeat", "heartbeat-then-retry"])
def test_a_role_found_unsafe_by_a_worker_thread_stops_the_loop(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    job_id = put(engine, workspace, "finish")

    def unsafe(*_: object, **__: object) -> None:
        raise RuntimeRoleError("a new connection found a role that bypasses row-level security")

    ran: list[bool] = []

    def told(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        lost.wait(5)
        if where == "heartbeat-then-retry":
            return worker.Retry("upstream_timeout")

        def write(conn: jobs.Writes) -> None:
            ran.append(True)
            jobs.enqueue(conn, job.workspace_id, "test_mark", {"attempt": job.attempt}, dedupe_key="unsafe")

        return worker.Done(write)

    if where == "write-back":
        monkeypatch.setattr(jobs, "complete", unsafe)
        handler = worker.Handler(lambda job, lost: worker.Done())
    else:
        monkeypatch.setattr(jobs, "renew", unsafe)
        handler = worker.Handler(told)
    with pytest.raises(RuntimeRoleError):
        worker.cycle(engine, {"test_step": handler}, timedelta(seconds=1))
    assert marks(live_db, workspace) == []
    assert state_of(live_db, job_id) == ("running", 1)  # no write-back after it was found
    assert ran == []  # not even run on a connection whose role is known to be unsafe


def test_a_role_found_unsafe_by_the_handler_stops_the_loop_though_its_lease_was_given_up(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    """The handler's own new connection finds the role unsafe once the heartbeat has given its lease up: its result is
    dropped, as any result of a lost lease, but the worker stops all the same."""
    job_id = put(engine, workspace, "finish")

    def unsafe(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        lost.set()  # as the heartbeat does when it gives the lease up
        raise RuntimeRoleError("a new connection found a role that bypasses row-level security")

    with pytest.raises(RuntimeRoleError):
        worker.cycle(engine, {"test_step": worker.Handler(unsafe)}, timedelta(seconds=1))
    assert state_of(live_db, job_id) == ("running", 1)


def blocked_behind(live_db: LiveDatabase, holder_pid: int) -> None:
    """Returns once some session waits for a lock the holder has; fails after 10 s."""
    deadline = time.monotonic() + 10
    with live_db.admin() as su:
        while time.monotonic() < deadline:
            waiting = su.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))", (holder_pid,)
            ).fetchone()
            if waiting and waiting[0] > 0:
                return
            time.sleep(0.02)
    pytest.fail("nothing started waiting for the held lock")


@pytest.mark.parametrize("outcome", ["done", "block", "retry", "raise"])
def test_a_role_found_unsafe_while_the_final_row_lock_is_awaited_rolls_the_write_back_back(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, outcome: str
) -> None:
    job_id = put(engine, workspace, "finish")
    lease = timedelta(seconds=30)  # no renewal while the test runs
    job, claimed_at = claim_one(engine, workspace, lease)

    def writes(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        def write(conn: jobs.Writes) -> None:
            jobs.enqueue(conn, workspace, "test_mark", {"attempt": claimed.attempt}, dedupe_key="behind-the-lock")
            if outcome == "raise":  # then handler_error is what waits for the row lock
                raise RuntimeError("a write-back bug")

        if outcome == "retry":
            return worker.Retry("upstream_timeout")
        return worker.Done(write) if outcome == "done" else worker.Block("awaiting_connector", write)

    errors: list[BaseException] = []

    def run() -> None:
        try:
            worker.run_job(engine, job, worker.Handler(writes), lease, claimed_at)
        except BaseException as exc:
            errors.append(exc)

    with live_db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (job_id,))
        running_job = threading.Thread(target=run)
        running_job.start()
        blocked_behind(live_db, holder.info.backend_pid)  # the write-back waits for its final row lock
        worker._Fatal.found.set()  # meanwhile the heartbeat's new connection found the role unsafe
        holder.rollback()
    running_job.join(10)
    assert not running_job.is_alive() and errors == []
    assert marks(live_db, workspace) == []
    assert state_of(live_db, job_id) == ("running", 1)
    assert error_code(live_db, job_id) is None


@pytest.mark.parametrize("pipe", ["full", "closed"])
def test_the_stuck_exit_does_not_wait_on_the_watchdog_pipe(pipe: str) -> None:
    """As in worker.run: a job's guard raises _Stuck, the loop calls exit_stuck; the pipe fails in between."""
    script = """
import os, sys, uuid
from app import worker
read, write = os.pipe()
dog = worker.Watchdog.__new__(worker.Watchdog)  # its pipe only, no process
dog._pipe = write
try:
    with dog.guard(60, "a job"):
        if sys.argv[1] == "full":  # the watchdog stopped reading
            os.set_blocking(write, False)
            try:
                while True:
                    os.write(write, b"x" * 65536)
            except BlockingIOError:
                pass
            os.set_blocking(write, True)
        else:  # the watchdog is gone
            os.close(read)
        raise worker._Stuck(uuid.uuid4())
except worker._Stuck as stuck:
    worker.exit_stuck(dog, stuck.job_id)
"""
    proc = subprocess.run([sys.executable, "-c", script, pipe], capture_output=True, timeout=10)
    assert proc.returncode == worker.EXIT_STUCK, proc.stderr.decode()[-500:]


def test_a_write_back_that_fails_after_the_role_was_found_unsafe_records_nothing(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = put(engine, workspace, "finish")

    def found_then_failed(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        def write(conn: jobs.Writes) -> None:
            worker._Fatal.found.set()  # the heartbeat's new connection found it now
            raise RuntimeError("and then the write-back failed")

        return worker.Done(write)

    started = spy_on_writes(monkeypatch)
    with pytest.raises(RuntimeRoleError):
        worker.cycle(engine, {"test_step": worker.Handler(found_then_failed)}, timedelta(seconds=2))
    assert started == ["complete"]  # no transaction started to record handler_error
    assert state_of(live_db, job_id) == ("running", 1)
    assert error_code(live_db, job_id) is None


def test_a_write_back_under_way_when_the_role_is_found_unsafe_is_rolled_back(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    job_id = put(engine, workspace, "finish")

    def found_meanwhile(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        def write(conn: jobs.Writes) -> None:
            jobs.enqueue(conn, job.workspace_id, "test_mark", {"attempt": job.attempt}, dedupe_key="unsafe")
            worker._Fatal.found.set()  # as if the heartbeat's new connection found it now

        return worker.Done(write)

    with pytest.raises(RuntimeRoleError):
        worker.cycle(engine, {"test_step": worker.Handler(found_meanwhile)}, timedelta(seconds=2))
    assert marks(live_db, workspace) == []
    assert state_of(live_db, job_id) == ("running", 1)


def test_a_claim_whose_reply_came_after_the_lease_does_not_start_the_handler(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    job_id = put(engine, workspace, "finish")
    lease = timedelta(seconds=2)
    late, claimed_at = claim_one(engine, workspace, lease)
    with live_db.admin() as su:  # meanwhile the lease ran out and another worker took the job
        su.execute("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s", (job_id,))
    jobs.reap(engine, workspace)
    claim_one(engine, workspace, lease)
    called: list[bool] = []

    def record(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        called.append(True)
        return worker.Done()

    handler = worker.Handler(record)
    worker.run_job(engine, late, handler, lease, claimed_at - 2.5)  # its reply arrived 2.5 s after it was sent
    assert called == []
    assert state_of(live_db, job_id) == ("running", 2)


def test_a_handler_whose_thread_starts_after_its_lease_is_not_called(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = put(engine, workspace, "finish")
    lease = timedelta(seconds=2)
    job, claimed_at = claim_one(engine, workspace, lease)
    real_start = threading.Thread.start

    def paused(self: threading.Thread) -> None:
        if self.name.startswith("lease-"):  # the whole process pauses before its first thread starts
            time.sleep(2.2)  # past the lease
            assert lease_passed(live_db, job_id)
            jobs.reap(engine, workspace)  # another worker reaps and takes the job
            claim_one(engine, workspace, lease)
        real_start(self)

    monkeypatch.setattr(threading.Thread, "start", paused)
    called: list[bool] = []

    def record(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        called.append(True)
        return worker.Done()

    worker.run_job(engine, job, worker.Handler(record), lease, claimed_at)
    assert called == []
    assert state_of(live_db, job_id) == ("running", 2)


def test_a_claim_whose_reply_came_late_is_renewed_before_the_handler_starts(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = put(engine, workspace, "finish")
    lease = timedelta(seconds=3)
    job, claimed_at = claim_one(engine, workspace, lease)
    real_renew = jobs.renew

    def slow_renew(*args: object, **kwargs: object) -> object:
        time.sleep(0.5)  # a renewal that takes a moment: the handler must not start meanwhile
        return real_renew(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(jobs, "renew", slow_renew)
    seen: list[datetime] = []

    def look(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        with live_db.admin() as su:
            expiry = su.execute("SELECT lease_expires_at FROM jobs WHERE id = %s", (job_id,)).fetchone()
        assert expiry
        seen.append(expiry[0])
        return worker.Done()

    worker.run_job(engine, job, worker.Handler(look), lease, claimed_at - 1.5)  # its first renewal was due already
    assert seen and seen[0] > job.lease_expires_at  # renewed before the handler started


def test_a_late_claim_whose_renewal_reply_outlasts_the_lease_does_not_start_the_handler(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(engine, workspace, "finish")
    lease = timedelta(seconds=2)
    job, claimed_at = claim_one(engine, workspace, lease)
    real_renew = jobs.renew

    def late_reply(*args: object, **kwargs: object) -> None:
        real_renew(*args, **kwargs)  # type: ignore[arg-type]  # the database renews the lease
        time.sleep(2.2)  # but its reply comes a whole lease after the request: the lease may be gone again

    monkeypatch.setattr(jobs, "renew", late_reply)
    called: list[bool] = []

    def record(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        called.append(True)
        return worker.Done()

    worker.run_job(engine, job, worker.Handler(record), lease, claimed_at - 1)  # its first renewal was due already
    assert called == []


def test_a_late_claim_whose_renewal_is_not_confirmed_does_not_start_the_handler(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(engine, workspace, "finish")
    lease = timedelta(seconds=3)
    job, claimed_at = claim_one(engine, workspace, lease)

    def unreachable(*_: object, **__: object) -> None:
        raise OperationalError("renew", {}, ConnectionError("the connection broke"))

    monkeypatch.setattr(jobs, "renew", unreachable)
    called: list[bool] = []

    def record(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        called.append(True)
        return worker.Done()

    worker.run_job(engine, job, worker.Handler(record), lease, claimed_at - 1.5)  # the local lease still has time
    assert called == []


def test_failed_renewals_stay_a_third_of_the_lease_apart(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    put(engine, workspace, "finish")
    attempts: list[float] = []

    def unreachable(*_: object, **__: object) -> None:
        attempts.append(time.monotonic())
        raise OperationalError("renew", {}, ConnectionError("refused at once"))

    monkeypatch.setattr(jobs, "renew", unreachable)

    def until_lost(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        return worker.Retry("x") if lost.wait(5) else worker.Done()

    run_one(engine, workspace, worker.Handler(until_lost), timedelta(seconds=1.5))
    assert 1 <= len(attempts) <= 4  # 0.5 s apart within a 1.5 s lease, not a tight loop


def test_each_phase_of_a_job_has_its_own_watchdog_bound(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    put(engine, workspace, "finish")
    lease, step = timedelta(seconds=3), timedelta(seconds=7)
    job, claimed_at = claim_one(engine, workspace, lease)
    armed: list[tuple[float, str]] = []

    @contextlib.contextmanager
    def recording(seconds: float, what: str) -> Iterator[None]:
        armed.append((seconds, what.replace(str(job.id), "").strip()))
        yield

    handler = worker.Handler(lambda job, lost: worker.Done(), step=step)
    worker.run_job(engine, job, handler, lease, claimed_at - 1.5, recording)  # a late reply: renewal first
    assert armed == [
        (worker.db_bound(lease), "renewing job"),
        (step.total_seconds() + 2 * worker.CONNECT_TIMEOUT, "job"),
        (worker.db_bound(lease), "the last renewal of job"),
    ]


def test_the_worker_refuses_to_run_as_pid_1(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "getpid", lambda: 1)

    def past_the_check() -> None:  # anything after the check would fork a watchdog and loop on a dead database
        raise AssertionError("the worker went past its PID 1 check")

    monkeypatch.setattr(worker, "Watchdog", past_the_check)
    before = signal.pthread_sigmask(signal.SIG_BLOCK, set())
    try:
        assert worker.run(database_url="postgresql://nobody:nothing@127.0.0.1:9/none") == 1
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)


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
