"""The image stage (T006 slice 9, ADR-070): the images of a page's current version archived, its blocks pointed at them.

A structure job that ends queues one images job (queue) in the transaction that ends it, succeeded or failed, whether
the worker or the reaper ends it: a job of that job's save (cancelled with it, ADR-040; none for a save cancelled
already), after the resource's latest images job (so that a structure job an administrator retried, ending again,
queues one more). Every transition that ends an images job takes its save's row first (_save_first,
jobs.JobType.first), as a cancel of the save takes it before its jobs' rows and the resources it made (review round 2
F02). An attempt:

1. does nothing when its save is cancelled (the job failed for good, which a cancel leaves as it was, and an
   administrator retried it after: review round 2 F01; the slice 10 port's review round 4 F01); reads the resource's
   current version: none, or the resource gone, leaves nothing to do; nor does a structure job of the resource under
   way (queued, running, waiting), of no save or of a save not cancelled: its end queues another images job, and the
   two never race for the current version (review round 1 F08; one of a cancelled save writes nothing and queues
   none, the slice 10 port's review round 3 F02). The version its result would have (its key: the version's hash, its
   parser version, its pipeline version and ` images/1`) there already is made current when it is validated (nothing
   fetched), else fails the job (NOT_VALIDATED), as an extraction's and a structure job's;
2. finds the addresses (`attrs.src`) of its images still missing, in document order, each once, MAX_IMAGES at most,
   and fetches them one by one outside any transaction: each counted in fetch_requests first, in a transaction of its
   own that holds the job's row and checks its lease, the database's and the heartbeat's (`lost`), after the count
   (the page fetch's way, app.fetching: attempts that fail count too); each wait in it, for the counter's row and for
   the job's, within what is left of FETCH_TIME as it begins, each lock and the statement as a whole, a wait that
   outlasts it rolling the count back (review round 2 F05, F06; round 5 F02); the heartbeat looked at again before the
   request;
   through app.fetch (its address checks, egress rules and bounds: 10 MiB), its lease checked as each request is
   written, a redirect's too (fetching._leased), a video not asked for nor read (D09); each within TIMEOUT and all
   within FETCH_TIME (the worker's step bounds the job with its write-back). An image is taken when the reply is 2xx
   and its first bytes are one of the five kinds the reader shows (getAsset's inline ones); its media type is the kind
   found, never the reply's. The images a version has archived and those taken add up, in document order, to
   MAX_TOTAL at most (docs/09 section 5, a resource's images): one that does not fit is left, later ones that fit are
   taken. A lost lease stops it, nothing written;
3. ends under the resource's row lock, taken alone and the version read after it (READ COMMITTED: a join locked with
   it would lose the row when another transaction changed the version it waited for, review round 1 F07), on the
   version current then (maybe not the one read): nothing while a structure job of the resource is under way (1),
   whether it was so already (its row locked before the resource's, a failed one's too: an administrator's retry of it
   waits for the write-back, or the write-back for the retry, review round 2 F04) or was queued while the write-back
   waited for the resource (an extraction's); then the job's row is taken (FOR KEY SHARE: an administrator's action
   on the job waits for the write-back, the heartbeat's renewal does not) and the lease checked under it, nothing
   stored when it is gone (review round 4 F01, round 5 F01); the
   version its key has made current when there is one, validated (else the write-back raises, and the next attempt
   fails the job); else each of its blocks still missing whose address was taken, as far as MAX_TOTAL lets it (that
   version's archived images counted), has the image stored (storage.put; none once the heartbeat gave the lease up)
   and is made archived, pointing at it, its
   content hash made again; a quarantined content is left. When a block changed, the document is checked whole and
   kept as a new version made current (validated, by the parser, the same original; the version's hash its source
   hash, its parser version, its pipeline version and ` images/1`; its cleaning report), the resource's revision one
   more, its time the write-back's after the lock. version_artifacts holds its original and every image it has
   archived, earlier ones too (docs/06: the collector reads that table, not documents).

An image not taken stays missing, its address kept, and is not tried again by this job. A store unavailable or
corrupt rolls the write-back back, and the job is tried again.
"""

import contextlib
import copy
import json
import math
import threading
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any, cast
from uuid import UUID

from sqlalchemy import Connection, Engine, Row, text
from sqlalchemy.exc import OperationalError

from app import fetch, fetching, jobs, links, storage, worker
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
NOT_VALIDATED = "version_not_validated"  # the result's key held by a version not validated (as extracting's)

CURRENT = text("SELECT current_version_id FROM resources WHERE workspace_id = :ws AND id = :id")
LOCK_RESOURCE = text("SELECT current_version_id FROM resources WHERE workspace_id = :ws AND id = :id FOR UPDATE")
VERSION = text(
    """SELECT canonical_ast, content_hash, raw_artifact_id, parser_version, pipeline_version, cleaning_report
       FROM content_versions WHERE workspace_id = :ws AND id = :id"""
)
# A structure job of the resource not ended, of no save or of a save not cancelled: the images wait for its end, which
# queues them again (ADR-070 point 1). One of a cancelled save (failed for good, which a cancel leaves as it was, then
# retried by an administrator) writes nothing and queues no images job when it ends (structuring, point 1): waited
# for, the images an images job of no save (ADR-071; a resource's jobs are of the save that made it, or of none)
# fetched were dropped, and none was queued again (T006 slice 10 port, review round 3 F02). An images job of that
# cancelled save does nothing itself (CANCELLED).
STRUCTURING = text(
    """SELECT 1 FROM jobs j WHERE j.workspace_id = :ws AND j.type = 'structure' AND j.payload->>'resource_id' = :id
         AND j.state IN ('queued', 'running', 'retry_wait', 'blocked')
         AND NOT EXISTS (SELECT 1 FROM ingestions g WHERE g.workspace_id = j.workspace_id AND g.id = j.ingestion_id
                           AND g.state = 'cancelled') LIMIT 1"""
)
LATEST = text(
    """SELECT id FROM jobs WHERE workspace_id = :ws AND type = 'images' AND payload->>'resource_id' = :id
       ORDER BY created_at DESC, id DESC LIMIT 1"""
)
# Locked before the resource and held to the commit, the resource's structure jobs that are, or may be again, under way
# (an administrator retries a failed one): a retry waits for the write-back, or the write-back for the retry, and
# STRUCTURING_NOW, read after the resource's lock, sees them as they are then (review round 2 F04). After the save's
# row, as a structure job's write-back takes them (structuring.LOCK_SAVE, then its job's row). FOR KEY SHARE, as
# HOLD_JOB: an administrator's action (admin_job_action takes the row FOR UPDATE) waits for it, a structure job's
# heartbeat, its write-back and its end (FOR NO KEY UPDATE) do not (review round 7 F01: held FOR SHARE to the commit,
# the row of one under way held its renewal while the write-back, ended there, took its own job's row, which an
# administrator's action held). Their states as locked: one under way (not failed) ends the write-back there, before the
# resource is waited for (review round 6 F01). One of a cancelled save is not among them, as STRUCTURING has it: it
# writes nothing and queues no images job (the slice 10 port's review round 3 F02, moved onto this write-back as that
# port went onto the slice 9 port's last head). Only the jobs' rows are locked, the saves' are read.
LOCK_STRUCTURING = text(
    """SELECT j.id, j.state FROM jobs j
       WHERE j.workspace_id = :ws AND j.type = 'structure' AND j.payload->>'resource_id' = :id
         AND j.state IN ('queued', 'running', 'retry_wait', 'blocked', 'failed')
         AND NOT EXISTS (SELECT 1 FROM ingestions g WHERE g.workspace_id = j.workspace_id AND g.id = j.ingestion_id
                           AND g.state = 'cancelled')
       ORDER BY j.id FOR KEY SHARE OF j"""
)
# The same jobs read again once the resource is locked, not locked: one LOCK_STRUCTURING did not lock (queued as the
# write-back waited for the resource, failed by then or not) ends the write-back, as one under way does; a failed one
# an administrator could retry as the images are stored, not waiting for the write-back (review round 8 F02). One of a
# cancelled save is not among them (LOCK_STRUCTURING).
STRUCTURING_NOW = text(
    """SELECT j.id, j.state FROM jobs j
       WHERE j.workspace_id = :ws AND j.type = 'structure' AND j.payload->>'resource_id' = :id
         AND j.state IN ('queued', 'running', 'retry_wait', 'blocked', 'failed')
         AND NOT EXISTS (SELECT 1 FROM ingestions g WHERE g.workspace_id = j.workspace_id AND g.id = j.ingestion_id
                           AND g.state = 'cancelled')"""
)
SAVE_STATE = text("SELECT state FROM ingestions WHERE workspace_id = :ws AND id = :id")
# The job queued made the resource's latest by created_at, just after the latest before it, when the transaction's start
# (the column's default) is not after it (ADR-071 point 2): a user's retry that began before the job it is after was
# queued, or a structure job's end (queue) after a clock set back (the T006 slice 10 port's review round 5 F02: the job
# it is after stayed the latest, and a retry after it answered this one, ended, ever after).
LATER = text(
    """UPDATE jobs SET created_at = o.last + interval '1 microsecond',
                      updated_at = greatest(jobs.updated_at, o.last + interval '1 microsecond')
       FROM (SELECT max(created_at) AS last FROM jobs
             WHERE workspace_id = :ws AND type = 'images' AND payload->>'resource_id' = :id AND id <> :job) o
       WHERE jobs.workspace_id = :ws AND jobs.id = :job AND jobs.created_at <= o.last"""
)
# The job's save, its row locked first by every transition that ends the job (_save_first), as a cancel takes it before
# its jobs' rows and the resources it made: the write-back never holds the resource while a cancel that holds the job's
# row waits for it (review round 2 F02).
LOCK_SAVE = text(
    """SELECT g.id FROM ingestions g JOIN jobs j ON j.workspace_id = g.workspace_id AND j.ingestion_id = g.id
       WHERE j.workspace_id = :ws AND j.id = :job FOR SHARE OF g"""
)
# The job's save cancelled: its job, failed for good (a cancel leaves it so) and retried by an administrator after,
# does nothing (review round 2 F01; the slice 10 port's review round 4 F01: with a structure job of that save, retried
# with it, no longer waited for, it fetched and made a version of a cancelled save's resource).
CANCELLED = text(
    """SELECT 1 FROM jobs j JOIN ingestions g ON g.workspace_id = j.workspace_id AND g.id = j.ingestion_id
       WHERE j.workspace_id = :ws AND j.id = :job AND g.state = 'cancelled'"""
)
# The job's row, held by the write-back from once the resource is taken to the commit (_still_held, review round 4 F01):
# FOR KEY SHARE, which an administrator's action on the job (admin_job_action takes its row FOR UPDATE) waits for and
# the heartbeat's renewal (jobs.LOCK, FOR NO KEY UPDATE) does not. Held FOR NO KEY UPDATE, it kept the lease from being
# renewed while the images were stored, which may wait for other transactions' artifacts rows: the heartbeat gave the
# lease up meanwhile and the images after were stored all the same (review round 5 F01).
HOLD_JOB = text("SELECT 1 FROM jobs WHERE workspace_id = :ws AND id = :id FOR KEY SHARE")
# The bound on each of the count's waits (_counted): lock_timeout is timed per lock taken, and one statement may take
# several in turn (the counters' table, then the counter's row, which several transactions may hold one after another),
# so the statement's own time is bounded too, by the same time left (review round 5 F02). A statement it ends is
# cancelled (QUERY_CANCELED).
BOUND = text("SELECT set_config('lock_timeout', :left, true), set_config('statement_timeout', :left, true)")
QUERY_CANCELED = "57014"
ARCHIVED = text("SELECT COALESCE(sum(size_bytes), 0) FROM artifacts WHERE workspace_id = :ws AND id = ANY(:ids)")
SAME_KEY = """SELECT id, status FROM content_versions
              WHERE workspace_id = :ws AND resource_id = :resource AND source_hash = :source
                AND parser_version = :parser AND pipeline_version = :pipeline"""
SAME_VERSION = text(SAME_KEY)
LOCK_SAME_VERSION = text(SAME_KEY + " FOR UPDATE")
ADD_VERSION = text(
    """INSERT INTO content_versions(workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash,
                                   source_hash, parser_version, pipeline_version, cleaning_report, status, author_kind)
       VALUES (:ws, :resource, :artifact, CAST(:ast AS jsonb), :hash, :source, :parser, :pipeline,
               CAST(:report AS jsonb), 'validated', 'parser')
       RETURNING id"""
)
REGISTER = text(
    """INSERT INTO version_artifacts(workspace_id, version_id, artifact_id, role)
       VALUES (:ws, :version, :artifact, :role) ON CONFLICT DO NOTHING"""
)
MAKE_CURRENT = text(
    """UPDATE resources SET current_version_id = :version, revision = revision + 1, updated_at = statement_timestamp()
       WHERE workspace_id = :ws AND id = :id"""
)

FIELDS: dict[str, jobs.Kind] = {"resource_id": "uuid", "version_id": "uuid"}


def _save_first(w: jobs.Writes, ws: UUID, job: UUID) -> None:
    """The job's save's row, locked first by every transition that ends the job (jobs.JobType.first, LOCK_SAVE)."""
    w.execute(LOCK_SAVE, {"ws": ws, "job": job})


jobs.register(jobs.JobType(IMAGES, FIELDS, frozenset(FIELDS), first=_save_first))


@dataclass(frozen=True)
class Image:
    data: bytes
    media_type: str


def queue(w: jobs.Writes, ws: UUID, resource: UUID, version: UUID, ingestion: UUID | None) -> None:
    """The images job of a resource, after a structure job of `version` ended (ADR-070 point 1): a job of that job's
    save (`ingestion`), none when the save was cancelled; its key after the resource's latest images job, none when
    that key is taken already; made the latest (LATER)."""
    if ingestion is not None and w.execute(SAVE_STATE, {"ws": ws, "id": ingestion}).scalar_one_or_none() == "cancelled":
        return
    latest = w.execute(LATEST, {"ws": ws, "id": str(resource)}).scalar_one_or_none()
    payload = {"resource_id": str(resource), "version_id": str(version)}
    key = f"{IMAGES}:{version}:{STEP}:after:{latest or 'none'}"
    queued = jobs.enqueue_unless_taken(w, ws, IMAGES, payload, dedupe_key=key, ingestion_id=ingestion)
    if queued is not None:
        w.execute(LATER, {"ws": ws, "id": str(resource), "job": queued})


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


def _key(ws: UUID, resource: UUID, row: Row[Any]) -> dict[str, Any]:
    """The key of the version made from `row` (docs/09 section 3)."""
    return {"ws": ws, "resource": resource, "source": row.content_hash, "parser": row.parser_version,
            "pipeline": f"{row.pipeline_version} {STEP}"}  # fmt: skip


def _archived(conn: Connection | jobs.Writes, ws: UUID, document: Mapping[str, Any]) -> int:
    """The bytes of the images `document` has archived, each once."""
    ids = {str(block["attrs"]["artifact_id"]) for block in canonical.walk(document["blocks"])
           if block["type"] == "image" and block["attrs"].get("image_state") == "archived"}  # fmt: skip
    return int(conn.execute(ARCHIVED, {"ws": ws, "ids": sorted(ids)}).scalar_one())


def _got(config: AppConfig, src: str, timeout: float, sending: fetch.Sending) -> Image | None:
    try:
        page = fetch.fetch(config, src, accept=ACCEPT, timeout=timeout, unwanted=fetching.UNWANTED, sending=sending,
                           unwanted_url=links.video_page)  # fmt: skip
    except (fetch.Refused, fetch.Failed):
        return None
    media_type = kind(page.body)  # the fetcher gives a 2xx reply's body only
    return Image(page.body, media_type) if media_type is not None else None


class _Late(Exception):
    """The count's time ran out within its transaction (rolled back as it leaves): nothing counted."""


def _counted(engine: Engine, job: jobs.Claimed, end: float, lost: threading.Event) -> float | None:
    """One request counted, in a transaction of its own that holds the job's row and finds the lease still held after
    the count, by the database and by the heartbeat (`lost`, review round 2 F06), as fetching._counted. Each of its
    statements that waits, the counter's row's and the job's, is within what is left until `end` (time.monotonic())
    as it begins (review round 2 F05: a wait's lock_timeout is its own, and the first one's would let the two add up
    past `end`), its locks each (lock_timeout) and the statement as a whole (statement_timeout: one statement may wait
    for several locks in turn, each within its own lock_timeout, review round 5 F02), so together they end by `end`,
    give or take the round trip that set the last bound; and the time left is looked at before each statement's bound
    is set, again once it is set, just before the statement (review round 4 F02: setting it may take the rest), and
    before the commit, a lock got at once included (review round 3 F02). The seconds left as it commits; None, nothing
    counted, when one wait outlasts them (review round 1 F09: a lock not got, or the statement cancelled once its
    bound is past) or none is left; LeaseLost, nothing counted, when the lease is gone. A statement cancelled before
    its bound is past (not by it) is raised: told by when its error came back, before the rollback and the
    connection's return (review round 6 F02: told after them, a slow rollback took an operator's cancel for the
    bound's), against its bound counted from once the bound is set, as the statement is sent (review round 7 F03:
    counted from before, the setting's round trip was taken for the statement's time). Each statement under a bound is
    told against its own: the bound in force as it is sent, counted from then; the second setting runs under the
    first bound, the lease's look under the last (review round 8 F01: told against the statement's before, a cancel
    past that one's bound and before its own was taken for the bound's). One whose error comes back within the reply's
    way back after the bound is taken as the bound's: the error says no more (57014 either way; its message is in the
    server's language). A cancel of anything but the count's statements (taking the connection, the commit) is raised
    (review round 7 F02)."""
    row = {"ws": job.workspace_id, "id": job.id}
    ms = 0  # the bound in force (statement_timeout, ms), set by BOUND; none before the first
    bound = math.inf  # the earliest the bound in force may cancel the statement under way (time.monotonic())
    failed: float | None = None  # when one of the count's statements failed, before the rollback (time.monotonic())
    try:
        with engine.begin() as conn:
            try:
                _scope(conn, job.workspace_id)
                # the UTC month's count (review round 1 F10), then the job's row
                for statement, params in ((fetching.COUNT, {"ws": job.workspace_id}), (fetching.LOCK_JOB, row)):
                    left = end - time.monotonic()  # as this statement's bound is set
                    if left <= 0:
                        raise _Late
                    # the setting runs under the bound before it, counted from as it is sent (review round 8 F01)
                    bound = time.monotonic() + ms / 1000 if ms else math.inf
                    ms = max(1, int(left * 1000))
                    conn.execute(BOUND, {"left": f"{ms}ms"})
                    now = time.monotonic()  # the statement is sent after this: its bound cancels it after now + ms
                    if end - now <= 0:  # as the statement begins: setting the bound took the rest
                        raise _Late
                    bound = now + ms / 1000
                    conn.execute(statement, params)
                bound = time.monotonic() + ms / 1000  # the lease's look, under the last bound, as it is sent
                if conn.execute(jobs.STILL_HELD, row | {"token": job.lease_token}).one_or_none() is None:
                    raise jobs.LeaseLost  # the transaction rolled back as it leaves
                if lost.is_set():
                    raise jobs.LeaseLost
                left = end - time.monotonic()  # as it commits
                if left <= 0:
                    raise _Late
            except OperationalError:
                failed = time.monotonic()  # as the error came back, not once the rollback is done (review round 6 F02)
                raise
    except _Late:
        return None
    except OperationalError as error:
        state = getattr(error.orig, "sqlstate", None)
        if state == jobs.LOCK_NOT_AVAILABLE or (state == QUERY_CANCELED and failed is not None and failed >= bound):
            return None
        raise
    return left


def _fetched(
    engine: Engine, config: AppConfig, job: jobs.Claimed, wanted: list[str], room: int, lost: threading.Event
) -> dict[str, Image]:
    """The images taken, by address, within `room` bytes in document order (point 2); raises jobs.LeaseLost when the
    lease is lost meanwhile."""
    taken: dict[str, Image] = {}
    end = time.monotonic() + FETCH_TIME

    def sending(url: str, deadline: float) -> contextlib.AbstractContextManager[None]:
        return fetching._leased(engine, job, lost, url, deadline)  # each request, a redirect's too (review round 1 F02)

    for src in wanted:
        if lost.is_set():
            raise jobs.LeaseLost
        # what the count's waits left (review round 1 F09), as it was committed: a request counted is asked for, the
        # commit's own time not taken off (review round 3 F02)
        left = _counted(engine, job, end, lost) if end - time.monotonic() > 0 else None
        if left is None:
            break
        if lost.is_set():  # given up as the count was committed: not asked for (review round 2 F06)
            raise jobs.LeaseLost
        image = _got(config, src, min(TIMEOUT, left), sending)
        if image is not None and len(image.data) <= room:
            taken[src] = image
            room -= len(image.data)
    if lost.is_set():
        raise jobs.LeaseLost
    return taken


def _validated(w: jobs.Writes, key: dict[str, Any]) -> UUID | None:
    """The version the key has, under its row's lock, when it is validated; None when there is none. One that is not
    validated (made so after the attempt looked) raises: the write-back is refused, and the next attempt fails the
    job (NOT_VALIDATED), as a structure job's (review round 1 F04)."""
    row = w.execute(LOCK_SAME_VERSION, key).one_or_none()
    if row is None:
        return None
    if row.status != "validated":
        raise RuntimeError(f"the version of the result's key is {row.status}")
    return UUID(str(row.id))


def _still_held(w: jobs.Writes, job: jobs.Claimed, lost: threading.Event) -> None:
    """The job's row taken FOR KEY SHARE (HOLD_JOB: an administrator's action waits for the write-back's commit, the
    heartbeat's renewal does not, review round 5 F01; jobs takes the row again last, and then waits for no other row)
    and the lease checked under it, by the database and by the heartbeat: LeaseLost, the write-back rolled back, when
    it is gone. Once the rows the write-back may wait for are taken and before anything is stored: an administrator's
    cancel of the job alone (admin_job_action takes its row only), under way or committed while the write-back waited
    for them, or the lease's end meanwhile, stores nothing (review round 4 F01; round 3 F01 is the save's cancel,
    waited for before the write-back)."""
    held = {"id": job.id, "ws": job.workspace_id, "token": job.lease_token}
    w.execute(HOLD_JOB, held)
    if w.execute(jobs.STILL_HELD, held).one_or_none() is None or lost.is_set():
        raise jobs.LeaseLost("the lease ended while the write-back waited")


def _kept(
    config: AppConfig, job: jobs.Claimed, lost: threading.Event, resource: UUID, taken: Mapping[str, Image]
) -> jobs.WriteBack:
    """The images taken stored and pointed at, in a new version of the version current then (point 3): its save's row
    taken before it (_save_first), then the resource's structure jobs that may be under way (none of a cancelled save,
    point 1), then the resource, then the job's (_still_held); the heartbeat looked at before each image is stored
    (review round 5 F01). Nothing is stored when a structure job is under way, or once the resource is locked, when
    one the first lock did not take is there (review round 8 F02)."""
    ws = job.workspace_id

    def write(w: jobs.Writes) -> None:
        locked = {row.id: row.state for row in w.execute(LOCK_STRUCTURING, {"ws": ws, "id": str(resource)})}
        if any(state != "failed" for state in locked.values()):  # held to the commit
            return  # one under way: its end queues the images again (point 1); the resource not waited for
        current = w.execute(LOCK_RESOURCE, {"ws": ws, "id": resource}).scalar_one_or_none()
        _still_held(w, job, lost)
        now = w.execute(STRUCTURING_NOW, {"ws": ws, "id": str(resource)}).all()
        if current is None or any(row.state != "failed" or row.id not in locked for row in now):
            return  # one queued as the resource was waited for, failed by then or not (review round 8 F02)
        row = w.execute(VERSION, {"ws": ws, "id": current}).one()
        key = _key(ws, resource, row)
        same = _validated(w, key)
        if same is not None:  # as it was made: its own images registered then (review round 1 F05)
            w.execute(MAKE_CURRENT, {"ws": ws, "id": resource, "version": same})
            return
        document = copy.deepcopy(row.canonical_ast)
        room = MAX_TOTAL - _archived(w, ws, document)
        stored: dict[str, UUID | None] = {}
        for block, src in missing(document["blocks"]):
            if src not in taken:
                continue
            if src not in stored:
                if lost.is_set():  # given up as the images before were stored: no other is (review round 5 F01)
                    raise jobs.LeaseLost("the lease was given up while the write-back stored images")
                image = taken[src]
                stored[src] = None
                if len(image.data) <= room:
                    with contextlib.suppress(storage.Quarantined):
                        stored[src] = storage.put(w, config, ws, image.data, image.media_type).id
                        room -= len(image.data)
            artifact = stored[src]
            if artifact is not None:
                block["attrs"] = {**block["attrs"], "image_state": "archived", "artifact_id": str(artifact)}
                block["content_hash"] = canonical.block_hash(block)
        if not any(stored.values()):
            return
        canonical.checked(document)
        written = {"artifact": row.raw_artifact_id, "ast": json.dumps(document),
                   "hash": canonical.document_hash(document), "report": json.dumps(row.cleaning_report)}  # fmt: skip
        version = w.execute(ADD_VERSION, key | written).scalar_one()
        if row.raw_artifact_id is not None:
            w.execute(REGISTER, {"ws": ws, "version": version, "artifact": row.raw_artifact_id, "role": "source"})
        for kept in canonical.walk(document["blocks"]):
            if kept["type"] == "image" and kept["attrs"].get("image_state") == "archived":
                image_id = kept["attrs"]["artifact_id"]
                w.execute(REGISTER, {"ws": ws, "version": version, "artifact": image_id, "role": "image"})
        w.execute(MAKE_CURRENT, {"ws": ws, "id": resource, "version": version})

    return write


def run(engine: Engine, config: AppConfig, job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    ws, resource = job.workspace_id, UUID(str(job.payload["resource_id"]))
    with engine.begin() as conn:
        _scope(conn, ws)
        if conn.execute(CANCELLED, {"ws": ws, "job": job.id}).first() is not None:
            return worker.Done()
        current = conn.execute(CURRENT, {"ws": ws, "id": resource}).scalar_one_or_none()
        if current is None or conn.execute(STRUCTURING, {"ws": ws, "id": str(resource)}).first() is not None:
            return worker.Done()
        row = conn.execute(VERSION, {"ws": ws, "id": current}).one()
        same = conn.execute(SAME_VERSION, _key(ws, resource, row)).one_or_none()
        room = MAX_TOTAL - _archived(conn, ws, row.canonical_ast)
    if same is not None:  # nothing fetched: the version there is made current, or the job fails (point 1)
        return (
            worker.Done(write=_kept(config, job, lost, resource, {}))
            if same.status == "validated"
            else worker.Fail(NOT_VALIDATED)
        )
    wanted = list(dict.fromkeys(src for _, src in missing(row.canonical_ast["blocks"])))[:MAX_IMAGES]
    try:
        taken = _fetched(engine, config, job, wanted, room, lost)
    except jobs.LeaseLost:
        return worker.Drop("lease lost while images were fetched")
    return worker.Done(write=_kept(config, job, lost, resource, taken))


def handler(config: AppConfig, engine: Engine | None = None) -> worker.Handler:
    """The worker's handler of images jobs; its own engine, as the worker's, unless given."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    return worker.Handler(lambda job, lost: run(calls, config, job, lost))
