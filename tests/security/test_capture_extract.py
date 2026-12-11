"""A captured page's extraction (T005, ADR-084 point 4) against the live database, the parsing child, an object store in
the test's own directory and a local site the test controls: the extract job reads a captured page's HTML file through
the child's `capture` entry, its address the item's source_url; the version's source is that address, the time the
file was received and the capturing save's source kind, its parser capture/; an article with a version already takes
the captured one as its current version; an article a page was merged into is never kept as a link, nor failed; an
earlier capture's job coming late writes nothing."""

import json
import uuid
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from annotated import anchored_on, waiting_elsewhere
from conftest import browser
from fastapi import FastAPI
from sqlalchemy import Engine
from test_cancel_retry_api import cancel, issue
from test_capture import capture_of, page_file
from test_fetch import Site, reply, sites
from test_fetch_job import HTML, alone, dns, link, site
from test_ingestions_api import Saver
from test_save_files import app, engine, saver

from app import extracting, fetching, pipeline, worker
from app.config import AppConfig, RecordingEndpoint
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
    """When the file was received, as a document's captured_at has it."""
    ((when,),) = saver.rows(
        """SELECT to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') FROM artifacts WHERE id = %s""",
        uuid.UUID(file),
    )
    return str(when)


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
    one, from the capture's address by the extension, the title still the first save's link replaced by the page's;
    the first save's item keeps its own receipt, the capture's is duplicate."""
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
    )
    captured(saver, page_of(SIGNED_IN, hidden + FILLER), link(site, "/members/a"))
    run()
    ((_, document, *_),) = versions(saver)
    written = json.dumps(document, ensure_ascii=False)
    assert "可见的段落" in text_of(document)
    planted = ("SCRIPTED", "STYLED", "HIDDEN", "TYPED", "WRITTEN", "CHOSEN", "PRESSED", "HANDLED", "FRAMED", "CODED",
               "OPTED", "MATHED", "MATHLINK", "MATHSTYLE")  # fmt: skip
    assert [mark for mark in planted if mark in written] == []
    found = list(canonical.walk(document["blocks"]))  # the code and the formula kept, without what was in the way
    assert [block["text"] for block in found if block["type"] == "code"] == ["print(1)"]
    marks = [mark for block in found for mark in block["attrs"].get("marks", []) if mark["type"] == "math"]
    assert [mark["mathml"] for mark in marks] == ["<math><mi>x</mi></math>"]


def test_an_earlier_capture_s_extract_job_coming_late_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 3: the page captured twice; the first capture's extract job, run after the second made the page
    another file, finds its original replaced and writes nothing: one version, the second's."""
    url = link(site, "/members/a")
    first, _ = captured(saver, page_of("第一次的"), url)
    run(extracts=0)
    second, file = captured(saver, page_of("第二次的"), url)
    run()
    ((_, document, _, raw),) = versions(saver)
    assert (str(raw), "第二次的" in text_of(document), "第一次的" in text_of(document)) == (file, True, False)
    assert [item["status"] for item in saver.status(first)["items"] + saver.status(second)["items"]] == [
        "succeeded", "duplicate",
    ]  # fmt: skip


def test_a_merged_capture_s_extract_job_coming_late_writes_nothing_and_ends_its_item_duplicate(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 points 3 and 4 (R1-05): the link saved first (its fetch blocked), then captured twice, each merged into
    its article; the first capture's job, run after the second made the page another file, writes nothing and ends its
    item duplicate all the same: one version, the second's; the first save's item its own receipt."""
    site.routes["/members/a"] = reply(403)
    url = link(site, "/members/a")
    first = saver.save(url)["ingestion_id"]
    run()
    one, _ = captured(saver, page_of("第一次的"), url)
    run(extracts=0)
    two, file = captured(saver, page_of("第二次的"), url)
    run()
    ((_, document, _, raw),) = versions(saver)
    assert (str(raw), "第二次的" in text_of(document), "第一次的" in text_of(document)) == (file, True, False)
    assert [item["status"] for item in saver.status(one)["items"] + saver.status(two)["items"]] == [
        "duplicate", "duplicate",
    ]  # fmt: skip
    (blocked,) = saver.status(first)["items"]
    assert (blocked["status"], blocked["warnings"]) == ("needs_action", ["FETCH_BLOCKED"])


def jobs_held(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's extract jobs in the order queued: id, whether marked merged."""
    return saver.rows(
        """SELECT id, payload ? 'merged' FROM jobs WHERE workspace_id = %s AND type = 'extract'
           ORDER BY created_at, id""",
        saver.account.workspace_id,
    )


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


def test_the_same_bytes_captured_from_two_entries_and_addresses_are_one_version_its_source_the_first_s(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-084 point 4 (R1-06): a version is the content's: one for the same bytes (ADR-058's reuse), its source the
    capture that wrote it, captured when the bytes were first received; the second capture's kind and address are in
    its own save and source record."""
    url = link(site, "/members/a")
    data = page_of(SIGNED_IN)
    first, file = captured(saver, data, url)
    run()
    tracked = f"{url}?utm_source=feed"
    response = saver.post(capture_of([page_file(saver, data)], tracked, source_kind="api", client="api"))
    assert response.status_code == 202, response.text
    second = response.json()["ingestion_id"]
    run()
    ((_, document, _, raw),) = versions(saver)
    assert (str(raw), document["source"]) == (file, {
        "kind": "extension", "url": url, "author": None, "published_at": None, "captured_at": received(saver, file),
    })  # fmt: skip
    ((resource, *_),) = resources(saver)
    assert saver.rows(
        "SELECT capture_method, source_url FROM resource_sources WHERE resource_id = %s ORDER BY captured_at", resource
    ) == [("extension", url), ("api", tracked)]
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
    ((_, kind, _, state, *_),) = resources(saver)
    assert (kind, state) == ("article", "needs_action")
    (again,) = saver.status(first)["items"]
    assert (again["status"], again["warnings"]) == ("needs_action", ["FETCH_BLOCKED"])


@pytest.mark.parametrize("before", ["none", "partial", "with a version"])
def test_an_extraction_failed_for_good_fails_a_new_article_only(
    saver: Saver, site: Site, run: Callable[..., None], before: str
) -> None:
    """ADR-084 point 4 (ADR-058 point 5): a page the child cannot take (past its bounds) fails the job at once; a new
    article is failed, one the page was merged into (its fetch still to run, or its version made) keeps its state and
    versions, its original the page; the item ends."""
    site.routes["/a"] = reply(200, page_of("服务器取到的"), HTML)
    url = link(site, "/a")
    if before != "none":
        saver.save(url)
        run(fetch=before == "with a version")
    kept = [(row[3], row[8]) for row in resources(saver)]  # state, current version
    assert [state for state, _ in kept] == {"none": [], "partial": ["partial"], "with a version": ["ready"]}[before]
    ingestion, file = captured(saver, b"<!doctype html>" + b"<div>" * 1100, url)
    run(fetch=False)
    ((state, attempt, error),) = saver.rows(
        """SELECT state, attempt, error_code FROM jobs
           WHERE workspace_id = %s AND type = 'extract' AND payload ->> 'artifact_id' = %s""",
        saver.account.workspace_id,
        file,
    )
    assert (state, attempt, error) == ("failed", 1, "AST_LIMIT_EXCEEDED")
    ((*_, now, _, _, _, original, current),) = resources(saver)
    assert ((now, current), str(original)) == (kept[0] if kept else ("failed", None), file)
    assert [item["status"] for item in saver.status(ingestion)["items"]] == [
        "succeeded" if before == "none" else "duplicate"
    ]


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
