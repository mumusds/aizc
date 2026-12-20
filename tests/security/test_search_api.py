"""searchKnowledge's keyword mode (R037, M1's minimal search): permission first, then every word in the title or the
saved raw input; a secret by its label alone; filters, scopes, order and pages as the contract has them."""

import base64
import dataclasses
import json
import random
import re
import time
import types
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import Account, Contract, LiveDatabase, bearer, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api import schemas
from app.api import search as search_api
from app.db import create_db_engine, set_context

PATH = "/api/v1/search"


@dataclass
class Searcher:
    """A signed-in browser page of one account, and that account's workspace to seed resources into."""

    page: TestClient
    csrf: str
    account: Account
    db: LiveDatabase
    contract: Contract

    def search(self, query: str, status: int = 200, **fields: Any) -> Any:
        response = self.page.post(PATH, json={"query": query, "mode": "keyword", **fields}, headers=writes(self.csrf))
        assert response.status_code == status, response.text
        return self.contract.check("searchKnowledge", response)

    def ids(self, query: str, **fields: Any) -> list[uuid.UUID]:
        return [uuid.UUID(hit["resource_id"]) for hit in self.search(query, **fields)["results"]]

    def seed(self, title: str, *, raw_input: str | None = None, **columns: Any) -> uuid.UUID:
        """A resource in this workspace (as T001's save will write it), with one source if raw_input is given."""
        values = {"type": "note", "source_kind": "manual", **columns, "title": title}
        if values["type"] == "secret":
            values["ai_policy"] = "disabled"
        names = ", ".join(values)
        marks = ", ".join(["%s"] * len(values))
        with self.db.admin() as su:
            row = su.execute(
                f"INSERT INTO resources(workspace_id, {names}) VALUES (%s, {marks}) RETURNING id",  # noqa: S608
                (self.account.workspace_id, *values.values()),
            ).fetchone()
            assert row
            if raw_input is not None:
                su.execute(
                    "INSERT INTO resource_sources(workspace_id, resource_id, capture_method, raw_input)"
                    " VALUES (%s, %s, 'command_bar', %s)",
                    (self.account.workspace_id, row[0], raw_input),
                )
        resource_id: uuid.UUID = row[0]
        return resource_id


@pytest.fixture
def searcher(
    live_app: FastAPI, live_db: LiveDatabase, make_account: Callable[..., Account], contract: Contract
) -> Iterator[Searcher]:
    account = make_account()
    page = browser(live_app)
    yield Searcher(page, sign_in(page, account), account, live_db, contract)


def test_a_word_in_the_title_alone_or_in_the_raw_input_alone_finds_the_resource(searcher: Searcher) -> None:
    by_title = searcher.seed("pgvector 入门笔记")
    by_raw = searcher.seed("收藏的一条备忘", raw_input="记得试试 pgvector 的 HNSW 索引")
    searcher.seed("无关的资源", raw_input="完全不相干")

    body = searcher.search("pgvector")
    assert [uuid.UUID(h["resource_id"]) for h in body["results"]] == [by_title, by_raw]  # the title weighs more
    title_hit, raw_hit = body["results"]
    assert title_hit["match_reasons"] == ["title"] and raw_hit["match_reasons"] == ["raw_input"]
    assert title_hit["rank_score"] > raw_hit["rank_score"] > 0
    assert raw_hit["snippet"] == "记得试试 pgvector 的 HNSW 索引"
    assert raw_hit["is_encrypted"] is False and raw_hit["block_ids"] == [] and raw_hit["resource_type"] == "note"
    assert body["query"] == "pgvector" and body["answer"] is None and body["degraded_reasons"] == []
    assert body["next_cursor"] is None
    assert searcher.ids("入门") == [by_title]
    assert searcher.ids("HNSW") == [by_raw]


def test_every_word_must_appear_case_aside_and_wildcards_are_plain_characters(searcher: Searcher) -> None:
    both = searcher.seed("Postgres 向量检索", raw_input="HNSW index")
    searcher.seed("100% 的覆盖率_统计")
    assert searcher.ids("postgres hnsw") == [both]  # one word in the title, one in the raw input
    assert searcher.ids("  POSTGRES　向量  ") == [both]  # any space between words, upper case alike
    assert searcher.ids("postgres 不存在的词") == []
    assert searcher.ids("%") != [] and searcher.ids("Postgres %") == []  # % and _ are no LIKE wildcards
    assert searcher.ids("覆盖率_统计") != [] and searcher.ids("覆盖_率") == []
    assert searcher.search("   ")["results"] == []  # no word: nothing is found, not everything


def test_permission_comes_first_another_workspace_and_deleted_resources_are_never_found(
    searcher: Searcher, live_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    mine = searcher.seed("知藏的检索设计")
    deleted = searcher.seed("知藏的检索设计（已删）", library_state="deleted", deleted_at=datetime.now(UTC))
    archived = searcher.seed("知藏的检索设计（归档）", library_state="archived")
    discovered = searcher.seed("知藏的检索设计（发现）", library_state="discovered")
    other_account = make_account()
    page = browser(live_app)
    other = Searcher(page, sign_in(page, other_account), other_account, searcher.db, contract)
    theirs = other.seed("知藏的检索设计（别人的）")

    assert searcher.ids("检索设计") == [mine]  # saved only by default
    assert set(searcher.ids("检索设计", filters={"library_states": ["saved", "archived", "discovered"]})) == {
        mine,
        archived,
        discovered,
    }
    assert deleted not in searcher.ids("检索设计", filters={"library_states": ["archived"]})
    being_deleted = searcher.seed("知藏的检索设计（删除中）", deleted_at=datetime.now(UTC))  # state not yet moved
    assert being_deleted not in searcher.ids("检索设计")
    assert other.ids("检索设计") == [theirs]


def test_a_secret_is_found_by_its_label_alone_with_an_empty_snippet(searcher: Searcher) -> None:
    secret = searcher.seed("公司 VPN 账号", type="secret", raw_input="vpnword 不该被搜到", user_note="vpnnote")
    hits = searcher.search("VPN")["results"]
    assert [uuid.UUID(h["resource_id"]) for h in hits] == [secret]
    assert hits[0]["is_encrypted"] is True and hits[0]["snippet"] == "" and hits[0]["match_reasons"] == ["title"]
    assert searcher.ids("vpnword") == []
    assert searcher.ids("vpnnote", scope="urls") == []


def test_scope_urls_looks_in_the_title_the_link_and_the_note_not_the_raw_input(searcher: Searcher) -> None:
    linked = searcher.seed(
        "一个仓库",
        type="project",
        original_url="https://github.com/pgvector/pgvector",
        user_note="向量扩展",
        raw_input="rawonlyword",
    )
    assert searcher.ids("github.com/pgvector", scope="urls") == [linked]
    hit = searcher.search("向量扩展", scope="urls")["results"][0]
    assert hit["match_reasons"] == ["user_note"] and hit["original_url"] == "https://github.com/pgvector/pgvector"
    assert searcher.ids("rawonlyword", scope="urls") == []
    assert searcher.ids("rawonlyword") == [linked]


@pytest.mark.parametrize(
    ("word", "found"),
    [
        ("中文手册", True),  # escaped as the link holds it, case aside
        ("手册?q=值", True),  # what a URI holds as it is stays, the rest escaped
        ("册 值", True),  # each word on its own
        ("%E5%86%8C", True),  # the escapes themselves, as the link has them
        ("例子", False),  # a host is in punycode, not escaped: not found by its words (ADR-059)
        ("中文手冊", False),  # another character: other bytes
    ],
)
def test_scope_urls_finds_a_link_by_the_words_it_holds_escaped(searcher: Searcher, word: str, found: bool) -> None:
    """ADR-059: an article's title is its page's once read, so the words of its link written in another script are
    found in its link, which holds them percent-escaped as UTF-8 (links.openable)."""
    linked = searcher.seed(
        "page",
        type="article",
        original_url="https://xn--fsqu00a.xn--0zwm56d/%E4%B8%AD%E6%96%87%E6%89%8B%E5%86%8C?q=%E5%80%BC",
    )
    hits = searcher.search(word, scope="urls")["results"]
    assert [uuid.UUID(hit["resource_id"]) for hit in hits] == ([linked] if found else [])
    assert all(hit["match_reasons"] == ["original_url"] for hit in hits)


@pytest.mark.parametrize(
    ("link", "word", "found"),
    [
        ("https://e.org/%C3%89cole", "école", True),  # the link keeps É as written: either case is looked for
        ("https://e.org/%C3%89cole", "École", True),
        ("https://e.org/%C3%A9cole", "ÉCOLE", True),
        ("https://e.org/%C3%9Cber", "über", True),
        ("https://e.org/100%25off", "100%off", True),  # a lone % is %25 in the link (links.openable)
        ("https://e.org/100%25%E6%9C%89%E6%95%88", "100%有效", True),
        ("https://e.org/a%41b", "a%41b", True),  # an escape is one as written
        ("https://e.org/a%2541b", "a%41b", False),  # the link has "%41" as text: "%2541"
        ("https://e.org/a%254z", "a%4z", True),  # one hex digit makes no escape
        ("https://e.org/a.b(c)", "a.b(c)", True),  # a URI's own characters are as they are, not a pattern's
        ("https://e.org/axb(c)", "a.b(c)", False),
        ("https://e.org/abbc", "ab+c", False),
        ("https://e.org/%E2%84%AAelvin", "\u212aelvin", True),  # as written: the Kelvin sign's lower case is k
        ("https://e.org/%C4%B0stanbul", "\u0130stanbul", True),  # İ's lower case is i
        ("https://e.org/%C7%85uro", "\u01c5uro", True),  # ǅ is neither its lower case nor its upper case
        ("https://e.org/%E2%84%AAelvin", "KELVIN \u212aelvin", True),  # one word written two ways: each looked for
        ("https://e.org/%6Belvin", "\u212aelvin", True),  # its lower case k escaped too
        ("https://e.org/k%C3%B6", "\u212a\u00f6", True),  # and as it is, beside an escape
        ("https://[2001:db8::1]/%E4%B8%AD%E6%96%87", "https://[2001:db8::1]/中文", True),  # a host's brackets as is
        ("https://e.org/a?x=%5B1%5D", "x=[1]", True),  # in a query escaped
        ("https://e.org/a1b", "a[1]b", False),
        ("https://e.org/doc#C%23%E6%8C%87%E5%8D%97", "C#指南", True),  # a # in the fragment is %23
        ("https://e.org/a#top", "a?#top", True),  # an empty query is left out
        ("https://e.org/abc", "c#", False),  # a # the word ends with is not one left out
        ("https://e.org/ab", "a?b", False),  # nor a ? before no #
        ("https://e.org/a%23top", "a?#top", False),  # nor one before a # the fragment holds (%23)
        ("https://e.org/a#p?%23top", "a#p?#top", True),  # in a fragment a ? stays, a later # is %23
        ("https://e.org/a#p%23top", "a#p?#top", False),
        ("https://e.org/a?q=p#top", "a?q=p?#top", False),  # in a query a ? stays
        ("https://e.org/a?q=p#top", "p?#top", False),  # in the link's query too
        ("https://e.org/a?q=p?#top", "p?#top", True),
        ("https://e.org/p#top", "p?#top", True),
        ("https://e.org/%E4%B8%AD%41", "中%4", True),  # a word may end within an escape
        ("https://e.org/%E4%B8%AD%254", "中%4", True),  # or after a lone %
        ("https://e.org/%E4%B8%AD%41", "中%", True),
        ("https://e.org/%E4%B8%AD%2541", "中%41", False),  # %41 whole is an escape
        ("https://e.org/x%23b#c", "x#b#c", False),  # a # after one is %23
    ],
)
def test_scope_urls_finds_a_link_s_escaped_words_in_either_case_and_its_lone_percents(
    searcher: Searcher, link: str, word: str, found: bool
) -> None:
    """R1-F01, R1-F02, R2-F02, R2-F03: a link holds a character as written, escaped as UTF-8 (its case kept), a lone %
    as %25, a # after the fragment's first as %23, and no empty query."""
    linked = searcher.seed("page", type="article", original_url=link)
    assert searcher.ids(word, scope="urls") == ([linked] if found else [])


def test_a_link_s_snippet_is_cut_around_the_first_word_found_escaped(searcher: Searcher) -> None:
    """R1-F04: a link found by a word's escapes is shown around where they are, not from its start."""
    link = "https://e.org/" + "a" * 170 + "/%E6%89%8B%E5%86%8C"
    searcher.seed("page", type="article", original_url=link)
    (hit,) = searcher.search("手册", scope="urls")["results"]
    assert hit["match_reasons"] == ["original_url"]
    assert hit["snippet"].endswith("/%E6%89%8B%E5%86%8C") and not hit["snippet"].startswith("https://")


@pytest.mark.parametrize("escaped_first", [True, False], ids=["escaped first", "as written first"])
def test_a_link_s_snippet_is_cut_at_the_earlier_of_a_word_s_two_hits(searcher: Searcher, escaped_first: bool) -> None:
    """R2-F06: a word found in a link both as written (a%41 holds a%4) and escaped (a%254) is shown around the hit
    nearer the link's start (ADR-059 point 3)."""
    early, late = ("a%254", "a%41") if escaped_first else ("a%41", "a%254")
    searcher.seed("page", type="article", original_url=f"https://e.org/{early}/{'b' * 200}/{late}")
    (hit,) = searcher.search("a%4", scope="urls")["results"]
    assert hit["match_reasons"] == ["original_url"]
    assert early in hit["snippet"] and late not in hit["snippet"]


def test_scope_urls_looks_for_the_escaped_words_in_the_link_alone(searcher: Searcher) -> None:
    """A note is text as written: escapes in it are not the words they escape."""
    noted = searcher.seed("备注", type="website", original_url="https://e.org/a", user_note="%E4%B8%AD%E6%96%87")
    assert searcher.ids("中文", scope="urls") == []
    assert searcher.ids("%e4%b8%ad", scope="urls") == [noted]  # as written, it is there


def test_each_filter_narrows_the_results(searcher: Searcher) -> None:
    now = datetime.now(UTC)
    memo = searcher.seed("过滤 一", subtype="memo", content_language="zh-CN", created_at=now - timedelta(days=10))
    page = searcher.seed("过滤 二", type="website", subtype="bookmark", original_url="https://www.github.com/a",
                         content_language="en", read_later_at=now)  # fmt: skip
    done = searcher.seed("过滤 三", type="article", original_url="https://example.org/x", read_later_at=now,
                         read_later_done_at=now)  # fmt: skip
    ws = searcher.account.workspace_id
    with searcher.db.admin() as su:
        tag = su.execute(
            "INSERT INTO tags(workspace_id, name, normalized_name) VALUES (%s,'t','t') RETURNING id", (ws,)
        )
        tag_id = tag.fetchone()[0]  # type: ignore[index]
        su.execute("INSERT INTO resource_tags VALUES (%s, %s, %s, 'user')", (ws, memo, tag_id))
        cat = su.execute("INSERT INTO categories(workspace_id, name, normalized_name) VALUES (%s,'c','c') RETURNING id",
                         (ws,))  # fmt: skip
        category_id = cat.fetchone()[0]  # type: ignore[index]
        su.execute("INSERT INTO resource_categories VALUES (%s, %s, %s, 'user')", (ws, done, category_id))

    def only(**filters: Any) -> set[uuid.UUID]:
        return set(searcher.ids("过滤", filters=filters))

    assert only() == {memo, page, done}
    assert only(types=["website", "article"]) == {page, done}
    assert only(types=[]) == {memo, page, done}  # an empty list restricts nothing
    assert only(subtypes=["memo"]) == {memo}
    assert only(tag_ids=[str(tag_id)]) == {memo}
    assert only(category_ids=[str(category_id)]) == {done}
    assert only(created_before=(now - timedelta(days=1)).isoformat()) == {memo}
    assert only(created_after=(now - timedelta(days=1)).isoformat()) == {page, done}
    assert only(read_later="pending") == {page}
    assert only(read_later="done") == {done}
    assert only(languages=["zh"]) == {memo}  # a language takes its regional forms
    assert only(languages=["EN"]) == {page}
    assert only(domains=["github.com"]) == {page}  # and a domain the hosts under it
    assert only(domains=["example.org", "nothing.test"]) == {done}
    assert only(domains=["hub.com"]) == set()  # not a suffix of a name, only of whole labels
    body = searcher.search("过滤", filters={"types": ["note"]})
    assert body["query_interpretation"] == {
        "explanation": "",
        "filters": {"types": ["note"], "library_states": ["saved"]},
    }


def test_order_by_date_or_stars_and_pages_by_cursor(searcher: Searcher) -> None:
    now = datetime.now(UTC)
    old = searcher.seed("排序 旧", created_at=now - timedelta(days=2))
    new = searcher.seed("排序 新", created_at=now - timedelta(days=1))
    starred = searcher.seed("排序 项目", type="project", created_at=now - timedelta(days=3))
    with searcher.db.admin() as su:
        su.execute(
            "INSERT INTO github_repositories(workspace_id, resource_id, repository_id, full_name, stars)"
            " VALUES (%s, %s, 1, 'a/b', 50)",
            (searcher.account.workspace_id, starred),
        )
    assert searcher.ids("排序", sort="created_desc") == [new, old, starred]
    assert searcher.ids("排序", sort="stars_desc") == [starred, new, old]  # stars rank projects; the rest by date

    first = searcher.search("排序", sort="created_desc", limit=2)
    assert [uuid.UUID(h["resource_id"]) for h in first["results"]] == [new, old] and first["next_cursor"]
    assert searcher.search("排序", limit=3)["next_cursor"] is None  # exactly a page: no further page
    rest = searcher.search("排序", sort="created_desc", limit=2, cursor=first["next_cursor"])
    assert [uuid.UUID(h["resource_id"]) for h in rest["results"]] == [starred] and rest["next_cursor"] is None
    for cursor in ("abc", "0", "-1", "1" * 7):
        error = searcher.search("排序", 422, cursor=cursor)
        assert error["error"]["code"] == "invalid_request" and error["error"]["details"] == {"fields": ["cursor"]}


def test_hybrid_runs_as_keyword_and_no_answer_is_given_each_said_in_degraded_reasons(searcher: Searcher) -> None:
    found = searcher.seed("降级 测试")
    response = searcher.page.post(PATH, json={"query": "降级", "answer": True}, headers=writes(searcher.csrf))
    body = searcher.contract.check("searchKnowledge", response)
    assert response.status_code == 200
    assert body["degraded_reasons"] == ["hybrid_unavailable", "answer_unavailable"] and body["answer"] is None
    assert [uuid.UUID(h["resource_id"]) for h in body["results"]] == [found]


@pytest.mark.parametrize(
    "request_body",
    [
        {"query": ""},
        {"query": "x" * 4001},
        {"query": "x", "limit": 0},
        {"query": "x", "limit": 101},
        {"query": "x", "limit": "10"},
        {"query": "x", "answer": "true"},
        {"query": "x", "mode": "semantic"},
        {"query": "x", "filters": {"library_states": []}},
        {"query": "x", "filters": {"library_states": ["deleted"]}},
        {"query": "x", "filters": {"created_after": "2026-01-01T00:00:00"}},  # no time zone
        {"query": "x", "unknown": 1},
    ],
)
def test_a_request_outside_the_contract_is_refused(searcher: Searcher, request_body: dict[str, Any]) -> None:
    response = searcher.page.post(PATH, json=request_body, headers=writes(searcher.csrf))
    assert response.status_code == 422, request_body
    assert searcher.contract.check("searchKnowledge", response)["error"]["code"] == "invalid_request"


def test_a_token_needs_search_read_and_no_one_signed_out_searches(searcher: Searcher, live_app: FastAPI) -> None:
    found = searcher.seed("令牌 搜索")
    tokens = {}
    for scopes in (["search:read"], ["jobs:read"]):
        issued = searcher.page.post(
            "/api/v1/tokens",
            json={"name": "cli", "scopes": scopes, "expires_at": "2099-01-01T00:00:00Z"},
            headers=writes(searcher.csrf),
        )
        assert issued.status_code == 201, issued.text
        tokens[scopes[0]] = issued.json()["token"]
    client = TestClient(live_app)
    allowed = client.post(PATH, json={"query": "令牌", "mode": "keyword"}, headers=bearer(tokens["search:read"]))
    assert allowed.status_code == 200
    assert [uuid.UUID(h["resource_id"]) for h in searcher.contract.check("searchKnowledge", allowed)["results"]] == [
        found
    ]
    refused = client.post(PATH, json={"query": "令牌"}, headers=bearer(tokens["jobs:read"]))
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "insufficient_scope"
    signed_out = client.post(PATH, json={"query": "令牌"})
    assert signed_out.status_code == 401
    searcher.contract.check("searchKnowledge", signed_out)
    no_csrf = searcher.page.post(PATH, json={"query": "令牌"}, headers={"Origin": "https://testserver"})
    assert no_csrf.status_code == 403 and no_csrf.json()["error"]["code"] == "csrf_failed"


def test_the_snippet_is_a_window_around_the_first_word_found_or_the_start_of_the_text(searcher: Searcher) -> None:
    long_text = "开头" + "甲" * 3000 + " 目标词 " + "乙" * 3000
    deep = searcher.seed("长文", raw_input=long_text)
    by_title = searcher.seed("标题里有 窗口词", raw_input="正文开头 " + "丙" * 500)
    hit = searcher.search("目标词")["results"][0]
    assert uuid.UUID(hit["resource_id"]) == deep
    assert "目标词" in hit["snippet"] and len(hit["snippet"]) <= 160 and not hit["snippet"].startswith("开头")
    assert hit["snippet"].startswith("甲" * 39)  # 40 characters lead in, the space before the word among them
    title_hit = searcher.search("窗口词")["results"][0]
    assert uuid.UUID(title_hit["resource_id"]) == by_title and title_hit["match_reasons"] == ["title"]
    assert title_hit["snippet"].startswith("正文开头 丙") and len(title_hit["snippet"]) <= 160


def test_a_resource_saved_between_pages_does_not_make_the_next_page_repeat_one(searcher: Searcher) -> None:
    """docs/07: the next page goes on after the last result shown, not after a count of results."""
    now = datetime.now(UTC)
    made = [searcher.seed(f"翻页 {i}", created_at=now - timedelta(minutes=i)) for i in range(4)]
    first = searcher.search("翻页", sort="created_desc", limit=2)
    assert [uuid.UUID(h["resource_id"]) for h in first["results"]] == made[:2]
    searcher.seed("翻页 新", created_at=now + timedelta(minutes=1))  # sits first now
    rest = searcher.search("翻页", sort="created_desc", limit=2, cursor=first["next_cursor"])
    assert [uuid.UUID(h["resource_id"]) for h in rest["results"]] == made[2:4]  # an offset would repeat made[1]


def test_a_resource_deleted_between_pages_does_not_make_the_next_page_skip_one(searcher: Searcher) -> None:
    now = datetime.now(UTC)
    made = [searcher.seed(f"删页 {i}", created_at=now - timedelta(minutes=i)) for i in range(4)]
    first = searcher.search("删页", sort="created_desc", limit=2)
    with searcher.db.admin() as su:
        su.execute("UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", (made[0],))
    rest = searcher.search("删页", sort="created_desc", limit=2, cursor=first["next_cursor"])
    assert [uuid.UUID(h["resource_id"]) for h in rest["results"]] == made[2:4]  # an offset would skip made[2]


def test_a_cursor_serves_only_the_caller_it_was_given_to(
    searcher: Searcher, live_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    """Another member of the same workspace, who finds the same resources, and another account in its own: the
    cursor is not theirs. Nor is it its own caller's in another workspace, where the same search finds as many."""
    for i in range(3):
        searcher.seed(f"本人 {i}")
    cursor = searcher.search("本人", limit=1)["next_cursor"]
    member = make_account()
    with searcher.db.admin() as su:  # its own workspace closed, it signs in to this one, as a member
        su.execute("UPDATE workspaces SET disabled_at = now() WHERE id = %s", (member.workspace_id,))
        su.execute("INSERT INTO memberships VALUES (%s, %s, 'member')", (searcher.account.workspace_id, member.user_id))
    stranger = make_account()
    for account in (dataclasses.replace(member, workspace_id=searcher.account.workspace_id), stranger):
        page = browser(live_app)
        other = Searcher(page, sign_in(page, account), account, searcher.db, contract)
        if account is not stranger:
            assert len(other.ids("本人", limit=3)) == 3  # the same search finds the same resources
        refused = other.search("本人", 422, limit=1, cursor=cursor)
        assert refused["error"]["code"] == "invalid_request" and refused["error"]["details"] == {"fields": ["cursor"]}
    assert len(searcher.ids("本人", limit=1, cursor=cursor)) == 1  # its own caller's still
    elsewhere = make_account()
    with searcher.db.admin() as su:  # the caller, a member there too, signs in there once its own is closed
        su.execute(
            "INSERT INTO memberships VALUES (%s, %s, 'member')", (elsewhere.workspace_id, searcher.account.user_id)
        )
        su.execute("UPDATE workspaces SET disabled_at = now() WHERE id = %s", (searcher.account.workspace_id,))
    moved = dataclasses.replace(searcher.account, workspace_id=elsewhere.workspace_id)
    page = browser(live_app)
    there = Searcher(page, sign_in(page, moved), moved, searcher.db, contract)
    for i in range(3):
        there.seed(f"本人 {i}")
    assert len(there.ids("本人", limit=3)) == 3
    refused = there.search("本人", 422, limit=1, cursor=cursor)
    assert refused["error"]["code"] == "invalid_request" and refused["error"]["details"] == {"fields": ["cursor"]}


def test_a_cursor_serves_for_fifteen_minutes_from_when_it_was_given(
    searcher: Searcher, monkeypatch: pytest.MonkeyPatch
) -> None:
    for i in range(3):
        searcher.seed(f"时限 {i}")
    given = time.time()
    cursor = searcher.search("时限", limit=1)["next_cursor"]
    taken = time.time()
    assert search_api.CURSOR_TTL == 15 * 60
    clock = types.SimpleNamespace(time=lambda: given + 15 * 60 - 1)  # the search's clock alone is moved
    monkeypatch.setattr(search_api, "time", clock)
    assert len(searcher.ids("时限", limit=1, cursor=cursor)) == 1
    clock.time = lambda: taken + 15 * 60 + 1
    assert searcher.search("时限", 422, limit=1, cursor=cursor)["error"]["code"] == "cursor_expired"


def test_a_cursor_serves_only_its_own_search_and_expires(searcher: Searcher) -> None:
    for i in range(3):
        searcher.seed(f"游标 {i}")
    cursor = searcher.search("游标", limit=1)["next_cursor"]
    for other in ({"query": "游标 0"}, {"sort": "created_desc"}, {"scope": "urls"}, {"filters": {"types": ["note"]}}):
        refused = searcher.search(**({"query": "游标", "limit": 1, "cursor": cursor} | other), status=422)
        assert refused["error"]["code"] == "invalid_request", other
    content = json.loads(base64.urlsafe_b64decode(cursor))
    stale = base64.urlsafe_b64encode(json.dumps(content | {"e": int(time.time()) - 1}).encode()).decode()
    expired = searcher.search("游标", 422, limit=1, cursor=stale)
    assert expired["error"]["code"] == "cursor_expired"


def test_scope_urls_finds_only_resources_with_a_link_and_a_secret_shows_no_link(searcher: Searcher) -> None:
    linked = searcher.seed("链接 范围", type="project", original_url="https://github.com/a/b")
    searcher.seed("链接 范围", user_note="没有链接的备忘")  # same title, no link
    assert searcher.ids("链接", scope="urls") == [linked]
    secret = searcher.seed("内网 后台", type="secret", original_url="https://intranet.example/admin?key=abc123")
    body = searcher.search("后台")
    assert [uuid.UUID(h["resource_id"]) for h in body["results"]] == [secret]
    assert body["results"][0]["original_url"] is None and "intranet" not in json.dumps(body)


def test_stars_rank_every_project_first_then_the_rest(searcher: Searcher) -> None:
    now = datetime.now(UTC)
    few = searcher.seed("星标 少", type="project", created_at=now - timedelta(days=3))
    many = searcher.seed("星标 多", type="project", created_at=now - timedelta(days=4))
    unsampled = searcher.seed("星标 未采样", type="project", created_at=now - timedelta(days=5))
    memo = searcher.seed("星标 备忘", created_at=now)  # newer than every project
    with searcher.db.admin() as su:
        for repository, (resource, stars) in enumerate(((few, 10), (many, 50)), start=1):
            su.execute(
                "INSERT INTO github_repositories(workspace_id, resource_id, repository_id, full_name, stars)"
                " VALUES (%s, %s, %s, %s, %s)",
                (searcher.account.workspace_id, resource, repository, f"a/b{repository}", stars),
            )
    assert searcher.ids("星标", sort="stars_desc") == [many, few, unsampled, memo]
    first = searcher.search("星标", sort="stars_desc", limit=2)
    rest = searcher.search("星标", sort="stars_desc", limit=2, cursor=first["next_cursor"])
    assert [uuid.UUID(h["resource_id"]) for h in rest["results"]] == [unsampled, memo]


@pytest.mark.parametrize("created_after", [0, 1_700_000_000, "1700000000", "2026-01-01"])
def test_a_time_filter_is_an_rfc_3339_date_time(searcher: Searcher, created_after: object) -> None:
    refused = searcher.search("x", 422, filters={"created_after": created_after})
    assert refused["error"]["code"] == "invalid_request"


def test_a_time_filter_with_a_time_zone_is_taken(searcher: Searcher) -> None:
    searcher.seed("时区 过滤")
    for value in ("2000-01-01T00:00:00Z", "2000-01-01T08:00:00.5+08:00"):
        assert len(searcher.ids("时区", filters={"created_after": value})) == 1


def test_u_0000_cannot_be_in_a_text_so_it_finds_nothing_and_breaks_nothing(searcher: Searcher) -> None:
    searcher.seed("空字符 测试", original_url="https://github.com/a/b", content_language="zh")
    assert searcher.search("空字符\x00")["results"] == []
    assert searcher.ids("空字符", filters={"languages": ["zh\x00"]}) == []
    assert len(searcher.ids("空字符", filters={"domains": ["\x00x", "github.com"]})) == 1


def test_the_sources_are_read_once_and_only_those_of_resources_in_the_search(searcher: Searcher) -> None:
    """The raw inputs are read in one scan of the sources (there is no index from a resource to its sources), for the
    match and for the snippets alike, and only the sources of resources the search may find are matched: not a
    secret's, a deleted resource's or one in a library state not asked for. The app's own role runs the statement on
    a workspace of 2,000 such resources and 300 others, with fresh statistics."""
    with searcher.db.admin() as su:
        for kind, state, deleted, count in (
            ("note", "saved", False, 2000),
            ("secret", "saved", False, 100),
            ("note", "archived", False, 100),
            ("note", "deleted", True, 100),
        ):
            su.execute(
                """WITH made AS (
                     INSERT INTO resources(workspace_id, type, title, source_kind, ai_policy, library_state, deleted_at)
                     SELECT %(ws)s, %(kind)s, '计划 ' || n, 'manual',
                            CASE WHEN %(kind)s = 'secret' THEN 'disabled' ELSE 'inherit' END, %(state)s,
                            CASE WHEN %(deleted)s THEN now() END
                     FROM generate_series(1, %(count)s) n RETURNING id)
                   INSERT INTO resource_sources(workspace_id, resource_id, capture_method, raw_input)
                   SELECT %(ws)s, id, 'command_bar', '正文 ' || id FROM made""",
                {"ws": searcher.account.workspace_id, "kind": kind, "state": state, "deleted": deleted, "count": count},
            )
        su.execute("ANALYZE resources, resource_sources")
    filters = schemas.SearchFilters()
    conditions, params = search_api._filters(filters)
    statement = search_api._statement("all", "relevance", conditions, after=False)
    engine = create_db_engine(searcher.db.app_url, check_runtime_role=False, pool_size=1)
    try:
        for words in (["不在任何地方", "也不在"], ["正文", "计划"]):  # nothing found; a full page with its snippets
            with engine.begin() as conn:
                set_context(conn, workspace_id=searcher.account.workspace_id, user_id=searcher.account.user_id)
                plan = conn.execute(
                    text(f"EXPLAIN (ANALYZE, VERBOSE, FORMAT JSON) {statement.text}"),
                    {**params, "ws": searcher.account.workspace_id, "words": words, "limit": 11},
                ).scalar_one()
            root = plan[0]["Plan"]
            outline = _outline(root)
            assert [node["Actual Loops"] for node in _nodes(root, "resource_sources")] == [1], outline
            matched = [node for node in _all(root) if node.get("Subplan Name") == "CTE matched"]
            assert [node["Actual Rows"] for node in matched] == [2000], outline  # the saved notes' sources alone

            # Each word's place in a source is worked out once, in a subquery kept whole, then read by the aggregates.
            # Each source is lower-cased once and each word's place in it found once: one node computes each as an
            # output of its own (the others show it in parentheses, as a column they read).
            # Each word's place is found by one node, once per permitted source (the source lowered for it once,
            # in the same pass) and once per word: 2,000 sources, 4,000 places; none outside the search.
            placing = [n for n in _all(matched[0]) if any(o.startswith("strpos(") for o in n.get("Output", []))]
            assert [(n["Actual Loops"], n["Actual Rows"]) for n in placing] == [(2000, 2)], outline
            # And each source is lowered once, by the node that joins it in, not once per word.
            lowering = [n for n in _all(matched[0]) if any(o.startswith("lower(") for o in n.get("Output", []))]
            assert [n["Actual Rows"] * n["Actual Loops"] for n in lowering] == [2000], outline
    finally:
        engine.dispose()


LOOKED_THROUGH = re.compile(r"strpos\(lower\((?:COALESCE\()?[rp]\.(?:title|original_url|user_note)\b")


def test_links_and_notes_are_looked_through_only_for_resources_the_filters_keep(searcher: Searcher) -> None:
    """scope=urls: the filters (here a tag) keep their resources first, and only those resources' titles, links and
    notes are looked through for the words; the rest of the workspace is not. 2,000 linked resources with notes, half
    of them tagged (enough for the planner to scan them all and filter after), with fresh statistics, run by the app's
    own role."""
    with searcher.db.admin() as su:
        made_tag = su.execute(
            "INSERT INTO tags(workspace_id, name, normalized_name) VALUES (%(ws)s, '计划', '计划') RETURNING id",
            {"ws": searcher.account.workspace_id},
        ).fetchone()
        assert made_tag
        tag = made_tag[0]
        su.execute(
            """WITH made AS (
                 INSERT INTO resources(workspace_id, type, title, source_kind, original_url, user_note)
                 SELECT %(ws)s, 'website', '网址 ' || n, 'manual', 'https://example.org/' || n,
                        repeat('备注 ', 200) || n
                 FROM generate_series(1, 2000) n RETURNING id, title)
               INSERT INTO resource_tags(workspace_id, resource_id, tag_id, assignment_source)
               SELECT %(ws)s, id, %(tag)s, 'user' FROM made WHERE split_part(title, ' ', 2)::int <= 1000""",
            {"ws": searcher.account.workspace_id, "tag": tag},
        )
        su.execute("ANALYZE resources, resource_tags, tags")
    filters = schemas.SearchFilters.model_validate({"tag_ids": [str(tag)]})
    conditions, params = search_api._filters(filters)
    conditions.append(f"{search_api.linked('r.original_url')} AND r.type <> 'secret'")  # as the endpoint adds
    statement = search_api._statement("urls", "relevance", conditions, after=False)
    engine = create_db_engine(searcher.db.app_url, check_runtime_role=False, pool_size=1)
    try:
        for words in (["不在任何地方", "也不在"], ["备注", "网址"]):  # nothing found; a full page with its snippets
            with engine.begin() as conn:
                set_context(conn, workspace_id=searcher.account.workspace_id, user_id=searcher.account.user_id)
                plan = conn.execute(
                    text(f"EXPLAIN (ANALYZE, VERBOSE, FORMAT JSON) {statement.text}"),
                    {**params, "ws": searcher.account.workspace_id, "words": words, "limit": 11},
                ).scalar_one()
            root = plan[0]["Plan"]
            # Each scan of the words over a resource's title, link or note runs once per resource it looks through:
            # the 1,000 tagged ones, not the 2,000 of the workspace (the page's snippets read the page's rows alone).
            looking = [
                node["Actual Loops"]
                for node in _all(root)
                if node.get("CTE Name") == "words" and LOOKED_THROUGH.search(node.get("Filter", ""))
            ]
            assert len(looking) >= 3, _outline(root)
            assert max(looking) == 1000, _outline(root)
    finally:
        engine.dispose()


def _all(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield node
    for child in node.get("Plans", []):
        yield from _all(child)


def _nodes(node: dict[str, Any], relation: str) -> Iterator[dict[str, Any]]:
    if node.get("Relation Name") == relation:
        yield node
    for child in node.get("Plans", []):
        yield from _nodes(child, relation)


def _outline(node: dict[str, Any], depth: int = 0) -> str:
    """The plan as one line per node: kind, relation or CTE, and loops."""
    name = node.get("Relation Name") or node.get("CTE Name") or node.get("Subplan Name") or node.get("Alias") or ""
    lines = [f"{'  ' * depth}{node['Node Type']} {name} loops={node.get('Actual Loops')}"]
    lines += [_outline(child, depth + 1) for child in node.get("Plans", [])]
    return "\n".join(lines)


def test_a_domain_filter_never_finds_a_secret_by_its_hidden_link(searcher: Searcher) -> None:
    secret = searcher.seed("内网 后台", type="secret", original_url="https://intranet.example/admin")
    assert searcher.ids("后台") == [secret]
    assert searcher.ids("后台", filters={"domains": ["intranet.example"]}) == []
    assert searcher.ids("后台", scope="urls") == []  # a secret's link is no saved link either


def test_pages_in_an_order_that_can_change_say_so(searcher: Searcher) -> None:
    """docs/07: stars sampled anew or a text edited between pages may repeat or skip a result; the answer says so."""
    for i in range(3):
        searcher.seed(f"说明 {i}", type="project")
    for sort in ("relevance", "stars_desc"):
        first = searcher.search("说明", sort=sort, limit=2)
        assert "page_order_may_shift" in first["degraded_reasons"], sort
        rest = searcher.search("说明", sort=sort, limit=2, cursor=first["next_cursor"])
        assert "page_order_may_shift" in rest["degraded_reasons"], sort
    first = searcher.search("说明", sort="created_desc", limit=2)
    assert first["degraded_reasons"] == []
    assert searcher.search("说明", sort="relevance")["degraded_reasons"] == []  # one page only


@pytest.mark.parametrize(
    ("sort", "keys"),
    [
        ("relevance", [10**400, "2026-01-01T00:00:00+00:00", "00000000-0000-4000-8000-000000000000"]),
        ("relevance", [1.0, "2026-01-01T00:00:00", "00000000-0000-4000-8000-000000000000"]),  # no time zone
        ("stars_desc", [1, 2**63, "2026-01-01T00:00:00+00:00", "00000000-0000-4000-8000-000000000000"]),
        ("stars_desc", [2, 5, "2026-01-01T00:00:00+00:00", "00000000-0000-4000-8000-000000000000"]),
        ("stars_desc", [1, -2, "2026-01-01T00:00:00+00:00", "00000000-0000-4000-8000-000000000000"]),
    ],
)
def test_a_cursor_with_values_out_of_range_is_refused_not_a_failure(
    searcher: Searcher, sort: str, keys: list[object]
) -> None:
    for i in range(2):
        searcher.seed(f"越界 {i}")
    cursor = searcher.search("越界", sort=sort, limit=1)["next_cursor"]
    content = json.loads(base64.urlsafe_b64decode(cursor))
    forged = base64.urlsafe_b64encode(json.dumps(content | {"k": keys}).encode()).decode()
    refused = searcher.search("越界", 422, sort=sort, limit=1, cursor=forged)
    assert refused["error"]["code"] == "invalid_request" and refused["error"]["details"] == {"fields": ["cursor"]}


def test_github_data_on_a_resource_that_is_no_project_does_not_rank_it(searcher: Searcher) -> None:
    now = datetime.now(UTC)
    project = searcher.seed("元数据 项目", type="project", created_at=now - timedelta(days=2))
    old_memo = searcher.seed("元数据 旧备忘", created_at=now - timedelta(days=1))
    new_memo = searcher.seed("元数据 新备忘", created_at=now)
    with searcher.db.admin() as su:
        su.execute(
            "INSERT INTO github_repositories(workspace_id, resource_id, repository_id, full_name, stars)"
            " VALUES (%s, %s, 7, 'a/old', 999)",
            (searcher.account.workspace_id, old_memo),
        )
    assert searcher.ids("元数据", sort="stars_desc") == [project, new_memo, old_memo]


def test_a_link_s_host_is_matched_without_the_root_s_dot(searcher: Searcher) -> None:
    found = searcher.seed("根点 文档", original_url="https://docs.example.com./guide")
    for domains in (["docs.example.com"], ["example.com"], ["docs.example.com."]):
        assert searcher.ids("根点", filters={"domains": domains}) == [found], domains


def test_a_cursor_nested_too_deep_is_refused_not_a_failure(searcher: Searcher) -> None:
    deep = base64.urlsafe_b64encode(("[" * 1500 + "]" * 1500).encode()).decode()
    assert len(deep) <= 4000
    refused = searcher.search("x", 422, cursor=deep)
    assert refused["error"]["code"] == "invalid_request" and refused["error"]["details"] == {"fields": ["cursor"]}


@pytest.mark.parametrize("field", ["tag_ids", "category_ids"])
@pytest.mark.parametrize(
    "value",
    [
        "0123456789abcdef0123456789abcdef",
        "{01234567-89ab-cdef-0123-456789abcdef}",
        "urn:uuid:01234567-89ab-cdef-0123-456789abcdef",
    ],
)
def test_ids_in_filters_are_hyphenated_uuids(searcher: Searcher, field: str, value: str) -> None:
    refused = searcher.search("x", 422, filters={field: [value]})
    assert refused["error"]["code"] == "invalid_request"
    assert searcher.search("x", filters={field: ["01234567-89AB-CDEF-0123-456789ABCDEF"]})["results"] == []


def test_words_are_one_however_their_case_so_the_ranking_does_not_change_with_it(searcher: Searcher) -> None:
    go_title = searcher.seed("go 入门", raw_input="rust 的笔记")
    rust_title = searcher.seed("rust 指南", raw_input="go 的笔记")
    plain = searcher.search("go go rust")["results"]
    mixed = searcher.search("Go go Rust")["results"]
    assert [(h["resource_id"], h["rank_score"]) for h in plain] == [(h["resource_id"], h["rank_score"]) for h in mixed]
    assert {uuid.UUID(h["resource_id"]) for h in plain} == {go_title, rust_title}
    assert plain[0]["rank_score"] == plain[1]["rank_score"]


@pytest.mark.parametrize("link", ["", "relative/path", "no scheme here"])
def test_a_link_that_is_no_uri_is_shown_as_none_and_found_by_no_url_search(searcher: Searcher, link: str) -> None:
    found = searcher.seed("坏链接 资源", original_url=link)
    hit = searcher.search("坏链接")["results"][0]
    assert uuid.UUID(hit["resource_id"]) == found and hit["original_url"] is None
    assert searcher.ids("坏链接", scope="urls") == []


def test_a_time_bound_finer_than_a_microsecond_is_rounded_up_and_echoed_as_sent(searcher: Searcher) -> None:
    """created_after keeps what was made after the bound and created_before what was made before it, at full
    precision: a resource made at 12:00:00 is before 12:00:00.0000001."""
    made = searcher.seed("边界 时间", created_at=datetime(2026, 1, 1, 12, tzinfo=UTC))
    bound = "2026-01-01T12:00:00.0000001Z"
    assert searcher.ids("边界", filters={"created_before": bound}) == [made]
    assert searcher.ids("边界", filters={"created_after": bound}) == []
    assert searcher.ids("边界", filters={"created_after": "2026-01-01T12:00:00.000000Z"}) == [made]
    echoed = searcher.search("边界", filters={"created_before": bound})["query_interpretation"]["filters"]
    assert echoed["created_before"] == bound


@pytest.mark.parametrize(
    ("link", "shown"), [("https://example.org/%GG", None), ("https://example.org/a%20b", "https://example.org/a%20b")]
)
def test_a_link_is_shown_only_with_valid_percent_escapes(searcher: Searcher, link: str, shown: str | None) -> None:
    found = searcher.seed("转义 链接", original_url=link)
    assert searcher.search("转义")["results"][0]["original_url"] == shown
    assert searcher.ids("转义", scope="urls") == ([found] if shown else [])


@pytest.mark.parametrize(
    "bound", ["2026-01-01T12:00:00+00:60", "2026-01-01T12:00:00+24:00", "2026-01-01T12:00:00-1:00"]
)
def test_a_time_zone_offset_out_of_range_is_refused(searcher: Searcher, bound: str) -> None:
    refused = searcher.search("x", 422, filters={"created_after": bound})
    assert refused["error"]["code"] == "invalid_request"


@pytest.mark.parametrize(
    ("bound", "found_after"),
    [
        ("0000-01-01T00:00:00Z", True),  # RFC 3339's first year, before Python's first
        ("0001-01-01T00:00:00+01:00", True),  # 1 BC in UTC
        ("0000-02-29T00:00:00Z", True),  # year 0 is a leap year
        ("9999-12-31T23:59:59-01:00", False),  # year 10000 in UTC
    ],
)
def test_a_bound_at_either_end_of_rfc_3339_s_years_is_taken(searcher: Searcher, bound: str, found_after: bool) -> None:
    made = searcher.seed("远端 边界")
    assert searcher.ids("远端", filters={"created_after": bound}) == ([made] if found_after else [])
    assert searcher.ids("远端", filters={"created_before": bound}) == ([] if found_after else [made])
    assert searcher.search("远端", filters={"created_after": bound})["query_interpretation"]["filters"] == {
        "created_after": bound,
        "library_states": ["saved"],
    }


@pytest.mark.parametrize(
    "bound",
    [
        "2026-02-29T00:00:00Z",
        "0100-02-29T00:00:00Z",  # a century, not a fourth one: no leap year
        "2026-04-31T00:00:00Z",
        "2026-06-31T00:00:00Z",
        "2026-09-31T00:00:00Z",
        "2026-11-31T00:00:00Z",
        "2026-13-01T00:00:00Z",
        "2026-00-10T00:00:00Z",
        "2026-01-00T00:00:00Z",
        "2026-01-01T24:00:00Z",
        "2026-01-01T12:60:00Z",
        "2026-01-01T12:00:61Z",
    ],
)
def test_a_date_or_time_that_does_not_exist_is_refused(searcher: Searcher, bound: str) -> None:
    refused = searcher.search("x", 422, filters={"created_before": bound})
    assert refused["error"]["code"] == "invalid_request"


def test_a_bound_is_the_instant_postgresql_reads_from_the_same_text(searcher: Searcher) -> None:
    """The bound's UTC text against PostgreSQL's reading of what was sent, over years, offsets and fractions: the
    local time read as UTC, less the offset (PostgreSQL reads offsets up to 15:59 itself, RFC 3339 has up to 23:59).
    Year 0000, which PostgreSQL does not read, is a year before year 1: 366 days before its January and February
    (year 0 is a leap year), 365 before the rest."""
    rng = random.Random(37)  # noqa: S311  # test inputs, seeded so a failure repeats
    values = [
        "0001-01-01T00:00:00Z",
        "0001-01-01T00:59:00+01:00",
        "9999-12-31T23:59:59.999999-23:59",
        "2000-02-29T12:00:00Z",
        *(f"2026-{month:02d}-31T00:00:00Z" for month in (1, 3, 5, 7, 8, 10, 12)),
        "0000-01-01T00:00:00Z",
        "0000-12-31T23:30:00-01:00",
        "0000-03-01T00:00:00+23:59",
    ]
    for _ in range(400):
        year, month = rng.randint(0, 9999), rng.randint(1, 12)
        day = rng.randint(1, 28 if month == 2 else 30)
        zone = rng.choice(["Z", f"{rng.choice('+-')}{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}"])
        fraction = rng.choice(["", "." + str(rng.randint(0, 999_999)).zfill(6)])
        clock = f"{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d}"
        values.append(f"{year:04d}-{month:02d}-{day:02d}T{clock}{fraction}{zone}")
    with searcher.db.admin() as su:
        for value in values:
            moment, past = schemas.moment_bound(value)
            assert not past
            zone = "Z" if value.endswith("Z") else value[-6:]
            local, offset = value[: len(value) - len(zone)], "00:00" if zone == "Z" else zone
            year_zero = local.startswith("0000")
            back = (366 if int(local[5:7]) <= 2 else 365) if year_zero else 0
            same = su.execute(
                "SELECT CAST(%s AS timestamptz)"
                " = CAST(%s AS timestamptz) - CAST(%s AS interval) - %s * interval '1 day'",
                (moment, ("0001" + local[4:] if year_zero else local) + "Z", offset, back),
            ).fetchone()
            assert same == (True,), (value, moment)


def test_a_bound_at_the_last_moment_of_year_9999_is_taken_in_both_directions(searcher: Searcher) -> None:
    made = searcher.seed("年末 边界")
    bound = "9999-12-31T23:59:59.9999999Z"
    assert searcher.ids("年末", filters={"created_before": bound}) == [made]
    assert searcher.ids("年末", filters={"created_after": bound}) == []
    echoed = searcher.search("年末", filters={"created_after": bound})["query_interpretation"]["filters"]
    assert echoed["created_after"] == bound


@pytest.mark.parametrize(
    ("link", "shown"),
    [
        ("https://example.org:abc/item", None),  # a port of letters
        ("https://example.org/page#one#two", None),  # a second fragment mark
        ("https://example.org:8443/x?a=b#frag", "https://example.org:8443/x?a=b#frag"),
        ("https://[2001:db8::1]:443/x", "https://[2001:db8::1]:443/x"),
        ("https://[not-an-ip]/item", None),  # brackets hold an IP literal only
        ("https://[v1.fe80::a+en1]/x", "https://[v1.fe80::a+en1]/x"),  # an IPvFuture
        ("https://[192.0.2.1]/x", None),  # an IPv4 address is no IP literal in brackets
        ("https://[2001:db8::/32]/x", None),  # nor is a prefix
        ("mailto:a@b.org", "mailto:a@b.org"),
    ],
)
def test_a_link_is_shown_only_as_an_rfc_3986_uri(searcher: Searcher, link: str, shown: str | None) -> None:
    found = searcher.seed("语法 链接", original_url=link)
    assert searcher.search("语法")["results"][0]["original_url"] == shown
    assert searcher.ids("语法", scope="urls") == ([found] if shown else [])


def test_a_leap_second_is_a_bound_between_its_neighbours(searcher: Searcher) -> None:
    before = searcher.seed("闰秒 前", created_at=datetime(2016, 12, 31, 23, 59, 59, 999_999, tzinfo=UTC))
    after = searcher.seed("闰秒 后", created_at=datetime(2017, 1, 1, tzinfo=UTC))
    for bound in ("2016-12-31T23:59:60Z", "2016-12-31T23:59:60.5Z"):
        assert searcher.ids("闰秒", filters={"created_before": bound}) == [before], bound
        assert searcher.ids("闰秒", filters={"created_after": bound}) == [after], bound
    echoed = searcher.search("闰秒", filters={"created_after": "2016-12-31T23:59:60Z"})["query_interpretation"]
    assert echoed["filters"]["created_after"] == "2016-12-31T23:59:60Z"


@pytest.mark.parametrize(
    "bound",
    [
        "2016-12-31T12:34:60Z",
        "2016-12-30T23:59:60Z",
        "2016-12-31T23:59:60+01:00",
        "2030-12-31T23:59:60Z",
        "0001-01-01T00:00:60+01:00",  # before year 1 in UTC: refused as no leap second, not a failure
        "9999-12-31T23:59:60-01:00",  # past 9999 in UTC
    ],
)
def test_a_sixtieth_second_is_taken_only_where_a_leap_second_was(searcher: Searcher, bound: str) -> None:
    refused = searcher.search("x", 422, filters={"created_after": bound})
    assert refused["error"]["code"] == "invalid_request"


def test_the_real_leap_second_is_taken_with_its_offset_too(searcher: Searcher) -> None:
    before = searcher.seed("偏移 闰秒", created_at=datetime(2016, 12, 31, 23, 59, 59, 999_999, tzinfo=UTC))
    assert searcher.ids("偏移", filters={"created_before": "2017-01-01T07:59:60+08:00"}) == [before]


def test_a_domain_filter_reads_only_links_that_are_uris(searcher: Searcher) -> None:
    searcher.seed("域名 坏端口", original_url="https://example.org:abc/item")
    assert len(searcher.ids("域名")) == 1  # found by its title
    assert searcher.ids("域名", filters={"domains": ["example.org"]}) == []
