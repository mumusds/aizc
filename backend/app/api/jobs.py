"""getJob and retryJob (R019, docs/07 section 2, docs/16, ADR-040): a job's state, and a user's retry of a failed save.

A user's retry is bounded and does not reset the count: a failed save job (type ingest) goes back to the queue with
one more round of attempts (ROUND) on top of those it has made, and a job runs at most ATTEMPTS_MAX times in all; only
an administrator's retry (admin_job_action) starts the count again. The save and its failed items go back to processing
when the worker takes the job again (app.pipeline); until then getIngestion shows them so from the job. A retry
touches no budget: each model call in the job is checked as usual.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy import text

from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy, still_signed_in
from app.errors import ApiError
from app.pipeline import INGEST

router = APIRouter()

READ = policy("getJob", scopes=("jobs:read",))
RETRY = policy("retryJob", scopes=("ingest:write",))
PATH = "/api/v1/jobs/{id}"
ROUND = 3  # the attempts a retry adds: a new job's default (jobs.max_attempts)
ATTEMPTS_MAX = 12  # a job's attempts in all, however many retries a user asked for (ADR-040)

READ_JOB = text(
    """SELECT id, state, COALESCE(payload->>'stage', type) AS stage, attempt, max_attempts, error_code, updated_at
       FROM jobs WHERE workspace_id = :ws AND id = :id"""
)  # the stage as admin_jobs gives it
LOCK_JOB = text("SELECT type, state, attempt FROM jobs WHERE workspace_id = :ws AND id = :id FOR UPDATE")
REQUEUE = text(
    """UPDATE jobs SET state = 'queued', max_attempts = LEAST(attempt + :round, :most), next_run_at = clock_timestamp(),
                      lease_token = NULL, lease_expires_at = NULL, error_code = NULL, updated_at = clock_timestamp()
       WHERE workspace_id = :ws AND id = :id"""
)  # on the clock, after the lock: the worker's failure, written while this waited, is not dated after it


@router.get(PATH, operation_id="getJob")
def get_job(
    job_id: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(READ), scope="function")],
) -> schemas.Job:
    """The job as it stands; another workspace's, or none, is not found (row security too)."""
    row = ctx.conn.execute(READ_JOB, {"ws": ctx.principal.workspace_id, "id": job_id}).one_or_none()
    if row is None:
        raise ApiError("not_found")
    return schemas.Job.model_validate(row._asdict())


@router.post(f"{PATH}/retry", operation_id="retryJob", status_code=202)
def retry_job(
    job_id: Annotated[schemas.Uuid, Path(alias="id")],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(RETRY), scope="function")],
) -> schemas.JobReceipt:
    """A failed save job queued again, within its bound; 409 invalid_state for any other job, state or a job whose
    attempts are spent. Only the job's row is taken: a cancel (cancelIngestion) takes the save's row first, then its
    jobs', as the worker's write-back does, so none of the three waits on another in a circle."""
    conn, p = ctx.conn, ctx.principal
    params = {"ws": p.workspace_id, "id": job_id}
    job = conn.execute(LOCK_JOB, params).one_or_none()
    still_signed_in(conn, p)  # after the lock it may have waited for, before anything found under it is answered
    if job is None:
        raise ApiError("not_found")
    if job.type != INGEST or job.state != "failed" or job.attempt >= ATTEMPTS_MAX:
        raise ApiError("invalid_state")
    conn.execute(REQUEUE, params | {"round": ROUND, "most": ATTEMPTS_MAX})
    return schemas.JobReceipt(job_id=job_id, status_url=f"/api/v1/jobs/{job_id}")
