"""Workspace AI settings (R018; ADR-028 points 2 and 5): defaults without a row, a full round trip, host entries
only from the instance configuration, routing rules, the entry list replaced as a whole, and other workspaces."""

import base64
import json
import math
import secrets
import sys
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx2 as httpx
import psycopg
import pytest
from conftest import Account, Contract, LiveDatabase, bearer, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import event

from app.ai.fake import Fake
from app.config import AppConfig, HostModel
from app.main import create_app

AI = "/api/v1/settings/ai"
EMBED, RERANK, LOCAL_GEN = HOST_MODELS = (
    HostModel(base_url="http://127.0.0.1:8081/v1", provider_type="local_tei", role="embedding", model_name="e-1024"),
    HostModel(base_url="http://127.0.0.1:8082/v1", provider_type="local_tei", role="rerank", model_name="r-1"),
    HostModel(base_url="http://10.89.0.5:8000/v1", provider_type="ollama", role="generation", model_name="g"),
)
# Another embedding model the instance runs, to try swapping an entry to.
EMBED_B = HostModel(base_url="http://127.0.0.1:8083/v1", provider_type="local_tei", role="embedding", model_name="e-b")
# Another model at EMBED's own address and adapter: only the model name differs (R2-04).
EMBED_C = HostModel(base_url=EMBED.base_url, provider_type=EMBED.provider_type, role="embedding", model_name="e-c")
# EMBED's own model under another role, and through another adapter: only that field differs (R7-03).
EMBED_R = HostModel(
    base_url=EMBED.base_url, provider_type=EMBED.provider_type, role="rerank", model_name=EMBED.model_name
)
EMBED_P = HostModel(base_url=EMBED.base_url, provider_type="other_tei", role="embedding", model_name=EMBED.model_name)
# EMBED's own model at another address: only the address differs (R6-02).
EMBED_D = HostModel(base_url="http://127.0.0.1:8084/v1", provider_type=EMBED.provider_type, role="embedding",
                    model_name=EMBED.model_name)  # fmt: skip
REMOTE = {
    "name": "cloud",
    "location": "remote",
    "role": "generation",
    "provider_type": "openai_compatible",
    "base_url": "https://llm.example.com/v1",
    "model_name": "cloud-model",
    "enabled": True,
}
# Fake entries (ADR-036 point 10): a remote one has no address, a host one is a model the instance lists.
FAKE_REMOTE = REMOTE | {"name": "stand-in", "provider_type": "fake", "base_url": "", "model_name": "fake-m",
                        "input_price": 1.5, "output_price": 2}  # fmt: skip
FAKE_HOST = HostModel(base_url="http://127.0.0.1:8090/v1", provider_type="fake", role="generation", model_name="fake-h")
NO_ROUTING = dict.fromkeys(("generation_public", "generation_private", "embedding", "rerank"))
WRITE_KEYS = ("id", "name", "location", "role", "provider_type", "base_url", "model_name", "connector_id", "enabled")


# The host models ai_app's instance runs, in its configuration's order.
AI_APP_MODELS = (*HOST_MODELS, EMBED_B, EMBED_C, EMBED_D, EMBED_R, EMBED_P)


@pytest.fixture
def ai_app(live_config: AppConfig) -> Iterator[FastAPI]:
    app = create_app(live_config.model_copy(update={"host_models": AI_APP_MODELS}))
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


def read_back(
    written: dict[str, Any], spent: float = 0.0, unknown: bool = False, revision: str = "1"
) -> dict[str, Any]:
    """What GET answers in ai_app for settings saved as written: with today's spend (ADR-036), the instance's host
    models and the settings' revision (ADR-042; 1 before the first save), which are read only."""
    hosts = [m.model_dump() for m in AI_APP_MODELS]
    today = {"daily_spent": spent, "daily_spent_unknown": unknown, "daily_spent_unbounded": False}
    return written | today | {"revision": revision, "host_models": hosts}


def as_written(provider: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {key: provider[key] for key in WRITE_KEYS} | changes


def signed_in(app: FastAPI, account: Account) -> tuple[TestClient, str]:
    page = browser(app)
    return page, sign_in(page, account)


def put(page: TestClient, csrf: str, body: Any, if_match: str | None = None) -> httpx.Response:
    headers = writes(csrf) | {"Content-Type": "application/json"} | ({} if if_match is None else {"If-Match": if_match})
    return page.put(AI, content=json.dumps(body), headers=headers)


RUN_SQL = (
    "INSERT INTO ai_runs(workspace_id, provider_config_id, purpose, input_hash, prompt_version, model_version,"
    " state) VALUES (%s, %s, 'embed', %s, 'v1', 'v1', 'succeeded')"
)


def record_run(live_db: LiveDatabase, account: Account, entry_id: str) -> None:
    """An AI run that used the entry, which no longer holds the entry (ADR-036 point 7)."""
    with live_db.admin() as su:
        su.execute(RUN_SQL, (account.workspace_id, entry_id, "0" * 64))


PROFILE_SQL = (
    "INSERT INTO embedding_profiles(workspace_id, provider_config_id, model_name, model_version, normalization,"
    " status) VALUES (%s, %s, %s, 'v1', 'l2', 'active')"
)


def add_profile(live_db: LiveDatabase, account: Account, entry_id: str) -> None:
    """An embedding profile of the entry, which makes the entry undeletable and its model identity fixed."""
    with live_db.admin() as su:
        su.execute(PROFILE_SQL, (account.workspace_id, entry_id, EMBED.model_name))


def add_connector(live_db: LiveDatabase, account: Account, name: str = "lan") -> str:
    with live_db.admin() as su:
        row = su.execute(
            "INSERT INTO model_connectors(workspace_id, name, token_hash, created_by) VALUES (%s, %s, %s, %s)"
            " RETURNING id",
            (account.workspace_id, name, secrets.token_hex(32), account.user_id),
        ).fetchone()
    assert row is not None
    return str(row[0])


def wait_for_lock_waiters(live_db: LiveDatabase, count: int) -> bool:
    """Polls until `count` sessions of the runtime role wait on a lock (at most ten seconds)."""
    with live_db.admin() as watcher:
        for _ in range(200):
            row = watcher.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE usename = %s AND wait_event_type = 'Lock'",
                (live_db.app_role,),
            ).fetchone()
            if row is not None and row[0] == count:
                return True
            time.sleep(0.05)
    return False


def refused(response: httpx.Response, contract: Contract, status: int = 422) -> list[str]:
    assert response.status_code == status, response.text
    fields: list[str] = contract.check("setAISettings", response)["error"]["details"].get("fields", [])
    return fields


def test_settings_show_the_instance_s_host_models_in_its_order(
    live_config: AppConfig, make_account: Callable[..., Account], contract: Contract
) -> None:
    """ADR-042: getAISettings and setAISettings show the instance's host_models as configured, in that order, so a
    workspace can pick one and tell a retired entry (a host entry matching none); an instance with none shows []."""
    account = make_account()
    for models in ((LOCAL_GEN, EMBED), ()):
        app = create_app(live_config.model_copy(update={"host_models": models}))
        try:
            page, csrf = signed_in(app, account)
            shown = [m.model_dump() for m in models]
            assert contract.check("getAISettings", page.get(AI))["host_models"] == shown
            assert contract.check("setAISettings", put(page, csrf, settings()))["host_models"] == shown
        finally:
            app.state.engine.dispose()


def test_a_host_entry_is_retired_by_its_stored_identity_not_by_the_address_shown(
    live_config: AppConfig, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-042: AIProvider.retired is a host entry whose stored address, adapter, role and model name match none of
    host_models (ADR-030 point 2). A stored address with user info reads as the offered one (shown_url), yet it is
    another address, so the entry is retired; one field off is retired too; a remote entry never is."""
    offered = HostModel(
        base_url="http://127.0.0.1:8081/v1", provider_type="local_tei", role="embedding", model_name="m"
    )
    rows = {  # name: (location, base_url, provider_type, role, model_name), retired
        "same": (("host", offered.base_url, "local_tei", "embedding", "m"), False),
        "user_info": (("host", "http://u:k3y-host@127.0.0.1:8081/v1", "local_tei", "embedding", "m"), True),
        "address": (("host", "http://127.0.0.1:8082/v1", "local_tei", "embedding", "m"), True),
        "adapter": (("host", offered.base_url, "ollama", "embedding", "m"), True),
        "role": (("host", offered.base_url, "local_tei", "rerank", "m"), True),
        "model": (("host", offered.base_url, "local_tei", "embedding", "n"), True),
        "cloud": (("remote", offered.base_url, "local_tei", "embedding", "m"), False),
    }
    account = make_account()
    with live_db.admin() as su:
        for name, ((location, url, adapter, role, model), _) in rows.items():
            su.execute(
                "INSERT INTO provider_configs(workspace_id, name, location, role, provider_type, base_url, model_name,"
                " enabled) VALUES (%s, %s, %s, %s, %s, %s, %s, false)",
                (account.workspace_id, name, location, role, adapter, url, model),
            )
    app = create_app(live_config.model_copy(update={"host_models": (offered,)}))
    try:
        page, csrf = signed_in(app, account)
        shown = {e["name"]: e for e in contract.check("getAISettings", page.get(AI))["providers"]}
        assert shown["user_info"]["base_url"] == shown["same"]["base_url"] == offered.base_url
        assert {name: e["retired"] for name, e in shown.items()} == {name: row[1] for name, row in rows.items()}
        # Kept as stored and switched off, they are saved; the response judges them the same way.
        saved = contract.check("setAISettings", put(page, csrf, settings([as_written(e) for e in shown.values()])))
        assert {e["name"]: e["retired"] for e in saved["providers"]} == {name: row[1] for name, row in rows.items()}
    finally:
        app.state.engine.dispose()


def test_a_workspace_without_settings_reads_the_defaults(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    page, _ = signed_in(ai_app, account)
    response = page.get(AI)
    assert response.status_code == 200
    assert contract.check("getAISettings", response) == read_back(settings())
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
        {"role": "generation"},  # the instance runs this model for embedding and rerank only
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
        (REMOTE | {"base_url": "https://llm.example.com/v1?api_key=sk-synthetic-query"}, ["base_url"]),
        (REMOTE | {"base_url": "https://llm.example.com/v1#sk-synthetic-fragment"}, ["base_url"]),
        (REMOTE | {"base_url": "https://llm.example.com/v1?"}, ["base_url"]),
        (REMOTE | {"base_url": "https://llm.example.com:invalid/v1"}, ["base_url"]),
        (REMOTE | {"base_url": "https://llm.example.com:70000/v1"}, ["base_url"]),
        (REMOTE | {"base_url": "https://llm.example.com:0/v1"}, ["base_url"]),
        (REMOTE | {"name": "nul\u0000name"}, ["name"]),
        (REMOTE | {"model_name": "model\u0000"}, ["model_name"]),
        (REMOTE | {"connector_id": str(uuid.uuid4())}, ["connector_id"]),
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


def test_an_at_sign_in_the_path_of_a_remote_address_is_not_a_credential(
    ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    page, csrf = signed_in(ai_app, make_account())
    saved = put(page, csrf, settings([REMOTE | {"base_url": "https://llm.example.com:8443/@team/v1"}]))
    assert contract.check("setAISettings", saved)["providers"][0]["base_url"] == "https://llm.example.com:8443/@team/v1"


def test_a_remote_entry_with_a_stored_remote_policy_can_become_a_host_entry(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """provider_configs.remote_policy is not in the API; a non-default value must not make the change fail."""
    account = make_account()
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO provider_configs(workspace_id, name, location, role, provider_type, base_url, model_name,"
            " enabled, remote_policy) VALUES (%s, 'cloud', 'remote', 'embedding', 'openai_compatible',"
            " 'https://llm.example.com/v1', 'cloud-embed', false, 'public_only')",
            (account.workspace_id,),
        )
    page, csrf = signed_in(ai_app, account)
    (entry,) = contract.check("getAISettings", page.get(AI))["providers"]
    changed = put(page, csrf, settings([as_written(entry) | host(EMBED)]))
    (now,) = contract.check("setAISettings", changed)["providers"]
    assert now == entry | host(EMBED) | {"id": entry["id"], "version": now["version"]}
    assert now["version"] != entry["version"]  # another model (ADR-036)


def test_a_connector_entry_needs_an_active_connector_of_the_workspace_when_bound_or_switched_on(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account, other = make_account(), make_account()
    lan, spare, foreign = (
        add_connector(live_db, account),
        add_connector(live_db, account, "spare"),
        add_connector(live_db, other),
    )
    page, csrf = signed_in(ai_app, account)
    entry = REMOTE | {"location": "connector", "base_url": "", "connector_id": lan}
    elsewhere = put(page, csrf, settings([entry | {"connector_id": foreign}]))
    assert refused(elsewhere, contract) == ["body.providers.0.connector_id"]
    first = contract.check("setAISettings", put(page, csrf, settings([entry, REMOTE])))["providers"]
    (saved,), (cloud,) = ([e for e in first if e["location"] == where] for where in ("connector", "remote"))
    routing = NO_ROUTING | {"generation_public": cloud["id"], "generation_private": saved["id"]}
    kept = [as_written(saved), as_written(cloud)]
    assert (
        put(page, csrf, settings(kept, routing, enabled=True, remote_content_policy="public_only")).status_code == 200
    )
    add_profile(live_db, account, saved["id"])
    with live_db.admin() as su:
        su.execute(
            "UPDATE model_connectors SET state = 'revoked', revoked_at = now() WHERE id = ANY(%s)", ([lan, spare],)
        )
    # Only the workspace switch changes: the revoked binding, repeated as stored, does not block turning egress off.
    off = put(page, csrf, settings(kept, routing, enabled=True))
    assert contract.check("setAISettings", off)["remote_content_policy"] == "disabled"
    other_page, _ = signed_in(ai_app, account)
    assert contract.check("getAISettings", other_page.get(AI))["remote_content_policy"] == "disabled"
    # Bindings are checked: enabling the entry again, binding it to another revoked connector, or a new entry.
    paused = [as_written(saved, enabled=False), as_written(cloud)]
    assert put(page, csrf, settings(paused, routing)).status_code == 200
    assert refused(put(page, csrf, settings(kept, routing)), contract) == ["body.providers.0.connector_id"]
    rebound = [as_written(saved, enabled=False, connector_id=spare), as_written(cloud)]
    assert refused(put(page, csrf, settings(rebound, routing)), contract) == ["body.providers.0.connector_id"]
    added = put(page, csrf, settings([*paused, entry], routing))
    assert refused(added, contract) == ["body.providers.2.connector_id"]


@pytest.mark.parametrize("reference", ["profile", "run"])
def test_only_an_entry_a_profile_refers_to_cannot_become_another_model(
    reference: str, ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-036 point 7: an entry an embedding profile refers to keeps its model identity (409), as its vectors depend on
    that model; its name and switch may change. One only an AI run refers to may become another model, as a run names
    the model it used itself. Control: an entry nothing refers to may."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    saved = contract.check("setAISettings", put(page, csrf, settings([host(EMBED), host(EMBED, name="free")])))
    (used,), (free,) = ([e for e in saved["providers"] if e["name"] == name] for name in ("e-1024", "free"))
    (add_profile if reference == "profile" else record_run)(live_db, account, used["id"])
    swapped = put(page, csrf, settings([as_written(used), as_written(free) | host(EMBED_B, name="free")]))
    assert swapped.status_code == 200, swapped.text
    after = contract.check("setAISettings", swapped)["providers"]
    free_now = next(entry for entry in after if entry["id"] == free["id"])
    for other in (
        host(EMBED_B),
        {"model_name": EMBED_C.model_name},
        {"base_url": EMBED_D.base_url},
        {"role": "rerank"},
        {"provider_type": EMBED_P.provider_type},
        {"location": "remote"},  # the same address and model, now a remote entry
        REMOTE | {"role": "embedding"},
    ):
        response = put(page, csrf, settings([as_written(used) | other, as_written(free_now)]))
        if reference == "profile":
            assert refused(response, contract, status=409) == []
        else:
            now = next(e for e in contract.check("setAISettings", response)["providers"] if e["id"] == used["id"])
            assert as_written(now) == as_written(used) | other
    if reference == "profile":
        assert page.get(AI).json()["providers"] == after
    renamed = put(page, csrf, settings([as_written(used, name="kept", enabled=False), as_written(free_now)]))
    assert renamed.status_code == 200, renamed.text


def test_a_profile_added_while_a_put_runs_is_seen_before_the_entry_changes(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = contract.check("setAISettings", put(page, csrf, settings([host(EMBED)])))["providers"]
    # The holder is the inner context: on a failed assertion it rolls back before the pool waits for its worker.
    with ThreadPoolExecutor(1) as pool, psycopg.connect(live_db.admin_url) as holder:
        holder.execute(PROFILE_SQL, (account.workspace_id, entry["id"], EMBED.model_name))  # not committed yet
        future = pool.submit(put, page, csrf, settings([as_written(entry) | host(EMBED_B)]))
        assert wait_for_lock_waiters(live_db, 1) and not future.done()
        holder.commit()
        response = future.result(timeout=30)
    assert refused(response, contract, status=409) == []
    assert page.get(AI).json()["providers"] == [entry]


def test_a_host_entry_the_instance_no_longer_runs_can_only_be_kept_as_stored_and_switched_off(
    live_config: AppConfig, ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase,
    contract: Contract,
) -> None:  # fmt: skip
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    saved = contract.check("setAISettings", put(page, csrf, settings([host(EMBED), host(LOCAL_GEN)])))["providers"]
    first = [next(entry for entry in saved if entry["role"] == role) for role in ("embedding", "generation")]
    entries = [as_written(entry) for entry in first]
    routed = NO_ROUTING | {"embedding": first[0]["id"], "generation_private": first[1]["id"]}
    # Routed and on, egress allowed, generation switched off.
    assert put(page, csrf, settings(entries, routed, remote_content_policy="public_only")).status_code == 200
    add_profile(live_db, account, first[0]["id"])
    # The instance dropped both; EMBED_B is still there to try turning the profiled entry into.
    retired = create_app(live_config.model_copy(update={"host_models": (RERANK, EMBED_B)}))
    try:
        page, csrf = signed_in(retired, account)
        both = ["body.providers.0", "body.providers.1"]
        # Neither may stay on: not when the workspace is switched back on, and not repeated as stored either.
        assert refused(put(page, csrf, settings(entries, routed, enabled=True)), contract) == both
        assert contract.check("getAISettings", page.get(AI))["enabled"] is False
        assert refused(put(page, csrf, settings(entries, routed)), contract) == both
        assert contract.check("getAISettings", page.get(AI))["remote_content_policy"] == "public_only"
        # Switched off they no longer block the rest of the settings, and the slots may keep naming them.
        off = [as_written(entry, enabled=False) for entry in first]
        kept = contract.check("setAISettings", put(page, csrf, settings(off, routed)))
        # ADR-042: both read as retired now, by the same rule the save just applied
        assert sorted(kept["providers"], key=lambda e: e["role"]) == [
            entry | {"enabled": False, "retired": True} for entry in first
        ]
        assert kept["routing"] == routed
        # That same request turned egress off (R1-03); another session reads it back with the slots unchanged.
        other, _ = signed_in(retired, account)
        read = contract.check("getAISettings", other.get(AI))
        assert (read["remote_content_policy"], read["routing"]) == ("disabled", routed)
        # ADR-030: an optional field left out compares as null, so leaving out connector_id keeps them too.
        omitted = [{key: value for key, value in entry.items() if key != "connector_id"} for entry in off]
        again = contract.check("setAISettings", put(page, csrf, settings(omitted, routed)))
        assert again == kept | {"revision": again["revision"]}  # saved again: only the revision moved on (ADR-042)
        # Every 422 before any 409: turning the profiled entry into a model the instance runs passes the host rule
        # and meets the 409; the same change with an embedding slot naming a generation entry meets the 422 first.
        swap = [as_written(first[0]) | host(EMBED_B, enabled=False), off[1]]
        assert refused(put(page, csrf, settings(swap, routed)), contract, status=409) == []
        bad_slot = routed | {"embedding": first[1]["id"]}
        assert "body.routing.embedding" in refused(put(page, csrf, settings(swap, bad_slot)), contract)
        assert contract.check("getAISettings", page.get(AI)) == again  # neither failure changed anything
        # Any change is a write and is checked: a new name, or a slot that newly names one.
        renamed = put(page, csrf, settings([as_written(first[0], enabled=False, name="renamed"), off[1]], routed))
        assert refused(renamed, contract) == ["body.providers.0"]
        assert put(page, csrf, settings(off)).status_code == 200
        newly = ["body.routing.generation_private", "body.routing.embedding"]
        assert refused(put(page, csrf, settings(off, routed)), contract) == newly
    finally:
        retired.state.engine.dispose()


def as_read(entry: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """An entry written back as GET shows it, prices included."""
    return as_written(entry, input_price=entry["input_price"], output_price=entry["output_price"], **changes)


def test_fake_entries_are_written_only_while_a_fake_is_registered(
    live_config: AppConfig, make_account: Callable[..., Account], contract: Contract
) -> None:
    """ADR-036 point 10: with the fake registered, as a test builds the app, a remote fake entry has no address and a
    host one is a model the instance lists. Without it, as production runs, a fake entry added, switched on or changed
    into is 422, and so is a slot newly naming one, while stored ones carried as they are and switched off keep their
    slots and let the same request turn egress off."""
    config = live_config.model_copy(update={"host_models": (*HOST_MODELS, FAKE_HOST)})
    registered, plain = create_app(config, fake=Fake()), create_app(config)
    try:
        account = make_account()
        page, csrf = signed_in(registered, account)
        addressed, unlisted = FAKE_REMOTE | {"base_url": REMOTE["base_url"]}, host(FAKE_HOST, model_name="fake-x")
        wrong = ["body.providers.0.base_url", "body.providers.1"]
        assert refused(put(page, csrf, settings([addressed, unlisted])), contract) == wrong
        nowhere = REMOTE | {"base_url": ""}  # only a fake goes without an address
        assert refused(put(page, csrf, settings([nowhere])), contract) == ["body.providers.0.base_url"]
        written = [FAKE_REMOTE, host(FAKE_HOST), REMOTE]
        saved = contract.check("setAISettings", put(page, csrf, settings(written)))["providers"]
        stand_in, on_host, cloud = (next(e for e in saved if e["name"] == w["name"]) for w in written)
        routed = NO_ROUTING | {"generation_public": stand_in["id"], "generation_private": on_host["id"]}
        entries = [as_read(entry) for entry in (stand_in, on_host, cloud)]
        on = {"enabled": True, "remote_content_policy": "public_only"}
        assert put(page, csrf, settings(entries, routed, **on)).status_code == 200
        # Without the fake both are refused while switched on, sent back as stored or not, egress on or off.
        page, csrf = signed_in(plain, account)
        both = ["body.providers.0.provider_type", "body.providers.1.provider_type"]
        assert refused(put(page, csrf, settings(entries, routed, **on)), contract) == both
        assert refused(put(page, csrf, settings(entries, routed)), contract) == both
        # Carried as they are and switched off, they keep their slots, and the same request turns egress off.
        off = [as_read(stand_in, enabled=False), as_read(on_host, enabled=False), entries[2]]
        kept = contract.check("setAISettings", put(page, csrf, settings(off, routed)))
        assert (kept["enabled"], kept["remote_content_policy"], kept["routing"]) == (False, "disabled", routed)
        assert [entry["enabled"] for entry in kept["providers"]] == [False, False, True]
        other, _ = signed_in(plain, account)
        assert contract.check("getAISettings", other.get(AI)) == kept
        # Any change is checked: a new name (which a remote entry may take, not a fake one), switching one on, a new
        # fake entry, an entry changed into one, and a slot that newly names one.
        renamed = [off[0] | {"name": "renamed"}, *off[1:]]
        assert refused(put(page, csrf, settings(renamed, routed)), contract) == ["body.providers.0.provider_type"]
        # ADR-030 point 2: a base_url left out compares as null, not as the stored "" (R2-01).
        no_address = [{key: value for key, value in off[0].items() if key != "base_url"}, *off[1:]]
        assert refused(put(page, csrf, settings(no_address, routed)), contract) == ["body.providers.0.provider_type"]
        switched = [off[0], off[1] | {"enabled": True}, off[2]]
        assert refused(put(page, csrf, settings(switched, routed)), contract) == ["body.providers.1.provider_type"]
        added = [*off, FAKE_REMOTE | {"name": "another", "enabled": False}]
        assert refused(put(page, csrf, settings(added, routed)), contract) == ["body.providers.3.provider_type"]
        changed = [*off[:2], off[2] | {"provider_type": "fake", "base_url": "", "enabled": False}]
        assert refused(put(page, csrf, settings(changed, routed)), contract) == ["body.providers.2.provider_type"]
        assert contract.check("getAISettings", page.get(AI)) == kept  # none of them changed anything
        assert put(page, csrf, settings(off)).status_code == 200
        newly = ["body.routing.generation_public", "body.routing.generation_private"]
        assert refused(put(page, csrf, settings(off, routed)), contract) == newly
        # With the fake registered again they may be switched back on and routed to.
        page, csrf = signed_in(registered, account)
        assert contract.check("setAISettings", put(page, csrf, settings(entries, routed, **on)))["routing"] == routed
    finally:
        registered.state.engine.dispose()
        plain.state.engine.dispose()


KEY_MATERIAL = {  # written around the API
    "ciphertext": "UPDATE provider_configs SET secret_ciphertext = '\\x00'::bytea WHERE id = %s",
    "key_mac alone": """UPDATE provider_configs SET capabilities = capabilities || '{"key_mac": "m"}' WHERE id = %s""",
    "null key_mac": """UPDATE provider_configs SET capabilities = capabilities || '{"key_mac": null}' WHERE id = %s""",
}


@pytest.mark.parametrize("material", list(KEY_MATERIAL))
def test_a_fake_entry_holding_a_key_is_saved_only_once_the_key_is_deleted(
    material: str, live_config: AppConfig, make_account: Callable[..., Account], live_db: LiveDatabase,
    contract: Contract,
) -> None:  # fmt: skip
    """4c-3b R2-03: a key goes only to an https address (ADR-036 point 1) and a remote fake entry has none, so one
    holding a key (written around the API) is refused with the key kept, switched on or off, and saved once the key
    is deleted. A key_mac left without its ciphertext, a JSON null one too, is key material as the egress counts it
    (R4-01). Without the fake registered, carried as it is and switched off, it never stops a save."""
    registered, plain = create_app(live_config, fake=Fake()), create_app(live_config)
    try:
        account = make_account()
        page, csrf = signed_in(registered, account)
        saved = put(page, csrf, settings([FAKE_REMOTE | {"enabled": False}]))
        (entry,) = contract.check("setAISettings", saved)["providers"]
        with live_db.admin() as su:
            su.execute(KEY_MATERIAL[material], (entry["id"],))
        on, off = as_read(entry, enabled=True), as_read(entry)
        for written in (on, off):
            assert refused(put(page, csrf, settings([written])), contract) == ["body.providers.0.base_url"]
        other, other_csrf = signed_in(plain, account)
        assert put(other, other_csrf, settings([off])).status_code == 200
        deleted = contract.check("setAISettings", put(page, csrf, settings([on | {"api_key": ""}])))["providers"]
        assert [(e["enabled"], e["api_key_configured"]) for e in deleted] == [(True, False)]
        with live_db.admin() as su:
            left = su.execute(
                "SELECT secret_ciphertext IS NULL, capabilities ? 'key_mac' FROM provider_configs WHERE id = %s",
                (entry["id"],),
            ).fetchone()
        assert left == (True, False)  # nothing the egress would take for key material
    finally:
        registered.state.engine.dispose()
        plain.state.engine.dispose()


def test_a_null_key_mac_goes_with_the_address_it_was_for(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """4c-3b R4-01: a key_mac left as a JSON null is key material, so it goes when the entry's address changes without
    a new key, as a key does (ADR-036 point 2)."""
    page, csrf = signed_in(ai_app, make_account())
    (entry,) = contract.check("setAISettings", put(page, csrf, settings([REMOTE])))["providers"]
    with live_db.admin() as su:
        su.execute(KEY_MATERIAL["null key_mac"], (entry["id"],))
    moved = put(page, csrf, settings([as_written(entry, base_url="https://other.example.com/v1")]))
    assert moved.status_code == 200, moved.text
    with live_db.admin() as su:
        left = su.execute("SELECT capabilities ? 'key_mac' FROM provider_configs WHERE id = %s", (entry["id"],))
        assert left.fetchone() == (False,)


def test_a_key_for_a_fake_entry_is_refused_at_its_address_before_the_missing_secret_key(
    live_config: AppConfig, make_account: Callable[..., Account], contract: Contract
) -> None:
    """4c-3b R3-02: a remote fake entry has no https address, whatever address it is sent with, so a key for it is a
    422 at base_url that comes before the 503 of an instance without a secret_key, as the key's other 422s do; a key
    for an ordinary remote entry there is the 503."""
    app = create_app(live_config, fake=Fake())  # no secret_key
    try:
        page, csrf = signed_in(app, make_account())
        for address in ("https://llm.example.com/v1", ""):
            keyed = FAKE_REMOTE | {"base_url": address, "api_key": "sk-synthetic"}
            assert refused(put(page, csrf, settings([keyed])), contract) == ["body.providers.0.base_url"]
        response = put(page, csrf, settings([REMOTE | {"api_key": "sk-synthetic"}]))
        assert response.status_code == 503, response.text
        assert contract.check("setAISettings", response)["error"]["code"] == "encryption_unavailable"
    finally:
        app.state.engine.dispose()


def test_a_remote_entry_whose_address_get_cannot_show_may_become_a_fake_with_none(
    live_config: AppConfig, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """4c-3b R1-02: getAISettings shows "" for a stored address the settings do not take. Sent back so with
    provider_type fake, that "" is the fake's own (no) address, not the stored one; a stored fake entry sent back as
    shown keeps its stored address, carried as it is (ADR-036 point 10), with the fake registered or not."""
    registered, plain = create_app(live_config, fake=Fake()), create_app(live_config)
    raw = "ftp://models.example/v1"
    try:
        account = make_account()
        with live_db.admin() as su:
            for name, adapter in (("odd", "openai_compatible"), ("odd-fake", "fake")):
                row = (account.workspace_id, name, "remote", "generation", adapter, raw, "fake-m", False)
                su.execute(ODD_ROW_SQL, row)
        page, csrf = signed_in(plain, account)
        shown = {e["name"]: e for e in contract.check("getAISettings", page.get(AI))["providers"]}
        assert [e["base_url"] for e in shown.values()] == ["", ""]
        assert put(page, csrf, settings([as_written(e) for e in shown.values()])).status_code == 200
        assert stored_rows(live_db, account) == {"odd": ("remote", raw, False), "odd-fake": ("remote", raw, False)}
        page, csrf = signed_in(registered, account)
        made = [as_written(shown["odd"], provider_type="fake"), as_written(shown["odd-fake"])]
        assert put(page, csrf, settings(made)).status_code == 200
        assert stored_rows(live_db, account) == {"odd": ("remote", "", False), "odd-fake": ("remote", raw, False)}
    finally:
        registered.state.engine.dispose()
        plain.state.engine.dispose()


def test_a_connector_entry_never_shows_or_keeps_a_model_address(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """The server neither knows nor stores a connector's model address (AIProvider.base_url). A row stored with one
    (the database allows it) reads with an empty address; sending one is refused even for a kept binding, whose only
    exemption is the connector's state; the next save clears the stored one."""
    account, address = make_account(), "http://10.0.0.9/v1"
    lan = add_connector(live_db, account)
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO provider_configs(workspace_id, name, location, role, provider_type, base_url, model_name,"
            " connector_id, enabled) VALUES (%s, 'lan', 'connector', 'generation', 'ollama', %s, 'g', %s, true)",
            (account.workspace_id, address, lan),
        )
        su.execute("UPDATE model_connectors SET state = 'revoked', revoked_at = now() WHERE id = %s", (lan,))
    page, csrf = signed_in(ai_app, account)
    read = page.get(AI)
    assert address not in read.text
    (stored,) = contract.check("getAISettings", read)["providers"]
    assert stored["base_url"] == ""
    sent = put(page, csrf, settings([as_written(stored, base_url=address)]))
    assert refused(sent, contract) == ["body.providers.0.base_url"]
    assert contract.check("setAISettings", put(page, csrf, settings([as_written(stored)])))["providers"] == [stored]
    with live_db.admin() as su:
        assert su.execute("SELECT base_url FROM provider_configs WHERE id = %s", (stored["id"],)).fetchone() == ("",)


def test_repeating_a_put_keeps_the_entries_and_their_ids(
    ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    page, csrf = signed_in(ai_app, make_account())
    body = settings([REMOTE, REMOTE, host(EMBED)])  # two equal new entries stay two entries
    first = contract.check("setAISettings", put(page, csrf, body))["providers"]
    second = contract.check("setAISettings", put(page, csrf, body))["providers"]
    assert len(first) == 3 and second == first


def test_settings_and_entries_are_read_by_one_statement(
    ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    """One statement reads one snapshot, so a concurrent setAISettings cannot pair old routing with new entries."""
    page, csrf = signed_in(ai_app, make_account())
    saved = contract.check("setAISettings", put(page, csrf, settings([host(EMBED)])))
    seen: list[str] = []

    def record(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "ai_settings" in statement or "provider_configs" in statement:
            seen.append(statement)

    event.listen(ai_app.state.engine, "before_cursor_execute", record)
    try:
        assert contract.check("getAISettings", page.get(AI)) == saved
    finally:
        event.remove(ai_app.state.engine, "before_cursor_execute", record)
    assert len(seen) == 1


@pytest.mark.parametrize(
    ("slot", "target"),
    [
        ("generation_private", "cloud-model"),  # private content never goes to a remote entry
        ("generation_public", "e-1024"),
        ("embedding", "g"),
        ("rerank", "e-1024"),
        ("embedding", "unknown"),
        ("embedding", "cloud-embed"),  # embedding and rerank stay on this host (D15)
        ("rerank", "cloud-rerank"),
    ],
)
def test_routing_slots_take_only_entries_their_role_and_location_allow(
    slot: str, target: str, ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    page, csrf = signed_in(ai_app, make_account())
    remotes = [
        REMOTE,
        REMOTE | {"role": "embedding", "model_name": "cloud-embed"},
        REMOTE | {"role": "rerank", "model_name": "cloud-rerank"},
    ]
    saved = put(page, csrf, settings([*map(host, HOST_MODELS), *remotes]))
    entries = contract.check("setAISettings", saved)["providers"]
    ids = {e["model_name"]: e["id"] for e in entries} | {"unknown": str(uuid.uuid4())}
    renamed = [as_written(e, name="renamed") for e in entries]
    response = put(page, csrf, settings(renamed, NO_ROUTING | {slot: ids[target]}, enabled=True))
    assert refused(response, contract) == [f"body.routing.{slot}"]
    after = page.get(AI).json()
    assert after["providers"] == entries and after["enabled"] is False  # rolled back as a whole


def test_entries_left_out_are_removed_unless_a_profile_or_a_slot_still_refers_to_them(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-036 point 7: an entry only a run refers to is removed, the run kept with its entry set to null; one a slot
    still names is 422, and one an embedding profile refers to 409."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    saved = contract.check("setAISettings", put(page, csrf, settings([REMOTE, host(EMBED)])))["providers"]
    (cloud,), (embed,) = ([e for e in saved if e["location"] == where] for where in ("remote", "host"))
    record_run(live_db, account, cloud["id"])
    routed = NO_ROUTING | {"embedding": embed["id"]}
    kept = put(page, csrf, settings([as_written(embed)], routed))
    assert [e["id"] for e in contract.check("setAISettings", kept)["providers"]] == [embed["id"]]
    with live_db.admin() as su:
        left = su.execute("SELECT provider_config_id FROM ai_runs WHERE workspace_id = %s", (account.workspace_id,))
        assert left.fetchall() == [(None,)]
    assert refused(put(page, csrf, settings([], routed)), contract) == ["body.routing.embedding"]
    add_profile(live_db, account, embed["id"])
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


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"daily_budget": -1}, "daily_budget"),
        ({"daily_budget": float("nan")}, "daily_budget"),
        ({"daily_budget": float("inf")}, "daily_budget"),
        ({"daily_budget": "12"}, "daily_budget"),
        ({"daily_budget": True}, "daily_budget"),
        ({"daily_budget": 0.295}, "daily_budget"),  # ADR-030: at most two decimals
        ({"daily_budget": 0.30000000000000004}, "daily_budget"),  # the double next to 0.3, not 0.3 itself
        ({"daily_budget": 1.000030517578125}, "daily_budget"),
        ({"daily_budget": 1000000.01}, "daily_budget"),  # above the maximum
        ({"daily_budget": 9007199254740993}, "daily_budget"),
        ({"enabled": "yes"}, "enabled"),
        ({"enabled": 1}, "enabled"),
        ({"providers": [REMOTE | {"enabled": "true"}]}, "providers.0.enabled"),
    ],
)
def test_switches_take_json_booleans_and_budgets_finite_non_negative_numbers(
    changes: dict[str, Any], field: str, ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    page, csrf = signed_in(ai_app, make_account())
    assert refused(put(page, csrf, settings(**changes)), contract) == [f"body.{field}"]
    assert page.get(AI).json() == read_back(settings())


@pytest.mark.parametrize(
    ("budget", "stored"),
    [
        (0, "0.0"),
        (0.01, "0.01"),
        (0.29, "0.29"),
        (12.5, "12.5"),
        (123456.78, "123456.78"),
        (1000000, "1000000.0"),
        (-0.0, "0.0"),
    ],
)
def test_an_accepted_budget_is_stored_as_that_amount_and_reads_back_exactly(
    budget: float,
    stored: str,
    ai_app: FastAPI,
    make_account: Callable[..., Account],
    live_db: LiveDatabase,
    contract: Contract,
) -> None:
    """ADR-030: the amount itself is stored, not a float8 conversion of it, and reads back as the same JSON number."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    assert put(page, csrf, settings(daily_budget=budget)).status_code == 200
    read = contract.check("getAISettings", page.get(AI))["daily_budget"]
    assert read == budget and math.copysign(1.0, read) == 1.0  # negative zero reads back as 0
    with live_db.admin() as su:
        row = su.execute("SELECT daily_budget::text FROM ai_settings WHERE workspace_id = %s", (account.workspace_id,))
        assert row.fetchone() == (stored,)


@pytest.mark.parametrize(("literal", "amount"), [("9.9999999999999999", 10), ("1000000.00000000001", 1000000)])
def test_a_budget_literal_finer_than_a_double_is_judged_by_the_double_it_reads_as(
    literal: str, amount: float, ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    """ADR-030: JSON numbers are read as doubles first, range included; 9.9999999999999999 reads as 10 and
    1000000.00000000001 as 1000000, both valid amounts (R1-05)."""
    page, csrf = signed_in(ai_app, make_account())
    body = json.dumps(settings(daily_budget=0)).replace('"daily_budget": 0', f'"daily_budget": {literal}')
    assert literal in body
    response = page.put(AI, content=body, headers=writes(csrf) | {"Content-Type": "application/json"})
    assert response.status_code == 200, response.text
    assert contract.check("getAISettings", page.get(AI))["daily_budget"] == amount


def test_a_budget_the_database_would_round_is_refused_before_it_is_bound(
    ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    """ADR-030: float8 0.30000000000000004 would become numeric 0.3 and pass the CHECK; the server refuses it first."""
    page, csrf = signed_in(ai_app, make_account())
    assert put(page, csrf, settings(daily_budget=0.3)).status_code == 200
    assert refused(put(page, csrf, settings(daily_budget=0.30000000000000004)), contract) == ["body.daily_budget"]
    assert contract.check("getAISettings", page.get(AI))["daily_budget"] == 0.3


def test_concurrent_writes_of_a_workspace_queue_instead_of_merging_their_lists(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    sessions = [signed_in(ai_app, account) for _ in range(2)]
    assert put(*sessions[0], settings()).status_code == 200  # the settings row exists from here on
    # The holder is the inner context: on a failed assertion it rolls back before the pool waits for its workers.
    with ThreadPoolExecutor(2) as pool, psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR UPDATE", (account.workspace_id,))
        futures = [
            pool.submit(put, page, csrf, settings([REMOTE | {"name": f"writer-{i}"}]))
            for i, (page, csrf) in enumerate(sessions)
        ]
        assert wait_for_lock_waiters(live_db, 2) and not any(f.done() for f in futures)
        holder.rollback()
        assert [f.result(timeout=30).status_code for f in futures] == [200, 200]
    names = [e["name"] for e in contract.check("getAISettings", sessions[0][0].get(AI))["providers"]]
    assert len(names) == 1  # the later write replaced the earlier list rather than adding to it


@pytest.mark.parametrize("referenced", [True, False])
def test_a_retired_host_entry_may_become_a_remote_entry_unless_a_profile_refers_to_it(
    referenced: bool,
    live_config: AppConfig,
    ai_app: FastAPI,
    make_account: Callable[..., Account],
    live_db: LiveDatabase,
    contract: Contract,
) -> None:
    """ADR-030 (R1-03): the location in the request picks the rules, so an enabled retired host entry, routing empty,
    turned into a valid enabled remote entry under the same id is judged as remote: 409 when an embedding profile
    refers to it (model identity, ADR-036 point 7), saved otherwise."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = contract.check("setAISettings", put(page, csrf, settings([host(LOCAL_GEN)])))["providers"]
    if referenced:
        add_profile(live_db, account, entry["id"])
    retired = create_app(live_config.model_copy(update={"host_models": (EMBED,)}))
    try:
        page, csrf = signed_in(retired, account)
        moved = as_written(entry) | {
            key: REMOTE[key] for key in ("location", "provider_type", "base_url", "model_name")
        }
        response = put(page, csrf, settings([moved | {"enabled": True}]))
        if referenced:
            assert refused(response, contract, status=409) == []
            assert page.get(AI).json()["providers"] == [entry | {"retired": True}]
        else:
            got = contract.check("setAISettings", response)["providers"]
            assert [(e["id"], e["location"], e["enabled"]) for e in got] == [(entry["id"], "remote", True)]
    finally:
        retired.state.engine.dispose()


def test_a_retried_entry_without_an_id_maps_to_the_earliest_identical_stored_entry(
    live_config: AppConfig,
    ai_app: FastAPI,
    make_account: Callable[..., Account],
    live_db: LiveDatabase,
    contract: Contract,
) -> None:
    """ADR-030 (R1-04): two identical switched-off retired entries, the earlier one (by created_at, id) referred to by
    an embedding profile; one identical entry without an id maps to the earlier one, which stays, and the other is
    removed."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    off = host(LOCAL_GEN, enabled=False)
    assert put(page, csrf, settings([off, off])).status_code == 200
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT id FROM provider_configs WHERE workspace_id = %s ORDER BY created_at, id", (account.workspace_id,)
        ).fetchall()
    earliest, _later = (str(row[0]) for row in rows)
    add_profile(live_db, account, earliest)
    retired = create_app(live_config.model_copy(update={"host_models": (EMBED,)}))
    try:
        page, csrf = signed_in(retired, account)
        response = put(page, csrf, settings([off]))
        assert response.status_code == 200, response.text
        assert [e["id"] for e in contract.check("getAISettings", page.get(AI))["providers"]] == [earliest]
    finally:
        retired.state.engine.dispose()


def test_a_revocation_in_flight_is_seen_before_an_entry_is_bound(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """R1-01: a revocation that holds the connector row when the PUT reads it is waited for, and its outcome counts."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    lan = add_connector(live_db, account)
    entry = REMOTE | {"location": "connector", "base_url": "", "connector_id": lan}
    with ThreadPoolExecutor(1) as pool, psycopg.connect(live_db.admin_url) as holder:
        holder.execute("UPDATE model_connectors SET state = 'revoked', revoked_at = now() WHERE id = %s", (lan,))
        future = pool.submit(put, page, csrf, settings([entry]))
        assert wait_for_lock_waiters(live_db, 1) and not future.done()
        holder.commit()
        response = future.result(timeout=30)
    assert refused(response, contract) == ["body.providers.0.connector_id"]
    assert page.get(AI).json()["providers"] == []


@pytest.mark.parametrize(
    "url",
    [
        "https://model server.example/v1",
        "https://models.example/v1\n",
        "https://models.example/v\t1",
        "https://mod\u0080el.example/v1",  # C1 controls that are not whitespace (R2-02)
        "https://models.example\u009f/v1",
        "https://{model-host}/v1",  # host names that are not names (R5-01)
        "https://models|backup.example/v1",
        "https://-bad.example/v1",
        "http://192.168.1.256/v1",  # ends in a number, so an IPv4 address to browsers, and not a valid one (R6-01)
        "http://1.2.3/v1",
        "http://example.0x1f/v1",
    ],
)
def test_an_address_with_whitespace_or_control_characters_is_refused(
    url: str, ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    """R1-02: urlsplit would drop or keep such characters while the stored text keeps them all; refused for a remote
    entry (422) and for a host model in the instance configuration."""
    page, csrf = signed_in(ai_app, make_account())
    assert refused(put(page, csrf, settings([REMOTE | {"base_url": url}])), contract) == ["body.providers.0.base_url"]
    with pytest.raises(ValidationError):
        HostModel(base_url=url, provider_type="local_tei", role="embedding", model_name="e")


def test_a_retried_entry_maps_by_creation_time_before_id(
    live_config: AppConfig, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-030 (R2-03): two identical switched-off retired entries made at different times, the earlier one with the
    larger id and an embedding profile referring to it; a retry without an id keeps the earlier one, so ordering by id
    alone fails."""
    account = make_account()
    earlier = uuid.UUID("ffffffff-ffff-4fff-8fff-" + secrets.token_hex(6))
    later = uuid.UUID("00000000-0000-4000-8000-" + secrets.token_hex(6))
    with live_db.admin() as su:
        for entry_id, age in ((earlier, "1 hour"), (later, "0 hours")):
            su.execute(
                "INSERT INTO provider_configs(id, workspace_id, name, location, role, provider_type, base_url,"
                " model_name, enabled, created_at) VALUES (%s, %s, %s, 'host', %s, %s, %s, %s, false,"
                " now() - %s::interval)",
                (entry_id, account.workspace_id, LOCAL_GEN.model_name, LOCAL_GEN.role, LOCAL_GEN.provider_type,
                 LOCAL_GEN.base_url, LOCAL_GEN.model_name, age),
            )  # fmt: skip
    add_profile(live_db, account, str(earlier))
    retired = create_app(live_config.model_copy(update={"host_models": (EMBED,)}))
    try:
        page, csrf = signed_in(retired, account)
        response = put(page, csrf, settings([host(LOCAL_GEN, enabled=False)]))
        assert response.status_code == 200, response.text
        assert [e["id"] for e in contract.check("getAISettings", page.get(AI))["providers"]] == [str(earlier)]
    finally:
        retired.state.engine.dispose()


def test_a_request_that_binds_no_connector_waits_for_no_connector(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """R2-01: turning egress off with only remote entries goes through while another transaction holds an unrelated
    connector of the workspace."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    saved = put(page, csrf, settings([REMOTE], remote_content_policy="public_only"))
    (cloud,) = contract.check("setAISettings", saved)["providers"]
    lan = add_connector(live_db, account)
    with ThreadPoolExecutor(1) as pool, psycopg.connect(live_db.admin_url) as holder:
        holder.execute("UPDATE model_connectors SET name = 'busy' WHERE id = %s", (lan,))  # holds the row
        future = pool.submit(put, page, csrf, settings([as_written(cloud)]))
        response = future.result(timeout=5)
        holder.rollback()
    assert response.status_code == 200, response.text
    assert contract.check("getAISettings", page.get(AI))["remote_content_policy"] == "disabled"


def test_a_retired_host_entry_with_an_api_key_is_not_kept_as_stored(
    live_config: AppConfig, ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    """ADR-030 (R3-01): "unchanged" includes api_key null or absent; with a key it is a write of a host entry, refused
    with the entry's own path. Controls: null and absent keep it. The instance has a secret_key, so every rule is
    judged: without one only the key's own 422s come before the 503 (test_ai_settings_keys)."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = contract.check("setAISettings", put(page, csrf, settings([host(LOCAL_GEN, enabled=False)])))["providers"]
    secret_key = SecretStr(base64.b64encode(bytes(32)).decode())
    retired = create_app(live_config.model_copy(update={"host_models": (EMBED,), "secret_key": secret_key}))
    try:
        page, csrf = signed_in(retired, account)
        kept = as_written(entry)
        fields = refused(put(page, csrf, settings([kept | {"api_key": "sk-synthetic"}])), contract)
        assert "body.providers.0" in fields and "body.providers.0.api_key" in fields
        assert page.get(AI).json()["providers"] == [entry | {"retired": True}]
        for control in (kept | {"api_key": None}, kept):
            assert put(page, csrf, settings([control])).status_code == 200
    finally:
        retired.state.engine.dispose()


def test_turning_egress_off_does_not_wait_for_a_reference_being_added(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """R3-02: a run being recorded against an entry (its foreign key check holds the entry) does not hold up a request
    that keeps every entry's model and only turns egress off. Changing an entry's model waits for a profile being added
    (see the concurrency test above)."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    saved = put(page, csrf, settings([host(EMBED)], remote_content_policy="public_only"))
    (entry,) = contract.check("setAISettings", saved)["providers"]
    with ThreadPoolExecutor(1) as pool, psycopg.connect(live_db.admin_url) as holder:
        holder.execute(RUN_SQL, (account.workspace_id, entry["id"], "0" * 64))  # not committed
        future = pool.submit(put, page, csrf, settings([as_written(entry)]))
        response = future.result(timeout=5)
        holder.rollback()
    assert response.status_code == 200, response.text
    assert contract.check("getAISettings", page.get(AI))["remote_content_policy"] == "disabled"


def test_an_entry_with_an_explicit_id_is_reserved_before_retries_are_mapped(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-030 (R3-03): entries with an id take their stored entries first; an identical entry without an id, listed
    before them, maps to the other identical entry instead of taking the reserved one."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    off = host(LOCAL_GEN, enabled=False)
    assert put(page, csrf, settings([off, off])).status_code == 200
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT id FROM provider_configs WHERE workspace_id = %s ORDER BY created_at, id", (account.workspace_id,)
        ).fetchall()
    earliest, later = (str(row[0]) for row in rows)
    response = put(page, csrf, settings([off, off | {"id": earliest}]))
    assert response.status_code == 200, response.text
    ids = {e["id"] for e in contract.check("getAISettings", page.get(AI))["providers"]}
    assert ids == {earliest, later}


def test_an_old_connector_row_with_an_address_and_a_profile_is_kept_as_get_shows_it(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """R4-01: a connector entry is compared with the empty address GET shows, so an old row that still holds one and
    that an embedding profile refers to keeps saving as shown, egress turned on and off again; rebinding it is still
    another model (409)."""
    account, address = make_account(), "http://10.0.0.9/v1"
    lan, spare = add_connector(live_db, account), add_connector(live_db, account, "spare")
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO provider_configs(workspace_id, name, location, role, provider_type, base_url, model_name,"
            " connector_id, enabled) VALUES (%s, 'lan', 'connector', 'generation', 'ollama', %s, 'g', %s, true)",
            (account.workspace_id, address, lan),
        )
    page, csrf = signed_in(ai_app, account)
    (stored,) = contract.check("getAISettings", page.get(AI))["providers"]
    add_profile(live_db, account, stored["id"])
    assert put(page, csrf, settings([as_written(stored)], remote_content_policy="public_only")).status_code == 200
    assert put(page, csrf, settings([as_written(stored)])).status_code == 200
    other, _ = signed_in(ai_app, account)
    assert contract.check("getAISettings", other.get(AI))["remote_content_policy"] == "disabled"
    rebound = put(page, csrf, settings([as_written(stored, connector_id=spare)]))
    assert refused(rebound, contract, status=409) == []


def connector_entry(connector: str) -> dict[str, Any]:
    return REMOTE | {"location": "connector", "base_url": "", "connector_id": connector}


def test_a_kept_connector_binding_does_not_wait_for_its_connector(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """R4-02: a request that keeps a connector entry as stored and only turns egress off does not wait while another
    transaction updates that connector."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    lan = add_connector(live_db, account)
    saved = put(page, csrf, settings([connector_entry(lan)], remote_content_policy="public_only"))
    (entry,) = contract.check("setAISettings", saved)["providers"]
    with ThreadPoolExecutor(1) as pool, psycopg.connect(live_db.admin_url) as holder:
        holder.execute("UPDATE model_connectors SET name = 'busy' WHERE id = %s", (lan,))  # holds the row
        future = pool.submit(put, page, csrf, settings([as_written(entry)]))
        response = future.result(timeout=5)
        holder.rollback()
    assert response.status_code == 200, response.text
    assert contract.check("getAISettings", page.get(AI))["remote_content_policy"] == "disabled"


def test_a_slot_newly_naming_a_connector_entry_waits_for_a_revocation_in_flight(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """R4-02: when a routing slot newly names a kept connector entry, its connector's state decides, so a revocation in
    flight is waited for and then refuses the slot."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    lan = add_connector(live_db, account)
    (entry,) = contract.check("setAISettings", put(page, csrf, settings([connector_entry(lan)])))["providers"]
    routed = NO_ROUTING | {"generation_private": entry["id"]}
    with ThreadPoolExecutor(1) as pool, psycopg.connect(live_db.admin_url) as holder:
        holder.execute("UPDATE model_connectors SET state = 'revoked', revoked_at = now() WHERE id = %s", (lan,))
        future = pool.submit(put, page, csrf, settings([as_written(entry)], routed))
        assert wait_for_lock_waiters(live_db, 1) and not future.done()
        holder.commit()
        response = future.result(timeout=30)
    assert refused(response, contract) == ["body.routing.generation_private"]
    assert contract.check("getAISettings", page.get(AI))["routing"] == NO_ROUTING


@pytest.mark.parametrize(
    "url",
    [
        "http://ollama_gpu:11434/v1",
        "http://[::1]:8080/v1",
        "http://10.89.0.5:8000/v1",
        "http://192.168.1.255/v1",
        "http://0x-llm:11434/v1",  # does not end in a number (R7-02)
        "https://模型.example/v1",
    ],
)
def test_container_names_ip_literals_and_international_names_are_accepted(url: str) -> None:
    """R5-01, control: the host syntax check keeps container and service names (underscores), IP literals in either
    family and internationalized names."""
    HostModel(base_url=url, provider_type="local_tei", role="embedding", model_name="e")


def test_both_operations_need_the_settings_admin_scope(
    ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    """R5-02: with an access token and no cookie, getAISettings and setAISettings refuse a token without
    settings:admin (403, the settings unchanged) and serve one with it."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    tokens = {}
    for scope in ("resource:read", "settings:admin"):
        made = page.post(
            "/api/v1/tokens", json={"name": scope, "scopes": [scope], "expires_at": "2099-01-01T00:00:00Z"},
            headers=writes(csrf),
        )  # fmt: skip
        assert made.status_code == 201, made.text
        tokens[scope] = made.json()["token"]
    cli = browser(ai_app)  # no cookies
    body = json.dumps(settings(remote_content_policy="public_only"))
    json_type = {"Content-Type": "application/json"}
    reader = bearer(tokens["resource:read"])
    assert cli.get(AI, headers=reader).status_code == 403
    assert cli.put(AI, content=body, headers=reader | json_type).status_code == 403
    assert page.get(AI).json()["remote_content_policy"] == "disabled"
    admin = bearer(tokens["settings:admin"])
    assert contract.check("getAISettings", cli.get(AI, headers=admin))["remote_content_policy"] == "disabled"
    assert contract.check("setAISettings", cli.put(AI, content=body, headers=admin | json_type))["enabled"] is False
    assert page.get(AI).json()["remote_content_policy"] == "public_only"


def test_a_stored_address_that_holds_a_key_is_never_read_back(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """R7-01, closing check C-01 and C-02: rows the database holds (written around the API) with a key in the user
    info, the query or the fragment read without it, before and after the workspace has a settings row. Sent back as
    shown they are unchanged and keep the stored address, so a profile still points at the address it used; another
    address for the entry a profile refers to is another model (409)."""
    account = make_account()
    rows = {
        "user": ("remote", "generation", "https://u:k3y-user@llm.example.com/v1", "https://llm.example.com/v1"),
        "query": ("remote", "generation", "https://q.example.com/v1?key=k3y-query", "https://q.example.com/v1"),
        "fragment": ("remote", "generation", "https://f.example.com/v1#k3y-fragment", "https://f.example.com/v1"),
        "local": ("host", "embedding", "http://u:k3y-host@127.0.0.1:8081/v1", "http://127.0.0.1:8081/v1"),
    }
    with live_db.admin() as su:
        for name, (location, role, raw, _) in rows.items():
            su.execute(
                "INSERT INTO provider_configs(workspace_id, name, location, role, provider_type, base_url, model_name,"
                " enabled) VALUES (%s, %s, %s, %s, 'openai_compatible', %s, 'm', false)",
                (account.workspace_id, name, location, role, raw),
            )
    page, csrf = signed_in(ai_app, account)

    def read_without_keys() -> dict[str, Any]:
        response = page.get(AI)
        assert "k3y-" not in response.text
        shown = {e["name"]: e for e in contract.check("getAISettings", response)["providers"]}
        assert {name: e["base_url"] for name, e in shown.items()} == {name: row[3] for name, row in rows.items()}
        return shown

    shown = read_without_keys()  # no settings row yet
    add_profile(live_db, account, shown["query"]["id"])
    for policy in ("public_only", "disabled"):
        kept = put(page, csrf, settings([as_written(e) for e in shown.values()], remote_content_policy=policy))
        assert kept.status_code == 200, kept.text
        assert "k3y-" not in kept.text
        shown = read_without_keys()  # with a settings row now
    with live_db.admin() as su:
        stored = dict(
            su.execute("SELECT name, base_url FROM provider_configs WHERE workspace_id = %s", (account.workspace_id,))
        )
    assert stored == {name: row[2] for name, row in rows.items()}  # nothing was rewritten
    moved = [as_written(e, base_url="https://other.example.com/v1") if e["name"] == "query" else as_written(e)
             for e in shown.values()]  # fmt: skip
    assert refused(put(page, csrf, settings(moved)), contract, status=409) == []


ODD_ROW_SQL = (
    "INSERT INTO provider_configs(workspace_id, name, location, role, provider_type, base_url, model_name, enabled)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id"
)


def stored_rows(live_db: LiveDatabase, account: Account) -> dict[str, tuple[str, str, bool]]:
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT name, location, base_url, enabled FROM provider_configs WHERE workspace_id = %s",
            (account.workspace_id,),
        )
        return {name: (location, address, enabled) for name, location, address, enabled in rows}


def test_a_host_row_that_reads_as_a_configured_model_is_checked_as_stored(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """Re-check C2-01: a host row (written around the API) at a configured model's address plus a query reads as that
    model, but is not it: like a model the instance dropped, it is kept only as stored and switched off, so switching
    it on or newly routing to it is refused and the row stays as it was."""
    account, raw = make_account(), EMBED.base_url + "?key=k3y"
    with live_db.admin() as su:
        su.execute(
            ODD_ROW_SQL,
            (account.workspace_id, "odd", "host", EMBED.role, EMBED.provider_type, raw, EMBED.model_name, False),
        )
    page, csrf = signed_in(ai_app, account)
    (entry,) = contract.check("getAISettings", page.get(AI))["providers"]
    assert entry["base_url"] == EMBED.base_url
    assert put(page, csrf, settings([as_written(entry)])).status_code == 200
    assert refused(put(page, csrf, settings([as_written(entry, enabled=True)])), contract) == ["body.providers.0"]
    routed = settings([as_written(entry)], routing=NO_ROUTING | {"embedding": entry["id"]})
    assert refused(put(page, csrf, routed), contract) == ["body.routing.embedding"]
    assert stored_rows(live_db, account) == {"odd": ("host", raw, False)}
    assert page.get(AI).json()["routing"] == NO_ROUTING


def test_an_address_the_api_cannot_show_is_kept_only_switched_off_and_never_carried_over(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """Re-check C2-02: remote rows (written around the API) whose address reads as empty. One an embedding profile
    refers to is kept switched off as stored, so the rest of the settings can still be saved, and may be renamed, as a
    name is not part of the model (re-check C3-01); switched on it is refused. One turned into a connector entry holds
    the empty address a connector entry has, not the old one."""
    account, raw = make_account(), "ftp://models.example/v1"
    lan = add_connector(live_db, account)
    with live_db.admin() as su:
        for name, enabled in (("used", True), ("spare", False)):
            su.execute(
                ODD_ROW_SQL,
                (account.workspace_id, name, "remote", "generation", "openai_compatible", raw, "m", enabled),
            )
    page, csrf = signed_in(ai_app, account)
    shown = {e["name"]: e for e in contract.check("getAISettings", page.get(AI))["providers"]}
    assert [e["base_url"] for e in shown.values()] == ["", ""]
    add_profile(live_db, account, shown["used"]["id"])
    used, spare = as_written(shown["used"]), as_written(shown["spare"])
    assert refused(put(page, csrf, settings([used, spare])), contract) == ["body.providers.0.base_url"]
    off = used | {"enabled": False}
    kept = put(page, csrf, settings([off, spare], remote_content_policy="public_only"))
    assert kept.status_code == 200, kept.text
    assert stored_rows(live_db, account) == {"used": ("remote", raw, False), "spare": ("remote", raw, False)}
    renamed = off | {"name": "renamed"}
    assert put(page, csrf, settings([renamed, spare])).status_code == 200
    on = settings([renamed | {"enabled": True}, spare])
    assert refused(put(page, csrf, on), contract) == ["body.providers.0.base_url"]
    moved = put(page, csrf, settings([renamed, spare | {"location": "connector", "connector_id": lan}]))
    assert moved.status_code == 200, moved.text
    assert stored_rows(live_db, account) == {"renamed": ("remote", raw, False), "spare": ("connector", "", False)}


def test_prices_are_saved_and_read_back_and_only_a_remote_entry_has_them(
    ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    """ADR-036 point 3: US dollars per million tokens, at most four decimals, 0 to 10,000; null is not known."""
    page, csrf = signed_in(ai_app, make_account())
    priced = REMOTE | {"input_price": 0.15, "output_price": 0.6}
    (entry,) = contract.check("setAISettings", put(page, csrf, settings([priced])))["providers"]
    assert (entry["input_price"], entry["output_price"]) == (0.15, 0.6)
    assert contract.check("getAISettings", page.get(AI))["providers"][0] == entry
    again = put(page, csrf, settings([as_written(entry) | {"input_price": 10000, "output_price": 0.0001}]))
    assert [(e["input_price"], e["output_price"]) for e in contract.check("setAISettings", again)["providers"]] == [
        (10000, 0.0001)
    ]
    cleared = put(page, csrf, settings([as_written(entry)]))  # not written: not known
    assert [(e["input_price"], e["output_price"]) for e in contract.check("setAISettings", cleared)["providers"]] == [
        (None, None)
    ]
    for bad in ({"input_price": 0.00001}, {"output_price": 10000.01}, {"input_price": -1}, {"output_price": "0.1"}):
        assert refused(put(page, csrf, settings([REMOTE | bad])), contract) == [f"body.providers.0.{next(iter(bad))}"]
    assert refused(put(page, csrf, settings([host(EMBED) | {"input_price": 0}])), contract) == [
        "body.providers.0.input_price"
    ]


def test_today_s_spend_sums_the_day_s_runs_at_their_cost_or_their_reservation(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-036 point 5: a UTC day; settled runs at their actual cost, in flight or unknown at their reservation."""
    account, other = make_account(), make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = contract.check("setAISettings", put(page, csrf, settings([REMOTE])))["providers"]
    assert (page.get(AI).json()["daily_spent"], page.get(AI).json()["daily_spent_unknown"]) == (0, False)
    runs = [  # (yesterday, state, reserved, actual)
        (False, "succeeded", "0.05", "0.0125"),
        (False, "unknown", "0.02", None),  # unknown: counted at its reservation
        (False, "failed", "0.30", "0"),  # nothing was written: settled at 0
        (True, "succeeded", "5", "5"),  # the last microsecond of yesterday, UTC
    ]
    with live_db.admin() as su:
        for yesterday, state, reserved, actual in runs:
            su.execute(
                "INSERT INTO ai_runs(workspace_id, provider_config_id, purpose, input_hash, prompt_version,"
                " model_version, state, reserved_cost, actual_cost, created_at) VALUES (%s, %s, 'probe', %s, 'v1',"
                " 'v1', %s, %s, %s,"
                " CASE WHEN %s THEN date_trunc('day', now(), 'UTC') - interval '1 microsecond' ELSE now() END)",
                (account.workspace_id, entry["id"], "0" * 64, state, reserved, actual, yesterday),
            )
    body = contract.check("getAISettings", page.get(AI))
    assert (body["daily_spent"], body["daily_spent_unknown"]) == (0.0325, True)
    stranger, _ = signed_in(ai_app, other)
    assert (stranger.get(AI).json()["daily_spent"], stranger.get(AI).json()["daily_spent_unknown"]) == (0, False)


def test_today_s_spend_is_unbounded_while_a_run_sent_with_no_ceiling_costs_an_unknown_amount(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-042: daily_spent_unbounded is the egress's spend_unknown (ADR-036 point 5): a run of the day (UTC) marked
    ceiling_unknown whose actual cost is not known. A run in flight at its reservation is of unknown cost, not
    unbounded; a ceiling_unknown run that settled, or one of yesterday, bounds nothing any more."""
    account, other = make_account(), make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = contract.check("setAISettings", put(page, csrf, settings([REMOTE])))["providers"]

    def run(result: str | None, actual: str | None, yesterday: bool = False, workspace: Account = account) -> None:
        with live_db.admin() as su:
            su.execute(
                "INSERT INTO ai_runs(workspace_id, provider_config_id, purpose, input_hash, prompt_version,"
                " model_version, state, reserved_cost, actual_cost, result, created_at) VALUES (%s, %s, 'probe', %s,"
                " 'v1', 'v1', 'running', 0.05, %s, %s,"
                " CASE WHEN %s THEN date_trunc('day', now(), 'UTC') - interval '1 microsecond' ELSE now() END)",
                (workspace.workspace_id, entry["id"] if workspace is account else None, "0" * 64, actual, result,
                 yesterday),
            )  # fmt: skip

    def today(reader: TestClient = page) -> tuple[bool, bool]:
        body = contract.check("getAISettings", reader.get(AI))
        return body["daily_spent_unknown"], body["daily_spent_unbounded"]

    assert today() == (False, False)
    run(None, None)  # in flight, at its reservation
    assert today() == (True, False)
    run('{"ceiling_unknown": true}', "0.01")  # went with no ceiling, but its cost is known now
    run('{"ceiling_unknown": true}', None, yesterday=True)
    run('{"ceiling_unknown": "true"}', None)  # not the egress's mark
    run('{"ceiling_unknown": true}', None, workspace=other)
    assert today() == (True, False)
    run('{"ceiling_unknown": true}', None)
    assert today() == (True, True)
    assert contract.check("setAISettings", put(page, csrf, settings([as_written(entry)])))["daily_spent_unbounded"]
    stranger, _ = signed_in(ai_app, other)
    assert today(stranger) == (True, True)


def test_a_save_naming_a_revision_no_longer_stored_is_412_and_changes_nothing(
    ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    """ADR-042: getAISettings shows the settings' revision, 1 before the first save; If-Match names it (docs/07). A
    request naming another one is 412 before any rule judged on what is stored, and changes nothing; a request
    without If-Match is checked against nothing."""
    page, csrf = signed_in(ai_app, make_account())
    assert contract.check("getAISettings", page.get(AI))["revision"] == "1"
    first = contract.check("setAISettings", put(page, csrf, settings(enabled=True), '"1"'))
    assert first["enabled"] is True and int(first["revision"]) > 1
    assert contract.check("getAISettings", page.get(AI)) == first
    # Another page that read the defaults; routing to an entry that does not exist would be 422, but 412 comes first.
    for stale in (settings(daily_budget=5), settings(routing=NO_ROUTING | {"embedding": str(uuid.uuid4())})):
        response = put(page, csrf, stale, '"1"')
        assert response.status_code == 412, response.text
        assert contract.check("setAISettings", response)["error"]["code"] == "precondition_failed"
        assert page.get(AI).json() == first
    second = contract.check("setAISettings", put(page, csrf, settings(daily_budget=5), first["revision"]))
    assert (second["daily_budget"], second["enabled"]) == (5, False) and int(second["revision"]) > int(
        first["revision"]
    )
    for other in ('"1"', f'"{first["revision"]}"', f'W/"{second["revision"]}"', "*", f'"{second["revision"]}", "1"'):
        assert put(page, csrf, settings(), other).status_code == 412
    assert refused(put(page, csrf, settings(), ""), contract) == ["header.if-match"]
    assert page.get(AI).json() == second
    unchecked = contract.check("setAISettings", put(page, csrf, settings(daily_budget=6)))
    assert unchecked["daily_budget"] == 6 and int(unchecked["revision"]) > int(second["revision"])


def test_the_first_save_of_a_workspace_names_revision_1_once(
    ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    """Two pages read the defaults (revision 1); the first save creates the settings row, the second meets 412."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    other, other_csrf = signed_in(ai_app, account)
    assert page.get(AI).json()["revision"] == other.get(AI).json()["revision"] == "1"
    saved = contract.check("setAISettings", put(page, csrf, settings(daily_budget=3), '"1"'))
    assert put(other, other_csrf, settings(enabled=True), '"1"').status_code == 412
    assert other.get(AI).json() == saved


def test_a_save_that_waited_for_another_meets_the_revision_that_one_stored(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """The revision is checked under the settings row's lock: a request that read revision R while another save held
    the row meets the revision that save stored, not R."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    saved = contract.check("setAISettings", put(page, csrf, settings()))
    with ThreadPoolExecutor(1) as pool, psycopg.connect(live_db.admin_url) as holder:
        holder.execute(
            "UPDATE ai_settings SET daily_budget = 7, updated_at = updated_at + interval '1 second'"
            " WHERE workspace_id = %s",
            (account.workspace_id,),
        )  # another save, not committed yet
        future = pool.submit(put, page, csrf, settings(), f'"{saved["revision"]}"')
        assert wait_for_lock_waiters(live_db, 1) and not future.done()
        holder.commit()
        response = future.result(timeout=30)
    assert response.status_code == 412, response.text
    assert page.get(AI).json()["daily_budget"] == 7


def test_every_save_moves_the_revision_on_even_when_the_clock_is_behind_it(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """A revision never comes back: a save stores a revision past the one it replaced, whatever the clock says. Past
    2**53 too, where a JSON number would not survive a browser's parsing: the revision is a string, sent back as
    read."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    contract.check("setAISettings", put(page, csrf, settings()))
    with live_db.admin() as su:
        su.execute("UPDATE ai_settings SET updated_at = '2999-01-01Z' WHERE workspace_id = %s", (account.workspace_id,))
    ahead = contract.check("getAISettings", page.get(AI))["revision"]
    assert ahead == "32472144000000000" and int(ahead) > 2**53
    after = contract.check("setAISettings", put(page, csrf, settings(), f'"{ahead}"'))["revision"]
    assert after == "32472144000000001"
    assert contract.check("setAISettings", put(page, csrf, settings(), after))["revision"] == "32472144000000002"


def test_a_stale_save_meets_412_before_the_key_s_own_422_when_the_instance_has_a_secret_key(
    live_config: AppConfig, make_account: Callable[..., Account], contract: Contract
) -> None:
    """ADR-042, the order: a body the OpenAPI schema refuses is 422 before anything else; after that, only a keyed
    request on an instance without a secret_key meets the key's own 422s (and the 503) before If-Match. With a
    secret_key they are judged with the other rules, after it: a stale request is 412, a current one 422 at the key."""
    secret_key = SecretStr(base64.b64encode(bytes(32)).decode())
    app = create_app(live_config.model_copy(update={"host_models": AI_APP_MODELS, "secret_key": secret_key}))
    try:
        page, csrf = signed_in(app, make_account())
        current = contract.check("setAISettings", put(page, csrf, settings()))["revision"]
        keyed = settings([host(EMBED) | {"api_key": "sk-synthetic"}])
        assert put(page, csrf, keyed, '"1"').status_code == 412
        assert "body.providers.0.api_key" in refused(put(page, csrf, keyed, current), contract)
        # The body's own shape (the OpenAPI schema: a key is visible ASCII only, text holds no U+0000) is refused
        # before the handler runs, so before If-Match, whichever revision the request names.
        spaced = settings([REMOTE | {"api_key": "sk synthetic"}])
        nul = settings([REMOTE | {"name": "cloud\x00"}])  # the schema's pattern on text: no U+0000
        for revision in ('"1"', current):
            assert refused(put(page, csrf, spaced, revision), contract) == ["body.providers.0.api_key"], revision
            assert refused(put(page, csrf, nul, revision), contract) == ["body.providers.0.name"], revision
        # OpenAPI's uuid is the hyphenated form: an entry's id or a slot without hyphens is the body's own 422 too.
        (stored,) = contract.check("setAISettings", put(page, csrf, settings([REMOTE])))["providers"]
        current = contract.check("getAISettings", page.get(AI))["revision"]
        bare = stored["id"].replace("-", "")
        by_id = settings([REMOTE | {"id": bare}])
        by_slot = settings([REMOTE | {"id": stored["id"]}], routing=NO_ROUTING | {"generation_public": bare})
        for revision in ('"1"', current):
            assert refused(put(page, csrf, by_id, revision), contract) == ["body.providers.0.id"], revision
            assert refused(put(page, csrf, by_slot, revision), contract) == ["body.routing.generation_public"], revision
    finally:
        app.state.engine.dispose()


@pytest.mark.parametrize(
    ("costs", "shown"),
    [
        (["0.0125", "0.02"], 0.0325),  # the nearest double
        (["2e-324"], 5e-324),  # nearest to 0, but more than nothing was spent: the least double above 0
        (["2e-324", "2e-324"], 5e-324),
        (["1.7976931348623157e308"], sys.float_info.max),
        (["1.7976931348623157e308", "1.7976931348623157e308"], sys.float_info.max),  # past the largest double
        (["1e131071"], sys.float_info.max),
        (["9e131071", "9e131071"], sys.float_info.max),  # each held by numeric, their sum not: each counts at most that
    ],
)
def test_today_s_spend_is_always_a_finite_amount(
    ai_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract,
    costs: list[str], shown: float,
) -> None:  # fmt: skip
    """ADR-030 point 1: the API's amounts are JSON numbers read as doubles. The runs keep their exact costs; the day's
    sum is shown as its nearest double, except that an amount spent is never shown as nothing and one past the
    largest double is shown as that, so the response is always a finite, non-negative number."""
    account = make_account()
    page, csrf = signed_in(ai_app, account)
    (entry,) = contract.check("setAISettings", put(page, csrf, settings([REMOTE])))["providers"]
    with live_db.admin() as su:
        for cost in costs:
            su.execute(
                "INSERT INTO ai_runs(workspace_id, provider_config_id, purpose, input_hash, prompt_version,"
                " model_version, state, reserved_cost, actual_cost) VALUES (%s, %s, 'probe', %s, 'v1', 'v1',"
                " 'succeeded', 0, %s)",
                (account.workspace_id, entry["id"], "0" * 64, cost),
            )
    body = contract.check("getAISettings", page.get(AI))
    assert (body["daily_spent"], body["daily_spent_unknown"]) == (shown, False)


def test_an_entry_written_without_an_id_is_matched_with_its_prices_too(
    ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    """Two entries alike but for their input price: the one sent back without an id keeps its own id (R2-05)."""
    page, csrf = signed_in(ai_app, make_account())
    five, eight = REMOTE | {"input_price": 5.0}, REMOTE | {"input_price": 8.0}
    saved = contract.check("setAISettings", put(page, csrf, settings([five, eight])))["providers"]
    ids = {e["input_price"]: e["id"] for e in saved}
    kept = contract.check("setAISettings", put(page, csrf, settings([eight])))["providers"]
    assert [(e["id"], e["input_price"]) for e in kept] == [(ids[8.0], 8.0)]


def test_an_entry_s_version_changes_with_its_model_or_prices_and_not_with_its_name_or_switch(
    ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    """ADR-036: what a probe is confirmed for. A fingerprint of the model identity, prices and key, never the key."""
    page, csrf = signed_in(ai_app, make_account())
    (entry,) = contract.check("setAISettings", put(page, csrf, settings([REMOTE])))["providers"]
    assert contract.check("getAISettings", page.get(AI))["providers"][0]["version"] == entry["version"]

    def version_after(**changes: Any) -> str:
        saved = contract.check("setAISettings", put(page, csrf, settings([as_written(entry, **changes)])))
        return str(saved["providers"][0]["version"])

    assert version_after(name="renamed", enabled=False) == entry["version"]
    changed = {
        version_after(input_price=1.0),
        version_after(output_price=1.0),
        version_after(model_name="other-model"),
        version_after(base_url="https://llm.example.org/v1"),
        version_after(role="embedding"),  # another path and other replies (R3-01)
    }
    assert entry["version"] not in changed and len(changed) == 5


@pytest.mark.parametrize("key", ["demo\n", "demo key", "demo-雪", "k" * 4097])
def test_an_api_key_that_cannot_go_into_an_authorization_header_is_refused(
    ai_app: FastAPI, make_account: Callable[..., Account], contract: Contract, key: str
) -> None:
    """ADR-036: visible ASCII only, a final line feed included. The request model itself refuses it: with another
    field wrong in the same entry, only the bad key adds its own field to the model's errors (a well-formed key does
    not), so a 422 for the key comes before the 503 an instance without a secret_key answers (re-check R2)."""
    page, csrf = signed_in(ai_app, make_account())
    assert refused(put(page, csrf, settings([REMOTE | {"api_key": key}])), contract) == ["body.providers.0.api_key"]
    unnamed = REMOTE | {"name": ""}
    assert refused(put(page, csrf, settings([unnamed | {"api_key": "sk-proj_ABC.123~!"}])), contract) == [
        "body.providers.0.name"
    ]
    assert sorted(refused(put(page, csrf, settings([unnamed | {"api_key": key}])), contract)) == [
        "body.providers.0.api_key",
        "body.providers.0.name",
    ]
