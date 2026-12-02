"""Database access for the API and worker.

Isolation rests on PostgreSQL row-level security (database/001_initial.sql), so three things must hold:

1. The runtime role is not superuser, has no BYPASSRLS and owns no table. Every new connection is checked and
   refused otherwise (RuntimeRoleError), so a misconfigured deployment fails closed instead of reading everything.
2. Workspace and user are set with set_config(..., is_local => true) inside the request's transaction. They come
   from the authenticated principal, never from the request body, and vanish at COMMIT or ROLLBACK.
3. A connection returned to the pool carries nothing over: it is rolled back and RESET ALL, RESET ROLE and
   pg_advisory_unlock_all() run before anyone else can check it out.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.pool import ConnectionPoolEntry, PoolResetState

# Settings the row-level security policies read. Nothing else may be set per request.
WORKSPACE_SETTING = "app.workspace_id"
USER_SETTING = "app.user_id"


class RuntimeRoleError(Exception):
    """The configured database role could bypass row-level security."""


def sqlalchemy_url(database_url: str) -> str:
    parts = urlsplit(database_url)
    if parts.scheme not in ("postgresql", "postgres", "postgresql+psycopg"):
        raise ValueError("expected a postgresql:// connection string")
    return urlunsplit(parts._replace(scheme="postgresql+psycopg"))


def create_db_engine(
    database_url: str,
    *,
    check_runtime_role: bool = True,
    pool_size: int = 10,
    connect_args: dict[str, Any] | None = None,
) -> Engine:
    engine = create_engine(
        sqlalchemy_url(database_url),
        connect_args=connect_args or {},
        pool_size=pool_size,
        max_overflow=pool_size,
        pool_pre_ping=True,
        # SQL parameters will carry note text and vault ciphertext: keep them out of exception messages (S-M7).
        hide_parameters=True,
        # The reset listener below replaces the default rollback-on-return with a fuller reset.
        pool_reset_on_return=None,
        # Whatever the server's or role's default: code that reads again after a lock or a lost race (jobs, the
        # idempotency layer) must see what others committed meanwhile. psycopg applies it in each BEGIN.
        isolation_level="READ COMMITTED",
    )
    event.listen(engine, "reset", _reset_session_state)
    if check_runtime_role:
        event.listen(engine, "connect", _refuse_privileged_role)
    return engine


def _run(dbapi_connection: Any, *statements: str) -> list[Any]:
    rows = []
    cursor = dbapi_connection.cursor()
    try:
        for statement in statements:
            cursor.execute(statement)
            rows.append(cursor.fetchone() if cursor.description else None)
    finally:
        cursor.close()
    return rows


def _refuse_privileged_role(dbapi_connection: Any, _record: ConnectionPoolEntry) -> None:
    (role,) = _run(
        dbapi_connection,
        """SELECT r.rolname, r.rolsuper, r.rolbypassrls,
                  EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                          WHERE n.nspname = 'public' AND c.relowner = r.oid)
           FROM pg_roles r WHERE r.rolname = current_user""",
    )
    dbapi_connection.rollback()
    name, superuser, bypass, owns_tables = role
    if superuser or bypass or owns_tables:
        dbapi_connection.close()  # SQLAlchemy does not close a connection whose connect hook raises
        raise RuntimeRoleError(
            f"database role {name!r} must not be superuser, have BYPASSRLS or own tables "
            "(use the runtime role from database/roles.example.sql)"
        )


def _reset_session_state(dbapi_connection: Any, _record: ConnectionPoolEntry, state: PoolResetState) -> None:
    if state.terminate_only:
        return  # the connection is about to be closed
    dbapi_connection.rollback()
    _run(dbapi_connection, "RESET ALL", "RESET ROLE", "SELECT pg_advisory_unlock_all()")
    dbapi_connection.commit()


def set_context(conn: Connection, *, workspace_id: UUID, user_id: UUID) -> None:
    """Scope the current transaction to one workspace and user (SET LOCAL semantics)."""
    conn.execute(
        text("SELECT set_config(:ws_name, :ws, true), set_config(:user_name, :user, true)"),
        {"ws_name": WORKSPACE_SETTING, "ws": str(workspace_id), "user_name": USER_SETTING, "user": str(user_id)},
    )


@contextmanager
def transaction(engine: Engine) -> Iterator[Connection]:
    """One transaction: committed when the block succeeds, rolled back when it raises."""
    with engine.begin() as conn:
        yield conn
