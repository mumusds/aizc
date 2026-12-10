"""previewIngestion against the live database (T003, ADR-082): the items a save would make now, each new, existing or
repeated, in the save's order; the save's own checks and refusals; nothing written. And getIngestion's link: each
item's link as written, a browser session's only."""

import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Account, bearer, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker
from test_ingestions_api import PEM, Saver, run_saves, saver

__all__ = ["run_saves", "saver"]  # fixtures
PREVIEW = "/api/v1/ingestions/preview"
REPO = "https://github.com/xxx/xxx"
TRASHED = "https://trash.example.org/page"
FRESH = "https://fresh.example.org/a"
NO_IDENTITY = "https://a..b/"  # pipeline.identity has none for it: each save makes one of its own


def preview(saver: Saver, body: dict[str, Any], headers: dict[str, str] | None = None) -> httpx.Response:
    sent = {"Content-Type": "application/json"} | (writes(saver.csrf) if headers is None else headers)
    response = saver.page.post(PREVIEW, content=json.dumps(body), headers=sent)
    _, _, op = saver.contract.operations["previewIngestion"]
    schema = op["requestBody"]["content"]["application/json"]["schema"]
    if response.status_code == 200:  # what was answered is a request of the contract
        Draft202012Validator(
            {"$ref": "urn:techvault:openapi" + schema["$ref"]},
            registry=saver.contract.registry,
            format_checker=FormatChecker(),
        ).validate(body)
    return response


def items(saver: Saver, text: str, headers: dict[str, str] | None = None) -> list[dict[str, Any]]:
    response = preview(saver, {"input_text": text, "source_kind": "manual", "client": "web"}, headers)
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = saver.contract.check("previewIngestion", response)["items"]
    return found


def written(saver: Saver) -> tuple[int, ...]:
    """Ingestions, items, jobs, resources and aliases of this workspace."""
    ws = saver.account.workspace_id
    return tuple(
        saver.rows(f"SELECT count(*) FROM {table} WHERE workspace_id = %s", ws)[0][0]  # noqa: S608
        for table in ("ingestions", "ingestion_items", "jobs", "resources", "resource_aliases")
    )


def resource_of(saver: Saver, link: str) -> tuple[str, str, str]:
    """The id, type and title of the resource a link's save made."""
    ((made, kind, title),) = saver.rows(
        "SELECT id::text, type, title FROM resources WHERE workspace_id = %s AND original_url = %s",
        saver.account.workspace_id,
        link,
    )
    return made, kind, title


def test_each_item_is_new_existing_or_repeated_in_the_save_s_order_and_the_save_agrees(
    saver: Saver, run_saves: Callable[[], None]
) -> None:
    saver.save(f"{REPO}\n{TRASHED}")
    run_saves()
    repo, trashed = resource_of(saver, REPO), resource_of(saver, TRASHED)
    saver.rows(  # in the trash: a save merges into it all the same, and brings it back
        "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s RETURNING id", trashed[0]
    )
    text = "\n".join(
        [f"看看 {FRESH}", "https://github.com/XXX/xxx.git", FRESH, TRASHED, REPO, NO_IDENTITY, NO_IDENTITY]
    )
    before = written(saver)
    found = items(saver, text)
    assert written(saver) == before  # nothing written, queued or claimed
    assert [(item["status"], item["resource_id"]) for item in found] == [
        ("new", None),
        ("existing", repo[0]),  # the repository's identity: its owner and name lower-cased, without .git
        ("repeated", None),  # an earlier item has its identity, and no resource does yet
        ("existing", trashed[0]),
        ("repeated", repo[0]),  # an earlier item has it, and so does a resource: the one the save merges into
        ("new", None),  # no identity: one of its own each time
        ("new", None),
    ]
    assert [(item["resource_type"], item["resource_subtype"], item["title"]) for item in found] == [
        ("article", None, FRESH),  # the worker's own, before a resource is made (ADR-037)
        (repo[1], None, repo[2]),  # the resource's own
        ("article", None, FRESH),
        (trashed[1], None, trashed[2]),
        (repo[1], None, repo[2]),
        ("website", "bookmark", NO_IDENTITY),  # a site's home page (classify_url)
        ("website", "bookmark", NO_IDENTITY),
    ]
    # the save: what the preview called new is made, existing merged into that resource, repeated into the earlier one
    receipt = saver.save(text)
    run_saves()
    saved = saver.status(receipt["ingestion_id"])["items"]
    assert [item["status"] for item in saved] == [
        "processing", "duplicate", "duplicate", "duplicate", "duplicate", "succeeded", "succeeded"
    ]  # fmt: skip
    assert saved[0]["resource_id"] is not None  # made: an article, its page still to be fetched (ADR-050)
    assert [saved[i]["resource_id"] for i in (1, 3, 4)] == [repo[0], trashed[0], repo[0]]
    assert saved[2]["resource_id"] == saved[0]["resource_id"]
    assert saved[5]["resource_id"] != saved[6]["resource_id"]


def test_an_existing_item_has_its_resource_s_type_not_the_one_a_save_would_give_it_now(
    saver: Saver, run_saves: Callable[[], None]
) -> None:
    saver.save(FRESH, options={"fetch_content": False})  # kept as its link: a bookmark, not the article it reads as
    run_saves()
    made, kind, title = resource_of(saver, FRESH)
    (item,) = items(saver, FRESH)
    assert (item["status"], item["resource_id"], item["resource_type"], item["resource_subtype"], item["title"]) == (
        "existing", made, "website", "bookmark", title
    )  # fmt: skip
    assert kind == "website"


def test_text_without_a_link_and_a_link_only_save_are_previewed_as_the_worker_would_make_them(saver: Saver) -> None:
    (note,) = items(saver, "第一行的想法\n第二行")
    assert note == {
        "status": "new", "resource_id": None, "resource_type": "note", "resource_subtype": "snippet",
        "title": "第一行的想法",
    }  # fmt: skip
    response = preview(saver, {"input_text": FRESH, "source_kind": "manual", "options": {"fetch_content": False}})
    (link,) = saver.contract.check("previewIngestion", response)["items"]
    assert (link["status"], link["resource_type"], link["resource_subtype"]) == ("new", "website", "bookmark")


@pytest.mark.parametrize(
    "body",
    [
        {"input_text": PEM, "source_kind": "manual"},  # a plaintext secret
        {"input_text": " ".join(f"https://e.org/{i}" for i in range(201)), "source_kind": "api"},  # 201 links
        {"asset_ids": [str(uuid.uuid4())], "source_kind": "manual"},  # a file that is not the workspace's upload
        {"input_text": REPO, "source_kind": "manual", "hints": {"type_hint": "note", "subtype": "bookmark"}},
        {"source_kind": "manual"},  # nothing to save
        {"input_text": "x", "source_kind": "manual", "generated_content": {"title": "t", "markdown": "m"}},
        {
            "source_kind": "ai_generated",
            "generated_content": {
                "title": "t",
                "markdown": "m",
                "producer": "p",
                "source_resource_ids": [str(uuid.uuid4())],
            },
        },
    ],
    ids=["secret", "201-links", "assets", "subtype", "nothing", "generated-not-allowed", "cites-unknown"],
)
def test_what_the_save_refuses_the_preview_refuses_alike_and_nothing_is_written(
    saver: Saver, body: dict[str, Any]
) -> None:
    previewed, saved = preview(saver, body), saver.post(body)
    assert previewed.status_code == saved.status_code == 422, (previewed.text, saved.text)
    first = saver.contract.check("previewIngestion", previewed)["error"]
    second = saver.contract.check("createIngestion", saved)["error"]
    assert (first["code"], first["details"]) == (second["code"], second["details"])
    assert written(saver) == (0, 0, 0, 0, 0)


def test_too_many_links_name_their_limit(saver: Saver) -> None:
    body = {"input_text": " ".join(f"https://e.org/{i}" for i in range(201)), "source_kind": "manual"}
    for response, operation in ((preview(saver, body), "previewIngestion"), (saver.post(body), "createIngestion")):
        details = saver.contract.check(operation, response)["error"]["details"]
        assert details == {"fields": ["body.input_text"], "limit": "batch_max_items"}  # contracts/enums.json
    exactly = {"input_text": " ".join(f"https://e.org/{i}" for i in range(200)), "source_kind": "manual"}
    response = preview(saver, exactly)
    assert len(saver.contract.check("previewIngestion", response)["items"]) == 200


def test_a_request_body_over_2_mib_is_refused_by_its_bytes(saver: Saver) -> None:
    body = json.dumps({"input_text": "字" * 800_000, "source_kind": "manual"}, ensure_ascii=False).encode()
    headers = writes(saver.csrf) | {"Content-Type": "application/json"}
    for content in (body, iter([body[:1000], body[1000:]])):  # with a Content-Length, and in chunks without one
        response = saver.page.post(PREVIEW, content=content, headers=headers)
        assert response.status_code == 413
        assert saver.contract.check("previewIngestion", response)["error"]["code"] == "payload_too_large"


def test_generated_content_is_one_new_article_titled_by_its_title(saver: Saver) -> None:
    content = {
        "title": "内存设计笔记",
        "markdown": "# 内存\n\nhttps://e.org/x",
        "producer": "p",
        "source_resource_ids": [],
    }
    response = preview(saver, {"source_kind": "ai_generated", "generated_content": content})
    (item,) = saver.contract.check("previewIngestion", response)["items"]
    assert item == {
        "status": "new", "resource_id": None, "resource_type": "article", "resource_subtype": None,
        "title": "内存设计笔记",
    }  # fmt: skip


def test_another_workspace_s_resource_is_not_existing(
    saver: Saver, live_app: FastAPI, make_account: Callable[..., Account], run_saves: Callable[[], None]
) -> None:
    other = Saver(
        page := browser(live_app), sign_in(page, account := make_account()), account, saver.db, saver.contract
    )
    other.save(REPO)
    run_saves()
    assert [item["status"] for item in items(saver, REPO)] == ["new"]
    assert [item["status"] for item in items(other, REPO)] == ["existing"]


def token(saver: Saver, *scopes: str) -> dict[str, str]:
    issued = saver.page.post(
        "/api/v1/tokens",
        json={"name": "cli", "scopes": [*scopes], "expires_at": "2099-01-01T00:00:00Z"},
        headers=writes(saver.csrf),
    )
    assert issued.status_code == 201, issued.text
    return bearer(issued.json()["token"])


def test_a_token_gets_the_states_without_titles_and_needs_ingest_write(
    saver: Saver, live_app: FastAPI, run_saves: Callable[[], None]
) -> None:
    saver.save(REPO)
    run_saves()
    client = TestClient(live_app)
    body = json.dumps({"input_text": f"私人的备注 {REPO} {FRESH}", "source_kind": "api"})
    json_type = {"Content-Type": "application/json"}
    response = client.post(PREVIEW, content=body, headers=token(saver, "ingest:write") | json_type)
    assert response.status_code == 200, response.text
    found = saver.contract.check("previewIngestion", response)["items"]
    assert [(item["status"], item["resource_type"], item["title"]) for item in found] == [
        ("existing", "project", None),
        ("new", "article", None),
    ]
    assert "私人" not in response.text
    refused = client.post(PREVIEW, content=body, headers=token(saver, "jobs:read", "resource:read") | json_type)
    assert refused.status_code == 403
    assert saver.contract.check("previewIngestion", refused)["error"]["code"] == "insufficient_scope"


def test_each_item_s_link_is_as_written_for_a_browser_session_only(
    saver: Saver, live_app: FastAPI, run_saves: Callable[[], None]
) -> None:
    links = ["https://A.example.org/x?q=1#top", "git@github.com:xxx/yyy.git", NO_IDENTITY]
    receipt = saver.save(f"看看 {links[0]}，还有 {links[1]} 与 {links[2]}")
    text = saver.save("没有链接的一段话")
    for when in ("before", "after"):
        if when == "after":
            run_saves()
        assert [item["link"] for item in saver.status(receipt["ingestion_id"])["items"]] == links, when
        assert [item["link"] for item in saver.status(text["ingestion_id"])["items"]] == [None], when
    response = TestClient(live_app).get(
        f"/api/v1/ingestions/{receipt['ingestion_id']}", headers=token(saver, "jobs:read")
    )
    assert [item["link"] for item in saver.contract.check("getIngestion", response)["items"]] == [None, None, None]
