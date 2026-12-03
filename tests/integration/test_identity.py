"""One resource per link in a workspace (R011, T011; docs/06 section 3, docs/11 A02 and A03): the link conservatively
normalised (a GitHub repository by its owner and name) is the resource's alias; saving it again, at the same time or
later, reuses that resource, adds the save as one more source, and merges the new note and tags into it without
overwriting; a resource deleted is restored; a hash that matches another link fails the item instead of merging."""

import hashlib
import json
import threading
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pytest
from conftest import Account, Contract, LiveDatabase, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import jobs, pipeline, worker
from app.ai import policy
from app.db import create_db_engine, set_context

PATH = "/api/v1/ingestions"


@dataclass
class Page:
    """A signed-in browser page of one account, saving through createIngestion."""

    client: TestClient
    csrf: str
    account: Account
    db: LiveDatabase
    contract: Contract

    def save(self, text: str, **fields: Any) -> uuid.UUID:
        body = {"input_text": text, "source_kind": "manual", "client": "web", **fields}
        headers = writes(self.csrf) | {"Idempotency-Key": str(uuid.uuid4()), "Content-Type": "application/json"}
        response = self.client.post(PATH, content=json.dumps(body), headers=headers)
        assert response.status_code == 202, response.text
        return uuid.UUID(self.contract.check("createIngestion", response)["ingestion_id"])

    def status(self, ingestion: uuid.UUID) -> dict[str, Any]:
        response = self.client.get(f"{PATH}/{ingestion}")
        assert response.status_code == 200, response.text
        found: dict[str, Any] = self.contract.check("getIngestion", response)
        return found

    def rows(self, query: str, *params: Any) -> list[tuple[Any, ...]]:
        with self.db.admin() as su:
            return list(su.execute(query, (self.account.workspace_id, *params)).fetchall())


@pytest.fixture
def page(live_app: FastAPI, live_db: LiveDatabase, make_account: Callable[..., Account], contract: Contract) -> Page:
    account = make_account()
    client = browser(live_app)
    return Page(client, sign_in(client, account), account, live_db, contract)


@pytest.fixture
def run_jobs(live_db: LiveDatabase) -> Iterator[Callable[[], None]]:
    """Runs the worker's pipeline handlers until no job is left to take."""
    engine = create_db_engine(live_db.app_url, pool_size=2)

    def run() -> None:
        while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
            pass

    yield run
    engine.dispose()


def test_twenty_saves_of_one_link_at_the_same_time_make_one_resource(page: Page, live_db: LiveDatabase) -> None:
    ws = page.account.workspace_id
    saved = [page.save(f"第 {n} 次 https://example.org/one") for n in range(20)]
    engine = create_db_engine(live_db.app_url, pool_size=20)
    start, failures = threading.Barrier(20), []

    def make(ingestion: uuid.UUID) -> None:
        try:
            with engine.begin() as conn:
                set_context(conn, workspace_id=ws, user_id=page.account.user_id)
                start.wait(10)  # all twenty write at once: only the unique alias decides
                pipeline._make(jobs.Writes(conn), ws, ingestion)
        except BaseException as error:  # handed to the test's own thread, which fails with it
            failures.append(error)

    threads = [threading.Thread(target=make, args=(ingestion,)) for ingestion in saved]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
    finally:
        engine.dispose()
    assert failures == []
    assert page.rows("SELECT count(*) FROM resources WHERE workspace_id = %s") == [(1,)]
    (resource,) = page.rows("SELECT id FROM resources WHERE workspace_id = %s")[0]
    assert page.rows("SELECT normalized_url, resource_id FROM resource_aliases WHERE workspace_id = %s") == [
        ("https://example.org/one", resource)
    ]
    assert page.rows(
        "SELECT count(*) FROM resource_sources WHERE workspace_id = %s AND resource_id = %s", resource
    ) == [(20,)]  # each save one more source
    items = [page.status(ingestion)["items"][0] for ingestion in saved]
    assert sorted(item["status"] for item in items) == ["duplicate"] * 19 + ["succeeded"]
    assert {item["resource_id"] for item in items} == {str(resource)}
    assert {page.status(ingestion)["status"] for ingestion in saved} == {"completed"}
    (note,) = page.rows("SELECT user_note FROM resources WHERE workspace_id = %s")[0]
    assert sorted(note.split("\n\n")) == sorted(f"第 {n} 次" for n in range(20))  # each save's note, each once


@pytest.mark.parametrize(
    ("first", "again"),
    [
        ("https://Example.ORG/a?b=1", "https://example.org/a?b=1"),  # the host's case
        ("https://example.org/a?b=1", "https://example.org/a?utm_source=x&b=1&fbclid=y"),  # tracking parameters
        ("https://example.org:443/a", "https://example.org/a"),  # the default port
        ("https://github.com/Owner/Repo", "git@github.com:owner/repo.git"),  # a repository: its owner and name
        ("https://github.com/owner/repo", "https://github.com/owner/repo/tree/main/docs"),
    ],
)
def test_the_same_link_written_another_way_is_the_same_resource(
    page: Page, run_jobs: Callable[[], None], first: str, again: str
) -> None:
    page.save(first)
    run_jobs()
    second = page.save(again)
    run_jobs()
    assert page.rows("SELECT count(*) FROM resources WHERE workspace_id = %s") == [(1,)]
    assert page.status(second)["items"][0]["status"] == "duplicate"


@pytest.mark.parametrize(
    ("first", "again"),
    [
        ("https://example.org/a", "https://example.org/a/"),  # a trailing slash is not folded
        ("http://example.org/a", "https://example.org/a"),  # nor HTTP turned into HTTPS
        ("https://example.org/A", "https://example.org/a"),  # a path keeps its case
        ("https://example.org/#/a", "https://example.org/#/b"),  # the fragment of a page that routes by it
        ("https://example.org/a?x=1&y=2", "https://example.org/a?y=2&x=1"),  # the query keeps its order
    ],
)
def test_links_that_may_be_different_pages_stay_different_resources(
    page: Page, run_jobs: Callable[[], None], first: str, again: str
) -> None:
    page.save(first)
    page.save(again)
    run_jobs()
    assert page.rows("SELECT count(*) FROM resources WHERE workspace_id = %s") == [(2,)]


def test_a_second_save_merges_its_note_and_tags_and_overwrites_nothing(
    page: Page, run_jobs: Callable[[], None]
) -> None:
    first = page.save("https://example.org/a 第一次的备注", hints={"tags": ["向量", "Search", "初见"]})
    run_jobs()
    (resource, title, kind) = page.rows("SELECT id, title, type FROM resources WHERE workspace_id = %s")[0]
    second = page.save(
        "https://example.org/a 第二次的备注",
        hints={"tags": ["检索", "search ", "\uff33\uff25\uff21\uff32\uff23\uff28", "向量"]},
    )
    third = page.save("https://example.org/a 第二次的备注")  # the same note once more adds nothing
    run_jobs()
    assert page.rows("SELECT id, title, type, user_note FROM resources WHERE workspace_id = %s") == [
        (resource, title, kind, "第一次的备注\n\n第二次的备注")
    ]
    assert sorted(
        page.rows(
            "SELECT t.name, rt.assignment_source FROM resource_tags rt JOIN tags t ON t.id = rt.tag_id"
            " WHERE rt.workspace_id = %s"
        )
    ) == [("Search", "user"), ("初见", "user"), ("向量", "user"), ("检索", "user")]  # each once, as first written
    assert page.rows("SELECT count(*) FROM resource_sources WHERE workspace_id = %s") == [(3,)]
    assert [page.status(i)["items"][0]["status"] for i in (first, second, third)] == [
        "succeeded",
        "duplicate",
        "duplicate",
    ]


def test_a_deleted_resource_saved_again_is_restored(page: Page, run_jobs: Callable[[], None]) -> None:
    page.save("https://example.org/gone")
    run_jobs()
    with page.db.admin() as su:
        su.execute(
            "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE workspace_id = %s",
            (page.account.workspace_id,),
        )
    again = page.save("https://example.org/gone")
    run_jobs()
    (resource,) = page.rows("SELECT id FROM resources WHERE workspace_id = %s")[0]
    assert page.rows("SELECT library_state, deleted_at FROM resources WHERE workspace_id = %s") == [("saved", None)]
    assert page.status(again)["items"][0] == page.status(again)["items"][0] | {
        "status": "duplicate",
        "resource_id": str(resource),
    }


def test_a_hash_that_belongs_to_another_link_fails_its_item_and_merges_nothing(
    page: Page, run_jobs: Callable[[], None]
) -> None:
    """docs/06 section 8: the hash is the physical key; a hash that matches with another normalized link is an error,
    not a merge. With a duplicate beside it, the ingestion is partial."""
    page.save("https://example.org/kept")
    run_jobs()
    (resource,) = page.rows("SELECT id FROM resources WHERE workspace_id = %s")[0]
    other = "https://example.org/collides"
    with page.db.admin() as su:  # an alias of another link that carries this link's hash
        su.execute(
            "INSERT INTO resource_aliases(workspace_id, resource_id, normalized_url, url_hash, kind)"
            " VALUES (%s, %s, 'https://example.org/elsewhere', %s, 'canonical')",
            (page.account.workspace_id, resource, hashlib.sha256(other.encode()).hexdigest()),
        )
    both = page.save(f"https://example.org/kept {other}")
    run_jobs()
    status = page.status(both)
    assert [item["status"] for item in status["items"]] == ["duplicate", "failed"]
    assert status["status"] == "partial"
    assert page.rows("SELECT count(*) FROM resources WHERE workspace_id = %s") == [(1,)]
    assert sorted(page.rows("SELECT source_url FROM resource_sources WHERE workspace_id = %s")) == [
        ("https://example.org/kept",),
        ("https://example.org/kept",),
    ]  # nothing of the colliding link


def test_a_save_that_asks_for_read_later_puts_the_resource_there_again(
    page: Page, run_jobs: Callable[[], None]
) -> None:
    page.save("https://example.org/later")
    run_jobs()
    assert page.rows("SELECT read_later_at FROM resources WHERE workspace_id = %s") == [(None,)]
    page.save("https://example.org/later", options={"read_later": True})
    run_jobs()
    (asked, done) = page.rows("SELECT read_later_at, read_later_done_at FROM resources WHERE workspace_id = %s")[0]
    assert asked is not None and done is None
    with page.db.admin() as su:  # read since
        su.execute(
            "UPDATE resources SET read_later_done_at = now() WHERE workspace_id = %s", (page.account.workspace_id,)
        )
    page.save("https://example.org/later", options={"read_later": True})
    run_jobs()
    (again, done) = page.rows("SELECT read_later_at, read_later_done_at FROM resources WHERE workspace_id = %s")[0]
    assert again > asked and done is None  # unread again


@pytest.mark.parametrize(
    ("first", "then", "kept"),
    [
        ("remote_allowed", "local_only", "local_only"),  # a private note brought later keeps the resource private
        ("local_only", "remote_allowed", "local_only"),  # a looser save does not open what was private
        ("remote_allowed", "disabled", "disabled"),
        ("remote_allowed", "inherit", "local_only"),  # inherit, by the member's preference for the type
    ],
)
def test_a_merge_keeps_the_stricter_ai_policy(
    page: Page, run_jobs: Callable[[], None], live_db: LiveDatabase, first: str, then: str, kept: str
) -> None:
    with page.db.admin() as su:  # the member keeps projects local unless a resource says otherwise
        su.execute(
            "INSERT INTO user_settings(workspace_id, user_id, default_ai_policy) VALUES (%s, %s, %s)",
            (page.account.workspace_id, page.account.user_id, json.dumps({"project": "local_only"})),
        )
    page.save("https://github.com/acme/kept", options={"ai_policy": first})
    run_jobs()
    page.save("https://github.com/acme/kept 只给本机看的备注", options={"ai_policy": then})
    run_jobs()
    (resource,) = page.rows("SELECT id FROM resources WHERE workspace_id = %s")[0]
    engine = create_db_engine(live_db.app_url, pool_size=1)
    try:
        with engine.begin() as conn:
            set_context(conn, workspace_id=page.account.workspace_id, user_id=page.account.user_id)
            assert policy.effective_policies(conn, page.account.workspace_id, [resource])[resource].policy == kept
    finally:
        engine.dispose()
    assert page.rows("SELECT user_note FROM resources WHERE workspace_id = %s") == [("只给本机看的备注",)]


def test_a_merge_moves_the_revisions_on(page: Page, run_jobs: Callable[[], None]) -> None:
    page.save("https://example.org/rev")
    run_jobs()
    before = page.rows("SELECT revision, user_revision FROM resources WHERE workspace_id = %s")[0]
    page.save("https://example.org/rev 新的备注", hints={"tags": ["新"]})
    run_jobs()
    after = page.rows("SELECT revision, user_revision FROM resources WHERE workspace_id = %s")[0]
    assert after == (before[0] + 1, before[1] + 1)  # what a client read before the merge is stale now


@pytest.mark.parametrize(
    ("link", "known"),
    [
        ("https://github.com/acme/one/tree/main", "https://github.com/acme/one"),
        ("git@github.com:Acme/One.git", "https://github.com/acme/one"),
        ("https://github.com/acme/one/../../team/two", "https://github.com/acme/one/../../team/two"),
        ("https://github.com/acme/one/%2E%2e/x", "https://github.com/acme/one/%2E%2e/x"),
        ("git@forge.example:team/repo.git", None),  # git's SCP form: only a GitHub repository has an identity
        ("https://a.example/x\x01y", None),  # what canonical_url refuses as written has none
    ],
)
def test_a_link_s_identity(link: str, known: str | None) -> None:
    assert pipeline.identity(link) == known


def test_a_link_without_an_identity_makes_a_resource_each_time(page: Page, run_jobs: Callable[[], None]) -> None:
    page.save("git@forge.example:team/repo.git")
    page.save("git@forge.example:team/repo.git")
    page.save("https://github.com/acme/one/../../team/two")
    page.save("https://github.com/acme/one")
    run_jobs()
    assert page.rows("SELECT count(*) FROM resources WHERE workspace_id = %s") == [(4,)]


def test_a_tag_that_folds_longer_than_its_column_is_saved_as_its_own(page: Page, run_jobs: Callable[[], None]) -> None:
    saved = page.save("https://example.org/long", hints={"tags": ["ß" * 51, "ß" * 52]})  # 102 and 104 when folded
    run_jobs()
    assert page.status(saved)["items"][0]["status"] == "succeeded"
    keys = sorted(key for (key,) in page.rows("SELECT normalized_name FROM tags WHERE workspace_id = %s"))
    assert len(keys) == 2 and all(len(key) == 100 for key in keys)  # two tags, never cut into one


def test_saves_whose_tags_come_in_opposite_orders_do_not_wait_on_each_other(page: Page, live_db: LiveDatabase) -> None:
    """Two saves that make the same new tags, one in the other's reverse order: each new tag's row is held by the save
    that made it till it commits, so taken in the order given they would wait on each other (a deadlock); taken in
    one order, one waits for the other and both are made at their first try."""
    ws = page.account.workspace_id
    engine = create_db_engine(live_db.app_url, pool_size=2)
    failures: list[BaseException] = []

    def make(ingestion: uuid.UUID, start: threading.Barrier) -> None:
        try:
            with engine.begin() as conn:
                set_context(conn, workspace_id=ws, user_id=page.account.user_id)
                start.wait(10)
                pipeline._make(jobs.Writes(conn), ws, ingestion)
        except BaseException as error:  # handed to the test's own thread, which fails with it
            failures.append(error)

    try:
        for round_ in range(5):
            names = [f"new{round_}-{n:02d}" for n in range(20)]  # new in this round: their rows are made now
            pair = [
                page.save(f"https://example.org/up{round_}", hints={"tags": names}),
                page.save(f"https://example.org/down{round_}", hints={"tags": names[::-1]}),
            ]
            start = threading.Barrier(2)
            threads = [threading.Thread(target=make, args=(ingestion, start)) for ingestion in pair]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(60)
    finally:
        engine.dispose()
    assert failures == []  # no deadlock: every save made at its first try
    assert page.rows("SELECT count(*) FROM resource_tags WHERE workspace_id = %s") == [(200,)]
    assert page.rows("SELECT count(*) FROM tags WHERE workspace_id = %s") == [(100,)]
