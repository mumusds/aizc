"""Migration 0002 against the live database (T007 slice 14, ADR-067): a database M1 made gets ADR-065's authors and a
markdown job for each generated article it saved before the stage existed, in every workspace, once; the job then
makes the article's version as any other (ADR-066)."""

import uuid
from collections.abc import Callable
from typing import Any

import psycopg
import pytest
from conftest import Account, Contract, LiveDatabase, browser, sign_in
from fastapi import FastAPI
from sqlalchemy import Engine
from sqlalchemy.exc import DBAPIError
from test_fetch_job import alone, config, dns, engine, saver, site, sites
from test_generated_content_api import MARKDOWN, Agent
from test_ingestions_api import Saver
from test_markdown_job import admin, agent, article_of, run, save, user_version, versions

from app import jobs, markdowning, migrate, worker
from app.migrations.versions import v0002_generated_versions as v0002

__all__ = ["agent", "alone", "config", "dns", "engine", "run", "saver", "site", "sites"]  # fixtures

# M1's CHECK, not checked against the rows there: the session's database holds versions by ai already, which a
# database M1 made cannot
M1_AUTHORS = """ALTER TABLE content_versions DROP CONSTRAINT content_versions_author_kind_check,
                ADD CONSTRAINT content_versions_author_kind_check CHECK (author_kind IN ('parser','user')) NOT VALID"""
AUTHORS = """SELECT pg_get_constraintdef(oid) FROM pg_constraint
             WHERE conrelid = 'content_versions'::regclass AND conname = 'content_versions_author_kind_check'"""
ADR_065 = "CHECK ((author_kind = ANY (ARRAY['parser'::text, 'user'::text, 'ai'::text])))"  # as PostgreSQL 17 shows it
# ADR-065's CHECK written back by the tests' own statement, not by v0002.mend_authors, which they check (R2-F05)
PUT_RIGHT = (
    "ALTER TABLE content_versions DROP CONSTRAINT content_versions_author_kind_check, "
    "ADD CONSTRAINT content_versions_author_kind_check " + ADR_065
)
BACK_TO_0001 = "UPDATE alembic.alembic_version SET version_num = '0001' WHERE version_num = '0002'"
BACK_TO_0002 = "UPDATE alembic.alembic_version SET version_num = '0002' WHERE version_num = '0001'"
VERSION = "SELECT version_num FROM alembic.alembic_version"
# Faults for one test (dropped again whatever happens): the database refuses a markdown job of one workspace, or the
# version Alembic records once the migration's steps are done (R3-F02)
REFUSAL = """CREATE OR REPLACE FUNCTION test_0002_refused() RETURNS trigger LANGUAGE plpgsql
             AS $$ BEGIN RAISE EXCEPTION 'refused by the test'; END $$"""
REFUSE = {
    "a later workspace's job": """CREATE TRIGGER test_0002_refused BEFORE INSERT ON jobs FOR EACH ROW
                                  WHEN (NEW.type = 'markdown' AND NEW.workspace_id = '{workspace}'::uuid)
                                  EXECUTE FUNCTION test_0002_refused()""",
    "the version Alembic records": """CREATE TRIGGER test_0002_refused BEFORE UPDATE ON alembic.alembic_version
                                      FOR EACH ROW EXECUTE FUNCTION test_0002_refused()""",
}
NO_REFUSAL = (
    "DROP TRIGGER IF EXISTS test_0002_refused ON jobs",
    "DROP TRIGGER IF EXISTS test_0002_refused ON alembic.alembic_version",
    "DROP FUNCTION IF EXISTS test_0002_refused()",
)


@pytest.fixture
def other(
    saver: Saver,
    live_app: FastAPI,
    live_db: LiveDatabase,
    make_account: Callable[..., Account],
    contract: Contract,
    monkeypatch: pytest.MonkeyPatch,
) -> Agent:
    """An agent of another account, in a workspace of its own; the worker cycles take that workspace's jobs too."""
    account = make_account()
    page = browser(live_app)
    ours = [uuid.UUID(str(saver.account.workspace_id)), uuid.UUID(str(account.workspace_id))]
    monkeypatch.setattr(worker, "_workspaces", lambda _engine: ours)
    return Agent(Saver(page, sign_in(page, account), account, live_db, contract), live_app, ["ingest:write"])


def queued(live_db: LiveDatabase) -> int | str:
    """Step 2 run as the migration role, committed; the jobs it says it queued in all workspaces, or the name of the
    integrity error that refused it: a value an assertion compares (the owner's rule of 2026-12-18: an exception is no
    kill). Any other error passes through."""
    with psycopg.connect(live_db.migrator_url) as driver:
        try:
            return v0002.queue_markdown(driver)
        except psycopg.errors.IntegrityError as refused:
            return type(refused).__name__


def refused(call: Callable[[], Any]) -> str:
    """What the call came to, as a value: the name of the database's refusal (an error a PL/pgSQL RAISE gives) when
    it raised one, as it is (0002's own statements) or wrapped by SQLAlchemy (Alembic's), else 'returned'; anything
    else it raises is raised."""
    try:
        call()
    except psycopg.errors.RaiseException as refusal:
        return type(refusal).__name__
    except DBAPIError as wrapped:
        if isinstance(wrapped.orig, psycopg.errors.RaiseException):
            return type(wrapped.orig).__name__
        raise
    return "returned"


def put_right(live_db: LiveDatabase) -> None:
    """The session's database as it was before a test took it back to 0001 (R2-F05): the fault's trigger and function
    dropped, ADR-065's CHECK written back (PUT_RIGHT), the version 0002 again; each step committed on its own, so one
    that fails leaves those before it done."""
    with psycopg.connect(live_db.admin_url) as su:
        for statement in NO_REFUSAL:
            su.execute(statement)
    with psycopg.connect(live_db.admin_url) as su:
        su.execute(PUT_RIGHT)
    with psycopg.connect(live_db.admin_url) as su:
        su.execute(BACK_TO_0002)


def authors(live_db: LiveDatabase) -> list[tuple[Any, ...]]:
    with psycopg.connect(live_db.admin_url) as su:
        return su.execute(AUTHORS).fetchall()


def everywhere(saver: Saver) -> int:
    """The markdown jobs in all workspaces, counted past row-level security."""
    with saver.db.admin() as su:
        row = su.execute("SELECT count(*) FROM jobs WHERE type = 'markdown'").fetchone()
    assert row is not None
    return int(row[0])


def markdown_jobs(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's markdown jobs: payload, dedupe key, state, save, item; by their key (one statement may queue
    many, at one time)."""
    return saver.rows(
        """SELECT payload, dedupe_key, state, ingestion_id, item_id FROM jobs
           WHERE workspace_id = %s AND type = 'markdown' ORDER BY dedupe_key COLLATE "C"
        """,
        saver.account.workspace_id,
    )


def whole_jobs(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's markdown jobs, each whole: every column of its row (R2-F04)."""
    return saver.rows(
        "SELECT to_jsonb(j) FROM jobs j WHERE workspace_id = %s AND type = 'markdown' ORDER BY id",
        saver.account.workspace_id,
    )


def fresh_jobs(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's markdown jobs, each whole but for its id and times, and whether it may run now; by their key
    (R3-F04)."""
    return saver.rows(
        """SELECT to_jsonb(j) - 'id' - 'next_run_at' - 'created_at' - 'updated_at', next_run_at <= now() FROM jobs j
           WHERE workspace_id = %s AND type = 'markdown' ORDER BY dedupe_key COLLATE "C"
        """,
        saver.account.workspace_id,
    )


def as_queued(saver: Saver, resource: Any, ingestion: str, markdown: str) -> tuple[dict[str, Any], bool]:
    """A markdown job as ADR-066 queues it for a save (markdowning.queue, jobs.enqueue's defaults), in fresh_jobs's
    terms: queued, to run now, not tried yet, tried three times at most, of no priority, with no lease and no error,
    hung on no save or item (R3-F04)."""
    return (
        {
            "workspace_id": str(saver.account.workspace_id),
            "type": "markdown",
            "payload": {"resource_id": str(resource), "ingestion_id": ingestion},
            "dedupe_key": markdowning.markdown_key(resource, markdown),
            "state": "queued",
            "priority": 0,
            "attempt": 0,
            "max_attempts": 3,
            "lease_token": None,
            "lease_expires_at": None,
            "error_code": None,
            "ingestion_id": None,
            "item_id": None,
        },
        True,
    )


def m1_save(agent: Agent, run: Callable[..., None], **content: Any) -> tuple[str, Any]:
    """A generated article as M1 left it: made, partial, no markdown job (the stage did not exist)."""
    ingestion = save(agent, **content)
    run(converts_run=0)
    resource = article_of(agent.saver, ingestion)[0]
    admin(agent.saver, "DELETE FROM jobs WHERE type = 'markdown' AND payload->>'resource_id' = %s", str(resource))
    return ingestion, resource


def test_0002_queues_the_markdown_job_of_each_generated_article_m1_left_without_its_version(
    saver: Saver, agent: Agent, other: Agent, run: Callable[..., None], live_db: LiveDatabase
) -> None:
    """R1-F02, R1-F05: two articles of one workspace and one of another are queued; none that is not such an
    article, nor one whose save holds no Markdown as text."""
    ingestion, resource = m1_save(agent, run)
    second, also = m1_save(agent, run, markdown="# 第二篇")
    elsewhere, theirs = m1_save(other, run)
    for markdown, change in (
        ("# 就绪的", "UPDATE resources SET processing_state = 'ready' WHERE id = %s"),
        ("# 失败的", "UPDATE resources SET processing_state = 'failed' WHERE id = %s"),
        ("# 手动的", "UPDATE resources SET source_kind = 'manual' WHERE id = %s"),
        ("# 书签", "UPDATE resources SET type = 'website', subtype = 'bookmark' WHERE id = %s"),
    ):
        admin(saver, change, m1_save(agent, run, markdown=markdown)[1])
    user_version(saver, m1_save(agent, run, markdown="# 用户的版本")[1])
    for markdown, left in (
        ("# 没有原件", "raw_payload #- '{generated_content,markdown}'"),
        ("# 数字", "jsonb_set(raw_payload, '{generated_content,markdown}', '7')"),
        ("# 对象", """jsonb_set(raw_payload, '{generated_content,markdown}', '{"a": 1}')"""),
    ):
        unusable, _ = m1_save(agent, run, markdown=markdown)
        admin(saver, f"UPDATE ingestions SET raw_payload = {left} WHERE id = %s", unusable)  # noqa: S608  # constants

    before = everywhere(saver)
    count = queued(live_db)
    assert count == everywhere(saver) - before >= 3  # what it says it queued, in all workspaces
    assert fresh_jobs(saver) == sorted(
        [as_queued(saver, resource, ingestion, MARKDOWN), as_queued(saver, also, second, "# 第二篇")],
        key=lambda job: str(job[0]["dedupe_key"]),
    )
    assert fresh_jobs(other.saver) == [as_queued(other.saver, theirs, elsewhere, MARKDOWN)]
    assert queued(live_db) == 0  # once: a run again queues nothing, in any workspace
    run()
    assert (article_of(saver, ingestion)[1], article_of(saver, second)[1]) == ("ready", "ready")
    assert sorted(row[1] for row in versions(saver)) == ["ai", "ai", "user"]
    assert article_of(other.saver, elsewhere)[1] == "ready"


def test_0002_queues_an_article_in_the_trash_too(
    saver: Saver, agent: Agent, run: Callable[..., None], live_db: LiveDatabase
) -> None:
    """The job of an article in the trash as any other's, column by column (R3-F04)."""
    ingestion, resource = m1_save(agent, run)
    admin(saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", resource)
    before = everywhere(saver)
    count = queued(live_db)
    assert (count, fresh_jobs(saver)) == (everywhere(saver) - before, [as_queued(saver, resource, ingestion, MARKDOWN)])


@pytest.mark.parametrize("state", ["queued", "retry_wait", "running"])
def test_0002_leaves_a_markdown_job_already_there_as_it_is(
    saver: Saver, agent: Agent, run: Callable[..., None], engine: Engine, live_db: LiveDatabase, state: str
) -> None:
    """R1-F03: the job queued, waiting to be tried again, or running under a lease: each of its columns as it was;
    another article of the workspace that M1 left without its job is queued all the same (R3-F03), and it is the one
    new job of this workspace (a refusal of the first job's key would be no count). What 0002 says it queued is what
    it added in all workspaces: the session's database may hold another test's article M1 left without its job, so
    that count is not taken as 1 (closing check C-F01)."""
    waiting_save, waiting = m1_save(agent, run, markdown="# 另一篇")
    save(agent)
    run(converts_run=0)
    if state == "retry_wait":
        admin(
            saver,
            """UPDATE jobs SET state = 'retry_wait', attempt = 1, error_code = 'PARSER_TIMEOUT',
                              next_run_at = now() + interval '1 hour'
               WHERE workspace_id = %s AND type = 'markdown'""",
            saver.account.workspace_id,
        )
    elif state == "running":
        assert jobs.claim(engine, uuid.UUID(str(saver.account.workspace_id)), [markdowning.MARKDOWN]) is not None
    before, counted = whole_jobs(saver), everywhere(saver)
    assert [job[0]["state"] for job in before] == [state]
    count = queued(live_db)
    after = whole_jobs(saver)
    kept = [job for job in after if job[0]["id"] in {there[0]["id"] for there in before}]
    new = [job[0]["dedupe_key"] for job in after if job not in kept]
    assert (count, kept, new) == (
        everywhere(saver) - counted,
        before,
        [markdowning.markdown_key(waiting, "# 另一篇")],
    )
    assert as_queued(saver, waiting, waiting_save, "# 另一篇") in fresh_jobs(saver)


def test_a_save_still_queued_at_the_migration_is_converted_by_the_new_worker(
    saver: Saver, agent: Agent, run: Callable[..., None], live_db: LiveDatabase
) -> None:
    """R1-F01: a save the api took before it was stopped (ADR-067 point 5) that no worker ran has no article yet; 0002
    has nothing of it to queue, refuses nothing for it (what it says it queued is what it queued elsewhere, R2-F03),
    and the new worker makes its article with its markdown job (ADR-066): the article ready."""
    ingestion = save(agent)
    before = everywhere(saver)
    count = queued(live_db)
    assert (count, markdown_jobs(saver)) == (everywhere(saver) - before, [])
    run()
    assert article_of(saver, ingestion)[1] == "ready"
    assert [row[1] for row in versions(saver)] == ["ai"]


def test_0002_leaves_no_workspace_set_for_what_runs_after_it_in_the_migration(
    saver: Saver, live_db: LiveDatabase
) -> None:
    """Row-level security binds the owner too: a later migration in the same transaction starts as 0002 did, in no
    workspace, not in the last one 0002 set."""
    with psycopg.connect(live_db.migrator_url) as driver:
        v0002.queue_markdown(driver)
        assert driver.execute("SELECT current_setting('app.workspace_id', true)").fetchone() == ("",)
        driver.rollback()


def test_0002_lets_a_database_m1_made_take_versions_written_by_ai(
    saver: Saver, agent: Agent, run: Callable[..., None], live_db: LiveDatabase
) -> None:
    _, resource = m1_save(agent, run)
    insert = """INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                            parser_version, pipeline_version, status, author_kind)
                SELECT workspace_id, id, '{}'::jsonb, repeat('a', 64), repeat('b', 64), %s, 'rules/1', 'validated',
                       'ai'
                FROM resources WHERE id = %s"""
    with psycopg.connect(live_db.admin_url) as su:  # one transaction, rolled back: the database as it was
        su.execute(M1_AUTHORS)
        with pytest.raises(psycopg.errors.CheckViolation), su.transaction():
            su.execute(insert, ("m1", resource))
        v0002.mend_authors(su)
        su.execute(insert, ("0002", resource))
        found = su.execute("SELECT author_kind FROM content_versions WHERE resource_id = %s", (resource,)).fetchall()
        assert found == [("ai",)]
        su.rollback()
    assert versions(saver) == []


def test_techvault_migrate_takes_a_database_m1_made_to_0002(
    saver: Saver, agent: Agent, run: Callable[..., None], live_db: LiveDatabase
) -> None:
    """The migration as `techvault migrate` runs it (Alembic, one transaction, the migration role) on the session's
    database put back to 0001 with M1's authors, then put right again whatever happens, by the test's own statements
    (put_right, R2-F05)."""
    ingestion, resource = m1_save(agent, run)
    assert (authors(live_db), migrate.current(live_db.migrator_url)) == (
        [(ADR_065,)],
        "0002",
    )  # what put_right restores
    with psycopg.connect(live_db.admin_url) as su:
        su.execute(M1_AUTHORS)
        su.execute(BACK_TO_0001)
    try:
        migrate.upgrade(live_db.migrator_url)
        revision = migrate.current(live_db.migrator_url)
        mended = authors(live_db)
    finally:
        put_right(live_db)
    assert (revision, mended) == ("0002", [(ADR_065,)])
    assert [job[1] for job in markdown_jobs(saver)] == [markdowning.markdown_key(resource, MARKDOWN)]
    run()
    assert article_of(saver, ingestion)[1] == "ready"
    assert [row[1] for row in versions(saver)] == ["ai"]


@pytest.mark.parametrize("fault", list(REFUSE))
def test_techvault_migrate_refused_before_it_ends_changes_nothing(
    saver: Saver, agent: Agent, other: Agent, run: Callable[..., None], live_db: LiveDatabase, fault: str
) -> None:
    """R1-F04: the session's database put back to 0001 with M1's authors, and the database refusing step 2 in the
    later of two workspaces, or the version Alembic records once both steps are done (R3-F02): the whole migration
    rolls back. Seen from another connection, the authors are M1's, the version 0001, and neither workspace has a
    job; the fault taken away, the migration goes through: ADR-065's authors, both articles queued. The database put
    right again whatever happens, by the test's own statements (put_right)."""
    _, mine = m1_save(agent, run)
    _, theirs = m1_save(other, run)
    (first, first_saver, first_article), (last, last_saver, last_article) = sorted(
        [
            (uuid.UUID(str(saver.account.workspace_id)), saver, mine),
            (uuid.UUID(str(other.saver.account.workspace_id)), other.saver, theirs),
        ],
        key=lambda ours: ours[0],
    )
    assert (authors(live_db), migrate.current(live_db.migrator_url)) == (
        [(ADR_065,)],
        "0002",
    )  # what put_right restores
    with psycopg.connect(live_db.admin_url) as su:
        su.execute(M1_AUTHORS)
        su.execute(BACK_TO_0001)
        m1 = su.execute(AUTHORS).fetchall()
        su.execute(REFUSAL)
        su.execute(REFUSE[fault].format(workspace=last))
    try:
        came_to = refused(lambda: migrate.upgrade(live_db.migrator_url))
        with psycopg.connect(live_db.admin_url) as su:
            left = (su.execute(AUTHORS).fetchall(), su.execute(VERSION).fetchall())
        jobs_left = (markdown_jobs(first_saver), markdown_jobs(last_saver))
        with psycopg.connect(live_db.admin_url) as su:
            for statement in NO_REFUSAL:
                su.execute(statement)
        migrate.upgrade(live_db.migrator_url)
        then = (
            migrate.current(live_db.migrator_url),
            authors(live_db),
            [job[1] for job in markdown_jobs(first_saver)],
            [job[1] for job in markdown_jobs(last_saver)],
        )
    finally:
        put_right(live_db)
    assert first != last
    assert (came_to, left, jobs_left) == ("RaiseException", (m1, [("0001",)]), ([], []))
    assert then == (
        "0002",
        [(ADR_065,)],
        [markdowning.markdown_key(first_article, MARKDOWN)],
        [markdowning.markdown_key(last_article, MARKDOWN)],
    )
