"""The jobs queue on a real PostgreSQL 17 as the runtime role (T019, docs/16 sections 2-3)."""

import threading
import time
import uuid
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any

import psycopg
import pytest
from conftest import LiveDatabase
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import OperationalError

from app import jobs
from app.db import create_db_engine

FETCH = jobs.JobType(
    "test_fetch",
    {"resource_id": "uuid", "attempt_limit": "int", "stage": frozenset({"fetch", "clean"})},
    required=frozenset({"resource_id"}),
)
jobs.register(FETCH)
jobs.register(jobs.JobType("test_other", {}))
TYPES = ["test_fetch"]


@pytest.fixture(scope="module")
def engine(live_db: LiveDatabase) -> Iterator[Engine]:
    engine = create_db_engine(live_db.app_url, pool_size=8)
    yield engine
    engine.dispose()


def new_workspace(live_db: LiveDatabase) -> uuid.UUID:
    with live_db.admin() as su:
        created = su.execute("INSERT INTO workspaces(name) VALUES ('jobs') RETURNING id").fetchone()
    assert created
    return created[0]  # type: ignore[no-any-return]


@pytest.fixture
def workspace(live_db: LiveDatabase) -> uuid.UUID:
    return new_workspace(live_db)


RESOURCE = uuid.uuid4()


def queue(
    engine: Engine, ws: uuid.UUID, count: int = 1, *, dedupe_key_prefix: str | None = None, **options: Any
) -> list[uuid.UUID]:
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(ws)})
        return [
            jobs.enqueue(
                conn,
                ws,
                "test_fetch",
                {"resource_id": RESOURCE if dedupe_key_prefix else uuid.uuid4()},
                dedupe_key=f"{dedupe_key_prefix}-{n}" if dedupe_key_prefix else uuid.uuid4().hex,
                **options,
            )
            for n in range(count)
        ]


def row(live_db: LiveDatabase, job_id: uuid.UUID) -> dict[str, Any]:
    with live_db.admin() as su:
        cur = su.execute(
            "SELECT state, attempt, lease_token, lease_expires_at, error_code, next_run_at - now() AS wait, payload"
            " FROM jobs WHERE id = %s",
            (job_id,),
        )
        values = cur.fetchone()
        assert values and cur.description
        return dict(zip([c.name for c in cur.description], values, strict=True))


def expire(live_db: LiveDatabase, job_id: uuid.UUID) -> None:
    with live_db.admin() as su:
        su.execute("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s", (job_id,))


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


def lease_left(live_db: LiveDatabase, job_id: uuid.UUID) -> timedelta:
    with live_db.admin() as su:
        left = su.execute("SELECT lease_expires_at - clock_timestamp() FROM jobs WHERE id = %s", (job_id,)).fetchone()
    assert left and left[0] is not None
    return left[0]  # type: ignore[no-any-return]


def taken_as(engine: Engine, ws: uuid.UUID, types: list[str]) -> jobs.Claimed:
    job = jobs.claim(engine, ws, types)
    assert job is not None
    return job


def taken(engine: Engine, ws: uuid.UUID) -> jobs.Claimed:
    return taken_as(engine, ws, TYPES)


# ---------------------------------------------------------------- claiming


def test_concurrent_workers_take_every_job_exactly_once(engine: Engine, workspace: uuid.UUID) -> None:
    queued = queue(engine, workspace, 40)
    start, got, lock = threading.Barrier(6), Counter[uuid.UUID](), threading.Lock()
    errors: list[BaseException] = []

    def work() -> None:
        try:
            start.wait()
            while (job := jobs.claim(engine, workspace, TYPES)) is not None:
                with lock:
                    got[job.id] += 1
        except BaseException as exc:  # reported by the test thread
            errors.append(exc)

    workers = [threading.Thread(target=work) for _ in range(6)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(30)
    assert not any(worker.is_alive() for worker in workers)
    assert errors == []
    assert sorted(got) == sorted(queued)
    assert set(got.values()) == {1}


def test_a_claim_skips_a_job_another_transaction_holds(engine: Engine, live_db: LiveDatabase) -> None:
    ws = new_workspace(live_db)
    queued = queue(engine, ws, 2)
    with live_db.admin() as su:  # the job the claim's ORDER BY reaches first (same priority and created_at)
        found = su.execute(
            "SELECT id FROM jobs WHERE workspace_id = %s ORDER BY priority DESC, created_at, id LIMIT 1", (ws,)
        ).fetchone()
    assert found
    first, second = found[0], next(job for job in queued if job != found[0])
    with live_db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (first,))
        result: list[jobs.Claimed | None] = []
        claimer = threading.Thread(target=lambda: result.append(jobs.claim(engine, ws, TYPES)))
        claimer.start()
        claimer.join(5)
        assert not claimer.is_alive(), "the claim waited for the held row instead of skipping it"
        holder.rollback()
    assert result[0] is not None and result[0].id == second


def test_a_claim_starts_a_lease_and_counts_the_attempt(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    (job_id,) = queue(engine, workspace)
    job = taken(engine, workspace)
    stored = row(live_db, job_id)
    assert (job.id, job.attempt, stored["state"], stored["attempt"]) == (job_id, 1, "running", 1)
    assert (stored["lease_token"], stored["lease_expires_at"]) == (job.lease_token, job.lease_expires_at)
    with live_db.admin() as su:
        left = su.execute("SELECT lease_expires_at - clock_timestamp() FROM jobs WHERE id = %s", (job_id,)).fetchone()
    assert left and jobs.LEASE - timedelta(seconds=2) < left[0] <= jobs.LEASE
    assert jobs.claim(engine, workspace, TYPES) is None


def test_a_claim_sees_only_its_own_workspace(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    queue(engine, new_workspace(live_db))
    assert jobs.claim(engine, workspace, TYPES) is None


def test_reaping_stays_in_its_workspace(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    other = new_workspace(live_db)
    (mine,), (theirs,) = queue(engine, workspace), queue(engine, other)
    taken(engine, workspace)
    kept = taken(engine, other)
    expire(live_db, mine)
    expire(live_db, theirs)
    assert jobs.reap(engine, workspace) == [mine]
    stored = row(live_db, theirs)
    assert (stored["state"], stored["lease_token"]) == ("running", kept.lease_token)


def test_a_single_type_name_is_refused_not_spelled_out(engine: Engine, workspace: uuid.UUID) -> None:
    queue(engine, workspace)
    with pytest.raises(TypeError):
        jobs.claim(engine, workspace, "test_fetch")


def test_a_claim_leaves_jobs_of_types_the_worker_does_not_handle(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
        other = jobs.enqueue(conn, workspace, "test_other", {}, dedupe_key="other")
    assert jobs.claim(engine, workspace, TYPES) is None
    assert row(live_db, other)["state"] == "queued"
    assert taken_as(engine, workspace, ["test_other", "test_fetch"]).id == other


@pytest.mark.parametrize("lease", [timedelta(0), timedelta(seconds=-5)])
def test_a_lease_must_be_positive(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, lease: timedelta
) -> None:
    (job_id,) = queue(engine, workspace)
    with pytest.raises(ValueError):
        jobs.claim(engine, workspace, TYPES, lease=lease)
    assert (row(live_db, job_id)["state"], row(live_db, job_id)["attempt"]) == ("queued", 0)
    job = taken(engine, workspace)
    with pytest.raises(ValueError):
        jobs.renew(engine, job, lease=lease)
    assert row(live_db, job_id)["lease_expires_at"] == job.lease_expires_at


def test_jobs_wait_for_their_time_and_their_priority(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    low, high = queue(engine, workspace), queue(engine, workspace, priority=5)
    later = queue(engine, workspace, priority=9)
    with live_db.admin() as su:
        su.execute("UPDATE jobs SET next_run_at = now() + interval '1 hour' WHERE id = %s", (later[0],))
    assert [taken(engine, workspace).id for _ in range(2)] == [high[0], low[0]]
    assert jobs.claim(engine, workspace, TYPES) is None


# ---------------------------------------------------------------- leases and fencing


def test_an_expired_lease_goes_to_another_worker_and_the_old_result_is_refused(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    (job_id,) = queue(engine, workspace)
    old = taken(engine, workspace)
    expire(live_db, job_id)
    assert jobs.reap(engine, workspace) == [job_id]
    assert row(live_db, job_id)["error_code"] == jobs.LEASE_EXPIRED
    new = taken(engine, workspace)
    assert (new.id, new.attempt) == (job_id, 2) and new.lease_token != old.lease_token

    def late_write(conn: jobs.Writes) -> None:
        conn.execute(text("UPDATE jobs SET priority = 99 WHERE id = :id"), {"id": job_id})

    with pytest.raises(jobs.LeaseLost):
        jobs.complete(engine, old, late_write)
    for stale in (
        lambda: jobs.renew(engine, old),
        lambda: jobs.fail(engine, old, "boom", retryable=True),
        lambda: jobs.block(engine, old, "waiting"),
    ):
        with pytest.raises(jobs.LeaseLost):
            stale()
    stored = row(live_db, job_id)
    assert (stored["state"], stored["lease_token"]) == ("running", new.lease_token)

    jobs.complete(engine, new, late_write)
    assert row(live_db, job_id)["state"] == "succeeded"


def test_a_lease_that_ran_out_cannot_be_used_even_before_anyone_reaps_it(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    (job_id,) = queue(engine, workspace)
    job = taken(engine, workspace)
    expire(live_db, job_id)
    with pytest.raises(jobs.LeaseLost):
        jobs.renew(engine, job)
    with pytest.raises(jobs.LeaseLost):
        jobs.complete(engine, job)
    assert row(live_db, job_id)["state"] == "running"


def test_reaping_ends_a_job_with_no_attempts_left(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    (job_id,) = queue(engine, workspace, max_attempts=1)
    taken(engine, workspace)
    expire(live_db, job_id)
    assert jobs.reap(engine, workspace) == [job_id]
    stored = row(live_db, job_id)
    assert (stored["state"], stored["lease_token"], stored["error_code"]) == ("failed", None, jobs.LEASE_EXPIRED)
    assert jobs.claim(engine, workspace, TYPES) is None


def test_reaping_leaves_live_leases_alone(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    (job_id,) = queue(engine, workspace)
    job = taken(engine, workspace)
    assert jobs.reap(engine, workspace) == []
    later = jobs.renew(engine, job, lease=timedelta(minutes=10))
    assert row(live_db, job_id)["lease_expires_at"] == later > job.lease_expires_at


def in_background(action: Callable[[], object]) -> tuple[threading.Thread, list[object]]:
    """Runs `action` in a thread; its result or exception lands in the list."""
    outcome: list[object] = []

    def run() -> None:
        try:
            outcome.append(action())
        except BaseException as exc:  # inspected by the test
            outcome.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    return thread, outcome


def waiting_write(
    workspace: uuid.UUID, key: str, inside: threading.Event, release: threading.Event
) -> Callable[[jobs.Writes], None]:
    def write(conn: jobs.Writes) -> None:
        jobs.enqueue(conn, workspace, "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key=key)
        inside.set()
        assert release.wait(10)

    return write


def count_key(live_db: LiveDatabase, key: str) -> int:
    with live_db.admin() as su:
        found = su.execute("SELECT count(*) FROM jobs WHERE dedupe_key = %s", (key,)).fetchone()
    assert found
    return int(found[0])


@pytest.mark.parametrize("name", ["complete", "block"])
def test_writes_that_outlast_the_lease_are_rolled_back_and_the_job_can_be_taken_over(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, name: str
) -> None:
    (job_id,) = queue(engine, workspace)
    job = jobs.claim(engine, workspace, TYPES, lease=timedelta(seconds=1))
    assert job is not None
    inside, release = threading.Event(), threading.Event()
    write = waiting_write(workspace, "outlasted", inside, release)
    thread, outcome = in_background(
        (lambda: jobs.complete(engine, job, write))
        if name == "complete"
        else (lambda: jobs.block(engine, job, "x", write))
    )
    assert inside.wait(10)
    while lease_left(live_db, job_id) > timedelta(0):  # the lease runs out while the write runs
        time.sleep(0.05)
    assert jobs.reap(engine, workspace) == [job_id]  # the write does not hold the job's row
    taken_over = taken(engine, workspace)
    release.set()
    thread.join(10)
    assert isinstance(outcome[0], jobs.LeaseLost)
    assert count_key(live_db, "outlasted") == 0
    stored = row(live_db, job_id)
    assert (stored["state"], stored["attempt"], stored["lease_token"]) == ("running", 2, taken_over.lease_token)


@pytest.mark.parametrize("name", ["complete", "block"])
def test_writes_that_outlast_the_lease_are_rolled_back_even_when_nobody_took_the_job(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, name: str
) -> None:
    (job_id,) = queue(engine, workspace)
    job = jobs.claim(engine, workspace, TYPES, lease=timedelta(seconds=1))
    assert job is not None

    def slow(conn: jobs.Writes) -> None:
        jobs.enqueue(conn, workspace, "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key="unreaped")
        while lease_left(live_db, job_id) > timedelta(0):  # nobody reaps; the lease just runs out
            time.sleep(0.05)

    with pytest.raises(jobs.LeaseLost):
        if name == "complete":
            jobs.complete(engine, job, slow)
        else:
            jobs.block(engine, job, "x", slow)
    assert count_key(live_db, "unreaped") == 0
    assert row(live_db, job_id)["state"] == "running"


def test_reaping_skips_a_row_another_transaction_holds_instead_of_waiting(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    (job_id,) = queue(engine, workspace)
    taken(engine, workspace)
    expire(live_db, job_id)
    with live_db.admin() as holder:  # a worker in the final statements of its transition
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (job_id,))
        thread, outcome = in_background(lambda: jobs.reap(engine, workspace))
        thread.join(5)
        assert not thread.is_alive(), "reaping waited for the held row"
        assert outcome == [[]]
        holder.rollback()
    assert jobs.reap(engine, workspace) == [job_id]


def updated_at(live_db: LiveDatabase, job_id: uuid.UUID) -> datetime:
    with live_db.admin() as su:
        found = su.execute("SELECT updated_at FROM jobs WHERE id = %s", (job_id,)).fetchone()
    assert found
    return found[0]  # type: ignore[no-any-return]


@pytest.mark.parametrize(("name", "state"), [("complete", "succeeded"), ("block", "blocked")])
def test_the_heartbeat_renews_while_the_write_runs_and_the_write_back_commits(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, name: str, state: str
) -> None:
    (job_id,) = queue(engine, workspace)
    job = jobs.claim(engine, workspace, TYPES, lease=timedelta(seconds=1))
    assert job is not None
    inside, release = threading.Event(), threading.Event()
    write = waiting_write(workspace, f"kept-{name}", inside, release)
    thread, outcome = in_background(
        (lambda: jobs.complete(engine, job, write))
        if name == "complete"
        else (lambda: jobs.block(engine, job, "x", write))
    )
    assert inside.wait(10)
    for _ in range(3):  # 1.5 s of writing under a 1 s lease, renewed meanwhile
        renewed, done = in_background(lambda: jobs.renew(engine, job, lease=timedelta(seconds=1)))
        renewed.join(5)
        assert not renewed.is_alive(), "the renewal waited for the write"
        assert not isinstance(done[0], BaseException)
        time.sleep(0.5)
    last_renewal = updated_at(live_db, job_id)
    release.set()
    thread.join(10)
    assert outcome == [None]
    assert row(live_db, job_id)["state"] == state
    assert updated_at(live_db, job_id) >= last_renewal  # the final state is not dated before the last renewal
    assert count_key(live_db, f"kept-{name}") == 1


def an_async_write(conn: jobs.Writes) -> object:
    async def write() -> None:
        jobs.enqueue(conn, conn_workspace(conn), "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key="never")

    return write()


def conn_workspace(conn: jobs.Writes) -> uuid.UUID:
    return uuid.UUID(str(conn.execute(text("SELECT current_setting('app.workspace_id')")).scalar_one()))


def a_generator_write(conn: jobs.Writes) -> object:
    def rows() -> Iterator[uuid.UUID]:
        yield jobs.enqueue(conn, conn_workspace(conn), "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key="never")

    return rows()


def an_async_generator_write(conn: jobs.Writes) -> object:
    async def rows() -> AsyncIterator[uuid.UUID]:
        yield jobs.enqueue(conn, conn_workspace(conn), "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key="never")

    return rows()


def a_context_manager_write(conn: jobs.Writes) -> object:
    @contextmanager
    def rows() -> Iterator[None]:
        jobs.enqueue(conn, conn_workspace(conn), "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key="never")
        yield

    return rows()


def a_value_returning_write(conn: jobs.Writes) -> object:
    return "a write-back that returns something has a different shape than the transition expects"


@pytest.mark.parametrize(
    "write",
    [an_async_write, a_generator_write, an_async_generator_write, a_context_manager_write, a_value_returning_write],
)
@pytest.mark.parametrize("name", ["complete", "block", "fail"])
def test_a_write_back_whose_body_would_not_run_is_refused(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, name: str, write: jobs.WriteBack
) -> None:
    (job_id,) = queue(engine, workspace)
    job = taken(engine, workspace)
    with pytest.raises(TypeError):
        if name == "complete":
            jobs.complete(engine, job, write)
        elif name == "block":
            jobs.block(engine, job, "x", write)
        else:  # a failure's write (worker.Fail's)
            jobs.fail(engine, job, "x", retryable=False, write=write)
    assert row(live_db, job_id)["state"] == "running"
    with live_db.admin() as su:
        assert su.execute("SELECT count(*) FROM jobs WHERE workspace_id = %s", (workspace,)).fetchone() == (1,)


@pytest.mark.parametrize("name", ["complete", "block"])
def test_a_write_back_cannot_commit_ahead_of_the_transition(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, name: str
) -> None:
    (job_id,) = queue(engine, workspace)
    job = taken(engine, workspace)

    def commits_early(conn: jobs.Writes) -> None:
        jobs.enqueue(conn, workspace, "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key=f"early-{name}")
        conn.commit()  # type: ignore[attr-defined]  # what a careless handler might try

    with pytest.raises(AttributeError):
        if name == "complete":
            jobs.complete(engine, job, commits_early)
        else:
            jobs.block(engine, job, "x", commits_early)
    assert count_key(live_db, f"early-{name}") == 0
    assert row(live_db, job_id)["state"] == "running"


# T007 slice 9, R6-F01: in when_failed's path, the failure's write and the type's record of the failure each return
# None; anything else is refused as a write-back is, and nothing of the failure is recorded.
_RECORD: dict[str, Callable[[jobs.Writes], object]] = {}


def _recorded_as_set(w: jobs.Writes, ws: uuid.UUID, payload: Any, code: str) -> Any:
    """test_failed_with: its record of a failure for good, as the test sets it."""
    return _RECORD["record"](w)


jobs.register(jobs.JobType("test_failed_with", {}, when_failed=_recorded_as_set))


def a_plain_write(conn: jobs.Writes) -> None:
    jobs.enqueue(conn, conn_workspace(conn), "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key=uuid.uuid4().hex)


@pytest.mark.parametrize(
    "bad",
    [an_async_write, a_generator_write, an_async_generator_write, a_context_manager_write, a_value_returning_write],
)
@pytest.mark.parametrize("which", ["the record", "the record after a write", "the write"])
def test_a_failure_s_write_or_record_whose_body_would_not_run_is_refused(
    engine: Engine,
    live_db: LiveDatabase,
    workspace: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
    which: str,
    bad: jobs.WriteBack,
) -> None:
    monkeypatch.setitem(_RECORD, "record", a_plain_write if which == "the write" else bad)
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
        jobs.enqueue(conn, workspace, "test_failed_with", {}, dedupe_key=uuid.uuid4().hex)
    job = taken_as(engine, workspace, ["test_failed_with"])
    write = None if which == "the record" else a_plain_write if which == "the record after a write" else bad
    with pytest.raises(TypeError):
        jobs.fail(engine, job, "boom", retryable=False, write=write)
    assert row(live_db, job.id)["state"] == "running"
    with live_db.admin() as su:
        assert su.execute("SELECT count(*) FROM jobs WHERE workspace_id = %s", (workspace,)).fetchone() == (1,)


class Refused(Exception):
    pass


@pytest.mark.parametrize("name", ["complete", "fail", "block"])
def test_a_check_before_commit_that_raises_rolls_back_the_transition_and_the_writes(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, name: str
) -> None:
    (job_id,) = queue(engine, workspace)
    job = taken(engine, workspace)
    seen: list[str] = []

    def write(conn: jobs.Writes) -> None:
        jobs.enqueue(conn, workspace, "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key=f"before-{name}")

    transitions: list[str] = []

    def record(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if statement.lstrip().startswith("UPDATE jobs SET state"):
            transitions.append(statement)

    def refuse() -> None:
        assert len(transitions) == 1  # after the final statement, not merely after the row lock
        seen.append(row(live_db, job_id)["state"])
        with live_db.admin() as su, pytest.raises(psycopg.errors.LockNotAvailable):  # under the job's row lock
            su.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE NOWAIT", (job_id,))
        raise Refused

    event.listen(engine, "after_cursor_execute", record)
    try:
        with pytest.raises(Refused):
            if name == "complete":
                jobs.complete(engine, job, write, before_commit=refuse)
            elif name == "fail":
                jobs.fail(engine, job, "upstream_timeout", retryable=True, before_commit=refuse)
            else:
                jobs.block(engine, job, "x", write, before_commit=refuse)
    finally:
        event.remove(engine, "after_cursor_execute", record)
    assert seen == ["running"]  # from outside, before the commit that never came
    assert row(live_db, job_id)["state"] == "running"
    assert row(live_db, job_id)["error_code"] is None
    assert count_key(live_db, f"before-{name}") == 0


@pytest.mark.parametrize("statement", ["COMMIT", "ROLLBACK"])
@pytest.mark.parametrize("name", ["complete", "block"])
def test_a_write_back_that_ends_the_transaction_by_statement_does_not_record_the_new_state(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, name: str, statement: str
) -> None:
    (job_id,) = queue(engine, workspace)
    job = taken(engine, workspace)
    key = f"ended-{name}-{statement}"

    def ends_it(conn: jobs.Writes) -> None:
        jobs.enqueue(conn, workspace, "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key=key)
        conn.execute(text(statement))

    with pytest.raises(TypeError):
        if name == "complete":
            jobs.complete(engine, job, ends_it)
        else:
            jobs.block(engine, job, "x", ends_it)
    assert row(live_db, job_id)["state"] == "running"  # the job runs again after its lease
    # A COMMIT by statement keeps what it committed (the module's known limit); a ROLLBACK leaves nothing.
    assert count_key(live_db, key) == (1 if statement == "COMMIT" else 0)


def test_an_early_commit_on_the_last_attempt_ends_the_job_failed_and_keeps_what_it_committed(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    (job_id,) = queue(engine, workspace, max_attempts=1)
    job = taken(engine, workspace)

    def commits_early(conn: jobs.Writes) -> None:
        jobs.enqueue(conn, workspace, "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key="child-last")
        conn.execute(text("COMMIT"))

    with pytest.raises(TypeError):
        jobs.complete(engine, job, commits_early)
    expire(live_db, job_id)
    assert jobs.reap(engine, workspace) == [job_id]
    assert row(live_db, job_id)["state"] == "failed"  # no attempts left: an explicit retry is needed
    with live_db.admin() as su:
        assert su.execute("SELECT state FROM jobs WHERE dedupe_key = 'child-last'").fetchone() == ("queued",)


TRANSITIONS: dict[str, Callable[[Engine, jobs.Claimed], object]] = {
    "renew": lambda engine, job: jobs.renew(engine, job),
    "complete": lambda engine, job: jobs.complete(engine, job),
    "fail": lambda engine, job: jobs.fail(engine, job, "boom", retryable=True),
    "block": lambda engine, job: jobs.block(engine, job, "waiting"),
}


@pytest.mark.parametrize("name", TRANSITIONS)
def test_a_lease_that_ran_out_while_waiting_for_the_row_is_refused(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, name: str
) -> None:
    (job_id,) = queue(engine, workspace)
    job = jobs.claim(engine, workspace, TYPES, lease=timedelta(seconds=3))
    assert job is not None
    outcome: list[BaseException | None] = []

    def transition() -> None:
        try:
            TRANSITIONS[name](engine, job)
            outcome.append(None)
        except BaseException as exc:  # inspected below
            outcome.append(exc)

    with live_db.admin() as holder:  # holds the row while the lease is still good, then rolls back
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (job_id,))
        thread = threading.Thread(target=transition)
        thread.start()
        blocked_behind(live_db, holder.info.backend_pid)
        assert lease_left(live_db, job_id) > timedelta(0)  # it began waiting while the lease was good
        while lease_left(live_db, job_id) > timedelta(0):  # the lease runs out during the wait
            time.sleep(0.05)
        holder.rollback()
    thread.join(10)
    assert isinstance(outcome[0], jobs.LeaseLost)
    stored = row(live_db, job_id)
    assert (stored["state"], stored["lease_token"]) == ("running", job.lease_token)
    assert jobs.reap(engine, workspace) == [job_id]


def test_a_lease_counts_from_when_the_claim_gets_its_row(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    queue(engine, workspace)
    got: list[jobs.Claimed | None] = []
    with live_db.admin() as holder:  # the claim waits for the table, after its transaction began
        holder.autocommit = False
        holder.execute("LOCK TABLE jobs IN SHARE MODE")
        thread = threading.Thread(target=lambda: got.append(jobs.claim(engine, workspace, TYPES)))
        thread.start()
        blocked_behind(live_db, holder.info.backend_pid)
        time.sleep(2)
        holder.rollback()
    thread.join(10)
    job = got[0]
    assert job is not None
    assert lease_left(live_db, job.id) > jobs.LEASE - timedelta(seconds=1)


def test_a_backoff_counts_from_when_the_failure_is_recorded(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    (job_id,) = queue(engine, workspace)
    job = taken(engine, workspace)
    with live_db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (job_id,))
        thread = threading.Thread(target=jobs.fail, args=(engine, job, "upstream_timeout"), kwargs={"retryable": True})
        thread.start()
        blocked_behind(live_db, holder.info.backend_pid)
        time.sleep(2)
        holder.rollback()
    thread.join(10)
    with live_db.admin() as su:
        wait = su.execute("SELECT next_run_at - clock_timestamp() FROM jobs WHERE id = %s", (job_id,)).fetchone()
    assert wait and wait[0] > jobs.backoff(1) - timedelta(seconds=1)


FIRST_TAKEN: list[uuid.UUID] = []  # the jobs whose type's rows were taken first (JobType.first), once each time
ENDS_ASKED: list[uuid.UUID] = []
RENEWS_ENDING: set[uuid.UUID] = set()  # the jobs whose renew under way is let go (committed) from now on
FIRST_AFTER_RENEW: dict[uuid.UUID, list[bool]] = {}  # each time the rows first were taken: after the renew was let go?


def _takes_first(w: jobs.Writes, ws: uuid.UUID, job_id: uuid.UUID) -> None:
    FIRST_TAKEN.append(job_id)
    FIRST_AFTER_RENEW.setdefault(job_id, []).append(job_id in RENEWS_ENDING)


def _says_nothing(w: jobs.Writes, ws: uuid.UUID, job_id: uuid.UUID, payload: Any) -> jobs.Verdict | None:
    ENDS_ASKED.append(job_id)
    return None


jobs.register(jobs.JobType("test_first", {}, first=_takes_first))
jobs.register(jobs.JobType("test_first_ends", {}, first=_takes_first, ends=_says_nothing))


@pytest.mark.parametrize("job_type", ["test_fetch", "test_first", "test_first_ends"])
def test_a_failure_with_no_write_back_waits_for_a_renew_under_way_and_is_recorded(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, job_type: str
) -> None:
    """The T006 slice 9 port's review round 3 F03: fail with no write-back, for a type that takes no rows first, takes
    the job's row, then checks the lease under the lock (its final statement). A renew of the same lease has updated
    the row and not committed as the old expiry passes: the failure waits for it and is recorded on the lease it
    renewed. A check before the lock would read the old expiry and lose the failure (the job left running). Review
    round 4 F04: the same for a type that takes rows first (JobType.first, as the images and structure jobs), with
    `ends` too: those rows, then the job's row, then the check. Review round 5 F04: the rows first are taken before
    the job's row, so before the renew holding it is let go (taken after the job's row, they would be taken only once
    the renew committed)."""
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
        payload = {"resource_id": uuid.uuid4()} if job_type == "test_fetch" else {}
        job_id = jobs.enqueue(conn, workspace, job_type, payload, dedupe_key=uuid.uuid4().hex)
    job = jobs.claim(engine, workspace, [job_type], lease=timedelta(seconds=2))
    assert job is not None and job.id == job_id
    outcome: list[object] = []

    def failing() -> None:
        try:
            outcome.append(jobs.fail(engine, job, "upstream_timeout", retryable=True))
        except BaseException as exc:  # inspected below
            outcome.append(exc)

    with live_db.admin() as holder:  # the renew: the row updated on the same lease, not committed yet
        holder.autocommit = False
        holder.execute(
            "UPDATE jobs SET lease_expires_at = clock_timestamp() + interval '1 minute' WHERE id = %s", (job_id,)
        )
        while lease_left(live_db, job_id) > timedelta(0):  # the expiry committed before the renew passes
            time.sleep(0.05)
        thread = threading.Thread(target=failing)
        thread.start()
        deadline, waited = time.monotonic() + 10, False
        while thread.is_alive() and time.monotonic() < deadline:  # until it ends, or waits for the renew's row
            with live_db.admin() as su:
                found = su.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))",
                    (holder.info.backend_pid,),
                ).fetchone()
            if found and found[0] > 0:
                waited = True
                break
            time.sleep(0.02)
        RENEWS_ENDING.add(job_id)  # before the commit: rows first taken once it is let go see it
        holder.commit()
    thread.join(10)
    assert waited  # the failure waited for the renew's row
    assert outcome == ["retry_wait"]
    stored = row(live_db, job_id)
    assert (stored["state"], stored["error_code"], stored["lease_token"]) == ("retry_wait", "upstream_timeout", None)
    assert FIRST_TAKEN.count(job_id) == (0 if job_type == "test_fetch" else 1)
    assert FIRST_AFTER_RENEW.get(job_id, []) == ([] if job_type == "test_fetch" else [False])  # before the job's row
    assert ENDS_ASKED.count(job_id) == (1 if job_type == "test_first_ends" else 0)


@pytest.mark.parametrize("how", ["taken_over", "left_running"])
@pytest.mark.parametrize("name", ["complete", "block"])
def test_the_writer_is_not_called_once_the_lease_is_gone(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, name: str, how: str
) -> None:
    (job_id,) = queue(engine, workspace)
    old = taken(engine, workspace)
    if how == "taken_over":
        expire(live_db, job_id)
        jobs.reap(engine, workspace)
        taken(engine, workspace)
    else:
        with live_db.admin() as su:  # moved on by a writer that left the lease in place
            su.execute("UPDATE jobs SET state = 'succeeded' WHERE id = %s", (job_id,))
    called: list[jobs.Writes] = []
    with pytest.raises(jobs.LeaseLost):
        if name == "complete":
            jobs.complete(engine, old, called.append)
        else:
            jobs.block(engine, old, "waiting", called.append)
    assert called == []


def test_a_cancelled_job_refuses_its_old_worker(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    (job_id,) = queue(engine, workspace)
    job = taken(engine, workspace)
    with engine.begin() as conn:  # as the runtime role in an instance admin's transaction (ADR-011)
        conn.execute(text("SELECT set_config('app.instance_admin', 'on', true)"))
        conn.execute(text("SELECT * FROM admin_job_action(:id, 'cancel')"), {"id": job_id})
    with pytest.raises(jobs.LeaseLost):
        jobs.renew(engine, job)
    with pytest.raises(jobs.LeaseLost):
        jobs.complete(engine, job)
    assert row(live_db, job_id)["state"] == "cancelled"


@pytest.mark.parametrize("state", ["succeeded", "failed", "cancelled", "blocked", "retry_wait", "queued"])
def test_a_job_that_left_running_refuses_its_old_worker_even_with_its_token_left_behind(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, state: str
) -> None:
    (job_id,) = queue(engine, workspace)
    job = taken(engine, workspace)
    with live_db.admin() as su:  # a later writer that moves the job on but forgets to clear the lease
        su.execute("UPDATE jobs SET state = %s WHERE id = %s", (state, job_id))
    for stale in (
        lambda: jobs.renew(engine, job),
        lambda: jobs.complete(engine, job),
        lambda: jobs.fail(engine, job, "boom", retryable=True),
        lambda: jobs.block(engine, job, "waiting"),
    ):
        with pytest.raises(jobs.LeaseLost):
            stale()
    assert row(live_db, job_id)["state"] == state


# ---------------------------------------------------------------- completing, failing, blocking


def test_completion_commits_the_handlers_writes_with_success_or_not_at_all(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    queue(engine, workspace)
    job = taken(engine, workspace)

    def next_stage(conn: jobs.Writes) -> None:
        jobs.enqueue(conn, workspace, "test_fetch", {"resource_id": uuid.uuid4(), "stage": "clean"}, dedupe_key="next")
        raise RuntimeError("the handler's write failed")

    with pytest.raises(RuntimeError):
        jobs.complete(engine, job, next_stage)
    assert row(live_db, job.id)["state"] == "running"
    with live_db.admin() as su:
        assert su.execute("SELECT count(*) FROM jobs WHERE dedupe_key = 'next'").fetchone() == (0,)

    def next_stage_only(conn: jobs.Writes) -> None:
        jobs.enqueue(conn, workspace, "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key="next")

    jobs.complete(engine, job, next_stage_only)
    stored = row(live_db, job.id)
    assert (stored["state"], stored["lease_token"], stored["lease_expires_at"]) == ("succeeded", None, None)
    with live_db.admin() as su:
        assert su.execute("SELECT state FROM jobs WHERE dedupe_key = 'next'").fetchone() == ("queued",)
    with pytest.raises(jobs.LeaseLost):
        jobs.complete(engine, job)  # a second completion of the same lease


@pytest.mark.parametrize(("attempt", "wait"), [(1, 30), (2, 60), (3, 120), (8, 3600), (20, 3600)])
def test_backoff_doubles_from_thirty_seconds_up_to_an_hour(attempt: int, wait: int) -> None:
    assert jobs.backoff(attempt) == timedelta(seconds=wait)


def test_a_retryable_failure_waits_out_its_backoff(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    (job_id,) = queue(engine, workspace, max_attempts=2)
    job = taken(engine, workspace)
    assert jobs.fail(engine, job, "upstream_timeout", retryable=True) == "retry_wait"
    stored = row(live_db, job_id)
    assert (stored["state"], stored["lease_token"], stored["error_code"]) == ("retry_wait", None, "upstream_timeout")
    assert timedelta(seconds=25) < stored["wait"] <= timedelta(seconds=30)
    assert jobs.claim(engine, workspace, TYPES) is None
    with live_db.admin() as su:
        su.execute("UPDATE jobs SET next_run_at = now() WHERE id = %s", (job_id,))
    again = taken(engine, workspace)
    assert again.attempt == 2
    assert jobs.fail(engine, again, "upstream_timeout", retryable=True) == "failed"  # no attempts left
    assert row(live_db, job_id)["state"] == "failed"


def test_a_permanent_failure_ends_the_job_at_once(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    (job_id,) = queue(engine, workspace, max_attempts=5)
    assert jobs.fail(engine, taken(engine, workspace), "unsupported", retryable=False) == "failed"
    assert row(live_db, job_id)["state"] == "failed"
    assert jobs.claim(engine, workspace, TYPES) is None


def test_a_blocked_job_leaves_the_queue_until_moved_back(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    (job_id,) = queue(engine, workspace)
    jobs.block(engine, taken(engine, workspace), "awaiting_connector")
    stored = row(live_db, job_id)
    assert (stored["state"], stored["lease_token"], stored["error_code"]) == ("blocked", None, "awaiting_connector")
    assert jobs.claim(engine, workspace, TYPES) is None


def test_a_block_commits_what_the_job_waits_for_together_with_it(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    (job_id,) = queue(engine, workspace)
    job = taken(engine, workspace)

    def request(dedupe_key: str, *, then_fail: bool = False) -> Callable[[jobs.Writes], None]:
        def write(conn: jobs.Writes) -> None:
            jobs.enqueue(conn, workspace, "test_other", {}, dedupe_key=dedupe_key)
            if then_fail:
                raise RuntimeError("the request could not be written")

        return write

    with pytest.raises(RuntimeError):
        jobs.block(engine, job, "awaiting_connector", request("broken", then_fail=True))
    assert row(live_db, job_id)["state"] == "running"
    jobs.block(engine, job, "awaiting_connector", request("asked"))
    assert row(live_db, job_id)["state"] == "blocked"
    with pytest.raises(jobs.LeaseLost):
        jobs.block(engine, job, "awaiting_connector", request("late"))
    with live_db.admin() as su:
        keys = su.execute("SELECT dedupe_key FROM jobs WHERE type = 'test_other' AND workspace_id = %s", (workspace,))
        assert [key for (key,) in keys] == ["asked"]


@pytest.mark.parametrize("code", ["FETCH_TIMEOUT", "waiting_connector"])
def test_error_codes_are_kept_as_given(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, code: str) -> None:
    (first, second) = queue(engine, workspace, 2)
    jobs.fail(engine, taken(engine, workspace), code, retryable=False)
    jobs.block(engine, taken(engine, workspace), code)
    assert [row(live_db, job)["error_code"] for job in (first, second)] == [code, code]


def test_error_codes_are_codes_not_messages(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    (job_id,) = queue(engine, workspace)
    job = taken(engine, workspace)
    with pytest.raises(ValueError):
        jobs.fail(engine, job, "connection refused at 10.0.0.5", retryable=True)
    with pytest.raises(ValueError):
        jobs.block(engine, job, "waiting: connector")
    assert row(live_db, job_id)["state"] == "running"


# ---------------------------------------------------------------- payloads hold references only


def test_a_payload_is_stored_as_its_declared_references(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    resource = uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
        job_id = jobs.enqueue(
            conn,
            workspace,
            "test_fetch",
            {"resource_id": str(resource).upper(), "attempt_limit": 2, "stage": "clean"},
            dedupe_key="refs",
        )
    assert row(live_db, job_id)["payload"] == {"resource_id": str(resource), "attempt_limit": 2, "stage": "clean"}


@pytest.mark.parametrize(
    "payload",
    [
        {"resource_id": "the article body goes here"},
        {"resource_id": str(uuid.uuid4()), "body": "text"},
        {"resource_id": str(uuid.uuid4()), "api_key": "sk-0000"},
        {"resource_id": str(uuid.uuid4()), "stage": "upload everything"},
        {"resource_id": str(uuid.uuid4()), "attempt_limit": "2"},
        {"resource_id": str(uuid.uuid4()), "attempt_limit": True},
        {"resource_id": str(uuid.uuid4()), "attempt_limit": 2**60},
        {"resource_id": {"nested": str(uuid.uuid4())}},
        {"resource_id": [str(uuid.uuid4())]},
        {"stage": "fetch"},
    ],
    ids=["text", "extra", "secret", "stage", "int-text", "bool", "big", "nested", "list", "missing"],
)
def test_a_payload_with_anything_but_declared_references_is_refused(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, payload: dict[str, Any]
) -> None:
    with pytest.raises(jobs.BadJob), engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
        jobs.enqueue(conn, workspace, "test_fetch", payload, dedupe_key="refused")
    with live_db.admin() as su:
        assert su.execute("SELECT count(*) FROM jobs WHERE workspace_id = %s", (workspace,)).fetchone() == (0,)


def test_a_declaration_cannot_change_after_it_is_registered() -> None:
    fields: dict[str, jobs.Kind] = {"resource_id": "uuid"}
    jobs.register(jobs.JobType("test_frozen", fields, required=frozenset({"resource_id"})))
    fields["body"] = "int"  # the caller reuses and changes its dict
    fields["resource_id"] = "int"
    with pytest.raises(jobs.BadJob):
        jobs.check_payload("test_frozen", {"resource_id": str(uuid.uuid4()), "body": 1})
    with pytest.raises(jobs.BadJob):
        jobs.check_payload("test_frozen", {"resource_id": 7})
    assert jobs.check_payload("test_frozen", {"resource_id": RESOURCE}) == {"resource_id": str(RESOURCE)}


@pytest.mark.parametrize(
    "kind", [{"a", "b"}, frozenset({1, 2}), frozenset(), "text", ["a"]], ids=["set", "ints", "empty", "text", "list"]
)
def test_a_field_kind_is_uuid_int_or_a_frozenset_of_strings(kind: object) -> None:
    with pytest.raises(ValueError):
        jobs.register(jobs.JobType("test_kinds", {"field": kind}))  # type: ignore[dict-item]


def test_a_job_type_ends_by_its_records_or_records_its_failure_not_both() -> None:
    """T029 slice 4c-2: `ends` decides how a job ends, `when_failed` writes the type's record of a failure; a type with
    both would leave which comes first undecided."""

    def ends(*_: object) -> jobs.Verdict | None:
        return None

    def when_failed(*_: object) -> None:
        return None

    with pytest.raises(ValueError, match="when_failed or ends, not both"):
        jobs.register(jobs.JobType("test_both", {}, when_failed=when_failed, ends=ends))
    with pytest.raises(jobs.BadJob):
        jobs.check_payload("test_both", {})


def test_an_undeclared_job_type_is_refused() -> None:
    with pytest.raises(jobs.BadJob):
        jobs.check_payload("send_everything", {})
    with pytest.raises(ValueError):
        jobs.register(jobs.JobType("test_fetch", {"resource_id": "int"}))


def test_the_same_dedupe_key_gives_the_same_job_and_a_different_payload_conflicts(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    resource = uuid.uuid4()

    def put(payload: dict[str, Any]) -> uuid.UUID:
        with engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
            return jobs.enqueue(conn, workspace, "test_fetch", payload, dedupe_key="once")

    first = put({"resource_id": resource})
    assert put({"resource_id": str(resource)}) == first
    with pytest.raises(jobs.DuplicateJob):
        put({"resource_id": uuid.uuid4()})
    with live_db.admin() as su:
        assert su.execute("SELECT count(*) FROM jobs WHERE dedupe_key = 'once'").fetchone() == (1,)


def test_the_same_dedupe_key_for_another_ingestion_item_conflicts(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    with live_db.admin() as su:
        user = su.execute(
            "INSERT INTO users(username, password_hash) VALUES (%s, 'x') RETURNING id", (uuid.uuid4().hex,)
        )
        user_id = user.fetchone()[0]  # type: ignore[index]
        su.execute("INSERT INTO memberships VALUES (%s, %s, 'owner')", (workspace, user_id))
        ingestion = su.execute(
            "INSERT INTO ingestions(workspace_id, idempotency_key, payload_hash, raw_payload, created_by)"
            " VALUES (%s, 'k', %s, '{}', %s) RETURNING id",
            (workspace, "a" * 64, user_id),
        ).fetchone()[0]  # type: ignore[index]
        first, second = (
            su.execute(
                "INSERT INTO ingestion_items(workspace_id, ingestion_id, ordinal) VALUES (%s, %s, %s) RETURNING id",
                (workspace, ingestion, ordinal),
            ).fetchone()[0]  # type: ignore[index]
            for ordinal in (0, 1)
        )
    resource = uuid.uuid4()

    def put(item: uuid.UUID) -> uuid.UUID:
        with engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
            return jobs.enqueue(
                conn,
                workspace,
                "test_fetch",
                {"resource_id": resource},
                dedupe_key="item",
                ingestion_id=ingestion,
                item_id=item,
            )

    job_id = put(first)
    assert put(first) == job_id
    with pytest.raises(jobs.DuplicateJob):
        put(second)


@pytest.mark.parametrize("then", ["renew", "claim"])
def test_a_replayed_enqueue_holds_up_neither_a_heartbeat_nor_a_claim(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, then: str
) -> None:
    (job_id,) = queue(engine, workspace, dedupe_key_prefix="replay")
    job = taken(engine, workspace) if then == "renew" else None
    done: list[object] = []

    def act() -> None:
        done.append(jobs.renew(engine, job) if job is not None else jobs.claim(engine, workspace, TYPES))

    with engine.connect() as replaying, replaying.begin():  # the replay stays open, holding what it found
        replaying.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
        assert (
            jobs.enqueue(replaying, workspace, "test_fetch", {"resource_id": RESOURCE}, dedupe_key="replay-0") == job_id
        )
        thread = threading.Thread(target=act)
        thread.start()
        thread.join(5)
        assert not thread.is_alive(), "the replayed enqueue held it up"
    thread.join(10)
    assert len(done) == 1 and done[0] is not None
    if then == "claim":
        assert isinstance(done[0], jobs.Claimed) and done[0].id == job_id


def test_a_job_removed_between_the_insert_and_the_lookup_is_queued_again(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    (old,) = queue(engine, workspace, dedupe_key_prefix="kept")
    removed: list[bool] = []

    def cleanup(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if statement.lstrip().startswith("INSERT INTO jobs") and cursor.rowcount == 0 and not removed:
            with live_db.admin() as su:  # retention cleanup, between the conflict and the lookup
                su.execute("DELETE FROM jobs WHERE id = %s", (old,))
            removed.append(True)

    event.listen(engine, "after_cursor_execute", cleanup)
    try:
        with engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
            again = jobs.enqueue(conn, workspace, "test_fetch", {"resource_id": RESOURCE}, dedupe_key="kept-0")
    finally:
        event.remove(engine, "after_cursor_execute", cleanup)
    assert removed == [True]
    assert again != old
    assert row(live_db, again)["state"] == "queued"


def _hook_that_times_out(w: jobs.Writes, ws: uuid.UUID, payload: Any, code: str) -> None:
    w.execute(text("SET LOCAL statement_timeout = '10ms'"))
    w.execute(text("SELECT pg_sleep(1)"))  # cancelled: an error of the database that is no held row


jobs.register(jobs.JobType("test_hook_error", {}, when_failed=_hook_that_times_out))


def test_reaping_leaves_a_held_row_to_the_next_round_but_raises_any_other_database_error(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    """Only a row held past the lock timeout leaves a job to the next round: any other error of the database in the
    type's record of a last lease is raised, the job left running for the next try (T001 closing check)."""
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
        job_id = jobs.enqueue(conn, workspace, "test_hook_error", {}, dedupe_key=uuid.uuid4().hex, max_attempts=1)
    job = taken_as(engine, workspace, ["test_hook_error"])
    expire(live_db, job.id)
    try:
        with pytest.raises(OperationalError) as raised:
            jobs.reap(engine, workspace)
        assert getattr(raised.value.orig, "sqlstate", None) == "57014"  # query_canceled
        assert row(live_db, job_id)["state"] == "running"
    finally:  # no other test's reaping should meet it (re-check F2)
        with live_db.admin() as su:
            su.execute("UPDATE jobs SET state = 'cancelled', lease_token = NULL WHERE id = %s", (job_id,))


# T029 slice 4c-2: a job type whose own records say how its jobs end (`ends`), asked holding the job's row, so that
# whatever takes that row's lock before changing those records is ordered with the ending (ADR-036 point 6).
SAYS: dict[uuid.UUID, tuple[jobs.Verdict | None, LiveDatabase]] = {}
HELD_WHEN_ASKED: dict[uuid.UUID, bool] = {}


# T029 slice 4c-2b: how such a job ended, as the type's record (`ended`) is told: (its end, the job's state as the
# record's transaction sees it, whether the job's row was held). A job in FAILS_TO_RECORD has its record raise.
ENDED: dict[uuid.UUID, list[tuple[str, str, bool]]] = {}
FAILS_TO_RECORD: set[uuid.UUID] = set()


def _held_elsewhere(live_db: LiveDatabase, job_id: uuid.UUID) -> bool:
    """Whether another transaction holds the job's row: this one cannot take it at once."""
    with live_db.admin() as other:
        try:
            other.execute("SELECT 1 FROM jobs WHERE id = %s FOR NO KEY UPDATE NOWAIT", (job_id,))
        except psycopg.errors.LockNotAvailable:
            return True
    return False


def _records_say(w: jobs.Writes, ws: uuid.UUID, job_id: uuid.UUID, payload: Any) -> jobs.Verdict | None:
    verdict, live_db = SAYS[job_id]
    HELD_WHEN_ASKED[job_id] = _held_elsewhere(live_db, job_id)
    return verdict


def _records_end(w: jobs.Writes, ws: uuid.UUID, job_id: uuid.UUID, payload: Any, end: str) -> None:
    _, live_db = SAYS[job_id]
    state = w.execute(text("SELECT state FROM jobs WHERE id = :id"), {"id": job_id}).scalar_one()
    ENDED.setdefault(job_id, []).append((end, state, _held_elsewhere(live_db, job_id)))
    if job_id in FAILS_TO_RECORD:
        raise RuntimeError("the type's record of the end could not be written")


jobs.register(jobs.JobType("test_ends", {}, ends=_records_say, ended=_records_end))


def ending(
    engine: Engine, live_db: LiveDatabase, ws: uuid.UUID, verdict: jobs.Verdict | None, max_attempts: int
) -> jobs.Claimed:
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(ws)})
        jobs.enqueue(conn, ws, "test_ends", {}, dedupe_key=uuid.uuid4().hex, max_attempts=max_attempts)
    job = taken_as(engine, ws, ["test_ends"])
    SAYS[job.id] = (verdict, live_db)
    return job


@pytest.mark.parametrize(
    ("retryable", "attempts", "verdict", "expected"),
    [
        (True, 3, None, ("retry_wait", "boom")),
        (True, 3, jobs.Verdict("waiting"), ("retry_wait", "boom")),
        (True, 3, jobs.Verdict("succeeded"), ("succeeded", None)),
        (True, 3, jobs.Verdict("failed", "its_own"), ("failed", "its_own")),
        (True, 3, jobs.Verdict("failed"), ("failed", "boom")),
        (True, 3, jobs.Verdict("failed", "its_own", under_way=True), ("failed", "its_own")),
        (True, 1, None, ("failed", "boom")),
        (True, 1, jobs.Verdict("succeeded"), ("succeeded", None)),
        (True, 1, jobs.Verdict("failed", "its_own"), ("failed", "its_own")),
        (False, 3, None, ("failed", "boom")),
        (False, 3, jobs.Verdict("succeeded"), ("succeeded", None)),
        (False, 3, jobs.Verdict("failed", "its_own"), ("failed", "boom")),
    ],
    ids=[
        "retry",
        "retry waiting",
        "retry succeeded",
        "retry failed",
        "retry failed no code",
        "retry failed under way",
        "last retry",
        "last retry succeeded",
        "last retry failed",
        "fail",
        "fail succeeded",
        "fail failed",
    ],
)
def test_a_failure_written_back_ends_as_the_type_s_records_say_holding_the_job_s_row(
    retryable: bool, attempts: int, verdict: jobs.Verdict | None, expected: tuple[str, str | None], engine: Engine,
    live_db: LiveDatabase, workspace: uuid.UUID,
) -> None:  # fmt: skip
    """Succeeded ends the job succeeded, whatever failed; failed ends a retryable failure failed, on the last attempt
    too, with the records' code if they have one (R1-04, 4c-2a); a failure that is not retryable keeps its own code;
    nothing, or waiting, leaves the failure as it was."""
    job = ending(engine, live_db, workspace, verdict, max_attempts=attempts)
    assert jobs.fail(engine, job, "boom", retryable=retryable) == expected[0]
    found = row(live_db, job.id)
    assert (found["state"], found["error_code"]) == expected and HELD_WHEN_ASKED[job.id] is True
    end = expected[0]  # its type's record told of an end for good, holding the row, once the row says so (4c-2b)
    assert ENDED.get(job.id) == (None if end == "retry_wait" else [(end, end, True)])


@pytest.mark.parametrize(
    ("verdict", "expected"),
    [
        (None, ("failed", "lease_expired")),
        (jobs.Verdict("succeeded"), ("succeeded", None)),
        (jobs.Verdict("failed", "its_own"), ("failed", "its_own")),
        (jobs.Verdict("failed"), ("failed", "lease_expired")),
        (jobs.Verdict("waiting"), ("running", None)),
        (jobs.Verdict("failed", "its_own", under_way=True), ("running", None)),
        (jobs.Verdict("succeeded", under_way=True), ("succeeded", None)),
    ],
    ids=["nothing", "succeeded", "failed", "failed no code", "waiting", "failed under way", "succeeded under way"],
)
def test_reaping_a_last_lease_ends_as_the_type_s_records_say_holding_the_job_s_row(
    verdict: jobs.Verdict | None, expected: tuple[str, str | None], engine: Engine, live_db: LiveDatabase,
    workspace: uuid.UUID,
) -> None:  # fmt: skip
    """A job whose last lease passed ends as its type's records say; waiting, or a failure with something of the job
    still under way (R3-01, 4c-2a), leaves it running for the next round."""
    job = ending(engine, live_db, workspace, verdict, max_attempts=1)
    expire(live_db, job.id)
    reaped = jobs.reap(engine, workspace)
    found = row(live_db, job.id)
    assert (found["state"], found["error_code"]) == expected and HELD_WHEN_ASKED[job.id] is True
    assert (job.id in reaped) == (expected[0] != "running")
    end = expected[0]
    assert ENDED.get(job.id) == (None if end == "running" else [(end, end, True)])


def test_reaping_a_lease_with_attempts_left_does_not_ask_the_type_s_records(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    """With attempts left the job is claimable again at once; its next attempt reads the records itself."""
    job = ending(engine, live_db, workspace, jobs.Verdict("succeeded"), max_attempts=2)
    expire(live_db, job.id)
    assert jobs.reap(engine, workspace) == [job.id]
    found = row(live_db, job.id)
    assert (found["state"], found["error_code"]) == ("retry_wait", "lease_expired") and job.id not in HELD_WHEN_ASKED
    assert job.id not in ENDED


def test_reaping_a_last_lease_does_not_wait_for_a_row_held_elsewhere(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    """A job whose row another transaction holds (settling a record of it, say) is left to the next round, its type's
    records not asked; reaping does not wait for that row at all, not even for REAP_LOCK_TIMEOUT."""
    job = ending(engine, live_db, workspace, jobs.Verdict("succeeded"), max_attempts=1)
    expire(live_db, job.id)
    with live_db.admin() as holder, live_db.admin() as watcher:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR NO KEY UPDATE", (job.id,))
        thread, outcome = in_background(lambda: jobs.reap(engine, workspace))
        waited, deadline = False, time.monotonic() + 10
        try:
            while thread.is_alive() and time.monotonic() < deadline:
                seen = watcher.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))",
                    (holder.info.backend_pid,),
                ).fetchone()
                waited = waited or bool(seen and seen[0])
                time.sleep(0.01)
            ended_while_held = not thread.is_alive()
        finally:  # the row let go before the thread is joined: a reaping that waits for it ends (R1-03, 4c-2a)
            holder.rollback()
            thread.join(10)
    assert ended_while_held and outcome == [[]] and not waited and job.id not in HELD_WHEN_ASKED
    assert job.id not in ENDED
    assert jobs.reap(engine, workspace) == [job.id]
    assert row(live_db, job.id)["state"] == "succeeded" and HELD_WHEN_ASKED[job.id] is True
    assert ENDED[job.id] == [("succeeded", "succeeded", True)]


def test_a_job_completed_is_recorded_by_its_type_holding_the_job_s_row(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    """T029 slice 4c-2b: complete tells the type's record (`ended`) of the job's end, in its transaction, holding the
    job's row, once the row says succeeded."""
    job = ending(engine, live_db, workspace, None, max_attempts=3)
    jobs.complete(engine, job)
    assert row(live_db, job.id)["state"] == "succeeded"
    assert ENDED[job.id] == [("succeeded", "succeeded", True)]


@pytest.mark.parametrize("how", ["complete", "fail", "fail succeeded", "reap"])
def test_a_record_of_the_end_that_raises_rolls_the_end_back(
    how: str, engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    """T029 slice 4c-2b: the type's record of the end is written with the end or not at all: one that raises leaves the
    job running as it was, and the error reaches the caller (the reaper's next round tries again)."""
    verdict = jobs.Verdict("succeeded") if how == "fail succeeded" else None
    job = ending(engine, live_db, workspace, verdict, max_attempts=1)
    FAILS_TO_RECORD.add(job.id)
    if how == "reap":
        expire(live_db, job.id)
    try:
        with pytest.raises(RuntimeError, match="record of the end"):
            if how == "complete":
                jobs.complete(engine, job)
            elif how == "reap":
                jobs.reap(engine, workspace)
            else:
                jobs.fail(engine, job, "boom", retryable=False)
        found = row(live_db, job.id)
        assert (found["state"], found["error_code"]) == ("running", None) and len(ENDED[job.id]) == 1
    finally:  # no other test's reaping (a worker's cycle reaps every workspace) should meet it (re-check F2)
        FAILS_TO_RECORD.discard(job.id)
        with live_db.admin() as su:
            su.execute("UPDATE jobs SET state = 'cancelled', lease_token = NULL WHERE id = %s", (job.id,))


def test_a_job_whose_lease_was_lost_is_not_recorded_as_ended(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    """T029 slice 4c-2b: a write-back refused (LeaseLost) tells the type's record of nothing."""
    job = ending(engine, live_db, workspace, jobs.Verdict("succeeded"), max_attempts=1)
    expire(live_db, job.id)
    with pytest.raises(jobs.LeaseLost):
        jobs.complete(engine, job)
    with pytest.raises(jobs.LeaseLost):
        jobs.fail(engine, job, "boom", retryable=False)
    assert row(live_db, job.id)["state"] == "running" and job.id not in ENDED


def test_only_a_job_type_that_ends_by_its_records_records_how_its_jobs_ended() -> None:
    """T029 slice 4c-2b: `ended` is told how a job ended as its type's `ends` decided it."""

    def ended(*_: object) -> None:
        return None

    with pytest.raises(ValueError, match="ended only with ends"):
        jobs.register(jobs.JobType("test_ended_alone", {}, ended=ended))
    with pytest.raises(jobs.BadJob):
        jobs.check_payload("test_ended_alone", {})


# T007 slice 9, R5-F02, R6-F04: a failure that carries a write (worker.Fail's), written in the transaction that
# records the failure: its lease checked first, before the job's row is taken, as complete's write-back; before a
# type's records are read (`ends` reads it) and before its record of the failure (`when_failed` reads it too).
def _written(w: jobs.Writes, ws: uuid.UUID) -> int:
    """How many failures' writes the workspace has, read in the caller's transaction."""
    found = w.execute(
        text("SELECT count(*) FROM jobs WHERE workspace_id = :ws AND dedupe_key LIKE 'written-%'"), {"ws": ws}
    )
    return int(found.scalar_one())


def _written_or_not(w: jobs.Writes, ws: uuid.UUID, job_id: uuid.UUID, payload: Any) -> jobs.Verdict | None:
    """test_ends_written: the job done when what its failure decided is there (the failure's write), else as the
    failure says."""
    return jobs.Verdict("succeeded") if _written(w, ws) else None


def _failure_recorded(w: jobs.Writes, ws: uuid.UUID, payload: Any, code: str) -> None:
    """test_failed_written: its record of a failure for good, naming how many failures' writes it read."""
    jobs.enqueue(w, ws, "test_other", {}, dedupe_key=f"recorded-{_written(w, ws)}-{uuid.uuid4().hex}")


jobs.register(jobs.JobType("test_ends_written", {}, ends=_written_or_not))
jobs.register(jobs.JobType("test_failed_written", {}, when_failed=_failure_recorded))
FAILED_AS: dict[tuple[str, str], tuple[str, str | None]] = {  # (kind, how): its state and code, the lease held
    ("test_other", "for good"): ("failed", "boom"),
    ("test_other", "to be retried"): ("retry_wait", "boom"),
    ("test_ends_written", "for good"): ("succeeded", None),  # what its write says
    ("test_ends_written", "to be retried"): ("succeeded", None),
    ("test_failed_written", "for good"): ("failed", "boom"),
    ("test_failed_written", "to be retried"): ("retry_wait", "boom"),  # no record: not for good
}


@pytest.mark.parametrize("kind", ["test_other", "test_ends_written", "test_failed_written"])
@pytest.mark.parametrize("how", ["for good", "to be retried", "the lease gone", "the lease lost while writing"])
def test_a_failure_s_write_is_recorded_with_it_before_the_job_s_row_and_records_are_read(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, kind: str, how: str
) -> None:
    """A failure with a write (what the failure decided), for good or to be retried: the write runs before the job's
    row is taken, its lease checked first, in the transaction that records the failure; a type's `ends` reads it (here
    the job done when it is there), and so does its record of a failure for good (`when_failed`), which comes after
    it. A lease gone before the write, or lost while it ran, has nothing of it written."""
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
        jobs.enqueue(conn, workspace, kind, {}, dedupe_key=uuid.uuid4().hex)
    job = taken_as(engine, workspace, [kind])
    seen: list[bool] = []

    def write(w: jobs.Writes) -> None:
        held = _held_elsewhere(live_db, job.id)
        seen.append(held)
        jobs.enqueue(w, workspace, "test_other", {}, dedupe_key=f"written-{job.id}")
        if how == "the lease lost while writing" and not held:
            expire(live_db, job.id)

    if how == "the lease gone":
        expire(live_db, job.id)
    ended: tuple[str, str | None] = ("running", None)
    if how.startswith("the lease"):
        with pytest.raises(jobs.LeaseLost):
            jobs.fail(engine, job, "boom", retryable=False, write=write)
        written = 0
    else:
        ended, written = FAILED_AS[(kind, how)], 1
        assert jobs.fail(engine, job, "boom", retryable=how == "to be retried", write=write) == ended[0]
    found = row(live_db, job.id)
    assert (found["state"], found["error_code"]) == ended
    assert (count_key(live_db, f"written-{job.id}"), seen) == (written, [] if how == "the lease gone" else [False])
    with live_db.admin() as su:
        recorded = su.execute(  # its record names one failure's write: it came after the write
            "SELECT dedupe_key LIKE 'recorded-1-%%' FROM jobs"
            " WHERE workspace_id = %s AND dedupe_key LIKE 'recorded-%%'",
            (workspace,),
        ).fetchall()
    assert recorded == ([(True,)] if (kind, how) == ("test_failed_written", "for good") else [])


def done_or_waiting(live_db: LiveDatabase, holder_pid: int, thread: threading.Thread) -> None:
    """Returns once the thread is done or some session waits for a lock the holder has; fails after 10 s."""
    deadline = time.monotonic() + 10
    with live_db.admin() as su:
        while thread.is_alive():
            waiting = su.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))", (holder_pid,)
            ).fetchone()
            if waiting and waiting[0] > 0:
                return
            assert time.monotonic() < deadline, "neither done nor waiting"
            time.sleep(0.02)


@pytest.mark.parametrize("held", ["locked", "set cancelled"])
def test_a_job_queued_unless_its_key_is_taken_neither_locks_nor_waits_for_the_job_there(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, held: str
) -> None:
    """T007 slice 9, R6-F03, R7-F01: enqueue_unless_taken queues the job, its payload checked, when no job has its
    dedupe key; when one has (the same job, or another), it returns None, queues nothing and raises nothing, and neither
    locks nor waits for the job there: one held FOR UPDATE (as a cancel holds its save's jobs), or set cancelled and not
    committed yet (as a cancel then sets them; an insert that meets its key would wait for that commit), holds it up in
    no way."""
    key = f"free, {held}"  # one of its own: the database is the session's

    def put(payload: dict[str, Any]) -> uuid.UUID | None:
        with engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
            return jobs.enqueue_unless_taken(conn, workspace, "test_fetch", payload, dedupe_key=key)

    first = put({"resource_id": RESOURCE})
    assert first is not None
    assert row(live_db, first)["payload"] == {"resource_id": str(RESOURCE)}
    with pytest.raises(jobs.BadJob):
        put({"resource_id": RESOURCE, "body": 1})
    with live_db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (first,))
        if held == "set cancelled":
            holder.execute("UPDATE jobs SET state = 'cancelled', lease_token = NULL WHERE id = %s", (first,))
        holder_pid = holder.execute("SELECT pg_backend_pid()").fetchone()[0]  # type: ignore[index]
        thread, outcome = in_background(lambda: [put({"resource_id": RESOURCE}), put({"resource_id": uuid.uuid4()})])
        done_or_waiting(live_db, holder_pid, thread)
        assert not thread.is_alive(), "it waited for the job there"
    thread.join(10)
    assert outcome == [[None, None]]
    assert count_key(live_db, key) == 1


@pytest.mark.parametrize("called", ["in the transaction", "in a savepoint of it", "in a savepoint it then rolls back"])
def test_a_job_queued_by_another_transaction_between_the_read_and_the_insert_is_left_as_it_is(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID, called: str
) -> None:
    """T007 slice 9, R8-F01: enqueue_unless_taken reads the key and finds no job; before its insert, another
    transaction queues one with that key (another payload) and commits. The insert inserts nothing (ON CONFLICT DO
    NOTHING): the call returns None, raises nothing, and leaves the caller's transaction as it was: the jobs the caller
    queued in it before the call (and in the savepoint it called it in) are not committed by the call, nor taken back,
    and are there, as queued, once that transaction commits (closing check R8-C01, fix unit R1-F01); the savepoint is
    still the caller's to release or roll back, rolling it back takes back only what was queued in it (R2-F01); the job
    of the key is the other's, its payload as that one queued it."""
    key, theirs = f"raced {workspace}", uuid.uuid4()
    marks = [f"{key}, the caller's own", f"{key}, the caller's own, in its savepoint"]
    raced: list[uuid.UUID] = []

    def scoped(conn: Any) -> Any:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
        return conn

    def meanwhile(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if statement.lstrip().startswith("INSERT INTO jobs") and not raced:  # read, not inserted yet
            raced.append(theirs)  # once: the other's own insert passes here too
            with engine.begin() as other:
                payload = {"resource_id": theirs}
                raced.append(jobs.enqueue(scoped(other), workspace, "test_fetch", payload, dedupe_key=key))

    with engine.begin() as conn:
        payload = {"resource_id": RESOURCE}
        own = [jobs.enqueue(scoped(conn), workspace, "test_fetch", payload, dedupe_key=marks[0])]
        savepoint = None if called == "in the transaction" else conn.begin_nested()
        if savepoint is not None:
            own.append(jobs.enqueue(conn, workspace, "test_fetch", payload, dedupe_key=marks[1]))
        event.listen(engine, "before_cursor_execute", meanwhile)  # once the caller's own jobs are queued
        try:
            mine = jobs.enqueue_unless_taken(conn, workspace, "test_fetch", payload, dedupe_key=key)
        finally:
            event.remove(engine, "before_cursor_execute", meanwhile)
        if savepoint is not None:
            # still open, the caller's to end: released (or rolled back) here, it was not before
            assert savepoint.is_active and conn.get_nested_transaction() is savepoint, "the call ended the savepoint"
            if called == "in a savepoint it then rolls back":
                savepoint.rollback()
            else:
                savepoint.commit()
        # the caller's transaction still open: what it queued is not committed yet (seen from another connection)
        assert [count_key(live_db, mark) for mark in marks] == [0, 0], "the call committed the caller's transaction"
    assert mine is None
    assert len(raced) == 2
    assert count_key(live_db, key) == 1
    assert row(live_db, raced[1])["payload"] == {"resource_id": str(theirs)}
    kept = own[:1] if called == "in a savepoint it then rolls back" else own  # the savepoint's taken back with it
    queued = [1, 1 if called == "in a savepoint of it" else 0]
    assert [count_key(live_db, mark) for mark in marks] == queued, "the caller's own jobs are gone: rolled back"
    assert [row(live_db, job)["payload"] for job in kept] == [{"resource_id": str(RESOURCE)}] * len(kept)
