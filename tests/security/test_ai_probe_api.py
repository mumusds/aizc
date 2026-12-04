"""testAIProvider (ADR-036 point 6): a confirmed, cost-capped probe queued as an ai_probe job; a retried request
replays its receipt; the refusals queue nothing; 422s before 409s."""

import json
import threading
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Account, Contract, LiveDatabase, bearer, browser, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_ai_settings_api import EMBED, LOCAL_GEN, REMOTE, add_connector, host, put, settings, signed_in

from app.config import AppConfig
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
    ["switched off", "workspace AI off", "connector", "withdrawn host", "price unknown", "max_cost short",
     "switched off and changed"],
)  # fmt: skip
def test_an_entry_that_cannot_be_probed_now_is_refused_and_nothing_is_queued(
    case: str, ai_app: FastAPI, live_config: AppConfig, make_account: Callable[..., Account],
    live_db: LiveDatabase, contract: Contract,
) -> None:  # fmt: skip
    """422 on body.provider_id for the entry, on body.max_cost when it does not cover one attempt's ceiling (0.1045
    at these prices); a 422 comes before a changed version's 409."""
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
        with (
            live_db.admin() as su
        ):  # priced around setAISettings (which takes no price for it): its location refuses it
            su.execute(
                "UPDATE provider_configs SET capabilities = capabilities || %s::jsonb WHERE id = %s",
                ('{"prices": {"input": 100, "output": 100}}', entry["id"]),
            )
    elif case == "withdrawn host":
        (entry,) = save(page, csrf, host(LOCAL_GEN))
        app = create_app(live_config)  # the instance no longer runs it
    elif case == "price unknown":
        (entry,) = save(page, csrf, REMOTE | {"input_price": 100})
    elif case == "max_cost short":
        (entry,) = save(page, csrf, PRICED)
        max_cost, where = 0.1, "body.max_cost"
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
    host embedding entry is probed all the same."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = save(page, csrf, REMOTE | {"input_price": 0, "output_price": 10_000})
    assert fields(ask(page, csrf, confirm(entry, max_cost=0)), contract) == ["body.max_cost"]
    assert ask(page, csrf, confirm(entry, max_cost=0.01)).status_code == 202
    (embedding,) = save(page, csrf, host(EMBED), enabled=False)
    assert ask(page, csrf, confirm(embedding, max_cost=0), key="probe-2").status_code == 202
    assert len(probe_jobs(live_db, account)) == 2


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


@pytest.mark.parametrize(
    ("change", "where"),
    [
        ({"allow_billable": False}, "body.allow_billable"),
        ({"max_cost": 0.001}, "body.max_cost"),
        ({"max_cost": 1.01}, "body.max_cost"),
        ({"max_cost": "0.29"}, "body.max_cost"),
        ({"provider_version": "A" * 64}, "body.provider_version"),
        ({"provider_version": "a" * 64 + "\n"}, "body.provider_version"),
        (None, "header.idempotency-key"),
    ],
    ids=["not billable", "three decimals", "over a dollar", "a string", "upper case", "a trailing newline", "no key"],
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
def test_a_request_racing_one_with_the_same_key_gets_its_receipt_or_409(
    held: str, ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """A probe job with the key, queued by a transaction not yet committed when this request looks: the request waits
    on it, then gets its receipt when it is the same request (whoever asked) and 409 when it is another."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = save(page, csrf, PRICED)
    asker = account.user_id if held == "the same request" else make_account().user_id
    payload = {
        "provider_config_id": entry["id"], "provider_version": entry["version"],
        "max_cost_cents": 30 if held == "another request" else 29, "requested_by": str(asker),
    }  # fmt: skip
    answer: list[httpx.Response] = []
    with live_db.admin() as su:
        su.execute("BEGIN")
        job = su.execute(
            "INSERT INTO jobs(workspace_id, type, payload, dedupe_key) VALUES (%s, 'ai_probe', %s, 'ai_probe:probe-1')"
            " RETURNING id",
            (account.workspace_id, json.dumps(payload)),
        ).fetchone()
        assert job is not None
        racing = threading.Thread(target=lambda: answer.append(ask(page, csrf, confirm(entry))))
        racing.start()
        racing.join(1.0)
        assert racing.is_alive()  # waiting on the uncommitted job
        su.execute("COMMIT")
    racing.join(10)
    (response,) = answer
    if held == "another request":
        assert response.status_code == 409 and contract.check("testAIProvider", response)["error"]["code"] == (
            "idempotency_conflict"
        )
    else:
        assert response.status_code == 202 and contract.check("testAIProvider", response)["job_id"] == str(job[0])
    assert len(probe_jobs(live_db, account)) == 1
