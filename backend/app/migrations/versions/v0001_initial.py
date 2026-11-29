"""0001: database/001_initial.sql, applied unchanged (T025)."""

from pathlib import Path

import psycopg
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Symlink to database/001_initial.sql, so the migration and the reviewed script cannot drift apart.
SCRIPT = Path(__file__).resolve().parents[1] / "sql" / "0001_initial.sql"


def script_body() -> str:
    """The script without its own BEGIN/COMMIT: Alembic already runs it inside one transaction."""
    sql = SCRIPT.read_text(encoding="utf-8")
    head, begin, rest = sql.partition("\nBEGIN;\n")
    body, commit, tail = rest.rpartition("\nCOMMIT;")
    if not begin or not commit or tail.strip() or any(not line.startswith("--") for line in head.splitlines()):
        raise RuntimeError(f"{SCRIPT} is no longer one BEGIN ... COMMIT block; review this migration")
    return body


def upgrade() -> None:
    # Straight to psycopg, inside the same transaction: without parameters it neither parses '%' as a placeholder
    # nor refuses a script with many statements. SQLAlchemy's exec_driver_sql would pass empty parameters.
    driver = op.get_bind().connection.driver_connection
    if not isinstance(driver, psycopg.Connection):
        raise TypeError(f"expected a psycopg connection, got {type(driver).__name__}")
    driver.execute(script_body())


def downgrade() -> None:
    raise NotImplementedError("0001 creates the whole schema; to undo it, restore the pre-migration backup (docs/21)")
