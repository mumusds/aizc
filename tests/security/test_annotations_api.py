"""Highlights and notes (T027 slice 1, ADR-078) against the live database: made on a quote of the current version with
its words around it, listed, changed and removed under If-Match; only in the caller's workspace; and moved to a new
current version where each is placed for sure (app.annotating.relocate), or left waiting for its user."""

import copy
import json
import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Account, Contract, LiveDatabase, bearer, browser, sign_in, writes
from fastapi import FastAPI
from sqlalchemy import Engine, text
from test_cancel_retry_api import Background, behind, blockers, code, end, waiting
from test_content_api import made
from test_fetch_job import alone, config, dns, engine, saver, site, sites
from test_generated_content_api import Agent
from test_ingestions_api import Saver
from test_markdown_job import admin, agent, run

from app import annotating
from app.db import WORKSPACE_SETTING

__all__ = ["agent", "alone", "config", "dns", "engine", "run", "saver", "site", "sites"]  # fixtures

MARKDOWN = """# 向量检索

先用 HNSW 建索引，再查询。

再用 HNSW 查询，结果更快。

| 名 | 值 |
| --- | --- |
| HNSW | 图 |

```python
index = hnsw.build()
```
"""


def block_of(document: dict[str, Any], body: str) -> str:
    """The id of the anchored block whose text is `body`."""
    (found,) = [id_ for id_, text_ in annotating.texts(document).items() if text_ == body]
    return found


def table_of(document: dict[str, Any]) -> str:
    (found,) = [block["id"] for block in document["blocks"] if block["type"] == "table"]
    return str(found)


def anchor(version: Any, block: str, quote: str, prefix: str = "", suffix: str = "", **more: Any) -> dict[str, Any]:
    return {"version_id": str(version), "block_id": block, "quote": quote, "prefix": prefix, "suffix": suffix,
            "note": "", **more}  # fmt: skip


def create(saver: Saver, resource: Any, body: dict[str, Any]) -> httpx.Response:
    return saver.page.post(f"/api/v1/resources/{resource}/annotations", json=body, headers=writes(saver.csrf))


def update(saver: Saver, annotation: str, body: dict[str, Any], revision: int | str) -> httpx.Response:
    return saver.page.patch(
        f"/api/v1/annotations/{annotation}", json=body, headers=writes(saver.csrf) | {"If-Match": f'"{revision}"'}
    )


def remove(saver: Saver, annotation: str, revision: int | str) -> httpx.Response:
    return saver.page.delete(
        f"/api/v1/annotations/{annotation}", headers=writes(saver.csrf) | {"If-Match": f'"{revision}"'}
    )


def listed(saver: Saver, resource: Any) -> httpx.Response:
    return saver.page.get(f"/api/v1/resources/{resource}/annotations")


def inserted(saver: Saver, resource: Any, document: dict[str, Any], status: str = "validated") -> Any:
    """Another version of the resource, not made current."""
    with saver.db.admin() as su:
        row = su.execute(
            """INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                            parser_version, pipeline_version, status, author_kind)
               SELECT workspace_id, id, %s::jsonb, md5(random()::text) || md5(random()::text),
                      md5(random()::text) || md5(random()::text), 'edit/1', 'user/1', %s, 'user'
               FROM resources WHERE id = %s RETURNING id""",
            (json.dumps(document, ensure_ascii=False), status, resource),
        ).fetchone()
    assert row is not None
    return row[0]


@pytest.fixture
def article(agent: Agent, run: Callable[..., None]) -> tuple[Any, dict[str, Any], Any]:
    """A generated article: its id, its first version's document and that version's id (its current one)."""
    resource, document = made(agent, run, markdown=MARKDOWN)
    ((current,),) = agent.saver.rows("SELECT current_version_id FROM resources WHERE id = %s", resource)
    return resource, document, current


@pytest.fixture
def other(live_app: FastAPI, live_db: LiveDatabase, make_account: Callable[..., Account], contract: Contract) -> Saver:
    account = make_account()
    page = browser(live_app)
    return Saver(page, sign_in(page, account), account, live_db, contract)


def test_made_on_the_current_version_listed_changed_and_removed(
    saver: Saver, article: tuple[Any, dict[str, Any], Any], contract: Contract
) -> None:
    resource, document, current = article
    paragraph = block_of(document, "先用 HNSW 建索引，再查询。")
    body = anchor(current, paragraph, "HNSW", "先用 ", " 建索引", note="图索引", color="green")
    made_ = create(saver, resource, body)
    assert made_.status_code == 201, made_.text
    assert made_.headers["cache-control"] == "private, no-store"
    shown = contract.check("createAnnotation", made_)
    assert shown["anchor"] == body and shown["anchor_state"] == "exact" and shown["revision"] == 1
    assert shown["resource_id"] == str(resource)
    in_code = create(saver, resource, anchor(current, block_of(document, "index = hnsw.build()"), "hnsw", "index = "))
    assert in_code.status_code == 201, in_code.text  # code is anchored on its raw code, as the reader shows it

    every = listed(saver, resource)
    assert every.headers["cache-control"] == "private, no-store"
    assert [item["id"] for item in contract.check("listAnnotations", every)["items"]] == [
        shown["id"],
        in_code.json()["id"],
    ]  # in the order they were made

    noted = update(saver, shown["id"], body | {"note": "改过的", "color": "pink"}, 1)
    assert noted.status_code == 200, noted.text
    assert noted.headers["cache-control"] == "private, no-store"
    changed = contract.check("updateAnnotation", noted)
    assert (changed["anchor"]["note"], changed["anchor"]["color"], changed["revision"]) == ("改过的", "pink", 2)
    assert changed["anchor_state"] == "exact"
    assert code(update(saver, shown["id"], body, 1)) == (412, "precondition_failed")  # it read revision 1

    assert code(remove(saver, shown["id"], 1)) == (412, "precondition_failed")
    gone = remove(saver, shown["id"], 2)
    assert gone.status_code == 200 and contract.check("deleteAnnotation", gone) == {"ok": True}
    assert [item["id"] for item in listed(saver, resource).json()["items"]] == [in_code.json()["id"]]
    assert code(remove(saver, shown["id"], 2)) == (404, "not_found")


def test_a_new_anchor_must_be_on_the_current_version_in_a_block_that_holds_it(
    saver: Saver, agent: Agent, run: Callable[..., None], article: tuple[Any, dict[str, Any], Any]
) -> None:
    resource, document, current = article
    paragraph = block_of(document, "先用 HNSW 建索引，再查询。")
    older = inserted(saver, resource, document, "candidate")
    assert code(create(saver, resource, anchor(older, paragraph, "HNSW"))) == (409, "invalid_state")
    assert code(create(saver, resource, anchor(uuid.uuid4(), paragraph, "HNSW"))) == (404, "not_found")
    assert code(create(saver, uuid.uuid4(), anchor(current, paragraph, "HNSW"))) == (404, "not_found")
    another, _ = made(agent, run, markdown=MARKDOWN)  # the same text, another article: its version is not this one's
    ((theirs,),) = saver.rows("SELECT current_version_id FROM resources WHERE id = %s", another)
    assert code(create(saver, resource, anchor(theirs, paragraph, "HNSW"))) == (404, "not_found")

    def refused(body: dict[str, Any]) -> list[str]:
        response = create(saver, resource, body)
        assert response.status_code == 422, response.text
        return list(response.json()["error"]["details"]["fields"])

    anchor_fields = ["body.quote", "body.prefix", "body.suffix"]
    assert refused(anchor(current, "b_none", "HNSW")) == ["body.block_id"]
    assert refused(anchor(current, table_of(document), "HNSW")) == ["body.block_id"]  # a table is not anchored
    assert refused(anchor(current, paragraph, "没有的词")) == anchor_fields
    assert refused(anchor(current, paragraph, "HNSW", "再用 ")) == anchor_fields  # not the words before it here
    assert refused(anchor(current, paragraph, "HNSW", "", " 查询")) == anchor_fields
    assert refused(anchor(current, paragraph, "")) == anchor_fields
    assert refused(anchor(current, paragraph, "HNSW", note="a\x00b")) == ["body.note"]
    assert listed(saver, resource).json() == {"items": []}


def test_an_anchor_written_again_is_checked_as_a_new_one_and_is_exact(
    saver: Saver, article: tuple[Any, dict[str, Any], Any]
) -> None:
    resource, document, current = article
    first = block_of(document, "先用 HNSW 建索引，再查询。")
    second = block_of(document, "再用 HNSW 查询，结果更快。")
    made_ = create(saver, resource, anchor(current, first, "HNSW", "先用 ")).json()
    admin(saver, "UPDATE annotations SET anchor_state = 'needs_action' WHERE id = %s", made_["id"])
    kept = update(saver, made_["id"], anchor(current, first, "HNSW", "先用 ", note="只改批注"), 1).json()
    assert kept["anchor_state"] == "needs_action"  # the same anchor keeps its state
    nul = update(saver, made_["id"], anchor(current, first, "HNSW", "先用 ", note="a\x00b"), 2)
    assert (code(nul), nul.json()["error"]["details"]["fields"]) == ((422, "invalid_request"), ["body.note"])
    assert code(update(saver, made_["id"], anchor(current, second, "没有的词"), 2)) == (422, "invalid_request")
    # Any part of the anchor written anew is a new anchor: each time it waits again (set here), and is exact after.
    for revision, body in enumerate(
        (
            anchor(current, first, "HNSW", "先用 ", " 建索引"),  # the words after it alone
            anchor(current, first, "HNSW", "用 ", " 建索引"),  # the words before it alone
            anchor(current, second, "HNSW", "再用 ", " 查询"),  # another block
        ),
        start=2,
    ):
        again = update(saver, made_["id"], body, revision)
        assert again.status_code == 200, again.text
        assert (again.json()["anchor"], again.json()["anchor_state"], again.json()["revision"]) == (
            body | {"color": "yellow"},
            "exact",
            revision + 1,
        )
        admin(saver, "UPDATE annotations SET anchor_state = 'needs_action' WHERE id = %s", made_["id"])
    older = inserted(saver, resource, document, "candidate")  # the same blocks, another version: not the current one
    admin(saver, "UPDATE annotations SET version_id = %s WHERE id = %s", older, made_["id"])
    back = update(saver, made_["id"], anchor(current, second, "HNSW", "再用 ", " 查询"), 5).json()
    assert (back["anchor"]["version_id"], back["anchor_state"], back["revision"]) == (str(current), "exact", 6)
    missing = saver.page.patch(
        f"/api/v1/annotations/{made_['id']}", json=anchor(current, second, "HNSW"), headers=writes(saver.csrf)
    )
    assert code(missing) == (422, "invalid_request")  # If-Match is required
    assert code(update(saver, str(uuid.uuid4()), anchor(current, second, "HNSW"), 1)) == (404, "not_found")


def test_another_workspace_neither_sees_nor_writes_them(
    saver: Saver, other: Saver, article: tuple[Any, dict[str, Any], Any]
) -> None:
    resource, document, current = article
    body = anchor(current, block_of(document, "先用 HNSW 建索引，再查询。"), "HNSW")
    made_ = create(saver, resource, body).json()
    assert code(listed(other, resource)) == (404, "not_found")
    assert code(create(other, resource, body)) == (404, "not_found")
    assert code(update(other, made_["id"], body | {"note": "别人的"}, 1)) == (404, "not_found")
    assert code(remove(other, made_["id"], 1)) == (404, "not_found")
    assert [item["anchor"]["note"] for item in listed(saver, resource).json()["items"]] == [""]


def test_a_token_reads_them_with_resource_read_and_writes_them_with_resource_write(
    saver: Saver, agent: Agent, article: tuple[Any, dict[str, Any], Any]
) -> None:
    resource, document, current = article
    body = anchor(current, block_of(document, "先用 HNSW 建索引，再查询。"), "HNSW")

    def token(scopes: list[str]) -> dict[str, str]:
        issued = saver.page.post(
            "/api/v1/tokens",
            json={"name": "annotator", "scopes": scopes, "expires_at": "2099-01-01T00:00:00Z"},
            headers=writes(saver.csrf),
        )
        assert issued.status_code == 201, issued.text
        return bearer(issued.json()["token"])

    path = f"/api/v1/resources/{resource}/annotations"
    reader, writer = token(["resource:read"]), token(["resource:write"])
    assert code(agent.client.post(path, json=body, headers=reader)) == (403, "insufficient_scope")
    assert agent.client.post(path, json=body, headers=writer).status_code == 201
    assert len(agent.client.get(path, headers=reader).json()["items"]) == 1
    assert code(agent.client.get(path, headers=writer)) == (403, "insufficient_scope")


def made_current(saver: Saver, engine: Engine, resource: Any, document: dict[str, Any]) -> Any:
    """A new version of the resource, made current with its annotations moved to it, as a pipeline stage does."""
    return to_current(saver, engine, resource, inserted(saver, resource, document))


def to_current(saver: Saver, engine: Engine, resource: Any, version: Any) -> Any:
    ((ws,),) = saver.rows("SELECT workspace_id FROM resources WHERE id = %s", resource)
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})
        conn.execute(
            text("UPDATE resources SET current_version_id = :v WHERE workspace_id = :ws AND id = :r"),
            {"v": version, "ws": ws, "r": resource},
        )
        annotating.relocate(conn, ws, resource, version)
    return version


def paragraph(id_: str, body: str) -> dict[str, Any]:
    return {"id": id_, "type": "paragraph", "text": body, "attrs": {}, "children": [],
            "origin": {"locator": "body"}, "content_hash": "0" * 64}  # fmt: skip


def test_a_new_current_version_takes_each_annotation_placed_for_sure_and_leaves_the_rest_waiting(
    saver: Saver, engine: Engine, article: tuple[Any, dict[str, Any], Any]
) -> None:
    resource, document, current = article
    first = block_of(document, "先用 HNSW 建索引，再查询。")
    second = block_of(document, "再用 HNSW 查询，结果更快。")
    made_ = {
        name: create(saver, resource, anchor(current, block, quote, prefix, suffix)).json()
        for name, block, quote, prefix, suffix in (
            ("once", first, "建索引", "先用 HNSW ", "，再查询。"),
            ("told apart", second, "HNSW", "再用 ", " 查询"),
            ("not told apart", first, "查询", "，再", "。"),
            ("gone", second, "结果更快", "查询，", "。"),
        )
    }
    revised = copy.deepcopy(document)
    revised["blocks"] = [
        paragraph("b_new_1", "导语：先用 HNSW 建索引，再查询。"),
        paragraph("b_new_2", "再用 HNSW 查询。"),
        paragraph("b_new_3", "另一处，再查询。"),
        paragraph("b_new_4", "最后用 HNSW 查询。"),
    ]
    newer = made_current(saver, engine, resource, revised)
    rows = {item["id"]: item for item in listed(saver, resource).json()["items"]}

    def state(name: str) -> tuple[Any, ...]:
        item = rows[made_[name]["id"]]
        return item["anchor"]["version_id"], item["anchor"]["block_id"], item["anchor_state"], item["revision"]

    assert state("once") == (str(newer), "b_new_1", "relocated", 2)
    assert (rows[made_["once"]["id"]]["anchor"]["prefix"], rows[made_["once"]["id"]]["anchor"]["suffix"]) == (
        "导语：先用 HNSW ",
        "，再查询。",
    )  # its words around it read anew
    assert state("told apart") == (str(newer), "b_new_2", "relocated", 2)  # its words before it tell 3 apart
    assert state("not told apart") == (str(current), first, "needs_action", 2)  # 2 places end in "，再查询。"
    assert state("gone") == (str(current), second, "needs_action", 2)

    to_current(saver, engine, resource, newer)  # made current again: nothing moves, nothing is written
    assert {item["id"]: item["revision"] for item in listed(saver, resource).json()["items"]} == {
        id_: item["revision"] for id_, item in rows.items()
    }

    to_current(saver, engine, resource, current)  # the first version restored
    back = {item["id"]: item for item in listed(saver, resource).json()["items"]}
    for name in ("not told apart", "gone"):  # their own version is the current one: exact again, where they were
        item = back[made_[name]["id"]]
        assert (item["anchor"]["version_id"], item["anchor_state"], item["revision"]) == (str(current), "exact", 3)
    item = back[made_["told apart"]["id"]]  # its words around it read in the second version (" 查询。") are not the
    assert (item["anchor"]["version_id"], item["anchor_state"]) == (str(newer), "needs_action")  # first's: it waits
    item = back[made_["once"]["id"]]  # moved back, placed for sure in the first version too
    assert (item["anchor"]["version_id"], item["anchor"]["block_id"], item["anchor_state"]) == (
        str(current),
        first,
        "relocated",
    )


def while_made_current(
    saver: Saver, engine: Engine, resource: Any, version: Any, request: Callable[[], httpx.Response]
) -> httpx.Response:
    """The request sent while another transaction makes `version` the resource's current one and moves its
    annotations: once it waits on that transaction (asserted), the annotations are moved and the transaction ends; the
    request's response."""
    ((ws,),) = saver.rows("SELECT workspace_id FROM resources WHERE id = %s", resource)
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})
        conn.execute(
            text("UPDATE resources SET current_version_id = :v WHERE workspace_id = :ws AND id = :r"),
            {"v": version, "ws": ws, "r": resource},
        )
        holder = conn.execute(text("SELECT pg_backend_pid()")).scalar_one()
        asked = Background(request)
        deadline = time.monotonic() + 10  # a bound for a request that never waits, not a timing being checked
        while not any(holder in blockers(saver, pid) for pid in waiting(saver)):
            assert time.monotonic() < deadline, "the request never waited for the version being made current"
            time.sleep(0.05)
        annotating.relocate(conn, ws, resource, version)
    response: httpx.Response = asked.finish()
    return response


def test_an_annotation_made_while_another_version_is_made_current_waits_and_is_refused(
    saver: Saver, engine: Engine, article: tuple[Any, dict[str, Any], Any]
) -> None:
    resource, document, current = article
    newer = inserted(saver, resource, document)
    body = anchor(current, block_of(document, "先用 HNSW 建索引，再查询。"), "HNSW")
    response = while_made_current(saver, engine, resource, newer, lambda: create(saver, resource, body))
    assert code(response) == (409, "invalid_state")  # its version is no longer the current one
    assert listed(saver, resource).json() == {"items": []}


def test_a_note_changed_while_another_version_is_made_current_waits_for_it_and_sees_what_it_did(
    saver: Saver, engine: Engine, article: tuple[Any, dict[str, Any], Any]
) -> None:
    resource, document, current = article
    body = anchor(current, block_of(document, "先用 HNSW 建索引，再查询。"), "HNSW", "先用 ")
    made_ = create(saver, resource, body).json()
    elsewhere = copy.deepcopy(document)
    elsewhere["blocks"] = [paragraph("b_other", "全换了的正文")]
    newer = inserted(saver, resource, elsewhere)
    # The resource is taken before the annotation (the order relocate takes them in): the change waits, the
    # annotation is moved or left waiting meanwhile (needs_action, revision 2), and the change then names an old one.
    response = while_made_current(
        saver, engine, resource, newer, lambda: update(saver, made_["id"], body | {"note": "改批注"}, 1)
    )
    assert code(response) == (412, "precondition_failed")
    (item,) = listed(saver, resource).json()["items"]
    assert (item["anchor_state"], item["revision"], item["anchor"]["note"]) == ("needs_action", 2, "")


@pytest.mark.parametrize("what", ["create", "update", "delete"])
def test_a_caller_signed_out_while_its_write_waited_for_a_lock_writes_nothing(
    saver: Saver, article: tuple[Any, dict[str, Any], Any], what: str
) -> None:
    """The write waits on a lock someone else holds (the resource's row for a create or an update, the annotation's
    for a delete), and its session is revoked meanwhile: once the lock is let go it is refused 401, and nothing
    changed."""
    resource, document, current = article
    body = anchor(current, block_of(document, "先用 HNSW 建索引，再查询。"), "HNSW")
    made_ = create(saver, resource, body).json()
    calls: dict[str, tuple[str, Any, Callable[[], httpx.Response]]] = {
        "create": ("resources", resource, lambda: create(saver, resource, body)),
        "update": ("resources", resource, lambda: update(saver, made_["id"], body | {"note": "改"}, 1)),
        "delete": ("annotations", made_["id"], lambda: remove(saver, made_["id"], 1)),
    }
    table, row, call = calls[what]
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute(f"SELECT 1 FROM {table} WHERE id = %s FOR UPDATE", (row,))  # noqa: S608  # a name above
        asked = behind(saver, holder, call)
        end(saver, "session")
        holder.commit()
    assert code(asked.finish()) == (401, "unauthenticated")
    assert saver.rows("SELECT id, note, revision FROM annotations WHERE resource_id = %s", resource) == [
        (uuid.UUID(made_["id"]), "", 1)
    ]
