"""A page a client captured, saved through createIngestion (T005, ADR-084 points 1 to 3, 5), against the live database
and an object store in the test's own directory: source_url with exactly one HTML file uploaded as purpose capture is
one item, the page's; a new page is an article whose original is the page, local_only unless the save names a policy,
its extract job queued and no fetch; one merged into an article makes the page that article's original, never
loosening its policy; another type, or a save keeping the link only, takes nothing from the page. Its extraction is
the extract job's (tests of the capture entry)."""

import hashlib
import json
import threading
import time
import uuid
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from conftest import browser, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from test_ai_policy import prefer
from test_cancel_retry_api import Background, behind, blockers, cancel, issue, waiting
from test_fetch_job import admin_job
from test_ingestion_preview import preview
from test_ingestions_api import Saver
from test_save_files import app, documents, engine, file_state, run, saver, uploaded

from app import converting, extracting, pipeline, uploads, worker
from app.api import ingestions
from app.api.ingestions import LINKS_MAX
from app.config import AppConfig

__all__ = ["app", "engine", "run", "saver"]  # fixtures
URL = "https://news.example.org/members/story"
OTHER = "https://other.example.org/a"
REPO = "https://github.com/acme/tool"
PAGE = b"<!doctype html><html><head><title>Story</title></head><body><p>only signed in</p></body></html>"


def page_file(
    saver: Saver,
    data: bytes = PAGE,
    name: str = "page.html",
    client: TestClient | None = None,
    headers: dict[str, str] | None = None,
) -> str:
    """The page uploaded as purpose capture (ADR-084 point 1), by the saver's session or by `client` with `headers`
    (a token's): its id."""
    response = (saver.page if client is None else client).post(
        "/api/v1/assets", files={"file": (name, data, "text/html")}, data={"purpose": "capture"},
        headers=writes(saver.csrf) if headers is None else headers,
    )  # fmt: skip
    assert response.status_code == 201, response.text
    assert saver.contract.check("uploadAsset", response)["purpose"] == "capture"
    return str(response.json()["id"])


def capture_of(files: list[str], url: str | None = URL, text: str | None = None, **fields: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"source_kind": "extension", "client": "extension", "asset_ids": files, **fields}
    if url is not None:
        body["source_url"] = url
    return body if text is None else {**body, "input_text": text}


def articles(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's resources by link: id, type, subtype, original, AI policy, note, state."""
    return saver.rows(
        """SELECT id, type, subtype, source_artifact_id, ai_policy, user_note, processing_state FROM resources
           WHERE workspace_id = %s ORDER BY original_url COLLATE "C", created_at""",
        saver.account.workspace_id,
    )


def jobs_of(saver: Saver, kind: str) -> list[tuple[Any, ...]]:
    """The workspace's jobs of a type, in the order made: payload, dedupe key, save, item, state."""
    return saver.rows(
        """SELECT payload, dedupe_key, ingestion_id, item_id, state FROM jobs
           WHERE workspace_id = %s AND type = %s ORDER BY created_at, id""",
        saver.account.workspace_id,
        kind,
    )


class Held:
    """A call held at its start, in whichever thread makes it, until let go (`go`); `reached` once it is held. A call
    whose first argument is a connection (or a write-back's) gives its backend's id (`pid`), read before it is held."""

    def __init__(self, call: Callable[..., Any]) -> None:
        self.call, self.reached, self.go = call, threading.Event(), threading.Event()
        self.pid: int | None = None

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        if args and hasattr(args[0], "execute"):
            self.pid = int(args[0].execute(text("SELECT pg_backend_pid()")).scalar_one())
        self.reached.set()
        assert self.go.wait(30), "never let go"
        return self.call(*args, **kwargs)


def settled(saver: Saver, call: Background, held: Held) -> None:
    """Once the call in the background waits on a lock the held call's connection has, or has ended."""
    assert held.pid is not None
    deadline = time.monotonic() + 10
    while call.is_alive() and not any(held.pid in blockers(saver, pid) for pid in waiting(saver)):
        assert time.monotonic() < deadline, "the call neither waited nor ended"
        time.sleep(0.05)


def sha_of(saver: Saver, file: str) -> str:
    ((sha256,),) = saver.rows("SELECT sha256 FROM artifacts WHERE id = %s", uuid.UUID(file))
    return str(sha256)


def test_a_page_captured_with_a_token_is_one_item_an_article_whose_original_is_the_page(
    app: FastAPI, saver: Saver, run: Callable[[], None]
) -> None:
    """ADR-084 points 2 and 3, as an extension calls (a token with ingest:write, no session): one item, the page at
    source_url; the text gives #tags only, its link no item, the note hints.note alone; an article whose original is
    the page, the file available, local_only, no fetch job, its extract job queued for this item; the item waits for
    it."""
    _, token = issue(saver, ["ingest:write"])
    client = browser(app)  # its own cookie jar: none
    file = page_file(saver, client=client, headers=token)
    body = capture_of([file], text=f"也看 {OTHER} #会员", hints={"note": "登录后才看得到"})
    response = client.post(
        "/api/v1/ingestions", content=json.dumps(body),
        headers=token | {"Idempotency-Key": str(uuid.uuid4()), "Content-Type": "application/json"},
    )  # fmt: skip
    assert response.status_code == 202, response.text
    ingestion = saver.contract.check("createIngestion", response)["ingestion_id"]
    assert file_state(saver, file) == "staged"  # used when the first job makes the article
    run()
    (item,) = saver.status(ingestion)["items"]
    assert (item["status"], item["resource_type"], item["title"], item["tags"]) == (
        "processing", "article", URL, ["会员"]
    )  # fmt: skip
    ((resource, kind, subtype, original, policy, note, state),) = articles(saver)
    assert (str(resource), kind, subtype, str(original), policy, note) == (
        item["resource_id"], "article", None, file, "local_only", "登录后才看得到"
    )  # fmt: skip
    assert state != "ready"
    assert file_state(saver, file) == "available"
    assert jobs_of(saver, "fetch") == []
    assert jobs_of(saver, extracting.EXTRACT) == [
        (
            {"resource_id": item["resource_id"], "item_id": item["id"], "artifact_id": file},
            extracting.extract_key(uuid.UUID(item["id"]), sha_of(saver, file)),
            uuid.UUID(ingestion),
            uuid.UUID(item["id"]),
            "queued",
        )
    ]
    sources = saver.rows("SELECT capture_method, source_url FROM resource_sources WHERE resource_id = %s", resource)
    assert sources == [("extension", URL)]


@pytest.mark.parametrize(
    ("options", "kept"),
    [({}, "local_only"), ({"ai_policy": "inherit"}, "local_only"), ({"ai_policy": "remote_allowed"}, "remote_allowed"),
     ({"ai_policy": "disabled"}, "disabled")],
)  # fmt: skip
def test_a_new_page_s_article_is_local_only_unless_the_save_names_a_policy(
    saver: Saver, run: Callable[[], None], options: dict[str, str], kept: str
) -> None:
    """ADR-084 point 3: a page seen only when signed in is no public content; a policy the save names is kept."""
    assert saver.post(capture_of([page_file(saver)], options=options)).status_code == 202
    run()
    assert [row[4] for row in articles(saver)] == [kept]


@pytest.mark.parametrize(
    ("preferred", "kept"), [("disabled", "disabled"), ("local_only", "local_only"), ("remote_allowed", "local_only")]
)
def test_a_new_page_s_article_is_no_looser_than_what_an_article_inherits_now(
    saver: Saver, run: Callable[[], None], preferred: str, kept: str
) -> None:
    """ADR-084 point 3 (R1-01): no policy named, the stricter of local_only and what an article inherits now (the
    members' strictest preference), written on it: a member who keeps articles from every model keeps this one too."""
    prefer(saver.db, saver.account.workspace_id, saver.account.user_id, article=preferred)
    assert saver.post(capture_of([page_file(saver)])).status_code == 202
    run()
    assert [row[4] for row in articles(saver)] == [kept]


@pytest.mark.parametrize(
    ("url", "fields", "made"),
    [
        (REPO, {}, ("project", None)),  # a repository is a project, as a link is (ADR-084 point 3)
        (URL, {"options": {"fetch_content": False}}, ("website", "bookmark")),  # the link only
        (URL, {"options": {"archive_policy": "link_only"}}, ("article", None)),
        (URL, {"hints": {"type_hint": "website"}}, ("website", "bookmark")),  # the type the save names
    ],
)
def test_a_capture_that_is_not_an_article_wanting_its_body_takes_nothing_from_the_page(
    saver: Saver, run: Callable[[], None], url: str, fields: dict[str, Any], made: tuple[str, str | None]
) -> None:
    """ADR-084 point 3: another type, or a save keeping the link only, is a link's item: the page is not its original,
    no extract job, the file left staged."""
    file = page_file(saver)
    ingestion = saver.post(capture_of([file], url, **fields)).json()["ingestion_id"]
    run()
    ((_, kind, subtype, original, *_),) = articles(saver)
    assert ((kind, subtype), original) == (made, None)
    assert jobs_of(saver, extracting.EXTRACT) == []
    assert file_state(saver, file) == "staged"
    (item,) = saver.status(ingestion)["items"]
    assert item["status"] == "succeeded"


@pytest.mark.parametrize(
    ("before", "preferred", "after"),
    [("inherit", None, "local_only"), ("inherit", "disabled", "disabled"), ("inherit", "local_only", "local_only"),
     ("remote_allowed", None, "local_only"), ("local_only", None, "local_only"), ("disabled", None, "disabled")],
)  # fmt: skip
def test_a_capture_merged_into_an_article_queues_its_page_s_extraction(
    saver: Saver, run: Callable[[], None], before: str, preferred: str | None, after: str
) -> None:
    """ADR-084 point 3: the link saved first (its fetch not run yet), then captured with a key of its own: one resource
    for the link, its policy no looser than local_only nor than it inherits now (R1-01), an extract job of the capture's
    item marked merged, the item processing till that job ends it (R1-05), the file available; the article's original
    as it was (none) till that job writes the page's version (R3-02); the first save's item as it was."""
    if preferred is not None:
        prefer(saver.db, saver.account.workspace_id, saver.account.user_id, article=preferred)
    first = saver.save(URL, options={"ai_policy": before})["ingestion_id"]
    run()
    ((resource, *_),) = articles(saver)
    file = page_file(saver)
    second = saver.post(capture_of([file])).json()["ingestion_id"]
    run()
    (item,) = saver.status(second)["items"]
    assert (item["status"], item["resource_id"]) == ("processing", str(resource))
    ((_, kind, _, original, policy, *_),) = articles(saver)
    assert (kind, original, policy) == ("article", None, after)
    assert file_state(saver, file) == "available"
    assert [row[0] for row in jobs_of(saver, extracting.EXTRACT)] == [
        {"resource_id": str(resource), "item_id": item["id"], "artifact_id": file, "merged": pipeline.MERGED}
    ]
    assert [row[4] for row in jobs_of(saver, "fetch")] == ["queued"]  # the first save's, still to run
    assert [i["status"] for i in saver.status(first)["items"]] == ["processing"]


@pytest.mark.parametrize("options", [{"fetch_content": False}, {"archive_policy": "link_only"}])
def test_a_capture_keeping_the_link_only_merged_into_an_article_takes_nothing_from_the_page(
    saver: Saver, run: Callable[[], None], options: dict[str, Any]
) -> None:
    """ADR-084 point 3 (R1-04): merged as a link's item is, whatever the article has: its original and policy as
    they were, no extract job of its own, the file left staged, the item duplicate."""
    page = page_file(saver)
    made = saver.post(capture_of([page])).json()["ingestion_id"]
    run()
    (before,) = articles(saver)
    other = page_file(saver, PAGE.replace(b"only", b"still"), "again.html")
    second = saver.post(capture_of([other], options=options)).json()["ingestion_id"]
    run()
    ((resource, kind, _, original, policy_now, *_),) = articles(saver)
    assert (resource, kind, str(original), policy_now) == (before[0], "article", page, before[4])
    (made_item,) = saver.status(made)["items"]
    assert [row[3] for row in jobs_of(saver, extracting.EXTRACT)] == [uuid.UUID(made_item["id"])]
    assert file_state(saver, other) == "staged"
    assert [i["status"] for i in saver.status(second)["items"]] == ["duplicate"]


@pytest.mark.parametrize(("asked", "kept"), [({}, "inherit"), ({"ai_policy": "disabled"}, "disabled")])
def test_a_capture_keeping_the_link_only_merged_into_an_article_merges_its_policy_as_a_link_s_save_does(
    saver: Saver, run: Callable[[], None], asked: dict[str, str], kept: str
) -> None:
    """ADR-084 point 3 (R2-05): the page left alone (its original as it was, no extract job), its policy merged as a
    link's save merges it (ADR-044, pipeline.merged_policy): the save's own ai_policy makes it stricter, and one with
    none makes an explicit grant inherit again (ADR-028), as a link's does; the capture itself makes it no stricter (not
    local_only)."""
    saver.post(capture_of([page_file(saver)], options={"ai_policy": "remote_allowed"}))
    run()
    (before,) = articles(saver)
    assert before[4] == "remote_allowed"
    other = page_file(saver, PAGE.replace(b"only", b"still"), "again.html")
    second = saver.post(capture_of([other], options={"archive_policy": "link_only", **asked})).json()["ingestion_id"]
    run()
    ((resource, kind, _, original, policy_now, *_),) = articles(saver)
    assert (resource, kind, original, policy_now) == (before[0], "article", before[3], kept)
    assert len(jobs_of(saver, extracting.EXTRACT)) == 1  # the first save's alone
    assert [i["status"] for i in saver.status(second)["items"]] == ["duplicate"]


def test_a_capture_merged_into_an_article_may_be_cancelled_till_its_extraction_ends(
    saver: Saver, run: Callable[[], None]
) -> None:
    """ADR-084 points 3 and 5 (R1-05): its item waits for its extract job, so the save is in progress: a cancel is 200,
    the job and the item cancelled; the article, another save's, stays out of the trash; that save's item as it
    was."""
    first = saver.save(URL)["ingestion_id"]
    run()
    ((resource, *_),) = articles(saver)
    second = saver.post(capture_of([page_file(saver)])).json()["ingestion_id"]
    run()
    assert saver.status(second)["status"] == "processing"
    assert cancel(saver, second).status_code == 200
    assert [i["status"] for i in saver.status(second)["items"]] == ["cancelled"]
    assert [row[4] for row in jobs_of(saver, extracting.EXTRACT)] == ["cancelled"]
    assert saver.rows("SELECT type, deleted_at FROM resources WHERE id = %s", resource) == [("article", None)]
    assert [i["status"] for i in saver.status(first)["items"]] == ["processing"]


def test_a_capture_of_another_address_of_the_same_page_is_merged_into_it(saver: Saver, run: Callable[[], None]) -> None:
    """ADR-084 point 2 (R1-07): source_url's identity is the one a merge finds it by: the address with a tracking
    parameter is the same page."""
    saver.post(capture_of([page_file(saver)]))
    run()
    other = page_file(saver, PAGE.replace(b"only", b"again"), "again.html")
    second = saver.post(capture_of([other], f"{URL}?utm_source=feed")).json()["ingestion_id"]
    run()
    ((resource, *_),) = articles(saver)
    assert [i["resource_id"] for i in saver.status(second)["items"]] == [str(resource)]


def test_a_capture_merged_into_another_type_changes_nothing_of_it(saver: Saver, run: Callable[[], None]) -> None:
    """ADR-084 point 3: a link kept as a bookmark keeps its type (docs/02 section 1): no original, no extract job, the
    file left staged; the capture's item is duplicate."""
    saver.save(URL, options={"fetch_content": False})
    run()
    file = page_file(saver)
    second = saver.post(capture_of([file])).json()["ingestion_id"]
    run()
    ((_, kind, subtype, original, *_),) = articles(saver)
    assert (kind, subtype, original) == ("website", "bookmark", None)
    assert jobs_of(saver, extracting.EXTRACT) == []
    assert file_state(saver, file) == "staged"
    assert [i["status"] for i in saver.status(second)["items"]] == ["duplicate"]


@pytest.mark.parametrize(
    "url",
    ["ftp://news.example.org/story", "mailto:someone@example.org", "not a link", "https://news.example.org/a story",
     "http:///story", "http://news.example.org:70000/story", "https://[::1/story"],
)  # fmt: skip
def test_a_source_url_that_is_not_one_http_link_is_refused_and_nothing_is_written(saver: Saver, url: str) -> None:
    """ADR-084 point 2: source_url must be one http(s) link, an absolute address with a host and no space, with an
    identity a merge finds it by (R1-07: not a port past 65535, nor a bracket left open); else 422 naming
    body.source_url, before anything is written (preview the same)."""
    file = page_file(saver)
    for answered in (preview(saver, capture_of([file], url)), saver.post(capture_of([file], url))):
        assert answered.status_code == 422, answered.text
        assert answered.json()["error"]["details"]["fields"] == ["body.source_url"]
    assert saver.counts() == (0, 0, 0)
    assert file_state(saver, file) == "staged"


@pytest.mark.parametrize("end", ["!", "."])
def test_a_source_url_is_one_link_whole_its_last_mark_its_own(saver: Saver, run: Callable[[], None], end: str) -> None:
    """ADR-084 point 2 (R2-07): source_url is not split as a text's links are: a page saved as a Markdown link whose
    address ends with `!` (or `.`), captured with that address as written, is the same page: existing in the preview,
    merged into it, its extract job the page's."""
    url = f"https://news.example.org/Yahoo{end}"
    first = saver.save(f"[雅虎]({url})")["ingestion_id"]
    run()
    (made,) = saver.status(first)["items"]
    file = page_file(saver)
    (item,) = saver.contract.check("previewIngestion", preview(saver, capture_of([file], url)))["items"]
    assert (item["status"], item["resource_id"]) == ("existing", made["resource_id"])
    second = saver.post(capture_of([file], url)).json()["ingestion_id"]
    run()
    assert [i["resource_id"] for i in saver.status(second)["items"]] == [made["resource_id"]]
    assert [(row[0]["resource_id"], row[0]["artifact_id"]) for row in jobs_of(saver, extracting.EXTRACT)] == [
        (made["resource_id"], file)
    ]


IN_CHINESE = "https://news.example.org/中文手册"
AS_SENT = "https://news.example.org/%E4%B8%AD%E6%96%87%E6%89%8B%E5%86%8C"  # what a browser gives (ASCII, UTF-8 escaped)


@pytest.mark.parametrize("written", [[IN_CHINESE], [AS_SENT], [IN_CHINESE, AS_SENT]])
def test_a_page_saved_with_its_path_in_chinese_is_found_by_the_browser_s_address(
    saver: Saver, run: Callable[[], None], written: list[str]
) -> None:
    """ADR-084 point 3 (R3-01): a browser gives the page's address percent-encoded; a link written in a text has its
    identity as written (ADR-044). The page saved with its path in Chinese characters (or as the browser has it, or
    both ways: two resources), then captured with the browser's address: existing in the preview, merged into the
    resource saved as the browser has it, else the other; no resource more."""
    made = {}
    for link in written:
        first = saver.save(link)["ingestion_id"]
        run()
        (item,) = saver.status(first)["items"]
        made[link] = item["resource_id"]
    found = made[AS_SENT] if AS_SENT in made else made[IN_CHINESE]
    file = page_file(saver)
    (item,) = saver.contract.check("previewIngestion", preview(saver, capture_of([file], AS_SENT)))["items"]
    assert (item["status"], item["resource_id"]) == ("existing", found)
    second = saver.post(capture_of([file], AS_SENT)).json()["ingestion_id"]
    run()
    assert [i["resource_id"] for i in saver.status(second)["items"]] == [found]
    assert sorted(str(row[0]) for row in articles(saver)) == sorted(made.values())


def test_a_capture_s_text_may_hold_more_links_than_a_save_takes(saver: Saver, run: Callable[[], None]) -> None:
    """ADR-084 point 2: its text's links make no item, so are not counted: one item however many."""
    text = " ".join(f"https://many.example.org/{n}" for n in range(LINKS_MAX + 50))
    file = page_file(saver)
    (item,) = saver.contract.check("previewIngestion", preview(saver, capture_of([file], text=text)))["items"]
    assert (item["status"], item["resource_type"], item["title"]) == ("new", "article", URL)
    ingestion = saver.post(capture_of([file], text=text)).json()["ingestion_id"]
    run()
    assert len(saver.status(ingestion)["items"]) == 1


@pytest.mark.parametrize("shape", ["two pages", "one markdown file"])
def test_a_source_url_with_two_files_or_one_not_a_page_saves_notes(
    saver: Saver, run: Callable[[], None], shape: str
) -> None:
    """ADR-084 point 2: no capture; each file a note (ADR-083), source_url the address of the source records (F09)."""
    if shape == "two pages":
        files = [page_file(saver), page_file(saver, PAGE.replace(b"only", b"also"), "other.html")]
    else:
        files = [uploaded(saver, b"# notes", "notes.md")]
    response = saver.post(capture_of(files))
    assert response.status_code == 202, response.text
    run()
    assert sorted(str(row[2]) for row in documents(saver)) == sorted(files)
    assert jobs_of(saver, extracting.EXTRACT) == []


def test_a_page_saved_as_a_document_with_its_address_is_a_file_s_note(
    saver: Saver, run: Callable[[], None], engine: Engine, live_config: AppConfig, tmp_path: Path
) -> None:
    """ADR-084 point 2 (R5-01): a save naming the type document (hints.type_hint) is no capture, its one HTML file
    a document as any file is (ADR-083), source_url the address of its source record (F09): previewed as the file's
    (titled by its name), no extract job, its body converted from the page, its original the bytes sent."""
    file = page_file(saver)
    body = capture_of([file], hints={"type_hint": "document"})
    (shown,) = saver.contract.check("previewIngestion", preview(saver, body))["items"]
    title = uploads.title_of("page.html", uploads.HTML)
    assert (shown["status"], shown["resource_type"], shown["title"]) == ("new", "document", title)
    response = saver.post(body)
    assert response.status_code == 202, response.text
    run()
    config = live_config.model_copy(update={"object_store_path": tmp_path / "objects"})  # the app's store (app)
    converts = {converting.CONVERT: converting.handler(config, engine)}
    while worker.cycle(engine, converts, timedelta(seconds=30)):
        pass
    ((resource, made, original, state, *_),) = documents(saver)
    assert (made, str(original), state) == (title, file, "ready")
    assert jobs_of(saver, extracting.EXTRACT) == []
    document = saver.contract.check("getContent", saver.page.get(f"/api/v1/resources/{resource}/content"))
    assert "only signed in" in json.dumps(document["blocks"], ensure_ascii=False)
    got = saver.contract.check("getResource", saver.page.get(f"/api/v1/resources/{resource}"))
    downloaded = saver.page.get(f"/api/v1/assets/{got['original_asset_id']}")
    assert (downloaded.status_code, downloaded.content) == (200, PAGE)
    assert saver.rows("SELECT source_url FROM resource_sources WHERE resource_id = %s", resource) == [(URL,)]
    assert [item["status"] for item in saver.status(response.json()["ingestion_id"])["items"]] == ["succeeded"]


def test_a_capture_is_previewed_as_its_link_s_item(saver: Saver, run: Callable[[], None]) -> None:
    """ADR-084 point 3: new, then existing once its link has a resource, its type and title the link's."""
    file = page_file(saver)
    (new,) = saver.contract.check("previewIngestion", preview(saver, capture_of([file])))["items"]
    assert (new["status"], new["resource_id"], new["resource_type"], new["title"]) == ("new", None, "article", URL)
    saver.save(URL)
    run()
    ((resource, *_),) = articles(saver)
    (old,) = saver.contract.check("previewIngestion", preview(saver, capture_of([file])))["items"]
    assert (old["status"], old["resource_id"], old["resource_type"]) == ("existing", str(resource), "article")


def test_a_captured_file_quarantined_before_the_first_job_fails_its_item(saver: Saver, run: Callable[[], None]) -> None:
    file = page_file(saver)
    ingestion = saver.post(capture_of([file])).json()["ingestion_id"]
    saver.rows("UPDATE artifacts SET state = 'quarantined' WHERE id = %s RETURNING id", uuid.UUID(file))
    run()
    (item,) = saver.status(ingestion)["items"]
    assert (item["status"], item["warnings"]) == ("failed", [pipeline.ITEM_FAILED])
    assert articles(saver) == []


def test_a_cancel_of_the_capture_cancels_its_extract_job(saver: Saver, run: Callable[[], None]) -> None:
    """ADR-084 point 5: as any save's job (ADR-040)."""
    ingestion = saver.post(capture_of([page_file(saver)])).json()["ingestion_id"]
    run()
    assert cancel(saver, ingestion).status_code == 200
    assert [row[4] for row in jobs_of(saver, extracting.EXTRACT)] == ["cancelled"]


@pytest.mark.parametrize(
    ("base", "captured"),
    [(URL, f"{URL}%C2%A0"), (f"{OTHER}?q=x", f"{OTHER}?q=x%E3%80%80")],
)
def test_a_capture_s_address_ending_in_an_escaped_space_is_not_the_page_without_it(
    saver: Saver, run: Callable[[], None], base: str, captured: str
) -> None:
    """ADR-084 point 3 (save review R1-01): the page's address as the browser gives it, ending in an escaped space
    (a no-break one, an ideographic one): its IRI keeps it escaped, so the capture is not found by the page without
    it, saved first: new in the preview, and an article of its own."""
    first = saver.save(base)["ingestion_id"]
    run()
    (item,) = saver.status(first)["items"]
    file = page_file(saver)
    (new,) = saver.contract.check("previewIngestion", preview(saver, capture_of([file], captured)))["items"]
    assert (new["status"], new["resource_id"]) == ("new", None)
    second = saver.post(capture_of([file], captured)).json()["ingestion_id"]
    run()
    (made,) = saver.status(second)["items"]
    assert made["resource_id"] not in (None, item["resource_id"])
    assert len(articles(saver)) == 2


def test_a_merged_capture_s_extract_job_cancelled_by_an_administrator_shows_cancelled_on_its_receipt(
    saver: Saver, run: Callable[[], None]
) -> None:
    """ADR-084 point 4 (save review R1-02): a captured page's item's extract job is found by its own file, not by the
    article's original (none here: the link's fetch not run): an administrator cancels the queued job, and the
    receipt shows the item cancelled, the save partial (ADR-058: its one item); the user's cancel finds it so (409)."""
    saver.save(URL)
    run()
    second = saver.post(capture_of([page_file(saver)])).json()["ingestion_id"]
    run()
    ((job,),) = saver.rows(
        "SELECT id FROM jobs WHERE workspace_id = %s AND type = %s", saver.account.workspace_id, extracting.EXTRACT
    )
    admin_job(saver, job, "cancel")
    shown = saver.status(second)
    assert (shown["status"], [item["status"] for item in shown["items"]]) == ("partial", ["cancelled"])
    assert cancel(saver, second).status_code == 409


@pytest.mark.parametrize("saved", [f"{IN_CHINESE} {AS_SENT}", IN_CHINESE])
def test_a_capture_finds_the_browser_s_address_first_whatever_a_save_commits_while_it_looks(
    saver: Saver, engine: Engine, monkeypatch: pytest.MonkeyPatch, saved: str
) -> None:
    """ADR-084 point 3 (save review R1-03, R2-03, R7-01): the capture's first job looks for the page by both its
    identities (the browser's address, and its IRI's) in one statement, the browser's first. A save committed right
    after the job's first statement looking for them (before a second could) is not seen by it: the one statement
    found neither, and the alias the capture then claims is the browser's address's. A save of the page both ways (two
    resources) leaves the capture merged into the browser's address's; one of the IRI's way alone (an article) leaves
    the capture an article of its own, read for (its extract job not merged), the IRI's one apart: a second statement
    would have found that, and the job, holding it and looking again, merged the capture into it."""
    file = page_file(saver)
    second = saver.post(capture_of([file], AS_SENT)).json()["ingestion_id"]
    real = pipeline.as_captured
    other: list[str] = []

    class Between:
        """The capture's first job's connection: once its first statement in as_captured is answered, the other save
        is made and committed."""

        def __init__(self, db: Any) -> None:
            self.db = db

        def execute(self, *args: Any, **kwargs: Any) -> Any:
            answered = self.db.execute(*args, **kwargs)
            if not other:
                other.append(saver.save(saved)["ingestion_id"])
                assert worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30))
            return answered

    def looking(db: Any, ws: Any, url: str) -> str | None:
        between: Any = Between(db)  # answers as the connection does
        return real(between, ws, url)

    monkeypatch.setattr(pipeline, "as_captured", looking)
    assert worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30))
    (made_by,) = other
    links = saved.split()
    items = saver.status(made_by)["items"]
    assert sorted((i["link"], i["resource_type"]) for i in items) == sorted((link, "article") for link in links)
    made = {i["link"]: i["resource_id"] for i in items}
    assert None not in made.values() and len(set(made.values())) == len(links)  # each its own article
    (captured,) = [i["resource_id"] for i in saver.status(second)["items"]]
    assert captured != made[IN_CHINESE]
    if len(links) == 2:  # what is expected follows what was saved, not what came of it (save review R8-01)
        assert captured == made[AS_SENT]
    else:
        assert [(row[0]["resource_id"], "merged" in row[0]) for row in jobs_of(saver, extracting.EXTRACT)] == [
            (captured, False)
        ]


def test_a_capture_and_a_save_of_its_link_and_its_file_do_not_wait_on_each_other_in_turn(
    saver: Saver, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-084 point 3 (save review R1-04): a save of a link and a file (uploaded, then captured: the same file) and a
    capture of that page by that link take the file's row and the link's alias in one order: the files first. The
    link's hash comes before the file's id, so the save claims its alias before it makes its file's document, where
    its first job is held; the capture's waits for it, and both end at their first attempt."""

    def digest(link: str) -> str:
        known = pipeline.identity(link)
        assert known is not None
        return hashlib.sha256(known.encode()).hexdigest()

    link = min((f"{OTHER}/{n}" for n in range(1000)), key=digest)  # its hash begins 0001780d (save review R2-04)
    for n in range(5):  # a file's id comes after it but for one in 44,000 or so: then other bytes, another file
        page = PAGE.replace(b"only signed in", b"only signed in " + str(n).encode())
        file = uploaded(saver, page, "page.html")
        if digest(link) < file:
            break
    assert digest(link) < file
    assert page_file(saver, page) == file  # the same bytes: the same file
    plain = saver.post({"input_text": link, "source_kind": "manual", "client": "web", "asset_ids": [file]})
    assert plain.status_code == 202, plain.text
    capture = saver.post(capture_of([file], link))
    assert capture.status_code == 202, capture.text
    held = Held(pipeline._document)
    monkeypatch.setattr(pipeline, "_document", held)
    saving = Background(lambda: worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)))
    try:
        assert held.reached.wait(10)
        capturing = Background(lambda: worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)))
        settled(saver, capturing, held)
    finally:
        held.go.set()
    saving.finish()
    capturing.finish()
    assert saver.rows(
        "SELECT state, attempt FROM jobs WHERE workspace_id = %s AND type = %s ORDER BY created_at",
        saver.account.workspace_id, pipeline.INGEST,
    ) == [("succeeded", 1), ("succeeded", 1)]  # fmt: skip


@pytest.mark.parametrize("merged", [False, True])
def test_a_capture_naming_the_extension_without_a_client_is_the_extension_s(
    saver: Saver, run: Callable[[], None], merged: bool
) -> None:
    """ADR-084 point 2 (save review R1-05): client is optional; a save naming source_kind extension and no client is
    recorded as the extension's capture (resource_sources.capture_method), a new article's and one merged into an
    article alike."""
    if merged:
        saver.save(URL)
        run()
    body = {"source_kind": "extension", "asset_ids": [page_file(saver)], "source_url": URL}
    response = saver.post(body)
    assert response.status_code == 202, response.text
    run()
    assert saver.rows(
        "SELECT capture_method FROM resource_sources WHERE workspace_id = %s AND ingestion_id = %s",
        saver.account.workspace_id, uuid.UUID(response.json()["ingestion_id"]),
    ) == [("extension",)]  # fmt: skip


def test_a_page_captured_again_and_a_version_written_from_its_file_meanwhile_do_not_wait_on_each_other_in_turn(
    saver: Saver, engine: Engine, run: Callable[[], None]
) -> None:
    """ADR-084 point 3 (save review R2-01): the same page captured again: its first job locks the file (FILES, FILE),
    then waits for the article's row, which a write-back holds (a structure or images job's, activateContentVersion)
    that then writes a row naming the file (a version made of it: its foreign key takes the file's row KEY SHARE). The
    first job locks the file FOR NO KEY UPDATE, which that does not wait for: the write-back goes on, and the first job
    ends at its first attempt."""
    ws = saver.account.workspace_id
    assert saver.post(capture_of([page_file(saver)], URL)).status_code == 202
    run()
    ((resource, file),) = saver.rows("SELECT id, source_artifact_id FROM resources WHERE workspace_id = %s", ws)
    assert saver.post(capture_of([page_file(saver)], URL)).status_code == 202
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (resource,))
        capturing = behind(saver, holder, lambda: worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)))
        try:
            holder.execute(
                """INSERT INTO content_versions(workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash,
                                                source_hash, parser_version, pipeline_version, status, author_kind)
                   VALUES (%s, %s, %s, '{}', repeat('a', 64), repeat('a', 64), 'x', 'x', 'candidate', 'parser')""",
                (ws, resource, file),
            )
            wrote = True
        except psycopg.errors.DeadlockDetected:
            wrote = False
        holder.rollback()  # the write-back's locks were what counted, not the row
    capturing.finish()
    assert wrote
    assert saver.rows(
        "SELECT state, attempt FROM jobs WHERE workspace_id = %s AND type = %s ORDER BY created_at",
        ws, pipeline.INGEST,
    ) == [("succeeded", 1), ("succeeded", 1)]  # fmt: skip


@pytest.mark.parametrize("operation", ["preview", "create"])
@pytest.mark.parametrize("fault", ["a command that lists links", "the file quarantined"])
def test_a_text_file_with_a_source_url_and_too_many_links_is_refused_for_their_number_first(
    saver: Saver, operation: str, fault: str
) -> None:
    """ADR-084 point 2 (save review R2-02): a request shaped like a capture (source_url, one file) whose file is no page
    (a text file) is a save of a note and its links (ADR-083), checked in ADR-083 point 2's order: 200 links in its
    text and the file are 201 items, 422 naming the fields and the limit, before what else is wrong (a command that
    reads a file's lines as links, the file quarantined); nothing written."""
    file = uploaded(saver, b"notes", "notes.txt")
    if fault == "the file quarantined":
        saver.rows("UPDATE artifacts SET state = 'quarantined' WHERE id = %s RETURNING id", uuid.UUID(file))
    body: dict[str, Any] = {
        "source_kind": "manual", "client": "web", "asset_ids": [file], "source_url": URL,
        "input_text": " ".join(f"https://example.org/{n}" for n in range(LINKS_MAX)),
    }  # fmt: skip
    if fault == "a command that lists links":
        body["command"] = "web"
    answered = preview(saver, body) if operation == "preview" else saver.post(body)
    assert answered.status_code == 422, answered.text
    assert answered.json()["error"]["details"] == {
        "fields": ["body.asset_ids", "body.input_text"], "limit": "batch_max_items",
    }  # fmt: skip
    assert saver.counts() == (0, 0, 0)


@pytest.mark.parametrize("operation", ["preview", "create"])
def test_a_file_uploaded_again_as_another_type_while_its_save_is_checked_is_checked_as_it_was_read(
    app: FastAPI, saver: Saver, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    """ADR-084 point 2 (save review R3-01): the request's file is read once, and every check reads that row. Text named
    as a page (HTML by its name), deleted, is uploaded again as text (the same row, its type now plain text, staged)
    while a save naming it, with 200 links in its text, is checked: it is checked as it was read, a page's file
    deleted, 422; never a note's save of 201 items. Nothing written."""
    data = b"plain notes, no markup"
    file = uploaded(saver, data, "page.html")
    assert saver.rows("SELECT media_type FROM artifacts WHERE id = %s", uuid.UUID(file)) == [("text/html",)]
    saver.rows("UPDATE artifacts SET state = 'deleted', deleted_at = now() WHERE id = %s RETURNING id", uuid.UUID(file))
    _, token = issue(saver, ["ingest:write"])
    client = browser(app)  # its own cookie jar and credential: the save's session is not waited for
    real = ingestions._files
    again: list[str] = []

    def files(*args: Any, **kwargs: Any) -> Any:
        if not again:  # once, while the save is checked: the same bytes uploaded again, as text
            response = client.post(
                "/api/v1/assets", files={"file": ("notes.txt", data, "application/octet-stream")},
                data={"purpose": "upload"}, headers=token,
            )  # fmt: skip
            assert response.status_code == 201, response.text
            again.append(str(response.json()["id"]))
        return real(*args, **kwargs)

    monkeypatch.setattr(ingestions, "_files", files)
    body: dict[str, Any] = {
        "source_kind": "manual", "client": "web", "asset_ids": [file], "source_url": URL,
        "input_text": " ".join(f"https://example.org/{n}" for n in range(LINKS_MAX)),
    }  # fmt: skip
    answered = preview(saver, body) if operation == "preview" else saver.post(body)
    assert again == [file]  # the same row, uploaded again meanwhile
    assert answered.status_code == 422, answered.text
    error = answered.json()["error"]  # the page's file deleted, not a note's 201 items (save review R4-02)
    assert (error["code"], error["details"]) == ("invalid_request", {"fields": ["body.asset_ids"]})
    assert saver.counts() == (0, 0, 0)
    assert saver.rows("SELECT media_type, state FROM artifacts WHERE id = %s", uuid.UUID(file)) == [
        ("text/plain", "staged")  # as uploaded again, made available by no save
    ]


def test_a_note_s_file_uploaded_again_as_a_page_while_it_is_previewed_is_previewed_as_it_was_read(
    app: FastAPI, saver: Saver, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-084 point 2, ADR-083 point 2 (save review R4-01): a request shaped like a capture whose file is text is
    previewed as a note's save, titled by the file's name as it was read. The file deleted and the same bytes uploaded
    again as a page (the same row, its type and name now the page's) while the preview is made change neither: one new
    document, its title the text's name."""
    data = b"plain notes, no markup"
    file = uploaded(saver, data, "notes.txt")
    _, token = issue(saver, ["ingest:write"])
    client = browser(app)  # its own cookie jar and credential: the preview's session is not waited for
    real = ingestions._files
    again: list[str] = []

    def files(*args: Any, **kwargs: Any) -> Any:
        if not again:  # once, the file's row read: deleted, then the same bytes uploaded again as a page
            saver.rows("UPDATE artifacts SET state = 'deleted', deleted_at = now() WHERE id = %s RETURNING id",
                       uuid.UUID(file))  # fmt: skip
            response = client.post(
                "/api/v1/assets", files={"file": ("page.html", data, "application/octet-stream")},
                data={"purpose": "upload"}, headers=token,
            )  # fmt: skip
            assert response.status_code == 201, response.text
            again.append(str(response.json()["id"]))
        return real(*args, **kwargs)

    monkeypatch.setattr(ingestions, "_files", files)
    answered = preview(saver, {"source_kind": "manual", "client": "web", "asset_ids": [file], "source_url": URL})
    assert again == [file]  # the same row, uploaded again meanwhile
    assert answered.status_code == 200, answered.text
    assert answered.json()["items"] == [
        {"status": "new", "resource_id": None, "resource_type": "document", "resource_subtype": None, "title": "notes"}
    ]
    assert saver.rows("SELECT media_type, original_filename FROM artifacts WHERE id = %s", uuid.UUID(file)) == [
        ("text/html", "page.html")
    ]


@pytest.mark.parametrize("name", ["page.html", "notes.txt"])
@pytest.mark.parametrize(
    "listed", [{"command": "web"}, {"command": "open_source"}, {"options": {"link_extract": "any"}}], ids=str
)
def test_a_request_shaped_like_a_capture_reading_its_file_s_lines_as_links_is_refused_until_t049(
    saver: Saver, name: str, listed: dict[str, Any]
) -> None:
    """ADR-084 point 2, ADR-083 point 2: a request with source_url and one file whose command or option reads the
    file's lines as links (T049) is refused as any save of files with one is, the file a page or a note's: 422
    naming body.asset_ids, nothing written, the file staged."""
    file = page_file(saver) if name == "page.html" else uploaded(saver, b"plain notes, no markup", name)
    body = {"source_kind": "manual", "client": "web", "asset_ids": [file], "source_url": URL, **listed}
    for answered in (preview(saver, body), saver.post(body)):
        assert answered.status_code == 422, answered.text
        assert answered.json()["error"]["details"] == {"fields": ["body.asset_ids"]}
    assert saver.counts() == (0, 0, 0)
    assert file_state(saver, file) == "staged"


def test_a_capture_found_by_its_iri_s_article_looks_again_once_it_holds_it(
    saver: Saver, run: Callable[[], None], engine: Engine
) -> None:
    """ADR-084 point 3 (save review R5-01, R6-03): the page saved with its path in Chinese characters (an article), then
    captured with the browser's address: the capture's first job finds that article by the IRI's identity and waits
    for its row, which another transaction holds. Meanwhile the browser's address is saved (an article of its own),
    and the transaction makes the first article a website (its short body, ADR-060), then commits. The job looks for
    both identities again once it holds the article: the browser's address has its own article now, which the capture
    is merged into and read for (processing, its extract job, the file used), not the website it found first. A job
    that looked again before it held the article would have found the first one only."""
    first = saver.save(IN_CHINESE)["ingestion_id"]
    run()
    (item,) = saver.status(first)["items"]
    found = item["resource_id"]
    file = page_file(saver)
    capture = saver.post(capture_of([file], AS_SENT)).json()["ingestion_id"]
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (uuid.UUID(found),))
        capturing = behind(saver, holder, lambda: worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)))
        made_by = saver.save(AS_SENT)["ingestion_id"]
        assert worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30))
        holder.execute("UPDATE resources SET type = 'website' WHERE id = %s", (uuid.UUID(found),))
        holder.commit()
    capturing.finish()
    (item,) = saver.status(made_by)["items"]
    made = item["resource_id"]
    assert made != found
    assert [(item["resource_id"], item["status"]) for item in saver.status(capture)["items"]] == [(made, "processing")]
    assert [(row[0]["resource_id"], row[0]["artifact_id"]) for row in jobs_of(saver, extracting.EXTRACT)] == [
        (made, file)
    ]
    assert file_state(saver, file) == "available"


LAST = uuid.UUID(int=(1 << 128) - 1)  # an id after any other: the article a batch's merges take last


def test_a_capture_that_looks_again_and_a_save_of_both_addresses_do_not_wait_on_each_other_in_turn(
    saver: Saver, engine: Engine
) -> None:
    """ADR-084 point 3 (save review R6-01): an article A with the page's address in Chinese characters (its id after
    any other, so a batch merging into it takes it last); a capture of the browser's address finds it by the IRI's
    identity and waits for its row, which another transaction holds. Meanwhile the browser's address is saved (an
    article B of its own), and a save of both addresses (a batch: B's row first, by the ids' order) waits for A's row
    too. The transaction commits: the capture holds A, looks again and finds B, and lets A go before it takes B, so
    the batch, holding B and waiting for A, goes on. All three first jobs end at their first attempt."""
    ws = saver.account.workspace_id
    iri = pipeline.identity(IN_CHINESE)
    assert iri is not None
    saver.rows(
        """WITH made AS (INSERT INTO resources(id, workspace_id, type, title, source_kind, original_url)
                         VALUES (%s, %s, 'article', '中文手册', 'manual', %s) RETURNING id)
           INSERT INTO resource_aliases(workspace_id, resource_id, normalized_url, url_hash, kind)
           SELECT %s, id, %s, %s, 'canonical' FROM made RETURNING resource_id""",
        LAST, ws, IN_CHINESE, ws, iri, hashlib.sha256(iri.encode()).hexdigest(),
    )  # fmt: skip
    file = page_file(saver)
    capture = saver.post(capture_of([file], AS_SENT)).json()["ingestion_id"]
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (LAST,))
        capturing = behind(saver, holder, lambda: worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)))
        made_by = saver.save(AS_SENT)["ingestion_id"]
        assert worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30))
        both = saver.save(f"{IN_CHINESE} {AS_SENT}")["ingestion_id"]
        batching = Background(lambda: worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)))
        deadline = time.monotonic() + 10
        while len(waiting(saver)) < 2:  # the capture's and the batch's first jobs, behind A's row (the batch behind
            assert time.monotonic() < deadline, "the batch never waited"  # the capture, which waited first)
            time.sleep(0.05)
        holder.commit()
    capturing.finish()
    batching.finish()
    assert saver.rows(
        "SELECT state, attempt FROM jobs WHERE workspace_id = %s AND type = %s ORDER BY created_at",
        ws, pipeline.INGEST,
    ) == [("succeeded", 1)] * 3  # fmt: skip
    (item,) = saver.status(made_by)["items"]
    made = item["resource_id"]
    assert uuid.UUID(made) < LAST
    assert [(item["resource_id"], item["status"]) for item in saver.status(capture)["items"]] == [(made, "processing")]
    assert {item["resource_id"] for item in saver.status(both)["items"]} == {made, str(LAST)}


@pytest.mark.parametrize("name", ["page.html", "notes.txt"])
def test_a_key_used_before_does_not_take_a_capture_reading_its_file_s_lines_as_links_past_its_422(
    saver: Saver, name: str
) -> None:
    """ADR-084 point 2, ADR-083 point 2 (save review R6-02): a request with source_url and one file whose command reads
    the file's lines as links breaks the request's schema (IngestionRequest's allOf), refused whatever its key named
    before: the key of a capture (or a note) accepted, sent again with the command web, is 422 naming body.asset_ids,
    not idempotency_conflict."""
    file = page_file(saver) if name == "page.html" else uploaded(saver, b"plain notes, no markup", name)
    body = {"source_kind": "manual", "client": "web", "asset_ids": [file], "source_url": URL}
    key = str(uuid.uuid4())
    assert saver.post(body, key).status_code == 202
    answered = saver.post({**body, "command": "web"}, key)
    assert answered.status_code == 422, answered.text
    assert (answered.json()["error"]["code"], answered.json()["error"]["details"]) == (
        "invalid_request", {"fields": ["body.asset_ids"]},
    )  # fmt: skip
