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

from fastapi import APIRouter, Depends, Path
from sqlalchemy import Connection, text

from app import detect, idempotency, jobs
from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy
from app.errors import ApiError
from app.links import links_in
from app.pipeline import INGEST, first_job_key

router = APIRouter()

CREATE = policy("createIngestion", scopes=("ingest:write",))
READ = policy("getIngestion", scopes=("jobs:read",))
LINKS_MAX = 200  # top-level links in one request (docs/09 section 5)


def _check(body: schemas.IngestionRequest) -> list[str]:
    """The items the request makes (each a link, or None for text), or ApiError."""
    given = body.model_fields_set
    if "asset_ids" in given and body.asset_ids:
        raise ApiError("invalid_request", "上传的文件还不能存入。", details={"fields": ["body.asset_ids"]})
    if "generated_content" in given:
        raise ApiError("invalid_request", "生成的内容还不能存入。", details={"fields": ["body.generated_content"]})
    found = detect.detect_secret(body.input_text)
    if found["short"] and found["strength"] == "strong":
        raise ApiError("secret_in_plaintext")
    links = links_in(body.input_text)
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
        )
        return ingestion

    created = idempotency.create_once(conn, idempotency.INGESTION, workspace_id=ws, key=key, body=body, create=create)
    return created.id


@router.post("/api/v1/ingestions", operation_id="createIngestion", status_code=202)
def create_ingestion(
    body: schemas.IngestionRequest,
    key: Annotated[str, Depends(idempotency.key_header(1, idempotency.KEY_COLUMN_LENGTH))],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(CREATE), scope="function")],
) -> schemas.IngestionReceipt:
    links = _check(body)  # before anything is written: a refusal leaves nothing behind
    ingestion = _create(ctx.conn, ctx, key, body, links)
    job: UUID = ctx.conn.execute(
        text("SELECT id FROM jobs WHERE workspace_id = :ws AND dedupe_key = :key"),
        {"ws": ctx.principal.workspace_id, "key": first_job_key(ingestion)},
    ).scalar_one()
    return schemas.IngestionReceipt(
        ingestion_id=ingestion, job_id=job, status="accepted", status_url=f"/api/v1/ingestions/{ingestion}"
    )


@router.get("/api/v1/ingestions/{id}", operation_id="getIngestion")
def get_ingestion(
    ingestion_id: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(READ), scope="function")],
) -> schemas.IngestionStatus:
    """The ingestion and its items as they stand; another workspace's, or none, is not found (row security too)."""
    row = ctx.conn.execute(
        text("SELECT state FROM ingestions WHERE workspace_id = :ws AND id = :id"),
        {"ws": ctx.principal.workspace_id, "id": ingestion_id},
    ).one_or_none()
    if row is None:
        raise ApiError("not_found")
    items = ctx.conn.execute(
        text(
            """SELECT i.id, i.state, i.resource_id, i.warnings, r.type AS resource_type
               FROM ingestion_items i LEFT JOIN resources r ON r.workspace_id = i.workspace_id AND r.id = i.resource_id
               WHERE i.workspace_id = :ws AND i.ingestion_id = :id ORDER BY i.ordinal"""
        ),
        {"ws": ctx.principal.workspace_id, "id": ingestion_id},
    ).all()
    return schemas.IngestionStatus(
        id=ingestion_id,
        status=row.state,
        items=[
            schemas.IngestionItem(
                id=i.id,
                status=i.state,
                resource_id=i.resource_id,
                warnings=list(i.warnings),
                resource_type=i.resource_type,
            )
            for i in items
        ],
        total=len(items),
    )
