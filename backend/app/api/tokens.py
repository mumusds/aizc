"""Personal access tokens: listTokens, createToken, revokeToken (R025).

Only the SHA-256 digest is stored; the plaintext is returned once, by createToken. A token can never be given
instance:admin (the database also forbids it), and a token may only create tokens within its own scopes.
"""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy
from app.errors import ApiError, not_found
from app.security.credentials import digest, new_api_token

router = APIRouter()

LIST_TOKENS = policy("listTokens", scopes=("settings:admin",))
CREATE_TOKEN = policy("createToken", scopes=("settings:admin",))
REVOKE_TOKEN = policy("revokeToken", scopes=("settings:admin",))


@router.get("/api/v1/tokens", operation_id="listTokens")
def list_tokens(
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(LIST_TOKENS), scope="function")],
) -> schemas.Tokens:
    p = ctx.principal
    rows = ctx.conn.execute(
        text(
            """SELECT id, name, scopes, expires_at, revoked_at IS NOT NULL AS revoked FROM api_tokens
               WHERE workspace_id = :ws AND user_id = :user ORDER BY created_at DESC"""
        ),
        {"ws": p.workspace_id, "user": p.user_id},
    ).all()
    return schemas.Tokens(
        items=[
            schemas.TokenInfo(id=r.id, name=r.name, scopes=r.scopes, expires_at=r.expires_at, revoked=r.revoked)
            for r in rows
        ]
    )


@router.post("/api/v1/tokens", operation_id="createToken", status_code=201)
def create_token(
    body: schemas.TokenRequest,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(CREATE_TOKEN), scope="function")],
) -> schemas.TokenCreated:
    p = ctx.principal
    beyond = set(body.scopes) - p.scopes
    if beyond:
        raise ApiError(
            403, "insufficient_scope", "不能授予自己没有的权限。", details={"required_scopes": sorted(beyond)}
        )
    if body.expires_at <= datetime.now(UTC):
        raise ApiError(422, "invalid_request", "过期时间必须晚于现在。", details={"fields": ["body.expires_at"]})
    token = new_api_token()
    row = ctx.conn.execute(
        text(
            """INSERT INTO api_tokens(workspace_id, user_id, name, token_hash, scopes, expires_at)
               VALUES (:ws, :user, :name, :hash, :scopes, :expires)
               RETURNING id, name, scopes, expires_at"""
        ),
        {
            "ws": p.workspace_id,
            "user": p.user_id,
            "name": body.name,
            "hash": digest(token),
            "scopes": list(body.scopes),
            "expires": body.expires_at,
        },
    ).one()
    info = schemas.TokenInfo(id=row.id, name=row.name, scopes=row.scopes, expires_at=row.expires_at, revoked=False)
    return schemas.TokenCreated(token=token, info=info)


@router.delete("/api/v1/tokens/{id}", operation_id="revokeToken")
def revoke_token(
    id: UUID, ctx: Annotated[AuthContext, Depends(authenticated_transaction(REVOKE_TOKEN), scope="function")]
) -> schemas.OK:
    """Takes effect at once: the next request with the token is refused. Revoking twice is not an error."""
    p = ctx.principal
    found = ctx.conn.execute(
        text(
            """UPDATE api_tokens SET revoked_at = coalesce(revoked_at, now())
               WHERE id = :id AND workspace_id = :ws AND user_id = :user RETURNING id"""
        ),
        {"id": id, "ws": p.workspace_id, "user": p.user_id},
    ).one_or_none()
    if found is None:
        raise not_found()
    return schemas.OK(ok=True)
