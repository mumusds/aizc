"""getResource (T008 slice 1, ADR-073, served ahead of T004) against the live database: a resource of the caller's
workspace comes back as the contract's Resource, its columns with its tags, categories and GitHub numbers; only with
resource:read, only in the caller's workspace; anything else is the same 404."""

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

import httpx2 as httpx
from conftest import Contract, bearer, browser, sign_in, writes
from sqlalchemy import Engine, text
from test_content_api import made, other
from test_fetch_job import alone, config, dns, engine, saver, site, sites
from test_generated_content_api import Agent
from test_ingestions_api import Saver
from test_markdown_job import admin, agent, run

from app import storage
from app.config import AppConfig
from app.db import WORKSPACE_SETTING
from app.main import create_app

__all__ = ["agent", "alone", "config", "dns", "engine", "other", "run", "saver", "site", "sites"]  # fixtures


def resource_of(saver: Saver, resource: Any) -> httpx.Response:
    return saver.page.get(f"/api/v1/resources/{resource}")


def row_of(saver: Saver, resource: Any) -> tuple[Any, ...]:
    """The resource's title, revision, current version, creation and update times, language."""
    (row,) = saver.rows(
        """SELECT title, revision, current_version_id, created_at, updated_at, content_language FROM resources
           WHERE id = %s""",
        resource,
    )
    return tuple(row)


def test_a_resource_comes_back_as_the_contract_s_resource_not_cached(
    saver: Saver, agent: Agent, run: Callable[..., None], contract: Contract
) -> None:
    resource, _ = made(agent, run)
    response = resource_of(saver, resource)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    found = contract.check("getResource", response)
    title, revision, current, created, updated, language = row_of(saver, resource)
    assert found == {
        "id": str(resource),
        "type": "article",
        "title": title,
        "source_kind": "ai_generated",
        "original_url": None,
        "library_state": "saved",
        "processing_state": "ready",
        "read_state": "unread",
        "is_favorite": False,
        "user_note": "",
        "user_tags": [],
        "ai_tags": [],
        "categories": [],
        "summary": None,
        "description": None,
        "current_version_id": str(current),
        "original_asset_id": None,
        "stars": None,
        "metadata_fetched_at": None,
        "revision": revision,
        "created_at": found["created_at"],
        "updated_at": found["updated_at"],
        "ai_policy": "inherit",
        "subtype": None,
        "content_language": language,
        "read_later_at": None,
        "read_later_done_at": None,
        "is_encrypted": False,
    }
    assert [datetime.fromisoformat(found[key]) for key in ("created_at", "updated_at")] == [created, updated]


def test_tags_categories_summary_and_github_numbers_come_with_it(
    saver: Saver, agent: Agent, run: Callable[..., None], contract: Contract
) -> None:
    resource, _ = made(agent, run)
    ws = saver.account.workspace_id
    tags = {"Zeta": "user", "alpha": "rule", "Beta": "ai", "gamma": "ai", "delta": "user"}
    for name, source in tags.items():
        admin(
            saver, "INSERT INTO tags(workspace_id, name, normalized_name) VALUES (%s, %s, %s)", ws, name, name.lower()
        )
        admin(
            saver,
            """INSERT INTO resource_tags(workspace_id, resource_id, tag_id, assignment_source)
               SELECT %s, %s, id, %s FROM tags WHERE workspace_id = %s AND name = %s""",
            ws, resource, source, ws, name,
        )  # fmt: skip
    admin(
        saver,
        """INSERT INTO resource_tags(workspace_id, resource_id, tag_id, assignment_source)
           SELECT %s, %s, id, 'ai' FROM tags WHERE workspace_id = %s AND name = 'delta'""",
        ws, resource, ws,
    )  # fmt: skip  # a model's too: the user's still
    for name, parent in (("工具", None), ("数据库", "工具"), ("Zebra", None), ("alpha", None)):
        admin(
            saver,
            """INSERT INTO categories(workspace_id, name, normalized_name, parent_id)
               VALUES (%s, %s, %s, (SELECT id FROM categories WHERE workspace_id = %s AND name = %s))""",
            ws, name, name.lower(), ws, parent,
        )  # fmt: skip
    for name, source in (("数据库", "ai"), ("Zebra", "user"), ("数据库", "user"), ("alpha", "rule")):
        admin(
            saver,
            """INSERT INTO resource_categories(workspace_id, resource_id, category_id, assignment_source)
               SELECT %s, %s, id, %s FROM categories WHERE workspace_id = %s AND name = %s""",
            ws, resource, source, ws, name,
        )  # fmt: skip
    admin(
        saver, "UPDATE resources SET ai_summary = '一段简介', page_description = '页面的简介' WHERE id = %s", resource
    )
    admin(
        saver,
        """INSERT INTO github_repositories(workspace_id, resource_id, repository_id, full_name, stars,
                                          metadata_fetched_at)
           VALUES (%s, %s, 42, 'a/b', 1234, '2026-12-09T10:00:00Z')""",
        ws, resource,
    )  # fmt: skip
    found = contract.check("getResource", resource_of(saver, resource))
    assert found["user_tags"] == ["alpha", "delta", "Zeta"]
    assert found["ai_tags"] == ["Beta", "gamma"]
    assert found["categories"] == ["alpha", "Zebra", "数据库"]
    assert found["summary"] == "一段简介"
    assert found["description"] == "页面的简介"  # the page's own, apart from the model's (ADR-081)
    assert found["stars"] == 1234
    assert datetime.fromisoformat(found["metadata_fetched_at"]) == datetime.fromisoformat("2026-12-09T10:00:00Z")


def test_a_resource_in_the_trash_and_a_secret_read_as_any_other(
    saver: Saver, agent: Agent, run: Callable[..., None], contract: Contract
) -> None:
    resource, _ = made(agent, run)
    admin(saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", resource)
    assert contract.check("getResource", resource_of(saver, resource))["library_state"] == "deleted"
    secret = uuid.uuid4()
    admin(
        saver,
        """INSERT INTO resources(id, workspace_id, type, title, source_kind, ai_policy)
           VALUES (%s, %s, 'secret', '账号密码 · 公司 VPN', 'manual', 'disabled')""",
        secret, saver.account.workspace_id,
    )  # fmt: skip
    found = contract.check("getResource", resource_of(saver, secret))
    assert (found["type"], found["is_encrypted"], found["summary"], found["current_version_id"]) == (
        "secret", True, None, None,
    )  # fmt: skip


def test_a_token_reads_it_with_resource_read_only(saver: Saver, agent: Agent, run: Callable[..., None]) -> None:
    resource, _ = made(agent, run)
    path = f"/api/v1/resources/{resource}"

    def token(scopes: list[str]) -> dict[str, str]:
        issued = saver.page.post(
            "/api/v1/tokens",
            json={"name": "reader", "scopes": scopes, "expires_at": "2099-01-01T00:00:00Z"},
            headers=writes(saver.csrf),
        )
        assert issued.status_code == 201, issued.text
        return bearer(issued.json()["token"])

    stranger = agent.client  # no cookie of the saver's
    assert stranger.get(path, headers=token(["resource:read"])).json()["id"] == str(resource)
    refused = stranger.get(path, headers=token(["ingest:write", "resource:write"]))
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "insufficient_scope")
    nobody = stranger.get(path)
    assert (nobody.status_code, nobody.json()["error"]["code"]) == (401, "unauthenticated")


def test_none_but_the_caller_s_own_resource_is_found_and_all_else_is_the_same_404(
    saver: Saver, agent: Agent, other: Saver, run: Callable[..., None], contract: Contract
) -> None:
    resource, _ = made(agent, run)
    for response in (resource_of(other, resource), resource_of(saver, uuid.uuid4())):
        assert (response.status_code, contract.check("getResource", response)["error"]["code"]) == (404, "not_found")
    assert resource_of(saver, resource).status_code == 200  # the caller's own, still
    malformed = resource_of(saver, "not-a-uuid")
    assert malformed.status_code == 422
    assert contract.check("getResource", malformed)["error"]["details"] == {"fields": ["path.id"]}


def test_a_resource_names_its_original_while_it_is_available(
    saver: Saver,
    agent: Agent,
    run: Callable[..., None],
    contract: Contract,
    engine: Engine,
    config: AppConfig,
) -> None:
    """original_asset_id (ADR-083 point 4): the resource's original (source_artifact_id) while it is available, the
    file getAsset gives, byte for byte, the same session asking for both (R3-07); null with none, and null once it is
    not available (quarantined, deleted)."""
    resource, _ = made(agent, run)
    app = create_app(config)  # the object store the original is written to below
    try:
        page = browser(app)
        sign_in(page, saver.account)
        assert contract.check("getResource", page.get(f"/api/v1/resources/{resource}"))["original_asset_id"] is None
        data = b"WARC/1.1\r\nWARC-Type: resource\r\nContent-Length: 2\r\n\r\nok\r\n\r\n"
        with engine.begin() as conn:
            conn.execute(
                text("SELECT set_config(:name, :ws, true)"),
                {"name": WORKSPACE_SETTING, "ws": str(saver.account.workspace_id)},
            )
            stored = storage.put(conn, config, saver.account.workspace_id, data, "application/warc")
        admin(saver, "UPDATE resources SET source_artifact_id = %s WHERE id = %s", stored.id, resource)
        found = contract.check("getResource", page.get(f"/api/v1/resources/{resource}"))["original_asset_id"]
        assert found == str(stored.id)
        download = page.get(f"/api/v1/assets/{found}")
        assert (download.status_code, download.content) == (200, data)
        for state in ("quarantined", "deleted"):
            admin(saver, "UPDATE artifacts SET state = %s WHERE id = %s", state, stored.id)
            assert contract.check("getResource", page.get(f"/api/v1/resources/{resource}"))["original_asset_id"] is None
    finally:
        app.state.engine.dispose()
