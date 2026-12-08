"""T002's evaluation in development (ADR-044 point 4, docs/19): the explicit-tag retention rate on the real pipeline.

Every input of contracts/vectors/intent_split.json is saved through the API, each by an account of its own (a tag keeps
the name it was first written with in a workspace, and a link saved before would be merged into), and its ingest job is
run. Then each #tag the vector names must be a user tag, as written, of every resource the save made; each resource a
link made must have the vector's note, and a text without a link must be its own content, the request's note its only
note. The rate is the tags kept over the tags named, once per resource: 100% is the bar, over at least as many tags as
the vectors name (every save made something)."""

import json
from collections.abc import Callable
from typing import Any

from conftest import ROOT, Account, Contract, LiveDatabase, browser, sign_in
from fastapi import FastAPI
from test_ingestions_api import Saver
from test_intent_tags_api import run_jobs, tags_of

__all__ = ["run_jobs"]  # a fixture
CASES: list[dict[str, Any]] = json.loads((ROOT / "contracts/vectors/intent_split.json").read_text(encoding="utf-8"))[
    "cases"
]


def test_every_tag_the_vectors_write_is_kept_by_the_real_pipeline_with_every_note(
    live_app: FastAPI,
    live_db: LiveDatabase,
    make_account: Callable[..., Account],
    contract: Contract,
    run_jobs: Callable[[], None],
) -> None:
    named = kept = 0
    wrong: list[tuple[str, Any, Any]] = []  # the input, what was stored, what the vector says
    for case in CASES:
        account = make_account()
        page = browser(live_app)
        saver = Saver(page, sign_in(page, account), account, live_db, contract)
        receipt = saver.save(case["input"])
        run_jobs()
        items = saver.status(receipt["ingestion_id"])["items"]
        assert items and all(item["status"] in ("succeeded", "duplicate") for item in items), case["input"]
        for resource in dict.fromkeys(item["resource_id"] for item in items):
            stored = {name for name, source in tags_of(saver, resource) if source == "user"}
            named += len(case["explicit_tags"])
            kept += len(set(case["explicit_tags"]) & stored)
            ((url, note, raw),) = saver.rows(
                """SELECT r.original_url, r.user_note, s.raw_input FROM resources r
                   JOIN resource_sources s ON s.workspace_id = r.workspace_id AND s.resource_id = r.id
                   WHERE r.id = %s""",
                resource,
            )
            if url is not None and (note or "") != case["user_note"]:
                wrong.append((case["input"], note, case["user_note"]))
            if url is None and ((note or "") != "" or raw != case["input"]):
                wrong.append((case["input"], (note, raw), ("", case["input"])))
    assert wrong == []
    assert kept == named >= sum(len(case["explicit_tags"]) for case in CASES) > 0  # 100%, over every tag named
    print(f"explicit tags kept: {kept}/{named} over {len(CASES)} inputs")  # the evidence's numbers (pytest -s)
