"""A resource's content versions, listed and made current again (T027 slice 2, ADR-078 point 4) against the live
database: its validated versions newest first; one of them made current under If-Match, with its annotations moved to
it; only in the caller's workspace; and after the resource's row, as every writer of its current version."""

import copy
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

import httpx2 as httpx
from conftest import Contract, bearer, writes
from test_annotations_api import anchor, article, block_of, create, inserted, listed, other, paragraph
from test_cancel_retry_api import behind, code, end
from test_content_api import made
from test_fetch_job import alone, config, dns, engine, saver, site, sites
from test_generated_content_api import Agent
from test_ingestions_api import Saver
from test_markdown_job import agent, run

__all__ = ["agent", "alone", "article", "config", "dns", "engine", "other", "run", "saver", "site", "sites"]  # fixtures


def versions(saver: Saver, resource: Any) -> httpx.Response:
    return saver.page.get(f"/api/v1/resources/{resource}/versions")


def activate(saver: Saver, resource: Any, version: Any, revision: int | str) -> httpx.Response:
    return saver.page.post(
        f"/api/v1/resources/{resource}/versions/{version}/activate",
        headers=writes(saver.csrf) | {"If-Match": f'"{revision}"'},
    )


def revision_of(saver: Saver, resource: Any) -> int:
    ((revision,),) = saver.rows("SELECT revision FROM resources WHERE id = %s", resource)
    return int(revision)


def test_its_validated_versions_are_listed_newest_first(
    saver: Saver, other: Saver, article: tuple[Any, dict[str, Any], Any], contract: Contract
) -> None:
    resource, document, current = article
    inserted(saver, resource, document, "candidate")  # not a body of the resource's: not listed
    inserted(saver, resource, document, "rejected")
    newer = inserted(saver, resource, document)
    listing = versions(saver, resource)
    assert listing.status_code == 200, listing.text
    assert listing.headers["cache-control"] == "private, no-store"
    shown = contract.check("listContentVersions", listing)["items"]
    kept = {
        str(id_): (at, parser, content_hash)
        for id_, at, parser, content_hash in saver.rows(
            "SELECT id, created_at, parser_version, content_hash FROM content_versions WHERE resource_id = %s",
            resource,
        )
    }
    assert [(item["id"], item["is_current"]) for item in shown] == [(str(newer), False), (str(current), True)]
    for item in shown:
        assert (datetime.fromisoformat(item["created_at"]), item["parser_version"], item["content_hash"]) == kept[
            item["id"]
        ]
    assert code(versions(other, resource)) == (404, "not_found")
    assert code(versions(saver, uuid.uuid4())) == (404, "not_found")


def test_a_version_made_current_again_under_if_match(
    saver: Saver, other: Saver, agent: Agent, run: Callable[..., None], article: tuple[Any, dict[str, Any], Any],
    contract: Contract,
) -> None:  # fmt: skip
    resource, document, current = article
    older = inserted(saver, resource, document)
    revision = revision_of(saver, resource)
    assert code(activate(saver, resource, older, revision + 1)) == (412, "precondition_failed")
    missing = saver.page.post(f"/api/v1/resources/{resource}/versions/{older}/activate", headers=writes(saver.csrf))
    assert code(missing) == (422, "invalid_request")  # If-Match is required
    candidate = inserted(saver, resource, document, "candidate")
    assert code(activate(saver, resource, candidate, revision)) == (409, "invalid_state")
    theirs, _ = made(agent, run)
    ((their_version,),) = saver.rows("SELECT current_version_id FROM resources WHERE id = %s", theirs)
    assert code(activate(saver, resource, their_version, revision)) == (404, "not_found")
    assert code(activate(saver, resource, uuid.uuid4(), revision)) == (404, "not_found")
    assert code(activate(saver, uuid.uuid4(), older, revision)) == (404, "not_found")
    assert code(activate(other, resource, older, revision)) == (404, "not_found")
    assert revision_of(saver, resource) == revision  # nothing written

    done = activate(saver, resource, older, revision)
    assert done.status_code == 200, done.text
    assert done.headers["cache-control"] == "private, no-store"
    body = contract.check("activateContentVersion", done)
    assert (body["id"], body["current_version_id"], body["revision"]) == (str(resource), str(older), revision + 1)
    assert saver.page.get(f"/api/v1/resources/{resource}").json() == body  # as getResource answers it
    assert [item["id"] for item in versions(saver, resource).json()["items"] if item["is_current"]] == [str(older)]
    again = activate(saver, resource, older, revision + 1)  # current already: nothing written
    assert (again.status_code, again.json()["revision"]) == (200, revision + 1)
    assert code(activate(saver, resource, current, revision)) == (412, "precondition_failed")  # it read the old one


def test_its_annotations_follow_the_version_made_current(
    saver: Saver, article: tuple[Any, dict[str, Any], Any]
) -> None:
    resource, document, current = article
    first = block_of(document, "先用 HNSW 建索引，再查询。")
    found = create(saver, resource, anchor(current, first, "建索引", "先用 HNSW ")).json()
    lost = create(saver, resource, anchor(current, first, "再查询")).json()
    revised = copy.deepcopy(document)
    revised["blocks"] = [paragraph("b_new", "改过的：先用 HNSW 建索引。")]
    newer = inserted(saver, resource, revised)
    assert activate(saver, resource, newer, revision_of(saver, resource)).status_code == 200
    rows = {item["id"]: item for item in listed(saver, resource).json()["items"]}
    assert (rows[found["id"]]["anchor"]["version_id"], rows[found["id"]]["anchor_state"]) == (str(newer), "relocated")
    assert (rows[lost["id"]]["anchor"]["version_id"], rows[lost["id"]]["anchor_state"]) == (
        str(current),
        "needs_action",
    )
    assert activate(saver, resource, current, revision_of(saver, resource)).status_code == 200  # restored
    rows = {item["id"]: item for item in listed(saver, resource).json()["items"]}
    assert (rows[lost["id"]]["anchor"]["version_id"], rows[lost["id"]]["anchor_state"]) == (str(current), "exact")
    assert (rows[found["id"]]["anchor"]["version_id"], rows[found["id"]]["anchor_state"]) == (
        str(current),
        "relocated",
    )


def test_a_token_lists_them_with_resource_read_and_makes_one_current_with_resource_write(
    saver: Saver, agent: Agent, article: tuple[Any, dict[str, Any], Any]
) -> None:
    resource, document, _ = article
    older = inserted(saver, resource, document)

    def token(scopes: list[str]) -> dict[str, str]:
        issued = saver.page.post(
            "/api/v1/tokens",
            json={"name": "versions", "scopes": scopes, "expires_at": "2099-01-01T00:00:00Z"},
            headers=writes(saver.csrf),
        )
        assert issued.status_code == 201, issued.text
        return bearer(issued.json()["token"])

    reader, writer = token(["resource:read"]), token(["resource:write"])
    path = f"/api/v1/resources/{resource}"
    revision = {"If-Match": str(revision_of(saver, resource))}
    assert code(agent.client.get(f"{path}/versions", headers=writer)) == (403, "insufficient_scope")
    assert len(agent.client.get(f"{path}/versions", headers=reader).json()["items"]) == 2
    activated = f"{path}/versions/{older}/activate"
    assert code(agent.client.post(activated, headers=reader | revision)) == (403, "insufficient_scope")
    assert agent.client.post(activated, headers=writer | revision).status_code == 200


def test_an_activation_waits_for_the_resource_s_row_and_reads_it_after(
    saver: Saver, article: tuple[Any, dict[str, Any], Any]
) -> None:
    """A stage makes another version current meanwhile (the resource's revision one more): the activation, which
    named the revision before, waits for it and is refused 412."""
    resource, document, current = article
    older = inserted(saver, resource, document)
    revision = revision_of(saver, resource)
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("UPDATE resources SET revision = revision + 1 WHERE id = %s", (resource,))
        asked = behind(saver, holder, lambda: activate(saver, resource, older, revision))
        holder.commit()
    assert code(asked.finish()) == (412, "precondition_failed")
    assert saver.rows("SELECT current_version_id, revision FROM resources WHERE id = %s", resource) == [
        (current, revision + 1)
    ]


def test_a_caller_signed_out_while_its_activation_waited_writes_nothing(
    saver: Saver, article: tuple[Any, dict[str, Any], Any]
) -> None:
    resource, document, current = article
    older = inserted(saver, resource, document)
    revision = revision_of(saver, resource)
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (resource,))
        asked = behind(saver, holder, lambda: activate(saver, resource, older, revision))
        end(saver, "session")
        holder.commit()
    assert code(asked.finish()) == (401, "unauthenticated")
    assert saver.rows("SELECT current_version_id, revision FROM resources WHERE id = %s", resource) == [
        (current, revision)
    ]
