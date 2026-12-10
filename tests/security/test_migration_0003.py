"""Migration 0003 against the live database (T039 slice 2, ADR-081): a database made before ADR-081 gets
resources.page_description with its CHECK, and a metadata job for each website it left partial with an original link,
in every workspace, once; the job then reads the page as any other."""

import uuid
from collections.abc import Callable
from typing import Any

import psycopg
import pytest
from conftest import Account, Contract, LiveDatabase, browser, sign_in
from fastapi import FastAPI
from test_fetch import Site, reply
from test_fetch_job import HTML, alone, config, dns, engine, link, saver, site, sites
from test_ingestions_api import Saver
from test_metadata_job import LINK_ONLY, PAGE, admin, resource, run

from app import migrate, pipeline, worker
from app.migrations.versions import v0003_page_descriptions as v0003

__all__ = ["alone", "config", "dns", "engine", "run", "saver", "site", "sites"]  # fixtures

COLUMN = """SELECT pg_get_constraintdef(c.oid) FROM pg_constraint c
            WHERE c.conrelid = 'resources'::regclass AND c.conname = 'resources_page_description_check'"""
# ADR-081's CHECK, as PostgreSQL 17 shows it
ADR_081 = (
    "CHECK (((page_description IS NULL) OR ((length(page_description) > 0) AND (length(page_description) <= 1000))))"
)


@pytest.fixture
def other(
    saver: Saver,
    live_app: FastAPI,
    live_db: LiveDatabase,
    make_account: Callable[..., Account],
    contract: Contract,
    monkeypatch: pytest.MonkeyPatch,
) -> Saver:
    """Another account, in a workspace of its own; the worker cycles take that workspace's jobs too."""
    account = make_account()
    page = browser(live_app)
    ours = [uuid.UUID(str(saver.account.workspace_id)), uuid.UUID(str(account.workspace_id))]
    monkeypatch.setattr(worker, "_workspaces", lambda _engine: ours)
    return Saver(page, sign_in(page, account), account, live_db, contract)


def queued(live_db: LiveDatabase) -> int:
    """Step 2 run as the migration role, committed; the jobs it says it queued in all workspaces."""
    with psycopg.connect(live_db.migrator_url) as driver:
        return v0003.queue_metadata(driver)


def everywhere(saver: Saver) -> int:
    """The metadata jobs in all workspaces, counted past row-level security."""
    with saver.db.admin() as su:
        row = su.execute("SELECT count(*) FROM jobs WHERE type = 'metadata'").fetchone()
    assert row is not None
    return int(row[0])


def metadata_jobs(saver: Saver) -> list[tuple[Any, ...]]:
    return saver.rows(
        """SELECT payload, dedupe_key, state, ingestion_id, item_id FROM jobs
           WHERE workspace_id = %s AND type = 'metadata' ORDER BY created_at""",
        saver.account.workspace_id,
    )


def unread_save(saver: Saver, run: Callable[..., None], url: str, **fields: Any) -> Any:
    """A website as a save before ADR-081 left it: made, partial, no metadata job (the stage did not exist)."""
    saver.save(url, **fields)
    run(turns=0)
    made = resource(saver, url)[0]
    admin(saver, "DELETE FROM jobs WHERE type = 'metadata' AND payload->>'resource_id' = %s", str(made))
    return made


def test_0003_queues_the_metadata_job_of_each_website_left_partial(
    saver: Saver, other: Saver, site: Site, run: Callable[..., None], live_db: LiveDatabase
) -> None:
    site.routes["/a"] = reply(200, PAGE, HTML)
    site.routes["/"] = reply(200, PAGE, HTML)
    url, root = link(site, "/a"), link(site, "/")
    made = unread_save(saver, run, url, **LINK_ONLY)
    theirs = unread_save(other, run, root)
    unread_save(saver, run, link(site, "/trash"), **LINK_ONLY)
    trashed = resource(saver, link(site, "/trash"))[0]
    admin(saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", trashed)
    admin(saver, "UPDATE resources SET processing_state = 'ready' WHERE id = %s",
          unread_save(saver, run, link(site, "/ready"), **LINK_ONLY))  # fmt: skip
    admin(saver, "UPDATE resources SET type = 'article', subtype = NULL WHERE id = %s",
          unread_save(saver, run, link(site, "/article"), **LINK_ONLY))  # fmt: skip
    admin(saver, "UPDATE resources SET original_url = NULL WHERE id = %s",
          unread_save(saver, run, link(site, "/no-link"), **LINK_ONLY))  # fmt: skip

    before = everywhere(saver)
    count = queued(live_db)
    assert count == everywhere(saver) - before >= 3  # what it says it queued, in all workspaces
    keys = sorted(job[1] for job in metadata_jobs(saver))
    assert keys == sorted([pipeline.metadata_key(made, url), pipeline.metadata_key(trashed, link(site, "/trash"))])
    assert {(job[0]["resource_id"], job[2:]) for job in metadata_jobs(saver)} == {
        (str(made), ("queued", None, None)),
        (str(trashed), ("queued", None, None)),
    }
    assert metadata_jobs(other) == [
        ({"resource_id": str(theirs)}, pipeline.metadata_key(theirs, root), "queued", None, None)
    ]
    assert queued(live_db) == 0  # once: a run again queues nothing, in any workspace
    run()
    assert resource(saver, url)[3:7] == ("ready", 2, "站点的标题", "一个 站点")
    assert resource(other, root)[3:7] == ("ready", 2, "站点的标题", "一个 站点")


def test_0003_leaves_a_metadata_job_already_there_as_it_is(
    saver: Saver, site: Site, run: Callable[..., None], live_db: LiveDatabase
) -> None:
    saver.save(link(site, "/a"), **LINK_ONLY)
    run(turns=0)
    before = metadata_jobs(saver)
    queued(live_db)
    assert metadata_jobs(saver) == before and len(before) == 1


def test_0003_leaves_no_workspace_set_for_what_runs_after_it_in_the_migration(live_db: LiveDatabase) -> None:
    """Row-level security binds the owner too: a later migration in the same transaction starts as 0003 did, in no
    workspace, not in the last one 0003 set."""
    with psycopg.connect(live_db.migrator_url) as driver:
        v0003.queue_metadata(driver)
        assert driver.execute("SELECT current_setting('app.workspace_id', true)").fetchone() == ("",)
        driver.rollback()


def test_0003_adds_the_column_with_its_check_to_a_database_that_lacks_it_and_leaves_one_that_has_it(
    live_db: LiveDatabase,
) -> None:
    with psycopg.connect(live_db.admin_url) as su:  # one transaction, rolled back: the database as it was
        assert su.execute(COLUMN).fetchall() == [(ADR_081,)]  # 0001 made it so
        v0003.add_description(su)  # nothing changes
        assert su.execute(COLUMN).fetchall() == [(ADR_081,)]
        su.execute("ALTER TABLE resources DROP COLUMN page_description")
        v0003.add_description(su)
        assert su.execute(COLUMN).fetchall() == [(ADR_081,)]
        found = su.execute(
            """SELECT data_type, is_nullable FROM information_schema.columns
               WHERE table_name = 'resources' AND column_name = 'page_description'"""
        ).fetchall()
        assert found == [("text", "YES")]
        su.rollback()


def test_techvault_migrate_takes_a_database_made_before_adr_081_to_0003(
    saver: Saver, site: Site, run: Callable[..., None], live_db: LiveDatabase
) -> None:
    """The migration as `techvault migrate` runs it (Alembic, one transaction, the migration role) on the session's
    database put back to 0002 without the column, then put right again whatever happens."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    made = unread_save(saver, run, url, **LINK_ONLY)
    with psycopg.connect(live_db.admin_url) as su:
        su.execute("ALTER TABLE resources DROP COLUMN page_description")
        su.execute("UPDATE alembic.alembic_version SET version_num = '0002' WHERE version_num = '0003'")
    try:
        migrate.upgrade(live_db.migrator_url)
        revision = migrate.current(live_db.migrator_url)
        with psycopg.connect(live_db.admin_url) as su:
            added = su.execute(COLUMN).fetchall()
    finally:
        with psycopg.connect(live_db.admin_url) as su:
            v0003.add_description(su)
            su.execute("UPDATE alembic.alembic_version SET version_num = '0003' WHERE version_num = '0002'")
    assert (revision, added) == ("0003", [(ADR_081,)])
    assert [job[1] for job in metadata_jobs(saver)] == [pipeline.metadata_key(made, url)]
    run()
    assert resource(saver, url)[3:7] == ("ready", 2, "站点的标题", "一个 站点")
