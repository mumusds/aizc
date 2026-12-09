"""Generated content through createIngestion against the live database (R015, T015, ADR-039): an external program
with an ingest:write token saves Markdown as one ai_generated article; a read-only token is refused; the resources it
cites must be the workspace's own and no secret, checked once, by the request that wins the Idempotency-Key, after the
idempotency decision; the worker writes a derived_from relation to each cited resource still there, under a lock that
keeps a permanent deletion from failing it; an article that cites resources is explicitly disabled for every model."""

import base64
import functools
import json
import logging
import os
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any

import httpx2 as httpx
import pytest
from conftest import ROOT, Account, Contract, LiveDatabase, bearer, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text as sql
from test_ingestions_api import PATH, SEARCH, Saver

from app import idempotency, pipeline, worker
from app.api import ingestions
from app.api.ingestions import FETCH_KEY_ENDS, READ_STATUS
from app.db import create_db_engine, set_context
from app.errors import ApiError

TITLE = "内存设计笔记"
MARKDOWN = "# 内存设计\n\n整理自两篇收藏：分层缓存与写回。"
CITED = ["body.generated_content.source_resource_ids"]
# a key block that is no short input by its raw size (12 lines, about 750 characters); its lines are what must not
# come back in a response or a log, escaped or not
BODY = base64.b64encode(bytes(range(256)) * 2).decode()
KEY_LINES = [BODY[i : i + 64] for i in range(0, len(BODY), 64)]
PEM = "\n".join(["-----BEGIN PRIVATE KEY-----", *KEY_LINES, "-----END PRIVATE KEY-----"])
REFUSED = [
    example
    for example in json.loads((ROOT / "contracts/examples.json").read_text(encoding="utf-8"))
    if example["schema"] == "IngestionRequest" and "generated_content" in example["value"] and not example["valid"]
]


@pytest.fixture
def saver(live_app: FastAPI, live_db: LiveDatabase, make_account: Callable[..., Account], contract: Contract) -> Saver:
    account = make_account()
    page = browser(live_app)
    return Saver(page, sign_in(page, account), account, live_db, contract)


@pytest.fixture
def run_jobs(live_db: LiveDatabase) -> Iterator[Callable[[], None]]:
    """Runs the worker's pipeline handlers until no job is left to take."""
    engine = create_db_engine(live_db.app_url, pool_size=2)

    def run() -> None:
        while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
            pass

    yield run
    engine.dispose()


class Agent:
    """An external program holding an access token of the saver's account: no cookie, no CSRF token."""

    def __init__(self, saver: Saver, app: FastAPI, scopes: list[str]) -> None:
        issued = saver.page.post(
            "/api/v1/tokens",
            json={"name": "agent", "scopes": scopes, "expires_at": "2099-01-01T00:00:00Z"},
            headers=writes(saver.csrf),
        )
        assert issued.status_code == 201, issued.text
        self.saver, self.client, self.headers = saver, TestClient(app), bearer(issued.json()["token"])

    def post(self, body: dict[str, Any], key: str | None = None) -> httpx.Response:
        headers = self.headers | {"Idempotency-Key": key or str(uuid.uuid4()), "Content-Type": "application/json"}
        response = self.client.post(PATH, content=json.dumps(body), headers=headers)
        if response.status_code in (202, 409):
            self.saver.request_ok(response.request)
        return response

    def status(self, ingestion_id: str) -> dict[str, Any]:
        response = self.client.get(f"{PATH}/{ingestion_id}", headers=self.headers)
        assert response.status_code == 200, response.text
        found: dict[str, Any] = self.saver.contract.check("getIngestion", response)
        return found


def article(*sources: str, **fields: Any) -> dict[str, Any]:
    content = {"title": TITLE, "markdown": MARKDOWN, "producer": "configured-model", "source_resource_ids": [*sources]}
    return {"source_kind": "ai_generated", "client": "mcp", "generated_content": content, **fields}


def add_resource(
    saver: Saver, *, kind: str = "article", workspace: uuid.UUID | None = None, trashed: bool = False
) -> str:
    """A resource to cite, written as it stands (a secret is disabled for every model, as its CHECK wants)."""
    ((resource,),) = saver.rows(
        """INSERT INTO resources(workspace_id, type, title, source_kind, ai_policy, library_state, deleted_at)
           VALUES (%s, %s, '来源', 'manual', %s, %s, CASE WHEN %s THEN now() END) RETURNING id::text""",
        workspace or saver.account.workspace_id,
        kind,
        "disabled" if kind == "secret" else "remote_allowed",
        "deleted" if trashed else "saved",
        trashed,
    )
    return str(resource)


def accepted(saver: Saver, response: httpx.Response) -> dict[str, Any]:
    assert response.status_code == 202, response.text
    receipt: dict[str, Any] = saver.contract.check("createIngestion", response)
    return receipt


def refused(saver: Saver, response: httpx.Response, status: int = 422) -> dict[str, Any]:
    assert response.status_code == status, response.text
    error: dict[str, Any] = saver.contract.check("createIngestion", response)["error"]
    return error


def made(saver: Saver, ingestion_id: str) -> dict[str, Any]:
    """The ingestion's one item and what it made: the resource, its source record and the relations from it."""
    ((item_state, input_url, resource),) = saver.rows(
        "SELECT state, input_url, resource_id::text FROM ingestion_items WHERE ingestion_id = %s", ingestion_id
    )
    ((kind, subtype, title, source_kind, url, state, note, policy, later),) = saver.rows(
        """SELECT type, subtype, title, source_kind, original_url, processing_state, user_note, ai_policy,
                  read_later_at IS NOT NULL
           FROM resources WHERE id = %s""",
        resource,
    )
    return {
        "item": (item_state, input_url),
        "resource": resource,
        "row": (kind, subtype, title, source_kind, url, state),
        "note": note,
        "ai_policy": policy,
        "read_later": later,
        "sources": saver.rows(
            "SELECT raw_input, source_url, capture_method, ingestion_id::text FROM resource_sources"
            " WHERE resource_id = %s",
            resource,
        ),
        "relations": sorted(
            saver.rows(
                "SELECT target_resource_id::text, relation_type FROM relations WHERE source_resource_id = %s"
                " OR target_resource_id = %s",
                resource,
                resource,
            )
        ),
        "versions": saver.rows("SELECT count(*) FROM content_versions WHERE resource_id = %s", resource)[0][0],
    }


def payload(saver: Saver, ingestion_id: str) -> Any:
    return saver.rows("SELECT raw_payload->'generated_content' FROM ingestions WHERE id = %s", ingestion_id)[0][0]


def waiting(saver: Saver, *parts: str) -> int | None:
    """The pid of the session waiting on a lock while running a statement with every part in it (ten seconds)."""
    with saver.db.admin() as watch:
        for _ in range(200):
            row = watch.execute(
                "SELECT pid FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"
                " AND query LIKE ALL(%s::text[])",
                ([f"%{part}%" for part in parts],),
            ).fetchone()
            if row is not None:
                return int(row[0])
            time.sleep(0.05)
    return None


def blockers(saver: Saver, pid: int) -> list[int]:
    return [int(row[0]) for row in saver.rows("SELECT unnest(pg_blocking_pids(%s))", pid)]


class Background(threading.Thread):
    """A call in a thread of its own, whose exception the test sees when it joins."""

    def __init__(self, call: Callable[[], Any]) -> None:
        super().__init__(daemon=True)
        self.call = call
        self.error: BaseException | None = None
        self.result: Any = None
        self.start()

    def run(self) -> None:
        try:
            self.result = self.call()
        except BaseException as exc:  # re-raised in the test's own thread
            self.error = exc

    def finish(self, timeout: float = 30) -> Any:
        self.join(timeout)
        assert not self.is_alive(), "still running"
        if self.error is not None:
            raise self.error
        return self.result


# ---------------------------------------------------------------- what an ingest:write token saves


def test_an_ingest_write_token_saves_markdown_as_one_ai_generated_article(
    saver: Saver, live_app: FastAPI, run_jobs: Callable[[], None]
) -> None:
    first, second = add_resource(saver), add_resource(saver)
    agent = Agent(saver, live_app, ["ingest:write", "jobs:read"])
    body = article(
        first,
        second,
        input_text="整理自两篇收藏 https://a.example/x 与 https://github.com/acme/tool #随附",
        source_url="https://example.org/notes",
        hints={"type_hint": "article", "note": "给自己的备注", "tags": ["记忆"]},
        options={"read_later": True},
    )
    receipt = accepted(saver, agent.post(body))
    assert receipt["status"] == "accepted" and saver.counts() == (1, 1, 1)
    # one item and no link of its own, however many links the text has (ADR-039)
    assert saver.rows(
        "SELECT ordinal, input_url FROM ingestion_items WHERE ingestion_id = %s", receipt["ingestion_id"]
    ) == [(0, None)]
    # before the worker: an article titled by the generated title, the title for a browser session only (ADR-037)
    (shown,) = saver.status(receipt["ingestion_id"])["items"]
    assert (shown["status"], shown["resource_type"], shown["resource_subtype"], shown["title"]) == (
        "queued", "article", None, TITLE
    )  # fmt: skip
    assert shown["tags"] is None  # no resource yet (ADR-044)
    (theirs,) = agent.status(receipt["ingestion_id"])["items"]
    assert (theirs["resource_type"], theirs["resource_subtype"], theirs["title"], theirs["tags"]) == (
        "article", None, None, None
    )  # fmt: skip

    run_jobs()
    out = made(saver, receipt["ingestion_id"])
    assert out["item"] == ("succeeded", None)
    assert out["row"] == ("article", None, TITLE, "ai_generated", None, "partial")
    assert out["note"] == "给自己的备注" and out["read_later"]
    assert out["sources"] == [(body["input_text"], "https://example.org/notes", "mcp", receipt["ingestion_id"])]
    assert out["relations"] == sorted([(first, "derived_from"), (second, "derived_from")])
    assert out["ai_policy"] == "disabled"  # it cites resources: no model gets it until the user says so
    assert out["versions"] == 0  # its body version is T007's and T033's, from the original kept below
    assert saver.rows("SELECT type FROM jobs WHERE ingestion_id = %s", receipt["ingestion_id"]) == [
        (pipeline.INGEST,)
    ]  # no suggested tags for generated content, its input text or not (ADR-044 point 3)
    assert payload(saver, receipt["ingestion_id"]) == body["generated_content"]  # the Markdown as it came
    tags = saver.rows(
        """SELECT t.name, rt.assignment_source FROM resource_tags rt JOIN tags t ON t.id = rt.tag_id
           WHERE rt.resource_id = %s ORDER BY t.normalized_name COLLATE "C" """,
        out["resource"],
    )
    assert tags == [("记忆", "user"), ("随附", "user")]  # its text's #tags too, the user's as its request's (ADR-044)
    (after,) = saver.status(receipt["ingestion_id"])["items"]
    assert (after["status"], after["resource_id"], after["resource_type"], after["title"], after["tags"]) == (
        "succeeded", out["resource"], "article", TITLE, ["记忆", "随附"]
    )  # fmt: skip
    found = saver.page.post(SEARCH, json={"query": "整理自两篇收藏", "mode": "keyword"}, headers=writes(saver.csrf))
    assert [hit["resource_id"] for hit in found.json()["results"]] == [out["resource"]]  # by its raw input (T037)


def test_a_read_only_token_is_refused_and_leaves_nothing(saver: Saver, live_app: FastAPI) -> None:
    agent = Agent(saver, live_app, ["resource:read", "search:read", "jobs:read"])
    error = refused(saver, agent.post(article()), 403)
    assert error["code"] == "insufficient_scope" and saver.counts() == (0, 0, 0)


def test_omitted_options_and_their_defaults_written_out_are_one_body_for_a_key(saver: Saver) -> None:
    """ADR-039: omitting link_extract (fetch_content, archive_policy) and writing its default are the same body, so
    a retry that writes them out replays the first receipt."""
    first = accepted(saver, saver.post(article(), "defaults"))
    spelled = article(options={"link_extract": "none", "fetch_content": True, "archive_policy": "clean_and_raw"})
    assert accepted(saver, saver.post(spelled, "defaults")) == first
    assert saver.counts() == (1, 1, 1)


def test_the_status_reads_no_text_of_generated_content_and_the_worker_only_its_tags(
    saver: Saver, live_db: LiveDatabase, run_jobs: Callable[[], None]
) -> None:
    """Its title is its own and its note hints.note: the status read takes no input text (it may be 2 MiB, read on
    every poll), and no part of the payload once the article is made; the worker makes no item of its links (a source
    list may have more than any batch) and none of its text the note, its #tags only (ADR-044)."""
    text = "\n".join(f"来源 https://e.org/{i}" for i in range(250)) + "\n#清单"
    receipt = accepted(saver, saver.post(article(input_text=text, hints={"note": "备注"})))
    engine = create_db_engine(live_db.app_url, pool_size=1)

    def status_row() -> Any:
        with engine.begin() as conn:
            set_context(conn, workspace_id=saver.account.workspace_id, user_id=saver.account.user_id)
            return conn.execute(
                sql(READ_STATUS),
                {
                    "ws": saver.account.workspace_id,
                    "id": receipt["ingestion_id"],
                    "job_key": "",
                    **FETCH_KEY_ENDS,
                    "titles": True,
                },
            ).one()

    try:
        before = status_row()
        assert before.input_text is None and before.asked["generated_content"] == {"title": TITLE}
        run_jobs()
        after = status_row()
        assert (after.input_text, after.asked) == (None, None)
    finally:
        engine.dispose()
    out = made(saver, receipt["ingestion_id"])
    assert out["note"] == "备注" and out["sources"][0][0] == text
    (item,) = saver.status(receipt["ingestion_id"])["items"]  # one item: an article
    assert (item["resource_type"], item["title"], item["tags"]) == ("article", TITLE, ["清单"])


def test_a_status_read_once_the_article_is_made_reads_no_part_of_its_payload(
    saver: Saver, live_db: LiveDatabase, run_jobs: Callable[[], None]
) -> None:
    """The payload (here 1.3 million characters of Markdown, stored out of line) is read for the receipt only while
    the article is not made: the buffers a status read touches, browser session or token, show it, its result sent
    as a client gets it included (SERIALIZE: a payload returned whole is read only then)."""
    body = article()
    body["generated_content"]["markdown"] = base64.b64encode(os.urandom(1_000_000)).decode()
    receipt = accepted(saver, saver.post(body))
    engine = create_db_engine(live_db.app_url, pool_size=1)

    def buffers(titles: bool) -> int:
        with engine.begin() as conn:
            set_context(conn, workspace_id=saver.account.workspace_id, user_id=saver.account.user_id)
            plan = conn.execute(
                sql("EXPLAIN (ANALYZE, BUFFERS, SERIALIZE TEXT, FORMAT JSON) " + READ_STATUS),
                {
                    "ws": saver.account.workspace_id,
                    "id": receipt["ingestion_id"],
                    "job_key": "",
                    **FETCH_KEY_ENDS,
                    "titles": titles,
                },
            ).scalar_one()
        run, sent = plan[0]["Plan"], plan[0]["Serialization"]  # planning's own catalog reads are left out
        return sum(int(part[f"Shared {kind} Blocks"]) for part in (run, sent) for kind in ("Hit", "Read"))

    try:
        assert min(buffers(True), buffers(False)) > 300  # unmade: the payload is read (hints, options, the title)
        run_jobs()
        assert max(buffers(True), buffers(False)) < 50  # made: the resource's own type and title only
    finally:
        engine.dispose()


def test_generated_content_is_never_merged_with_another_save(saver: Saver, run_jobs: Callable[[], None]) -> None:
    """No link, no identity (T011 does not apply): the same article saved twice is two resources."""
    receipts = [accepted(saver, saver.post(article())) for _ in range(2)]
    run_jobs()
    resources = {made(saver, receipt["ingestion_id"])["resource"] for receipt in receipts}
    assert len(resources) == 2


@pytest.mark.parametrize(
    ("options", "policy"),
    [({}, "inherit"), ({"ai_policy": "local_only"}, "local_only"), ({"ai_policy": "remote_allowed"}, "remote_allowed")],
)
def test_an_article_that_cites_nothing_takes_the_policy_asked_for(
    saver: Saver, run_jobs: Callable[[], None], options: dict[str, Any], policy: str
) -> None:
    receipt = accepted(saver, saver.post(article(options=options)))
    run_jobs()
    out = made(saver, receipt["ingestion_id"])
    assert (out["ai_policy"], out["relations"], out["note"]) == (policy, [], "")


def test_an_article_that_cites_resources_is_disabled_whatever_was_asked(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    source = add_resource(saver)
    receipt = accepted(saver, saver.post(article(source, source, options={"ai_policy": "remote_allowed"})))
    run_jobs()
    out = made(saver, receipt["ingestion_id"])
    assert out["ai_policy"] == "disabled" and out["relations"] == [(source, "derived_from")]  # one per resource


def test_a_resource_in_the_trash_may_be_cited(saver: Saver, run_jobs: Callable[[], None]) -> None:
    source = add_resource(saver, trashed=True)
    receipt = accepted(saver, saver.post(article(source)))
    run_jobs()
    assert made(saver, receipt["ingestion_id"])["relations"] == [(source, "derived_from")]


def test_an_article_whose_sources_are_gone_before_the_worker_is_still_made_and_disabled(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    sources = [add_resource(saver), add_resource(saver)]
    receipt = accepted(saver, saver.post(article(*sources)))
    saver.rows("DELETE FROM resources WHERE id = ANY(%s::uuid[]) RETURNING id", sources)
    run_jobs()
    out = made(saver, receipt["ingestion_id"])
    assert out["item"] == ("succeeded", None) and out["row"][0] == "article"
    assert (out["ai_policy"], out["relations"]) == ("disabled", [])
    assert payload(saver, receipt["ingestion_id"])["markdown"] == MARKDOWN
    assert saver.status(receipt["ingestion_id"])["status"] == "completed"


# ---------------------------------------------------------------- the cited resources: the workspace's own


@pytest.mark.parametrize("stranger", ["another_workspace", "secret", "nowhere"])
def test_a_cited_resource_that_is_not_the_workspace_s_own_refuses_the_whole_request(
    saver: Saver, make_account: Callable[..., Account], stranger: str
) -> None:
    other = make_account()
    foreign = {
        "another_workspace": lambda: add_resource(saver, workspace=other.workspace_id),
        "secret": lambda: add_resource(saver, kind="secret"),
        "nowhere": lambda: str(uuid.uuid4()),
    }[stranger]()
    own = add_resource(saver)
    response = saver.post(article(own, foreign), "the-key")
    error = refused(saver, response)
    assert (error["code"], error["details"]) == ("invalid_request", {"fields": CITED})
    assert foreign not in response.text and own not in response.text  # which one, and whether it is anywhere: unsaid
    assert saver.counts() == (0, 0, 0)  # rolled back whole: no ingestion, no item, no job
    accepted(saver, saver.post(article(own), "the-key"))  # and the key is free again


def test_the_check_comes_after_the_idempotency_decision(saver: Saver) -> None:
    """The same key and body replay the first receipt after the cited resource is permanently deleted; the same key
    with another body is a conflict, whatever that body cites (docs/07 section 2, J07)."""
    source = add_resource(saver)
    receipt = accepted(saver, saver.post(article(source), "k"))
    saver.rows("DELETE FROM resources WHERE id = %s RETURNING id", source)
    assert accepted(saver, saver.post(article(source), "k")) == receipt
    foreign = str(uuid.uuid4())
    assert refused(saver, saver.post(article(foreign), "k"), 409)["code"] == "idempotency_conflict"
    assert saver.counts() == (1, 1, 1)


def _race(saver: Saver, second: Saver, body: dict[str, Any], key: str) -> list[Background]:
    """Both pages send `body` with `key` while the workspace row is held: both have looked for the key and are inside
    the database, waiting to write, before either can. Gives the two requests, running."""
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM workspaces WHERE id = %s FOR UPDATE", (saver.account.workspace_id,))
        requests = [Background(functools.partial(page.post, body, key)) for page in (saver, second)]
        with saver.db.admin() as watch:
            for _ in range(200):
                row = watch.execute(
                    "SELECT count(*) FROM pg_stat_activity"
                    " WHERE wait_event_type = 'Lock' AND datname = current_database()"
                ).fetchone()
                if row is not None and row[0] >= 2:
                    break
                time.sleep(0.05)
            else:
                pytest.fail("the requests never both reached the database")
        holder.commit()
    return requests


def test_the_request_that_waited_for_the_key_replays_the_winner_s_receipt_after_the_source_is_gone(
    saver: Saver, live_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R015: two requests with one key and body have both found no key yet; the first commits and gets 202; then the
    cited resource is permanently deleted; the second still gets the same receipt (ingestion_id and job_id), and there
    is one first job. The second is held right after its first look, which found nothing, and goes on only once the
    resource is gone: whatever it checked from there on would see it gone, so it checks nothing."""
    source = add_resource(saver)
    second = Saver(browser(live_app), "", saver.account, saver.db, saver.contract)
    second.csrf = sign_in(second.page, saver.account)
    looks: dict[int, list[bool]] = {}
    held: list[int] = []
    looked, go = threading.Event(), threading.Event()
    real = idempotency._existing

    def existing(*args: Any) -> Any:
        found = real(*args)
        me = threading.get_ident()
        looks.setdefault(me, []).append(found is not None)
        if not held:  # the first request to look: it has found no key, and waits here
            held.append(me)
            looked.set()
            if not go.wait(20):
                raise RuntimeError("never let go on")
        return found

    monkeypatch.setattr(idempotency, "_existing", existing)
    waiting_one = Background(functools.partial(second.post, article(source), "raced"))
    assert looked.wait(20)
    won = accepted(saver, saver.post(article(source), "raced"))  # the other one, from its own look to its commit
    saver.rows("DELETE FROM resources WHERE id = %s RETURNING id", source)
    go.set()
    assert accepted(saver, waiting_one.finish()) == won
    (first,) = held
    assert looks[first] == [False, True]  # it found no key, then, its creation refused, the winner's
    assert [found for me, found in looks.items() if me != first] == [[False]]  # the winner found none either
    assert saver.counts() == (1, 1, 1)
    assert saver.rows("SELECT id::text FROM jobs WHERE ingestion_id = %s", won["ingestion_id"]) == [(won["job_id"],)]


def test_when_the_winner_rolls_back_the_request_that_waited_checks_for_itself(
    saver: Saver, live_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-039: the request holding the key finds a cited resource that is not the workspace's and rolls back whole;
    the one that waited on its key then creates for itself and checks the resources as they are by then. Here the
    resource is saved into the workspace between the two checks: the first is refused, the second accepted."""
    cited = str(uuid.uuid4())
    second = Saver(browser(live_app), "", saver.account, saver.db, saver.contract)
    second.csrf = sign_in(second.page, saver.account)
    checks: list[bool] = []
    real = ingestions._cited

    def checked(conn: Any, ws: uuid.UUID, sources: list[uuid.UUID]) -> None:
        try:
            real(conn, ws, sources)
        except ApiError:
            checks.append(False)
            if len(checks) == 1:  # refused, not yet rolled back: the other is still waiting on this one's key
                saver.rows(
                    """INSERT INTO resources(id, workspace_id, type, title, source_kind)
                       VALUES (%s, %s, 'article', '来源', 'manual') RETURNING id""",
                    cited,
                    ws,
                )
            raise
        checks.append(True)

    monkeypatch.setattr(ingestions, "_cited", checked)
    responses = [request.finish() for request in _race(saver, second, article(cited), "rolled-back")]
    assert sorted(response.status_code for response in responses) == [202, 422]
    assert checks == [False, True]  # each checked for itself, the second after the first rolled back
    (lost,) = [response for response in responses if response.status_code == 422]
    error = refused(saver, lost)
    assert (error["code"], error["details"]) == ("invalid_request", {"fields": CITED})
    (won,) = [response for response in responses if response.status_code == 202]
    receipt = accepted(saver, won)
    assert saver.counts() == (1, 1, 1)
    assert saver.rows("SELECT id::text FROM ingestions WHERE workspace_id = %s", saver.account.workspace_id) == [
        (receipt["ingestion_id"],)
    ]


# ---------------------------------------------------------------- the worker and a permanent deletion


def test_a_source_deleted_while_the_worker_waits_for_it_gets_no_relation(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    """ADR-039: the worker locks the sources still there, in their ids' order, before it makes the article. One being
    deleted when it comes: it waits, then finds it gone, and makes the article with a relation to the other only."""
    kept, deleted = add_resource(saver), add_resource(saver)
    receipt = accepted(saver, saver.post(article(kept, deleted)))
    with saver.db.admin() as deleter:
        deleter.autocommit = False
        deleter.execute("DELETE FROM resources WHERE id = %s", (deleted,))
        ((pid,),) = deleter.execute("SELECT pg_backend_pid()").fetchall()
        work = Background(run_jobs)
        worker_pid = waiting(saver, "FROM resources", "FOR KEY SHARE")
        assert worker_pid is not None and blockers(saver, worker_pid) == [pid]
        deleter.commit()
    work.finish()
    out = made(saver, receipt["ingestion_id"])
    assert out["item"] == ("succeeded", None) and out["ai_policy"] == "disabled"
    assert out["relations"] == [(kept, "derived_from")]
    assert payload(saver, receipt["ingestion_id"])["markdown"] == MARKDOWN


def test_a_deletion_while_the_worker_holds_the_sources_waits_for_it(saver: Saver, run_jobs: Callable[[], None]) -> None:
    """The other way round: the worker has locked the sources and is about to make the article (held at its write by
    the workspace row); a permanent deletion of a source waits for the worker's commit, so the article is made with
    both relations, and the deleted source's then goes with it."""
    kept, deleted = add_resource(saver), add_resource(saver)
    receipt = accepted(saver, saver.post(article(kept, deleted)))
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM workspaces WHERE id = %s FOR UPDATE", (saver.account.workspace_id,))
        work = Background(run_jobs)
        worker_pid = waiting(saver, "INSERT INTO resources")
        assert worker_pid is not None
        with saver.db.admin() as deleter:
            ((pid,),) = deleter.execute("SELECT pg_backend_pid()").fetchall()
            deletion = Background(lambda: deleter.execute("DELETE FROM resources WHERE id = %s", (deleted,)))
            assert waiting(saver, "DELETE FROM resources") == pid and blockers(saver, pid) == [worker_pid]
            holder.commit()
            work.finish()
            deletion.finish()
    out = made(saver, receipt["ingestion_id"])
    assert out["item"] == ("succeeded", None) and out["ai_policy"] == "disabled"
    assert out["relations"] == [(kept, "derived_from")]
    assert saver.rows("SELECT count(*) FROM resources WHERE id = %s", deleted) == [(0,)]


def test_the_worker_takes_the_sources_in_their_ids_order(saver: Saver, live_db: LiveDatabase) -> None:
    """A deletion of both sources in their ids' order (the order every reader of several resources takes them in)
    that has the first when the worker comes: the worker waits for it holding nothing, so the deletion takes the
    second too, and no one waits on the other in turn. The article is made, citing both and relating to neither.

    Whatever order the database reads them in: here a sequential scan, which meets the higher id first (written
    first), so only the worker's own ordering puts the lower first."""
    low, high = sorted((uuid.uuid4(), uuid.uuid4()))
    ws = saver.account.workspace_id
    saver.rows(
        """INSERT INTO resources(id, workspace_id, type, title, source_kind)
           VALUES (%s, %s, 'article', '来源', 'manual'), (%s, %s, 'article', '来源', 'manual') RETURNING id""",
        high,
        ws,
        low,
        ws,
    )
    receipt = accepted(saver, saver.post(article(str(high), str(low))))
    scans = "-c enable_indexscan=off -c enable_bitmapscan=off -c enable_indexonlyscan=off"
    engine = create_db_engine(live_db.app_url, pool_size=2, connect_args={"options": scans})
    with engine.begin() as conn:  # the precondition: read without an order, the higher id comes first
        set_context(conn, workspace_id=ws, user_id=saver.account.user_id)
        unordered = conn.execute(
            sql("SELECT id FROM resources WHERE workspace_id = :ws AND id = ANY(:ids)"), {"ws": ws, "ids": [low, high]}
        ).scalars()
        assert list(unordered) == [high, low]

    def run() -> None:
        while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
            pass

    try:
        with saver.db.admin() as deleter:
            deleter.autocommit = False
            deleter.execute("DELETE FROM resources WHERE id = %s", (low,))
            ((pid,),) = deleter.execute("SELECT pg_backend_pid()").fetchall()
            work = Background(run)
            worker_pid = waiting(saver, "FROM resources", "FOR KEY SHARE")
            assert worker_pid is not None and blockers(saver, worker_pid) == [pid]
            deleter.execute("SET LOCAL lock_timeout = '5s'")
            deleter.execute("DELETE FROM resources WHERE id = %s", (high,))  # not held by the worker
            deleter.commit()
        work.finish()
    finally:
        engine.dispose()
    out = made(saver, receipt["ingestion_id"])
    assert out["item"] == ("succeeded", None) and (out["ai_policy"], out["relations"]) == ("disabled", [])


# ---------------------------------------------------------------- refused before anything is written


@pytest.mark.parametrize("example", REFUSED, ids=lambda example: example["name"])
def test_each_refused_generated_example_is_refused_and_leaves_nothing(saver: Saver, example: dict[str, Any]) -> None:
    assert refused(saver, saver.post(example["value"]))["code"] == "invalid_request"
    assert saver.counts() == (0, 0, 0)


@pytest.mark.parametrize(
    ("body", "fields"),
    [
        (article(hints={"subtype": "memo"}), ["body.hints.subtype"]),
        (article(options={"link_extract": "github", "fetch_content": False}),
         ["body.options.fetch_content", "body.options.link_extract"]),
        ({**article(), "generated_content": {"title": "x", "markdown": "m", "producer": "a\u0000b"}},
         ["body.generated_content.producer"]),
    ],
)  # fmt: skip
def test_a_refusal_names_each_field_at_fault(saver: Saver, body: dict[str, Any], fields: list[str]) -> None:
    assert refused(saver, saver.post(body))["details"] == {"fields": fields}


def test_a_generated_example_with_every_allowed_field_is_saved(saver: Saver, run_jobs: Callable[[], None]) -> None:
    (example,) = [
        example
        for example in json.loads((ROOT / "contracts/examples.json").read_text(encoding="utf-8"))
        if example["name"] == "generated_article_with_every_allowed_field"
    ]
    body = json.loads(json.dumps(example["value"]))
    body["generated_content"]["source_resource_ids"] = [add_resource(saver)]  # one of this workspace's
    receipt = accepted(saver, saver.post(body))
    run_jobs()
    assert made(saver, receipt["ingestion_id"])["row"][:4] == ("article", None, "内存设计笔记", "ai_generated")


@pytest.mark.parametrize(
    ("field", "value", "telltales"),
    [("markdown", PEM, KEY_LINES), ("title", "root Abc@123", ["Abc@123"])],
    ids=["markdown_only_a_key_block", "title_with_a_password"],
)
def test_a_short_title_or_markdown_with_a_strong_secret_is_refused_and_leaves_nothing(
    saver: Saver, caplog: pytest.LogCaptureFixture, field: str, value: str, telltales: list[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    assert len(PEM.splitlines()) > 5 and len(PEM) > 300  # short only once the key block is taken out
    body = article()
    body["generated_content"][field] = value
    response = saver.post(body)
    assert refused(saver, response)["code"] == "secret_in_plaintext"
    assert saver.counts() == (0, 0, 0)
    for telltale in telltales:
        assert telltale not in caplog.text and telltale not in response.text


def test_a_markdown_past_the_short_input_rule_is_saved_with_its_key_block(saver: Saver) -> None:
    body = article()
    body["generated_content"]["markdown"] = "部署记录\n" * 6 + PEM
    accepted(saver, saver.post(body))
