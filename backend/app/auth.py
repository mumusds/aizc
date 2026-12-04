"""Who is calling, what they may do, and the transaction their request runs in.

Every operation declares a Policy that mirrors its contract entry (security and x-required-scopes in
contracts/openapi.yaml); tests/contract checks the two agree. Credentials:

- Browser session: the tv_session cookie (HttpOnly, Secure, SameSite=Lax). Writes also need the X-CSRF-Token
  header and an Origin equal to public_origin.
- Personal access token: Authorization: Bearer, limited to the scopes it was created with.

The workspace and user of the request come from the credential only, and are set for the request's transaction
with set_config(..., true), which PostgreSQL drops at COMMIT or ROLLBACK.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal
from uuid import UUID

from fastapi import Request
from sqlalchemy import Connection, Engine, text

from app.config import AppConfig
from app.db import set_context
from app.errors import ApiError, unauthenticated
from app.security.credentials import CSRF_HEADER, SESSION_COOKIE, csrf_token, digest, same

# contracts/enums.json scopes, minus instance:admin, which only an administrator's browser session carries.
TOKEN_SCOPES = frozenset(
    {
        "ingest:write",
        "resource:read",
        "resource:write",
        "resource:delete",
        "search:read",
        "jobs:read",
        "export:write",
        "settings:admin",
        "vault:read",
        "vault:write",
        "reminder:read",
        "reminder:write",
        "import:write",
        "usage:read",
    }
)
INSTANCE_ADMIN = "instance:admin"
SESSION_LIFETIME = timedelta(days=30)
LAST_SEEN_RESOLUTION = timedelta(minutes=5)  # how stale sessions.last_seen_at may get before a request refreshes it
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

Access = Literal["public", "session", "any"]


@dataclass(frozen=True)
class Policy:
    """public: no credential; session: browser session only; any: session or token."""

    operation_id: str
    access: Access = "any"
    scopes: tuple[str, ...] = ()


POLICIES: dict[str, Policy] = {}


def policy(operation_id: str, *, access: Access = "any", scopes: tuple[str, ...] = ()) -> Policy:
    if operation_id in POLICIES:
        raise ValueError(f"duplicate policy for {operation_id}")
    POLICIES[operation_id] = p = Policy(operation_id, access, scopes)
    return p


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    workspace_id: UUID
    is_admin: bool
    scopes: frozenset[str]
    session_id: UUID | None = None
    token_id: UUID | None = None
    csrf_token: str = ""


@dataclass(frozen=True)
class PublicContext:
    conn: Connection
    request: Request
    config: AppConfig


@dataclass(frozen=True)
class AuthContext(PublicContext):
    principal: Principal


def session_scopes(is_admin: bool) -> frozenset[str]:
    return TOKEN_SCOPES | {INSTANCE_ADMIN} if is_admin else TOKEN_SCOPES


def check_origin(request: Request, config: AppConfig, *, required: bool) -> None:
    origin = request.headers.get("origin")
    if origin is None and not required:
        return
    if origin is None or origin.lower() != config.public_origin:
        raise ApiError("origin_mismatch")


def _session_principal(conn: Connection, secret: str) -> Principal:
    row = conn.execute(
        text(
            """SELECT s.id, s.workspace_id, s.user_id, u.is_admin
               FROM sessions s
               JOIN users u ON u.id = s.user_id
               JOIN workspaces w ON w.id = s.workspace_id
               WHERE s.secret_hash = :hash AND s.revoked_at IS NULL AND s.expires_at > now()
                 AND u.disabled_at IS NULL AND w.disabled_at IS NULL"""
        ),
        {"hash": digest(secret)},
    ).one_or_none()
    if row is None:
        raise unauthenticated()
    return Principal(
        user_id=row.user_id,
        workspace_id=row.workspace_id,
        is_admin=row.is_admin,
        scopes=session_scopes(row.is_admin),
        session_id=row.id,
        csrf_token=csrf_token(secret),
    )


def _token_principal(conn: Connection, token: str) -> Principal:
    row = conn.execute(
        text(
            """SELECT t.id, t.workspace_id, t.user_id, t.scopes, u.is_admin
               FROM api_tokens t
               JOIN users u ON u.id = t.user_id
               JOIN workspaces w ON w.id = t.workspace_id
               WHERE t.token_hash = :hash AND t.revoked_at IS NULL AND t.expires_at > now()
                 AND u.disabled_at IS NULL AND w.disabled_at IS NULL"""
        ),
        {"hash": digest(token)},
    ).one_or_none()
    if row is None:
        raise unauthenticated()
    return Principal(
        user_id=row.user_id,
        workspace_id=row.workspace_id,
        is_admin=row.is_admin,
        scopes=frozenset(row.scopes) & TOKEN_SCOPES,
        token_id=row.id,
    )


def authenticate(conn: Connection, request: Request, config: AppConfig, rule: Policy) -> Principal:
    authorization = request.headers.get("authorization")
    if authorization is not None:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise unauthenticated()
        principal = _token_principal(conn, token.strip())
        if rule.access == "session":
            raise ApiError("session_required")
    else:
        secret = request.cookies.get(SESSION_COOKIE)
        if not secret:
            raise unauthenticated()
        principal = _session_principal(conn, secret)
        if request.method not in SAFE_METHODS:
            check_origin(request, config, required=True)
            if not same(request.headers.get(CSRF_HEADER, ""), principal.csrf_token):
                raise ApiError("csrf_failed")
    missing = set(rule.scopes) - principal.scopes
    if missing:
        raise ApiError("insufficient_scope", details={"required_scopes": sorted(rule.scopes)})
    return principal


def _engine(request: Request) -> Engine:
    engine: Engine = request.app.state.engine
    return engine


def _config(request: Request) -> AppConfig:
    config: AppConfig = request.app.state.config
    return config


def public_transaction(rule: Policy) -> Callable[[Request], Iterator[PublicContext]]:
    if rule.access != "public":
        raise ValueError(f"{rule.operation_id} is not public")

    def dependency(request: Request) -> Iterator[PublicContext]:
        config = _config(request)
        # No cookie yet, so no CSRF token; a browser still always sends Origin, which must be ours.
        check_origin(request, config, required=False)
        with _engine(request).begin() as conn:
            yield PublicContext(conn, request, config)

    return dependency


def authenticated_transaction(rule: Policy) -> Callable[[Request], Iterator[AuthContext]]:
    if rule.access == "public":
        raise ValueError(f"{rule.operation_id} is public")

    def dependency(request: Request) -> Iterator[AuthContext]:
        config = _config(request)
        with _engine(request).begin() as conn:
            principal = authenticate(conn, request, config, rule)
            set_context(conn, workspace_id=principal.workspace_id, user_id=principal.user_id)
            yield AuthContext(conn, request, config, principal)
            if principal.session_id is not None:  # the request's last statement, see touch_session
                touch_session(conn, principal.session_id)

    return dependency


# The credential's row, held until the request commits (still_signed_in). Taken in a statement of its own: a statement
# that waits for a row lock does not check its conditions again when the holder rolls back, so a credential that ran
# out during the wait would still pass a check made in the waiting statement (as the jobs' LOCK, app.jobs).
SESSION_ROW = text("SELECT 1 FROM sessions WHERE id = :id FOR NO KEY UPDATE")
TOKEN_ROW = text("SELECT 1 FROM api_tokens WHERE id = :id FOR NO KEY UPDATE")
# What authentication asked of the credential, asked again on the clock once its row is held: not revoked, not run
# out, its user and workspace not disabled.
SESSION_STILL_VALID = text(
    """SELECT EXISTS (SELECT 1 FROM sessions s
                      JOIN users u ON u.id = s.user_id
                      JOIN workspaces w ON w.id = s.workspace_id
                      WHERE s.id = :id AND s.revoked_at IS NULL AND s.expires_at > clock_timestamp()
                        AND u.disabled_at IS NULL AND w.disabled_at IS NULL)"""
)
TOKEN_STILL_VALID = text(
    """SELECT EXISTS (SELECT 1 FROM api_tokens t
                      JOIN users u ON u.id = t.user_id
                      JOIN workspaces w ON w.id = t.workspace_id
                      WHERE t.id = :id AND t.revoked_at IS NULL AND t.expires_at > clock_timestamp()
                        AND u.disabled_at IS NULL AND w.disabled_at IS NULL)"""
)


def still_signed_in(conn: Connection, principal: Principal) -> None:
    """For a request that waited on a lock after it was authenticated: 401 if its session, or its access token, was
    revoked meanwhile, or ran out (on the clock, not the transaction's start), or its user or workspace was disabled. A
    writer that waited checks this before it writes, and before it answers anything it found under the lock.

    The credential's row is taken first and held until the request commits: a revocation already under way is waited
    for, and the check, a statement of its own after it, sees it, or sees the credential ran out during the wait; a
    revocation that comes after waits for this request. So nothing is written after a revocation that came first, and
    the session's use, recorded last (touch_session), no longer waits for one. Its user's row is not taken: a request
    that takes it (a password change, the language preference) takes it before any session row."""
    if principal.session_id is not None:
        row, still, ident = SESSION_ROW, SESSION_STILL_VALID, principal.session_id
    elif principal.token_id is not None:
        row, still, ident = TOKEN_ROW, TOKEN_STILL_VALID, principal.token_id
    else:
        return
    conn.execute(row, {"id": ident})
    if not conn.execute(still, {"id": ident}).scalar_one():
        raise unauthenticated()


def touch_session(conn: Connection, session_id: UUID) -> None:
    """Records that the session was used, at most every LAST_SEEN_RESOLUTION.

    It locks the session row, so it comes last in the request: a request takes a user's row (logins, password
    changes, revoking a session, the language preference) before any session row, and the writers of a user's
    sessions take the user row first, so no two requests wait on each other. listSessions shows the time this will
    record for the current session.
    """
    conn.execute(
        text("UPDATE sessions SET last_seen_at = now() WHERE id = :id AND last_seen_at < now() - :stale"),
        {"id": session_id, "stale": LAST_SEEN_RESOLUTION},
    )
