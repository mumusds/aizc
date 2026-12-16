"""The workspaces a worker cycle walks in the security tests (tests/conftest.py busy_workspaces)."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta

import pytest
from conftest import Account, LiveDatabase
from sqlalchemy import Engine

from app import jobs, worker
from app.db import create_db_engine

STEP = "walked_probe_step"  # a job type of these tests alone: no other test's handler takes it
UNTAKEN = "walked_probe_untaken"  # the earlier workspaces' jobs: no handler of any test takes them


def add_job(live_db: LiveDatabase, account: Account, state: str, kind: str = STEP) -> uuid.UUID:
    lease = state == "running"
    with live_db.admin() as su:
        row = su.execute(
            "INSERT INTO jobs(workspace_id, type, payload, dedupe_key, state, lease_token, lease_expires_at)"
            " VALUES (%s, %s, '{}'::jsonb, %s, %s, CASE WHEN %s THEN gen_random_uuid() END,"
            " CASE WHEN %s THEN clock_timestamp() + interval '1 hour' END) RETURNING id",
            (account.workspace_id, kind, uuid.uuid4().hex, state, lease, lease),
        ).fetchone()
    assert row
    return uuid.UUID(str(row[0]))


@pytest.fixture(scope="module")
def earlier(make_account: Callable[..., Account], live_db: LiveDatabase) -> Iterator[dict[str, Account]]:
    """Workspaces made before the tests below begin, each with one job in the state it is named by; ended afterwards,
    so that no later test's cycle walks them."""
    made = {}
    for state in ("succeeded", "cancelled", "blocked", "failed", "queued", "retry_wait", "running"):
        made[state] = make_account()
        add_job(live_db, made[state], state, UNTAKEN)
    yield made
    with live_db.admin() as su:
        su.execute(
            "UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL WHERE type = %s",
            (UNTAKEN,),
        )


@pytest.fixture
def engine(live_db: LiveDatabase) -> Iterator[Engine]:
    made = create_db_engine(live_db.app_url, pool_size=2)
    yield made
    made.dispose()


def walked() -> set[uuid.UUID]:
    return set(worker._workspaces(None))  # type: ignore[arg-type]  # the fixture's stand-in reads no engine


def test_an_earlier_workspace_is_walked_only_with_a_job_a_cycle_could_reap_or_claim(
    earlier: dict[str, Account],
) -> None:
    found = walked()
    kept = {state for state, account in earlier.items() if uuid.UUID(str(account.workspace_id)) in found}
    assert kept == {"queued", "retry_wait", "running"}


def test_this_test_s_workspace_is_walked_whatever_its_jobs(
    make_account: Callable[..., Account], live_db: LiveDatabase, earlier: dict[str, Account]
) -> None:
    empty, cancelled = make_account(), make_account()
    add_job(live_db, cancelled, "cancelled")
    add_job(live_db, earlier["succeeded"], "cancelled")  # an earlier workspace given a job by this test
    found = walked()
    for account in (empty, cancelled, earlier["succeeded"]):
        assert uuid.UUID(str(account.workspace_id)) in found
    assert uuid.UUID(str(earlier["failed"].workspace_id)) not in found


def test_a_cancelled_job_of_this_test_goes_through_the_real_claim_and_is_not_taken(
    make_account: Callable[..., Account], live_db: LiveDatabase, engine: Engine
) -> None:
    account = make_account()
    job = add_job(live_db, account, "cancelled")
    ran: list[uuid.UUID] = []

    def take(claimed: jobs.Claimed, _lost: threading.Event) -> worker.Done:
        ran.append(claimed.id)
        return worker.Done()

    handler = worker.Handler(take)
    assert uuid.UUID(str(account.workspace_id)) in walked()
    worker.cycle(engine, {STEP: handler}, timedelta(seconds=30))
    with live_db.admin() as su:
        row = su.execute("SELECT state, attempt FROM jobs WHERE id = %s", (job,)).fetchone()
    assert ran == [] and row == ("cancelled", 0)
