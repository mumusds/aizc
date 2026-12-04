"""Model keys at the last hop (ADR-036 point 1): decrypted under the entry's lock with the entry's own values and
sent as `Authorization: Bearer <key>` to its https address; a key that does not open there, opens to one the key rule
refuses, or is not the one the entry's key_mac was taken of, sends nothing (key_unreadable, marked on the entry); a
keyed entry on http sends nothing and is not decrypted (insecure_transport); the key reaches no run and no log."""

import base64
import logging
import ssl
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import nacl.bindings
import pytest
from conftest import Account, LiveDatabase
from pydantic import SecretStr
from sqlalchemy import Engine
from test_ai_settings_api import REMOTE, as_written, put, signed_in
from test_ai_settings_api import settings as settings_body
from test_egress import VALID, call, remote_allowed, runs  # noqa: F401  (remote_allowed: a fixture, used by name)
from test_outbound import PAYLOAD, Recorder, allow, certificate, dns  # noqa: F401  (fixtures, asked for by name)

from app.ai import egress as egress_module
from app.ai import keys, outbound
from app.ai.egress import send
from app.config import AppConfig
from app.db import create_db_engine
from app.main import create_app

MASTER = bytes(range(32))
KEY, OTHER = "sk-synthetic-key-1", "sk-synthetic-key-2"
pytestmark = pytest.mark.usefixtures("remote_allowed")


def secret(master: bytes = MASTER) -> SecretStr:
    return SecretStr(base64.b64encode(master).decode())


@pytest.fixture
def engine(live_config: AppConfig) -> Iterator[Engine]:
    engine = create_db_engine(live_config.database_url, pool_size=2)  # the runtime role, as the API and worker
    yield engine
    engine.dispose()


def models_test(request: pytest.FixtureRequest) -> tuple[Path, Path]:
    """models.test resolving to 127.0.0.1, and its throwaway certificate (test_outbound's `dns` and `certificate`)."""
    request.getfixturevalue("dns")["models.test"] = [["127.0.0.1"]]
    files: tuple[Path, Path] = request.getfixturevalue("certificate")
    return files


@pytest.fixture
def endpoint(request: pytest.FixtureRequest) -> Iterator[Recorder]:
    """A recording https endpoint for models.test, at 127.0.0.1."""
    recorder = Recorder("127.0.0.1", body=VALID).tls(*models_test(request)).start()
    yield recorder
    recorder.close()


@pytest.fixture
def trusting(request: pytest.FixtureRequest) -> ssl.SSLContext:
    return ssl.create_default_context(cafile=str(models_test(request)[0]))


def config(live_config: AppConfig, *endpoints: Recorder, master: bytes | None = MASTER) -> AppConfig:
    return live_config.model_copy(
        update={"secret_key": secret(master) if master else None, "egress_test_allow": allow(*endpoints)}
    )


def address(endpoint: Recorder, path: str = "/v1") -> str:
    return f"https://models.test:{endpoint.port}{path}"


def saved(live_config: AppConfig, account: Account, *providers: dict[str, Any]) -> list[dict[str, Any]]:
    """Saved through setAISettings, with the workspace's remote calls on for public content."""
    app = create_app(config(live_config))
    try:
        page, csrf = signed_in(app, account)
        body = settings_body(providers, enabled=True, remote_content_policy="public_only")
        response = put(page, csrf, body)
        assert response.status_code == 200, response.text
        entries: list[dict[str, Any]] = response.json()["providers"]
        return entries
    finally:
        app.state.engine.dispose()


def refused(engine: Engine, config: AppConfig, made: egress_module.Call, tls: ssl.SSLContext) -> str:
    with pytest.raises(egress_module.Blocked) as caught:
        send(engine, config, made, timeout=5, tls=tls)
    return caught.value.reason


def stored(live_db: LiveDatabase, entry: str) -> tuple[bytes | None, dict[str, Any]]:
    with live_db.admin() as su:
        query = "SELECT secret_ciphertext, capabilities FROM provider_configs WHERE id = %s"
        row = su.execute(query, (entry,)).fetchone()
    assert row is not None
    return (None if row[0] is None else bytes(row[0])), row[1]


def plant(live_db: LiveDatabase, entry: str, sealed: bytes | None, mac: str) -> None:
    """A ciphertext and its key_mac written around setAISettings."""
    with live_db.admin() as su:
        su.execute(
            "UPDATE provider_configs SET secret_ciphertext = %s,"
            " capabilities = capabilities || jsonb_build_object('key_mac', %s::text) WHERE id = %s",
            (sealed, mac, entry),
        )


def change(live_db: LiveDatabase, entry: str, **columns: Any) -> None:
    with live_db.admin() as su:
        for column, value in columns.items():  # names from the tests only
            su.execute(f"UPDATE provider_configs SET {column} = %s WHERE id = %s", (value, entry))  # noqa: S608


def test_a_key_goes_as_a_bearer_header_to_its_entry_s_https_address(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    endpoint: Recorder, trusting: ssl.SSLContext, caplog: pytest.LogCaptureFixture,
) -> None:  # fmt: skip
    """The key entered through setAISettings opens at the last hop and goes as the Authorization header; an entry
    without one sends none (control). The key reaches no run and no log."""
    caplog.set_level(logging.DEBUG)
    account = make_account()
    keyed, keyless = saved(
        live_config, account, REMOTE | {"base_url": address(endpoint), "api_key": KEY},
        REMOTE | {"base_url": address(endpoint, "/v2"), "name": "keyless"},
    )  # fmt: skip
    cfg = config(live_config, endpoint)
    for entry in (keyed, keyless):
        assert send(engine, cfg, call(account, uuid.UUID(entry["id"])), timeout=5, tls=trusting).status == 200
    assert [(path, headers.get("Authorization")) for (path, _), headers in zip(
        endpoint.requests, endpoint.seen_headers, strict=True)] == [
        ("/v1/chat/completions", f"Bearer {KEY}"), ("/v2/chat/completions", None)]  # fmt: skip
    assert [state for state, _ in runs(live_db, account)] == ["succeeded", "succeeded"]
    with live_db.admin() as su:
        recorded = su.execute("SELECT string_agg(r::text, ' ') FROM ai_runs r WHERE workspace_id = %s",
                              (account.workspace_id,)).fetchone()  # fmt: skip
    assert recorded is not None and KEY not in recorded[0] and KEY not in caplog.text


def test_a_ciphertext_swapped_back_to_the_one_before_the_key_changed_sends_nothing(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    endpoint: Recorder, trusting: ssl.SSLContext,
) -> None:  # fmt: skip
    """It opens (same entry, same address) to the old key, whose digest is not the entry's key_mac: nothing is sent,
    the run fails as key_unreadable and the entry is marked. Entering the key again clears the mark and it is sent."""
    account = make_account()
    (entry,) = saved(live_config, account, REMOTE | {"base_url": address(endpoint), "api_key": KEY})
    before, _ = stored(live_db, entry["id"])
    saved(live_config, account, as_written(entry, api_key=OTHER))
    change(live_db, entry["id"], secret_ciphertext=before)
    cfg, made = config(live_config, endpoint), call(account, uuid.UUID(entry["id"]))
    assert refused(engine, cfg, made, trusting) == "key_unreadable"
    assert endpoint.requests == [] and stored(live_db, entry["id"])[1]["key_unreadable"] is True
    assert runs(live_db, account) == [("failed", {"error": "key_unreadable"})]
    saved(live_config, account, as_written(entry, api_key=OTHER))  # the same key, marked: sealed again
    assert "key_unreadable" not in stored(live_db, entry["id"])[1]
    assert send(engine, cfg, made, timeout=5, tls=trusting).status == 200
    assert [headers["Authorization"] for headers in endpoint.seen_headers] == [f"Bearer {OTHER}"]


@pytest.mark.parametrize(
    "moved", ["address", "adapter", "another entry", "another secret_key", "no secret_key", "key_mac"]
)  # fmt: skip
def test_a_key_does_not_open_once_its_destination_or_its_owner_changes(
    moved: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    endpoint: Recorder, trusting: ssl.SSLContext,
) -> None:  # fmt: skip
    """Changed around setAISettings: the address or the adapter, the ciphertext and its key_mac copied to another
    entry, the instance's secret_key changed or gone, or a key_mac that is not hex. Nothing reaches the endpoint, the
    new destination included, and the run fails as key_unreadable, not as interrupted."""
    account = make_account()
    keyed, other = saved(
        live_config, account, REMOTE | {"base_url": address(endpoint), "api_key": KEY},
        REMOTE | {"base_url": address(endpoint, "/v2"), "name": "other"},
    )  # fmt: skip
    target, master = keyed["id"], MASTER
    if moved == "address":
        change(live_db, target, base_url=address(endpoint, "/v2"))
    elif moved == "adapter":
        change(live_db, target, provider_type="openai_compatible_2")
    elif moved == "another entry":
        sealed, capabilities = stored(live_db, target)
        target = other["id"]
        plant(live_db, target, sealed, capabilities["key_mac"])
    elif moved == "key_mac":
        plant(live_db, target, stored(live_db, target)[0], "не hex")
    else:
        master = bytes(32) if moved == "another secret_key" else b""
    made = call(account, uuid.UUID(target))
    assert refused(engine, config(live_config, endpoint, master=master), made, trusting) == "key_unreadable"
    assert endpoint.requests == [] and stored(live_db, target)[1]["key_unreadable"] is True


@pytest.mark.parametrize("opened", ["", "sk test"], ids=["empty", "a space"])
def test_a_key_that_opens_but_breaks_the_key_rule_sends_nothing(
    opened: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    make_account: Callable[..., Account], endpoint: Recorder, trusting: ssl.SSLContext,
) -> None:  # fmt: skip
    """Sealed around setAISettings for the right entry, with a key_mac that matches it: still not sent."""
    account = make_account()
    (entry,) = saved(live_config, account, REMOTE | {"base_url": address(endpoint), "api_key": KEY})
    adapter = str(REMOTE["provider_type"])
    where = keys.associated_data(account.workspace_id, uuid.UUID(entry["id"]), "remote", adapter, address(endpoint))
    nonce = bytes(range(24))
    raw = opened.encode()
    sealed = b"\x01" + nonce + nacl.bindings.crypto_aead_xchacha20poly1305_ietf_encrypt(raw, where, nonce, MASTER)
    mac = nacl.bindings.crypto_generichash_blake2b_salt_personal(raw, digest_size=32, key=keys._mac_subkey(MASTER))
    plant(live_db, entry["id"], sealed, mac.hex())
    made = call(account, uuid.UUID(entry["id"]))
    assert refused(engine, config(live_config, endpoint), made, trusting) == "key_unreadable"
    assert endpoint.requests == []


def test_a_keyed_entry_on_http_sends_nothing_and_is_not_decrypted(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    endpoint: Recorder, trusting: ssl.SSLContext, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Its address changed to http around setAISettings (which refuses it, 422): insecure_transport, before the key
    is decrypted; the entry is not marked, as its key may be sound."""
    plain = Recorder("127.0.0.1", body=VALID).start()
    try:
        account = make_account()
        (entry,) = saved(live_config, account, REMOTE | {"base_url": address(endpoint), "api_key": KEY})
        change(live_db, entry["id"], base_url=f"http://127.0.0.1:{plain.port}/v1")
        opened: list[bytes] = []

        def unseal(master: bytes, stored: bytes, associated: bytes) -> str:
            opened.append(stored)
            return KEY

        monkeypatch.setattr(keys, "unseal", unseal)
        made = call(account, uuid.UUID(entry["id"]))
        assert refused(engine, config(live_config, endpoint, plain), made, trusting) == "insecure_transport"
        assert (plain.requests, opened) == ([], [])
        assert "key_unreadable" not in stored(live_db, entry["id"])[1]
    finally:
        plain.close()


def test_the_mark_spares_a_key_entered_again_meanwhile(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    endpoint: Recorder,
) -> None:  # fmt: skip
    """The mark is written after the last decision's locks are let go, so only while the entry still holds the
    ciphertext that was tried: one sealed again meanwhile is not marked."""
    account = make_account()
    (entry,) = saved(live_config, account, REMOTE | {"base_url": address(endpoint), "api_key": KEY})
    tried, _ = stored(live_db, entry["id"])
    assert tried is not None
    saved(live_config, account, as_written(entry, api_key=OTHER))
    made = call(account, uuid.UUID(entry["id"]))
    egress_module._mark_unreadable(engine, made, tried)
    assert "key_unreadable" not in stored(live_db, entry["id"])[1]
    now, _ = stored(live_db, entry["id"])
    assert now is not None
    egress_module._mark_unreadable(engine, made, now)
    assert stored(live_db, entry["id"])[1]["key_unreadable"] is True


@pytest.mark.parametrize(
    ("headers", "tls", "reason"),
    [
        ({"Authorization": f"Bearer {KEY}"}, False, "insecure_transport"),
        ({"Authorization": f"Bearer {KEY}\r\nX-Injected: 1"}, True, "bad_header"),
    ],
    ids=["http", "a line break"],
)
def test_outbound_sends_what_sending_gives_only_over_https_and_well_formed(
    headers: dict[str, str], tls: bool, reason: str, offline_config: AppConfig, trusting: ssl.SSLContext,
    request: pytest.FixtureRequest,
) -> None:  # fmt: skip
    recorder = (Recorder("127.0.0.1").tls(*models_test(request)) if tls else Recorder("127.0.0.1")).start()
    try:
        scheme = "https" if tls else "http"
        target = outbound.Target("remote", f"{scheme}://models.test:{recorder.port}/v1", "openai_compatible",
                                 "generation", "m")  # fmt: skip

        @contextmanager
        def sending(end: float) -> Iterator[dict[str, str]]:
            yield headers

        cfg = offline_config.model_copy(update={"egress_test_allow": allow(recorder)})
        with pytest.raises(outbound.Refused, match=f"^{reason}$"):
            outbound.post_json(cfg, target, "/chat/completions", PAYLOAD, sending=sending, tls=trusting)
        assert recorder.requests == []
    finally:
        recorder.close()
