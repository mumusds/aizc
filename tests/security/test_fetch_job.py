"""The fetch job (ADR-050) against the live database and a local site the test controls (ADR-047's test endpoints):
a saved article's page is kept as one WARC resource record its resource points at; transient failures are retried
within three attempts, a 429 or 503's Retry-After honoured; other failures, and the last transient one, block the job
and leave the item and the resource needing action (FETCH_BLOCKED); a cancel while the page is fetched stops the job,
rolls back its late write, and takes back what only this save made when the caller may delete."""

import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import pytest
import test_fetch
from conftest import Account, Contract, LiveDatabase, browser, sign_in
from fastapi import FastAPI
from sqlalchemy import Engine
from test_cancel_retry_api import cancel, issue
from test_fetch import Site, reply
from test_ingestions_api import Saver

from app import fetching, jobs, pipeline, storage, worker
from app.config import AppConfig, RecordingEndpoint
from app.db import create_db_engine

sites, dns = test_fetch.sites, test_fetch.dns  # fixtures
PAGE = "<html><head><title>页</title></head><body><p>正文</p></body></html>".encode()
HTML = ("Content-Type", "text/html; charset=utf-8")


@pytest.fixture
def saver(live_app: FastAPI, live_db: LiveDatabase, make_account: Callable[..., Account], contract: Contract) -> Saver:
    account = make_account()
    page = browser(live_app)
    return Saver(page, sign_in(page, account), account, live_db, contract)


@pytest.fixture
def engine(live_db: LiveDatabase) -> Iterator[Engine]:
    made = create_db_engine(live_db.app_url, pool_size=2)
    yield made
    made.dispose()


@pytest.fixture
def site(sites: Callable[..., Site], dns: dict[str, list[list[str]]]) -> Site:
    made = sites()
    dns["pages.test"] = [["127.0.0.1"]]
    return made


@pytest.fixture
def config(live_config: AppConfig, tmp_path: Path, site: Site) -> AppConfig:
    root = tmp_path / "objects"
    root.mkdir(mode=0o700)
    listed = (RecordingEndpoint(ip="127.0.0.1", port=site.port),)  # type: ignore[arg-type]
    return live_config.model_copy(update={"object_store_path": root, "fetch_test_allow": listed})


@pytest.fixture
def run(engine: Engine, config: AppConfig) -> Callable[..., None]:
    """Runs the save jobs, then the fetch jobs, until none is left to take now (`fetches`: the fetch handler's turns
    at most)."""
    handlers = {pipeline.FETCH: fetching.handler(config, engine)}

    def go(fetches: int = 10) -> None:
        while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
            pass
        for _ in range(fetches):
            if not worker.cycle(engine, handlers, timedelta(seconds=30)):
                break

    return go


def link(site: Site, path: str) -> str:
    return f"http://pages.test:{site.port}{path}"


def fetch_jobs(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's fetch jobs: state, attempt, error code, payload, item, and the wait from its last change to
    its next run."""
    return saver.rows(
        """SELECT state, attempt, error_code, payload, item_id, next_run_at - updated_at FROM jobs
           WHERE workspace_id = %s AND type = 'fetch' ORDER BY created_at""",
        saver.account.workspace_id,
    )


def due_now(saver: Saver) -> None:
    """The workspace's waiting fetch jobs made due at once (the test does not wait out their backoff)."""
    with saver.db.admin() as su:
        su.execute(
            "UPDATE jobs SET next_run_at = now() WHERE workspace_id = %s AND type = 'fetch' AND state = 'retry_wait'",
            (saver.account.workspace_id,),
        )


def resource_of(saver: Saver, url: str) -> tuple[Any, ...]:
    (row,) = saver.rows(
        """SELECT id, processing_state, source_artifact_id, library_state, deleted_at FROM resources
           WHERE workspace_id = %s AND original_url = %s""",
        saver.account.workspace_id,
        url,
    )
    return row


def fetch_count(saver: Saver) -> int:
    rows = saver.rows(
        "SELECT value FROM usage_counters WHERE workspace_id = %s AND metric = 'fetch_requests'",
        saver.account.workspace_id,
    )
    return int(rows[0][0]) if rows else 0


def record_of(saver: Saver, config: AppConfig, artifact: Any) -> tuple[str, dict[str, str], bytes]:
    """The stored original: its media type, the WARC record's fields, and its block."""
    ((media,),) = saver.rows("SELECT media_type FROM artifacts WHERE id = %s", artifact)
    engine = create_db_engine(saver.db.app_url, pool_size=1)
    try:
        with engine.begin() as conn:
            fetching._scope(conn, saver.account.workspace_id)
            _, data = storage.read(conn, config, saver.account.workspace_id, artifact)
    finally:
        engine.dispose()
    head, _, rest = data.partition(b"\r\n\r\n")
    version, *lines = head.decode("ascii").split("\r\n")
    assert version == "WARC/1.1"
    fields = dict(line.split(": ", 1) for line in lines)
    assert len(fields) == len(lines)  # each field once
    length = int(fields["Content-Length"])
    assert rest[length:] == b"\r\n\r\n"  # the record ends with two CRLFs after its block
    return media, fields, rest[:length]


def test_an_article_s_page_is_kept_as_a_warc_record_its_resource_points_at(
    saver: Saver, site: Site, run: Callable[..., None], config: AppConfig
) -> None:
    site.routes["/post"] = reply(301, b"", ("Location", "/final?x=1"))
    site.routes["/final?x=1"] = reply(200, PAGE, HTML)
    url = link(site, "/post")
    receipt = saver.save(f"读这篇 {url}")
    run(fetches=0)  # the save's job only
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [item["status"] for item in status["items"]]) == ("processing", ["processing"])
    ((state, attempt, code, payload, item, _),) = fetch_jobs(saver)
    resource, processing, artifact, _, _ = resource_of(saver, url)
    assert (state, attempt, code, processing, artifact) == ("queued", 0, None, "partial", None)
    assert payload == {"resource_id": str(resource), "item_id": str(item)}
    assert str(item) == status["items"][0]["id"]
    assert site.requests == []

    before = datetime.now(UTC).replace(microsecond=0)
    run()
    after = datetime.now(UTC)
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [(i["status"], i["warnings"]) for i in status["items"]]) == (
        "completed",
        [("succeeded", [])],
    )
    _, processing, artifact, library, _ = resource_of(saver, url)
    assert (processing, library) == ("partial", "saved")  # its body version is T007's
    media, fields, block = record_of(saver, config, artifact)
    assert media == "application/warc"
    assert block == PAGE
    assert fields["WARC-Type"] == "resource"
    assert fields["WARC-Target-URI"] == link(site, "/final?x=1")  # where the body came from, after the redirect
    assert fields["Content-Type"] == "text/html; charset=utf-8"
    assert fields["Content-Length"] == str(len(PAGE))
    assert fields["WARC-Record-ID"].startswith("<urn:uuid:") and fields["WARC-Record-ID"].endswith(">")
    uuid.UUID(fields["WARC-Record-ID"][len("<urn:uuid:") : -1])
    assert set(fields) == {
        "WARC-Type",
        "WARC-Record-ID",
        "WARC-Date",
        "WARC-Target-URI",
        "Content-Type",
        "Content-Length",
    }
    taken = datetime.strptime(fields["WARC-Date"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    assert before <= taken <= after
    assert [(path, headers["accept"]) for _, path, headers in site.requests] == [
        ("/post", fetching.ACCEPT),
        ("/final?x=1", fetching.ACCEPT),
    ]
    assert fetch_jobs(saver)[0][:3] == ("succeeded", 1, None)
    assert fetch_count(saver) == 1


def test_only_a_newly_made_article_is_fetched_and_once(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    saver.save(f"{url} https://github.com/acme/tool https://example.org/ https://www.youtube.com/watch?v=abc")
    saver.save("只是一段文字，没有链接")
    saver.save(url, hints={"type_hint": "website"})  # the same link: merged into the article already there
    run(fetches=0)
    jobs_now = fetch_jobs(saver)
    assert len(jobs_now) == 1
    resource, *_ = resource_of(saver, url)
    assert jobs_now[0][3]["resource_id"] == str(resource)
    run()
    assert len(site.requests) == 1
    # the job's dedupe key: stage, item, the link's hash, pipeline version
    ((key,),) = saver.rows(
        "SELECT dedupe_key FROM jobs WHERE workspace_id = %s AND type = 'fetch'", saver.account.workspace_id
    )
    assert key == pipeline.fetch_key(jobs_now[0][4], url)


@pytest.mark.parametrize(
    ("answer", "code", "wait"),
    [
        (reply(503), "http_503", 30),
        (reply(500), "http_500", 30),
        (reply(408), "http_408", 30),
        (reply(429, b"", ("Retry-After", "120")), "http_429", 120),
        (reply(503, b"", ("Retry-After", "7200")), "http_503", 3600),  # at most an hour
        (reply(503, b"", ("Retry-After", "5")), "http_503", 30),  # never sooner than the backoff
        (reply(503, b"", ("Retry-After", "1"), ("Retry-After", "600")), "http_503", 30),  # two: neither is taken
        (reply(503, b"", ("Retry-After", "soon")), "http_503", 30),
        (b"HTTP/1.1 200 X\r\nContent-Length: 9\r\nConnection: close\r\n\r\ncut", "incomplete_reply", 30),
    ],
)
def test_a_transient_failure_is_retried_after_its_wait(
    saver: Saver, site: Site, run: Callable[..., None], answer: bytes, code: str, wait: int
) -> None:
    site.routes["/a"] = answer
    url = link(site, "/a")
    receipt = saver.save(url)
    run(fetches=1)
    ((state, attempt, error, _, _, waited),) = fetch_jobs(saver)
    assert (state, attempt, error) == ("retry_wait", 1, code)
    assert abs(waited - timedelta(seconds=wait)) < timedelta(seconds=1)  # two clock readings in one statement
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], status["items"][0]["status"]) == ("processing", "processing")
    assert resource_of(saver, url)[1:3] == ("partial", None)


def test_a_retry_after_date_is_waited_for(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    when = datetime.now(UTC) + timedelta(minutes=10)
    site.routes["/a"] = reply(503, b"", ("Retry-After", format_datetime(when, usegmt=True)))
    saver.save(link(site, "/a"))
    run(fetches=1)
    ((state, _, _, _, _, waited),) = fetch_jobs(saver)
    assert state == "retry_wait"
    assert timedelta(minutes=9) < waited <= timedelta(minutes=10)


def test_the_third_transient_failure_blocks_the_job(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    site.routes["/a"] = reply(503)
    url = link(site, "/a")
    receipt = saver.save(url)
    run(fetches=1)
    for _ in range(2):
        due_now(saver)
        run(fetches=1)
    ((state, attempt, error, _, _, _),) = fetch_jobs(saver)
    assert (state, attempt, error) == ("blocked", 3, "http_503")
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], status["items"][0]["status"], status["items"][0]["warnings"]) == (
        "partial",
        "needs_action",
        ["FETCH_BLOCKED"],
    )
    assert resource_of(saver, url)[1:3] == ("needs_action", None)
    assert len(site.requests) == 3
    assert fetch_count(saver) == 3  # each attempt counted


@pytest.mark.parametrize(
    ("path", "answer", "code"),
    [
        ("/a", reply(404), "http_404"),
        ("/a", reply(403), "http_403"),
        ("/a", reply(401), "http_401"),
        ("/a", reply(410), "http_410"),
        ("/a", reply(200, b"ok", ("Content-Length", "2"), ("Transfer-Encoding", "chunked")), "bad_framing"),
        ("/a", reply(200, b"x", ("Content-Encoding", "br")), "unsupported_encoding"),
        ("/a", reply(302, b"", ("Location", "http://127.0.0.2/elsewhere")), "address_not_allowed"),
    ],
)
def test_any_other_failure_blocks_the_job_at_once_and_the_link_stays(
    saver: Saver, site: Site, run: Callable[..., None], path: str, answer: bytes, code: str
) -> None:
    site.routes[path] = answer
    url = link(site, path)
    receipt = saver.save(url)
    run()
    ((state, attempt, error, _, _, _),) = fetch_jobs(saver)
    assert (state, attempt, error) == ("blocked", 1, code)
    status = saver.status(receipt["ingestion_id"])
    item = status["items"][0]
    assert (status["status"], item["status"], item["warnings"], item["resource_type"]) == (
        "partial",
        "needs_action",
        ["FETCH_BLOCKED"],
        "article",
    )
    resource, processing, artifact, library, _ = resource_of(saver, url)
    assert (processing, artifact, library) == ("needs_action", None, "saved")
    assert saver.rows("SELECT count(*) FROM artifacts WHERE workspace_id = %s", saver.account.workspace_id) == [(0,)]
    assert saver.rows("SELECT raw_input FROM resource_sources WHERE resource_id = %s", resource) == [(url,)]


def test_an_address_the_fetcher_refuses_is_blocked_without_a_request(
    saver: Saver, site: Site, run: Callable[..., None], dns: dict[str, list[list[str]]]
) -> None:
    dns["elsewhere.test"] = [["127.0.0.2"]]  # loopback, not listed
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = f"http://elsewhere.test:{site.port}/a"
    receipt = saver.save(url)
    run()
    assert fetch_jobs(saver)[0][:3] == ("blocked", 1, "address_not_allowed")
    assert saver.status(receipt["ingestion_id"])["items"][0]["status"] == "needs_action"
    assert site.requests == []


def test_one_item_kept_and_one_blocked_leave_the_save_partial(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    site.routes["/good"] = reply(200, PAGE, HTML)
    site.routes["/gone"] = reply(410)
    receipt = saver.save(f"{link(site, '/good')} {link(site, '/gone')}")
    run()
    status = saver.status(receipt["ingestion_id"])
    assert status["status"] == "partial"
    assert [(item["status"], item["warnings"]) for item in status["items"]] == [
        ("succeeded", []),
        ("needs_action", ["FETCH_BLOCKED"]),
    ]


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s",
        "UPDATE resources SET type = 'website', subtype = 'bookmark' WHERE id = %s",
    ],
)
def test_a_resource_deleted_or_no_longer_an_article_is_not_fetched(
    saver: Saver, site: Site, run: Callable[..., None], change: str
) -> None:
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    run(fetches=0)
    resource, *_ = resource_of(saver, url)
    with saver.db.admin() as su:
        su.execute(change, (resource,))
    run()
    assert site.requests == []
    assert fetch_count(saver) == 0
    assert fetch_jobs(saver)[0][:3] == ("succeeded", 1, None)
    assert saver.status(receipt["ingestion_id"])["items"][0]["status"] == "succeeded"
    assert resource_of(saver, url)[2] is None


def test_a_failed_write_back_ends_in_fetch_blocked_once_attempts_are_spent(
    saver: Saver, site: Site, engine: Engine, config: AppConfig
) -> None:
    """The store cannot be written (no object store configured): each attempt's write-back raises, and the job's
    failure for good leaves the item and the resource needing action, as a blocked fetch does."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
        pass
    unstored = {pipeline.FETCH: fetching.handler(config.model_copy(update={"object_store_path": None}), engine)}
    for _ in range(3):
        assert worker.cycle(engine, unstored, timedelta(seconds=30))
        due_now(saver)
    assert fetch_jobs(saver)[0][:3] == ("failed", 3, worker.HANDLER_ERROR)
    item = saver.status(receipt["ingestion_id"])["items"][0]
    assert (item["status"], item["warnings"]) == ("needs_action", ["FETCH_BLOCKED"])
    assert resource_of(saver, url)[1:3] == ("needs_action", None)


def cancel_while_fetching(saver: Saver, site: Site, url: str) -> str:
    """A save of a page the site has; gives its ingestion (the test cancels it while its page is fetched)."""
    site.routes[url.removeprefix(f"http://pages.test:{site.port}")] = reply(200, PAGE, HTML)
    return str(saver.save(url)["ingestion_id"])


def test_a_cancel_while_the_page_is_fetched_takes_back_what_only_this_save_made(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    url = link(site, "/a")
    ingestion = cancel_while_fetching(saver, site, url)
    run(fetches=0)
    response = cancel(saver, ingestion)
    assert response.status_code == 200, response.text
    run()
    assert site.requests == []  # the job was cancelled before it ran
    assert fetch_jobs(saver)[0][0] == "cancelled"
    status = saver.status(ingestion)
    assert (status["status"], status["items"][0]["status"]) == ("cancelled", "cancelled")
    _, _, artifact, library, deleted = resource_of(saver, url)
    assert (artifact, library) == (None, "deleted") and deleted is not None  # in the trash, to be restored


def test_a_cancel_by_a_caller_that_may_only_save_leaves_what_was_made(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    url = link(site, "/a")
    ingestion = cancel_while_fetching(saver, site, url)
    run(fetches=0)
    response = cancel(saver, ingestion, issue(saver, ["ingest:write"])[1])
    assert response.status_code == 200, response.text
    assert saver.status(ingestion)["items"][0]["status"] == "cancelled"
    assert resource_of(saver, url)[3:] == ("saved", None)


@pytest.mark.parametrize("other_hand", ["another save", "a user's change", "an annotation"])
def test_a_cancel_leaves_a_resource_someone_else_has_a_hand_in(
    saver: Saver, site: Site, run: Callable[..., None], other_hand: str
) -> None:
    url = link(site, "/a")
    ingestion = cancel_while_fetching(saver, site, url)
    run(fetches=0)
    resource, *_ = resource_of(saver, url)
    if other_hand == "another save":
        saver.save(url)  # merged into it: a second source
        run(fetches=0)
    elif other_hand == "a user's change":
        with saver.db.admin() as su:
            su.execute("UPDATE resources SET user_revision = user_revision + 1 WHERE id = %s", (resource,))
    else:
        with saver.db.admin() as su:
            made = su.execute(
                """INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                                parser_version, pipeline_version, status, author_kind)
                   VALUES (%s, %s, '{}', repeat('0', 64), repeat('0', 64), 'test', 'test', 'validated', 'parser')
                   RETURNING id""",
                (saver.account.workspace_id, resource),
            ).fetchone()
            assert made is not None
            version = made[0]
            su.execute(
                """INSERT INTO annotations(workspace_id, resource_id, version_id, block_id, quote)
                   VALUES (%s, %s, %s, 'b1', '正文')""",
                (saver.account.workspace_id, resource, version),
            )
    assert cancel(saver, ingestion).status_code == 200
    assert resource_of(saver, url)[3:] == ("saved", None)


def test_a_fetch_that_ends_after_a_cancel_writes_nothing(
    saver: Saver, site: Site, engine: Engine, config: AppConfig
) -> None:
    url = link(site, "/a")
    ingestion = cancel_while_fetching(saver, site, url)
    while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
        pass
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None
    outcome = fetching.run(engine, config, claimed, threading.Event())
    assert isinstance(outcome, worker.Done) and outcome.write is not None
    assert len(site.requests) == 1  # the page was had
    assert cancel(saver, ingestion).status_code == 200  # before its result is written back
    with pytest.raises(jobs.LeaseLost):
        jobs.complete(engine, claimed, outcome.write)
    _, processing, artifact, library, _ = resource_of(saver, url)
    assert (processing, artifact, library) == ("partial", None, "deleted")
    assert saver.rows("SELECT count(*) FROM artifacts WHERE workspace_id = %s", saver.account.workspace_id) == [(0,)]
    assert saver.status(ingestion)["items"][0]["status"] == "cancelled"
