"""getAsset (ADR-051) against the live database and an object store in the test's own directory: an original comes
back byte for byte with headers that keep a browser from running or sniffing it; only the caller's workspace's
available originals are found, all else is the same 404; a corrupt original sends none of its bytes."""

import asyncio
import hashlib
import json
import os
import secrets
import threading
import tracemalloc
import uuid
from collections.abc import Callable, Iterator, MutableMapping
from pathlib import Path
from typing import Any

import anyio
import pytest
from conftest import ROOT, Account, Contract, LiveDatabase, bearer, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app import storage
from app.api import assets
from app.config import AppConfig
from app.db import WORKSPACE_SETTING, create_db_engine
from app.main import create_app

WARC = b"WARC/1.1\r\nWARC-Type: resource\r\nContent-Length: 2\r\n\r\nok\r\n\r\n"
HEADERS = {
    "x-content-type-options": "nosniff",
    "content-security-policy": "default-src 'none'; sandbox",
    "cross-origin-resource-policy": "same-origin",
    "cache-control": "private, no-store",
}


@pytest.fixture
def store(tmp_path: Path) -> Path:
    root = tmp_path / "objects"
    root.mkdir(mode=0o700)
    return root


@pytest.fixture
def app(live_config: AppConfig, store: Path) -> Iterator[FastAPI]:
    made = create_app(live_config.model_copy(update={"object_store_path": store}))
    yield made
    made.state.engine.dispose()


@pytest.fixture
def engine(live_db: LiveDatabase) -> Iterator[Engine]:
    made = create_db_engine(live_db.app_url, pool_size=1)
    yield made
    made.dispose()


class User:
    def __init__(self, app: FastAPI, account: Account) -> None:
        self.account = account
        self.page = browser(app)
        self.csrf = sign_in(self.page, account)

    def token(self, scopes: list[str]) -> dict[str, str]:
        issued = self.page.post(
            "/api/v1/tokens",
            json={"name": "reader", "scopes": scopes, "expires_at": "2099-01-01T00:00:00Z"},
            headers=writes(self.csrf),
        )
        assert issued.status_code == 201, issued.text
        return bearer(issued.json()["token"])


@pytest.fixture
def user(app: FastAPI, make_account: Callable[..., Account]) -> User:
    return User(app, make_account())


@pytest.fixture
def stash(engine: Engine, app: FastAPI) -> Callable[..., storage.Stored]:
    """Stores bytes as an original of the account's workspace, through app.storage, as the fetch job does."""
    config: AppConfig = app.state.config

    def put(account: Account, data: bytes, media_type: str, filename: str | None = None) -> storage.Stored:
        with engine.begin() as conn:
            conn.execute(
                text("SELECT set_config(:name, :ws, true)"),
                {"name": WORKSPACE_SETTING, "ws": str(account.workspace_id)},
            )
            return storage.put(conn, config, account.workspace_id, data, media_type, filename)

    return put


def path_of(store: Path, account: Account, stored: storage.Stored) -> Path:
    return store / str(account.workspace_id) / stored.sha256[:2] / stored.sha256


def get(client: TestClient, artifact: Any, headers: dict[str, str] | None = None) -> Any:
    return client.get(f"/api/v1/assets/{artifact}", headers=headers or {})


def test_a_session_downloads_an_original_byte_for_byte_with_headers_that_keep_it_inert(
    user: User, stash: Callable[..., storage.Stored], contract: Contract
) -> None:
    stored = stash(user.account, WARC, "application/warc")
    response = get(user.page, stored.id)
    assert response.status_code == 200
    assert response.content == WARC
    assert {name: response.headers[name] for name in HEADERS} == HEADERS
    assert contract.media("getAsset", response) == "application/warc"
    assert response.headers["content-disposition"] == "attachment"
    assert response.headers["content-length"] == str(len(WARC))


def test_a_token_needs_resource_read(user: User, stash: Callable[..., storage.Stored], contract: Contract) -> None:
    stored = stash(user.account, WARC, "application/warc")
    allowed = get(user.page, stored.id, user.token(["resource:read"]))
    assert (allowed.status_code, allowed.content) == (200, WARC)
    refused = get(user.page, stored.id, user.token(["ingest:write", "jobs:read"]))
    assert refused.status_code == 403
    assert contract.check("getAsset", refused)["error"]["code"] == "insufficient_scope"


def test_no_credentials_is_unauthenticated(
    app: FastAPI, user: User, stash: Callable[..., storage.Stored], contract: Contract
) -> None:
    stored = stash(user.account, WARC, "application/warc")
    response = get(browser(app), stored.id)
    assert response.status_code == 401
    assert contract.check("getAsset", response)["error"]["code"] == "unauthenticated"


def not_found(response: Any, contract: Contract) -> dict[str, Any]:
    assert response.status_code == 404
    assert response.headers["cache-control"] == "private, no-store"  # not kept: the original may be back later
    error = dict(contract.check("getAsset", response)["error"])
    error.pop("trace_id")
    return error


def test_another_workspace_s_original_is_as_unknown_as_none_at_all(
    app: FastAPI,
    user: User,
    make_account: Callable[..., Account],
    stash: Callable[..., storage.Stored],
    contract: Contract,
) -> None:
    other = make_account()
    theirs = stash(other, WARC, "application/warc")  # the same content: the same hash, another workspace's copy
    stash(user.account, WARC, "application/warc")
    elsewhere = not_found(get(user.page, theirs.id), contract)
    nowhere = not_found(get(user.page, uuid.uuid4()), contract)
    assert elsewhere == nowhere
    assert elsewhere["code"] == "not_found"
    own = User(app, other)
    assert get(own.page, theirs.id).content == WARC  # theirs is there, for them


@pytest.mark.parametrize("state", ["staged", "quarantined", "deleted"])
def test_an_original_that_is_not_available_is_not_found(
    user: User, stash: Callable[..., storage.Stored], live_db: LiveDatabase, contract: Contract, state: str
) -> None:
    stored = stash(user.account, WARC, "application/warc")
    with live_db.admin() as su:
        su.execute(
            "UPDATE artifacts SET state = %s, deleted_at = CASE WHEN %s = 'deleted' THEN now() END WHERE id = %s",
            (state, state, stored.id),
        )
    assert not_found(get(user.page, stored.id), contract) == not_found(get(user.page, uuid.uuid4()), contract)


def test_an_id_that_is_no_uuid_is_refused(user: User, contract: Contract) -> None:
    response = get(user.page, "x-1")
    assert response.status_code == 422
    assert contract.check("getAsset", response)["error"]["code"] == "invalid_request"


@pytest.mark.parametrize(
    ("recorded", "sent_as", "kind"),
    [
        ("image/png", "image/png", "inline"),
        ("image/jpeg", "image/jpeg", "inline"),
        ("image/gif", "image/gif", "inline"),
        ("IMAGE/WEBP", "image/webp", "inline"),
        ("image/avif", "image/avif", "inline"),
        ("image/svg+xml", "image/svg+xml", "attachment"),  # SVG may carry script
        ("text/html", "text/html", "attachment"),  # no charset added: none is known
        ("application/xhtml+xml", "application/xhtml+xml", "attachment"),
        ("text/plain", "text/plain", "attachment"),
        ("application/pdf", "application/pdf", "attachment"),
        ("image/x-icon", "image/x-icon", "attachment"),
        ("text/html; charset=utf-8", "application/octet-stream", "attachment"),  # no valid type/subtype
        ("image/png ", "application/octet-stream", "attachment"),
        ("html", "application/octet-stream", "attachment"),
        ("", "application/octet-stream", "attachment"),
    ],
)
def test_the_server_decides_the_type_and_only_raster_images_are_inline(
    user: User, stash: Callable[..., storage.Stored], contract: Contract, recorded: str, sent_as: str, kind: str
) -> None:
    data = secrets.token_bytes(64)
    stored = stash(user.account, data, recorded)
    response = get(user.page, stored.id)
    assert (response.status_code, response.content) == (200, data)
    assert response.headers["content-type"] == sent_as
    assert contract.media("getAsset", response) == sent_as
    assert response.headers["content-disposition"] == kind
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    ("recorded", "filename", "disposition"),
    [
        ("application/pdf", 'Q1 "报告".pdf', "attachment; filename*=UTF-8''Q1%20%22%E6%8A%A5%E5%91%8A%22.pdf"),
        ("image/png", "a.png", "inline; filename*=UTF-8''a.png"),
        ("text/plain", "x\r\nSet-Cookie: a=b;.txt", "attachment; filename*=UTF-8''x%0D%0ASet-Cookie%3A%20a%3Db%3B.txt"),
        ("text/plain", "../../etc/passwd", "attachment; filename*=UTF-8''..%2F..%2Fetc%2Fpasswd"),
        ("text/plain", "!#$&+-.^_`|~'()*%", "attachment; filename*=UTF-8''!#$&+-.^_`|~%27%28%29%2A%25"),
    ],
)
def test_the_original_file_name_is_given_as_rfc_8187_has_it(
    user: User, stash: Callable[..., storage.Stored], recorded: str, filename: str, disposition: str
) -> None:
    stored = stash(user.account, secrets.token_bytes(16), recorded, filename)
    response = get(user.page, stored.id)
    assert response.headers["content-disposition"] == disposition
    assert "set-cookie" not in response.headers


def test_an_original_of_several_pieces_comes_whole(user: User, stash: Callable[..., storage.Stored]) -> None:
    data = secrets.token_bytes(2 * storage.CHUNK + 12345)
    stored = stash(user.account, data, "application/octet-stream")
    response = get(user.page, stored.id)
    assert response.status_code == 200
    assert hashlib.sha256(response.content).hexdigest() == stored.sha256
    assert response.headers["content-length"] == str(len(data))


def test_an_empty_original_comes_empty(user: User, stash: Callable[..., storage.Stored]) -> None:
    stored = stash(user.account, b"", "text/plain")
    response = get(user.page, stored.id)
    assert (response.status_code, response.content, response.headers["content-length"]) == (200, b"", "0")


def flip_last_byte(path: Path) -> None:
    data = bytearray(path.read_bytes())
    data[-1] ^= 0xFF
    path.write_bytes(bytes(data))


def to_a_link(path: Path) -> None:
    beside = path.with_name("elsewhere")
    beside.write_bytes(path.read_bytes())  # the same bytes, behind a link: not followed
    path.unlink()
    path.symlink_to(beside)


@pytest.mark.parametrize("harm", [flip_last_byte, Path.unlink, to_a_link, lambda path: path.write_bytes(b"")])
def test_a_corrupt_original_sends_none_of_its_bytes(
    user: User, stash: Callable[..., storage.Stored], store: Path, contract: Contract, harm: Callable[[Path], Any]
) -> None:
    """Changed in its last piece: a reply that began before the whole file was checked would have sent the first
    pieces with a 200."""
    data = secrets.token_bytes(2 * storage.CHUNK + 7)
    stored = stash(user.account, data, "application/octet-stream")
    harm(path_of(store, user.account, stored))
    response = get(user.page, stored.id)
    assert response.status_code == 500
    assert contract.check("getAsset", response)["error"]["code"] == "internal_error"
    assert response.headers["cache-control"] == "private, no-store"
    assert data[:64] not in response.content


def test_no_object_store_is_unavailable(
    live_config: AppConfig,
    make_account: Callable[..., Account],
    stash: Callable[..., storage.Stored],
    contract: Contract,
) -> None:
    account = make_account()
    stored = stash(account, WARC, "application/warc")
    unstored = create_app(live_config.model_copy(update={"object_store_path": None}))
    try:
        page = browser(unstored)
        sign_in(page, account)
        response = get(page, stored.id)
    finally:
        unstored.state.engine.dispose()
    assert response.status_code == 503
    assert contract.check("getAsset", response)["error"]["code"] == "unavailable"
    assert response.headers["cache-control"] == "private, no-store"


def open_files() -> int:
    return len(os.listdir("/proc/self/fd"))


def test_every_file_opened_is_closed(
    user: User, stash: Callable[..., storage.Stored], store: Path, engine: Engine, app: FastAPI
) -> None:
    """Whether the reply is sent, fails before it begins, or is never sent at all (dropped once made)."""
    good = stash(user.account, secrets.token_bytes(storage.CHUNK + 1), "application/octet-stream")
    bad = stash(user.account, secrets.token_bytes(storage.CHUNK + 1), "application/octet-stream")
    flip_last_byte(path_of(store, user.account, bad))
    get(user.page, good.id)  # the connections a request needs made before counting
    get(user.page, bad.id)
    before = open_files()
    for _ in range(3):
        assert get(user.page, good.id).status_code == 200
        assert get(user.page, bad.id).status_code == 500
    assert open_files() == before
    found = opened(engine, app, user.account, good)
    reply = assets.Original(found)
    kept = str(path_of(store, user.account, good))
    assert held(found.fd) == kept  # open while the reply is held
    del reply
    assert held(found.fd) != kept  # closed once the reply that was never sent is gone (its number free, or reused)


def held(fd: int) -> str | None:
    """What the descriptor is open on, None when it is not open."""
    try:
        return os.readlink(f"/proc/self/fd/{fd}")
    except FileNotFoundError:
        return None


def opened(engine: Engine, app: FastAPI, account: Account, stored: storage.Stored) -> storage.Opened:
    with engine.begin() as conn:
        conn.execute(
            text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(account.workspace_id)}
        )
        return storage.opened(conn, app.state.config, account.workspace_id, stored.id)


def messages(reply: assets.Original) -> list[MutableMapping[str, Any]]:
    """What the reply sends, message by message, as a server takes them (ASGI http.response.*), the client staying
    (receive answers the request's one empty body, then waits)."""
    sent: list[MutableMapping[str, Any]] = []
    asked = 0

    async def send(message: MutableMapping[str, Any]) -> None:
        sent.append(message)

    async def receive() -> MutableMapping[str, Any]:
        nonlocal asked
        asked += 1
        if asked == 1:
            return {"type": "http.request", "body": b"", "more_body": False}
        await asyncio.Event().wait()  # no disconnect: the client stays
        raise AssertionError("never")

    asyncio.run(reply({"type": "http"}, receive, send))
    return sent


@pytest.mark.parametrize("size", [0, 1, storage.CHUNK, storage.CHUNK + 1])
def test_the_reply_s_last_message_ends_its_body(
    user: User, stash: Callable[..., storage.Stored], engine: Engine, app: FastAPI, size: int
) -> None:
    """ASGI: a body ends with a message whose more_body is false, an empty file's too; a server otherwise waits for
    more, or drops the connection when the application returns. The test client reads a reply of the length it was
    told as whole either way, so the messages are taken here as a server takes them."""
    data = secrets.token_bytes(size)
    found = opened(engine, app, user.account, stash(user.account, data, "application/octet-stream"))
    start, *bodies = messages(assets.Original(found))
    assert (start["type"], start["status"]) == ("http.response.start", 200)
    assert bodies and {body["type"] for body in bodies} == {"http.response.body"}
    assert [body["more_body"] for body in bodies] == [True] * (len(bodies) - 1) + [False]
    assert b"".join(body["body"] for body in bodies) == data


def test_a_client_gone_away_stops_the_reply_and_its_file_is_closed(
    user: User, stash: Callable[..., storage.Stored], store: Path, engine: Engine, app: FastAPI
) -> None:
    """A server of ASGI 2.3 (uvicorn's HTTP/1.1) drops what is sent after a disconnect without a word: only receive
    says the client went away. Here it goes away once the first piece is sent; sending still returns."""
    stored = stash(user.account, secrets.token_bytes(3 * storage.CHUNK), "application/octet-stream")
    found = opened(engine, app, user.account, stored)
    kept = str(path_of(store, user.account, stored))
    sent: list[MutableMapping[str, Any]] = []

    async def run() -> None:
        gone = asyncio.Event()

        async def send(message: MutableMapping[str, Any]) -> None:
            sent.append(message)
            if message["type"] == "http.response.body":
                gone.set()

        async def receive() -> MutableMapping[str, Any]:
            await gone.wait()
            return {"type": "http.disconnect"}

        await assets.Original(found)({"type": "http"}, receive, send)

    asyncio.run(run())
    bodies = [message for message in sent if message["type"] == "http.response.body"]
    assert 1 <= len(bodies) < 3, len(bodies)  # stopped: not all three pieces
    assert held(found.fd) != kept  # closed


def test_one_piece_of_an_original_is_in_memory_at_a_time(
    user: User, stash: Callable[..., storage.Stored], engine: Engine, app: FastAPI
) -> None:
    """Opened, then checked and sent by the reply: the piece read before is let go before the next is read (the peak
    of what Python holds, tracemalloc's, stays under a piece and a half)."""
    stored = stash(user.account, secrets.token_bytes(4 * storage.CHUNK), "application/octet-stream")
    lengths: list[int] = []

    async def send(message: MutableMapping[str, Any]) -> None:
        if message["type"] == "http.response.body":
            lengths.append(len(message["body"]))  # the piece itself not kept

    async def receive() -> MutableMapping[str, Any]:
        await asyncio.Event().wait()
        raise AssertionError("never")

    tracemalloc.start()
    try:
        found = opened(engine, app, user.account, stored)
        checking = tracemalloc.get_traced_memory()[1]
        tracemalloc.reset_peak()
        asyncio.run(assets.Original(found)({"type": "http"}, receive, send))
        sending = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert sum(lengths) == 4 * storage.CHUNK
    assert checking < 1.5 * storage.CHUNK, checking
    assert sending < 1.5 * storage.CHUNK, sending


@pytest.mark.parametrize("leaving", [1, 2])
def test_a_client_gone_while_a_piece_is_read_is_sent_nothing_more(
    user: User,
    stash: Callable[..., storage.Stored],
    store: Path,
    engine: Engine,
    app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
    leaving: int,
) -> None:
    """The client goes while the first piece (before the reply began) or the second is read: a read in a worker
    thread ends whatever is cancelled meanwhile (as here, shielded), and what it read is not sent; nothing more is
    read; the file is closed."""
    stored = stash(user.account, secrets.token_bytes(3 * storage.CHUNK), "application/octet-stream")
    found = opened(engine, app, user.account, stored)
    kept = str(path_of(store, user.account, stored))
    reads = 0
    sent: list[tuple[bool, MutableMapping[str, Any]]] = []  # each message, and whether the client had gone by then

    async def run() -> None:
        reading, gone = asyncio.Event(), asyncio.Event()

        async def in_a_thread(read: Callable[..., Any], *args: Any) -> Any:
            nonlocal reads
            if read is not os.read:  # a step of the check (storage.checked), before the reply began
                return read(*args)
            reads += 1
            if reads == leaving:
                reading.set()
                with anyio.CancelScope(shield=True):  # a thread's read is not stopped by a cancel
                    await gone.wait()
            return read(*args)

        async def send(message: MutableMapping[str, Any]) -> None:
            sent.append((gone.is_set(), message))

        async def receive() -> MutableMapping[str, Any]:
            await reading.wait()
            gone.set()
            return {"type": "http.disconnect"}

        monkeypatch.setattr(assets, "run_in_threadpool", in_a_thread)
        await assets.Original(found)({"type": "http"}, receive, send)

    asyncio.run(run())
    assert [(after, message["type"]) for after, message in sent] == [
        (False, "http.response.start"),
        (False, "http.response.body"),
    ][: 2 * (leaving - 1)]
    assert reads == leaving
    assert held(found.fd) != kept


def asgi_get(user: User, stored: storage.Stored) -> dict[str, Any]:
    """The scope of getAsset's request for the original, with an access token, as a server gives it (ASGI 2.3)."""
    authorization = user.token(["resource:read"])["Authorization"]
    path = f"/api/v1/assets/{stored.id}"
    return {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1", "method": "GET",
        "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
        "headers": [(b"host", b"testserver"), (b"authorization", authorization.encode())],
        "client": ("127.0.0.1", 50000), "server": ("testserver", 80),
    }  # fmt: skip


class Reads:
    """os.read, counted and stepped in on for one file (by its inode): the n-th read of it, and those after, call
    `on`, which may wait, raise, or let the read be."""

    def __init__(self, path: Path, on: Callable[[int], None]) -> None:
        self.inode, self.on, self.count, self.real = path.stat().st_ino, on, 0, os.read

    def __call__(self, fd: int, n: int) -> bytes:
        if os.fstat(fd).st_ino == self.inode:
            self.count += 1
            self.on(self.count)
        return self.real(fd, n)


def unreadable_in(error: BaseException) -> bool:
    """Whether the error is the read's EIO, or a group (a task group's) that holds it."""
    if isinstance(error, BaseExceptionGroup):
        return any(unreadable_in(inner) for inner in error.exceptions)
    return isinstance(error, OSError) and error.errno == 5


@pytest.mark.parametrize("unreadable", ["the first piece", "the second piece"])
def test_a_piece_that_cannot_be_read_is_the_operation_s_error_before_the_reply_begins_and_ends_it_short_after(
    user: User,
    stash: Callable[..., storage.Stored],
    store: Path,
    app: FastAPI,
    contract: Contract,
    monkeypatch: pytest.MonkeyPatch,
    unreadable: str,
) -> None:
    """The file checked whole, then a piece cannot be read (EIO): the first piece is read before the reply begins, so
    that is 503 unavailable, not a 200 with nothing after it; once a piece has been sent the status is given, and the
    reply ends short of its Content-Length (no last message), the error raised for the server to drop the connection."""
    data = secrets.token_bytes(2 * storage.CHUNK)
    stored = stash(user.account, data, "application/octet-stream")
    scope = asgi_get(user, stored)
    failing = 4 if unreadable == "the first piece" else 5  # the check reads both pieces and finds nothing past them

    def on(count: int) -> None:
        if count == failing:
            raise OSError(5, "Input/output error")

    sent: list[MutableMapping[str, Any]] = []

    async def run() -> None:
        asked = 0

        async def send(message: MutableMapping[str, Any]) -> None:
            sent.append(message)

        async def receive() -> MutableMapping[str, Any]:
            nonlocal asked
            asked += 1
            if asked == 1:
                return {"type": "http.request", "body": b"", "more_body": False}
            await asyncio.Event().wait()  # the client stays
            raise AssertionError("never")

        await app(scope, receive, send)

    monkeypatch.setattr(os, "read", Reads(path_of(store, user.account, stored), on))
    if unreadable == "the first piece":
        asyncio.run(run())
        start, body = sent
        assert start["status"] == 503
        error = json.loads(body["body"])
        contract.validator(contract.schema("Error")).validate(error)
        assert error["error"]["code"] == "unavailable"
        assert (b"cache-control", b"private, no-store") in start["headers"]
        assert not body.get("more_body", False)
    else:
        with pytest.raises(BaseException) as raised:  # the server's to handle: it drops the connection
            asyncio.run(run())
        assert unreadable_in(raised.value), raised.value
        start, body = sent
        assert start["status"] == 200
        assert (body["body"], body["more_body"]) == (data[: storage.CHUNK], True)


def test_a_client_gone_while_the_original_is_checked_stops_the_check_and_holds_no_database_connection(
    user: User, stash: Callable[..., storage.Stored], store: Path, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check is the reply's, which listens for the client from its start: one gone while the second piece is read
    for it stops the check there (nothing more read, nothing sent, the file closed); the request's transaction ended
    before the check began (no connection of the application's pool held meanwhile)."""
    stored = stash(user.account, secrets.token_bytes(4 * storage.CHUNK), "application/octet-stream")
    scope = asgi_get(user, stored)
    reading, gone = threading.Event(), threading.Event()
    held: list[int] = []

    def on(count: int) -> None:
        if count == 2:  # in a worker thread: waits for the client to have gone (or long enough to fail)
            held.append(app.state.engine.pool.checkedout())
            reading.set()
            gone.wait(10)

    sent: list[MutableMapping[str, Any]] = []

    async def run() -> None:
        asked = 0

        async def send(message: MutableMapping[str, Any]) -> None:
            sent.append(message)

        async def receive() -> MutableMapping[str, Any]:
            nonlocal asked
            asked += 1
            if asked == 1:
                return {"type": "http.request", "body": b"", "more_body": False}
            while not reading.is_set():
                await asyncio.sleep(0.01)
            gone.set()
            return {"type": "http.disconnect"}

        await app(scope, receive, send)

    reads = Reads(path_of(store, user.account, stored), on)
    monkeypatch.setattr(os, "read", reads)
    before = open_files()
    asyncio.run(run())
    assert gone.is_set()
    assert reads.count == 2  # of five: four pieces and the read that finds nothing past them
    assert sent == []
    assert held == [0]
    assert open_files() == before


def test_a_first_piece_read_short_is_followed_by_the_rest(
    user: User, stash: Callable[..., storage.Stored], store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A read may give fewer bytes than asked without the file having ended: the first piece read short (64 bytes) is
    sent, and the rest after it, whole."""
    data = secrets.token_bytes(2 * storage.CHUNK)
    stored = stash(user.account, data, "application/octet-stream")
    inode, real = path_of(store, user.account, stored).stat().st_ino, os.read
    reads = 0

    def read(fd: int, n: int) -> bytes:
        nonlocal reads
        if os.fstat(fd).st_ino != inode:
            return real(fd, n)
        reads += 1
        return real(fd, 64 if reads == 4 else n)  # the check reads both pieces and finds nothing past them

    monkeypatch.setattr(os, "read", read)
    response = get(user.page, stored.id)
    assert reads == 6  # the first piece's 64 bytes, then a piece, then what is left
    assert response.status_code == 200
    assert response.content == data


def test_an_original_of_another_size_is_found_so_before_any_of_it_is_read_and_with_no_database_connection_held(
    user: User,
    stash: Callable[..., storage.Stored],
    store: Path,
    app: FastAPI,
    contract: Contract,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its size is the check's first step, so it too is made once the request's transaction has ended: a file a byte
    longer than the artifact is corrupt (500) with none of it read, and no connection of the application's pool was
    held when its size was looked at."""
    data = secrets.token_bytes(storage.CHUNK)
    stored = stash(user.account, data, "application/octet-stream")
    path = path_of(store, user.account, stored)
    path.write_bytes(data + b"\0")
    inode, real_fstat, real_read = path.stat().st_ino, os.fstat, os.read
    looked: list[int] = []  # the connections held at each look at the file
    reads = 0

    def fstat(fd: int) -> os.stat_result:
        found = real_fstat(fd)
        if found.st_ino == inode:
            looked.append(app.state.engine.pool.checkedout())
        return found

    def read(fd: int, n: int) -> bytes:
        nonlocal reads
        reads += real_fstat(fd).st_ino == inode
        return real_read(fd, n)

    monkeypatch.setattr(os, "fstat", fstat)
    monkeypatch.setattr(os, "read", read)
    response = get(user.page, stored.id)
    assert response.status_code == 500
    assert contract.check("getAsset", response)["error"]["code"] == "internal_error"
    assert reads == 0
    assert looked[0] == 1  # opened in the request's transaction: a regular file
    assert looked[-1] == 0  # its size, once that transaction had ended


def test_a_client_gone_while_the_size_is_looked_at_has_none_of_the_original_read(
    user: User, stash: Callable[..., storage.Stored], store: Path, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The client goes while the check looks at the file's size (its own step, in a worker thread): the size found
    right, nothing of the file is read after it, nothing is sent, the file is closed."""
    stored = stash(user.account, secrets.token_bytes(2 * storage.CHUNK), "application/octet-stream")
    scope = asgi_get(user, stored)
    path = path_of(store, user.account, stored)
    inode, real_fstat, real_read = path.stat().st_ino, os.fstat, os.read
    looking, gone = threading.Event(), threading.Event()
    looks, reads = 0, 0

    def fstat(fd: int) -> os.stat_result:
        nonlocal looks
        found = real_fstat(fd)
        if found.st_ino == inode:
            looks += 1
            if looks == 2:  # the check's (the first is the route's, opening it): waits for the client to have gone
                looking.set()
                gone.wait(10)
        return found

    def read(fd: int, n: int) -> bytes:
        nonlocal reads
        reads += real_fstat(fd).st_ino == inode
        return real_read(fd, n)

    sent: list[MutableMapping[str, Any]] = []

    async def run() -> None:
        asked = 0

        async def send(message: MutableMapping[str, Any]) -> None:
            sent.append(message)

        async def receive() -> MutableMapping[str, Any]:
            nonlocal asked
            asked += 1
            if asked == 1:
                return {"type": "http.request", "body": b"", "more_body": False}
            while not looking.is_set():
                await asyncio.sleep(0.01)
            gone.set()
            return {"type": "http.disconnect"}

        await app(scope, receive, send)

    monkeypatch.setattr(os, "fstat", fstat)
    monkeypatch.setattr(os, "read", read)
    before = open_files()
    asyncio.run(run())
    assert gone.is_set()
    assert (looks, reads) == (2, 0)
    assert sent == []
    assert open_files() == before


@pytest.mark.parametrize("failing", [2, 4], ids=["while it is checked", "while its first piece is read"])
def test_a_client_gone_while_a_read_fails_is_sent_no_error(
    user: User,
    stash: Callable[..., storage.Stored],
    store: Path,
    app: FastAPI,
    monkeypatch: pytest.MonkeyPatch,
    failing: int,
) -> None:
    """The client goes while a read before the reply began is under way, and the read then fails (EIO): what the
    failure would have said (503) is not sent; nothing is; the file is closed."""
    stored = stash(user.account, secrets.token_bytes(2 * storage.CHUNK), "application/octet-stream")
    scope = asgi_get(user, stored)
    reading, gone = threading.Event(), threading.Event()

    def on(count: int) -> None:
        if count == failing:  # in a worker thread: waits for the client to have gone (or long enough to fail)
            reading.set()
            gone.wait(10)
            raise OSError(5, "Input/output error")

    sent: list[MutableMapping[str, Any]] = []

    async def run() -> None:
        asked = 0

        async def send(message: MutableMapping[str, Any]) -> None:
            sent.append(message)

        async def receive() -> MutableMapping[str, Any]:
            nonlocal asked
            asked += 1
            if asked == 1:
                return {"type": "http.request", "body": b"", "more_body": False}
            while not reading.is_set():
                await asyncio.sleep(0.01)
            gone.set()
            return {"type": "http.disconnect"}

        await app(scope, receive, send)

    reads = Reads(path_of(store, user.account, stored), on)
    monkeypatch.setattr(os, "read", reads)
    before = open_files()
    asyncio.run(run())
    assert gone.is_set()
    assert reads.count == failing
    assert sent == []
    assert open_files() == before


def test_a_slow_client_has_one_piece_in_memory_through_the_whole_application(
    user: User, stash: Callable[..., storage.Stored], app: FastAPI
) -> None:
    """The reply as a server takes it from the application whole (create_app: every middleware), the client slow to
    take the first piece: nothing reads the next one ahead meanwhile (what Python holds grows by less than half a
    piece while the first one waits, tracemalloc's peak)."""
    stored = stash(user.account, secrets.token_bytes(4 * storage.CHUNK), "application/octet-stream")
    scope = asgi_get(user, stored)
    grew: list[int] = []
    lengths: list[int] = []

    async def run() -> None:
        asked = 0

        async def send(message: MutableMapping[str, Any]) -> None:
            if message["type"] != "http.response.body":
                assert message["status"] == 200
                return
            lengths.append(len(message["body"]))
            if len(lengths) == 1:  # the first piece, taken slowly: whatever else runs, runs meanwhile
                before = tracemalloc.get_traced_memory()[0]
                tracemalloc.reset_peak()
                await asyncio.sleep(0.5)
                grew.append(tracemalloc.get_traced_memory()[1] - before)

        async def receive() -> MutableMapping[str, Any]:
            nonlocal asked
            asked += 1
            if asked == 1:
                return {"type": "http.request", "body": b"", "more_body": False}
            await asyncio.Event().wait()  # the client stays
            raise AssertionError("never")

        await app(scope, receive, send)

    tracemalloc.start()
    try:
        asyncio.run(run())
    finally:
        tracemalloc.stop()
    assert sum(lengths) == 4 * storage.CHUNK
    assert grew and grew[0] < storage.CHUNK // 2, grew


def test_the_proxy_does_not_compress_originals() -> None:
    """The deployment's Caddy compresses replies (encode) but not getAsset's: compressed on the fly, a reply loses its
    Content-Length, the original's size in bytes (ADR-051 point 3)."""
    caddy = (ROOT / "ops/Caddyfile").read_text(encoding="utf-8")
    encodes = [line.split() for line in caddy.splitlines() if line.strip().startswith("encode")]
    assert encodes == [["encode", "@compressible", "zstd", "gzip"]]
    assert "\t@compressible not path /api/v1/assets/*\n" in caddy
