"""uploadAsset (T033, ADR-083 point 1) against the live database and an object store in the test's own directory: each
kind of file is taken by its bytes, whatever its name and declared type say, and kept staged; anything else is 415;
the limits are 413 without the rest being read; a body that is not the form is 422 with the field at fault; the same
bytes are the same file, its first upload's name and type kept; the body is parsed with no temporary file written; a
credential revoked while the body came writes nothing."""

import asyncio
import hashlib
import io
import json
import tempfile
import uuid
import zipfile
from collections.abc import Callable, Iterator, MutableMapping
from pathlib import Path
from typing import Any

import compound_files
import pytest
from conftest import Account, Contract, LiveDatabase, browser, writes
from fastapi import FastAPI
from sqlalchemy import text
from test_assets_api import User

from app import storage, uploads
from app.config import AppConfig
from app.db import WORKSPACE_SETTING
from app.main import create_app

PATH = "/api/v1/assets"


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
def user(app: FastAPI, make_account: Callable[..., Account]) -> User:
    return User(app, make_account())


TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
WORD_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"


def package(main: str, content_type: str) -> bytes:
    """An Office package (a ZIP) whose [Content_Types].xml names its main part and that part's type."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            f'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="{TYPES}">'
            f'<Override PartName="/{main}" ContentType="{content_type}"/></Types>',
        )
        archive.writestr(main, "<document/>")
    return buffer.getvalue()


def docx() -> bytes:
    return package("word/document.xml", WORD_MAIN)


def upload(user: User, data: bytes, filename: str = "file.bin", declared: str = "application/octet-stream",
           purpose: str = "upload", headers: dict[str, str] | None = None) -> Any:  # fmt: skip
    return user.page.post(
        PATH,
        files={"file": (filename, data, declared)},
        data={"purpose": purpose},
        headers=writes(user.csrf) if headers is None else headers,
    )


def kept(live_db: LiveDatabase, account: Account) -> list[tuple[Any, ...]]:
    with live_db.admin() as su:
        return su.execute(
            "SELECT id, state, media_type, original_filename, size_bytes FROM artifacts WHERE workspace_id = %s",
            (account.workspace_id,),
        ).fetchall()


LONG_COMMENT_PAGE = b"<!-- " + b"(c) a notice before the page " * 60 + b"-->\n<html><p>page</p></html>"


@pytest.mark.parametrize(
    ("data", "filename", "declared", "found"),
    [
        (b"%PDF-1.7\n1 0 obj", "scan.txt", "text/plain", uploads.PDF),  # a PDF named as text
        (docx(), "report.docx", "application/zip", uploads.DOCX),
        (compound_files.doc(), "old.doc", "application/msword", uploads.DOC),
        (b"<!DOCTYPE html><p>page</p>", "page.md", "text/markdown", uploads.HTML),
        (b"<!-- saved from the web -->\n<!DOCTYPE html><p>page</p>", "page.txt", "text/plain", uploads.HTML),  # R5-04
        (LONG_COMMENT_PAGE, "page.txt", "text/plain", uploads.HTML),  # its comment past the first 1024 bytes
        ("# 标题\n\n正文".encode(), "C:\\notes\\笔记.md", "application/pdf", uploads.MARKDOWN),
        (b"plain words", "words.txt", "image/png", uploads.TEXT),
    ],
)
def test_each_kind_is_taken_by_its_bytes_and_kept_staged(
    user: User, live_db: LiveDatabase, store: Path, contract: Contract, data: bytes, filename: str, declared: str,
    found: str,
) -> None:  # fmt: skip
    response = upload(user, data, filename, declared)
    assert response.status_code == 201, response.text
    asset = contract.check("uploadAsset", response)
    assert (asset["size_bytes"], asset["media_type"], asset["purpose"]) == (len(data), found, "upload")
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    assert kept(live_db, user.account) == [(uuid_of(asset), "staged", found, name, len(data))]
    assert [p.read_bytes() for p in store.rglob("*") if p.is_file()] == [data]


def uuid_of(asset: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(asset["id"])


@pytest.mark.parametrize(
    "data",
    [b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR", b"\x7fELF\x02\x01\x01\0", b"MZ\x90\0\x03\0\0\0", b"text\0with a NUL",
     b"\xc3\x28 not UTF-8",
     package("word/document.xml", "application/vnd.ms-word.document.macroEnabled.main+xml"),  # a .docm
     package("xl/workbook.xml", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"),
     compound_files.compound([("Workbook", compound_files.STREAM)]),  # old Excel
     compound_files.compound([("PowerPoint Document", compound_files.STREAM)]),  # old PowerPoint
     compound_files.OLE2 + b"\0" * 504],  # a compound file's signature, no directory behind it
)  # fmt: skip
def test_bytes_of_no_kind_taken_are_unsupported_whatever_the_name_says(
    user: User, live_db: LiveDatabase, contract: Contract, data: bytes
) -> None:
    response = upload(user, data, "report.pdf", "application/pdf")
    assert response.status_code == 415
    assert contract.check("uploadAsset", response)["error"]["code"] == "unsupported_media_type"
    assert kept(live_db, user.account) == []


PAGE = b"<!doctype html><html><body><p>captured</p></body></html>"


def test_a_captured_page_is_taken_as_html_and_kept_staged(
    user: User, live_db: LiveDatabase, store: Path, contract: Contract
) -> None:
    """ADR-084 point 1: purpose capture takes HTML; the answer says capture, the file is staged as any upload is, and
    the same bytes uploaded for either purpose are the same file."""
    response = upload(user, PAGE, "page.html", "text/html", purpose="capture")
    assert response.status_code == 201, response.text
    asset = contract.check("uploadAsset", response)
    assert (asset["size_bytes"], asset["media_type"], asset["purpose"]) == (len(PAGE), uploads.HTML, "capture")
    assert kept(live_db, user.account) == [(uuid_of(asset), "staged", uploads.HTML, "page.html", len(PAGE))]
    again = contract.check("uploadAsset", upload(user, PAGE, "other.html", purpose="upload"))
    assert (again["id"], again["purpose"]) == (asset["id"], "upload")
    assert [p.read_bytes() for p in store.rglob("*") if p.is_file()] == [PAGE]


@pytest.mark.parametrize(
    ("data", "filename"),
    [(b"%PDF-1.7\n1 0 obj", "page.html"), (b"plain words", "page.txt"), (b"# title", "page.md"), (docx(), "page.html"),
     (b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR", "page.html")],
    ids=["pdf", "plain text", "markdown", "docx", "png"],
)  # fmt: skip
def test_a_capture_of_anything_but_html_is_unsupported_and_stores_nothing(
    user: User, live_db: LiveDatabase, store: Path, contract: Contract, data: bytes, filename: str
) -> None:
    response = upload(user, data, filename, "text/html", purpose="capture")
    assert response.status_code == 415
    assert contract.check("uploadAsset", response)["error"]["code"] == "unsupported_media_type"
    assert kept(live_db, user.account) == []
    assert [p for p in store.rglob("*") if p.is_file()] == []


SVG = b'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
NOTICED = b"<!-- " + b"(c) a notice before the image " * 60 + b"-->\n" + SVG  # its root past the first 1024 bytes


@pytest.mark.parametrize("data", [SVG, NOTICED], ids=["svg", "svg after a long comment"])
@pytest.mark.parametrize(
    ("filename", "declared"),
    [("drawing.svg", "image/svg+xml"), ("notes.txt", "text/plain"), ("notes.md", "text/markdown")],
)
def test_an_svg_image_is_unsupported_whatever_its_name_and_declared_type(
    user: User, live_db: LiveDatabase, store: Path, contract: Contract, filename: str, declared: str, data: bytes
) -> None:
    """ADR-083 (R3-06, R4-06): an SVG is an image, T048's, however long its prolog; uploaded as text it would be saved
    and shown as text."""
    response = upload(user, data, filename, declared)
    assert response.status_code == 415
    assert contract.check("uploadAsset", response)["error"]["code"] == "unsupported_media_type"
    assert kept(live_db, user.account) == []
    assert [p for p in store.rglob("*") if p.is_file()] == []


def test_a_capture_of_bytes_first_uploaded_as_plain_text_is_unsupported_the_file_as_it_was(
    user: User, live_db: LiveDatabase, contract: Contract
) -> None:
    """The purpose is not kept and the first upload's type stays (ADR-083 point 1): bytes first taken as plain text are
    no captured page, though named .html now (ADR-084 point 1)."""
    words = b"just words, no markup"
    first = contract.check("uploadAsset", upload(user, words, "words.txt"))
    assert first["media_type"] == uploads.TEXT
    response = upload(user, words, "page.html", "text/html", purpose="capture")
    assert response.status_code == 415
    assert contract.check("uploadAsset", response)["error"]["code"] == "unsupported_media_type"
    assert kept(live_db, user.account) == [(uuid_of(first), "staged", uploads.TEXT, "words.txt", len(words))]


def test_bytes_kept_as_plain_text_and_gone_from_the_store_are_no_capture_and_not_written_back(
    user: User, store: Path, live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-084 point 1 (R1-08): the type the same bytes have already is looked at under their row's lock, before the
    store is written or mended, so a capture refused for it writes nothing: their file, gone from the store, stays
    gone."""
    words = b"just words, no markup, kept as text"
    first = contract.check("uploadAsset", upload(user, words, "words.txt"))
    path = store / storage.object_key(user.account.workspace_id, hashlib.sha256(words).hexdigest())
    path.unlink()
    response = upload(user, words, "page.html", "text/html", purpose="capture")
    assert response.status_code == 415
    assert contract.check("uploadAsset", response)["error"]["code"] == "unsupported_media_type"
    assert not path.exists()
    assert kept(live_db, user.account) == [(uuid_of(first), "staged", uploads.TEXT, "words.txt", len(words))]
    assert upload(user, words, "again.txt").status_code == 201  # control: an upload of them mends the store
    assert path.read_bytes() == words


def test_bytes_kept_as_plain_text_then_deleted_are_staged_again_as_the_captured_page(
    user: User, live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-084 point 1 (R1-08): the type looked at first is that of bytes staged or available; deleted ones are staged
    again with this upload's type and name (ADR-083 point 1), a page now."""
    words = b"just words, no markup, kept as text, then deleted"
    first = contract.check("uploadAsset", upload(user, words, "words.txt"))
    with live_db.admin() as su:
        su.execute("UPDATE artifacts SET state = 'deleted', deleted_at = now() WHERE id = %s", (uuid_of(first),))
    again = contract.check("uploadAsset", upload(user, words, "page.html", "text/html", purpose="capture"))
    assert (again["id"], again["media_type"], again["purpose"]) == (first["id"], uploads.HTML, "capture")
    assert kept(live_db, user.account) == [(uuid_of(first), "staged", uploads.HTML, "page.html", len(words))]


def test_bytes_a_fetch_kept_and_gone_from_the_store_are_no_upload_and_not_written_back(
    user: User, app: FastAPI, store: Path, live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-083 point 1 as ADR-084 point 1 has it (R1-08): bytes kept as a kind no save takes (a fetched page's WARC)
    are refused before the store is written: their file, gone from it, stays gone."""
    warc = b"WARC/1.1\r\nWARC-Type: response\r\nContent-Length: 3\r\n\r\nok!\r\n\r\n"
    ws = user.account.workspace_id
    with app.state.engine.begin() as conn:
        conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})
        kept_page = storage.put(conn, app.state.config, ws, warc, "application/warc")
    path = store / storage.object_key(ws, kept_page.sha256)
    path.unlink()
    response = upload(user, warc, "page.warc.txt", "text/plain")
    assert response.status_code == 415
    assert contract.check("uploadAsset", response)["error"]["code"] == "unsupported_media_type"
    assert not path.exists()
    assert kept(live_db, user.account) == [(kept_page.id, "available", "application/warc", None, len(warc))]


def test_a_token_needs_ingest_write_a_session_its_csrf_token_and_no_credential_is_unauthenticated(
    user: User, app: FastAPI, contract: Contract
) -> None:
    refused = upload(user, b"words", headers=user.token(["resource:read"]))
    assert refused.status_code == 403
    assert contract.check("uploadAsset", refused)["error"]["code"] == "insufficient_scope"
    assert upload(user, b"words", headers=user.token(["ingest:write"])).status_code == 201
    no_csrf = upload(user, b"words", headers={"Origin": writes(user.csrf)["Origin"]})
    assert (no_csrf.status_code, no_csrf.json()["error"]["code"]) == (403, "csrf_failed")
    stranger = browser(app).post(PATH, files={"file": ("a.txt", b"words", "text/plain")}, data={"purpose": "upload"})
    assert stranger.status_code == 401
    assert contract.check("uploadAsset", stranger)["error"]["code"] == "unauthenticated"


@pytest.mark.parametrize(
    ("body", "content_type", "field"),
    [
        (b'{"file": "x"}', "application/json", "body"),
        (b"--b\r\nContent-Disposition: form-data; name=\"purpose\"\r\n\r\nupload\r\n--b--\r\n",
         "multipart/form-data; boundary=b", "body.file"),
        (b"--b\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a\"\r\n\r\n\r\n--b\r\n"
         b"Content-Disposition: form-data; name=\"purpose\"\r\n\r\nupload\r\n--b--\r\n",
         "multipart/form-data; boundary=b", "body.file"),  # an empty file
        (b"--b\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a\"\r\n\r\nx\r\n--b\r\n"
         b"Content-Disposition: form-data; name=\"purpose\"\r\n\r\ngenerated\r\n--b--\r\n",
         "multipart/form-data; boundary=b", "body.purpose"),  # no task uploads generated content (ADR-084 point 1)
        (b"--b\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a\"\r\n\r\nx\r\n--b\r\n"
         b"Content-Disposition: form-data; name=\"note\"\r\n\r\nhi\r\n--b--\r\n",
         "multipart/form-data; boundary=b", "body"),
    ],
)  # fmt: skip
def test_a_body_that_is_not_the_form_is_invalid_naming_its_field(
    user: User, live_db: LiveDatabase, contract: Contract, body: bytes, content_type: str, field: str
) -> None:
    response = user.page.post(PATH, content=body, headers={**writes(user.csrf), "Content-Type": content_type})
    assert response.status_code == 422
    error = contract.check("uploadAsset", response)["error"]
    assert (error["code"], error["details"]["fields"]) == ("invalid_request", [field])
    assert kept(live_db, user.account) == []


@pytest.mark.parametrize("purpose", ["generated", "other"])
def test_a_purpose_other_than_upload_or_capture_is_invalid_and_not_offered_by_the_contract(
    user: User, live_db: LiveDatabase, contract: Contract, purpose: str
) -> None:
    """ADR-083 point 1 (R5-05), ADR-084 point 1: upload and capture are taken, and the request's schema lists them
    alone: a client made from the contract offers no purpose that is always refused."""
    _, _, operation = contract.operations["uploadAsset"]
    form = operation["requestBody"]["content"]["multipart/form-data"]["schema"]
    offered = contract.validator(form["properties"]["purpose"])
    assert [offered.is_valid(taken) for taken in ("upload", "capture", purpose)] == [True, True, False]
    response = upload(user, b"words", "a.txt", "text/plain", purpose=purpose)
    assert response.status_code == 422
    error = contract.check("uploadAsset", response)["error"]
    assert (error["code"], error["details"]["fields"]) == ("invalid_request", ["body.purpose"])
    assert kept(live_db, user.account) == []


def test_a_file_at_its_limit_is_taken_and_one_byte_more_is_too_large(
    user: User, live_db: LiveDatabase, contract: Contract
) -> None:
    taken = upload(user, b"a" * uploads.FILE_MAX_BYTES, "big.txt")
    assert taken.status_code == 201
    refused = upload(user, b"b" * (uploads.FILE_MAX_BYTES + 1), "big.txt")
    assert refused.status_code == 413
    error = contract.check("uploadAsset", refused)["error"]
    assert (error["code"], error["details"]) == ("payload_too_large", {"limit": "file_max_bytes"})
    assert [row[4] for row in kept(live_db, user.account)] == [uploads.FILE_MAX_BYTES]


def asgi(
    user: User, app: FastAPI, chunks: list[bytes], declared: int | None, ended: bool = True
) -> tuple[list[Any], int]:
    """The request sent straight to the application with an access token, its body in the given chunks, then (`ended`
    false) the client gone; the messages sent back, and how many times it asked for the body."""
    token = user.token(["ingest:write"])["Authorization"].encode()
    form = b"multipart/form-data; boundary=b"
    headers = [(b"host", b"testserver"), (b"content-type", form), (b"authorization", token)]
    if declared is not None:
        headers.append((b"content-length", str(declared).encode()))
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1", "method": "POST",
        "scheme": "http", "path": PATH, "raw_path": PATH.encode(), "query_string": b"", "root_path": "",
        "headers": headers, "client": ("127.0.0.1", 50000), "server": ("testserver", 80),
    }  # fmt: skip
    sent: list[MutableMapping[str, Any]] = []
    asked = 0

    async def receive() -> MutableMapping[str, Any]:
        nonlocal asked
        asked += 1
        if asked > len(chunks):
            return {"type": "http.disconnect"}
        return {"type": "http.request", "body": chunks[asked - 1], "more_body": asked < len(chunks) or not ended}

    async def send(message: MutableMapping[str, Any]) -> None:
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    return sent, asked


def answer(sent: list[Any]) -> tuple[int, Any]:
    return sent[0]["status"], json.loads(b"".join(m.get("body", b"") for m in sent[1:]))


def test_a_body_declared_past_its_limit_is_too_large_with_none_of_it_read(user: User, app: FastAPI) -> None:
    sent, asked = asgi(user, app, [b"x" * 1024] * 3, declared=uploads.BODY_MAX_BYTES + 1)
    assert asked == 0
    status, body = answer(sent)
    assert (status, body["error"]["details"]) == (413, {"limit": "file_max_bytes"})


def test_a_body_that_goes_past_its_limit_as_it_comes_is_too_large_the_rest_not_read(user: User, app: FastAPI) -> None:
    piece = 1024 * 1024
    head = b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\n'
    chunks = [head] + [b"a" * piece] * 40  # 40 MiB on its way, no length declared
    sent, asked = asgi(user, app, chunks, declared=None)
    assert answer(sent)[0] == 413
    assert asked == 1 + uploads.FILE_MAX_BYTES // piece + 1  # the piece that went past is the last one asked for


def test_a_client_gone_before_the_body_ended_stores_nothing(user: User, app: FastAPI, live_db: LiveDatabase) -> None:
    head = b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\nsome words'
    sent, _ = asgi(user, app, [head], declared=None, ended=False)
    assert answer(sent)[0] == 422
    assert kept(live_db, user.account) == []


def test_the_same_bytes_uploaded_again_are_the_same_file_its_first_name_and_type_kept(
    user: User, live_db: LiveDatabase
) -> None:
    """ADR-083 point 1 (R1-08): an id an upload was given keeps what it was given it for; another tab's upload of the
    same bytes under another name gets the same id and changes nothing of it."""
    first = upload(user, b"# the same", "first.md").json()
    second = upload(user, b"# the same", "second.txt").json()
    assert second == first
    assert first["media_type"] == uploads.MARKDOWN
    assert kept(live_db, user.account) == [(uuid_of(first), "staged", uploads.MARKDOWN, "first.md", 10)]


def test_the_bytes_of_a_fetched_page_s_original_sent_back_are_unsupported_the_row_as_it_was(
    user: User, app: FastAPI, live_db: LiveDatabase, store: Path, contract: Contract
) -> None:
    """ADR-083 point 1 (R2-08): a page's WARC the fetch kept, downloaded and uploaded again, is UTF-8 text with no NUL,
    so its bytes alone would pass as plain text; they are that WARC's already, a kind no save takes: 415, not an id a
    save would refuse. The row is as the fetch left it."""
    warc = b"WARC/1.1\r\nWARC-Type: response\r\nContent-Length: 2\r\n\r\nok\r\n\r\n"
    ws = user.account.workspace_id
    with app.state.engine.begin() as conn:
        conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})
        kept_page = storage.put(conn, app.state.config, ws, warc, "application/warc")
    response = upload(user, warc, "page.warc.txt", "text/plain")
    assert response.status_code == 415
    assert contract.check("uploadAsset", response)["error"]["code"] == "unsupported_media_type"
    assert kept(live_db, user.account) == [(kept_page.id, "available", "application/warc", None, len(warc))]
    assert upload(user, b"plain words", "words.txt").status_code == 201  # an upload of text is taken as before


def test_quarantined_bytes_are_refused(user: User, live_db: LiveDatabase, contract: Contract) -> None:
    asset = upload(user, b"flagged words").json()
    with live_db.admin() as su:
        su.execute("UPDATE artifacts SET state = 'quarantined' WHERE id = %s", (uuid_of(asset),))
    refused = upload(user, b"flagged words")
    assert refused.status_code == 409
    assert contract.check("uploadAsset", refused)["error"]["code"] == "invalid_state"


def test_no_object_store_is_unavailable(
    live_config: AppConfig, make_account: Callable[..., Account], contract: Contract
) -> None:
    unstored = create_app(live_config.model_copy(update={"object_store_path": None}))
    try:
        response = upload(User(unstored, make_account()), b"words")
    finally:
        unstored.state.engine.dispose()
    assert response.status_code == 503
    assert contract.check("uploadAsset", response)["error"]["code"] == "unavailable"


def test_the_body_is_parsed_with_no_temporary_file(user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(*_: Any, **__: Any) -> Any:
        raise AssertionError("a temporary file")

    for name in ("SpooledTemporaryFile", "TemporaryFile", "NamedTemporaryFile", "mkstemp", "mkdtemp"):
        monkeypatch.setattr(tempfile, name, refused)
    assert upload(user, b"%PDF-1.4 " + b"x" * (2 * 1024 * 1024), "big.pdf").status_code == 201


def test_a_token_revoked_while_the_body_came_writes_nothing(user: User, app: FastAPI, live_db: LiveDatabase) -> None:
    """Authenticated before the body was read, the credential is found still valid before anything is stored."""
    head = b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\nwords\r\n'
    tail = b'--b\r\nContent-Disposition: form-data; name="purpose"\r\n\r\nupload\r\n--b--\r\n'

    class Revoking(list[bytes]):
        def __getitem__(self, at: Any) -> Any:
            if at == 1:  # the body half sent: the token revoked meanwhile
                with live_db.admin() as su:
                    su.execute("UPDATE api_tokens SET revoked_at = now() WHERE workspace_id = %s",
                               (user.account.workspace_id,))  # fmt: skip
            return super().__getitem__(at)

    sent, _ = asgi(user, app, Revoking([head, tail]), declared=None)
    assert answer(sent)[0] == 401
    assert kept(live_db, user.account) == []


def test_no_database_connection_is_held_while_the_body_comes(user: User, app: FastAPI) -> None:
    """Authenticated in a transaction of its own that has ended before the body is asked for."""
    head = b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\nwords\r\n'
    tail = b'--b\r\nContent-Disposition: form-data; name="purpose"\r\n\r\nupload\r\n--b--\r\n'
    held: list[int] = []

    class Watched(list[bytes]):
        def __getitem__(self, at: Any) -> Any:
            held.append(app.state.engine.pool.checkedout())
            return super().__getitem__(at)

    sent, _ = asgi(user, app, Watched([head, tail]), declared=None)
    assert answer(sent)[0] == 201
    assert held == [0, 0]
