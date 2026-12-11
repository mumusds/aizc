"""listContentVersions, activateContentVersion (T027, ADR-078 point 4; docs/07 section 2, docs/06 section 4): a
resource's content versions, and one of them made its current one again.

- list: a resource of the caller's workspace, in any state (as getResource reads it): its validated versions, newest
  first, each with when it was made, the parser that made it, its content hash and whether it is the current one. A
  version not validated (a candidate, a rejected one) is no body of the resource's and cannot be made current: not
  listed. A secret has none. Another workspace's resource, or none: 404 not_found.
- activate: If-Match the resource's revision (412 otherwise; 404 first for another workspace's resource or none). An
  id of no version of this resource's: 404 not_found; a version not validated: 409 invalid_state. The version is
  made current in one transaction with the resource's revision one more (docs/06 section 4), its file
  (raw_artifact_id) made the resource's original when it has one, so the original downloads as what the body was read
  from (ADR-084 point 4, R5-04), and the resource's annotations moved to it where each can be placed for sure
  (annotating.relocate, ADR-078 point 3). The resource is
  answered as getResource answers it. The version that is current already: nothing is written, the resource as it is.

The resource's row is taken first (FOR UPDATE), as every writer of its current version takes it (the stages that make
one current, and a new or changed annotation, which waits for it): then its annotations. A caller signed out while it
waited for the row is 401 (still_signed_in). Bodies are not cached on the way.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response
from sqlalchemy import text

from app import annotating, precondition
from app.api import schemas
from app.api.resource import RESOURCE, Resource
from app.auth import AuthContext, authenticated_transaction, policy, still_signed_in
from app.errors import ApiError

router = APIRouter()

LIST = policy("listContentVersions", scopes=("resource:read",))
ACTIVATE = policy("activateContentVersion", scopes=("resource:write",))
HEADERS = {"Cache-Control": "private, no-store"}
VERSIONS = text(
    """SELECT v.id, v.created_at, v.parser_version, v.content_hash, v.id = r.current_version_id AS is_current
       FROM resources r
       JOIN content_versions v ON v.workspace_id = r.workspace_id AND v.resource_id = r.id AND v.status = 'validated'
       WHERE r.workspace_id = :ws AND r.id = :id
       ORDER BY v.created_at DESC, v.id DESC"""
)


@router.get("/api/v1/resources/{id}/versions", operation_id="listContentVersions")
def list_versions(
    resource: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(LIST), scope="function")],
    response: Response,
) -> schemas.Versions:
    ws = ctx.principal.workspace_id
    if (
        ctx.conn.execute(
            text("SELECT 1 FROM resources WHERE workspace_id = :ws AND id = :id"), {"ws": ws, "id": resource}
        ).one_or_none()
        is None
    ):
        raise ApiError("not_found")
    rows = ctx.conn.execute(VERSIONS, {"ws": ws, "id": resource}).all()
    response.headers.update(HEADERS)
    return schemas.Versions(items=[schemas.VersionInfo.model_validate(row._asdict()) for row in rows])


@router.post("/api/v1/resources/{id}/versions/{version_id}/activate", operation_id="activateContentVersion")
def activate_version(
    resource: Annotated[schemas.Uuid, Path(alias="id")],
    version: Annotated[schemas.Uuid, Path(alias="version_id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(ACTIVATE), scope="function")],
    if_match: Annotated[str, Depends(precondition.if_match)],
    response: Response,
) -> Resource:
    ws = ctx.principal.workspace_id
    held = ctx.conn.execute(
        text("SELECT current_version_id, revision FROM resources WHERE workspace_id = :ws AND id = :id FOR UPDATE"),
        {"ws": ws, "id": resource},
    ).one_or_none()
    still_signed_in(ctx.conn, ctx.principal)  # after the lock it may have waited for, before anything found under it
    if held is None:
        raise ApiError("not_found")
    precondition.require(if_match, held.revision)
    status = ctx.conn.execute(
        text("SELECT status FROM content_versions WHERE workspace_id = :ws AND resource_id = :r AND id = :v"),
        {"ws": ws, "r": resource, "v": version},
    ).scalar_one_or_none()
    if status is None:
        raise ApiError("not_found")
    if status != "validated":
        raise ApiError("invalid_state", "只能恢复已验证的版本。")
    if version != held.current_version_id:
        ctx.conn.execute(
            text(
                """UPDATE resources r SET current_version_id = v.id,
                          source_artifact_id = COALESCE(v.raw_artifact_id, r.source_artifact_id),
                          revision = r.revision + 1, updated_at = now()
                   FROM content_versions v
                   WHERE r.workspace_id = :ws AND r.id = :id AND v.workspace_id = r.workspace_id AND v.id = :v"""
            ),
            {"ws": ws, "id": resource, "v": version},
        )
        annotating.relocate(ctx.conn, ws, resource, version)
    row = ctx.conn.execute(RESOURCE, {"ws": ws, "id": resource}).one()
    response.headers.update(HEADERS)
    return Resource.model_validate(row._asdict())
