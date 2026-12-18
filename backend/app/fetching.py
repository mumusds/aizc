"""The fetch stage (ADR-050): a link's article has its page fetched and kept as its original.

The ingest job queues one fetch job (pipeline.FETCH) for each article it makes from a link, and leaves the item
processing. An attempt:

1. reads the resource and its item: one gone, deleted, no longer an article, with an original already, or whose save
   was cancelled, is not fetched; its item ends succeeded (the link is there, as the save made it);
2. counts the request (usage_counters fetch_requests, this month in UTC: MONTH) in a transaction of its own, before
   anything is sent, so attempts that fail count too; after the count (which may wait for another's), with the save's
   row locked, it checks the job still holds its lease, so a cancel committed meanwhile sends nothing and counts
   nothing; a job an administrator queued again after it failed for good takes its item back there
   (pipeline.reopen_fetch);
3. fetches the item's link as written (ingestion_items.input_url, not the resource's original_url, which is rewritten
   for browsers: the fetcher judges an address as it was given, ADR-047 point 2) through app.fetch (and the egress
   proxy when one is set), within TIMEOUT; a final reply that is a video is not read (D09) and the item ends as when
   nothing was fetched. Before each request is written, the first and every redirect's, the job's row is taken and
   its lease checked again, and held until the request is out (_leased): a cancel committed before sends nothing
   more, and one that comes meanwhile waits for the request it could not stop. A lease the worker has found lost
   sends nothing more either; the wait for the row is part of TIMEOUT, and one that outlasts it is a timeout. A
   redirect to a video site's page (url_kind.json) is not followed: the item ends as for a video (D09). Whatever the
   fetch ends with, nothing is written once the worker has found the lease lost;
4. ends. A page is kept as one WARC 1.1 resource record (warc_record) and the resource points at it, its extract job
   queued (app.extracting, ADR-058), which ends the item, in the transaction that ends the job. A transient failure
   (TRANSIENT, TRANSIENT_STATUSES) waits for another attempt while attempts are left, at least as long as a 429 or
   503's Retry-After asks. Any other failure, and a transient one on the last attempt, blocks the job with the fetch's
   reason as its error code; its item and resource then need action (FETCH_BLOCKED), the link and the raw input kept.
   The waits are the job's backoff spread by up to half of it (docs/09 section 3: backoff and jitter), at least as
   long as Retry-After asks.

Every write first locks the save's row (pipeline.lock_save), the order cancelIngestion takes too. A cancel clears the
job's lease, so a write that comes after it is rolled back whole.
"""

import contextlib
import random
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import OperationalError

from app import extracting, fetch, jobs, links, pipeline, storage, worker
from app.config import AppConfig
from app.db import WORKSPACE_SETTING

TIMEOUT = 30.0  # seconds for the whole fetch, every redirect included; the lease is 90 s and renewed meanwhile
ACCEPT = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"
WARC = "application/warc"
TRANSIENT = frozenset({"connection_failed", "timed_out", "incomplete_reply", "unresolvable"})
TRANSIENT_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})
TOKEN = frozenset("!#$%&'*+-.^_`|~0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")  # RFC 9110 5.6.2
QUOTABLE = frozenset(map(chr, range(0x20, 0x7F)))  # in a quoted string: qdtext, and quoted-pair for " and \
SPREAD = 0.5  # a retry's wait is its backoff times 1 to 1 + SPREAD
spread: Callable[[], float] = random.random  # in [0, 1): where in that range (a test sets it)

READ = text(
    """SELECT r.type, i.input_url, r.source_artifact_id, r.deleted_at, r.library_state, g.state AS saved
       FROM resources r
       JOIN ingestion_items i ON i.workspace_id = r.workspace_id AND i.id = :item
       JOIN ingestions g ON g.workspace_id = i.workspace_id AND g.id = i.ingestion_id
       WHERE r.workspace_id = :ws AND r.id = :id"""
)
LOCK_RESOURCE = text(
    """SELECT type, source_artifact_id, deleted_at, library_state FROM resources
       WHERE workspace_id = :ws AND id = :id FOR UPDATE"""
)
ATTACH = text(
    """UPDATE resources SET source_artifact_id = :artifact, updated_at = now()
       WHERE workspace_id = :ws AND id = :id AND source_artifact_id IS NULL"""
)
# The job's row, held until the count's transaction ends: a cancel (which takes it FOR UPDATE to clear the lease)
# waits for it. The lease is checked after it, in a statement of its own (jobs.STILL_HELD), so the time a wait for
# the row took is counted: as the worker's write-back does it (jobs.LOCK, then the check).
LOCK_JOB = text("SELECT 1 FROM jobs WHERE workspace_id = :ws AND id = :id FOR SHARE")
# How long a request's wait for the job's row may take (_leased): what is left of the fetch's time, in milliseconds.
LOCK_WAIT = text("SELECT set_config('lock_timeout', :left, true)")
UNWANTED = ("video/",)  # D09: a video's link is kept, its body not downloaded
# The month an instant is counted in (MONTH, as COUNT writes it for now()): UTC's, whatever the session's time zone, as
# a model call's tokens are (app.ai.egress.COUNT_TOKENS), so the metrics of one month are of the same instants.
MONTH = "date_trunc('month', {} AT TIME ZONE 'UTC')::date"
COUNT = text(
    """INSERT INTO usage_counters(workspace_id, period, metric, value)
       VALUES (:ws, date_trunc('month', now() AT TIME ZONE 'UTC')::date, 'fetch_requests', 1)
       ON CONFLICT (workspace_id, period, metric)
       DO UPDATE SET value = usage_counters.value + 1, updated_at = now()"""
)


def fetchable(row: Any) -> bool:
    """Whether the resource is there, still an article, not deleted, with no original yet: worth a request."""
    return (
        row is not None
        and row.type == "article"
        and row.source_artifact_id is None
        and row.deleted_at is None
        and row.library_state != "deleted"
    )


def warc_record(page: fetch.Page, uri: str, started: datetime) -> bytes:
    """The page as one WARC 1.1 resource record (ADR-050 point 3): the URI the final request was for
    (fetch.request_uri), the time the fetch began, the reply's media type with its charset (a token as it is, else a
    quoted string: a name only visible ASCII and spaces spell; RFC 9110 section 5.6.6), then the body as fetched (its
    codings undone)."""
    media = page.media_type or "application/octet-stream"
    if page.media_type and page.charset and set(page.charset) <= TOKEN:
        media += f"; charset={page.charset}"
    elif page.media_type and page.charset and set(page.charset) <= QUOTABLE:
        quoted = page.charset.replace("\\", "\\\\").replace('"', '\\"')
        media += f'; charset="{quoted}"'
    fields = [
        "WARC/1.1",
        "WARC-Type: resource",
        f"WARC-Record-ID: <urn:uuid:{uuid.uuid4()}>",
        f"WARC-Date: {started.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}",
        f"WARC-Target-URI: {uri}",
        f"Content-Type: {media}",
        f"Content-Length: {len(page.body)}",
    ]
    return "\r\n".join(fields).encode("ascii") + b"\r\n\r\n" + page.body + b"\r\n\r\n"


def _scope(conn: Connection, ws: UUID) -> None:
    """The transaction scoped to the job's workspace (row security)."""
    conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})


def _ended(ws: UUID, item: UUID, resource: UUID) -> jobs.WriteBack:
    """The item ended with no page kept: succeeded, the link there as the save made it; one a failed job had left
    needing action, queued again by an administrator, taken back first (pipeline.reopen_fetch)."""

    def write(w: jobs.Writes) -> None:
        pipeline.reopen_fetch(w, ws, item, resource)
        pipeline.end_fetch(w, ws, item, resource, blocked=False)

    return write


def _blocked(ws: UUID, item: UUID, resource: UUID, code: str) -> worker.Block:
    return worker.Block(code, write=lambda w: pipeline.end_fetch(w, ws, item, resource, blocked=True))


def _counted(engine: Engine, job: jobs.Claimed, item: UUID, resource: UUID) -> bool:
    """The attempt counted, and its item taken back when the job runs again after failing for good, in one
    transaction, kept only when the job is found still to hold its lease at its end; False, with nothing written,
    when it does not. The save's row first, then the item and resource, then the job's row (the order a write-back
    takes them in), and the lease checked last, once every wait is over."""
    ws = job.workspace_id
    try:
        with engine.begin() as conn:
            _scope(conn, ws)
            conn.execute(COUNT, {"ws": ws})
            w = jobs.Writes(conn)
            pipeline.reopen_fetch(w, ws, item, resource)  # the save's row locked first, whether or not it reopens
            conn.execute(LOCK_JOB, {"ws": ws, "id": job.id})
            if conn.execute(jobs.STILL_HELD, {"ws": ws, "id": job.id, "token": job.lease_token}).one_or_none() is None:
                raise jobs.LeaseLost  # the transaction rolled back as it leaves
    except jobs.LeaseLost:
        return False
    return True


def _a_video_page(url: str) -> bool:
    """A video site's page (url_kind.json; links.video_page, whatever its query or fragment holds): not asked for, nor
    its name looked up, when a redirect leads there; the fetch ends as for a reply that is a video (D09: a video keeps
    its link only)."""
    return links.video_page(url)


@contextlib.contextmanager
def _leased(engine: Engine, job: jobs.Claimed, lost: threading.Event, url: str, end: float) -> Iterator[None]:
    """Around the writing of one request, to `url`: the job's row taken (LOCK_JOB, as a cancel's FOR UPDATE waits for
    it) and its lease checked after it, the row held until the request is out. LeaseLost, nothing written, when the
    lease is gone, or the worker has found it lost (`lost`: on its own clock, which may be before the database's). The
    wait for the row counts against the fetch's deadline (`end`, time.monotonic's): one that outlasts it (a cancel
    holding the row while it waits for the save's resources) is the fetch timing out; so is one with no time left
    before it would connect. Taking a connection is outside the deadline: a new one waits up to the worker's
    CONNECT_TIMEOUT; the pool's is pinged first, which has no bound of its own when the database stops answering, so
    the worker's watchdog ends the process then, as for any of the worker's database calls (app.worker). A database
    not reached is the worker's failure, not the site's (handler_error, ADR-050 point 2)."""
    row = {"ws": job.workspace_id, "id": job.id}
    if end - time.monotonic() <= 0:
        raise fetch.Failed("timed_out")
    with engine.begin() as conn:
        _scope(conn, job.workspace_id)
        left = end - time.monotonic()
        if left <= 0:
            raise fetch.Failed("timed_out")
        conn.execute(LOCK_WAIT, {"left": f"{max(1, int(left * 1000))}ms"})
        try:
            conn.execute(LOCK_JOB, row)
        except OperationalError as error:
            if getattr(error.orig, "sqlstate", None) != jobs.LOCK_NOT_AVAILABLE:
                raise
            raise fetch.Failed("timed_out") from None
        if conn.execute(jobs.STILL_HELD, row | {"token": job.lease_token}).one_or_none() is None or lost.is_set():
            raise jobs.LeaseLost
        yield


def _wait(job: jobs.Claimed, retry_after: float | None) -> timedelta:
    """The wait before the next attempt: the job's backoff, spread (SPREAD), at least what Retry-After asks."""
    waited = jobs.backoff(job.attempt) * (1 + SPREAD * spread())
    return waited if retry_after is None else max(waited, timedelta(seconds=retry_after))


def _kept(config: AppConfig, ws: UUID, item: UUID, resource: UUID, record: bytes) -> jobs.WriteBack:
    """The record stored, the resource pointing at it and its extract job queued, which ends the item, when the
    resource still wants it; else the item ends here."""

    def write(w: jobs.Writes) -> None:
        saved = pipeline.lock_save(w, ws, item)
        if saved is not None and fetchable(w.execute(LOCK_RESOURCE, {"ws": ws, "id": resource}).one_or_none()):
            stored = storage.put(w, config, ws, record, WARC)
            w.execute(ATTACH, {"ws": ws, "id": resource, "artifact": stored.id})
            extracting.queue(w, ws, saved, item, resource, stored)  # the next stage, which ends the item (ADR-058)
            return
        pipeline.end_fetch(w, ws, item, resource, blocked=False)

    return write


Get = Callable[..., fetch.Page]  # fetch.fetch's signature: (config, url, *, accept, timeout, trust, unwanted, sending)


def run(
    engine: Engine,
    config: AppConfig,
    job: jobs.Claimed,
    lost: threading.Event,
    *,
    trust: Path | None = None,
    get: Get = fetch.fetch,
) -> worker.Outcome:
    ws = job.workspace_id
    resource, item = UUID(str(job.payload["resource_id"])), UUID(str(job.payload["item_id"]))
    with engine.begin() as conn:
        _scope(conn, ws)
        row = conn.execute(READ, {"ws": ws, "id": resource, "item": item}).one_or_none()
    if row is None or row.saved == "cancelled" or row.input_url is None or not fetchable(row):
        return worker.Done(write=_ended(ws, item, resource))
    if not _counted(engine, job, item, resource) or lost.is_set():
        return worker.Drop("lease lost before the request")
    started = datetime.now(UTC)
    try:  # the link as written: the fetcher judges an address as it was given (ADR-047 point 2)
        page = get(
            config,
            row.input_url,
            accept=ACCEPT,
            timeout=TIMEOUT,
            trust=trust,
            unwanted=UNWANTED,
            sending=lambda url, end: _leased(engine, job, lost, url, end),
            unwanted_url=_a_video_page,
        )
    except jobs.LeaseLost:
        return worker.Drop("lease lost before a request was written")
    except (fetch.Refused, fetch.Failed) as error:
        failure: fetch.Refused | fetch.Failed | None = error
    else:
        failure = None
    if lost.is_set():  # the worker gave the lease up meanwhile, on its own clock: nothing is written, whatever came
        return worker.Drop("lease lost while fetching")
    if failure is not None:
        return _unfetched(job, item, resource, failure)
    record = warc_record(page, fetch.request_uri(config, page.url), started)
    return worker.Done(write=_kept(config, ws, item, resource, record))


def _unfetched(job: jobs.Claimed, item: UUID, resource: UUID, failure: fetch.Refused | fetch.Failed) -> worker.Outcome:
    """What a fetch that gave no page ends in: a video, its link only (D09); a transient failure with attempts left,
    another attempt; anything else, blocked with the fetch's reason."""
    ws = job.workspace_id
    if isinstance(failure, fetch.Refused):
        return _blocked(ws, item, resource, failure.reason)
    if failure.reason == "unwanted_media":
        return worker.Done(write=_ended(ws, item, resource))
    code = f"http_{failure.status}" if failure.reason == "http_status" else failure.reason
    transient = failure.reason in TRANSIENT or (
        failure.reason == "http_status" and failure.status in TRANSIENT_STATUSES
    )
    if transient and job.attempt < job.max_attempts:
        return worker.Retry(code, _wait(job, failure.retry_after))
    return _blocked(ws, item, resource, code)


def handler(
    config: AppConfig, engine: Engine | None = None, *, trust: Path | None = None, fake: Get | None = None
) -> worker.Handler:
    """The worker's handler of fetch jobs; its own engine, as the worker's, unless given. `trust`: a test's
    certificates, in place of the system's; `fake`: the end-to-end tests' stand-in for the web, in place of the
    fetcher (tests/e2e/backend.py), never set by the worker process (cli.py)."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    get = fetch.fetch if fake is None else fake
    return worker.Handler(lambda job, lost: run(calls, config, job, lost, trust=trust, get=get))
