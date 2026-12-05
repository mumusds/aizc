"""T029 slice 4b-2: the worker runs probe jobs (ADR-036 point 6, results).

Each test claims the job as the worker does and runs it through worker.run_job, its heartbeat and write-back
included, with the fake model (ADR-036 point 10). A run that ended `ok` ends the job succeeded; one that ended
`failed` ends it failed with no retry; `none` retries while attempts are left. The egress's refusals for the job end
it failed: provider_changed, max_cost_exhausted, budget_exhausted. A run of the job in flight holding part of what is
left is waited for within the same claim, no attempt used; an attempt whose lease is gone changes nothing.
"""

import json
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from types import SimpleNamespace
from typing import Any, cast

import pytest
from conftest import Account, LiveDatabase
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import OperationalError
from test_egress import VALID, cfg, settings
from test_egress_budget import budget
from test_egress_probe import CEILING, PRICED, between, confirmed, earlier_run, ends, in_flight
from test_egress_settlement import NOWHERE, add_entry, unsafe_last_decision
from test_outbound import Recorder

from app import jobs, worker
from app.ai import egress, fingerprint, outbound, probe
from app.ai.fake import Fake, Request
from app.config import AppConfig, HostModel
from app.db import RuntimeRoleError, create_db_engine, set_context

LEASE = timedelta(seconds=6)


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


@pytest.fixture
def entry(
    live_db: LiveDatabase, make_account: Callable[..., Account], remote_allowed: None
) -> Callable[..., tuple[Account, uuid.UUID]]:
    """A workspace with AI on and a remote fake entry of this model at PRICED (one attempt's ceiling: $0.1045)."""

    def made(model: str = "fake-m") -> tuple[Account, uuid.UUID]:
        account = make_account()
        settings(live_db, account)
        return account, add_entry(live_db, account, "remote", "", prices=PRICED, model=model)

    return made


@pytest.fixture
def recorder() -> Iterator[Callable[..., Recorder]]:
    """A local endpoint on loopback, answering with this status and body: a host model the real adapter reaches."""
    made: list[Recorder] = []

    def make(**reply: Any) -> Recorder:
        made.append(Recorder("127.0.0.1", **({"body": VALID} | reply)).start())
        return made[-1]

    yield make
    for each in made:
        each.close()


def queued(engine: Engine, live_db: LiveDatabase, account: Account, entry: uuid.UUID, cents: int = 29) -> uuid.UUID:
    """A probe of the entry as confirmed now, queued as testAIProvider queues it."""
    payload = {
        "provider_config_id": str(entry), "provider_version": confirmed(live_db, entry), "max_cost_cents": cents,
        "requested_by": str(account.user_id),
    }  # fmt: skip
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(account.workspace_id)})
        return jobs.enqueue(
            conn, account.workspace_id, probe.AI_PROBE, payload, dedupe_key=uuid.uuid4().hex,
            max_attempts=probe.MAX_ATTEMPTS,
        )  # fmt: skip


def run_once(
    engine: Engine, config: AppConfig, account: Account, fake: Fake | None, calls: Engine | None = None
) -> jobs.Claimed:
    """Claims the workspace's due probe and runs it as the worker does; the handler on `calls`, an engine of its own as
    in production, if given."""
    claimed_at = time.monotonic()
    job = jobs.claim(engine, account.workspace_id, [probe.AI_PROBE], lease=LEASE)
    assert job is not None
    worker.run_job(engine, job, probe.handler(config, calls or engine, fake=fake), LEASE, claimed_at)
    return job


def of_job(job_id: uuid.UUID) -> jobs.Claimed:
    """What earlier_run needs of a job: its id."""
    return cast(jobs.Claimed, SimpleNamespace(id=job_id))


def job_row(live_db: LiveDatabase, job_id: uuid.UUID) -> tuple[str, int, str | None]:
    with live_db.admin() as su:
        found = su.execute("SELECT state, attempt, error_code FROM jobs WHERE id = %s", (job_id,)).fetchone()
    assert found is not None
    return found[0], found[1], found[2]


def due_now(live_db: LiveDatabase, job_id: uuid.UUID) -> None:
    """The retry's backoff passed."""
    with live_db.admin() as su:
        su.execute("UPDATE jobs SET next_run_at = now() WHERE id = %s", (job_id,))


def outcomes(live_db: LiveDatabase, job_id: uuid.UUID) -> list[tuple[str, str | None]]:
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT state, result->>'probe_outcome' FROM ai_runs WHERE job_id = %s ORDER BY created_at, id", (job_id,)
        ).fetchall()
    return [(state, outcome) for state, outcome in rows]


def test_a_probe_answered_ends_the_job_succeeded(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]]
) -> None:
    account, provider = entry()
    job = queued(engine, live_db, account, provider)
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job) == ("succeeded", 1, None)
    assert fake.calls == [(provider, probe.PURPOSE)] and outcomes(live_db, job) == [("succeeded", "ok")]


def test_a_5xx_is_retried_and_a_later_answer_ends_the_job_succeeded(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]]
) -> None:
    """The first call to fake-flaky answers 503: `none`, retried; the next attempt is answered."""
    account, provider = entry("fake-flaky")
    job = queued(engine, live_db, account, provider)
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job) == ("retry_wait", 1, "http_status")
    due_now(live_db, job)
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job) == ("succeeded", 2, None)
    assert len(fake.calls) == 2 and outcomes(live_db, job) == [("failed", "none"), ("succeeded", "ok")]


def test_a_refusal_on_the_entry_fails_the_job_with_no_retry(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]]
) -> None:
    account, provider = entry()
    job = queued(engine, live_db, account, provider)
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET enabled = false WHERE id = %s", (provider,))
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job) == ("failed", 1, "entry_disabled")
    assert fake.calls == [] and outcomes(live_db, job) == [("failed", "failed")]


@pytest.mark.parametrize("change", ["another model", "gone"])
def test_an_entry_not_the_one_confirmed_fails_the_job_provider_changed(
    change: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    entry: Callable[..., tuple[Account, uuid.UUID]],
) -> None:  # fmt: skip
    account, provider = entry()
    job = queued(engine, live_db, account, provider)
    with live_db.admin() as su:
        if change == "gone":
            su.execute("DELETE FROM provider_configs WHERE id = %s", (provider,))
        else:
            su.execute("UPDATE provider_configs SET model_name = 'other' WHERE id = %s", (provider,))
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job) == ("failed", 1, "provider_changed") and fake.calls == []


def test_a_first_result_not_known_with_too_little_left_is_not_called_again(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]]
) -> None:
    """T029's acceptance: $0.15 allowed; the first attempt's reply is lost (unknown, counted at its $0.1045 reserved),
    so the $0.0455 left cannot hold another attempt: the job fails max_cost_exhausted, the model called once."""
    account, provider = entry("fake-lost")
    job = queued(engine, live_db, account, provider, cents=15)
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job) == ("retry_wait", 1, "connection_failed")
    due_now(live_db, job)
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job) == ("failed", 2, "max_cost_exhausted")
    assert len(fake.calls) == 1 and outcomes(live_db, job) == [("unknown", "none"), ("failed", "none")]


@pytest.mark.parametrize(
    ("cents", "day_budget", "code"), [(5, None, "max_cost_exhausted"), (29, "0.05", "budget_exhausted")]
)
def test_an_attempt_that_does_not_fit_fails_the_job_uncalled(
    cents: int, day_budget: str | None, code: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    entry: Callable[..., tuple[Account, uuid.UUID]],
) -> None:  # fmt: skip
    """T029's acceptance: what was allowed does not hold one attempt ($0.05 < $0.1045), or the day's budget does not."""
    account, provider = entry()
    if day_budget is not None:
        budget(live_db, account, day_budget)
    job = queued(engine, live_db, account, provider, cents=cents)
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job) == ("failed", 1, code) and fake.calls == []


@pytest.mark.parametrize(
    ("earlier", "expected"), [("ok", ("succeeded", 1, None)), ("failed", ("failed", 1, "http_status"))]
)
def test_a_run_with_a_definite_result_ends_the_job_uncalled(
    earlier: str, expected: tuple[str, int, str | None], engine: Engine, live_config: AppConfig,
    live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
) -> None:  # fmt: skip
    """A run settled after its worker left (the job not yet written back) decides the job: no second payment."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    held = of_job(job_id)
    result = {"probe_outcome": earlier} | ({"error": "http_status", "status": 404} if earlier == "failed" else {})
    earlier_run(live_db, account, provider, held, "succeeded" if earlier == "ok" else "failed", result=result)
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job_id) == expected and fake.calls == []


@pytest.mark.parametrize(("settled", "calls"), [("ok", 0), ("none", 1)])
def test_a_run_in_flight_is_waited_for_within_the_claim(
    settled: str, calls: int, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    entry: Callable[..., tuple[Account, uuid.UUID]],
) -> None:  # fmt: skip
    """An earlier attempt's run still in flight holds $0.19 of $0.29: this one waits, its lease renewed. The run then
    ends ok (the job succeeds, uncalled) or none at $0.01 (this attempt goes): either way no attempt is used."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    held = of_job(job_id)
    earlier_run(live_db, account, provider, held, "running", reserved="0.19", result={"probe_outcome": "none"})

    def settle() -> None:
        time.sleep(2.5)  # past a third of the lease: the heartbeat renews it meanwhile
        with live_db.admin() as su:
            su.execute(
                "UPDATE ai_runs SET state = %s, actual_cost = 0.01, result = result || jsonb_build_object("
                "'probe_outcome', %s::text) WHERE job_id = %s",
                ("succeeded" if settled == "ok" else "failed", settled, job_id),
            )

    settling = threading.Thread(target=settle)
    settling.start()
    fake = Fake()
    try:
        run_once(engine, live_config, account, fake)
    finally:
        settling.join(10)
    assert job_row(live_db, job_id) == ("succeeded", 1, None) and len(fake.calls) == calls


@pytest.mark.parametrize(
    ("last", "settles", "expected"),
    [
        (False, False, ("retry_wait", 1, "probe_waits")),
        (True, False, ("running", 3, None)),
        (True, True, ("succeeded", 3, None)),
    ],
    ids=["a failed attempt", "the last left to the reaper", "settled while it paused"],
)
def test_waiting_past_any_run_s_grace_ends_the_attempt(
    last: bool, settles: bool, expected: tuple[str, int, str | None], engine: Engine, live_config: AppConfig,
    live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Bounded: a run still in flight past WAIT_BOUND (0.5 s here, under the 1 s pause) ends the attempt as a failed
    one, retried; on the job's last attempt nothing is written back and the job stays running for the reaper, which
    waits for runs in flight (ADR-036 point 6). The bound is checked after a decision: the run ending ok while the
    attempt paused (right after its first decision) decides the job, uncalled (R1-01)."""
    monkeypatch.setattr(probe, "WAIT_BOUND", 0.5)
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    held = of_job(job_id)
    earlier_run(live_db, account, provider, held, "running", reserved="0.19", result={"probe_outcome": "none"})
    if last:
        with live_db.admin() as su:
            su.execute("UPDATE jobs SET attempt = max_attempts - 1 WHERE id = %s", (job_id,))
    sending, decided = egress.send, []

    def send(*args: Any, **kwargs: Any) -> Any:
        decided.append(True)
        try:
            return sending(*args, **kwargs)
        finally:
            if settles and len(decided) == 1:
                with live_db.admin() as su:
                    su.execute(
                        "UPDATE ai_runs SET state = 'succeeded', actual_cost = 0.01, result = result"
                        ' || \'{"probe_outcome": "ok"}\' WHERE job_id = %s',
                        (job_id,),
                    )

    monkeypatch.setattr(egress, "send", send)
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job_id) == expected and fake.calls == []
    assert len(decided) == 2  # decided once more after the pause, past the bound


def test_an_attempt_whose_lease_is_gone_changes_nothing(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]]
) -> None:
    """Another worker took the job over before this attempt decided: nothing is sent, recorded or written back."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    claimed_at = time.monotonic()
    job = jobs.claim(engine, account.workspace_id, [probe.AI_PROBE], lease=LEASE)
    assert job is not None
    taken = uuid.uuid4()
    with live_db.admin() as su:
        su.execute("UPDATE jobs SET lease_token = %s WHERE id = %s", (taken, job_id))
    fake = Fake()
    worker.run_job(engine, job, probe.handler(live_config, engine, fake=fake), LEASE, claimed_at)
    with live_db.admin() as su:
        token = su.execute("SELECT lease_token FROM jobs WHERE id = %s", (job_id,)).fetchone()
    assert job_row(live_db, job_id) == ("running", 1, None) and token == (taken,)
    assert fake.calls == [] and outcomes(live_db, job_id) == []


@pytest.mark.parametrize(
    ("reason", "outcome", "ends"),
    [
        ("provider_changed", None, worker.Fail("provider_changed")),
        ("max_cost_exhausted", "none", worker.Fail("max_cost_exhausted")),
        ("budget_exhausted", "none", worker.Fail("budget_exhausted")),
        ("http_status", "failed", worker.Fail("http_status")),
        ("http_status", "none", worker.Retry("http_status")),
        ("timed_out", None, worker.Retry("timed_out")),
        ("lease_lost", None, worker.Drop("lease_lost")),
        ("price_changed", "none", worker.Fail("provider_changed")),
        ("entry_changed", "none", worker.Fail("provider_changed")),
        ("entry_not_found", "none", worker.Fail("provider_changed")),
        ("day_changed", "none", worker.Retry("day_changed")),
    ],
)
def test_what_an_attempt_the_egress_did_not_complete_does_to_the_job(
    reason: str, outcome: str | None, ends: Any
) -> None:
    assert probe._ended(egress.Blocked(reason, outcome)) == ends


def test_a_claim_s_step_covers_waiting_and_then_an_attempt() -> None:
    """The handler's step bounds it and its write-back (app.worker): it must hold waiting out any run in flight (its
    time limit and the grace), then one attempt, or the worker would end the process mid-probe."""
    assert probe.WAIT_BOUND > probe.TIMEOUT + egress.PROBE_GRACE
    assert (
        probe.handler(AppConfig.model_construct(database_url="postgresql://nobody@127.0.0.1:9/none")).step == probe.STEP
    )
    assert probe.STEP.total_seconds() > probe.WAIT_BOUND + probe.PAUSE + probe.TIMEOUT


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ({"status": 200}, ("succeeded", 1, None)),
        ({"status": 404}, ("failed", 1, "http_status")),  # the model said no: on the entry, no retry
        ({"status": 404, "body": b"{}", "announce": 100}, ("failed", 1, "http_status")),  # said no, body cut short
        ({"status": 503}, ("retry_wait", 1, "http_status")),  # says nothing of the entry
        ({"status": 200, "body": b"{}"}, ("failed", 1, "bad_reply")),  # no generation in it
    ],
    ids=["ok", "404", "404 cut short", "503", "no generation"],
)
def test_a_host_model_s_answer_through_the_adapter_decides_the_job(
    reply: dict[str, Any], expected: tuple[str, int, str | None], engine: Engine, live_config: AppConfig,
    live_db: LiveDatabase, make_account: Callable[..., Account], recorder: Callable[..., Recorder],
) -> None:  # fmt: skip
    """No fake: a host entry at a local endpoint, the request written and the reply read by the real adapter."""
    endpoint = recorder(**reply)
    url = f"http://127.0.0.1:{endpoint.port}/v1"
    config = cfg(live_config, HostModel(base_url=url, provider_type="openai_compatible", role="generation",
                                        model_name="g"))  # fmt: skip
    account = make_account()
    settings(live_db, account)
    provider = add_entry(live_db, account, "host", url, adapter="openai_compatible", model="g")
    job = queued(engine, live_db, account, provider, cents=0)  # a host entry's attempts cost nothing
    run_once(engine, config, account, None)
    assert job_row(live_db, job) == expected and len(endpoint.requests) == 1


def test_an_attempt_sends_what_the_entry_s_role_takes(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account]
) -> None:
    """A host embedding entry gets an embedding's request (`input`), and answers it."""
    config = cfg(live_config, HostModel(base_url=NOWHERE, provider_type="fake", role="embedding", model_name="fake-e"))
    account = make_account()
    settings(live_db, account)
    provider = add_entry(live_db, account, "host", NOWHERE, role="embedding", model="fake-e")
    job = queued(engine, live_db, account, provider, cents=0)
    fake = Fake()
    run_once(engine, config, account, fake)
    assert job_row(live_db, job) == ("succeeded", 1, None) and fake.calls == [(provider, probe.PURPOSE)]


def test_a_lease_lost_while_waiting_stops_the_attempt_at_once(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]]
) -> None:
    """The heartbeat says the lease is lost: the attempt stops waiting, deciding nothing more."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    earlier_run(
        live_db, account, provider, of_job(job_id), "running", reserved="0.19", result={"probe_outcome": "none"}
    )
    job = jobs.claim(engine, account.workspace_id, [probe.AI_PROBE], lease=LEASE)
    assert job is not None
    lost = threading.Event()
    lost.set()
    started = time.monotonic()
    ended = probe.run(engine, live_config, job, lost, fake=Fake(), pause=30.0)
    assert ended == worker.Drop("lease_lost") and time.monotonic() - started < 10


def test_a_refusal_by_the_last_hop_on_the_entry_fails_the_job(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account]
) -> None:
    """A host model listed at an address outside the instance's host networks: the last hop connects to nothing
    (address_not_allowed), which concerns the entry: failed, no retry."""
    url = "http://127.0.0.2:9/v1"  # loopback, yet outside host_networks (127.0.0.1/32)
    config = cfg(live_config, HostModel(base_url=url, provider_type="openai_compatible", role="generation",
                                        model_name="g"))  # fmt: skip
    account = make_account()
    settings(live_db, account)
    provider = add_entry(live_db, account, "host", url, adapter="openai_compatible", model="g")
    job = queued(engine, live_db, account, provider, cents=0)
    run_once(engine, config, account, None)
    assert job_row(live_db, job) == ("failed", 1, "address_not_allowed")
    assert outcomes(live_db, job) == [("failed", "failed")]


@pytest.mark.parametrize(
    "change",
    [
        'UPDATE provider_configs SET capabilities = \'{"prices": {"input": 100, "output": 101}}\' WHERE id = %s',
        "UPDATE provider_configs SET model_name = 'other' WHERE id = %s",
        "DELETE FROM provider_configs WHERE id = %s",
    ],
    ids=["repriced", "another model", "gone"],
)
def test_an_entry_changed_after_the_reservation_ends_the_job_provider_changed(
    change: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    entry: Callable[..., tuple[Account, uuid.UUID]], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Between the attempt's reservation and its last hop the entry is repriced, given another model, or deleted: the
    last hop sends nothing (price_changed, entry_changed, entry_not_found), and the job ends provider_changed, not
    retried, whatever attempts are left (ADR-036 point 6: another version than the one confirmed, whichever step saw
    it)."""
    account, provider = entry()
    job = queued(engine, live_db, account, provider)
    preparing = egress._prepare

    def prepare(*args: Any, **kwargs: Any) -> Any:
        prepared = preparing(*args, **kwargs)
        with live_db.admin() as su:
            su.execute(change, (provider,))
        return prepared

    monkeypatch.setattr(egress, "_prepare", prepare)
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job) == ("failed", 1, "provider_changed")
    assert fake.calls == [] and outcomes(live_db, job) == [("failed", "none")]


def test_a_lease_seen_lost_writes_nothing_back_though_the_database_renewed_it(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R1-02: the heartbeat's renewal commits, but its reply comes past the lease the worker last confirmed, so `lost`
    is set while the database still holds the lease for this worker. The attempt, waiting on a run in flight, stops
    and writes nothing back: the job stays running, with its token, its attempt and no error."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    earlier_run(
        live_db, account, provider, of_job(job_id), "running", reserved="0.19", result={"probe_outcome": "none"}
    )
    renewing = jobs.renew
    claimed_at = time.monotonic()

    def renew(*args: Any, **kwargs: Any) -> Any:
        renewed = renewing(*args, **kwargs)  # committed
        time.sleep(max(claimed_at + LEASE.total_seconds() + 0.5 - time.monotonic(), 0))  # its reply, past the lease
        return renewed

    monkeypatch.setattr(jobs, "renew", renew)
    job = jobs.claim(engine, account.workspace_id, [probe.AI_PROBE], lease=LEASE)
    assert job is not None
    fake = Fake()
    worker.run_job(engine, job, probe.handler(live_config, engine, fake=fake), LEASE, claimed_at)
    with live_db.admin() as su:
        token = su.execute("SELECT lease_token FROM jobs WHERE id = %s", (job_id,)).fetchone()
    assert job_row(live_db, job_id) == ("running", 1, None) and token == (job.lease_token,) and fake.calls == []


def test_a_role_read_while_the_entry_was_changed_is_read_again(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R1-03: the worker reads the entry's role while the entry is changed (embedding to generation), and it is
    changed back before the egress decides: the entry is the confirmed one, the request made for another role. Nothing
    is sent (role_changed, a run of none); the attempt reads the role again within the claim, and the entry answers an
    embedding's request."""
    config = cfg(live_config, HostModel(base_url=NOWHERE, provider_type="fake", role="embedding", model_name="fake-e"))
    account = make_account()
    settings(live_db, account)
    provider = add_entry(live_db, account, "host", NOWHERE, role="embedding", model="fake-e")
    job_id = queued(engine, live_db, account, provider, cents=0)
    making, made = probe.attempt, list[tuple[str, bool]]()

    def attempt(engine: Engine, job: jobs.Claimed) -> egress.Call:
        first = not made
        if first:
            with live_db.admin() as su:
                su.execute("UPDATE provider_configs SET role = 'generation' WHERE id = %s", (provider,))
        try:
            call = making(engine, job)
        finally:
            if first:
                with live_db.admin() as su:
                    su.execute("UPDATE provider_configs SET role = 'embedding' WHERE id = %s", (provider,))
        assert call.probe is not None
        made.append((call.probe.role, "messages" in call.payload))
        return call

    monkeypatch.setattr(probe, "attempt", attempt)
    fake = Fake()
    run_once(engine, config, account, fake)
    assert made == [("generation", True), ("embedding", False)]
    assert job_row(live_db, job_id) == ("succeeded", 1, None) and fake.calls == [(provider, probe.PURPOSE)]
    assert outcomes(live_db, job_id) == [("failed", "none"), ("succeeded", "ok")]


class Settling(Fake):
    """A fake that, once a request was written and before its reply is read, lets `settle` end another run."""

    def __init__(self, settle: Callable[[], None]) -> None:
        super().__init__()
        self.settle = settle

    def answer(self, request: Request) -> outbound.Reply:
        self.settle()
        return super().answer(request)


def end_earliest(live_db: LiveDatabase, job_id: uuid.UUID, state: str, result: dict[str, Any]) -> None:
    """The job's earliest run ends as `state`, its result added to."""
    with live_db.admin() as su:
        su.execute(
            "UPDATE ai_runs SET state = %s, actual_cost = 0, result = result || %s::jsonb WHERE id ="
            " (SELECT id FROM ai_runs WHERE job_id = %s ORDER BY created_at, id LIMIT 1)",
            (state, json.dumps(result), job_id),
        )


@pytest.mark.parametrize(
    ("then", "last", "expected"),
    [
        ("ok", True, ("succeeded", 3, None)),
        ("failed", False, ("failed", 1, "http_status")),
    ],
    ids=["ended ok", "ended failed"],
)
def test_a_run_that_ends_while_this_attempt_is_in_flight_decides_the_job(
    then: str | None, last: bool, expected: tuple[str, int, str | None], engine: Engine, live_config: AppConfig,
    live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
) -> None:  # fmt: skip
    """R2-01: an earlier attempt's run is in flight, reserving nothing, so this attempt goes too. While this attempt's
    request is in flight the earlier run ends ok (or failed on the entry); this attempt's own answer is a 503, which
    says nothing of the entry. The job ends as the run that ended says, on the job's last attempt too."""
    account, provider = entry("fake-down")
    job_id = queued(engine, live_db, account, provider)
    earlier_run(live_db, account, provider, of_job(job_id), "running", result={"probe_outcome": "none"})
    if last:
        with live_db.admin() as su:
            su.execute("UPDATE jobs SET attempt = max_attempts - 1 WHERE id = %s", (job_id,))
    ends = {
        "ok": ("succeeded", {"probe_outcome": "ok", "status": 200}),
        "failed": ("failed", {"probe_outcome": "failed", "error": "http_status", "status": 404}),
    }

    def settle() -> None:
        if then is not None:
            end_earliest(live_db, job_id, *ends[then])

    fake = Settling(settle)
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job_id) == expected and fake.calls == [(provider, probe.PURPOSE)]


@pytest.mark.parametrize(
    ("when", "last", "expected"),
    [
        ("after", False, ("succeeded", 1, None)),  # its run settled ok, the commit's reply lost
        ("before", True, ("running", 3, None)),  # nothing settled, on the job's last attempt: left to the reaper
        ("before", False, ("retry_wait", 1, "handler_error")),  # as any handler's exception
    ],
    ids=["settled, then lost", "last, nothing settled", "nothing settled"],
)
def test_an_attempt_the_database_failed_ends_by_the_job_s_runs(
    when: str, last: bool, expected: tuple[str, int, str | None], engine: Engine, live_config: AppConfig,
    live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R2-02: the egress raises the database's error, after its run was settled ok (the commit's reply lost) or before
    anything was recorded. A run that ended decides the job; else the job's last attempt writes nothing back."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    if last:
        with live_db.admin() as su:
            su.execute("UPDATE jobs SET attempt = max_attempts - 1 WHERE id = %s", (job_id,))
    sending = egress.send

    def send(*args: Any, **kwargs: Any) -> Any:
        if when == "after":
            sending(*args, **kwargs)
        raise OperationalError("COMMIT", None, Exception("the connection closed"))

    monkeypatch.setattr(egress, "send", send)
    run_once(engine, live_config, account, Fake())
    assert job_row(live_db, job_id) == expected


def test_a_lease_seen_lost_while_the_role_is_read_sends_nothing_more(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R2-03: the attempt waits on a run in flight. While it reads the entry's role again, the heartbeat says the lease
    is lost and the run in flight ends (none, at $0.01, so this attempt would now fit): nothing more is decided or
    sent."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    earlier_run(
        live_db, account, provider, of_job(job_id), "running", reserved="0.19", result={"probe_outcome": "none"}
    )
    job = jobs.claim(engine, account.workspace_id, [probe.AI_PROBE], lease=LEASE)
    assert job is not None
    lost = threading.Event()
    making, sending, sent = probe.attempt, egress.send, list[bool]()

    def attempt(engine: Engine, job: jobs.Claimed) -> egress.Call:
        call = making(engine, job)
        if sent:  # the second read
            end_earliest(live_db, job_id, "failed", {"probe_outcome": "none", "error": "http_status", "status": 503})
            lost.set()
        return call

    def send(*args: Any, **kwargs: Any) -> Any:
        sent.append(True)
        return sending(*args, **kwargs)

    monkeypatch.setattr(probe, "attempt", attempt)
    monkeypatch.setattr(egress, "send", send)
    fake = Fake()
    ended = probe.run(engine, live_config, job, lost, fake=fake, pause=0.01)
    assert ended == worker.Drop("lease_lost") and len(sent) == 1 and fake.calls == []


def last_attempt(live_db: LiveDatabase, job_id: uuid.UUID) -> None:
    """The job's next claim is its last."""
    with live_db.admin() as su:
        su.execute("UPDATE jobs SET attempt = max_attempts - 1 WHERE id = %s", (job_id,))


@pytest.mark.parametrize(("raises", "expected"), [(1, ("succeeded", 3, None)), (2, ("running", 3, None))])
def test_an_outcome_whose_write_back_raised_is_not_recorded_as_a_handler_error(
    raises: int, expected: tuple[str, int, str | None], engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    entry: Callable[..., tuple[Account, uuid.UUID]], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R3-01: on the job's last attempt its run ends ok, committed; writing the job's end back then raises the
    database's error, once or twice. It is written back once more: the job succeeds, or, raising again, stays running
    for the reaper. Never failed handler_error over a run that ended ok."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    last_attempt(live_db, job_id)
    completing, tried = jobs.complete, []

    def complete(*args: Any, **kwargs: Any) -> Any:
        tried.append(True)
        if len(tried) <= raises:
            raise OperationalError("UPDATE jobs", None, Exception("the connection closed"))
        return completing(*args, **kwargs)

    monkeypatch.setattr(jobs, "complete", complete)
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job_id) == expected and len(tried) == 2
    assert outcomes(live_db, job_id) == [("succeeded", "ok")] and fake.calls == [(provider, probe.PURPOSE)]


def test_a_role_read_the_database_failed_ends_by_the_job_s_runs(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R3-02: a run of the job already ended ok; on the job's last attempt, reading the entry's role raises the
    database's error. The run decides the job: succeeded, nothing sent."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    earlier_run(live_db, account, provider, of_job(job_id), "succeeded", result={"probe_outcome": "ok"})
    last_attempt(live_db, job_id)
    monkeypatch.setattr(probe, "READ_ROLE", f"{probe.READ_ROLE} AND 1 / 0 = 1")  # division by zero
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job_id) == ("succeeded", 3, None) and fake.calls == []


@pytest.mark.parametrize("decided", ["probe_failed", "probe_waits"])
def test_a_run_that_ends_ok_once_the_egress_decided_decides_the_job(
    decided: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    entry: Callable[..., tuple[Account, uuid.UUID]], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R3-03: the egress decides the attempt: a run of the job ended failed, or one in flight holds part of what is left
    past WAIT_BOUND (0 here). Before the attempt ends, the run in flight ends ok: the job succeeds, uncalled."""
    monkeypatch.setattr(probe, "WAIT_BOUND", 0.0)
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    held = of_job(job_id)
    if decided == "probe_failed":
        failed = {"probe_outcome": "failed", "error": "http_status", "status": 404}
        earlier_run(live_db, account, provider, held, "failed", actual="0.01", result=failed)
    earlier_run(live_db, account, provider, held, "running", reserved="0.19", result={"probe_outcome": "none"})
    sending, refused = egress.send, []

    def send(*args: Any, **kwargs: Any) -> Any:
        try:
            return sending(*args, **kwargs)
        except egress.Blocked as decision:
            refused.append(decision.reason)
            with live_db.admin() as su:
                su.execute(
                    "UPDATE ai_runs SET state = 'succeeded', actual_cost = 0.01, result = result"
                    " || '{\"probe_outcome\": \"ok\"}' WHERE job_id = %s AND state = 'running'",
                    (job_id,),
                )
            raise

    monkeypatch.setattr(egress, "send", send)
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert refused == [decided] and job_row(live_db, job_id) == ("succeeded", 1, None) and fake.calls == []


@pytest.mark.parametrize(("then", "expected"), [("ok", ("succeeded", 3, None)), ("none", ("failed", 3, "http_status"))])
def test_the_last_attempt_waits_for_a_run_in_flight_before_it_ends_the_job(
    then: str, expected: tuple[str, int, str | None], engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    entry: Callable[..., tuple[Account, uuid.UUID]], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R4-01: on the job's last attempt an earlier attempt's run is in flight, reserving nothing, so this attempt goes
    too; its own answer is a 503, which says nothing of the entry. Reading the job's runs again, the attempt finds that
    run in flight, the job still running; the run then ends ok or none, and the attempt's next read ends the job as it
    says (succeeded, or failed with its attempts used), sending nothing more."""
    account, provider = entry("fake-down")
    job_id = queued(engine, live_db, account, provider)
    earlier_run(live_db, account, provider, of_job(job_id), "running", result={"probe_outcome": "none"})
    last_attempt(live_db, job_id)
    ends = {
        "ok": ("succeeded", {"probe_outcome": "ok", "status": 200}),
        "none": ("failed", {"probe_outcome": "none", "error": "http_status", "status": 503}),
    }
    reading, seen = probe._runs, []

    def runs(engine: Engine, job: jobs.Claimed) -> Any:
        found = reading(engine, job)
        seen.append((found.in_flight, job_row(live_db, job_id)))
        if len(seen) == 1:  # the attempt found it in flight: it ends now
            end_earliest(live_db, job_id, *ends[then])
        return found

    monkeypatch.setattr(probe, "_runs", runs)
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert seen == [(True, ("running", 3, None)), (False, ("running", 3, None))]
    assert job_row(live_db, job_id) == expected and fake.calls == [(provider, probe.PURPOSE)]


def test_the_last_attempt_waits_for_a_run_in_flight_up_to_the_bound(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R4-01: as above, but the run stays in flight. On a clock the test moves (each read of the job's runs moves it to
    0, 40, 80, WAIT_BOUND - 0.1 and then WAIT_BOUND seconds past the attempt's start), the attempt keeps reading until
    the bound and only then leaves the job to the reaper: Drop, nothing written back, nothing more sent."""
    account, provider = entry("fake-down")
    job_id = queued(engine, live_db, account, provider)
    earlier_run(live_db, account, provider, of_job(job_id), "running", result={"probe_outcome": "none"})
    last_attempt(live_db, job_id)
    job = jobs.claim(engine, account.workspace_id, [probe.AI_PROBE], lease=LEASE)
    assert job is not None
    clock, marks = [0.0], [0.0, 40.0, 80.0, probe.WAIT_BOUND - 0.1, probe.WAIT_BOUND]
    monkeypatch.setattr(probe, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    reading, read = probe._runs, []

    def runs(engine: Engine, job: jobs.Claimed) -> Any:
        found = reading(engine, job)
        read.append(found.in_flight)
        clock[0] = marks[len(read) - 1]  # past the fifth read: IndexError, the attempt raised
        return found

    monkeypatch.setattr(probe, "_runs", runs)
    fake = Fake()
    ended = probe.run(engine, live_config, job, threading.Event(), fake=fake, pause=0.01)
    assert ended == worker.Drop("http_status") and read == [True] * len(marks)
    assert job_row(live_db, job_id) == ("running", 3, None) and fake.calls == [(provider, probe.PURPOSE)]


@pytest.mark.parametrize("found", ["reading the role", "reading the runs again"])
def test_a_role_found_unsafe_by_a_probe_s_connection_stops_the_worker(
    found: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    entry: Callable[..., tuple[Account, uuid.UUID]], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R4-02: on the job's last attempt a connection of the probe's finds the database role unsafe, reading the
    entry's role (a run of the job already ended ok, readable on another connection), or reading the job's runs again
    after the egress raised the database's error. Nothing is written back and the worker's fatal flag is set (its
    cycle stops on it); the job stays running."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    if found == "reading the role":
        earlier_run(live_db, account, provider, of_job(job_id), "succeeded", result={"probe_outcome": "ok"})
    last_attempt(live_db, job_id)
    made: list[bool] = []
    unsafe_at = 1 if found == "reading the role" else 2

    def unsafe_once(conn: Any, **kwargs: Any) -> None:
        made.append(True)
        if len(made) == unsafe_at:
            raise RuntimeRoleError("found by a new connection")
        set_context(conn, **kwargs)

    def send(*args: Any, **kwargs: Any) -> Any:
        raise OperationalError("COMMIT", None, Exception("the connection closed"))

    monkeypatch.setattr(probe, "set_context", unsafe_once)
    if found == "reading the runs again":
        monkeypatch.setattr(egress, "send", send)
    try:
        run_once(engine, live_config, account, Fake())
        assert worker._Fatal.found.is_set()
    finally:
        worker._Fatal.found.clear()
    assert job_row(live_db, job_id) == ("running", 3, None) and len(made) == unsafe_at


def test_a_role_found_unsafe_by_the_last_decision_stops_the_worker(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """A probe's last decision, on a new connection, finds the database role unsafe, before anything is written, and
    recording the run would raise the database's error. The worker's fatal flag is set (its cycle stops on it): the
    egress wrote nothing more and let the error go on as it is. The job stays running, its run as reserved, to the
    job's lease; the fake was not reached. R2-01: the handler has an engine of its own, as in production, so the
    heartbeat's connections are not in the pool the decision takes a new one from."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    found, fake = RuntimeRoleError("found by a new connection"), Fake()
    calls = create_db_engine(live_config.database_url, pool_size=2)  # the runtime role
    try:
        recorded = unsafe_last_decision(monkeypatch, calls, found, recording_fails=True)
        run_once(engine, live_config, account, fake, calls)
        assert worker._Fatal.found.is_set()
    finally:
        worker._Fatal.found.clear()
        calls.dispose()
    assert recorded == [] and fake.calls == [] and job_row(live_db, job_id) == ("running", 1, None)
    assert outcomes(live_db, job_id) == [("running", "none")]  # as reserved: not settled


def test_a_definite_result_by_the_last_hop_ends_the_job_through_the_worker(
    engine: Engine,
    live_config: AppConfig,
    live_db: LiveDatabase,
    entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Through the worker, on the job's last attempt: an earlier attempt's run, in flight at this one's reservation,
    ends ok between the reservation and the last hop (the same run, updated: R5-03). Nothing is sent; this attempt's
    run is settled at 0 as `probe_settled`, `none`, and the job succeeds by the earlier run."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    last_attempt(live_db, job_id)
    earlier_one = in_flight(live_db, account, provider, of_job(job_id))
    between(monkeypatch, lambda: ends(live_db, earlier_one, "succeeded", {"probe_outcome": "ok", "status": 200}))
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job_id) == ("succeeded", 3, None) and fake.calls == []
    with live_db.admin() as su:
        runs = su.execute(
            "SELECT id, state, result, actual_cost FROM ai_runs WHERE job_id = %s ORDER BY created_at, id", (job_id,)
        ).fetchall()
    assert [(state, result["probe_outcome"]) for _, state, result, _ in runs] == [
        ("succeeded", "ok"),
        ("failed", "none"),
    ]
    assert runs[0][0] == earlier_one and runs[1][2]["error"] == "probe_settled" and runs[1][3] == 0


@pytest.mark.parametrize(
    ("url", "unchanged"),
    [
        ("http://127.0.0.2:9/v1", ("failed", 1, "address_not_allowed")),  # outside host_networks: refused
        ("http://127.0.0.1:9/v1", ("retry_wait", 1, "connection_failed")),  # allowed, nothing listening: retried
    ],
    ids=["an address not allowed", "nothing listening"],
)
def test_another_version_seen_by_a_last_hop_that_wrote_nothing_ends_the_job_provider_changed(
    url: str, unchanged: tuple[str, int, str], engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    make_account: Callable[..., Account], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R1-02 (4c-1): the entry is given another model after the attempt's reservation, and its last hop ends before
    its last decision, nothing written: refused (`address_not_allowed`) or not connected (`connection_failed`). The
    decision's checks are made all the same and come first: the job ends `provider_changed`, `none`, not retried
    (ADR-036 point 6: another version than the one confirmed, whichever step saw it). With the entry unchanged, the
    same attempt ends as `unchanged`."""
    config = cfg(live_config, HostModel(base_url=url, provider_type="openai_compatible", role="generation",
                                        model_name="g"))  # fmt: skip
    account = make_account()
    settings(live_db, account)
    provider = add_entry(live_db, account, "host", url, adapter="openai_compatible", model="g")
    job = queued(engine, live_db, account, provider, cents=0)
    keyed: list[object] = []  # each time the last decision gives the headers, the entry's key opened (R2-01)
    credentials = egress._credentials

    def counted(*args: Any) -> Any:
        keyed.append(args)
        return credentials(*args)

    monkeypatch.setattr(egress, "_credentials", counted)
    run_once(engine, config, account, None)
    assert job_row(live_db, job) == unchanged

    again = queued(engine, live_db, account, provider, cents=0)  # the first, if retried, is not due yet

    def another_model() -> None:
        with live_db.admin() as su:
            su.execute("UPDATE provider_configs SET model_name = 'other' WHERE id = %s", (provider,))

    between(monkeypatch, another_model)
    run_once(engine, config, account, None)
    assert job_row(live_db, again) == ("failed", 1, "provider_changed")
    assert outcomes(live_db, again) == [("failed", "none")]
    assert keyed == []  # the checks made after all read no key: nothing was going to be written


def test_checks_after_all_that_cannot_be_made_in_time_leave_the_refusal_as_it_was(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R1-02 (4c-1), the other side: a last hop refused before its last decision (`address_not_allowed`) whose own
    checks cannot be made in time: another transaction gives the entry another model and holds its row until the
    attempt has ended (10 seconds at most), the checks' time cut to half a second. The attempt ends within a few
    seconds, the row still held (R4-03: checks that waited for it would end only once it is let go), and the refusal
    stands: the job fails `address_not_allowed`; a check out of time taken for a refusal would retry it."""
    url = "http://127.0.0.2:9/v1"  # loopback, yet outside host_networks (127.0.0.1/32)
    config = cfg(live_config, HostModel(base_url=url, provider_type="openai_compatible", role="generation",
                                        model_name="g"))  # fmt: skip
    account = make_account()
    settings(live_db, account)
    provider = add_entry(live_db, account, "host", url, adapter="openai_compatible", model="g")
    job = queued(engine, live_db, account, provider, cents=0)
    monkeypatch.setattr(egress, "CHECKED_AFTER_ALL", 0.5)
    held, release = threading.Event(), threading.Event()

    def holding() -> None:
        with live_db.admin() as holder:
            holder.execute("BEGIN")
            holder.execute("UPDATE provider_configs SET model_name = 'other' WHERE id = %s", (provider,))
            held.set()
            release.wait(10)
            holder.execute("COMMIT")

    holder = threading.Thread(target=holding)

    def hold() -> None:
        holder.start()
        assert held.wait(10)

    between(monkeypatch, hold)
    attempted, attempting = [], probe.run

    def timed(*args: Any, **kwargs: Any) -> worker.Outcome:
        try:
            return attempting(*args, **kwargs)
        finally:  # the attempt's end, the row still held; writing it back waits for the row (T029 slice 4c-2b)
            attempted.append((time.monotonic() - started, holder.is_alive()))
            release.set()

    monkeypatch.setattr(probe, "run", timed)
    try:
        started = time.monotonic()
        run_once(engine, config, account, None)
    finally:
        release.set()
        holder.join(10)
    assert len(attempted) == 1 and attempted[0][0] < 5 and attempted[0][1]
    assert job_row(live_db, job) == ("failed", 1, "address_not_allowed")
    assert outcomes(live_db, job) == [("failed", "failed")]
    assert probe_record(live_db, provider) is None  # the entry's model changed meanwhile: not this version's result


def test_what_checks_after_all_find_in_time_counts_however_long_the_connection_takes_to_let_go(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R4-02 (4c-1): the probe's own checks, after a last hop refused before its last decision, find at once that the
    lease is gone; ending their transaction then takes past their time (0.6 seconds, the time cut to half a second).
    What they found in time counts: the run is recorded `lease_lost`, `none`, not as the refusal (`failed`)."""
    url = "http://127.0.0.2:9/v1"  # loopback, yet outside host_networks (127.0.0.1/32)
    config = cfg(live_config, HostModel(base_url=url, provider_type="openai_compatible", role="generation",
                                        model_name="g"))  # fmt: skip
    account = make_account()
    settings(live_db, account)
    provider = add_entry(live_db, account, "host", url, adapter="openai_compatible", model="g")
    job = queued(engine, live_db, account, provider, cents=0)
    monkeypatch.setattr(egress, "CHECKED_AFTER_ALL", 0.5)
    armed: list[int] = []  # the thread whose next transaction end is slow, once

    def slow_end(*args: Any) -> None:
        if armed and armed[0] == threading.get_ident():
            armed.clear()
            time.sleep(0.6)

    def lose_the_lease() -> None:
        with live_db.admin() as su:
            su.execute("UPDATE jobs SET lease_token = gen_random_uuid() WHERE id = %s", (job,))
        armed.append(threading.get_ident())

    between(monkeypatch, lose_the_lease)
    event.listen(engine, "commit", slow_end)
    event.listen(engine, "rollback", slow_end)
    try:
        run_once(engine, config, account, None)
    finally:
        event.remove(engine, "commit", slow_end)
        event.remove(engine, "rollback", slow_end)
    assert armed == []  # the slow end happened
    assert outcomes(live_db, job) == [("failed", "none")]
    with live_db.admin() as su:
        error = su.execute("SELECT result->>'error' FROM ai_runs WHERE job_id = %s", (job,)).fetchone()
    assert error == ("lease_lost",)


@pytest.mark.parametrize(
    ("url", "ended", "recorded"),
    [
        ("http://127.0.0.2:9/v1", ("failed", 1, "address_not_allowed"), ("failed", "failed")),
        ("http://127.0.0.1:9/v1", ("retry_wait", 1, "handler_error"), ("failed", "none")),
    ],
    ids=["an address not allowed", "nothing listening"],
)
def test_checks_after_all_that_fail_leave_the_run_recorded_as_it_ended(
    url: str, ended: tuple[str, int, str], recorded: tuple[str, str], engine: Engine, live_config: AppConfig,
    live_db: LiveDatabase, make_account: Callable[..., Account], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R2-02 (4c-1): the probe's own checks, made after a last hop that wrote nothing, raise a database error (the
    connection lost, say). The run is recorded first as the attempt ended, settled, not left reserved; the error then
    goes to the handler, which ends the job by the job's runs: failed by the refusal, which concerns the entry, or
    retried as a handler's error."""
    config = cfg(live_config, HostModel(base_url=url, provider_type="openai_compatible", role="generation",
                                        model_name="g"))  # fmt: skip
    account = make_account()
    settings(live_db, account)
    provider = add_entry(live_db, account, "host", url, adapter="openai_compatible", model="g")
    job = queued(engine, live_db, account, provider, cents=0)

    def lost(*args: Any) -> Any:
        raise OperationalError("SELECT", None, Exception("the connection closed"))

    monkeypatch.setattr(egress, "_probe_checks", lost)
    run_once(engine, config, account, None)
    assert job_row(live_db, job) == ended
    assert outcomes(live_db, job) == [recorded]


def test_an_unsafe_role_found_by_checks_after_all_stops_the_worker_writing_nothing(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R3-01 (4c-1): the probe's own checks, made after a last hop that wrote nothing, find the database role unsafe.
    Nothing more is written with it (recording the run could fail too, and hide the error): the error reaches the
    worker as it is, which stops; the job and its run are left as they were, to the lease."""
    url = "http://127.0.0.2:9/v1"  # loopback, yet outside host_networks (127.0.0.1/32)
    config = cfg(live_config, HostModel(base_url=url, provider_type="openai_compatible", role="generation",
                                        model_name="g"))  # fmt: skip
    account = make_account()
    settings(live_db, account)
    provider = add_entry(live_db, account, "host", url, adapter="openai_compatible", model="g")
    job = queued(engine, live_db, account, provider, cents=0)

    def unsafe(*args: Any) -> Any:
        raise RuntimeRoleError("found by the checks made after all")

    monkeypatch.setattr(egress, "_probe_checks", unsafe)
    try:
        run_once(engine, config, account, None)
        assert worker._Fatal.found.is_set()
    finally:
        worker._Fatal.found.clear()
    assert job_row(live_db, job) == ("running", 1, None)
    assert outcomes(live_db, job) == [("running", "none")]  # as reserved: not settled


def test_what_checks_after_all_find_past_their_time_leaves_the_attempt_as_it_ended(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R3-02 (4c-1): the probe's own checks, after a last hop that could not connect, find another version, but only
    once their time (cut to half a second) is past: the last of them, the version, is worked out after its statement
    (made to take 0.6 seconds here). Too late to count: the attempt ends as it did, `connection_failed`, retried."""
    url = "http://127.0.0.1:9/v1"  # allowed, nothing listening
    config = cfg(live_config, HostModel(base_url=url, provider_type="openai_compatible", role="generation",
                                        model_name="g"))  # fmt: skip
    account = make_account()
    settings(live_db, account)
    provider = add_entry(live_db, account, "host", url, adapter="openai_compatible", model="g")
    job = queued(engine, live_db, account, provider, cents=0)
    monkeypatch.setattr(egress, "CHECKED_AFTER_ALL", 0.5)

    def slow(*args: Any) -> str:
        time.sleep(0.6)
        return "another version"

    between(monkeypatch, lambda: monkeypatch.setattr(fingerprint, "version", slow))
    run_once(engine, config, account, None)
    assert job_row(live_db, job) == ("retry_wait", 1, "connection_failed")
    assert outcomes(live_db, job) == [("failed", "none")]


# T029 slice 4c-2: a probe job ends by its runs, read under the job's row lock in the transaction that ends it (the
# job type's `ends`), which settling a run takes first (ADR-036 point 6). A run that settles once the attempt's handler
# has read the runs for the last time is seen by the write-back; the reaper asks the same of a job whose last lease
# passed, and waits while a run of it is in flight within its grace.


BLOCKED_BY = "SELECT count(*) FROM pg_stat_activity WHERE pid = %s AND %s = ANY(pg_blocking_pids(pid))"


def settling_first(
    engine: Engine, live_db: LiveDatabase, monkeypatch: pytest.MonkeyPatch, run: uuid.UUID, state: str,
    result: dict[str, Any], also: tuple[str, tuple[Any, ...]] | None = None,
) -> list[bool]:  # fmt: skip
    """As the worker writes the attempt back (jobs.fail), another transaction settles `run` as a settlement does: the
    job's row locked first, then the run, checked at the database's time when it ended ok or failed; then `also`, if
    given. It commits once the write-back's own session (the one that takes the job's row lock in the write-back's
    thread, not the heartbeat's) waits for that row, or after 10 seconds. Returns a list that holds, once it committed,
    whether the write-back was seen waiting (R1-02, 4c-2a)."""
    failing, seen = jobs.fail, []

    def fail(*args: Any, **kwargs: Any) -> Any:
        caller, pids = threading.get_ident(), []

        def taking_the_row(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
            taking = statement.lstrip().startswith("SELECT 1 FROM jobs WHERE id =") and "FOR NO KEY UPDATE" in statement
            if threading.get_ident() == caller and taking:
                pids.append(cursor.connection.info.backend_pid)

        with live_db.admin() as holder, live_db.admin() as watcher:
            holder.execute("BEGIN")
            holder.execute(
                "SELECT 1 FROM jobs j JOIN ai_runs r ON r.job_id = j.id WHERE r.id = %s FOR NO KEY UPDATE OF j", (run,)
            )
            holder.execute(
                "UPDATE ai_runs SET state = %s, result = %s::jsonb || CASE WHEN %s"
                " THEN jsonb_build_object('checked_at', clock_timestamp()) ELSE '{}'::jsonb END WHERE id = %s",
                (state, json.dumps(result), result.get("probe_outcome") in ("ok", "failed"), run),
            )
            if also is not None:
                holder.execute(*also)

            def commit_once_waited() -> None:
                waited, deadline = False, time.monotonic() + 10
                try:
                    while not waited and time.monotonic() < deadline:
                        if pids:
                            found = watcher.execute(BLOCKED_BY, (pids[0], holder.info.backend_pid)).fetchone()
                            waited = found == (1,)
                        time.sleep(0.02)
                finally:
                    holder.execute("COMMIT")
                    seen.append(waited)

            event.listen(engine, "before_cursor_execute", taking_the_row)
            releasing = threading.Thread(target=commit_once_waited)
            releasing.start()
            try:
                return failing(*args, **kwargs)
            finally:
                releasing.join(15)
                event.remove(engine, "before_cursor_execute", taking_the_row)

    monkeypatch.setattr(jobs, "fail", fail)
    return seen


@pytest.mark.parametrize(
    ("settled", "ended"),
    [
        (("succeeded", {"probe_outcome": "ok", "status": 200}), ("succeeded", 1, None)),
        (("failed", {"probe_outcome": "failed", "error": "bad_reply", "status": 200}), ("failed", 1, "bad_reply")),
        (("failed", {"probe_outcome": "none", "error": "timed_out"}), ("retry_wait", 1, "http_status")),
    ],
    ids=["ok", "failed", "none"],
)
def test_a_run_settled_as_the_attempt_is_written_back_decides_the_job(
    settled: tuple[str, dict[str, Any]], ended: tuple[str, int, str | None], engine: Engine, live_config: AppConfig,
    live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """An earlier attempt's run is in flight; this attempt is answered 503 (`none`), and its handler, seeing nothing
    definite, retries. As the retry is written back, the earlier run's settlement holds the job's row and commits once
    the write-back waits for it: the write-back reads the runs under that lock and so sees it. Ok ends the job
    succeeded, failed ends it failed with that run's error, `none` leaves the retry as it was."""
    account, provider = entry("fake-flaky")
    job_id = queued(engine, live_db, account, provider, cents=50)  # $0.50: room for one more attempt after this one
    earlier_one = in_flight(live_db, account, provider, of_job(job_id))
    waited = settling_first(engine, live_db, monkeypatch, earlier_one, *settled)
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert waited == [True] and len(fake.calls) == 1
    assert job_row(live_db, job_id) == ended


@pytest.mark.parametrize(
    ("settled", "ended"),
    [
        (("succeeded", {"probe_outcome": "ok", "status": 200}), ("succeeded", 1, None)),
        (
            ("failed", {"probe_outcome": "failed", "error": "bad_reply", "status": 200}),
            ("failed", 1, "provider_changed"),
        ),
    ],
    ids=["ok", "failed"],
)
def test_a_run_settled_as_a_failure_is_written_back_ends_it_succeeded_only_if_ok(
    settled: tuple[str, dict[str, Any]], ended: tuple[str, int, str | None], engine: Engine, live_config: AppConfig,
    live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The attempt ends the job failed, no retry (`provider_changed`: the entry given another model since the probe was
    confirmed) while an earlier attempt's run, in flight, settles as the failure is written back. A run that ended ok,
    a probe of the version confirmed, ends the job succeeded (ADR-036 point 6: an ok decides the job); one that ended
    failed leaves the failure's own code. R1-03 (4c-2b): the entry is given its model back as the run settles, so it is
    the version confirmed again when the end is written: the ok is written to it, while a job that ended
    `provider_changed` leaves the entry's health as it was, though its run failed."""
    account, provider = entry()
    version = confirmed(live_db, provider)
    earlier = {"healthy": True, "checked_at": "2026-01-01T00:00:00+00:00", "job_id": str(uuid.uuid4()),
               "run_id": str(uuid.uuid4()), "version": version}  # fmt: skip
    with live_db.admin() as su:
        named = su.execute("SELECT model_name FROM provider_configs WHERE id = %s", (provider,)).fetchone()
        su.execute("UPDATE provider_configs SET capabilities = jsonb_set(capabilities, '{probe}', %s::jsonb)"
                   " WHERE id = %s", (json.dumps(earlier), provider))  # fmt: skip
    assert named is not None and named[0] != "other"
    job_id = queued(engine, live_db, account, provider)
    earlier_one = in_flight(live_db, account, provider, of_job(job_id))
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET model_name = 'other' WHERE id = %s", (provider,))
    back = ("UPDATE provider_configs SET model_name = %s WHERE id = %s", (named[0], provider))
    waited = settling_first(engine, live_db, monkeypatch, earlier_one, *settled, also=back)
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert waited == [True] and fake.calls == []
    assert job_row(live_db, job_id) == ended
    assert confirmed(live_db, provider) == version
    if ended[0] == "succeeded":
        expected = as_recorded(True, checked(live_db, earlier_one), job_id, earlier_one, version)
    else:
        expected = earlier
    assert probe_record(live_db, provider) == expected


def last_claim(engine: Engine, live_db: LiveDatabase, account: Account, job_id: uuid.UUID) -> jobs.Claimed:
    """The job claimed for its last attempt."""
    last_attempt(live_db, job_id)
    job = jobs.claim(engine, account.workspace_id, [probe.AI_PROBE], lease=LEASE)
    assert job is not None and job.id == job_id
    return job


def expired_last_claim(engine: Engine, live_db: LiveDatabase, account: Account, job_id: uuid.UUID) -> jobs.Claimed:
    """The job claimed for its last attempt, its lease then run out."""
    job = last_claim(engine, live_db, account, job_id)
    with live_db.admin() as su:
        su.execute("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s", (job_id,))
    return job


@pytest.mark.parametrize(
    ("run", "ended"),
    [
        (("succeeded", {"probe_outcome": "ok", "status": 200}, 0), ("succeeded", 3, None)),
        (("failed", {"probe_outcome": "failed", "error": "bad_reply"}, 0), ("failed", 3, "bad_reply")),
        (("running", {}, 0), ("running", 3, None)),  # in flight: left to the next round
        (("running", {}, int(probe.TIMEOUT) + 45), ("running", 3, None)),  # past its call's limit, within the grace
        (("running", {}, int(probe.TIMEOUT + egress.PROBE_GRACE) + 10), ("failed", 3, "lease_expired")),
        (("failed", {"probe_outcome": "none", "error": "timed_out"}, 0), ("failed", 3, "lease_expired")),
        (None, ("failed", 3, "lease_expired")),
    ],
    ids=["ok", "failed", "in flight", "within its grace", "past its grace", "none", "no run"],
)
def test_the_reaper_ends_a_probe_whose_last_lease_passed_by_its_runs(
    run: tuple[str, dict[str, Any], int] | None, ended: tuple[str, int, str | None], engine: Engine,
    live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
) -> None:  # fmt: skip
    """A probe job's last lease passed (its worker gone, say). The reaper ends it as its runs say: succeeded on one
    that ended ok, failed with the error of one that ended failed; one still in flight within its call's time limit and
    the grace (R1-01 of 4c-2a: past its call's limit, within the grace too) keeps it running for the next round; past
    the grace, or with nothing definite, failed `lease_expired`."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    job = expired_last_claim(engine, live_db, account, job_id)
    if run is not None:
        earlier_run(live_db, account, provider, job, run[0], reserved=str(CEILING), result=run[1], age=run[2])
    reaped = jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ended
    assert (job_id in reaped) == (ended[0] != "running")


def test_the_reaper_leaves_a_probe_whose_row_a_settlement_holds_for_the_next_round(
    engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]]
) -> None:
    """A probe job's last lease passed while a run of it is being settled: the settlement holds the job's row and has
    the run ended ok, not committed yet. The reaper does not wait for that row at all (none of its sessions is seen
    blocked by the settlement), nor end the job without it: the job stays running. Once the settlement commits, the
    next round ends the job succeeded. R2-01 (4c-2a): the reaping runs beside the settlement, which lets the row go
    before the reaping is joined, however long it takes."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    job = expired_last_claim(engine, live_db, account, job_id)
    earlier_one = in_flight(live_db, account, provider, job)
    reaped: list[object] = []

    def reap() -> None:
        try:
            reaped.append(jobs.reap(engine, account.workspace_id))
        except Exception as exc:  # inspected below
            reaped.append(exc)

    with live_db.admin() as holder, live_db.admin() as watcher:
        holder.execute("BEGIN")
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR NO KEY UPDATE", (job_id,))
        holder.execute("UPDATE ai_runs SET state = 'succeeded', result = %s WHERE id = %s",
                       (json.dumps({"probe_outcome": "ok", "status": 200}), earlier_one))  # fmt: skip
        reaping = threading.Thread(target=reap)
        waited, deadline = False, time.monotonic() + 10
        try:
            reaping.start()
            while reaping.is_alive() and time.monotonic() < deadline:
                found = watcher.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))",
                    (holder.info.backend_pid,),
                ).fetchone()
                waited = waited or found != (0,)
                time.sleep(0.01)
            ended_while_held = not reaping.is_alive()
            while_held = job_row(live_db, job_id)
        finally:
            holder.execute("COMMIT")
            reaping.join(10)
    assert ended_while_held and not waited and reaped == [[]] and while_held == ("running", 3, None)
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("succeeded", 3, None)


def settled_now(live_db: LiveDatabase, run: uuid.UUID, state: str, result: dict[str, Any]) -> None:
    """That run is settled now, as a settlement records it: its state, its result and the database's time it was
    checked at."""
    with live_db.admin() as su:
        su.execute(
            "UPDATE ai_runs SET state = %s,"
            " result = result || %s::jsonb || jsonb_build_object('checked_at', clock_timestamp()) WHERE id = %s",
            (state, json.dumps(result), run),
        )


@pytest.mark.parametrize("ok_first", [True, False], ids=["ok first", "failed first"])
def test_the_reaper_ends_a_probe_with_a_run_ended_ok_succeeded_whatever_else_failed(
    ok_first: bool, engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]]
) -> None:
    """R2-02 (4c-2a): its lease handed over, the earlier attempt and the one that took over both wrote their requests;
    one run ended failed, the other ok, before the last lease passed. An ok decides the job (ADR-036 point 6: an ok
    ends it succeeded), in whichever order they were settled (R4-01: the runs made in the same order, settled in
    either, each checked at the database's time). R5-01: both settled while the last lease held, which then runs out
    (its worker gone before it wrote the job's end back)."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    job = last_claim(engine, live_db, account, job_id)
    ok_one = earlier_run(live_db, account, provider, job, "running", reserved=str(CEILING), age=20)
    failed_one = earlier_run(live_db, account, provider, job, "running", reserved=str(CEILING), age=10)
    settling = [(ok_one, "succeeded", {"probe_outcome": "ok", "status": 200}),
                (failed_one, "failed", {"probe_outcome": "failed", "error": "bad_reply", "status": 200})]  # fmt: skip
    for run, state, result in settling if ok_first else reversed(settling):
        settled_now(live_db, run, state, result)
    with live_db.admin() as su:
        later = su.execute(
            "SELECT id FROM ai_runs WHERE job_id = %s ORDER BY (result->>'checked_at')::timestamptz DESC LIMIT 1",
            (job_id,),
        ).fetchone()
    assert later == ((failed_one,) if ok_first else (ok_one,))
    with live_db.admin() as su:  # the lease, still held once both were settled, runs out now (closing check)
        ran_out = su.execute(
            "UPDATE jobs SET lease_expires_at = clock_timestamp()"
            " WHERE id = %s AND state = 'running' AND lease_expires_at > clock_timestamp() RETURNING id",
            (job_id,),
        ).fetchone()
        before = su.execute(
            "SELECT bool_and((r.result->>'checked_at')::timestamptz < j.lease_expires_at) FROM ai_runs r"
            " JOIN jobs j ON j.id = r.job_id WHERE r.job_id = %s",
            (job_id,),
        ).fetchone()
    assert ran_out == (job_id,) and before == (True,)
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("succeeded", 3, None)


@pytest.mark.parametrize(
    ("then", "ended"), [("ok", ("succeeded", 3, None)), ("past its grace", ("failed", 3, "bad_reply"))]
)
def test_the_reaper_waits_for_a_run_in_flight_beside_one_that_ended_failed(
    then: str, ended: tuple[str, int, str | None], engine: Engine, live_db: LiveDatabase,
    entry: Callable[..., tuple[Account, uuid.UUID]],
) -> None:  # fmt: skip
    """R3-01 (4c-2a): its lease handed over, one run of the job ended failed while another is still in flight within
    its grace as the last lease passes. The reaper does not end the job failed yet (ADR-036 point 6: not while a run
    is in flight within its grace), as that run may still end ok. Once it ends ok, the next round ends the job
    succeeded; once the grace passes with no result, failed with the failed run's error."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    job = expired_last_claim(engine, live_db, account, job_id)
    earlier_run(live_db, account, provider, job, "failed", reserved=str(CEILING),
                result={"probe_outcome": "failed", "error": "bad_reply", "status": 200}, age=20)  # fmt: skip
    still = in_flight(live_db, account, provider, job)
    assert job_id not in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("running", 3, None)
    if then == "ok":
        ends(live_db, still, "succeeded", {"probe_outcome": "ok", "status": 200})
    else:
        with live_db.admin() as su:
            su.execute("UPDATE ai_runs SET created_at = now() - make_interval(secs => %s) WHERE id = %s",
                       (probe.TIMEOUT + egress.PROBE_GRACE + 10, still))  # fmt: skip
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ended


# T029 slice 4c-2b: how a probe job ended is written to its entry's capabilities (`probe`), in the transaction that
# ends it, by the run that decided it, only for the version confirmed, and only over an older result (ADR-036 point 6,
# write-back).


def probe_record(live_db: LiveDatabase, entry: uuid.UUID) -> Any:
    with live_db.admin() as su:
        found = su.execute("SELECT capabilities->'probe' FROM provider_configs WHERE id = %s", (entry,)).fetchone()
    assert found is not None
    return found[0]


def deciding(live_db: LiveDatabase, job_id: uuid.UUID, outcome: str) -> tuple[uuid.UUID, str]:
    """The first run of the job that ended so, and when it was checked, as the run records it."""
    with live_db.admin() as su:
        found = su.execute(
            "SELECT id, result->>'checked_at' FROM ai_runs WHERE job_id = %s AND result->>'probe_outcome' = %s"
            " ORDER BY created_at, id LIMIT 1",
            (job_id, outcome),
        ).fetchone()
    assert found is not None and found[1] is not None
    return found[0], found[1]


def as_recorded(healthy: bool, checked_at: str, job_id: uuid.UUID, run: uuid.UUID, version: str) -> dict[str, Any]:
    """The record as written: its time the deciding run's own text (R2-01)."""
    return {"healthy": healthy, "checked_at": checked_at, "job_id": str(job_id), "run_id": str(run), "version": version}


@pytest.mark.parametrize("ended", ["ok", "failed"])
def test_how_a_probe_ended_on_its_entry_is_written_to_the_entry(
    ended: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    entry: Callable[..., tuple[Account, uuid.UUID]],
) -> None:  # fmt: skip
    """Answered: the job succeeded, written back by complete, and the entry is healthy. Refused on the entry (disabled):
    the job failed, written back by fail, and the entry is not healthy. Either way the record holds when the deciding
    run was checked, the job's and the run's ids, and the version probed."""
    account, provider = entry()
    version = confirmed(live_db, provider)
    job_id = queued(engine, live_db, account, provider)
    if ended == "failed":
        with live_db.admin() as su:
            su.execute("UPDATE provider_configs SET enabled = false WHERE id = %s", (provider,))
    run_once(engine, live_config, account, Fake())
    assert job_row(live_db, job_id)[0] == ("succeeded" if ended == "ok" else "failed")
    run, checked_at = deciding(live_db, job_id, ended)
    expected = as_recorded(ended == "ok", checked_at, job_id, run, version)
    assert probe_record(live_db, provider) == expected


@pytest.mark.parametrize("how", ["another model", "too little allowed", "reaped with no run"])
def test_a_probe_that_ended_on_no_result_of_its_entry_leaves_the_entry_s_record(
    how: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    entry: Callable[..., tuple[Account, uuid.UUID]],
) -> None:  # fmt: skip
    """`provider_changed`, `max_cost_exhausted`, `lease_expired`: nothing was learnt of the entry, and the result an
    earlier probe wrote stays as it was."""
    account, provider = entry()
    earlier = {"healthy": True, "checked_at": "2026-01-01T00:00:00+00:00", "job_id": str(uuid.uuid4()),
               "run_id": str(uuid.uuid4()), "version": confirmed(live_db, provider)}  # fmt: skip
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET capabilities = jsonb_set(capabilities, '{probe}', %s::jsonb)"
                   " WHERE id = %s", (json.dumps(earlier), provider))  # fmt: skip
    job_id = queued(engine, live_db, account, provider, cents=5 if how == "too little allowed" else 29)
    if how == "reaped with no run":
        expired_last_claim(engine, live_db, account, job_id)
        assert job_id in jobs.reap(engine, account.workspace_id)
    else:
        if how == "another model":
            with live_db.admin() as su:
                su.execute("UPDATE provider_configs SET model_name = 'other' WHERE id = %s", (provider,))
        run_once(engine, live_config, account, Fake())
    code = {"another model": "provider_changed", "too little allowed": "max_cost_exhausted"}.get(how, "lease_expired")
    assert job_row(live_db, job_id)[0::2] == ("failed", code)
    assert probe_record(live_db, provider) == earlier


def test_a_result_of_the_version_confirmed_is_not_written_to_an_entry_changed_since(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]]
) -> None:
    """An earlier attempt's run ended ok; the entry was given another model before the job was written back. The job
    succeeds on that run (ADR-036 point 6), but the result is the old version's: the entry's record is not written."""
    account, provider = entry()
    job_id = queued(engine, live_db, account, provider)
    run = earlier_run(live_db, account, provider, of_job(job_id), "running", reserved=str(CEILING), age=5)
    settled_now(live_db, run, "succeeded", {"probe_outcome": "ok", "status": 200})
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET model_name = 'other' WHERE id = %s", (provider,))
    fake = Fake()
    run_once(engine, live_config, account, fake)
    assert job_row(live_db, job_id) == ("succeeded", 1, None) and fake.calls == []
    assert probe_record(live_db, provider) is None


SMALLEST, LARGEST = "00000000-0000-0000-0000-000000000000", "ffffffff-ffff-ffff-ffff-ffffffffffff"
# The result there: its time, seconds from when the deciding run was checked (or a text that is no fixed time), its run
# (the deciding run's own id, or another), and fields changed from a whole result (None: left out); or no result.
THERE: dict[str, tuple[int | str, str, dict[str, Any]]] = {
    "older": (-1, "same", {}), "later": (1, "same", {}), "same time smaller run": (0, SMALLEST, {}),
    "same time larger run": (0, LARGEST, {}), "the same": (0, "same", {}), "bad time": ("not a time", "same", {}),
    "bad run": (0, "not an id", {}), "now": ("now", "same", {}), "infinity": ("infinity", "same", {}),
    "no offset": ("2999-01-01T00:00:00", "same", {}), "the same, no healthy": (0, "same", {"healthy": None}),
    "later, healthy no boolean": (1, "same", {"healthy": "yes"}), "later, bad job": (1, "same", {"job_id": "x"}),
    "later, no job": (1, "same", {"job_id": None}), "later, bad version": (1, "same", {"version": "x"}),
    "later, no version": (1, "same", {"version": None}),
    "much later": ("10000-01-01T00:59:59+00:00", "same", {}),
    "much older": ("0001-12-31T10:00:00+00:00 BC", "same", {}),
}  # fmt: skip


@pytest.mark.parametrize(
    ("there", "written"),
    [
        ("older", True),
        ("later", False),
        ("same time smaller run", True),
        ("same time larger run", False),
        ("the same", False),
        ("bad time", True),
        ("bad run", True),
        ("now", True),
        ("infinity", True),
        ("no offset", True),
        ("the same, no healthy", True),
        ("later, healthy no boolean", True),
        ("later, bad job", True),
        ("later, no job", True),
        ("later, bad version", True),
        ("later, no version", True),
        ("much later", False),
        ("much older", True),
        ("not a result", True),
    ],
)
def test_only_an_older_result_on_the_entry_is_overwritten(
    there: str, written: bool, engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]]
) -> None:
    """A reaper ending an old job does not overwrite a later probe's result: the result there is kept if it was checked
    later, or at the same time by a run whose id is not smaller. One that is not a result as written counts as older:
    one of its fields left out or not of its kind (R1-01), or a time that is no fixed instant (R1-02). A time as
    PostgreSQL writes one into JSON is one, its year past four digits or before the first too (R3-02)."""
    account, provider = entry()
    version = confirmed(live_db, provider)
    job_id = queued(engine, live_db, account, provider)
    job = last_claim(engine, live_db, account, job_id)
    run = earlier_run(live_db, account, provider, job, "running", reserved=str(CEILING), age=5)
    settled_now(live_db, run, "succeeded", {"probe_outcome": "ok", "status": 200})
    _, checked_at = deciding(live_db, job_id, "ok")
    with live_db.admin() as su:
        stored: Any = "not a result"
        if there in THERE:
            shift, of_run, changed = THERE[there]
            at: Any = shift
            if isinstance(shift, int):
                found = su.execute("SELECT to_jsonb(%s::timestamptz + make_interval(secs => %s))", (checked_at, shift))
                at = found.fetchone()[0]  # type: ignore[index]
            stored = {"healthy": False, "checked_at": at, "job_id": str(uuid.uuid4()),
                      "run_id": str(run) if of_run == "same" else of_run, "version": version}  # fmt: skip
            for key, value in changed.items():
                if value is None:
                    del stored[key]
                else:
                    stored[key] = value
        su.execute("UPDATE provider_configs SET capabilities = jsonb_set(capabilities, '{probe}', %s::jsonb)"
                   " WHERE id = %s", (json.dumps(stored), provider))  # fmt: skip
        su.execute("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s", (job_id,))
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("succeeded", 3, None)
    expected = as_recorded(True, checked_at, job_id, run, version) if written else stored
    assert probe_record(live_db, provider) == expected


def tries(monkeypatch: pytest.MonkeyPatch, name: str) -> tuple[list[str | None], threading.Event]:
    """Each try of the statement `probe.<name>` (as it is when tried) writing a result makes: None once it ran, else
    the SQLSTATE it raised; and an event set once one was refused with LockNotAvailable."""
    executing, outcomes, refused = jobs.Writes.execute, cast(list[str | None], []), threading.Event()

    def execute(self: jobs.Writes, statement: Any, parameters: Any = None) -> Any:
        ours = getattr(statement, "text", None) == getattr(probe, name)
        try:
            found = executing(self, statement, parameters)
        except OperationalError as error:
            if ours:
                outcomes.append(getattr(error.orig, "sqlstate", None))
                if outcomes[-1] == jobs.LOCK_NOT_AVAILABLE:
                    refused.set()
            raise
        if ours:
            outcomes.append(None)
        return found

    monkeypatch.setattr(jobs.Writes, "execute", execute)
    return outcomes, refused


def entry_saved_first(
    live_db: LiveDatabase, monkeypatch: pytest.MonkeyPatch, provider: uuid.UUID, change: str
) -> list[bool]:
    """As the worker writes the job's success back (jobs.complete), another transaction saves the entry (`change`, its
    row's lock taken), and commits once the write-back has found the row held (a try of ENTRY_FOR_RECORD refused with
    LockNotAvailable), or after 10 seconds. Returns a list that holds, once it committed, whether it was found held."""
    completing, seen, (_, refused) = jobs.complete, [], tries(monkeypatch, "ENTRY_FOR_RECORD")

    def complete(*args: Any, **kwargs: Any) -> None:
        with live_db.admin() as holder:
            holder.execute("BEGIN")
            holder.execute(change, (provider,))

            def commit_once_refused() -> None:
                try:
                    refused.wait(10)
                finally:
                    holder.execute("COMMIT")
                    seen.append(refused.is_set())

            releasing = threading.Thread(target=commit_once_refused)
            releasing.start()
            try:
                completing(*args, **kwargs)
            finally:
                releasing.join(15)

    monkeypatch.setattr(jobs, "complete", complete)
    return seen


@pytest.mark.parametrize(
    ("change", "written"),
    [
        ("UPDATE provider_configs SET enabled = enabled WHERE id = %s", True),
        ("UPDATE provider_configs SET capabilities = jsonb_set(capabilities, '{prices,input}', '200') WHERE id = %s",
         False),
    ],
    ids=["same version", "another price"],
)  # fmt: skip
def test_writing_a_result_waits_for_a_save_of_its_entry(
    change: str, written: bool, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    entry: Callable[..., tuple[Account, uuid.UUID]], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The entry is being saved as the probe's success is written back: the write-back waits for the save, and then
    writes the result only if the entry is still the version probed (another price is another version)."""
    account, provider = entry()
    version = confirmed(live_db, provider)
    job_id = queued(engine, live_db, account, provider)
    waited = entry_saved_first(live_db, monkeypatch, provider, change)
    run_once(engine, live_config, account, Fake())
    assert waited == [True] and job_row(live_db, job_id) == ("succeeded", 1, None)
    run, checked_at = deciding(live_db, job_id, "ok")
    expected = as_recorded(True, checked_at, job_id, run, version) if written else None
    assert probe_record(live_db, provider) == expected


def record_waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """How long each write of a probe's result waits for its locks, as it works that out in the write-back's own
    transaction (R1-03, R2-02)."""
    waiting, waits = probe._wait_for_record, []

    def wait_for_record(writes: jobs.Writes) -> float:
        waits.append(waiting(writes))
        return waits[-1]

    monkeypatch.setattr(probe, "_wait_for_record", wait_for_record)
    return waits


def test_a_result_whose_entry_stays_held_past_the_wait_is_written_by_the_reaper(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The probe's last attempt is answered, but its entry's row stays held (a save that does not end) past the
    write-back's wait (cut to half a second): the job's success is not written, its outcome written back once more,
    then left to its lease. Once the row is let go and the lease has run out, the reaper ends the job succeeded and
    writes the result. R2-02: each write-back waits for the entry's row half a second, from no limit before."""
    monkeypatch.setattr(probe, "RECORD_LOCK_WAIT", 0.5)
    waits = record_waits(monkeypatch)
    account, provider = entry()
    version = confirmed(live_db, provider)
    job_id = queued(engine, live_db, account, provider)
    last_attempt(live_db, job_id)
    completing = jobs.complete
    writes: list[float] = []
    with live_db.admin() as holder:

        def complete(*args: Any, **kwargs: Any) -> None:
            if not writes:  # the entry's row taken as the success is first written back
                holder.execute("BEGIN")
                holder.execute("UPDATE provider_configs SET enabled = enabled WHERE id = %s", (provider,))
            writes.append(time.monotonic())
            completing(*args, **kwargs)

        monkeypatch.setattr(jobs, "complete", complete)
        try:
            run_once(engine, live_config, account, Fake())
            assert len(writes) == 2 and job_row(live_db, job_id) == ("running", 3, None)
            assert waits == [0.5, 0.5]
            assert probe_record(live_db, provider) is None
        finally:
            if writes:
                holder.execute("ROLLBACK")
    with live_db.admin() as su:
        su.execute("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s", (job_id,))
    assert job_id in jobs.reap(engine, account.workspace_id) and waits == [0.5, 0.5, 0.2]
    assert job_row(live_db, job_id) == ("succeeded", 3, None)
    run, checked_at = deciding(live_db, job_id, "ok")
    assert probe_record(live_db, provider) == as_recorded(True, checked_at, job_id, run, version)


def checked(live_db: LiveDatabase, run: uuid.UUID) -> str:
    """When that run was checked, as it records it."""
    with live_db.admin() as su:
        found = su.execute("SELECT result->>'checked_at' FROM ai_runs WHERE id = %s", (run,)).fetchone()
    assert found is not None and found[0] is not None
    return cast(str, found[0])


SETTLED = {
    "ok": ("succeeded", {"probe_outcome": "ok", "status": 200}),
    "failed": ("failed", {"probe_outcome": "failed", "error": "bad_reply", "status": 200}),
}


@pytest.mark.parametrize(
    ("runs", "decided", "ended"),
    [
        # each run, made in this order: whose it is, how it ended, and when it was settled (1 first; a text: as one
        # written around the egress, with that time, which is no fixed instant)
        ([("this", "ok", 2), ("this", "ok", 1)], 0, ("succeeded", 3, None)),
        ([("this", "failed", 1), ("this", "ok", 2)], 1, ("succeeded", 3, None)),
        ([("this", "failed", 2), ("this", "failed", 1)], 0, ("failed", 3, "bad_reply")),
        ([("another job", "ok", 1), ("this", "ok", 2)], 1, ("succeeded", 3, None)),
        ([("this", "ok", "not a time"), ("this", "ok", 1)], 1, ("succeeded", 3, None)),
        ([("this", "ok", "now"), ("this", "ok", 1)], 1, ("succeeded", 3, None)),
        ([("this", "failed", "infinity"), ("this", "failed", 1)], 1, ("failed", 3, "bad_reply")),
        ([("this", "ok", "2000-01-01T00:00:00"), ("this", "ok", 1)], 1, ("succeeded", 3, None)),
    ],
    ids=["two ok, the first settled last", "failed, then ok", "two failed, the first settled last",
         "another job's ok first", "a time that is no time first", "now first", "infinity first",
         "a time with no offset first"],
)  # fmt: skip
def test_the_result_written_is_that_of_the_run_that_decided_the_job(
    runs: list[tuple[str, str, int | str]], decided: int, ended: tuple[str, int, str | None], engine: Engine,
    live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
) -> None:  # fmt: skip
    """Of the job's runs that ended as the job did, the first made decides it (as the first failed one gives the job
    its error code): its id and the time it was checked are written, in whatever order the runs were settled, whatever
    ended otherwise before it, whatever another job's run says, passing over a run whose time is no fixed instant
    (R1-02: `now`, `infinity` or one with no offset, which PostgreSQL takes as a timestamptz)."""
    account, provider = entry()
    version = confirmed(live_db, provider)
    job_id = queued(engine, live_db, account, provider)
    job = last_claim(engine, live_db, account, job_id)
    other = of_job(queued(engine, live_db, account, provider))
    made = [
        earlier_run(live_db, account, provider, job if whose == "this" else other, "running", reserved=str(CEILING),
                    age=20 - 5 * index)
        for index, (whose, _, _) in enumerate(runs)
    ]  # fmt: skip
    for run, (_, how, settled) in zip(made, runs, strict=True):
        if isinstance(settled, str):
            state, result = SETTLED[how]
            ends(live_db, run, state, {**result, "checked_at": settled})
    for _, run, how in sorted((settled, run, how) for run, (_, how, settled) in zip(made, runs, strict=True)
                              if isinstance(settled, int)):  # fmt: skip
        settled_now(live_db, run, *SETTLED[how])
    with live_db.admin() as su:
        su.execute("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s", (job_id,))
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ended
    run = made[decided]
    healthy = ended[0] == "succeeded"
    assert probe_record(live_db, provider) == as_recorded(healthy, checked(live_db, run), job_id, run, version)


def test_the_reaper_waits_for_a_held_entry_no_longer_than_for_any_row(
    engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The reaper waits for a row at most REAP_LOCK_TIMEOUT (200 ms), its job's entry's too: a save holding the entry's
    row leaves the job to the next round at once, not after the write-back's own longer wait (RECORD_LOCK_WAIT, made 5
    seconds here), as the wait worked out in its transaction says (R1-03). R2-03: the reaping runs beside
    the save, which lets the row go after at most 2.5 seconds, before the reaping is joined, however long it takes.
    Once the row is let go, the next round ends the job and writes its result."""
    monkeypatch.setattr(probe, "RECORD_LOCK_WAIT", 5.0)
    waits = record_waits(monkeypatch)
    account, provider = entry()
    version = confirmed(live_db, provider)
    job_id = queued(engine, live_db, account, provider)
    job = expired_last_claim(engine, live_db, account, job_id)
    run = earlier_run(live_db, account, provider, job, "running", reserved=str(CEILING), age=5)
    settled_now(live_db, run, *SETTLED["ok"])
    reaped: list[object] = []

    def reap() -> None:
        try:
            reaped.append(jobs.reap(engine, account.workspace_id))
        except Exception as exc:  # inspected below
            reaped.append(exc)

    with live_db.admin() as holder:
        holder.execute("BEGIN")
        holder.execute("UPDATE provider_configs SET enabled = enabled WHERE id = %s", (provider,))
        reaping = threading.Thread(target=reap)
        try:
            reaping.start()
            reaping.join(2.5)
            ended_while_held = not reaping.is_alive()
        finally:
            holder.execute("ROLLBACK")
            reaping.join(10)
    assert ended_while_held and reaped == [[]] and waits == [0.2]
    assert job_row(live_db, job_id) == ("running", 3, None) and probe_record(live_db, provider) is None
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert waits == [0.2, 0.2]
    assert job_row(live_db, job_id) == ("succeeded", 3, None)
    assert probe_record(live_db, provider) == as_recorded(True, checked(live_db, run), job_id, run, version)


@pytest.mark.parametrize("there", ["[]", '"text"', "null"], ids=["an array", "a string", "null"])
def test_capabilities_that_are_no_object_give_way_to_one_holding_the_result(
    there: str, engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]]
) -> None:
    """Capabilities written around the API as something other than an object (the column takes any JSON): the result
    is written into an object of its own in their place, as marking a key unreadable does."""
    account, provider = entry()
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET capabilities = %s::jsonb WHERE id = %s", (there, provider))
    version = confirmed(live_db, provider)
    job_id = queued(engine, live_db, account, provider)
    job = expired_last_claim(engine, live_db, account, job_id)
    run = earlier_run(live_db, account, provider, job, "running", reserved=str(CEILING), age=5)
    settled_now(live_db, run, *SETTLED["ok"])
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("succeeded", 3, None)
    with live_db.admin() as su:
        found = su.execute("SELECT capabilities FROM provider_configs WHERE id = %s", (provider,)).fetchone()
    assert found == ({"probe": as_recorded(True, checked(live_db, run), job_id, run, version)},)


@pytest.mark.parametrize(
    "at",
    ["9999-12-31T23:59:59-01:00", "0001-01-01T00:00:00+14:00", "10000-01-01T00:59:59+00:00",
     "0001-12-31T10:00:00+00:00 BC"],
    ids=["after 9999 in UTC", "before 1 in UTC", "in 10000", "before Christ"],
)  # fmt: skip
def test_a_check_time_no_python_datetime_holds_is_written_as_the_run_recorded_it(
    at: str, engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]]
) -> None:
    """R2-01: the deciding run was checked at a time PostgreSQL holds but a Python datetime does not (in UTC, the year
    10000 or the year 0). The job ends, and the result holds the run's own text, the same instant; as PostgreSQL
    writes such a time into JSON in UTC too (R3-02)."""
    account, provider = entry()
    version = confirmed(live_db, provider)
    job_id = queued(engine, live_db, account, provider)
    job = expired_last_claim(engine, live_db, account, job_id)
    run = earlier_run(live_db, account, provider, job, "running", reserved=str(CEILING), age=5)
    state, result = SETTLED["ok"]
    ends(live_db, run, state, {**result, "checked_at": at})
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("succeeded", 3, None)
    assert probe_record(live_db, provider) == as_recorded(True, at, job_id, run, version)


def test_the_reaper_waits_for_its_entry_no_longer_in_all_however_many_hold_it(
    engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R3-01: two transactions hold the entry's row (FOR SHARE, as two last hops do); one lets it go within the
    reaper's wait (made 2 seconds here), the other after it. The wait bounds taking the row in all, not each wait for
    one of them: the job is left to the next round when it runs out, not ended once both let go."""
    monkeypatch.setattr(jobs, "REAP_LOCK_TIMEOUT", text("SET LOCAL lock_timeout = '2s'"))
    account, provider = entry()
    job_id = reaped_expired_ok(engine, live_db, account, provider)
    reaping, reaped = reaped_beside(engine, account.workspace_id)
    with live_db.admin() as one, live_db.admin() as other:
        for holder in (one, other):
            holder.execute("BEGIN")
            holder.execute("SELECT 1 FROM provider_configs WHERE id = %s FOR SHARE", (provider,))
        started, holding = time.monotonic(), [one, other]
        try:
            reaping.start()
            time.sleep(1.4)
            holding.pop(0).execute("COMMIT")  # within the wait
            reaping.join(max(0.0, started + 2.8 - time.monotonic()))
            ended_while_held = not reaping.is_alive()
        finally:
            for holder in holding:
                holder.execute("COMMIT")
            reaping.join(10)
    assert ended_while_held and reaped == [[]]
    assert job_row(live_db, job_id) == ("running", 3, None) and probe_record(live_db, provider) is None
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("succeeded", 3, None)


def reaped_beside(engine: Engine, workspace_id: uuid.UUID) -> tuple[threading.Thread, list[object]]:
    """Reaping the workspace in a thread of its own, not started yet, and what it gives (or raises) once it ends."""
    reaped: list[object] = []

    def reap() -> None:
        try:
            reaped.append(jobs.reap(engine, workspace_id))
        except Exception as exc:  # inspected by the caller
            reaped.append(exc)

    return threading.Thread(target=reap), reaped


def reaped_expired_ok(engine: Engine, live_db: LiveDatabase, account: Account, provider: uuid.UUID) -> uuid.UUID:
    """A probe job whose last lease passed after a run of it ended ok: the reaper ends it succeeded."""
    job_id = queued(engine, live_db, account, provider)
    job = expired_last_claim(engine, live_db, account, job_id)
    run = earlier_run(live_db, account, provider, job, "running", reserved=str(CEILING), age=5)
    settled_now(live_db, run, *SETTLED["ok"])
    return job_id


def test_the_reaper_waits_for_its_entry_s_table_no_longer_than_for_its_row(
    engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R4-01: maintenance holds the entries' table (ACCESS EXCLUSIVE) past the reaper's wait (made 2 seconds here),
    letting it go 0.6 seconds after. The wait bounds taking the table's lock and the row's in all: the reaping ends
    once it runs out, the job left to the next round, and does not wait for the table once more."""
    monkeypatch.setattr(jobs, "REAP_LOCK_TIMEOUT", text("SET LOCAL lock_timeout = '2s'"))
    account, provider = entry()
    job_id = reaped_expired_ok(engine, live_db, account, provider)
    reaping, reaped = reaped_beside(engine, account.workspace_id)
    with live_db.admin() as maintenance:
        maintenance.execute("BEGIN")
        maintenance.execute("LOCK TABLE provider_configs IN ACCESS EXCLUSIVE MODE")
        try:
            reaping.start()
            reaping.join(2.6)
            ended_while_held = not reaping.is_alive()
        finally:
            maintenance.execute("ROLLBACK")
            reaping.join(10)
    assert ended_while_held and reaped == [[]]
    assert job_row(live_db, job_id) == ("running", 3, None) and probe_record(live_db, provider) is None
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("succeeded", 3, None)


def test_a_try_for_the_entry_cancelled_is_raised_by_the_reaper_at_once(
    engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R4-02, R5-03: a try for the entry's row, made slow here so that it can be, is cancelled (pg_cancel_backend) well
    within the reaper's wait (made 5 seconds here). No lock was found held: the reaping raises the database's
    query_canceled at once, as it raises any error other than a lock held, the job left running and the entry's
    record as it was."""
    monkeypatch.setattr(jobs, "REAP_LOCK_TIMEOUT", text("SET LOCAL lock_timeout = '5s'"))
    taking = probe.ENTRY_FOR_RECORD
    slow = taking.replace("SELECT location,", "SELECT pg_sleep(5), location,", 1)
    monkeypatch.setattr(probe, "ENTRY_FOR_RECORD", slow)
    account, provider = entry()
    job_id = reaped_expired_ok(engine, live_db, account, provider)
    reaping, reaped = reaped_beside(engine, account.workspace_id)
    sleeping, cancelled = None, None
    with live_db.admin() as watcher:
        try:
            reaping.start()
            deadline = time.monotonic() + 3
            while sleeping is None and time.monotonic() < deadline:
                found = watcher.execute(
                    "SELECT pid FROM pg_stat_activity WHERE query LIKE %s AND pid <> pg_backend_pid()",
                    ("%pg_sleep(5), location%",),
                ).fetchone()
                sleeping = None if found is None else found[0]
                time.sleep(0.01)
            if sleeping is not None:
                cancelled = watcher.execute("SELECT pg_cancel_backend(%s)", (sleeping,)).fetchone()
            reaping.join(3)
            ended = not reaping.is_alive()
        finally:
            reaping.join(15)
    assert sleeping is not None and cancelled == (True,) and ended and len(reaped) == 1
    assert isinstance(reaped[0], OperationalError) and getattr(reaped[0].orig, "sqlstate", None) == "57014"
    assert job_row(live_db, job_id) == ("running", 3, None) and probe_record(live_db, provider) is None
    monkeypatch.setattr(probe, "ENTRY_FOR_RECORD", taking)
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("succeeded", 3, None)


def test_the_reaper_waits_for_the_entries_table_and_the_row_no_longer_in_all(
    engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R5-01: an index being built holds the entries' table (SHARE: no row written meanwhile) and a last hop holds the
    entry's row (FOR SHARE). The row is let go within the reaper's wait (made 2 seconds here), the table after it:
    taking the row alone does not wait for the table, writing the result does. The wait bounds both, the job left to
    the next round once it runs out."""
    monkeypatch.setattr(jobs, "REAP_LOCK_TIMEOUT", text("SET LOCAL lock_timeout = '2s'"))
    account, provider = entry()
    job_id = reaped_expired_ok(engine, live_db, account, provider)
    reaping, reaped = reaped_beside(engine, account.workspace_id)
    with live_db.admin() as hop, live_db.admin() as index:
        hop.execute("BEGIN")
        hop.execute("SELECT 1 FROM provider_configs WHERE id = %s FOR SHARE", (provider,))
        index.execute("BEGIN")
        index.execute("LOCK TABLE provider_configs IN SHARE MODE")
        started, hopping = time.monotonic(), [hop]
        try:
            reaping.start()
            time.sleep(1.4)
            hopping.pop().execute("COMMIT")  # within the wait
            reaping.join(max(0.0, started + 2.8 - time.monotonic()))
            ended_while_held = not reaping.is_alive()
        finally:
            for holder in hopping:
                holder.execute("COMMIT")
            index.execute("ROLLBACK")
            reaping.join(10)
    assert ended_while_held and reaped == [[]]
    assert job_row(live_db, job_id) == ("running", 3, None) and probe_record(live_db, provider) is None
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("succeeded", 3, None)


def test_a_statement_time_limit_shorter_than_the_wait_leaves_the_probe_to_the_next_round(
    engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R5-02: the reaper's connections have a statement time limit (1 second) shorter than its wait (made 2 seconds
    here), and maintenance holds the entries' table (ACCESS EXCLUSIVE). The probe whose result cannot be written is
    left to the next round, as for a row held, and the round goes on: another job of the workspace whose lease passed
    is reaped."""
    monkeypatch.setattr(jobs, "REAP_LOCK_TIMEOUT", text("SET LOCAL lock_timeout = '2s'"))
    account, provider = entry()
    job_id = reaped_expired_ok(engine, live_db, account, provider)
    other = queued(engine, live_db, account, provider)
    expired_last_claim(engine, live_db, account, other)
    limited = create_db_engine(live_db.app_url, pool_size=2, connect_args={"options": "-c statement_timeout=1000"})
    try:
        reaping, reaped = reaped_beside(limited, account.workspace_id)
        with live_db.admin() as maintenance:
            maintenance.execute("BEGIN")
            maintenance.execute("LOCK TABLE provider_configs IN ACCESS EXCLUSIVE MODE")
            try:
                reaping.start()
                reaping.join(5)
                ended_while_held = not reaping.is_alive()
            finally:
                maintenance.execute("ROLLBACK")
                reaping.join(10)
    finally:
        limited.dispose()
    assert ended_while_held and reaped == [[other]]
    assert job_row(live_db, job_id) == ("running", 3, None)
    assert job_row(live_db, other) == ("failed", 3, "lease_expired")
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("succeeded", 3, None)


def test_a_pause_that_ends_past_the_wait_tries_the_entry_no_more(
    engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """C-01 (closing check): a last hop holds the entry's row; the reaper's pause after its first try ends past its
    wait (200 ms), its thread woken late (made so here: 0.3 seconds), and the row is let go meanwhile. No try starts
    past the wait: the lock found held stands, the job left to the next round, which ends it."""
    monkeypatch.setattr(jobs, "REAP_LOCK_TIMEOUT", text("SET LOCAL lock_timeout = '200ms'"))
    account, provider = entry()
    job_id = reaped_expired_ok(engine, live_db, account, provider)
    tried, _ = tries(monkeypatch, "ENTRY_FOR_RECORD")
    pauses: list[float] = []
    with live_db.admin() as hop:
        hop.execute("BEGIN")
        hop.execute("SELECT 1 FROM provider_configs WHERE id = %s FOR SHARE", (provider,))
        holding = [hop]

        def woken_late(seconds: float) -> None:
            pauses.append(seconds)
            time.sleep(0.3)
            while holding:
                holding.pop().execute("COMMIT")

        monkeypatch.setattr(probe, "time", SimpleNamespace(monotonic=time.monotonic, sleep=woken_late))
        try:
            reaped = jobs.reap(engine, account.workspace_id)
        finally:
            for holder in holding:
                holder.execute("COMMIT")
    assert reaped == [] and pauses == [probe.RETRY_PAUSE] and tried == [jobs.LOCK_NOT_AVAILABLE]
    assert job_row(live_db, job_id) == ("running", 3, None) and probe_record(live_db, provider) is None
    monkeypatch.setattr(probe, "time", time)
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("succeeded", 3, None)


def test_the_reaper_takes_the_entry_s_row_only_within_what_is_left_of_its_wait(
    engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """C-02 (closing check): the reverse of R5-01. An index being built holds the entries' table (SHARE) until the
    reaper has found it held and 1.2 seconds have passed, within the reaper's wait (made 2 seconds here); a last hop
    holds the entry's row past the wait. The row is tried within what is left of that one wait, not a wait of its own
    from when the table was had: the reaping ends while the row is still held (2.8 seconds), the job left to the next
    round. C02-01: the row was tried, found held, once the table was let go (not given up at the table's lock)."""
    monkeypatch.setattr(jobs, "REAP_LOCK_TIMEOUT", text("SET LOCAL lock_timeout = '2s'"))
    account, provider = entry()
    job_id = reaped_expired_ok(engine, live_db, account, provider)
    _, table_refused = tries(monkeypatch, "ENTRIES_TABLE_LOCK")
    row_tried, _ = tries(monkeypatch, "ENTRY_FOR_RECORD")
    reaping, reaped = reaped_beside(engine, account.workspace_id)
    with live_db.admin() as hop, live_db.admin() as index:
        hop.execute("BEGIN")
        hop.execute("SELECT 1 FROM provider_configs WHERE id = %s FOR SHARE", (provider,))
        index.execute("BEGIN")
        index.execute("LOCK TABLE provider_configs IN SHARE MODE")
        started, indexing = time.monotonic(), [index]
        try:
            reaping.start()
            found_held = table_refused.wait(1.2)
            time.sleep(max(0.0, started + 1.2 - time.monotonic()))
            indexing.pop().execute("ROLLBACK")  # within the wait
            reaping.join(max(0.0, started + 2.8 - time.monotonic()))
            ended_while_held = not reaping.is_alive()
        finally:
            for holder in indexing:
                holder.execute("ROLLBACK")
            hop.execute("COMMIT")
            reaping.join(10)
    assert found_held and ended_while_held and reaped == [[]]
    assert row_tried and set(row_tried) == {jobs.LOCK_NOT_AVAILABLE}
    assert job_row(live_db, job_id) == ("running", 3, None) and probe_record(live_db, provider) is None
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("succeeded", 3, None)


def test_a_try_for_the_entry_cancelled_past_the_wait_is_raised_as_it_is(
    engine: Engine, live_db: LiveDatabase, entry: Callable[..., tuple[Account, uuid.UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """C-03 (closing check): the reaper's connections have a statement time limit (0.5 seconds) longer than its wait
    (200 ms), and a try for the entry's row, nothing holding it, is made slow here (pg_sleep). The limit cancels it past
    the wait: the reaping raises the database's query_canceled as it is, after that one try, not tried again as a lock
    held; the job is left running and the entry's record as it was."""
    monkeypatch.setattr(jobs, "REAP_LOCK_TIMEOUT", text("SET LOCAL lock_timeout = '200ms'"))
    account, provider = entry()
    job_id = reaped_expired_ok(engine, live_db, account, provider)
    taking = probe.ENTRY_FOR_RECORD
    slow = taking.replace("SELECT location,", "SELECT pg_sleep(5), location,", 1)
    monkeypatch.setattr(probe, "ENTRY_FOR_RECORD", slow)
    tried, _ = tries(monkeypatch, "ENTRY_FOR_RECORD")
    limited = create_db_engine(live_db.app_url, pool_size=2, connect_args={"options": "-c statement_timeout=500"})
    try:
        with pytest.raises(OperationalError) as raised:
            jobs.reap(limited, account.workspace_id)
    finally:
        limited.dispose()
    assert getattr(raised.value.orig, "sqlstate", None) == "57014" and tried == ["57014"]
    assert job_row(live_db, job_id) == ("running", 3, None) and probe_record(live_db, provider) is None
    monkeypatch.setattr(probe, "ENTRY_FOR_RECORD", taking)
    assert job_id in jobs.reap(engine, account.workspace_id)
    assert job_row(live_db, job_id) == ("succeeded", 3, None)
