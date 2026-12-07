"""T029 slice 4b: a probe's attempt through the egress (ADR-036 point 6), before anything is sent.

In one transaction, in this order: the settings row (a remote entry), the job's row and its lease (`lease_lost`, no
run); a run of the job with a definite result (ProbeSettled, no run); the entry's version against the one confirmed
(`provider_changed`); the attempt's ceiling against what the user allowed less what the job's runs spent
(`max_cost_exhausted`), then the day's budget (`budget_exhausted`), waiting (`probe_waits`, no run) while a run of the
job still in flight holds part of it. The run is recorded with its job, and ends with its `probe_outcome`.
"""

import dataclasses
import hashlib
import json
import re
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from conftest import Account, LiveDatabase, build_database
from psycopg import sql
from psycopg.rows import dict_row
from sqlalchemy import Engine, text
from test_egress import VALID, cfg, settings
from test_egress_budget import budget
from test_egress_settlement import NOWHERE, add_entry
from test_outbound import Recorder

from app import jobs
from app.ai import egress, fingerprint, outbound, probe
from app.ai.egress import Blocked, Call, ProbeSettled
from app.ai.fake import Fake, Request
from app.config import AppConfig, HostModel
from app.db import create_db_engine

PRICED = {"input": 100, "output": 100}  # one attempt's ceiling: (4 + 16 + 1024) * 100 / 1e6 + 1 * 100 / 1e6 = 0.1045
CEILING = Decimal("0.1045")
TIMEOUT = 5.0


@pytest.fixture
def engine(live_config: AppConfig) -> Iterator[Engine]:
    engine = create_db_engine(live_config.database_url, pool_size=2)  # the runtime role, as the worker
    yield engine
    engine.dispose()


@pytest.fixture
def remote_allowed(live_db: LiveDatabase) -> Iterator[None]:
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO instance_settings(key, value) VALUES ('allow_remote_providers', 'true')"
            " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"
        )
    yield
    with live_db.admin() as su:
        su.execute("DELETE FROM instance_settings WHERE key = 'allow_remote_providers'")


def confirmed(live_db: LiveDatabase, entry: uuid.UUID) -> str:
    """The entry's version now, as getAISettings shows it."""
    with live_db.admin() as su, su.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            "SELECT location, role, provider_type, base_url AS stored_base_url,"  # noqa: S608  # constant SQL
            f" model_name, connector_id, {fingerprint.stored()} FROM provider_configs WHERE id = %s",
            (entry,),
        ).fetchone()
    assert row is not None
    return fingerprint.version(row)


def held_probe(engine: Engine, account: Account, entry: uuid.UUID, version: str, cents: int = 29) -> jobs.Claimed:
    """An ai_probe job for the entry, claimed: its lease is this attempt's."""
    payload = {
        "provider_config_id": str(entry), "provider_version": version, "max_cost_cents": cents,
        "requested_by": str(account.user_id),
    }  # fmt: skip
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(account.workspace_id)})
        jobs.enqueue(conn, account.workspace_id, probe.AI_PROBE, payload, dedupe_key=uuid.uuid4().hex)
    claimed = jobs.claim(engine, account.workspace_id, [probe.AI_PROBE])
    assert claimed is not None
    return claimed


def attempt(
    account: Account, entry: uuid.UUID, job: jobs.Claimed, role: str = "generation", timeout: float = TIMEOUT
) -> Call:
    held = egress.Probe(
        job.id, job.lease_token, str(job.payload["provider_version"]),
        Decimal(int(job.payload["max_cost_cents"])).scaleb(-2), timeout, role,
    )  # fmt: skip
    return Call(account.workspace_id, account.user_id, entry, (), "probe", "p1", probe.request(role), held)


def send(engine: Engine, config: AppConfig, call: Call, *, fake: Fake, timeout: float = TIMEOUT) -> None:
    """An attempt sent as the worker sends it: within its probe's time limit."""
    egress.send(engine, config, call, timeout=timeout, fake=fake)


def job_runs(live_db: LiveDatabase, job: jobs.Claimed) -> list[tuple[str, Decimal, dict[str, Any]]]:
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT state, reserved_cost, result FROM ai_runs WHERE job_id = %s ORDER BY created_at, id", (job.id,)
        ).fetchall()
    return [(state, reserved, {k: v for k, v in result.items() if k not in ("model", "prices", *STAMPS)})
            for state, reserved, result in rows]  # fmt: skip


STAMPS = ("call_timeout", "checked_at")  # what job_runs leaves out; `stamps` gives them


def stamps(live_db: LiveDatabase, job: jobs.Claimed) -> list[tuple[str | None, Any, bool]]:
    """Each run's probe_outcome, call_timeout, and whether checked_at is a time no earlier than the run's created_at."""
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT result, created_at FROM ai_runs WHERE job_id = %s ORDER BY created_at, id", (job.id,)
        ).fetchall()
    return [
        (result.get("probe_outcome"), result.get("call_timeout"),
         "checked_at" in result and datetime.fromisoformat(result["checked_at"]) >= created)
        for result, created in rows
    ]  # fmt: skip


def earlier_run(
    live_db: LiveDatabase, account: Account, entry: uuid.UUID, job: jobs.Claimed | None, state: str, *,
    reserved: str = "0", actual: str | None = None, result: dict[str, Any] | None = None, age: int = 0,
) -> uuid.UUID:  # fmt: skip
    """A run recorded `age` seconds ago, of the job (or of no job); returns its id."""
    with live_db.admin() as su:
        made = su.execute(
            "INSERT INTO ai_runs(workspace_id, job_id, provider_config_id, purpose, input_hash, prompt_version,"
            " model_version, state, result, reserved_cost, actual_cost, created_at)"
            " VALUES (%s, %s, %s, 'probe', repeat('0', 64), 'p1', 'm', %s, %s, %s, %s,"
            " now() - make_interval(secs => %s)) RETURNING id",
            (account.workspace_id, None if job is None else job.id, entry, state, json.dumps(result or {}),
             reserved, actual, age),
        ).fetchone()  # fmt: skip
    assert made is not None
    return uuid.UUID(str(made[0]))


def in_flight(live_db: LiveDatabase, account: Account, entry: uuid.UUID, job: jobs.Claimed) -> uuid.UUID:
    """An earlier attempt's run, in flight: reserved at its ceiling, $0.1045, with no result yet (R3-03)."""
    return earlier_run(live_db, account, entry, job, "running", reserved=str(CEILING))


def ends(live_db: LiveDatabase, run: uuid.UUID, state: str, result: dict[str, Any], actual: str | None = None) -> None:
    """That run ends now: its state, result and, if given, what it cost."""
    with live_db.admin() as su:
        su.execute(
            "UPDATE ai_runs SET state = %s, result = %s, actual_cost = COALESCE(%s, actual_cost) WHERE id = %s",
            (state, json.dumps(result), actual, run),
        )


@pytest.fixture
def remote(
    engine: Engine,
    live_db: LiveDatabase,
    make_account: Callable[..., Account],
    remote_allowed: None,
) -> Iterator[tuple[Account, uuid.UUID, jobs.Claimed]]:
    """A workspace with AI on and a remote fake entry at PRICED, and a probe of it held, confirmed, allowing $0.29."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICED)
    yield account, entry, held_probe(engine, account, entry, confirmed(live_db, entry))


def test_an_attempt_is_recorded_with_its_job_reserves_its_ceiling_and_ends_ok(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: tuple[Account, uuid.UUID, jobs.Claimed]
) -> None:
    account, entry, job = remote
    fake = Fake()
    send(engine, live_config, attempt(account, entry, job), fake=fake)
    assert fake.calls == [(entry, "probe")]
    assert job_runs(live_db, job) == [("succeeded", CEILING, {"status": 200, "probe_outcome": "ok"})]


@pytest.mark.parametrize(
    ("model", "state", "outcome"),
    [("fake-down", "failed", "none"), ("fake-lost", "unknown", "none")],
)
def test_an_attempt_the_model_did_not_answer_ends_none(
    model: str, state: str, outcome: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    make_account: Callable[..., Account], remote_allowed: None,
) -> None:  # fmt: skip
    """A 5xx and a reply lost after the request was written say nothing of the entry (ADR-036 point 6)."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICED, model=model)
    job = held_probe(engine, account, entry, confirmed(live_db, entry))
    with pytest.raises(Blocked):
        send(engine, live_config, attempt(account, entry, job), fake=Fake())
    ((ended, _, result),) = job_runs(live_db, job)
    assert (ended, result["probe_outcome"]) == (state, outcome)
    assert stamps(live_db, job) == [("none", TIMEOUT, False)]  # not definite: not dated


@pytest.mark.parametrize(
    ("change", "reason", "outcome"),
    [
        ("UPDATE provider_configs SET enabled = false WHERE id = %s", "entry_disabled", "failed"),
        (
            "UPDATE ai_settings SET remote_content_policy = 'disabled' WHERE workspace_id = (SELECT workspace_id"
            " FROM provider_configs WHERE id = %s)",
            "workspace_remote_disabled",
            "failed",
        ),
        ("UPDATE provider_configs SET model_name = 'other' WHERE id = %s", "provider_changed", "none"),
        (
            'UPDATE provider_configs SET enabled = false, capabilities = \'{"prices": {"input": 100, "output": 101}}\''
            " WHERE id = %s",
            "provider_changed",
            "none",
        ),
    ],
    ids=["entry off", "workspace remote off", "another model", "off and repriced"],
)
def test_a_refused_attempt_is_recorded_failed_or_none_as_it_concerns_the_entry(
    change: str, reason: str, outcome: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    remote: tuple[Account, uuid.UUID, jobs.Claimed],
) -> None:  # fmt: skip
    """The entry's or the workspace's settings refusing it say the entry cannot be probed (`failed`); another version
    than the one confirmed is `provider_changed`, whatever else holds, and says nothing of the entry (`none`)."""
    account, entry, job = remote
    with live_db.admin() as su:
        su.execute(change, (entry,))
    fake = Fake()
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job), fake=fake)
    assert refused.value.reason == reason and fake.calls == []
    assert job_runs(live_db, job) == [("failed", Decimal(0), {"error": reason, "probe_outcome": outcome})]


@pytest.mark.parametrize("earlier", [None, "none", "ok"])
def test_an_entry_gone_is_provider_changed_and_records_nothing(
    earlier: str | None, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    remote: tuple[Account, uuid.UUID, jobs.Claimed],
) -> None:  # fmt: skip
    """Unless a run of the job already has a definite result: the runs outlive the entry, and decide first."""
    account, entry, job = remote
    if earlier is not None:
        state = "succeeded" if earlier == "ok" else "failed"
        earlier_run(live_db, account, entry, job, state, result={"probe_outcome": earlier})
    with live_db.admin() as su:
        su.execute("DELETE FROM provider_configs WHERE id = %s", (entry,))
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job), fake=Fake())
    assert refused.value.reason == ("probe_ok" if earlier == "ok" else "provider_changed")
    assert len(job_runs(live_db, job)) == (0 if earlier is None else 1)


@pytest.mark.parametrize("lost", ["ran out", "taken over", "ended", "cancelled"])
def test_an_attempt_whose_lease_is_gone_records_nothing(
    lost: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    remote: tuple[Account, uuid.UUID, jobs.Claimed],
) -> None:  # fmt: skip
    account, entry, job = remote
    change = {
        "ran out": "lease_expires_at = now() - interval '1 second'",
        "taken over": "lease_token = gen_random_uuid()",
        "ended": "state = 'failed', lease_token = NULL, lease_expires_at = NULL",
        "cancelled": "state = 'cancelled'",  # its lease left as it was
    }[lost]
    with live_db.admin() as su:
        su.execute(f"UPDATE jobs SET {change} WHERE id = %s", (job.id,))  # noqa: S608  # constants above
    fake = Fake()
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job), fake=fake)
    assert refused.value.reason == "lease_lost" and fake.calls == [] and job_runs(live_db, job) == []


@pytest.fixture
def later(live_config: AppConfig, live_db: LiveDatabase, engine: Engine) -> Iterator[Engine]:
    """The runtime role on a clock the test moves (R4-02): schema `later` holds clock_timestamp() and
    statement_timestamp(), PostgreSQL's plus the interval in later.shift (none: 0), and the engine given puts it
    before pg_catalog. now(), the transaction's start, is left as it is."""
    with engine.connect() as conn:
        runtime = conn.execute(text("SELECT current_user")).scalar_one()
    with live_db.admin() as su:
        su.execute("DROP SCHEMA IF EXISTS later CASCADE")
        su.execute("CREATE SCHEMA later")
        su.execute("CREATE TABLE later.shift (by interval NOT NULL)")
        for name, volatility in (("clock_timestamp", "VOLATILE"), ("statement_timestamp", "STABLE")):
            su.execute(
                sql.SQL(
                    "CREATE FUNCTION later.{name}() RETURNS timestamptz LANGUAGE sql {volatility}"
                    " AS $$ SELECT pg_catalog.{name}() + COALESCE((SELECT max(by) FROM later.shift), interval '0') $$"
                ).format(name=sql.Identifier(name), volatility=sql.SQL(volatility))
            )
        su.execute(sql.SQL("GRANT USAGE ON SCHEMA later TO {}").format(sql.Identifier(runtime)))
        su.execute(sql.SQL("GRANT SELECT ON later.shift TO {}").format(sql.Identifier(runtime)))
    shifted = create_db_engine(
        live_config.database_url, pool_size=2, connect_args={"options": "-c search_path=later,pg_catalog,public"}
    )
    yield shifted
    shifted.dispose()
    with live_db.admin() as su:
        su.execute("DROP SCHEMA later CASCADE")


def test_the_lease_is_checked_after_waiting_for_the_job_s_row(
    later: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: tuple[Account, uuid.UUID, jobs.Claimed]
) -> None:
    """The lease runs out while the attempt waits for the job's row, held and not changed (R3-02): the attempt sees it
    gone, by the time after its wait (its transaction began before). The holder writes nothing, so no check made in
    the locking statement is made again once the row is let go. The lease is the claim's, 90 seconds; only the
    attempt's clock is moved past it, once the attempt waits (R4-02)."""
    account, entry, job = remote
    outcome: list[str] = []

    def trying() -> None:
        try:
            send(later, live_config, attempt(account, entry, job), fake=Fake())
            outcome.append("sent")
        except Blocked as exc:
            outcome.append(exc.reason)

    racing = threading.Thread(target=trying)
    with live_db.admin() as holder, live_db.admin() as watcher:
        holder.execute("BEGIN")
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (job.id,))
        racing.start()
        deadline = time.monotonic() + 10
        while True:  # the attempt, waiting for the job's row
            waiting = watcher.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))"
                " AND wait_event_type = 'Lock' AND position('FROM jobs' in query) > 0"
                " AND position('FOR UPDATE' in query) > 0",
                (holder.info.backend_pid,),
            ).fetchone()
            if waiting and waiting[0] > 0:
                break
            assert time.monotonic() < deadline, "the attempt did not wait for the job's row"
            time.sleep(0.02)
        live = watcher.execute("SELECT lease_expires_at > clock_timestamp() FROM jobs WHERE id = %s", (job.id,))
        assert live.fetchone() == (True,), "the lease ran out before the attempt waited"
        watcher.execute(  # the attempt's clock, a minute past the lease
            "INSERT INTO later.shift(by) SELECT lease_expires_at - clock_timestamp() + interval '1 minute'"
            " FROM jobs WHERE id = %s",
            (job.id,),
        )
        holder.execute("COMMIT")  # let go, unchanged
    racing.join(10)
    assert not racing.is_alive()
    assert outcome == ["lease_lost"] and job_runs(live_db, job) == []
    with live_db.admin() as su:  # on PostgreSQL's own clock, the lease still holds
        assert su.execute(
            "SELECT lease_expires_at > clock_timestamp() FROM jobs WHERE id = %s", (job.id,)
        ).fetchone() == (True,)


def test_the_lease_holds_on_a_clock_moved_short_of_it(
    later: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: tuple[Account, uuid.UUID, jobs.Claimed]
) -> None:
    """The moved clock, a minute short of the lease: the same attempt goes (what the test above moves is the lease's
    clock, not something else that refuses it)."""
    account, entry, job = remote
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO later.shift(by) SELECT lease_expires_at - clock_timestamp() - interval '1 minute'"
            " FROM jobs WHERE id = %s",
            (job.id,),
        )
    fake = Fake()
    send(later, live_config, attempt(account, entry, job), fake=fake)
    assert fake.calls == [(entry, "probe")]


def test_an_attempt_waits_for_a_last_hop_holding_the_job_s_row(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: tuple[Account, uuid.UUID, jobs.Claimed]
) -> None:
    """The last hop holds the job's row FOR SHARE until its request is written (ADR-036 point 6): an attempt takes it
    FOR UPDATE, so it waits."""
    account, entry, job = remote
    fake = Fake()
    racing = threading.Thread(target=lambda: send(engine, live_config, attempt(account, entry, job), fake=fake))
    with live_db.admin() as holder, live_db.admin() as watcher:
        holder.execute("BEGIN")
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR SHARE", (job.id,))
        racing.start()
        deadline = time.monotonic() + 10
        while True:
            waiting = watcher.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))",
                (holder.info.backend_pid,),
            ).fetchone()
            if waiting and waiting[0] > 0:
                break
            assert time.monotonic() < deadline, "the attempt did not wait for the job's row"
            time.sleep(0.02)
        assert fake.calls == []
        # and it holds the settings row by then: it took it first, as every probe's reservation does (R2-03)
        with pytest.raises(psycopg.errors.LockNotAvailable):
            watcher.execute(
                "SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR NO KEY UPDATE NOWAIT", (account.workspace_id,)
            )
        holder.execute("COMMIT")
    racing.join(10)
    assert fake.calls == [(entry, "probe")]


@pytest.mark.parametrize(
    ("earlier", "settled"),
    [
        (("succeeded", {"probe_outcome": "ok", "status": 200}), ("probe_ok", None)),
        (
            ("failed", {"probe_outcome": "failed", "error": "http_status", "status": 404}),
            ("probe_failed", "http_status"),
        ),
    ],
    ids=["ok", "failed"],
)
def test_a_job_with_a_definite_result_sends_and_records_nothing(
    earlier: tuple[str, dict[str, Any]], settled: tuple[str, str | None], engine: Engine, live_config: AppConfig,
    live_db: LiveDatabase, remote: tuple[Account, uuid.UUID, jobs.Claimed],
) -> None:  # fmt: skip
    """An attempt whose run was settled after its worker lost the job (or ended before writing the job back) decides
    the job: the next attempt does not pay again (ADR-036 point 6)."""
    account, entry, job = remote
    earlier_run(live_db, account, entry, job, "failed", result={"probe_outcome": "none", "error": "timed_out"})
    earlier_run(live_db, account, entry, job, earlier[0], result=earlier[1])
    fake = Fake()
    with pytest.raises(ProbeSettled) as decided:
        send(engine, live_config, attempt(account, entry, job), fake=fake)
    assert (decided.value.reason, decided.value.error) == settled
    assert fake.calls == [] and len(job_runs(live_db, job)) == 2


@pytest.mark.parametrize(
    ("earlier", "reason"),
    [
        (("succeeded", "0", "0.19"), "max_cost_exhausted"),  # 0.29 - 0.19 = 0.10 < 0.1045
        (("unknown", "0.19", None), "max_cost_exhausted"),  # not known: counted at what it reserved
        (("failed", "0", "0.1855"), None),  # 0.29 - 0.1855 = 0.1045: the ceiling fits exactly
        (("failed", "0.19", "0.005"), None),  # settled under what it reserved: 0.29 - 0.005, not less 0.19 too (R5-02)
        (("running", "0.19", None), "probe_waits"),  # still in flight: waited for, nothing recorded
        (("reserved", "0.19", None), "probe_waits"),  # reserved, not yet written: in flight too
        (("running", "0.19", None, 66), "max_cost_exhausted"),  # past its time limit (5 s) and the grace (60 s)
    ],
    ids=["settled", "unknown", "exactly", "settled under", "in flight", "reserved", "past the grace"],
)
def test_an_attempt_fits_what_the_user_allowed_less_what_the_job_spent(
    earlier: tuple[Any, ...], reason: str | None, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    remote: tuple[Account, uuid.UUID, jobs.Claimed],
) -> None:  # fmt: skip
    account, entry, job = remote
    state, reserved, actual, *age = earlier
    earlier_run(live_db, account, entry, job, state, reserved=reserved, actual=actual,
                result={"probe_outcome": "none"} if state not in ("running", "reserved") else {},
                age=age[0] if age else 0)  # fmt: skip
    fake = Fake()
    if reason is None:
        send(engine, live_config, attempt(account, entry, job), fake=fake)
        assert len(fake.calls) == 1
        return
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job), fake=fake)
    assert refused.value.reason == reason and fake.calls == []
    recorded = job_runs(live_db, job)[1:]
    assert recorded == ([] if reason == "probe_waits" else
                        [("failed", Decimal(0), {"error": reason, "probe_outcome": "none"})])  # fmt: skip


def test_what_the_job_spent_is_the_sum_of_its_attempts(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """R4-01: two attempts whose replies were lost hold what they reserved, 0.1045 each; $0.29 less both is 0.081,
    short of a third. Less only the dearest (0.1855) the third would go."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICED, model="fake-lost")
    job = held_probe(engine, account, entry, confirmed(live_db, entry))
    fake = Fake()
    for _ in range(2):
        with pytest.raises(Blocked) as lost:
            send(engine, live_config, attempt(account, entry, job), fake=fake)
        assert lost.value.reason != "max_cost_exhausted"
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job), fake=fake)
    assert refused.value.reason == "max_cost_exhausted"
    assert fake.calls == [(entry, "probe")] * 2
    assert [(state, reserved) for state, reserved, _ in job_runs(live_db, job)] == [
        ("unknown", CEILING), ("unknown", CEILING), ("failed", Decimal(0)),
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("day", "in_flight", "reason"),
    [
        ("spent", False, "budget_exhausted"),
        ("spent", True, "probe_waits"),
        ("unknown", True, "spend_unknown"),  # not a shortfall: not waited for
    ],
)
def test_an_attempt_fits_the_day_s_budget_after_what_the_user_allowed(
    day: str, in_flight: bool, reason: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    remote: tuple[Account, uuid.UUID, jobs.Claimed],
) -> None:  # fmt: skip
    """The day spent 0.10 of a 0.20 budget on another run: 0.1045 does not fit. A run of the job still in flight
    (reserving nothing) is waited for all the same. A run of the day whose cost is not known is not waited for."""
    account, entry, job = remote
    if day == "spent":
        budget(live_db, account, "0.20")
        earlier_run(live_db, account, entry, None, "succeeded", actual="0.10")
    else:
        budget(live_db, account, "1.00")
        earlier_run(live_db, account, entry, None, "running", result={"ceiling_unknown": True})
    if in_flight:
        earlier_run(live_db, account, entry, job, "running")
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job), fake=Fake())
    assert refused.value.reason == reason


def test_a_remote_attempt_whose_ceiling_would_not_bound_it_is_refused(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: tuple[Account, uuid.UUID, jobs.Claimed]
) -> None:
    """An attempt that does not say the most tokens it may write has no ceiling to hold it to (ADR-036 point 3)."""
    account, entry, job = remote
    asked = attempt(account, entry, job)
    unbounded = dataclasses.replace(asked, payload={"messages": asked.payload["messages"]})
    fake = Fake()
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, unbounded, fake=fake)
    assert refused.value.reason == "bad_payload" and fake.calls == []
    assert job_runs(live_db, job) == [("failed", Decimal(0), {"error": "bad_payload", "probe_outcome": "none"})]
    send(engine, live_config, asked, fake=fake)  # the request's fault, not the entry's: the job goes on
    assert fake.calls == [(entry, "probe")]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (None, "role_changed"),
        ("UPDATE provider_configs SET enabled = false WHERE id = %s", "entry_disabled"),
        ("UPDATE provider_configs SET model_name = 'other' WHERE id = %s", "provider_changed"),
    ],
    ids=["the confirmed entry", "entry off", "another version"],
)
def test_an_attempt_whose_request_was_made_for_another_role_is_not_sent(
    change: str | None, reason: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    remote: tuple[Account, uuid.UUID, jobs.Claimed],
) -> None:  # fmt: skip
    """R1-03: the attempt says the role its request was made for (embedding), read while the entry was changed; the
    entry is the confirmed generation entry: nothing is sent, the run says role_changed and none. A refusal on the
    entry, or another version, says what it says whatever the role."""
    account, entry, job = remote
    if change is not None:
        with live_db.admin() as su:
            su.execute(change, (entry,))
    asked = attempt(account, entry, job)
    assert asked.probe is not None
    misread = dataclasses.replace(asked, probe=dataclasses.replace(asked.probe, role="embedding"))
    fake = Fake()
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, misread, fake=fake)
    assert refused.value.reason == reason and fake.calls == []
    outcome = "failed" if reason == "entry_disabled" else "none"
    assert job_runs(live_db, job) == [("failed", Decimal(0), {"error": reason, "probe_outcome": outcome})]


def test_an_attempt_runs_within_its_probe_s_time_limit(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: tuple[Account, uuid.UUID, jobs.Claimed]
) -> None:
    """The grace a later attempt allows a run in flight is counted from the probe's time limit, so its calls keep it."""
    account, entry, job = remote
    with pytest.raises(ValueError, match="time limit"):
        send(engine, live_config, attempt(account, entry, job), fake=Fake(), timeout=TIMEOUT + 1)
    assert job_runs(live_db, job) == []


def test_a_host_attempt_checks_neither_what_was_allowed_nor_the_budget(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account]
) -> None:
    """A host entry's attempts cost nothing: max_cost 0 is enough, and nothing is reserved."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "0")
    entry = add_entry(live_db, account, "host", NOWHERE, role="embedding")
    config = cfg(live_config, HostModel(base_url=NOWHERE, provider_type="fake", role="embedding", model_name="fake-m"))
    job = held_probe(engine, account, entry, confirmed(live_db, entry), cents=0)
    send(engine, config, attempt(account, entry, job, "embedding"), fake=Fake())
    assert job_runs(live_db, job) == [("succeeded", Decimal(0), {"status": 200, "probe_outcome": "ok"})]


@pytest.mark.parametrize(
    ("state", "result", "outcome"),
    [
        ("succeeded", {"status": 200}, "ok"),
        ("failed", {"error": "http_status", "status": 404}, "failed"),
        ("failed", {"error": "http_status", "status": 503}, "none"),
        ("failed", {"error": "http_status", "status": 400}, "failed"),
        ("failed", {"error": "http_status", "status": 499}, "failed"),
        ("failed", {"error": "http_status", "status": 500}, "none"),
        ("failed", {"error": "http_status", "status": 302}, "none"),
        ("succeeded", {"probe_outcome": "none"}, "ok"),
        ("failed", {"error": "bad_reply", "status": 200}, "failed"),
        ("failed", {"error": "key_unreadable"}, "failed"),
        ("failed", {"error": "timed_out"}, "none"),
        ("failed", {"error": "day_changed"}, "none"),
        ("unknown", {"error": "reply_too_large"}, "none"),
    ],
)
def test_a_run_s_probe_outcome(state: str, result: dict[str, Any], outcome: str) -> None:
    assert egress.probe_outcome(state, result) == outcome


# ADR-036 point 6: the entry's own failures, and the refusals of this attempt only (or of the egress's own checks).
ON_THE_ENTRY = [
    "bad_reply", "bad_url", "insecure_transport", "key_unreadable", "address_not_allowed",
    "entry_disabled", "workspace_ai_disabled", "workspace_remote_disabled", "instance_remote_disabled",
    "location_not_allowed", "not_a_direct_target", "host_model_not_configured", "fake_unavailable", "price_unknown",
]  # fmt: skip
OF_THIS_ATTEMPT = [
    "lease_lost", "day_changed", "price_changed", "max_cost_exhausted", "budget_exhausted", "spend_unknown",
    "timed_out", "provider_changed", "entry_changed", "call_changed", "interrupted", "reply_too_large", "role_changed",
    "unresolvable", "bad_header", "bad_payload",
]  # fmt: skip


@pytest.mark.parametrize("error", ON_THE_ENTRY + OF_THIS_ATTEMPT)
def test_a_failed_run_s_probe_outcome_by_its_error(error: str) -> None:
    expected = "failed" if error in ON_THE_ENTRY else "none"
    assert egress.probe_outcome("failed", {"error": error}) == expected
    assert egress.probe_outcome("unknown", {"error": error}) == "none"


class Peeking(Fake):
    """A fake that looks at the job's runs when it answers: the request written, its reply not yet read."""

    def __init__(self, look: Callable[[], Any]) -> None:
        super().__init__()
        self.look = look
        self.seen: Any = None

    def answer(self, request: Any) -> Any:
        self.seen = self.look()
        return super().answer(request)


def test_each_run_of_a_probe_says_how_it_ended_its_time_limit_and_when_a_definite_result_came(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: tuple[Account, uuid.UUID, jobs.Claimed]
) -> None:
    """`none` while in flight, then how it ended; dated (checked_at, the database's time) only when definite."""
    account, entry, job = remote
    fake = Peeking(lambda: stamps(live_db, job))
    send(engine, live_config, attempt(account, entry, job), fake=fake)
    assert fake.seen == [("none", TIMEOUT, False)]
    assert stamps(live_db, job) == [("ok", TIMEOUT, True)]
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET enabled = false WHERE id = %s", (entry,))
    another = held_probe(engine, account, entry, confirmed(live_db, entry))
    with pytest.raises(Blocked):
        send(engine, live_config, attempt(account, entry, another), fake=fake)
    assert stamps(live_db, another) == [("failed", TIMEOUT, True)]


def test_a_refusal_that_is_not_definite_is_not_dated(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: tuple[Account, uuid.UUID, jobs.Claimed]
) -> None:
    account, entry, job = remote
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET model_name = 'other' WHERE id = %s", (entry,))
    with pytest.raises(Blocked):
        send(engine, live_config, attempt(account, entry, job), fake=Fake())
    assert stamps(live_db, job) == [("none", TIMEOUT, False)]


@pytest.mark.parametrize(("age", "reason"), [(100, "probe_waits"), (181, "max_cost_exhausted")])
def test_a_run_in_flight_is_waited_for_by_its_own_time_limit(
    age: int, reason: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    remote: tuple[Account, uuid.UUID, jobs.Claimed],
) -> None:  # fmt: skip
    """An earlier attempt allowed 120 seconds: it is in flight for 180, whatever this attempt's own limit (5)."""
    account, entry, job = remote
    earlier_run(live_db, account, entry, job, "running", reserved="0.19", result={"probe_outcome": "none",
                "call_timeout": 120}, age=age)  # fmt: skip
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job), fake=Fake())
    assert refused.value.reason == reason


@pytest.mark.parametrize(("age", "reason"), [(75, "probe_waits"), (105, "max_cost_exhausted")])
def test_a_run_in_flight_with_no_time_limit_of_its_own_is_waited_for_by_this_attempt_s(
    age: int, reason: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    remote: tuple[Account, uuid.UUID, jobs.Claimed],
) -> None:  # fmt: skip
    """This attempt allows 30 seconds: a run that does not say its own is in flight for 30 and the grace (60), so at
    75 seconds it is waited for (the grace alone would not), and at 105 it is not. Each age is 15 seconds or more
    from either bound, so a slow test does not cross one (R5-03)."""
    account, entry, job = remote
    earlier_run(live_db, account, entry, job, "running", reserved="0.19", result={"probe_outcome": "none"}, age=age)
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job, timeout=30.0), fake=Fake(), timeout=30.0)
    assert refused.value.reason == reason


@pytest.mark.parametrize(("outcome", "reason"), [("none", "max_cost_exhausted"), ("ok", "probe_ok")])
def test_runs_settled_far_over_their_ceilings_still_add_up(
    outcome: str, reason: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    remote: tuple[Account, uuid.UUID, jobs.Claimed],
) -> None:  # fmt: skip
    """Two runs a provider charged 9e131071 each: their sum would overflow numeric; what it decides does not."""
    account, entry, job = remote
    earlier_run(live_db, account, entry, job, "failed", actual="9e131071", result={"probe_outcome": "none"})
    earlier_run(live_db, account, entry, job, "succeeded" if outcome == "ok" else "failed", actual="9e131071",
                result={"probe_outcome": outcome})  # fmt: skip
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job), fake=Fake())
    assert refused.value.reason == reason


def test_a_stored_value_written_around_the_api_is_never_read_in_full(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: tuple[Account, uuid.UUID, jobs.Claimed],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """A key_mac or a price of 100,000 characters reaches the decision as its SHA-256, told apart from another."""
    account, entry, job = remote
    huge = "k" * 100_000
    with live_db.admin() as su:
        su.execute(
            "UPDATE provider_configs SET capabilities = jsonb_build_object('key_mac', %s::text,"
            " 'prices', jsonb_build_object('input', %s::text, 'output', 100)) WHERE id = %s",
            (huge, huge, entry),
        )
    seen: list[Any] = []
    deciding = egress._decision

    def decision(*args: Any, **kwargs: Any) -> Any:
        entry_row, reason = deciding(*args, **kwargs)
        seen.append(entry_row)
        return entry_row, reason

    monkeypatch.setattr(egress, "_decision", decision)
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job), fake=Fake())
    assert refused.value.reason == "provider_changed"  # another key and price than the one confirmed
    digest = hashlib.sha256(huge.encode()).hexdigest()
    (row,) = seen
    assert row.key_digest == {"sha256": digest}
    assert row.input_price_stored == {"sha256": hashlib.sha256(json.dumps(huge).encode()).hexdigest()}
    assert row.output_price_stored == "100"


# What main (37a819d, before this slice) gave these entries as version: the same entries must keep it, so a
# confirmation made before an upgrade still holds (closing check of round 5: none read as {"sha256": null} did not).
MAIN_VERSIONS = {
    "remote, no key": "52ecb5316df8c79c45439c998af04bd15415a37c73dbb6dccde55256be53dcff",
    "host, no prices": "fe0494931041d215ef5856f48898542e1d64467ff23e780aadd6039dcc465c5d",
    "remote, keyed, 1.50": "d79a4d7a56f146f16f000468927352f9adc3382c58133929bbec422cc09f0f04",
    "remote, input null": "35e5aeea7812113ccf330779d2c838db4d174cea42baa4347120a9fb9a649104",
}


@pytest.mark.parametrize(
    ("location", "url", "prices", "key_mac"),
    [
        ("remote", "", '{"input": 100, "output": 100}', None),
        ("host", NOWHERE, None, None),
        ("remote", "", '{"input": 1.50, "output": 2}', "mac-of-a-key"),
        ("remote", "", '{"input": null, "output": 100}', None),
    ],
    ids=list(MAIN_VERSIONS),
)
def test_an_entry_keeps_the_version_main_gave_it(
    location: str, url: str, prices: str | None, key_mac: str | None, request: pytest.FixtureRequest,
    live_db: LiveDatabase, make_account: Callable[..., Account],
) -> None:  # fmt: skip
    account = make_account()
    entry = add_entry(live_db, account, location, url, prices=prices)
    if key_mac is not None:
        with live_db.admin() as su:
            su.execute(
                "UPDATE provider_configs SET capabilities = capabilities || jsonb_build_object('key_mac', %s::text)"
                " WHERE id = %s",
                (key_mac, entry),
            )
    assert confirmed(live_db, entry) == MAIN_VERSIONS[request.node.callspec.id]


def test_a_long_key_mac_is_another_version_than_a_short_one_spelling_its_digest(
    live_db: LiveDatabase, remote: tuple[Account, uuid.UUID, jobs.Claimed]
) -> None:
    """R5-01: a key_mac of 100,000 characters and the 71 that spell `sha256:` and its digest are two versions, as any
    two stored values are. (A price is read as a number or as its JSON text, quoted when a string: never such a
    spelling.)"""
    _, entry, _ = remote
    huge = "k" * 100_000
    spelled = "sha256:" + hashlib.sha256(huge.encode()).hexdigest()
    versions = []
    for value in (huge, spelled):
        with live_db.admin() as su:
            su.execute(
                "UPDATE provider_configs SET capabilities = capabilities || jsonb_build_object('key_mac', %s::text)"
                " WHERE id = %s",
                (value, entry),
            )
        versions.append(confirmed(live_db, entry))
    assert versions[0] != versions[1]


@pytest.mark.parametrize(("outcome", "reason"), [("ok", "probe_ok"), ("none", "max_cost_exhausted")])
def test_a_run_dated_before_its_job_still_counts(
    outcome: str, reason: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    remote: tuple[Account, uuid.UUID, jobs.Claimed],
) -> None:  # fmt: skip
    """The database's clock set back after the job was queued: its run is dated two hours before the job, and is
    the job's all the same (R3-01). An ok decides the job; a result not known still holds what it reserved."""
    account, entry, job = remote
    earlier_run(live_db, account, entry, job, "succeeded" if outcome == "ok" else "unknown", reserved="0.19",
                result={"probe_outcome": outcome}, age=7200)  # fmt: skip
    fake = Fake()
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job), fake=fake)
    assert refused.value.reason == reason and fake.calls == []


def plan_nodes(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield node
    for child in node.get("Plans", []):
        yield from plan_nodes(child)


JOB_READS: dict[str, tuple[str, dict[str, Any]]] = {
    "what the job's runs settled": (
        egress.PROBE_RUNS, {"most": egress.PROBE_MOST, "timeout": TIMEOUT, "grace": egress.PROBE_GRACE},
    ),
    "the run that decided the job": (probe.DECIDED, {"outcome": "ok"}),
}  # fmt: skip
RUN = """INSERT INTO ai_runs(id, workspace_id, job_id, purpose, input_hash, prompt_version, model_version, state,
                             result, created_at)
         VALUES (%(id)s, %(ws)s, %(job)s, 'probe', repeat('0', 64), 'p1', 'm', %(state)s, %(result)s,
                 %(at)s::timestamptz - make_interval(mins => %(age)s))"""
# The job's runs, in the order they are made: each one's id, how it ended, when it was checked, and how many minutes
# before the test's time it was made. The ok run made last has the smallest id and was checked first; the two made at
# the same earlier time (the larger id first) are checked one way round, then the other (CHECKED). The one of those
# with the smaller id decided the job: the first by when it was made, then by id; not the first by id alone, nor by
# when it was checked, earliest or latest.
LAST, DECIDING, LARGER = uuid.UUID(int=1), uuid.UUID(int=2), uuid.UUID(int=2**128 - 1)
JOB_RUNS = (
    (uuid.UUID(int=3), "failed", {"probe_outcome": "none"}, 3),
    (LAST, "succeeded", {"probe_outcome": "ok", "checked_at": "2026-12-01T00:00:00Z"}, 1),
    (LARGER, "succeeded", {"probe_outcome": "ok", "checked_at": "2026-12-01T00:01:00Z"}, 2),
    (DECIDING, "succeeded", {"probe_outcome": "ok", "checked_at": "2026-12-01T00:02:00Z"}, 2),
)
CHECKED = (
    {DECIDING: "2026-12-01T00:02:00Z", LARGER: "2026-12-01T00:01:00Z"},
    {DECIDING: "2026-12-01T00:01:00Z", LARGER: "2026-12-01T00:02:00Z"},
)
# A workspace's long history, all of it older than the probe's job: 1,000 runs of no job, and 100 other probe jobs of
# 10 runs each, every one of them decided ok.
HISTORY = (
    """INSERT INTO ai_runs(workspace_id, purpose, input_hash, prompt_version, model_version, state, result, created_at)
       SELECT %(ws)s, 'generation', repeat('0', 64), 'p1', 'm', 'succeeded', '{}', now() - make_interval(days => n)
       FROM generate_series(1, 1000) n""",
    """WITH other AS (INSERT INTO jobs(workspace_id, type, payload, dedupe_key)
                     SELECT %(ws)s, 'ai_probe', '{}', 'history-' || n FROM generate_series(1, 100) n RETURNING id)
       INSERT INTO ai_runs(workspace_id, job_id, purpose, input_hash, prompt_version, model_version, state, result,
                           created_at)
       SELECT %(ws)s, other.id, 'probe', repeat('0', 64), 'p1', 'm', 'succeeded',
              '{"probe_outcome": "ok", "checked_at": "2026-01-01T00:00:00Z"}', now() - make_interval(hours => n)
       FROM other CROSS JOIN generate_series(1, 10) n""",
)


@pytest.fixture
def own_db() -> Iterator[LiveDatabase]:
    """A database of one test's own: the planner's statistics are those of what the test puts in it, whatever other
    tests left in theirs."""
    with build_database() as db:
        yield db


def planned(
    engine: Engine, ws: uuid.UUID, job: uuid.UUID, statement: str, params: dict[str, Any], seqscan: bool
) -> Any:
    """The plan of a read of the job's runs, made by the worker's role with the workspace set (row-level security)."""
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(ws)})
        if not seqscan:
            conn.execute(text("SET LOCAL enable_seqscan = off"))
        return conn.execute(text(f"EXPLAIN (FORMAT JSON) {statement}"), {"ws": ws, "job": job, **params}).scalar_one()


def by_the_job_s_index(plan: Any) -> str | None:
    """Why the plan does not read ai_runs by ai_runs_job on both the workspace and the job alone; None if it does."""
    nodes = list(plan_nodes(plan[0]["Plan"]))
    indexed = [node for node in nodes if "Index Name" in node]
    if any(node["Node Type"] == "Seq Scan" for node in nodes) or [n["Index Name"] for n in indexed] != ["ai_runs_job"]:
        return "scans: " + ", ".join(
            f"{n['Node Type']} {n.get('Index Name', n.get('Relation Name', ''))}" for n in nodes
        )
    condition = indexed[0]["Index Cond"]
    if not (re.search(r"\bworkspace_id = ", condition) and re.search(r"\bjob_id = ", condition)):
        return f"index condition: {condition}"
    return None


def test_a_job_s_runs_are_found_by_the_workspace_and_the_job(own_db: LiveDatabase) -> None:
    """ADR-041: a probe reads its job's runs while it holds the settings row and the job's row, so it finds them by
    the workspace and the job (`ai_runs_job`), not by going through the workspace's history. Both reads, what the
    job's runs settled and the run that decided the job, are planned by the worker's role, row-level security on,
    in a database of the test's own and with fresh statistics: first with the job's four runs alone and sequential
    scans off (the planner would read a table this small whole); then with a long history added, as the planner is
    set. Each time the one index the plan reads ai_runs by is ai_runs_job, its condition holding both the workspace
    and the job; and the run that decided the job is still the job's first run that ended ok, by when it was made
    and then by id."""
    with own_db.admin() as su:
        made = su.execute("INSERT INTO workspaces(name) VALUES ('plans') RETURNING id").fetchone()
        assert made is not None
        ws = uuid.UUID(str(made[0]))
        made = su.execute(
            "INSERT INTO jobs(workspace_id, type, payload, dedupe_key)"
            " VALUES (%s, 'ai_probe', '{}', 'probe') RETURNING id",
            (ws,),
        ).fetchone()
        assert made is not None
        job = uuid.UUID(str(made[0]))
        at = datetime.now(UTC)
        for run, state, result, age in JOB_RUNS:
            su.execute(RUN, {"id": run, "ws": ws, "job": job, "state": state, "result": json.dumps(result), "at": at,
                             "age": age})  # fmt: skip
        su.execute("ANALYZE ai_runs")
    engine = create_db_engine(own_db.app_url, pool_size=1)
    try:
        found: dict[tuple[str, bool], str | None] = {}
        for history in (False, True):
            if history:
                with own_db.admin() as su:
                    for part in HISTORY:
                        su.execute(part, {"ws": ws})
                    su.execute("ANALYZE ai_runs")
            for name, (statement, params) in JOB_READS.items():
                found[name, history] = by_the_job_s_index(planned(engine, ws, job, statement, params, seqscan=history))
            for checked in CHECKED:
                with own_db.admin() as su:
                    for run, when in checked.items():
                        su.execute(
                            "UPDATE ai_runs SET result = jsonb_set(result, '{checked_at}', to_jsonb(%s::text))"
                            " WHERE id = %s",
                            (when, run),
                        )
                with engine.begin() as conn:
                    conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(ws)})
                    decided = conn.execute(text(probe.DECIDED), {"ws": ws, "job": job, "outcome": "ok"}).one()
                assert (decided.id, decided.checked_at) == (DECIDING, checked[DECIDING])
    finally:
        engine.dispose()
    assert found == {key: None for key in found}
    assert len(found) == 4


# T029 slice 4c-1: the last hop of a probe's attempt holds its job's row (ADR-036 point 6, "写出之前再核对一次"). The
# last decision takes the job's row FOR SHARE after the settings row and keeps it until the request is
# written; on the database's time and what the lock returns it checks, before anything else: the lease is
# still the attempt's (`lease_lost`); no other run of the job has a definite result (ProbeSettled, the
# attempt's own run `probe_settled`); the entry is still the version confirmed (`provider_changed`, before
# `price_unknown` or any other refusal); and the job's runs as they stand, this one at its ceiling, still fit
# what the user allowed (`max_cost_exhausted`). Settling a run of the job takes the job's row FOR NO KEY
# UPDATE after the settings row, so it waits for a last hop writing. Each change below is made between the
# attempt's reservation and its last hop: what the reservation saw let it go.

Remote = tuple[Account, uuid.UUID, jobs.Claimed]


def between(monkeypatch: pytest.MonkeyPatch, change: Callable[[], object]) -> None:
    """`change` runs once the attempt's run is recorded and reserved, its locks let go, before its last hop."""
    preparing = egress._prepare

    def prepare(*args: Any, **kwargs: Any) -> Any:
        prepared = preparing(*args, **kwargs)
        change()
        return prepared

    monkeypatch.setattr(egress, "_prepare", prepare)


def admin(live_db: LiveDatabase, statement: str, *params: Any) -> Callable[[], None]:
    def run() -> None:
        with live_db.admin() as su:
            su.execute(statement, params)

    return run


def settled_at(live_db: LiveDatabase, job: jobs.Claimed) -> list[Decimal | None]:
    with live_db.admin() as su:
        rows = su.execute("SELECT actual_cost FROM ai_runs WHERE job_id = %s ORDER BY created_at, id", (job.id,))
        return [cost for (cost,) in rows.fetchall()]


@pytest.mark.parametrize(
    "change",
    [
        "lease_expires_at = now() - interval '1 second'",
        "lease_token = gen_random_uuid()",
        "state = 'failed', lease_token = NULL, lease_expires_at = NULL",
        "state = 'cancelled'",  # its lease left as it was
    ],
    ids=["ran out", "taken over", "ended", "cancelled"],
)
def test_a_lease_gone_by_the_last_hop_sends_nothing(
    change: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: Remote,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The reservation held the lease; by the last hop it is gone: not sent, the run settled at 0, `none`."""
    account, entry, job = remote
    between(monkeypatch, admin(live_db, f"UPDATE jobs SET {change} WHERE id = %s", job.id))  # noqa: S608  # constants
    fake = Fake()
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job), fake=fake)
    assert refused.value.reason == "lease_lost" and fake.calls == []
    assert job_runs(live_db, job) == [("failed", CEILING, {"error": "lease_lost", "probe_outcome": "none"})]
    assert settled_at(live_db, job) == [Decimal(0)]


@pytest.mark.parametrize(
    ("earlier", "settled"),
    [
        (("succeeded", {"probe_outcome": "ok", "status": 200}), ("probe_ok", None)),
        (
            ("failed", {"probe_outcome": "failed", "error": "http_status", "status": 404}),
            ("probe_failed", "http_status"),
        ),
    ],
    ids=["ok", "failed"],
)
def test_a_definite_result_by_the_last_hop_sends_nothing_and_decides_the_attempt(
    earlier: tuple[str, dict[str, Any]], settled: tuple[str, str | None], engine: Engine, live_config: AppConfig,
    live_db: LiveDatabase, remote: Remote, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """An earlier attempt's run, in flight at the reservation, ends ok or failed after it: the last hop sends nothing,
    settles this run at 0 (`probe_settled`, `none`), and the attempt ends as that run says (ProbeSettled). The run
    that ends is one the reservation saw, updated (R3-03)."""
    account, entry, job = remote
    earlier_one = in_flight(live_db, account, entry, job)
    between(monkeypatch, lambda: ends(live_db, earlier_one, earlier[0], earlier[1]))
    fake = Fake()
    with pytest.raises(ProbeSettled) as decided:
        send(engine, live_config, attempt(account, entry, job), fake=fake)
    assert (decided.value.reason, decided.value.error) == settled and fake.calls == []
    assert job_runs(live_db, job)[1] == ("failed", CEILING, {"error": "probe_settled", "probe_outcome": "none"})
    assert settled_at(live_db, job)[1] == Decimal(0)


@pytest.mark.parametrize(
    ("change", "with_budget"),
    [
        ('UPDATE provider_configs SET capabilities = capabilities || \'{"key_mac": "ab"}\' WHERE id = %s', False),
        ('UPDATE provider_configs SET capabilities = \'{"prices": {"input": 100}}\' WHERE id = %s', True),
    ],
    ids=["another key", "a price no longer known, a budget set"],
)
def test_another_version_by_the_last_hop_is_provider_changed_before_any_other_refusal(
    change: str, with_budget: bool, engine: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: Remote,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The entry changes after the reservation in a way its model identity does not show: a key (its key_mac; the
    last hop would otherwise refuse it as `key_unreadable`, a failure of the entry), or an output price no longer known
    while the day has a budget (otherwise `price_unknown`, a failure of the entry too; 4b-2 round 1's follow-up). Both
    are another version than the one confirmed: `provider_changed`, `none`, nothing sent."""
    account, entry, job = remote
    if with_budget:
        budget(live_db, account, "5")
    between(monkeypatch, admin(live_db, change, entry))
    fake = Fake()
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job), fake=fake)
    assert refused.value.reason == "provider_changed" and fake.calls == []
    assert job_runs(live_db, job) == [("failed", CEILING, {"error": "provider_changed", "probe_outcome": "none"})]


@pytest.mark.parametrize(("late", "sent"), [("0.1855", True), ("0.1856", False)])
def test_what_the_job_spent_by_the_last_hop_must_still_leave_room_for_this_attempt(
    late: str, sent: bool, engine: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: Remote,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """An earlier attempt's run, in flight at this one's reservation (reserved at its ceiling, $0.1045, so the
    reservation fits), is settled after it, over what it had reserved: with this attempt's ceiling the job's runs come
    to $0.29 exactly, which the user allowed, or a hundredth of a cent more, which is `max_cost_exhausted`, nothing
    sent. What comes late is that run's own cost, updated, as a retry sees it (R3-03)."""
    account, entry, job = remote
    earlier_one = in_flight(live_db, account, entry, job)
    between(monkeypatch, lambda: ends(live_db, earlier_one, "failed", {"probe_outcome": "none"}, actual=late))
    fake = Fake()
    if sent:
        send(engine, live_config, attempt(account, entry, job), fake=fake)
        assert fake.calls == [(entry, "probe")]
        return
    with pytest.raises(Blocked) as refused:
        send(engine, live_config, attempt(account, entry, job), fake=fake)
    assert refused.value.reason == "max_cost_exhausted" and fake.calls == []
    assert job_runs(live_db, job)[1] == ("failed", CEILING, {"error": "max_cost_exhausted", "probe_outcome": "none"})


class Receiving(Fake):
    """A fake that, as a request is written to it (under the last decision's locks), lets `look` run."""

    def __init__(self, look: Callable[[], Any]) -> None:
        super().__init__()
        self.look = look
        self.seen: Any = None

    def receive(self, *args: Any, **kwargs: Any) -> Request:
        self.seen = self.look()
        return super().receive(*args, **kwargs)


def test_the_last_hop_holds_the_job_s_row_while_the_request_is_written(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: Remote
) -> None:
    """While the request is written, the job's row is held FOR SHARE: what renews, ends or cancels the job, or
    settles another run of it (FOR NO KEY UPDATE), waits; another reader that shares it does not."""
    account, entry, job = remote

    def look() -> tuple[bool, bool]:
        with live_db.admin() as su:
            try:
                su.execute("SELECT 1 FROM jobs WHERE id = %s FOR NO KEY UPDATE NOWAIT", (job.id,))
                writer = True
            except psycopg.errors.LockNotAvailable:
                writer = False
        with live_db.admin() as su:
            su.execute("SELECT 1 FROM jobs WHERE id = %s FOR SHARE NOWAIT", (job.id,))
            return writer, True

    fake = Receiving(look)
    send(engine, live_config, attempt(account, entry, job), fake=fake)
    assert fake.seen == (False, True) and fake.calls == [(entry, "probe")]


class Holding(Fake):
    """A fake that, as it answers (the last hop's locks let go, the run not yet settled), has `hold` run."""

    def __init__(self, hold: Callable[[], None]) -> None:
        super().__init__()
        self.hold = hold

    def answer(self, request: Request) -> Any:
        self.hold()
        return super().answer(request)


def test_settling_a_run_of_the_job_waits_for_its_row_after_the_settings_row(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: Remote
) -> None:
    """Another attempt's last hop holds the job's row (FOR SHARE) as this attempt's reply comes: this run's settlement
    holds the settings row and waits for the job's, the run still running, until the row is let go."""
    account, entry, job = remote
    seen: list[Any] = []
    with live_db.admin() as holder, live_db.admin() as watcher:

        def watch() -> None:
            try:
                deadline = time.monotonic() + 10
                while True:  # the settlement, waiting for the job's row
                    waiting = watcher.execute(
                        "SELECT count(*) FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))"
                        " AND wait_event_type = 'Lock' AND position('FROM jobs' in query) > 0"
                        " AND position('FOR NO KEY UPDATE' in query) > 0",
                        (holder.info.backend_pid,),
                    ).fetchone()
                    if waiting and waiting[0] > 0:
                        break
                    if time.monotonic() > deadline:
                        seen.append("never waited")
                        return
                    time.sleep(0.02)
                # not written yet: its row is free to lock (an update made before the wait would hold it, R1-04)
                state = watcher.execute(
                    "SELECT state FROM ai_runs WHERE job_id = %s FOR NO KEY UPDATE NOWAIT", (job.id,)
                ).fetchone()
                seen.append(state)
                try:
                    watcher.execute(
                        "SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR NO KEY UPDATE NOWAIT",
                        (account.workspace_id,),
                    )
                    seen.append("settings free")
                except psycopg.errors.LockNotAvailable:
                    seen.append("settings held")
            finally:
                holder.execute("COMMIT")

        watching = threading.Thread(target=watch)

        def hold() -> None:
            holder.execute("BEGIN")
            holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR SHARE", (job.id,))
            watching.start()

        send(engine, live_config, attempt(account, entry, job), fake=Holding(hold))
        watching.join(10)
    assert seen == [("running",), "settings held"]
    assert job_runs(live_db, job) == [("succeeded", CEILING, {"status": 200, "probe_outcome": "ok"})]


def waited_for(watcher: psycopg.Connection[Any], holder: psycopg.Connection[Any]) -> bool:
    """Whether, within 10 seconds, a session waits for a lock `holder` has. Each test has its holder lock one row, so
    that is the row waited for (the statement waiting is not matched: pg_stat_activity cuts a long one short)."""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        waiting = watcher.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid)) AND wait_event_type = 'Lock'",
            (holder.info.backend_pid,),
        ).fetchone()
        if waiting and waiting[0] > 0:
            return True
        time.sleep(0.02)
    return False


def test_a_lease_that_runs_out_while_the_last_hop_waits_is_checked_again(
    later: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1-01 (4c-1): the last hop holds the job's row, its lease checked, and waits for the workspace's row (a writer
    of members' preferences holds it); the lease runs out meanwhile on the database's clock (moved a minute past it).
    Once the row is let go, the lease is checked again before anything is written: `lease_lost`, nothing sent, the
    run settled at 0."""
    account, entry, job = remote
    fake, outcome = Fake(), []
    with live_db.admin() as holder, live_db.admin() as watcher:

        def hold() -> None:
            holder.execute("BEGIN")
            holder.execute("SELECT 1 FROM workspaces WHERE id = %s FOR NO KEY UPDATE", (account.workspace_id,))

        between(monkeypatch, hold)

        def trying() -> None:
            try:
                send(later, live_config, attempt(account, entry, job), fake=fake)
                outcome.append("sent")
            except Blocked as exc:
                outcome.append(exc.reason)

        racing = threading.Thread(target=trying)
        racing.start()
        try:
            assert waited_for(watcher, holder), "the last hop did not wait for the workspace's row"
            watcher.execute(  # the clock, a minute past the lease
                "INSERT INTO later.shift(by) SELECT lease_expires_at - clock_timestamp() + interval '1 minute'"
                " FROM jobs WHERE id = %s",
                (job.id,),
            )
        finally:
            holder.execute("COMMIT")
        racing.join(10)
    assert outcome == ["lease_lost"] and fake.calls == []
    assert job_runs(live_db, job) == [("failed", CEILING, {"error": "lease_lost", "probe_outcome": "none"})]
    assert settled_at(live_db, job) == [Decimal(0)]


@pytest.mark.parametrize(
    ("found", "raised", "recorded"),
    [
        ("a definite result", "probe_ok", "probe_settled"),
        ("another version", "provider_changed", "provider_changed"),
        ("the lease gone", "lease_lost", "lease_lost"),
    ],
)
def test_what_decides_the_last_hop_at_once_waits_for_no_other_lock(
    found: str, raised: str, recorded: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    remote: Remote, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R1-03 (4c-1): with the workspace's row held past the call's deadline (3 seconds), the last hop still ends as
    what it finds first says: a run of the job that ended ok (ProbeSettled), another version (`provider_changed`) or
    the lease gone (`lease_lost`), never `timed_out` waiting for a lock that could not change it."""
    account, entry, job = remote
    change = {
        "a definite result": lambda: earlier_run(
            live_db, account, entry, job, "succeeded", result={"probe_outcome": "ok", "status": 200}
        ),
        "another version": admin(live_db, "UPDATE provider_configs SET model_name = 'other' WHERE id = %s", entry),
        "the lease gone": admin(live_db, "UPDATE jobs SET lease_token = gen_random_uuid() WHERE id = %s", job.id),
    }[found]
    fake = Fake()
    with live_db.admin() as holder:

        def hold() -> None:
            change()
            holder.execute("BEGIN")
            holder.execute("SELECT 1 FROM workspaces WHERE id = %s FOR NO KEY UPDATE", (account.workspace_id,))

        between(monkeypatch, hold)
        try:
            with pytest.raises(Blocked) as ended:
                send(engine, live_config, attempt(account, entry, job, timeout=3.0), fake=fake, timeout=3.0)
        finally:
            holder.execute("COMMIT")
    assert ended.value.reason == raised and fake.calls == []
    assert job_runs(live_db, job)[0][2]["error"] == recorded


@pytest.mark.parametrize(
    "change",
    ["UPDATE provider_configs SET model_name = 'other' WHERE id = %s", "DELETE FROM provider_configs WHERE id = %s"],
    ids=["another model", "gone"],
)
def test_a_lease_that_runs_out_while_the_last_hop_waits_for_the_entry_is_lease_lost(
    change: str, later: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: Remote,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R2-03 (4c-1): the last hop holds the job's row, its lease checked, and waits for the entry's row, which another
    transaction is changing or deleting; the lease runs out meanwhile (the database's clock moved a minute past it).
    Once that transaction commits, the entry is another version or gone, yet the lease comes first: `lease_lost`, not
    `provider_changed` or `entry_not_found`; nothing sent, the run settled at 0."""
    account, entry, job = remote
    fake, outcome = Fake(), []
    with live_db.admin() as holder, live_db.admin() as watcher:

        def hold() -> None:
            holder.execute("BEGIN")
            holder.execute(change, (entry,))

        between(monkeypatch, hold)

        def trying() -> None:
            try:
                send(later, live_config, attempt(account, entry, job), fake=fake)
                outcome.append("sent")
            except Blocked as exc:
                outcome.append(exc.reason)

        racing = threading.Thread(target=trying)
        racing.start()
        try:
            assert waited_for(watcher, holder), "the last hop did not wait for the entry's row"
            watcher.execute(  # the clock, a minute past the lease
                "INSERT INTO later.shift(by) SELECT lease_expires_at - clock_timestamp() + interval '1 minute'"
                " FROM jobs WHERE id = %s",
                (job.id,),
            )
        finally:
            holder.execute("COMMIT")
        racing.join(10)
    assert outcome == ["lease_lost"] and fake.calls == []
    assert job_runs(live_db, job) == [("failed", CEILING, {"error": "lease_lost", "probe_outcome": "none"})]
    assert settled_at(live_db, job) == [Decimal(0)]


@pytest.mark.parametrize(("slow", "sent"), [(1.5, False), (0.0, True)], ids=["runs out", "holds"])
def test_a_lease_that_runs_out_before_the_request_is_written_sends_nothing(
    slow: float, sent: bool, later: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: Remote,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R4-01 (4c-1): by the last hop, the lease has a second left on the database's clock (moved so); every check
    passes, then giving the headers takes `slow` seconds. Past the lease by then: `lease_lost`, nothing sent, the run
    settled at 0. Within it: sent."""
    account, entry, job = remote
    between(
        monkeypatch,
        admin(
            live_db,
            "INSERT INTO later.shift(by) SELECT lease_expires_at - clock_timestamp() - interval '1 second'"
            " FROM jobs WHERE id = %s",
            job.id,
        ),
    )
    credentials = egress._credentials

    def given(*args: Any) -> Any:
        time.sleep(slow)
        return credentials(*args)

    monkeypatch.setattr(egress, "_credentials", given)
    fake = Fake()
    if sent:
        send(later, live_config, attempt(account, entry, job), fake=fake)
        assert fake.calls == [(entry, "probe")]
        return
    with pytest.raises(Blocked) as refused:
        send(later, live_config, attempt(account, entry, job), fake=fake)
    assert refused.value.reason == "lease_lost" and fake.calls == []
    assert job_runs(live_db, job) == [("failed", CEILING, {"error": "lease_lost", "probe_outcome": "none"})]
    assert settled_at(live_db, job) == [Decimal(0)]


def a_second_left(live_db: LiveDatabase, job: jobs.Claimed) -> Callable[[], None]:
    """The database's clock (the `later` engine's) moved to a second before the job's lease runs out."""
    return admin(
        live_db,
        "INSERT INTO later.shift(by) SELECT lease_expires_at - clock_timestamp() - interval '1 second'"
        " FROM jobs WHERE id = %s",
        job.id,
    )


@pytest.mark.parametrize(("slow", "sent"), [(1.5, False), (0.0, True)], ids=["runs out", "holds"])
def test_a_lease_that_runs_out_as_the_adapter_checks_the_headers_writes_nothing(
    slow: float, sent: bool, engine: Engine, later: Engine, live_config: AppConfig, live_db: LiveDatabase,
    make_account: Callable[..., Account], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R5-01 (4c-1): a host entry at a local endpoint, through the real adapter. By the last hop the lease has a second
    left; the decision passes and hands its headers over, and the adapter's copying them takes `slow` seconds. Past
    the lease by then: `lease_lost`, the endpoint gets nothing, the run settled at 0. Within it: written, answered."""
    endpoint = Recorder("127.0.0.1", body=VALID).start()
    try:
        url = f"http://127.0.0.1:{endpoint.port}/v1"
        config = cfg(live_config, HostModel(base_url=url, provider_type="openai_compatible", role="generation",
                                            model_name="g"))  # fmt: skip
        account = make_account()
        settings(live_db, account)
        entry = add_entry(live_db, account, "host", url, adapter="openai_compatible", model="g")
        job = held_probe(engine, account, entry, confirmed(live_db, entry), cents=0)
        copied, seen = outbound._copied, []

        def copy(given: Any) -> Any:
            seen.append(given)
            if len(seen) == 2:  # the headers the last decision gave (the caller's are copied first)
                time.sleep(slow)
            return copied(given)

        monkeypatch.setattr(outbound, "_copied", copy)
        between(monkeypatch, a_second_left(live_db, job))
        if sent:
            egress.send(later, config, attempt(account, entry, job), timeout=TIMEOUT)
            assert len(endpoint.requests) == 1
            return
        with pytest.raises(Blocked) as refused:
            egress.send(later, config, attempt(account, entry, job), timeout=TIMEOUT)
        assert refused.value.reason == "lease_lost" and endpoint.requests == [] and len(seen) == 2
        assert job_runs(live_db, job) == [("failed", Decimal(0), {"error": "lease_lost", "probe_outcome": "none"})]
        assert settled_at(live_db, job) == [Decimal(0)]
    finally:
        endpoint.close()


def test_a_refusal_had_once_the_lease_ran_out_is_lease_lost(
    later: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R5-02 (4c-1): by the last hop the lease has a second left; every check passes, then the entry's key takes a
    second and a half to turn out unreadable. The lease ran out first: `lease_lost` (`none`), not `key_unreadable`
    (`failed`, which would decide the job by an attempt no longer its own)."""
    account, entry, job = remote
    between(monkeypatch, a_second_left(live_db, job))

    def unreadable(*args: Any) -> Any:
        time.sleep(1.5)
        raise egress._KeyUnreadable(None)

    monkeypatch.setattr(egress, "_credentials", unreadable)
    fake = Fake()
    with pytest.raises(Blocked) as refused:
        send(later, live_config, attempt(account, entry, job), fake=fake)
    assert refused.value.reason == "lease_lost" and fake.calls == []
    assert job_runs(live_db, job) == [("failed", CEILING, {"error": "lease_lost", "probe_outcome": "none"})]


def test_a_lease_and_a_deadline_both_past_by_the_headers_is_lease_lost(
    later: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C-01 (4c-1): by the last hop the lease has a second left; giving the headers then takes 2.5 seconds, past the
    lease and past the call's deadline (2 seconds). The lease comes first: `lease_lost`, not `timed_out`; nothing
    sent, the run settled at 0."""
    account, entry, job = remote
    between(monkeypatch, a_second_left(live_db, job))
    credentials = egress._credentials

    def given(*args: Any) -> Any:
        time.sleep(2.5)
        return credentials(*args)

    monkeypatch.setattr(egress, "_credentials", given)
    fake = Fake()
    with pytest.raises(Blocked) as refused:
        send(later, live_config, attempt(account, entry, job, timeout=2.0), fake=fake, timeout=2.0)
    assert refused.value.reason == "lease_lost" and fake.calls == []
    assert job_runs(live_db, job) == [("failed", CEILING, {"error": "lease_lost", "probe_outcome": "none"})]
    assert settled_at(live_db, job) == [Decimal(0)]


def test_a_lease_that_runs_out_before_the_fake_receives_is_lease_lost(
    later: Engine, live_config: AppConfig, live_db: LiveDatabase, remote: Remote, monkeypatch: pytest.MonkeyPatch
) -> None:
    """C-02 (4c-1): by the last hop the lease has a second left; the thread in which the fake is to receive the request
    starts its work a second and a half later (the call's deadline, 5 seconds, still ahead). The lease is looked at in
    that thread, right before the fake receives: `lease_lost`, the fake's receive never entered (a fake that notes
    it, R1C-02), the run settled at 0."""
    account, entry, job = remote
    between(monkeypatch, a_second_left(live_db, job))
    by_deadline, started = egress._by_deadline, []

    def late(work: Callable[[], Any], end: float, *, written: bool) -> Any:
        if written:  # the answer, once written: as it is
            return by_deadline(work, end, written=written)

        def later_on() -> Any:
            started.append(True)  # the receiving thread did start, late (re-check 2's follow-up)
            time.sleep(1.5)
            return work()

        return by_deadline(later_on, end, written=written)

    monkeypatch.setattr(egress, "_by_deadline", late)
    fake = Receiving(lambda: "received")
    with pytest.raises(Blocked) as refused:
        send(later, live_config, attempt(account, entry, job), fake=fake)
    assert refused.value.reason == "lease_lost" and started == [True] and fake.seen is None and fake.calls == []
    assert job_runs(live_db, job) == [("failed", CEILING, {"error": "lease_lost", "probe_outcome": "none"})]
    assert settled_at(live_db, job) == [Decimal(0)]
