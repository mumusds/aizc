"""refreshResource (docs/07 section 2, ADR-052): its content target, for an article whose fetch was blocked.

An article whose page could not be had (its fetch job blocked, or failed for good: ADR-050 point 4; its item needing
action, FETCH_BLOCKED), of a save not cancelled, has its latest fetch job queued again, within the bound of a user's
retry (retryJob, ADR-040): the attempts it made are kept, a round more is added, at most ATTEMPTS_MAX in all.
getIngestion shows the item processing at once, and the worker takes the item, its resource and its save back when it
runs the job (pipeline.reopen_fetch). Every other target, and a resource with nothing to fetch again, is 409
invalid_state until the task that serves it (T017 and others).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy import text

from app.api import schemas
from app.api.jobs import ATTEMPTS_MAX, REQUEUE, ROUND
from app.auth import AuthContext, authenticated_transaction, policy, still_signed_in
from app.errors import ApiError
from app.fetching import fetchable
from app.pipeline import FETCH

router = APIRouter()

REFRESH = policy("refreshResource", scopes=("resource:write",))
ENDED_WITHOUT_PAGE = frozenset({"blocked", "failed"})  # a fetch job's ends that leave its item FETCH_BLOCKED
RESOURCE = text(
    """SELECT type, source_artifact_id, deleted_at, library_state FROM resources
       WHERE workspace_id = :ws AND id = :id"""
)
# The resource's latest fetch job, its row locked: none when it was never fetched, or when the row was cleared after
# its retention (docs/16). A wait for the lock ends with the row as it is then (its state and attempt read afresh).
LATEST_FETCH = text(
    """SELECT id, state, attempt, ingestion_id FROM jobs
       WHERE workspace_id = :ws AND type = :fetch AND payload->>'resource_id' = :id
       ORDER BY created_at DESC, id DESC LIMIT 1 FOR UPDATE"""
)
# The state of the save the job belongs to, read once the job's row is held, in a statement of its own (it sees a cancel
# that committed while the row was waited for). Not locked: a cancel takes its save's row before its jobs' rows, so
# taking it after the job's would wait on each other in turn; a cancel that comes after takes the job queued again.
SAVE_OF_JOB = text("SELECT state FROM ingestions WHERE workspace_id = :ws AND id = :id")


@router.post("/api/v1/resources/{id}/refresh", operation_id="refreshResource", status_code=202)
def refresh_resource(
    resource_id: Annotated[schemas.Uuid, Path(alias="id")],
    body: schemas.RefreshRequest,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(REFRESH), scope="function")],
) -> schemas.JobReceipt:
    """The resource's latest fetch job queued again (ADR-052); another workspace's resource, or none, is not found.
    The resource is read before the job's row is locked, and only that row is locked (as retryJob does): a change to
    the resource after the read is the worker's to find (ADR-050 point 5)."""
    conn, p = ctx.conn, ctx.principal
    resource = conn.execute(RESOURCE, {"ws": p.workspace_id, "id": resource_id}).one_or_none()
    if resource is None:
        raise ApiError("not_found")
    if body.target != "content" or not fetchable(resource):
        raise ApiError("invalid_state")
    job = conn.execute(LATEST_FETCH, {"ws": p.workspace_id, "fetch": FETCH, "id": str(resource_id)}).one_or_none()
    still_signed_in(conn, p)  # after the lock it may have waited for, before anything found under it is answered
    if job is None or job.state not in ENDED_WITHOUT_PAGE or job.attempt >= ATTEMPTS_MAX:
        raise ApiError("invalid_state")
    if conn.execute(SAVE_OF_JOB, {"ws": p.workspace_id, "id": job.ingestion_id}).scalar_one_or_none() == "cancelled":
        raise ApiError("invalid_state")  # its jobs are as the cancel left them (ADR-040); none would fetch again
    conn.execute(REQUEUE, {"ws": p.workspace_id, "id": job.id, "round": ROUND, "most": ATTEMPTS_MAX})
    return schemas.JobReceipt(job_id=job.id, status_url=f"/api/v1/jobs/{job.id}")
