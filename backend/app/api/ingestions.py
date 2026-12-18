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
- Assets (uploads, T048 and T006) are refused with 422 naming the field until their tasks take them; a link list
  longer than a batch may hold (200 links, docs/09 section 5) too.

Items, in M1: each link in the text is an item, in the order written; text with no link is one item. The text around
the links is kept as the note of each (docs/02 section 2.2).

Generated content (T015, ADR-039) is one item without a link, made into one article: what would split it, keep only
its address, name another type or bring assets is refused with 422 naming each field at fault, and its title and
Markdown go through the plaintext-secret rule as input_text does. The resources it cites must be the workspace's own
and no secret: checked once, after the idempotency decision, by the request whose creation holds the key, so a replay
gets its receipt whatever happened to them since, and a refusal rolls the whole creation back, the key with it.
"""

import json
import re
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Request
from sqlalchemy import Connection, text
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import detect, idempotency, jobs, worker
from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy, still_signed_in
from app.errors import ApiError, error_response
from app.extracting import EXTRACT, EXTRACT_KEY_HEAD, EXTRACT_KEY_TAIL
from app.links import links_in
from app.pipeline import (
    FETCH,
    FETCH_BLOCKED,
    FETCH_KEY_HEAD,
    FETCH_KEY_TAIL,
    INGEST,
    ITEM_FAILED,
    first_job_id,
    first_job_key,
    kind_of,
    state_of,
    title_of,
)

router = APIRouter()

CREATE = policy("createIngestion", scopes=("ingest:write",))
READ = policy("getIngestion", scopes=("jobs:read",))
CANCEL = policy("cancelIngestion", scopes=("ingest:write",))
DELETE_SCOPE = "resource:delete"  # a cancel by a caller that has it takes back what the save made (ADR-040)
LINKS_MAX = 200  # top-level links in one request (docs/09 section 5)
REQUEST_BYTES_MAX = detect.LIMITS["request_text_max_bytes"]  # contracts/enums.json
PATH = "/api/v1/ingestions"
# The routes whose JSON body BodyLimit bounds (docs/07: a JSON or text request at most 2 MiB): createIngestion, and
# refreshResource (ADR-052 point 2).
LIMITED = re.compile(r"/api/v1/ingestions|/api/v1/resources/[^/]+/refresh")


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
    if "asset_ids" in given and body.asset_ids:
        raise ApiError("invalid_request", "上传的文件还不能存入。", details={"fields": ["body.asset_ids"]})
    links = links_in(text_in, LINKS_MAX)  # stops looking at the 201st (R4-04)
    if len(links) > LINKS_MAX:
        raise ApiError("invalid_request", f"一次至多存 {LINKS_MAX} 个链接。", details={"fields": ["body.input_text"]})
    return links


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


def _create(conn: Connection, ctx: AuthContext, key: str, body: schemas.IngestionRequest, links: list[str]) -> UUID:
    ws, user = ctx.principal.workspace_id, ctx.principal.user_id

    def create(payload_hash: str) -> UUID:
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
        for ordinal, link in enumerate(links or [None]):
            conn.execute(
                text(
                    """INSERT INTO ingestion_items(workspace_id, ingestion_id, ordinal, input_url)
                       VALUES (:ws, :ingestion, :ordinal, :url)"""
                ),
                {"ws": ws, "ingestion": ingestion, "ordinal": ordinal, "url": link},
            )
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

    created = idempotency.create_once(conn, idempotency.INGESTION, workspace_id=ws, key=key, body=body, create=create)
    return created.id


class BodyLimit:
    """An ASGI middleware: the request body of a POST to a LIMITED route (createIngestion, refreshResource) is at most
    request_text_max_bytes (2 MiB, docs/07, docs/09 section 5), counted in bytes as received, before anything reads it
    as JSON (docs/11: bytes and characters are two limits). A Content-Length over it is answered 413 at once, nothing
    read; a body sent in chunks is read up to the limit and answered 413 the moment it goes past, the rest not read. A
    body within the limit is handed to the route as it came (R2-01)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or not LIMITED.fullmatch(scope["path"]):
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


# One statement, so the ingestion and its items come from one snapshot (F07). A first job that failed for good has
# already marked them failed (app.pipeline), so what is stored is what is shown, after the job is cleaned away too.
# A first job an administrator cancelled or retried (admin_job_action, in the database) is read too (below); the
# retention cleanup, which no task has written yet, has to write a cancelled job's end onto the ingestion before it
# removes the job.
#
# Each item's type, subtype and title are its resource's once made; before, the worker's own (ADR-037), worked out from
# the request's hints and options and the item's link, and, for a title of text not yet made (browser sessions only),
# the input text, read only then (it may be 2 MiB). Generated content is an article titled by its own title (ADR-039),
# read without its Markdown or its input text (? and #> look into the payload in place, copying no part of it). The
# payload is read only while an item is not made: once every item is, each shows its resource's own. Its tags are its
# resource's user tags, none (null) before it has one (ADR-044): no part of the payload is read for them. An item's
# fetch job (ADR-050) is read by its key too, and so is its extract job once its page is kept (ADR-058: the key has the
# hash of the original its resource points at): what an administrator did to them shows before the worker catches up
# (fetching_now).
READ_STATUS = """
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
                                                      (SELECT json_build_array(j.state, j.error_code)
                                                       FROM artifacts a
                                                       JOIN jobs j ON j.workspace_id = a.workspace_id
                                                        AND j.dedupe_key = :extract_head || i.id::text || ':'
                                                                           || a.sha256 || :extract_tail
                                                       WHERE a.workspace_id = r.workspace_id
                                                         AND a.id = r.source_artifact_id),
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


# READ_STATUS's, around an item's (and its original's hash)
KEY_ENDS = {"fetch_head": FETCH_KEY_HEAD, "fetch_tail": FETCH_KEY_TAIL, "extract_head": EXTRACT_KEY_HEAD,
            "extract_tail": EXTRACT_KEY_TAIL}  # fmt: skip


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
            **KEY_ENDS,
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
    for item_id, stored, resource_id, warnings, error_code, link, fetch_job, extract_job, *made in row.items:
        made_type, made_subtype, made_title, made_tags = made  # the resource's, once made
        # a save cancelled (cancelIngestion) shows its items as the cancel ended them, whatever their jobs do after;
        # else as the latest stage's job has it
        state = (
            stored
            if row.state == "cancelled"
            else fetching_now(stored, error_code, *(extract_job or fetch_job or (None, None)))
        )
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
        kind = (made_type, made_subtype) if resource_id is not None else kind_of(row.asked, link)
        shown = made_title if resource_id is not None else title_of(row.asked, row.input_text or "", link)
        title = shown if titles else None
        tags = made_tags if resource_id is not None else None  # read for a browser session only
        # checked by the model
        fields = {"resource_type": kind[0], "resource_subtype": kind[1], "title": title, "tags": tags}
        items.append(
            schemas.IngestionItem.model_validate(
                {"id": item_id, "status": state, "resource_id": resource_id, "warnings": notes, **fields}
            )
        )
    if not caught_up and status in ("processing", "partial"):
        status = state_of(shown_states)  # as the items show it, what an administrator did to a stage's job included
    return schemas.IngestionStatus(id=ingestion_id, status=status, items=items, total=len(items))


def fetching_now(state: str, error_code: str | None, fetch_job: str | None, job_code: str | None) -> str:
    """An item's state as its fetch job has it now, when the item has not caught up with it (ADR-050), the job's state
    and error code given; once its page is kept, its extract job's (ADR-058), which ends it in turn, the fetch having
    succeeded: an item waiting for its first extraction is processing (cancelled once an administrator cancels that
    job); one that failed for good ended its item, which a retry of it leaves ended (ADR-058 point 3). An administrator
    (admin_job_action) cancelled the job while the item waited for it: cancelled. Or queued it again after it failed for
    good, and the worker has not taken it back yet (pipeline.reopen_fetch): processing; and cancelled it then, before
    the worker did: cancelled. A retry clears the job's error code, which a cancel leaves as it is; a job taken again
    that failed before it took its item back has a code no handler gives (the worker's handler_error, or reaping's
    lease_expired). A job that blocked and was cancelled keeps the reason it blocked with, a fetch's, and its item,
    which had ended, keeps its state."""
    if state == "processing" and fetch_job == "cancelled":
        return "cancelled"
    if state == "needs_action" and error_code == FETCH_BLOCKED:
        if fetch_job in AGAIN:
            return "processing"
        if fetch_job == "cancelled" and job_code in (None, worker.HANDLER_ERROR, jobs.LEASE_EXPIRED):
            return "cancelled"
    return state


AGAIN = ("queued", "retry_wait", "running")  # the first job queued again after a failure, as getIngestion shows it
LOCK_SAVE = text("SELECT state FROM ingestions WHERE workspace_id = :ws AND id = :id FOR UPDATE")
LOCK_JOBS = text(
    """SELECT id, state, type, item_id, error_code, dedupe_key FROM jobs WHERE workspace_id = :ws AND ingestion_id = :id
       ORDER BY id FOR UPDATE"""
)  # every job of the save, whatever its state: one a retry is queuing is waited for, then seen queued
# Its items as they stand, read under the save's row, which every writer of them takes first.
ITEMS = text("SELECT id, state, error_code FROM ingestion_items WHERE workspace_id = :ws AND ingestion_id = :id")
# The key of each item's extract job, as READ_STATUS works it out: the hash in it is the original's its resource points
# at now (ADR-058 point 3); an item whose resource is gone or points at none has no extract job shown, or found here.
EXTRACT_KEYS = text(
    """SELECT :extract_head || i.id::text || ':' || a.sha256 || :extract_tail
       FROM ingestion_items i
       JOIN resources r ON r.workspace_id = i.workspace_id AND r.id = i.resource_id
       JOIN artifacts a ON a.workspace_id = r.workspace_id AND a.id = r.source_artifact_id
       WHERE i.workspace_id = :ws AND i.ingestion_id = :id"""
)
# Their times on the clock, after the locks: a worker that changed a job while this waited wrote its own time then,
# after this transaction's start (now()), and a job's time does not go back.
CANCEL_SAVE = text(
    "UPDATE ingestions SET state = 'cancelled', updated_at = clock_timestamp() WHERE workspace_id = :ws AND id = :id"
)
CANCEL_JOBS = text(
    """UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL, updated_at = clock_timestamp()
       WHERE workspace_id = :ws AND ingestion_id = :id AND state IN ('queued', 'retry_wait', 'running', 'blocked')"""
)
# The items with work left: not made yet, made and waiting for their page (ADR-050), shown otherwise than stored as
# their fetch jobs stand (:again: queued again by an administrator, or cancelled by one, fetching_now), or failed
# with their job (its code), waiting for the job queued again. An item's own result, once committed, stays: made,
# merged, blocked, or failed for its data (ITEM_FAILED). What they are then is what getIngestion shows of a save
# cancelled, whatever an administrator does to their jobs after.
CANCEL_ITEMS = text(
    """UPDATE ingestion_items SET state = 'cancelled', error_code = NULL
       WHERE workspace_id = :ws AND ingestion_id = :id
         AND (state IN ('queued', 'processing') OR id = ANY(:again)
              OR (resource_id IS NULL AND state = 'failed' AND error_code IS DISTINCT FROM :own))"""
)
# The resources of the items a cancel by a caller that may only save ends, their rows locked first, in id order, as
# an item's fetch takes its resource's (pipeline.HOLD_RESOURCE): a request carrying one is written before its item
# ends (ADR-060 point 7). A caller that may delete locks them with the rest of what the save made (MADE), before its
# end commits.
ENDING = text(
    """SELECT r.id FROM resources r
       WHERE r.workspace_id = :ws
         AND r.id IN (SELECT i.resource_id FROM ingestion_items i WHERE i.workspace_id = :ws AND i.ingestion_id = :id
                      AND i.resource_id IS NOT NULL AND i.state IN ('processing', 'needs_action'))
       ORDER BY r.id FOR NO KEY UPDATE"""
)
# What the save made goes to the trash, as a user's delete puts it there (ADR-040 point 1, ADR-050 point 5): each
# resource one of its items made (not one it was merged into), whatever that item's state, only when this save is its
# one source, no user has changed it (user_revision is its first, but for this save's own merges into it: a link it
# has twice, each later one merged into the first's resource, pipeline._merge), and it has no annotation. Anything
# else stays.
# Their rows are locked first, in id order (MADE), and looked at again by a statement of its own (TRASH): a writer that
# gives one another source (a save merged into it, pipeline._merge) locks its row before it writes, so the trash's
# statement sees what such a writer committed while the cancel waited for the row.
MADE = text(
    """SELECT r.id FROM resources r
       WHERE r.workspace_id = :ws
         AND r.id IN (SELECT i.resource_id FROM ingestion_items i WHERE i.workspace_id = :ws AND i.ingestion_id = :id
                      AND i.resource_id IS NOT NULL AND i.state <> 'duplicate')
       ORDER BY r.id FOR UPDATE"""
)
TRASH = text(
    """WITH cited AS MATERIALIZED (
           SELECT DISTINCT c.id FROM ingestions g
           CROSS JOIN LATERAL jsonb_array_elements_text(g.raw_payload -> 'generated_content' -> 'source_resource_ids')
               AS c(id)
           WHERE g.workspace_id = :ws AND g.id <> :id AND g.state IN ('accepted', 'processing', 'failed')
             AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.workspace_id = g.workspace_id
                             AND j.dedupe_key = CAST(:ingest AS text) || ':' || g.id::text AND j.state = 'cancelled'))
       UPDATE resources r SET library_state = 'deleted', deleted_at = clock_timestamp(),
                              updated_at = clock_timestamp(), revision = r.revision + 1
       WHERE r.workspace_id = :ws AND r.id = ANY(:made) AND r.deleted_at IS NULL
         AND r.user_revision = 1 + (SELECT count(*) FROM ingestion_items d WHERE d.workspace_id = r.workspace_id
                                    AND d.ingestion_id = :id AND d.resource_id = r.id AND d.state = 'duplicate')
         AND NOT EXISTS (SELECT 1 FROM resource_sources s WHERE s.workspace_id = r.workspace_id
                         AND s.resource_id = r.id AND s.ingestion_id IS DISTINCT FROM :id)
         AND NOT EXISTS (SELECT 1 FROM annotations a WHERE a.workspace_id = r.workspace_id AND a.resource_id = r.id)
         AND NOT EXISTS (SELECT 1 FROM relations l WHERE l.workspace_id = r.workspace_id AND l.target_resource_id = r.id
                         AND NOT l.source_resource_id = ANY(:made))
         AND NOT EXISTS (SELECT 1 FROM cited WHERE cited.id = r.id::text)"""
)  # another resource points at it (a generated article citing it, ADR-039), or another save cites it for the article
# its worker is still to make (cited: the relation comes only then, pipeline._article; JC-1): another save's hand in it
# (ADR-040), whichever runs first. Only saves still to make their article are read (accepted, processing, or failed: a
# retry may still make it); once made, the relation decides. A save cancelled as getIngestion shows it is left out: its
# own row, or its first job (first_job_key) an administrator cancelled while the save had not caught up. The ids are
# taken once per cancel, not once per resource it made (R2-01). raw_payload keeps them as the request's schema wrote
# them (schemas.GeneratedContent: a list, absent when not sent, so a save without one gives none; lower-case,
# hyphenated ids, schemas.Uuid), as r.id::text writes them.


@router.post("/api/v1/ingestions/{id}/cancel", operation_id="cancelIngestion")
def cancel_ingestion(
    ingestion_id: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(CANCEL), scope="function")],
) -> schemas.OK:
    """Stops a save still in progress (ADR-040, J04, ADR-050 point 5).

    In progress is what getIngestion shows as accepted or processing: the save is accepted or processing, or it failed
    and its first job is queued again (retried), or an item's fetch job is (fetching_now; an extract job queued again
    after it failed for good leaves its item ended: ADR-058 point 3). The save's row first, then its jobs' (the order
    the worker's write-backs take them in): the save, and each job not yet ended, become cancelled (a running job's
    lease cleared, so its write-back is rolled back whole); so do its items with work left (CANCEL_ITEMS). The first
    job's writes and its end are one transaction, so a cancel comes either before them (nothing is made) or after;
    after, the save is in progress only while its articles' pages are fetched and read (ADR-050, ADR-058: its extract
    jobs are its jobs too), and what it made goes to the trash when the caller may delete and no one else has a hand in
    it (TRASH); a caller that may only save leaves it. A save done is 409. One already shown cancelled is answered 200
    (a repeat whose answer was lost; or its first job was cancelled by an administrator, and the rest of it is cancelled
    now); another workspace's, or none, 404. After each lock it may wait for (the save's and its jobs', the resources'
    rows: ENDING, MADE) the caller is checked again (still_signed_in) before it writes, or commits, anything more.
    """
    conn, p = ctx.conn, ctx.principal
    params = {"ws": p.workspace_id, "id": ingestion_id}
    save = conn.execute(LOCK_SAVE, params).one_or_none()
    held = conn.execute(LOCK_JOBS, params).all() if save else []
    still_signed_in(conn, p)  # after the locks it may have waited for, before anything found under them is answered
    if save is None:
        raise ApiError("not_found")
    if save.state == "cancelled":
        return schemas.OK(ok=True)  # cancelled already (a repeat whose answer was lost)
    states = {row.id: row.state for row in held}
    fetches = {row.item_id: (row.state, row.error_code) for row in held if row.type == FETCH}
    ends = {"extract_head": EXTRACT_KEY_HEAD, "extract_tail": EXTRACT_KEY_TAIL}
    shown_keys = set(conn.execute(EXTRACT_KEYS, params | ends).scalars())  # the receipt's (READ_STATUS)
    fetches |= {
        row.item_id: (row.state, row.error_code) for row in held if row.type == EXTRACT and row.dedupe_key in shown_keys
    }  # the latest stage's
    items = conn.execute(ITEMS, params).all()
    now = [fetching_now(item.state, item.error_code, *fetches.get(item.id, (None, None))) for item in items]
    shown = save.state
    if save.state in ("processing", "partial") and now != [item.state for item in items]:
        shown = state_of(now)  # as getIngestion shows it
    again = [item.id for item, state in zip(items, now, strict=True) if state != item.state]
    first = states.get(first_job_id(ingestion_id))
    in_progress = shown in ("accepted", "processing") or (save.state == "failed" and first in AGAIN)
    # Its first job cancelled by an administrator: getIngestion shows the save cancelled already, and the user's cancel
    # makes it so in its rows too (the save, its other jobs, its items).
    shown_cancelled = first == "cancelled" and save.state in ("accepted", "processing", "failed")
    if not (in_progress or shown_cancelled):
        raise ApiError("invalid_state")  # ended, as getIngestion shows it, whatever another job of it does
    if DELETE_SCOPE not in p.scopes:
        conn.execute(ENDING, params)  # the resources of the items it ends, before them
        still_signed_in(conn, p)  # after the rows it may have waited for, before its first write
    conn.execute(CANCEL_SAVE, params)
    conn.execute(CANCEL_JOBS, params)
    conn.execute(CANCEL_ITEMS, params | {"own": ITEM_FAILED, "again": again})
    if DELETE_SCOPE in p.scopes:  # a caller that may only save leaves what was made (ADR-040)
        made = list(conn.execute(MADE, params).scalars())
        still_signed_in(conn, p)  # after the rows it may have waited for, before the trash and the commit
        if made:
            conn.execute(TRASH, params | {"made": made, "ingest": INGEST})
    return schemas.OK(ok=True)
