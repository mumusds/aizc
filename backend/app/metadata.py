"""The metadata stage (ADR-081 point 1): a website saved from a link has its page read for its title and description.

The save queues one metadata job (pipeline.METADATA) for each website it makes with an original link; migration 0003
queues one for each such website an earlier save left partial. The receipt does not wait for it. An attempt:

1. reads the resource and the link to fetch: the one the earliest item that made it was written with
   (ingestion_items.input_url: the fetcher judges an address as it was given, ADR-047 point 2), else, no such item
   left, its original link. A resource gone, no longer a website or with no original link is not fetched, and nothing
   is written;
2. counts the request (usage_counters fetch_requests, this month) in a transaction of its own, before anything is sent,
   as the fetch job does (fetching.COUNT, ADR-050 point 2), and checks the job still holds its lease at its end;
3. fetches the link through app.fetch (and the egress proxy when one is set) as the fetch job does: the same bounds,
   time and redirects (fetching.ACCEPT, TIMEOUT); a video is not read (D09);
4. reads a reply in HTML through the cleaning's own entry (extract, in the parsing child, ADR-055), given a WARC record
   made in memory as the fetch job makes one (fetching.warc_record); nothing is kept: no original, no version;
5. ends. Read: the resource's title, when it is still the link it was saved with, becomes the page's (none when the
   page gave none, extracting.page_title), page_description is the page's own description or null, content_language
   the page's language when it gave one; the resource is ready, its revision one more. Read nothing (not HTML, a
   video): ready all the same (pipeline.READY). A transient failure of the fetch (fetching.TRANSIENT,
   TRANSIENT_STATUSES) or a child out of time (extracting.RETRIED) waits for another attempt while attempts are left;
   any other failure, and one on the last attempt, fails the job with its code, and the resource is ready in the
   transaction it fails in (pipeline's when_failed).

Each write is for a resource still a website (its type checked in the statement): one changed meanwhile is left as it
is.
"""

import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, TextClause, text

from app import extracting, fetch, fetching, jobs, pipeline, worker
from app.config import AppConfig
from app.content import sandbox
from app.content.canonical import Invalid
from app.db import WORKSPACE_SETTING

HTML = frozenset({"text/html", "application/xhtml+xml"})  # what the extract entry reads (content.page.HTML)
# The resource and the link to fetch: the earliest item's that made it, as written, else its original link.
READ = text(
    """SELECT r.type, r.source_kind, r.original_url,
              (SELECT i.input_url FROM ingestion_items i
               WHERE i.workspace_id = r.workspace_id AND i.resource_id = r.id AND i.input_url IS NOT NULL
               ORDER BY i.created_at, i.ordinal, i.id LIMIT 1) AS written
       FROM resources r WHERE r.workspace_id = :ws AND r.id = :id"""
)
# What the page gives the website (extracting.READ_PAGE: its title when still the link, its language, ready).
DESCRIBE = text(
    f"""UPDATE resources SET page_description = :description, {extracting.READ_PAGE}
        WHERE workspace_id = :ws AND id = :id AND type = 'website'"""  # noqa: S608  # only the constant is put in
)


def _scope(conn: Connection, ws: UUID) -> None:
    """The transaction scoped to the job's workspace (row security)."""
    conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})


def _counted(engine: Engine, job: jobs.Claimed) -> bool:
    """The attempt counted in a transaction of its own, kept only when the job is found still to hold its lease at its
    end (the job's row held first, as fetching._counted holds it); False, with nothing written, when it does not."""
    ws = job.workspace_id
    try:
        with engine.begin() as conn:
            _scope(conn, ws)
            conn.execute(fetching.COUNT, {"ws": ws})
            conn.execute(fetching.LOCK_JOB, {"ws": ws, "id": job.id})
            if conn.execute(jobs.STILL_HELD, {"ws": ws, "id": job.id, "token": job.lease_token}).one_or_none() is None:
                raise jobs.LeaseLost  # the transaction rolled back as it leaves
    except jobs.LeaseLost:
        return False
    return True


def _written(statement: TextClause, params: dict[str, Any]) -> jobs.WriteBack:
    def write(w: jobs.Writes) -> None:
        w.execute(statement, params)

    return write


def _ready(ws: UUID, resource: UUID) -> jobs.WriteBack:
    """Read nothing: the website ready, its title still the link, no description."""
    return _written(pipeline.READY, {"ws": ws, "id": resource})


def _described(ws: UUID, resource: UUID, found: dict[str, Any], made: dict[str, Any], saved: str) -> jobs.WriteBack:
    """Read: the page's title when the resource's is still the link it was saved with, its description, its language;
    ready."""
    page = {"ws": ws, "id": resource, "language": made["language"], "saved": saved,
            "title": extracting.page_title(made), "description": found["description"]}  # fmt: skip
    return _written(DESCRIBE, page)


def run(
    engine: Engine,
    config: AppConfig,
    job: jobs.Claimed,
    lost: threading.Event,
    *,
    trust: Path | None = None,
    get: fetching.Get = fetch.fetch,
) -> worker.Outcome:
    ws, resource = job.workspace_id, UUID(str(job.payload["resource_id"]))
    with engine.begin() as conn:
        _scope(conn, ws)
        row = conn.execute(READ, {"ws": ws, "id": resource}).one_or_none()
    if row is None or row.type != "website" or row.original_url is None:
        return worker.Done()
    link: str = row.written if row.written is not None else row.original_url
    if lost.is_set() or not _counted(engine, job) or lost.is_set():  # lost before the count, or while it waited
        return worker.Drop("lease lost before the request")
    started = datetime.now(UTC)
    try:  # the link as written: the fetcher judges an address as it was given (ADR-047 point 2)
        page = get(
            config, link, accept=fetching.ACCEPT, timeout=fetching.TIMEOUT, trust=trust, unwanted=fetching.UNWANTED
        )
    except fetch.Refused as refused:
        return worker.Fail(refused.reason)
    except fetch.Failed as failed:
        if failed.reason == "unwanted_media":
            return worker.Done(write=_ready(ws, resource))  # a video: its link only (D09)
        code = f"http_{failed.status}" if failed.reason == "http_status" else failed.reason
        transient = failed.reason in fetching.TRANSIENT or (
            failed.reason == "http_status" and failed.status in fetching.TRANSIENT_STATUSES
        )
        if transient and job.attempt < job.max_attempts:
            return worker.Retry(code, fetching.wait(job, failed.retry_after))
        return worker.Fail(code)
    if lost.is_set():
        return worker.Drop("lease lost while fetching")
    if page.media_type not in HTML:
        return worker.Done(write=_ready(ws, resource))
    record = fetching.warc_record(page, fetch.request_uri(config, page.url), started)
    try:
        found = sandbox.run("extract", record, extracting.WALL_S)
    except sandbox.Failed as failed:
        return worker.Retry(failed.code) if failed.code in extracting.RETRIED else worker.Fail(failed.code)
    if lost.is_set():
        return worker.Drop("lease lost while the page was read")
    try:
        made, _ = extracting.document(found, row.source_kind)
    except Invalid as wrong:
        return worker.Fail(wrong.code)
    saved = pipeline.title_of({}, "", link)  # the title the save gave it (pipeline._resource)
    return worker.Done(write=_described(ws, resource, found, made, saved))


def handler(
    config: AppConfig, engine: Engine | None = None, *, trust: Path | None = None, fake: fetching.Get | None = None
) -> worker.Handler:
    """The worker's handler of metadata jobs; its own engine, as the worker's, unless given. `trust`: a test's
    certificates, in place of the system's; `fake`: the end-to-end tests' stand-in for the web, in place of the
    fetcher (tests/e2e/backend.py), never set by the worker process (cli.py)."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    get = fetch.fetch if fake is None else fake
    return worker.Handler(lambda job, lost: run(calls, config, job, lost, trust=trust, get=get))
