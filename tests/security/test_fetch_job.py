"""The fetch job (ADR-050) against the live database and a local site the test controls (ADR-047's test endpoints):
a saved article's page is kept as one WARC resource record its resource points at; transient failures are retried
within three attempts, a 429 or 503's Retry-After honoured; other failures, and the last transient one, block the job
and leave the item and the resource needing action (FETCH_BLOCKED); a cancel while the page is fetched stops the job,
rolls back its late write, and takes back what only this save made when the caller may delete."""

import dataclasses
import hashlib
import http.client
import ipaddress
import socket
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import pytest
import test_fetch
from conftest import Account, Contract, LiveDatabase, browser, sign_in
from fastapi import FastAPI
from sqlalchemy import Engine, event
from test_cancel_retry_api import (
    PID,
    Background,
    behind,
    blockers,
    cancel,
    code,
    end,
    fail_for_good,
    issue,
    retry,
    waiting,
)
from test_fetch import Site, reply
from test_ingestions_api import Saver

from app import extracting, fetch, fetching, jobs, pipeline, storage, worker
from app.ai import egress, outbound, suggest
from app.config import AppConfig, RecordingEndpoint
from app.db import create_db_engine

sites = test_fetch.sites  # fixture
certificate = test_fetch.certificate  # fixture
# Body enough for an article once read (ADR-060: one with less is kept as a link).
PAGE = f"<html><head><title>页</title></head><body><p>{'正文' * 250}</p></body></html>".encode()
HTML = ("Content-Type", "text/html; charset=utf-8")
ACCEPT = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"  # ADR-050 point 2, as written there
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
FAR = datetime(datetime.now(UTC).year + 49, 1, 1, tzinfo=UTC)
RFC850_FAR = f"{WEEKDAYS[FAR.weekday()]}, 01-Jan-{FAR.year % 100:02d} 00:00:00 GMT"  # two digits, 49 years ahead


def admin_job(saver: Saver, job_id: Any, action: str) -> None:
    """An instance administrator's retry or cancel of a job (admin_job_action, in the database)."""
    with saver.db.admin() as su:
        su.execute("SELECT set_config('app.instance_admin', 'on', false)")
        su.execute("SELECT * FROM admin_job_action(%s, %s)", (job_id, action))


@pytest.fixture
def dns(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[list[str]]]:
    """Names to answers, as test_fetch.dns has them, but a name not listed is not found: nothing is looked up beyond
    the test (ADR-050 point 7). An address written as one is answered as it is."""
    table: dict[str, list[list[str]]] = {}
    real = socket.getaddrinfo

    def lookup(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        if host in table:
            answers = table[host]
            answer = answers.pop(0) if len(answers) > 1 else answers[0]
            return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, port)) for ip in answer]
        try:
            ipaddress.ip_address(str(host))
        except ValueError:
            raise socket.gaierror(socket.EAI_NONAME, f"{host} is no name of the test's") from None
        return real(host, port, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    return table


@pytest.fixture(autouse=True)
def alone(saver: Saver, monkeypatch: pytest.MonkeyPatch) -> None:
    """The worker cycles of a test take its own workspace's jobs only: a job another test left (a link to a real site
    among them) is never run here."""
    monkeypatch.setattr(worker, "_workspaces", lambda _engine: [uuid.UUID(str(saver.account.workspace_id))])


@pytest.fixture
def even(monkeypatch: pytest.MonkeyPatch) -> None:
    """A retry's wait not spread: its backoff alone, or Retry-After's when longer."""
    monkeypatch.setattr(fetching, "spread", lambda: 0.0)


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
    """Runs the save jobs, then the fetch jobs (`fetches`: the fetch handler's turns at most), then the extract jobs of
    the pages kept, which end their items (ADR-058), each until none is left to take now."""
    handlers = {pipeline.FETCH: fetching.handler(config, engine)}
    extracts = {extracting.EXTRACT: extracting.handler(config, engine)}

    def go(fetches: int = 10) -> None:
        while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
            pass
        for _ in range(fetches):
            if not worker.cycle(engine, handlers, timedelta(seconds=30)):
                break
        while worker.cycle(engine, extracts, timedelta(seconds=30)):
            pass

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
    assert (processing, library) == ("ready", "saved")  # its body version made from it after (ADR-058)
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
        ("/post", ACCEPT),
        ("/final?x=1", ACCEPT),
    ]
    assert fetch_jobs(saver)[0][:3] == ("succeeded", 1, None)
    assert fetch_count(saver) == 1


def test_a_charset_named_by_a_quoted_string_is_kept_quoted(
    saver: Saver, site: Site, run: Callable[..., None], config: AppConfig
) -> None:
    """A charset whose name is no token (a colon in it) is written as a quoted string, as the reply had it: the reader
    still has the encoding the body was sent in."""
    site.routes["/a"] = reply(200, PAGE, ("Content-Type", 'text/html; charset="ISO_8859-2:1987"'))
    saver.save(link(site, "/a"))
    run()
    ((artifact,),) = saver.rows(
        "SELECT source_artifact_id FROM resources WHERE workspace_id = %s", saver.account.workspace_id
    )
    assert record_of(saver, config, artifact)[1]["Content-Type"] == 'text/html; charset="iso_8859-2:1987"'


@pytest.mark.parametrize(
    ("charset", "written"),
    [
        ("utf-8", "text/html; charset=utf-8"),
        ("iso_8859-2:1987", 'text/html; charset="iso_8859-2:1987"'),
        ('a"b\\c d', 'text/html; charset="a\\"b\\\\c d"'),  # a quote and a backslash escaped, a space kept
        ("\u00fctf-8", "text/html"),  # not ASCII: left out (a record's fields are)
        ("utf\t8", "text/html"),  # a control character: left out
    ],
)
def test_the_record_s_charset_is_a_token_or_a_quoted_string(charset: str, written: str) -> None:
    page = fetch.Page("http://pages.test/a", 200, "text/html", charset, PAGE)
    head = fetching.warc_record(page, "http://pages.test/a", datetime.now(UTC)).partition(b"\r\n\r\n")[0]
    assert f"Content-Type: {written}".encode() in head.split(b"\r\n")


def test_the_record_names_the_uri_the_final_request_was_for(
    saver: Saver, site: Site, run: Callable[..., None], config: AppConfig
) -> None:
    """Brackets in a path and a query are escaped as the request line sends them; the fragment is never sent."""
    site.routes["/post"] = reply(302, b"", ("Location", "/part[1]?tag[]=x#top"))
    site.routes["/part%5B1%5D?tag%5B%5D=x"] = reply(200, PAGE, HTML)
    saver.save(link(site, "/post"))
    run()
    assert [path for _, path, _ in site.requests] == ["/post", "/part%5B1%5D?tag%5B%5D=x"]
    ((artifact,),) = saver.rows(
        "SELECT source_artifact_id FROM resources WHERE workspace_id = %s", saver.account.workspace_id
    )
    _, fields, _ = record_of(saver, config, artifact)
    assert fields["WARC-Target-URI"] == link(site, "/part%5B1%5D?tag%5B%5D=x")


def test_the_link_is_fetched_as_written_its_empty_query_kept(
    saver: Saver, site: Site, run: Callable[..., None], config: AppConfig
) -> None:
    """ADR-047 point 2: the fetcher is given the item's link as the user wrote it, not the resource's address, which
    is rewritten for browsers and drops a bare "?" (another page at many a site)."""
    site.routes["/page"] = reply(200, PAGE, HTML)
    site.routes["/page?"] = reply(200, b"<p>an empty query</p>", HTML)
    saver.save(link(site, "/page?#top"))
    run()
    assert [path for _, path, _ in site.requests] == ["/page?"]
    ((artifact,),) = saver.rows(
        "SELECT source_artifact_id FROM resources WHERE workspace_id = %s", saver.account.workspace_id
    )
    _, fields, block = record_of(saver, config, artifact)
    assert (block, fields["WARC-Target-URI"]) == (b"<p>an empty query</p>", link(site, "/page?"))


@pytest.mark.parametrize(
    ("written", "code"),
    [
        ("http://\uff11\uff12\uff17.\uff10.\uff10.\uff11:{port}/a", "obfuscated_address"),
        ("http://pages.test:{port}/a\\b", "bad_url"),
    ],
)
def test_a_link_written_in_a_form_the_fetcher_refuses_is_refused_as_written(
    saver: Saver, site: Site, run: Callable[..., None], written: str, code: str
) -> None:
    """The resource's address has it rewritten for browsers (full-width digits as ASCII ones, 127.0.0.1 here, which
    the test lets the fetcher reach; a backslash escaped): the link as written is refused, and nothing is sent."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    site.routes["/a%5Cb"] = reply(200, PAGE, HTML)
    receipt = saver.save(written.format(port=site.port))
    run()
    assert fetch_jobs(saver)[0][:3] == ("blocked", 1, code)
    item = saver.status(receipt["ingestion_id"])["items"][0]
    assert (item["status"], item["warnings"]) == ("needs_action", ["FETCH_BLOCKED"])
    assert site.requests == []


@pytest.mark.parametrize(
    ("url", "uri"),
    [
        ("http://[2001:db8::1]/a[1]?b=[2]#c", "http://[2001:db8::1]/a%5B1%5D?b=%5B2%5D"),
        ("https://Bücher.example:443/über", "https://xn--bcher-kva.example/%C3%BCber"),
        ("http://pages.test:8080/a b", "http://pages.test:8080/a%20b"),
    ],
)
def test_the_request_uri_is_the_one_sent(config: AppConfig, url: str, uri: str) -> None:
    """An IPv6 host keeps its brackets, a name is in ASCII, the scheme's own port is left out, another kept."""
    allowed = (RecordingEndpoint(ip="127.0.0.1", port=8080),)  # type: ignore[arg-type]
    listed = config.model_copy(update={"fetch_test_allow": allowed})
    assert fetch.request_uri(listed, url) == uri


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
    # the job's dedupe key: stage, item, the hash of the item's link as written, pipeline version (docs/09 section 3)
    ((key,),) = saver.rows(
        "SELECT dedupe_key FROM jobs WHERE workspace_id = %s AND type = 'fetch'", saver.account.workspace_id
    )
    assert key == f"fetch:{jobs_now[0][4]}:{hashlib.sha256(url.encode()).hexdigest()}:1"


@pytest.mark.parametrize(
    "fields",
    [
        {"options": {"archive_policy": "link_only"}},
        {"options": {"fetch_content": False}, "hints": {"type_hint": "article"}},
    ],
)
def test_a_save_that_keeps_the_link_only_fetches_nothing(
    saver: Saver, site: Site, run: Callable[..., None], fields: dict[str, Any]
) -> None:
    """The request asks for the address only (R039): no fetch job, no request, no original; the item is done."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    receipt = saver.save(url, **fields)
    run()
    assert fetch_jobs(saver) == []
    assert site.requests == []
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], status["items"][0]["status"], status["items"][0]["resource_type"]) == (
        "completed",
        "succeeded",
        "article",
    )
    assert resource_of(saver, url)[2] is None


@pytest.mark.parametrize(
    "url",
    ["https://www.youtube.com/watch?v=abc", "https://www.youtube.com/watch?v=abc#git@example.org:notes/tutorial"],
    ids=["as it is", "a git@ address in its fragment"],
)
def test_a_video_site_s_link_named_a_web_page_is_not_fetched(saver: Saver, run: Callable[..., None], url: str) -> None:
    """D09: a link url_kind.json reads as a video's page keeps its link only, though the request names it an article
    (the command bar's /网页 does), and whatever its fragment holds: no fetch job, nothing kept, the item done."""
    receipt = saver.save(url, hints={"type_hint": "article"})
    run()
    assert fetch_jobs(saver) == []
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], status["items"][0]["status"], status["items"][0]["resource_type"]) == (
        "completed",
        "succeeded",
        "article",
    )
    assert resource_of(saver, url)[2] is None


@pytest.mark.parametrize("path", ["/clip", "/to-clip", "/short"])
def test_a_link_whose_reply_is_a_video_keeps_its_link_only(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    """D09: a video is kept as its link, never downloaded. A final reply that is one, at the link or where it
    redirects, is not read: /clip's body never ends (a read of it would time out), /short's is whole (read, it would
    be kept); the item ends succeeded with no original."""
    released = threading.Event()

    def clip(out: Any) -> None:
        out.write(b"HTTP/1.1 200 OK\r\nContent-Type: video/mp4\r\nContent-Length: 1048576\r\n\r\n" + b"\0" * 1024)
        out.flush()
        released.wait(30)

    site.routes["/clip"] = clip
    site.routes["/to-clip"] = reply(302, b"", ("Location", "/clip"))
    site.routes["/short"] = reply(200, b"\0" * 1024, ("Content-Type", "Video/MP4; codecs=avc1"))
    monkeypatch.setattr(fetching, "TIMEOUT", 0.5)
    url = link(site, path)
    try:
        receipt = saver.save(url)
        run()
    finally:
        released.set()
    assert fetch_jobs(saver)[0][:3] == ("succeeded", 1, None)
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], status["items"][0]["status"], status["items"][0]["warnings"]) == (
        "completed",
        "succeeded",
        [],
    )
    assert resource_of(saver, url)[2] is None
    assert saver.rows("SELECT count(*) FROM artifacts WHERE workspace_id = %s", saver.account.workspace_id) == [(0,)]


@pytest.mark.parametrize(
    ("answer", "code", "wait"),
    [
        *((reply(status), f"http_{status}", 30) for status in (408, 425, 429, 500, 502, 503, 504)),
        (reply(429, b"", ("Retry-After", "120")), "http_429", 120),
        (reply(503, b"", ("Retry-After", "000000000000600")), "http_503", 600),  # leading zeros
        (reply(503, b"", ("Retry-After", "7200")), "http_503", 3600),  # at most an hour
        (reply(503, b"", ("Retry-After", "99999999999999999999")), "http_503", 3600),
        (reply(503, b"", ("Retry-After", "5")), "http_503", 30),  # never sooner than the backoff
        (reply(503, b"", ("Retry-After", "1"), ("Retry-After", "600")), "http_503", 30),  # two: neither is taken
        (reply(503, b"", ("Retry-After", "soon")), "http_503", 30),
        (reply(503, b"", ("Retry-After", RFC850_FAR)), "http_503", 3600),  # at most 50 years ahead: not past
        (reply(503, b"", ("Retry-After", "Fri, 31 Dec 9999 23:59:60 GMT")), "http_503", 3600),  # as far as can be
        (reply(503, b"", ("Retry-After", "Fri Dec 31 23:59:60 9999")), "http_503", 3600),
        (reply(503, b"", ("Retry-After", "01 Jan 2040 00:00:00 +0530")), "http_503", 30),  # a mail date: none
        (reply(500, b"", ("Retry-After", "600")), "http_500", 30),  # 429 and 503 only
        (b"HTTP/1.1 200 X\r\nContent-Length: 9\r\nConnection: close\r\n\r\ncut", "incomplete_reply", 30),
        (b"", "connection_failed", 30),  # closed with no reply
    ],
)
def test_a_transient_failure_is_retried_after_its_wait(
    saver: Saver, site: Site, run: Callable[..., None], even: None, answer: bytes, code: str, wait: int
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


@pytest.mark.parametrize("written", ["IMF-fixdate", "asctime"])
def test_a_retry_after_date_is_waited_for(
    saver: Saver, site: Site, run: Callable[..., None], even: None, written: str
) -> None:
    """An HTTP date in GMT, in its usual form or asctime's, which names no zone (RFC 9110 section 5.6.7)."""
    when = datetime.now(UTC) + timedelta(minutes=10)
    value = format_datetime(when, usegmt=True) if written == "IMF-fixdate" else when.strftime("%a %b %e %H:%M:%S %Y")
    site.routes["/a"] = reply(503, b"", ("Retry-After", value))
    saver.save(link(site, "/a"))
    run(fetches=1)
    ((state, _, _, _, _, waited),) = fetch_jobs(saver)
    assert state == "retry_wait"
    assert timedelta(minutes=9) < waited <= timedelta(minutes=10)


def test_a_slow_site_and_a_name_that_is_not_found_are_transient(
    saver: Saver, site: Site, run: Callable[..., None], even: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    released = threading.Event()

    def held(_out: Any) -> None:
        released.wait(30)  # no reply before the fetch gives up

    site.routes["/slow"] = held
    monkeypatch.setattr(fetching, "TIMEOUT", 0.5)
    try:
        saver.save(f"{link(site, '/slow')} http://nowhere.test/a")
        run()
    finally:
        released.set()
    assert sorted(row[:3] for row in fetch_jobs(saver)) == [
        ("retry_wait", 1, "timed_out"),
        ("retry_wait", 1, "unresolvable"),
    ]


@pytest.mark.parametrize(
    ("spread", "asked", "wait"),
    [(0.0, None, 30.0), (0.5, None, 37.5), (0.999, None, 44.985), (0.5, "40", 40.0), (0.999, "40", 44.985)],
)
def test_a_retry_s_wait_is_spread_over_half_its_backoff(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    spread: float,
    asked: str | None,
    wait: float,
) -> None:
    """docs/09 section 3: backoff and jitter. The backoff times 1 to 1.5, never shorter than Retry-After asks."""
    monkeypatch.setattr(fetching, "spread", lambda: spread)
    site.routes["/a"] = reply(503, b"", *([("Retry-After", asked)] if asked else []))
    saver.save(link(site, "/a"))
    run(fetches=1)
    ((_, _, _, _, _, waited),) = fetch_jobs(saver)
    assert abs(waited - timedelta(seconds=wait)) < timedelta(seconds=1)


def test_the_third_transient_failure_blocks_the_job(
    saver: Saver, site: Site, run: Callable[..., None], even: None
) -> None:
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
        ("/a", reply(200, b"", ("Content-Length", str(fetch.MAX_BODY + 1)), length=False), "too_large"),
        ("/a", reply(200, b"not gzip", ("Content-Encoding", "gzip")), "bad_encoding"),
        ("/a", reply(302, b""), "bad_redirect"),  # no Location
        ("/a", reply(302, b"", ("Location", "/a")), "too_many_redirects"),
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


def unlisted(sites: Callable[..., Site], dns: dict[str, list[list[str]]], site: Site) -> Site:
    """A site the fetcher must refuse for its address: at 127.0.0.2 (loopback, not on its test list) on the listed
    site's port (so the port is not what refuses it), named elsewhere.test, its page there; its own listener shows any
    request that reached it."""
    other = sites("127.0.0.2", site.port)
    dns["elsewhere.test"] = [["127.0.0.2"]]
    other.routes["/a"] = reply(200, PAGE, HTML)
    return other


def reached(other: Site) -> bool:
    """Whether a request sent to the site directly, not through the fetcher, is the one its listener records: the
    check that its `requests` staying empty means something."""
    connection = http.client.HTTPConnection(other.address, other.port, timeout=10)
    try:
        connection.request("GET", "/probe")
        connection.getresponse().read()
    finally:
        connection.close()
    return [path for _, path, _ in other.requests] == ["/probe"]


def test_a_certificate_the_system_does_not_trust_blocks_the_job_at_once(
    saver: Saver,
    sites: Callable[..., Site],
    dns: dict[str, list[list[str]]],
    engine: Engine,
    config: AppConfig,
    run: Callable[..., None],
    certificate: tuple[Path, Path],
) -> None:
    """A site whose certificate no root the system trusts signed (the test's own, self-signed) is no transient
    failure: the job is blocked at its first attempt, certificate_invalid, nothing asked of the site."""
    secure = sites(tls=certificate)
    dns["pages.test"] = [["127.0.0.1"]]
    listed = (*config.fetch_test_allow, RecordingEndpoint(ip="127.0.0.1", port=secure.port))  # type: ignore[arg-type]
    both = config.model_copy(update={"fetch_test_allow": listed})
    secure.routes["/a"] = reply(200, PAGE, HTML)
    receipt = saver.save(f"https://pages.test:{secure.port}/a")
    run(fetches=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None
    outcome = fetching.run(engine, both, claimed, threading.Event())  # trust: the system's roots
    assert isinstance(outcome, worker.Block)
    jobs.block(engine, claimed, outcome.code, outcome.write)
    assert fetch_jobs(saver)[0][:3] == ("blocked", 1, "certificate_invalid")
    item = saver.status(receipt["ingestion_id"])["items"][0]
    assert (item["status"], item["warnings"]) == ("needs_action", ["FETCH_BLOCKED"])
    assert secure.requests == []


def test_an_address_the_fetcher_refuses_is_blocked_without_a_request(
    saver: Saver, site: Site, run: Callable[..., None], sites: Callable[..., Site], dns: dict[str, list[list[str]]]
) -> None:
    other = unlisted(sites, dns, site)
    receipt = saver.save(other.url("/a", host="elsewhere.test"))
    run()
    assert fetch_jobs(saver)[0][:3] == ("blocked", 1, "address_not_allowed")
    assert saver.status(receipt["ingestion_id"])["items"][0]["status"] == "needs_action"
    assert other.requests == [] and site.requests == []
    assert reached(other)  # its listener would have shown a request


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


def test_a_resource_with_an_original_already_is_not_fetched(
    saver: Saver, site: Site, run: Callable[..., None], config: AppConfig
) -> None:
    site.routes["/a"] = reply(200, PAGE, HTML)
    site.routes["/b"] = reply(200, PAGE, HTML)
    first = link(site, "/a")
    saver.save(first)
    run()
    kept = resource_of(saver, first)[2]
    assert kept is not None
    second = link(site, "/b")
    receipt = saver.save(second)
    run(fetches=0)
    resource, *_ = resource_of(saver, second)
    with saver.db.admin() as su:
        su.execute("UPDATE resources SET source_artifact_id = %s WHERE id = %s", (kept, resource))
    run()
    assert [path for _, path, _ in site.requests] == ["/a"]
    assert fetch_count(saver) == 1
    assert saver.status(receipt["ingestion_id"])["items"][0]["status"] == "succeeded"
    assert resource_of(saver, second)[2] == kept  # as it was


def fail_three_times(saver: Saver, engine: Engine, config: AppConfig) -> None:
    """The fetch jobs of the workspace run with no object store, so each write-back raises, until they fail."""
    unstored = {pipeline.FETCH: fetching.handler(config.model_copy(update={"object_store_path": None}), engine)}
    for _ in range(3):
        assert worker.cycle(engine, unstored, timedelta(seconds=30))
        due_now(saver)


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
    fail_three_times(saver, engine, config)
    assert fetch_jobs(saver)[0][:3] == ("failed", 3, worker.HANDLER_ERROR)
    item = saver.status(receipt["ingestion_id"])["items"][0]
    assert (item["status"], item["warnings"]) == ("needs_action", ["FETCH_BLOCKED"])
    assert resource_of(saver, url)[1:3] == ("needs_action", None)


def fetch_job_id(saver: Saver) -> Any:
    ((job,),) = saver.rows("SELECT id FROM jobs WHERE workspace_id = %s AND type = 'fetch'", saver.account.workspace_id)
    return job


def test_an_administrator_s_retry_of_a_failed_fetch_shows_at_once_and_ends_it_anew(
    saver: Saver, site: Site, engine: Engine, config: AppConfig, run: Callable[..., None]
) -> None:
    """admin_job_action queues a failed fetch job again: the receipt shows the item processing before the worker takes
    it, and the page kept and read then ends the item succeeded (ADR-058), its warning gone, the resource ready, the
    save completed."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    run(fetches=0)
    fail_three_times(saver, engine, config)
    assert saver.status(receipt["ingestion_id"])["status"] == "partial"
    admin_job(saver, fetch_job_id(saver), "retry")
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], status["items"][0]["status"], status["items"][0]["warnings"]) == (
        "processing",
        "processing",
        [],
    )
    run()
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], status["items"][0]["status"], status["items"][0]["warnings"]) == (
        "completed",
        "succeeded",
        [],
    )
    _, processing, artifact, _, _ = resource_of(saver, url)
    assert processing == "ready" and artifact is not None  # its body version made from it after (ADR-058)
    assert fetch_jobs(saver)[0][0] == "succeeded"


def test_a_cancel_of_a_fetch_queued_again_by_an_administrator_cancels_its_item(
    saver: Saver, site: Site, engine: Engine, config: AppConfig, run: Callable[..., None]
) -> None:
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    run(fetches=0)
    fail_three_times(saver, engine, config)
    admin_job(saver, fetch_job_id(saver), "retry")
    sent = len(site.requests)  # the three failed attempts'
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200  # in progress, as getIngestion shows it
    run()
    assert len(site.requests) == sent
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], status["items"][0]["status"]) == ("cancelled", "cancelled")
    assert fetch_jobs(saver)[0][0] == "cancelled"
    assert resource_of(saver, url)[3] == "deleted"


def test_an_administrator_s_cancel_of_a_fetch_ends_its_item_on_the_receipt(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """The item waited for its page; its job cancelled (admin_job_action), no worker ends it: the receipt shows it
    cancelled and the save ended, and the user's cancel finds it ended (409)."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    site.routes["/b"] = reply(200, PAGE, HTML)
    receipt = saver.save(f"{link(site, '/a')} {link(site, '/b')}")
    run(fetches=0)
    first, _ = saver.rows(
        "SELECT id FROM jobs WHERE workspace_id = %s AND type = 'fetch' ORDER BY created_at, id",
        saver.account.workspace_id,
    )
    admin_job(saver, first[0], "cancel")
    status = saver.status(receipt["ingestion_id"])
    assert status["status"] == "processing"  # the other page still to come
    run()
    status = saver.status(receipt["ingestion_id"])
    shown = sorted(item["status"] for item in status["items"])
    assert (status["status"], shown) == ("partial", ["cancelled", "succeeded"])
    assert cancel(saver, receipt["ingestion_id"]).status_code == 409


def test_an_administrator_s_cancel_of_a_fetch_queued_again_before_it_ran_shows_its_item_cancelled(
    saver: Saver, site: Site, engine: Engine, config: AppConfig, run: Callable[..., None]
) -> None:
    """A failed fetch queued again, then cancelled, both by an administrator, before any worker took it: the item, which
    still needs action as stored, shows cancelled (not needing action again), and nothing more is sent."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    receipt = saver.save(link(site, "/a"))
    run(fetches=0)
    fail_three_times(saver, engine, config)
    job = fetch_job_id(saver)
    admin_job(saver, job, "retry")
    admin_job(saver, job, "cancel")
    sent = len(site.requests)
    for _ in range(2):  # before a worker cycle and after it
        status = saver.status(receipt["ingestion_id"])
        assert (status["status"], status["items"][0]["status"], status["items"][0]["warnings"]) == (
            "partial",
            "cancelled",
            [],
        )
        run()
    assert len(site.requests) == sent
    assert cancel(saver, receipt["ingestion_id"]).status_code == 409  # ended, as shown


@pytest.mark.parametrize("ended", ["its worker gone", "its handler failed"])
def test_a_fetch_queued_again_that_failed_before_it_took_its_item_back_shows_cancelled_once_cancelled(
    saver: Saver,
    site: Site,
    engine: Engine,
    config: AppConfig,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    ended: str,
) -> None:
    """A failed fetch queued again by an administrator, taken by a worker that went away, or whose handler failed (a
    database error, say), before it took the item back (the item still needs action as stored; the job waits again,
    lease_expired or handler_error), then cancelled by an administrator: the item shows cancelled, not needing action
    again, and nothing more is sent."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    receipt = saver.save(link(site, "/a"))
    run(fetches=0)
    fail_three_times(saver, engine, config)
    job = fetch_job_id(saver)
    admin_job(saver, job, "retry")
    if ended == "its worker gone":
        claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
        assert claimed is not None and claimed.id == job
        with saver.db.admin() as su:  # the lease ran out before anything was counted
            su.execute(
                "UPDATE jobs SET lease_expires_at = clock_timestamp() - interval '1 second' WHERE id = %s", (job,)
            )
        assert jobs.reap(engine, saver.account.workspace_id) == [job]
    else:

        def unreachable(*_: Any) -> bool:
            raise RuntimeError("the database went away")  # before the count's transaction commits

        with monkeypatch.context() as patch:  # this one patch only: the test's own (its workspace, its names) stay
            patch.setattr(fetching, "_counted", unreachable)
            assert worker.cycle(engine, {pipeline.FETCH: fetching.handler(config, engine)}, timedelta(seconds=30))
    assert worker._workspaces(engine) == [uuid.UUID(str(saver.account.workspace_id))]  # its cycles take its jobs only
    code = "lease_expired" if ended == "its worker gone" else "handler_error"
    assert fetch_jobs(saver)[0][0:3:2] == ("retry_wait", code)
    assert saver.status(receipt["ingestion_id"])["items"][0]["status"] == "processing"
    admin_job(saver, job, "cancel")
    sent = len(site.requests)
    for _ in range(2):  # before a worker cycle and after it
        assert receipt_of(saver, receipt["ingestion_id"]) == ("partial", [("cancelled", [])])
        run()
    assert len(site.requests) == sent


def receipt_of(saver: Saver, ingestion: str) -> tuple[str, list[tuple[str, list[str]]]]:
    """The save's state and each item's, with its warnings, as getIngestion shows them."""
    status = saver.status(ingestion)
    return status["status"], [(item["status"], item["warnings"]) for item in status["items"]]


@pytest.mark.parametrize(
    "admin", ["retried, then cancelled, after", "retried, then run, after", "retried and cancelled"]
)
def test_a_cancelled_receipt_shows_its_items_as_the_cancel_ended_them_whatever_an_administrator_does(
    saver: Saver, site: Site, engine: Engine, run: Callable[..., None], admin: str
) -> None:
    """Of two articles, the first's fetch failed for good (FETCH_BLOCKED), the second's page still to come, and the
    save is cancelled: each item ends as the receipt showed it then, the first's job failed, or queued again and
    cancelled by an administrator before the cancel. What an administrator does to that job after the cancel (queues
    it again, then cancels it before a worker takes it, or a worker takes it) leaves the receipt as it was."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    site.routes["/b"] = reply(200, PAGE, HTML)
    ingestion = str(saver.save(f"{link(site, '/a')} {link(site, '/b')}")["ingestion_id"])
    run(fetches=0)
    first, second = (
        row[0]
        for row in saver.rows(
            """SELECT j.id FROM jobs j JOIN ingestion_items i ON i.id = j.item_id
               WHERE j.ingestion_id = %s AND j.type = 'fetch' ORDER BY i.ordinal""",
            ingestion,
        )
    )
    saver.rows("UPDATE jobs SET next_run_at = now() + interval '1 hour' WHERE id = %s RETURNING id", second)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None and claimed.id == first
    jobs.fail(engine, claimed, worker.HANDLER_ERROR, retryable=False)
    first_shown = ("needs_action", ["FETCH_BLOCKED"])
    if admin == "retried and cancelled":
        admin_job(saver, first, "retry")
        admin_job(saver, first, "cancel")
        first_shown = ("cancelled", [])
    assert receipt_of(saver, ingestion) == ("processing", [first_shown, ("processing", [])])
    assert cancel(saver, ingestion).status_code == 200
    ended = ("cancelled", [first_shown, ("cancelled", [])])
    assert receipt_of(saver, ingestion) == ended
    if admin != "retried and cancelled":
        admin_job(saver, first, "retry")
        assert receipt_of(saver, ingestion) == ended
    if admin == "retried, then cancelled, after":
        admin_job(saver, first, "cancel")
        assert receipt_of(saver, ingestion) == ended
    run()
    assert receipt_of(saver, ingestion) == ended
    assert len(site.requests) == 0  # the first's job failed before it sent anything, and sent nothing after


def test_an_administrator_s_cancel_of_a_blocked_fetch_leaves_its_item_needing_action(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """A job that blocked keeps its error code when cancelled: its item had ended, and still shows what it needs."""
    site.routes["/a"] = reply(404)
    receipt = saver.save(link(site, "/a"))
    run()
    admin_job(saver, fetch_job_id(saver), "cancel")
    assert fetch_jobs(saver)[0][:3] == ("cancelled", 1, "http_404")
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], status["items"][0]["status"], status["items"][0]["warnings"]) == (
        "partial",
        "needs_action",
        ["FETCH_BLOCKED"],
    )


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s",
        "UPDATE resources SET type = 'website', subtype = 'bookmark' WHERE id = %s",
    ],
)
def test_a_fetch_queued_again_that_has_nothing_to_fetch_ends_its_item_anew(
    saver: Saver, site: Site, engine: Engine, config: AppConfig, run: Callable[..., None], change: str
) -> None:
    """The resource deleted or no longer an article once an administrator has queued its failed fetch again: nothing
    is sent or counted, and the item, taken back, ends succeeded, its warning gone (as when nothing is fetched)."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    run(fetches=0)
    fail_three_times(saver, engine, config)
    resource, *_ = resource_of(saver, url)
    with saver.db.admin() as su:
        su.execute(change, (resource,))
    admin_job(saver, fetch_job_id(saver), "retry")
    sent, counted = len(site.requests), fetch_count(saver)
    run()
    assert (len(site.requests), fetch_count(saver)) == (sent, counted)
    assert fetch_jobs(saver)[0][:3] == ("succeeded", 1, None)
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], status["items"][0]["status"], status["items"][0]["warnings"]) == (
        "completed",
        "succeeded",
        [],
    )
    ((stored, warned),) = saver.rows(
        "SELECT state, error_code FROM ingestion_items WHERE id = %s", status["items"][0]["id"]
    )
    assert (stored, warned) == ("succeeded", None)  # as stored, not only as shown
    assert resource_of(saver, url)[1] == "partial"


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


ITEM_FREE = "SELECT id FROM ingestion_items WHERE ingestion_id = %s FOR NO KEY UPDATE SKIP LOCKED"  # none if taken


@pytest.mark.parametrize("ending", ["its fetch", "a cancel"], ids=["its fetch, a video", "a cancel by one who saves"])
def test_an_item_ended_while_a_request_carrying_its_resource_is_written_waits_for_it(
    saver: Saver, site: Site, run: Callable[..., None], ending: str
) -> None:
    """R6-F01, ADR-031 point 2, ADR-060 point 7: while a request carrying a resource is written, the egress's last
    decision holds the resource's row (FOR SHARE, egress.RESOURCES_FOR_SHARE: held here by another transaction), and
    it read the resource's items as they were once it had the row: an item still processing makes an article's policy
    the stricter of an article's and a website's (policy.SETTLING). A writer ending that item changes the policy the
    request was let out under: its fetch (the reply a video: its link only, D09), or a cancel by a caller that may
    only save (the resource left as it is). Each takes the resource's row before the item, so it waits until the
    request is written; the item ends after it. R7-F02: while it waits, it has not taken the item's row (the holder
    takes it without waiting)."""
    site.routes["/v"] = reply(200, b"\0" * 1024, ("Content-Type", "video/mp4"))
    url = link(site, "/v")
    ingestion = str(saver.save(url)["ingestion_id"])
    run(fetches=0)
    made, *_ = resource_of(saver, url)
    headers = issue(saver, ["ingest:write"])[1]
    items = "SELECT state FROM ingestion_items WHERE ingestion_id = %s"
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT id FROM resources WHERE id = %s FOR SHARE", (made,))
        row = holder.execute("SELECT pg_backend_pid()").fetchone()
        assert row is not None
        asked = Background(run if ending == "its fetch" else lambda: cancel(saver, ingestion, headers))
        wait_until(lambda: any(row[0] in blockers(saver, pid) for pid in waiting(saver)), "the item's end never waited")
        assert len(holder.execute(ITEM_FREE, (ingestion,)).fetchall()) == 1, "the item was taken before its resource"
        assert saver.rows(items, ingestion) == [("processing",)]
    ended = asked.finish()
    if ending == "a cancel":
        assert ended.status_code == 200, ended.text
    assert saver.rows(items, ingestion) == [("succeeded" if ending == "its fetch" else "cancelled",)]
    assert resource_of(saver, url)[3:] == ("saved", None)


@pytest.mark.parametrize("ended", ["user", "workspace", "ran out"])
@pytest.mark.parametrize("caller", ["saves", "deletes"], ids=["one who saves", "one who may delete"])
def test_a_cancel_whose_caller_ended_while_it_waited_for_a_resource_s_row_changes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], caller: str, ended: str
) -> None:
    """R7-F01 (auth.still_signed_in: a writer that waited checks its caller again before it writes): while a request
    carrying the resource its save made is written (its row held FOR SHARE, egress.RESOURCES_FOR_SHARE), a cancel
    waits on that row, a caller that may only save before it ends the items (api.ingestions.ENDING), one that may
    delete before it sends what the save made to the trash (MADE). Its user or workspace is disabled meanwhile, or its
    credential runs out: once the row is let go the cancel is refused 401, as a new request is, and nothing changed:
    the save, its jobs, its item and the resource as they were."""
    site.routes["/v"] = reply(200, b"\0" * 1024, ("Content-Type", "video/mp4"))
    url = link(site, "/v")
    ingestion = str(saver.save(url)["ingestion_id"])
    run(fetches=0)
    made, *_ = resource_of(saver, url)
    headers = issue(saver, ["ingest:write"])[1] if caller == "saves" else None
    table = "api_tokens" if headers else "sessions"
    valid = f"SELECT 1 FROM {table} WHERE user_id = %s AND expires_at > clock_timestamp()"  # noqa: S608
    if ended == "ran out":
        with saver.db.admin() as su:
            su.execute(
                f"UPDATE {table} SET expires_at = clock_timestamp() + interval '3 seconds' WHERE user_id = %s",  # noqa: S608
                (saver.account.user_id,),
            )

    def as_now() -> tuple[Any, ...]:
        return (
            saver.rows("SELECT state FROM ingestions WHERE id = %s", ingestion),
            saver.rows("SELECT state, error_code FROM ingestion_items WHERE ingestion_id = %s", ingestion),
            saver.rows("SELECT id, state, lease_token FROM jobs WHERE ingestion_id = %s ORDER BY id", ingestion),
            resource_of(saver, url),
        )

    before = as_now()
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT id FROM resources WHERE id = %s FOR SHARE", (made,))
        row = holder.execute("SELECT pg_backend_pid()").fetchone()
        assert row is not None
        asked = Background(lambda: cancel(saver, ingestion, headers))
        wait_until(lambda: any(row[0] in blockers(saver, pid) for pid in waiting(saver)), "the cancel never waited")
        if ended == "ran out":
            assert saver.rows(valid, saver.account.user_id), "the credential ran out before the cancel waited"
            wait_until(lambda: not saver.rows(valid, saver.account.user_id), "the credential never ran out")
        else:
            end(saver, ended)
    answer = asked.finish()
    assert answer.status_code == 401, answer.text  # a cancel that went on answers 200
    assert code(answer) == (401, "unauthenticated")
    assert as_now() == before
    assert code(cancel(saver, ingestion, headers)) == (401, "unauthenticated")  # as a new request


def test_a_cancel_takes_back_everything_only_this_save_made_its_ended_items_kept(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-040 point 1: what the save made goes to the trash, a repository whose item had ended among it; each item
    keeps its own result but the one whose page was still to come, cancelled."""
    url = link(site, "/a")
    site.routes["/a"] = reply(200, PAGE, HTML)
    receipt = saver.save(f"https://github.com/acme/tool {url}")
    run(fetches=0)
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [item["status"] for item in status["items"]]) == (
        "cancelled",
        ["succeeded", "cancelled"],
    )
    made = saver.rows(
        """SELECT r.type, r.library_state FROM ingestion_items i JOIN resources r ON r.id = i.resource_id
           WHERE i.ingestion_id = %s ORDER BY i.ordinal""",
        receipt["ingestion_id"],
    )
    assert made == [("project", "deleted"), ("article", "deleted")]


@pytest.mark.parametrize("changed", [False, True])
def test_a_cancel_takes_back_a_resource_whose_link_the_save_has_twice_unless_a_user_changed_it(
    saver: Saver, site: Site, run: Callable[..., None], changed: bool
) -> None:
    """A link written twice in one save: the second item is merged into the first's resource (its user_revision up by
    one, pipeline._merge), a merge of this save's own, so the cancel trashes the resource; unless a user changed it as
    well."""
    url = link(site, "/a")
    site.routes["/a"] = reply(200, PAGE, HTML)
    receipt = saver.save(f"{url} {url}")
    run(fetches=0)
    resource, *_ = resource_of(saver, url)
    status = saver.status(receipt["ingestion_id"])
    assert [(item["status"], item["resource_id"]) for item in status["items"]] == [
        ("processing", str(resource)),
        ("duplicate", str(resource)),
    ]
    assert saver.rows("SELECT user_revision FROM resources WHERE id = %s", resource) == [(2,)]
    if changed:
        with saver.db.admin() as su:
            su.execute("UPDATE resources SET user_revision = user_revision + 1 WHERE id = %s", (resource,))
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200
    assert resource_of(saver, url)[3] == ("saved" if changed else "deleted")


def test_a_cancel_leaves_a_resource_another_source_points_at_though_no_user_changed_it(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    url = link(site, "/a")
    ingestion = cancel_while_fetching(saver, site, url)
    run(fetches=0)
    resource, *_ = resource_of(saver, url)
    with saver.db.admin() as su:
        su.execute(
            """INSERT INTO resource_sources(workspace_id, resource_id, ingestion_id, source_url, capture_method,
                                            raw_input)
               VALUES (%s, %s, NULL, %s, 'api', '')""",
            (saver.account.workspace_id, resource, url),
        )
    assert saver.rows("SELECT user_revision FROM resources WHERE id = %s", resource) == [(1,)]
    assert cancel(saver, ingestion).status_code == 200
    assert resource_of(saver, url)[3:] == ("saved", None)


@pytest.mark.parametrize(
    "other_hand", ["another save", "a user's change", "an annotation", "an article citing it", "a relation to it"]
)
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
    elif other_hand == "an article citing it":  # another save's generated article: its derived_from (ADR-039)
        cited = {"title": "引用", "markdown": "正文", "producer": "model", "source_resource_ids": [str(resource)]}
        body = {"source_kind": "ai_generated", "client": "mcp", "generated_content": cited}
        assert saver.post(body).status_code == 202
        run(fetches=0)
        assert saver.rows("SELECT count(*) FROM relations WHERE target_resource_id = %s", resource) == [(1,)]
        assert saver.rows("SELECT user_revision FROM resources WHERE id = %s", resource) == [(1,)]
    elif other_hand == "a relation to it":  # from another resource, and no save cites it: the relation alone keeps it
        note = saver.save("只是一段文字，没有链接")
        run(fetches=0)
        ((other,),) = saver.rows(
            "SELECT resource_id FROM ingestion_items WHERE ingestion_id = %s", note["ingestion_id"]
        )
        assert other is not None
        with saver.db.admin() as su:
            su.execute(
                """INSERT INTO relations(workspace_id, source_resource_id, target_resource_id, relation_type)
                   VALUES (%s, %s, %s, 'references')""",
                (saver.account.workspace_id, other, resource),
            )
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


def citing(saver: Saver, *resources: Any) -> dict[str, Any]:
    """A generated article's save citing `resources` (ADR-039), accepted: its article not made yet. Gives its
    receipt."""
    ids = [str(resource) for resource in resources]
    cited = {"title": "引用", "markdown": "正文", "producer": "model", "source_resource_ids": ids}
    answer = saver.post({"source_kind": "ai_generated", "client": "mcp", "generated_content": cited})
    assert answer.status_code == 202
    receipt: dict[str, Any] = answer.json()
    return receipt


@pytest.mark.parametrize(
    "its_job", ["queued", "retried after it failed for good", "failed for good, retried after the cancel"]
)
def test_a_cancel_leaves_a_resource_a_save_cites_for_an_article_not_made_yet(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, its_job: str
) -> None:
    """JC-1: a generated article's save accepted, its article not made (the derived_from relation comes only then):
    a cancel of the save that made the resource it cites leaves the resource, as it does once the article is made; the
    article made after cites it, out of the trash. One outcome whichever runs first (ADR-040 point 1). So too when the
    citing save's job failed for good and was retried (its own row says failed, getIngestion shows it processing), or
    is retried only after the cancel (its job failed then, and a retry may still make the article)."""
    url = link(site, "/a")
    ingestion = cancel_while_fetching(saver, site, url)
    run(fetches=0)
    resource, *_ = resource_of(saver, url)
    receipt = citing(saver, resource)
    later = receipt["ingestion_id"]
    if its_job != "queued":
        fail_for_good(engine, saver, receipt["job_id"])
        assert saver.rows("SELECT state FROM ingestions WHERE id = %s", later) == [("failed",)]
    if its_job == "retried after it failed for good":
        assert retry(saver, receipt["job_id"]).status_code == 202
        assert saver.status(later)["status"] == "processing"
    assert saver.rows("SELECT count(*) FROM relations WHERE target_resource_id = %s", resource) == [(0,)]
    assert cancel(saver, ingestion).status_code == 200
    assert resource_of(saver, url)[3:] == ("saved", None)
    if its_job == "failed for good, retried after the cancel":
        assert saver.status(later)["status"] == "failed"
        assert retry(saver, receipt["job_id"]).status_code == 202
    run(fetches=0)
    assert saver.status(later)["status"] == "completed"
    assert saver.rows("SELECT count(*) FROM relations WHERE target_resource_id = %s", resource) == [(1,)]
    assert resource_of(saver, url)[3:] == ("saved", None)


@pytest.mark.parametrize(
    "ended",
    [
        "by its user",
        "by its user, its job cleaned away since",
        "its job by an administrator",
        "its job, retried, by an administrator",
    ],
)
def test_a_cancelled_save_citing_a_resource_does_not_keep_it_from_the_trash(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, ended: str
) -> None:
    """JC-1's control: the citing save cancelled before it made its article cites nothing any more, so the cancel of
    the save that made the resource puts it in the trash, as with no citing save. Cancelled as getIngestion shows it:
    by its user, or an administrator cancelled its first job (before it ran, or after a retry of it) and the save's own
    row still says accepted or failed. Its own row alone says so once its jobs are cleaned away (docs/07 keeps them 7
    days; the cleanup writes a cancelled job's end onto the save first)."""
    url = link(site, "/a")
    ingestion = cancel_while_fetching(saver, site, url)
    run(fetches=0)
    resource, *_ = resource_of(saver, url)
    later = citing(saver, resource)
    if ended.startswith("by its user"):
        assert cancel(saver, later["ingestion_id"]).status_code == 200
        if ended.endswith("cleaned away since"):
            with saver.db.admin() as su:
                assert su.execute("DELETE FROM jobs WHERE id = %s", (later["job_id"],)).rowcount == 1
    else:
        if ended == "its job, retried, by an administrator":
            fail_for_good(engine, saver, later["job_id"])
            assert retry(saver, later["job_id"]).status_code == 202
        admin_job(saver, later["job_id"], "cancel")
        assert saver.status(later["ingestion_id"])["status"] == "cancelled"
        assert saver.rows("SELECT state FROM ingestions WHERE id = %s", later["ingestion_id"]) == [
            ("failed" if "retried" in ended else "accepted",)
        ]
    assert cancel(saver, ingestion).status_code == 200
    assert resource_of(saver, url)[3] == "deleted"


def test_a_cancel_keeps_only_the_resources_a_save_cites(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    """JC-1: a citation keeps the resources it names, each of them, and only those. Of the three pages one save made,
    the two another save cites (one article citing both, not made yet) stay; the third goes to the trash."""
    urls = [link(site, path) for path in ("/a", "/b", "/c")]
    site.routes["/a"] = site.routes["/b"] = site.routes["/c"] = reply(200, PAGE, HTML)
    ingestion = str(saver.save(" ".join(urls))["ingestion_id"])
    run(fetches=0)
    made = [resource_of(saver, url) for url in urls]
    assert [row[3] for row in made] == ["saved", "saved", "saved"]
    citing(saver, made[0][0], made[1][0])
    assert cancel(saver, ingestion).status_code == 200
    assert [resource_of(saver, url)[3] for url in urls] == ["saved", "saved", "deleted"]


def test_a_cancel_leaves_a_resource_whose_new_source_commits_while_it_waits(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """A writer that adds a source takes the resource's row first (pipeline._merge): a cancel that comes meanwhile
    waits for the row, then sees the source, committed after the cancel began, and leaves the resource (ADR-040)."""
    url = link(site, "/a")
    ingestion = cancel_while_fetching(saver, site, url)
    run(fetches=0)
    resource, *_ = resource_of(saver, url)
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT id FROM resources WHERE id = %s FOR UPDATE", (resource,))
        holder.execute(
            """INSERT INTO resource_sources(workspace_id, resource_id, ingestion_id, source_url, capture_method,
                                            raw_input)
               VALUES (%s, %s, NULL, %s, 'api', '')""",
            (saver.account.workspace_id, resource, url),
        )
        row = holder.execute("SELECT pg_backend_pid()").fetchone()
        assert row is not None
        asked = Background(lambda: cancel(saver, ingestion))
        wait_until(lambda: any(row[0] in blockers(saver, pid) for pid in waiting(saver)), "the cancel never waited")
    assert asked.finish().status_code == 200
    assert saver.status(ingestion)["items"][0]["status"] == "cancelled"
    assert resource_of(saver, url)[3:] == ("saved", None)


# A credential's ends while its request waits holding its row (auth.still_signed_in): its user or workspace disabled
# (their rows are not taken), or its access token running out on the clock (its row taken, so no one writes it).
DISABLED = {
    "user": ("UPDATE users SET disabled_at = now() WHERE id = %s", "user_id"),
    "workspace": ("UPDATE workspaces SET disabled_at = now() WHERE id = %s", "workspace_id"),
}
RUNS_OUT = timedelta(seconds=5)  # long enough for the cancel to pass its first check and wait


@pytest.mark.parametrize("ended", ["expired", "user", "workspace"])
def test_a_cancel_whose_credential_ends_while_it_waits_for_what_it_made_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], ended: str
) -> None:
    """The cancel takes the rows of what the save made last (MADE), after the save's and its jobs' and its credential
    checked: a cancel whose access token runs out, or whose user or workspace is disabled, while it waits for one of
    them is refused 401 once the row is let go, as a new request would be, and nothing is changed: the save, its jobs,
    its items, the resource."""
    url = link(site, "/a")
    ingestion = cancel_while_fetching(saver, site, url)
    run(fetches=0)
    token, headers = issue(saver, ["ingest:write", "resource:delete"])
    if ended == "expired":
        saver.rows(
            "UPDATE api_tokens SET expires_at = clock_timestamp() + %s WHERE id = %s RETURNING id", RUNS_OUT, token
        )
    resource = resource_of(saver, url)

    def state() -> list[Any]:
        return [
            saver.rows("SELECT state FROM ingestions WHERE id = %s", ingestion),
            saver.rows("SELECT type, state FROM jobs WHERE ingestion_id = %s ORDER BY type", ingestion),
            saver.rows("SELECT state, error_code FROM ingestion_items WHERE ingestion_id = %s", ingestion),
            resource_of(saver, url),
        ]

    before = state()
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT id FROM resources WHERE id = %s FOR UPDATE", (resource[0],))
        asked = behind(saver, holder, lambda: cancel(saver, ingestion, headers))
        if ended == "expired":
            ran_out = "SELECT clock_timestamp() > expires_at FROM api_tokens WHERE id = %s"
            wait_until(lambda: saver.rows(ran_out, token) == [(True,)], "the token never ran out")
        else:
            statement, whose = DISABLED[ended]
            with saver.db.admin() as su:
                su.execute(statement, (getattr(saver.account, whose),))
        holder.commit()
    assert code(asked.finish()) == (401, "unauthenticated")
    assert state() == before
    assert resource[3:] == ("saved", None)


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


def test_a_cancel_committed_after_the_attempt_is_counted_sends_nothing(
    saver: Saver,
    site: Site,
    engine: Engine,
    config: AppConfig,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The lease is checked again as the request is about to be written (fetching._leased): a cancel committed once the
    attempt is counted, before the worker's heartbeat could notice, sends nothing; the attempt stays counted."""
    url = link(site, "/a")
    ingestion = cancel_while_fetching(saver, site, url)
    run(fetches=0)
    counted = fetching._counted

    def then_cancelled(*args: Any) -> bool:
        held = counted(*args)
        assert cancel(saver, ingestion).status_code == 200
        return held

    monkeypatch.setattr(fetching, "_counted", then_cancelled)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None
    assert isinstance(fetching.run(engine, config, claimed, threading.Event()), worker.Drop)
    assert site.requests == []
    assert fetch_count(saver) == 1
    assert saver.status(ingestion)["items"][0]["status"] == "cancelled"


def test_a_cancel_answered_while_a_redirect_is_held_back_sends_nothing_to_where_it_points(
    saver: Saver,
    site: Site,
    sites: Callable[..., Site],
    dns: dict[str, list[list[str]]],
    engine: Engine,
    config: AppConfig,
    run: Callable[..., None],
) -> None:
    """A redirect's request is written only while the job still holds its lease, as the first one is: a cancel
    answered while the first site holds back its redirect leaves the address the redirect points at unasked."""
    other = sites()
    dns["other.test"] = [["127.0.0.1"]]
    listed = (*config.fetch_test_allow, RecordingEndpoint(ip="127.0.0.1", port=other.port))  # type: ignore[arg-type]
    both = config.model_copy(update={"fetch_test_allow": listed})
    answered = threading.Event()

    def redirect_once_answered(out: Any) -> None:
        assert answered.wait(30)
        out.write(reply(302, b"", ("Location", f"http://other.test:{other.port}/b")))

    url = link(site, "/a")
    site.routes["/a"] = redirect_once_answered
    other.routes["/b"] = reply(200, PAGE, HTML)
    ingestion = str(saver.save(url)["ingestion_id"])
    run(fetches=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None
    fetching_now = Background(lambda: fetching.run(engine, both, claimed, threading.Event()))
    wait_until(lambda: len(site.requests) == 1, "the first site was never asked")
    assert cancel(saver, ingestion).status_code == 200
    answered.set()
    assert isinstance(fetching_now.finish(), worker.Drop)
    assert other.requests == []
    assert saver.status(ingestion)["items"][0]["status"] == "cancelled"


def test_a_request_waits_for_its_job_s_row_no_longer_than_the_fetch_has_left(
    saver: Saver,
    site: Site,
    engine: Engine,
    config: AppConfig,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancel holds the job's row while it waits for the save's resources; a redirect's request, waiting for that
    row, waits no longer than the fetch's time has left (TIMEOUT), then the fetch times out as a slow site does,
    while the row is still held: the worker is not kept past it, and nothing is sent where the redirect points."""
    monkeypatch.setattr(fetching, "TIMEOUT", 5.0)
    held = threading.Event()

    def redirect_once_held(out: Any) -> None:
        assert held.wait(30)
        time.sleep(1.0)  # a second of the fetch's time spent on the first hop
        out.write(reply(302, b"", ("Location", "/b")))

    ends: list[float] = []  # each request's deadline, as the fetcher gives it
    waits: list[tuple[float, int]] = []  # each wait for the job's row: when it was set, and its milliseconds
    leased = fetching._leased

    def spied(engine: Engine, job: jobs.Claimed, lost: threading.Event, url: str, end: float) -> Any:
        ends.append(end)
        return leased(engine, job, lost, url, end)

    def watched(conn: Any, cursor: Any, statement: str, parameters: Any, *_: Any) -> None:
        if "lock_timeout" in statement:
            waits.append((time.monotonic(), int(str(parameters["left"]).removesuffix("ms"))))

    monkeypatch.setattr(fetching, "_leased", spied)
    event.listen(engine, "before_cursor_execute", watched)

    site.routes["/a"] = redirect_once_held
    site.routes["/b"] = reply(200, PAGE, HTML)
    saver.save(link(site, "/a"))
    run(fetches=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None
    attempt = Background(lambda: fetching.run(engine, config, claimed, threading.Event()))
    wait_until(lambda: len(site.requests) == 1, "the site was never asked")
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (claimed.id,))
        row = holder.execute("SELECT pg_backend_pid()").fetchone()
        assert row is not None
        held.set()
        wait_until(lambda: any(row[0] in blockers(saver, pid) for pid in waiting(saver)), "the request never waited")
        outcome = attempt.finish()  # the row still held
    event.remove(engine, "before_cursor_execute", watched)
    assert outcome == worker.Retry("timed_out", outcome.after)
    assert [path for _, path, _ in site.requests] == ["/a"]
    # one deadline for the whole fetch; each wait at most what was left of it, the second's less than the second
    # spent on the first hop takes from the fetch's five
    assert len(ends) == 2 and ends[0] == ends[1]
    assert len(waits) == 2
    assert all(left <= (ends[0] - at) * 1000 + 1 for at, left in waits)
    assert waits[1][1] < 4000


def test_a_request_with_no_time_left_times_out_before_it_would_connect(
    saver: Saver, site: Site, engine: Engine, run: Callable[..., None]
) -> None:
    """ADR-050 point 2: the wait for the job's row counts against the fetch's deadline, and so does reaching the
    database for it: a request with none of the deadline left times out without taking a connection (one that had to
    be made again could otherwise wait past the deadline)."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    saver.save(link(site, "/a"))
    run(fetches=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None
    taken: list[object] = []

    def checked_out(*args: object) -> None:
        taken.append(args[0])

    event.listen(engine, "checkout", checked_out)
    try:
        with pytest.raises(fetch.Failed) as failed, fetching._leased(engine, claimed, threading.Event(), "/a", 0.0):
            pass
    finally:
        event.remove(engine, "checkout", checked_out)
    assert (failed.value.reason, taken) == ("timed_out", [])
    assert site.requests == []


def test_a_lease_the_worker_finds_lost_while_a_redirect_is_held_back_sends_nothing_to_where_it_points(
    saver: Saver, site: Site, engine: Engine, config: AppConfig, run: Callable[..., None]
) -> None:
    """The worker's heartbeat finds the lease lost (`lost`, on its own clock) while the first site holds back its
    redirect, though the database still has the lease: the redirect's request is not written."""
    lost = threading.Event()

    def redirect_once_lost(out: Any) -> None:
        assert lost.wait(30)
        out.write(reply(302, b"", ("Location", "/b")))

    site.routes["/a"] = redirect_once_lost
    site.routes["/b"] = reply(200, PAGE, HTML)
    saver.save(link(site, "/a"))
    run(fetches=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None
    attempt = Background(lambda: fetching.run(engine, config, claimed, lost))
    wait_until(lambda: len(site.requests) == 1, "the site was never asked")
    lost.set()
    assert isinstance(attempt.finish(), worker.Drop)
    assert [path for _, path, _ in site.requests] == ["/a"]


@pytest.mark.parametrize(
    "fragment", ["", "#git@example.org:notes/tutorial"], ids=["as it is", "a git@ address in its fragment"]
)
@pytest.mark.parametrize("answered", [True, False], ids=["its name answered", "its name not found"])
def test_a_redirect_to_a_video_site_s_page_is_not_followed(
    saver: Saver,
    site: Site,
    sites: Callable[..., Site],
    dns: dict[str, list[list[str]]],
    engine: Engine,
    config: AppConfig,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    answered: bool,
    fragment: str,
) -> None:
    """D09: a link that redirects to a video site's page (url_kind.json; a short link, say) keeps its link only, as a
    video's own link does, whatever the redirect's fragment holds: the page it points at is not asked for, nor its
    name looked up (a name not found would otherwise be a retry, then a blocked fetch), nothing is kept, the item is
    done at the first attempt."""
    other = sites()
    if answered:
        dns["www.youtube.com"] = [["127.0.0.1"]]
    looked_up: list[str] = []
    resolve = outbound.resolve

    def recorded(host: str, *args: Any, **kwargs: Any) -> Any:
        looked_up.append(host)
        return resolve(host, *args, **kwargs)

    monkeypatch.setattr(outbound, "resolve", recorded)
    listed = (*config.fetch_test_allow, RecordingEndpoint(ip="127.0.0.1", port=other.port))  # type: ignore[arg-type]
    both = config.model_copy(update={"fetch_test_allow": listed})
    site.routes["/s"] = reply(302, b"", ("Location", f"http://www.youtube.com:{other.port}/watch?v=abc{fragment}"))
    other.routes["/watch?v=abc"] = reply(200, PAGE, HTML)
    url = link(site, "/s")
    receipt = saver.save(url)
    run(fetches=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None
    outcome = fetching.run(engine, both, claimed, threading.Event())
    assert isinstance(outcome, worker.Done)
    jobs.complete(engine, claimed, outcome.write)
    assert looked_up == ["pages.test"]
    assert other.requests == []
    assert fetch_jobs(saver)[0][0:2] == ("succeeded", 1)
    assert receipt_of(saver, receipt["ingestion_id"]) == ("completed", [("succeeded", [])])
    assert resource_of(saver, url)[2] is None


@pytest.mark.parametrize("when", ["before its write-back", "while it is written back"])
def test_a_result_whose_lease_the_worker_gives_up_before_it_commits_writes_nothing(
    saver: Saver, site: Site, engine: Engine, config: AppConfig, run: Callable[..., None], when: str
) -> None:
    """The page fetched, the heartbeat gives the lease up (on the worker's own clock: the database still has it)
    before the write-back begins, or while it runs (waiting for a row lock, say): nothing is committed. The job is
    still running under its lease, the item processing, the resource without an original; a write-back not yet begun
    is not begun."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    run(fetches=0)
    fetching_ = fetching.handler(config, engine)
    began: list[bool] = []

    def giving_up(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        outcome = fetching_.run(job, lost)
        assert isinstance(outcome, worker.Done) and outcome.write is not None
        write = outcome.write

        def written(conn: jobs.Writes) -> None:
            began.append(True)
            write(conn)
            lost.set()  # the lease given up while the write-back ran

        if when == "before its write-back":
            lost.set()
        return worker.Done(write=written)

    assert worker.cycle(engine, {pipeline.FETCH: dataclasses.replace(fetching_, run=giving_up)}, timedelta(seconds=30))
    assert began == ([] if when == "before its write-back" else [True])
    assert fetch_jobs(saver)[0][0] == "running"
    assert receipt_of(saver, receipt["ingestion_id"]) == ("processing", [("processing", [])])
    assert resource_of(saver, url)[2] is None


@pytest.mark.parametrize("answer", [(403, HTML), (503, HTML), (200, ("Content-Type", "video/mp4"))])
def test_a_lease_the_worker_finds_lost_while_the_reply_comes_writes_nothing_whatever_it_is(
    saver: Saver, site: Site, engine: Engine, config: AppConfig, run: Callable[..., None], answer: tuple[int, Any]
) -> None:
    """The request written, the worker finds the lease lost (its own clock) before the reply comes: a refusal that
    would block the job, a failure that would wait for another attempt, a video that would end the item: nothing of
    it is written (Drop), the job and the item left to whoever holds the lease, or to reaping."""
    lost, answered = threading.Event(), threading.Event()
    status, header = answer

    def held_back(out: Any) -> None:
        assert answered.wait(30)
        out.write(reply(status, PAGE, header))

    site.routes["/a"] = held_back
    saver.save(link(site, "/a"))
    run(fetches=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None
    attempt = Background(lambda: fetching.run(engine, config, claimed, lost))
    wait_until(lambda: len(site.requests) == 1, "the site was never asked")
    lost.set()
    answered.set()
    assert isinstance(attempt.finish(), worker.Drop)


def wait_until(condition: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline, what
        time.sleep(0.05)


def tags_write(saver: Saver, ingestion: str, resource: Any, held: list[int], *events: threading.Event) -> Any:
    """The suggested tags' write-back (app.ai.suggest._store) of the save's intent job, its backend recorded first;
    with two events, it says when it has stored and waits to go on before the job's end is written."""

    def write(w: jobs.Writes) -> None:
        held.append(int(w.execute(PID).scalar_one()))
        tag = suggest.Suggested(value="阅读", confidence=Decimal("0.9"), evidence_start=0, evidence_end=1)
        suggest._store(w, saver.account.workspace_id, uuid.UUID(ingestion), None, [resource], [tag])
        if events:
            stored, go_on = events
            stored.set()
            assert go_on.wait(30)

    return write


def intent_claimed(saver: Saver, site: Site, engine: Engine, run: Callable[..., None]) -> tuple[str, Any, Any, str]:
    """A short save of an article: its fetch and its intent job queued; the intent job taken by a worker."""
    url = link(site, "/a")
    site.routes["/a"] = reply(200, PAGE, HTML)
    receipt = saver.save(f"看看 {url}")
    run(fetches=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INTENT])
    assert claimed is not None
    return receipt["ingestion_id"], claimed, resource_of(saver, url)[0], url


def test_a_cancel_waits_for_the_suggested_tags_written_first_and_trashes_after(
    saver: Saver, site: Site, engine: Engine, run: Callable[..., None]
) -> None:
    """The tags' write-back takes the save's row first, as the cancel does: a cancel that comes while it writes waits
    for it, never holding the job's row it ends with (a circle the database would break by failing one of them)."""
    ingestion, claimed, resource, url = intent_claimed(saver, site, engine, run)
    held: list[int] = []
    stored, go_on = threading.Event(), threading.Event()
    done = Background(
        lambda: jobs.complete(engine, claimed, tags_write(saver, ingestion, resource, held, stored, go_on))
    )
    assert stored.wait(30)
    asked = Background(lambda: cancel(saver, ingestion))
    wait_until(lambda: any(held[0] in blockers(saver, pid) for pid in waiting(saver)), "the cancel never waited")
    go_on.set()
    done.finish()
    response = asked.finish()
    assert response.status_code == 200, response.text
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", claimed.id) == [("succeeded",)]
    assert resource_of(saver, url)[3] == "deleted"


def test_suggested_tags_written_after_a_cancel_are_rolled_back(
    saver: Saver, site: Site, engine: Engine, run: Callable[..., None]
) -> None:
    """The cancel first (held at the resource it trashes): the tags' write-back waits for the save's row, then finds
    its lease cleared, and writes nothing."""
    ingestion, claimed, resource, url = intent_claimed(saver, site, engine, run)
    held: list[int] = []
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT id FROM resources WHERE id = %s FOR UPDATE", (resource,))
        row = holder.execute("SELECT pg_backend_pid()").fetchone()
        assert row is not None
        asked = Background(lambda: cancel(saver, ingestion))
        wait_until(lambda: any(row[0] in blockers(saver, pid) for pid in waiting(saver)), "the cancel never waited")
        done = Background(lambda: jobs.complete(engine, claimed, tags_write(saver, ingestion, resource, held)))
        wait_until(lambda: bool(held) and held[0] in waiting(saver), "the write never waited")
    assert asked.finish().status_code == 200
    with pytest.raises(jobs.LeaseLost):
        done.finish()
    assert saver.rows("SELECT count(*) FROM resource_tags WHERE resource_id = %s", resource) == [(0,)]
    assert resource_of(saver, url)[3] == "deleted"


@pytest.mark.parametrize(
    ("zone", "at", "month"),
    [
        ("Pacific/Kiritimati", "2026-11-30 23:30:00+00", date(2026, 11, 1)),  # December there already
        ("America/Los_Angeles", "2026-12-01 00:30:00+00", date(2026, 12, 1)),  # November there still
    ],
)
def test_a_fetch_is_counted_in_its_utc_month_as_a_model_call_s_tokens_are(
    saver: Saver, zone: str, at: str, month: date
) -> None:
    """The month a fetch is counted in (fetching.MONTH, in COUNT) is UTC's, whatever the session's time zone, as the
    month a model call's tokens are counted in (egress.COUNT_TOKENS): an instant on either side of a month's end in
    UTC is counted in its own UTC month where the local date is the next month's, or the last."""
    assert fetching.MONTH.format("now()") in fetching.COUNT.text
    assert fetching.MONTH.format("created_at") in egress.COUNT_TOKENS
    with saver.db.admin() as su:
        su.execute("SELECT set_config('TimeZone', %s, false)", (zone,))
        ((period,),) = su.execute(f"SELECT {fetching.MONTH.format('%s::timestamptz')}", (at,)).fetchall()
    assert period == month


def test_a_cancel_while_the_attempt_waits_to_be_counted_sends_nothing(
    saver: Saver, site: Site, engine: Engine, config: AppConfig, run: Callable[..., None]
) -> None:
    """The count waits for another transaction's (a fetch of another save of the workspace, say); a cancel commits
    meanwhile: once counted, the attempt finds its lease cleared, rolls its count back and sends nothing."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    receipt = saver.save(link(site, "/a"))
    run(fetches=0)
    ws = saver.account.workspace_id
    with saver.db.admin() as su:
        su.execute(
            """INSERT INTO usage_counters(workspace_id, period, metric, value)
               VALUES (%s, date_trunc('month', now() AT TIME ZONE 'UTC')::date, 'fetch_requests', 0)""",
            (ws,),
        )
    claimed = jobs.claim(engine, ws, [pipeline.FETCH])
    assert claimed is not None
    with saver.db.admin() as holder, holder.transaction():
        holder.execute(
            "SELECT 1 FROM usage_counters WHERE workspace_id = %s AND metric = 'fetch_requests' FOR UPDATE", (ws,)
        )
        row = holder.execute("SELECT pg_backend_pid()").fetchone()
        assert row is not None
        attempt = Background(lambda: fetching.run(engine, config, claimed, threading.Event()))
        wait_until(lambda: any(row[0] in blockers(saver, pid) for pid in waiting(saver)), "the count never waited")
        assert cancel(saver, receipt["ingestion_id"]).status_code == 200
    assert isinstance(attempt.finish(), worker.Drop)
    assert site.requests == []
    assert fetch_count(saver) == 0


def test_an_attempt_the_worker_found_had_lost_its_lease_sends_nothing(
    saver: Saver, site: Site, engine: Engine, config: AppConfig, run: Callable[..., None]
) -> None:
    """The worker's heartbeat could not renew the lease (`lost`), though the database still has it: nothing is sent."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    saver.save(link(site, "/a"))
    run(fetches=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None
    lost = threading.Event()
    lost.set()
    assert isinstance(fetching.run(engine, config, claimed, lost), worker.Drop)
    assert site.requests == []


def test_an_attempt_whose_lease_ran_out_while_it_waited_for_its_job_s_row_sends_nothing(
    saver: Saver, site: Site, engine: Engine, config: AppConfig, run: Callable[..., None]
) -> None:
    """The count's transaction takes the job's row, then checks the lease (jobs.STILL_HELD), as a write-back does: a
    lease that ran out while it waited for the row is found out though the row's holder changed nothing (a check made
    with the lock, before the wait, would not be made again); nothing is counted or sent."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    saver.save(link(site, "/a"))
    run(fetches=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None
    with saver.db.admin() as su:
        su.execute(
            "UPDATE jobs SET lease_expires_at = clock_timestamp() + interval '1 second' WHERE id = %s", (claimed.id,)
        )
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (claimed.id,))
        row = holder.execute("SELECT pg_backend_pid()").fetchone()
        assert row is not None
        attempt = Background(lambda: fetching.run(engine, config, claimed, threading.Event()))
        wait_until(lambda: any(row[0] in blockers(saver, pid) for pid in waiting(saver)), "the attempt never waited")
        ran_out = "SELECT lease_expires_at < clock_timestamp() FROM jobs WHERE id = %s"
        wait_until(lambda: saver.rows(ran_out, claimed.id) == [(True,)], "the lease never ran out")
    assert isinstance(attempt.finish(), worker.Drop)
    assert site.requests == []
    assert fetch_count(saver) == 0


def test_an_attempt_taking_its_item_back_holds_nothing_its_heartbeat_needs(
    saver: Saver, site: Site, engine: Engine, config: AppConfig, run: Callable[..., None]
) -> None:
    """A fetch queued again by an administrator takes its item and resource back in the count's transaction; while it
    waits for the resource's row (another writer has it), the job's own row is not held yet, so the worker's heartbeat
    renews the lease meanwhile."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    saver.save(url)
    run(fetches=0)
    fail_three_times(saver, engine, config)
    admin_job(saver, fetch_job_id(saver), "retry")
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None
    resource, *_ = resource_of(saver, url)
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT id FROM resources WHERE id = %s FOR UPDATE", (resource,))
        row = holder.execute("SELECT pg_backend_pid()").fetchone()
        assert row is not None
        attempt = Background(lambda: fetching.run(engine, config, claimed, threading.Event()))
        wait_until(lambda: any(row[0] in blockers(saver, pid) for pid in waiting(saver)), "the attempt never waited")
        renewed = Background(lambda: jobs.renew(engine, claimed))
        renewed.finish(10)  # while the resource's row is still held
    assert isinstance(attempt.finish(), worker.Done)
    assert [path for _, path, _ in site.requests][-1] == "/a"


def test_another_workspace_s_fetch_is_not_taken_by_this_test_s_worker(
    saver: Saver,
    site: Site,
    engine: Engine,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    live_app: FastAPI,
    live_db: LiveDatabase,
    make_account: Callable[..., Account],
    contract: Contract,
) -> None:
    """The guard on this file's worker cycles (alone): a link to a real site whose save another workspace made, its
    fetch queued, is left there; and no name of it would be looked up (dns)."""
    account = make_account()
    page = browser(live_app)
    other = Saver(page, sign_in(page, account), account, live_db, contract)
    other.save("https://example.org/elsewhere")
    guarded = worker._workspaces  # as `alone` left it
    monkeypatch.setattr(worker, "_workspaces", lambda _engine: [uuid.UUID(str(account.workspace_id))])
    while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):  # its save's job alone
        pass
    monkeypatch.setattr(worker, "_workspaces", guarded)
    site.routes["/a"] = reply(200, PAGE, HTML)
    saver.save(link(site, "/a"))
    run()
    assert fetch_jobs(other)[0][:2] == ("queued", 0)
    assert fetch_jobs(saver)[0][0] == "succeeded"
