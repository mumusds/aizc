"""createIngestion and getIngestion against the live database (R001, T001): the receipt right after the write, the
items the worker turns into resources, idempotency under concurrency, and plaintext secrets refused before anything
is written."""

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Account, Contract, LiveDatabase, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import jobs, pipeline, worker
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
        return self.page.post(PATH, content=json.dumps(body), headers=headers | {"Content-Type": "application/json"})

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
def run_jobs(live_db: LiveDatabase) -> Iterator[Callable[[], None]]:
    """Runs the worker's pipeline handlers until no job is left to take."""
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
    assert [(i["status"], i["resource_id"], i["resource_type"]) for i in before["items"]] == [("queued", None, None)]
    (job,) = saver.rows("SELECT id, type, ingestion_id FROM jobs WHERE workspace_id = %s", saver.account.workspace_id)
    assert (str(job[0]), job[1], str(job[2])) == (receipt["job_id"], "ingest", receipt["ingestion_id"])

    run_jobs()
    after = saver.status(receipt["ingestion_id"])
    assert after["status"] == "completed"
    (item,) = after["items"]
    assert (item["status"], item["resource_type"], item["warnings"]) == ("succeeded", "project", [])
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
    assert notes == ["两个 与 ，都看"] * 2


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
    stored = saver.rows("SELECT raw_payload->>'input_text' FROM ingestions WHERE id = %s", won.json()["ingestion_id"])
    assert stored == [(json.loads(won.request.content)["input_text"],)]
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
        (
            {"generated_content": {"title": "t", "markdown": "m"}, "source_kind": "ai_generated"},
            "body.generated_content",
        ),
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


def test_a_title_is_at_most_500_characters(saver: Saver, run_jobs: Callable[[], None]) -> None:
    long_link = "https://example.com/" + "a" * 600
    receipt = saver.save(long_link)
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    ((title, url),) = saver.rows("SELECT title, original_url FROM resources WHERE id = %s", item["resource_id"])
    assert (len(title), title[-1], url) == (500, "…", long_link)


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
    it as it is."""
    receipt = saver.save(REPO)
    with saver.db.admin() as su:
        su.execute("UPDATE ingestions SET state = 'cancelled' WHERE id = %s", (receipt["ingestion_id"],))
    run_jobs()
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [i["status"] for i in status["items"]]) == ("cancelled", ["queued"])
    assert saver.rows("SELECT count(*) FROM resources WHERE workspace_id = %s", saver.account.workspace_id) == [(0,)]
