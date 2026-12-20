"""createIngestion and getIngestion against the live database (R001, T001): the receipt right after the write, the
items the worker turns into resources, idempotency under concurrency, and plaintext secrets refused before anything
is written."""

import asyncio
import hashlib
import json
import logging
import threading
import time
import uuid
from collections.abc import Callable, Iterator, MutableMapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import httpx2 as httpx
import pytest
from conftest import PAGE_TITLE, Account, Contract, LiveDatabase, Stages, bearer, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker
from sqlalchemy import text as sql

from app import jobs, pipeline, worker
from app.api import schemas
from app.db import create_db_engine, set_context

PATH = "/api/v1/ingestions"
SEARCH = "/api/v1/search"
REPO = "ai 编程 https://github.com/xxx/xxx"
PEM = "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASC\n-----END PRIVATE KEY-----"


@dataclass
class Saver:
    """A signed-in browser page of one account."""

    page: TestClient
    csrf: str
    account: Account
    db: LiveDatabase
    contract: Contract

    def post(self, body: dict[str, Any], key: str | None = None) -> httpx.Response:
        headers = writes(self.csrf) | {"Idempotency-Key": key or str(uuid.uuid4())}
        response = self.page.post(
            PATH, content=json.dumps(body), headers=headers | {"Content-Type": "application/json"}
        )
        if response.status_code in (202, 409):  # what was accepted, or replayed against, is a request of the contract
            self.request_ok(response.request)
        return response

    def request_ok(self, request: httpx.Request) -> None:
        """The request as sent, against createIngestion's parameters and request body, formats checked (R3-10)."""
        _, _, op = self.contract.operations["createIngestion"]
        for parameter in op["parameters"]:
            value = request.headers.get(parameter["name"])
            assert value is not None or not parameter["required"], parameter["name"]
            if value is not None:
                self.contract.validator(parameter["schema"]).validate(value)
        schema = op["requestBody"]["content"]["application/json"]["schema"]
        validator = Draft202012Validator(
            {"$ref": "urn:techvault:openapi" + schema["$ref"]},
            registry=self.contract.registry,
            format_checker=FormatChecker(),
        )
        validator.validate(json.loads(request.content))

    def save(self, text: str, key: str | None = None, **fields: Any) -> dict[str, Any]:
        response = self.post({"input_text": text, "source_kind": "manual", "client": "web", **fields}, key)
        assert response.status_code == 202, response.text
        receipt: dict[str, Any] = self.contract.check("createIngestion", response)
        return receipt

    def status(self, ingestion_id: str) -> dict[str, Any]:
        response = self.page.get(f"{PATH}/{ingestion_id}")
        assert response.status_code == 200, response.text
        found: dict[str, Any] = self.contract.check("getIngestion", response)
        return found

    def rows(self, sql: str, *params: Any) -> list[tuple[Any, ...]]:
        with self.db.admin() as su:
            return list(su.execute(sql, params).fetchall())

    def counts(self) -> tuple[int, int, int]:
        """Ingestions, items and jobs of this workspace."""
        ws = self.account.workspace_id
        return tuple(
            self.rows(f"SELECT count(*) FROM {table} WHERE workspace_id = %s", ws)[0][0]  # noqa: S608
            for table in ("ingestions", "ingestion_items", "jobs")
        )


@pytest.fixture
def saver(live_app: FastAPI, live_db: LiveDatabase, make_account: Callable[..., Account], contract: Contract) -> Saver:
    account = make_account()
    page = browser(live_app)
    return Saver(page, sign_in(page, account), account, live_db, contract)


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


@pytest.fixture
def run_saves(live_db: LiveDatabase) -> Iterator[Callable[[], None]]:
    """Runs the save's own jobs (pipeline.HANDLERS), not the stages after it (an article's page fetched and read),
    until none is left to take."""
    engine = create_db_engine(live_db.app_url, pool_size=2)

    def run() -> None:
        while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
            pass

    yield run
    engine.dispose()


def test_a_link_with_words_is_accepted_at_once_and_becomes_a_project_the_search_finds(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    receipt = saver.save(REPO)
    assert receipt["status"] == "accepted" and receipt["status_url"] == f"{PATH}/{receipt['ingestion_id']}"
    assert saver.counts() == (1, 1, 1)
    before = saver.status(receipt["ingestion_id"])
    assert before["status"] == "accepted" and before["total"] == 1
    # before the worker: the type, subtype and title it will give the resource (ADR-037)
    assert [
        (i["status"], i["resource_id"], i["resource_type"], i["resource_subtype"], i["title"]) for i in before["items"]
    ] == [("queued", None, "project", None, "https://github.com/xxx/xxx")]
    (job,) = saver.rows("SELECT id, type, ingestion_id FROM jobs WHERE workspace_id = %s", saver.account.workspace_id)
    assert (str(job[0]), job[1], str(job[2])) == (receipt["job_id"], "ingest", receipt["ingestion_id"])

    run_jobs()
    after = saver.status(receipt["ingestion_id"])
    assert after["status"] == "completed"
    (item,) = after["items"]
    assert (item["status"], item["resource_type"], item["warnings"]) == ("succeeded", "project", [])
    assert (item["resource_subtype"], item["title"]) == (None, "https://github.com/xxx/xxx")
    (resource,) = saver.rows(
        "SELECT type, subtype, title, original_url, user_note, processing_state, source_kind FROM resources"
        " WHERE id = %s",
        item["resource_id"],
    )
    assert resource == ("project", None, "https://github.com/xxx/xxx", "https://github.com/xxx/xxx", "ai 编程",
                        "partial", "manual")  # fmt: skip
    assert saver.rows(
        "SELECT raw_input, source_url, capture_method, ingestion_id::text FROM resource_sources WHERE resource_id = %s",
        item["resource_id"],
    ) == [(REPO, "https://github.com/xxx/xxx", "command_bar", receipt["ingestion_id"])]
    found = saver.page.post(SEARCH, json={"query": "编程", "mode": "keyword"}, headers=writes(saver.csrf)).json()[
        "results"
    ]  # by the raw input it was saved from (T037)
    assert [hit["resource_id"] for hit in found] == [item["resource_id"]]


@pytest.mark.parametrize(
    ("text", "kind", "subtype"),
    [
        ("https://www.youtube.com/watch?v=abc", "website", "video"),
        ("https://example.com/", "website", "bookmark"),
        ("看这篇 https://example.com/blog/post-1。", "article", None),
    ],
)
def test_a_link_s_kind_decides_the_resource_s_type(
    saver: Saver, run_jobs: Callable[[], None], text: str, kind: str, subtype: str | None
) -> None:
    receipt = saver.save(text)
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert item["resource_type"] == kind
    assert saver.rows("SELECT subtype FROM resources WHERE id = %s", item["resource_id"]) == [(subtype,)]


def test_text_without_a_link_is_a_snippet_titled_by_its_first_line(saver: Saver, run_jobs: Callable[[], None]) -> None:
    text = "\n  周会备忘\n第二行写着 HNSW 的参数\n"
    receipt = saver.save(text)
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert item["resource_type"] == "note"
    assert saver.rows(
        "SELECT subtype, title, user_note, processing_state FROM resources WHERE id = %s", item["resource_id"]
    ) == [("snippet", "周会备忘", "", "ready")]


def test_each_link_is_an_item_in_the_order_written_and_shares_the_words_around_them(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    receipt = saver.save("两个 https://github.com/a/b 与 https://example.com/x，都看")
    assert saver.counts() == (1, 2, 1)  # one first job for the whole ingestion
    run_jobs()
    items = saver.status(receipt["ingestion_id"])["items"]
    assert [i["resource_type"] for i in items] == ["project", "article"]
    notes = [saver.rows("SELECT user_note FROM resources WHERE id = %s", i["resource_id"])[0][0] for i in items]
    assert notes == ["两个  与 ，都看"] * 2  # the text around the links as written (F05)


def test_the_request_s_options_and_note_go_onto_the_resource(saver: Saver, run_jobs: Callable[[], None]) -> None:
    receipt = saver.save(
        "https://example.com/doc",
        options={"ai_policy": "local_only", "read_later": True},
        hints={"note": "下周看"},
    )
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert saver.rows(
        "SELECT ai_policy, read_later_at IS NOT NULL, user_note FROM resources WHERE id = %s", item["resource_id"]
    ) == [("local_only", True, "下周看")]


def test_the_same_key_with_the_same_body_replays_and_with_another_conflicts(saver: Saver) -> None:
    key = str(uuid.uuid4())
    first = saver.save(REPO, key)
    assert saver.save(REPO, key) == first
    other = saver.post({"input_text": "别的", "source_kind": "manual", "client": "web"}, key)
    assert other.status_code == 409 and saver.contract.check("createIngestion", other)["error"]["code"] == (
        "idempotency_conflict"
    )
    assert saver.counts() == (1, 1, 1)


def test_concurrent_requests_with_one_key_make_one_ingestion_and_one_first_job(saver: Saver, live_app: FastAPI) -> None:
    """Same key and body at once: both 202 with the same receipt. Same key, two bodies at once: one 202, one 409, and
    what is stored is the 202's. Replays keep their outcomes. "At once": two pages of the account send while the
    workspace row is held, so both requests are inside the database, waiting to write, before either can (R001)."""
    second = Saver(browser(live_app), "", saver.account, saver.db, saver.contract)
    second.csrf = sign_in(second.page, saver.account)
    pages = [saver, second]

    def race(bodies: list[str], key: str) -> list[httpx.Response]:
        out: list[httpx.Response | None] = [None] * len(bodies)

        def go(i: int) -> None:
            out[i] = pages[i].post({"input_text": bodies[i], "source_kind": "manual", "client": "web"}, key)

        with saver.db.admin() as holder:
            holder.autocommit = False
            holder.execute("SELECT 1 FROM workspaces WHERE id = %s FOR UPDATE", (saver.account.workspace_id,))
            threads = [threading.Thread(target=go, args=(i,)) for i in range(len(bodies))]
            for t in threads:
                t.start()
            with saver.db.admin() as watch:
                for _ in range(200):  # both are waiting for the row: the race is on once it is let go
                    waiting = watch.execute(
                        "SELECT count(*) FROM pg_stat_activity"
                        " WHERE wait_event_type = 'Lock' AND datname = current_database()"
                    ).fetchone()
                    if waiting and waiting[0] >= len(bodies):
                        break
                    time.sleep(0.05)
                else:
                    pytest.fail("the requests never both reached the database")
            holder.commit()
        for t in threads:
            t.join()
        return [r for r in out if r is not None]

    same = race([REPO, REPO], "same-key")
    assert [r.status_code for r in same] == [202, 202] and same[0].json() == same[1].json()
    assert saver.counts() == (1, 1, 1)

    split = race(["一份 https://a.example/x", "另一份 https://b.example/y"], "split-key")
    assert sorted(r.status_code for r in split) == [202, 409]
    (won,) = [r for r in split if r.status_code == 202]
    (lost,) = [r for r in split if r.status_code == 409]
    sent = json.loads(won.request.content)
    normalised = schemas.IngestionRequest.model_validate(sent).model_dump(mode="json")
    expected = hashlib.sha256(
        json.dumps(normalised, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()
    stored = saver.rows(
        "SELECT raw_payload->>'input_text', payload_hash FROM ingestions WHERE id = %s", won.json()["ingestion_id"]
    )
    assert stored == [(sent["input_text"], expected)]  # the winner's text and its whole body's hash (R8-05)
    first_jobs = saver.rows("SELECT id::text FROM jobs WHERE ingestion_id = %s", won.json()["ingestion_id"])
    assert first_jobs == [(won.json()["job_id"],)]  # the receipt's job is that ingestion's one first job
    assert saver.counts() == (2, 2, 2)
    assert saver.post(json.loads(won.request.content), "split-key").json() == won.json()
    assert saver.post(json.loads(lost.request.content), "split-key").status_code == 409


def test_two_workspaces_with_one_key_each_get_their_own_receipt(
    saver: Saver, live_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    account = make_account()
    page = browser(live_app)
    other = Saver(page, sign_in(page, account), account, saver.db, contract)
    mine, theirs = saver.save(REPO, "shared-key"), other.save(REPO, "shared-key")
    assert mine["ingestion_id"] != theirs["ingestion_id"] and mine["job_id"] != theirs["job_id"]
    assert saver.save(REPO, "shared-key") == mine and other.save(REPO, "shared-key") == theirs
    assert other.page.get(f"{PATH}/{mine['ingestion_id']}").status_code == 404  # another workspace's: not found


@pytest.mark.parametrize("text", ["root Abc@123", "postgres://admin:S3cr3tPass@db.internal:5432/app"])
def test_a_short_input_with_a_plaintext_secret_is_refused_and_leaves_nothing(
    saver: Saver, caplog: pytest.LogCaptureFixture, text: str
) -> None:
    caplog.set_level(logging.DEBUG)
    response = saver.post({"input_text": text, "source_kind": "api"})
    assert response.status_code == 422
    assert saver.contract.check("createIngestion", response)["error"]["code"] == "secret_in_plaintext"
    assert saver.counts() == (0, 0, 0)
    assert text not in caplog.text and text not in response.text


def test_a_long_text_is_not_held_back_by_the_rule_for_short_input(saver: Saver) -> None:
    """Six lines and more is no short input (docs/32 section 5): saved, even with a password or a private key in it
    (a key counts as strong in a long text for the command bar, but the API's rule is for short input)."""
    for text in ("部署记录\n" * 6 + "root Abc@123", "笔记\n" * 6 + PEM):
        assert saver.save(text)["status"] == "accepted"


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"asset_ids": [str(uuid.uuid4())], "source_kind": "manual"}, "body.asset_ids"),
        ({"input_text": " ".join(f"https://e.org/{i}" for i in range(201)), "source_kind": "api"}, "body.input_text"),
    ],
)
def test_what_t001_does_not_save_yet_is_refused_by_its_field(saver: Saver, body: dict[str, Any], field: str) -> None:
    response = saver.post(body)
    assert response.status_code == 422
    assert saver.contract.check("createIngestion", response)["error"]["details"] == {"fields": [field]}
    assert saver.counts() == (0, 0, 0)


@pytest.mark.parametrize(
    "body",
    [
        {"source_kind": "manual"},  # nothing to save
        {"input_text": "", "source_kind": "manual"},
        {"input_text": "x", "source_kind": "manual", "generated_content": {"title": "t", "markdown": "m"}},
        {"input_text": "x"},  # no source_kind
    ],
)
def test_a_request_the_contract_refuses_is_refused(saver: Saver, body: dict[str, Any]) -> None:
    response = saver.post(body)
    assert response.status_code == 422
    assert saver.counts() == (0, 0, 0)


def test_an_idempotency_key_is_required(saver: Saver) -> None:
    response = saver.page.post(PATH, json={"input_text": REPO, "source_kind": "manual"}, headers=writes(saver.csrf))
    assert response.status_code == 422
    assert response.json()["error"]["details"] == {"fields": ["header.idempotency-key"]}


def test_where_it_came_from_a_type_named_by_the_request_and_a_link_at_the_end_of_a_sentence(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    receipt = saver.save(
        "收藏 https://github.com/a/b.", client="extension", source_kind="extension",
        hints={"type_hint": "website", "subtype": "bookmark"},
    )  # fmt: skip
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert item["resource_type"] == "website"  # named by the request, before classify_url's project
    assert saver.rows(
        "SELECT r.subtype, r.original_url, s.capture_method FROM resources r JOIN resource_sources s"
        " ON s.resource_id = r.id WHERE r.id = %s",
        item["resource_id"],
    ) == [("bookmark", "https://github.com/a/b", "extension")]  # the full stop after it is the sentence's


def test_a_title_is_at_most_500_characters(
    saver: Saver, run_saves: Callable[[], None], run_jobs: Callable[[], None]
) -> None:
    """The title the save gives, cut with an ellipsis; an article's is its page's once read all the same (ADR-059: the
    save's title, cut, is the one the page's replaces; R1-F06)."""
    long_link = "https://example.com/" + "a" * 600
    receipt = saver.save(long_link)
    run_saves()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    ((title, url),) = saver.rows("SELECT title, original_url FROM resources WHERE id = %s", item["resource_id"])
    assert (len(title), title[-1], url) == (500, "…", long_link)
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert saver.rows("SELECT title FROM resources WHERE id = %s", item["resource_id"]) == [(PAGE_TITLE,)]
    assert (item["status"], item["title"]) == ("succeeded", PAGE_TITLE)


def test_the_first_job_run_again_makes_nothing_more(
    saver: Saver, run_jobs: Callable[[], None], live_db: LiveDatabase
) -> None:
    """A job that ran but whose success was not recorded runs again (T019): the ingestion is complete, so nothing is
    made twice."""
    receipt = saver.save(REPO)
    run_jobs()
    engine = create_db_engine(live_db.app_url, pool_size=1)
    try:
        with engine.begin() as conn:
            set_context(conn, workspace_id=saver.account.workspace_id, user_id=saver.account.user_id)
            pipeline._make(jobs.Writes(conn), saver.account.workspace_id, uuid.UUID(receipt["ingestion_id"]))
    finally:
        engine.dispose()
    assert saver.rows("SELECT count(*) FROM resources WHERE workspace_id = %s", saver.account.workspace_id) == [(1,)]


def test_a_cancelled_ingestion_makes_nothing_when_its_job_runs(saver: Saver, run_jobs: Callable[[], None]) -> None:
    """Cancelled before its first job ran (cancelIngestion is another task's; here the row says so): the job leaves
    it as it is, and the receipt shows it cancelled, its unfinished items too."""
    receipt = saver.save(REPO)
    with saver.db.admin() as su:
        su.execute("UPDATE ingestions SET state = 'cancelled' WHERE id = %s", (receipt["ingestion_id"],))
    run_jobs()
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [i["status"] for i in status["items"]]) == ("cancelled", ["cancelled"])
    assert saver.rows("SELECT count(*) FROM resources WHERE workspace_id = %s", saver.account.workspace_id) == [(0,)]


def test_a_link_keeps_the_brackets_it_opened_and_a_bad_item_fails_alone(
    saver: Saver, run_jobs: Callable[[], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A path with parentheses and an IPv6 host keep their closing brackets (R1 F01). An item whose resource the
    database refuses fails on its own, with its error code; the others are made and the ingestion is partial."""
    wiki, ipv6 = "https://en.wikipedia.org/wiki/Function_(mathematics)", "http://[2001:db8::1]/v1"
    made = pipeline._resource

    def refused_for_the_wiki(raw: dict[str, Any], link: str | None, around: str) -> dict[str, Any]:
        out = made(raw, link, around)
        return out | {"subtype": "memo"} if link == wiki else out  # an article cannot be a memo: the CHECK refuses

    receipt = saver.save(f"见 {wiki}。另 {ipv6}，完")
    monkeypatch.setattr(pipeline, "_resource", refused_for_the_wiki)
    run_jobs()
    status = saver.status(receipt["ingestion_id"])
    assert status["status"] == "partial"
    assert [(i["status"], i["warnings"]) for i in status["items"]] == [
        ("failed", ["ITEM_FAILED"]),
        ("needs_action", ["FETCH_BLOCKED"]),  # made; its page not fetched: 2001:db8::/32 is no public address
    ]
    assert saver.rows("SELECT input_url FROM ingestion_items WHERE ingestion_id = %s ORDER BY ordinal",
                      receipt["ingestion_id"]) == [(wiki,), (ipv6,)]  # fmt: skip
    assert saver.rows("SELECT original_url FROM resources WHERE workspace_id = %s", saver.account.workspace_id) == [
        (ipv6,)
    ]


def test_a_first_job_that_failed_for_good_leaves_the_ingestion_failed_after_the_job_is_gone(
    saver: Saver, live_db: LiveDatabase
) -> None:
    """Its last attempt failed, or its last lease ran out (T019 reaps it): the ingestion and its unfinished items are
    marked failed with the job's code, in the same transaction, and stay so once the job is cleaned away and the
    receipt replayed (R2-02)."""
    engine = create_db_engine(live_db.app_url, pool_size=1)
    try:
        failed = saver.save(REPO, "fails")
        claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST])
        assert claimed is not None
        assert jobs.fail(engine, claimed, "handler_error", retryable=False) == "failed"
        reaped = saver.save("另一条 https://e.org/z", "reaped")
        with saver.db.admin() as su:
            su.execute("UPDATE jobs SET attempt = max_attempts - 1 WHERE id = %s", (reaped["job_id"],))
        claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST], lease=timedelta(milliseconds=1))
        assert claimed is not None and str(claimed.id) == reaped["job_id"]
        time.sleep(0.05)
        assert jobs.reap(engine, saver.account.workspace_id) == [claimed.id]
    finally:
        engine.dispose()
    for receipt, code in ((failed, "handler_error"), (reaped, "lease_expired")):
        with saver.db.admin() as su:
            su.execute("DELETE FROM jobs WHERE id = %s", (receipt["job_id"],))
        status = saver.status(receipt["ingestion_id"])
        assert (status["status"], [(i["status"], i["warnings"]) for i in status["items"]]) == (
            "failed",
            [("failed", [code])],
        )
        assert saver.save(REPO if code == "handler_error" else "另一条 https://e.org/z", receipt_key(code)) == receipt


def receipt_key(code: str) -> str:
    return "fails" if code == "handler_error" else "reaped"


@pytest.mark.parametrize(
    "hints",
    [
        {"type_hint": "article", "subtype": "video"},
        {"type_hint": "note", "subtype": "bookmark"},
        {"subtype": "memo"},  # a subtype needs its type
    ],
)
def test_a_subtype_that_does_not_go_with_its_type_is_refused(saver: Saver, hints: dict[str, Any]) -> None:
    response = saver.post({"input_text": REPO, "source_kind": "manual", "hints": hints})
    assert response.status_code == 422 and saver.counts() == (0, 0, 0)
    assert response.json()["error"]["details"] == {"fields": ["body.hints.subtype"]}  # the field at fault (ADR-039)


def test_a_request_body_over_2_mib_is_refused_by_its_bytes(saver: Saver) -> None:
    """800,000 Chinese characters are fewer than the 2 Mi characters the schema allows, but 2.4 MB as UTF-8; with and
    without a Content-Length (R1 F04)."""
    body = json.dumps({"input_text": "字" * 800_000, "source_kind": "manual"}, ensure_ascii=False).encode()
    headers = writes(saver.csrf) | {"Content-Type": "application/json"}
    sized = saver.page.post(PATH, content=body, headers=headers | {"Idempotency-Key": "big-1"})
    chunked = saver.page.post(
        PATH, content=iter([body[:1000], body[1000:]]), headers=headers | {"Idempotency-Key": "big-2"}
    )
    for response in (sized, chunked):
        assert response.status_code == 413
        assert saver.contract.check("createIngestion", response)["error"]["code"] == "payload_too_large"
    assert saver.counts() == (0, 0, 0)


def test_the_note_is_the_text_around_the_links_as_written_and_the_request_s_note_whole(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    around = "第一行，见\n  缩进的第二行：https://example.com/x 。句末\uff01" + "长" * 25_000
    extra = "备" * 20_000
    receipt = saver.save(around, hints={"note": extra})
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    expected = "第一行，见\n  缩进的第二行： 。句末\uff01" + "长" * 25_000 + "\n\n" + extra
    assert saver.rows("SELECT user_note FROM resources WHERE id = %s", item["resource_id"]) == [(expected,)]


def test_a_link_only_saved_as_an_address_is_a_bookmark(saver: Saver, run_jobs: Callable[[], None]) -> None:
    receipt = saver.save("https://example.com/blog/post-1", options={"fetch_content": False})
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert item["resource_type"] == "website"
    assert saver.rows("SELECT subtype FROM resources WHERE id = %s", item["resource_id"]) == [("bookmark",)]


def test_a_receipt_replayed_after_its_job_was_cleaned_away_is_the_same(saver: Saver) -> None:
    """docs/07 keeps a receipt for 30 days, jobs may be cleaned after 7: the job's id comes from the ingestion (F08)."""
    receipt = saver.save(REPO, "kept-key")
    with saver.db.admin() as su:
        su.execute("DELETE FROM jobs WHERE id = %s", (receipt["job_id"],))
    assert saver.save(REPO, "kept-key") == receipt
    assert saver.counts() == (1, 1, 0)  # not queued again


def test_the_page_it_was_captured_from_is_its_source(saver: Saver, run_jobs: Callable[[], None]) -> None:
    receipt = saver.save(
        "摘录里提到 https://other.example/x",
        source_url="https://page.example/post",
        client="extension",
        source_kind="extension",
    )
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert saver.rows(
        "SELECT s.source_url, r.original_url FROM resource_sources s JOIN resources r ON r.id = s.resource_id"
        " WHERE r.id = %s",
        item["resource_id"],
    ) == [("https://page.example/post", "https://other.example/x")]


def test_a_plaintext_secret_is_refused_as_such_whatever_else_comes_with_it(
    saver: Saver, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    password = "Abc@12345xyz"
    for extra in ({"asset_ids": [str(uuid.uuid4())]}, {}):
        response = saver.post({"input_text": f"root {password}", "source_kind": "api", **extra})
        assert response.status_code == 422
        assert saver.contract.check("createIngestion", response)["error"]["code"] == "secret_in_plaintext"
        assert password not in response.text
    assert password not in caplog.text and saver.counts() == (0, 0, 0)


def test_the_stored_payload_hash_is_the_winner_s_whole_body(saver: Saver, live_app: FastAPI) -> None:
    """The hash covers the whole normalised body (options too), not only the text (F11)."""
    first = {"input_text": REPO, "source_kind": "manual", "options": {"read_later": True}}
    receipt = saver.post(first, "hash-key").json()
    normalised = schemas.IngestionRequest.model_validate(first).model_dump(mode="json")
    expected = hashlib.sha256(
        json.dumps(normalised, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()
    assert saver.rows("SELECT payload_hash FROM ingestions WHERE id = %s", receipt["ingestion_id"]) == [(expected,)]
    other = saver.post(first | {"options": {"read_later": False}}, "hash-key")
    assert other.status_code == 409  # the same text with another option is another body


@pytest.mark.parametrize(
    ("text", "link", "kind"),
    [
        ("HTTPS://GitHub.com/Owner/Repo", "HTTPS://GitHub.com/Owner/Repo", "project"),  # a scheme in capitals
        ("请存“https://github.com/owner/repo”", "https://github.com/owner/repo", "project"),  # curly quotes around it
    ],
)
def test_a_link_is_found_however_its_scheme_is_written_and_whatever_quotes_it(
    saver: Saver, run_jobs: Callable[[], None], text: str, link: str, kind: str
) -> None:
    receipt = saver.save(text)
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert item["resource_type"] == kind
    assert saver.rows("SELECT input_url FROM ingestion_items WHERE id = %s", item["id"]) == [(link,)]


@pytest.mark.parametrize("text", ["https://github.com/a/b", "https://www.youtube.com/watch?v=abc"])
def test_whatever_link_saved_only_as_an_address_is_a_bookmark(
    saver: Saver, run_jobs: Callable[[], None], text: str
) -> None:
    receipt = saver.save(text, options={"fetch_content": False})
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert item["resource_type"] == "website"
    assert saver.rows("SELECT subtype FROM resources WHERE id = %s", item["resource_id"]) == [("bookmark",)]


def test_a_git_ssh_address_is_saved_with_an_address_a_browser_opens(saver: Saver, run_jobs: Callable[[], None]) -> None:
    receipt = saver.save("git@github.com:owner/repo.git")
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert saver.rows("SELECT type, original_url FROM resources WHERE id = %s", item["resource_id"]) == [
        ("project", "https://github.com/owner/repo")
    ]
    hits = saver.page.post(
        SEARCH, json={"query": "repo", "mode": "keyword", "scope": "urls"}, headers=writes(saver.csrf)
    )
    assert [h["original_url"] for h in hits.json()["results"]] == ["https://github.com/owner/repo"]


def test_a_note_keeps_its_own_indentation_and_line_breaks(saver: Saver, run_jobs: Callable[[], None]) -> None:
    for text, note in (
        ("    缩进的代码\nhttps://e.org/a", "    缩进的代码"),  # the line break before a closing link goes with it
        ("https://e.org/b\n  第二行缩进\n", "  第二行缩进\n"),  # the one after an opening link, nothing else
    ):
        receipt = saver.save(text)
        run_jobs()
        (item,) = saver.status(receipt["ingestion_id"])["items"]
        assert saver.rows("SELECT user_note FROM resources WHERE id = %s", item["resource_id"]) == [(note,)]


@pytest.mark.parametrize(
    ("fields", "field"),
    [
        ({"source_url": "/relative/page"}, "source_url"),
        ({"source_url": "not a uri"}, "source_url"),
        ({"hints": {"note": "a\u0000b"}}, "note"),
        ({"hints": {"tags": ["ok", "a\u0000b"]}}, "tags"),
    ],
)
def test_a_field_jsonb_or_the_contract_cannot_take_is_refused_before_anything_is_written(
    saver: Saver, fields: dict[str, Any], field: str
) -> None:
    response = saver.post({"input_text": REPO, "source_kind": "manual", **fields})
    assert response.status_code == 422 and saver.counts() == (0, 0, 0)
    assert any(field in path for path in response.json()["error"]["details"]["fields"])


@pytest.mark.parametrize(
    "path", [PATH, f"/api/v1/resources/{uuid.UUID(int=7)}/refresh"], ids=["createIngestion", "refreshResource"]
)
def test_the_body_limit_stops_reading_where_the_body_passes_2_mib(path: str) -> None:
    """At the ASGI level (R2-01), for each route it bounds (createIngestion; refreshResource, ADR-052): a declared
    Content-Length over the limit is answered 413 with nothing read; a body in chunks is read up to the limit, answered
    413, its later chunks never asked for, even when it is not JSON; the route never runs. Within the limit, the route
    gets the body as it came. The limit is docs/07's 2 MiB, whatever the code holds."""
    from app.api.ingestions import REQUEST_BYTES_MAX, BodyLimit

    assert REQUEST_BYTES_MAX == 2 * 1024 * 1024

    def scope(length: int | None, at: str = path) -> dict[str, Any]:
        headers = [] if length is None else [(b"content-length", str(length).encode())]
        return {"type": "http", "method": "POST", "path": at, "headers": headers, "query_string": b""}

    def run(length: int | None, chunks: list[bytes], at: str = path) -> tuple[int, int, list[bytes]]:
        asked = 0
        reached: list[bytes] = []
        sent: list[dict[str, Any]] = []

        async def receive() -> dict[str, Any]:
            nonlocal asked
            asked += 1
            body = chunks[asked - 1] if asked <= len(chunks) else b""
            return {"type": "http.request", "body": body, "more_body": asked < len(chunks)}

        async def send(message: MutableMapping[str, Any]) -> None:
            sent.append(dict(message))

        async def route(scope: Any, receive: Any, send: Any) -> None:
            while True:
                message = await receive()
                reached.append(message["body"])
                if not message.get("more_body"):
                    break
            await send({"type": "http.response.start", "status": 202, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        asyncio.run(BodyLimit(route)(scope(length, at), receive, send))
        return sent[0]["status"], asked, reached

    half = b"{" + b"x" * (REQUEST_BYTES_MAX // 2)  # not JSON, and never finished
    assert run(REQUEST_BYTES_MAX + 1, [half, half, half]) == (413, 0, [])
    assert run(None, [half, half, half, half]) == (413, 2, [])
    assert run(None, [b"{}", b"  "]) == (202, 2, [b"{}  "])  # the route gets the body as one message (R3-08)
    many = [b"x"] * 10_000  # ten thousand one-byte chunks: one buffer, one message
    assert run(None, [*many[:-1], b"{}"]) == (202, 10_000, [b"x" * 9_999 + b"{}"])
    # a path only near a route it bounds (no route of the contract) gets the body as it comes: the match is exact
    for other in (f"{path}/more", f"/x{path}"):
        assert run(None, [half, half, half], other) == (202, 3, [half, half, half])


def test_an_administrator_s_cancel_shows_and_a_retry_after_a_failure_makes_the_items(
    saver: Saver, run_jobs: Callable[[], None], live_db: LiveDatabase
) -> None:
    """The real paths (admin_job_action): a first job cancelled before it ran shows the ingestion and its items
    cancelled, and nothing is made (R3-01); a first job that failed for good and is retried queues the items its
    failure marked again, makes each once, and the receipt completes (R3-02)."""

    def admin(job_id: str, action: str) -> None:
        with saver.db.admin() as su:
            su.execute("SELECT set_config('app.instance_admin', 'on', false)")
            su.execute("SELECT * FROM admin_job_action(%s, %s)", (job_id, action))

    cancelled = saver.save(REPO, "to-cancel")
    admin(cancelled["job_id"], "cancel")
    run_jobs()
    status = saver.status(cancelled["ingestion_id"])
    assert (status["status"], [i["status"] for i in status["items"]]) == ("cancelled", ["cancelled"])

    failed = saver.save("重试 https://e.org/retry", "to-retry")
    engine = create_db_engine(live_db.app_url, pool_size=1)
    try:
        claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST])
        assert claimed is not None and str(claimed.id) == failed["job_id"]
        jobs.fail(engine, claimed, "handler_error", retryable=False)
    finally:
        engine.dispose()
    assert saver.status(failed["ingestion_id"])["status"] == "failed"
    admin(failed["job_id"], "retry")
    run_jobs()
    status = saver.status(failed["ingestion_id"])
    assert (status["status"], [(i["status"], i["warnings"]) for i in status["items"]]) == (
        "completed",
        [("succeeded", [])],
    )
    assert saver.rows("SELECT count(*) FROM resources WHERE workspace_id = %s", saver.account.workspace_id) == [(1,)]


def test_a_failure_recorded_while_the_lease_ran_out_is_rolled_back(saver: Saver, live_db: LiveDatabase) -> None:
    """The type's record of a final failure is written first, then the lease is checked on the job's row: when the
    record waited past the lease, nothing of it stays (R3-03)."""
    receipt = saver.save(REPO)
    engine = create_db_engine(live_db.app_url, pool_size=2)
    try:
        claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST], lease=timedelta(seconds=1))
        assert claimed is not None
        outcome: list[BaseException | str] = []
        with saver.db.admin() as holder:
            holder.autocommit = False
            holder.execute("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", (receipt["ingestion_id"],))

            def fail() -> None:
                try:
                    outcome.append(jobs.fail(engine, claimed, "handler_error", retryable=False))
                except jobs.LeaseLost as lost:
                    outcome.append(lost)

            thread = threading.Thread(target=fail)
            thread.start()
            time.sleep(1.5)  # the record waits on the ingestion's row while the lease runs out
            holder.commit()
        thread.join()
    finally:
        engine.dispose()
    assert len(outcome) == 1 and isinstance(outcome[0], jobs.LeaseLost)
    assert saver.status(receipt["ingestion_id"])["status"] == "accepted"
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", receipt["job_id"]) == [("running",)]


def test_a_link_only_website_named_by_the_request_stays_a_bookmark(saver: Saver, run_jobs: Callable[[], None]) -> None:
    receipt = saver.save("https://e.org/post", options={"fetch_content": False}, hints={"type_hint": "website"})
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert saver.rows("SELECT type, subtype FROM resources WHERE id = %s", item["resource_id"]) == [
        ("website", "bookmark")
    ]


def test_markdown_links_side_by_side_and_a_nested_group_s_repository(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    receipt = saver.save("[甲](https://a.example),[乙](https://b.example) git@gitlab.com:group/subgroup/repo.git")
    run_jobs()
    items = saver.status(receipt["ingestion_id"])["items"]
    urls = [saver.rows("SELECT original_url FROM resources WHERE id = %s", i["resource_id"])[0][0] for i in items]
    assert urls == ["https://a.example", "https://b.example", "https://gitlab.com/group/subgroup/repo"]
    assert [i["resource_type"] for i in items] == ["website", "website", "project"]


def test_a_link_in_another_script_is_saved_as_a_uri_the_search_gives_back(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    receipt = saver.save("https://例子.测试/中文手册?q=值")
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    uri = "https://xn--fsqu00a.xn--0zwm56d/%E4%B8%AD%E6%96%87%E6%89%8B%E5%86%8C?q=%E5%80%BC"
    assert saver.rows("SELECT original_url FROM resources WHERE id = %s", item["resource_id"]) == [(uri,)]
    # its page read (ADR-059): the title no longer holds the words, so scope=urls finds them in the link
    assert (item["status"], item["title"]) == ("succeeded", PAGE_TITLE)
    for scope in ("all", "urls"):
        query = {"query": "中文手册", "mode": "keyword", "scope": scope}
        found = saver.page.post(SEARCH, json=query, headers=writes(saver.csrf)).json()["results"]
        assert [h["original_url"] for h in found] == [uri], scope
    assert found[0]["match_reasons"] == ["original_url"]


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org/%GG",
        "https://example.org:abc/item",
        "https://[not]/x",
        "https://[fe80::1%printer room]/",  # a zone and a space: no IP-literal (R4-06)
    ],
)
def test_a_source_url_rfc_3986_refuses_is_refused(saver: Saver, url: str) -> None:
    response = saver.post({"input_text": REPO, "source_kind": "manual", "source_url": url})
    assert response.status_code == 422 and saver.counts() == (0, 0, 0)
    assert response.json()["error"]["details"]["fields"] == ["body.source_url"]


def test_a_retried_or_cancelled_first_job_shows_before_the_worker_runs(saver: Saver, live_db: LiveDatabase) -> None:
    """After a final failure: a retry asked for shows the ingestion processing and its items queued, the old code
    gone; cancelled before it runs, it shows cancelled. Read without the worker in between (R4-01)."""

    def admin(job_id: str, action: str) -> None:
        with saver.db.admin() as su:
            su.execute("SELECT set_config('app.instance_admin', 'on', false)")
            su.execute("SELECT * FROM admin_job_action(%s, %s)", (job_id, action))

    receipt = saver.save(REPO)
    engine = create_db_engine(live_db.app_url, pool_size=1)
    try:
        claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST])
        assert claimed is not None
        jobs.fail(engine, claimed, "handler_error", retryable=False)
    finally:
        engine.dispose()
    admin(receipt["job_id"], "retry")
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [(i["status"], i["warnings"]) for i in status["items"]]) == (
        "processing",
        [("queued", [])],
    )
    admin(receipt["job_id"], "cancel")
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [(i["status"], i["warnings"]) for i in status["items"]]) == (
        "cancelled",
        [("cancelled", [])],
    )


@pytest.mark.parametrize(
    ("link", "stored"),
    [
        ("https://faß.example/x", "https://xn--fa-hia.example/x"),  # as a browser reaches it, not fass
        ("https://e.org/s?tag[]=python", "https://e.org/s?tag%5B%5D=python"),  # brackets belong to hosts only
        ("https://docs.example/O'Reilly", "https://docs.example/O'Reilly"),  # an apostrophe in a path
        ("https://例子\uff0e测试/x", "https://xn--fsqu00a.xn--0zwm56d/x"),  # a full-width dot divides labels (R5-02)
        ("<https://例子\u3002测试/x>", "https://xn--fsqu00a.xn--0zwm56d/x"),  # marked out, the ideographic one (R6-01)
        (
            "[影片](https://zh.wikipedia.org/wiki/阿凡达（电影）)",
            "https://zh.wikipedia.org/wiki/%E9%98%BF%E5%87%A1%E8%BE%BE%EF%BC%88%E7%94%B5%E5%BD%B1%EF%BC%89",
        ),
        ("https://co\u00adoperate.example/x", "https://cooperate.example/x"),  # a soft hyphen goes (R6-03)
        ("https://bü%63her.example/x", "https://xn--bcher-kva.example/x"),  # the host's escapes read first (R7-01)
        ("https://docs.example%2Farchive/item", "https://docs.example%2Farchive/item"),  # no other address (R8-02)
        ("https://example.com/@alice\u3002另见", "https://example.com/@alice"),  # "@" in a path (R7-03)
        (
            '[影片](https://zh.wikipedia.org/wiki/阿凡达（电影） "标题")',  # a target before a title (R7-04)
            "https://zh.wikipedia.org/wiki/%E9%98%BF%E5%87%A1%E8%BE%BE%EF%BC%88%E7%94%B5%E5%BD%B1%EF%BC%89",
        ),
    ],
)
def test_a_saved_link_is_the_uri_a_browser_opens_and_the_search_gives_back(
    saver: Saver, run_jobs: Callable[[], None], link: str, stored: str
) -> None:
    receipt = saver.save(f"{link} 记下")
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert saver.rows("SELECT original_url FROM resources WHERE id = %s", item["resource_id"]) == [(stored,)]
    query = {"query": "记下", "mode": "keyword", "scope": "all"}
    found = saver.page.post(SEARCH, json=query, headers=writes(saver.csrf)).json()["results"]
    assert [h["original_url"] for h in found] == [stored]


def test_many_markdown_links_side_by_side_are_counted_fast_and_refused_past_200(saver: Saver) -> None:
    text = ",".join(f"[{i}](https://e.org/{i})" for i in range(5000))  # 5,000 targets, no space between them
    started = time.perf_counter()
    response = saver.post({"input_text": text, "source_kind": "api"})
    assert response.status_code == 422 and response.json()["error"]["details"] == {"fields": ["body.input_text"]}
    assert time.perf_counter() - started < 2.0 and saver.counts() == (0, 0, 0)


def test_a_website_named_by_the_request_is_a_bookmark(saver: Saver, run_jobs: Callable[[], None]) -> None:
    receipt = saver.save("https://e.org/blog/post", hints={"type_hint": "website"})
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert saver.rows("SELECT type, subtype FROM resources WHERE id = %s", item["resource_id"]) == [
        ("website", "bookmark")
    ]


def test_links_set_apart_by_a_full_width_or_no_break_space_are_items_of_their_own(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    """Any space the command bar reads as one ends a link (R5-01): two links a full-width space divides are two items,
    and a no-break space between a link and its words leaves the words as the note."""
    two = saver.save("https://a.example/x\u3000https://b.example/y")
    one = saver.save("https://c.example/z\u00a0备注")
    run_jobs()
    made = {}
    for receipt in (two, one):
        items = saver.status(receipt["ingestion_id"])["items"]
        made[receipt["ingestion_id"]] = [
            saver.rows("SELECT original_url, user_note FROM resources WHERE id = %s", i["resource_id"])[0]
            for i in items
        ]
    assert made[two["ingestion_id"]] == [("https://a.example/x", ""), ("https://b.example/y", "")]
    assert made[one["ingestion_id"]] == [("https://c.example/z", "备注")]


def test_a_retry_that_fails_again_shows_its_own_code_after_the_job_is_gone(saver: Saver, live_db: LiveDatabase) -> None:
    """A first job retried after a final failure fails for good again before it makes anything: the items show the
    new failure's code, not the old one, while the job is there and after it is cleaned away (R5-03)."""

    def admin(job_id: str, action: str) -> None:
        with saver.db.admin() as su:
            su.execute("SELECT set_config('app.instance_admin', 'on', false)")
            su.execute("SELECT * FROM admin_job_action(%s, %s)", (job_id, action))

    def shown() -> tuple[str, list[tuple[str, list[str]]]]:
        status = saver.status(receipt["ingestion_id"])
        return status["status"], [(i["status"], i["warnings"]) for i in status["items"]]

    receipt = saver.save(REPO)
    engine = create_db_engine(live_db.app_url, pool_size=1)
    try:
        for code in ("handler_error", "upstream_timeout"):
            claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST])
            assert claimed is not None and str(claimed.id) == receipt["job_id"]
            assert jobs.fail(engine, claimed, code, retryable=False) == "failed"
            assert shown() == ("failed", [("failed", [code])])
            if code == "handler_error":
                admin(receipt["job_id"], "retry")
    finally:
        engine.dispose()
    with saver.db.admin() as su:
        su.execute("DELETE FROM jobs WHERE id = %s", (receipt["job_id"],))
    assert shown() == ("failed", [("failed", ["upstream_timeout"])])


@pytest.mark.parametrize("text", ["一段笔记 https://e.org/n", "一段没有链接的笔记"])
def test_a_note_named_by_the_request_without_a_subtype_is_a_snippet(
    saver: Saver, run_jobs: Callable[[], None], text: str
) -> None:
    receipt = saver.save(text, hints={"type_hint": "note"})
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert item["resource_type"] == "note"
    assert saver.rows("SELECT type, subtype FROM resources WHERE id = %s", item["resource_id"]) == [("note", "snippet")]


@pytest.mark.parametrize(
    ("link", "stored", "kind"),
    [
        ("https://www.youtube\uff0ecom/watch?v=abc", "https://www.youtube.com/watch?v=abc", ("website", "video")),
        ("https://gitee\uff0ecom/group/project", "https://gitee.com/group/project", ("project", None)),
        ("https://www\u3002youtube\u3002com/watch?v=abc", "https://www.youtube.com/watch?v=abc", ("website", "video")),
        ("https://\u1d4dithub.com/o/r", "https://github.com/o/r", ("project", None)),  # R7-05
        (
            "[https://github.com/owner/repo](https://github.com/owner/repo)",  # one item, the target (R8-01)
            "https://github.com/owner/repo",
            ("project", None),
        ),
        ("https://www.youtube.com./watch?v=abc", "https://www.youtube.com./watch?v=abc", ("website", "video")),  # R8-03
        (
            "[https://github.com/owner/repo](git@github.com:owner/repo.git)",  # a git target (re-check 3)
            "https://github.com/owner/repo",
            ("project", None),
        ),
    ],
)
def test_a_link_s_type_is_read_from_the_host_it_is_saved_with(
    saver: Saver, run_jobs: Callable[[], None], link: str, stored: str, kind: tuple[str, str | None]
) -> None:
    """A full-width dot in a video site's or a forge's host: saved with the plain host, and typed by it (R6-02)."""
    receipt = saver.save(link)
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert item["resource_type"] == kind[0]
    assert saver.rows("SELECT original_url, type, subtype FROM resources WHERE id = %s", item["resource_id"]) == [
        (stored, *kind)
    ]


@pytest.mark.parametrize("held", ["the ingestion", "the ingestion and its items"])
def test_a_last_lease_reaped_while_the_worker_writes_back_is_left_to_the_next_round(
    saver: Saver, live_db: LiveDatabase, held: str
) -> None:
    """The worker holds the ingestion's rows, writing back, when its last lease has run out and the reaper comes: the
    reaper does not wait on them (nor in a circle with the worker, R8-04): it leaves the job, its record rolled back,
    and takes it on the next round, once the worker has lost its lease (closing check F2, F3)."""
    receipt = saver.save(REPO)
    ws, ingestion = saver.account.workspace_id, uuid.UUID(receipt["ingestion_id"])
    with saver.db.admin() as su:
        su.execute("UPDATE jobs SET attempt = max_attempts - 1 WHERE id = %s", (receipt["job_id"],))
    engine = create_db_engine(live_db.app_url, pool_size=3)
    try:
        claimed = jobs.claim(engine, ws, [pipeline.INGEST])
        assert claimed is not None
        holding, release = threading.Event(), threading.Event()
        outcomes: list[object] = []

        def write(w: jobs.Writes) -> None:
            if held == "the ingestion":
                w.execute(sql("SELECT 1 FROM ingestions WHERE id = :id FOR UPDATE"), {"id": ingestion})
            else:
                pipeline._make(w, ws, ingestion)
            holding.set()
            assert release.wait(5)
            if held == "the ingestion":
                pipeline._make(w, ws, ingestion)

        def work() -> None:
            try:
                jobs.complete(engine, claimed, write)
                outcomes.append("completed")
            except jobs.LeaseLost:
                outcomes.append("lease lost")

        worker_thread = threading.Thread(target=work)
        worker_thread.start()
        assert holding.wait(10)
        with saver.db.admin() as su:  # the lease runs out now, while the worker holds the rows
            su.execute("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s", (claimed.id,))
        started = time.perf_counter()
        assert jobs.reap(engine, ws) == []  # left to the next round, without waiting for the worker
        assert time.perf_counter() - started < 2.0
        assert saver.rows("SELECT state FROM jobs WHERE id = %s", claimed.id) == [("running",)]
        release.set()
        worker_thread.join(20)
        assert outcomes == ["lease lost"]
        assert jobs.reap(engine, ws) == [claimed.id]
    finally:
        release.set()
        engine.dispose()
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [(i["status"], i["warnings"]) for i in status["items"]]) == (
        "failed",
        [("failed", ["lease_expired"])],
    )
    assert saver.rows("SELECT count(*) FROM resources WHERE workspace_id = %s", ws) == [(0,)]


def test_a_last_lease_whose_job_is_held_is_left_to_the_next_round_and_its_record_rolled_back(
    saver: Saver, live_db: LiveDatabase
) -> None:
    """Another transaction holds the job's row (an administrator cancelling it): the reaper writes the ingestion's
    failure, finds the job held, and rolls the record back; once the cancel is in, there is nothing to reap (R8-04)."""
    receipt = saver.save(REPO)
    ws = saver.account.workspace_id
    with saver.db.admin() as su:
        su.execute("UPDATE jobs SET attempt = max_attempts - 1 WHERE id = %s", (receipt["job_id"],))
    engine = create_db_engine(live_db.app_url, pool_size=2)
    try:
        claimed = jobs.claim(engine, ws, [pipeline.INGEST])
        assert claimed is not None
        with saver.db.admin() as su:
            su.execute("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s", (claimed.id,))
        with saver.db.admin() as holder:
            holder.autocommit = False
            holder.execute("UPDATE jobs SET state = 'cancelled' WHERE id = %s", (claimed.id,))
            assert jobs.reap(engine, ws) == []
            assert saver.rows("SELECT state FROM ingestions WHERE id = %s", receipt["ingestion_id"]) == [("accepted",)]
            assert saver.rows(
                "SELECT state, error_code FROM ingestion_items WHERE ingestion_id = %s", receipt["ingestion_id"]
            ) == [("queued", None)]
            holder.commit()
        assert jobs.reap(engine, ws) == []
    finally:
        engine.dispose()
    assert saver.status(receipt["ingestion_id"])["status"] == "cancelled"


def test_a_first_job_s_failure_takes_the_ingestion_s_row_before_its_items(saver: Saver, live_db: LiveDatabase) -> None:
    """The record of a final failure locks the ingestion's row first, then its items, as the job's own write does:
    while it waits for the row another transaction holds, the items are free (re-check F3)."""
    receipt = saver.save(REPO)
    engine = create_db_engine(live_db.app_url, pool_size=2)
    outcome: list[object] = []
    try:
        claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST])
        assert claimed is not None
        with saver.db.admin() as holder:
            holder.autocommit = False
            holder.execute("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", (receipt["ingestion_id"],))
            pid = holder.execute("SELECT pg_backend_pid()").fetchone()
            assert pid is not None

            def fail() -> None:
                outcome.append(jobs.fail(engine, claimed, "handler_error", retryable=False))

            thread = threading.Thread(target=fail)
            thread.start()
            with saver.db.admin() as watch:
                for _ in range(500):
                    waiting = watch.execute(
                        "SELECT count(*) FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))", (pid[0],)
                    ).fetchone()
                    if waiting and waiting[0] > 0:
                        break
                    time.sleep(0.02)
                else:
                    pytest.fail("the failure's record never waited for the ingestion's row")
            # the items are not held by the waiting record: taken at once, or this raises
            holder.execute(
                "SELECT 1 FROM ingestion_items WHERE ingestion_id = %s FOR UPDATE NOWAIT", (receipt["ingestion_id"],)
            )
            holder.rollback()
        thread.join(20)
    finally:
        engine.dispose()
    assert outcome == ["failed"]
    assert saver.status(receipt["ingestion_id"])["status"] == "failed"


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"input_text": "看看 https://www.youtube.com/watch?v=abc"}, [("website", "video", "https://www.youtube.com/watch?v=abc")]),
        ({"input_text": "https://e.org/"}, [("website", "bookmark", "https://e.org/")]),
        ({"input_text": "https://e.org/a https://github.com/o/r"}, [("article", None, "https://e.org/a"),
                                                                   ("project", None, "https://github.com/o/r")]),
        ({"input_text": "  \n第一行\n第二行"}, [("note", "snippet", "第一行")]),
        ({"input_text": " \n\t "}, [("note", "snippet", "…")]),  # no line that is not blank
        ({"input_text": "x" * 600}, [("note", "snippet", "x" * 499 + "…")]),
        ({"input_text": "https://e.org/a", "options": {"fetch_content": False}}, [("website", "bookmark", "https://e.org/a")]),
        ({"input_text": "一段 https://e.org/n", "hints": {"type_hint": "note"}}, [("note", "snippet", "https://e.org/n")]),
        ({"input_text": "https://e.org/v", "hints": {"type_hint": "website", "subtype": "video"}},
         [("website", "video", "https://e.org/v")]),
    ],
)  # fmt: skip
def test_an_item_shows_before_the_worker_the_type_and_title_the_worker_gives_it(
    saver: Saver,
    run_saves: Callable[[], None],
    run_jobs: Callable[[], None],
    body: dict[str, Any],
    expected: list[tuple[str, str | None, str]],
) -> None:
    """getIngestion before the first job ran, and after: the same type, subtype and title (ADR-037); once its page is
    read, an article is titled by it (ADR-059)."""
    receipt = saver.save(body.pop("input_text"), **body)

    def shown() -> list[tuple[str, str | None, str]]:
        items = saver.status(receipt["ingestion_id"])["items"]
        return [(i["resource_type"], i["resource_subtype"], i["title"]) for i in items]

    assert shown() == expected
    run_saves()
    assert shown() == expected
    status = saver.status(receipt["ingestion_id"])
    made = [
        saver.rows("SELECT type, subtype, title FROM resources WHERE id = %s", i["resource_id"])[0]
        for i in status["items"]
    ]
    assert made == expected
    run_jobs()
    assert shown() == [(kind, sub, PAGE_TITLE if kind == "article" else title) for kind, sub, title in expected]


def test_an_item_that_failed_before_its_resource_was_made_keeps_its_type(saver: Saver, live_db: LiveDatabase) -> None:
    receipt = saver.save("https://www.youtube.com/watch?v=abc")
    engine = create_db_engine(live_db.app_url, pool_size=1)
    try:
        claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST])
        assert claimed is not None
        assert jobs.fail(engine, claimed, "handler_error", retryable=False) == "failed"
    finally:
        engine.dispose()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert (item["status"], item["resource_id"], item["resource_type"], item["resource_subtype"]) == (
        "failed",
        None,
        "website",
        "video",
    )


def test_a_token_reads_the_progress_and_types_but_no_title(
    saver: Saver, live_app: FastAPI, run_jobs: Callable[[], None]
) -> None:
    """Titles are content: a browser session gets them, a token does not, whatever its scopes (ADR-037)."""
    receipt = saver.save("私人的一段文字\n第二行")
    issued = saver.page.post(
        "/api/v1/tokens",
        json={"name": "mcp", "scopes": ["jobs:read", "resource:read"], "expires_at": "2099-01-01T00:00:00Z"},
        headers=writes(saver.csrf),
    )
    assert issued.status_code == 201, issued.text
    client = TestClient(live_app)
    for when in ("before", "after"):
        if when == "after":
            run_jobs()
        response = client.get(f"{PATH}/{receipt['ingestion_id']}", headers=bearer(issued.json()["token"]))
        assert response.status_code == 200
        (item,) = saver.contract.check("getIngestion", response)["items"]
        assert (item["resource_type"], item["resource_subtype"], item["title"]) == ("note", "snippet", None), when
        assert "私人" not in response.text, when
        (mine,) = saver.status(receipt["ingestion_id"])["items"]
        assert mine["title"] == "私人的一段文字", when


def test_a_made_item_shows_its_resource_s_type_and_title_as_they_are_now(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    """Once made, an item is its resource: a later stage that changes its type or title shows (ADR-037)."""
    receipt = saver.save("https://e.org/a")
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    with saver.db.admin() as su:
        su.execute(
            "UPDATE resources SET type = 'website', subtype = 'video', title = '真正的标题' WHERE id = %s",
            (item["resource_id"],),
        )
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert (item["resource_type"], item["resource_subtype"], item["title"]) == ("website", "video", "真正的标题")
