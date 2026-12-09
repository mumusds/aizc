"""getContent (docs/07 sections 2 and 3, ADR-069): a resource's content version, as its Canonical AST.

A session, or an access token with resource:read, reads a version of a resource of its own workspace: the one asked
for (`version_id`, whatever its status: a version kept is the resource's history), else the resource's current one.
A resource of another workspace or none, one with no version yet, an id of no version of it: the same 404 not_found,
never saying which. A resource in the trash reads as any other (it may be restored; getAsset reads its original too).
The document is sent as the version holds it (written checked, canonical.checked), not cached; `format=markdown`
sends it as Markdown instead (content.export, ADR-072), `text/markdown` in UTF-8, not cached either.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text

from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy
from app.content import export
from app.errors import ApiError

router = APIRouter()

READ = policy("getContent", scopes=("resource:read",))
HEADERS = {"Cache-Control": "private, no-store"}  # a private body: kept by no cache on the way (as getAsset)
MARKDOWN = "text/markdown; charset=utf-8"
VERSION = text(
    """SELECT v.canonical_ast FROM resources r
       JOIN content_versions v ON v.workspace_id = r.workspace_id AND v.resource_id = r.id
                              AND v.id = COALESCE(CAST(:version AS uuid), r.current_version_id)
       WHERE r.workspace_id = :ws AND r.id = :id"""
)


@router.get("/api/v1/resources/{id}/content", operation_id="getContent")
def get_content(
    resource_id: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(READ), scope="function")],
    version_id: Annotated[schemas.Uuid | None, Query()] = None,
    form: Annotated[Literal["ast", "markdown"], Query(alias="format")] = "ast",
) -> Response:
    params = {"ws": ctx.principal.workspace_id, "id": resource_id, "version": version_id}
    found = ctx.conn.execute(VERSION, params).one_or_none()
    if found is None:
        raise ApiError("not_found")
    if form == "markdown":
        return Response(export.markdown(found.canonical_ast), media_type=MARKDOWN, headers=HEADERS)
    return JSONResponse(found.canonical_ast, headers=HEADERS)
