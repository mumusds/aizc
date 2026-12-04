"""Model keys in setAISettings (ADR-036 points 1 and 2): sealed for where they go, never shown, the four ways to write
api_key, https only, 503 without a secret_key, a retried save that changes nothing, and a damaged ciphertext repaired by
entering the key again."""

import base64
import hashlib
import logging
from collections.abc import Callable, Iterator
from typing import Any
from uuid import UUID

import pytest
from conftest import Account, Contract, LiveDatabase
from fastapi import FastAPI
from pydantic import SecretStr
from test_ai_settings_api import AI, REMOTE, as_written, put, refused, settings, signed_in

from app.ai import keys
from app.config import AppConfig, HostModel
from app.main import create_app

MASTER = bytes(range(32))
KEY, OTHER = "sk-synthetic-key-1", "sk-synthetic-key-2"


@pytest.fixture
def keyed_app(live_config: AppConfig) -> Iterator[FastAPI]:
    app = create_app(live_config.model_copy(update={"secret_key": SecretStr(base64.b64encode(MASTER).decode())}))
    yield app
    app.state.engine.dispose()


def stored(live_db: LiveDatabase, entry: str) -> tuple[bytes | None, dict[str, Any]]:
    with live_db.admin() as su:
        row = su.execute(
            "SELECT secret_ciphertext, capabilities FROM provider_configs WHERE id = %s", (entry,)
        ).fetchone()
    assert row is not None
    return (None if row[0] is None else bytes(row[0])), row[1]


def opens(account: Account, entry: dict[str, Any], sealed: bytes | None) -> str:
    assert sealed is not None
    where = keys.associated_data(
        account.workspace_id, UUID(entry["id"]), entry["location"], entry["provider_type"], entry["base_url"]
    )
    return keys.unseal(MASTER, sealed, where)


def saved(page: Any, csrf: str, contract: Contract, *providers: dict[str, Any]) -> list[dict[str, Any]]:
    response = put(page, csrf, settings(providers))
    assert response.status_code == 200, response.text
    assert KEY not in response.text and OTHER not in response.text
    entries: list[dict[str, Any]] = contract.check("setAISettings", response)["providers"]
    return entries


def test_a_key_is_stored_sealed_for_its_entry_and_only_its_presence_is_shown(
    keyed_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    (entry,) = saved(page, csrf, contract, REMOTE | {"api_key": KEY})
    assert entry["api_key_configured"] is True and "api_key" not in entry
    sealed, capabilities = stored(live_db, entry["id"])
    assert sealed is not None and KEY.encode() not in sealed
    assert opens(account, entry, sealed) == KEY
    assert capabilities["key_mac"] == keys.key_mac(MASTER, KEY)
    assert capabilities["cipher_digest"] == hashlib.sha256(sealed).hexdigest()
    shown = page.get(AI)
    assert KEY not in shown.text and contract.check("getAISettings", shown)["providers"][0]["api_key_configured"]


def test_api_key_left_out_or_null_keeps_the_key_empty_deletes_it_another_replaces_it(
    keyed_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    (entry,) = saved(page, csrf, contract, REMOTE | {"api_key": KEY})
    first, _ = stored(live_db, entry["id"])
    for kept in (as_written(entry), as_written(entry, api_key=None), as_written(entry, api_key=KEY)):
        (again,) = saved(page, csrf, contract, kept)
        assert again["api_key_configured"] and again["version"] == entry["version"]
        assert stored(live_db, entry["id"])[0] == first  # the same key is not sealed again
    (replaced,) = saved(page, csrf, contract, as_written(entry, api_key=OTHER))
    sealed, capabilities = stored(live_db, entry["id"])
    assert replaced["api_key_configured"] and replaced["version"] != entry["version"]
    assert opens(account, entry, sealed) == OTHER and capabilities["key_mac"] == keys.key_mac(MASTER, OTHER)
    (deleted,) = saved(page, csrf, contract, as_written(entry, api_key=""))
    sealed, capabilities = stored(live_db, entry["id"])
    assert not deleted["api_key_configured"] and sealed is None
    assert not {"key_mac", "cipher_digest", "key_unreadable"} & capabilities.keys()


ELSEWHERE = HostModel(base_url="http://127.0.0.1:8081/v1", provider_type="local_tei", role="embedding",
                      model_name="e-1024")  # fmt: skip


@pytest.mark.parametrize(
    "moved",
    [
        {"base_url": "https://llm.example.org/v1"},
        {"provider_type": "other_compatible"},
        {"location": "host", **ELSEWHERE.model_dump()},
    ],
    ids=["address", "adapter", "location"],
)
def test_a_key_does_not_follow_its_entry_to_another_destination(
    moved: dict[str, Any], live_config: AppConfig, make_account: Callable[..., Account], live_db: LiveDatabase,
    contract: Contract,
) -> None:  # fmt: skip
    """ADR-036 point 2: changing where the entry goes without a new key drops the stored key. Entered again, the key
    is sealed for the new destination, and the old associated data no longer opens it; a host entry takes none."""
    secret = SecretStr(base64.b64encode(MASTER).decode())
    app = create_app(live_config.model_copy(update={"secret_key": secret, "host_models": (ELSEWHERE,)}))
    try:
        account = make_account()
        page, csrf = signed_in(app, account)
        (entry,) = saved(page, csrf, contract, REMOTE | {"api_key": KEY})
        (dropped,) = saved(page, csrf, contract, as_written(entry, **moved))
        sealed, capabilities = stored(live_db, entry["id"])
        assert not dropped["api_key_configured"] and sealed is None and "key_mac" not in capabilities
        if moved.get("location") == "host":
            response = put(page, csrf, settings([as_written(entry, **moved, api_key=KEY)]))
            assert refused(response, contract) == ["body.providers.0.api_key"]
            return
        (back,) = saved(page, csrf, contract, as_written(entry))  # where the key was entered: still none
        assert not back["api_key_configured"]
        (resealed,) = saved(page, csrf, contract, as_written(entry, **moved, api_key=KEY))
        sealed, _ = stored(live_db, entry["id"])
        assert resealed["api_key_configured"] and opens(account, resealed, sealed) == KEY
        with pytest.raises(keys.Unreadable):
            opens(account, entry, sealed)
    finally:
        app.state.engine.dispose()


def test_a_key_goes_only_to_an_https_address(
    keyed_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-036 point 1: a remote entry with a key, entered now or kept, needs https; one without a key may stay http
    (a development recording endpoint). A row written around the API with a key on http is refused unless it is kept
    as stored and switched off, which the last hop never sends."""
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    plain = REMOTE | {"base_url": "http://llm.example.com/v1"}
    assert refused(put(page, csrf, settings([plain | {"api_key": KEY}])), contract) == ["body.providers.0.base_url"]
    (entry,) = saved(page, csrf, contract, plain)  # no key: http stays allowed
    (keyed,) = saved(page, csrf, contract, REMOTE | {"api_key": KEY})
    response = put(page, csrf, settings([as_written(keyed, base_url=plain["base_url"], api_key=KEY)]))
    assert refused(response, contract) == ["body.providers.0.base_url"]
    with live_db.admin() as su:  # around the API: the key kept on an http address
        su.execute("UPDATE provider_configs SET base_url = %s WHERE id = %s", (plain["base_url"], keyed["id"]))
    stale = as_written(keyed, base_url=plain["base_url"])
    assert refused(put(page, csrf, settings([stale])), contract) == ["body.providers.0.base_url"]
    (kept,) = saved(page, csrf, contract, stale | {"enabled": False})
    assert kept["api_key_configured"] and kept["id"] == keyed["id"]
    assert entry["api_key_configured"] is False


@pytest.mark.parametrize("location", ["host", "connector"])
def test_only_a_remote_entry_takes_a_key(
    location: str, keyed_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    page, csrf = signed_in(keyed_app, make_account())
    entry = REMOTE | {"location": location, "api_key": KEY}
    fields = refused(put(page, csrf, settings([entry])), contract)
    assert "body.providers.0.api_key" in fields


def test_without_a_secret_key_a_key_is_refused_and_nothing_changes(
    live_config: AppConfig, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract,
    caplog: pytest.LogCaptureFixture,
) -> None:  # fmt: skip
    """ADR-036 point 1: 503 encryption_unavailable once the request passes every 422 rule; the stored settings stay.
    Deleting a key needs no secret_key."""
    app = create_app(live_config)
    try:
        account = make_account()
        page, csrf = signed_in(app, account)
        (entry,) = saved(page, csrf, contract, REMOTE)
        before = page.get(AI).json()
        caplog.set_level(logging.DEBUG)
        response = put(
            page, csrf, settings([as_written(entry, name="renamed", api_key=KEY), REMOTE | {"api_key": KEY}])
        )
        assert response.status_code == 503, response.text
        body = contract.check("setAISettings", response)
        assert body["error"]["code"] == "encryption_unavailable" and body["error"]["retryable"] is False
        assert page.get(AI).json() == before
        assert KEY not in response.text and KEY not in caplog.text
        response = put(page, csrf, settings([as_written(entry, name="", api_key=KEY)]))
        assert refused(response, contract) == ["body.providers.0.name"]  # a 422 comes first
        (deleted,) = saved(page, csrf, contract, as_written(entry, api_key=""))
        assert deleted["api_key_configured"] is False
    finally:
        app.state.engine.dispose()


def _reorder(live_db: LiveDatabase, account: Account, first: str) -> None:
    """Puts `first` before the workspace's other entries in (created_at, id) order."""
    with live_db.admin() as su:
        su.execute(
            "UPDATE provider_configs SET created_at = created_at + CASE WHEN id = %s THEN interval '0'"
            " ELSE interval '1 second' END WHERE workspace_id = %s",
            (first, account.workspace_id),
        )


@pytest.mark.parametrize("keyed_first", [True, False])
def test_a_retried_save_keeps_ids_keys_and_versions(
    keyed_first: bool, keyed_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase,
    contract: Contract,
) -> None:  # fmt: skip
    """ADR-036 point 2: two entries without ids, the same but for the key (one with, one without), saved and then
    saved again as sent, with either one first in the database: ids, api_key_configured, versions and the ciphertext
    stay."""
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    sent = [REMOTE | {"api_key": KEY}, REMOTE] if keyed_first else [REMOTE, REMOTE | {"api_key": KEY}]
    first = saved(page, csrf, contract, *sent)
    with_key = next(e for e in first if e["api_key_configured"])
    _reorder(live_db, account, with_key["id"] if keyed_first else next(e["id"] for e in first if e is not with_key))
    sealed = stored(live_db, with_key["id"])[0]
    again = saved(page, csrf, contract, *sent)
    shown = {e["id"]: (e["api_key_configured"], e["version"]) for e in again}
    assert shown == {e["id"]: (e["api_key_configured"], e["version"]) for e in first}
    assert stored(live_db, with_key["id"])[0] == sealed


@pytest.mark.parametrize("damage", ["ciphertext", "marked"])
def test_entering_the_same_key_again_repairs_a_damaged_ciphertext(
    damage: str, keyed_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-036 point 1: the same key (equal key_mac) is sealed again when the stored ciphertext no longer matches its
    digest, before the last hop has tried it, or the last hop marked it unreadable; the version stays."""
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    (entry,) = saved(page, csrf, contract, REMOTE | {"api_key": KEY})
    sealed, _ = stored(live_db, entry["id"])
    assert sealed is not None
    with live_db.admin() as su:
        if damage == "ciphertext":
            broken = sealed[:-1] + bytes([sealed[-1] ^ 1])
            su.execute("UPDATE provider_configs SET secret_ciphertext = %s WHERE id = %s", (broken, entry["id"]))
        else:
            su.execute(
                "UPDATE provider_configs SET capabilities = capabilities || '{\"key_unreadable\": true}' WHERE id = %s",
                (entry["id"],),
            )
    (repaired,) = saved(page, csrf, contract, as_written(entry, api_key=KEY))
    resealed, capabilities = stored(live_db, entry["id"])
    assert resealed is not None and resealed != sealed and opens(account, entry, resealed) == KEY
    assert (
        capabilities["cipher_digest"] == hashlib.sha256(resealed).hexdigest() and "key_unreadable" not in capabilities
    )
    assert repaired["version"] == entry["version"] and repaired["api_key_configured"]


def test_a_key_never_reaches_a_response_or_a_log(
    keyed_app: FastAPI, make_account: Callable[..., Account], contract: Contract, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    page, csrf = signed_in(keyed_app, make_account())
    for body in (
        settings([REMOTE | {"api_key": KEY}]),
        settings([REMOTE | {"api_key": KEY, "base_url": "http://llm.example.com/v1"}]),  # 422
        settings([REMOTE | {"api_key": KEY + " x"}]),  # 422 by the model
    ):
        response = put(page, csrf, body)
        assert KEY not in response.text
    assert KEY not in page.get(AI).text and KEY not in caplog.text
