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
generated article (ADR-070 point 1), has an images job queued (app.imaging) when none of its own and no structure job of
it is under way: one after the latest it had, so that two retries at once queue one, of the save that latest was of
(unless cancelled), so that a cancel of the save cancels it too. Every other target, and a resource with nothing to
fetch, read or archive again, is 409 invalid_state until the task that serves it (T017 and others).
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
UNDER_WAY = frozenset({"queued", "running", "retry_wait"})  # an images job not ended yet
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
# The resource's latest images job as committed, not locked: the save it is of is taken before it (HOLD_SAVE).
LATEST_IMAGES = text(
    """SELECT id, ingestion_id FROM jobs WHERE workspace_id = :ws AND type = 'images' AND payload->>'resource_id' = :id
       ORDER BY created_at DESC, id DESC LIMIT 1"""
)
# A save's row held against a cancel (its FOR UPDATE) until the transaction ends, in the cancel's order: the save
# first, then its jobs (ADR-071 point 2). A save's own job that takes the row FOR UPDATE (pipeline) waits for this
# request at most; none of them holds an images job's row as it does.
HOLD_SAVE = text("SELECT state FROM ingestions WHERE workspace_id = :ws AND id = :id FOR KEY SHARE")
KEYED = text("SELECT id FROM jobs WHERE workspace_id = :ws AND dedupe_key = :key")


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
    """An images job queued after the resource's latest, none of its own under way, of the save that latest was of
    unless it was cancelled (ADR-071 point 2)."""
    ws, resource = p.workspace_id, str(resource_id)
    seen = conn.execute(LATEST_IMAGES, {"ws": ws, "id": resource}).one_or_none()
    save = None if seen is None else seen.ingestion_id
    if save is not None and conn.execute(HOLD_SAVE, {"ws": ws, "id": save}).scalar_one() == "cancelled":
        save = None  # its jobs were cancelled with it; this one is none of its own (ADR-070 point 1)
    job = conn.execute(LATEST, {"ws": ws, "type": imaging.IMAGES, "id": resource}).one_or_none()
    still_signed_in(conn, p)  # after the locks it may have waited for, before anything found under them is answered
    if job is not None and job.state in UNDER_WAY:
        raise ApiError("invalid_state")
    now = conn.execute(RESOURCE, {"ws": ws, "id": resource_id}).one_or_none()
    if now is None or not images_left(conn, ws, resource_id, now):
        raise ApiError("invalid_state")  # a cancel that committed while the save was waited for put it in the trash
    version = now.current_version_id
    payload = {"resource_id": resource, "version_id": str(version)}
    key = f"{imaging.IMAGES}:{version}:{imaging.STEP}:after:{'none' if job is None else job.id}"
    queued = jobs.enqueue_unless_taken(conn, ws, imaging.IMAGES, payload, dedupe_key=key, ingestion_id=save)
    if queued is None:  # another retry, or a structure job's end, queued it: that one is answered
        queued = conn.execute(KEYED, {"ws": ws, "key": key}).scalar_one()
    return schemas.JobReceipt(job_id=queued, status_url=f"/api/v1/jobs/{queued}")


@router.post("/api/v1/resources/{id}/refresh", operation_id="refreshResource", status_code=202)
def refresh_resource(
    resource_id: Annotated[schemas.Uuid, Path(alias="id")],
    body: schemas.RefreshRequest,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(REFRESH), scope="function")],
) -> schemas.JobReceipt:
    """The resource's latest fetch job queued again (ADR-052), or its latest extract job (ADR-063), or an images job
    queued (ADR-071); another workspace's resource, or none, is not found.
    The resource is read before the job's row is locked, and only that row is locked (as retryJob does): a change to
    the resource after the read is the worker's to find (ADR-050 point 5). An article to be read again is read once
    more after the lock, by a statement of its own: a cancel that put it in the trash while it held the job is seen
    (ADR-063 point 1); the worker would read it there."""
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
