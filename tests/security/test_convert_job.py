"""The convert job (T033, ADR-083 point 3) against the live database, the parsing child and an object store in the
test's own directory: an uploaded Markdown, HTML or text file becomes its document's first content version (checked
whole, validated, by the parser, titled by the file's name), the document ready and its item succeeded; an old Word
file is kept and not read; what the child or the store cannot do is tried again or fails the job, and a conversion
failed for good leaves the document its original alone, its item succeeded with FILE_UNREADABLE (failed, when the
original can no longer be had). A document's images are never fetched."""

import hashlib
import io
import random
import threading
import time
import uuid
import zipfile
from collections.abc import Callable
from datetime import UTC, timedelta
from pathlib import Path
from typing import Any

import compound_files
import pytest
from pypdf import PdfReader, PdfWriter
from sqlalchemy import Engine
from test_cancel_retry_api import Background, cancel
from test_fetch_job import admin_job
from test_ingestions_api import Saver
from test_refresh_api import behind, code, refresh
from test_save_files import app, documents, engine, save, saver, uploaded

from app import converting, fetching, jobs, pipeline, structuring, uploads, worker
from app.config import AppConfig
from app.content import canonical, extract, sandbox, structure

__all__ = ["app", "engine", "saver"]  # fixtures
MARKDOWN = "# 标题\n\n正文第一段。\n\n- 一\n- 二\n\n[相对](notes/a.md) 与 [绝对](https://example.org/x)\n"


@pytest.fixture
def config(live_config: AppConfig, tmp_path: Path) -> AppConfig:
    return live_config.model_copy(update={"object_store_path": tmp_path / "objects"})  # the app's store (app)


@pytest.fixture
def run(engine: Engine, config: AppConfig) -> Callable[..., None]:
    """Runs the save jobs, then the convert jobs (`converts`: the convert handler's turns at most), each until none is
    left to take now."""
    converts = {converting.CONVERT: converting.handler(config, engine)}

    def go(converts_run: int = 10) -> None:
        while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
            pass
        for _ in range(converts_run):
            if not worker.cycle(engine, converts, timedelta(seconds=30)):
                break

    return go


def saved(saver: Saver, run: Callable[..., None], data: bytes, name: str) -> tuple[str, str]:
    """A file uploaded and saved, its document made (its convert job queued, not run): the save and the file."""
    file = uploaded(saver, data, name)
    response = save(saver, [file])
    assert response.status_code == 202, response.text
    run(converts_run=0)
    return str(response.json()["ingestion_id"]), file


def job_of(saver: Saver) -> tuple[Any, ...]:
    """The workspace's one convert job: id, state, attempt, error code."""
    (row,) = saver.rows(
        "SELECT id, state, attempt, error_code FROM jobs WHERE workspace_id = %s AND type = 'convert'",
        saver.account.workspace_id,
    )
    return row


def document_of(saver: Saver) -> tuple[Any, ...]:
    """The workspace's one document: id, processing state, current version, revision, language, title."""
    (row,) = saver.rows(
        """SELECT id, processing_state, current_version_id, revision, content_language, title FROM resources
           WHERE workspace_id = %s AND type = 'document'""",
        saver.account.workspace_id,
    )
    return row


def versions(saver: Saver) -> list[tuple[Any, ...]]:
    """id, resource, raw artifact, document, content hash, source hash, parser, pipeline, status, author."""
    return saver.rows(
        """SELECT id, resource_id, raw_artifact_id, canonical_ast, content_hash, source_hash, parser_version,
                  pipeline_version, status, author_kind
           FROM content_versions WHERE workspace_id = %s""",
        saver.account.workspace_id,
    )


def item_of(saver: Saver, ingestion: str) -> tuple[str, str, list[str]]:
    """The save's state on its receipt (checked against the contract), its one item's state and warnings."""
    status = saver.status(ingestion)
    (item,) = status["items"]
    return status["status"], item["status"], item["warnings"]


def shape(document: dict[str, Any]) -> list[tuple[str, str]]:
    return [(block["type"], block["text"]) for block in canonical.walk(document["blocks"])]


def admin(saver: Saver, sql: str, *params: Any) -> None:
    with saver.db.admin() as su:
        su.execute(sql, params)


def due_now(saver: Saver) -> None:
    admin(
        saver,
        "UPDATE jobs SET next_run_at = now() WHERE workspace_id = %s AND type = 'convert' AND state = 'retry_wait'",
        saver.account.workspace_id,
    )


def unreadable(saver: Saver, ingestion: str, code: str, attempt: int = 1) -> None:
    """The conversion failed for good with `code`: the document partial with no version, its item succeeded with
    FILE_UNREADABLE, the save completed."""
    assert job_of(saver)[1:] == ("failed", attempt, code)
    assert (document_of(saver)[1:3], versions(saver)) == (("partial", None), [])
    assert item_of(saver, ingestion) == ("completed", "succeeded", [pipeline.FILE_UNREADABLE])


def test_a_markdown_file_becomes_its_document_s_first_version_titled_by_its_name(
    saver: Saver, run: Callable[..., None]
) -> None:
    ingestion, file = saved(saver, run, MARKDOWN.encode(), "会议记录.md")
    assert item_of(saver, ingestion) == ("processing", "processing", [])  # the item waits for its conversion
    resource, _, _, revision, _, _ = document_of(saver)
    run()
    ((made_id, owner, raw, made, content_hash, source_hash, parser, pipe, status, author),) = versions(saver)
    ((sha, came),) = saver.rows("SELECT sha256, created_at FROM artifacts WHERE id = %s", uuid.UUID(file))
    assert (owner, raw, source_hash, status, author) == (resource, uuid.UUID(file), sha, "validated", "parser")
    assert (parser, pipe) == (converting.ENTRIES["text/markdown"][1], "rules/1")
    assert parser.startswith("convert/1 markdown-it-py/")
    assert canonical.document_hash(made) == content_hash
    canonical.checked(made)
    assert (made["title"], made["language"]) == ("会议记录", "")  # the file's name, not its first heading
    assert made["source"] == {"kind": "manual", "url": None, "author": None, "published_at": None,
                              "captured_at": came.astimezone(UTC).isoformat()}  # fmt: skip
    assert shape(made) == [("heading", "标题"), ("paragraph", "正文第一段。"), ("list", ""), ("list_item", "一"),
                           ("list_item", "二"), ("paragraph", "相对 与 绝对")]  # fmt: skip
    # a relative link has no address (the file has none of its own); an absolute one is kept
    assert made["blocks"][-1]["attrs"]["marks"] == [
        {"type": "link", "start": 5, "end": 7, "href": "https://example.org/x"}
    ]
    assert document_of(saver)[1:] == ("ready", made_id, revision + 1, None, "会议记录")
    assert saver.rows("SELECT artifact_id, role FROM version_artifacts WHERE version_id = %s", made_id) == [
        (uuid.UUID(file), "source")
    ]
    assert item_of(saver, ingestion) == ("completed", "succeeded", [])
    assert saver.rows(
        "SELECT payload, dedupe_key FROM jobs WHERE workspace_id = %s AND type = 'structure'",
        saver.account.workspace_id,
    ) == [
        (
            {"resource_id": str(resource), "version_id": str(made_id), "requested_by": str(saver.account.user_id)},
            f"structure:{made_id}:{structuring.PROMPT_VERSION}",
        )
    ]  # the next stage (ADR-062)


@pytest.mark.parametrize("base", ["", '<base href="https://e.org/dir/">'], ids=["no base", "an absolute base"])
def test_an_html_file_is_cleaned_with_no_address_of_its_own(saver: Saver, run: Callable[..., None], base: str) -> None:
    """ADR-083 point 3: an uploaded HTML file has no address of its own, its <base> none either (round 8's
    follow-up): a relative link or image has no address; an absolute one is kept."""
    page = (
        f'<html lang="en"><head>{base}<title>Its own title</title><script>alert(1)</script></head><body>'
        '<p>Body <a href="rel.html">near</a> and <a href="https://example.org/far">far</a></p>'
        '<img src="pic.png" alt="near one"><img src="https://img.example.org/a.png" alt="far one"></body></html>'
    )
    saved(saver, run, page.encode(), "page.html")
    revision = document_of(saver)[3]
    run()
    ((made_id, *_, made, _, _, parser, _, _, _),) = versions(saver)
    assert parser == converting.ENTRIES["text/html"][1]
    assert (made["title"], made["language"]) == ("page", "en")
    assert shape(made) == [("paragraph", "Body near and far"), ("image", ""), ("image", "")]
    assert made["blocks"][0]["attrs"]["marks"] == [
        {"type": "link", "start": 14, "end": 17, "href": "https://example.org/far"}
    ]
    near, far = (block["attrs"] for block in made["blocks"][1:])
    assert (near, far) == (
        {"image_state": "missing", "artifact_id": None, "alt": "near one"},
        {"image_state": "missing", "artifact_id": None, "alt": "far one", "src": "https://img.example.org/a.png"},
    )
    assert "alert" not in str(made)
    assert document_of(saver)[1:5] == ("ready", made_id, revision + 1, "en")


NAVIGATED = (
    b"<!-- saved from the web -->\n<!DOCTYPE html><html><body><nav>Home | Archive | About</nav>"
    b"<article><p>The body of the page, long enough to be all of it.</p></article></body></html>"
)


def test_an_html_file_s_extraction_records_what_its_cleaning_removed_and_its_original_holds_it(
    saver: Saver, run: Callable[..., None]
) -> None:
    """ADR-083 point 3 (R5-01): D10's layers kept as the web extraction keeps them (ADR-056 point 4). The version the
    conversion makes is the extraction, by the parser, from the file; its cleaning report lists the navigation removed
    by its rule, its place in the file and its length, not its text, which stays in the original, downloaded as it was
    uploaded. A page led by a comment, named .txt, is read as HTML, not as lines of markup (R5-04)."""
    _, file = saved(saver, run, NAVIGATED, "page.txt")
    run()
    ((made_id, _, raw, made, _, source_hash, parser, pipe, status, author),) = versions(saver)
    assert (raw, source_hash, parser, pipe, status, author) == (
        uuid.UUID(file), hashlib.sha256(NAVIGATED).hexdigest(), converting.ENTRIES["text/html"][1], "rules/1",
        "validated", "parser",
    )  # fmt: skip
    assert shape(made) == [("paragraph", "The body of the page, long enough to be all of it.")]
    ((report,),) = saver.rows("SELECT cleaning_report FROM content_versions WHERE id = %s", made_id)
    assert report["removed"] == [
        {"rule": "tag:nav", "locator": "html > body > nav", "chars": len("Home | Archive | About")}
    ]
    assert "Archive" not in str(report)
    downloaded = saver.page.get(f"/api/v1/assets/{file}")
    assert (downloaded.status_code, downloaded.content) == (200, NAVIGATED)


def test_a_text_file_s_lines_that_are_not_blank_are_its_paragraphs(saver: Saver, run: Callable[..., None]) -> None:
    saved(saver, run, "\ufefffirst line\r\n\r\n  second  line  \rthird\n \n".encode(), "notes.txt")  # a BOM first
    run()
    ((*_, made, _, _, parser, _, _, _),) = versions(saver)
    assert parser == "convert/1 text"
    assert [(b["type"], b["text"], b["origin"], b["attrs"]) for b in made["blocks"]] == [
        ("paragraph", "first line", {"locator": "line:1"}, {}),
        ("paragraph", "second  line", {"locator": "line:3"}, {}),
        ("paragraph", "third", {"locator": "line:4"}, {}),
    ]
    assert [b["id"] for b in made["blocks"]] == ["b_1", "b_2", "b_3"]


def test_an_old_word_file_is_kept_and_not_read(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    ingestion, file = saved(saver, run, compound_files.doc(), "旧版.doc")

    def no_child(entry: str, data: bytes, wall_s: float) -> Any:
        raise AssertionError("an old Word file went to the child")

    monkeypatch.setattr(sandbox, "run", no_child)
    run()
    assert job_of(saver)[1:] == ("succeeded", 1, None)
    assert (document_of(saver)[1:3], document_of(saver)[5], versions(saver)) == (("partial", None), "旧版", [])
    assert item_of(saver, ingestion) == ("completed", "succeeded", [converting.DOC_LEGACY])
    shown = saver.page.get(f"/api/v1/resources/{document_of(saver)[0]}")
    assert saver.contract.check("getResource", shown)["original_asset_id"] == file  # its original still to be had
    downloaded = saver.page.get(f"/api/v1/assets/{file}")
    assert (downloaded.status_code, downloaded.content) == (200, compound_files.doc())  # R4-04


@pytest.mark.parametrize(
    ("data", "name", "code"),
    [
        (b">" * 120 + b" deep", "deep.md", canonical.LIMIT),  # nested past the parser's bound
        (b"line\n" * (canonical.MAX_BLOCKS + 1), "long.txt", canonical.LIMIT),
        ("字".encode() * 200_001, "one.txt", canonical.LIMIT),
    ],
    ids=["nested", "too many blocks", "too long a block"],
)
def test_a_file_the_child_refuses_ends_its_item_unreadable_at_once(
    saver: Saver, run: Callable[..., None], data: bytes, name: str, code: str
) -> None:
    ingestion, _ = saved(saver, run, data, name)
    run()
    unreadable(saver, ingestion, code)


def test_a_child_out_of_time_is_tried_again_then_ends_unreadable(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    ingestion, _ = saved(saver, run, b"words", "a.txt")
    monkeypatch.setattr(converting, "WALL_S", 0.001)  # no child starts that soon
    for attempt in (1, 2):
        run(converts_run=1)
        assert job_of(saver)[1:] == ("retry_wait", attempt, "PARSER_TIMEOUT")
        assert item_of(saver, ingestion) == ("processing", "processing", [])  # the item waits on
        due_now(saver)
    run(converts_run=1)
    unreadable(saver, ingestion, "PARSER_TIMEOUT", attempt=3)


def test_a_store_that_cannot_be_read_is_tried_again_then_fails_its_item(
    saver: Saver, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    """ADR-083 point 3 (R3-05): the store still unread once the tries are used up, the original cannot be downloaded
    now, so the item does not say it was kept: failed (ITEM_FAILED), the document partial with no version, the save
    failed. The store back, an administrator's retry converts the file and the item succeeds."""
    ingestion, _ = saved(saver, run, b"words", "a.txt")
    unstored = {converting.CONVERT: converting.handler(config.model_copy(update={"object_store_path": None}), engine)}
    for attempt in (1, 2, 3):
        assert worker.cycle(engine, unstored, timedelta(seconds=30))
        assert job_of(saver)[1:] == ("retry_wait" if attempt < 3 else "failed", attempt, "storage_unavailable")
        if attempt < 3:
            assert item_of(saver, ingestion) == ("processing", "processing", [])  # the item waits on
        due_now(saver)
    assert (document_of(saver)[1:3], versions(saver)) == (("partial", None), [])
    assert item_of(saver, ingestion) == ("failed", "failed", [pipeline.ITEM_FAILED])
    assert items_of(saver) == [("failed", pipeline.ITEM_FAILED, [])]
    admin_job(saver, job_of(saver)[0], "retry")
    run()
    assert items_of(saver) == [("succeeded", None, [])]
    assert (item_of(saver, ingestion)[0], document_of(saver)[1]) == ("completed", "ready")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("UPDATE artifacts SET size_bytes = size_bytes + 1 WHERE id = %s", "original_corrupt"),
        ("UPDATE artifacts SET state = 'quarantined' WHERE id = %s", "original_unavailable"),
    ],
)
def test_a_file_that_cannot_be_had_fails_its_item(
    saver: Saver, run: Callable[..., None], change: str, code: str
) -> None:
    """ADR-083 point 3: the original can no longer be downloaded, so the item does not say it was kept: failed
    (ITEM_FAILED), the document partial with no version, the save failed (its one item); a file no longer available
    is no original to give."""
    ingestion, file = saved(saver, run, b"words", "a.txt")
    admin(saver, change, uuid.UUID(file))
    run()
    assert job_of(saver)[1:] == ("failed", 1, code)
    assert (document_of(saver)[1:3], versions(saver)) == (("partial", None), [])
    assert item_of(saver, ingestion) == ("failed", "failed", [pipeline.ITEM_FAILED])  # its code, its warning
    assert items_of(saver) == [("failed", pipeline.ITEM_FAILED, [])]
    shown = saver.page.get(f"/api/v1/resources/{document_of(saver)[0]}")
    given = saver.contract.check("getResource", shown)["original_asset_id"]
    assert given == (None if code == "original_unavailable" else file)  # corrupt bytes: found so when read (ADR-051)


def items_of(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's items, in the order made: state, error code, warnings."""
    return saver.rows(
        "SELECT state, error_code, warnings FROM ingestion_items WHERE workspace_id = %s ORDER BY ordinal",
        saver.account.workspace_id,
    )


@pytest.mark.parametrize("others", [0, 1], ids=["its one item", "beside another"])
def test_an_administrator_s_retry_that_converts_a_file_once_lost_makes_its_item_succeed(
    saver: Saver, run: Callable[..., None], others: int
) -> None:
    """The file had again (an administrator's), its failed job retried and converted: the item succeeded with that
    run's warnings, the save's state worked out again (failed, or partial beside another item, to completed)."""
    files = [uploaded(saver, f"words {n}".encode(), f"{n}.txt") for n in range(1 + others)]
    response = save(saver, files)
    assert response.status_code == 202, response.text
    ingestion = str(response.json()["ingestion_id"])
    run(converts_run=0)
    admin(saver, "UPDATE artifacts SET state = 'quarantined' WHERE id = %s", uuid.UUID(files[0]))
    run()
    assert saver.status(ingestion)["status"] == ("partial" if others else "failed")
    lost = saver.rows(
        "SELECT id FROM jobs WHERE workspace_id = %s AND type = 'convert' AND state = 'failed'",
        saver.account.workspace_id,
    )
    assert len(lost) == 1
    admin(saver, "UPDATE artifacts SET state = 'available' WHERE id = %s", uuid.UUID(files[0]))
    admin_job(saver, lost[0][0], "retry")
    run()
    assert items_of(saver) == [("succeeded", None, [])] * (1 + others)
    assert saver.status(ingestion)["status"] == "completed"


def convert_job_of(saver: Saver, file: str, ingestion: str | None = None) -> Any:
    """The id of the convert job of the item of `file` (of that save's, when given)."""
    ((job,),) = saver.rows(
        """SELECT j.id FROM jobs j JOIN ingestion_items i ON i.workspace_id = j.workspace_id AND i.id = j.item_id
           WHERE j.workspace_id = %s AND j.type = 'convert' AND i.asset_id = %s
             AND (%s::uuid IS NULL OR j.ingestion_id = %s::uuid)""",
        saver.account.workspace_id, uuid.UUID(file), ingestion, ingestion,
    )  # fmt: skip
    return job


def test_a_cancelled_save_s_item_failed_for_its_original_stays_failed_when_converted_after(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its save cancelled while its other item waited: the job an administrator retries once the file is back converts
    nothing (R7-03: its save looked at first, the converter not run, no version, no structure job) and changes neither
    item."""
    lost, other = uploaded(saver, b"words 0", "0.txt"), uploaded(saver, b"words 1", "1.txt")
    ingestion = str(save(saver, [lost, other]).json()["ingestion_id"])
    run(converts_run=0)
    admin(saver, "UPDATE jobs SET next_run_at = now() + interval '1 hour' WHERE id = %s", convert_job_of(saver, other))
    admin(saver, "UPDATE artifacts SET state = 'quarantined' WHERE id = %s", uuid.UUID(lost))
    run()
    assert [row[:2] for row in items_of(saver)] == [("failed", pipeline.ITEM_FAILED), ("processing", None)]
    assert cancel(saver, ingestion).status_code == 200
    admin(saver, "UPDATE artifacts SET state = 'available' WHERE id = %s", uuid.UUID(lost))
    admin_job(saver, convert_job_of(saver, lost), "retry")
    ran: list[str] = []

    def converter(entry: str, data: bytes, wall_s: float) -> Any:
        ran.append(entry)
        return []

    monkeypatch.setattr(sandbox, "run", converter)
    run()
    assert [row[:2] for row in items_of(saver)] == [("failed", pipeline.ITEM_FAILED), ("cancelled", None)]
    assert saver.status(ingestion)["status"] == "cancelled"
    assert (ran, versions(saver), structure_jobs(saver)) == ([], [], 0)
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", convert_job_of(saver, lost)) == [("succeeded",)]


def test_an_item_failed_for_its_original_ends_succeeded_once_another_save_converted_its_file(
    saver: Saver, run: Callable[..., None]
) -> None:
    """ADR-083 point 3 (round 8's follow-up): the file quarantined before its conversion, the item fails (ITEM_FAILED);
    back, another save of it merges into the document and its own job converts it. An administrator's retry of the
    first job finds the body there: the job succeeds and its item with it, no warning, its save completed (a job never
    succeeds with its item failed, R5-02)."""
    file = uploaded(saver, b"words", "a.txt")
    first = str(save(saver, [file]).json()["ingestion_id"])
    run(converts_run=0)
    admin(saver, "UPDATE artifacts SET state = 'quarantined' WHERE id = %s", uuid.UUID(file))
    run()
    assert item_of(saver, first)[1:] == ("failed", [pipeline.ITEM_FAILED])
    admin(saver, "UPDATE artifacts SET state = 'available' WHERE id = %s", uuid.UUID(file))
    second = str(save(saver, [file]).json()["ingestion_id"])
    run()
    assert (document_of(saver)[1], item_of(saver, second)) == ("ready", ("completed", "duplicate", []))
    job = convert_job_of(saver, file, first)
    admin_job(saver, job, "retry")
    run()
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", job) == [("succeeded",)]
    assert item_of(saver, first) == ("completed", "succeeded", [])
    assert len(versions(saver)) == 1


def test_an_item_failed_for_its_original_ends_succeeded_when_another_job_writes_the_body_while_its_retry_converts(
    saver: Saver, run: Callable[..., None], engine: Engine, config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-083 point 3 (round 8's follow-up): as above, but the other save's job writes the body while the retried job
    converts the file. The retried job's write-back finds the body there: no version of its own, and its item ends as
    converted (succeeded, no warning, its save completed). Each conversion here warns, as a text PDF's does: the
    warning is the item's whose job wrote the body only (closing check C-05)."""
    file = uploaded(saver, b"words", "a.txt")
    first = str(save(saver, [file]).json()["ingestion_id"])
    run(converts_run=0)
    admin(saver, "UPDATE artifacts SET state = 'quarantined' WHERE id = %s", uuid.UUID(file))
    run()
    assert item_of(saver, first)[1:] == ("failed", [pipeline.ITEM_FAILED])
    admin(saver, "UPDATE artifacts SET state = 'available' WHERE id = %s", uuid.UUID(file))
    second = str(save(saver, [file]).json()["ingestion_id"])
    run(converts_run=0)  # the second save's item merged into the document, its convert job queued
    job, other = convert_job_of(saver, file, first), convert_job_of(saver, file, second)
    admin_job(saver, job, "retry")
    converts = {converting.CONVERT: converting.handler(config, engine)}
    real = sandbox.run
    seen: list[Any] = []

    def warned(entry: str, data: bytes, wall_s: float) -> Any:
        return {**real(entry, data, wall_s), "warnings": [structure.REVIEW]}

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = warned(entry, data, wall_s)
        if not seen:  # the retried job's conversion (queued first, taken first): the other job runs to its end now
            monkeypatch.setattr(sandbox, "run", warned)
            seen.append(saver.rows("SELECT id, state FROM jobs WHERE id IN (%s, %s) ORDER BY state", job, other))
            seen.append(worker.cycle(engine, converts, timedelta(seconds=30)))
            seen.append(len(versions(saver)))
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run()
    assert seen == [[(other, "queued"), (job, "running")], True, 1]  # the body written while the retried job ran
    assert saver.rows("SELECT state FROM jobs WHERE id IN (%s, %s)", job, other) == [("succeeded",)] * 2
    assert item_of(saver, second) == ("completed", "duplicate", [structure.REVIEW])  # its job wrote the body
    assert item_of(saver, first) == ("completed", "succeeded", [])
    assert len(versions(saver)) == 1


def test_a_cancelled_save_s_unreadable_item_keeps_its_warning_once_another_save_converted_its_file(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-083 point 3 (R7-03, round 8's follow-up): a cancelled save's convert job writes nothing, its document's body
    made since by another save's job or not: its item that ended unreadable stays as the cancel left it."""
    unread, other = uploaded(saver, b"words 0", "0.txt"), uploaded(saver, b"words 1", "1.txt")
    first = str(save(saver, [unread, other]).json()["ingestion_id"])
    run(converts_run=0)
    admin(saver, "UPDATE jobs SET next_run_at = now() + interval '1 hour' WHERE id = %s", convert_job_of(saver, other))
    monkeypatch.setattr(sandbox, "run", lambda entry, data, wall_s: [])  # the converter could not read it
    run()
    monkeypatch.undo()
    assert [row[2] for row in items_of(saver)] == [[pipeline.FILE_UNREADABLE], []]
    assert cancel(saver, first).status_code == 200
    second = str(save(saver, [unread]).json()["ingestion_id"])
    run()
    assert item_of(saver, second) == ("completed", "duplicate", [])
    admin_job(saver, convert_job_of(saver, unread, first), "retry")
    run()
    status = saver.status(first)
    assert [(i["status"], i["warnings"]) for i in status["items"]] == [
        ("succeeded", [pipeline.FILE_UNREADABLE]), ("cancelled", [])
    ]  # fmt: skip
    assert status["status"] == "cancelled"


def test_a_save_cancelled_while_its_file_was_converted_gets_nothing_written(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-083 point 3 (R7-03): the write-back looks at the save again under its lock; cancelled since the job began
    (its lease still held here, so only that look stops it), no version, no structure job."""
    ingestion, _ = saved(saver, run, b"words", "a.txt")
    real = sandbox.run

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        admin(saver, "UPDATE ingestions SET state = 'cancelled' WHERE id = %s", uuid.UUID(ingestion))
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run()
    assert (job_of(saver)[1], versions(saver), structure_jobs(saver)) == ("succeeded", [], 0)
    assert document_of(saver)[1:3] == ("partial", None)


def test_a_merged_item_whose_conversion_finds_its_original_lost_fails(saver: Saver, run: Callable[..., None]) -> None:
    """ADR-083 point 2 (R2-04): the job a merge queues ends its item as a new document's job ends its own: the original
    can no longer be had, so the item fails (ITEM_FAILED) rather than say the file was merged and kept. Had again and
    its job retried by an administrator, the item is merged (duplicate) after all, its save completed."""
    first, file = saved(saver, run, b"words", "a.txt")
    second = save(saver, [file]).json()["ingestion_id"]
    run(converts_run=0)
    assert item_of(saver, second) == ("processing", "processing", [])  # waiting for its own conversion
    assert cancel(saver, first).status_code == 200
    admin(saver, "UPDATE artifacts SET state = 'quarantined' WHERE id = %s", uuid.UUID(file))
    run()
    assert convert_states(saver) == ["cancelled", "failed"]
    assert item_of(saver, second) == ("failed", "failed", [pipeline.ITEM_FAILED])
    admin(saver, "UPDATE artifacts SET state = 'available' WHERE id = %s", uuid.UUID(file))
    admin_job(saver, convert_job_of(saver, file, second), "retry")
    run()
    assert item_of(saver, second) == ("completed", "duplicate", [])
    assert document_of(saver)[1] == "ready"


def test_a_merged_item_takes_its_conversion_s_warnings(saver: Saver, run: Callable[..., None]) -> None:
    """ADR-083 point 2 (R2-04): the first save cancelled, the merged item's own job is the one conversion there is; what
    it finds (here an old Word file, kept and not read) is on that item, merged (duplicate)."""
    first, file = saved(saver, run, compound_files.doc(), "old.doc")
    second = save(saver, [file]).json()["ingestion_id"]
    run(converts_run=0)
    assert cancel(saver, first).status_code == 200
    run()
    assert item_of(saver, second) == ("completed", "duplicate", [converting.DOC_LEGACY])


def test_a_merged_item_whose_conversion_fails_for_good_ends_merged_unreadable(
    saver: Saver, run: Callable[..., None]
) -> None:
    """A conversion that fails for good (here a file the child refuses) ends the merged item as a new document's: its
    warning FILE_UNREADABLE, but merged (duplicate)."""
    first, file = saved(saver, run, b"line\n" * (canonical.MAX_BLOCKS + 1), "long.txt")
    second = save(saver, [file]).json()["ingestion_id"]
    run(converts_run=0)
    assert cancel(saver, first).status_code == 200
    run()
    assert item_of(saver, second) == ("completed", "duplicate", [pipeline.FILE_UNREADABLE])


def test_a_merged_item_whose_document_was_converted_first_ends_merged_without_warnings(
    saver: Saver, run: Callable[..., None]
) -> None:
    """Two saves of a file not converted yet, each with its job: the first converts it, the second's finds the document
    with its body and ends its item merged (duplicate) with no warnings; one version."""
    first, file = saved(saver, run, b"words", "a.txt")
    second = save(saver, [file]).json()["ingestion_id"]
    run()
    assert len(versions(saver)) == 1
    assert (item_of(saver, first), item_of(saver, second)) == (
        ("completed", "succeeded", []),
        ("completed", "duplicate", []),
    )


def convert_states(saver: Saver) -> list[str]:
    return sorted(row[0] for row in saver.rows(
        "SELECT state FROM jobs WHERE workspace_id = %s AND type = 'convert'", saver.account.workspace_id
    ))  # fmt: skip


@pytest.mark.parametrize(
    ("spoil", "code"),
    [
        (lambda found: {key: value for key, value in found.items() if key != "warnings"}, "PARSER_OUTPUT"),
        (lambda found: found | {"warnings": "PARTIAL_MEDIA"}, "PARSER_OUTPUT"),
        (lambda found: found | {"warnings": [1]}, "PARSER_OUTPUT"),
        (lambda found: found | {"report": []}, "PARSER_OUTPUT"),
        (lambda found: found | {"extra": 1}, "PARSER_OUTPUT"),
        (lambda found: found | {"blocks": [{**found["blocks"][0], "type": "video"}]}, canonical.INVALID),
        (lambda found: found | {"published_at": "yesterday"}, canonical.INVALID),
        (lambda found: [found], "PARSER_OUTPUT"),
    ],
    ids=["no warnings", "warnings not a list", "a warning not text", "report not an object", "a key more",
         "a block not of the contract", "a time not RFC 3339", "not an object"],
)  # fmt: skip
def test_an_answer_that_is_not_the_entry_s_is_not_trusted(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, spoil: Callable[[Any], Any], code: str
) -> None:
    ingestion, _ = saved(saver, run, b"words", "a.txt")
    real = sandbox.run
    monkeypatch.setattr(sandbox, "run", lambda entry, data, wall_s: spoil(real(entry, data, wall_s)))
    run()
    unreadable(saver, ingestion, code)


def test_an_administrator_s_retry_of_a_failed_conversion_makes_the_document_ready_and_its_item_readable(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    ingestion, _ = saved(saver, run, b"words", "a.txt")
    monkeypatch.setattr(converting, "WALL_S", 0.001)
    for _ in range(3):
        run(converts_run=1)
        due_now(saver)
    unreadable(saver, ingestion, "PARSER_TIMEOUT", attempt=3)
    monkeypatch.undo()
    admin_job(saver, job_of(saver)[0], "retry")
    run()
    ((made_id, *_),) = versions(saver)
    assert document_of(saver)[1:3] == ("ready", made_id)
    assert item_of(saver, ingestion) == ("completed", "succeeded", [])


def test_a_conversion_is_keyed_by_the_convert_version_and_a_newer_one_converts_again(
    saver: Saver, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-083 point 3 (R6-03): the convert job's dedupe key is its item, its file's hash and the convert version
    (docs/09 section 3). Queued again at the version it had, it is the job there, ended as it ended: nothing runs. At a
    newer version it is a new job, and runs: the document a converter of the older one left without its body gets it."""
    ingestion, _ = saved(saver, run, b"words", "a.txt")
    monkeypatch.setattr(sandbox, "run", lambda entry, data, wall_s: [])  # the older converter could not read it
    run()
    unreadable(saver, ingestion, "PARSER_OUTPUT")
    monkeypatch.undo()
    first = job_of(saver)[0]
    ((item,),) = saver.rows("SELECT id FROM ingestion_items WHERE workspace_id = %s", saver.account.workspace_id)
    sha = hashlib.sha256(b"words").hexdigest()
    assert saver.rows("SELECT dedupe_key FROM jobs WHERE id = %s", first) == [
        (f"{converting.CONVERT}:{item}:{sha}:{pipeline.CONVERT_VERSION}",)
    ]
    (document, *_) = document_of(saver)
    payload = {"resource_id": str(document), "item_id": str(item)}

    def queue(key: str) -> uuid.UUID:
        with engine.begin() as conn:
            fetching._scope(conn, saver.account.workspace_id)
            return jobs.enqueue(jobs.Writes(conn), saver.account.workspace_id, converting.CONVERT, payload,
                                dedupe_key=key, ingestion_id=uuid.UUID(ingestion), item_id=item)  # fmt: skip

    assert queue(pipeline.convert_key(item, sha)) == first  # the same version: that job, failed as it ended
    run()
    unreadable(saver, ingestion, "PARSER_OUTPUT")
    newer = queue(f"{converting.CONVERT}:{item}:{sha}:{pipeline.CONVERT_VERSION + 1}")
    assert newer != first
    run()
    ((made_id, *_),) = versions(saver)
    assert document_of(saver)[1:3] == ("ready", made_id)
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", newer) == [("succeeded",)]
    assert saver.status(ingestion)["items"][0]["status"] == "succeeded"


def test_a_document_that_has_its_body_already_is_not_converted_again(saver: Saver, run: Callable[..., None]) -> None:
    ingestion, _ = saved(saver, run, b"words", "a.txt")
    run()
    ((made_id, *_),) = versions(saver)
    revision = document_of(saver)[3]
    admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE workspace_id = %s AND type = 'convert'",
          saver.account.workspace_id)  # fmt: skip
    run()
    assert (len(versions(saver)), document_of(saver)[1:4]) == (1, ("ready", made_id, revision))
    assert item_of(saver, ingestion) == ("completed", "succeeded", [])


def test_a_run_again_after_its_version_was_taken_away_uses_the_version_there(
    saver: Saver, run: Callable[..., None]
) -> None:
    saved(saver, run, b"words", "a.txt")
    run()
    ((made_id, *_),) = versions(saver)
    resource = document_of(saver)[0]
    admin(saver, "UPDATE resources SET current_version_id = NULL, processing_state = 'partial' WHERE id = %s", resource)
    admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE workspace_id = %s AND type = 'convert'",
          saver.account.workspace_id)  # fmt: skip
    run()
    assert [row[0] for row in versions(saver)] == [made_id]
    assert document_of(saver)[1:3] == ("ready", made_id)


def document_of_any(saver: Saver) -> Any:
    """The resource the workspace's one item made, whatever its type."""
    ((resource,),) = saver.rows(
        "SELECT resource_id FROM ingestion_items WHERE workspace_id = %s", saver.account.workspace_id
    )
    return resource


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE resources SET type = 'article' WHERE id = %s",
        "UPDATE resources SET source_artifact_id = NULL WHERE id = %s",
    ],
    ids=["no longer a document", "no file"],
)
def test_a_resource_that_no_longer_wants_its_body_is_not_converted(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    ingestion, _ = saved(saver, run, b"words", "a.txt")
    admin(saver, change, document_of_any(saver))
    monkeypatch.setattr(sandbox, "run", lambda *_: pytest.fail("converted"))
    run()
    assert (job_of(saver)[1], versions(saver)) == ("succeeded", [])
    assert item_of(saver, ingestion) == ("completed", "succeeded", [])


def test_a_document_changed_while_its_file_was_converted_gets_no_version(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The document is read again under its lock in the write-back: one that no longer wants its body (here, no longer
    a document) gets no version, and its item ends all the same."""
    ingestion, _ = saved(saver, run, b"words", "a.txt")
    real = sandbox.run

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        admin(saver, "UPDATE resources SET type = 'article' WHERE id = %s", document_of_any(saver))
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run()
    assert (job_of(saver)[1], versions(saver)) == ("succeeded", [])
    assert item_of(saver, ingestion) == ("completed", "succeeded", [])


def test_the_write_back_takes_the_save_s_row_before_the_document_s(saver: Saver, run: Callable[..., None]) -> None:
    """The order a cancel takes them in (its save, then what the save made): a write-back waiting for the save's row
    holds no lock on the document meanwhile, so a cancel and a conversion never wait on each other."""
    ingestion, _ = saved(saver, run, b"words", "a.txt")
    resource = document_of(saver)[0]
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT state FROM ingestions WHERE id = %s FOR UPDATE", (uuid.UUID(ingestion),))  # LOCK_SAVE
        (holder_pid,) = holder.execute("SELECT pg_backend_pid()").fetchone() or (0,)
        converting_one = Background(lambda: run(converts_run=1))
        deadline = time.monotonic() + 30
        while behind(saver, holder_pid) == 0:
            assert converting_one.is_alive(), "the write-back never waited for the save's row"
            assert time.monotonic() < deadline, "the write-back never waited for the save's row"
            time.sleep(0.05)
        with saver.db.admin() as other:  # the document's row is free while the write-back waits
            other.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE NOWAIT", (resource,))
        holder.commit()
    converting_one.finish()
    assert document_of(saver)[1] == "ready"


def waits_behind(saver: Saver, holder_pid: int, count: int, call: Background) -> None:
    """Until `count` backends wait behind the holder's lock (the call among them, still running)."""
    deadline = time.monotonic() + 30
    while behind(saver, holder_pid) < count:
        assert call.is_alive(), "it never waited"
        assert time.monotonic() < deadline, "it never waited"
        time.sleep(0.05)


def test_a_write_back_and_another_save_of_its_file_never_wait_on_each_other(
    saver: Saver, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    """ADR-083 point 3 (R3-01): the write-back takes its save's row, then the file's (FOR SHARE), then the document's:
    the order another save's first job takes its save, the file (FOR UPDATE) and the document in. The write-back held
    up at the document, holding the file, the other save waits for the file; both then commit, no deadlock: one
    version, the other save's file merged into the document converted (duplicate, no job of its own)."""
    first, file = saved(saver, run, b"words", "a.txt")
    second = str(save(saver, [file]).json()["ingestion_id"])
    converts = {converting.CONVERT: converting.handler(config, engine)}
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (document_of(saver)[0],))
        (holder_pid,) = holder.execute("SELECT pg_backend_pid()").fetchone() or (0,)
        writing = Background(lambda: worker.cycle(engine, converts, timedelta(seconds=30)))
        waits_behind(saver, holder_pid, 1, writing)  # at the document, the file held
        joining = Background(lambda: worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)))
        waits_behind(saver, holder_pid, 2, joining)  # at the file, behind the write-back
        holder.commit()
    assert (writing.finish(), joining.finish()) == (True, True)
    run()
    assert len(versions(saver)) == 1
    assert (job_of(saver)[1], document_of(saver)[1]) == ("succeeded", "ready")  # the one convert job: the first's
    assert item_of(saver, first) == ("completed", "succeeded", [])
    assert item_of(saver, second) == ("completed", "duplicate", [])


def test_a_document_in_the_trash_is_converted(saver: Saver, run: Callable[..., None]) -> None:
    saved(saver, run, b"words", "a.txt")
    admin(
        saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", document_of(saver)[0]
    )
    run()
    ((made_id, *_),) = versions(saver)
    assert document_of(saver)[1:3] == ("ready", made_id)


def test_a_cancel_of_the_save_cancels_its_convert_job(saver: Saver, run: Callable[..., None]) -> None:
    ingestion, _ = saved(saver, run, b"words", "a.txt")
    assert cancel(saver, ingestion).status_code == 200
    run()
    assert (job_of(saver)[1], versions(saver), documents(saver)[0][6]) == ("cancelled", [], True)  # in the trash
    assert item_of(saver, ingestion) == ("cancelled", "cancelled", [])


def test_a_cancel_of_the_save_that_made_a_document_leaves_the_conversion_to_the_one_merged_into_it(
    saver: Saver, run: Callable[..., None]
) -> None:
    """ADR-083 points 2 and 3 (R1-01): a second save of the file merges into the document before it was converted, with
    a convert job of its own; the first save cancelled (its job with it), the document is kept for the second and
    converted by its job, once: one version, the second's item merged (duplicate) once its job ended it."""
    first, file = saved(saver, run, b"words", "a.txt")
    second = save(saver, [file]).json()["ingestion_id"]
    run(converts_run=0)
    assert cancel(saver, first).status_code == 200
    run()
    assert item_of(saver, first) == ("cancelled", "cancelled", [])
    ((made_id, *_),) = versions(saver)
    assert document_of(saver)[1:3] == ("ready", made_id)
    assert documents(saver)[0][6] is False  # not in the trash: the second save has it
    assert item_of(saver, second) == ("completed", "duplicate", [])
    assert convert_states(saver) == ["cancelled", "succeeded"]


def test_a_file_merged_into_its_converted_document_is_not_converted_again(
    saver: Saver, run: Callable[..., None]
) -> None:
    _, file = saved(saver, run, b"words", "a.txt")
    run()
    second = save(saver, [file]).json()["ingestion_id"]
    run()
    assert len(versions(saver)) == 1
    assert job_of(saver)[1] == "succeeded"  # the one job: the first save's
    assert item_of(saver, second) == ("completed", "duplicate", [])


def test_a_conversion_cancelled_while_it_runs_writes_nothing(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    ingestion, _ = saved(saver, run, b"words", "a.txt")
    real = sandbox.run

    def cancelled(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        assert cancel(saver, ingestion).status_code == 200
        return found

    monkeypatch.setattr(sandbox, "run", cancelled)
    run()
    assert (job_of(saver)[1], versions(saver), document_of(saver)[1]) == ("cancelled", [], "partial")
    assert item_of(saver, ingestion) == ("cancelled", "cancelled", [])


def structure_jobs(saver: Saver) -> int:
    ((count,),) = saver.rows(
        "SELECT count(*) FROM jobs WHERE workspace_id = %s AND type = 'structure'", saver.account.workspace_id
    )
    return int(count)


@pytest.mark.parametrize(
    ("change", "failed"),
    [
        ("UPDATE artifacts SET state = 'quarantined' WHERE id = %s", pipeline.ORIGINAL_UNAVAILABLE),
        ("UPDATE artifacts SET sha256 = repeat('0', 64) WHERE id = %s", pipeline.ORIGINAL_CORRUPT),
    ],
    ids=["quarantined", "other bytes"],
)  # fmt: skip
def test_a_file_lost_while_it_was_converted_fails_its_job_and_item_and_a_retry_once_it_is_back_converts_it(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, change: str, failed: str
) -> None:
    """ADR-083 point 3 (R2-03, R5-02): the file is held and read again in the write-back; lost after the child read
    it, what the write-back wrote is rolled back (no version, no structure job) and the job fails for good as when the
    file could not be read, its item failed with it: once the file is back, an administrator's retry (failed jobs
    only) converts it, the item succeeded and the save completed."""
    ingestion, file = saved(saver, run, b"words", "a.txt")
    real = sandbox.run

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        admin(saver, change, uuid.UUID(file))
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run()
    job, state, _, error = job_of(saver)
    assert (state, error, versions(saver), document_of(saver)[1]) == ("failed", failed, [], "partial")
    assert structure_jobs(saver) == 0
    assert item_of(saver, ingestion) == ("failed", "failed", [pipeline.ITEM_FAILED])
    monkeypatch.setattr(sandbox, "run", real)
    back = "UPDATE artifacts SET state = 'available', sha256 = %s WHERE id = %s"  # the file had again
    admin(saver, back, hashlib.sha256(b"words").hexdigest(), uuid.UUID(file))
    admin_job(saver, job, "retry")
    run()
    assert (job_of(saver)[1], len(versions(saver)), document_of(saver)[1]) == ("succeeded", 1, "ready")
    assert item_of(saver, ingestion) == ("completed", "succeeded", [])


def test_an_old_word_file_quarantined_once_read_is_not_said_kept(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The write-back of a file kept and not read (DOC_LEGACY) checks the file too: the item says its original is kept
    only while it is."""
    ingestion, file = saved(saver, run, compound_files.doc(), "old.doc")
    real = converting._ended

    def meanwhile(*args: Any) -> jobs.WriteBack:
        admin(saver, "UPDATE artifacts SET state = 'quarantined' WHERE id = %s", uuid.UUID(file))
        return real(*args)

    monkeypatch.setattr(converting, "_ended", meanwhile)
    run()
    assert job_of(saver)[1:] == ("failed", 1, pipeline.ORIGINAL_UNAVAILABLE)  # to be retried once it is back (R5-02)
    assert item_of(saver, ingestion) == ("failed", "failed", [pipeline.ITEM_FAILED])


def test_an_administrator_s_cancel_of_a_queued_conversion_is_shown_cancelled(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-083 point 3 (R2-07): admin_job_action cancels the job and leaves the item; the receipt shows the item as the
    job has it, as for a fetch or an extraction (ADR-058), and the save as its items show. The service upgraded to a
    newer convert version, nothing queued again, the job is still found (R7-04). cancelIngestion sees the save as
    getIngestion shows it: ended (partial), so 409, and the document stays where it is."""
    ingestion, file = saved(saver, run, b"words", "a.txt")
    admin_job(saver, convert_job_of(saver, file), "cancel")
    run()
    assert item_of(saver, ingestion) == ("partial", "cancelled", [])
    assert (versions(saver), document_of(saver)[1]) == ([], "partial")
    monkeypatch.setattr(pipeline, "CONVERT_VERSION", pipeline.CONVERT_VERSION + 1)
    assert item_of(saver, ingestion) == ("partial", "cancelled", [])
    refused = cancel(saver, ingestion)
    assert refused.status_code == 409
    assert saver.contract.check("cancelIngestion", refused)["error"]["code"] == "invalid_state"
    assert documents(saver)[0][6] is False  # not in the trash


def test_the_receipt_and_the_cancel_read_an_item_s_last_queued_conversion(
    saver: Saver, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-083 point 3 (R7-04): of an item's convert jobs, one for each version it was queued at, getIngestion and
    cancelIngestion read the last queued. Its first cancelled by an administrator, the service upgraded and the item
    queued again at the newer version: the item is processing again, and so is the save; a cancel of it is taken."""
    ingestion, file = saved(saver, run, b"words", "a.txt")
    admin_job(saver, convert_job_of(saver, file), "cancel")
    run()
    assert item_of(saver, ingestion) == ("partial", "cancelled", [])
    monkeypatch.setattr(pipeline, "CONVERT_VERSION", pipeline.CONVERT_VERSION + 1)
    ((item,),) = saver.rows("SELECT id FROM ingestion_items WHERE workspace_id = %s", saver.account.workspace_id)
    (document, *_) = document_of(saver)
    key = f"{converting.CONVERT}:{item}:{hashlib.sha256(b'words').hexdigest()}:{pipeline.CONVERT_VERSION}"
    with engine.begin() as conn:
        fetching._scope(conn, saver.account.workspace_id)
        newer = jobs.enqueue(jobs.Writes(conn), saver.account.workspace_id, converting.CONVERT,
                             {"resource_id": str(document), "item_id": str(item)},
                             dedupe_key=key, ingestion_id=uuid.UUID(ingestion), item_id=item)  # fmt: skip
    assert item_of(saver, ingestion) == ("processing", "processing", [])
    taken = cancel(saver, ingestion)
    assert taken.status_code == 200, taken.text
    saver.contract.check("cancelIngestion", taken)
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", newer) == [("cancelled",)]
    assert documents(saver)[0][6] is True  # in the trash


def test_the_receipt_and_the_cancel_go_by_the_same_convert_job(saver: Saver, run: Callable[..., None]) -> None:
    """ADR-083 point 3 (R8-04): cancelIngestion goes by the convert job getIngestion reads: of the keys its file's hash
    and each convert version there has been make, the last queued. One that no such key names (its file's row changed
    since it was queued, which only an edit of the database does) is in neither: the item is as its row has it,
    processing, and so is the save; its cancel is taken, as the receipt shows it still going."""
    ingestion, file = saved(saver, run, b"words", "a.txt")
    admin_job(saver, convert_job_of(saver, file), "cancel")
    admin(saver, "UPDATE artifacts SET sha256 = repeat('0', 64) WHERE id = %s", uuid.UUID(file))
    run()
    assert item_of(saver, ingestion) == ("processing", "processing", [])
    taken = cancel(saver, ingestion)
    assert taken.status_code == 200, taken.text
    saver.contract.check("cancelIngestion", taken)


def test_an_administrator_s_cancel_of_one_conversion_is_summed_up_with_the_save_s_other_items(
    saver: Saver, run: Callable[..., None]
) -> None:
    """ADR-083 point 3 (R4-03): the item shows cancelled; the save is summed up from its items as ADR-058's: processing
    while another is still converted, partial once it is."""
    files = [uploaded(saver, f"words {n}".encode(), f"{n}.txt") for n in range(2)]
    ingestion = str(save(saver, files).json()["ingestion_id"])
    run(converts_run=0)
    admin_job(saver, convert_job_of(saver, files[0]), "cancel")
    shown = saver.status(ingestion)
    assert (shown["status"], [item["status"] for item in shown["items"]]) == ("processing", ["cancelled", "processing"])
    run()
    shown = saver.status(ingestion)
    assert (shown["status"], [item["status"] for item in shown["items"]]) == ("partial", ["cancelled", "succeeded"])


def test_the_same_bytes_twice_in_one_save_make_one_version(saver: Saver, run: Callable[..., None]) -> None:
    """ADR-083 points 2 and 3 (R4-02): the second item, merged into the first's document, has a convert job of its own;
    whichever converts the file first writes the one version, the other finds it there: the first item succeeded, the
    second duplicate, the save completed."""
    file = uploaded(saver, b"words", "a.txt")
    ingestion = str(save(saver, [file, file]).json()["ingestion_id"])
    run()
    assert (len(versions(saver)), document_of(saver)[1]) == (1, "ready")
    shown = saver.status(ingestion)
    assert (shown["status"], [item["status"] for item in shown["items"]]) == ("completed", ["succeeded", "duplicate"])


def test_an_administrator_s_cancel_while_the_file_is_converted_writes_nothing(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cancelled while it ran: the lease is gone, so its late write-back writes nothing; the receipt shows it
    cancelled."""
    ingestion, file = saved(saver, run, b"words", "a.txt")
    real = sandbox.run

    def cancelled(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        admin_job(saver, convert_job_of(saver, file), "cancel")
        return found

    monkeypatch.setattr(sandbox, "run", cancelled)
    run()
    assert (job_of(saver)[1], versions(saver), document_of(saver)[1]) == ("cancelled", [], "partial")
    assert items_of(saver) == [("processing", None, [])]  # as stored: the job's cancel leaves it
    assert item_of(saver, ingestion) == ("partial", "cancelled", [])


def test_a_lease_lost_while_the_file_was_converted_writes_nothing(
    saver: Saver, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    ingestion, _ = saved(saver, run, b"words", "a.txt")
    claimed = jobs.claim(engine, saver.account.workspace_id, [converting.CONVERT])
    assert claimed is not None
    lost = threading.Event()
    lost.set()
    assert isinstance(converting.run(engine, config, claimed, lost), worker.Drop)
    assert (versions(saver), document_of(saver)[1]) == ([], "partial")
    assert item_of(saver, ingestion) == ("processing", "processing", [])


def test_a_document_s_images_are_not_fetched(
    saver: Saver, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    """Its structure job ends without queueing an images job, and refreshResource has none to queue (409)."""
    saved(saver, run, b'<p>words</p><img src="https://img.example.org/a.png" alt="a">', "page.html")
    run()
    structures = {structuring.STRUCTURE: structuring.handler(config, engine)}
    while worker.cycle(engine, structures, timedelta(seconds=30)):
        pass
    ((state,),) = saver.rows(
        "SELECT state FROM jobs WHERE workspace_id = %s AND type = 'structure'", saver.account.workspace_id
    )
    assert state in ("succeeded", "failed")  # ended
    assert (
        saver.rows("SELECT 1 FROM jobs WHERE workspace_id = %s AND type = 'images'", saver.account.workspace_id) == []
    )
    assert code(refresh(saver, document_of(saver)[0])) == (409, "invalid_state")


# ---------------------------------------------------------------- DOCX and PDF

W = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"'
)
PACKAGE = "http://schemas.openxmlformats.org/package/2006"
TYPES = (
    f'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="{PACKAGE}/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
)
RELATION = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def relations(*each: str) -> str:
    head = f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{PACKAGE}/relationships">'
    return head + "".join(each) + "</Relationships>"


def paragraph(text: str, style: str | None = None) -> str:
    styled = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f'<w:p>{styled}<w:r><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def picture(reference: str) -> str:
    """An image run: `r:embed="…"` for one inside the file, `r:link="…"` for one outside it."""
    return (
        '<w:r><w:drawing><wp:inline><wp:docPr id="1" name="p" descr="alt"/><a:graphic>'
        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:blipFill>'
        f"<a:blip {reference}/></pic:blipFill></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
    )


def docx(body: str, rels: str = "", files: dict[str, bytes] | None = None, prolog: str = "") -> bytes:
    """A DOCX of `body` (WordprocessingML), its document's relationships and other entries."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", TYPES)
        archive.writestr("_rels/.rels", relations(
            f'<Relationship Id="rId1" Type="{RELATION}/officeDocument" Target="word/document.xml"/>'
        ))  # fmt: skip
        archive.writestr(
            "word/document.xml",
            f'<?xml version="1.0" encoding="UTF-8"?>{prolog}<w:document {W}><w:body>{body}</w:body></w:document>',
        )
        archive.writestr("word/_rels/document.xml.rels", relations(rels))
        for name, data in (files or {}).items():
            archive.writestr(name, data)
    return out.getvalue()


def pdf(*pages: list[str], script: bool = False) -> bytes:
    """A PDF of pages of lines of Latin-1 text (Helvetica, one line under another); `script`: one to run when it is
    opened (/OpenAction JavaScript)."""
    objects: list[bytes] = [b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for lines in pages:
        shown = " ".join(f"({line}) Tj T*" for line in lines).encode("latin-1")
        stream = b"BT /F1 12 Tf 14 TL 72 720 Td " + shown + b" ET"
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
            b"/Contents %d 0 R >>" % len(objects)
        )
        kids.append(len(objects))
    action = b" /OpenAction << /S /JavaScript /JS (app.alert\\('opened'\\);) >>" if script else b""
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R%s >>" % action
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in kids), len(kids))
    out = io.BytesIO()
    out.write(b"%PDF-1.7\n")
    offsets = []
    for n, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (n, body))
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    out.write(b"".join(b"%010d 00000 n \n" % offset for offset in offsets))
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return out.getvalue()


@pytest.mark.parametrize("images", [False, True])
def test_a_docx_file_s_text_becomes_its_version_its_images_not_kept(
    saver: Saver, run: Callable[..., None], tmp_path: Path, images: bool
) -> None:
    """Its headings and paragraphs through Mammoth and cleaning; an image inside it and one it links outside it are
    neither opened nor kept, and the item is warned PARTIAL_MEDIA."""
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"\x89PNG\r\n\x1a\nOUTSIDE-MARKER")
    rels = (
        f'<Relationship Id="rId5" Type="{RELATION}/image" Target="media/image1.png"/>'
        f'<Relationship Id="rId6" Type="{RELATION}/image" Target="file://{outside}" TargetMode="External"/>'
    )
    body = paragraph("标题", "Heading1") + paragraph("正文第一段。")
    pictures = f"<w:p>{picture('r:embed="rId5"')}{picture('r:link="rId6"')}</w:p>" if images else ""
    data = docx(body + pictures, rels, {"word/media/image1.png": b"\x89PNG\r\n\x1a\nINSIDE-MARKER"})
    ingestion, _ = saved(saver, run, data, "周报.docx")
    run()
    ((made_id, *_, made, _, _, parser, _, _, _),) = versions(saver)
    assert parser == converting.ENTRIES[uploads.DOCX][1] and parser.startswith("convert/1 mammoth/")
    assert (made["title"], shape(made)) == ("周报", [("heading", "标题"), ("paragraph", "正文第一段。")])
    assert "MARKER" not in str(made)
    assert document_of(saver)[1:3] == ("ready", made_id)
    assert item_of(saver, ingestion) == ("completed", "succeeded", ["PARTIAL_MEDIA"] if images else [])


def mono(text: str, font: str = "Consolas") -> str:
    """A paragraph whose one run is in `font`."""
    fonts = f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}"/>'
    return f'<w:p><w:r><w:rPr>{fonts}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def tabbed(text: str, style: str) -> str:
    """A paragraph in `style` that begins with a tab (Word's w:tab, not a character)."""
    styled = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
    return f'<w:p>{styled}<w:r><w:tab/><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def cell(text: str, spans: str = "") -> str:
    return f"<w:tc><w:tcPr>{spans}</w:tcPr><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:tc>"


STYLES = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    '<w:style w:type="paragraph" w:styleId="Mine"><w:name w:val="Source Code"/></w:style></w:styles>'
)


def test_a_docx_file_s_code_and_tables_are_kept(saver: Saver, run: Callable[..., None]) -> None:
    """ADR-083 point 3 (J05, R2-09): paragraphs in a code style (by its id, or by its name in the document's styles)
    and paragraphs all in a monospace font are code blocks, their lines, blank ones, spaces and tabs as written (a
    paragraph with a word of code in it is not one); a table keeps its cells in order and its merged cells as colspan
    and rowspan."""
    code = (
        paragraph("def f(x):", "Code") + paragraph("    return x + 1", "Code") + paragraph("", "Code")
        + tabbed("print(f(1))", "Code")
    )  # fmt: skip
    named = paragraph("  #!/bin/sh", "Mine") + paragraph("  echo ok", "Mine")  # Source Code, by name
    fonted = mono("SELECT 1;") + mono("  FROM t;", "courier new")
    table = (
        "<w:tbl><w:tr>" + cell("宽", '<w:gridSpan w:val="2"/>') + cell("高", '<w:vMerge w:val="restart"/>') + "</w:tr>"
        "<w:tr>" + cell("a") + cell("b") + cell("", "<w:vMerge/>") + "</w:tr></w:tbl>"
    )
    inline = (  # a paragraph with one run of code in it
        '<w:p><w:r><w:t xml:space="preserve">再说 </w:t></w:r>'
        '<w:r><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/></w:rPr><w:t>ls</w:t></w:r></w:p>'
    )
    body = paragraph("前言") + code + paragraph("中间") + named + inline + fonted + table
    ingestion, _ = saved(saver, run, docx(body, files={"word/styles.xml": STYLES.encode()}), "code.docx")
    run()
    ((*_, made, _, _, _, _, _, _),) = versions(saver)
    blocks = list(canonical.walk(made["blocks"]))
    assert [block["type"] for block in blocks] == [
        "paragraph", "code", "paragraph", "code", "paragraph", "code", "table"
    ]  # fmt: skip
    assert [block["attrs"].get("raw_code") for block in blocks if block["type"] == "code"] == [
        "def f(x):\n    return x + 1\n\n\tprint(f(1))",
        "  #!/bin/sh\n  echo ok",
        "SELECT 1;\n  FROM t;",
    ]
    assert blocks[4]["text"] == "再说 ls"
    assert blocks[-1]["attrs"]["cells"] == [
        [{"text": "宽", "header": False, "colspan": 2}, {"text": "高", "header": False, "rowspan": 2}],
        [{"text": "a", "header": False}, {"text": "b", "header": False}],
    ]
    assert item_of(saver, ingestion) == ("completed", "succeeded", [])


def titled_cell(text: str, spans: str = "") -> str:
    """A cell whose one paragraph is in Word's Heading 2 style."""
    styled = '<w:pPr><w:pStyle w:val="Heading2"/></w:pPr>'
    return f"<w:tc><w:tcPr>{spans}</w:tcPr><w:p>{styled}<w:r><w:t>{text}</w:t></w:r></w:p></w:tc>"


def test_a_docx_table_is_data_whatever_its_cells_hold(saver: Saver, run: Callable[..., None]) -> None:
    """ADR-083 point 3 (R3-03, R4-01): what a cell holds does not make a Word table one that lays out a page: a table
    whose merged header is in a heading style and with a note longer than LAYOUT_TEXT is one table block, the heading's
    text its cell's. A table of one cell is still read as containers, one that holds a table too: the table in it is
    a table block of its own, and the item has no warning."""
    long = "说明文字" * (extract.LAYOUT_TEXT // 4 + 1)
    header = "<w:trPr><w:tblHeader/></w:trPr>"
    data = (
        f"<w:tbl><w:tr>{header}" + titled_cell("项目", '<w:gridSpan w:val="2"/>') + "</w:tr>"
        "<w:tr>" + cell("备注") + cell(long) + "</w:tr>"
        "<w:tr>" + titled_cell("小计") + cell("3") + "</w:tr></w:tbl>"
    )
    alone = "<w:tbl><w:tr>" + cell("只有一格") + "</w:tr></w:tbl>"
    inner = "<w:tbl><w:tr>" + cell("里左") + cell("里右") + "</w:tr></w:tbl>"
    holder = f"<w:tbl><w:tr><w:tc><w:tcPr/>{inner}<w:p/></w:tc></w:tr></w:tbl>"
    ingestion, _ = saved(saver, run, docx(data + paragraph("之间") + alone + holder), "table.docx")
    run()
    ((*_, made, _, _, _, _, _, _),) = versions(saver)
    blocks = list(canonical.walk(made["blocks"]))
    assert [(block["type"], block["text"]) for block in blocks[1:]] == [
        ("paragraph", "之间"), ("paragraph", "只有一格"), ("table", "里左\t里右")
    ]  # fmt: skip
    assert item_of(saver, ingestion) == ("completed", "succeeded", [])
    assert len(long) > extract.LAYOUT_TEXT
    assert (blocks[0]["type"], blocks[0]["attrs"]["cells"]) == ("table", [
        [{"text": "项目", "header": True, "colspan": 2}],
        [{"text": "备注", "header": False}, {"text": long, "header": False}],
        [{"text": "小计", "header": False}, {"text": "3", "header": False}],
    ])  # fmt: skip


def test_a_docx_table_with_a_table_in_a_cell_keeps_its_rows_columns_and_merged_cells(
    saver: Saver, run: Callable[..., None]
) -> None:
    """ADR-083 point 3 (R8-02): a Word table of more than one cell with a table in a cell is still one table block, its
    rows, columns and merged cells as written (a quote's amount stays on its item's row); the table in the cell is that
    cell's text, a line for each of its cells (a table block's cells hold text only), and the item is warned
    CONTENT_REVIEW_REQUIRED: the original kept, its layout to be checked."""
    rows = "<w:tr>" + cell("主机") + cell("10") + "</w:tr><w:tr>" + cell("内存") + cell("20") + "</w:tr>"
    inner = f"<w:tbl>{rows}</w:tbl>"
    quote = (
        "<w:tbl><w:tr>" + cell("品名") + cell("明细") + cell("金额") + "</w:tr>"
        f"<w:tr>{cell('服务器')}<w:tc><w:tcPr/>{inner}<w:p/></w:tc>{cell('30')}</w:tr>"
        "<w:tr>" + cell("合计", '<w:gridSpan w:val="2"/>') + cell("30") + "</w:tr></w:tbl>"
    )
    ingestion, _ = saved(saver, run, docx(paragraph("报价") + quote), "报价.docx")
    run()
    ((*_, made, _, _, _, _, _, _),) = versions(saver)
    blocks = list(canonical.walk(made["blocks"]))
    assert [block["type"] for block in blocks] == ["paragraph", "table"]
    assert blocks[1]["attrs"]["cells"] == [
        [{"text": "品名", "header": False}, {"text": "明细", "header": False}, {"text": "金额", "header": False}],
        [{"text": "服务器", "header": False}, {"text": "主机\n10\n内存\n20", "header": False},
         {"text": "30", "header": False}],
        [{"text": "合计", "header": False, "colspan": 2}, {"text": "30", "header": False}],
    ]  # fmt: skip
    assert item_of(saver, ingestion) == ("completed", "succeeded", ["CONTENT_REVIEW_REQUIRED"])


def test_a_docx_table_s_code_cell_keeps_its_indents(saver: Saver, run: Callable[..., None]) -> None:
    """D11 (closing check C-02): a Word table's cell whose paragraphs are code keeps the code as written, its first
    line's indent too, the code mark over all of it; in a table with a table in a cell (one table block, R8-02) and in
    a plain one alike."""
    code = paragraph("    indented()", "Code") + paragraph("done()", "Code")
    coded = f"<w:tc><w:tcPr/>{code}</w:tc>"
    inner = "<w:tbl><w:tr>" + cell("主机") + cell("10") + "</w:tr></w:tbl>"
    holder = f"<w:tbl><w:tr>{cell('服务器')}<w:tc><w:tcPr/>{inner}<w:p/></w:tc>{coded}</w:tr></w:tbl>"
    plain = f"<w:tbl><w:tr>{cell('脚本')}{coded}</w:tr></w:tbl>"
    ingestion, _ = saved(saver, run, docx(holder + paragraph("之间") + plain), "code-table.docx")
    run()
    ((*_, made, _, _, _, _, _, _),) = versions(saver)
    blocks = list(canonical.walk(made["blocks"]))
    assert [block["type"] for block in blocks] == ["table", "paragraph", "table"]
    written = {"text": "    indented()\ndone()", "header": False, "marks": [{"type": "code", "start": 0, "end": 21}]}
    assert blocks[0]["attrs"]["cells"] == [
        [{"text": "服务器", "header": False}, {"text": "主机\n10", "header": False}, written]
    ]  # fmt: skip
    assert blocks[2]["attrs"]["cells"] == [[{"text": "脚本", "header": False}, written]]
    assert item_of(saver, ingestion) == ("completed", "succeeded", ["CONTENT_REVIEW_REQUIRED"])


def test_a_docx_file_s_code_is_written_as_a_page_s(saver: Saver, run: Callable[..., None]) -> None:
    """ADR-083 point 3 (R3-02): Word's code is made raw_code by T046's rule for a page's: a no-break space is a space,
    blank lines before it and white space after it are dropped, the indents and blank lines within it kept."""
    code = (
        paragraph("", "Code") + paragraph("def f():", "Code") + paragraph("\u00a0\u00a0\u00a0\u00a0return 1", "Code")
        + paragraph("", "Code") + paragraph("f()\u00a0\u00a0", "Code") + paragraph("", "Code")
    )  # fmt: skip
    saved(saver, run, docx(paragraph("前言") + code), "code.docx")
    run()
    ((*_, made, _, _, _, _, _, _),) = versions(saver)
    blocks = list(canonical.walk(made["blocks"]))
    assert [block["type"] for block in blocks] == ["paragraph", "code"]
    assert blocks[1]["attrs"]["raw_code"] == "def f():\n    return 1\n\nf()"


def test_an_encrypted_pdf_quarantined_once_read_is_not_said_kept(
    saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The write-back of a PDF the child does not take checks the file too (R2-03): quarantined meanwhile, the item
    fails rather than say the original is kept."""
    ingestion, file = saved(saver, run, encrypted(pdf(["Text that an encrypted file holds"])), "locked.pdf")
    real = sandbox.run

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        try:
            return real(entry, data, wall_s)
        finally:
            admin(saver, "UPDATE artifacts SET state = 'quarantined' WHERE id = %s", uuid.UUID(file))

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run()
    assert item_of(saver, ingestion) == ("failed", "failed", [pipeline.ITEM_FAILED])


def test_a_merged_item_takes_its_conversion_s_pdf_warning(saver: Saver, run: Callable[..., None]) -> None:
    """ADR-083 points 2 and 3 (R2-04): the first save of an encrypted PDF cancelled, the save merged into its document
    has the one conversion there is, and its receipt says why the PDF was not read."""
    first, file = saved(saver, run, encrypted(pdf(["Text that an encrypted file holds"])), "locked.pdf")
    second = save(saver, [file]).json()["ingestion_id"]
    run(converts_run=0)
    assert cancel(saver, first).status_code == 200
    run()
    assert item_of(saver, second) == ("completed", "duplicate", ["PDF_ENCRYPTED"])
    assert (versions(saver), document_of(saver)[1]) == ([], "partial")


def test_a_docx_file_s_external_entity_is_not_read(saver: Saver, run: Callable[..., None], tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("SECRET-MARKER")
    prolog = f'<!DOCTYPE w:document [<!ENTITY x SYSTEM "file://{secret}">]>'
    saved(saver, run, docx(paragraph("before &x; after"), prolog=prolog), "entity.docx")
    run()
    ((*_, made, _, _, _, _, _, _),) = versions(saver)
    assert shape(made) == [("paragraph", "before after")]


def test_a_docx_file_s_own_style_map_is_not_used(saver: Saver, run: Callable[..., None]) -> None:
    """A style map the file carries (Mammoth would read mammoth/style-map) could make its paragraphs whatever it names;
    only Mammoth's own is used."""
    body = paragraph("first") + paragraph("second")
    saved(saver, run, docx(body, files={"mammoth/style-map": b"p => h2:fresh"}), "styled.docx")
    run()
    ((*_, made, _, _, _, _, _, _),) = versions(saver)
    assert shape(made) == [("paragraph", "first"), ("paragraph", "second")]


def padded(n: int) -> bytes:
    """1 MiB that deflates about 93 to 1: 10 KiB of noise, then zeros (a ZIP entry under ZIP_RATIO_MAX)."""
    noise = random.Random(n).randbytes(10 * 1024)  # noqa: S311 -- reproducible filler, nothing secret
    return noise + bytes(1024 * 1024 - 10 * 1024)


@pytest.mark.parametrize(
    "extra",
    [
        {"word/media/zeros.bin": bytes(20 * 1024 * 1024)},  # inflates 1000 to 1
        {f"word/media/pad{n}.bin": padded(n) for n in range(51)},  # 51 MiB in all, each under the ratio
        {"../outside.xml": b"<x/>"},
        {"/root.xml": b"<x/>"},
        {"word/..\\outside.xml": b"<x/>"},
        {"C:/drive.xml": b"<x/>"},
    ],
    ids=["a bomb", "too much in all", "a parent", "absolute", "a parent written with a backslash", "a drive"],
)
def test_a_docx_whose_zip_is_not_safe_is_not_read(
    saver: Saver, run: Callable[..., None], extra: dict[str, bytes]
) -> None:
    ingestion, _ = saved(saver, run, docx(paragraph("words"), files=extra), "a.docx")
    run()
    unreadable(saver, ingestion, pipeline.FILE_UNREADABLE)


def test_a_pdf_s_pages_become_paragraphs_numbered_by_their_page(saver: Saver, run: Callable[..., None]) -> None:
    lines = ["First paragraph line one", "and line two", " ", "Second paragraph here"]
    ingestion, _ = saved(saver, run, pdf(lines, ["Page two words, enough of them"]), "报告.pdf")
    run()
    ((made_id, *_, made, _, _, parser, _, _, _),) = versions(saver)
    assert parser == converting.ENTRIES[uploads.PDF][1] and parser.startswith("convert/1 pypdf/")
    assert made["title"] == "报告"
    assert [(b["type"], b["text"], b["origin"]) for b in made["blocks"]] == [
        ("paragraph", "First paragraph line one and line two", {"locator": "page:1", "page": 1}),
        ("paragraph", "Second paragraph here", {"locator": "page:1", "page": 1}),
        ("paragraph", "Page two words, enough of them", {"locator": "page:2", "page": 2}),
    ]
    assert document_of(saver)[1:3] == ("ready", made_id)
    assert item_of(saver, ingestion) == ("completed", "succeeded", ["CONTENT_REVIEW_REQUIRED"])


def test_a_pdf_s_script_is_not_run_its_text_taken(saver: Saver, run: Callable[..., None]) -> None:
    saved(saver, run, pdf(["A page that runs a script when opened"], script=True), "s.pdf")
    run()
    ((*_, made, _, _, _, _, _, _),) = versions(saver)
    assert shape(made) == [("paragraph", "A page that runs a script when opened")]
    assert "alert" not in str(made)


def encrypted(data: bytes) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    writer.encrypt(user_password="", owner_password="owner", algorithm="RC4-128")  # opens with no password
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize(
    ("data", "warning"),
    [
        (encrypted(pdf(["Text that an encrypted file holds"])), "PDF_ENCRYPTED"),
        (pdf([]), "PDF_NO_TEXT"),  # a page with no text: a scan, most likely
        (pdf(["   "], []), "PDF_NO_TEXT"),  # pages of white space alone
        (pdf(["\x00\x00 \x00"]), "PDF_NO_TEXT"),  # NUL, dropped from any text, and white space
    ],
    ids=["encrypted", "no text", "white space alone", "NUL and white space"],
)
def test_a_pdf_it_does_not_take_is_kept_and_its_item_warned(
    saver: Saver, run: Callable[..., None], data: bytes, warning: str
) -> None:
    ingestion, _ = saved(saver, run, data, "a.pdf")
    run()
    assert job_of(saver)[1:] == ("succeeded", 1, None)
    assert (document_of(saver)[1:3], versions(saver)) == (("partial", None), [])
    assert item_of(saver, ingestion) == ("completed", "succeeded", [warning])


@pytest.mark.parametrize(
    ("data", "said"),
    [
        (pdf(["OK"]), [("paragraph", "OK")]),  # one page of a word: text however little
        (pdf(["The text page"], []), [("paragraph", "The text page")]),  # a text page and a blank one
    ],
    ids=["a word", "a text page and a blank one"],
)
def test_a_pdf_with_any_text_is_read(
    saver: Saver, run: Callable[..., None], data: bytes, said: list[tuple[str, str]]
) -> None:
    """ADR-083 point 3 (R1-06): PDF_NO_TEXT is for a PDF with no text at all; any text is its body, the item warned
    CONTENT_REVIEW_REQUIRED as any PDF's."""
    ingestion, _ = saved(saver, run, data, "a.pdf")
    run()
    ((*_, made, _, _, _, _, _, _),) = versions(saver)
    assert shape(made) == said
    assert item_of(saver, ingestion) == ("completed", "succeeded", ["CONTENT_REVIEW_REQUIRED"])


def test_a_pdf_it_cannot_read_is_unreadable(saver: Saver, run: Callable[..., None]) -> None:
    ingestion, _ = saved(saver, run, b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\ntrailer garbage", "a.pdf")
    run()
    unreadable(saver, ingestion, pipeline.FILE_UNREADABLE)
