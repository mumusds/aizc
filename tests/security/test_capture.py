"""A page a client captured, saved through createIngestion (T005, ADR-084 points 1 to 3, 5), against the live database
and an object store in the test's own directory: source_url with exactly one HTML file uploaded as purpose capture is
one item, the page's; a new page is an article whose original is the page, local_only unless the save names a policy,
its extract job queued and no fetch; one merged into an article makes the page that article's original, never
loosening its policy; another type, or a save keeping the link only, takes nothing from the page. Its extraction is
the extract job's (tests of the capture entry)."""

import json
import uuid
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from conftest import browser, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from test_ai_policy import prefer
from test_cancel_retry_api import cancel, issue
from test_ingestion_preview import preview
from test_ingestions_api import Saver
from test_save_files import app, documents, engine, file_state, run, saver, uploaded

from app import converting, extracting, pipeline, uploads, worker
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
