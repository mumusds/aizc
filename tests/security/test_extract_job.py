"""The extract job (ADR-058) against the live database, the parsing child and a local site the test controls: a fetched
article's original becomes its resource's first content version (checked whole, validated, by the parser), the resource
ready and titled by its page when its title is still its link (ADR-059), or kept as a link when its body is too short
(ADR-060); the item waits for it and then ends succeeded, as the receipt shows; what the child or the store cannot do
retries or fails the job, and a failure for good leaves the resource failed, its link and original kept."""

import threading
from collections.abc import Callable
from datetime import timedelta
from importlib.metadata import version
from typing import Any

import pytest
from annotated import anchored_on, waiting_elsewhere
from sqlalchemy import Engine
from test_cancel_retry_api import cancel
from test_fetch import Site, reply
from test_fetch_job import HTML, admin_job, alone, config, dns, engine, link, record_of, saver, site, sites
from test_ingestions_api import Saver

from app import extracting, fetching, jobs, pipeline, worker
from app.config import AppConfig
from app.content import canonical, sandbox

__all__ = ["alone", "config", "dns", "engine", "saver", "site", "sites"]  # fixtures
ARTICLE = (
    '<html lang="zh-CN"><head><title>页的标题</title><meta name="author" content="作者">'
    '<meta property="article:published_time" content="2026-12-01T08:00:00Z"></head>'
    "<body><nav>菜单</nav><article><h1>标题</h1><p>正文第一段。</p><pre>code  kept</pre>"
    f"<p>{'第二段' * 165}</p></article></body></html>"
).encode()  # 2 + 6 + 10 + 495 characters of body: just over SHORT_CHARS (ADR-060)
FILLER = f"<p>{'字' * extracting.SHORT_CHARS}</p>"  # body enough for an article (ADR-060)
SHAPE = [("heading", "标题"), ("paragraph", "正文第一段。"), ("code", "code  kept"), ("paragraph", "第二段" * 165)]


@pytest.fixture
def run(engine: Engine, config: AppConfig) -> Callable[..., None]:
    """Runs the save jobs, then the fetch jobs, then the extract jobs (`extracts`: the extract handler's turns at
    most), each until none is left to take now."""
    fetches = {pipeline.FETCH: fetching.handler(config, engine)}
    extracts = {extracting.EXTRACT: extracting.handler(config, engine)}

    def go(extracts_run: int = 10) -> None:
        for handlers in (pipeline.HANDLERS, fetches):
            while worker.cycle(engine, handlers, timedelta(seconds=30)):
                pass
        for _ in range(extracts_run):
            if not worker.cycle(engine, extracts, timedelta(seconds=30)):
                break

    return go


def jobs_of(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's extract jobs: id, state, attempt, error code, payload, save, item, dedupe key, attempts."""
    return saver.rows(
        """SELECT id, state, attempt, error_code, payload, ingestion_id, item_id, dedupe_key, max_attempts FROM jobs
           WHERE workspace_id = %s AND type = 'extract' ORDER BY created_at""",
        saver.account.workspace_id,
    )


def versions(saver: Saver) -> list[tuple[Any, ...]]:
    return saver.rows(
        """SELECT id, resource_id, raw_artifact_id, canonical_ast, content_hash, source_hash, parser_version,
                  pipeline_version, fidelity_report, cleaning_report, status, author_kind
           FROM content_versions WHERE workspace_id = %s""",
        saver.account.workspace_id,
    )


def resource(saver: Saver, url: str) -> tuple[Any, ...]:
    """id, processing state, current version, revision, language, title, original."""
    (row,) = saver.rows(
        """SELECT id, processing_state, current_version_id, revision, content_language, title, source_artifact_id
           FROM resources WHERE workspace_id = %s AND original_url = %s""",
        saver.account.workspace_id,
        url,
    )
    return row


def admin(saver: Saver, sql: str, *params: Any) -> None:
    with saver.db.admin() as su:
        su.execute(sql, params)


def due_now(saver: Saver) -> None:
    admin(
        saver,
        "UPDATE jobs SET next_run_at = now() WHERE workspace_id = %s AND type = 'extract' AND state = 'retry_wait'",
        saver.account.workspace_id,
    )


def fetched(saver: Saver, site: Site, run: Callable[..., None], body: bytes = ARTICLE, *headers: Any) -> str:
    """An article saved and its page fetched (its extract job queued, not run): its link."""
    site.routes["/a"] = reply(200, body, *(headers or (HTML,)))
    url = link(site, "/a")
    saver.save(url)
    run(extracts_run=0)
    return url


def test_the_fetch_queues_the_extract_job_and_the_item_waits_for_it(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    site.routes["/a"] = reply(200, ARTICLE, HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    run(extracts_run=0)
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [item["status"] for item in status["items"]]) == ("processing", ["processing"])
    made, state, current, _, _, _, artifact = resource(saver, url)
    assert (state, current) == ("partial", None)
    ((_, job_state, attempt, code, payload, ingestion, item, key, most),) = jobs_of(saver)
    ((sha256,),) = saver.rows("SELECT sha256 FROM artifacts WHERE id = %s", artifact)
    assert (job_state, attempt, code, most) == ("queued", 0, None, 3)
    assert payload == {"resource_id": str(made), "item_id": status["items"][0]["id"], "artifact_id": str(artifact)}
    assert (str(ingestion), str(item)) == (receipt["ingestion_id"], status["items"][0]["id"])
    assert key == f"extract:{item}:{sha256}:1"  # stage, item, the original's hash, pipeline version
    assert versions(saver) == []


def test_the_original_becomes_the_resource_s_first_version(
    saver: Saver, site: Site, run: Callable[..., None], config: AppConfig
) -> None:
    site.routes["/a"] = reply(301, b"", ("Location", "/final"))
    site.routes["/final"] = reply(200, ARTICLE, HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    run(extracts_run=0)
    made, _, _, revision, _, _, artifact = resource(saver, url)
    run()
    ((job_state, code),) = [(row[1], row[3]) for row in jobs_of(saver)]
    assert (job_state, code) == ("succeeded", None)
    ((made_id, of, raw, ast, content_hash, source_hash, parser, pipeline_version, fidelity, report, status,
      author),) = versions(saver)  # fmt: skip
    _, fields, _ = record_of(saver, config, artifact)
    ((sha256,),) = saver.rows("SELECT sha256 FROM artifacts WHERE id = %s", artifact)
    canonical.checked(ast)
    assert (of, raw, source_hash, status, author, fidelity) == (made, artifact, sha256, "validated", "parser", {})
    assert content_hash == canonical.document_hash(ast)
    assert (parser, pipeline_version) == (f"extract/1 bs4/{version('beautifulsoup4')}", "rules/1")
    assert (ast["title"], ast["language"]) == ("页的标题", "zh-CN")
    assert ast["source"] == {"kind": "manual", "url": link(site, "/final"), "author": "作者",
                             "published_at": "2026-12-01T08:00:00Z", "captured_at": fields["WARC-Date"]}  # fmt: skip
    assert [(block["type"], block["text"]) for block in ast["blocks"]] == SHAPE
    assert report["encoding"] == "utf-8"
    assert [removed["rule"] for removed in report["removed"]] == ["tag:nav"]
    assert (report["removed_more"], report["folded"]) == (0, [])
    assert saver.rows("SELECT version_id, artifact_id, role FROM version_artifacts WHERE version_id = %s", made_id) == [
        (made_id, artifact, "source")
    ]
    _, state, current, now, language, title, _ = resource(saver, url)
    assert (state, current, now, language, title) == ("ready", made_id, revision + 1, "zh-CN", "页的标题")
    status = saver.status(receipt["ingestion_id"])
    assert [(item["status"], item["title"]) for item in status["items"]] == [("succeeded", "页的标题")]
    assert status["status"] == "completed"


@pytest.mark.parametrize(
    ("body", "title"),
    [
        (f"<html><body>{FILLER}<h2> \n小标题 </h2><h1>later</h1></body></html>".encode(), "小标题"),
        (f"<html><body>{FILLER}</body></html>".encode(), None),
    ],
    ids=["first heading", "neither"],
)
def test_a_page_with_no_title_is_titled_by_its_first_heading_else_keeps_its_link(
    saver: Saver, site: Site, run: Callable[..., None], body: bytes, title: str | None
) -> None:
    """ADR-059 point 1: the address cleaning puts there for a page with neither is not a title of the page's; the link
    stays, not the address it led to."""
    site.routes["/a"] = reply(301, b"", ("Location", "/final"))
    site.routes["/final"] = reply(200, body, HTML)
    url = link(site, "/a")
    saver.save(url)
    run()
    ((made_id, _, _, ast, *_),) = versions(saver)
    assert ast["title"] == (title or link(site, "/final"))  # cleaning's (ADR-056)
    assert resource(saver, url)[1:3] + resource(saver, url)[5:6] == ("ready", made_id, title or url)


def test_a_title_that_is_no_longer_the_link_is_kept(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    admin(saver, "UPDATE resources SET title = %s WHERE id = %s", "使用者的标题", made)
    run()
    ((made_id, *_),) = versions(saver)
    assert resource(saver, url)[1:3] + resource(saver, url)[5:6] == ("ready", made_id, "使用者的标题")


@pytest.mark.parametrize(
    ("path", "asked"), [("/a?x[]=1", "/a?x%5B%5D=1"), ("/a?#top", "/a?")], ids=["brackets", "empty query"]
)
def test_the_link_as_written_is_the_title_the_page_s_replaces(
    saver: Saver, site: Site, run: Callable[..., None], path: str, asked: str
) -> None:
    """The save titled the resource by its link as written; its original_url is the link rewritten for browsers."""
    site.routes[asked] = reply(200, ARTICLE, HTML)
    url = link(site, path)
    receipt = saver.save(url)
    run()
    ((resource_id,),) = [(item["resource_id"],) for item in saver.status(receipt["ingestion_id"])["items"]]
    ((original_url, title, state),) = saver.rows(
        "SELECT original_url, title, processing_state FROM resources WHERE id = %s", resource_id
    )
    assert original_url != url
    assert (title, state) == ("页的标题", "ready")


def page_of(body: str) -> bytes:
    return f"<html><head><title>短页</title></head><body>{body}</body></html>".encode()


def kept(saver: Saver, url: str) -> tuple[Any, ...]:
    """type, subtype, processing state, revision, title, original, current version."""
    ((*row,),) = saver.rows(
        """SELECT type, subtype, processing_state, revision, title, source_artifact_id, current_version_id
           FROM resources WHERE workspace_id = %s AND original_url = %s""",
        saver.account.workspace_id,
        url,
    )
    return tuple(row)


@pytest.mark.parametrize(
    ("length", "kind"),
    [(extracting.SHORT_CHARS - 1, ("website", "bookmark")), (extracting.SHORT_CHARS, ("article", None))],
    ids=["one short", "just enough"],
)
def test_a_page_with_too_little_body_is_kept_as_a_link(
    saver: Saver, site: Site, run: Callable[..., None], length: int, kind: tuple[str, str | None]
) -> None:
    """ADR-060: less body than 500 characters, and the page is a link (website, bookmark), ready, titled by its page,
    its original kept, no version; the receipt shows it so."""
    site.routes["/a"] = reply(200, page_of(f"<p>{'字' * length}</p>"), HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    run(extracts_run=0)
    *_, revision, _, artifact, _ = kept(saver, url)
    run()
    assert [(row[1], row[3]) for row in jobs_of(saver)] == [("succeeded", None)]
    made = versions(saver)
    assert len(made) == (0 if kind[0] == "website" else 1)
    current = made[0][0] if made else None
    assert kept(saver, url) == (*kind, "ready", revision + 1, "短页", artifact, current)
    status = saver.status(receipt["ingestion_id"])
    assert [(i["status"], i["resource_type"], i["resource_subtype"], i["title"]) for i in status["items"]] == [
        ("succeeded", *kind, "短页")
    ]
    assert status["status"] == "completed"


def described(saver: Saver, url: str) -> Any:
    ((found,),) = saver.rows(
        "SELECT page_description FROM resources WHERE workspace_id = %s AND original_url = %s",
        saver.account.workspace_id,
        url,
    )
    return found


@pytest.mark.parametrize(
    ("body", "description"),
    [("<p>短</p>", "页面 自己的简介"), (FILLER, None)],
    ids=["kept as a link", "an article"],
)
def test_a_page_kept_as_a_link_has_its_own_description_an_article_none(
    saver: Saver, site: Site, run: Callable[..., None], body: str, description: str | None
) -> None:
    """ADR-081 point 1: a short page kept as a link takes its <meta name="description"> (whitespace collapsed); an
    article keeps none, its body is what it has."""
    head = "<title>短页</title><meta name='description' content=' 页面\n自己的简介 '>"
    site.routes["/a"] = reply(200, f"<html><head>{head}</head><body>{body}</body></html>".encode(), HTML)
    url = link(site, "/a")
    saver.save(url)
    run(extracts_run=0)
    assert described(saver, url) is None  # fetched, not yet cleaned
    run()
    assert [(row[1], row[3]) for row in jobs_of(saver)] == [("succeeded", None)]
    assert (kept(saver, url)[0], described(saver, url)) == ("website" if description else "article", description)


def test_the_body_counted_is_every_block_s_nested_ones_too(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    half = extracting.SHORT_CHARS // 2
    site.routes["/a"] = reply(200, page_of(f"<ul><li>{'甲' * half}<ul><li>{'乙' * half}</li></ul></li></ul>"), HTML)
    url = link(site, "/a")
    saver.save(url)
    run()
    ((made_id, *_),) = versions(saver)
    assert kept(saver, url)[:3] + kept(saver, url)[6:] == ("article", None, "ready", made_id)


def test_a_page_saved_as_an_article_stays_one_however_short(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    """ADR-060 point 3: /网页 (hints.type_hint article) is kept as an article."""
    site.routes["/a"] = reply(200, page_of("<p>短</p>"), HTML)
    url = link(site, "/a")
    saver.save(url, hints={"type_hint": "article"})
    run()
    ((made_id, *_),) = versions(saver)
    assert kept(saver, url)[:3] + kept(saver, url)[6:] == ("article", None, "ready", made_id)


def test_a_page_kept_as_a_link_is_left_as_it_is_by_a_run_again(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    site.routes["/a"] = reply(200, page_of("<p>短</p>"), HTML)
    url = link(site, "/a")
    saver.save(url)
    run()
    before = kept(saver, url)
    assert before[:2] == ("website", "bookmark")
    ((job, *_),) = jobs_of(saver)
    admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE id = %s", job)
    run()
    assert (kept(saver, url), versions(saver)) == (before, [])


def test_a_run_again_makes_no_second_version(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    url = fetched(saver, site, run)
    run()
    ((job, *_),) = jobs_of(saver)
    ((made_id, *_),) = versions(saver)
    made, *_ = resource(saver, url)
    again = "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE id = %s"
    revision = resource(saver, url)[3]
    admin(saver, again, job)  # the resource has its version: nothing is written
    run()
    assert [row[0] for row in versions(saver)] == [made_id]
    assert resource(saver, url)[1:4] == ("ready", made_id, revision)
    admin(saver, "UPDATE resources SET current_version_id = NULL WHERE id = %s", made)
    admin(saver, again, job)  # the same original, parser and pipeline: the version there is used
    run()
    assert [row[0] for row in versions(saver)] == [made_id]
    assert resource(saver, url)[1:3] == ("ready", made_id)


@pytest.mark.parametrize(
    "changes",
    [
        ["UPDATE resources SET type = 'website', subtype = 'bookmark' WHERE id = %s"],
        ["UPDATE resources SET source_artifact_id = NULL WHERE id = %s"],
        ["UPDATE ingestion_items SET resource_id = NULL WHERE resource_id = %s", "DELETE FROM resources WHERE id = %s"],
    ],
    ids=["no longer an article", "another original", "gone"],
)
def test_a_resource_that_no_longer_wants_its_body_is_not_extracted(
    saver: Saver, site: Site, run: Callable[..., None], changes: list[str]
) -> None:
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    for change in changes:
        admin(saver, change, made)
    run()
    assert ([row[1] for row in jobs_of(saver)], versions(saver)) == (["succeeded"], [])
    ended(saver)


def test_a_resource_in_the_trash_is_extracted(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    admin(saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", made)
    run()
    ((made_id, *_),) = versions(saver)
    assert resource(saver, url)[1:3] == ("ready", made_id)


def test_a_resource_changed_while_its_page_was_cleaned_gets_no_version(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The resource is checked again under its lock, in the write-back."""
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    real = sandbox.run

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        admin(saver, "UPDATE resources SET type = 'website', subtype = 'bookmark' WHERE id = %s", made)
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run()
    assert ([row[1] for row in jobs_of(saver)], versions(saver)) == (["succeeded"], [])
    assert resource(saver, url)[1:3] + resource(saver, url)[5:6] == ("partial", None, url)
    ended(saver)


def ended(saver: Saver) -> None:
    """The extract job's item ended succeeded, its save completed."""
    ((*_, ingestion, _, _, _),) = jobs_of(saver)
    status = saver.status(str(ingestion))
    assert (status["status"], [item["status"] for item in status["items"]]) == ("completed", ["succeeded"])


def failed_for_good(saver: Saver, url: str, code: str, state: str = "failed") -> None:
    """The job failed with `code`, no version, the resource `state` and still titled by its link; the item ended all the
    same (ended)."""
    ((_, job_state, _, job_code, *_),) = jobs_of(saver)
    assert (job_state, job_code, versions(saver)) == ("failed", code, [])
    assert resource(saver, url)[1:3] + resource(saver, url)[5:6] == (state, None, url)
    ended(saver)


@pytest.mark.parametrize(
    ("body", "header", "code"),
    [
        (b"plain text", ("Content-Type", "text/plain"), "NOT_HTML"),
        (b"<div>" * 1100, HTML, "AST_LIMIT_EXCEEDED"),
    ],
)
def test_an_original_the_child_cannot_take_fails_the_job_at_once(
    saver: Saver, site: Site, run: Callable[..., None], body: bytes, header: tuple[str, str], code: str
) -> None:
    url = fetched(saver, site, run, body, header)
    run(extracts_run=1)
    failed_for_good(saver, url, code)
    ((_, _, attempt, *_),) = jobs_of(saver)
    assert attempt == 1


def test_a_child_out_of_time_is_tried_again_then_fails(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    url = fetched(saver, site, run)
    monkeypatch.setattr(extracting, "WALL_S", 0.001)  # no child starts that soon
    for attempt in (1, 2):
        run(extracts_run=1)
        ((_, job_state, done, code, _, ingestion, *_),) = jobs_of(saver)
        assert (job_state, done, code) == ("retry_wait", attempt, "PARSER_TIMEOUT")
        assert resource(saver, url)[1] == "partial"
        assert saver.status(str(ingestion))["status"] == "processing"  # the item waits on
        due_now(saver)
    run(extracts_run=1)
    failed_for_good(saver, url, "PARSER_TIMEOUT")


def test_a_store_that_cannot_be_read_is_tried_again_then_fails(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    url = fetched(saver, site, run)
    unstored = {extracting.EXTRACT: extracting.handler(config.model_copy(update={"object_store_path": None}), engine)}
    for attempt in (1, 2, 3):
        assert worker.cycle(engine, unstored, timedelta(seconds=30))
        ((_, job_state, done, code, *_),) = jobs_of(saver)
        assert (job_state, done, code) == ("retry_wait" if attempt < 3 else "failed", attempt, "storage_unavailable")
        due_now(saver)
    failed_for_good(saver, url, "storage_unavailable")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("UPDATE artifacts SET size_bytes = size_bytes + 1 WHERE id = %s", "original_corrupt"),
        ("UPDATE artifacts SET state = 'quarantined' WHERE id = %s", "original_unavailable"),
    ],
)
def test_an_original_that_cannot_be_had_fails_the_job(
    saver: Saver, site: Site, run: Callable[..., None], change: str, code: str
) -> None:
    url = fetched(saver, site, run)
    admin(saver, change, resource(saver, url)[6])
    run(extracts_run=1)
    failed_for_good(saver, url, code)


@pytest.mark.parametrize(
    ("spoil", "code"),
    [
        (lambda found: found["blocks"][0].update(content_hash="0" * 64), "AST_HASH_MISMATCH"),
        (lambda found: found["blocks"][1].update(id="b_1"), "AST_DUPLICATE_ID"),
        (lambda found: found.update(captured_at="yesterday"), "AST_INVALID"),
        (lambda found: found.pop("report"), "PARSER_OUTPUT"),
        (lambda found: found.update(report=[]), "PARSER_OUTPUT"),
        (lambda found: found.update(encoding=None), "PARSER_OUTPUT"),
        (lambda found: found.update(more=1), "PARSER_OUTPUT"),
        (lambda found: found.pop("description"), "PARSER_OUTPUT"),
        (lambda found: found.update(description=""), "PARSER_OUTPUT"),
        (lambda found: found.update(description="简" * (extracting.DESCRIPTION_MAX + 1)), "PARSER_OUTPUT"),
        (lambda found: found.update(description="有\x00"), "PARSER_OUTPUT"),
        (lambda found: found.update(description=["简介"]), "PARSER_OUTPUT"),
    ],
    ids=["hash", "duplicate id", "date", "no report", "report not an object", "no encoding", "more keys",
         "no description", "empty description", "description too long", "description with U+0000",
         "description not text"],
)  # fmt: skip
def test_an_answer_that_is_not_a_document_is_not_trusted(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    spoil: Callable[[dict[str, Any]], Any],
    code: str,
) -> None:
    url = fetched(saver, site, run)
    real = sandbox.run

    def spoiled(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        spoil(found)
        return found

    monkeypatch.setattr(sandbox, "run", spoiled)
    run(extracts_run=1)
    failed_for_good(saver, url, code)


def test_a_cancel_of_the_save_cancels_its_extract_jobs(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    """One page kept, its extract job queued, while another of the save waits for another attempt."""
    site.routes["/a"] = reply(200, ARTICLE, HTML)
    site.routes["/b"] = reply(503, b"", HTML)
    receipt = saver.save(f"{link(site, '/a')} {link(site, '/b')}")
    run(extracts_run=0)
    assert saver.status(receipt["ingestion_id"])["status"] == "processing"
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200
    run()
    assert ([row[1] for row in jobs_of(saver)], versions(saver)) == (["cancelled"], [])
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [item["status"] for item in status["items"]]) == ("cancelled", ["cancelled"] * 2)


def test_an_administrator_s_cancel_of_an_extraction_ends_its_item_on_the_receipt(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """The item waited for its page to be read; its extract job cancelled (admin_job_action), no worker ends it: the
    receipt shows it cancelled and the save ended, and the user's cancel finds it ended (409)."""
    url = fetched(saver, site, run)
    ((job, *_, ingestion, _, _, _),) = jobs_of(saver)
    admin_job(saver, job, "cancel")
    for _ in range(2):  # before a worker cycle and after it
        status = saver.status(str(ingestion))
        assert (status["status"], [item["status"] for item in status["items"]]) == ("partial", ["cancelled"])
        run()
    assert (versions(saver), resource(saver, url)[1:3]) == ([], ("partial", None))
    assert cancel(saver, str(ingestion)).status_code == 409  # ended, as shown


def test_an_extraction_cancelled_while_it_runs_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    url = fetched(saver, site, run)
    ((job, *_),) = jobs_of(saver)
    real = sandbox.run

    def cancelled(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        admin_job(saver, job, "cancel")
        return found

    monkeypatch.setattr(sandbox, "run", cancelled)
    run(extracts_run=1)
    assert ([row[1] for row in jobs_of(saver)], versions(saver)) == (["cancelled"], [])
    assert resource(saver, url)[1:3] == ("partial", None)
    ((*_, ingestion, _, _, _),) = jobs_of(saver)
    assert [item["status"] for item in saver.status(str(ingestion))["items"]] == ["cancelled"]  # as shown


def test_a_lease_lost_while_the_page_was_cleaned_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    url = fetched(saver, site, run)
    claimed = jobs.claim(engine, saver.account.workspace_id, [extracting.EXTRACT])
    assert claimed is not None
    lost = threading.Event()
    lost.set()
    assert isinstance(extracting.run(engine, config, claimed, lost), worker.Drop)
    assert (versions(saver), resource(saver, url)[1:3]) == ([], ("partial", None))


def test_a_page_with_no_language_leaves_the_resource_s_as_it_was(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    url = fetched(saver, site, run, FILLER.encode())
    revision = resource(saver, url)[3]
    run()
    ((made_id, *_),) = versions(saver)
    assert resource(saver, url)[1:5] == ("ready", made_id, revision + 1, None)


def test_an_administrator_s_retry_of_a_failed_extraction_makes_the_resource_ready(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    url = fetched(saver, site, run)
    wall = extracting.WALL_S
    monkeypatch.setattr(extracting, "WALL_S", 0.001)
    for _ in range(3):
        run(extracts_run=1)
        due_now(saver)
    failed_for_good(saver, url, "PARSER_TIMEOUT")
    # its time back, the rest as it was: undo() would take the dns fixture's stub away too, and the next fetch would
    # ask the system's resolver for pages.test (a lookup beyond the test, ADR-050 point 7; it hangs with no network)
    monkeypatch.setattr(extracting, "WALL_S", wall)
    ((job, *_),) = jobs_of(saver)
    admin_job(saver, job, "retry")
    run()
    ((made_id, *_),) = versions(saver)
    assert resource(saver, url)[1:3] == ("ready", made_id)


@pytest.mark.parametrize("before", ["extracted", "needs_action"])
def test_a_failure_for_good_fails_only_a_partial_resource_with_no_version(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, before: str
) -> None:
    """when_failed (as the worker and the reaper call it) leaves a resource with a body, or one in another state, as
    it is."""
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    if before == "extracted":
        run()  # its body there, partial as one with images missing is (docs/09 section 2)
        admin(saver, "UPDATE resources SET processing_state = 'partial' WHERE id = %s", made)
    else:
        admin(saver, "UPDATE resources SET processing_state = 'needs_action' WHERE id = %s", made)
    kept = resource(saver, url)[1:3]
    ws, payload = saver.account.workspace_id, jobs_of(saver)[0][4]
    with engine.begin() as conn:
        extracting._scope(conn, ws)
        jobs._when_failed(conn, extracting.EXTRACT, ws, payload, "PARSER_CRASHED")
    assert resource(saver, url)[1:3] == kept


def test_the_version_made_current_takes_the_resource_s_annotations(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-078 point 3: the version made current takes the resource's annotations, in the same transaction."""
    url = fetched(saver, site, run)
    made, *_ = resource(saver, url)
    note = waiting_elsewhere(saver, made, "正文第一段")
    run()
    assert anchored_on(saver, note) == (resource(saver, url)[2], "relocated")
