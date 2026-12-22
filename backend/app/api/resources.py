"""refreshResource (docs/07 section 2, ADR-052, ADR-063): its content target, for an article whose page could not
be had or could not be read.

An article whose page could not be had (its fetch job blocked, or failed for good: ADR-050 point 4; its item needing
action, FETCH_BLOCKED), of a save not cancelled, has its latest fetch job queued again, within the bound of a user's
retry (retryJob, ADR-040): the attempts it made are kept, a round more is added, at most ATTEMPTS_MAX in all.
getIngestion shows the item processing at once, and the worker takes the item, its resource and its save back when it
runs the job (pipeline.reopen_fetch). An article whose page was kept but could not be read into a version (its extract
job failed for good: ADR-058, the resource failed) has its latest extract job queued again, within the same bound
(ADR-063); the resource stays failed until the job ends, ready with its version, or failed again. Such an article is
read once more under its job's row, and still has to be one to read again: a cancel of its save holds the save's jobs
while it puts what the save made in the trash, and the worker reads an article in the trash (ADR-058). One whose save
was cancelled by a caller that may only save (its failed job left as it was) is read again too, with no structure job
after (ADR-062). A resource whose current version has images still missing, with their addresses (ADR-071), not a
generated article (ADR-070 point 1), has an images job queued (app.imaging) when none of its own, the latest or an
older one, and no structure job of it is under way (one of a cancelled save does nothing: imaging.STRUCTURING): one
after the latest it had, keyed by what was read before the locks, so that two retries at once queue one (under the
locks, a job already after the same latest is answered, whatever version it was keyed by; two first retries that both
found none, and read two versions, queue one each when images are left as the later one reads the resource again, the
later one's queued after the other's commit: ADR-071's cost; one under way after another latest, committed as a retry
waited for its turn, is 409),
of the save
that latest was of, or its latest structure job when it had none (unless cancelled), so that a cancel of the save
cancels it too. Every other target, and a resource with nothing to fetch, read or archive again, is 409 invalid_state
until the task that serves it (T017 and others).
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path
from sqlalchemy import Connection, text

from app import imaging, jobs
from app.api import schemas
from app.api.jobs import ATTEMPTS_MAX, REQUEUE, ROUND
from app.auth import AuthContext, authenticated_transaction, policy, still_signed_in
from app.errors import ApiError
from app.extracting import EXTRACT
from app.fetching import fetchable
from app.pipeline import FETCH

router = APIRouter()

REFRESH = policy("refreshResource", scopes=("resource:write",))
ENDED_WITHOUT_PAGE = frozenset({"blocked", "failed"})  # a fetch job's ends that leave its item FETCH_BLOCKED
ENDED_UNREAD = frozenset({"failed"})  # an extract job's end that leaves its resource failed (ADR-058)
RESOURCE = text(
    """SELECT type, source_artifact_id, current_version_id, deleted_at, library_state, source_kind FROM resources
       WHERE workspace_id = :ws AND id = :id"""
)
# The resource's latest job of a type, its row locked: none when it never had one, or when the row was cleared after
# its retention (docs/16). A wait for the lock ends with the row as it is then (its state and attempt read afresh).
LATEST = text(
    """SELECT id, state, attempt, ingestion_id FROM jobs
       WHERE workspace_id = :ws AND type = :type AND payload->>'resource_id' = :id
       ORDER BY created_at DESC, id DESC LIMIT 1 FOR UPDATE"""
)
# The state of the save the job belongs to, read once the job's row is held, in a statement of its own (it sees a cancel
# that committed while the row was waited for). Not locked: a cancel takes its save's row before its jobs' rows, so
# taking it after the job's would wait on each other in turn; a cancel that comes after takes the job queued again.
SAVE_OF_JOB = text("SELECT state FROM ingestions WHERE workspace_id = :ws AND id = :id")
DOCUMENT = text("SELECT canonical_ast FROM content_versions WHERE workspace_id = :ws AND id = :id")
# Before the locks, in one statement (one snapshot, review round 2 F03): whether any images job of the resource is not
# ended yet (the latest, or an older one an administrator queued again), its latest as committed, not locked (the save
# it is of is taken before it, HOLD_SAVES), and the resource's current version then, the key's (review round 3 F03:
# read before, a retry that read the version an images job's end replaced and that job ended had another key than one
# that read both after it, and the two queued a job each after the same one). In two statements, another retry's job
# committed between them was read as under way after the latest before it: 409, where the same key was to answer it.
LATEST_IMAGES = text(
    """SELECT EXISTS (SELECT 1 FROM jobs WHERE workspace_id = :ws AND type = 'images' AND payload->>'resource_id' = :id
                        AND state IN ('queued', 'running', 'retry_wait')) AS under_way, latest.id, latest.ingestion_id,
              (SELECT current_version_id FROM resources WHERE workspace_id = :ws AND id = :resource) AS version
       FROM (SELECT 1) one LEFT JOIN LATERAL (
         SELECT id, ingestion_id FROM jobs
         WHERE workspace_id = :ws AND type = 'images' AND payload->>'resource_id' = :id
         ORDER BY created_at DESC, id DESC LIMIT 1) latest ON true"""
)
# The save of the resource's latest structure job, for a resource with no images job yet (an administrator cancelled
# the structure job, so none was queued: ADR-070 point 1). None when it had none, or it was of no save.
STRUCTURE_SAVE = text(
    """SELECT ingestion_id FROM jobs WHERE workspace_id = :ws AND type = 'structure' AND payload->>'resource_id' = :id
       ORDER BY created_at DESC, id DESC LIMIT 1"""
)
# The resource's structure jobs that are, or may be again, under way (an administrator retries a failed one), held to
# the commit after the saves' rows (HOLD_SAVES) and before the images jobs' rows: the images write-back takes its save's
# row, then these, as ADR-070 point 1 has it once amended by the slice 9 port's review round 2 F04 (review round 3
# F04: this branch's base before it went onto the slice 9 port's last head took neither). An administrator's retry
# that comes after waits for this request, and one committed while this waited is seen by images_left after the locks
# (409). Its end, which queues an images job after the latest (ADR-070 point 1), comes after this request's job then
# (review round 2 F02: in between, both were after the same job). FOR SHARE, not the write-back's FOR KEY SHARE (the
# slice 9 port's review round 7 F01): a structure job under way that ends now waits for this request, so its images
# job comes after this one's too; its heartbeat waits for no more than this request's transaction, which neither
# fetches nor stores.
LOCK_STRUCTURES = text(
    """SELECT 1 FROM jobs WHERE workspace_id = :ws AND type = 'structure' AND payload->>'resource_id' = :id
         AND state IN ('queued', 'running', 'retry_wait', 'blocked', 'failed') ORDER BY id FOR SHARE"""
)
# Every images job of the resource, held to the commit: an administrator's retry of one (admin_job_action takes its row
# FOR UPDATE) that committed while this waited is seen, and one that comes after waits for this request.
LOCK_IMAGES = text(
    """SELECT id FROM jobs WHERE workspace_id = :ws AND type = 'images' AND payload->>'resource_id' = :id
       ORDER BY id FOR UPDATE"""
)
# After the locks, in one statement, as committed then: a job after the same latest as this retry read (its key ends
# as this one's, `after`, whatever version it has: another retry at once queued it, or a structure job's end since this
# read), the earliest first, else one not ended (it was queued, or queued again, before the locks were had). Such a job
# was queued after this read: one committed before it would have been the latest read. By the whole key, a retry that
# read the version before an administrator's retry of the latest in place made another current (the job's id the
# same) and one that read it after each queued a job after that one (review round 4 F02).
FOUND = text(
    """SELECT id, COALESCE(right(dedupe_key, char_length(CAST(:after AS text))) = CAST(:after AS text), false) AS ours
       FROM jobs WHERE workspace_id = :ws AND type = 'images' AND payload->>'resource_id' = :id
         AND (right(dedupe_key, char_length(CAST(:after AS text))) = CAST(:after AS text)
              OR state IN ('queued', 'running', 'retry_wait'))
       ORDER BY ours DESC, created_at, id LIMIT 1"""
)
# The rows of the saves the resource's structure and images jobs are of, and of the save its job is to be of (`save`),
# held against a cancel (its FOR UPDATE) until the transaction ends, in id order, before any job's row: a cancel takes
# its save's row, then all its jobs' in id order (ADR-071 point 2). With only the new job's save held, a retry whose job
# was of no save took a cancelled save's failed structure job, then its images jobs, while a repeated cancel of that
# save took its jobs in id order: each waited for the other (review round 3 F01). The saves are those of the jobs as
# committed when it reads them: a resource's structure and images jobs are of the save that made it (a link saved again
# is merged into it, with no job: pipeline._merge) or of none (ADR-071), and that save had its structure job queued
# when its version was made current (ADR-062), before images_left found the version. A save's own job that takes its
# row FOR UPDATE (pipeline) waits for this request at most; none of them holds an images job's row as it does, nor
# another save's row.
HOLD_SAVES = text(
    """SELECT id, state FROM ingestions WHERE workspace_id = :ws AND (id = :save OR id IN (
         SELECT ingestion_id FROM jobs
         WHERE workspace_id = :ws AND type IN ('structure', 'images') AND payload->>'resource_id' = :id))
       ORDER BY id FOR KEY SHARE"""
)
# The job with this retry's whole key, as committed then: after the turn, before AFTER_ANOTHER, it is answered (review
# round 8 F01: a first retry past its FOUND, another with the same key queued its job, committed, and it ran to its
# end; a third queued one after that job. Once this had its turn, AFTER_ANOTHER found the third's under way: 409, where
# the job with its key was to answer it, ADR-071 point 2). After the insert, the key taken, it is the one answered.
KEYED = text("SELECT id FROM jobs WHERE workspace_id = :ws AND dedupe_key = :key")
# After the turn, as committed then (a statement of its own), with no job of this retry's key: an images job under way
# after another latest than this retry read (its key does not end as this one's, `after`; one with no key neither). A
# first retry's insert, not committed as this read and locked (no row to lock), committed while this waited for its
# turn: 409, as for one under way read before the locks (review round 7 F01: a retry that read an ended job as the
# latest queued one more after it, and the two were under way, each to fetch the same images). One after the same
# latest is another first retry's: each queues its own (ADR-071's cost).
AFTER_ANOTHER = text(
    """SELECT 1 FROM jobs WHERE workspace_id = :ws AND type = 'images' AND payload->>'resource_id' = :id
         AND state IN ('queued', 'running', 'retry_wait')
         AND right(dedupe_key, char_length(CAST(:after AS text))) IS DISTINCT FROM CAST(:after AS text)
       LIMIT 1"""
)
# Retries of a resource take turns from just before their insert to their commit: a transaction-scoped advisory lock
# on the workspace and the resource (review round 6 F01). With no images job, two first retries lock no job's row; both
# past FOUND, each inserted its job and made it the latest (imaging.LATER) not seeing the other's, not committed yet:
# each kept its transaction's start, and the one committed last could be the earlier, the latest to a retry after.
# Taken after every row lock, by retries alone: one that has it waits for nothing of another's, at most for a
# transaction with its key not committed (its insert), which takes no turn. Two int4 keys, apart from the one-bigint
# keys of other locks (auth.BOOTSTRAP_LOCK) and from ai_probe's space; two resources that hash alike only wait.
TURN_SPACE = 0x696D_6167  # "imag"
TURN = text("SELECT pg_advisory_xact_lock(:space, hashtext(CAST(:ws AS text) || ':' || :id))")


def readable(row: Any) -> bool:
    """Whether the resource is an article with its page kept and no version yet, not deleted: worth reading again."""
    return (
        row.type == "article"
        and row.source_artifact_id is not None
        and row.current_version_id is None
        and row.deleted_at is None
        and row.library_state != "deleted"
    )


def images_left(conn: Connection, ws: Any, resource_id: Any, row: Any) -> bool:
    """Whether the resource, not deleted nor a generated article, has a current version with an image still missing
    that has its address, and no structure job under way (ADR-071 point 1)."""
    if row.current_version_id is None or row.deleted_at is not None or row.library_state == "deleted":
        return False
    if row.source_kind == "ai_generated":  # its addresses are the model's: none is fetched for the user (ADR-070)
        return False
    document = conn.execute(DOCUMENT, {"ws": ws, "id": row.current_version_id}).scalar_one()
    if next(imaging.missing(document["blocks"]), None) is None:
        return False
    return conn.execute(imaging.STRUCTURING, {"ws": ws, "id": str(resource_id)}).first() is None


def _images(conn: Connection, p: Any, resource_id: Any) -> schemas.JobReceipt:
    """An images job queued after the resource's latest, none of its own under way, of the save that latest was of, or
    its latest structure job when it had none, unless that save was cancelled (ADR-071 point 2). Its key is of what was
    read before the locks, in one statement (the version current then, the latest images job): a retry at once reads the
    same, and a job after the same latest found under the locks is answered. The locks: the saves' rows (HOLD_SAVES),
    the resource's structure jobs' that may be under way, every images job's; before the insert, the resource's turn
    (TURN), to the commit, and once it is had, the job with this key answered (KEYED), else none under way after another
    latest (AFTER_ANOTHER). The credential is looked at again after the locks, after the turn and after the insert, each
    of which may have waited for another transaction."""
    ws, resource = p.workspace_id, str(resource_id)
    read = conn.execute(LATEST_IMAGES, {"ws": ws, "id": resource, "resource": resource_id}).one()
    if read.under_way:
        raise ApiError("invalid_state")  # read before the locks, as the rest of point 1: none is waited for then
    if read.id is not None:
        save = read.ingestion_id
    else:
        save = conn.execute(STRUCTURE_SAVE, {"ws": ws, "id": resource}).scalar_one_or_none()
    saves = {row.id: row.state for row in conn.execute(HOLD_SAVES, {"ws": ws, "id": resource, "save": save})}
    if saves.get(save) in (None, "cancelled"):
        save = None  # its jobs were cancelled with it; this one is none of its own (ADR-070 point 1)
    conn.execute(LOCK_STRUCTURES, {"ws": ws, "id": resource})
    conn.execute(LOCK_IMAGES, {"ws": ws, "id": resource})
    still_signed_in(conn, p)  # after the locks it may have waited for, before anything found under them is answered
    after = f":{imaging.STEP}:after:{'none' if read.id is None else read.id}"
    key = f"{imaging.IMAGES}:{read.version}{after}"
    found = conn.execute(FOUND, {"ws": ws, "id": resource, "after": after}).one_or_none()
    if found is not None and found.ours:  # queued after the same latest since this read: that one is answered
        return schemas.JobReceipt(job_id=found.id, status_url=f"/api/v1/jobs/{found.id}")
    if found is not None:
        raise ApiError("invalid_state")
    now = conn.execute(RESOURCE, {"ws": ws, "id": resource_id}).one_or_none()
    if now is None or not images_left(conn, ws, resource_id, now):
        # Another retry's job after the same latest, committed since FOUND (with no images job, none is locked) and
        # run, may have archived the rest: it is answered (review round 5 F01). Else a cancel that committed while
        # the save was waited for put the resource in the trash, or there is nothing left to fetch.
        found = conn.execute(FOUND, {"ws": ws, "id": resource, "after": after}).one_or_none()
        if found is not None and found.ours:
            return schemas.JobReceipt(job_id=found.id, status_url=f"/api/v1/jobs/{found.id}")
        raise ApiError("invalid_state")
    payload = {"resource_id": resource, "version_id": str(now.current_version_id)}
    conn.execute(TURN, {"space": TURN_SPACE, "ws": ws, "id": resource})  # another retry's job first, committed
    still_signed_in(conn, p)  # the turn may have waited for another retry's commit (review round 2 F01)
    keyed = conn.execute(KEYED, {"ws": ws, "key": key}).scalar_one_or_none()
    if keyed is not None:  # another retry with this key queued it since FOUND, committed: it is answered (round 8 F01)
        return schemas.JobReceipt(job_id=keyed, status_url=f"/api/v1/jobs/{keyed}")
    if conn.execute(AFTER_ANOTHER, {"ws": ws, "id": resource, "after": after}).first() is not None:
        raise ApiError("invalid_state")
    queued = jobs.enqueue_unless_taken(conn, ws, imaging.IMAGES, payload, dedupe_key=key, ingestion_id=save)
    still_signed_in(conn, p)  # the insert may have waited for a transaction with the key, which takes no turn
    if queued is None:  # one with no turn committed a job with the key after KEYED's read (KEYED sees a retry's)
        queued = conn.execute(KEYED, {"ws": ws, "key": key}).scalar_one()
    else:
        conn.execute(imaging.LATER, {"ws": ws, "id": resource, "job": queued})
    return schemas.JobReceipt(job_id=queued, status_url=f"/api/v1/jobs/{queued}")


@router.post("/api/v1/resources/{id}/refresh", operation_id="refreshResource", status_code=202)
def refresh_resource(
    resource_id: Annotated[schemas.Uuid, Path(alias="id")],
    body: schemas.RefreshRequest,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(REFRESH), scope="function")],
) -> schemas.JobReceipt:
    """The resource's latest fetch job queued again (ADR-052), or its latest extract job (ADR-063), or an images job
    queued (ADR-071); another workspace's resource, or none, is not found.
    An images job is queued under its save's row, its structure jobs' and every images job's (ADR-071 point 2).
    Otherwise the resource is read before the job's row is locked, and only that row is locked (as retryJob does): a
    change to the resource after the read is the worker's to find (ADR-050 point 5). An article to be read again is
    read once more after the lock, by a statement of its own: a cancel that put it in the trash while it held the job
    is seen (ADR-063 point 1); the worker would read it there."""
    conn, p = ctx.conn, ctx.principal
    resource = conn.execute(RESOURCE, {"ws": p.workspace_id, "id": resource_id}).one_or_none()
    if resource is None:
        raise ApiError("not_found")
    if body.target != "content":
        raise ApiError("invalid_state")
    if fetchable(resource):
        stage, ended = FETCH, ENDED_WITHOUT_PAGE
    elif readable(resource):
        stage, ended = EXTRACT, ENDED_UNREAD
    elif images_left(conn, p.workspace_id, resource_id, resource):
        return _images(conn, p, resource_id)
    else:
        raise ApiError("invalid_state")
    job = conn.execute(LATEST, {"ws": p.workspace_id, "type": stage, "id": str(resource_id)}).one_or_none()
    still_signed_in(conn, p)  # after the lock it may have waited for, before anything found under it is answered
    if job is None or job.state not in ended or job.attempt >= ATTEMPTS_MAX:
        raise ApiError("invalid_state")
    if stage == FETCH:  # a fetch job of a cancelled save is as the cancel left it (ADR-040); none would fetch again
        saved = conn.execute(SAVE_OF_JOB, {"ws": p.workspace_id, "id": job.ingestion_id}).scalar_one_or_none()
        if saved == "cancelled":
            raise ApiError("invalid_state")
    if stage == EXTRACT:  # as it is now, after the job's row: what a cancel holding the job committed is there
        now = conn.execute(RESOURCE, {"ws": p.workspace_id, "id": resource_id}).one_or_none()
        if now is None or not readable(now):
            raise ApiError("invalid_state")
    conn.execute(REQUEUE, {"ws": p.workspace_id, "id": job.id, "round": ROUND, "most": ATTEMPTS_MAX})
    return schemas.JobReceipt(job_id=job.id, status_url=f"/api/v1/jobs/{job.id}")
