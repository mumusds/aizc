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
after (ADR-062). Every other target, and a resource with nothing to fetch or read again, is 409 invalid_state until
the task that serves it (T017 and others).
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path
from sqlalchemy import text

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
    """SELECT type, source_artifact_id, current_version_id, deleted_at, library_state FROM resources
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


def readable(row: Any) -> bool:
    """Whether the resource is an article with its page kept and no version yet, not deleted: worth reading again."""
    return (
        row.type == "article"
        and row.source_artifact_id is not None
        and row.current_version_id is None
        and row.deleted_at is None
        and row.library_state != "deleted"
    )


@router.post("/api/v1/resources/{id}/refresh", operation_id="refreshResource", status_code=202)
def refresh_resource(
    resource_id: Annotated[schemas.Uuid, Path(alias="id")],
    body: schemas.RefreshRequest,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(REFRESH), scope="function")],
) -> schemas.JobReceipt:
    """The resource's latest fetch job queued again (ADR-052), or its latest extract job (ADR-063); another
    workspace's resource, or none, is not found.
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
