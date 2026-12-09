"""T002's evaluation in development (ADR-044 point 4, docs/19): the explicit-tag retention rate on the real pipeline.

Every input of contracts/vectors/intent_split.json is saved through the API, each by an account of its own (a tag keeps
the name it was first written with in a workspace, and a link saved before would be merged into), and its jobs are run
as the worker runs them, the fetch stage too (conftest.stages). The save must make what the vector says, not what it
happened to make (slice 4 R1-02): a resource for each link, in the order written, its URL the vector's as the save opens
it (`links.canonical_url`), or, with no link, one resource of the text's own content. Then each #tag the vector names
must be a user tag, as written, of every one of them; each a link made must have the vector's note, and a text without a
link must be its own content, the request's note its only note. The rate is the tags kept over the tags named, once per
item: 100% is the bar, over at least as many tags as the vectors name (every save made something)."""

import json
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from conftest import ROOT, Account, Contract, LiveDatabase, browser, sign_in
from fastapi import FastAPI
from test_ingestions_api import Saver
from test_intent_tags_api import run_jobs, tags_of

from app import links, worker

__all__ = ["run_jobs"]  # a fixture
CASES: list[dict[str, Any]] = json.loads((ROOT / "contracts/vectors/intent_split.json").read_text(encoding="utf-8"))[
    "cases"
]
# A link the save reads whose URL is no URI, which the vector does not list: it takes the pipe right after it, and the
# host then holds one (the vector's own words). The save keeps it as written.
UNLISTED = {"|https://example.org| 表格": ["https://example.org|"]}
# The articles whose link the fetcher refuses as written (ADR-047 point 2: a host with %2F in it, a port it does not
# fetch): the save keeps each, its item and resource needing action (FETCH_BLOCKED, ADR-050 point 4), its tags and note
# kept all the same. Every other item ends succeeded, or as a duplicate (the link above makes no article: not fetched).
REFUSED = {"https://docs.example%2Farchive/item 看 #收藏", "https://[2001:DB8::1]:8080/文档 看 #存档"}
STORED = """SELECT r.original_url, r.user_note, s.raw_input, r.type, r.subtype FROM resources r
            JOIN resource_sources s ON s.workspace_id = r.workspace_id AND s.resource_id = r.id WHERE r.id = %s"""


def test_every_tag_the_vectors_write_is_kept_by_the_real_pipeline_with_every_note(
    live_app: FastAPI,
    live_db: LiveDatabase,
    make_account: Callable[..., Account],
    contract: Contract,
    run_jobs: Callable[[], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert {case["input"] for case in CASES} >= REFUSED  # each one the vectors' own
    named = kept = 0
    wrong: list[tuple[str, Any, Any]] = []  # the input, what was stored, what the vector says
    for case in CASES:
        account = make_account()
        # the worker takes this save's workspace alone: walking every workspace the session has made, 49 times over,
        # made the evaluation 91 s of G6 on the VM (8 s run alone), and CI's G3 and G6 job ran past its 40 minutes
        alone = [uuid.UUID(str(account.workspace_id))]
        monkeypatch.setattr(worker, "_workspaces", lambda _engine, alone=alone: alone)
        page = browser(live_app)
        saver = Saver(page, sign_in(page, account), account, live_db, contract)
        receipt = saver.save(case["input"])
        run_jobs()
        items = saver.status(receipt["ingestion_id"])["items"]
        if case["input"] in REFUSED:
            assert [(item["status"], item["warnings"]) for item in items] == [("needs_action", ["FETCH_BLOCKED"])], (
                case["input"]
            )
        else:
            assert items and all(item["status"] in ("succeeded", "duplicate") for item in items), case["input"]
        resources = [item["resource_id"] for item in items]  # every item, as the receipt has them (slice 4 R3-01)
        made = saver.rows("SELECT id::text FROM resources WHERE workspace_id = %s", account.workspace_id)
        assert sorted(made) == sorted({(str(resource),) for resource in resources}), case["input"]  # no more (R4-02)
        rows = [saver.rows(STORED, resource) for resource in resources]
        assert all(len(row) == 1 for row in rows), case["input"]  # one source each
        urls = [url for ((url, *_),) in rows]
        if case["input"] in UNLISTED:
            assert urls == UNLISTED[case["input"]]
        elif case["resource_urls"]:
            assert [url and links.canonical_url(url) for url in urls] == case["resource_urls"], case["input"]
        else:  # one item and its resource, a snippet of the text's own (D07; slice 4 R2-01)
            assert len(items) == 1 and urls == [None] and rows[0][0][3:] == ("note", "snippet"), case["input"]
        for resource, ((url, note, raw, *_),) in zip(resources, rows, strict=True):
            stored = {name for name, source in tags_of(saver, resource) if source == "user"}
            named += len(case["explicit_tags"])
            kept += len(set(case["explicit_tags"]) & stored)
            if url is not None and (note or "") != case["user_note"]:
                wrong.append((case["input"], note, case["user_note"]))
            if url is None and ((note or "") != "" or raw != case["input"]):
                wrong.append((case["input"], (note, raw), ("", case["input"])))
    assert wrong == []
    assert kept == named >= sum(len(case["explicit_tags"]) for case in CASES) > 0  # 100%, over every tag named
    print(f"explicit tags kept: {kept}/{named} over {len(CASES)} inputs")  # the evidence's numbers (pytest -s)
