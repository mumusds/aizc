"""0003: a database made before ADR-081 brought to it (T039 slice 2).

0001 runs database/001_initial.sql as it is now, which has resources.page_description. A database it made before
ADR-081 lacks it, and its websites saved from links were left partial: no stage read their pages. Both are mended
here, once, as the migration role (the tables' owner), in the migration's one transaction:

1. resources.page_description added with ADR-081's CHECK (ADD COLUMN IF NOT EXISTS: on a database 0001 made since,
   it is there already, and nothing changes);
2. each website still partial with an original link gets its metadata job (app.metadata, ADR-081 point 1), workspace
   by workspace (row-level security is forced on the owner too). The job's dedupe key is the stage's: a job already
   there for the same website and link is left as it is, so a run again queues nothing.

The job's type and key are written out as ADR-081 has them, not read from app.pipeline: a migration is what it was
when it was written (a test keeps the two the same while the stage's key is this one).
"""

import psycopg
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

DESCRIPTION = """ALTER TABLE resources ADD COLUMN IF NOT EXISTS page_description text
                 CHECK (page_description IS NULL
                        OR (length(page_description) > 0 AND length(page_description) <= 1000))"""
WORKSPACES = "SELECT id FROM workspaces ORDER BY id"
SCOPE = "SELECT set_config('app.workspace_id', %s, true)"
# pipeline.metadata_key: metadata:<website>:<SHA-256 of its original link's UTF-8>
QUEUE = """INSERT INTO jobs(workspace_id, type, payload, dedupe_key)
           SELECT r.workspace_id, 'metadata', jsonb_build_object('resource_id', r.id::text),
                  'metadata:' || r.id::text || ':' || encode(sha256(convert_to(r.original_url, 'UTF8')), 'hex')
           FROM resources r
           WHERE r.workspace_id = %s AND r.type = 'website' AND r.processing_state = 'partial'
             AND r.original_url IS NOT NULL
           ON CONFLICT (workspace_id, dedupe_key) DO NOTHING"""


def add_description(driver: psycopg.Connection) -> None:
    driver.execute(DESCRIPTION)


def queue_metadata(driver: psycopg.Connection) -> int:
    """Step 2: the metadata jobs queued, in all workspaces; how many."""
    queued = 0
    for (workspace,) in driver.execute(WORKSPACES).fetchall():
        driver.execute(SCOPE, (str(workspace),))
        queued += driver.execute(QUEUE, (workspace,)).rowcount
    driver.execute(SCOPE, ("",))
    return queued


def upgrade() -> None:
    driver = op.get_bind().connection.driver_connection
    if not isinstance(driver, psycopg.Connection):
        raise TypeError(f"expected a psycopg connection, got {type(driver).__name__}")
    add_description(driver)
    queue_metadata(driver)


def downgrade() -> None:
    raise NotImplementedError("0003 mends data; to undo it, restore the pre-migration backup (docs/21)")
