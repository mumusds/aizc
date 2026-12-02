"""Auth operations: bootstrap, login, logout, currentUser, changePassword, listSessions, revokeSession (R025)."""

import re
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import Connection, text

from app.api import schemas
from app.auth import (
    LAST_SEEN_RESOLUTION,
    SESSION_LIFETIME,
    AuthContext,
    PublicContext,
    authenticated_transaction,
    policy,
    public_transaction,
)
from app.db import set_context
from app.errors import ApiError, not_found, rate_limited, unauthenticated
from app.security.credentials import SESSION_COOKIE, csrf_token, digest, new_session_secret, same
from app.security.passwords import hash_password, needs_rehash, verify_password
from app.security.ratelimit import FailureLimiter

router = APIRouter()

BOOTSTRAP = policy("bootstrap", access="public")
LOGIN = policy("login", access="public")
LOGOUT = policy("logout")
CURRENT_USER = policy("currentUser")
CHANGE_PASSWORD = policy("changePassword", access="session")
LIST_SESSIONS = policy("listSessions", access="session")
REVOKE_SESSION = policy("revokeSession", access="session")

BOOTSTRAP_LOCK = 0x7465_6368_7661_756C  # pg_advisory_xact_lock key: one bootstrap at a time
FAILURE_WINDOW_SECONDS = 15 * 60


@dataclass(frozen=True)
class Limiters:
    login_user: FailureLimiter
    login_ip: FailureLimiter
    bootstrap_ip: FailureLimiter
    password_user: FailureLimiter

    @classmethod
    def default(cls) -> "Limiters":
        return cls(
            login_user=FailureLimiter(5, FAILURE_WINDOW_SECONDS),
            login_ip=FailureLimiter(50, FAILURE_WINDOW_SECONDS),
            bootstrap_ip=FailureLimiter(10, FAILURE_WINDOW_SECONDS),
            password_user=FailureLimiter(5, FAILURE_WINDOW_SECONDS),
        )


def limiters(request: Request) -> Limiters:
    value: Limiters = request.app.state.limiters
    return value


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


_BROWSERS = (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari"))
_SYSTEMS = (
    ("iPhone", "iOS"),
    ("iPad", "iPadOS"),
    ("Android", "Android"),
    ("Windows", "Windows"),
    ("Mac OS X", "macOS"),
    ("CrOS", "ChromeOS"),
    ("Linux", "Linux"),
)


def describe_client(user_agent: str | None) -> str:
    """A short device label for the session list, e.g. "Firefox · macOS" (contract Session.client)."""
    ua = user_agent or ""
    browser = next((name for marker, name in _BROWSERS if marker in ua), None)
    system = next((name for marker, name in _SYSTEMS if marker in ua), None)
    if browser or system:
        return " · ".join(part for part in (browser, system) if part)
    product = re.match(r"[A-Za-z][A-Za-z0-9._-]{0,39}", ua)
    return product.group(0) if product else ""


def user_body(conn: Connection, *, user_id: UUID, workspace_id: UUID, csrf: str) -> schemas.User:
    """Requires the transaction's context to be set: vault keys are visible to their owner only."""
    row = conn.execute(
        text("SELECT username, email, display_name, locale, is_admin FROM users WHERE id = :id"), {"id": user_id}
    ).one()
    vault = conn.execute(
        text("SELECT EXISTS (SELECT 1 FROM user_keys WHERE owner_user_id = :id AND state = 'active')"), {"id": user_id}
    ).scalar_one()
    return schemas.User(
        id=user_id,
        username=row.username,
        workspace_id=workspace_id,
        csrf_token=csrf,
        email=row.email,
        display_name=row.display_name,
        locale=row.locale,
        is_admin=row.is_admin,
        vault_configured=vault,
    )


def start_session(ctx: PublicContext, response: Response, *, user_id: UUID, workspace_id: UUID) -> str:
    secret = new_session_secret()
    ctx.conn.execute(
        text(
            """INSERT INTO sessions(workspace_id, user_id, secret_hash, expires_at, client)
               VALUES (:ws, :user, :hash, now() + :lifetime, :client)"""
        ),
        {
            "ws": workspace_id,
            "user": user_id,
            "hash": digest(secret),
            "lifetime": SESSION_LIFETIME,
            "client": describe_client(ctx.request.headers.get("user-agent")),
        },
    )
    response.set_cookie(
        SESSION_COOKIE,
        secret,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )
    set_context(ctx.conn, workspace_id=workspace_id, user_id=user_id)
    return csrf_token(secret)


def end_session(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")


@router.post("/api/v1/auth/bootstrap", operation_id="bootstrap", status_code=201)
def bootstrap(
    body: schemas.BootstrapRequest,
    response: Response,
    ctx: Annotated[PublicContext, Depends(public_transaction(BOOTSTRAP), scope="function")],
) -> schemas.User:
    """Create the first administrator with the one-time secret from app_config.json; refused once any user exists."""
    limiter, key = limiters(ctx.request).bootstrap_ip, client_ip(ctx.request)
    if (wait := limiter.retry_after(key)) is not None:
        raise rate_limited(wait)
    expected = ctx.config.bootstrap_secret
    if expected is None or not same(body.bootstrap_secret, expected):
        limiter.failure(key)
        raise ApiError("bootstrap_forbidden")
    conn = ctx.conn
    conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": BOOTSTRAP_LOCK})
    if conn.execute(text("SELECT EXISTS (SELECT 1 FROM users)")).scalar_one():
        raise ApiError("already_initialized")
    workspace_id = conn.execute(
        text("INSERT INTO workspaces(name) VALUES (:name) RETURNING id"), {"name": body.username}
    ).scalar_one()
    user_id = conn.execute(
        text("INSERT INTO users(username, password_hash, is_admin) VALUES (:name, :hash, true) RETURNING id"),
        {"name": body.username, "hash": hash_password(body.password)},
    ).scalar_one()
    conn.execute(
        text("INSERT INTO memberships(workspace_id, user_id, role) VALUES (:ws, :user, 'owner')"),
        {"ws": workspace_id, "user": user_id},
    )
    csrf = start_session(ctx, response, user_id=user_id, workspace_id=workspace_id)
    return user_body(conn, user_id=user_id, workspace_id=workspace_id, csrf=csrf)


@router.post("/api/v1/auth/login", operation_id="login")
def login(
    body: schemas.LoginRequest,
    response: Response,
    ctx: Annotated[PublicContext, Depends(public_transaction(LOGIN), scope="function")],
) -> schemas.User:
    """Same answer for an unknown user, a wrong password and a disabled account, and the same Argon2 work for each."""
    limits = limiters(ctx.request)
    user_key, ip_key = body.username.casefold(), client_ip(ctx.request)
    for limiter, key in ((limits.login_user, user_key), (limits.login_ip, ip_key)):
        if (wait := limiter.retry_after(key)) is not None:
            raise rate_limited(wait)
    conn = ctx.conn
    user = conn.execute(LOGIN_USER, {"name": body.username}).one_or_none()
    stored = user.password_hash if user is not None and user.workspace_id is not None else None
    # Checked without a lock, the same for every outcome, so neither timing nor waiting reveals an account. Only a
    # login that passed takes the user row, as a password change does, and confirms under it: a change that committed
    # meanwhile is checked against, and a change that comes after sees this login's session to revoke.
    verified = verify_password(stored, body.password)  # always runs, so timing does not reveal unknown users
    if user is not None and verified:
        locked = conn.execute(text(LOGIN_USER.text + " FOR NO KEY UPDATE OF u"), {"name": body.username}).one_or_none()
        if locked is None or locked.id != user.id or locked.workspace_id is None:
            verified = False
        elif locked.password_hash != user.password_hash:
            verified = verify_password(locked.password_hash, body.password)
        user = locked
    if user is None or not verified:
        limits.login_user.failure(user_key)
        limits.login_ip.failure(ip_key)
        raise ApiError("invalid_credentials")
    limits.login_user.clear(user_key)
    if needs_rehash(user.password_hash):
        conn.execute(
            text("UPDATE users SET password_hash = :hash WHERE id = :id"),
            {"hash": hash_password(body.password), "id": user.id},
        )
    conn.execute(text("UPDATE users SET last_login_at = now() WHERE id = :id"), {"id": user.id})
    csrf = start_session(ctx, response, user_id=user.id, workspace_id=user.workspace_id)
    return user_body(conn, user_id=user.id, workspace_id=user.workspace_id, csrf=csrf)


SESSION_STILL_VALID = text(
    "SELECT EXISTS (SELECT 1 FROM sessions WHERE id = :id AND revoked_at IS NULL AND expires_at > now())"
)
LOGIN_USER = text(
    """SELECT u.id, u.password_hash, m.workspace_id
       FROM users u
       LEFT JOIN LATERAL (
         SELECT m.workspace_id FROM memberships m JOIN workspaces w ON w.id = m.workspace_id
         WHERE m.user_id = u.id AND w.disabled_at IS NULL
         ORDER BY m.role = 'owner' DESC, w.created_at LIMIT 1) m ON true
       WHERE u.username = :name AND u.disabled_at IS NULL"""
)


@router.post("/api/v1/auth/logout", operation_id="logout")
def logout(
    response: Response, ctx: Annotated[AuthContext, Depends(authenticated_transaction(LOGOUT), scope="function")]
) -> schemas.OK:
    """Revokes the credential the request came with: the browser session, or the access token."""
    p = ctx.principal
    if p.session_id is not None:
        ctx.conn.execute(text("UPDATE sessions SET revoked_at = now() WHERE id = :id"), {"id": p.session_id})
        end_session(response)
    else:
        ctx.conn.execute(text("UPDATE api_tokens SET revoked_at = now() WHERE id = :id"), {"id": p.token_id})
    return schemas.OK(ok=True)


@router.get("/api/v1/auth/me", operation_id="currentUser")
def current_user(
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(CURRENT_USER), scope="function")],
) -> schemas.User:
    p = ctx.principal
    return user_body(ctx.conn, user_id=p.user_id, workspace_id=p.workspace_id, csrf=p.csrf_token)


@router.post("/api/v1/auth/password", operation_id="changePassword")
def change_password(
    body: schemas.PasswordChange,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(CHANGE_PASSWORD), scope="function")],
) -> schemas.OK:
    """Signs out every other device of this user; the current session and access tokens stay valid."""
    p, limiter = ctx.principal, limiters(ctx.request).password_user
    key = str(p.user_id)
    if (wait := limiter.retry_after(key)) is not None:
        raise rate_limited(wait)
    # The user row first, as a login takes it: a login that checked the old password commits its session before this
    # reads the hash, and the revocation below then sees that session; a later login checks the new password.
    stored = ctx.conn.execute(
        text("SELECT password_hash FROM users WHERE id = :id FOR NO KEY UPDATE"), {"id": p.user_id}
    ).scalar_one()
    # A password change that held the row before this one may have revoked this very session meanwhile.
    if not ctx.conn.execute(SESSION_STILL_VALID, {"id": p.session_id}).scalar_one():
        raise unauthenticated()
    if not verify_password(stored, body.current_password):
        limiter.failure(key)
        raise ApiError("current_password_invalid")
    limiter.clear(key)
    ctx.conn.execute(
        text("UPDATE users SET password_hash = :hash WHERE id = :id"),
        {"hash": hash_password(body.new_password), "id": p.user_id},
    )
    ctx.conn.execute(
        text("UPDATE sessions SET revoked_at = now() WHERE user_id = :user AND id <> :id AND revoked_at IS NULL"),
        {"user": p.user_id, "id": p.session_id},
    )
    return schemas.OK(ok=True)


@router.get("/api/v1/auth/sessions", operation_id="listSessions")
def list_sessions(
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(LIST_SESSIONS), scope="function")],
) -> schemas.SessionList:
    p = ctx.principal
    rows = ctx.conn.execute(
        text(
            # The current session's use is recorded at the end of this request (touch_session): shown here already.
            """SELECT id, client, created_at, expires_at,
                      CASE WHEN id = :current AND last_seen_at < now() - :stale THEN now() ELSE last_seen_at END
                        AS last_seen_at
               FROM sessions
               WHERE user_id = :user AND workspace_id = :ws AND revoked_at IS NULL AND expires_at > now()
               ORDER BY last_seen_at DESC, created_at DESC"""  # last_seen_at: the output column above
        ),
        {"user": p.user_id, "ws": p.workspace_id, "current": p.session_id, "stale": LAST_SEEN_RESOLUTION},
    ).all()
    return schemas.SessionList(
        items=[
            schemas.Session(
                id=r.id,
                current=r.id == p.session_id,
                client=r.client,
                created_at=r.created_at,
                last_seen_at=r.last_seen_at,
                expires_at=r.expires_at,
            )
            for r in rows
        ]
    )


@router.delete("/api/v1/auth/sessions/{id}", operation_id="revokeSession")
def revoke_session(
    id: UUID,
    response: Response,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(REVOKE_SESSION), scope="function")],
) -> schemas.OK:
    p = ctx.principal
    # The user row first, as a password change takes it before it revokes sessions: one user's revocations go one at
    # a time, and no request ends up holding a session row another one waits for while it waits for one of its own.
    ctx.conn.execute(text("SELECT 1 FROM users WHERE id = :id FOR NO KEY UPDATE"), {"id": p.user_id})
    revoked = ctx.conn.execute(
        text(
            """UPDATE sessions SET revoked_at = now()
               WHERE id = :id AND user_id = :user AND workspace_id = :ws AND revoked_at IS NULL AND expires_at > now()
               RETURNING id"""
        ),
        {"id": id, "user": p.user_id, "ws": p.workspace_id},
    ).one_or_none()
    if revoked is None:
        raise not_found()
    if id == p.session_id:
        end_session(response)
    return schemas.OK(ok=True)
