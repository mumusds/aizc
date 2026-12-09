"""One resource per link in a workspace (R011, T011; docs/06 section 3, docs/11 A02 and A03): the link conservatively
normalised (a GitHub repository by its owner and name) is the resource's alias; saving it again, at the same time or
later, reuses that resource, adds the save as one more source, and merges the new note and tags into it without
overwriting; a resource deleted is restored; a hash that matches another link fails the item instead of merging."""

import hashlib
import json
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pytest
from conftest import Account, Contract, LiveDatabase, Stages, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text as sql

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
def run_jobs(live_db: LiveDatabase, stages: Stages) -> Iterator[Callable[[], None]]:
    """Runs the save's stages (conftest.stages) until no job is left to take."""
    engine = create_db_engine(live_db.app_url, pool_size=2)
    handlers = stages(engine)

    def run() -> None:
        while worker.cycle(engine, handlers, timedelta(seconds=30)):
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
    # the save that made it waits for its page (ADR-050); the nineteen merged into it are done
    assert sorted(item["status"] for item in items) == ["duplicate"] * 19 + ["processing"]
    assert {item["resource_id"] for item in items} == {str(resource)}
    assert sorted(page.status(ingestion)["status"] for ingestion in saved) == ["completed"] * 19 + ["processing"]
    (note,) = page.rows("SELECT user_note FROM resources WHERE workspace_id = %s")[0]
    assert sorted(note.split("\n\n")) == sorted(f"第 {n} 次" for n in range(20))  # each save's note, each once


@pytest.mark.parametrize(
    ("first", "again"),
    [
        ("https://Example.ORG/a?b=1", "https://example.org/a?b=1"),  # the host's case
        ("https://example.org/a?b=1", "https://example.org/a?utm_source=x&b=1&fbclid=y"),  # tracking parameters
        ("https://example.org:443/a", "https://example.org/a"),  # the default port
        ("https://github.com/Owner/Repo", "git@github.com:owner/repo.git"),  # a repository: its owner and name
        ("https://github.com/Acme/One.GIT", "https://github.com/acme/one.git"),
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


@pytest.mark.parametrize("state", ["deleted", "archived", "discovered"])
def test_a_resource_out_of_the_library_saved_again_is_back_in_it(
    page: Page, run_jobs: Callable[[], None], state: str
) -> None:
    page.save("https://example.org/gone")
    run_jobs()
    with page.db.admin() as su:
        su.execute(
            "UPDATE resources SET library_state = %s,"
            " deleted_at = CASE WHEN %s = 'deleted' THEN now() END WHERE workspace_id = %s",
            (state, state, page.account.workspace_id),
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
        ("git@github.com:acme/one/../../team/two.git", None),  # and only as owner/name
        ("git@github.com:acme/one/extra.git", None),
        ("https://faß.example/x", "https://xn--fa-hia.example/x"),  # the host as the saved address has it
        ("https://xn--fa-hia.example/x", "https://xn--fa-hia.example/x"),
        ("https://fass.example/x", "https://fass.example/x"),
        ("https://github.com/codespaces/new?repo=101", "https://github.com/codespaces/new?repo=101"),  # a query
        ("https://github.com/marketplace/actions/checkout", "https://github.com/marketplace/actions/checkout"),
        ("https://github.com/acme/one/issues/7", "https://github.com/acme/one"),  # a page of the repository
        ("https://github.com/acme/one/settings-of-mine", "https://github.com/acme/one/settings-of-mine"),
        ("https://github.com/Acme/One.GIT", "https://github.com/acme/one"),
        ("https://github.com/acme/.GIT", "https://github.com/acme/.GIT"),  # no name left: not a repository
        ("https://github.com/acme/..GIT", "https://github.com/acme/..GIT"),  # a dot segment left
        ("https://github.com/acme/DEMO.GIT.GIT", "https://github.com/acme/DEMO.GIT.GIT"),  # .git once only
        ("git@github.com:acme/demo.git.git", None),  # in git's SCP form too
        ("git@github.com.:acme/tool.git", "https://github.com/acme/tool"),  # the host's root dot, as over https
        ("https://github.com./acme/tool", "https://github.com/acme/tool"),
        ("git@github.com..:acme/tool.git", None),  # one root dot at most
        ("https://github.com//acme/tool/issues/7", "https://github.com//acme/tool/issues/7"),  # an empty segment
        ("https://github.com/acme/tool/", "https://github.com/acme/tool"),
        ("https://github.com:80/acme/one/issues/1", "https://github.com:80/acme/one/issues/1"),  # another port
        ("https://github.com:443/acme/one", "https://github.com/acme/one"),
        ("https://github.com/acme/one#readme", "https://github.com/acme/one#readme"),  # a fragment: its own
        ("https://github.com/codespaces/new#a", "https://github.com/codespaces/new#a"),  # GitHub's own page
        ("https://github.com/Codespaces/New", "https://github.com/Codespaces/New"),  # not lower-cased as a repository
        ("https://github.com/enterprises/acme/security", "https://github.com/enterprises/acme/security"),
        ("https://ab\uff3bcd.example/doc", None),  # a host the saved address keeps as written
        ("https://a\u2024example.org/doc", None),  # one normalising would make another site's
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


def _effective(live_db: LiveDatabase, page: Page) -> policy.Effective:
    (resource,) = page.rows("SELECT id FROM resources WHERE workspace_id = %s")[0]
    engine = create_db_engine(live_db.app_url, pool_size=1)
    try:
        with engine.begin() as conn:
            set_context(conn, workspace_id=page.account.workspace_id, user_id=page.account.user_id)
            return policy.effective_policies(conn, page.account.workspace_id, [resource])[resource]
    finally:
        engine.dispose()


def _prefer(page: Page, choice: dict[str, str]) -> None:
    with page.db.admin() as su:
        su.execute(
            "INSERT INTO user_settings(workspace_id, user_id, default_ai_policy) VALUES (%s, %s, %s)"
            " ON CONFLICT (workspace_id, user_id) DO UPDATE SET default_ai_policy = EXCLUDED.default_ai_policy",
            (page.account.workspace_id, page.account.user_id, json.dumps(choice)),
        )


def test_an_explicit_private_choice_stays_when_preferences_loosen(
    page: Page, run_jobs: Callable[[], None], live_db: LiveDatabase
) -> None:
    _prefer(page, {"project": "local_only"})
    page.save("https://github.com/acme/private")  # inherit: local now, by the preference
    run_jobs()
    page.save("https://github.com/acme/private 只在本机的备注", options={"ai_policy": "local_only"})
    run_jobs()
    _prefer(page, {"project": "remote_allowed"})  # loosened afterwards
    assert _effective(live_db, page) == policy.Effective("local_only", explicit=True, secret=False)


def test_content_saved_without_a_choice_gets_no_explicit_grant_from_another_save(
    page: Page, run_jobs: Callable[[], None], live_db: LiveDatabase
) -> None:
    page.save("https://github.com/acme/open", options={"ai_policy": "remote_allowed"})
    run_jobs()
    page.save("https://github.com/acme/open 没有明确授权的备注")  # inherit: remote by default, but not explicitly
    run_jobs()
    effective = _effective(live_db, page)
    assert (effective.policy, effective.explicit) == ("remote_allowed", False)  # explicit_per_resource refuses it
    refused = policy.refusal(
        [effective],
        location="remote",
        role="generation",
        remote_content_policy="explicit_per_resource",
        remote_providers_allowed=True,
        workspace_enabled=True,
        entry_enabled=True,
    )
    assert refused == "policy_forbids_remote"


def test_a_save_whose_type_is_kept_stricter_makes_the_resource_so(
    page: Page, run_jobs: Callable[[], None], live_db: LiveDatabase
) -> None:
    page.save("https://example.org/typed")  # an article: remote by default
    run_jobs()
    page.save("https://example.org/typed 当作笔记", hints={"type_hint": "note"})  # a note: local by default
    run_jobs()
    assert _effective(live_db, page).policy == "local_only"


def test_one_site_written_in_unicode_or_punycode_is_one_resource_and_another_site_is_not(
    page: Page, run_jobs: Callable[[], None]
) -> None:
    for link in ("https://faß.example/x", "https://xn--fa-hia.example/x", "https://fass.example/x"):
        page.save(link)
    run_jobs()
    assert sorted(page.rows("SELECT original_url FROM resources WHERE workspace_id = %s")) == [
        ("https://fass.example/x",),
        ("https://xn--fa-hia.example/x",),
    ]


@pytest.mark.parametrize("scp", ["git@github.com:acme/one/../../team/two.git", "git@github.com:acme/one.git.git"])
def test_a_repository_and_another_path_in_git_s_scp_form_stay_apart(
    page: Page, run_jobs: Callable[[], None], scp: str
) -> None:
    page.save("https://github.com/acme/one 仓库自己的备注")
    run_jobs()
    page.save(f"{scp} 另一个地址的备注")
    run_jobs()
    assert sorted(note for (note,) in page.rows("SELECT user_note FROM resources WHERE workspace_id = %s")) == [
        "仓库自己的备注",
        "另一个地址的备注",
    ]


def test_a_name_that_lower_case_makes_ascii_is_not_the_ascii_repository(
    page: Page, run_jobs: Callable[[], None]
) -> None:
    kelvin = "https://github.com/acme/\u212ait"  # the Kelvin sign before "it": lower() makes it k
    assert pipeline.identity(kelvin) != "https://github.com/acme/kit"
    page.save(f"{kelvin} 一篇文章")
    run_jobs()
    page.save("https://github.com/acme/kit 真正的仓库")
    run_jobs()
    assert page.rows("SELECT count(*) FROM resources WHERE workspace_id = %s") == [(2,)]


def test_a_repository_with_the_host_s_root_dot_is_one_resource_in_both_forms(
    page: Page, run_jobs: Callable[[], None]
) -> None:
    for link in ("git@github.com.:acme/tool.git", "git@github.com.:acme/tool.git", "https://github.com./acme/tool"):
        page.save(link)
    run_jobs()
    assert page.rows("SELECT count(*) FROM resources WHERE workspace_id = %s") == [(1,)]


def test_an_odd_address_saved_first_does_not_take_the_repository_s_place(
    page: Page, run_jobs: Callable[[], None]
) -> None:
    page.save("https://github.com//acme/tool/issues/7")
    run_jobs()
    real = page.save("https://github.com/acme/tool")
    run_jobs()
    assert page.status(real)["items"][0]["status"] == "succeeded"
    assert sorted(url for (url,) in page.rows("SELECT original_url FROM resources WHERE workspace_id = %s")) == [
        "https://github.com//acme/tool/issues/7",
        "https://github.com/acme/tool",
    ]


def test_a_tag_is_shown_as_first_written_spaces_and_all(page: Page, run_jobs: Callable[[], None]) -> None:
    page.save("https://example.org/shown", hints={"tags": ["　Search "]})
    run_jobs()
    page.save("https://example.org/shown", hints={"tags": ["search"]})
    run_jobs()
    assert page.rows("SELECT name, normalized_name FROM tags WHERE workspace_id = %s") == [("　Search ", "search")]


def test_a_long_repository_name_is_one_repository_however_its_suffix_is_written() -> None:
    name = "a" * 100  # links.REPO's longest
    spellings = [f"https://github.com/acme/{name}{suffix}" for suffix in ("", ".git", ".GIT")]
    assert {pipeline.identity(link) for link in spellings} == {f"https://github.com/acme/{name}"}


@pytest.mark.parametrize("there_already", [False, True])
def test_saves_of_the_same_links_in_opposite_orders_do_not_wait_on_each_other(
    page: Page, run_jobs: Callable[[], None], live_db: LiveDatabase, there_already: bool
) -> None:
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
            links = [f"https://example.org/batch{round_}-{n}" for n in range(6)]
            if there_already:  # their resources made first: the saves then take the resources' rows
                page.save(" ".join(links))
                run_jobs()
            pair = [page.save(" ".join(links)), page.save(" ".join(links[::-1]))]
            start = threading.Barrier(2)
            threads = [threading.Thread(target=make, args=(ingestion, start)) for ingestion in pair]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(60)
            ids = dict(
                page.rows(
                    "SELECT original_url, id FROM resources WHERE workspace_id = %s AND original_url = ANY(%s)", links
                )
            )
            for ingestion, written in zip(pair, (links, links[::-1]), strict=True):  # the receipt in the order written
                items = page.status(ingestion)["items"]
                assert [item["resource_id"] for item in items] == [str(ids[link]) for link in written]
                if there_already:
                    assert {item["status"] for item in items} == {"duplicate"}
    finally:
        engine.dispose()
    assert failures == []  # no deadlock: every save made at its first try
    assert page.rows("SELECT count(*) FROM resources WHERE workspace_id = %s") == [(30,)]
    assert page.rows("SELECT count(*) FROM resource_sources WHERE workspace_id = %s") == [
        (90 if there_already else 60,)
    ]


def test_a_merge_waiting_for_the_resource_is_never_dated_before_it(page: Page, live_db: LiveDatabase) -> None:
    ws = page.account.workspace_id
    earlier, later = page.save("https://example.org/when 早开始的"), page.save("https://example.org/when")
    engine = create_db_engine(live_db.app_url, pool_size=2)
    try:
        with engine.begin() as first:
            set_context(first, workspace_id=ws, user_id=page.account.user_id)
            first.execute(sql("SELECT now()"))  # this transaction's time is fixed from here
            with engine.begin() as second:  # the resource is made, later, by another save
                set_context(second, workspace_id=ws, user_id=page.account.user_id)
                pipeline._make(jobs.Writes(second), ws, later)
            pipeline._make(jobs.Writes(first), ws, earlier)  # then merged into, by the transaction begun before
    finally:
        engine.dispose()
    ((made, changed),) = page.rows("SELECT created_at, updated_at FROM resources WHERE workspace_id = %s")
    assert changed >= made


def test_a_tag_that_reads_like_a_long_tag_s_key_is_still_a_tag_of_its_own(
    page: Page, run_jobs: Callable[[], None]
) -> None:
    long = "\ufb03" * 34  # ffi as one letter: 102 letters once NFKC writes it out
    folded = unicodedata.normalize("NFKC", long).casefold()
    lookalike = "\ufb03" * 11 + "\ufb00" + "~" + hashlib.sha256(folded.encode()).hexdigest()  # 100 letters folded
    saved = page.save("https://example.org/keys", hints={"tags": [long, lookalike]})
    run_jobs()
    assert page.status(saved)["items"][0]["status"] == "succeeded"
    assert page.rows("SELECT count(*) FROM resource_tags WHERE workspace_id = %s") == [(2,)]


@pytest.mark.parametrize("both_inherit", [False, True])
def test_a_note_of_another_type_on_inherit_keeps_the_merged_resource_private(
    page: Page, run_jobs: Callable[[], None], live_db: LiveDatabase, both_inherit: bool
) -> None:
    _prefer(page, {"note": "remote_allowed"})  # even a note may go out now, by preference
    first = {} if both_inherit else {"options": {"ai_policy": "remote_allowed"}}
    page.save("https://example.org/typed", **first)  # an article
    run_jobs()
    page.save("https://example.org/typed 当作笔记", hints={"type_hint": "note"})  # a note, on inherit
    run_jobs()
    _prefer(page, {"note": "local_only"})  # the preference for notes tightened afterwards
    effective = _effective(live_db, page)
    assert (effective.policy, effective.explicit) == ("local_only", True)  # explicit and private, whatever it says
    refused = policy.refusal(
        [effective],
        location="remote",
        role="generation",
        remote_content_policy="public_only",
        remote_providers_allowed=True,
        workspace_enabled=True,
        entry_enabled=True,
    )
    assert refused == "policy_forbids_remote"


@pytest.mark.parametrize(
    ("first", "again"),
    [
        ("https://github.com/codespaces/new?repo=101", "https://github.com/codespaces/new?repo=202"),
        ("https://github.com/marketplace/actions/checkout", "https://github.com/marketplace/actions/setup-node"),
        ("https://github.com/acme/one", "https://github.com/acme/one?tab=readme-ov-file"),
        ("https://example.org/f?sig=sample&part[]=1", "https://example.org/f?sig=sample&part%5B%5D=1"),  # signed
        ("https://github.com/codespaces/new#a", "https://github.com/codespaces/new#b"),
        ("https://github.com/acme/one", "https://github.com/acme/one/find/main"),  # a page not known as its own
        ("https://github.com/acme/", "https://github.com/acme/.GIT"),  # a user's page and no repository
        ("https://github.com/acme/one", "https://github.com:80/acme/one/issues/1"),
        ("https://a.example.org/doc", "https://a\u2024example.org/doc"),
    ],
)
def test_pages_a_repository_or_a_signature_cannot_vouch_for_stay_apart(
    page: Page, run_jobs: Callable[[], None], first: str, again: str
) -> None:
    page.save(first)
    page.save(again)
    run_jobs()
    assert page.rows("SELECT count(*) FROM resources WHERE workspace_id = %s") == [(2,)]


def test_a_repository_s_page_is_the_repository(page: Page, run_jobs: Callable[[], None]) -> None:
    page.save("https://github.com/acme/one")
    run_jobs()
    again = page.save("https://github.com/acme/one/issues/7 这个问题")
    run_jobs()
    assert page.status(again)["items"][0]["status"] == "duplicate"


def test_a_save_none_of_whose_items_was_made_leaves_no_tag(page: Page, run_jobs: Callable[[], None]) -> None:
    page.save("https://example.org/kept")
    run_jobs()
    (resource,) = page.rows("SELECT id FROM resources WHERE workspace_id = %s")[0]
    other = "https://example.org/collides"
    with page.db.admin() as su:  # another link's alias carrying this link's hash: this one cannot be made
        su.execute(
            "INSERT INTO resource_aliases(workspace_id, resource_id, normalized_url, url_hash, kind)"
            " VALUES (%s, %s, 'https://example.org/elsewhere', %s, 'canonical')",
            (page.account.workspace_id, resource, hashlib.sha256(other.encode()).hexdigest()),
        )
    failed = page.save(other, hints={"tags": ["从未用过"]})
    run_jobs()
    assert page.status(failed)["status"] == "failed"
    assert page.rows("SELECT count(*) FROM tags WHERE workspace_id = %s") == [(0,)]


def test_a_link_without_an_identity_does_not_hold_back_the_others_of_its_save(
    page: Page, run_jobs: Callable[[], None]
) -> None:
    saved = page.save("https://ab\uff3bcd.example/doc https://example.org/fine")
    run_jobs()
    status = page.status(saved)
    # both made; the first's page is not had, as the fetcher refuses its address (ADR-050), so the save is partial
    assert [(item["status"], bool(item["resource_id"])) for item in status["items"]] == [
        ("needs_action", True),
        ("succeeded", True),
    ]
    assert status["status"] == "partial"


def test_a_tag_nfkc_writes_with_a_space_is_one_tag(page: Page, run_jobs: Callable[[], None]) -> None:
    page.save("https://example.org/kana", hints={"tags": ["\u309b"]})  # NFKC: a space, then U+3099
    run_jobs()
    page.save("https://example.org/kana", hints={"tags": [" \u3099"]})
    run_jobs()
    assert page.rows("SELECT name FROM tags WHERE workspace_id = %s") == [("\u309b",)]  # as first written


def test_a_save_takes_the_resources_there_already_in_the_order_a_model_call_does(
    page: Page, run_jobs: Callable[[], None], live_db: LiveDatabase
) -> None:
    """A model call locks its resources in their ids' order (app.ai.egress, FOR SHARE). A save of two links whose
    resources are there, their aliases' hashes in the other order than their ids, must take them in that same order:
    here the call holds the first while the save waits, then takes the second."""
    ws = page.account.workspace_id
    for n in range(50):  # two resources whose aliases' hashes come in the other order than their ids
        a, b = f"https://example.org/x{n}", f"https://example.org/y{n}"
        page.save(a)
        page.save(b)
        run_jobs()
        ids = dict(
            page.rows(
                "SELECT original_url, id FROM resources WHERE workspace_id = %s AND original_url = ANY(%s)", [a, b]
            )
        )
        hashes = {url: hashlib.sha256(str(pipeline.identity(url)).encode()).hexdigest() for url in (a, b)}
        if (hashes[a] < hashes[b]) != (ids[a] < ids[b]):
            break
    else:
        pytest.fail("no such pair in 50")
    low, high = sorted(ids.values())
    saving = page.save(f"{a} {b}")
    engine = create_db_engine(live_db.app_url, pool_size=2)
    failures: list[BaseException] = []

    pids: dict[str, int] = {}

    def save() -> None:
        try:
            with engine.begin() as conn:
                set_context(conn, workspace_id=ws, user_id=page.account.user_id)
                pids["save"] = conn.execute(sql("SELECT pg_backend_pid()")).scalar_one()
                pipeline._make(jobs.Writes(conn), ws, saving)
        except BaseException as error:  # handed to the test's own thread, which fails with it
            failures.append(error)

    thread = threading.Thread(target=save)
    try:
        with engine.begin() as call, page.db.admin() as watcher:
            set_context(call, workspace_id=ws, user_id=page.account.user_id)
            call.execute(sql("SET LOCAL lock_timeout = '10s'"))
            pids["call"] = call.execute(sql("SELECT pg_backend_pid()")).scalar_one()
            take = "SELECT id FROM resources WHERE workspace_id = :ws AND id = :id FOR SHARE"
            call.execute(sql(take), {"ws": ws, "id": low})
            thread.start()

            def blocked() -> bool:  # this save waits for this call, and for nothing else
                if "save" not in pids:
                    return False
                found = watcher.execute("SELECT pg_blocking_pids(%s)", (pids["save"],)).fetchone()
                return bool(found and found[0] == [pids["call"]])

            deadline = time.monotonic() + 10
            while not blocked():
                assert time.monotonic() < deadline, "the save never waited for the call"
                time.sleep(0.02)
            call.execute(sql(take), {"ws": ws, "id": high})  # a deadlock here, or in the save, if the orders differ
        thread.join(30)
    finally:
        engine.dispose()
    assert failures == []
    assert [item["status"] for item in page.status(saving)["items"]] == ["duplicate", "duplicate"]
