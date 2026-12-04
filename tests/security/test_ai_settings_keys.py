"""Model keys in setAISettings (ADR-036 points 1 and 2): sealed for where they go, never shown, the four ways to write
api_key, https only, 503 without a secret_key, a retried save that changes nothing, and a damaged ciphertext repaired by
entering the key again."""

import base64
import hashlib
import logging
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from conftest import Account, Contract, LiveDatabase
from fastapi import FastAPI
from psycopg.types.json import Jsonb
from pydantic import SecretStr
from test_ai_settings_api import (
    AI,
    NO_ROUTING,
    REMOTE,
    as_written,
    put,
    refused,
    settings,
    signed_in,
    wait_for_lock_waiters,
)

from app.ai import keys
from app.config import AppConfig, HostModel
from app.main import create_app

MASTER = bytes(range(32))
KEY, OTHER = "sk-synthetic-key-1", "sk-synthetic-key-2"
LEGACY = "http://llm.example.com/v1?legacy=1"  # http, and with a query the settings do not take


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
    """ADR-036 point 2: moving an entry that holds a key and entering the same key in the same save seals it anew for
    the new destination (same id, another ciphertext, the old associated data no longer opens it); moving it without
    a key drops the key. A host entry takes none."""
    secret = SecretStr(base64.b64encode(MASTER).decode())
    app = create_app(live_config.model_copy(update={"secret_key": secret, "host_models": (ELSEWHERE,)}))
    try:
        account = make_account()
        page, csrf = signed_in(app, account)
        (entry,) = saved(page, csrf, contract, REMOTE | {"api_key": KEY})
        original, _ = stored(live_db, entry["id"])
        if moved.get("location") == "host":
            response = put(page, csrf, settings([as_written(entry, **moved, api_key=KEY)]))
            assert refused(response, contract) == ["body.providers.0.api_key"]
            (dropped,) = saved(page, csrf, contract, as_written(entry, **moved))
        else:
            (resealed,) = saved(page, csrf, contract, as_written(entry, **moved, api_key=KEY))
            sealed, capabilities = stored(live_db, entry["id"])
            assert resealed["id"] == entry["id"] and resealed["api_key_configured"]
            assert sealed is not None and sealed != original and opens(account, resealed, sealed) == KEY
            assert capabilities["cipher_digest"] == hashlib.sha256(sealed).hexdigest()
            with pytest.raises(keys.Unreadable):
                opens(account, entry, sealed)
            (dropped,) = saved(page, csrf, contract, as_written(entry))  # moved back without a key
        sealed, capabilities = stored(live_db, entry["id"])
        assert not dropped["api_key_configured"] and sealed is None
        assert not {"key_mac", "cipher_digest", "key_unreadable"} & capabilities.keys()
    finally:
        app.state.engine.dispose()


def test_a_key_goes_only_to_an_https_address(
    keyed_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-036 point 1: a remote entry with a key, entered now or kept, needs https; one without a key may stay http
    (a development recording endpoint). A row written around the API with a key on http is refused even kept as stored
    and switched off; sending "" deletes the key and the rest is saved."""
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    plain = REMOTE | {"base_url": "http://llm.example.com/v1"}
    assert refused(put(page, csrf, settings([plain | {"api_key": KEY}])), contract) == ["body.providers.0.base_url"]
    legacy = REMOTE | {"base_url": LEGACY, "api_key": KEY}  # refused by two rules, named once
    assert refused(put(page, csrf, settings([legacy])), contract) == ["body.providers.0.base_url"]
    (entry,) = saved(page, csrf, contract, plain)  # no key: http stays allowed
    (keyed,) = saved(page, csrf, contract, REMOTE | {"api_key": KEY})
    response = put(page, csrf, settings([as_written(keyed, base_url=plain["base_url"], api_key=KEY)]))
    assert refused(response, contract) == ["body.providers.0.base_url"]
    with live_db.admin() as su:  # around the API: the key kept on an http address
        su.execute("UPDATE provider_configs SET base_url = %s WHERE id = %s", (plain["base_url"], keyed["id"]))
    stale = as_written(keyed, base_url=plain["base_url"])
    assert refused(put(page, csrf, settings([stale])), contract) == ["body.providers.0.base_url"]
    assert refused(put(page, csrf, settings([stale | {"enabled": False}])), contract) == ["body.providers.0.base_url"]
    (cleared,) = saved(page, csrf, contract, stale | {"api_key": ""})
    assert (
        not cleared["api_key_configured"] and cleared["id"] == keyed["id"] and stored(live_db, keyed["id"])[0] is None
    )
    assert entry["api_key_configured"] is False


def test_a_keyed_entry_kept_as_stored_for_an_address_no_longer_taken_does_not_stop_a_save(
    keyed_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """R2-02: a key on an http address the settings no longer take (a row written around the API). The entry can only
    be sent back as it is, switched off and api_key null (ADR-030 point 2, ADR-036 point 2), and is never sent to
    (bad_url): the save goes through, the key kept."""
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    (keyed,) = saved(page, csrf, contract, REMOTE | {"api_key": KEY})
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET base_url = %s WHERE id = %s", (LEGACY, keyed["id"]))
    (shown,) = contract.check("getAISettings", page.get(AI))["providers"]
    (kept,) = saved(page, csrf, contract, as_written(shown, enabled=False))
    assert (kept["id"], kept["api_key_configured"], kept["enabled"]) == (keyed["id"], True, False)
    assert stored(live_db, keyed["id"])[0] is not None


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
    """ADR-036 point 1: 503 encryption_unavailable, the stored settings staying. A key's own 422s (where it may go,
    https), which hold however entries are matched, come first (R3-02); no other 422 does (R2-03). Deleting a key
    needs no secret_key."""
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
        elsewhere = ("http://llm.example.com/v1", "ftp://llm.example.com/v1", "https")
        keyed = [
            REMOTE | {"location": "host", "api_key": KEY},
            *(REMOTE | {"base_url": url, "api_key": KEY} for url in elsewhere),
        ]
        fields = ["body.providers.0.api_key", *(f"body.providers.{i}.base_url" for i in (1, 2, 3))]
        assert refused(put(page, csrf, settings(keyed)), contract) == fields
        (deleted,) = saved(page, csrf, contract, as_written(entry, api_key=""))
        assert deleted["api_key_configured"] is False
    finally:
        app.state.engine.dispose()


def _reorder(live_db: LiveDatabase, account: Account, first: str) -> None:
    """Puts `first` before the workspace's other entries in (created_at, id) order, a second before the earliest."""
    with live_db.admin() as su:
        su.execute(
            "UPDATE provider_configs SET created_at = (SELECT min(created_at) - interval '1 second'"
            " FROM provider_configs WHERE workspace_id = %s) WHERE id = %s",
            (account.workspace_id, first),
        )
        ordered = su.execute(
            "SELECT id FROM provider_configs WHERE workspace_id = %s ORDER BY created_at, id", (account.workspace_id,)
        ).fetchall()
    assert str(ordered[0][0]) == first  # R6-01: the order is the one asked for, whatever times the rows had


@pytest.mark.parametrize("keyed_stored_first", [True, False], ids=["keyed row first", "keyless row first"])
@pytest.mark.parametrize("keyed_sent_first", [True, False], ids=["keyed sent first", "keyless sent first"])
def test_a_retried_save_keeps_ids_keys_and_versions(
    keyed_sent_first: bool, keyed_stored_first: bool, keyed_app: FastAPI, make_account: Callable[..., Account],
    live_db: LiveDatabase, contract: Contract,
) -> None:  # fmt: skip
    """ADR-036 point 2: two entries without ids, the same but for the key (one with, one without), saved and then
    saved again as sent, whichever comes first in the request and in the database: ids, api_key_configured, versions
    and the ciphertext stay."""
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    sent = [REMOTE | {"api_key": KEY}, REMOTE] if keyed_sent_first else [REMOTE, REMOTE | {"api_key": KEY}]
    first = saved(page, csrf, contract, *sent)
    with_key = next(e for e in first if e["api_key_configured"])
    without = next(e for e in first if not e["api_key_configured"])
    _reorder(live_db, account, with_key["id"] if keyed_stored_first else without["id"])
    sealed = stored(live_db, with_key["id"])[0]
    again = saved(page, csrf, contract, *sent)
    shown = {e["id"]: (e["api_key_configured"], e["version"]) for e in again}
    assert shown == {e["id"]: (e["api_key_configured"], e["version"]) for e in first}
    assert stored(live_db, with_key["id"])[0] == sealed


def test_a_key_mac_left_without_its_ciphertext_does_not_follow_its_entry_to_another_address(
    keyed_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """R3-01: the ciphertext gone, its key_mac left. Moved to another address without a key, the entry drops the
    key_mac too, so its version is that of an entry with no key, and entering the key there changes it."""
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    (entry,) = saved(page, csrf, contract, REMOTE | {"api_key": KEY})
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET secret_ciphertext = NULL WHERE id = %s", (entry["id"],))
    elsewhere = "https://other.example.com/v1"
    (moved,) = saved(page, csrf, contract, as_written(entry, base_url=elsewhere))
    assert not moved["api_key_configured"] and not {"key_mac", "cipher_digest"} & stored(live_db, entry["id"])[1].keys()
    (keyed,) = saved(page, csrf, contract, as_written(entry, base_url=elsewhere, api_key=KEY))
    assert keyed["api_key_configured"] and keyed["version"] != moved["version"]


def test_a_retried_save_maps_its_entries_as_the_first_did_after_the_clock_went_back(
    keyed_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """R2-01: a keyed entry stored with a time the clock has gone back past. Two entries the same as it, without ids,
    one leaving the key out and one deleting it (""): the first keeps the stored key, the second is added, and added
    after it, so the save sent again maps them the same way and no key is deleted."""
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    (keyed,) = saved(page, csrf, contract, REMOTE | {"api_key": KEY})
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET created_at = now() + interval '1 day' WHERE id = %s", (keyed["id"],))
    sent = [REMOTE, REMOTE | {"api_key": ""}]
    first = saved(page, csrf, contract, *sent)
    shown = [(e["id"], e["api_key_configured"], e["version"]) for e in first]
    assert shown[0] == (keyed["id"], True, keyed["version"]) and not shown[1][1]
    assert [(e["id"], e["api_key_configured"], e["version"]) for e in saved(page, csrf, contract, *sent)] == shown
    assert stored(live_db, keyed["id"])[0] is not None


def test_a_retried_save_matches_keyed_entries_by_their_key(
    keyed_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """Two entries the same but for their keys, stored in the reverse of the request's order: each keeps its id and
    its own ciphertext."""
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    sent = [REMOTE | {"api_key": KEY}, REMOTE | {"api_key": OTHER}]
    first = saved(page, csrf, contract, *sent)
    _reorder(live_db, account, first[1]["id"])
    before = {e["id"]: stored(live_db, e["id"])[0] for e in first}
    again = saved(page, csrf, contract, *sent)  # shown in (created_at, id) order: the reordered one first
    keys_by_id = {e["id"]: opens(account, e, stored(live_db, e["id"])[0]) for e in again}
    assert keys_by_id == {first[0]["id"]: KEY, first[1]["id"]: OTHER}
    assert {e["id"]: stored(live_db, e["id"])[0] for e in again} == before


def test_a_save_that_began_before_another_writer_committed_adds_its_entries_after_that_writer_s(
    keyed_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-036 point 2 (R1-01): a save begins, waits for the settings row, and meanwhile another writer commits a keyed
    entry X identical to its two entries but for the key. The save's first entry (no api_key) keeps X; its second
    ("") is new. Retried as sent, the first still keeps X and the second the new entry: X's key stays, as the new
    entry was created when it was inserted, after X, not when the save's transaction began."""
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    assert put(page, csrf, settings()).status_code == 200  # the settings row exists from here on
    body = settings([REMOTE, REMOTE | {"api_key": ""}])
    x = uuid4()
    where = keys.associated_data(
        account.workspace_id, x, "remote", str(REMOTE["provider_type"]), str(REMOTE["base_url"])
    )
    sealed = keys.seal(MASTER, KEY, where)
    capabilities = {"prices": {"input": None, "output": None}, "key_mac": keys.key_mac(MASTER, KEY),
                    "cipher_digest": hashlib.sha256(sealed).hexdigest()}  # fmt: skip
    with ThreadPoolExecutor(1) as pool, psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR UPDATE", (account.workspace_id,))
        saving = pool.submit(put, page, csrf, body)
        assert wait_for_lock_waiters(live_db, 1)
        with live_db.admin() as other:  # its transaction begins after the save's
            other.execute(
                "INSERT INTO provider_configs(id, workspace_id, name, location, role, provider_type, base_url,"
                " model_name, enabled, capabilities, secret_ciphertext) VALUES (%s, %s, %s, 'remote', %s, %s, %s, %s,"
                " true, %s, %s)",
                (x, account.workspace_id, REMOTE["name"], REMOTE["role"], REMOTE["provider_type"], REMOTE["base_url"],
                 REMOTE["model_name"], Jsonb(capabilities), sealed),
            )  # fmt: skip
        holder.rollback()
        response = saving.result(timeout=30)
    assert response.status_code == 200, response.text
    first = contract.check("setAISettings", response)["providers"]
    assert [(e["id"] == str(x), e["api_key_configured"]) for e in first] == [(True, True), (False, False)]
    again = saved(page, csrf, contract, *body["providers"])
    assert [(e["id"], e["api_key_configured"], e["version"]) for e in again] == [
        (e["id"], e["api_key_configured"], e["version"]) for e in first
    ]
    assert stored(live_db, str(x))[0] == sealed


def test_a_host_row_holding_a_key_loses_it_when_saved(
    live_config: AppConfig, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-036 point 2 (R1-04): only a remote entry keeps a key; a host row given one around the API, saved as shown,
    drops it with its digests."""
    secret = SecretStr(base64.b64encode(MASTER).decode())
    app = create_app(live_config.model_copy(update={"secret_key": secret, "host_models": (ELSEWHERE,)}))
    try:
        account = make_account()
        page, csrf = signed_in(app, account)
        (entry,) = saved(page, csrf, contract, {"name": "e", "location": "host", **ELSEWHERE.model_dump(),
                                                "enabled": True})  # fmt: skip
        with live_db.admin() as su:
            su.execute(
                "UPDATE provider_configs SET secret_ciphertext = %s, capabilities = capabilities || %s WHERE id = %s",
                (b"\x01" + bytes(40), Jsonb({"key_mac": "00", "cipher_digest": "00"}), entry["id"]),
            )
        assert contract.check("getAISettings", page.get(AI))["providers"][0]["api_key_configured"]
        (again,) = saved(page, csrf, contract, as_written(entry))
        sealed, capabilities = stored(live_db, entry["id"])
        assert not again["api_key_configured"] and sealed is None
        assert not {"key_mac", "cipher_digest", "key_unreadable"} & capabilities.keys()
        assert not contract.check("getAISettings", page.get(AI))["providers"][0]["api_key_configured"]
    finally:
        app.state.engine.dispose()


def test_without_a_secret_key_a_retried_keyed_entry_a_slot_names_is_refused_with_503(
    keyed_app: FastAPI, live_config: AppConfig, make_account: Callable[..., Account], live_db: LiveDatabase,
    contract: Contract,
) -> None:  # fmt: skip
    """R1-03, R2-03: two entries the same but for their keys, saved with a secret_key, the slot naming the second;
    then, on an instance without one, only the second sent again without its id and with its key, the slot still
    naming it: 503, not a routing 422 from taking it for the first, and nothing changes. Deleting the key there ("")
    is saved."""
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    other, entry = saved(page, csrf, contract, REMOTE | {"api_key": OTHER}, REMOTE | {"api_key": KEY})
    routing = {**NO_ROUTING, "generation_public": entry["id"]}
    assert put(page, csrf, settings([as_written(other), as_written(entry)], routing=routing)).status_code == 200
    sealed = stored(live_db, entry["id"])[0]
    keyless = create_app(live_config)
    try:
        page, csrf = signed_in(keyless, account)
        before = page.get(AI).json()
        retried = {k: v for k, v in as_written(entry, api_key=KEY).items() if k != "id"}
        response = put(page, csrf, settings([retried], routing=routing))
        assert response.status_code == 503, response.text
        assert contract.check("setAISettings", response)["error"]["code"] == "encryption_unavailable"
        assert page.get(AI).json() == before and stored(live_db, entry["id"])[0] == sealed
        response = put(page, csrf, settings([as_written(other), as_written(entry, api_key="")], routing=routing))
        assert response.status_code == 200, response.text
        assert stored(live_db, entry["id"])[0] is None and stored(live_db, other["id"])[0] is not None
    finally:
        keyless.state.engine.dispose()


@pytest.mark.parametrize("damage", ["ciphertext", "marked", "missing"])
def test_entering_the_same_key_again_repairs_a_damaged_ciphertext(
    damage: str, keyed_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-036 point 1: the same key (equal key_mac) is sealed again when the stored ciphertext no longer matches its
    digest, before the last hop has tried it, is gone (R2-04), or the last hop marked it unreadable; sent again
    without its id, the entry is found by its key_mac, and its id and version stay."""
    account = make_account()
    page, csrf = signed_in(keyed_app, account)
    (entry,) = saved(page, csrf, contract, REMOTE | {"api_key": KEY})
    sealed, _ = stored(live_db, entry["id"])
    assert sealed is not None
    with live_db.admin() as su:
        if damage != "marked":
            broken = sealed[:-1] + bytes([sealed[-1] ^ 1]) if damage == "ciphertext" else None
            su.execute("UPDATE provider_configs SET secret_ciphertext = %s WHERE id = %s", (broken, entry["id"]))
        else:
            su.execute(
                "UPDATE provider_configs SET capabilities = capabilities || '{\"key_unreadable\": true}' WHERE id = %s",
                (entry["id"],),
            )
    retried = {k: v for k, v in as_written(entry, api_key=KEY).items() if k != "id"}
    (repaired,) = saved(page, csrf, contract, retried)
    resealed, capabilities = stored(live_db, entry["id"])
    assert resealed is not None and resealed != sealed and opens(account, entry, resealed) == KEY
    assert (
        capabilities["cipher_digest"] == hashlib.sha256(resealed).hexdigest() and "key_unreadable" not in capabilities
    )
    assert (repaired["id"], repaired["version"]) == (entry["id"], entry["version"]) and repaired["api_key_configured"]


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
