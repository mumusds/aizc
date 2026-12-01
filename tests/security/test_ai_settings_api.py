"""Workspace AI settings (R018; ADR-028 points 2 and 5): defaults without a row, a full round trip, host entries
only from the instance configuration, routing rules, the entry list replaced as a whole, and other workspaces."""

import json
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx2 as httpx
import psycopg
import pytest
from conftest import Account, Contract, LiveDatabase, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import AppConfig, HostModel
from app.main import create_app

AI = "/api/v1/settings/ai"
EMBED, RERANK, LOCAL_GEN = HOST_MODELS = (
    HostModel(base_url="http://127.0.0.1:8081/v1", provider_type="local_tei", role="embedding", model_name="e-1024"),
    HostModel(base_url="http://127.0.0.1:8082/v1", provider_type="local_tei", role="rerank", model_name="r-1"),
    HostModel(base_url="http://10.89.0.5:8000/v1", provider_type="ollama", role="generation", model_name="g"),
)
REMOTE = {
    "name": "cloud",
    "location": "remote",
    "role": "generation",
    "provider_type": "openai_compatible",
    "base_url": "https://llm.example.com/v1",
    "model_name": "cloud-model",
    "enabled": True,
}
NO_ROUTING = dict.fromkeys(("generation_public", "generation_private", "embedding", "rerank"))
WRITE_KEYS = ("id", "name", "location", "role", "provider_type", "base_url", "model_name", "connector_id", "enabled")


@pytest.fixture
def ai_app(live_config: AppConfig) -> Iterator[FastAPI]:
    app = create_app(live_config.model_copy(update={"host_models": HOST_MODELS}))
    yield app
    app.state.engine.dispose()


def host(model: HostModel, **changes: Any) -> dict[str, Any]:
    return {"name": model.model_name, "location": "host", **model.model_dump(), "enabled": True, **changes}


def settings(providers: Any = (), routing: dict[str, Any] | None = None, **changes: Any) -> dict[str, Any]:
    return {
        "enabled": False,
        "remote_content_policy": "disabled",
        "daily_budget": None,
        "embedding_dimension": 1024,
        "output_locale": None,
        "routing": routing or NO_ROUTING,
        "providers": list(providers),
        **changes,
    }


def as_written(provider: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {key: provider[key] for key in WRITE_KEYS} | changes


def signed_in(app: FastAPI, account: Account) -> tuple[TestClient, str]:
    page = browser(app)
    return page, sign_in(page, account)


def put(page: TestClient, csrf: str, body: Any) -> httpx.Response:
    return page.put(AI, content=json.dumps(body), headers=writes(csrf) | {"Content-Type": "application/json"})


def refused(response: httpx.Response, contract: Contract, status: int = 422) -> list[str]:
    assert response.status_code == status, response.text
    fields: list[str] = contract.check("setAISettings", response)["error"]["details"].get("fields", [])
    return fields


def test_a_workspace_without_settings_reads_the_defaults(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    page, _ = signed_in(ai_app, account)
    response = page.get(AI)
    assert response.status_code == 200
    assert contract.check("getAISettings", response) == settings()
    with live_db.admin() as su:
        row = su.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s", (account.workspace_id,)).fetchone()
    assert row is None


def test_saved_settings_read_back_item_by_item_in_another_session(
    ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    chosen: dict[str, Any] = {
        "enabled": True,
        "remote_content_policy": "public_only",
        "daily_budget": 12.5,
        "output_locale": "en",
    }
    first = put(page, csrf, settings([*map(host, HOST_MODELS), REMOTE], **chosen))
    assert first.status_code == 200, first.text
    entries = contract.check("setAISettings", first)["providers"]
    ids = {e["model_name"]: e["id"] for e in entries}
    routing = {
        "generation_public": ids["cloud-model"],
        "generation_private": ids["g"],
        "embedding": ids["e-1024"],
        "rerank": ids["r-1"],
    }
    second = put(page, csrf, settings([as_written(e) for e in entries], routing, **chosen))
    assert second.status_code == 200, second.text
    other, _ = signed_in(ai_app, account)
    body = contract.check("getAISettings", other.get(AI))
    assert {k: body[k] for k in (*chosen, "embedding_dimension")} == chosen | {"embedding_dimension": 1024}
    assert body["routing"] == routing
    assert body["providers"] == contract.check("setAISettings", second)["providers"] == entries
    assert [e["api_key_configured"] for e in entries] == [False] * 4


@pytest.mark.parametrize(
    "changes",
    [
        {"base_url": "http://127.0.0.1:9999/v1"},  # an address the instance does not run
        {"provider_type": "openai_compatible"},
        {"role": "rerank"},
        {"model_name": "e-2048"},
    ],
)
def test_a_host_entry_must_match_the_instance_configuration_exactly(
    changes: dict[str, str], ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    page, csrf = signed_in(ai_app, make_account())
    assert refused(put(page, csrf, settings([host(EMBED, **changes)])), contract) == ["body.providers.0"]
    assert page.get(AI).json()["providers"] == []


@pytest.mark.parametrize(
    ("entry", "fields"),
    [
        (host(EMBED, connector_id=str(uuid.uuid4())), ["connector_id"]),
        (REMOTE | {"base_url": "ftp://llm.example.com/v1"}, ["base_url"]),
        (REMOTE | {"base_url": "https://user:pw@llm.example.com/v1"}, ["base_url"]),
        (REMOTE | {"connector_id": str(uuid.uuid4())}, ["connector_id"]),
        (REMOTE | {"api_key": "sk-synthetic-not-stored"}, ["api_key"]),
        (REMOTE | {"location": "connector"}, ["base_url", "connector_id"]),
        (REMOTE | {"location": "connector", "base_url": "", "role": "embedding"}, ["role", "connector_id"]),
        (REMOTE | {"id": str(uuid.uuid4())}, ["id"]),
    ],
)
def test_entries_breaking_the_location_rules_are_refused(
    entry: dict[str, Any],
    fields: list[str],
    ai_app: FastAPI,
    make_account: Callable[..., Account],
    contract: Contract,
) -> None:
    page, csrf = signed_in(ai_app, make_account())
    response = put(page, csrf, settings([REMOTE, entry]))
    assert refused(response, contract) == [f"body.providers.1.{field}" for field in fields]
    assert "sk-synthetic" not in response.text
    assert page.get(AI).json()["providers"] == []


def test_a_connector_entry_needs_an_active_connector_of_the_workspace(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    with live_db.admin() as su:
        row = su.execute(
            "INSERT INTO model_connectors(workspace_id, name, token_hash, created_by) VALUES (%s, 'lan', %s, %s)"
            " RETURNING id",
            (account.workspace_id, "0" * 64, account.user_id),
        ).fetchone()
    assert row is not None
    page, csrf = signed_in(ai_app, account)
    entry = REMOTE | {"location": "connector", "base_url": "", "connector_id": str(row[0])}
    saved = put(page, csrf, settings([entry]))
    assert saved.status_code == 200, saved.text
    assert contract.check("setAISettings", saved)["providers"][0]["connector_id"] == str(row[0])


@pytest.mark.parametrize(
    ("slot", "target"),
    [
        ("generation_private", "cloud-model"),  # private content never goes to a remote entry
        ("generation_public", "e-1024"),
        ("embedding", "g"),
        ("rerank", "e-1024"),
        ("embedding", "unknown"),
    ],
)
def test_routing_slots_take_only_entries_their_role_and_location_allow(
    slot: str, target: str, ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    page, csrf = signed_in(ai_app, make_account())
    saved = put(page, csrf, settings([*map(host, HOST_MODELS), REMOTE]))
    entries = contract.check("setAISettings", saved)["providers"]
    ids = {e["model_name"]: e["id"] for e in entries} | {"unknown": str(uuid.uuid4())}
    renamed = [as_written(e, name="renamed") for e in entries]
    response = put(page, csrf, settings(renamed, NO_ROUTING | {slot: ids[target]}, enabled=True))
    assert refused(response, contract) == [f"body.routing.{slot}"]
    after = page.get(AI).json()
    assert after["providers"] == entries and after["enabled"] is False  # rolled back as a whole


def test_entries_left_out_are_removed_unless_something_still_refers_to_them(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    cloud, embed = contract.check("setAISettings", put(page, csrf, settings([REMOTE, host(EMBED)])))["providers"]
    routed = NO_ROUTING | {"embedding": embed["id"]}
    kept = put(page, csrf, settings([as_written(embed)], routed))
    assert [e["id"] for e in contract.check("setAISettings", kept)["providers"]] == [embed["id"]]
    assert refused(put(page, csrf, settings([], routed)), contract) == ["body.routing.embedding"]
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO ai_runs(workspace_id, provider_config_id, purpose, input_hash, prompt_version, model_version,"
            " state) VALUES (%s, %s, 'embed', %s, 'v1', 'v1', 'succeeded')",
            (account.workspace_id, embed["id"], "0" * 64),
        )
    assert refused(put(page, csrf, settings([])), contract, status=409) == []
    after = page.get(AI).json()
    assert [e["id"] for e in after["providers"]] == [embed["id"]] and after["routing"] == routed
    assert cloud["id"] not in json.dumps(after)


def test_entries_of_another_workspace_can_be_neither_changed_nor_routed_to(
    ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    owner, other = make_account(), make_account()
    page, csrf = signed_in(ai_app, owner)
    (entry,) = contract.check("setAISettings", put(page, csrf, settings([REMOTE])))["providers"]
    intruder, intruder_csrf = signed_in(ai_app, other)
    assert intruder.get(AI).json()["providers"] == []
    takeover = put(intruder, intruder_csrf, settings([as_written(entry, base_url="https://evil.example/v1")]))
    assert refused(takeover, contract) == ["body.providers.0.id"]
    routed = put(intruder, intruder_csrf, settings([], NO_ROUTING | {"generation_public": entry["id"]}))
    assert refused(routed, contract) == ["body.routing.generation_public"]
    assert page.get(AI).json()["providers"] == [entry]


@pytest.mark.parametrize("budget", [-1, float("nan"), float("inf")])
def test_a_budget_must_be_a_finite_non_negative_number(
    budget: float, ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    page, csrf = signed_in(ai_app, make_account())
    assert refused(put(page, csrf, settings(daily_budget=budget)), contract) == ["body.daily_budget"]
    assert page.get(AI).json()["daily_budget"] is None


def test_concurrent_writes_of_a_workspace_queue_instead_of_merging_their_lists(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    sessions = [signed_in(ai_app, account) for _ in range(2)]
    assert put(*sessions[0], settings()).status_code == 200  # the settings row exists from here on
    with psycopg.connect(live_db.admin_url) as holder, ThreadPoolExecutor(2) as pool:
        holder.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR UPDATE", (account.workspace_id,))
        futures = [
            pool.submit(put, page, csrf, settings([REMOTE | {"name": f"writer-{i}"}]))
            for i, (page, csrf) in enumerate(sessions)
        ]
        with live_db.admin() as watcher:
            for _ in range(200):
                (waiting,) = watcher.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE usename = %s AND wait_event_type = 'Lock'",
                    (live_db.app_role,),
                ).fetchone() or (0,)
                if waiting == 2:
                    break
                time.sleep(0.05)
        assert waiting == 2 and not any(f.done() for f in futures)
        holder.rollback()
        assert [f.result(timeout=30).status_code for f in futures] == [200, 200]
    names = [e["name"] for e in contract.check("getAISettings", sessions[0][0].get(AI))["providers"]]
    assert len(names) == 1  # the later write replaced the earlier list rather than adding to it
