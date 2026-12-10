"""listResources (T039 slice 3, ADR-081 point 4, served ahead of T004) against the live database: the caller's
workspace's resources as the contract's ResourceList, each item as getResource gives it; every filter, every sort with
its ties by id, pages that neither repeat nor skip one, a cursor of no use refused; only with resource:read, only the
caller's own."""

import base64
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Contract, bearer, browser, writes
from fastapi import FastAPI
from test_content_api import other
from test_fetch_job import saver
from test_ingestions_api import Saver
from test_markdown_job import admin

__all__ = ["other", "saver"]  # fixtures
PATH = "/api/v1/resources"
T0 = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
SORTS = ("created_desc", "updated_desc", "read_later_desc", "stars_desc")


def listed(saver: Saver, **query: Any) -> httpx.Response:
    return saver.page.get(PATH, params=query)


def ids(saver: Saver, contract: Contract, **query: Any) -> list[str]:
    response = listed(saver, **query)
    assert response.status_code == 200, response.text
    found: dict[str, Any] = contract.check("listResources", response)
    return [item["id"] for item in found["items"]]


def put(saver: Saver, minute: int, **columns: Any) -> str:
    """A resource of the saver's workspace written as it is (an article, saved, titled by its minute unless given),
    made `minute` minutes after T0 and changed then too; gives its id."""
    at = T0 + timedelta(minutes=minute)
    made = {"type": "article", "title": f"第 {minute} 分", "source_kind": "manual", "created_at": at,
            "updated_at": at} | columns  # fmt: skip
    made["id"] = columns.get("id", uuid.uuid4())
    names = ", ".join(["workspace_id", *made])
    admin(
        saver,
        f"INSERT INTO resources({names}) VALUES ({', '.join(['%s'] * (len(made) + 1))})",  # noqa: S608  # test's own
        saver.account.workspace_id,
        *made.values(),
    )
    return str(made["id"])


def stars(saver: Saver, resource: str, count: int | None, repository: int) -> None:
    admin(
        saver,
        """INSERT INTO github_repositories(workspace_id, resource_id, repository_id, full_name, stars)
           VALUES (%s, %s, %s, %s, %s)""",
        saver.account.workspace_id, resource, repository, f"o/r{repository}", count,
    )  # fmt: skip


def named(saver: Saver, table: str, name: str, resource: str) -> str:
    """A tag or category of the saver's workspace (`table`) given to the resource, by a model: whoever gives it, it
    counts. Gives its id."""
    ws = saver.account.workspace_id
    given = {"tags": "resource_tags(workspace_id, resource_id, tag_id", "categories": (
        "resource_categories(workspace_id, resource_id, category_id")}[table]  # fmt: skip
    with saver.db.admin() as su:
        found = su.execute(
            f"INSERT INTO {table}(workspace_id, name, normalized_name) VALUES (%s, %s, %s) RETURNING id",  # noqa: S608
            (ws, name, name.lower()),
        ).fetchone()
        assert found is not None
        su.execute(f"INSERT INTO {given}, assignment_source) VALUES (%s, %s, %s, 'ai')", (ws, resource, found[0]))  # noqa: S608
    return str(found[0])


def test_a_page_is_the_contract_s_resource_list_each_item_as_get_resource_gives_it_not_cached(
    saver: Saver, contract: Contract
) -> None:
    first = put(saver, 1, type="website", subtype="bookmark", original_url="https://e.org/", page_description="简介")
    second = put(saver, 2)
    named(saver, "tags", "甲", first)
    response = listed(saver)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    found = contract.check("listResources", response)
    alone = [contract.check("getResource", saver.page.get(f"{PATH}/{each}")) for each in (second, first)]
    assert found == {"items": alone, "next_cursor": None}
    assert [(item["description"], item["ai_tags"]) for item in found["items"]] == [(None, []), ("简介", ["甲"])]


@pytest.fixture
def library(saver: Saver) -> dict[str, str]:
    """One resource for each filter to tell apart, by name."""
    made = {
        "article": put(saver, 1, original_url="https://notexample.org/z"),
        "bookmark": put(saver, 2, type="website", subtype="bookmark", original_url="https://www.Example.org/x",
                        read_later_at=T0),
        "video": put(saver, 3, type="website", subtype="video", original_url="https://docs.example.org./y",
                     read_later_at=T0, read_later_done_at=T0),
        "archived": put(saver, 4, type="note", subtype="snippet", library_state="archived"),
        "trash": put(saver, 5, library_state="deleted", deleted_at=T0, original_url="https://example.org/t"),
        "secret": put(saver, 6, type="secret", ai_policy="disabled", original_url="https://example.org/s"),
        "no link": put(saver, 7, original_url="https://example.org/not a link"),  # a space: no URI
    }  # fmt: skip
    named(saver, "tags", "标签", made["bookmark"])
    named(saver, "categories", "分类", made["video"])
    named(saver, "tags", "别的标签", made["article"])
    named(saver, "categories", "别的分类", made["article"])
    return made


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ({}, ["no link", "secret", "video", "bookmark", "article"]),
        ({"library_state": "saved"}, ["no link", "secret", "video", "bookmark", "article"]),
        ({"type": "website"}, ["video", "bookmark"]),
        ({"subtype": "video"}, ["video"]),
        ({"type": "note", "library_state": "archived"}, ["archived"]),
        ({"library_state": "deleted"}, ["trash"]),
        ({"tag": "标签"}, ["bookmark"]),
        ({"category": "分类"}, ["video"]),
        ({"read_later": "pending"}, ["bookmark"]),
        ({"read_later": "done"}, ["video"]),
        ({"domain": "example.org"}, ["video", "bookmark"]),
        ({"domain": "EXAMPLE.org."}, ["video", "bookmark"]),
        ({"domain": "docs.example.org"}, ["video"]),
        ({"domain": "org"}, ["video", "bookmark", "article"]),
        ({"domain": "xample.org"}, []),
        ({"domain": "example.org", "library_state": "deleted"}, ["trash"]),
        ({"domain": "example.org", "read_later": "pending"}, ["bookmark"]),
        ({"domain": "example\x00.org"}, []),
    ],
    ids=["none", "saved", "type", "subtype", "archived", "trash", "tag", "category", "later", "done", "domain",
         "domain as written", "sub-domain", "top level", "not a host's end", "domain in the trash", "domain and later",
         "U+0000"],
)  # fmt: skip
def test_each_filter_lists_what_it_names(
    saver: Saver, contract: Contract, library: dict[str, str], query: dict[str, str], expected: list[str]
) -> None:
    """ADR-081 point 4; a secret's link, or one no response may show, matches no domain."""
    if "tag" in query or "category" in query:
        table = "tags" if "tag" in query else "categories"
        key = "tag" if "tag" in query else "category"
        ((found,),) = saver.rows(
            f"SELECT id FROM {table} WHERE workspace_id = %s AND name = %s",  # noqa: S608
            saver.account.workspace_id,
            query[key],
        )
        query = {**query, key: str(found)}
    names = {made: name for name, made in library.items()}
    assert [names[each] for each in ids(saver, contract, **query)] == expected


@pytest.fixture
def ordered(saver: Saver) -> list[str]:
    """Seven resources with ties in every sort: made, changed, put in Later and starred at times and counts that
    repeat."""
    made = [
        put(saver, 1, updated_at=T0 + timedelta(minutes=9), read_later_at=T0 + timedelta(minutes=3)),
        put(saver, 2, updated_at=T0 + timedelta(minutes=9)),
        put(saver, 2, read_later_at=T0 + timedelta(minutes=3)),
        put(saver, 3, read_later_at=T0 + timedelta(minutes=5), read_later_done_at=T0 + timedelta(minutes=6)),
        put(saver, 3),
        put(saver, 3, updated_at=T0),
        put(saver, 5),
    ]
    for at, (count, repository) in enumerate(((7, 1), (7, 2), (None, 3), (12, 4))):
        stars(saver, made[at], count, repository)
    return made


def expected(made: list[str], sort: str, saver: Saver) -> list[str]:
    """The order each sort gives, worked out here from the rows: its values descending, nulls last, then the id."""
    rows = saver.rows(
        """SELECT r.id::text, r.created_at, r.updated_at, r.read_later_at, g.stars FROM resources r
           LEFT JOIN github_repositories g ON g.workspace_id = r.workspace_id AND g.resource_id = r.id
           WHERE r.workspace_id = %s""",
        saver.account.workspace_id,
    )
    assert sorted(row[0] for row in rows) == sorted(made)
    by: dict[str, Any] = {
        "created_desc": lambda row: (row[1],),
        "updated_desc": lambda row: (row[2],),
        "read_later_desc": lambda row: (row[3] is not None, row[3] or T0),
        "stars_desc": lambda row: (row[4] is not None, row[4] or 0),
    }
    return [row[0] for row in sorted(rows, key=lambda row: (*by[sort](row), uuid.UUID(row[0])), reverse=True)]


@pytest.mark.parametrize("sort", SORTS)
def test_each_sort_orders_by_its_values_then_by_id_and_pages_neither_repeat_nor_skip(
    saver: Saver, contract: Contract, ordered: list[str], sort: str
) -> None:
    whole = ids(saver, contract, sort=sort, limit=100)
    assert whole == expected(ordered, sort, saver)
    for limit in (1, 2, 3):
        pages, cursor = [], None
        for _ in range(len(whole) + 1):  # more pages than items: the pages do not end
            response = listed(saver, sort=sort, limit=limit, **({"cursor": cursor} if cursor else {}))
            page = contract.check("listResources", response)
            pages.append([item["id"] for item in page["items"]])
            cursor = page["next_cursor"]
            if cursor is None:
                break
        assert cursor is None, "the pages end"
        assert [each for page in pages for each in page] == whole
        assert [len(page) for page in pages[:-1]] == [limit] * (len(pages) - 1)
        assert 0 < len(pages[-1]) <= limit


def test_a_page_is_thirty_unless_asked_and_at_most_a_hundred(saver: Saver, contract: Contract) -> None:
    for minute in range(31):
        put(saver, minute)
    first = contract.check("listResources", listed(saver))
    assert (len(first["items"]), first["next_cursor"] is not None) == (30, True)
    rest = contract.check("listResources", listed(saver, cursor=first["next_cursor"]))
    assert (len(rest["items"]), rest["next_cursor"]) == (1, None)
    assert len(ids(saver, contract, limit=100)) == 31
    for limit in (0, 101, "x"):
        refused = listed(saver, limit=limit)
        assert (refused.status_code, contract.check("listResources", refused)["error"]["code"]) == (
            422,
            "invalid_request",
        )


def encoded(content: Any) -> str:
    return base64.urlsafe_b64encode(json.dumps(content).encode()).decode()


@pytest.mark.parametrize(
    ("sort", "cursor"),
    [
        ("created_desc", "not a cursor"),
        ("created_desc", base64.urlsafe_b64encode(b"not json").decode()),
        ("created_desc", encoded([])),
        ("created_desc", encoded({"k": ["2026-12-01T08:00:00+00:00", str(uuid.uuid4())]})),
        ("updated_desc", encoded({"s": "created_desc", "k": ["2026-12-01T08:00:00+00:00", str(uuid.uuid4())]})),
        ("created_desc", encoded({"s": "created_desc", "k": ["2026-12-01T08:00:00+00:00"]})),
        ("created_desc", encoded({"s": "created_desc", "k": ["2026-12-01T08:00:00", str(uuid.uuid4())]})),
        ("created_desc", encoded({"s": "created_desc", "k": ["2026-12-01T08:00:00+00:00", "not a uuid"]})),
        ("stars_desc", encoded({"s": "stars_desc", "k": [-2, str(uuid.uuid4())]})),
        ("stars_desc", encoded({"s": "stars_desc", "k": [True, str(uuid.uuid4())]})),
        ("read_later_desc",
         encoded({"s": "read_later_desc", "k": [2, "2026-12-01T08:00:00+00:00", str(uuid.uuid4())]})),
    ],
    ids=["not base64 JSON", "not JSON", "not an object", "no sort", "another sort", "too few values", "no time zone",
         "no id", "fewer stars than none", "not a number", "not 0 or 1"],
)  # fmt: skip
def test_a_cursor_that_cannot_be_read_or_is_another_sort_s_is_refused(
    saver: Saver, contract: Contract, sort: str, cursor: str
) -> None:
    put(saver, 1)
    refused = listed(saver, sort=sort, cursor=cursor)
    assert refused.status_code == 422
    error = contract.check("listResources", refused)["error"]
    assert (error["code"], error["details"]) == ("invalid_request", {"fields": ["cursor"]})


@pytest.mark.parametrize(
    "query",
    [{"type": "bookmark"}, {"subtype": "page"}, {"sort": "title"}, {"read_later": "yes"}, {"library_state": "gone"},
     {"tag": "标签"}, {"category": "1"}, {"domain": ""}, {"domain": "a" * 254}],
    ids=["type", "subtype", "sort", "read_later", "library_state", "tag", "category", "empty domain", "long domain"],
)  # fmt: skip
def test_a_parameter_out_of_the_contract_is_refused(saver: Saver, contract: Contract, query: dict[str, str]) -> None:
    refused = listed(saver, **query)
    assert (refused.status_code, contract.check("listResources", refused)["error"]["code"]) == (422, "invalid_request")


def test_none_but_the_caller_s_own_are_listed(saver: Saver, other: Saver, contract: Contract) -> None:
    mine = put(saver, 1, original_url="https://e.org/")
    tag = named(saver, "tags", "我的", mine)
    theirs = put(other, 2, original_url="https://e.org/")
    assert ids(saver, contract) == [mine]
    assert ids(other, contract) == [theirs]
    assert ids(other, contract, tag=tag) == []  # another workspace's tag: none of theirs has it
    assert ids(other, contract, domain="e.org") == [theirs]


def test_a_token_lists_with_resource_read_only(saver: Saver, live_app: FastAPI) -> None:
    mine = put(saver, 1)

    def token(scopes: list[str]) -> dict[str, str]:
        issued = saver.page.post(
            "/api/v1/tokens",
            json={"name": "lister", "scopes": scopes, "expires_at": "2099-01-01T00:00:00Z"},
            headers=writes(saver.csrf),
        )
        assert issued.status_code == 201, issued.text
        return bearer(issued.json()["token"])

    stranger = browser(live_app)  # no cookie of the saver's
    listing = stranger.get(PATH, headers=token(["resource:read"]))
    assert [item["id"] for item in listing.json()["items"]] == [mine]
    refused = stranger.get(PATH, headers=token(["ingest:write", "resource:write"]))
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "insufficient_scope")
    nobody = stranger.get(PATH)
    assert (nobody.status_code, nobody.json()["error"]["code"]) == (401, "unauthenticated")
