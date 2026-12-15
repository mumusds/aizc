"""A save's #tags and note (T002, ADR-044) against the live database: the tags written in the text are stored as the
user's on every resource the save makes, the rest but its links is the note, and the receipt shows each item's
resource's user tags once it has one (browser sessions only)."""

from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any

import pytest
from conftest import Account, Contract, LiveDatabase, Stages, bearer, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text as sql
from test_ingestions_api import PATH, Saver

from app import worker
from app.api.ingestions import FETCH_KEY_ENDS, READ_STATUS
from app.db import create_db_engine, set_context

ACCEPTANCE = "#ai 编程笔记 https://github.com/xxx/xxx"  # T002's acceptance input


@pytest.fixture
def saver(live_app: FastAPI, live_db: LiveDatabase, make_account: Callable[..., Account], contract: Contract) -> Saver:
    account = make_account()
    page = browser(live_app)
    return Saver(page, sign_in(page, account), account, live_db, contract)


@pytest.fixture
def run_jobs(live_db: LiveDatabase, stages: Stages) -> Iterator[Callable[[], None]]:
    """Runs the save's stages (conftest.stages: the fetch stage too) until no job is left to take."""
    engine = create_db_engine(live_db.app_url, pool_size=2)
    handlers = stages(engine)

    def run() -> None:
        while worker.cycle(engine, handlers, timedelta(seconds=30)):
            pass

    yield run
    engine.dispose()


def tags_of(saver: Saver, resource: str) -> list[tuple[str, str]]:
    return [
        (name, source)
        for name, source in saver.rows(
            """SELECT t.name, rt.assignment_source FROM resource_tags rt JOIN tags t ON t.id = rt.tag_id
               WHERE rt.resource_id = %s ORDER BY t.normalized_name COLLATE "C", rt.assignment_source""",
            resource,
        )
    ]


def test_the_acceptance_input_keeps_its_tag_and_the_words_as_its_note(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    receipt = saver.save(ACCEPTANCE)
    (before,) = saver.status(receipt["ingestion_id"])["items"]
    assert (before["status"], before["tags"]) == ("queued", None)  # no resource yet: no tags
    run_jobs()
    (after,) = saver.status(receipt["ingestion_id"])["items"]
    assert (after["status"], after["tags"]) == ("succeeded", ["ai"])
    assert saver.rows("SELECT user_note FROM resources WHERE id = %s", after["resource_id"]) == [("编程笔记",)]
    assert tags_of(saver, after["resource_id"]) == [("ai", "user")]
    assert saver.rows("SELECT raw_input FROM resource_sources WHERE resource_id = %s", after["resource_id"]) == [
        (ACCEPTANCE,)
    ]  # the input as written, kept apart from the note


def test_every_item_gets_the_text_s_tags_then_the_request_s_each_once_in_their_keys_order(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    receipt = saver.save(
        "#Rust 两篇一起看 https://e.org/a https://e.org/b #AI", hints={"tags": ["ai", "向量", "  ", "RUST"]}
    )
    run_jobs()
    after = saver.status(receipt["ingestion_id"])["items"]
    assert [item["tags"] for item in after] == [["AI", "Rust", "向量"]] * 2  # "  " has no name: no tag
    for item in after:
        assert tags_of(saver, item["resource_id"]) == [("AI", "user"), ("Rust", "user"), ("向量", "user")]
        assert saver.rows("SELECT user_note FROM resources WHERE id = %s", item["resource_id"]) == [("两篇一起看",)]


def test_a_merged_item_shows_its_resource_s_user_tags_once_made(saver: Saver, run_jobs: Callable[[], None]) -> None:
    saver.save("https://e.org/m #旧")
    run_jobs()
    again = saver.save("#新 https://e.org/m")
    run_jobs()
    (after,) = saver.status(again["ingestion_id"])["items"]
    assert (after["status"], after["tags"]) == ("duplicate", ["新", "旧"])
    with saver.db.admin() as su:  # a model's tag on it is no user's: not shown (ADR-044 point 3)
        su.execute(
            "INSERT INTO tags(workspace_id, name, normalized_name) VALUES (%s, '模型的', '模型的')",
            (saver.account.workspace_id,),
        )
        su.execute(
            """INSERT INTO resource_tags(workspace_id, resource_id, tag_id, assignment_source, confidence)
               SELECT workspace_id, %s, id, 'ai', 0.9 FROM tags
               WHERE workspace_id = %s AND normalized_name = '模型的'""",
            (after["resource_id"], saver.account.workspace_id),
        )
    (shown,) = saver.status(again["ingestion_id"])["items"]
    assert shown["tags"] == ["新", "旧"]


def test_a_token_reads_no_tag(saver: Saver, live_app: FastAPI, run_jobs: Callable[[], None]) -> None:
    """Tags come from the content, as titles do: a token gets null whatever its scopes (ADR-037, ADR-044)."""
    receipt = saver.save("#私人标签 https://e.org/t")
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
        (item,) = saver.contract.check("getIngestion", response)["items"]
        assert item["tags"] is None and "私人标签" not in response.text, when
        (mine,) = saver.status(receipt["ingestion_id"])["items"]
        assert mine["tags"] == (None if when == "before" else ["私人标签"]), when


def test_a_text_without_a_link_keeps_its_tags_in_it_and_gets_them_too(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    """A text alone is the content (a snippet), #tags and all; its note stays the request's (ADR-044 point 1)."""
    text = "#rust 所有权的笔记\n借用检查器"
    receipt = saver.save(text, hints={"note": "给自己的"})
    run_jobs()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert (item["resource_type"], item["resource_subtype"], item["title"], item["tags"]) == (
        "note", "snippet", "#rust 所有权的笔记", ["rust"]
    )  # fmt: skip
    assert saver.rows("SELECT user_note FROM resources WHERE id = %s", item["resource_id"]) == [("给自己的",)]
    assert saver.rows("SELECT raw_input FROM resource_sources WHERE resource_id = %s", item["resource_id"]) == [(text,)]


def test_the_receipt_reads_no_input_text_for_tags(saver: Saver, live_db: LiveDatabase) -> None:
    """Tags are the resources' (ADR-044 point 2): a link save's status read takes none of its text (it may be 2 MiB),
    "#" or not."""
    plain, tagged = saver.save("https://e.org/p 备注"), saver.save("https://e.org/q #标签")
    engine = create_db_engine(live_db.app_url, pool_size=1)
    try:
        with engine.begin() as conn:
            set_context(conn, workspace_id=saver.account.workspace_id, user_id=saver.account.user_id)
            read: dict[str, Any] = {
                receipt["ingestion_id"]: conn.execute(
                    sql(READ_STATUS),
                    {
                        "ws": saver.account.workspace_id,
                        "id": receipt["ingestion_id"],
                        "job_key": "",
                        **FETCH_KEY_ENDS,
                        "titles": True,
                    },
                ).one()
                for receipt in (plain, tagged)
            }
    finally:
        engine.dispose()
    assert read[plain["ingestion_id"]].input_text is None
    assert read[tagged["ingestion_id"]].input_text is None
