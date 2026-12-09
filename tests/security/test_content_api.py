"""getContent (T006 slices 8 and 11, ADR-069, ADR-072) against the live database: a resource's current version, or the
one asked for, comes back as the document the version holds, the contract's ContentDocument, or as Markdown; only with
resource:read, only in the caller's workspace; anything else is the same 404."""

import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Account, Contract, LiveDatabase, bearer, browser, sign_in, writes
from fastapi import FastAPI
from test_fetch_job import alone, config, dns, engine, saver, site, sites
from test_generated_content_api import Agent
from test_ingestions_api import Saver
from test_markdown_job import admin, agent, article_of, run, save

from app.content import export

__all__ = ["agent", "alone", "config", "dns", "engine", "run", "saver", "site", "sites"]  # fixtures


def content(saver: Saver, resource: Any, **query: str) -> httpx.Response:
    return saver.page.get(f"/api/v1/resources/{resource}/content", params=query)


def made(agent: Agent, run: Callable[..., None], **given: Any) -> tuple[Any, dict[str, Any]]:
    """A generated article with its first version (ADR-066): the article's id, the version's document."""
    ingestion = save(agent, **given)
    run()
    resource, state, current = article_of(agent.saver, ingestion)[:3]
    assert state == "ready" and current is not None
    ((document,),) = agent.saver.rows("SELECT canonical_ast FROM content_versions WHERE id = %s", current)
    return resource, document


def another_version(saver: Saver, resource: Any, document: dict[str, Any]) -> Any:
    """A second version of the resource, not its current one: the same document under another title."""
    with saver.db.admin() as su:
        row = su.execute(
            """INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                            parser_version, pipeline_version, status, author_kind)
               SELECT workspace_id, id, %s::jsonb, repeat('d', 64), repeat('e', 64), 'edit/1', 'user/1', 'candidate',
                      'user'
               FROM resources WHERE id = %s RETURNING id""",
            (json.dumps(document | {"title": "另一版"}, ensure_ascii=False), resource),
        ).fetchone()
    assert row is not None
    return row[0]


def current_of(saver: Saver, resource: Any) -> Any:
    ((current,),) = saver.rows("SELECT current_version_id FROM resources WHERE id = %s", resource)
    return current


def test_the_current_version_comes_back_as_the_document_it_holds(
    saver: Saver, agent: Agent, run: Callable[..., None], contract: Contract
) -> None:
    resource, document = made(agent, run)
    response = content(saver, resource)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/json"
    assert response.headers["cache-control"] == "private, no-store"
    assert contract.check("getContent", response) == document
    assert content(saver, resource, format="ast").json() == document


def test_a_version_asked_for_comes_back_whatever_its_status(
    saver: Saver, agent: Agent, run: Callable[..., None], contract: Contract
) -> None:
    resource, document = made(agent, run)
    other = another_version(saver, resource, document)
    assert contract.check("getContent", content(saver, resource, version_id=str(other)))["title"] == "另一版"
    assert content(saver, resource).json() == document  # the current one still
    assert content(saver, resource, version_id=str(current_of(saver, resource))).json() == document


MARKDOWN = """# 向量检索

先看 `k|v` 与 [文档](https://example.com/a(b))：

| 名 | 值 |
| --- | --- |
| a\\|b | `x\\|y` |

````python
print("```")
````
"""


def test_format_markdown_sends_the_version_as_markdown_not_cached(
    saver: Saver, agent: Agent, run: Callable[..., None], contract: Contract
) -> None:
    resource, document = made(agent, run, markdown=MARKDOWN)
    response = content(saver, resource, format="markdown")
    assert response.status_code == 200, response.text
    assert "text/markdown" in contract.operations["getContent"][2]["responses"]["200"]["content"]
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.text == export.markdown(document)
    assert '````python\nprint("```")\n````' in response.text and "| a\\|b | `x\\|y` |" in response.text
    other = another_version(saver, resource, document)
    assert content(saver, resource, version_id=str(other), format="markdown").text.startswith("# 另一版\n\n# 向量检索")


def test_a_resource_in_the_trash_reads_as_any_other(saver: Saver, agent: Agent, run: Callable[..., None]) -> None:
    resource, document = made(agent, run)
    admin(saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", resource)
    assert content(saver, resource).json() == document


def test_a_token_reads_it_with_resource_read_only(saver: Saver, agent: Agent, run: Callable[..., None]) -> None:
    resource, document = made(agent, run)
    path = f"/api/v1/resources/{resource}/content"

    def token(scopes: list[str]) -> dict[str, str]:
        issued = saver.page.post(
            "/api/v1/tokens",
            json={"name": "reader", "scopes": scopes, "expires_at": "2099-01-01T00:00:00Z"},
            headers=writes(saver.csrf),
        )
        assert issued.status_code == 201, issued.text
        return bearer(issued.json()["token"])

    stranger = agent.client  # no cookie of the saver's
    assert stranger.get(path, headers=token(["resource:read"])).json() == document
    refused = stranger.get(path, headers=token(["ingest:write", "resource:write"]))
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "insufficient_scope")
    nobody = stranger.get(path)
    assert (nobody.status_code, nobody.json()["error"]["code"]) == (401, "unauthenticated")


@pytest.fixture
def other(live_app: FastAPI, live_db: LiveDatabase, make_account: Callable[..., Account], contract: Contract) -> Saver:
    account = make_account()
    page = browser(live_app)
    return Saver(page, sign_in(page, account), account, live_db, contract)


def test_none_but_the_caller_s_own_version_is_found_and_all_else_is_the_same_404(
    saver: Saver, agent: Agent, other: Saver, run: Callable[..., None], contract: Contract
) -> None:
    resource, document = made(agent, run)
    second, _ = made(agent, run, markdown="# 第二篇")
    ingestion = save(agent, markdown="# 还没有版本")
    run(converts_run=0)
    waiting = article_of(saver, ingestion)[0]
    for response in (
        content(other, resource),  # another workspace's resource
        content(other, resource, version_id=str(current_of(saver, resource))),
        content(saver, uuid.uuid4()),
        content(saver, resource, version_id=str(uuid.uuid4())),
        content(saver, resource, version_id=str(current_of(saver, second))),  # another resource's version
        content(saver, waiting),  # no version yet
        content(other, resource, format="markdown"),
        content(saver, resource, version_id=str(uuid.uuid4()), format="markdown"),
        content(saver, waiting, format="markdown"),
    ):
        assert (response.status_code, contract.check("getContent", response)["error"]["code"]) == (404, "not_found")
    assert content(saver, resource).json() == document


@pytest.mark.parametrize(
    ("path", "query", "field"),
    [
        ("not-a-uuid", {}, "path.id"),
        (None, {"version_id": "v1"}, "query.version_id"),
        (None, {"format": "html"}, "query.format"),
        (None, {"format": "Markdown"}, "query.format"),
    ],
)
def test_a_request_the_contract_does_not_take_is_422(
    saver: Saver, agent: Agent, run: Callable[..., None], contract: Contract, path: str | None, query: dict[str, str],
    field: str,
) -> None:  # fmt: skip
    resource, _ = made(agent, run)
    response = content(saver, path or resource, **query)
    assert response.status_code == 422
    assert contract.check("getContent", response)["error"]["details"] == {"fields": [field]}
