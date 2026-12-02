"""The jobs queue on a real PostgreSQL 17 as the runtime role (T019, docs/16 sections 2-3)."""

import threading
import time
import uuid
from collections import Counter
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from conftest import LiveDatabase
from sqlalchemy import Connection, Engine, text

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


def queue(engine: Engine, ws: uuid.UUID, count: int = 1, **options: Any) -> list[uuid.UUID]:
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(ws)})
        return [
            jobs.enqueue(conn, ws, "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key=uuid.uuid4().hex, **options)
            for _ in range(count)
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

    def work() -> None:
        start.wait()
        while (job := jobs.claim(engine, workspace, TYPES)) is not None:
            with lock:
                got[job.id] += 1

    workers = [threading.Thread(target=work) for _ in range(6)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(30)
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
        assert su.execute("SELECT lease_expires_at - updated_at FROM jobs WHERE id = %s", (job_id,)).fetchone() == (
            jobs.LEASE,
        )
    assert jobs.claim(engine, workspace, TYPES) is None


def test_a_claim_sees_only_its_own_workspace(engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
    queue(engine, new_workspace(live_db))
    assert jobs.claim(engine, workspace, TYPES) is None
    assert jobs.reap(engine, workspace) == []


def test_a_claim_leaves_jobs_of_types_the_worker_does_not_handle(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(workspace)})
        other = jobs.enqueue(conn, workspace, "test_other", {}, dedupe_key="other")
    assert jobs.claim(engine, workspace, TYPES) is None
    assert row(live_db, other)["state"] == "queued"
    assert taken_as(engine, workspace, ["test_other", "test_fetch"]).id == other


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

    def late_write(conn: Connection) -> None:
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


def test_a_completion_holding_its_row_wins_over_reaping(
    engine: Engine, live_db: LiveDatabase, workspace: uuid.UUID
) -> None:
    (job_id,) = queue(engine, workspace)
    job = jobs.claim(engine, workspace, TYPES, lease=timedelta(seconds=1))
    assert job is not None
    inside, release = threading.Event(), threading.Event()

    def slow_write(conn: Connection) -> None:
        inside.set()
        assert release.wait(10)

    completing = threading.Thread(target=jobs.complete, args=(engine, job, slow_write))
    completing.start()
    assert inside.wait(10)
    time.sleep(1.5)  # the lease runs out while the completion holds the row
    assert jobs.reap(engine, workspace) == []  # the locked row is skipped, not waited for
    release.set()
    completing.join(10)
    assert not completing.is_alive()
    assert row(live_db, job_id)["state"] == "succeeded"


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

    def next_stage(conn: Connection) -> None:
        jobs.enqueue(conn, workspace, "test_fetch", {"resource_id": uuid.uuid4(), "stage": "clean"}, dedupe_key="next")
        raise RuntimeError("the handler's write failed")

    with pytest.raises(RuntimeError):
        jobs.complete(engine, job, next_stage)
    assert row(live_db, job.id)["state"] == "running"
    with live_db.admin() as su:
        assert su.execute("SELECT count(*) FROM jobs WHERE dedupe_key = 'next'").fetchone() == (0,)

    jobs.complete(
        engine,
        job,
        lambda conn: jobs.enqueue(conn, workspace, "test_fetch", {"resource_id": uuid.uuid4()}, dedupe_key="next"),
    )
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


def test_error_codes_are_codes_not_messages(engine: Engine, workspace: uuid.UUID) -> None:
    queue(engine, workspace)
    job = taken(engine, workspace)
    with pytest.raises(ValueError):
        jobs.fail(engine, job, "connection refused at 10.0.0.5", retryable=True)
    with pytest.raises(ValueError):
        jobs.block(engine, job, "Waiting")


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
def test_a_payload_with_anything_but_declared_references_is_refused(payload: dict[str, Any]) -> None:
    with pytest.raises(jobs.BadJob):
        jobs.check_payload("test_fetch", payload)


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
