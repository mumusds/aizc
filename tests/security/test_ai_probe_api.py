"""testAIProvider (ADR-036 point 6): a confirmed, cost-capped probe queued as an ai_probe job; a retried request
replays its receipt; the refusals queue nothing; 422s before 409s."""

import json
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Account, Contract, LiveDatabase, bearer, browser, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_ai_settings_api import (
    AI,
    EMBED,
    FAKE_REMOTE,
    LOCAL_GEN,
    REMOTE,
    add_connector,
    as_written,
    host,
    put,
    settings,
    signed_in,
)
from test_egress import remote_allowed  # noqa: F401  # a fixture

from app import jobs, worker
from app.ai import probe
from app.ai.fake import Fake
from app.api import ai_probe
from app.config import AppConfig
from app.db import create_db_engine
from app.main import create_app

TEST = "/api/v1/settings/ai/test"
PRICED = REMOTE | {"input_price": 100, "output_price": 100}  # one attempt's ceiling: (1044 * 100 + 100) / 1e6 = 0.1045


@pytest.fixture
def ai_app(live_config: AppConfig) -> Iterator[FastAPI]:
    app = create_app(live_config.model_copy(update={"host_models": (LOCAL_GEN, EMBED)}))
    yield app
    app.state.engine.dispose()


def save(page: TestClient, csrf: str, *providers: dict[str, Any], enabled: bool = True) -> list[dict[str, Any]]:
    response = put(page, csrf, settings(providers, enabled=enabled, remote_content_policy="public_only"))
    assert response.status_code == 200, response.text
    entries: list[dict[str, Any]] = response.json()["providers"]
    return entries


def ask(page: TestClient, csrf: str, body: dict[str, Any], key: str | None = "probe-1") -> httpx.Response:
    headers = writes(csrf) | {"Content-Type": "application/json"} | ({} if key is None else {"Idempotency-Key": key})
    return page.post(TEST, content=json.dumps(body), headers=headers)


def confirm(entry: dict[str, Any], max_cost: float = 0.29) -> dict[str, Any]:
    return {
        "allow_billable": True,
        "max_cost": max_cost,
        "provider_id": entry["id"],
        "provider_version": entry["version"],
    }


def probe_jobs(live_db: LiveDatabase, account: Account) -> list[tuple[Any, ...]]:
    with live_db.admin() as su:
        return su.execute(
            "SELECT id, type, state, dedupe_key, payload, max_attempts FROM jobs WHERE workspace_id = %s ORDER BY id",
            (account.workspace_id,),
        ).fetchall()


def priced_around_the_api(live_db: LiveDatabase, entry: dict[str, Any], prices: str) -> None:
    """Stores prices setAISettings would not take (those it takes have at most four decimals)."""
    with live_db.admin() as su:
        su.execute(
            "UPDATE provider_configs SET capabilities = capabilities || %s::jsonb WHERE id = %s", (prices, entry["id"])
        )


@contextmanager
def same_key_held(ai_app: FastAPI, account: Account, key: str = "probe-1") -> Iterator[Any]:
    """A transaction of the app's that holds the lock a probe request with `key` takes; yields the connection."""
    with ai_app.state.engine.connect() as holder:
        ai_probe.same_key(holder, account.workspace_id, probe.dedupe_key(key))
        yield holder
        holder.rollback()


def blocked_behind(live_db: LiveDatabase, holder: Any) -> None:
    """Returns once some session waits for a lock the holder has; fails after 10 s."""
    pid = holder.execute(text("SELECT pg_backend_pid()")).scalar_one()
    deadline = time.monotonic() + 10
    with live_db.admin() as su:
        while time.monotonic() < deadline:
            waiting = su.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))", (pid,)
            ).fetchone()
            if waiting and waiting[0] > 0:
                return
            time.sleep(0.02)
    pytest.fail("nothing started waiting for the held lock")


def queue_held(live_db: LiveDatabase, account: Account, payload: dict[str, Any], key: str = "probe-1") -> uuid.UUID:
    """A probe job with the key, committed as a request holding the key's lock would."""
    with live_db.admin() as su:
        job = su.execute(
            "INSERT INTO jobs(workspace_id, type, payload, dedupe_key) VALUES (%s, 'ai_probe', %s, %s) RETURNING id",
            (account.workspace_id, json.dumps(payload), probe.dedupe_key(key)),
        ).fetchone()
    assert job is not None
    return uuid.UUID(str(job[0]))


def fields(response: httpx.Response, contract: Contract) -> list[str]:
    assert response.status_code == 422, response.text
    found: list[str] = contract.check("testAIProvider", response)["error"]["details"]["fields"]
    return found


def test_a_confirmed_probe_is_queued_and_its_status_url_shows_it(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """The payload holds the entry, the version confirmed, max_cost in cents and who asked; the dedupe key is the
    Idempotency-Key. A host entry's attempts cost nothing, so even max_cost 0 is enough for it."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    remote, local = save(page, csrf, PRICED, host(LOCAL_GEN))
    response = ask(page, csrf, confirm(remote))
    assert response.status_code == 202, response.text
    receipt = contract.check("testAIProvider", response)
    assert receipt["status_url"] == f"/api/v1/jobs/{receipt['job_id']}"
    shown = contract.check("getJob", page.get(receipt["status_url"]))
    assert {k: shown[k] for k in ("id", "state", "stage", "attempt", "max_attempts", "error_code")} == {
        "id": receipt["job_id"], "state": "queued", "stage": "ai_probe", "attempt": 0, "max_attempts": 3,
        "error_code": None,
    }  # fmt: skip
    payload = {
        "provider_config_id": remote["id"], "provider_version": remote["version"], "max_cost_cents": 29,
        "requested_by": str(account.user_id),
    }  # fmt: skip
    assert probe_jobs(live_db, account) == [
        (uuid.UUID(receipt["job_id"]), "ai_probe", "queued", "ai_probe:probe-1", payload, 3)
    ]
    assert ask(page, csrf, confirm(local, max_cost=0), key="probe-2").status_code == 202


def test_the_same_key_replays_its_receipt_whatever_the_entry_is_now(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """A retried request (its response lost) gets the first receipt even after the entry's price changed, it was
    switched off or removed: one authorisation, one job. The same key with another request is 409."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = save(page, csrf, PRICED)
    first = ask(page, csrf, confirm(entry))
    assert first.status_code == 202, first.text
    repriced, off = PRICED | {"id": entry["id"], "input_price": 200}, PRICED | {"id": entry["id"], "enabled": False}
    for changed in ([repriced], [off], []):
        save(page, csrf, *changed)
        again = ask(page, csrf, confirm(entry))
        assert (again.status_code, contract.check("testAIProvider", again)) == (202, first.json())
    other = uuid.uuid4()
    for body in (confirm(entry, max_cost=0.3), confirm(entry) | {"provider_version": "0" * 64},
                 confirm(entry) | {"provider_id": str(other)}):  # fmt: skip
        conflict = ask(page, csrf, body)
        assert conflict.status_code == 409, conflict.text
        assert contract.check("testAIProvider", conflict)["error"]["code"] == "idempotency_conflict"
    assert len(probe_jobs(live_db, account)) == 1


@pytest.mark.parametrize(
    "case",
    ["switched off", "workspace AI off", "connector", "withdrawn host", "price unknown", "no ceiling amount",
     "max_cost short", "a hair over max_cost", "switched off and changed"],
)  # fmt: skip
def test_an_entry_that_cannot_be_probed_now_is_refused_and_nothing_is_queued(
    case: str, ai_app: FastAPI, live_config: AppConfig, make_account: Callable[..., Account],
    live_db: LiveDatabase, contract: Contract,
) -> None:  # fmt: skip
    """422 on body.provider_id for the entry, on body.max_cost when it does not cover one attempt's ceiling (0.1045
    at these prices); a 422 comes before a changed version's 409. Prices stored around setAISettings: an input price
    of 1e-16383 makes the ceiling no amount (one more decimal than the numeric holds), so it is not known; 1e-27 makes
    it 0.010000000000000000000000000001044, over a cent, which a product rounded to 28 digits would let through."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    app, max_cost, where = ai_app, 0.29, "body.provider_id"
    if case == "switched off":
        (entry,) = save(page, csrf, PRICED | {"enabled": False})
    elif case == "workspace AI off":
        (entry,) = save(page, csrf, PRICED, enabled=False)
    elif case == "connector":
        lan = add_connector(live_db, account)
        (entry,) = save(page, csrf, REMOTE | {"location": "connector", "base_url": "", "connector_id": lan})
        # priced around setAISettings (which takes no price for it): its location refuses it
        priced_around_the_api(live_db, entry, '{"prices": {"input": 100, "output": 100}}')
    elif case == "withdrawn host":
        (entry,) = save(page, csrf, host(LOCAL_GEN))
        app = create_app(live_config)  # the instance no longer runs it
    elif case == "price unknown":
        (entry,) = save(page, csrf, REMOTE | {"input_price": 100})
    elif case == "no ceiling amount":
        (entry,) = save(page, csrf, PRICED)
        priced_around_the_api(live_db, entry, '{"prices": {"input": 1e-16383, "output": 10000}}')
        max_cost = 1
    elif case == "max_cost short":
        (entry,) = save(page, csrf, PRICED)
        max_cost, where = 0.1, "body.max_cost"
    elif case == "a hair over max_cost":
        (entry,) = save(page, csrf, PRICED)
        priced_around_the_api(live_db, entry, '{"prices": {"input": 1e-27, "output": 10000}}')
        max_cost, where = 0.01, "body.max_cost"
    else:
        (entry,) = save(page, csrf, PRICED | {"enabled": False})
        entry = entry | {"version": "0" * 64}
    try:
        if app is not ai_app:
            page, csrf = signed_in(app, account)
        assert fields(ask(page, csrf, confirm(entry, max_cost)), contract) == [where]
    finally:
        if app is not ai_app:
            app.state.engine.dispose()
    assert probe_jobs(live_db, account) == []


def test_max_cost_covers_one_attempt_when_it_equals_the_ceiling(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """At an output price of 10,000 dollars per million tokens and no input price, one attempt (max_tokens 1) costs at
    most a cent: max_cost 0.01 covers it, 0 does not. Switched off workspace AI refuses a generation entry only: a
    host embedding entry is probed all the same. A remote entry that does not generate has no ceiling to check, so it
    is queued (the egress refuses its calls: its probe fails)."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = save(page, csrf, REMOTE | {"input_price": 0, "output_price": 10_000})
    assert fields(ask(page, csrf, confirm(entry, max_cost=0)), contract) == ["body.max_cost"]
    assert ask(page, csrf, confirm(entry, max_cost=0.01)).status_code == 202
    (embedding,) = save(page, csrf, host(EMBED), enabled=False)
    assert ask(page, csrf, confirm(embedding, max_cost=0), key="probe-2").status_code == 202
    (remote_embedding,) = save(page, csrf, PRICED | {"role": "embedding"})
    assert ask(page, csrf, confirm(remote_embedding, max_cost=0), key="probe-3").status_code == 202
    assert len(probe_jobs(live_db, account)) == 3


def test_a_changed_entry_is_409_and_one_elsewhere_or_gone_is_404(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """The version the confirmation showed must be the entry's: a price changed since is 409 provider_changed, and
    the user confirms again. Another workspace's entry, or none, is not found. Nothing is queued."""
    account, stranger = make_account(), make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = save(page, csrf, PRICED)
    (now,) = save(page, csrf, PRICED | {"id": entry["id"], "output_price": 200})
    changed = ask(page, csrf, confirm(entry))
    assert changed.status_code == 409, changed.text
    assert contract.check("testAIProvider", changed)["error"]["code"] == "provider_changed"
    theirs, their_csrf = signed_in(ai_app, stranger)
    for body in (confirm(now) | {"provider_id": str(uuid.uuid4())}, confirm(now)):
        missing = ask(theirs, their_csrf, body) if body == confirm(now) else ask(page, csrf, body)
        assert missing.status_code == 404, missing.text
        assert contract.check("testAIProvider", missing)["error"]["code"] == "not_found"
    assert probe_jobs(live_db, account) == probe_jobs(live_db, stranger) == []
    assert ask(page, csrf, confirm(now)).status_code == 202


def test_a_price_changed_past_a_double_s_precision_is_another_version(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """Prices stored around setAISettings that read as the same double are still other prices: the version confirmed
    before is 409 provider_changed (R2-01), though getAISettings shows the same numbers. The difference is past 28
    significant digits too, Decimal's default precision."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = save(page, csrf, PRICED)
    shown = []
    for input_price in ("100.0", "100.00000000000000000000000000001"):
        priced_around_the_api(live_db, entry, f'{{"prices": {{"input": {input_price}, "output": 100.0}}}}')
        (now,) = contract.check("getAISettings", page.get(AI))["providers"]
        shown.append(now)
    before, after = shown
    assert (before["input_price"], after["input_price"]) == (100.0, 100.0)
    assert before["version"] != after["version"]
    changed = ask(page, csrf, confirm(before))
    assert changed.status_code == 409, changed.text
    assert contract.check("testAIProvider", changed)["error"]["code"] == "provider_changed"
    assert probe_jobs(live_db, account) == []
    assert ask(page, csrf, confirm(after)).status_code == 202


@pytest.mark.parametrize("input_price", ["1.50", "1.5" + "0" * 300], ids=["1.50", "300 zeros"])
def test_a_price_written_another_way_is_the_same_version(
    input_price: str, ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase,
    contract: Contract,
) -> None:  # fmt: skip
    """1.50 stored around setAISettings is the amount 1.5, and 1e2 is 100: a save that only renames the entry writes
    them as 1.5 and 100.0, and the version confirmed before still queues (R3-01). So for 1.5 with 300 zeros, longer
    than a stored value is read as it is (4b R2-01)."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = save(page, csrf, PRICED)
    priced_around_the_api(live_db, entry, '{"prices": {"input": ' + input_price + ', "output": 1e2}}')
    (before,) = contract.check("getAISettings", page.get(AI))["providers"]
    prices = {"input_price": before["input_price"], "output_price": before["output_price"]}
    (after,) = save(page, csrf, as_written(before, name="renamed") | prices)
    with live_db.admin() as su:
        stored = su.execute("SELECT (capabilities->'prices')::text FROM provider_configs WHERE id = %s", (entry["id"],))
        assert stored.fetchone() == ('{"input": 1.5, "output": 100.0}',)
    assert (after["name"], after["version"]) == ("renamed", before["version"])
    assert ask(page, csrf, confirm(before)).status_code == 202


@pytest.mark.parametrize(
    ("change", "where"),
    [
        ({"allow_billable": False}, "body.allow_billable"),
        ({"allow_billable": 1}, "body.allow_billable"),
        ({"allow_billable": 1.0}, "body.allow_billable"),
        ({"max_cost": 0.001}, "body.max_cost"),
        ({"max_cost": 1.01}, "body.max_cost"),
        ({"max_cost": "0.29"}, "body.max_cost"),
        ({"provider_version": "A" * 64}, "body.provider_version"),
        ({"provider_version": "a" * 64 + "\n"}, "body.provider_version"),
        (None, "header.idempotency-key"),
    ],
    ids=[
        "not billable",
        "billable as 1",
        "billable as 1.0",
        "three decimals",
        "over a dollar",
        "a string",
        "upper case",
        "a trailing newline",
        "no key",
    ],
)
def test_a_malformed_request_is_422_and_queues_nothing(
    change: dict[str, Any] | None, where: str, ai_app: FastAPI, make_account: Callable[..., Account],
    live_db: LiveDatabase, contract: Contract,
) -> None:  # fmt: skip
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = save(page, csrf, PRICED)
    response = ask(page, csrf, confirm(entry) | (change or {}), key="probe-1" if change else None)
    assert where in fields(response, contract)
    assert probe_jobs(live_db, account) == []


def test_the_operation_needs_the_settings_admin_scope(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = save(page, csrf, PRICED)
    tokens = {}
    for scope in ("resource:read", "settings:admin"):
        made = page.post(
            "/api/v1/tokens", json={"name": scope, "scopes": [scope], "expires_at": "2099-01-01T00:00:00Z"},
            headers=writes(csrf),
        )  # fmt: skip
        assert made.status_code == 201, made.text
        tokens[scope] = made.json()["token"]
    cli = browser(ai_app)  # no cookies
    content, headers = json.dumps(confirm(entry)), {"Content-Type": "application/json", "Idempotency-Key": "k"}
    refused = cli.post(TEST, content=content, headers=headers | bearer(tokens["resource:read"]))
    assert refused.status_code == 403 and probe_jobs(live_db, account) == []
    allowed = cli.post(TEST, content=content, headers=headers | bearer(tokens["settings:admin"]))
    assert allowed.status_code == 202 and contract.check("testAIProvider", allowed)["job_id"]


@pytest.mark.parametrize("held", ["the same request", "another user", "another request"])
def test_a_request_waits_for_one_with_the_same_key_then_gets_its_receipt_or_409(
    held: str, ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """A request with a key another request is handling waits for it before it looks, so it finds the job that one
    queued: its receipt when it is the same request (whoever asked), even though the entry was switched off or removed
    while it waited; 409 when it is another. A request with another key does not wait."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    other, other_csrf = signed_in(ai_app, account)
    (entry,) = save(page, csrf, PRICED)
    asker = account.user_id if held == "the same request" else make_account().user_id
    payload = {
        "provider_config_id": entry["id"], "provider_version": entry["version"],
        "max_cost_cents": 30 if held == "another request" else 29, "requested_by": str(asker),
    }  # fmt: skip
    answer: list[httpx.Response] = []
    racing = threading.Thread(target=lambda: answer.append(ask(page, csrf, confirm(entry))))
    with same_key_held(ai_app, account) as holder:
        racing.start()
        blocked_behind(live_db, holder)
        elsewhere: list[httpx.Response] = []
        body = confirm(entry)
        another_key = threading.Thread(target=lambda: elsewhere.append(ask(other, other_csrf, body, "probe-2")))
        another_key.start()
        another_key.join(10)
        assert [r.status_code for r in elsewhere] == [202]  # it did not wait for probe-1's turn
        job = queue_held(live_db, account, payload)
        with live_db.admin() as su:
            if held == "another user":
                su.execute("DELETE FROM provider_configs WHERE id = %s", (entry["id"],))
            else:
                su.execute("UPDATE provider_configs SET enabled = false WHERE id = %s", (entry["id"],))
    racing.join(10)
    (response,) = answer
    if held == "another request":
        assert response.status_code == 409 and contract.check("testAIProvider", response)["error"]["code"] == (
            "idempotency_conflict"
        )
    else:
        assert response.status_code == 202 and contract.check("testAIProvider", response)["job_id"] == str(job)
    assert len(probe_jobs(live_db, account)) == 2  # the held one and probe-2's


def test_a_request_whose_session_ran_out_while_it_waited_is_401(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """What the request finds after the wait is not answered once its credential is gone: not even that the key is
    taken (409), and nothing is queued."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = save(page, csrf, PRICED)
    payload = {
        "provider_config_id": entry["id"], "provider_version": entry["version"], "max_cost_cents": 30,
        "requested_by": str(account.user_id),
    }  # fmt: skip
    answer: list[httpx.Response] = []
    racing = threading.Thread(target=lambda: answer.append(ask(page, csrf, confirm(entry))))
    with same_key_held(ai_app, account) as holder:
        racing.start()
        blocked_behind(live_db, holder)
        job = queue_held(live_db, account, payload)
        with live_db.admin() as su:  # the request holds no session row while it waits; if it did, fail, not hang
            su.execute("SET lock_timeout = '5s'")
            su.execute("UPDATE sessions SET expires_at = clock_timestamp() WHERE user_id = %s", (account.user_id,))
    racing.join(10)
    (response,) = answer
    assert response.status_code == 401, response.text
    assert contract.check("testAIProvider", response)["error"]["code"] == "unauthenticated"
    assert [row[0] for row in probe_jobs(live_db, account)] == [job]


# T029 slice 4c-3: an entry shows its last probe's result (AIProvider.healthy, last_checked_at) only while the version
# probed is the entry's own (ADR-036 point 6).

CHECKED = "2026-12-05T12:34:56.123456+00:00"


def probed(live_db: LiveDatabase, entry: dict[str, Any], record: Any, extra: str = "") -> None:
    """The entry's capabilities hold `record` as its probe's result, with `extra` (JSON members) written into it."""
    written = json.dumps(record)
    if extra:
        written = written[:-1] + ", " + extra + "}"
    with live_db.admin() as su:
        su.execute(
            "UPDATE provider_configs SET capabilities = jsonb_set(capabilities, '{probe}', %s::jsonb) WHERE id = %s",
            (written, entry["id"]),
        )


def shown(page: TestClient, contract: Contract, entry: dict[str, Any]) -> tuple[Any, Any]:
    """The entry's healthy and last_checked_at as getAISettings shows them; the time as a datetime, which is in UTC
    (R1-03)."""
    (found,) = [e for e in contract.check("getAISettings", page.get(AI))["providers"] if e["id"] == entry["id"]]
    when = None if found["last_checked_at"] is None else datetime.fromisoformat(found["last_checked_at"])
    assert when is None or when.utcoffset() == timedelta(0)
    return found["healthy"], when


def written(entry: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """A probe's result as the write-back writes it, for that entry's version."""
    return {"healthy": True, "checked_at": CHECKED, "job_id": str(uuid.uuid4()), "run_id": str(uuid.uuid4()),
            "version": entry["version"]} | changes  # fmt: skip


AT = datetime(2026, 12, 5, 12, 34, 56, 123456, tzinfo=UTC)
LAST = datetime(9999, 12, 31, 23, 30, tzinfo=UTC)


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, (True, AT)),
        ({"healthy": False}, (False, AT)),
        ({"checked_at": "2026-12-05T18:04:56.123456+05:30"}, (True, AT)),  # another offset, the same time
        ({"version": "0" * 64}, (None, None)),  # another version: the entry changed since
        ({"run_id": None}, (None, None)),  # not a result as written
        ({"healthy": "true"}, (None, None)),
        ({"checked_at": "now"}, (None, None)),
        ({"checked_at": "10000-01-01T00:59:59+00:00"}, (None, None)),  # no Python datetime holds these
        ({"checked_at": "9999-12-31T23:59:59-01:00"}, (None, None)),
        ({"checked_at": "0001-01-01T00:00:00+14:00"}, (None, None)),
        ({"checked_at": "2026-12-05T12:34:56+00:00 BC"}, (None, None)),
        ({"checked_at": "10000-01-01T00:30:00+01:00"}, (True, LAST)),  # R1-01: in 9999 in UTC
        ({"checked_at": "9999-12-31T23:30:00Z"}, (True, LAST)),
    ],
    ids=[
        "ok", "failed", "offset", "another version", "no run", "not a boolean", "now", "10000", "9999 -01",
        "0001 +14", "BC", "10000 +01", "9999 Z",
    ],
)  # fmt: skip
def test_an_entry_shows_its_last_probe_only_while_it_is_the_version_probed(
    changes: dict[str, Any], expected: tuple[Any, Any], ai_app: FastAPI, make_account: Callable[..., Account],
    live_db: LiveDatabase, contract: Contract,
) -> None:  # fmt: skip
    """ADR-036 point 6: healthy and last_checked_at come from the probe's result in the entry's capabilities, given
    only while its version is the entry's current one; a result not as the write-back writes it, or a check time no
    datetime holds in UTC, shows as never probed. Once the entry's price changes, so does its version, and the result
    no longer shows."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = save(page, csrf, PRICED)
    assert shown(page, contract, entry) == (None, None)  # never probed
    probed(live_db, entry, written(entry, **changes))
    assert shown(page, contract, entry) == expected
    probed(live_db, entry, written(entry, **changes), extra='"note": ' + "9" * 5000)  # R1-02: other keys not read
    assert shown(page, contract, entry) == expected
    (changed,) = save(page, csrf, as_written(entry) | {"input_price": 101})
    assert changed["version"] != entry["version"] and shown(page, contract, changed) == (None, None)


def test_a_remote_fake_entry_s_version_tells_no_address_from_one_get_cannot_show(
    live_config: AppConfig, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """4c-3b R1-01 (ADR-036 point 6): the version counts whether the stored address is one the settings take, which
    for a remote fake entry is none (""). One written around the API that getAISettings shows as "" too is another
    version, so the probe result no longer shows; the address put back, it shows again."""
    app = create_app(live_config, fake=Fake())
    try:
        account = make_account()
        page, csrf = signed_in(app, account)
        (entry,) = save(page, csrf, FAKE_REMOTE)
        probed(live_db, entry, written(entry))
        assert shown(page, contract, entry) == (True, AT)
        for address, same in (("ftp://models.example/v1", False), ("", True)):
            with live_db.admin() as su:
                su.execute("UPDATE provider_configs SET base_url = %s WHERE id = %s", (address, entry["id"]))
            (now,) = contract.check("getAISettings", page.get(AI))["providers"]
            assert now["base_url"] == "" and (now["version"] == entry["version"]) is same
            assert shown(page, contract, entry) == ((True, AT) if same else (None, None))
    finally:
        app.state.engine.dispose()


@pytest.mark.usefixtures("remote_allowed")
def test_a_probe_asked_for_through_the_api_ends_through_the_worker_and_shows_on_its_entry(
    make_account: Callable[..., Account], live_db: LiveDatabase, live_config: AppConfig, contract: Contract
) -> None:
    """T029's acceptance: a remote fake entry saved through setAISettings, with the fake registered with the app and
    the worker as a test builds them (ADR-036 point 10); testAIProvider queues its probe; the worker does it with the
    fake; the receipt's status_url then shows the job succeeded, and the entry shows healthy, checked at the time its
    run recorded."""
    fake = Fake()
    app = create_app(live_config, fake=fake)
    engine = create_db_engine(live_config.database_url, pool_size=2)  # the runtime role, as the worker
    try:
        account = make_account()
        page, csrf = signed_in(app, account)
        (entry,) = save(page, csrf, FAKE_REMOTE | {"input_price": 100, "output_price": 100})
        response = ask(page, csrf, confirm(entry))
        assert response.status_code == 202, response.text
        receipt = contract.check("testAIProvider", response)
        claimed_at = time.monotonic()
        job = jobs.claim(engine, account.workspace_id, [probe.AI_PROBE], lease=jobs.LEASE)
        assert job is not None and str(job.id) == receipt["job_id"]
        worker.run_job(engine, job, probe.handler(live_config, engine, fake=fake), jobs.LEASE, claimed_at)
        assert contract.check("getJob", page.get(receipt["status_url"]))["state"] == "succeeded"
        assert fake.calls == [(uuid.UUID(entry["id"]), probe.PURPOSE)]
        with live_db.admin() as su:
            runs = su.execute("SELECT result->>'checked_at' FROM ai_runs WHERE job_id = %s", (job.id,)).fetchall()
        assert len(runs) == 1 and shown(page, contract, entry) == (True, datetime.fromisoformat(runs[0][0]))
    finally:
        engine.dispose()
        app.state.engine.dispose()
