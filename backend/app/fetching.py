"""The fetch stage (ADR-050): a link's article has its page fetched and kept as its original.

The ingest job queues one fetch job (pipeline.FETCH) for each article it makes from a link, and leaves the item
processing. An attempt:

1. reads the resource: one gone, deleted, no longer an article, with an original already, or whose save was
   cancelled, is not fetched; its item ends succeeded (the link is there, as the save made it);
2. counts the request (usage_counters fetch_requests, this month) in a transaction of its own, before anything is sent,
   so attempts that fail count too;
3. fetches the resource's original_url (app.fetch, through the egress proxy when one is set), within TIMEOUT;
4. ends. A page is kept as one WARC 1.1 resource record (warc_record) and the resource points at it, its item
   succeeded, in the transaction that ends the job. A transient failure (TRANSIENT, TRANSIENT_STATUSES) waits for
   another attempt while attempts are left, at least as long as a 429 or 503's Retry-After asks. Any other failure,
   and a transient one on the last attempt, blocks the job with the fetch's reason as its error code; its item and
   resource then need action (FETCH_BLOCKED), the link and the raw input kept.

Every write first locks the save's row (pipeline.lock_save), the order cancelIngestion takes too. A cancel clears the
job's lease, so a write that comes after it is rolled back whole.
"""

import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app import fetch, jobs, pipeline, storage, worker
from app.config import AppConfig
from app.db import WORKSPACE_SETTING

TIMEOUT = 30.0  # seconds for the whole fetch, every redirect included; the lease is 90 s and renewed meanwhile
ACCEPT = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"
WARC = "application/warc"
TRANSIENT = frozenset({"connection_failed", "timed_out", "incomplete_reply", "unresolvable"})
TRANSIENT_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})
TOKEN = frozenset("!#$%&'*+-.^_`|~0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")  # RFC 9110 5.6.2
URI_SAFE = "!#$%&'()*+,/:;=?@[]~-._"  # kept as they are in a WARC-Target-URI; anything else is percent-encoded

READ = text(
    """SELECT r.type, r.original_url, r.source_artifact_id, r.deleted_at, r.library_state, g.state AS saved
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
COUNT = text(
    """INSERT INTO usage_counters(workspace_id, period, metric, value)
       VALUES (:ws, date_trunc('month', now())::date, 'fetch_requests', 1)
       ON CONFLICT (workspace_id, period, metric)
       DO UPDATE SET value = usage_counters.value + 1, updated_at = now()"""
)


def _fetchable(row: Any) -> bool:
    """Whether the resource is there, still an article, not deleted, with no original yet: worth a request."""
    return (
        row is not None
        and row.type == "article"
        and row.source_artifact_id is None
        and row.deleted_at is None
        and row.library_state != "deleted"
    )


def warc_record(page: fetch.Page, started: datetime) -> bytes:
    """The page as one WARC 1.1 resource record (ADR-050 point 3): the final address, the time the fetch began, the
    reply's media type with its charset, then the body as fetched (its codings undone)."""
    media = page.media_type or "application/octet-stream"
    if page.media_type and page.charset and set(page.charset) <= TOKEN:
        media += f"; charset={page.charset}"
    fields = [
        "WARC/1.1",
        "WARC-Type: resource",
        f"WARC-Record-ID: <urn:uuid:{uuid.uuid4()}>",
        f"WARC-Date: {started.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}",
        f"WARC-Target-URI: {quote(page.url, safe=URI_SAFE)}",
        f"Content-Type: {media}",
        f"Content-Length: {len(page.body)}",
    ]
    return "\r\n".join(fields).encode("ascii") + b"\r\n\r\n" + page.body + b"\r\n\r\n"


def _scope(conn: Connection, ws: UUID) -> None:
    """The transaction scoped to the job's workspace (row security)."""
    conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})


def _ended(ws: UUID, item: UUID, resource: UUID) -> jobs.WriteBack:
    return lambda w: pipeline.end_fetch(w, ws, item, resource, blocked=False)


def _blocked(ws: UUID, item: UUID, resource: UUID, code: str) -> worker.Block:
    return worker.Block(code, write=lambda w: pipeline.end_fetch(w, ws, item, resource, blocked=True))


def _kept(config: AppConfig, ws: UUID, item: UUID, resource: UUID, record: bytes) -> jobs.WriteBack:
    """The record stored and the resource pointing at it, when the resource still wants it; the item ends either way."""

    def write(w: jobs.Writes) -> None:
        pipeline.lock_save(w, ws, item)
        if _fetchable(w.execute(LOCK_RESOURCE, {"ws": ws, "id": resource}).one_or_none()):
            stored = storage.put(w, config, ws, record, WARC)
            w.execute(ATTACH, {"ws": ws, "id": resource, "artifact": stored.id})
        pipeline.end_fetch(w, ws, item, resource, blocked=False)

    return write


Get = Callable[..., fetch.Page]  # fetch.fetch's signature: (config, url, *, accept, timeout, trust)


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
    if row is None or row.saved == "cancelled" or row.original_url is None or not _fetchable(row):
        return worker.Done(write=_ended(ws, item, resource))
    with engine.begin() as conn:
        _scope(conn, ws)
        conn.execute(COUNT, {"ws": ws})
    started = datetime.now(UTC)
    try:
        page = get(config, row.original_url, accept=ACCEPT, timeout=TIMEOUT, trust=trust)
    except fetch.Refused as refused:
        return _blocked(ws, item, resource, refused.reason)
    except fetch.Failed as failed:
        code = f"http_{failed.status}" if failed.reason == "http_status" else failed.reason
        transient = failed.reason in TRANSIENT or (
            failed.reason == "http_status" and failed.status in TRANSIENT_STATUSES
        )
        if transient and job.attempt < job.max_attempts:
            after = None if failed.retry_after is None else timedelta(seconds=failed.retry_after)
            return worker.Retry(code, after)
        return _blocked(ws, item, resource, code)
    if lost.is_set():
        return worker.Drop("lease lost while fetching")
    return worker.Done(write=_kept(config, ws, item, resource, warc_record(page, started)))


def handler(
    config: AppConfig, engine: Engine | None = None, *, trust: Path | None = None, fake: Get | None = None
) -> worker.Handler:
    """The worker's handler of fetch jobs; its own engine, as the worker's, unless given. `trust`: a test's
    certificates, in place of the system's; `fake`: the end-to-end tests' stand-in for the web, in place of the
    fetcher (tests/e2e/backend.py), never set by the worker process (cli.py)."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    get = fetch.fetch if fake is None else fake
    return worker.Handler(lambda job, lost: run(calls, config, job, lost, trust=trust, get=get))
