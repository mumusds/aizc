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
from test_fetch_job import alone, config, dns, engine, saver, site, sites
from test_generated_content_api import MARKDOWN, Agent
from test_ingestions_api import Saver
from test_markdown_job import admin, agent, article_of, run, save, user_version, versions

from app import markdowning, migrate, worker
from app.migrations.versions import v0002_generated_versions as v0002

__all__ = ["agent", "alone", "config", "dns", "engine", "run", "saver", "site", "sites"]  # fixtures

# M1's CHECK, not checked against the rows there: the session's database holds versions by ai already, which a
# database M1 made cannot
M1_AUTHORS = """ALTER TABLE content_versions DROP CONSTRAINT content_versions_author_kind_check,
                ADD CONSTRAINT content_versions_author_kind_check CHECK (author_kind IN ('parser','user')) NOT VALID"""
AUTHORS = """SELECT pg_get_constraintdef(oid) FROM pg_constraint
             WHERE conrelid = 'content_versions'::regclass AND conname = 'content_versions_author_kind_check'"""
ADR_065 = "CHECK ((author_kind = ANY (ARRAY['parser'::text, 'user'::text, 'ai'::text])))"  # as PostgreSQL 17 shows it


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


def everywhere(saver: Saver) -> int:
    """The markdown jobs in all workspaces, counted past row-level security."""
    with saver.db.admin() as su:
        row = su.execute("SELECT count(*) FROM jobs WHERE type = 'markdown'").fetchone()
    assert row is not None
    return int(row[0])


def markdown_jobs(saver: Saver) -> list[tuple[Any, ...]]:
    return saver.rows(
        """SELECT payload, dedupe_key, state, ingestion_id, item_id FROM jobs
           WHERE workspace_id = %s AND type = 'markdown' ORDER BY created_at""",
        saver.account.workspace_id,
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
    ingestion, resource = m1_save(agent, run)
    elsewhere, theirs = m1_save(other, run)
    for markdown, change in (
        ("# 就绪的", "UPDATE resources SET processing_state = 'ready' WHERE id = %s"),
        ("# 失败的", "UPDATE resources SET processing_state = 'failed' WHERE id = %s"),
        ("# 手动的", "UPDATE resources SET source_kind = 'manual' WHERE id = %s"),
        ("# 书签", "UPDATE resources SET type = 'website', subtype = 'bookmark' WHERE id = %s"),
    ):
        admin(saver, change, m1_save(agent, run, markdown=markdown)[1])
    user_version(saver, m1_save(agent, run, markdown="# 用户的版本")[1])
    no_markdown, _ = m1_save(agent, run, markdown="# 没有原件")
    admin(saver, "UPDATE ingestions SET raw_payload = raw_payload #- '{generated_content,markdown}' WHERE id = %s",
          no_markdown)  # fmt: skip

    before = everywhere(saver)
    count = queued(live_db)
    assert count == everywhere(saver) - before >= 2  # what it says it queued, in all workspaces
    assert markdown_jobs(saver) == [
        ({"resource_id": str(resource), "ingestion_id": ingestion}, markdowning.markdown_key(resource, MARKDOWN),
         "queued", None, None),
    ]  # fmt: skip
    assert markdown_jobs(other.saver) == [
        ({"resource_id": str(theirs), "ingestion_id": elsewhere}, markdowning.markdown_key(theirs, MARKDOWN),
         "queued", None, None),
    ]  # fmt: skip
    assert queued(live_db) == 0  # once: a run again queues nothing, in any workspace
    run()
    assert article_of(saver, ingestion)[1] == "ready"
    assert sorted(row[1] for row in versions(saver)) == ["ai", "user"]
    assert article_of(other.saver, elsewhere)[1] == "ready"


def test_0002_queues_an_article_in_the_trash_too(
    saver: Saver, agent: Agent, run: Callable[..., None], live_db: LiveDatabase
) -> None:
    _, resource = m1_save(agent, run)
    admin(saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", resource)
    queued(live_db)
    assert [job[1] for job in markdown_jobs(saver)] == [markdowning.markdown_key(resource, MARKDOWN)]


def test_0002_leaves_a_markdown_job_already_there_as_it_is(
    saver: Saver, agent: Agent, run: Callable[..., None], live_db: LiveDatabase
) -> None:
    save(agent)
    run(converts_run=0)
    before = markdown_jobs(saver)
    queued(live_db)
    assert markdown_jobs(saver) == before and len(before) == 1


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
    database put back to 0001 with M1's authors, then put right again whatever happens."""
    ingestion, resource = m1_save(agent, run)
    with psycopg.connect(live_db.admin_url) as su:
        su.execute(M1_AUTHORS)
        su.execute("UPDATE alembic.alembic_version SET version_num = '0001' WHERE version_num = '0002'")
    try:
        migrate.upgrade(live_db.migrator_url)
        revision = migrate.current(live_db.migrator_url)
        with psycopg.connect(live_db.admin_url) as su:
            mended = su.execute(AUTHORS).fetchall()
    finally:
        with psycopg.connect(live_db.admin_url) as su:
            v0002.mend_authors(su)
            su.execute("UPDATE alembic.alembic_version SET version_num = '0002' WHERE version_num = '0001'")
    assert (revision, mended) == ("0002", [(ADR_065,)])
    assert [job[1] for job in markdown_jobs(saver)] == [markdowning.markdown_key(resource, MARKDOWN)]
    run()
    assert article_of(saver, ingestion)[1] == "ready"
    assert [row[1] for row in versions(saver)] == ["ai"]
