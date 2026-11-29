"""The application connects as a role that row-level security binds, and pooled connections carry nothing over."""

import uuid
from collections.abc import Iterator

import psycopg
import pytest
from conftest import LiveDatabase
from sqlalchemy import Engine, text
from sqlalchemy.exc import DataError, ProgrammingError

from app import migrate
from app.db import RuntimeRoleError, create_db_engine, set_context, transaction


@pytest.fixture
def engine(live_db: LiveDatabase) -> Iterator[Engine]:
    # One pooled connection, so every checkout gets the same server session back.
    engine = create_db_engine(live_db.app_url, pool_size=1)
    yield engine
    engine.dispose()


def backend_pid(engine: Engine) -> int:
    with engine.connect() as conn:
        pid: int = conn.execute(text("SELECT pg_backend_pid()")).scalar_one()
        return pid


def test_runtime_role_is_not_owner_superuser_or_bypassrls(engine: Engine, live_db: LiveDatabase) -> None:
    with engine.connect() as conn:
        role = conn.execute(
            text("SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        ).one()
        owners = set(
            conn.execute(text("SELECT DISTINCT tableowner FROM pg_tables WHERE schemaname = 'public'")).scalars()
        )
    assert tuple(role) == (live_db.app_role, False, False)
    assert owners == {live_db.migrator}


@pytest.mark.parametrize("who", ["superuser", "migrator"])
def test_engine_refuses_roles_that_would_bypass_isolation(live_db: LiveDatabase, who: str) -> None:
    url = live_db.admin_url if who == "superuser" else live_db.migrator_url
    privileged = create_db_engine(url, pool_size=1)
    try:
        with pytest.raises(RuntimeRoleError), privileged.connect():
            pass
    finally:
        privileged.dispose()


def test_migration_is_recorded_outside_public_and_is_idempotent(live_db: LiveDatabase, engine: Engine) -> None:
    assert migrate.current(live_db.migrator_url) == "0001"
    migrate.upgrade(live_db.migrator_url)
    assert migrate.current(live_db.migrator_url) == "0001"
    with engine.connect() as conn, pytest.raises(ProgrammingError, match="permission denied for schema alembic"):
        conn.execute(text("SELECT version_num FROM alembic.alembic_version"))


def test_runtime_role_has_exactly_the_documented_privileges(engine: Engine) -> None:
    for statement in (
        "DELETE FROM users",
        "DELETE FROM workspaces",
        "DELETE FROM memberships",
        "INSERT INTO schema_metadata(version) VALUES ('9999')",
        "UPDATE schema_metadata SET version = '9999'",
    ):
        with engine.connect() as conn, pytest.raises(ProgrammingError, match="permission denied"):
            conn.execute(text(statement))
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version FROM schema_metadata")).scalar_one() == "0001"
        assert conn.execute(text("SELECT count(*) FROM resources")).scalar_one() == 0  # no context, no rows


def test_context_lasts_only_for_its_transaction(engine: Engine) -> None:
    ws, user = uuid.uuid4(), uuid.uuid4()
    pid = backend_pid(engine)
    with transaction(engine) as conn:
        set_context(conn, workspace_id=ws, user_id=user)
        row = conn.execute(
            text("SELECT current_setting('app.workspace_id', true), current_setting('app.user_id', true)")
        ).one()
        assert tuple(row) == (str(ws), str(user))
    with engine.connect() as conn:
        assert conn.execute(text("SELECT pg_backend_pid()")).scalar_one() == pid
        assert conn.execute(text("SELECT current_setting('app.workspace_id', true)")).scalar_one() in (None, "")
        assert conn.execute(text("SELECT current_setting('app.user_id', true)")).scalar_one() in (None, "")


def test_pool_resets_session_level_state_before_reuse(engine: Engine) -> None:
    """Even a careless session-level SET or advisory lock does not reach the next checkout of the connection."""
    pid = backend_pid(engine)
    with engine.connect() as conn:
        conn.execute(text("SET app.workspace_id = '00000000-0000-0000-0000-000000000001'"))
        conn.execute(text("SET statement_timeout = '1s'"))
        assert conn.execute(text("SELECT pg_try_advisory_lock(424242)")).scalar_one()
        conn.commit()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT pg_backend_pid()")).scalar_one() == pid
        assert conn.execute(text("SELECT current_setting('app.workspace_id', true)")).scalar_one() in (None, "")
        assert conn.execute(text("SHOW statement_timeout")).scalar_one() == "0"
        held = conn.execute(
            text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()")
        ).scalar_one()
        assert held == 0


def test_set_context_takes_values_as_parameters_not_sql(engine: Engine, live_db: LiveDatabase) -> None:
    # Sent as a bound value, so it reaches the policy's uuid cast as data and is rejected there.
    with transaction(engine) as conn, pytest.raises(DataError, match="invalid input syntax for type uuid"):
        set_context(conn, workspace_id="x'; RESET ROLE; --", user_id=uuid.uuid4())  # type: ignore[arg-type]
        conn.execute(text("SELECT count(*) FROM resources"))
    with psycopg.connect(live_db.admin_url) as su:
        assert su.execute("SELECT count(*) FROM pg_roles WHERE rolname = %s", (live_db.app_role,)).fetchone() == (1,)
