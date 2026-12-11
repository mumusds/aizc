"""createIngestion, getIngestion and cancelIngestion (R001, R035, docs/07 section 2, docs/09 section 1): saving from the
command bar.

The fast path: the caller and its scope, the request checked, then one transaction writes the raw input (the
ingestion with its key and payload hash), its items and the first job, and answers 202 (docs/09 section 1). What
the items become is the worker's (app.pipeline).

- The same Idempotency-Key with the same body replays the first receipt; with another body it is 409, and nothing is
  written (app.idempotency). Two concurrent requests with one key: one creates, the other waits on the key's unique
  constraint and then replays or conflicts, so there is one ingestion and one first job.
- A short input_text (5 lines and 300 characters at most) holding a strong signal is refused with 422
  secret_in_plaintext before anything is written or queued, and the text goes into no log (docs/07, docs/32 section
  5; detect_secret is T037's, shared with the command bar).
- Files (asset_ids, uploads: T033, ADR-083 point 2) are checked with the rest, by the request whose creation holds the
  key (as cited resources are, below), before anything is written: each the workspace's own, staged or available, of a
  type an upload is (a fetched page's original is not), none twice, together at most batch_files_max_bytes; else 422
  naming body.asset_ids (and the limit, for the total). The save makes them available. A request of more items than
  a batch may hold (200, the text's links and the files together: docs/09 section 5, ADR-082, ADR-083 point 2) is
  422, its details naming the limit, before any other check of the files. Files that are link lists (link_extract
  other than none, or the command /开源 or /网页, whose files contracts/commands.json says are lists of links and
  which the command bar sends as its command, not as link_extract: a text file's lines as links, T049's) are 422
  naming body.asset_ids: not saved as notes meanwhile (R1-07, R2-02).

A capture (T005, ADR-084 point 2): source_url written with exactly one file, an HTML one (purpose capture), no
document named (hints.type_hint). Then
source_url must be one http(s) link, read whole (not split as the text's are, R2-07), with an identity
(pipeline.identity), else 422 naming body.source_url (_page); the save is one
item, the page at source_url, its file the page as captured; the text gives #tags only, as generated content's does,
its links neither items nor counted, its note hints.note alone. Its file is left staged: the first job makes it
available when the capture is used (app.pipeline). Whether a request is one is known once its file is read, with the
key held, so a request that may be one (_capturing) has its items counted there, when it is not.

Items: each link in the text is an item, in the order written, then each file, in the order of asset_ids; text with
no link and no file is one item. The text around the links is kept as the note of each, a file's too (docs/02 section
2.2, ADR-083 point 2).

Generated content (T015, ADR-039) is one item without a link, made into one article: what would split it, keep only
its address, name another type or bring assets is refused with 422 naming each field at fault, and its title and
Markdown go through the plaintext-secret rule as input_text does. The resources it cites must be the workspace's own
and no secret: checked once, after the idempotency decision, by the request whose creation holds the key, so a replay
gets its receipt whatever happened to them since, and a refusal rolls the whole creation back, the key with it.

previewIngestion (T003, ADR-082) takes the same request, checks it as createIngestion does and refuses what it
refuses, and writes nothing: it says what each item the save would make now is, new, merged into a resource there
already (existing), or merged into an earlier item's (repeated). A file's item is a document: existing when one of the
workspace's has that file as its source (ADR-083 point 2), repeated when an earlier item names the same file (R4-02).
"""

import hashlib
import json
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Request
from sqlalchemy import Connection, text
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import detect, idempotency, jobs, uploads
from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy, still_signed_in
from app.errors import ApiError, error_response
from app.extracting import EXTRACT, EXTRACT_KEY_HEAD, EXTRACT_KEY_TAIL
from app.links import links_in
from app.pipeline import (
    CONVERT,
    CONVERT_KEY_HEAD,
    FETCH,
    FETCH_BLOCKED,
    FETCH_KEY_HEAD,
    FETCH_KEY_TAIL,
    INGEST,
    ITEM_FAILED,
    captured_identities,
    convert_versions,
    first_job_id,
    first_job_key,
    identity,
    kind_of,
    state_of,
    title_of,
)

router = APIRouter()

CREATE = policy("createIngestion", scopes=("ingest:write",))
READ = policy("getIngestion", scopes=("jobs:read",))
CANCEL = policy("cancelIngestion", scopes=("ingest:write",))
PREVIEW = policy("previewIngestion", scopes=("ingest:write",))
DELETE_SCOPE = "resource:delete"  # a cancel by a caller that has it takes back what the save made (ADR-040)
LINKS_MAX = 200  # top-level links in one request (docs/09 section 5)
LINK_LISTS = frozenset({"open_source", "web"})  # the commands whose files are lists of links (contracts/commands.json)
REQUEST_BYTES_MAX = detect.LIMITS["request_text_max_bytes"]  # contracts/enums.json
PATH = "/api/v1/ingestions"
PREVIEW_PATH = f"{PATH}/preview"


def _check(body: schemas.IngestionRequest) -> list[str]:
    """The links of the request's items (none for text or generated content: one item without a link), or ApiError. A
    plaintext secret is looked for first, whatever else the request carries, so the caller learns to save it encrypted
    (docs/32 section 5; F10): in the text, and in generated content's title and Markdown, each on its own (ADR-039).

    First, that is, of the request as parsed: a body the model cannot parse (a field's type, length or pattern, U+0000
    among them, or nothing to save) was refused by its field before this, as for input_text since T001. Nothing is
    saved either way; the caller who fixes that field is then told of the secret."""
    given = body.model_fields_set
    text_in = body.input_text if "input_text" in given else ""
    generated = body.generated_content if "generated_content" in given else None
    for each in (text_in,) if generated is None else (text_in, generated.title, generated.markdown):
        found = detect.detect_secret(each)
        if found["short"] and found["strength"] == "strong":
            raise ApiError("secret_in_plaintext")
    if generated is not None:
        wrong = _not_one_article(body)
        if wrong:
            raise ApiError("invalid_request", "生成的内容只能存成一篇文章。", details={"fields": wrong})
        return []  # the text is kept as it came, its links no items of their own
    hints = body.hints
    if "subtype" in hints.model_fields_set and schemas.SUBTYPE_OF[hints.subtype] != hints.type_hint:
        # a subtype goes with its type (resources' CHECK), and needs it named (F03): a rule across two fields the
        # contract's schema does not write, so it comes after the secret, naming the subtype (ADR-039)
        raise ApiError("invalid_request", "子类型要与它的类型一起给出。", details={"fields": ["body.hints.subtype"]})
    files = len(body.asset_ids) if "asset_ids" in given else 0
    links = links_in(text_in, LINKS_MAX - files)  # stops looking at the first one past the batch (R4-04)
    if not _capturing(body):  # one that may be a capture is checked once its file's type is known (_page)
        _counted(links, files)
        _not_listed(body, files)
    return links


def _listed(body: schemas.IngestionRequest) -> bool:
    """Whether the request's command or an option reads a file's lines as links (T049's, ADR-082)."""
    return body.options.link_extract != "none" or ("command" in body.model_fields_set and body.command in LINK_LISTS)


def _not_listed(body: schemas.IngestionRequest, files: int) -> None:
    """Files with a command or an option that reads a file's lines as links: T049's (ADR-082), 422 naming
    body.asset_ids until then."""
    if files and _listed(body):
        raise ApiError("invalid_request", "按行拆链接的命令还不能带文件。", details={"fields": ["body.asset_ids"]})


def _counted(links: list[str], files: int) -> None:
    """The text's links and the files are the items: at most LINKS_MAX (ADR-083 point 2), else 422 naming the fields
    written and the limit."""
    if len(links) + files > LINKS_MAX:
        written = [field for field, there in (("body.asset_ids", files > 0), ("body.input_text", bool(links))) if there]
        raise ApiError(
            "invalid_request",
            f"一次至多存 {LINKS_MAX} 项（链接与文件一起算）。",
            details={"fields": written, "limit": "batch_max_items"},  # contracts/enums.json (ADR-082)
        )


def _capturing(body: schemas.IngestionRequest) -> bool:
    """Whether the request may be a capture (ADR-084 point 2): source_url written, exactly one file, no generated
    content, and no type named but a document's (a save naming it wants the file itself, a document as any file is:
    ADR-083; R5-01). It is one when that file is HTML (_page)."""
    given = body.model_fields_set
    return (
        "generated_content" not in given
        and body.source_url is not None
        and "asset_ids" in given
        and len(body.asset_ids) == 1
        and body.hints.type_hint != "document"
    )


def _page(
    conn: Connection, ws: UUID, body: schemas.IngestionRequest, files: list[UUID], links: list[str]
) -> tuple[str | None, list[Any]]:
    """The request's files checked (_files), and the page a capture is of: source_url, one http(s) link (ADR-084
    point 2), else 422 naming body.source_url. It is read whole, not split as a text's links are (a last `!` or `.` is
    its own, as a Markdown link's target's is: R2-07): the schema has it an absolute URI (no space, no control
    character, its brackets closed), and it must have the identity a merge finds it by (pipeline.identity, R1-07),
    which only an http(s) address with a host has (links.canonical_url: no credentials, a port up to 65535; git's SCP
    form, the one other it takes, is no absolute URI). None for a request that is no capture. With it, the files' rows
    as checked, one for each naming in the order named (_files): what the preview titles a note by (R4-01).

    A request that may be a capture (_capturing) is checked in ADR-083 point 2's order once its file's type is read
    (save review R2-02): one whose file is no page saves a note, its items (the text's links and the file) counted
    before anything else is checked, then the command, then the file; a page's text makes no item. The file's row is
    read once (_named), and each check reads that: a file uploaded again meanwhile as another type (a deleted one's
    row takes the new type) is checked as it was read (save review R3-01), and a note's previewed so (R4-01)."""
    rows = _named(conn, ws, files)
    if not _capturing(body):
        return None, _files(rows, files)
    if not any(row.media_type == uploads.HTML for row in rows):  # a note, as any (ADR-083)
        _counted(links, 1)
    _not_listed(body, 1)
    checked = _files(rows, files)
    if checked[0].media_type != uploads.HTML:
        return None, checked
    url = str(body.source_url)
    if identity(url) is None:
        raise ApiError("invalid_request", "捕获的页面地址须是一个链接。", details={"fields": ["body.source_url"]})
    return url, checked


def _not_one_article(body: schemas.IngestionRequest) -> list[str]:
    """The fields of a request with generated content that would make it other than one article (ADR-039): links split
    out, only the address kept, another type or a subtype, assets with no item to answer for them. Defaults, omitted or
    written out, are no fault."""
    hints, options = body.hints, body.options
    faults = {  # in the order a validation error gives its fields: sorted
        "body.asset_ids": "asset_ids" in body.model_fields_set and bool(body.asset_ids),
        "body.hints.subtype": "subtype" in hints.model_fields_set,
        "body.hints.type_hint": "type_hint" in hints.model_fields_set and hints.type_hint != "article",
        "body.options.archive_policy": options.archive_policy == "link_only",
        "body.options.fetch_content": not options.fetch_content,
        "body.options.link_extract": options.link_extract != "none",
    }
    return [field for field, fault in faults.items() if fault]


def _cited(conn: Connection, ws: UUID, sources: list[UUID]) -> None:
    """Every resource generated content cites is this workspace's (in the trash or not) and no secret: the server has a
    secret's ciphertext only, so nothing was generated from it (ADR-039). Which one is not, and whether it is anywhere
    else, goes unsaid, as with not_found."""
    wanted = set(sources)
    found = conn.execute(
        text(
            """SELECT count(*) FROM resources
               WHERE workspace_id = :ws AND id = ANY(:ids) AND type <> 'secret'"""
        ),
        {"ws": ws, "ids": list(wanted)},
    ).scalar_one()
    if found != len(wanted):
        raise ApiError(
            "invalid_request",
            "引用的资源须是本工作区里的，且不是密文。",
            details={"fields": ["body.generated_content.source_resource_ids"]},
        )


FILES = text(
    "SELECT id, state, media_type, size_bytes, original_filename FROM artifacts"
    " WHERE workspace_id = :ws AND id = ANY(:ids)"
)
SAVED_FILES = text(
    "UPDATE artifacts SET state = 'available' WHERE workspace_id = :ws AND id = ANY(:ids) AND state = 'staged'"
)


def _named(conn: Connection, ws: UUID, files: list[UUID]) -> list[Any]:
    """The rows of the files the request names, as they are now, in one statement: what _files checks."""
    return list(conn.execute(FILES, {"ws": ws, "ids": list(set(files))}).all()) if files else []


def _files(rows: list[Any], files: list[UUID]) -> list[Any]:
    """The request's files, by their rows as _named read them, are the workspace's uploads still there, of a type a
    save takes, together at most batch_files_max_bytes (ADR-083 point 2), a file named more than once counted each
    time (the limit is on the bytes of one drop, docs/31: the same bytes dropped twice were sent twice, though they
    are one upload and each naming an item, R4-02, R6-02); else 422 naming body.asset_ids. Which one is at fault goes
    unsaid, as for cited resources. One quarantined or deleted after this and before the save's first job fails its
    item there (app.pipeline). Gives their rows, one for each naming, in the order named (a capture's one file,
    ADR-084 point 2)."""
    if not files:
        return []
    if len(rows) != len(set(files)) or any(
        row.state not in ("staged", "available") or row.media_type not in uploads.TYPES for row in rows
    ):
        raise ApiError("invalid_request", "文件须是本工作区上传的、还在的。", details={"fields": ["body.asset_ids"]})
    size = {row.id: row.size_bytes for row in rows}
    if sum(size[file] for file in files) > uploads.BATCH_MAX_BYTES:
        raise ApiError(
            "invalid_request",
            "一次存入的文件合计至多 100 MiB。",
            details={"fields": ["body.asset_ids"], "limit": "batch_files_max_bytes"},
        )
    by_id = {row.id: row for row in rows}
    return [by_id[file] for file in files]


def _create(conn: Connection, ctx: AuthContext, key: str, body: schemas.IngestionRequest, links: list[str]) -> UUID:
    ws, user = ctx.principal.workspace_id, ctx.principal.user_id

    files = body.asset_ids if "asset_ids" in body.model_fields_set else []

    def create(payload_hash: str) -> UUID:
        page, _ = _page(conn, ws, body, files, links)  # only now, with the key held, as for cited resources
        ingestion: UUID = conn.execute(
            text(
                """INSERT INTO ingestions(workspace_id, idempotency_key, payload_hash, raw_payload, created_by)
                   VALUES (:ws, :key, :hash, CAST(:raw AS jsonb), :user) RETURNING id"""
            ),
            {
                "ws": ws,
                "key": key,
                "hash": payload_hash,
                "raw": json.dumps(body.model_dump(mode="json", exclude_unset=True)),
                "user": user,
            },
        ).scalar_one()
        if "generated_content" in body.model_fields_set:
            # only now, with the key held: a request waiting on it replays this one's receipt once it commits, or, if
            # this refusal rolls it back, creates (and checks) for itself (ADR-039)
            _cited(conn, ws, body.generated_content.source_resource_ids)
        items: list[tuple[str | None, UUID | None]] = (
            [(page, files[0])] if page is not None else [*((link, None) for link in links), *((None, f) for f in files)]
        )
        for ordinal, (link, file) in enumerate(items or [(None, None)]):
            conn.execute(
                text(
                    """INSERT INTO ingestion_items(workspace_id, ingestion_id, ordinal, input_url, asset_id)
                       VALUES (:ws, :ingestion, :ordinal, :url, :file)"""
                ),
                {"ws": ws, "ingestion": ingestion, "ordinal": ordinal, "url": link, "file": file},
            )
        if page is None:  # saved: no longer uploads waiting (ADR-083 point 2); a capture's when it is used (ADR-084)
            conn.execute(SAVED_FILES, {"ws": ws, "ids": files})
        jobs.enqueue(
            conn,
            ws,
            INGEST,
            {"ingestion_id": str(ingestion)},
            dedupe_key=first_job_key(ingestion),
            ingestion_id=ingestion,
            job_id=first_job_id(ingestion),
        )
        return ingestion

    if _capturing(body) and _listed(body):
        # refused whatever the key named before, as the request's schema refuses it (IngestionRequest's allOf): _page
        # checks it in ADR-083 point 2's order, the file's type read once, a note's items counted first, then the
        # command (save review R6-02)
        _page(conn, ws, body, files, links)
    created = idempotency.create_once(conn, idempotency.INGESTION, workspace_id=ws, key=key, body=body, create=create)
    return created.id


class BodyLimit:
    """An ASGI middleware: createIngestion's request body, and previewIngestion's (ADR-082), is at most
    request_text_max_bytes (2 MiB, docs/09 section 5), counted in bytes as received, before anything reads it as JSON
    (docs/11: bytes and characters are two limits).
    A Content-Length over it is answered 413 at once, nothing read; a body sent in chunks is read up to the limit and
    answered 413 the moment it goes past, the rest not read. A body within the limit is handed to the route as it came
    (R2-01)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] not in (PATH, PREVIEW_PATH):
            await self.app(scope, receive, send)
            return
        declared = Headers(scope=scope).get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > REQUEST_BYTES_MAX:
            await self._refuse(scope, receive, send)
            return
        body = bytearray()  # the body alone, within the limit, however many messages brought it (R3-08)
        ended: Message | None = None  # a disconnect before the body was whole
        while True:
            message = await receive()
            if message["type"] != "http.request":
                ended = message
                break
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > REQUEST_BYTES_MAX:  # before copying it in (R4-07)
                await self._refuse(scope, receive, send)
                return
            body += chunk
            more = message.get("more_body", False)
            del message, chunk
            if not more:
                break
        whole: Message = ended or {"type": "http.request", "body": bytes(body), "more_body": False}
        del body  # one copy handed on, the buffer let go (R4-07)
        handed = False

        async def replayed() -> Message:
            nonlocal handed
            if handed:
                return await receive()
            handed = True
            return whole

        await self.app(scope, replayed, send)

    @staticmethod
    async def _refuse(scope: Scope, receive: Receive, send: Send) -> None:
        await error_response(Request(scope, receive), ApiError("payload_too_large"))(scope, receive, send)


@router.post(PATH, operation_id="createIngestion", status_code=202)
def create_ingestion(
    body: schemas.IngestionRequest,
    key: Annotated[str, Depends(idempotency.key_header(1, idempotency.KEY_COLUMN_LENGTH))],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(CREATE), scope="function")],
) -> schemas.IngestionReceipt:
    links = _check(body)  # before anything is written: a refusal leaves nothing behind
    ingestion = _create(ctx.conn, ctx, key, body, links)
    # the first job's id comes from the ingestion, so a replay names it even after the job was cleaned away (F08)
    return schemas.IngestionReceipt(
        ingestion_id=ingestion,
        job_id=first_job_id(ingestion),
        status="accepted",
        status_url=f"/api/v1/ingestions/{ingestion}",
    )


# The resources the links' identities have (their aliases, the unique key a save claims, pipeline._claim): a hash an
# alias of another link holds is no identity's resource (the save fails that item, docs/06 section 8).
KNOWN = text(
    """SELECT a.normalized_url, r.id, r.type, r.subtype, r.title
       FROM resource_aliases a
       JOIN resources r ON r.workspace_id = a.workspace_id AND r.id = a.resource_id
       WHERE a.workspace_id = :ws AND a.url_hash = ANY(:hashes)"""
)


# Each file with the document that has it as its source, if any (the first made, as the save merges into: pipeline).
# The document each file is the original of, if any: the earliest. A new one's title is the file's as _page read it
# (save review R4-01: read again here, a file uploaded again meanwhile as a page gave a document the page's name).
DOCUMENTS = text(
    """SELECT DISTINCT ON (r.source_artifact_id) r.source_artifact_id AS file, r.id, r.subtype, r.title
       FROM resources r
       WHERE r.workspace_id = :ws AND r.source_artifact_id = ANY(:ids) AND r.type = 'document'
       ORDER BY r.source_artifact_id, r.created_at, r.id"""
)


@router.post(PREVIEW_PATH, operation_id="previewIngestion")
def preview_ingestion(
    body: schemas.IngestionRequest,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(PREVIEW), scope="function")],
) -> schemas.IngestionPreview:
    """What createIngestion would make of the request now, item by item in its order (ADR-082), refusing what it
    refuses: a link whose identity an earlier item has is repeated (the save merges it into that one's resource); else
    one whose identity has a resource in the workspace, wherever it is (the trash, the archive, discovered: the save
    merges into it and brings it back), is existing (a capture's page by the identity its save finds it by:
    pipeline.as_captured); else new, as a link without an identity and an item without a link always are. Read only:
    nothing is written, queued, fetched or asked of a model. The titles are a browser session's only, as
    getIngestion's (ADR-037)."""
    links = _check(body)
    ws = ctx.principal.workspace_id
    if "generated_content" in body.model_fields_set:
        _cited(ctx.conn, ws, body.generated_content.source_resource_ids)
    files = body.asset_ids if "asset_ids" in body.model_fields_set else []
    page, named = _page(ctx.conn, ws, body, files, links)
    if page is not None:  # a capture: one item, the page's, previewed as a link's (ADR-084 point 3)
        links, files, named = [page], [], []
    raw = body.model_dump(mode="json", exclude_unset=True)
    # text without a link or a file, and generated content, is one item
    asked: list[str | None] = [*links] or ([] if files else [None])
    # a capture's page is found as its save finds it: by its own identity, else its IRI's (ADR-084 point 3, R3-01),
    # both looked for by the statement that reads what has them, so the one found is shown as it was then (R5-01)
    wanted: list[str | None] = (
        [*captured_identities(page)]
        if page is not None
        else [None if link is None else identity(link) for link in asked]
    )
    hashes = sorted({hashlib.sha256(url.encode()).hexdigest() for url in wanted if url is not None})
    found = {row.normalized_url: row for row in ctx.conn.execute(KNOWN, {"ws": ws, "hashes": hashes})}
    known = wanted
    if page is not None:
        known = [next((each for each in wanted if each in found), wanted[0] if wanted else None)]
    titles = ctx.principal.session_id is not None
    seen: set[str] = set()
    items = []
    for link, url in zip(asked, known, strict=True):
        there = None if url is None else found.get(url)
        status = "repeated" if url in seen else "new" if there is None else "existing"
        if url is not None:
            seen.add(url)
        if there is not None:
            kind, title = (there.type, there.subtype), there.title
        else:
            kind, title = kind_of(raw, link), title_of(raw, str(raw.get("input_text") or ""), link)
        items.append(
            schemas.IngestionPreviewItem.model_validate(
                {
                    "status": status,
                    "resource_id": None if there is None else there.id,
                    "resource_type": kind[0],
                    "resource_subtype": kind[1],
                    "title": title if titles else None,
                }
            )
        )
    documents = {row.file: row for row in ctx.conn.execute(DOCUMENTS, {"ws": ws, "ids": files})}
    previewed: set[UUID] = set()
    for file, read in zip(files, named, strict=True):
        row = documents.get(file)
        # a file named again is merged into the document its earlier item makes or merges into (R4-02)
        status = "repeated" if file in previewed else "new" if row is None else "existing"
        previewed.add(file)
        items.append(
            schemas.IngestionPreviewItem.model_validate(
                {
                    "status": status,
                    "resource_id": None if row is None else row.id,
                    "resource_type": "document",
                    "resource_subtype": None if row is None else row.subtype,
                    "title": (uploads.title_of(read.original_filename, read.media_type) if row is None else row.title)
                    if titles
                    else None,
                }
            )
        )
    return schemas.IngestionPreview(items=items)


# The convert job of an item (i) that getIngestion reads and cancelIngestion goes by: of the keys its file's hash and
# each convert version there has been make, the last queued (ADR-083 point 3, R7-04, R8-04), found through the jobs'
# unique (workspace_id, dedupe_key) index; one queued before the service was upgraded is still found. Its job is j.
CONVERT_JOB = """FROM artifacts a
                 JOIN jobs j ON j.workspace_id = a.workspace_id
                  AND j.dedupe_key = ANY(SELECT :convert_head || i.id::text || ':' || a.sha256 || ':' || v::text
                                         FROM unnest(CAST(:convert_versions AS integer[])) v)
                 WHERE a.workspace_id = i.workspace_id AND a.id = i.asset_id
                 ORDER BY j.created_at DESC, j.id DESC LIMIT 1"""
# One statement, so the ingestion and its items come from one snapshot (F07). A first job that failed for good has
# already marked them failed (app.pipeline), so what is stored is what is shown, after the job is cleaned away too.
# A first job an administrator cancelled or retried (admin_job_action, in the database) is read too (below); the
# retention cleanup, which no task has written yet, has to write a cancelled job's end onto the ingestion before it
# removes the job.
#
# Each item's type, subtype and title are its resource's once made; before, the worker's own (ADR-037), worked out from
# the request's hints and options and the item's link, and, for a title of text not yet made (browser sessions only),
# the input text, read only then (it may be 2 MiB); a file's, a document titled by its file's name (ADR-083 point 2),
# read from its file's row only then. Generated content is an article titled by its own title (ADR-039),
# read without its Markdown or its input text (? and #> look into the payload in place, copying no part of it). The
# payload is read only while an item is not made: once every item is, each shows its resource's own. Its tags are its
# resource's user tags, none (null) before it has one (ADR-044): no part of the payload is read for them. An item's
# fetch job (ADR-050) is read by its key too, and so is its extract job once its page is kept (ADR-058: the key has the
# hash of the original its resource points at; a captured page's item's, the hash of its own file, whatever page the
# article has since: ADR-084 point 4, R2-06; a fetched page's item still processing whose job that key no longer finds,
# a capture merged in since having made its file the original, its own latest, by its save and item, as cancelIngestion
# finds it: not by an index, and only then, R5-06): what an administrator did to them shows before the worker catches
# up (fetching_now). So is a file's convert job (CONVERT_JOB).
READ_STATUS = (
    """
    SELECT g.state,
           (SELECT j.state FROM jobs j WHERE j.workspace_id = g.workspace_id AND j.dedupe_key = :job_key) AS job,
           CASE WHEN EXISTS (SELECT 1 FROM ingestion_items t
                             WHERE t.workspace_id = g.workspace_id AND t.ingestion_id = g.id AND t.resource_id IS NULL)
                THEN jsonb_build_object(
                   'hints', g.raw_payload->'hints', 'options', g.raw_payload->'options',
                   'generated_content', CASE WHEN g.raw_payload ? 'generated_content' THEN
                       jsonb_build_object('title', g.raw_payload #> '{generated_content,title}')
                   END) END AS asked,
           CASE WHEN NOT (:titles AND EXISTS (SELECT 1 FROM ingestion_items t
                                              WHERE t.workspace_id = g.workspace_id AND t.ingestion_id = g.id
                                                AND t.resource_id IS NULL AND t.input_url IS NULL))
                     THEN NULL
                WHEN g.raw_payload ? 'generated_content' THEN NULL  -- CASE goes in order: only then the payload
                ELSE g.raw_payload->>'input_text' END AS input_text,
           COALESCE((SELECT json_agg(json_build_array(i.id, i.state, i.resource_id, i.warnings, i.error_code,
                                                      i.input_url,
                                                      (SELECT json_build_array(j.state, j.error_code) FROM jobs j
                                                       WHERE j.workspace_id = i.workspace_id
                                                         AND j.dedupe_key = :fetch_head || i.id::text || ':'
                                                             || encode(sha256(convert_to(i.input_url, 'UTF8')), 'hex')
                                                             || :fetch_tail),
                                                      COALESCE(
                                                       (SELECT json_build_array(j.state, j.error_code)
                                                        FROM artifacts a
                                                        JOIN jobs j ON j.workspace_id = a.workspace_id
                                                         AND j.dedupe_key = :extract_head || i.id::text || ':'
                                                                            || a.sha256 || :extract_tail
                                                        WHERE a.workspace_id = r.workspace_id
                                                          AND a.id = COALESCE(i.asset_id, r.source_artifact_id)),
                                                       CASE WHEN i.state = 'processing' AND i.asset_id IS NULL
                                                                 AND r.source_artifact_id IS NOT NULL THEN
                                                           (SELECT json_build_array(j.state, j.error_code) FROM jobs j
                                                            WHERE j.workspace_id = i.workspace_id
                                                              AND j.ingestion_id = i.ingestion_id
                                                              AND j.item_id = i.id AND j.type = :extract_type
                                                            ORDER BY j.created_at DESC, j.id DESC LIMIT 1) END),
                                                      (SELECT json_build_array(j.state, j.error_code) """  # noqa: S608
    + CONVERT_JOB  # only the constant CONVERT_JOB is put in
    + """),
                                                      (SELECT json_build_array(f.original_filename, f.media_type)
                                                       FROM artifacts f
                                                       WHERE i.resource_id IS NULL AND i.input_url IS NULL
                                                         AND f.workspace_id = i.workspace_id AND f.id = i.asset_id),
                                                      r.type, r.subtype, r.title, CASE WHEN :titles THEN
                                                          (SELECT COALESCE(json_agg(t.name ORDER BY
                                                                   t.normalized_name COLLATE "C"), '[]')
                                                           FROM resource_tags a
                                                           JOIN tags t ON t.workspace_id = a.workspace_id
                                                                      AND t.id = a.tag_id
                                                           WHERE a.workspace_id = r.workspace_id
                                                             AND a.resource_id = r.id
                                                             AND a.assignment_source = 'user') END)
                                     ORDER BY i.ordinal)
                     FROM ingestion_items i
                     LEFT JOIN resources r ON r.workspace_id = i.workspace_id AND r.id = i.resource_id
                     WHERE i.workspace_id = g.workspace_id AND i.ingestion_id = g.id), '[]') AS items
    FROM ingestions g
    WHERE g.workspace_id = :ws AND g.id = :id"""
)


def convert_keys() -> dict[str, object]:
    """CONVERT_JOB's: its keys' head, and the convert versions there have been, read when called (R7-04)."""
    return {"convert_head": CONVERT_KEY_HEAD, "convert_versions": convert_versions()}


def key_ends() -> dict[str, object]:
    """READ_STATUS's job keys around an item's (and its original's hash), the extract jobs' type (an item's own,
    R5-06), CONVERT_JOB's with them."""
    return {"fetch_head": FETCH_KEY_HEAD, "fetch_tail": FETCH_KEY_TAIL, "extract_head": EXTRACT_KEY_HEAD,
            "extract_tail": EXTRACT_KEY_TAIL, "extract_type": EXTRACT, **convert_keys()}  # fmt: skip


@router.get("/api/v1/ingestions/{id}", operation_id="getIngestion")
def get_ingestion(
    ingestion_id: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(READ), scope="function")],
) -> schemas.IngestionStatus:
    """The ingestion and its items as they stand; another workspace's, or none, is not found (row security too). The
    titles and tags come from what was saved, so a browser session gets them and a token (the extension, the CLI, MCP,
    whatever its scopes) does not: it has what it sent, and a model behind MCP may not read private content (ADR-037,
    ADR-044)."""
    titles = ctx.principal.session_id is not None
    row = ctx.conn.execute(
        text(READ_STATUS),
        {
            "ws": ctx.principal.workspace_id,
            "id": ingestion_id,
            "job_key": first_job_key(ingestion_id),
            **key_ends(),
            "titles": titles,
        },
    ).one_or_none()
    if row is None:
        raise ApiError("not_found")
    status, items = row.state, []
    # What the first job does now, when the ingestion has not yet caught up with it (R3-01, R4-01): an administrator
    # cancelled it (before it ran, or after a retry was asked), or retried it after it failed for good and it has not
    # run again yet. Items it would make (not made yet) follow it; their old error code no longer says anything. An
    # item that failed for its own data (ITEM_FAILED) is no work of the job's: it stays failed, with its code (ADR-040).
    if status == "cancelled" or (row.job == "cancelled" and status in ("accepted", "processing", "failed")):
        status, follows = "cancelled", "cancelled"  # the ingestion itself cancelled (cancelIngestion), or its job
    elif row.job in ("queued", "retry_wait", "running") and status == "failed":
        status, follows = "processing", "queued"
    else:
        follows = None
    shown_states, caught_up = [], True
    for (
        item_id,
        stored,
        resource_id,
        warnings,
        error_code,
        link,
        fetch_job,
        extract_job,
        convert_job,
        file,
        *made,
    ) in row.items:
        made_type, made_subtype, made_title, made_tags = made  # the resource's, once made
        # the latest stage's: a file's conversion (ADR-083, R2-07), a page's extraction, or its fetch
        state = fetching_now(stored, error_code, *(convert_job or extract_job or fetch_job or (None, None)))
        caught_up = caught_up and state == stored
        notes = list(warnings) + ([error_code] if error_code and state == stored else [])  # its code is its warning
        if (
            follows is not None
            and resource_id is None
            and state in ("queued", "processing", "failed")
            and error_code != ITEM_FAILED
        ):
            state, notes = follows, list(warnings)
        shown_states.append(state)
        if resource_id is not None:
            kind, shown = (made_type, made_subtype), made_title
        elif file is not None:  # a file's, its document not made yet (ADR-083 point 2); a capture's is a link's
            kind, shown = ("document", None), uploads.title_of(*file)
        else:
            kind, shown = kind_of(row.asked, link), title_of(row.asked, row.input_text or "", link)
        title = shown if titles else None
        tags = made_tags if resource_id is not None else None  # read for a browser session only
        # checked by the model
        fields = {"resource_type": kind[0], "resource_subtype": kind[1], "title": title, "tags": tags,
                  "link": link if titles else None}  # fmt: skip
        items.append(
            schemas.IngestionItem.model_validate(
                {"id": item_id, "status": state, "resource_id": resource_id, "warnings": notes, **fields}
            )
        )
    if not caught_up and status in ("processing", "partial"):
        status = state_of(shown_states)  # as the items show it, what an administrator did to a stage's job included
    return schemas.IngestionStatus(id=ingestion_id, status=status, items=items, total=len(items))


def fetching_now(state: str, error_code: str | None, fetch_job: str | None, job_code: str | None) -> str:
    """An item's state as its fetch job has it now, when the item has not caught up with it (ADR-050), the job's
    state and error code given; once its page is kept, its extract job's (ADR-058), which ends it in turn, the fetch
    having succeeded; a file's, its convert job's (ADR-083 point 3, R2-07). An administrator (admin_job_action)
    cancelled the job while the item waited for it: cancelled.
    Or queued it again after it failed for good, and the worker has not taken it back yet (pipeline.reopen_fetch):
    processing; and cancelled it then, before the worker did: cancelled (a retry clears the job's error code, which a
    cancel leaves as it is; a job that blocked and was cancelled keeps its own code, and its item, which had ended,
    keeps its state)."""
    if state == "processing" and fetch_job == "cancelled":
        return "cancelled"
    if state == "needs_action" and error_code == FETCH_BLOCKED:
        if fetch_job in AGAIN:
            return "processing"
        if fetch_job == "cancelled" and job_code is None:
            return "cancelled"
    return state


AGAIN = ("queued", "retry_wait", "running")  # the first job queued again after a failure, as getIngestion shows it
LOCK_SAVE = text("SELECT state FROM ingestions WHERE workspace_id = :ws AND id = :id FOR UPDATE")
LOCK_JOBS = text(
    """SELECT id, state, type, item_id, error_code FROM jobs WHERE workspace_id = :ws AND ingestion_id = :id
       ORDER BY id FOR UPDATE"""
)  # every job of the save, whatever its state: one a retry is queuing is waited for, then seen queued
# The convert job each item of the save shows on its receipt (CONVERT_JOB): the one the cancel goes by (R8-04).
SHOWN_CONVERTS = text(
    "SELECT i.id AS item_id, (SELECT j.id " + CONVERT_JOB + ") AS job FROM ingestion_items i"  # noqa: S608
    " WHERE i.workspace_id = :ws AND i.ingestion_id = :id"  # only the constant CONVERT_JOB is put in
)
# Its items as they stand, read under the save's row, which every writer of them takes first.
ITEMS = text("SELECT id, state, error_code FROM ingestion_items WHERE workspace_id = :ws AND ingestion_id = :id")
# Their times on the clock, after the locks: a worker that changed a job while this waited wrote its own time then,
# after this transaction's start (now()), and a job's time does not go back.
CANCEL_SAVE = text(
    "UPDATE ingestions SET state = 'cancelled', updated_at = clock_timestamp() WHERE workspace_id = :ws AND id = :id"
)
CANCEL_JOBS = text(
    """UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL, updated_at = clock_timestamp()
       WHERE workspace_id = :ws AND ingestion_id = :id AND state IN ('queued', 'retry_wait', 'running', 'blocked')"""
)
# The items with work left: not made yet, made and waiting for their page (ADR-050), blocked but with their fetch job
# queued again (:again), or failed with their job (its code), waiting for the job queued again. An item's own result,
# once committed, stays: made, merged, blocked, or failed for its data (ITEM_FAILED).
CANCEL_ITEMS = text(
    """UPDATE ingestion_items SET state = 'cancelled', error_code = NULL
       WHERE workspace_id = :ws AND ingestion_id = :id
         AND (state IN ('queued', 'processing') OR id = ANY(:again)
              OR (resource_id IS NULL AND state = 'failed' AND error_code IS DISTINCT FROM :own))"""
)
# What the save made goes to the trash, as a user's delete puts it there (ADR-040 point 1, ADR-050 point 5): each
# resource one of its items made (not one it was merged into: a file merged into its document, its item waiting for its
# own conversion, is no duplicate yet, R2-04, but the merge gave that document another source and a user revision),
# whatever that item's state, only when this save is its one source, no user has changed it (user_revision is still
# its first), and it has no annotation. Anything else stays.
# Their rows are locked first, in id order (MADE), and looked at again by a statement of its own (TRASH): a writer that
# gives one another source (a save merged into it, pipeline._merge) locks its row before it writes, so the trash's
# statement sees what such a writer committed while the cancel waited for the row. They are locked before the
# session's row (still_signed_in), as every request locks what it writes before that row: a refresh of images holds a
# resource shared, then takes its session's row (ADR-084 point 4, C5-03-01-A-1).
MADE = text(
    """SELECT r.id FROM resources r
       WHERE r.workspace_id = :ws
         AND r.id IN (SELECT i.resource_id FROM ingestion_items i WHERE i.workspace_id = :ws AND i.ingestion_id = :id
                      AND i.resource_id IS NOT NULL AND i.state <> 'duplicate')
       ORDER BY r.id FOR UPDATE"""
)
TRASH = text(
    """UPDATE resources r SET library_state = 'deleted', deleted_at = clock_timestamp(),
                              updated_at = clock_timestamp(), revision = r.revision + 1
       WHERE r.workspace_id = :ws AND r.id = ANY(:made) AND r.deleted_at IS NULL AND r.user_revision = 1
         AND NOT EXISTS (SELECT 1 FROM resource_sources s WHERE s.workspace_id = r.workspace_id
                         AND s.resource_id = r.id AND s.ingestion_id IS DISTINCT FROM :id)
         AND NOT EXISTS (SELECT 1 FROM annotations a WHERE a.workspace_id = r.workspace_id AND a.resource_id = r.id)"""
)


@router.post("/api/v1/ingestions/{id}/cancel", operation_id="cancelIngestion")
def cancel_ingestion(
    ingestion_id: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(CANCEL), scope="function")],
) -> schemas.OK:
    """Stops a save still in progress (ADR-040, J04, ADR-050 point 5).

    In progress is what getIngestion shows as accepted or processing: the save is accepted or processing, or it failed
    and its first job is queued again (retried), or an item's fetch job is (fetching_now). The save's row first, then
    its jobs' (the order the worker's write-backs take them in): the save, and each job not yet ended, become cancelled
    (a running job's lease cleared, so its write-back is rolled back whole); so do its items with work left
    (CANCEL_ITEMS). The first job's writes and its end are one transaction, so a cancel comes either before them
    (nothing is made) or after; after, the save is in progress only while its articles' pages are fetched (ADR-050),
    and what it made goes to the trash when the caller may delete and no one else has a hand in it (TRASH); a caller
    that may only save leaves it. A save done is 409. One already shown cancelled is answered 200 (a repeat whose
    answer was lost; or its first job was cancelled by an administrator, and the rest of it is cancelled now); another
    workspace's, or none, 404.
    """
    conn, p = ctx.conn, ctx.principal
    params = {"ws": p.workspace_id, "id": ingestion_id}
    save = conn.execute(LOCK_SAVE, params).one_or_none()
    held = conn.execute(LOCK_JOBS, params).all() if save else []
    trashing = save is not None and DELETE_SCOPE in p.scopes  # one that may only save leaves what it made (ADR-040)
    made = list(conn.execute(MADE, params).scalars()) if trashing else []
    still_signed_in(conn, p)  # after the locks it may have waited for, before anything found under them is answered
    if save is None:
        raise ApiError("not_found")
    if save.state == "cancelled":
        return schemas.OK(ok=True)  # cancelled already (a repeat whose answer was lost)
    states = {row.id: row.state for row in held}
    fetches = {row.item_id: (row.state, row.error_code) for row in held if row.type == FETCH}
    fetches |= {row.item_id: (row.state, row.error_code) for row in held if row.type == EXTRACT}  # the latest stage's
    receipts = {row.item_id: row.job for row in conn.execute(SHOWN_CONVERTS, params | convert_keys())}
    # a file's, the one its receipt reads (CONVERT_JOB, R8-04)
    fetches |= {
        row.item_id: (row.state, row.error_code)
        for row in held
        if row.type == CONVERT and receipts.get(row.item_id) == row.id
    }
    items = conn.execute(ITEMS, params).all()
    now = [fetching_now(item.state, item.error_code, *fetches.get(item.id, (None, None))) for item in items]
    shown = save.state
    if save.state in ("processing", "partial") and now != [item.state for item in items]:
        shown = state_of(now)  # as getIngestion shows it
    again = [item.id for item, state in zip(items, now, strict=True) if state != item.state and state == "processing"]
    first = states.get(first_job_id(ingestion_id))
    in_progress = shown in ("accepted", "processing") or (save.state == "failed" and first in AGAIN)
    # Its first job cancelled by an administrator: getIngestion shows the save cancelled already, and the user's cancel
    # makes it so in its rows too (the save, its other jobs, its items).
    shown_cancelled = first == "cancelled" and save.state in ("accepted", "processing", "failed")
    if not (in_progress or shown_cancelled):
        raise ApiError("invalid_state")  # ended, as getIngestion shows it, whatever another job of it does
    conn.execute(CANCEL_SAVE, params)
    conn.execute(CANCEL_JOBS, params)
    conn.execute(CANCEL_ITEMS, params | {"own": ITEM_FAILED, "again": again})
    if made:
        conn.execute(TRASH, params | {"made": made})
    return schemas.OK(ok=True)
