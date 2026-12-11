"""refreshResource (docs/07 section 2, ADR-052, ADR-063): its content target, for an article whose page could not
be had or could not be read.

An article whose page could not be had (its fetch job blocked, or failed for good: ADR-050 point 4; its item needing
action, FETCH_BLOCKED) has its latest fetch job queued again, within the bound of a user's retry (retryJob, ADR-040):
the attempts it made are kept, a round more is added, at most ATTEMPTS_MAX in all. getIngestion shows the item
processing at once, and the worker takes the item, its resource and its save back when it runs the job
(pipeline.reopen_fetch). An article whose page was kept but could not be read into a version (its extract job failed
for good: ADR-058, the resource failed) has its latest extract job queued again, within the same bound (ADR-063): the
latest of its original's, not one of a page captured and merged in, which is the original only once its version is
written (ADR-084, R4-04), whatever file it has (the same bytes captured again are the same file, R5-05); the resource
stays failed until the job ends, ready with its version, or failed again. A
resource whose current version has images still missing, with their addresses (ADR-071), has an images job queued
(app.imaging), when none of its own is under way: one after the latest it had, so that two retries at once queue one.
Every other target, and a resource with nothing to fetch, read or archive again, is 409 invalid_state until the task
that serves it (T017 and others).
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
    """SELECT type, source_artifact_id, current_version_id, deleted_at, library_state FROM resources
       WHERE workspace_id = :ws AND id = :id"""
)
# The resource's latest job of a type (of this original, when one is named, and not a captured page's merged in: an
# extract job's, R5-05), its row locked: none
# when it never had one, or when the row was cleared after its retention (docs/16). A wait for the lock ends with the
# row as it is then (its state and attempt read afresh).
# The resource's row locked shared, before its images jobs are looked at: a structure job's end, which locks it
# (app.imaging), queues its images job before, or after; two refreshes do not wait for each other here (ADR-084 point
# 4, C5-03-01-A).
SHARED = text("SELECT 1 FROM resources WHERE workspace_id = :ws AND id = :id FOR SHARE")
LATEST = text(
    """SELECT id, state, attempt, created_at FROM jobs
       WHERE workspace_id = :ws AND type = :type AND payload->>'resource_id' = :id
         AND (CAST(:artifact AS text) IS NULL OR (payload->>'artifact_id' = :artifact AND payload->>'merged' IS NULL))
       ORDER BY created_at DESC, id DESC LIMIT 1 FOR UPDATE"""
)
DOCUMENT = text("SELECT canonical_ast FROM content_versions WHERE workspace_id = :ws AND id = :id")
# Whether an images job of the resource has not ended, the latest or an earlier one (a later one may end first: two
# workers; extract review R2-06), other than the one the refresh's key names (two refreshes at once after the same
# latest: the job the first queued is the second's too, ADR-071 point 2).
IMAGES_UNDER_WAY = text(
    """SELECT EXISTS (SELECT 1 FROM jobs WHERE workspace_id = :ws AND type = :type AND payload->>'resource_id' = :id
                      AND state = ANY(:states) AND dedupe_key <> :key)"""
)


def readable(row: Any) -> bool:
    """Whether the resource is an article with its page kept and no version yet, not deleted: worth reading again."""
    return (
        row.type == "article"
        and row.source_artifact_id is not None
        and row.current_version_id is None
        and row.deleted_at is None
        and row.library_state != "deleted"
    )


def images_left(conn: Connection, ws: Any, row: Any) -> bool:
    """Whether the resource, not deleted and not a document (whose images are not fetched: ADR-083 point 3), has a
    current version with an image still missing that has its address."""
    if row.type == "document" or row.current_version_id is None:
        return False
    if row.deleted_at is not None or row.library_state == "deleted":
        return False
    document = conn.execute(DOCUMENT, {"ws": ws, "id": row.current_version_id}).scalar_one()
    return next(imaging.missing(document["blocks"]), None) is not None


def _images(conn: Connection, p: Any, resource_id: Any) -> schemas.JobReceipt:
    """An images job queued after the resource's latest, none of its own under way (ADR-071 point 2: not the latest
    nor an earlier one, IMAGES_UNDER_WAY), the resource locked shared first (SHARED), later than that one in the jobs'
    order (ADR-084 point 4). The resource is read again under the lock, by a statement of its own: the job is for the
    version current then (one made current since the first read, which took no lock, is: two refreshes either side of
    it queue one job, extract review R1-05); none with an image missing then, 409. Whatever it finds there, the caller
    is still signed in first, as after any lock it may have waited for (R2-07)."""
    ws = p.workspace_id
    conn.execute(SHARED, {"ws": ws, "id": resource_id})
    resource = conn.execute(RESOURCE, {"ws": ws, "id": resource_id}).one_or_none()
    if resource is None or not images_left(conn, ws, resource):
        still_signed_in(conn, p)
        raise ApiError("not_found" if resource is None else "invalid_state")
    version = resource.current_version_id
    job = conn.execute(
        LATEST, {"ws": ws, "type": imaging.IMAGES, "id": str(resource_id), "artifact": None}
    ).one_or_none()
    still_signed_in(conn, p)
    after, later_than = (None, None) if job is None else (job.id, job.created_at)
    key = imaging.key(version, after)  # a structure job's end queues by it too (ADR-084)
    under_way = {"ws": ws, "type": imaging.IMAGES, "id": str(resource_id), "states": sorted(UNDER_WAY), "key": key}
    if job is not None and (job.state in UNDER_WAY or conn.execute(IMAGES_UNDER_WAY, under_way).scalar_one()):
        raise ApiError("invalid_state")
    payload = {"resource_id": str(resource_id), "version_id": str(version)}
    queued = jobs.enqueue(conn, p.workspace_id, imaging.IMAGES, payload, dedupe_key=key, later_than=later_than)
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
    the resource after the read is the worker's to find (ADR-050 point 5). An images job's refresh locks the resource
    shared too, before it looks at the images jobs (_images)."""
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
    elif images_left(conn, p.workspace_id, resource):
        return _images(conn, p, resource_id)
    else:
        raise ApiError("invalid_state")
    original = str(resource.source_artifact_id) if stage == EXTRACT else None  # its own original's (R4-04)
    job = conn.execute(
        LATEST, {"ws": p.workspace_id, "type": stage, "id": str(resource_id), "artifact": original}
    ).one_or_none()
    still_signed_in(conn, p)  # after the lock it may have waited for, before anything found under it is answered
    if job is None or job.state not in ended or job.attempt >= ATTEMPTS_MAX:
        raise ApiError("invalid_state")
    conn.execute(REQUEUE, {"ws": p.workspace_id, "id": job.id, "round": ROUND, "most": ATTEMPTS_MAX})
    return schemas.JobReceipt(job_id=job.id, status_url=f"/api/v1/jobs/{job.id}")
