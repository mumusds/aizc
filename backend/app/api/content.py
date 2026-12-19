"""getContent (docs/07 sections 2 and 3, ADR-069): a resource's content version, as its Canonical AST.

A session, or an access token with resource:read, reads a version of a resource of its own workspace: the one asked
for (`version_id`, whatever its status: a version kept is the resource's history), else the resource's current one.
A resource of another workspace or none, one with no version yet, an id of no version of it: the same 404 not_found,
never saying which. A resource in the trash reads as any other (it may be restored; getAsset reads its original too).
The document is sent as the version holds it (written checked, canonical.checked), not cached; nor are this
operation's own 404 and 422 (the version may be written later, as ADR-051 point 3). A query parameter outside the
contract is a 422, never read as none given (docs/07 section 7). `format=markdown` is a later slice's (ADR-069 point
4): 422 till then. A read writes nothing (point 3).
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy
from app.errors import ApiError

router = APIRouter()

READ = policy("getContent", scopes=("resource:read",))
HEADERS = {"Cache-Control": "private, no-store"}  # a private body: kept by no cache on the way (as getAsset)


class ContentQuery(schemas.Body):
    """The operation's query parameters and no other: an unknown one (a misspelt versionId, say) is a 422."""

    version_id: schemas.Uuid | None = None
    format: Literal["ast", "markdown"] = "ast"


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
    query: Annotated[ContentQuery, Query()],
) -> JSONResponse:
    if query.format == "markdown":
        raise ApiError(
            "invalid_request", "正文还不能导出成 Markdown。", details={"fields": ["query.format"]}, headers=HEADERS
        )
    params = {"ws": ctx.principal.workspace_id, "id": resource_id, "version": query.version_id}
    found = ctx.conn.execute(VERSION, params).one_or_none()
    if found is None:
        raise ApiError("not_found", headers=HEADERS)
    return JSONResponse(found.canonical_ast, headers=HEADERS)
