"""The image stage (T006 slice 9, ADR-070): the images of a page's current version archived, its blocks pointed at them.

The structure job queues one images job (queue) in the transaction that ends it, succeeded or failed, so the two never
race for the current version. An attempt:

1. reads the resource's current version (none, or the resource gone: nothing to do), and the addresses (`attrs.src`)
   of its images still missing, in document order, each once, MAX_IMAGES at most;
2. fetches them one by one outside any transaction, each counted in fetch_requests first in a transaction of its own
   (attempts that fail count too), through app.fetch (its address checks, egress rules and bounds: 10 MiB), each
   within TIMEOUT and all within FETCH_TIME (the worker's step bounds the job with its write-back). An image is taken
   when the reply is 2xx and its first bytes are one of the five kinds the reader shows (getAsset's inline ones); its
   media type is the kind found, never the reply's. Taken ones add up in document order to MAX_TOTAL at most: one
   that does not fit is left, later ones that fit are taken. A lost lease stops it, nothing written;
3. ends, under the resource's lock, on the version current then (maybe not the one read), unless that version has
   a structure job not ended (one queued after it was made current again: ADR-084 point 4, C5-03), whose end queues
   the images job that does it (structuring.pending): nothing is written. Each of its blocks still
   missing whose address was taken has the image stored (storage.put) and is made archived, pointing at it, its
   content hash made again; a quarantined content is left. When a block changed, the document is checked whole and
   kept as a new version made current (validated, by the parser, the same original; the version's hash its source
   hash, its parser version, its pipeline version and ` images/1`; its cleaning report), the resource's revision one
   more; the version there under that key is used again. version_artifacts holds its original and every image it
   has archived, earlier ones too (docs/06: the collector reads that table, not documents).

An image not taken stays missing, its address kept, and is not tried again by this job. A store unavailable or
corrupt rolls the write-back back, and the job is tried again.
"""

import copy
import json
import threading
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any, cast
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app import annotating, fetch, jobs, storage, worker
from app.config import AppConfig
from app.content import canonical
from app.db import WORKSPACE_SETTING

IMAGES = "images"
STEP = "images/1"  # the dedupe key's pipeline version (docs/09 section 3), added to the version's pipeline version
MAX_IMAGES = 100  # addresses fetched by one job
MAX_TOTAL = 50 * 1024 * 1024  # the images of a resource together (docs/09 section 5); each is fetch.MAX_BODY at most
TIMEOUT = 30.0  # seconds, one image
FETCH_TIME = 300.0  # seconds, all of them: the worker's step (10 minutes) holds the write-back too
ACCEPT = "image/avif,image/webp,image/png,image/jpeg,image/gif;q=0.9,*/*;q=0.5"

CURRENT = """SELECT v.id, v.canonical_ast, v.content_hash, v.raw_artifact_id, v.parser_version, v.pipeline_version,
                    v.cleaning_report
             FROM resources r JOIN content_versions v ON v.workspace_id = r.workspace_id AND v.id = r.current_version_id
             WHERE r.workspace_id = :ws AND r.id = :id"""
READ = text(CURRENT)
LOCK = text(CURRENT + " FOR UPDATE OF r")
COUNT = text(
    """INSERT INTO usage_counters(workspace_id, period, metric, value)
       VALUES (:ws, date_trunc('month', now())::date, 'fetch_requests', 1)
       ON CONFLICT (workspace_id, period, metric)
       DO UPDATE SET value = usage_counters.value + 1, updated_at = now()"""
)
ADD_VERSION = text(
    """INSERT INTO content_versions(workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash,
                                   source_hash, parser_version, pipeline_version, cleaning_report, status, author_kind)
       VALUES (:ws, :resource, :artifact, CAST(:ast AS jsonb), :hash, :source, :parser, :pipeline,
               CAST(:report AS jsonb), 'validated', 'parser')
       ON CONFLICT (workspace_id, resource_id, source_hash, parser_version, pipeline_version) DO NOTHING
       RETURNING id"""
)
SAME_VERSION = text(
    """SELECT id FROM content_versions
       WHERE workspace_id = :ws AND resource_id = :resource AND source_hash = :source
         AND parser_version = :parser AND pipeline_version = :pipeline"""
)
REGISTER = text(
    """INSERT INTO version_artifacts(workspace_id, version_id, artifact_id, role)
       VALUES (:ws, :version, :artifact, :role) ON CONFLICT DO NOTHING"""
)
MAKE_CURRENT = text(
    """UPDATE resources SET current_version_id = :version, revision = revision + 1, updated_at = now()
       WHERE workspace_id = :ws AND id = :id"""
)

FIELDS: dict[str, jobs.Kind] = {"resource_id": "uuid", "version_id": "uuid"}
jobs.register(jobs.JobType(IMAGES, FIELDS, frozenset(FIELDS)))


@dataclass(frozen=True)
class Image:
    data: bytes
    media_type: str


# A resource's type: a document's images are never fetched, loading them would tell their sites that a private file
# was opened (ADR-083 point 3). Its row locked: a refresh, which takes it shared (api.resources), queues its images job
# before this looks at them, or after (ADR-084 point 4, C5-03-01-A).
KIND = text("SELECT type FROM resources WHERE workspace_id = :ws AND id = :id FOR UPDATE")
# The resource's latest images job, whatever version it was queued for, its row locked, as refreshResource takes it
# (ADR-071 point 2), by a statement of its own after KIND's: it sees what was committed while that one waited, and a
# wait for this lock ends with the row as it is then (a worker's claim of it).
LATEST = text(
    """SELECT id, state, created_at FROM jobs
       WHERE workspace_id = :ws AND type = :type AND payload->>'resource_id' = :id
       ORDER BY created_at DESC, id DESC LIMIT 1 FOR UPDATE"""
)
WAITING = frozenset({"queued", "retry_wait", "blocked"})  # a job yet to read the version: it reads it when it runs


def key(version: Any, after: Any) -> str:
    """An images job's dedupe key: the stage, the version, the step, and the resource's latest images job before it
    (its id, or none): refreshResource's (ADR-071 point 2) and a structure job's end's alike, so the two queue one."""
    return f"{IMAGES}:{version}:{STEP}:after:{'none' if after is None else after}"


def queue(w: jobs.Writes, ws: UUID, resource: UUID, version: UUID) -> None:
    """The images job of a resource, after the structure job of its version ended (ADR-070 point 1); none for a
    document (an uploaded file's: its images are not fetched, ADR-083 point 3), nor while the resource's latest images
    job is yet to run (LATEST: it reads the version current when it runs). After one running or ended, which may have
    done another version or left this one to a structure job not ended then (C5-03: one queued again after another, or
    retried in place), or none, one is queued, its key after it, later than it in the jobs' order (ADR-084 point 4,
    C5-03-01-B: this transaction may have begun before that one was queued)."""
    if w.execute(KIND, {"ws": ws, "id": resource}).scalar_one_or_none() == "document":
        return
    latest = w.execute(LATEST, {"ws": ws, "type": IMAGES, "id": str(resource)}).one_or_none()
    if latest is not None and latest.state in WAITING:
        return
    payload = {"resource_id": str(resource), "version_id": str(version)}
    after, later_than = (None, None) if latest is None else (latest.id, latest.created_at)
    jobs.enqueue(w, ws, IMAGES, payload, dedupe_key=key(version, after), later_than=later_than)


def kind(data: bytes) -> str | None:
    """The media type of an image the reader shows, by its first bytes; None for anything else."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"avif", b"avis"):
        return "image/avif"
    return None


def missing(blocks: list[Any]) -> Iterator[tuple[dict[str, Any], str]]:
    """Each image block still missing that has an address, with it, in document order."""
    for block in canonical.walk(blocks):
        attrs = block["attrs"]
        if block["type"] == "image" and attrs.get("image_state") == "missing" and isinstance(attrs.get("src"), str):
            yield cast(dict[str, Any], block), attrs["src"]  # the document's own block, to change in place


def _scope(conn: Connection, ws: UUID) -> None:
    conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})


def _got(config: AppConfig, src: str, timeout: float) -> Image | None:
    try:
        page = fetch.fetch(config, src, accept=ACCEPT, timeout=timeout)
    except (fetch.Refused, fetch.Failed):
        return None
    media_type = kind(page.body)  # the fetcher gives a 2xx reply's body only
    return Image(page.body, media_type) if media_type is not None else None


def _fetched(engine: Engine, config: AppConfig, ws: UUID, wanted: list[str], lost: threading.Event) -> dict[str, Image]:
    """The images taken, by address (point 2); raises jobs.LeaseLost when the lease is lost meanwhile."""
    taken: dict[str, Image] = {}
    total = 0
    end = time.monotonic() + FETCH_TIME
    for src in wanted:
        left = end - time.monotonic()
        if left <= 0:
            break
        if lost.is_set():
            raise jobs.LeaseLost
        with engine.begin() as conn:
            _scope(conn, ws)
            conn.execute(COUNT, {"ws": ws})
        image = _got(config, src, min(TIMEOUT, left))
        if image is not None and total + len(image.data) <= MAX_TOTAL:
            taken[src] = image
            total += len(image.data)
    if lost.is_set():
        raise jobs.LeaseLost
    return taken


def _kept(config: AppConfig, ws: UUID, resource: UUID, taken: Mapping[str, Image]) -> jobs.WriteBack:
    """The images taken stored and pointed at, in a new version of the version current then (point 3)."""

    def write(w: jobs.Writes) -> None:
        from app import structuring  # it imports this module: its jobs' chain, read when called

        row = w.execute(LOCK, {"ws": ws, "id": resource}).one_or_none()
        if row is None or structuring.pending(w, ws, row.id):  # its structure job's end queues one (C5-03)
            return
        document = copy.deepcopy(row.canonical_ast)
        stored: dict[str, UUID | None] = {}
        for block, src in missing(document["blocks"]):
            if src not in taken:
                continue
            if src not in stored:
                image = taken[src]
                try:
                    stored[src] = storage.put(w, config, ws, image.data, image.media_type).id
                except storage.Quarantined:
                    stored[src] = None
            artifact = stored[src]
            if artifact is not None:
                block["attrs"] = {**block["attrs"], "image_state": "archived", "artifact_id": str(artifact)}
                block["content_hash"] = canonical.block_hash(block)
        if not any(stored.values()):
            return
        canonical.checked(document)
        params = {"ws": ws, "resource": resource, "source": row.content_hash, "parser": row.parser_version,
                  "pipeline": f"{row.pipeline_version} {STEP}"}  # fmt: skip
        written = {"artifact": row.raw_artifact_id, "ast": json.dumps(document),
                   "hash": canonical.document_hash(document), "report": json.dumps(row.cleaning_report)}  # fmt: skip
        made = w.execute(ADD_VERSION, params | written).scalar_one_or_none()
        version = made if made is not None else w.execute(SAME_VERSION, params).scalar_one()
        if row.raw_artifact_id is not None:
            w.execute(REGISTER, {"ws": ws, "version": version, "artifact": row.raw_artifact_id, "role": "source"})
        for kept in canonical.walk(document["blocks"]):
            if kept["type"] == "image" and kept["attrs"].get("image_state") == "archived":
                image_id = kept["attrs"]["artifact_id"]
                w.execute(REGISTER, {"ws": ws, "version": version, "artifact": image_id, "role": "image"})
        w.execute(MAKE_CURRENT, {"ws": ws, "id": resource, "version": version})
        annotating.relocate(w, ws, resource, version)  # the resource's annotations follow it (ADR-078)

    return write


def run(engine: Engine, config: AppConfig, job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    ws, resource = job.workspace_id, UUID(str(job.payload["resource_id"]))
    with engine.begin() as conn:
        _scope(conn, ws)
        row = conn.execute(READ, {"ws": ws, "id": resource}).one_or_none()
    if row is None:
        return worker.Done()
    wanted = list(dict.fromkeys(src for _, src in missing(row.canonical_ast["blocks"])))[:MAX_IMAGES]
    try:
        taken = _fetched(engine, config, ws, wanted, lost)
    except jobs.LeaseLost:
        return worker.Drop("lease lost while images were fetched")
    return worker.Done(write=_kept(config, ws, resource, taken))


def handler(config: AppConfig, engine: Engine | None = None) -> worker.Handler:
    """The worker's handler of images jobs; its own engine, as the worker's, unless given."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    return worker.Handler(lambda job, lost: run(calls, config, job, lost))
