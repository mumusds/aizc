"""Schema migrations (the one-off `techvault migrate` job). Runs as the migration role, which owns the tables."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, text

from app.db import create_db_engine

MIGRATIONS = Path(__file__).resolve().parent / "migrations"
# Alembic's bookkeeping lives outside public, so the runtime role never sees it and public holds only the 46 contract tables.
VERSION_SCHEMA = "alembic"


def alembic_config(connection: Connection) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    config.attributes["connection"] = connection
    config.attributes["version_schema"] = VERSION_SCHEMA
    return config


def upgrade(database_url: str, revision: str = "head") -> None:
    """Apply all pending migrations in a single transaction; any failure leaves the database untouched."""
    engine = create_db_engine(database_url, check_runtime_role=False, pool_size=1)
    try:
        with engine.begin() as conn:
            conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {VERSION_SCHEMA}"))
            command.upgrade(alembic_config(conn), revision)
    finally:
        engine.dispose()


def current(database_url: str) -> str | None:
    engine = create_db_engine(database_url, check_runtime_role=False, pool_size=1)
    try:
        with engine.connect() as conn:
            exists = conn.execute(
                text("SELECT to_regclass(:t) IS NOT NULL"), {"t": f"{VERSION_SCHEMA}.alembic_version"}
            )
            if not exists.scalar_one():
                return None
            version = text(f"SELECT version_num FROM {VERSION_SCHEMA}.alembic_version")  # noqa: S608 - constant schema name
            return conn.execute(version).scalar_one_or_none()
    finally:
        engine.dispose()
