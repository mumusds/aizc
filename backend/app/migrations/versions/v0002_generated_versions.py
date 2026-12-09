"""0002: a database M1 made brought to ADR-065 and ADR-066 (T007 slice 14, ADR-067).

0001 runs database/001_initial.sql as it is now. A database it made before ADR-065 lacks `ai` among a version's authors,
and its generated articles were saved before their markdown job existed. Both are mended here, once, as the migration
role (the tables' owner), in the migration's one transaction:

1. the CHECK on content_versions.author_kind dropped and made again as ADR-065's (on a database 0001 made since, the
   same CHECK again);
2. each generated article still partial with no version gets its markdown job (app.markdowning, ADR-066), workspace
   by workspace (row-level security is forced on the owner too). The job's dedupe key is the stage's: a job already
   there for the same article and Markdown is left as it is, so a run again queues nothing.

The job's type and key are written out as ADR-066 has them, not read from app.markdowning: a migration is what it was
when it was written (a test keeps the two the same while the stage's key is this one).
"""

import psycopg
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

AUTHOR = """ALTER TABLE content_versions DROP CONSTRAINT content_versions_author_kind_check,
            ADD CONSTRAINT content_versions_author_kind_check CHECK (author_kind IN ('parser','user','ai'))"""
WORKSPACES = "SELECT id FROM workspaces ORDER BY id"
SCOPE = "SELECT set_config('app.workspace_id', %s, true)"
# markdowning.markdown_key: markdown:<article>:<SHA-256 of the Markdown's UTF-8>:1
QUEUE = """INSERT INTO jobs(workspace_id, type, payload, dedupe_key)
           SELECT r.workspace_id, 'markdown',
                  jsonb_build_object('resource_id', r.id::text, 'ingestion_id', s.ingestion_id::text),
                  'markdown:' || r.id::text || ':'
                    || encode(sha256(convert_to(g.raw_payload #>> '{generated_content,markdown}', 'UTF8')), 'hex')
                    || ':1'
           FROM resources r
           JOIN resource_sources s ON s.workspace_id = r.workspace_id AND s.resource_id = r.id
           JOIN ingestions g ON g.workspace_id = s.workspace_id AND g.id = s.ingestion_id
           WHERE r.workspace_id = %s AND r.type = 'article' AND r.source_kind = 'ai_generated'
             AND r.current_version_id IS NULL AND r.processing_state = 'partial'
             AND jsonb_typeof(g.raw_payload #> '{generated_content,markdown}') = 'string'
           ON CONFLICT (workspace_id, dedupe_key) DO NOTHING"""


def mend_authors(driver: psycopg.Connection) -> None:
    driver.execute(AUTHOR)


def queue_markdown(driver: psycopg.Connection) -> int:
    """Step 2: the markdown jobs queued, in all workspaces; how many."""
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
    mend_authors(driver)
    queue_markdown(driver)


def downgrade() -> None:
    raise NotImplementedError("0002 mends data; to undo it, restore the pre-migration backup (docs/21)")
