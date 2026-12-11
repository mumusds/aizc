"""A captured page's extraction (T005, ADR-084 point 4) against the live database, the parsing child, an object store in
the test's own directory and a local site the test controls: the extract job reads a captured page's HTML file through
the child's `capture` entry, its address the item's source_url; the version's source is that address, the time the
file was received and the capturing save's source kind, its parser capture/; an article with a version already takes
the captured one as its current version, and the page as its original then; an article a page was merged into is never
kept as a link, nor failed; an earlier capture's job coming late writes nothing; the original is looked at again as the
version is written; the same content read again keeps the versions made of it step by step."""

import json
import time
import types
import uuid
from collections.abc import Callable
from datetime import UTC, timedelta
from pathlib import Path
from typing import Any

import pytest
from annotated import anchored_on, waiting_elsewhere
from conftest import LiveDatabase, browser
from fastapi import FastAPI
from sqlalchemy import Engine
from test_ai_policy import add_member
from test_cancel_retry_api import Background, behind, cancel, end, issue, waiting
from test_capture import Held, capture_of, page_file, settled
from test_egress import routing, settings
from test_egress_settlement import NOWHERE, add_entry
from test_fetch import Site, reply, sites
from test_fetch_job import HTML, admin_job, alone, dns, link, site
from test_images_job import PNG
from test_ingestions_api import Saver
from test_intent_job import Recording
from test_refresh_api import code, refresh
from test_save_files import app, engine, saver
from test_structure_job import answer
from test_versions_api import activate, revision_of

from app import (
    annotating,
    auth,
    converting,
    extracting,
    fetching,
    imaging,
    jobs,
    pipeline,
    storage,
    structuring,
    worker,
)
from app.api import resources as resource_api
from app.api import uploads as uploads_api
from app.api import versions as versions_api
from app.config import AppConfig, HostModel, RecordingEndpoint
from app.content import canonical, sandbox

__all__ = ["alone", "app", "dns", "engine", "saver", "site", "sites"]  # fixtures
SIGNED_IN = "只有登录以后才看得到的段落"
FILLER = f"<p>{'字' * extracting.SHORT_CHARS}</p>"  # body enough for an article (ADR-060)
TITLE = "会员文章"


@pytest.fixture
def config(live_config: AppConfig, tmp_path: Path, site: Site) -> AppConfig:
    listed = (RecordingEndpoint(ip="127.0.0.1", port=site.port),)  # type: ignore[arg-type]
    # the app's store (test_save_files.app), and the local site the fetch may reach
    return live_config.model_copy(update={"object_store_path": tmp_path / "objects", "fetch_test_allow": listed})


@pytest.fixture
def run(engine: Engine, config: AppConfig) -> Callable[..., None]:
    """Runs the save jobs, then the fetch jobs (unless `fetch` is False), then the extract jobs (`extracts`: the
    extract handler's turns at most), each until none is left to take now."""
    fetches = {pipeline.FETCH: fetching.handler(config, engine)}
    extract = {extracting.EXTRACT: extracting.handler(config, engine)}

    def go(extracts: int = 10, fetch: bool = True) -> None:
        for handlers in (pipeline.HANDLERS, fetches) if fetch else (pipeline.HANDLERS,):
            while worker.cycle(engine, handlers, timedelta(seconds=30)):
                pass
        for _ in range(extracts):
            if not worker.cycle(engine, extract, timedelta(seconds=30)):
                break

    return go


def page_of(text: str, more: str = FILLER) -> bytes:
    return (
        f"<!doctype html><html lang='zh-CN'><head><title>{TITLE}</title></head><body><article><h1>{TITLE}</h1>"
        f"<p>{text}</p>{more}</article></body></html>"
    ).encode()


def captured(saver: Saver, data: bytes, url: str) -> tuple[str, str]:
    """The page uploaded as captured and saved with its address, by the saver's session: the save and the file."""
    file = page_file(saver, data)
    response = saver.post(capture_of([file], url))
    assert response.status_code == 202, response.text
    return str(response.json()["ingestion_id"]), file


def resources(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's resources: id, type, subtype, state, revision, AI policy, title, original, current version."""
    return saver.rows(
        """SELECT id, type, subtype, processing_state, revision, ai_policy, title, source_artifact_id,
                  current_version_id
           FROM resources WHERE workspace_id = %s ORDER BY created_at""",
        saver.account.workspace_id,
    )


def versions(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's content versions the parser wrote: id, document, parser, original."""
    return saver.rows(
        """SELECT id, canonical_ast, parser_version, raw_artifact_id FROM content_versions
           WHERE workspace_id = %s AND author_kind = 'parser' ORDER BY created_at""",
        saver.account.workspace_id,
    )


def text_of(document: dict[str, Any]) -> str:
    return "\n".join(block["text"] for block in canonical.walk(document["blocks"]))


def received(saver: Saver, file: str) -> str:
    """When the file was received, as a document's captured_at has it: to the microsecond (extract review R1-03)."""
    ((when,),) = saver.rows("SELECT created_at FROM artifacts WHERE id = %s", uuid.UUID(file))
    return str(when.astimezone(UTC).isoformat())


def test_a_page_the_server_cannot_fetch_is_captured_into_an_article_with_its_signed_in_text(
    app: FastAPI, saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """R005 (ADR-084 points 3 and 4): the local site refuses a request made with no sign-in; the extension sends the
    page it captured, with a token: an article whose version has the signed-in text, its source the page's address, the
    time the file was received and the extension, its parser capture/; titled by the page, local_only, nothing
    fetched, the item and the save ended; the original downloads as it was sent."""
    site.routes["/members/a"] = reply(403)
    url = link(site, "/members/a")
    _, token = issue(saver, ["ingest:write"])
    client = browser(app)  # its own cookie jar: none
    data = page_of(SIGNED_IN)
    file = page_file(saver, data, client=client, headers=token)
    response = client.post(
        "/api/v1/ingestions", content=json.dumps(capture_of([file], url)),
        headers=token | {"Idempotency-Key": str(uuid.uuid4()), "Content-Type": "application/json"},
    )  # fmt: skip
    assert response.status_code == 202, response.text
    run()
    status = saver.status(response.json()["ingestion_id"])
    assert (status["status"], [item["status"] for item in status["items"]]) == ("completed", ["succeeded"])
    ((resource, kind, _, state, _, policy, title, original, current),) = resources(saver)
    assert (kind, state, policy, title, str(original)) == ("article", "ready", "local_only", TITLE, file)
    ((version, document, parser, raw),) = versions(saver)
    assert (version, str(raw), parser) == (current, file, extracting.CAPTURE_PARSER)
    assert parser.startswith("capture/")
    assert SIGNED_IN in text_of(document)
    assert document["source"] == {
        "kind": "extension", "url": url, "author": None, "published_at": None, "captured_at": received(saver, file),
    }  # fmt: skip
    assert site.requests == []  # nothing fetched
    shown = saver.contract.check("getResource", saver.page.get(f"/api/v1/resources/{resource}"))
    downloaded = saver.page.get(f"/api/v1/assets/{shown['original_asset_id']}")
    assert (downloaded.status_code, downloaded.content) == (200, data)


def test_a_capture_merged_into_an_article_whose_fetch_was_blocked_gives_it_the_signed_in_text(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """T028's server side (ADR-084 points 3 and 4): the link saved with the session (written with a tracking parameter),
    its fetch blocked; the page captured with a key of its own: one resource for the link, its version the captured
    one, from the capture's address by the extension, captured when its file was received, the page its original once
    that version is written (R3-02), the title still the first save's link replaced by the page's; the first save's
    item keeps its own receipt, the capture's is duplicate."""
    site.routes["/members/a"] = reply(403)
    url = link(site, "/members/a")
    first = saver.save(f"{url}?utm_source=feed")["ingestion_id"]
    run()
    (blocked,) = saver.status(first)["items"]
    assert (blocked["status"], blocked["warnings"]) == ("needs_action", ["FETCH_BLOCKED"])
    second, file = captured(saver, page_of(SIGNED_IN), url)
    run()
    (item,) = saver.status(second)["items"]
    assert (item["status"], item["resource_id"]) == ("duplicate", blocked["resource_id"])
    ((resource, kind, _, state, _, policy, title, original, current),) = resources(saver)
    assert (str(resource), kind, state, policy, title, str(original)) == (
        blocked["resource_id"], "article", "ready", "local_only", TITLE, file,
    )  # fmt: skip
    ((version, document, *_),) = versions(saver)
    assert version == current and SIGNED_IN in text_of(document)
    assert (document["source"]["kind"], document["source"]["url"]) == ("extension", url)
    assert document["source"]["captured_at"] == received(saver, file)
    (again,) = saver.status(first)["items"]
    assert (again["status"], again["warnings"], again["resource_id"]) == (
        "needs_action", ["FETCH_BLOCKED"], str(resource),
    )  # fmt: skip
    assert len(site.requests) == 1  # the first save's fetch alone


def test_an_article_with_a_version_captured_again_takes_the_capture_as_its_current_version(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4: what the server fetched was the sign-in page, made a version; the page captured is read all
    the same, its version the current one, the revision one more, the resource's annotations following it (ADR-078)."""
    site.routes["/a"] = reply(200, page_of("请先登录", FILLER), HTML)
    url = link(site, "/a")
    saver.save(url)
    run()
    ((resource, *_, fetched_version),) = resources(saver)
    assert fetched_version is not None
    note = waiting_elsewhere(saver, resource, SIGNED_IN)
    _, file = captured(saver, page_of(SIGNED_IN), url)
    run(extracts=0)
    ((*_, revision, _, _, _, _),) = resources(saver)  # the capture merged in (its sources, its policy)
    run()
    ((_, kind, _, state, after, *_, current),) = resources(saver)
    (_, (version, document, parser, raw)) = versions(saver)
    assert (version, str(raw), parser, kind, state, after) == (
        current, file, extracting.CAPTURE_PARSER, "article", "ready", revision + 1,
    )  # fmt: skip
    assert SIGNED_IN in text_of(document)
    assert anchored_on(saver, note) == (current, "relocated")


def test_a_short_capture_is_kept_as_a_link_unless_it_was_merged_into_an_article(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4: a new page with too little body is kept as a link (ADR-060), no version; one merged into an
    article that was there stays an article, its short body a version."""
    site.routes["/members/a"] = reply(403)
    url, new = link(site, "/members/a"), link(site, "/members/b")
    saver.save(url)
    run()
    captured(saver, page_of(SIGNED_IN, more=""), url)
    captured(saver, page_of(SIGNED_IN, more=""), new)
    run()
    merged, made = resources(saver)
    assert (merged[1:3], merged[8] is not None) == (("article", None), True)
    assert (made[1:3], made[8]) == (("website", "bookmark"), None)
    assert [str(raw) for *_, raw in versions(saver)] == [str(merged[7])]


def test_the_page_s_scripts_styles_controls_and_handlers_are_not_in_its_version(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 6: the client's HTML is not trusted; what a script, a style, a form's controls (a hidden field, a
    value typed in), a handler or a frame hold makes no block."""
    hidden = (
        "<script>var token = 'SCRIPTED';</script><style>.x::after { content: 'STYLED' }</style>"
        "<form><input type='hidden' name='csrf' value='HIDDEN'><input name='q' value='TYPED'>"
        "<textarea>WRITTEN</textarea><select><option>CHOSEN</option></select><button>PRESSED</button></form>"
        "<p onclick=\"send('HANDLED')\">可见的段落</p><iframe srcdoc='FRAMED'></iframe>"
        "<pre><code>print(1)\n<textarea>CODED</textarea><select><option>OPTED</option></select></code></pre>"
        "<p>公式 <math onclick=\"send('MATHED')\" href='javascript:MATHLINK'><mi style='MATHSTYLE'>x</mi></math></p>"
        "<p>地址 <datalist id='d'><option value='OFFERED'>LISTED</option></datalist>之后</p>"
    )
    captured(saver, page_of(SIGNED_IN, hidden + FILLER), link(site, "/members/a"))
    run()
    ((_, document, *_),) = versions(saver)
    written = json.dumps(document, ensure_ascii=False)
    assert "可见的段落" in text_of(document)
    planted = ("SCRIPTED", "STYLED", "HIDDEN", "TYPED", "WRITTEN", "CHOSEN", "PRESSED", "HANDLED", "FRAMED", "CODED",
               "OPTED", "MATHED", "MATHLINK", "MATHSTYLE", "OFFERED", "LISTED")  # fmt: skip
    assert [mark for mark in planted if mark in written] == []
    found = list(canonical.walk(document["blocks"]))  # the code and the formula kept, without what was in the way
    assert [block["text"] for block in found if block["type"] == "code"] == ["print(1)"]
    marks = [mark for block in found for mark in block["attrs"].get("marks", []) if mark["type"] == "math"]
    assert [mark["mathml"] for mark in marks] == ["<math><mi>x</mi></math>"]


def held(saver: Saver, job: Any, hold: bool = True) -> None:
    """The job left for an hour (hold), or to be taken now."""
    later = "1 hour" if hold else "0 seconds"
    saver.rows("UPDATE jobs SET next_run_at = now() + CAST(%s AS interval) WHERE id = %s RETURNING id", later, job)


@pytest.mark.parametrize("late", [True, False])
def test_an_earlier_capture_s_extract_job_coming_late_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], late: bool
) -> None:
    """ADR-084 points 3 and 4 (R3-02): the page captured twice, the second merged into the article the first made; the
    first capture's extract job, run after the second's wrote the page's version (another file, the article's original
    now), writes nothing: one version, the second's. Run in the order queued, each writes its own, the second's the
    current one. The original the second's file either way."""
    url = link(site, "/members/a")
    first, _ = captured(saver, page_of("第一次的"), url)
    run(extracts=0)
    second, file = captured(saver, page_of("第二次的"), url)
    run(extracts=0)
    (early, _), _ = jobs_held(saver)
    if late:
        held(saver, early)
        run(fetch=False)
        held(saver, early, False)
    run(fetch=False)
    found = versions(saver)
    *_, (version, document, _, raw) = found
    assert (len(found), str(raw), "第二次的" in text_of(document)) == (1 if late else 2, file, True)
    ((*_, original, current),) = resources(saver)
    assert (str(original), current) == (file, version)
    assert [item["status"] for item in saver.status(first)["items"] + saver.status(second)["items"]] == [
        "succeeded", "duplicate",
    ]  # fmt: skip


def test_a_capture_accepted_first_whose_first_job_ran_after_a_later_one_wrote_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4 (R5-03): captures are ordered by their saves' acceptance, not by when their extract jobs were
    queued: the link saved first (its fetch blocked); a page captured (202), its save's first job put off; another page
    captured after it, merged in and written; the first save's first job then runs, its extract job queued after the
    other's, and writes nothing: the later page's version current, its file the original, both items duplicate."""
    site.routes["/members/a"] = reply(403)
    url = link(site, "/members/a")
    saver.save(url)
    run()
    one, _ = captured(saver, page_of("第一次的"), url)
    held(saver, pipeline.first_job_id(uuid.UUID(one)))
    two, file = captured(saver, page_of("第二次的"), url)
    run()
    held(saver, pipeline.first_job_id(uuid.UUID(one)), False)
    run()
    assert [merged for _, merged in jobs_held(saver)] == [True, True]  # the first's queued last
    ((version, document, _, raw),) = versions(saver)
    ((*_, original, current),) = resources(saver)
    assert (str(original), str(raw), current, "第二次的" in text_of(document)) == (file, file, version, True)
    assert [item["status"] for item in saver.status(one)["items"] + saver.status(two)["items"]] == [
        "duplicate", "duplicate",
    ]  # fmt: skip


@pytest.mark.parametrize("order", ["the earlier read first", "the later read first", "a third, the first's bytes"])
def test_a_capture_accepted_first_and_merged_into_the_article_a_later_one_made_leaves_the_later_one_s_page(
    saver: Saver, site: Site, run: Callable[..., None], order: str
) -> None:
    """ADR-084 point 4 (closing check C5-01): a page captured (A, 202) from an address no resource has, its save's
    first job put off; another captured from it after (B), whose save makes the article; A then merged in. Captures are
    ordered by their saves' acceptance whichever made the article: A read first and written, B's writes over it (the
    original a file a capture accepted earlier read); B read first, A's writes nothing (a capture accepted later read,
    not only a merged one). B's page current, its file the original downloaded, B's item succeeded, A's duplicate. A
    third (C), accepted after B, A's bytes again, merged and read after A: B's writes nothing (A's file the original,
    but C, accepted later, read): A's page current."""
    url = link(site, "/members/new")
    one, file = captured(saver, page_of("先受理的"), url)
    held(saver, pipeline.first_job_id(uuid.UUID(one)))
    two, later = captured(saver, page_of("后受理的"), url)
    run(extracts=0)
    held(saver, pipeline.first_job_id(uuid.UUID(one)), False)
    run(extracts=0)
    third = order == "a third, the first's bytes"
    saves = [one, two, *([captured(saver, page_of("先受理的"), url)[0]] if third else [])]
    run(extracts=0)
    (made, made_marked), *merged = jobs_held(saver)
    assert (made_marked, [marked for _, marked in merged]) == (False, [True] * len(saves[1:]))
    first = merged[0][0] if order == "the later read first" else made
    held(saver, first)
    run(fetch=False)
    held(saver, first, False)
    run(fetch=False)
    found = versions(saver)
    *_, (version, document, _, raw) = found
    ((resource, *_, original, current),) = resources(saver)
    winner, words = (file, "先受理的") if third else (later, "后受理的")
    assert (len(found), str(raw), str(original), current) == (2 if order == "the earlier read first" else 1, winner,
                                                              winner, version)  # fmt: skip
    assert words in text_of(document)
    got = saver.contract.check("getResource", saver.page.get(f"/api/v1/resources/{resource}"))
    downloaded = saver.page.get(f"/api/v1/assets/{got['original_asset_id']}")
    assert (downloaded.status_code, downloaded.content) == (200, page_of(words))
    assert [item["status"] for save in saves for item in saver.status(save)["items"]] == [
        "duplicate", "succeeded", *(["duplicate"] if third else []),
    ]  # fmt: skip


@pytest.mark.parametrize("first", ["the fetched page", "the capture"])
def test_a_link_saved_after_a_capture_and_fetched_into_the_article_is_no_capture_accepted_later(
    saver: Saver, site: Site, run: Callable[..., None], first: str
) -> None:
    """ADR-084 points 3 and 4 (closing check C5-01): the page captured (A) from an address no resource has, its save's
    first job put off; the link saved after it, its fetch making the article and getting a page; A then merged in. A
    page the server fetched is no capture whatever its save's acceptance: read first, it supersedes nothing (A's writes
    over it); read after A's, it writes nothing (the article has a version), as a capture accepted later would. A's
    page current, its file the original, either way."""
    site.routes["/a"] = reply(200, page_of("服务器取到的"), HTML)
    url = link(site, "/a")
    one, file = captured(saver, page_of(SIGNED_IN), url)
    held(saver, pipeline.first_job_id(uuid.UUID(one)))
    after = saver.save(url)["ingestion_id"]
    run(extracts=0)
    held(saver, pipeline.first_job_id(uuid.UUID(one)), False)
    run(extracts=0)
    (fetched, fetched_marked), (merged, merged_marked) = jobs_held(saver)
    assert (fetched_marked, merged_marked) == (False, True)
    put_off = merged if first == "the fetched page" else fetched
    held(saver, put_off)
    run(fetch=False)
    held(saver, put_off, False)
    run(fetch=False)
    found = versions(saver)
    *_, (version, document, _, raw) = found
    ((*_, original, current),) = resources(saver)
    assert (len(found), str(raw), str(original), current) == (2 if first == "the fetched page" else 1, file, file,
                                                              version)  # fmt: skip
    assert SIGNED_IN in text_of(document)
    assert [item["status"] for item in saver.status(one)["items"] + saver.status(after)["items"]] == [
        "duplicate", "succeeded",
    ]  # fmt: skip


@pytest.mark.parametrize("late", [True, False])
def test_a_merged_capture_s_extract_job_coming_late_writes_nothing_and_ends_its_item_duplicate(
    saver: Saver, site: Site, run: Callable[..., None], late: bool
) -> None:
    """ADR-084 points 3 and 4 (R1-05, R3-02): the link saved first (its fetch blocked), then captured twice, each merged
    into its article; the first capture's job, run after the second's wrote the page's version, writes nothing and ends
    its item duplicate all the same: one version, the second's. Run in the order queued, each writes its own, the
    second's the current one. The original the second's file either way; the first save's item its own receipt."""
    site.routes["/members/a"] = reply(403)
    url = link(site, "/members/a")
    first = saver.save(url)["ingestion_id"]
    run()
    one, _ = captured(saver, page_of("第一次的"), url)
    run(extracts=0)
    two, file = captured(saver, page_of("第二次的"), url)
    run(extracts=0)
    (early, _), _ = jobs_held(saver)
    if late:
        held(saver, early)
        run(fetch=False)
        held(saver, early, False)
    run(fetch=False)
    found = versions(saver)
    *_, (version, document, _, raw) = found
    assert (len(found), str(raw), "第二次的" in text_of(document)) == (1 if late else 2, file, True)
    ((*_, original, current),) = resources(saver)
    assert (str(original), current) == (file, version)
    assert [item["status"] for item in saver.status(one)["items"] + saver.status(two)["items"]] == [
        "duplicate", "duplicate",
    ]  # fmt: skip
    (blocked,) = saver.status(first)["items"]
    assert (blocked["status"], blocked["warnings"]) == ("needs_action", ["FETCH_BLOCKED"])


def test_an_earlier_capture_s_write_back_waiting_for_the_article_finds_a_later_one_written_meanwhile(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4 (closing re-check 1, its second follow-up): the write-back reads the article again under its
    lock in a statement of its own (one that locks and reads at once reads the jobs as they were when it began). The
    link saved (its fetch blocked), captured twice, the later capture read first; its job then as if its write-back
    still held the article: the earlier capture's write-back waits for it, the later one's job ends succeeded, and the
    earlier one, given the lock, finds it superseded and writes nothing."""
    site.routes["/members/a"] = reply(403)
    url = link(site, "/members/a")
    saver.save(url)
    run()
    captured(saver, page_of("第一次的"), url)
    _, file = captured(saver, page_of("第二次的"), url)
    run(extracts=0)
    (early, _), (late, _) = jobs_held(saver)
    held(saver, early)
    run(fetch=False)
    saver.rows("UPDATE jobs SET state = 'queued' WHERE id = %s RETURNING id", late)
    held(saver, late)
    held(saver, early, False)
    ((resource, *_),) = resources(saver)
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (resource,))
        reading = behind(saver, holder, lambda: run(fetch=False))
        holder.execute("UPDATE jobs SET state = 'succeeded' WHERE id = %s", (late,))
        holder.commit()
    reading.finish()
    ((version, document, _, raw),) = versions(saver)
    ((*_, original, current),) = resources(saver)
    assert (str(original), str(raw), current, "第二次的" in text_of(document)) == (file, file, version, True)
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", early) == [("succeeded",)]


def jobs_held(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's extract jobs in the order queued: id, whether marked merged."""
    return saver.rows(
        """SELECT id, payload ? 'merged' FROM jobs WHERE workspace_id = %s AND type = 'extract'
           ORDER BY created_at, id""",
        saver.account.workspace_id,
    )


UNREADABLE = b"<!doctype html>" + b"<div>" * 1100  # past the child's bounds: its extraction fails for good


def test_a_capture_merged_into_another_article_and_read_first_supersedes_nothing(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4 (R3-02): only a capture merged into the same article later supersedes a merged capture's job:
    two articles (their fetches blocked), a page captured into each, the second's job run first: each article its own
    version, its file its original."""
    urls = [link(site, "/members/a"), link(site, "/members/b")]
    for path in ("/members/a", "/members/b"):
        site.routes[path] = reply(403)
    for url in urls:
        saver.save(url)
    run()
    files = [captured(saver, page_of(text), url)[1] for text, url in zip(("第一篇", "第二篇"), urls, strict=True)]
    run(extracts=0)
    (early, _), _ = jobs_held(saver)
    held(saver, early)
    run(fetch=False)
    held(saver, early, False)
    run(fetch=False)
    assert [(str(row[7]), row[8] is not None) for row in resources(saver)] == [(file, True) for file in files]
    assert sorted(str(raw) for *_, raw in versions(saver)) == sorted(files)


def test_a_short_page_fetched_before_a_capture_merged_in_is_read_keeps_the_article(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 3 (R4-01): the server fetched the sign-in page, too short for an article (ADR-060), and a page was
    captured and merged in before it was read: the fetched page's extraction, run first, keeps an article, its short
    body a version (a capture merged in, its job not cancelled); the capture's then writes its own, current, its file
    the original; the first save's item succeeded, the capture's duplicate."""
    site.routes["/a"] = reply(200, page_of("请先登录", more=""), HTML)
    url = link(site, "/a")
    first = saver.save(url)["ingestion_id"]
    run(extracts=0)
    second, file = captured(saver, page_of(SIGNED_IN), url)
    run(extracts=0)
    _, (merged, _) = jobs_held(saver)
    held(saver, merged)
    run(fetch=False)
    ((_, kind, subtype, *_, fetched),) = resources(saver)
    assert (kind, subtype, fetched is not None) == ("article", None, True)
    held(saver, merged, False)
    run(fetch=False)
    ((_, kind, _, state, *_, original, current),) = resources(saver)
    (_, (version, document, _, raw)) = versions(saver)
    assert (kind, state, str(original), str(raw), current) == ("article", "ready", file, file, version)
    assert SIGNED_IN in text_of(document)
    assert [item["status"] for item in saver.status(first)["items"] + saver.status(second)["items"]] == [
        "succeeded", "duplicate",
    ]  # fmt: skip


def written(saver: Saver, version: Any) -> Any:
    """A version of `version`'s body with no file of its own (a user's, ADR-078), not made current: its id."""
    with saver.db.admin() as su:
        row = su.execute(
            """INSERT INTO content_versions(workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash,
                                           source_hash, parser_version, pipeline_version, status, author_kind)
               SELECT workspace_id, resource_id, NULL, canonical_ast, content_hash,
                      encode(sha256(convert_to('a user''s', 'UTF8')), 'hex'), 'user', 'user', 'validated', 'user'
               FROM content_versions WHERE id = %s RETURNING id""",
            (version,),
        ).fetchone()
    assert row is not None
    return row[0]


def test_a_version_made_current_again_makes_its_file_the_original(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4 (R5-04): a page captured (A), then another (B), B's version current and its file the original;
    A's version made current again (activateContentVersion): its file the original in that write, the revision one
    more, the original downloads as A's bytes; A captured again then changes nothing (no version, the revision as it
    was). A version with no file of its own made current leaves the original as it is."""
    url = link(site, "/members/a")
    data = page_of("第一次的")
    _, file = captured(saver, data, url)
    run()
    ((resource, *_, first),) = resources(saver)
    captured(saver, page_of("第二次的"), url)
    run()
    revision = revision_of(saver, resource)
    assert activate(saver, resource, first, revision).status_code == 200
    ((*_, now, _, _, original, current),) = resources(saver)
    assert (str(original), current, now) == (file, first, revision + 1)
    shown = saver.contract.check("getResource", saver.page.get(f"/api/v1/resources/{resource}"))
    downloaded = saver.page.get(f"/api/v1/assets/{shown['original_asset_id']}")
    assert (downloaded.status_code, downloaded.content) == (200, data)
    captured(saver, data, url)
    run(extracts=0)
    revision = revision_of(saver, resource)  # the capture merged in (its sources, its policy)
    run()
    ((*_, after, _, _, original, current),) = resources(saver)
    assert (str(original), current, after, len(versions(saver))) == (file, first, revision, 2)
    mine = written(saver, first)
    assert activate(saver, resource, mine, revision).status_code == 200
    ((*_, original, current),) = resources(saver)
    assert (str(original), current) == (file, mine)


@pytest.mark.parametrize("merged_job", ["queued", "failed"])
def test_an_article_whose_page_could_not_be_read_has_its_own_original_read_again(
    saver: Saver, site: Site, run: Callable[..., None], merged_job: str
) -> None:
    """ADR-084 costs, ADR-063 (R4-04): the page the server fetched could not be read (the resource failed); a page
    captured and merged in is the article's original only once its version is written: while its job is queued, or once
    it failed for good too, refreshResource queues again the fetched page's extract job."""
    site.routes["/a"] = reply(200, UNREADABLE, HTML)
    url = link(site, "/a")
    saver.save(url)
    run()
    ((fetched, _),) = jobs_held(saver)
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", fetched) == [("failed",)]
    captured(saver, page_of(SIGNED_IN) if merged_job == "queued" else UNREADABLE, url)
    run(extracts=0 if merged_job == "queued" else 10, fetch=False)
    _, (merged, _) = jobs_held(saver)
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", merged) == [(merged_job,)]
    ((resource, _, _, state, *_),) = resources(saver)
    assert state == "failed"
    response = refresh(saver, resource)
    assert (response.status_code, response.json().get("job_id")) == (202, str(fetched))
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", merged) == [(merged_job,)]


@pytest.mark.parametrize("again", ["queued", "failed"])
def test_a_page_captured_twice_and_not_read_has_its_first_capture_read_again(
    saver: Saver, site: Site, run: Callable[..., None], again: str
) -> None:
    """ADR-084 costs, ADR-063 (R5-05): a new article's captured page could not be read (the resource failed); the same
    bytes captured again, one file, merged in: while that job is queued, or once it failed for good too,
    refreshResource queues again the first capture's extract job, not the merged one's."""
    url = link(site, "/members/a")
    captured(saver, UNREADABLE, url)
    run()
    ((first, _),) = jobs_held(saver)
    captured(saver, UNREADABLE, url)
    run(extracts=0 if again == "queued" else 10, fetch=False)
    _, (merged, flagged) = jobs_held(saver)
    assert (flagged, saver.rows("SELECT state FROM jobs WHERE id = %s", merged)) == (True, [(again,)])
    ((resource, _, _, state, *_),) = resources(saver)
    assert state == "failed"
    response = refresh(saver, resource)
    assert (response.status_code, response.json().get("job_id")) == (202, str(first))


def test_a_page_fetched_after_a_capture_merged_in_is_read_and_the_capture_written_over_it(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 points 3 and 4 (R3-02): the link saved, its fetch to be tried again (503); the page captured and merged
    in, its job held; the fetch then gets the page, which becomes the original (the article had none) and is read
    (ADR-058); the capture's job, though queued before that extraction, is superseded only by a capture merged in
    later: it writes its version over the fetched one, its file the original."""
    site.routes["/a"] = reply(503)
    url = link(site, "/a")
    saver.save(url)
    run(extracts=0)
    _, file = captured(saver, page_of(SIGNED_IN), url)
    run(extracts=0)
    ((merged, _),) = jobs_held(saver)
    held(saver, merged)
    site.routes["/a"] = reply(200, page_of("服务器取到的"), HTML)
    assert saver.rows(
        "UPDATE jobs SET next_run_at = now() WHERE workspace_id = %s AND type = 'fetch' RETURNING state",
        saver.account.workspace_id,
    ) == [("retry_wait",)]
    run()
    (fetched,) = versions(saver)
    held(saver, merged, False)
    run(fetch=False)
    (first, (version, document, _, raw)) = versions(saver)
    assert (first[0], str(raw), SIGNED_IN in text_of(document)) == (fetched[0], file, True)
    ((*_, original, current),) = resources(saver)
    assert (str(original), current) == (file, version)


@pytest.mark.parametrize("ended", ["cancelled", "failed"])
@pytest.mark.parametrize("merged", [False, True])
def test_a_capture_merged_in_after_another_writing_nothing_leaves_the_other_s_page_written(
    saver: Saver, site: Site, run: Callable[..., None], merged: bool, ended: str
) -> None:
    """ADR-084 points 3 to 5 (R3-02): a merged capture's page becomes the article's original only when its extraction
    writes its version, so one cancelled before it ran, or failed for good (run first), leaves the original and
    versions as they were, and supersedes nothing: the capture before it (the one that made the article, or one merged
    in too) writes its own page all the same, its file the original."""
    site.routes["/members/a"] = reply(403)
    url = link(site, "/members/a")
    if merged:  # the link saved first, its fetch blocked
        saver.save(url)
        run()
    first, file = captured(saver, page_of("第一次的"), url)
    run(extracts=0)
    second, _ = captured(saver, UNREADABLE if ended == "failed" else page_of("第二次的"), url)
    run(extracts=0)
    (early, _), (later, _) = jobs_held(saver)
    if ended == "cancelled":
        assert cancel(saver, second).status_code == 200
    else:
        held(saver, early)
        run(fetch=False)
        assert saver.rows("SELECT state, error_code FROM jobs WHERE id = %s", later) == [
            ("failed", "AST_LIMIT_EXCEEDED")
        ]
        ((*_, original, current),) = resources(saver)
        assert (original, current) == (None if merged else uuid.UUID(file), None)
        held(saver, early, False)
    run(fetch=False)
    ((version, document, _, raw),) = versions(saver)
    ((_, kind, _, state, *_, original, current),) = resources(saver)
    assert (kind, state, str(original), str(raw), current) == ("article", "ready", file, file, version)
    assert "第一次的" in text_of(document)
    assert [item["status"] for item in saver.status(first)["items"] + saver.status(second)["items"]] == [
        "duplicate" if merged else "succeeded", "cancelled" if ended == "cancelled" else "failed",
    ]  # fmt: skip


def test_the_same_bytes_captured_again_and_read_first_are_not_made_a_link_by_the_first_capture_coming_late(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4 (R1-03): the same bytes are one file, so the file check cannot tell two captures of them apart;
    a new article's capture writes only while it has no version. The page, short, captured twice: the second, merged
    into the article the first made, read first, keeps its short body as a version; the first's job, coming late, writes
    nothing: an article still, its version and revision as they were, each receipt ended."""
    url = link(site, "/members/a")
    data = page_of(SIGNED_IN, more="")  # too little body for a new article (ADR-060)
    first, file = captured(saver, data, url)
    run(extracts=0)
    second, again = captured(saver, data, url)
    assert again == file  # one file
    run(extracts=0)
    (late, late_marked), (merged, merged_marked) = jobs_held(saver)
    assert (late_marked, merged_marked) == (False, True)
    saver.rows("UPDATE jobs SET next_run_at = now() + interval '1 hour' WHERE id = %s RETURNING id", late)
    run(fetch=False)
    ((resource, kind, subtype, state, revision, *_, current),) = resources(saver)
    assert (kind, subtype, state, current is not None) == ("article", None, "ready", True)
    saver.rows("UPDATE jobs SET next_run_at = now() WHERE id = %s RETURNING id", late)
    run(fetch=False)
    assert saver.rows("SELECT state FROM jobs WHERE id IN (%s, %s)", late, merged) == [("succeeded",)] * 2
    assert [(*row[:5], row[8]) for row in resources(saver)] == [(resource, "article", None, "ready", revision, current)]
    assert len(versions(saver)) == 1
    assert [item["status"] for item in saver.status(first)["items"] + saver.status(second)["items"]] == [
        "succeeded", "duplicate",
    ]  # fmt: skip


def test_the_same_bytes_captured_again_and_written_while_the_first_capture_reads_are_not_made_a_link_by_it(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-084 point 4 (R1-03): as above, but the merged capture's job runs to its end while the first's reads the page
    (after it found the article with no version): the first's write-back looks again under the lock and writes
    nothing; an article still, the merged capture's version its current one, each receipt ended."""
    url = link(site, "/members/a")
    data = page_of(SIGNED_IN, more="")  # too little body for a new article (ADR-060)
    first, file = captured(saver, data, url)
    run(extracts=0)
    second, again = captured(saver, data, url)
    assert again == file  # one file
    run(extracts=0)
    (late, late_marked), (merged, merged_marked) = jobs_held(saver)
    assert (late_marked, merged_marked) == (False, True)
    real, inner = sandbox.run, {extracting.EXTRACT: extracting.handler(config, engine)}
    seen: list[Any] = []

    def meanwhile(entry: str, page: bytes, wall_s: float) -> Any:
        found = real(entry, page, wall_s)
        if not seen:  # the first job's read: the merged one, still queued, run to its end now
            seen.append(saver.rows("SELECT id, state FROM jobs WHERE id IN (%s, %s) ORDER BY id", late, merged))
            seen.append(worker.cycle(engine, inner, timedelta(seconds=30)))
            seen.append(saver.rows("SELECT state FROM jobs WHERE id = %s", merged))
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run(fetch=False)
    assert seen == [
        sorted([(late, "running"), (merged, "queued")]), True, [("succeeded",)],
    ]  # fmt: skip
    assert saver.rows("SELECT state FROM jobs WHERE id IN (%s, %s)", late, merged) == [("succeeded",)] * 2
    ((_, kind, subtype, state, *_, current),) = resources(saver)
    ((version, _, _, raw),) = versions(saver)
    assert (kind, subtype, state, current, str(raw)) == ("article", None, "ready", version, file)
    assert [item["status"] for item in saver.status(first)["items"] + saver.status(second)["items"]] == [
        "succeeded", "duplicate",
    ]  # fmt: skip


def edited(saver: Saver, resource: Any) -> Any:
    """A user's version of the resource (an edit, docs/06) made its current one, its revision one more: its id."""
    with saver.db.admin() as su:
        row = su.execute(
            """INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                           parser_version, pipeline_version, status, author_kind)
               SELECT workspace_id, id, '{"blocks": []}'::jsonb, repeat('d', 64), repeat('d', 64), 'edit/1', 'user/1',
                      'validated', 'user'
               FROM resources WHERE id = %s RETURNING id""",
            (resource,),
        ).fetchone()
        assert row is not None
        su.execute(
            "UPDATE resources SET current_version_id = %s, revision = revision + 1 WHERE id = %s", (row[0], resource)
        )
    return row[0]


@pytest.mark.parametrize("before", [False, True])
def test_a_new_article_s_capture_read_again_once_it_was_edited_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], before: bool
) -> None:
    """ADR-084 point 4 (R1-03): a new article's capture writes only while the article has no version, as a fetched
    page's does (ADR-058): its job run again once a user's edit is the current version changes nothing (the same
    content's version there is not made current over the edit), its revision as it was. So too with a capture accepted
    before it (its save's first job put off) merged in, its job not run (C5-01): the article's original is no file
    read for that save."""
    url = link(site, "/members/a")
    if before:
        one, _ = captured(saver, page_of("先受理的"), url)
        held(saver, pipeline.first_job_id(uuid.UUID(one)))
    captured(saver, page_of(SIGNED_IN), url)
    run()
    if before:
        held(saver, pipeline.first_job_id(uuid.UUID(one)), False)
        run(extracts=0)
        _, (merged, marked) = jobs_held(saver)
        assert marked
        held(saver, merged)
    ((resource, *_),) = resources(saver)
    mine = edited(saver, resource)
    ((*_, revision, _, _, _, current),) = resources(saver)
    assert current == mine
    (job, _), *_ = jobs_held(saver)
    saver.rows("UPDATE jobs SET state = 'queued', next_run_at = now() WHERE id = %s RETURNING id", job)
    run(fetch=False)
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", job) == [("succeeded",)]
    assert [(row[4], row[8]) for row in resources(saver)] == [(revision, mine)]


@pytest.mark.parametrize("before", [False, True])
def test_a_new_article_s_capture_edited_while_its_page_was_read_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, before: bool
) -> None:
    """ADR-084 point 4 (R1-03): the article is looked at again under its lock as the version is written: one with a
    version by then (an edit made current while the page was read) gets none from this capture; the item ends. So too
    with the same bytes captured before it (its save's first job put off), merged in, and that save cancelled: the
    original is the same file, but no page was read for that save (extract review R1-02)."""
    url = link(site, "/members/a")
    if before:
        one, _ = captured(saver, page_of(SIGNED_IN), url)
        held(saver, pipeline.first_job_id(uuid.UUID(one)))
    ingestion, _ = captured(saver, page_of(SIGNED_IN), url)
    run(extracts=0)
    if before:
        held(saver, pipeline.first_job_id(uuid.UUID(one)), False)
        run(extracts=0)
        assert cancel(saver, one).status_code == 200
        _, (merged, marked) = jobs_held(saver)
        assert marked and saver.rows("SELECT state FROM jobs WHERE id = %s", merged) == [("cancelled",)]
    ((resource, *_),) = resources(saver)
    real, made = sandbox.run, []

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        made.append(edited(saver, resource))
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run(fetch=False)
    assert ([row[8] for row in resources(saver)], versions(saver)) == (made, [])
    assert [item["status"] for item in saver.status(ingestion)["items"]] == ["succeeded"]


def test_a_capture_accepted_later_that_wrote_nothing_leaves_an_earlier_merged_one_its_page(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-084 point 4 (extract review R1-02): a capture accepted later stops an earlier one only once it wrote its
    version (or the same content is current). A page captured (A, 202) from an address no resource has, its save's
    first job put off; another (B) makes the article, and an edit is made current while B's page is read: B writes
    nothing, its job succeeded. A, merged in, then writes its page over the edit, as a capture merged into an article
    does: its version current, its file the original, its item duplicate."""
    url = link(site, "/members/new")
    one, file = captured(saver, page_of("先受理的"), url)
    held(saver, pipeline.first_job_id(uuid.UUID(one)))
    two, _ = captured(saver, page_of(SIGNED_IN), url)
    run(extracts=0)
    held(saver, pipeline.first_job_id(uuid.UUID(one)), False)
    run(extracts=0)
    (made, _), (merged, marked) = jobs_held(saver)
    assert marked
    held(saver, merged)
    ((resource, *_),) = resources(saver)
    real, mine = sandbox.run, []

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        mine.append(edited(saver, resource))
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run(fetch=False)
    monkeypatch.setattr(sandbox, "run", real)
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", made) == [("succeeded",)]
    assert ([row[8] for row in resources(saver)], versions(saver)) == (mine, [])
    held(saver, merged, False)
    run(fetch=False)
    ((version, document, _, raw),) = versions(saver)
    ((*_, original, current),) = resources(saver)
    assert (str(raw), str(original), current, "先受理的" in text_of(document)) == (file, file, version, True)
    assert [item["status"] for save in (one, two) for item in saver.status(save)["items"]] == [
        "duplicate", "succeeded",
    ]  # fmt: skip


def test_the_same_bytes_captured_again_and_the_new_article_read_first_keep_an_article_with_its_version(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4 (R2-01): as above, the other order: the new article's job first, once the capture merged in: it
    keeps no link (a capture merged into the article, its job not cancelled), its short body a version; the merged
    one's, the same content, changes nothing (R2-03): an article, one readable version, each receipt ended."""
    url = link(site, "/members/a")
    data = page_of(SIGNED_IN, more="")  # too little body for a new article (ADR-060)
    first, file = captured(saver, data, url)
    run(extracts=0)
    second, again = captured(saver, data, url)
    assert again == file  # one file
    run(extracts=0)
    (made, made_marked), (merged, merged_marked) = jobs_held(saver)
    assert (made_marked, merged_marked) == (False, True)
    saver.rows("UPDATE jobs SET next_run_at = now() + interval '1 hour' WHERE id = %s RETURNING id", merged)
    run(fetch=False)
    ((resource, kind, subtype, state, revision, *_, current),) = resources(saver)
    assert (kind, subtype, state, current is not None) == ("article", None, "ready", True)
    saver.rows("UPDATE jobs SET next_run_at = now() WHERE id = %s RETURNING id", merged)
    run(fetch=False)
    assert saver.rows("SELECT state FROM jobs WHERE id IN (%s, %s)", made, merged) == [("succeeded",)] * 2
    assert [(*row[:5], row[8]) for row in resources(saver)] == [(resource, "article", None, "ready", revision, current)]
    ((version, document, *_),) = versions(saver)
    assert version == current and SIGNED_IN in text_of(document)
    assert [item["status"] for item in saver.status(first)["items"] + saver.status(second)["items"]] == [
        "succeeded", "duplicate",
    ]  # fmt: skip


def test_a_capture_merged_in_and_cancelled_leaves_the_new_article_s_short_page_a_link(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4 (R2-01): only a capture merged in whose extract job is not cancelled keeps a new article's short
    page an article: the second save cancelled before the jobs ran, the first one's keeps it as a link (ADR-060)."""
    url = link(site, "/members/a")
    data = page_of(SIGNED_IN, more="")  # too little body for a new article (ADR-060)
    first, _ = captured(saver, data, url)
    run(extracts=0)
    second, _ = captured(saver, data, url)
    run(extracts=0)
    assert cancel(saver, second).status_code == 200
    run(fetch=False)
    ((_, kind, subtype, state, *_, current),) = resources(saver)
    assert (kind, subtype, state, current, versions(saver)) == ("website", "bookmark", "ready", None, [])
    assert [item["status"] for item in saver.status(first)["items"] + saver.status(second)["items"]] == [
        "succeeded", "cancelled",
    ]  # fmt: skip


def derived(saver: Saver, version: Any, step: str) -> Any:
    """A version made of `version` one step on (the structure job's, ADR-062; the images job's, ADR-070): its source
    the version's content, the same parser, its pipeline the version's and the step's, a content of its own; made the
    resource's current one, the revision one more: its id."""
    with saver.db.admin() as su:
        row = su.execute(
            """INSERT INTO content_versions(workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash,
                                           source_hash, parser_version, pipeline_version, status, author_kind)
               SELECT workspace_id, resource_id, raw_artifact_id, canonical_ast,
                      encode(sha256(convert_to(content_hash || ' ' || %s, 'UTF8')), 'hex'), content_hash,
                      parser_version, pipeline_version || ' ' || %s, 'validated', 'parser'
               FROM content_versions WHERE id = %s RETURNING id, resource_id""",
            (step, step, version),
        ).fetchone()
        assert row is not None
        su.execute("UPDATE resources SET current_version_id = %s, revision = revision + 1 WHERE id = %s", row)
    return row[0]


def structured(saver: Saver, version: Any, prompt: str = structuring.PROMPT_VERSION) -> Any:
    """What the structure job makes of `version` with this prompt (derived), that job succeeded: its id."""
    made = derived(saver, version, prompt)
    with saver.db.admin() as su:
        done = su.execute(
            "UPDATE jobs SET state = 'succeeded' WHERE type = %s AND payload ->> 'version_id' = %s RETURNING id",
            (structuring.STRUCTURE, str(version)),
        ).fetchall()
        assert len(done) == 1
    return made


@pytest.mark.parametrize("whose", ["the same member", "another member"])
def test_the_same_bytes_captured_again_after_the_structure_job_keep_the_structured_version(
    saver: Saver, site: Site, run: Callable[..., None], whose: str
) -> None:
    """ADR-084 point 4 (R2-03): the same content read again writes no version and queues no structure job: the version
    the structure job made of it, current, stays so (its revision as it was), whoever captured it again; the item
    duplicate."""
    url = link(site, "/members/a")
    data = page_of(SIGNED_IN)
    captured(saver, data, url)
    run()
    ((*_, parsed),) = resources(saver)
    now = structured(saver, parsed)
    second, _ = captured(saver, data, url)
    if whose == "another member":
        member = add_member(saver.db, saver.account)
        saver.rows("UPDATE ingestions SET created_by = %s WHERE id = %s RETURNING id", member, uuid.UUID(second))
    run(extracts=0)
    ((resource, *_, revision, _, _, _, current),) = resources(saver)  # the capture merged in (its sources, its policy)
    assert current == now
    run()
    assert [(row[0], row[4], row[8]) for row in resources(saver)] == [(resource, revision, now)]
    assert saver.rows(
        "SELECT state FROM jobs WHERE workspace_id = %s AND type = %s", saver.account.workspace_id,
        structuring.STRUCTURE,
    ) == [("succeeded",)]  # fmt: skip
    assert {row[0] for row in saver.rows(
        "SELECT state FROM jobs WHERE workspace_id = %s AND type = 'extract'", saver.account.workspace_id
    )} == {"succeeded"}  # fmt: skip
    assert [item["status"] for item in saver.status(second)["items"]] == ["duplicate"]


def test_the_same_bytes_captured_again_after_other_content_take_back_their_structured_version(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4 (R2-03): the same content read again once other content is current: the newest of its versions,
    the structure job's first (one made with an earlier prompt, then one with this one), made current again, the
    revision one more, the annotations following it (ADR-078); no version written, no structure job queued."""
    url = link(site, "/members/a")
    data = page_of(SIGNED_IN)
    captured(saver, data, url)
    run()
    ((resource, *_, parsed),) = resources(saver)
    earlier = structured(saver, parsed, "structure-v1")
    now = structured(saver, parsed)
    captured(saver, page_of("另一次的"), url)
    run()
    ((*_, other),) = resources(saver)
    assert other not in (parsed, earlier, now)
    note = waiting_elsewhere(saver, resource, SIGNED_IN)
    third, _ = captured(saver, data, url)
    run(extracts=0)
    ((*_, revision, _, _, _, _),) = resources(saver)  # the capture merged in (its sources, its policy)
    run()
    assert [(row[0], row[4], row[8]) for row in resources(saver)] == [(resource, revision + 1, now)]
    assert anchored_on(saver, note) == (now, "relocated")
    assert len(versions(saver)) == 4  # the first page's, what the structure job made of it twice, the other page's
    assert saver.rows(
        "SELECT count(*) FROM jobs WHERE workspace_id = %s AND type = %s", saver.account.workspace_id,
        structuring.STRUCTURE,
    ) == [(2,)]  # fmt: skip
    assert [item["status"] for item in saver.status(third)["items"]] == ["duplicate"]


@pytest.mark.parametrize("other", [False, True])
def test_the_same_bytes_captured_again_after_the_images_job_keep_or_take_back_its_version(
    saver: Saver, site: Site, run: Callable[..., None], other: bool
) -> None:
    """ADR-084 point 4 (R3-03): the versions made of the page step after step (the structure job's of the parser's,
    the images job's of that: ADR-070, each one's source the content of the one before, the same parser, its pipeline
    that one's and a step more) are the same content's, not one made of it by another pipeline or parser: captured
    again while the last is current, nothing changes; once other content is current, the newest of them, the images
    job's, is made current again, the revision one more. No version written."""
    url = link(site, "/members/a")
    data = page_of(SIGNED_IN)
    captured(saver, data, url)
    run()
    ((resource, *_, parsed),) = resources(saver)
    last = derived(saver, structured(saver, parsed), imaging.STEP)
    with saver.db.admin() as su:  # made of the parsed content later, but by another pipeline, or another parser
        su.execute(
            """INSERT INTO content_versions(workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash,
                                           source_hash, parser_version, pipeline_version, status, author_kind)
               SELECT workspace_id, resource_id, raw_artifact_id, canonical_ast, made.hash, content_hash,
                      CASE WHEN made.other THEN 'extract/9' ELSE parser_version END,
                      CASE WHEN made.other THEN pipeline_version || ' aside/1' ELSE 'rules/2' END, 'validated', 'parser'
               FROM content_versions, (VALUES (repeat('e', 64), FALSE), (repeat('f', 64), TRUE)) AS made(hash, other)
               WHERE id = %s""",
            (parsed,),
        )
    if other:
        captured(saver, page_of("另一次的"), url)
        run()
    again, _ = captured(saver, data, url)
    run(extracts=0)
    ((*_, revision, _, _, _, _),) = resources(saver)  # the capture merged in (its sources, its policy)
    run()
    assert [(row[0], row[4], row[8]) for row in resources(saver)] == [(resource, revision + other, last)]
    assert len(versions(saver)) == 5 + other
    assert [item["status"] for item in saver.status(again)["items"]] == ["duplicate"]


def test_two_pages_cleaned_alike_and_received_within_a_second_do_not_share_what_was_made_of_either(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    """ADR-084 point 4 (extract review R1-03): two captures of one address whose bytes differ only in what cleaning
    drops (a script), their files received within one second: their versions are two contents (captured_at to the
    microsecond), so what the images job made of the second is not the first's. The structure jobs end (no model),
    the images job the last end queued makes the second's images version current; the first captured again then: the
    first's version current again, its file the original downloaded."""
    url = link(site, "/members/a")
    data = with_image(site, "同样的正文")
    other = data.replace(b"</body>", b"<script>var token = 1;</script></body>")
    first_file, second_file = page_file(saver, data), page_file(saver, other)
    for file, at in ((first_file, "00:00:00.100000"), (second_file, "00:00:00.200000")):
        saver.rows("UPDATE artifacts SET created_at = CAST(%s AS timestamptz) WHERE id = %s RETURNING id",
                   f"2026-12-01 {at}+00", uuid.UUID(file))  # fmt: skip
    for file in (first_file, second_file):
        assert saver.post(capture_of([file], url)).status_code == 202
        run()
    first, second = (row[0] for row in versions(saver))
    ((resource, *_, current),) = resources(saver)
    assert current == second
    for handlers in (
        {structuring.STRUCTURE: structuring.handler(config, engine)},
        {imaging.IMAGES: imaging.handler(config, engine)},
    ):
        while worker.cycle(engine, handlers, timedelta(seconds=30)):
            pass
    ((*_, current),) = resources(saver)
    assert archived(saver, current, second)
    captured(saver, data, url)
    run()
    ((*_, original, current),) = resources(saver)
    assert (str(original), current) == (first_file, first)
    shown = saver.contract.check("getResource", saver.page.get(f"/api/v1/resources/{resource}"))
    downloaded = saver.page.get(f"/api/v1/assets/{shown['original_asset_id']}")
    assert (downloaded.status_code, downloaded.content) == (200, data)


def stage_jobs(saver: Saver, kind: str, version: Any) -> list[tuple[Any, ...]]:
    """A stage's jobs of a version in the order queued: id, state, dedupe key, payload."""
    return saver.rows(
        """SELECT id, state, dedupe_key, payload FROM jobs
           WHERE workspace_id = %s AND type = %s AND payload ->> 'version_id' = %s ORDER BY created_at, id""",
        saver.account.workspace_id, kind, str(version),
    )  # fmt: skip


@pytest.mark.parametrize("old", ["exited", "refused", "asked", "waiting", "begun_before"])
def test_a_version_made_current_again_has_its_structure_job_queued_again_when_it_asked_no_model(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig, old: str
) -> None:
    """ADR-084 point 4 (R5-07, closing check C5-02): a page captured (A), its version current, its structure job
    queued; another page (B) made current before that job ran: run, it finds its version not current and ends, having
    asked no model (ADR-062 point 2), its images job queued (ADR-070). A captured again makes its version current: a
    structure job is queued after the one it had, whose end queues an images job after it; made current again once
    more, one after that one. So for one whose calls all failed (in ai_runs, `failed`: refused, not connected, or an
    error status; no answer came). One that asked a model (a call of it not failed) is not queued again, nor one still
    waiting: it reads the version current when it runs. The one queued after the first is still the last when the
    write-back that queued it began its transaction before the first's did (waiting on the article's lock the other
    held: its created_at the earlier), the next queued after it (found by key, not time: extract review R6-03)."""
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    url = link(site, "/members/a")
    data = page_of("第一次的")
    captured(saver, data, url)
    run()
    ((resource, *_, parsed),) = resources(saver)
    captured(saver, page_of("第二次的"), url)
    run()
    ((one, *_),) = stage_jobs(saver, structuring.STRUCTURE, parsed)
    images = imaging.key(parsed, None)  # the first images job of the resource's: after none
    if old != "waiting":
        while worker.cycle(engine, structure, timedelta(seconds=30)):
            pass
        assert [row[1] for row in stage_jobs(saver, structuring.STRUCTURE, parsed)] == ["succeeded"]
        assert [row[2] for row in stage_jobs(saver, imaging.IMAGES, parsed)] == [images]
    if old in ("asked", "refused"):
        ended = "succeeded" if old == "asked" else "failed"
        with saver.db.admin() as su:
            su.execute(
                """INSERT INTO ai_runs(workspace_id, resource_id, job_id, purpose, input_hash, prompt_version,
                                       model_version, state)
                   VALUES (%s, %s, %s, %s, repeat('0', 64), %s, 'local', %s)""",
                (saver.account.workspace_id, resource, one, structuring.PURPOSE, structuring.PROMPT_VERSION, ended),
            )
    captured(saver, data, url)
    run()
    ((*_, current),) = resources(saver)
    assert current == parsed
    found = stage_jobs(saver, structuring.STRUCTURE, parsed)
    if old in ("asked", "waiting"):
        assert [row[0] for row in found] == [one]
        return
    (_, (again, state, key, payload)) = found
    first = f"{structuring.STRUCTURE}:{parsed}:{structuring.PROMPT_VERSION}"
    assert (state, key, payload.get("after")) == ("queued", f"{first}:after:{one}", str(one))
    if old == "begun_before":
        with saver.db.admin() as su:
            su.execute("UPDATE jobs SET created_at = created_at - interval '1 hour' WHERE id = %s", (again,))
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    assert [row[1] for row in stage_jobs(saver, structuring.STRUCTURE, parsed)] == ["succeeded", "succeeded"]
    assert [row[2] for row in stage_jobs(saver, imaging.IMAGES, parsed)] == [images]  # the first, still queued
    captured(saver, page_of("第二次的"), url)  # B made current again, then A: queued after the last of A's
    run()
    captured(saver, data, url)
    run()
    *_, (_, state, key, _) = stage_jobs(saver, structuring.STRUCTURE, parsed)
    assert (state, key) == ("queued", f"{first}:after:{again}")


# The fake as a model the instance runs (outbound.host_listed), at an address nothing connects to.
HOSTED = HostModel(base_url=NOWHERE, provider_type="fake", role="generation", model_name="fake-m")


class Hosting(Recording):
    """The fake, the private slot pointed at it (`serve`) only once it is to answer (replying): until then the
    workspace has no model, and a structure job ends having asked none."""

    def __init__(self, serve: Callable[[], None]) -> None:
        super().__init__()
        self.serve = serve


@pytest.fixture
def model(saver: Saver, live_db: LiveDatabase) -> Hosting:
    """The fake as the saver's workspace's host model, the private slot's (a captured page is local_only: no remote
    model takes it), from replying on: it answers the structure stage with what it registers, and keeps each request
    it receives (extract review R1-08: the calls counted where the model receives them). The structure handler that
    asks it is given hosted(config)."""
    settings(live_db, saver.account)
    return Hosting(lambda: routing(
        live_db, saver.account, generation_private=add_entry(live_db, saver.account, "host", NOWHERE)
    ))  # fmt: skip


def hosted(config: AppConfig) -> AppConfig:
    """The instance's config with the fake listed among the models it runs (HOSTED), as the host entry is."""
    return config.model_copy(update={"host_models": (HOSTED,)})


def replying(model: Hosting, version: Any) -> None:
    """The private slot pointed at the model, and its answer about the version: valid, proposing nothing (the job
    ends, nothing written)."""
    model.serve()
    model.reply_for(structuring.PURPOSE, answer(version=version))


def asked(saver: Saver, model: Hosting) -> list[Any]:
    """The versions the model was asked about by the structure stage, in turn, as it received them; each with a call
    of the stage's answered in ai_runs."""
    found = [
        json.loads(body["messages"][1]["content"])["source_version_id"]
        for body in model.bodies
        if body["messages"][0]["content"] == structuring.PROMPT
    ]
    answered = saver.rows(
        "SELECT count(*) FROM ai_runs WHERE workspace_id = %s AND purpose = %s AND state = 'succeeded'",
        saver.account.workspace_id, structuring.PURPOSE,
    )  # fmt: skip
    assert answered == [(len(found),)]
    return [uuid.UUID(each) for each in found]


@pytest.mark.parametrize("when", ["before it read", "after it read", "after it read, having asked before"])
def test_a_version_made_current_again_while_its_structure_job_runs_is_asked_about_once_at_most(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
    when: str,
    model: Hosting,
) -> None:
    """ADR-084 point 4 (closing check C5-02): as above, A captured again while its first structure job runs. Before
    the job read the version, none is queued after it (it reads the version current and asks, once); after it read it
    not current, the job queues one after itself as it ends (under the resource's lock), which reads it current: the
    stage asks about A once either way, the images job the first's end queued still waiting. Unless an earlier attempt
    of it asked (a call of it `unknown`: closing re-check 1, its first follow-up): then none is queued, none asked.
    The model is asked as it receives the request (R1-08)."""
    structure = {structuring.STRUCTURE: structuring.handler(hosted(config), engine, fake=model)}
    url = link(site, "/members/a")
    data = page_of("第一次的")
    captured(saver, data, url)
    run()
    ((*_, parsed),) = resources(saver)
    captured(saver, page_of("第二次的"), url)
    run()
    ((one, *_),) = stage_jobs(saver, structuring.STRUCTURE, parsed)
    real = structuring._read

    def read(engine: Engine, job: Any) -> Any:
        if job.id == one and when == "before it read":
            captured(saver, data, url)
            run()
        found = real(engine, job)
        if job.id == one and when.startswith("after it read"):
            captured(saver, data, url)
            run()
        return found

    monkeypatch.setattr(structuring, "_read", read)
    replying(model, parsed)
    if when == "after it read, having asked before":
        ran(saver, one, "unknown")
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    ((*_, current),) = resources(saver)
    expected = [] if when == "after it read, having asked before" else [parsed]
    assert (current, asked(saver, model)) == (parsed, expected)
    found = stage_jobs(saver, structuring.STRUCTURE, parsed)
    first = f"{structuring.STRUCTURE}:{parsed}:{structuring.PROMPT_VERSION}"
    images = imaging.key(parsed, None)  # the first images job of the resource's: after none
    assert [row[2] for row in stage_jobs(saver, imaging.IMAGES, parsed)] == [images]  # the first's, not run
    if when != "after it read":
        assert [row[:3] for row in found] == [(one, "succeeded", first)]
        return
    (_, (_, state, key, payload)) = found
    assert (state, key, payload.get("after")) == ("succeeded", f"{first}:after:{one}", str(one))


def ran(saver: Saver, job: Any, state: str) -> None:
    """A call of the structure job's (its run in ai_runs) in this state, as the egress leaves one."""
    with saver.db.admin() as su:
        su.execute(
            """INSERT INTO ai_runs(workspace_id, resource_id, job_id, purpose, input_hash, prompt_version,
                                   model_version, state)
               SELECT workspace_id, (payload ->> 'resource_id')::uuid, id, %s, repeat('0', 64), %s, 'local', %s
               FROM jobs WHERE id = %s""",
            (structuring.PURPOSE, structuring.PROMPT_VERSION, state, job),
        )


def with_image(site: Site, text: str) -> bytes:
    """A page with one image, a PNG the site serves."""
    site.routes["/i.png"] = reply(200, PNG)
    return page_of(text, more=f"<p><img src='{link(site, '/i.png')}' alt='图'></p>{FILLER}")


def archived(saver: Saver, version: Any, of: Any) -> bool:
    """Whether the version is what the images job made of `of` (its source that one's content, its pipeline that
    one's and the step), its image archived."""
    return saver.rows(
        """SELECT v.source_hash = a.content_hash, v.pipeline_version = a.pipeline_version || ' ' || %s,
                  v.canonical_ast::text LIKE '%%"image_state": "archived"%%'
           FROM content_versions v, content_versions a WHERE v.id = %s AND a.id = %s""",
        imaging.STEP, version, of,
    ) == [(True, True, True)]  # fmt: skip


def test_an_images_job_queued_before_a_version_was_made_current_again_leaves_it_to_its_structure_job(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    model: Hosting,
) -> None:
    """ADR-084 point 4 (closing check C5-03): A captured with an image; B made current before A's structure job ran,
    which ends having done nothing, its images job queued (B's end queues none: that one is yet to run). A captured
    again (a structure job queued after its first): the images job queued before runs first and writes nothing (its
    write-back, under the resource's lock, finds the current version's structure job not ended); that job then reads A
    current and asks about it, and
    the images job its end queued archives A's image: the current version made of A by the images step."""
    url = link(site, "/members/a")
    data = with_image(site, "第一次的")
    captured(saver, data, url)
    run()
    ((*_, parsed),) = resources(saver)
    captured(saver, page_of("第二次的"), url)
    run()
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    images = {imaging.IMAGES: imaging.handler(config, engine)}
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    captured(saver, data, url)
    run()
    stale = [row[0] for row in saver.rows(
        "SELECT id FROM jobs WHERE workspace_id = %s AND type = %s", saver.account.workspace_id, imaging.IMAGES
    )]  # fmt: skip
    assert len(stale) == 1  # A's first structure job's
    while worker.cycle(engine, images, timedelta(seconds=30)):
        pass
    ((*_, current),) = resources(saver)
    assert current == parsed
    replying(model, parsed)
    answering = {structuring.STRUCTURE: structuring.handler(hosted(config), engine, fake=model)}
    while worker.cycle(engine, answering, timedelta(seconds=30)):
        pass
    assert asked(saver, model) == [parsed]
    while worker.cycle(engine, images, timedelta(seconds=30)):
        pass
    ((*_, current),) = resources(saver)
    assert archived(saver, current, parsed)


def test_a_structure_job_queued_after_one_whose_row_was_cleared_still_holds_its_version(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    """ADR-084 point 4 (extract review R6-03): as above, A's first structure job's end queued an images job, and A
    captured again queued a structure job after it; the first one's row is cleared after its retention (docs/16) before
    the images job runs. A's structure jobs are found by their keys whatever is cleared: the one queued after it has
    not ended, so the images job writes nothing, and A captured again after B queues none after it."""
    url = link(site, "/members/a")
    data, other = with_image(site, "第一次的"), page_of("第二次的")
    captured(saver, data, url)
    run()
    ((*_, parsed),) = resources(saver)
    captured(saver, other, url)
    run()
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    images = {imaging.IMAGES: imaging.handler(config, engine)}
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    captured(saver, data, url)
    run()
    (first, *_), (after, state, *_) = stage_jobs(saver, structuring.STRUCTURE, parsed)
    assert state == "queued"
    with saver.db.admin() as su:  # cleared after its retention
        su.execute("DELETE FROM jobs WHERE id = %s", (first,))
    while worker.cycle(engine, images, timedelta(seconds=30)):
        pass
    ((*_, current),) = resources(saver)
    assert current == parsed
    for page in (other, data):
        captured(saver, page, url)
        run()
    assert [row[0] for row in stage_jobs(saver, structuring.STRUCTURE, parsed)] == [after]


@pytest.mark.parametrize("images_job", ["ended", "running"])
def test_a_structure_job_retried_in_place_has_an_images_job_queued_after_the_one_that_left_its_version(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    images_job: str,
) -> None:
    """ADR-084 point 4 (closing re-check 1, C5-03-01): a page captured with an image, its structure job ended failed,
    its images job queued (ADR-070). An administrator's retry queues the structure job again in place, its id the
    same: the images job, run before it, leaves the version to it (writes nothing); its end then queues an images job
    after that one (refreshResource's key, ADR-071), which archives the image. So too when that images job is still
    running as the structure job ends (it may yet leave the version)."""
    url = link(site, "/members/a")
    captured(saver, with_image(site, "第一次的"), url)
    run()
    ((*_, parsed),) = resources(saver)
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    images = {imaging.IMAGES: imaging.handler(config, engine)}
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    ((job, *_),) = stage_jobs(saver, structuring.STRUCTURE, parsed)
    saver.rows("UPDATE jobs SET state = 'failed', error_code = %s WHERE id = %s RETURNING id",
               structuring.INVALID_OUTPUT, job)  # fmt: skip
    admin_job(saver, job, "retry")
    ((left, *_),) = stage_jobs(saver, imaging.IMAGES, parsed)
    if images_job == "ended":
        while worker.cycle(engine, images, timedelta(seconds=30)):
            pass
        ((*_, current),) = resources(saver)
        assert (current, saver.rows("SELECT state FROM jobs WHERE id = %s", left)) == (parsed, [("succeeded",)])
    else:  # taken by a worker, not ended
        saver.rows("""UPDATE jobs SET state = 'running', lease_token = gen_random_uuid(),
                                      lease_expires_at = now() + interval '1 hour' WHERE id = %s RETURNING id""",
                   left)  # fmt: skip
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    assert [row[2] for row in stage_jobs(saver, imaging.IMAGES, parsed)] == [
        imaging.key(parsed, None), imaging.key(parsed, left),
    ]  # fmt: skip
    if images_job == "running":  # it left the version
        saver.rows("UPDATE jobs SET state = 'succeeded', lease_token = NULL, lease_expires_at = NULL WHERE id = %s "
                   "RETURNING id", left)  # fmt: skip
    while worker.cycle(engine, images, timedelta(seconds=30)):
        pass
    ((*_, current),) = resources(saver)
    assert archived(saver, current, parsed)


@pytest.mark.parametrize("waiting", ["queued", "retry_wait"])
def test_an_images_job_a_refresh_queued_before_the_structure_job_ended_is_the_only_one(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    waiting: str,
) -> None:
    """ADR-084 point 4 (closing re-check 2, C5-03-01): a page captured with an image, its structure job not run yet;
    the user's refresh queues an images job (ADR-071: the resource had none, its key after none), still queued or, its
    first attempt failed, waiting for another try; the structure job's end then finds the resource's latest images job
    yet to run and queues none (it would have had the same key: a refresh and a structure job's end queue one between
    them). That one, run after, archives the image."""
    url = link(site, "/members/a")
    captured(saver, with_image(site, "第一次的"), url)
    run()
    ((resource, *_, parsed),) = resources(saver)
    response = refresh(saver, resource)
    assert response.status_code == 202, response.text
    queued = uuid.UUID(response.json()["job_id"])
    if waiting == "retry_wait":  # as jobs.fail leaves a retryable failure with attempts left, claimable at once
        with saver.db.admin() as su:
            su.execute("UPDATE jobs SET state = 'retry_wait', attempt = 1, next_run_at = now() WHERE id = %s",
                       (queued,))  # fmt: skip
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    assert [row[:3] for row in stage_jobs(saver, imaging.IMAGES, parsed)] == [
        (queued, waiting, f"{imaging.IMAGES}:{parsed}:{imaging.STEP}:after:none"),
    ]  # fmt: skip
    images = {imaging.IMAGES: imaging.handler(config, engine)}
    while worker.cycle(engine, images, timedelta(seconds=30)):
        pass
    ((*_, current),) = resources(saver)
    assert archived(saver, current, parsed)


def test_a_structure_job_s_end_finds_the_latest_images_job_waiting_not_the_first_that_ended(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
) -> None:
    """ADR-084 point 4 (closing re-check 3, C5-03-01-A: the resource's latest images job, whatever version it was
    queued for): a page captured with an image, its structure job ended and its images job ended (the image still
    missing); the user's refresh queues another after it. The page captured again with other text, its version
    current: its structure job's end finds the latest images job yet to run (it reads the version current when it
    runs) and queues none; not one after the first, which ended."""
    url = link(site, "/members/a")
    captured(saver, with_image(site, "第一次的"), url)
    run()
    ((resource, *_, first),) = resources(saver)
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    ((ended, *_),) = stage_jobs(saver, imaging.IMAGES, first)
    saver.rows("UPDATE jobs SET state = 'succeeded' WHERE id = %s RETURNING id", ended)  # it ran, archived nothing
    response = refresh(saver, resource)
    assert response.status_code == 202, response.text
    waiting = uuid.UUID(response.json()["job_id"])
    captured(saver, with_image(site, "第二次的"), url)
    run()
    ((*_, second),) = resources(saver)
    assert second != first
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    assert images_of(saver, resource) == [
        (ended, "succeeded", imaging.key(first, None)), (waiting, "queued", imaging.key(first, ended)),
    ]  # fmt: skip


def test_a_structure_job_s_end_waits_for_a_worker_taking_the_images_job_a_refresh_queued(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
) -> None:
    """ADR-084 point 4 (closing re-check 2, C5-03-01: the resource's latest images job found and locked by one
    statement, as refreshResource does): a page captured with an image, its structure job not run yet, the user's
    refresh queues an images job; a worker takes it, its claim not committed, as the structure job ends. The end waits
    for the claim and finds the images job running (one that may read the version before this end is committed, and
    leave it): it queues one after it, which archives the image once the first left the version."""
    url = link(site, "/members/a")
    captured(saver, with_image(site, "第一次的"), url)
    run()
    ((resource, *_, parsed),) = resources(saver)
    response = refresh(saver, resource)
    assert response.status_code == 202, response.text
    taken = uuid.UUID(response.json()["job_id"])
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (taken,))
        ending = behind(saver, holder, lambda: worker.cycle(engine, structure, timedelta(seconds=30)))
        holder.execute("""UPDATE jobs SET state = 'running', lease_token = gen_random_uuid(),
                                          lease_expires_at = now() + interval '1 hour' WHERE id = %s""",
                       (taken,))  # fmt: skip
        holder.commit()
    ending.finish()
    found = stage_jobs(saver, imaging.IMAGES, parsed)
    assert [(row[1], row[2]) for row in found] == [
        ("running", imaging.key(parsed, None)), ("queued", imaging.key(parsed, taken)),
    ]  # fmt: skip
    assert found[0][0] == taken
    saver.rows("UPDATE jobs SET state = 'succeeded', lease_token = NULL, lease_expires_at = NULL WHERE id = %s "
               "RETURNING id", taken)  # fmt: skip
    images = {imaging.IMAGES: imaging.handler(config, engine)}
    while worker.cycle(engine, images, timedelta(seconds=30)):
        pass
    ((*_, current),) = resources(saver)
    assert archived(saver, current, parsed)


def holding_enqueue(monkeypatch: pytest.MonkeyPatch, module: Any) -> Held:
    """The module's jobs.enqueue held at its start (its other names of app.jobs as they are): the caller has read and
    locked all it does before it queues."""
    held = Held(jobs.enqueue)
    monkeypatch.setattr(module, "jobs", types.SimpleNamespace(**{**vars(jobs), "enqueue": held}))
    return held


def later(saver: Saver, job: Any, than: Any) -> bool:
    """Whether the job's created_at is strictly later than the other's (not left to the ids' order)."""
    ((answer,),) = saver.rows(
        "SELECT (SELECT created_at FROM jobs WHERE id = %s) > (SELECT created_at FROM jobs WHERE id = %s)", job, than
    )
    return bool(answer)


def images_of(saver: Saver, resource: Any) -> list[tuple[Any, ...]]:
    """The resource's images jobs, whatever version each was queued for: id, state, dedupe key."""
    return saver.rows(
        """SELECT id, state, dedupe_key FROM jobs WHERE workspace_id = %s AND type = %s
             AND payload ->> 'resource_id' = %s ORDER BY created_at, id""",
        saver.account.workspace_id, imaging.IMAGES, str(resource),
    )  # fmt: skip


def two_captured(saver: Saver, site: Site, run: Callable[..., None]) -> tuple[Any, Any, Any]:
    """A page captured with an image, then another with one (current): the resource, the first version, the second."""
    url = link(site, "/members/a")
    captured(saver, with_image(site, "第一次的"), url)
    run()
    ((resource, *_, first),) = resources(saver)
    captured(saver, with_image(site, "第二次的"), url)
    run()
    ((*_, second),) = resources(saver)
    return resource, first, second


def test_a_refresh_waits_for_a_structure_job_s_end_queueing_an_images_job_for_another_version(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-084 point 4 (closing re-check 3, C5-03-01-A): A captured with an image, then B (current); A's structure job
    ends having read A not current, held just before it queues an images job (A's: the resource had none). The user's
    refresh for B, another version and another key, waits for the resource that end holds, then finds its images job
    queued: 409, and the resource has that one images job."""
    resource, first, _ = two_captured(saver, site, run)
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    held = holding_enqueue(monkeypatch, imaging)
    ending = Background(lambda: worker.cycle(engine, structure, timedelta(seconds=30)))
    try:
        assert held.reached.wait(10)
        asked = Background(lambda: refresh(saver, resource))
        settled(saver, asked, held)
    finally:
        held.go.set()
    ending.finish()
    response = asked.finish()
    assert response.status_code == 409, response.text
    assert [row[1:] for row in images_of(saver, resource)] == [("queued", imaging.key(first, None))]


def test_a_structure_job_s_end_waits_for_a_refresh_queueing_an_images_job_for_another_version(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-084 point 4 (closing re-check 3, C5-03-01-A): A captured with an image, then B, then A made current again;
    A's structure job reads A current and, about to ask (no model: it ends having done nothing, with no write-back to
    lock the resource), waits while B is made current and the user's refresh for B is held just before it queues an
    images job (the resource had none). The structure job's end waits for the resource the refresh holds, then finds
    its images job queued and queues none: the resource has the refresh's one images job."""
    resource, first, second = two_captured(saver, site, run)
    assert activate(saver, resource, first, revision_of(saver, resource)).status_code == 200
    asking = Held(structuring._ask)
    monkeypatch.setattr(structuring, "_ask", asking)
    held = holding_enqueue(monkeypatch, resource_api)
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    ending = Background(lambda: worker.cycle(engine, structure, timedelta(seconds=30)))
    try:
        assert asking.reached.wait(10)
        assert activate(saver, resource, second, revision_of(saver, resource)).status_code == 200
        asked = Background(lambda: refresh(saver, resource))
        assert held.reached.wait(10)
        asking.go.set()
        settled(saver, ending, held)
    finally:
        asking.go.set()
        held.go.set()
    ending.finish()
    response = asked.finish()
    assert response.status_code == 202, response.text
    queued = uuid.UUID(response.json()["job_id"])
    assert images_of(saver, resource) == [(queued, "queued", imaging.key(second, None))]


def test_an_images_job_a_structure_job_s_end_queues_after_one_a_refresh_queued_meanwhile_is_the_latest(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-084 point 4 (closing re-check 3, C5-03-01-B): a page captured with an image; its structure job ends (no
    model: having done nothing), held, its ending transaction begun, just before it queues the images job. The user's
    refresh queues one meanwhile (the resource had none) and a worker takes it; the end then queues one after it, the
    later of the two in the jobs' order though its transaction began first. Both ended, the image still missing, a
    refresh queues a new images job, after that one."""
    url = link(site, "/members/a")
    captured(saver, with_image(site, "第一次的"), url)
    run()
    ((resource, *_, parsed),) = resources(saver)
    queueing = Held(imaging.queue)
    monkeypatch.setattr(imaging, "queue", queueing)
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    ending = Background(lambda: worker.cycle(engine, structure, timedelta(seconds=30)))
    try:
        assert queueing.reached.wait(10)
        response = refresh(saver, resource)
        assert response.status_code == 202, response.text
        taken = uuid.UUID(response.json()["job_id"])
        saver.rows("""UPDATE jobs SET state = 'running', lease_token = gen_random_uuid(),
                                      lease_expires_at = now() + interval '1 hour' WHERE id = %s RETURNING id""",
                   taken)  # fmt: skip
    finally:
        queueing.go.set()
    ending.finish()
    found = {row[0]: row[1:] for row in images_of(saver, resource)}
    (after,) = set(found) - {taken}
    assert found == {taken: ("running", imaging.key(parsed, None)), after: ("queued", imaging.key(parsed, taken))}
    assert later(saver, after, taken)
    saver.rows("""UPDATE jobs SET state = 'succeeded', lease_token = NULL, lease_expires_at = NULL
                  WHERE id IN (%s, %s) RETURNING id""", taken, after)  # fmt: skip
    response = refresh(saver, resource)
    assert response.status_code == 202, response.text
    again = uuid.UUID(response.json()["job_id"])
    assert (again in found, images_of(saver, resource)[-1]) == (False, (again, "queued", imaging.key(parsed, after)))


def test_an_images_job_a_refresh_queues_after_one_a_structure_job_s_end_queued_meanwhile_is_the_latest(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-084 point 4 (closing re-check 3, C5-03-01-B, refreshResource's side): a page captured with an image; the
    user's refresh, its transaction begun, is held before it looks at the images jobs; the structure job's end queues
    one meanwhile (the resource had none), which ends. The refresh queues one after it, the later of the two in the
    jobs' order though its transaction began first; that one ended too, the image still missing, a refresh queues a
    new images job, after it."""
    url = link(site, "/members/a")
    captured(saver, with_image(site, "第一次的"), url)
    run()
    ((resource, *_, parsed),) = resources(saver)
    looking = Held(resource_api.images_left)
    monkeypatch.setattr(resource_api, "images_left", looking)
    asked = Background(lambda: refresh(saver, resource))
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    try:
        assert looking.reached.wait(10)
        while worker.cycle(engine, structure, timedelta(seconds=30)):
            pass
        ((ended, _, key),) = images_of(saver, resource)
        assert key == imaging.key(parsed, None)
        saver.rows("UPDATE jobs SET state = 'succeeded' WHERE id = %s RETURNING id", ended)
    finally:
        looking.go.set()
    response = asked.finish()
    assert response.status_code == 202, response.text
    after = uuid.UUID(response.json()["job_id"])
    saver.rows("UPDATE jobs SET state = 'succeeded' WHERE id = %s RETURNING id", after)
    response = refresh(saver, resource)
    assert response.status_code == 202, response.text
    again = uuid.UUID(response.json()["job_id"])
    assert [row[0] for row in images_of(saver, resource)] == [ended, after, again]
    assert (later(saver, after, ended), later(saver, again, after)) == (True, True)
    assert images_of(saver, resource)[1:] == [
        (after, "succeeded", imaging.key(parsed, ended)), (again, "queued", imaging.key(parsed, after)),
    ]  # fmt: skip


def test_a_refresh_and_a_cancel_of_a_capture_merged_into_the_article_in_one_session_both_end(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-084 point 4 (closing re-check 4, C5-03-01-A-1): an article captured with an image (its version's image
    missing), another capture merged into it, waiting for its extraction. In one session the user refreshes the
    article's images, the refresh held once it holds the resource shared, before it takes the session's row; and
    cancels the later save, whose trash may take the article (its item no duplicate yet). The cancel takes the
    resource before the session's row, as the refresh does: it waits for the refresh, and both end, the refresh 202,
    the cancel 200; the article is kept (it has another source) and the merged item cancelled."""
    url = link(site, "/members/a")
    captured(saver, with_image(site, "第一次的"), url)
    run()
    ((resource, *_),) = resources(saver)
    merged, _ = captured(saver, page_of("第二次的"), url)
    run(extracts=0)
    signing = Held(auth.still_signed_in)
    monkeypatch.setattr(resource_api, "still_signed_in", signing)
    asked = Background(lambda: refresh(saver, resource))
    try:
        assert signing.reached.wait(10)
        cancelling = Background(lambda: cancel(saver, merged))
        settled(saver, cancelling, signing)
    finally:
        signing.go.set()
    response = asked.finish()
    assert response.status_code == 202, response.text
    response = cancelling.finish()
    assert response.status_code == 200, response.text
    assert saver.rows("SELECT deleted_at, library_state FROM resources WHERE id = %s", resource) == [(None, "saved")]
    status = saver.status(merged)
    assert (status["status"], [item["status"] for item in status["items"]]) == ("cancelled", ["cancelled"])


def test_an_earlier_structure_job_retried_in_place_is_left_the_version_and_none_is_queued_after_the_last(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    model: Hosting,
) -> None:
    """ADR-084 point 4 (closing re-check 1, C5-03-02): A captured with an image; B made current before A's structure
    job (S0) ran; S0 ended failed, its calls all failed; A captured again: S1 queued after it, which ends (no model).
    An administrator's retry queues S0 again in place: any of A's structure jobs not ended counts, the last or not. A
    captured again after B once more queues none after S1; the images jobs leave A to S0, which reads A current and
    asks, once; once it asked (a call of it not failed) A captured again after B queues none either; the images job
    S0's end queued archives A's image."""
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    images = {imaging.IMAGES: imaging.handler(config, engine)}
    url = link(site, "/members/a")
    data, other = with_image(site, "第一次的"), page_of("第二次的")
    captured(saver, data, url)
    run()
    ((*_, parsed),) = resources(saver)
    captured(saver, other, url)
    run()
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    ((s0, *_),) = stage_jobs(saver, structuring.STRUCTURE, parsed)
    saver.rows("UPDATE jobs SET state = 'failed', error_code = %s WHERE id = %s RETURNING id",
               structuring.INVALID_OUTPUT, s0)  # fmt: skip
    ran(saver, s0, "failed")
    captured(saver, data, url)
    run()
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    admin_job(saver, s0, "retry")
    for page in (other, data):
        captured(saver, page, url)
        run()
    head, *rest = stage_jobs(saver, structuring.STRUCTURE, parsed)
    assert (head[:2], [row[1] for row in rest]) == ((s0, "queued"), ["succeeded"])  # S1 ended, none after it
    while worker.cycle(engine, images, timedelta(seconds=30)):
        pass
    ((*_, current),) = resources(saver)
    assert current == parsed
    replying(model, parsed)
    answering = {structuring.STRUCTURE: structuring.handler(hosted(config), engine, fake=model)}
    while worker.cycle(engine, answering, timedelta(seconds=30)):
        pass
    assert asked(saver, model) == [parsed]  # its call answered: changing nothing, nothing written
    for page in (other, data):
        captured(saver, page, url)
        run()
    assert len(stage_jobs(saver, structuring.STRUCTURE, parsed)) == 2
    while worker.cycle(engine, images, timedelta(seconds=30)):
        pass
    ((*_, current),) = resources(saver)
    assert archived(saver, current, parsed)


@pytest.mark.parametrize("merged", [False, True])
def test_an_original_quarantined_after_the_page_was_read_is_written_nowhere(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, merged: bool
) -> None:
    """ADR-084 point 4 (R2-02): the write-back checks the original under its lock, as a conversion's does (ADR-083
    point 3): quarantined after the child read it, the job fails for good (original_unavailable), nothing written, no
    structure job: a new article failed with no version, an article merged into its version, state and revision as
    they were; the item ended: succeeded, or failed (ITEM_FAILED) for the page merged in, not kept (R5-02), and its
    save with it."""
    url = link(site, "/a" if merged else "/members/a")
    if merged:  # what the server fetched was the sign-in page, made a version
        site.routes["/a"] = reply(200, page_of("请先登录", FILLER), HTML)
        saver.save(url)
        run()
    ingestion, file = captured(saver, page_of(SIGNED_IN), url)
    run(extracts=0)
    before = resources(saver)
    real = sandbox.run

    def quarantined(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        with saver.db.admin() as su:
            su.execute("UPDATE artifacts SET state = 'quarantined' WHERE id = %s", (uuid.UUID(file),))
        return found

    monkeypatch.setattr(sandbox, "run", quarantined)
    run(fetch=False)
    assert saver.rows(
        """SELECT state, error_code FROM jobs WHERE workspace_id = %s AND type = 'extract' AND payload ->> 'item_id' =
           (SELECT id::text FROM ingestion_items WHERE ingestion_id = %s)""",
        saver.account.workspace_id, uuid.UUID(ingestion),
    ) == [("failed", extracting.ORIGINAL_UNAVAILABLE)]  # fmt: skip
    ((_, kind, _, state, *_, current),) = resources(saver)
    if merged:  # the article as it was, its original the fetched page's (R3-02)
        assert resources(saver) == before
        assert len(versions(saver)) == 1  # the fetched page's
    else:
        assert (kind, state, current, versions(saver)) == ("article", "failed", None, [])
    assert saver.rows(
        "SELECT count(*) FROM jobs WHERE workspace_id = %s AND type = %s", saver.account.workspace_id,
        structuring.STRUCTURE,
    ) == [(1 if merged else 0,)]  # fmt: skip
    shown = saver.status(ingestion)
    ((status, warnings),) = [(item["status"], item["warnings"]) for item in shown["items"]]
    assert (shown["status"], status, warnings) == (
        ("failed", "failed", [pipeline.ITEM_FAILED]) if merged else ("completed", "succeeded", [])
    )


def test_a_merged_capture_failed_for_its_original_and_retried_once_it_is_back_ends_duplicate(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-084 point 4 (R5-02): a capture merged into an article, its original quarantined after the child read it: the
    job fails for good, the item failed (ITEM_FAILED), the save too; the original available again, an administrator
    retries the job: the page written (its version current, its file the original), the item duplicate, the save
    completed (as a file's conversion run again recovers its item, ADR-083 point 3)."""
    site.routes["/a"] = reply(200, page_of("请先登录", FILLER), HTML)
    url = link(site, "/a")
    saver.save(url)
    run()
    ingestion, file = captured(saver, page_of(SIGNED_IN), url)
    run(extracts=0)
    real = sandbox.run

    def quarantined(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        with saver.db.admin() as su:
            su.execute("UPDATE artifacts SET state = 'quarantined' WHERE id = %s", (uuid.UUID(file),))
        return found

    monkeypatch.setattr(sandbox, "run", quarantined)
    run(fetch=False)
    assert saver.status(ingestion)["status"] == "failed"
    monkeypatch.setattr(sandbox, "run", real)
    with saver.db.admin() as su:
        su.execute("UPDATE artifacts SET state = 'available' WHERE id = %s", (uuid.UUID(file),))
    _, (job, _) = jobs_held(saver)
    admin_job(saver, job, "retry")
    run(fetch=False)
    *_, (version, document, _, raw) = versions(saver)
    ((*_, original, current),) = resources(saver)
    assert (str(original), str(raw), current, SIGNED_IN in text_of(document)) == (file, file, version, True)
    shown = saver.status(ingestion)
    assert (shown["status"], [item["status"] for item in shown["items"]]) == ("completed", ["duplicate"])


def test_an_earlier_merged_capture_s_job_cancelled_by_an_administrator_shows_cancelled_on_its_receipt(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4 (R2-06): an item's extract job is found by its own file, not the article's original now: the
    page captured again (another file) before the first capture's job ran, an administrator cancels that job: its
    receipt shows the item cancelled, and the user's cancel finds the save ended (409); the later capture's as its job
    leaves it."""
    site.routes["/members/a"] = reply(403)
    url = link(site, "/members/a")
    saver.save(url)
    run()
    one, _ = captured(saver, page_of("第一次的"), url)
    run(extracts=0)
    two, _ = captured(saver, page_of("第二次的"), url)
    run(extracts=0)
    (job, _), _ = jobs_held(saver)
    admin_job(saver, job, "cancel")
    for _ in range(2):  # before the worker's cycle and after it
        assert [item["status"] for item in saver.status(one)["items"]] == ["cancelled"]
        assert cancel(saver, one).status_code == 409
        run(fetch=False)
    assert [item["status"] for item in saver.status(two)["items"]] == ["duplicate"]


def test_a_fetched_page_s_extract_job_cancelled_by_an_administrator_stays_shown_once_a_capture_took_its_place(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4 (R5-06): the server fetched the page and an administrator cancelled its extract job (the item
    processing in its row, its receipt cancelled); a capture merged in then writes its version, its file the article's
    original: the first save's item is found by its own save and item, its receipt still cancelled, the save shown
    ended, and the user's cancel finds it so (409)."""
    site.routes["/a"] = reply(200, page_of("请先登录", FILLER), HTML)
    url = link(site, "/a")
    first = saver.save(url)["ingestion_id"]
    run(extracts=0)
    ((job, _),) = jobs_held(saver)
    admin_job(saver, job, "cancel")
    assert [item["status"] for item in saver.status(first)["items"]] == ["cancelled"]
    _, file = captured(saver, page_of(SIGNED_IN), url)
    run(fetch=False)
    ((*_, original, current),) = resources(saver)
    assert (str(original), current is not None) == (file, True)
    shown = saver.status(first)
    assert [item["status"] for item in shown["items"]] == ["cancelled"]
    assert shown["status"] not in ("accepted", "processing")
    assert cancel(saver, first).status_code == 409


@pytest.mark.parametrize("tracked", [False, True])
def test_the_same_bytes_captured_from_two_entries_are_one_version_from_one_address_two_from_two(
    saver: Saver, site: Site, run: Callable[..., None], tracked: bool
) -> None:
    """ADR-084 point 4 (R1-06, R3-04): a version is its parse's input's, the page's address and bytes (its source hash):
    one for the same address and bytes (ADR-058's reuse), its source the capture that wrote it, captured when the bytes
    were first received, the second capture's kind in its own save and source record; the same bytes from another
    address the article is known by too (a tracking parameter's, ADR-044) another version, the current one, its source
    that capture's."""
    url = link(site, "/members/a")
    data = page_of(SIGNED_IN)
    first, file = captured(saver, data, url)
    run()
    address = f"{url}?utm_source=feed" if tracked else url
    response = saver.post(capture_of([page_file(saver, data)], address, source_kind="api", client="api"))
    assert response.status_code == 202, response.text
    second = response.json()["ingestion_id"]
    run()
    found = versions(saver)
    when, nobody = received(saver, file), {"author": None, "published_at": None}
    assert [(str(raw), document["source"]) for _, document, _, raw in found] == [
        (file, {"kind": "extension", "url": url, **nobody, "captured_at": when}),
        *([(file, {"kind": "api", "url": address, **nobody, "captured_at": when})] if tracked else []),
    ]
    ((resource, *_, current),) = resources(saver)
    assert current == found[-1][0]
    assert saver.rows(
        "SELECT capture_method, source_url FROM resource_sources WHERE resource_id = %s ORDER BY captured_at", resource
    ) == [("extension", url), ("api", address)]
    assert saver.rows("SELECT raw_payload ->> 'source_kind' FROM ingestions WHERE id = %s", uuid.UUID(second)) == [
        ("api",)
    ]
    assert [item["status"] for item in saver.status(first)["items"] + saver.status(second)["items"]] == [
        "succeeded", "duplicate",
    ]  # fmt: skip


@pytest.mark.parametrize("when", ["queued", "running"])
def test_a_capture_merged_into_an_article_cancelled_before_its_extraction_ends_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, when: str
) -> None:
    """ADR-084 point 5 (R1-05): the save is in progress till its extract job ends: cancelled while the job waits, or
    while it runs (its write-back then rolled back whole), 200; the item cancelled; the article keeps its state and
    (no) versions, the first save's item its own receipt."""
    site.routes["/members/a"] = reply(403)
    url = link(site, "/members/a")
    first = saver.save(url)["ingestion_id"]
    run()
    second, _ = captured(saver, page_of(SIGNED_IN), url)
    answered: list[int] = []
    if when == "queued":
        run(extracts=0)
        answered.append(cancel(saver, second).status_code)
    else:
        real = sandbox.run

        def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
            found = real(entry, data, wall_s)
            answered.append(cancel(saver, second).status_code)
            return found

        monkeypatch.setattr(sandbox, "run", meanwhile)
    run()
    assert answered == [200]
    assert [item["status"] for item in saver.status(second)["items"]] == ["cancelled"]
    assert saver.rows(
        "SELECT state FROM jobs WHERE workspace_id = %s AND type = 'extract'", saver.account.workspace_id
    ) == [("cancelled",)]
    assert versions(saver) == []
    ((_, kind, _, state, *_, original, _),) = resources(saver)
    assert (kind, state, original) == ("article", "needs_action", None)  # no original yet (R3-02)
    (again,) = saver.status(first)["items"]
    assert (again["status"], again["warnings"]) == ("needs_action", ["FETCH_BLOCKED"])


@pytest.mark.parametrize("later", ["another page", "the same page"])
def test_a_merged_capture_failed_for_its_original_and_retried_after_a_later_one_wrote(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, later: str
) -> None:
    """ADR-084 point 4 (R5-02): as above, the capture's job failed for good (its original quarantined after the child
    read it), the original available again; a capture accepted after it is merged in and writes its page first. An
    administrator then retries the first job: it writes nothing (a capture accepted after it wrote); the article's
    version and original, and its revision, the later capture's. Its item and save stay failed when that is another
    page; when it is the same page (the same bytes from the same address: the same content current), the item ends
    duplicate and the save completed (extract review R1-04)."""
    site.routes["/a"] = reply(200, page_of("请先登录", FILLER), HTML)
    url = link(site, "/a")
    saver.save(url)
    run()
    ingestion, file = captured(saver, page_of(SIGNED_IN), url)
    run(extracts=0)
    real = sandbox.run

    def quarantined(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        with saver.db.admin() as su:
            su.execute("UPDATE artifacts SET state = 'quarantined' WHERE id = %s", (uuid.UUID(file),))
        return found

    monkeypatch.setattr(sandbox, "run", quarantined)
    run(fetch=False)
    assert saver.status(ingestion)["status"] == "failed"
    monkeypatch.setattr(sandbox, "run", real)
    with saver.db.admin() as su:
        su.execute("UPDATE artifacts SET state = 'available' WHERE id = %s", (uuid.UUID(file),))
    same = later == "the same page"
    _, written = captured(saver, page_of(SIGNED_IN) if same else page_of("后来的"), url)
    assert (written == file) is same
    run(fetch=False)
    *_, (version, *_) = versions(saver)
    ((resource, *_),) = resources(saver)
    revision = revision_of(saver, resource)
    _, (job, _), _ = jobs_held(saver)
    admin_job(saver, job, "retry")
    run(fetch=False)
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", job) == [("succeeded",)]
    ((*_, original, current),) = resources(saver)
    assert (str(original), current, revision_of(saver, resource)) == (written, version, revision)
    shown = saver.status(ingestion)
    ended = ("completed", [("duplicate", [])]) if same else ("failed", [("failed", [pipeline.ITEM_FAILED])])
    assert (shown["status"], [(item["status"], item["warnings"]) for item in shown["items"]]) == ended


def test_a_merged_capture_failed_for_good_and_retried_while_a_later_one_writes_stays_failed(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-084 point 4 (R5-02): as above, the capture's job failed for good, the original available again, and an
    administrator retries it; while its retry reads the page, a capture accepted after it is merged in and writes
    another page. The retry's write-back finds a capture accepted later read (superseded): it writes nothing, and its
    item and save stay failed; the article's version and original the later capture's."""
    site.routes["/a"] = reply(200, page_of("请先登录", FILLER), HTML)
    url = link(site, "/a")
    saver.save(url)
    run()
    ingestion, file = captured(saver, page_of(SIGNED_IN), url)
    run(extracts=0)
    real = sandbox.run

    def quarantined(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        with saver.db.admin() as su:
            su.execute("UPDATE artifacts SET state = 'quarantined' WHERE id = %s", (uuid.UUID(file),))
        return found

    monkeypatch.setattr(sandbox, "run", quarantined)
    run(fetch=False)
    assert saver.status(ingestion)["status"] == "failed"
    with saver.db.admin() as su:
        su.execute("UPDATE artifacts SET state = 'available' WHERE id = %s", (uuid.UUID(file),))
    _, (job, _) = jobs_held(saver)
    later: list[str] = []

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        if not later:  # the retry's read: the later capture accepted and written before its write-back
            later.append(captured(saver, page_of("后来的"), url)[1])
            run(fetch=False)
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    admin_job(saver, job, "retry")
    run(fetch=False)
    *_, (version, *_) = versions(saver)
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", job) == [("succeeded",)]
    ((*_, original, current),) = resources(saver)
    assert ([str(original)], current) == (later, version)
    shown = saver.status(ingestion)
    assert (shown["status"], [(item["status"], item["warnings"]) for item in shown["items"]]) == (
        "failed", [("failed", [pipeline.ITEM_FAILED])],
    )  # fmt: skip


@pytest.mark.parametrize("before", ["none", "partial", "with a version", "blocked"])
def test_an_extraction_failed_for_good_fails_a_new_article_only(
    saver: Saver, site: Site, run: Callable[..., None], before: str
) -> None:
    """ADR-084 point 4 (ADR-058 point 5): a page the child cannot take (past its bounds) fails the job at once; a new
    article is failed, its original the page, its item succeeded; one the page was merged into (its fetch still to
    run, done, or blocked) keeps its state, versions and original (none, the fetched page's: R3-02), and the item fails
    (ITEM_FAILED: the page not kept, R5-02), its save too; the first save's item keeps its own receipt."""
    site.routes["/a"] = reply(403) if before == "blocked" else reply(200, page_of("服务器取到的"), HTML)
    url = link(site, "/a")
    first = None
    if before != "none":
        first = saver.save(url)["ingestion_id"]
        run(fetch=before in ("with a version", "blocked"))
    kept = [(row[3], row[8], row[7]) for row in resources(saver)]  # state, current version, original
    assert [state for state, *_ in kept] == {
        "none": [], "partial": ["partial"], "with a version": ["ready"], "blocked": ["needs_action"],
    }[before]  # fmt: skip
    ingestion, file = captured(saver, UNREADABLE, url)
    run(fetch=False)
    ((state, attempt, error),) = saver.rows(
        """SELECT state, attempt, error_code FROM jobs
           WHERE workspace_id = %s AND type = 'extract' AND payload ->> 'artifact_id' = %s""",
        saver.account.workspace_id,
        file,
    )
    assert (state, attempt, error) == ("failed", 1, "AST_LIMIT_EXCEEDED")
    ((*_, now, _, _, _, original, current),) = resources(saver)
    assert (now, current, original) == (kept[0] if kept else ("failed", None, uuid.UUID(file)))
    shown = saver.status(ingestion)
    ((status, warnings),) = [(item["status"], item["warnings"]) for item in shown["items"]]
    if first is None:
        assert (shown["status"], status) == ("completed", "succeeded")
    else:
        assert (shown["status"], status, warnings) == ("failed", "failed", [pipeline.ITEM_FAILED])
        (again,) = saver.status(first)["items"]  # its own receipt as it was
        receipts = {"partial": "processing", "with a version": "succeeded", "blocked": "needs_action"}
        assert again["status"] == receipts[before]


def test_a_captured_page_s_links_are_made_whole_by_its_address(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4: the child is given the item's source_url first, the page's relative links made whole by it;
    the version's source is that address; the page's byte order mark is no text."""
    url = link(site, "/%E6%96%87%E7%AB%A0/a")
    data = b"\xef\xbb\xbf" + page_of(f"{SIGNED_IN}，见 <a href='b'>下一篇</a>")
    captured(saver, data, url)
    run()
    ((_, document, *_),) = versions(saver)
    assert (document["source"]["url"], document["title"]) == (url, TITLE)
    marks = [mark for block in canonical.walk(document["blocks"]) for mark in block["attrs"].get("marks", [])]
    assert [mark["href"] for mark in marks if mark["type"] == "link"] == [
        f"http://pages.test:{site.port}/%E6%96%87%E7%AB%A0/b"
    ]


def test_two_refreshes_either_side_of_a_version_made_current_queue_one_images_job(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-084 point 4 (extract review R1-05): two versions with an image missing, B current. A refresh reads B before
    it takes the resource's lock (held there); A is made current; another refresh reads A, takes the lock (shared) and
    finds no images job (held just before it queues one). The first, let go, takes the lock too and reads the version
    under it, A: one images job, A's, queued by whichever came first; both answered 202."""
    resource, first, _ = two_captured(saver, site, run)
    real, held = resource_api._images, Held(resource_api._images)

    def images(*args: Any) -> Any:
        return held(*args) if not held.reached.is_set() else real(*args)

    monkeypatch.setattr(resource_api, "_images", images)
    queueing = holding_enqueue(monkeypatch, resource_api)
    one = Background(lambda: refresh(saver, resource))
    try:
        assert held.reached.wait(10)
        assert activate(saver, resource, first, revision_of(saver, resource)).status_code == 200
        two = Background(lambda: refresh(saver, resource))
        assert queueing.reached.wait(10)
        held.go.set()
        settled(saver, one, queueing)
    finally:
        held.go.set()
        queueing.go.set()
    assert [one.finish().status_code, two.finish().status_code] == [202, 202]
    assert [row[1:] for row in images_of(saver, resource)] == [("queued", imaging.key(first, None))]


def test_a_refresh_waiting_for_the_resource_queues_the_images_job_for_the_version_current_once_it_has_it(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-084 point 4 (extract review R1-05): two versions with an image missing, B current. A is being made current
    (activateContentVersion holds the resource, held before it commits); a refresh reads B, then waits for the
    resource's lock; once A is current and the lock is the refresh's, it reads the resource again: the images job is
    A's (its key and payload), not B's it read first."""
    resource, first, _ = two_captured(saver, site, run)
    held = Held(annotating.relocate)
    monkeypatch.setattr(annotating, "relocate", held)
    revision = revision_of(saver, resource)
    making = Background(lambda: activate(saver, resource, first, revision))
    try:
        assert held.reached.wait(10)
        asked = Background(lambda: refresh(saver, resource))
        settled(saver, asked, held)
    finally:
        held.go.set()
    assert making.finish().status_code == 200
    response = asked.finish()
    assert response.status_code == 202, response.text
    ((job, state, key),) = images_of(saver, resource)
    assert (state, key) == ("queued", imaging.key(first, None))
    assert saver.rows("SELECT payload ->> 'version_id' FROM jobs WHERE id = %s", job) == [(str(first),)]


def test_a_structure_job_reading_its_version_not_current_queues_none_once_it_is_made_current_with_one_made_of_it(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-084 point 4 (extract review R1-06): a page captured with an image (A); its structure job ended (no model),
    the images job its end queued made A's images version current. The structure job ended failed (its calls failed),
    an administrator retries it: it reads A not current, and A is made current by the user before it ends. Under the
    resource's lock it finds A current again, but with a version made of it: none queued after it."""
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    images = {imaging.IMAGES: imaging.handler(config, engine)}
    url = link(site, "/members/a")
    captured(saver, with_image(site, "第一次的"), url)
    run()
    ((resource, *_, parsed),) = resources(saver)
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    while worker.cycle(engine, images, timedelta(seconds=30)):
        pass
    ((*_, current),) = resources(saver)
    assert archived(saver, current, parsed)
    ((job, *_),) = stage_jobs(saver, structuring.STRUCTURE, parsed)
    saver.rows("UPDATE jobs SET state = 'failed', error_code = %s WHERE id = %s RETURNING id",
               structuring.INVALID_OUTPUT, job)  # fmt: skip
    ran(saver, job, "failed")
    admin_job(saver, job, "retry")
    real = structuring._read

    def read(engine: Engine, claimed: Any) -> Any:
        found = real(engine, claimed)
        if claimed.id == job:  # the retried job, having read A not current
            assert activate(saver, resource, parsed, revision_of(saver, resource)).status_code == 200
        return found

    monkeypatch.setattr(structuring, "_read", read)
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    ((*_, current),) = resources(saver)
    assert current == parsed
    assert [row[:2] for row in stage_jobs(saver, structuring.STRUCTURE, parsed)] == [(job, "succeeded")]


@pytest.mark.parametrize("renamed", [False, True])
def test_a_page_title_replaces_the_link_the_article_was_made_with_whichever_save_was_accepted_first(
    saver: Saver, site: Site, run: Callable[..., None], renamed: bool
) -> None:
    """ADR-084 point 4 (extract review R1-07), ADR-059: a page captured (A, 202) with a tracking parameter in its
    address, its save's first job put off; another captured from the address without it (B) makes the article, titled
    by B's link; A merged in after (the same identity). B's page read: its title replaces the link the article was
    made with, though A's item was accepted first; a title the user gave it is kept."""
    url = link(site, "/members/a")
    one, _ = captured(saver, page_of("先受理的"), f"{url}?utm_source=feed")
    held(saver, pipeline.first_job_id(uuid.UUID(one)))
    captured(saver, page_of(SIGNED_IN), url)
    run(extracts=0)
    held(saver, pipeline.first_job_id(uuid.UUID(one)), False)
    run(extracts=0)
    (made, _), (merged, marked) = jobs_held(saver)
    assert marked
    held(saver, merged)
    ((resource, *_, title, _, _),) = resources(saver)
    assert title == url
    if renamed:
        saver.rows("UPDATE resources SET title = '我起的标题' WHERE id = %s RETURNING id", resource)
    run(fetch=False)
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", made) == [("succeeded",)]
    ((*_, title, _, _),) = resources(saver)
    assert title == ("我起的标题" if renamed else TITLE)


def test_a_version_made_current_again_and_its_page_captured_again_do_not_wait_on_each_other_in_turn(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-084 point 3 (extract review R2-03): A's version made current again (activateContentVersion locks the
    article's row, then writes A's file as the original: its foreign key takes the file's row KEY SHARE) while A's page
    is captured again (its first job holds the file, FOR NO KEY UPDATE, and waits for the article's row): the
    activation goes on, and the first job ends at its first attempt."""
    url = link(site, "/members/a")
    data = page_of("第一次的")
    captured(saver, data, url)
    run()
    ((resource, *_, first),) = resources(saver)
    captured(saver, page_of("第二次的"), url)
    run()
    again, _ = captured(saver, data, url)
    held = Held(auth.still_signed_in)  # as the activation calls it, right after it locks the article's row
    monkeypatch.setattr(versions_api, "still_signed_in", held)
    revision = revision_of(saver, resource)
    making = Background(lambda: activate(saver, resource, first, revision))
    try:
        assert held.reached.wait(10)
        capturing = Background(lambda: worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)))
        settled(saver, capturing, held)
    finally:
        held.go.set()
    assert making.finish().status_code == 200
    assert capturing.finish()
    assert saver.rows(
        "SELECT state, attempt FROM jobs WHERE workspace_id = %s AND type = %s AND ingestion_id = %s",
        saver.account.workspace_id, pipeline.INGEST, uuid.UUID(again),
    ) == [("succeeded", 1)]  # fmt: skip


def test_a_structure_job_retried_in_place_and_the_one_queued_after_it_ask_the_model_once_between_them(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig, model: Hosting
) -> None:
    """ADR-084 point 4 (extract review R2-05): A's structure job (S0) read A not current and ended; it is made failed,
    its calls all failed; A captured again queues S1 after it; an administrator's retry queues S0 again in place,
    before S1 ran. Both run, the model answering (valid, proposing nothing): whichever asks first, the other finds a
    job of A's that asked and asks nothing (what came of it is kept). The model receives one request."""
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    url = link(site, "/members/a")
    data = page_of("第一次的")
    captured(saver, data, url)
    run()
    ((*_, parsed),) = resources(saver)
    captured(saver, page_of("第二次的"), url)
    run()
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    ((s0, *_),) = stage_jobs(saver, structuring.STRUCTURE, parsed)
    saver.rows("UPDATE jobs SET state = 'failed', error_code = %s WHERE id = %s RETURNING id",
               structuring.INVALID_OUTPUT, s0)  # fmt: skip
    ran(saver, s0, "failed")
    captured(saver, data, url)
    run()
    admin_job(saver, s0, "retry")
    head, after = stage_jobs(saver, structuring.STRUCTURE, parsed)
    assert (head[:2], after[1], after[3].get("after")) == ((s0, "queued"), "queued", str(s0))
    replying(model, parsed)
    answering = {structuring.STRUCTURE: structuring.handler(hosted(config), engine, fake=model)}
    while worker.cycle(engine, answering, timedelta(seconds=30)):
        pass
    assert asked(saver, model) == [parsed]
    assert [row[1] for row in stage_jobs(saver, structuring.STRUCTURE, parsed)] == ["succeeded", "succeeded"]


def test_a_refresh_finds_an_earlier_images_job_still_running_when_a_later_one_ended_first(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    """ADR-071 point 2, ADR-084 point 4 (extract review R2-06): the refresh's images job running (I1, a worker has
    it), the structure jobs' ends queue one after it (I2), which ends first, an image still missing: the resource still
    has an images job under way, so a refresh is 409 and queues none (not only its latest is looked at)."""
    resource, _, _ = two_captured(saver, site, run)
    response = refresh(saver, resource)
    assert response.status_code == 202, response.text
    claimed = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert claimed is not None and str(claimed.id) == response.json()["job_id"]
    structure = {structuring.STRUCTURE: structuring.handler(config, engine)}
    while worker.cycle(engine, structure, timedelta(seconds=30)):
        pass
    (running, *later) = images_of(saver, resource)
    assert running[:2] == (claimed.id, "running") and later
    for job, *_ in later:  # ended before I1
        saver.rows("UPDATE jobs SET state = 'succeeded' WHERE id = %s RETURNING id", job)
    assert code(refresh(saver, resource)) == (409, "invalid_state")
    assert len(images_of(saver, resource)) == 1 + len(later)


def test_a_refresh_signed_out_while_it_waited_for_the_resource_is_401_whatever_it_then_finds(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4, docs/07 (extract review R2-07): a refresh of an image missing waits for the resource's lock;
    meanwhile its session ends and the resource is deleted (no image left to fetch): once it has the lock it is 401,
    not told what it found there, and queues nothing."""
    resource, _, _ = two_captured(saver, site, run)
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (resource,))
        asked = behind(saver, holder, lambda: refresh(saver, resource))
        end(saver, "session")
        holder.execute("UPDATE resources SET deleted_at = now() WHERE id = %s", (resource,))
        holder.commit()
    assert code(asked.finish()) == (401, "unauthenticated")
    assert images_of(saver, resource) == []


def test_the_same_bytes_captured_again_take_back_what_the_structure_and_images_jobs_made_of_them(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig, model: Hosting
) -> None:
    """ADR-084 point 4 (extract review R2-09): the steps run for real: the structure job asks the model, which makes a
    paragraph a heading (the body changed: a version of its own), then the images job archives the page's image (one
    more). Other content made current, then the same bytes captured again: the images job's version is current again,
    its content as written (its hash the document's), the original the first page's bytes; no version written, no job
    of either stage queued."""
    url = link(site, "/members/a")
    data = with_image(site, "第一次的")
    captured(saver, data, url)
    run()
    ((resource, *_, parsed),) = resources(saver)
    ((document,),) = saver.rows("SELECT canonical_ast FROM content_versions WHERE id = %s", parsed)
    (block,) = [b["id"] for b in canonical.walk(document["blocks"]) if b["text"] == "第一次的"]
    model.serve()
    model.reply_for(structuring.PURPOSE, answer({"op": "set_heading", "block_ids": [block], "level": 2},
                                                version=parsed))  # fmt: skip
    stages = [{structuring.STRUCTURE: structuring.handler(hosted(config), engine, fake=model)},
              {imaging.IMAGES: imaging.handler(config, engine)}]  # fmt: skip
    for handlers in stages:
        while worker.cycle(engine, handlers, timedelta(seconds=30)):
            pass
    assert asked(saver, model) == [parsed]
    made = saver.rows(
        "SELECT id, canonical_ast FROM content_versions WHERE resource_id = %s ORDER BY created_at, id", resource
    )
    ((_, _), (heading, ast), (last, _)) = made
    assert [b["type"] for b in canonical.walk(ast["blocks"]) if b["id"] == block] == ["heading"]
    assert archived(saver, last, heading)
    captured(saver, page_of("另一次的"), url)
    run()
    ((*_, other),) = resources(saver)
    assert other not in (parsed, heading, last)
    counted = "SELECT type, count(*) FROM jobs WHERE workspace_id = %s AND type IN (%s, %s) GROUP BY type ORDER BY type"
    stages_before = saver.rows(counted, saver.account.workspace_id, imaging.IMAGES, structuring.STRUCTURE)
    again, _ = captured(saver, data, url)
    run()
    ((*_, current),) = resources(saver)
    assert current == last
    ((ast, content_hash),) = saver.rows("SELECT canonical_ast, content_hash FROM content_versions WHERE id = %s", last)
    assert content_hash == canonical.document_hash(ast)
    shown = saver.contract.check("getResource", saver.page.get(f"/api/v1/resources/{resource}"))
    downloaded = saver.page.get(f"/api/v1/assets/{shown['original_asset_id']}")
    assert (downloaded.status_code, downloaded.content) == (200, data)
    assert saver.rows("SELECT count(*) FROM content_versions WHERE resource_id = %s", resource) == [(4,)]
    assert saver.rows(counted, saver.account.workspace_id, imaging.IMAGES, structuring.STRUCTURE) == stages_before
    assert [item["status"] for item in saver.status(again)["items"]] == ["duplicate"]


def test_a_structure_job_whose_own_earlier_call_got_no_reply_read_asks_again(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig, model: Hosting
) -> None:
    """ADR-062, ADR-084 point 4 (extract review R2-05): the job looks for another of its version's structure jobs that
    asked, not itself: one whose own earlier call got no reply read (`unknown`) asks again, as its attempts allow."""
    url = link(site, "/members/a")
    captured(saver, page_of("第一次的"), url)
    run()
    ((*_, parsed),) = resources(saver)
    ((job, *_),) = stage_jobs(saver, structuring.STRUCTURE, parsed)
    ran(saver, job, "unknown")
    replying(model, parsed)
    answering = {structuring.STRUCTURE: structuring.handler(hosted(config), engine, fake=model)}
    while worker.cycle(engine, answering, timedelta(seconds=30)):
        pass
    assert asked(saver, model) == [parsed]


def test_a_refresh_and_an_upload_of_the_page_again_in_one_session_while_its_capture_is_written_all_end(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-084 points 1 and 4 (extract review R3-01): an article captured with an image (its version's image missing),
    another page captured and merged into it; that one's extract write-back held once it holds the page's file
    (converting.held), before it takes the article. In one session the user uploads the same page again, which waits
    for the file, and refreshes the article, which holds it shared, then takes the session's row. The upload takes the
    file's row before the session's, so the refresh does not wait for it; let go, the write-back takes the article,
    the upload the file once that commits: the refresh 202, the upload the same file, the job succeeded at once."""
    url = link(site, "/members/a")
    captured(saver, with_image(site, "第一次的"), url)
    run()
    ((resource, *_),) = resources(saver)
    data = page_of("第二次的")
    _, file = captured(saver, data, url)
    run(extracts=0)
    holding, real = Held(lambda *_: None), converting.held

    def file_held(w: jobs.Writes, ws: Any, original: Any) -> None:
        real(w, ws, original)
        holding(w)

    monkeypatch.setattr(extracting, "converting", types.SimpleNamespace(**{**vars(converting), "held": file_held}))
    extract = {extracting.EXTRACT: extracting.handler(config, engine)}
    writing = Background(lambda: worker.cycle(engine, extract, timedelta(seconds=30)))
    try:
        assert holding.reached.wait(30)
        uploading = Background(lambda: page_file(saver, data))
        settled(saver, uploading, holding)
        asked = Background(lambda: refresh(saver, resource))
        deadline = time.monotonic() + 10
        while asked.is_alive() and len(waiting(saver)) < 2:
            assert time.monotonic() < deadline, "the refresh neither waited nor ended"
            time.sleep(0.05)
    finally:
        holding.go.set()
    writing.finish(60)
    assert uploading.finish() == file
    response = asked.finish()
    assert response.status_code == 202, response.text
    _, (job, _) = jobs_held(saver)
    assert saver.rows("SELECT state, attempt FROM jobs WHERE id = %s", job) == [("succeeded", 1)]


def test_the_same_bytes_captured_again_take_back_the_images_version_written_in_a_transaction_begun_before_its_source(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    engine: Engine,
    config: AppConfig,
    model: Hosting,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-084 point 4 (extract review R3-02): a version's created_at is when its transaction began. An images job
    the user's refresh queued writes back in a transaction begun before the structure job's, held there until that
    one commits its version: it reads that version and makes its own of it, the older of the two. Other content made
    current, then the same bytes captured again: the images job's version is made current, nothing being made of it,
    not its source, whichever transaction began later."""
    url = link(site, "/members/a")
    data = with_image(site, "第一次的")
    captured(saver, data, url)
    run()
    ((resource, *_, parsed),) = resources(saver)
    assert refresh(saver, resource).status_code == 202
    ((document,),) = saver.rows("SELECT canonical_ast FROM content_versions WHERE id = %s", parsed)
    (block,) = [b["id"] for b in canonical.walk(document["blocks"]) if b["text"] == "第一次的"]
    model.serve()
    model.reply_for(structuring.PURPOSE, answer({"op": "set_heading", "block_ids": [block], "level": 2},
                                                version=parsed))  # fmt: skip
    begun, keep = Held(lambda *_: None), imaging._kept

    def kept(*args: Any) -> jobs.WriteBack:
        write = keep(*args)

        def held_first(w: jobs.Writes) -> None:
            begun(w)
            write(w)

        return held_first

    monkeypatch.setattr(imaging, "_kept", kept)
    images = {imaging.IMAGES: imaging.handler(config, engine)}
    structure = {structuring.STRUCTURE: structuring.handler(hosted(config), engine, fake=model)}
    writing = Background(lambda: worker.cycle(engine, images, timedelta(seconds=30)))
    try:
        assert begun.reached.wait(30)
        while worker.cycle(engine, structure, timedelta(seconds=30)):
            pass
    finally:
        begun.go.set()
    writing.finish(60)
    made = saver.rows("SELECT id, pipeline_version FROM content_versions WHERE resource_id = %s", resource)
    (heading,) = [version for version, steps in made if steps.endswith(structuring.PROMPT_VERSION)]
    (last,) = [version for version, steps in made if steps.endswith(imaging.STEP)]
    assert archived(saver, last, heading)
    older = """SELECT (SELECT created_at FROM content_versions WHERE id = %s)
                   < (SELECT created_at FROM content_versions WHERE id = %s)"""
    assert saver.rows(older, last, heading) == [(True,)]
    captured(saver, page_of("另一次的"), url)
    run()
    ((*_, other),) = resources(saver)
    assert other not in (parsed, heading, last)
    captured(saver, data, url)
    run()
    ((*_, current),) = resources(saver)
    assert current == last


TRASHED = {  # either mark of a deleted resource alone (extract review R4-04)
    "deleted_at": "UPDATE resources SET deleted_at = now() WHERE id = %s",
    "library_state": "UPDATE resources SET library_state = 'deleted' WHERE id = %s",
}


@pytest.mark.parametrize("mark", sorted(TRASHED))
@pytest.mark.parametrize("meanwhile", [False, True])
def test_a_capture_merged_into_an_article_moved_to_the_trash_writes_nothing_over_it(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, meanwhile: bool, mark: str
) -> None:
    """ADR-084 point 4 (extract review R3-03, R4-04): a capture merged into an article is read and written only while
    the article is not deleted (deleted_at set, or library_state deleted: either alone), looked at before the page is
    read and again under the article's lock: the article moved to the trash after the merge, before the job runs (its
    page not even read) or while the page is read, keeps its original, versions, revision and jobs as they were; the
    item ends duplicate, as a merged one that writes nothing does, its job failed for good (resource_deleted: it read
    nothing for the article, R6-01)."""
    url = link(site, "/members/a")
    captured(saver, page_of("第一次的"), url)
    run()
    ((resource, *_),) = resources(saver)
    again, _ = captured(saver, page_of(SIGNED_IN), url)
    run(extracts=0)

    def trashed() -> None:
        with saver.db.admin() as su:
            su.execute(TRASHED[mark], (resource,))

    reads, read = [], storage.read

    def reading(*args: Any) -> Any:
        reads.append(args[-1])
        return read(*args)

    monkeypatch.setattr(storage, "read", reading)

    if meanwhile:
        real = sandbox.run

        def read_then_trashed(entry: str, data: bytes, wall_s: float) -> Any:
            found = real(entry, data, wall_s)
            trashed()
            return found

        monkeypatch.setattr(sandbox, "run", read_then_trashed)
    else:
        trashed()
    counted = "SELECT type, count(*) FROM jobs WHERE workspace_id = %s GROUP BY type ORDER BY type"
    before = (resources(saver), versions(saver), saver.rows(counted, saver.account.workspace_id))
    run(fetch=False)
    assert (resources(saver), versions(saver), saver.rows(counted, saver.account.workspace_id)) == before
    (item,) = saver.status(again)["items"]
    assert (item["status"], saver.rows("SELECT state, error_code FROM jobs WHERE item_id = %s AND type = %s",
                                       uuid.UUID(item["id"]), extracting.EXTRACT)) == (
        "duplicate", [("failed", "resource_deleted")],
    )  # fmt: skip
    assert len(reads) == (1 if meanwhile else 0)  # deleted before the job ran: its page not read at all


def test_a_capture_accepted_later_and_not_read_into_its_article_in_the_trash_leaves_an_earlier_one_its_page(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4 (extract review R6-01): a capture accepted later stops an earlier one only once it was read for
    the article. Page A captured (a version), then B (current). C captured, its save's first job put off; A's bytes
    captured again, merged in, the article moved to the trash before that job runs: it reads nothing and fails for good
    (resource_deleted), its item duplicate, though A's bytes have a version at that address. C's first job then
    runs, the article back in the library, and C's page is written: its version current, its file the original."""
    url = link(site, "/members/a")
    data = page_of("第一次的")
    captured(saver, data, url)
    run()
    captured(saver, page_of("第二次的"), url)
    run()
    ((resource, *_),) = resources(saver)
    late, file = captured(saver, page_of("第三次的"), url)
    held(saver, pipeline.first_job_id(uuid.UUID(late)))
    again, _ = captured(saver, data, url)
    run(extracts=0)
    with saver.db.admin() as su:
        su.execute("UPDATE resources SET deleted_at = now(), library_state = 'deleted' WHERE id = %s", (resource,))
    run(fetch=False)
    (item,) = saver.status(again)["items"]
    assert (item["status"], saver.rows("SELECT state, error_code FROM jobs WHERE item_id = %s AND type = %s",
                                       uuid.UUID(item["id"]), extracting.EXTRACT)) == (
        "duplicate", [("failed", "resource_deleted")],
    )  # fmt: skip
    with saver.db.admin() as su:
        su.execute("UPDATE resources SET deleted_at = NULL, library_state = 'saved' WHERE id = %s", (resource,))
    held(saver, pipeline.first_job_id(uuid.UUID(late)), False)
    run(fetch=False)
    *_, (version, document, _, raw) = versions(saver)
    ((*_, original, current),) = resources(saver)
    assert (str(raw), str(original), current, "第三次的" in text_of(document)) == (file, file, version, True)
    assert [item["status"] for item in saver.status(late)["items"]] == ["duplicate"]


def test_a_capture_not_read_into_its_article_in_the_trash_and_tried_again_fails_its_item_when_it_fails_for_good(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4 (extract review R7-02): a capture merged into an article in the trash fails for good
    (resource_deleted), its item duplicate, its save completed. The article back in the library, an administrator
    retries the job, which fails for good this time for its original (quarantined meanwhile): its item fails
    (ITEM_FAILED), and its save with it, as a merged capture's failed for good does (R5-02)."""
    url = link(site, "/members/a")
    captured(saver, page_of("第一次的"), url)
    run()
    ((resource, *_),) = resources(saver)
    again, file = captured(saver, page_of("第二次的"), url)
    run(extracts=0)
    with saver.db.admin() as su:
        su.execute("UPDATE resources SET deleted_at = now(), library_state = 'deleted' WHERE id = %s", (resource,))
    run(fetch=False)
    shown = saver.status(again)
    ((item, status),) = [(uuid.UUID(i["id"]), i["status"]) for i in shown["items"]]
    ((job, state, code),) = saver.rows(
        "SELECT id, state, error_code FROM jobs WHERE item_id = %s AND type = %s", item, extracting.EXTRACT
    )
    assert (shown["status"], status, state, code) == ("completed", "duplicate", "failed", "resource_deleted")
    with saver.db.admin() as su:
        su.execute("UPDATE resources SET deleted_at = NULL, library_state = 'saved' WHERE id = %s", (resource,))
        su.execute("UPDATE artifacts SET state = 'quarantined' WHERE id = %s", (uuid.UUID(file),))
    admin_job(saver, job, "retry")
    run(fetch=False)
    assert saver.rows("SELECT state, error_code FROM jobs WHERE id = %s", job) == [
        ("failed", extracting.ORIGINAL_UNAVAILABLE)
    ]
    shown = saver.status(again)
    assert (shown["status"], [(i["status"], i["warnings"]) for i in shown["items"]]) == (
        "failed", [("failed", [pipeline.ITEM_FAILED])],
    )  # fmt: skip


def test_a_version_made_current_again_and_its_page_uploaded_again_in_one_session_both_end(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-084 points 1 and 4 (extract review R4-03): an article captured twice, the second page current. In one
    session the user makes the first page's version current again, held once it holds the session's row, before it
    makes that page the original (a foreign key: the file's row taken KEY SHARE); and uploads the first page again,
    which holds the file's row, then waits for the session's. The upload holds the file FOR NO KEY UPDATE, which a
    foreign key's check does not wait for: both end, the version current, its page the original, the upload the same
    file."""
    url = link(site, "/members/a")
    data = page_of("第一次的")
    _, file = captured(saver, data, url)
    run()
    ((resource, *_, first),) = resources(saver)
    captured(saver, page_of("第二次的"), url)
    run()
    ((*_, original, second),) = resources(saver)
    assert second != first and str(original) != file
    revision = revision_of(saver, resource)
    holding, real = Held(lambda *_: None), auth.still_signed_in

    def signed_in(conn: Any, principal: Any) -> None:
        real(conn, principal)
        holding(conn)

    monkeypatch.setattr(versions_api, "still_signed_in", signed_in)
    making = Background(lambda: activate(saver, resource, first, revision))
    try:
        assert holding.reached.wait(10)
        uploading = Background(lambda: page_file(saver, data))
        settled(saver, uploading, holding)
    finally:
        holding.go.set()
    response = making.finish()
    assert response.status_code == 200, response.text
    assert uploading.finish() == file
    ((*_, original, current),) = resources(saver)
    assert (str(original), current) == (file, first)


def test_three_uploads_of_new_bytes_in_one_session_all_end_with_one_file(
    saver: Saver, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-084 point 1 (extract review R5-02): three uploads of the same bytes, new to the workspace, in one session.
    The first is held once it has staged them (their row written, the session's held, nothing committed); the second
    waits behind it. The first commits: the second takes the session's row and is held there; the third, which can see
    the file's row now, waits behind it. The second goes on to stage the bytes, the same file. Uploads of the same
    bytes take their turns before either row, so none waits for a row another holds while it holds one that one waits
    for: all three end, 201, one file."""
    data = page_of("三次上传的")
    staged, signed_in = Held(lambda *_: None), Held(lambda *_: None)
    real_stage, real_signed_in = storage.stage, auth.still_signed_in
    stages: list[int] = []
    sign_ins: list[int] = []

    def stage(conn: Any, *args: Any, **kwargs: Any) -> Any:
        stored = real_stage(conn, *args, **kwargs)
        stages.append(1)
        if len(stages) == 1:
            staged(conn)
        return stored

    def signing_in(conn: Any, principal: Any) -> None:
        real_signed_in(conn, principal)
        sign_ins.append(1)
        if len(sign_ins) == 2:
            signed_in(conn)

    monkeypatch.setattr(storage, "stage", stage)
    monkeypatch.setattr(uploads_api, "still_signed_in", signing_in)
    first = Background(lambda: page_file(saver, data))
    try:
        assert staged.reached.wait(10)
        second = Background(lambda: page_file(saver, data))
        settled(saver, second, staged)
    finally:
        staged.go.set()
    try:
        assert signed_in.reached.wait(10)
        third = Background(lambda: page_file(saver, data))
        settled(saver, third, signed_in)
    finally:
        signed_in.go.set()
    files = {first.finish(), second.finish(), third.finish()}
    assert len(files) == 1
