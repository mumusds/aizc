"""listAnnotations, createAnnotation, updateAnnotation, deleteAnnotation (T027, ADR-078; docs/07): a resource's
highlights and notes, each anchored on a quote in one block of one of its versions (app.annotating).

- list: a resource of the caller's workspace, in any state (as getResource reads it), its annotations in the order
  they were made, each with its anchor state; another workspace's resource or none: 404 not_found.
- create: on the resource's current version only. A version that is the resource's but not its current one is
  history, read but not written on: 409 invalid_state; an id of no version of it (a secret has none): 404 not_found.
  The block must be one that is anchored and hold the quote with its prefix before it and its suffix after it, else
  422 invalid_request naming the fields; an empty quote highlights nothing (422 too). 201, exact.
- update: the whole anchor again with If-Match the annotation's revision (412 otherwise): the note and colour as sent;
  an anchor other than the one it has is a new anchor, checked as one is when made, and exact (how a user places one
  that waits for them, needs_action); the same anchor keeps its state. Its revision is one more.
- delete: If-Match its revision; 200 ok.

A create or an update takes the resource's row (FOR SHARE) before it reads the current version or the annotation: a
version being made current, and the annotations being moved to it (annotating.relocate, in that same transaction,
which takes the resource's row first too), are waited for, so no annotation is anchored on a version that has just
stopped being the current one, and no two writes wait for each other. A write that may have waited for a lock checks
its caller is still signed in right after it (still_signed_in): one signed out meanwhile is 401, and learns nothing of
what it waited for. A NUL is no character the database keeps: in a
note it is 422 (in the anchor it cannot be in the block, 422 as well). Bodies are not cached on the way.
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Response
from sqlalchemy import Connection, Row, text

from app import annotating, precondition
from app.api import schemas
from app.auth import AuthContext, Principal, authenticated_transaction, policy, still_signed_in
from app.errors import ApiError

router = APIRouter()

LIST = policy("listAnnotations", scopes=("resource:read",))
CREATE = policy("createAnnotation", scopes=("resource:write",))
UPDATE = policy("updateAnnotation", scopes=("resource:write",))
DELETE = policy("deleteAnnotation", scopes=("resource:write",))
HEADERS = {"Cache-Control": "private, no-store"}
ANCHOR = ("version_id", "block_id", "quote", "prefix", "suffix")
COLUMNS = "id, resource_id, version_id, block_id, quote, prefix, suffix, note, color, anchor_state, revision"


def _shown(row: Row[Any]) -> schemas.Annotation:
    anchor = {field: getattr(row, field) for field in (*ANCHOR, "note", "color")}
    anchor["version_id"] = str(row.version_id)  # the body's type, which takes the hyphenated text a request holds
    return schemas.Annotation(
        id=row.id,
        resource_id=row.resource_id,
        anchor=schemas.AnnotationWrite.model_validate(anchor),
        anchor_state=row.anchor_state,
        revision=row.revision,
    )


def _checked(conn: Connection, p: Principal, resource: UUID, body: schemas.AnnotationWrite) -> None:
    """A new anchor: on the resource's current version, its quote in an anchored block with its words around it."""
    ws = p.workspace_id
    if "\x00" in body.note:
        raise ApiError("invalid_request", details={"fields": ["body.note"]})
    held = conn.execute(
        text("SELECT current_version_id FROM resources WHERE workspace_id = :ws AND id = :r FOR SHARE"),
        {"ws": ws, "r": resource},
    ).one_or_none()
    still_signed_in(conn, p)  # after the lock it may have waited for, before anything found under it is answered
    if held is None:
        raise ApiError("not_found")
    document = conn.execute(
        text("SELECT canonical_ast FROM content_versions WHERE workspace_id = :ws AND resource_id = :r AND id = :v"),
        {"ws": ws, "r": resource, "v": body.version_id},
    ).scalar_one_or_none()
    if document is None:
        raise ApiError("not_found")
    if body.version_id != held.current_version_id:
        raise ApiError("invalid_state", "只能在当前版本上高亮。")
    block = annotating.texts(document).get(body.block_id)
    if block is None:
        raise ApiError("invalid_request", details={"fields": ["body.block_id"]})
    if not annotating.anchored(block, body.quote, body.prefix, body.suffix):
        raise ApiError("invalid_request", details={"fields": ["body.quote", "body.prefix", "body.suffix"]})


def _locked(conn: Connection, p: Principal, annotation: UUID, if_match: str) -> Row[Any]:
    row = conn.execute(
        text(f"SELECT {COLUMNS} FROM annotations WHERE workspace_id = :ws AND id = :id FOR UPDATE"),  # noqa: S608
        {"ws": p.workspace_id, "id": annotation},
    ).one_or_none()
    still_signed_in(conn, p)  # after the lock it may have waited for, before anything found under it is answered
    if row is None:
        raise ApiError("not_found")
    precondition.require(if_match, row.revision)
    return row


@router.get("/api/v1/resources/{id}/annotations", operation_id="listAnnotations")
def list_annotations(
    resource: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(LIST), scope="function")],
    response: Response,
) -> schemas.Annotations:
    ws = ctx.principal.workspace_id
    if (
        ctx.conn.execute(
            text("SELECT 1 FROM resources WHERE workspace_id = :ws AND id = :r"), {"ws": ws, "r": resource}
        ).one_or_none()
        is None
    ):
        raise ApiError("not_found")
    rows = ctx.conn.execute(
        text(
            f"""SELECT {COLUMNS} FROM annotations WHERE workspace_id = :ws AND resource_id = :r
                ORDER BY created_at, id"""  # noqa: S608  # COLUMNS is constant SQL
        ),
        {"ws": ws, "r": resource},
    ).all()
    response.headers.update(HEADERS)
    return schemas.Annotations(items=[_shown(row) for row in rows])


@router.post("/api/v1/resources/{id}/annotations", operation_id="createAnnotation", status_code=201)
def create_annotation(
    resource: Annotated[schemas.Uuid, Path(alias="id")],
    body: schemas.AnnotationWrite,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(CREATE), scope="function")],
    response: Response,
) -> schemas.Annotation:
    ws = ctx.principal.workspace_id
    _checked(ctx.conn, ctx.principal, resource, body)
    row = ctx.conn.execute(
        text(
            f"""INSERT INTO annotations(workspace_id, resource_id, version_id, block_id, quote, prefix, suffix, note,
                                        color)
                VALUES (:ws, :r, :version_id, :block_id, :quote, :prefix, :suffix, :note, :color)
                RETURNING {COLUMNS}"""  # noqa: S608  # COLUMNS is constant SQL
        ),
        {"ws": ws, "r": resource, **body.model_dump()},
    ).one()
    response.headers.update(HEADERS)
    return _shown(row)


@router.patch("/api/v1/annotations/{id}", operation_id="updateAnnotation")
def update_annotation(
    annotation: Annotated[schemas.Uuid, Path(alias="id")],
    body: schemas.AnnotationWrite,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(UPDATE), scope="function")],
    if_match: Annotated[str, Depends(precondition.if_match)],
    response: Response,
) -> schemas.Annotation:
    ws = ctx.principal.workspace_id
    # The resource first, then the annotation: the order relocate takes them in (the resource made current, then its
    # annotations), so two writes never wait for each other.
    owner = ctx.conn.execute(
        text("SELECT resource_id FROM annotations WHERE workspace_id = :ws AND id = :id"), {"ws": ws, "id": annotation}
    ).scalar_one_or_none()
    if owner is None:
        raise ApiError("not_found")
    ctx.conn.execute(
        text("SELECT 1 FROM resources WHERE workspace_id = :ws AND id = :r FOR SHARE"), {"ws": ws, "r": owner}
    )
    row = _locked(ctx.conn, ctx.principal, annotation, if_match)
    moved = any(getattr(row, field) != getattr(body, field) for field in ANCHOR)
    if moved:
        _checked(ctx.conn, ctx.principal, row.resource_id, body)
    elif "\x00" in body.note:
        raise ApiError("invalid_request", details={"fields": ["body.note"]})
    updated = ctx.conn.execute(
        text(
            f"""UPDATE annotations SET version_id = :version_id, block_id = :block_id, quote = :quote,
                       prefix = :prefix, suffix = :suffix, note = :note, color = :color,
                       anchor_state = CASE WHEN :moved THEN 'exact' ELSE anchor_state END,
                       revision = revision + 1, updated_at = now()
                WHERE workspace_id = :ws AND id = :id RETURNING {COLUMNS}"""  # noqa: S608  # COLUMNS is constant SQL
        ),
        {"ws": ws, "id": annotation, "moved": moved, **body.model_dump()},
    ).one()
    response.headers.update(HEADERS)
    return _shown(updated)


@router.delete("/api/v1/annotations/{id}", operation_id="deleteAnnotation")
def delete_annotation(
    annotation: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(DELETE), scope="function")],
    if_match: Annotated[str, Depends(precondition.if_match)],
) -> schemas.OK:
    ws = ctx.principal.workspace_id
    _locked(ctx.conn, ctx.principal, annotation, if_match)
    ctx.conn.execute(
        text("DELETE FROM annotations WHERE workspace_id = :ws AND id = :id"), {"ws": ws, "id": annotation}
    )
    return schemas.OK(ok=True)
