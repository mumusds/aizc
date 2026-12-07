"""Model keys at the last hop (ADR-036 point 1): decrypted under the entry's lock with the entry's own values and
sent as `Authorization: Bearer <key>` to its https address; a key that cannot be had there (does not open, is gone,
opens to one the key rule refuses or that is not the one the entry's key_mac was taken of) sends nothing
(key_unreadable, marked on the entry); a keyed entry on http sends nothing and is not decrypted (insecure_transport);
the key reaches no run and no log."""

import base64
import hashlib
import logging
import socket
import subprocess
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx2 as httpx
import nacl.bindings
import pytest
from conftest import Account, LiveDatabase
from psycopg.types.json import Jsonb
from pydantic import SecretStr
from sqlalchemy import Engine, event
from test_ai_settings_api import REMOTE, as_written, put, signed_in
from test_ai_settings_api import settings as settings_body
from test_egress import VALID, call, remote_allowed, runs  # noqa: F401  (remote_allowed: a fixture, used by name)
from test_egress_settlement import add_entry, made
from test_outbound import OPENSSL, PAYLOAD, Recorder, allow, certificate, dns  # noqa: F401  (fixtures, asked for by name)

from app.ai import egress as egress_module
from app.ai import keys, outbound
from app.ai.egress import send
from app.ai.fake import Fake, address_taken
from app.config import AppConfig
from app.db import create_db_engine, set_context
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
def trust(request: pytest.FixtureRequest) -> Path:
    """The test certificate, trusted in place of the system's."""
    return models_test(request)[0]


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


def authorizations(endpoint: Recorder) -> list[list[str]]:
    """Each request's Authorization headers, whatever their case."""
    return [[value for name, value in headers if name.lower() == "authorization"] for headers in endpoint.seen_headers]


def refused(engine: Engine, config: AppConfig, made: egress_module.Call, trust: Path) -> str:
    with pytest.raises(egress_module.Blocked) as caught:
        send(engine, config, made, timeout=5, trust=trust)
    return caught.value.reason


def stored(live_db: LiveDatabase, entry: str) -> tuple[bytes | None, dict[str, Any]]:
    with live_db.admin() as su:
        query = "SELECT secret_ciphertext, capabilities FROM provider_configs WHERE id = %s"
        row = su.execute(query, (entry,)).fetchone()
    assert row is not None
    return (None if row[0] is None else bytes(row[0])), row[1]


def plant(live_db: LiveDatabase, entry: str, sealed: bytes | None, mac: str | None) -> None:
    """A ciphertext and its key_mac (None: a JSON null) written around setAISettings."""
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
    endpoint: Recorder, trust: Path, caplog: pytest.LogCaptureFixture,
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
        assert send(engine, cfg, call(account, uuid.UUID(entry["id"])), timeout=5, trust=trust).status == 200
    assert [path for path, _ in endpoint.requests] == ["/v1/chat/completions", "/v2/chat/completions"]
    assert authorizations(endpoint) == [[f"Bearer {KEY}"], []]
    assert [state for state, _ in runs(live_db, account)] == ["succeeded", "succeeded"]
    with live_db.admin() as su:
        recorded = su.execute("SELECT string_agg(r::text, ' ') FROM ai_runs r WHERE workspace_id = %s",
                              (account.workspace_id,)).fetchone()  # fmt: skip
    assert recorded is not None and KEY not in recorded[0] and KEY not in caplog.text


def test_a_ciphertext_swapped_back_to_the_one_before_the_key_changed_sends_nothing(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    endpoint: Recorder, trust: Path,
) -> None:  # fmt: skip
    """It opens (same entry, same address) to the old key, whose digest is not the entry's key_mac: nothing is sent,
    the run fails as key_unreadable and the entry is marked, with the three pooled connections a call takes (ADR-031
    point 3: recording, the last decision, the settlement). Entering the key again clears the mark and it is sent."""
    account = make_account()
    (entry,) = saved(live_config, account, REMOTE | {"base_url": address(endpoint), "api_key": KEY})
    before, _ = stored(live_db, entry["id"])
    saved(live_config, account, as_written(entry, api_key=OTHER))
    change(live_db, entry["id"], secret_ciphertext=before)
    cfg, made = config(live_config, endpoint), call(account, uuid.UUID(entry["id"]))
    taken: list[object] = []
    event.listen(engine, "checkout", lambda *_: taken.append(None))
    assert refused(engine, cfg, made, trust) == "key_unreadable" and len(taken) == 3
    assert endpoint.requests == [] and stored(live_db, entry["id"])[1]["key_unreadable"] is True
    assert runs(live_db, account) == [("failed", {"error": "key_unreadable"})]
    saved(live_config, account, as_written(entry, api_key=OTHER))  # the same key, marked: sealed again
    assert "key_unreadable" not in stored(live_db, entry["id"])[1]
    assert send(engine, cfg, made, timeout=5, trust=trust).status == 200
    assert authorizations(endpoint) == [[f"Bearer {OTHER}"]]


def test_a_key_entered_again_after_the_call_was_recorded_is_the_one_sent(
    engine: Engine, live_config: AppConfig, make_account: Callable[..., Account], endpoint: Recorder,
    trust: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R1-06: the key is read where the request is written, under the entry's lock: one replaced through
    setAISettings after the call was recorded (here, while the name is looked up) is the one sent."""
    account = make_account()
    (entry,) = saved(live_config, account, REMOTE | {"base_url": address(endpoint), "api_key": KEY})
    real = outbound.resolve

    def resolve(*args: Any, **kwargs: Any) -> Any:
        saved(live_config, account, as_written(entry, api_key=OTHER))
        return real(*args, **kwargs)

    monkeypatch.setattr(outbound, "resolve", resolve)
    assert send(engine, config(live_config, endpoint), call(account, uuid.UUID(entry["id"])), trust=trust).status == 200
    assert authorizations(endpoint) == [[f"Bearer {OTHER}"]]


@pytest.mark.parametrize(
    "moved", ["address", "adapter", "another entry", "another secret_key", "no secret_key", "key_mac",
              "ciphertext gone", "too long", "key_mac too long", "ciphertext gone, key_mac too long",
              "ciphertext gone, key_mac null", "not an object"]
)  # fmt: skip
def test_a_key_does_not_open_once_its_destination_or_its_owner_changes(
    moved: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    endpoint: Recorder, trust: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Changed around setAISettings: the address or the adapter, the ciphertext and its key_mac copied to another
    entry, the instance's secret_key changed or gone, a key_mac that is not hex, the ciphertext gone with its key_mac
    left (R1-01), a ciphertext longer than any key seals to or a key_mac longer than a digest (neither read in full,
    R2-04; the latter with no ciphertext still a key that is gone, as is a key_mac that is a JSON null, R3-02), or
    capabilities that are not a JSON object.
    Nothing reaches the endpoint, the new destination included; the run fails as key_unreadable, not as interrupted,
    and the entry is marked, a non-object replaced rather than added to."""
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
    elif moved in ("ciphertext gone", "too long"):
        change(live_db, target, secret_ciphertext=None if moved == "ciphertext gone" else b"\x01" + bytes(1 << 20))
    elif moved == "ciphertext gone, key_mac null":
        plant(live_db, target, None, None)
    elif moved.endswith("key_mac too long"):
        plant(live_db, target, None if moved.startswith("ciphertext gone") else stored(live_db, target)[0], "a" * 65)
    elif moved == "not an object":
        change(live_db, target, capabilities=Jsonb([1]))
    else:
        master = bytes(32) if moved == "another secret_key" else b""
    read: list[tuple[int, int]] = []

    def credentials(master: bytes | None, made: egress_module.Call, entry: Any) -> dict[str, str]:
        read.append((len(entry.secret_ciphertext or b""), len(entry.key_mac or "")))
        return real(master, made, entry)

    real = egress_module._credentials
    monkeypatch.setattr(egress_module, "_credentials", credentials)
    made = call(account, uuid.UUID(target))
    assert refused(engine, config(live_config, endpoint, master=master), made, trust) == "key_unreadable"
    assert endpoint.requests == [] and stored(live_db, target)[1]["key_unreadable"] is True
    assert len(read) == 1 and read[0][0] <= keys.SEALED[-1] and read[0][1] <= 2 * keys.MAC_BYTES


@pytest.mark.parametrize("opened", ["", "sk test"], ids=["empty", "a space"])
def test_a_key_that_opens_but_breaks_the_key_rule_sends_nothing(
    opened: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    make_account: Callable[..., Account], endpoint: Recorder, trust: Path,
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
    assert refused(engine, config(live_config, endpoint), made, trust) == "key_unreadable"
    assert endpoint.requests == []


@pytest.mark.parametrize(
    ("when", "reason"),
    [
        ("listening", "insecure_transport"),
        ("nothing listening", "insecure_transport"),
        ("keyed after the call was recorded", "insecure_transport"),
        ("at an address the settings would not take", "bad_url"),
        ("only a null key_mac, nothing listening", "insecure_transport"),
    ],
)
def test_a_keyed_entry_on_http_sends_nothing_and_is_not_decrypted(
    when: str, reason: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    make_account: Callable[..., Account], endpoint: Recorder, trust: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """A key on an http entry, written around setAISettings (which refuses it, 422): insecure_transport. Refused when
    the call is recorded, before anything is connected to, so not a connection failure where nothing listens (R1-02);
    and at the last hop for a key that came after the call was recorded. One whose address the settings would not
    take is bad_url, as any entry there is (R2-03). A key_mac that is a JSON null is key material too (R3-02). Never
    decrypted; the entry is not marked."""
    plain = Recorder("127.0.0.1", body=VALID).start()
    try:
        account = make_account()
        keyed, target = saved(
            live_config, account, REMOTE | {"base_url": address(endpoint), "api_key": KEY},
            REMOTE | {"base_url": f"http://127.0.0.1:{plain.port}/v1", "name": "plain"},
        )  # fmt: skip
        sealed, capabilities = stored(live_db, keyed["id"])
        opened: list[bytes] = []

        def unseal(master: bytes, stored: bytes, associated: bytes) -> str:
            opened.append(stored)
            return KEY

        def resolve(*args: Any, **kwargs: Any) -> Any:
            plant(live_db, target["id"], sealed, capabilities["key_mac"])
            return real(*args, **kwargs)

        monkeypatch.setattr(keys, "unseal", unseal)
        real = outbound.resolve
        if when == "keyed after the call was recorded":
            monkeypatch.setattr(outbound, "resolve", resolve)
        elif when.startswith("only a null key_mac"):
            plant(live_db, target["id"], None, None)
        else:
            plant(live_db, target["id"], sealed, capabilities["key_mac"])
        if when.endswith("nothing listening"):
            plain.close()
        elif when == "at an address the settings would not take":
            change(live_db, target["id"], base_url=f"http://127.0.0.1:{plain.port}/v 1")
        made = call(account, uuid.UUID(target["id"]))
        assert refused(engine, config(live_config, endpoint, plain), made, trust) == reason
        assert (plain.requests, opened) == ([], [])
        assert "key_unreadable" not in stored(live_db, target["id"])[1]
    finally:
        plain.close()


@pytest.mark.parametrize("when", ["before the call", "after the call was recorded"])
def test_a_keyed_remote_fake_entry_sends_nothing_and_is_not_decrypted(
    when: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    endpoint: Recorder, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """4c-3b R3-01: a key goes only over https and a remote fake entry's only address is none, so one holding a key
    (written around setAISettings, which refuses it) is insecure_transport: not decrypted, and the fake takes
    nothing, whether the key is there when the call is recorded or comes before its last hop."""
    account = make_account()
    (keyed,) = saved(live_config, account, REMOTE | {"base_url": address(endpoint), "api_key": KEY})
    sealed, capabilities = stored(live_db, keyed["id"])
    stand_in = add_entry(live_db, account, "remote", "", prices={"input": 1, "output": 1})
    opened: list[bytes] = []
    real = address_taken
    asked: list[str] = []

    def unseal(master: bytes, stored: bytes, associated: bytes) -> str:
        opened.append(stored)
        return KEY

    def taken(location: str, provider_type: str, address: str) -> bool:
        asked.append(address)
        if when == "after the call was recorded" and len(asked) == 2:  # the fake's last hop
            plant(live_db, str(stand_in), sealed, capabilities["key_mac"])
        return real(location, provider_type, address)

    monkeypatch.setattr(keys, "unseal", unseal)
    monkeypatch.setattr(egress_module, "address_taken", taken)
    if when == "before the call":
        plant(live_db, str(stand_in), sealed, capabilities["key_mac"])
    fake = Fake()
    with pytest.raises(egress_module.Blocked) as caught:
        send(engine, config(live_config), made(account, stand_in), timeout=5, fake=fake)
    assert (caught.value.reason, fake.calls, opened) == ("insecure_transport", [], [])
    assert len(asked) == (2 if when == "after the call was recorded" else 1)


def test_the_mark_spares_a_key_entered_again_meanwhile(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    endpoint: Recorder,
) -> None:  # fmt: skip
    """The mark is written after the last decision's locks are let go, so only while the entry still holds what was
    tried: the ciphertext (by its SHA-256), or no ciphertext but a key_mac. One sealed again meanwhile, or an entry
    whose key was deleted meanwhile, is not marked."""
    account = make_account()
    (entry,) = saved(live_config, account, REMOTE | {"base_url": address(endpoint), "api_key": KEY})
    tried, _ = stored(live_db, entry["id"])
    saved(live_config, account, as_written(entry, api_key=OTHER))
    made = call(account, uuid.UUID(entry["id"]))
    for ciphertext, marked in ((tried, False), (stored(live_db, entry["id"])[0], True)):
        assert ciphertext is not None
        with engine.begin() as conn:
            set_context(conn, workspace_id=account.workspace_id, user_id=account.user_id)
            egress_module._mark_unreadable(conn, made, hashlib.sha256(ciphertext).digest())
        assert ("key_unreadable" in stored(live_db, entry["id"])[1]) is marked
    saved(live_config, account, as_written(entry, api_key=""))
    with engine.begin() as conn:
        set_context(conn, workspace_id=account.workspace_id, user_id=account.user_id)
        egress_module._mark_unreadable(conn, made, None)
    assert stored(live_db, entry["id"]) == (None, {"prices": {"input": None, "output": None}})


class Repeated(Mapping[str, str]):
    """A header mapping that holds one name twice, as a multi-value header dict does: iterating it gives the name
    twice, and reading the name gives the values joined, as dict() of it would keep them (closing check C-01)."""

    def __init__(self, *pairs: tuple[str, str]) -> None:
        self._pairs = pairs

    def __getitem__(self, name: str) -> str:
        return ", ".join(value for given, value in self._pairs if given.lower() == name.lower())

    def __iter__(self) -> Iterator[str]:
        return (name for name, _ in self._pairs)

    def __len__(self) -> int:
        return len(self._pairs)


TWICE = Repeated(("Authorization", f"Bearer {KEY}"), ("Authorization", f"Bearer {OTHER}"))
# A multi-value header dict whose items() joins one name's values into one (closing re-check C-01)
JOINED = httpx.Headers([("Authorization", f"Bearer {KEY}"), ("Authorization", f"Bearer {OTHER}")])


class Joining(dict[str, str]):
    """A dict subclass whose items() joins two keys' values into one header: only a plain dict is taken, so loosening
    the check to isinstance would let it through (the second re-check's follow-up)."""

    def items(self) -> Any:
        return [("Authorization", ", ".join(self.values()))]


SUBCLASSED = Joining({"Authorization": f"Bearer {KEY}", "authorization": f"Bearer {OTHER}"})


@pytest.mark.parametrize(
    ("given", "headers", "tls", "reason"),
    [
        ({"Authorization": f"Bearer {KEY}"}, {}, False, "insecure_transport"),
        ({}, {"Authorization": f"Bearer {KEY}"}, False, "insecure_transport"),
        ({"Authorization": f"Bearer {KEY}\r\nX-Injected: 1"}, {}, True, "bad_header"),
        ({"Authorization": f"Bearer {OTHER}"}, {"authorization": f"Bearer {KEY}"}, True, None),
        ({"Authorization": f"Bearer {KEY}", "Host": "other.test"}, {}, True, "bad_header"),
        ({"Authorization": f"Bearer {KEY}"}, {"host": "other.test"}, True, "bad_header"),
        ({"Authorization": f"Bearer {KEY}"}, {"Content-Length": "0"}, True, "bad_header"),
        ({"Authorization": f"Bearer {KEY}", "authorization": f"Bearer {OTHER}"}, {}, True, "bad_header"),
        ({}, {"Authorization": f"Bearer {KEY}", "authorization": f"Bearer {OTHER}"}, True, "bad_header"),
        ({"Authorization": f"Bearer {KEY}", "Host": "other.test"}, {}, False, "bad_header"),
        (TWICE, {}, True, "bad_header"),
        ({}, TWICE, True, "bad_header"),
        (JOINED, {}, True, "bad_header"),
        ({}, JOINED, True, "bad_header"),
        (SUBCLASSED, {}, True, "bad_header"),
        ({}, SUBCLASSED, True, "bad_header"),
    ],
    ids=[
        "http",
        "http, from the caller",
        "a line break",
        "one Authorization",
        "Host given",
        "Host from the caller",
        "Content-Length from the caller",
        "two given",
        "two from the caller",
        "Host given over http",
        "one name twice, given",
        "one name twice, from the caller",
        "values joined, given",
        "values joined, from the caller",
        "a dict subclass, given",
        "a dict subclass, from the caller",
    ],
)
def test_outbound_sends_credentials_only_over_https_well_formed_and_once(
    given: Mapping[str, str], headers: Mapping[str, str], tls: bool, reason: str | None, offline_config: AppConfig,
    trust: Path, request: pytest.FixtureRequest,
) -> None:  # fmt: skip
    """What `sending` gives replaces a caller's header of the same name whatever its case (R1-04, the first run).
    The headers that frame the request and name its destination are the transport's: one given, from either side,
    sends nothing (R4-02), and is bad_header over http too (R5-03). One side naming a header twice sends nothing
    (R5-02), a mapping that holds the name twice included: only a plain dict is taken (closing check C-01)."""
    recorder = (Recorder("127.0.0.1").tls(*models_test(request)) if tls else Recorder("127.0.0.1")).start()
    try:
        scheme = "https" if tls else "http"
        target = outbound.Target("remote", f"{scheme}://models.test:{recorder.port}/v1", "openai_compatible",
                                 "generation", "m")  # fmt: skip

        @contextmanager
        def sending(end: float) -> Iterator[Mapping[str, str]]:
            yield given

        cfg = offline_config.model_copy(update={"egress_test_allow": allow(recorder)})
        post = {"headers": headers, "sending": sending, "trust": trust}
        if reason is None:
            assert outbound.post_json(cfg, target, "/chat/completions", PAYLOAD, **post).status == 200  # type: ignore[arg-type]
            assert authorizations(recorder) == [[f"Bearer {OTHER}"]]
            return
        with pytest.raises(outbound.Refused, match=f"^{reason}$"):
            outbound.post_json(cfg, target, "/chat/completions", PAYLOAD, **post)  # type: ignore[arg-type]
        assert recorder.requests == []
    finally:
        recorder.close()


def test_outbound_sends_the_caller_s_headers_as_they_were_checked(offline_config: AppConfig) -> None:
    """The caller's headers are copied on entry: an Authorization added to its mapping after the check (while
    `sending` runs, say) is not sent over http (R2-01)."""
    recorder = Recorder("127.0.0.1").start()
    try:
        target = outbound.Target("remote", f"http://127.0.0.1:{recorder.port}/v1", "openai_compatible",
                                 "generation", "m")  # fmt: skip
        headers = {"X-Request-Id": "ok"}

        @contextmanager
        def sending(end: float) -> Iterator[None]:
            headers["Authorization"] = f"Bearer {KEY}"
            yield None

        cfg = offline_config.model_copy(update={"egress_test_allow": allow(recorder)})
        reply = outbound.post_json(cfg, target, "/chat/completions", PAYLOAD, headers=headers, sending=sending)
        assert reply.status == 200 and authorizations(recorder) == [[]]
        assert [value for name, value in recorder.seen_headers[0] if name.lower() == "x-request-id"] == ["ok"]
    finally:
        recorder.close()


@pytest.mark.parametrize("source", ["sending", "the caller"])
def test_outbound_sends_credentials_only_to_the_name_its_certificate_holds(
    source: str, offline_config: AppConfig, trust: Path, request: pytest.FixtureRequest
) -> None:
    """The TLS context is outbound's own, checking the certificate and the host name; a caller gives only the
    certificates to trust, so nothing it holds can turn the checks off (R2-02, R3-03). A name the certificate does not
    hold, at the same address, receives nothing: credentials from `sending` or from the caller."""
    request.getfixturevalue("dns")["elsewhere.test"] = [["127.0.0.1"]]
    recorder = Recorder("127.0.0.1").tls(*models_test(request)).start()
    try:
        credentials = {"Authorization": f"Bearer {KEY}"}

        @contextmanager
        def sending(end: float) -> Iterator[dict[str, str]]:
            yield credentials if source == "sending" else {}

        cfg = offline_config.model_copy(update={"egress_test_allow": allow(recorder)})
        headers = {} if source == "sending" else credentials
        for name, sent in (("elsewhere.test", 0), ("models.test", 1)):  # the second, the positive control
            to = outbound.Target("remote", f"https://{name}:{recorder.port}/v1", "openai_compatible", "generation", "m")
            post = {"headers": headers, "sending": sending, "trust": trust}
            if sent:
                assert outbound.post_json(cfg, to, "/chat/completions", PAYLOAD, **post).status == 200  # type: ignore[arg-type]
            else:
                with pytest.raises(outbound.Unavailable, match=r"^connection_failed$"):
                    outbound.post_json(cfg, to, "/chat/completions", PAYLOAD, **post)  # type: ignore[arg-type]
            assert authorizations(recorder) == [[f"Bearer {KEY}"]] * sent
    finally:
        recorder.close()


# Names in another script, as written, as a browser reaches them (the URL standard: UTS #46, non-transitional, mapped
# from the name as written) and as Python's IDNA 2003 codec or str.lower would make them, another host.
IDN = [
    ("faß.test", "xn--fa-hia.test", "fass.test"),
    ("ΟΣ-model.test", "xn---model-h0e6a.test", "xn---model-h0ey.test"),  # a capital sigma, final once lowercased
]


@pytest.fixture(scope="session")
def idn_certificate(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """A throwaway certificate valid for both forms of each IDN name, as each site would hold its own: only the name
    looked up, verified and sent as Host tells them apart."""
    assert OPENSSL, "openssl is needed to make a test certificate"
    where = tmp_path_factory.mktemp("tls-idn")
    cert, key = where / "cert.pem", where / "key.pem"
    names = ",".join(f"DNS:{name}" for _, browser, other in IDN for name in (browser, other))
    subprocess.run(
        [OPENSSL, "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
         "-keyout", str(key), "-out", str(cert), "-days", "1", "-subj", "/CN=idn.test",
         "-addext", f"subjectAltName={names}"],
        check=True, capture_output=True,
    )  # fmt: skip
    return cert, key


@pytest.mark.parametrize(("written", "browser", "other"), IDN, ids=["faß", "capital sigma"])
def test_a_key_goes_to_an_internationalized_name_as_a_browser_reaches_it(
    written: str, browser: str, other: str, engine: Engine, live_config: AppConfig,
    make_account: Callable[..., Account], idn_certificate: tuple[Path, Path], request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The name looked up, verified against the certificate and sent as Host is the one a browser reaches, so the key
    goes to the host the user saw (R3-01): faß.test is xn--fa-hia.test, not fass.test as Python's IDNA 2003 codec has
    it; ΟΣ-model.test keeps its capital sigma a plain one, not the final one str.lower makes of it (R4-01). The other
    form resolves to the same address with a certificate as valid, and is never looked up."""
    request.getfixturevalue("dns").update({browser: [["127.0.0.1"]], other: [["127.0.0.1"]]})
    looked_up: list[str] = []
    lookup = socket.getaddrinfo

    def recording(host: Any, *args: Any, **kwargs: Any) -> Any:
        looked_up.append(host)
        return lookup(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", recording)
    cert, key = idn_certificate
    endpoint = Recorder("127.0.0.1", body=VALID).tls(cert, key).start()
    try:
        account = make_account()
        base_url = f"https://{written}:{endpoint.port}/v1"
        (entry,) = saved(live_config, account, REMOTE | {"base_url": base_url, "api_key": KEY})
        made = call(account, uuid.UUID(entry["id"]))
        assert send(engine, config(live_config, endpoint), made, timeout=5, trust=cert).status == 200
        hosts = [value for name, value in endpoint.seen_headers[0] if name.lower() == "host"]
        assert (looked_up, hosts) == ([browser], [f"{browser}:{endpoint.port}"])
        assert authorizations(endpoint) == [[f"Bearer {KEY}"]]
    finally:
        endpoint.close()


def test_a_trust_file_that_cannot_be_loaded_sends_nothing_and_costs_nothing(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    endpoint: Recorder, offline_config: AppConfig, tmp_path: Path,
) -> None:  # fmt: skip
    """A certificate file a test names that does not load ends an https call before anything is connected to: the
    run fails as connection_failed at no cost, not as interrupted with its cost unknown (R4-03). An http call never
    reads it."""
    missing, damaged = tmp_path / "missing.pem", tmp_path / "damaged.pem"
    damaged.write_text("-----BEGIN CERTIFICATE-----\nnot base64\n-----END CERTIFICATE-----\n")
    account = make_account()
    (entry,) = saved(live_config, account, REMOTE | {"base_url": address(endpoint), "api_key": KEY})
    for trust in (missing, damaged):
        made = call(account, uuid.UUID(entry["id"]))
        assert refused(engine, config(live_config, endpoint), made, trust) == "connection_failed"
    assert endpoint.requests == []
    assert runs(live_db, account) == [("failed", {"error": "connection_failed"})] * 2
    with live_db.admin() as su:
        costs = su.execute(
            "SELECT actual_cost FROM ai_runs WHERE workspace_id = %s", (account.workspace_id,)
        ).fetchall()
    assert costs == [(0,), (0,)]
    plain = Recorder("127.0.0.1").start()
    try:
        to = outbound.Target("remote", f"http://127.0.0.1:{plain.port}/v1", "openai_compatible", "generation", "m")
        cfg = offline_config.model_copy(update={"egress_test_allow": allow(plain)})
        assert outbound.post_json(cfg, to, "/chat/completions", PAYLOAD, trust=missing).status == 200
    finally:
        plain.close()


@pytest.mark.parametrize("written", ["mo\u200cdel.test", "xn--model-st3b.test"], ids=["a joiner", "its punycode"])
def test_a_name_a_browser_refuses_is_never_looked_up(
    written: str, engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    endpoint: Recorder, trust: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """A zero-width non-joiner out of context, written as such or punycoded: the settings take the address (Python's
    IDNA 2003 codec drops the joiner), a browser does not (IDNA 2008's context rule), and the egress sends nowhere:
    bad_url before any lookup, nothing decrypted (R5-01)."""
    looked_up: list[str] = []
    lookup = socket.getaddrinfo

    def recording(host: Any, *args: Any, **kwargs: Any) -> Any:
        looked_up.append(host)
        return lookup(host, *args, **kwargs)

    opened: list[bytes] = []

    def unseal(master: bytes, stored: bytes, associated: bytes) -> str:
        opened.append(stored)
        return KEY

    account = make_account()
    base_url = f"https://{written}:{endpoint.port}/v1"
    (entry,) = saved(live_config, account, REMOTE | {"base_url": base_url, "api_key": KEY})
    monkeypatch.setattr(socket, "getaddrinfo", recording)
    monkeypatch.setattr(keys, "unseal", unseal)
    made = call(account, uuid.UUID(entry["id"]))
    assert refused(engine, config(live_config, endpoint), made, trust) == "bad_url"
    assert (looked_up, opened, endpoint.requests) == ([], [], [])
    assert runs(live_db, account) == [("failed", {"error": "bad_url"})]
