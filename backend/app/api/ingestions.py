"""createIngestion and getIngestion (R001, docs/07 section 2, docs/09 section 1): saving from the command bar.

The fast path: the caller and its scope, the request checked, then one transaction writes the raw input (the
ingestion with its key and payload hash), its items and the first job, and answers 202 (docs/09 section 1). What
the items become is the worker's (app.pipeline).

- The same Idempotency-Key with the same body replays the first receipt; with another body it is 409, and nothing is
  written (app.idempotency). Two concurrent requests with one key: one creates, the other waits on the key's unique
  constraint and then replays or conflicts, so there is one ingestion and one first job.
- A short input_text (5 lines and 300 characters at most) holding a strong signal is refused with 422
  secret_in_plaintext before anything is written or queued, and the text goes into no log (docs/07, docs/32 section
  5; detect_secret is T037's, shared with the command bar).
- Assets (uploads, T048 and T006) and generated content (T015) are refused with 422 naming the field until their tasks
  take them; a link list longer than a batch may hold (200 links, docs/09 section 5) too.

Items, in M1: each link in the text is an item, in the order written; text with no link is one item. The text around
the links is kept as the note of each (docs/02 section 2.2).
"""

import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Request
from sqlalchemy import Connection, text

from app import detect, idempotency, jobs
from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy
from app.errors import ApiError
from app.links import links_in
from app.pipeline import INGEST, first_job_id, first_job_key

router = APIRouter()

CREATE = policy("createIngestion", scopes=("ingest:write",))
READ = policy("getIngestion", scopes=("jobs:read",))
LINKS_MAX = 200  # top-level links in one request (docs/09 section 5)
REQUEST_BYTES_MAX = detect.LIMITS["request_text_max_bytes"]  # contracts/enums.json


def _check(body: schemas.IngestionRequest) -> list[str]:
    """The items the request makes (each a link, or None for text), or ApiError. A plaintext secret is looked for
    first, whatever else the request carries, so the caller learns to save it encrypted (docs/32 section 5; F10)."""
    given = body.model_fields_set
    text_in = body.input_text if "input_text" in given else ""
    found = detect.detect_secret(text_in)
    if found["short"] and found["strength"] == "strong":
        raise ApiError("secret_in_plaintext")
    if "asset_ids" in given and body.asset_ids:
        raise ApiError("invalid_request", "上传的文件还不能存入。", details={"fields": ["body.asset_ids"]})
    if "generated_content" in given:
        raise ApiError("invalid_request", "生成的内容还不能存入。", details={"fields": ["body.generated_content"]})
    links = links_in(text_in)
    if len(links) > LINKS_MAX:
        raise ApiError("invalid_request", f"一次至多存 {LINKS_MAX} 个链接。", details={"fields": ["body.input_text"]})
    return links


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


async def _within_bytes(request: Request) -> None:
    """A request body of at most request_text_max_bytes (2 MiB, docs/09 section 5): counted in bytes as received, with
    or without a Content-Length, before the body is read as the model (docs/11: bytes and characters are two limits).
    Earlier than the body: FastAPI resolves this dependency before it validates the body (F04)."""
    if len(await request.body()) > REQUEST_BYTES_MAX:
        raise ApiError("payload_too_large")


@router.post(
    "/api/v1/ingestions", operation_id="createIngestion", status_code=202, dependencies=[Depends(_within_bytes)]
)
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


# One statement, so the ingestion and its items come from one snapshot (F07). The first job's end counts when the
# ingestion never got its own: a first job that failed for good (retries spent, the last lease lost) or was cancelled
# leaves the ingestion failed and its unfinished items failed, with the job's error code as their warning (F02).
READ_STATUS = """
    SELECT g.state, j.state AS job_state, j.error_code AS job_error,
           COALESCE((SELECT json_agg(json_build_array(i.id, i.state, i.resource_id, i.warnings, r.type, i.error_code)
                                     ORDER BY i.ordinal)
                     FROM ingestion_items i
                     LEFT JOIN resources r ON r.workspace_id = i.workspace_id AND r.id = i.resource_id
                     WHERE i.workspace_id = g.workspace_id AND i.ingestion_id = g.id), '[]') AS items
    FROM ingestions g
    LEFT JOIN jobs j ON j.workspace_id = g.workspace_id AND j.dedupe_key = :job_key
    WHERE g.workspace_id = :ws AND g.id = :id"""
UNFINISHED = ("queued", "processing")


@router.get("/api/v1/ingestions/{id}", operation_id="getIngestion")
def get_ingestion(
    ingestion_id: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(READ), scope="function")],
) -> schemas.IngestionStatus:
    """The ingestion and its items as they stand; another workspace's, or none, is not found (row security too)."""
    row = ctx.conn.execute(
        text(READ_STATUS),
        {"ws": ctx.principal.workspace_id, "id": ingestion_id, "job_key": first_job_key(ingestion_id)},
    ).one_or_none()
    if row is None:
        raise ApiError("not_found")
    ended = row.job_state in ("failed", "cancelled") and row.state in ("accepted", "processing")
    items = []
    for item_id, state, resource_id, warnings, resource_type, error_code in row.items:
        notes = list(warnings) + ([error_code] if error_code else [])
        if ended and state in UNFINISHED:
            state, notes = "failed", [*notes, row.job_error or "JOB_FAILED"]
        items.append(
            schemas.IngestionItem(
                id=item_id, status=state, resource_id=resource_id, warnings=notes, resource_type=resource_type
            )
        )
    return schemas.IngestionStatus(
        id=ingestion_id, status="failed" if ended else row.state, items=items, total=len(items)
    )
