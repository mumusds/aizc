"""getContent (T006 slices 8 and 11, ADR-069, ADR-072) against the live database: a resource's current version, or the
one asked for, comes back as the document the version holds, the contract's ContentDocument, or as Markdown; only with
resource:read, only in the caller's workspace; anything else is the same 404, not cached; a read writes nothing. The
versions read are those the extract job writes (ADR-058): an article saved, its page fetched from a local site the test
controls and cleaned in the parsing child; other versions are written beside them as the database's administrator."""

import copy
import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx2 as httpx
import pytest
from conftest import TEST_ORIGIN, Account, Contract, LiveDatabase, bearer, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker
from test_extract_job import ARTICLE, PICTURED, admin, jobs_of, resource, run
from test_fetch import Site, reply
from test_fetch_job import HTML, alone, config, dns, engine, link, saver, site, sites
from test_ingestions_api import Saver

from app.api import content as reading
from app.content import canonical, export
from app.db import create_db_engine

__all__ = ["alone", "config", "dns", "engine", "run", "saver", "site", "sites"]  # fixtures
SECOND = ARTICLE.replace("正文第一段。".encode(), "第二篇的正文。".encode())
EMPTY = '<html lang="zh-CN"><head><title>空的页</title></head><body></body></html>'.encode()
# An article with a call to follow (extract.PROMO): its paragraph kept, folded (attrs.folded true).
FOLDED = ARTICLE.replace(b"<pre>", "<p>欢迎关注我们。</p><pre>".encode())
SOME = "0b8f2c6e-1d4a-4c3b-9e7f-5a6b7c8d9e0f"
# A UUID that Python's UUID would take but the contract's format does not: bare hex, braces, a urn: prefix.
LOOSE = [SOME.replace("-", ""), "{" + SOME + "}", "urn:uuid:" + SOME]


def as_a_browser_sees_it(client: TestClient) -> TestClient:
    """The client's session (if any) on a client that gets a server error as its 500, as a browser does (not raised
    here): a read that fails in the server fails the test's assertions on its answer."""
    page = TestClient(client.app, base_url=TEST_ORIGIN, headers=dict(client.headers), raise_server_exceptions=False)
    page.cookies.update(client.cookies)
    return page


def content(saver: Saver, resource: Any, **query: str) -> httpx.Response:
    return as_a_browser_sees_it(saver.page).get(f"/api/v1/resources/{resource}/content", params=query)


def checked(contract: Contract, response: httpx.Response) -> Any:
    """getContent's answer, checked against the contract by assertions alone: its status declared (or the default),
    its body JSON and of the schema declared for it (the schema's errors, if any, are the assertion's message)."""
    _, _, op = contract.operations["getContent"]
    declared = op["responses"].get(str(response.status_code)) or op["responses"]["default"]
    ref = declared["content"]["application/json"]["schema"]["$ref"]
    assert response.headers.get("content-type") == "application/json", response.text
    try:
        body = response.json()
    except ValueError as error:  # the contract's body is JSON: a reply that is not is the assertion's failure
        raise AssertionError(f"not JSON: {response.text!r}") from error
    problems = [
        error.message for error in contract.validator({"$ref": "urn:techvault:openapi" + ref}).iter_errors(body)
    ]
    assert problems == [], problems
    return body


def exactly(value: Any) -> str:
    """A JSON value as text, its keys sorted: equal only where every value is, of the same JSON type too (Python's ==
    takes 1 for 1.0 and true for 1)."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def read(contract: Contract, response: httpx.Response) -> str:
    """A read that succeeded (ADR-069 point 2): 200, not cached, the contract's ContentDocument; the document, as
    `exactly` writes it."""
    assert response.status_code == 200, response.text
    assert response.headers.get("cache-control") == "private, no-store"
    return exactly(checked(contract, response))


def takes(contract: Contract, where: str, name: str, value: str) -> bool:
    """Whether getContent's request may carry `value` in that parameter, as the contract declares it (its format
    checked; a parameter the contract does not declare takes nothing)."""
    _, _, op = contract.operations["getContent"]
    schemas = [p["schema"] for p in op.get("parameters", []) if (p["in"], p["name"]) == (where, name)]
    return bool(schemas) and Draft202012Validator(schemas[0], format_checker=FormatChecker()).is_valid(value)


def saved(
    saver: Saver, site: Site, run: Callable[..., None], path: str, body: bytes, extracts_run: int,
    later: bool = False, via: str | None = None, hints: dict[str, Any] | None = None,
) -> Any:  # fmt: skip
    """An article saved (to read later, if `later`; at `via`, an address that redirects to it, if given; with
    `hints`, if given) and its page fetched, its extract job run `extracts_run` times at most: the resource's id."""
    site.routes[path] = reply(200, body, HTML)
    if via is not None:
        site.routes[via] = reply(301, b"", ("Location", path))
    url = link(site, via or path)
    fields: dict[str, Any] = {} if hints is None else {"hints": hints}
    if later:
        saver.save(url, options={"read_later": True}, **fields)
    else:
        saver.save(url, **fields)
    run(extracts_run=extracts_run)
    return resource(saver, url)[0]


def made(
    saver: Saver, site: Site, run: Callable[..., None], path: str = "/a", body: bytes = ARTICLE,
    later: bool = False, via: str | None = None, hints: dict[str, Any] | None = None,
) -> tuple[Any, dict[str, Any]]:  # fmt: skip
    """An article with its first version (ADR-058), saved as `saved` says: the resource's id, the version's document."""
    article = saved(saver, site, run, path, body, 10, later, via, hints)
    ((state, current),) = saver.rows(
        "SELECT processing_state, current_version_id FROM resources WHERE id = %s", article
    )
    assert state == "ready" and current is not None
    ((document,),) = saver.rows("SELECT canonical_ast FROM content_versions WHERE id = %s", current)
    return article, document


def another_version(
    saver: Saver, resource: Any, document: dict[str, Any], status: str = "candidate", n: int = 1
) -> tuple[Any, dict[str, Any]]:
    """Another version of the resource, not its current one, of the status given: the document with another title,
    another paragraph, another language and another time taken (still the contract's ContentDocument), so a read that
    mixes in anything of another version's fails. Its id, its document."""
    changed = copy.deepcopy(document)
    changed["title"] = f"另一版 {n}"
    changed["language"] = "en"
    changed["source"]["captured_at"] = f"2026-11-0{n}T08:00:00Z"
    assert changed["language"] != document["language"] and changed["source"] != document["source"]
    paragraph = next(block for block in changed["blocks"] if block["type"] == "paragraph")  # the page's first
    paragraph["text"] = f"另一版的正文 {n}。"
    was, paragraph["content_hash"] = paragraph["content_hash"], canonical.block_hash(paragraph)
    assert paragraph["content_hash"] != was
    canonical.checked(changed)  # as a version is written (ADR-054): its hashes its own
    with saver.db.admin() as su:
        row = su.execute(
            """INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                            parser_version, pipeline_version, status, author_kind)
               SELECT workspace_id, id, %s::jsonb, %s, %s, 'edit/1', 'user/1', %s, 'user'
               FROM resources WHERE id = %s RETURNING id""",
            (
                json.dumps(changed, ensure_ascii=False),
                canonical.document_hash(changed),
                canonical.document_hash(changed),  # an edit's source: the hash of the document edited in (docs/06)
                status,
                resource,
            ),
        ).fetchone()
    assert row is not None
    return row[0], changed


def token(saver: Saver, scopes: list[str]) -> dict[str, str]:
    """An access token of the saver's with those scopes: its Authorization header."""
    issued = saver.page.post(
        "/api/v1/tokens",
        json={"name": "reader", "scopes": scopes, "expires_at": "2099-01-01T00:00:00Z"},
        headers=writes(saver.csrf),
    )
    assert issued.status_code == 201, issued.text
    return bearer(issued.json()["token"])


def current_of(saver: Saver, resource: Any) -> Any:
    ((current,),) = saver.rows("SELECT current_version_id FROM resources WHERE id = %s", resource)
    return current


def test_the_current_version_comes_back_as_the_document_it_holds(
    saver: Saver, site: Site, run: Callable[..., None], contract: Contract
) -> None:
    resource, document = made(saver, site, run)
    assert read(contract, content(saver, resource)) == exactly(document)
    assert read(contract, content(saver, resource, format="ast")) == exactly(document)


def test_the_archived_body_is_read_once_the_site_is_gone(
    saver: Saver, site: Site, run: Callable[..., None], contract: Contract
) -> None:
    """T006's acceptance (R006): the body archived is read after the original site fails (the local site's article
    now a 404); the read asks the site for nothing."""
    resource, document = made(saver, site, run)
    site.routes["/a"] = reply(404)
    asked = list(site.requests)
    assert read(contract, content(saver, resource)) == exactly(document)
    assert site.requests == asked


def test_a_document_with_blocks_inside_blocks_comes_back_whole(
    saver: Saver, site: Site, run: Callable[..., None], contract: Contract
) -> None:
    """ADR-069 point 2 (docs/10 section 8: the AST kept whole, nested): a quote holding a paragraph and an image."""
    resource, document = made(saver, site, run, "/n", PICTURED)
    (quote,) = [block for block in document["blocks"] if block["type"] == "quote"]
    assert [child["type"] for child in quote["children"]] == ["paragraph", "image"]
    assert read(contract, content(saver, resource)) == exactly(document)


def test_a_version_with_no_blocks_is_read_not_taken_for_none(
    saver: Saver, site: Site, run: Callable[..., None], contract: Contract
) -> None:
    """A page with nothing to read still makes a version (ADR-058) when saved as an article (ADR-060 point 3; else a
    body this short is kept as a link): it is read as it is, with no blocks; not the 404 of a resource with no version
    yet."""
    resource, document = made(saver, site, run, "/e", EMPTY, hints={"type_hint": "article"})
    assert document["blocks"] == []
    assert read(contract, content(saver, resource)) == exactly(document)


def test_the_document_comes_back_with_each_value_of_its_json_type(
    saver: Saver, site: Site, run: Callable[..., None], contract: Contract
) -> None:
    """ADR-069 point 2: the document as the version holds it, each value of its JSON type: a heading's level an
    integer (ADR-054 point 2 refuses 1.0), a folded paragraph's attrs.folded true (not 1)."""
    resource, document = made(saver, site, run, "/f", FOLDED)
    blocks = list(canonical.walk(document["blocks"]))
    assert [type(block["attrs"]["level"]) for block in blocks if block["type"] == "heading"] == [int]
    folded = [block for block in blocks if "folded" in block["attrs"]]
    assert [(block["text"], block["attrs"]["folded"] is True) for block in folded] == [("欢迎关注我们。", True)]
    assert read(contract, content(saver, resource)) == exactly(document)


def test_the_document_s_source_is_the_version_s_not_the_address_saved(
    saver: Saver, site: Site, run: Callable[..., None], contract: Contract
) -> None:
    """ADR-069 point 2: the document as the version holds it, its source too: saved at an address that redirects, the
    version's source is where the page came from (ADR-058 point 4: WARC-Target-URI), not resources.original_url."""
    resource, document = made(saver, site, run, "/landed", via="/moved")
    ((original,),) = saver.rows("SELECT original_url FROM resources WHERE id = %s", resource)
    assert (original, document["source"]["url"]) == (link(site, "/moved"), link(site, "/landed"))
    assert read(contract, content(saver, resource)) == exactly(document)


@pytest.mark.parametrize("status", ["candidate", "validated", "rejected"])
def test_a_version_asked_for_comes_back_whole_whatever_its_status(
    saver: Saver, site: Site, run: Callable[..., None], contract: Contract, status: str
) -> None:
    resource, document = made(saver, site, run)
    other, kept = another_version(saver, resource, document, status)
    assert kept["title"] != document["title"] and kept["blocks"] != document["blocks"]
    assert read(contract, content(saver, resource, version_id=str(other))) == exactly(kept)
    assert read(contract, content(saver, resource, version_id=str(other), format="ast")) == exactly(
        kept
    )  # as docs/07 asks it
    assert read(contract, content(saver, resource)) == exactly(document)  # the current one still
    assert read(contract, content(saver, resource, version_id=str(current_of(saver, resource)))) == exactly(document)


@pytest.mark.parametrize("status", ["candidate", "rejected"])
def test_a_version_kept_by_a_failed_extraction_is_read_when_asked_for(
    saver: Saver, site: Site, run: Callable[..., None], contract: Contract, status: str
) -> None:
    """ADR-069 point 1 for a resource ADR-058 point 4 leaves failed with no current version: its version, not
    validated, held the key a new one would take, so the extraction run again failed (as
    test_extract_job.test_a_version_there_that_is_not_validated_is_not_made_current). Asked for, the version is read
    whole; with none asked for, it is the same 404."""
    resource, document = made(saver, site, run)
    kept = current_of(saver, resource)
    ((job, *_),) = jobs_of(saver)
    admin(saver, "UPDATE resources SET current_version_id = NULL, processing_state = 'partial' WHERE id = %s", resource)
    admin(saver, "UPDATE content_versions SET status = %s WHERE id = %s", status, kept)
    admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE id = %s", job)
    run(extracts_run=1)
    assert [row[1:4] for row in jobs_of(saver)] == [("failed", 2, "version_not_validated")]
    assert saver.rows("SELECT processing_state, current_version_id FROM resources WHERE id = %s", resource) == [
        ("failed", None)
    ]
    assert read(contract, content(saver, resource, version_id=str(kept))) == exactly(document)
    assert not_found(content(saver, resource), contract) == not_found(content(saver, uuid.uuid4()), contract)


def test_an_id_in_capitals_is_the_contract_s_uuid_too(
    saver: Saver, site: Site, run: Callable[..., None], contract: Contract
) -> None:
    """The contract's uuid format is the hyphenated form, in either case: the resource's id and its version's, in
    capitals, read the version."""
    resource, document = made(saver, site, run)
    upper, version = str(resource).upper(), str(current_of(saver, resource)).upper()
    assert takes(contract, "path", "id", upper) and takes(contract, "query", "version_id", version)
    assert read(contract, content(saver, upper, version_id=version)) == exactly(document)


def test_among_several_versions_each_asked_for_is_that_one_and_with_none_the_one_pointed_at(
    saver: Saver, site: Site, run: Callable[..., None], contract: Contract
) -> None:
    """ADR-069 point 1 among three versions: none asked for, the current one, as resources.current_version_id says
    (the middle one: not the first validated one, nor the latest); each asked for by its id, that one, whole; an id of
    no version of it, the same 404 as for no resource."""
    resource, document = made(saver, site, run)
    first = current_of(saver, resource)
    middle, kept = another_version(saver, resource, document, "validated", 1)
    latest, last = another_version(saver, resource, document, "validated", 2)
    admin(saver, "UPDATE resources SET current_version_id = %s WHERE id = %s", middle, resource)
    assert read(contract, content(saver, resource)) == exactly(kept)
    for version, expected in ((first, document), (middle, kept), (latest, last)):
        assert read(contract, content(saver, resource, version_id=str(version))) == exactly(expected)
    none = not_found(content(saver, resource, version_id=str(uuid.uuid4())), contract)
    assert none == not_found(content(saver, uuid.uuid4()), contract)


def written(saver: Saver, resource: Any) -> list[Any]:
    """What a read must leave as it was: the resource's row, its versions, the workspace's audit events."""
    return [
        saver.rows("SELECT to_jsonb(r) FROM resources r WHERE id = %s", resource),
        saver.rows("SELECT to_jsonb(v) FROM content_versions v WHERE resource_id = %s ORDER BY id", resource),
        saver.rows(
            "SELECT to_jsonb(a) FROM audit_events a WHERE workspace_id = %s ORDER BY id", saver.account.workspace_id
        ),
    ]


@pytest.mark.parametrize("later", [False, True])
def test_a_read_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], contract: Contract, later: bool
) -> None:
    """ADR-069 point 3: no reading state, no revision, no version or audit event changed by a read. An article saved
    as it is stays out of read later; one saved to read later stays there, not done (D08: read_later_at and
    read_later_done_at)."""
    resource, document = made(saver, site, run, later=later)
    other, kept = another_version(saver, resource, document)
    before = written(saver, resource)
    row = before[0][0][0]
    assert (row["read_state"], row["read_later_at"] is not None, row["read_later_done_at"]) == ("unread", later, None)
    for asked, expected in (({}, document), ({"version_id": str(other)}, kept)):
        assert read(contract, content(saver, resource, **asked)) == exactly(expected)
        assert written(saver, resource) == before
        as_markdown = content(saver, resource, format="markdown", **asked)  # ADR-072 point 1: as a read
        assert markdown(contract, as_markdown) == export.markdown(expected)
        assert written(saver, resource) == before


@pytest.mark.parametrize("asked", ["none", "the current one", "another"])
def test_the_query_keeps_to_the_workspace_given_even_where_row_level_security_does_not_apply(
    saver: Saver, site: Site, run: Callable[..., None], other: Saver, live_db: LiveDatabase, asked: str
) -> None:
    """ADR-069 point 1: besides row-level security, the query names the workspace, for a version asked for or none. Run
    as the database's administrator (row-level security does not apply), it finds the version for the resource's own
    workspace only."""
    resource, document = made(saver, site, run)
    another, kept = another_version(saver, resource, document)
    version, expected = {
        "none": (None, document),
        "the current one": (current_of(saver, resource), document),
        "another": (another, kept),
    }[asked]
    unchecked = create_db_engine(live_db.admin_url, check_runtime_role=False, pool_size=1)
    try:
        with unchecked.begin() as conn:
            found = [
                [
                    row.canonical_ast
                    for row in conn.execute(reading.VERSION, {"ws": ws, "id": resource, "version": version})
                ]
                for ws in (other.account.workspace_id, saver.account.workspace_id)
            ]
        assert found == [[], [expected]]  # another workspace's: none; its own (the control): the version
    finally:
        unchecked.dispose()


def test_a_resource_in_the_trash_reads_as_any_other(
    saver: Saver, site: Site, run: Callable[..., None], contract: Contract
) -> None:
    resource, document = made(saver, site, run)
    admin(saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", resource)
    assert read(contract, content(saver, resource)) == exactly(document)


def test_a_token_reads_it_with_resource_read_only(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, other: Saver, contract: Contract
) -> None:
    """ADR-069 points 1 and 2 for a token with resource:read as for a session: the current version or the one asked
    for; another workspace's token finds neither, the same 404 as a session for no resource."""
    resource, document = made(saver, site, run)
    another, kept = another_version(saver, resource, document)
    path = f"/api/v1/resources/{resource}/content"
    stranger = as_a_browser_sees_it(browser(live_app))  # no cookie of the saver's
    reader = token(saver, ["resource:read"])
    assert read(contract, stranger.get(path, headers=reader)) == exactly(document)
    assert read(contract, stranger.get(path, params={"version_id": str(another)}, headers=reader)) == exactly(kept)
    theirs = token(other, ["resource:read"])
    errors = [
        not_found(stranger.get(path, params=asked, headers=theirs), contract)
        for asked in ({}, {"version_id": str(another)})
    ]
    assert errors == [not_found(content(saver, uuid.uuid4()), contract)] * 2
    refused = stranger.get(path, headers=token(saver, ["ingest:write", "resource:write"]))
    assert refused.status_code == 403, refused.text
    assert checked(contract, refused)["error"]["code"] == "insufficient_scope"
    nobody = stranger.get(path)
    assert nobody.status_code == 401, nobody.text
    assert checked(contract, nobody)["error"]["code"] == "unauthenticated"


def not_found(response: httpx.Response, contract: Contract) -> dict[str, Any]:
    """The contract's 404, not cached (the version may be written later: ADR-069 point 2, as ADR-051 point 3); its
    error without the trace id, which differs from one request to the next."""
    assert response.status_code == 404, response.text
    assert response.headers.get("cache-control") == "private, no-store"
    error = dict(checked(contract, response)["error"])
    error.pop("trace_id")
    return error


@pytest.fixture
def other(live_app: FastAPI, live_db: LiveDatabase, make_account: Callable[..., Account], contract: Contract) -> Saver:
    account = make_account()
    page = browser(live_app)
    return Saver(page, sign_in(page, account), account, live_db, contract)


def test_none_but_the_caller_s_own_version_is_found_and_all_else_is_the_same_404(
    saver: Saver, site: Site, other: Saver, run: Callable[..., None], contract: Contract
) -> None:
    resource, document = made(saver, site, run)
    second, _ = made(saver, site, run, "/b", SECOND)
    waiting = saved(saver, site, run, "/c", ARTICLE, 0)  # its extract job not run
    errors = [
        not_found(response, contract)
        for response in (
            content(other, resource),  # another workspace's resource
            content(other, resource, version_id=str(current_of(saver, resource))),
            content(saver, uuid.uuid4()),
            content(saver, resource, version_id=str(uuid.uuid4())),
            content(saver, resource, version_id=str(current_of(saver, second))),  # another resource's version
            content(saver, waiting),  # no version yet
            content(other, resource, format="markdown"),  # as Markdown too (ADR-072 point 1)
            content(saver, resource, version_id=str(uuid.uuid4()), format="markdown"),
            content(saver, resource, version_id=str(current_of(saver, second)), format="markdown"),
            content(saver, waiting, format="markdown"),
        )
    ]
    assert errors == [errors[0]] * 10  # the same reply, saying nothing of which
    assert errors[0]["code"] == "not_found"
    assert read(contract, content(saver, resource)) == exactly(document)


@pytest.mark.parametrize(
    ("path", "query", "field"),
    [
        ("not-a-uuid", {}, "path.id"),
        *[(loose, {}, "path.id") for loose in LOOSE],
        (None, {"version_id": "v1"}, "query.version_id"),
        *[(None, {"version_id": loose}, "query.version_id") for loose in LOOSE],
        (None, {"format": "html"}, "query.format"),
        (None, {"format": "Markdown"}, "query.format"),  # the contract's value in its own case only
        (None, {"versionId": SOME}, "query.versionId"),  # not read as none given
        (None, {"format": "ast", "version": "1"}, "query.version"),
    ],
)
def test_a_request_the_contract_does_not_take_is_422(
    saver: Saver, site: Site, run: Callable[..., None], contract: Contract, path: str | None, query: dict[str, str],
    field: str,
) -> None:  # fmt: skip
    probes = ([("path", "id", path)] if path else []) + [("query", name, value) for name, value in query.items()]
    assert not all(takes(contract, *probe) for probe in probes)  # outside the contract, as its schema says
    resource, _ = made(saver, site, run)
    response = content(saver, path or resource, **query)
    assert response.status_code == 422, response.text
    assert checked(contract, response)["error"]["details"] == {"fields": [field]}


# A page whose Markdown needs its escapes (ADR-072 points 4 and 5): a pipe in code and in a cell, a parenthesis in a
# link's address, a fence in a code block's content; its first paragraph plain, the one another_version rewrites.
MARKED = (
    '<html lang="zh-CN"><head><title>页的标题</title></head><body><article><h1>向量检索</h1><p>正文第一段。</p>'
    '<p>先看 <code>k|v</code> 与 <a href="https://example.com/a(b)">文档</a>：</p>'
    "<table><tr><th>名</th><th>值</th></tr><tr><td>a|b</td><td><code>x|y</code></td></tr></table>"
    f'<pre><code class="language-python">print("```")</code></pre><p>{"字" * 500}</p></article></body></html>'
).encode()


def markdown(contract: Contract, response: httpx.Response) -> str:
    """A Markdown read that succeeded (ADR-072 point 1): 200, the contract's text/markdown in UTF-8, not cached; its
    text."""
    assert response.status_code == 200, response.text
    assert "text/markdown" in contract.operations["getContent"][2]["responses"]["200"]["content"]
    assert response.headers.get("content-type") == "text/markdown; charset=utf-8"
    assert response.headers.get("cache-control") == "private, no-store"
    return response.text


@pytest.mark.parametrize("version", [False, True])
@pytest.mark.parametrize("who", ["a session", "a token"])
def test_format_markdown_sends_the_version_as_markdown_not_cached(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, contract: Contract, who: str, version: bool
) -> None:
    """ADR-072 point 1: format=markdown finds the version as format=ast does (ADR-069 point 1), to a session and to a
    token with resource:read alike, the current one or the one asked for: the Markdown content.export makes of the
    document it holds, not cached."""
    resource, document = made(saver, site, run, "/m", MARKED)
    other, kept = another_version(saver, resource, document)
    asked = {"format": "markdown"} | ({"version_id": str(other)} if version else {})
    assert [name for name, value in asked.items() if not takes(contract, "query", name, value)] == []  # R2-14
    if who == "a session":
        response = content(saver, resource, **asked)
    else:  # no cookie of the saver's
        stranger = as_a_browser_sees_it(browser(live_app))
        path = f"/api/v1/resources/{resource}/content"
        response = stranger.get(path, params=asked, headers=token(saver, ["resource:read"]))
        refused = stranger.get(path, params=asked, headers=token(saver, ["ingest:write", "resource:write"]))
        assert refused.status_code == 403, refused.text  # resource:read still asked for, as for format=ast
        assert checked(contract, refused)["error"]["code"] == "insufficient_scope"
    expected = export.markdown(kept if version else document)
    assert expected != export.markdown(document if version else kept)  # the version read, not the other one
    assert markdown(contract, response) == expected
    assert expected.startswith(f"# {(kept if version else document)['title']}\n\n# 向量检索\n\n")
    for escaped in (
        "`k|v`",
        "[文档](https://example.com/a\\(b\\))",
        "| a\\|b | `x\\|y` |",
        '````python\nprint("```")\n````',
    ):
        assert escaped in expected
