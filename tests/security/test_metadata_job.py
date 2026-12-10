"""The metadata job (ADR-081 point 1) against the live database, the parsing child and a local site the test controls:
a website saved from a link has its page read for its title, description and language, and is then ready; nothing is
kept (no original, no version); the link fetched is the one its save was written with; each attempt counts as a fetch
request; what cannot be read leaves the title the link, and the resource ready all the same; the save's receipt does
not wait for it."""

import hashlib
import threading
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import Engine
from test_fetch import Site, reply
from test_fetch_job import (
    ACCEPT,
    HTML,
    alone,
    config,
    dns,
    engine,
    even,
    fetch_count,
    link,
    saver,
    site,
    sites,
)
from test_ingestions_api import Saver

from app import extracting, jobs, metadata, pipeline, worker
from app.config import AppConfig
from app.content import sandbox

__all__ = ["alone", "config", "dns", "engine", "even", "saver", "site", "sites"]  # fixtures
HEAD = "<title>站点的标题</title><meta name='description' content=' 一个\n站点 '>"
PAGE = f"<html lang='en'><head>{HEAD}</head><body><p>短</p></body></html>".encode()
LINK_ONLY: dict[str, Any] = {"options": {"fetch_content": False}}


@pytest.fixture
def run(engine: Engine, config: AppConfig) -> Callable[..., None]:
    """Runs the save jobs, then the metadata jobs (`reads`: the metadata handler's turns at most)."""
    reads = {pipeline.METADATA: metadata.handler(config, engine)}

    def go(turns: int = 10) -> None:
        while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
            pass
        for _ in range(turns):
            if not worker.cycle(engine, reads, timedelta(seconds=30)):
                break

    return go


def jobs_of(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's metadata jobs: state, attempt, error code, payload, save, item, dedupe key."""
    return saver.rows(
        """SELECT state, attempt, error_code, payload, ingestion_id, item_id, dedupe_key FROM jobs
           WHERE workspace_id = %s AND type = 'metadata' ORDER BY created_at""",
        saver.account.workspace_id,
    )


def resource(saver: Saver, url: str) -> tuple[Any, ...]:
    """id, type, subtype, processing state, revision, title, description, language, original, current version."""
    (row,) = saver.rows(
        """SELECT id, type, subtype, processing_state, revision, title, page_description, content_language,
                  source_artifact_id, current_version_id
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
        "UPDATE jobs SET next_run_at = now() WHERE workspace_id = %s AND type = 'metadata' AND state = 'retry_wait'",
        saver.account.workspace_id,
    )


def nothing_kept(saver: Saver) -> None:
    ws = saver.account.workspace_id
    assert saver.rows("SELECT count(*) FROM artifacts WHERE workspace_id = %s", ws) == [(0,)]
    assert saver.rows("SELECT count(*) FROM content_versions WHERE workspace_id = %s", ws) == [(0,)]


def unread(saver: Saver, url: str, revision: int) -> None:
    """Ready all the same, its revision one more, its title still the link, no description, nothing kept."""
    assert resource(saver, url)[3:8] == ("ready", revision + 1, url, None, None)
    nothing_kept(saver)


@pytest.mark.parametrize(("path", "fields"), [("/", {}), ("/a", LINK_ONLY)], ids=["a site's root", "link only"])
def test_a_website_s_page_gives_it_its_title_description_and_language_and_nothing_is_kept(
    saver: Saver, site: Site, run: Callable[..., None], path: str, fields: dict[str, Any]
) -> None:
    site.routes[path] = reply(200, PAGE, HTML)
    url = link(site, path)
    receipt = saver.save(url, **fields)
    run(turns=0)
    made, kind, subtype, state, revision, *rest = resource(saver, url)
    assert (kind, subtype, state, rest[:3]) == ("website", "bookmark", "partial", [url, None, None])
    assert saver.status(receipt["ingestion_id"])["status"] == "completed"  # the receipt does not wait for it
    digest = hashlib.sha256(url.encode()).hexdigest()
    assert jobs_of(saver) == [("queued", 0, None, {"resource_id": str(made)}, None, None, f"metadata:{made}:{digest}")]
    run()
    assert jobs_of(saver)[0][:3] == ("succeeded", 1, None)
    assert resource(saver, url)[3:] == ("ready", revision + 1, "站点的标题", "一个 站点", "en", None, None)
    nothing_kept(saver)
    assert [(method, sent, headers["accept"]) for method, sent, headers in site.requests] == [("GET", path, ACCEPT)]
    assert fetch_count(saver) == 1
    assert saver.status(receipt["ingestion_id"])["status"] == "completed"


def test_only_a_website_made_from_a_link_is_read(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    saver.save(link(site, "/a"))  # an article: its page is fetched and kept instead (ADR-050)
    saver.save(link(site, "/n"), hints={"type_hint": "note"})
    saver.save("https://github.com/o/r")
    saver.save("一段没有链接的话")
    run()
    kinds = saver.rows("SELECT type FROM resources WHERE workspace_id = %s ORDER BY type", saver.account.workspace_id)
    assert (kinds, jobs_of(saver)) == ([("article",), ("note",), ("note",), ("project",)], [])


def test_a_second_save_of_the_link_queues_no_second_read(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    site.routes["/"] = reply(200, PAGE, HTML)
    url = link(site, "/")
    saver.save(url)
    run()
    saver.save(url)
    run()
    assert [job[:3] for job in jobs_of(saver)] == [("succeeded", 1, None)]
    assert len(site.requests) == 1


def test_the_link_fetched_is_the_earliest_item_s_as_written_then_its_original_link(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """The earliest item's link as written (ADR-047 point 2), a later save's after it is gone; with no item left, the
    resource's original link. The title is the page's only when the link fetched is the one the save titled it by."""
    for path in ("/first", "/second", "/a"):
        site.routes[path] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    saver.save(url, **LINK_ONLY)
    saver.save(url, **LINK_ONLY)  # the same link: the website there gets the save, no job of its own
    run(turns=0)
    items = saver.rows(
        """SELECT i.id FROM ingestion_items i JOIN ingestions g ON g.id = i.ingestion_id
           WHERE g.workspace_id = %s ORDER BY i.created_at""",
        saver.account.workspace_id,
    )
    assert len(items) == 2
    for (item,), path in zip(items, ("/first", "/second"), strict=True):
        admin(saver, "UPDATE ingestion_items SET input_url = %s WHERE id = %s", link(site, path), item)
    ((job,),) = saver.rows(
        "SELECT id FROM jobs WHERE workspace_id = %s AND type = 'metadata'", saver.account.workspace_id
    )
    fetched = []
    for gone in items:
        run()
        fetched.append(site.requests[-1][1])
        assert resource(saver, url)[5] == url  # the title the save gave it was not this link: it stays
        admin(saver, "DELETE FROM ingestion_items WHERE id = %s", gone[0])
        admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE id = %s", job)  # run again
    run()
    assert [*fetched, site.requests[-1][1]] == ["/first", "/second", "/a"]
    assert resource(saver, url)[5] == "站点的标题"


def test_a_resource_changed_while_its_page_was_fetched_is_not_made_ready_by_the_failure(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """The job fails for good (a 404); the resource is no longer a website by then (its type changed meanwhile), and
    what the failure writes is a website's only."""
    url = link(site, "/a")
    saver.save(url, **LINK_ONLY)
    run(turns=0)
    made = resource(saver, url)[0]

    def changed(out: Any) -> None:
        admin(saver, "UPDATE resources SET type = 'article', subtype = NULL WHERE id = %s", made)
        out.write(reply(404))

    site.routes["/a"] = changed
    before = resource(saver, url)
    run()
    assert jobs_of(saver)[0][:3] == ("failed", 1, "http_404")
    assert resource(saver, url)[1:] == ("article", None, *before[3:])


def test_a_title_that_is_no_longer_the_link_is_kept_and_a_page_without_one_leaves_it(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    site.routes["/a"] = reply(200, PAGE, HTML)
    site.routes["/b"] = reply(200, b"<html><head><meta property='og:description' content='og'></head></html>", HTML)
    first, second = link(site, "/a"), link(site, "/b")
    saver.save(first, **LINK_ONLY)
    saver.save(second, **LINK_ONLY)
    run(turns=0)
    admin(saver, "UPDATE resources SET title = '我起的名字' WHERE id = %s", resource(saver, first)[0])
    run()
    assert [resource(saver, url)[3:7:2] + resource(saver, url)[6:7] for url in (first, second)] == [
        ("ready", "我起的名字", "一个 站点"),
        ("ready", second, "og"),
    ]


@pytest.mark.parametrize(
    ("answer", "content_type"),
    [(b"plain", "text/plain"), (b"%PDF-1.7", "application/pdf"), (b"\0" * 1024, "Video/MP4; codecs=avc1")],
    ids=["text", "a PDF", "a video"],
)
def test_a_reply_that_is_not_html_is_not_read(
    saver: Saver, site: Site, run: Callable[..., None], answer: bytes, content_type: str
) -> None:
    site.routes["/a"] = reply(200, answer, ("Content-Type", content_type))
    url = link(site, "/a")
    saver.save(url, **LINK_ONLY)
    run(turns=0)
    revision = resource(saver, url)[4]
    run()
    assert jobs_of(saver)[0][:3] == ("succeeded", 1, None)
    unread(saver, url, revision)


def test_a_transient_failure_is_retried_and_the_third_fails_the_job_ready_all_the_same(
    saver: Saver, site: Site, run: Callable[..., None], even: None
) -> None:
    site.routes["/a"] = reply(503, b"", ("Retry-After", "120"))
    url = link(site, "/a")
    saver.save(url, **LINK_ONLY)
    run(turns=0)
    revision = resource(saver, url)[4]
    run(turns=1)
    ((state, attempt, code, *_),) = jobs_of(saver)
    assert (state, attempt, code, resource(saver, url)[3]) == ("retry_wait", 1, "http_503", "partial")
    (waited,) = saver.rows(
        "SELECT next_run_at - updated_at FROM jobs WHERE workspace_id = %s AND type = 'metadata'",
        saver.account.workspace_id,
    )
    assert abs(waited[0] - timedelta(seconds=120)) < timedelta(seconds=1)  # Retry-After, as the fetch job honours it
    for _ in range(2):
        due_now(saver)
        run(turns=1)
    assert jobs_of(saver)[0][:3] == ("failed", 3, "http_503")
    unread(saver, url, revision)
    assert (len(site.requests), fetch_count(saver)) == (3, 3)  # each attempt counted


@pytest.mark.parametrize(
    ("answer", "code"),
    [(reply(404), "http_404"), (reply(302, b"", ("Location", "http://127.0.0.2/elsewhere")), "address_not_allowed")],
    ids=["not found", "redirected where it may not go"],
)
def test_any_other_failure_fails_the_job_at_once(
    saver: Saver, site: Site, run: Callable[..., None], answer: bytes, code: str
) -> None:
    site.routes["/a"] = answer
    url = link(site, "/a")
    saver.save(url, **LINK_ONLY)
    run(turns=0)
    revision = resource(saver, url)[4]
    run()
    assert jobs_of(saver)[0][:3] == ("failed", 1, code)
    unread(saver, url, revision)


def test_an_address_the_fetcher_refuses_fails_the_job_without_a_request(
    saver: Saver, site: Site, run: Callable[..., None], dns: dict[str, list[list[str]]]
) -> None:
    dns["elsewhere.test"] = [["127.0.0.2"]]  # loopback, not listed
    url = f"http://elsewhere.test:{site.port}/"
    saver.save(url)
    run(turns=0)
    revision = resource(saver, url)[4]
    run()
    assert jobs_of(saver)[0][:3] == ("failed", 1, "address_not_allowed")
    unread(saver, url, revision)
    assert (site.requests, fetch_count(saver)) == ([], 1)


@pytest.mark.parametrize(
    ("failure", "states"),
    [("PARSER_TIMEOUT", ("retry_wait", "partial")), ("PARSER_CRASHED", ("failed", "ready"))],
    ids=["out of time", "crashed"],
)
def test_a_child_that_cannot_read_the_page_is_retried_or_fails_the_job(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
    states: tuple[str, str],
) -> None:
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    saver.save(url, **LINK_ONLY)
    run(turns=0)

    def failed(entry: str, data: bytes, wall_s: float) -> Any:
        assert (entry, wall_s) == ("extract", extracting.WALL_S)
        raise sandbox.Failed(failure)

    monkeypatch.setattr(sandbox, "run", failed)
    run(turns=1)
    assert (jobs_of(saver)[0][0], resource(saver, url)[3]) == states


@pytest.mark.parametrize(
    "spoil",
    [
        lambda found: found.pop("description"),
        lambda found: found.update(description="简" * (extracting.DESCRIPTION_MAX + 1)),
        lambda found: found["blocks"][0].update(content_hash="0" * 64),
    ],
    ids=["no description", "description too long", "not a document"],
)
def test_an_answer_that_is_not_the_entry_s_fails_the_job(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    spoil: Callable[[dict[str, Any]], Any],
) -> None:
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    saver.save(url, **LINK_ONLY)
    run(turns=0)
    revision = resource(saver, url)[4]
    real = sandbox.run

    def spoiled(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        spoil(found)
        return found

    monkeypatch.setattr(sandbox, "run", spoiled)
    run()
    assert jobs_of(saver)[0][0] == "failed"
    unread(saver, url, revision)


@pytest.mark.parametrize(
    "changes",
    [
        ["UPDATE resources SET type = 'article', subtype = NULL WHERE id = %s"],
        ["UPDATE ingestion_items SET resource_id = NULL WHERE resource_id = %s", "DELETE FROM resources WHERE id = %s"],
    ],
    ids=["no longer a website", "gone"],
)
def test_a_resource_that_is_no_longer_a_website_is_not_fetched(
    saver: Saver, site: Site, run: Callable[..., None], changes: list[str]
) -> None:
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    saver.save(url, **LINK_ONLY)
    run(turns=0)
    made = resource(saver, url)[0]
    for change in changes:
        admin(saver, change, made)
    run()
    assert jobs_of(saver)[0][:3] == ("succeeded", 1, None)
    assert (site.requests, fetch_count(saver)) == ([], 0)


def test_a_resource_changed_while_its_page_was_read_is_left_as_it_is(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    saver.save(url, **LINK_ONLY)
    run(turns=0)
    made = resource(saver, url)[0]
    real = sandbox.run

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        admin(saver, "UPDATE resources SET type = 'article', subtype = NULL WHERE id = %s", made)
        return real(entry, data, wall_s)

    monkeypatch.setattr(sandbox, "run", meanwhile)
    before = resource(saver, url)
    run()
    assert jobs_of(saver)[0][:3] == ("succeeded", 1, None)
    assert resource(saver, url)[3:] == before[3:]


def test_an_attempt_that_lost_its_lease_sends_nothing(
    saver: Saver, site: Site, engine: Engine, config: AppConfig, run: Callable[..., None]
) -> None:
    site.routes["/a"] = reply(200, PAGE, HTML)
    saver.save(link(site, "/a"), **LINK_ONLY)
    run(turns=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.METADATA])
    assert claimed is not None
    lost = threading.Event()
    lost.set()
    assert isinstance(metadata.run(engine, config, claimed, lost), worker.Drop)
    admin(saver, "UPDATE jobs SET lease_token = gen_random_uuid() WHERE id = %s", claimed.id)
    assert isinstance(metadata.run(engine, config, claimed, threading.Event()), worker.Drop)  # the lease is another's
    assert (site.requests, fetch_count(saver)) == ([], 0)
