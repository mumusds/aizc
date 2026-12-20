"""Durable jobs: the jobs table as the queue (docs/16 sections 1-3, T019).

The transitions, each one short transaction timed by the database clock:

- enqueue: inserts a queued job in the caller's transaction, so a job exists exactly when the data change that
  asked for it commits (docs/16 section 3). The same dedupe key returns the job already there.
  enqueue_unless_taken queues it only when no job has its dedupe key, read first with no lock: it neither locks nor
  waits for the job that has it.
- claim: docs/16 section 2's statement for one workspace, limited to the job types the worker handles, locking
  with FOR NO KEY UPDATE SKIP LOCKED (the update changes no key column), so two workers never take the same job.
  It starts a lease: a fresh lease_token, and lease_expires_at = the database's current time + the lease.
- renew, complete, fail, block: each takes the job's row lock, then matches the job with `state = 'running'
  AND lease_token = <its token> AND lease_expires_at > clock_timestamp()` in a statement of its own, so the
  check uses the time after any wait for the lock. No match means the lease is gone: it ran out (reaped or not),
  an administrator cancelled the job, or another worker took it over. The transaction then rolls back, with
  whatever the handler wrote in it, and LeaseLost is raised; a late result from an old worker changes nothing.
- complete runs the handler's writes (data changes, next-stage enqueues) in that same transaction: it checks the
  lease, runs the writes without holding the job's row, then takes the row lock and marks the job succeeded only
  if the lease still holds. The writes commit only together with `succeeded`, and only while the lease holds
  (docs/16 section 2); while they run, the heartbeat can still renew the lease, and a lease that runs out can
  still be reaped and taken over.
- fail: a retryable failure with attempts left waits in retry_wait, with exponential backoff counted from the
  database's current time; any other failure ends the job failed. For a job type with `ends`, what its records say,
  asked under the job's row lock, comes first: succeeded ends the job succeeded; failed ends a retryable failure
  failed, with the records' code.
- block: the job waits for something outside the queue (a connector reply, for example). What it waits for is
  written in the same transaction, the same way complete writes. The lease is cleared; whoever blocked it moves
  it back.
- reap: a running job whose lease has passed returns to retry_wait, claimable at once, if attempts are left;
  otherwise it ends failed. Both record error_code lease_expired. A job type whose own records say how its jobs end
  (`JobType.ends`: an AI probe's runs) is asked first, under the job's row lock, how one whose last lease passed ends:
  succeeded, failed with its code, or not yet, something of it still under way (left to the next round). Rows another
  transaction holds are skipped: a worker inside a transition's final statements keeps the row, and its own lease
  check decides. Nothing else takes an expired job back, so no job stays running past its lease only while something
  reaps. The worker loop (T019's second slice) reaps each workspace before it claims there.
- A job type with `ends` may also keep its own record of how each of its jobs ended for good (`JobType.ended`: an AI
  probe's result on its entry), written by complete, fail and reap in the transaction that ends the job, under the
  job's row lock, once the job's row has its end; and what it returns (an intent job's warning) runs once that
  transaction is committed, never when it rolls back.
- A job type may name rows its jobs take before their own (`JobType.first`: an images or structure job's save, ADR-070),
  taken first thing in every transaction of complete, fail and block, and in reap's transaction that ends a job whose
  last lease ran out (its batch that moves jobs with attempts left to retry_wait locks the jobs' rows alone), before the
  write-back and the job's row: what a write-back or an `ended` record then locks comes after them, whichever way the
  job ends. With a write-back, the lease is checked again once they are taken (they may have waited for a transaction
  that ended it, a cancel of the save); with none, the job's row is taken after them and the lease checked under it.

Payloads hold references only (T019): every job type declares the fields its payload may carry, each a uuid, an
integer, a fingerprint (64 lowercase hex digits, a SHA-256: an AI probe's model entry version, ADR-036 point 6), or one
value of a fixed set, and enqueue refuses anything else. A text body or a secret has nowhere to go.

Write-backs are this project's own handler code, not something a user supplies. They get `Writes`, which runs
statements in the job's transaction and has no transaction methods, and they must not issue transaction control
(COMMIT, ROLLBACK and the like) as statements either. If one does, the transition notices that its transaction was
replaced and fails instead of recording the new state; what was committed early stays committed (known limit). The
job stays running until its lease passes; reaping then queues it again if it has attempts left, and otherwise ends it
failed, needing an explicit retry. Either way the early commit stays, so the consequence rests on docs/16 section 3,
which asks every stage to be repeatable: a next-stage job keeps one row through its dedupe key.
A write-back returns None. Anything else (a coroutine, a generator, a context manager) means its body may not have
run, and the transition refuses it; so does fail, for a failure's write and for a type's `when_failed` record alike.
"""

import json
import re
from collections.abc import Callable, Collection, Coroutine, Generator, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from types import MappingProxyType
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy import Connection, CursorResult, Engine, Executable, TextClause, text
from sqlalchemy.exc import OperationalError

from app.db import WORKSPACE_SETTING

LEASE = timedelta(seconds=90)  # docs/16 section 2
BACKOFF_BASE = timedelta(seconds=30)
BACKOFF_CAP = timedelta(hours=1)
LEASE_EXPIRED = "lease_expired"
ENQUEUE_TRIES = 3

Kind = Literal["uuid", "int", "hex64"] | frozenset[str]
HEX64 = re.compile(r"[0-9a-f]{64}")
_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
_CODE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")  # FETCH_TIMEOUT (docs/09), lease_expired
_INT_RANGE = range(-(2**53) + 1, 2**53)


class Writes:
    """What a write-back gets: statements run in the job's transaction (docs/16 section 3).

    It has no commit, rollback or close: the transition that runs the write-back owns the transaction, and commits the
    writes only together with the job's new state.
    """

    __slots__ = ("_conn",)

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def execute(self, statement: Executable, parameters: Mapping[str, Any] | None = None) -> CursorResult[Any]:
        return self._conn.execute(statement, parameters)


WriteBack = Callable[[Writes], None]
BeforeCommit = Callable[[], None]  # a last check under the job's row lock; raising rolls the transaction back


class LeaseLost(Exception):
    """The job is no longer this worker's: its lease expired, was cancelled, or another worker holds it."""


class BadJob(ValueError):
    """The job type is unknown or its payload carries something other than its declared references."""


class DuplicateJob(Exception):
    """The dedupe key already names a job with a different type or payload."""


# What a job type does once one of its jobs has failed for good (its retries spent, its last lease lost): runs in the
# transaction that records `failed`, with the workspace, the payload and the error code (T001: the ingestion it was
# to make says so, as the job may later be cleaned away).
WhenFailed = Callable[["Writes", UUID, Mapping[str, Any], str], None]


@dataclass(frozen=True)
class Verdict:
    """What a job type's own records say of one of its jobs, read under the job's row lock as it is about to end
    (`JobType.ends`): `succeeded`; `failed`, with `code`; or `waiting`, something of the job still under way (an AI
    probe's run in flight within its grace), which keeps a job whose last lease passed from being reaped yet.
    `under_way` on a failure: something of the job is still under way besides, which may yet succeed; the reaper waits
    for it as for `waiting` (ADR-036 point 6: a probe is not ended failed while a run of it is in flight within its
    grace), while a worker writing its failure back ends the job on the failure, as its lease is the job's."""

    state: Literal["succeeded", "failed", "waiting"]
    code: str | None = None
    under_way: bool = False


# A job type whose own records decide how one of its jobs ends (ADR-036 point 6: an AI probe's runs): asked with the
# workspace, the job's id and payload, in the transaction that ends the job, once it holds the job's row lock (so
# whatever takes that lock before changing those records, as settling a probe's run does, is ordered with it). None:
# they say nothing, and the job ends as the worker or the reaper was to end it. A type has this or `when_failed`.
Ends = Callable[["Writes", UUID, UUID, Mapping[str, Any]], Verdict | None]

# Such a type's own record of how one of its jobs ended for good (ADR-036 point 6: a probe's result written to its
# entry): asked with the workspace, the job's id and payload and its end (`succeeded` or `failed`), in the transaction
# that ends the job, holding the job's row lock, once the job's row says so. Whatever it raises rolls the end back with
# it. Only a type with `ends` has it. It may return what is to follow once the end is committed, and only then (a
# warning to log): run after the commit, never when the transaction rolls back.
AfterCommit = Callable[[], None]
Ended = Callable[["Writes", UUID, UUID, Mapping[str, Any], str], AfterCommit | None]

# Rows a type's jobs take before their own (ADR-070; the T006 slice 9 port's review round 2, F02 and F03: an images or
# structure job's save, which a cancel of the save takes before its jobs' rows and the resources it made): asked with
# the workspace and the job's id first thing in each transaction of complete, fail and block, and in reap's
# transaction that ends a job whose last lease ran out (not its batch to retry_wait, which locks the jobs' rows alone),
# before the write-back and the job's row, so what a write-back or an `ended` record locks after them (the job's row,
# the resource, a next job's reference to the save) is taken in that order too, whichever way the job ends. It writes
# nothing; what it locks is held to the commit. Not for renew: the heartbeat takes the job's row alone.
First = Callable[["Writes", UUID, UUID], None]


@dataclass(frozen=True)
class JobType:
    name: str
    fields: Mapping[str, Kind]
    required: frozenset[str] = field(default_factory=frozenset)
    when_failed: WhenFailed | None = None
    ends: Ends | None = None
    ended: Ended | None = None
    first: First | None = None


@dataclass(frozen=True)
class Claimed:
    id: UUID
    workspace_id: UUID
    type: str
    payload: Mapping[str, Any]
    attempt: int
    max_attempts: int
    lease_token: UUID
    lease_expires_at: datetime


_TYPES: dict[str, JobType] = {}


def register(job_type: JobType) -> None:
    """Declare a job type. Declaring the same name twice must give the same definition."""
    if not _NAME.fullmatch(job_type.name) or not job_type.required <= job_type.fields.keys():
        raise ValueError(f"bad job type declaration {job_type.name!r}")
    for name, kind in job_type.fields.items():
        if not _NAME.fullmatch(name):
            raise ValueError(f"bad field name {name!r} in job type {job_type.name!r}")
        if kind not in ("uuid", "int", "hex64") and not (
            isinstance(kind, frozenset) and kind and all(isinstance(value, str) for value in kind)
        ):
            raise ValueError(
                f"field {name!r} of job type {job_type.name!r}: a kind is uuid, int, hex64 or a frozenset of str"
            )
    if job_type.when_failed is not None and job_type.ends is not None:
        raise ValueError(f"job type {job_type.name!r}: when_failed or ends, not both")
    if job_type.ended is not None and job_type.ends is None:
        raise ValueError(f"job type {job_type.name!r}: ended only with ends")
    frozen = JobType(
        job_type.name, MappingProxyType(dict(job_type.fields)), frozenset(job_type.required), job_type.when_failed,
        job_type.ends, job_type.ended, job_type.first,
    )  # fmt: skip
    if _TYPES.setdefault(frozen.name, frozen) != frozen:  # a copy: later changes to the caller's dict do not count
        raise ValueError(f"job type {job_type.name!r} is already declared differently")


def check_payload(job_type: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    """The payload as stored: only declared fields, each of its declared kind. Raises BadJob otherwise."""
    declared = _TYPES.get(job_type)
    if declared is None:
        raise BadJob("unknown job type")
    if not isinstance(payload, Mapping) or not all(isinstance(key, str) for key in payload):
        raise BadJob("payload must be an object")
    if unknown := payload.keys() - declared.fields.keys():
        raise BadJob(f"undeclared payload fields: {sorted(unknown)}")
    if missing := declared.required - payload.keys():
        raise BadJob(f"missing payload fields: {sorted(missing)}")
    stored: dict[str, Any] = {}
    for key, value in payload.items():
        kept = _reference(declared.fields[key], value)
        if kept is None:
            raise BadJob(f"payload field {key!r} is not of its declared kind")
        stored[key] = kept
    return stored


def _reference(kind: Kind, value: object) -> str | int | None:
    """The value as stored when it is of its declared kind, else None."""
    if kind == "uuid":
        if isinstance(value, UUID):
            return str(value)
        if isinstance(value, str) and _is_uuid(value):
            return str(UUID(value))
        return None
    if kind == "int":
        return value if type(value) is int and value in _INT_RANGE else None
    if kind == "hex64":
        return value if type(value) is str and HEX64.fullmatch(value) else None
    return value if isinstance(value, str) and value in kind else None


def _is_uuid(value: str) -> bool:
    try:
        return str(UUID(value)) == value.lower()
    except ValueError:
        return False


def _positive(lease: timedelta) -> timedelta:
    if lease <= timedelta(0):
        raise ValueError("a lease must be positive")
    return lease


def _code(error_code: str) -> str:
    if not _CODE.fullmatch(error_code):
        raise ValueError("error_code must be a short code, not a message")
    return error_code


def _scope(conn: Connection, workspace_id: UUID) -> None:
    conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(workspace_id)})


def backoff(attempt: int) -> timedelta:
    """Wait before attempt + 1: 30 s after the first failure, doubling, at most an hour."""
    return min(BACKOFF_BASE * (1 << min(max(attempt - 1, 0), 7)), BACKOFF_CAP)  # 30 s * 2**7 passes the cap


def enqueue(
    conn: Connection | Writes,
    workspace_id: UUID,
    job_type: str,
    payload: Mapping[str, Any],
    *,
    dedupe_key: str,
    priority: int = 0,
    max_attempts: int = 3,
    ingestion_id: UUID | None = None,
    item_id: UUID | None = None,
    job_id: UUID | None = None,
) -> UUID:
    """Queue a job in the caller's transaction (or a write-back's), which must be scoped to workspace_id.

    The same dedupe key returns the job already there when it is the same job: same type, payload, ingestion and
    item. Otherwise DuplicateJob. `job_id`, when given, is the new job's id: a caller that must name the job again
    after it is gone (a receipt replayed after the retention cleanup removed the job) derives it from its own record.
    """
    stored = check_payload(job_type, payload)
    params = _job(workspace_id, job_type, stored, dedupe_key, priority, max_attempts, ingestion_id, item_id, job_id)
    for _ in range(ENQUEUE_TRIES):
        new = conn.execute(INSERT_JOB, params).scalar_one_or_none()
        if new is not None:
            return UUID(str(new))
        there = conn.execute(EXISTING_JOB, {"ws": workspace_id, "key": dedupe_key}).one_or_none()
        if there is None:
            continue  # the job it collided with was removed in between (retention cleanup): insert again
        if (there.type, there.payload, _uuid(there.ingestion_id), _uuid(there.item_id)) != (
            job_type,
            stored,
            _uuid(ingestion_id),
            _uuid(item_id),
        ):
            raise DuplicateJob("the dedupe key names another job")
        return UUID(str(there.id))
    raise DuplicateJob("the dedupe key kept changing hands")


def enqueue_unless_taken(
    conn: Connection | Writes,
    workspace_id: UUID,
    job_type: str,
    payload: Mapping[str, Any],
    *,
    dedupe_key: str,
    priority: int = 0,
    max_attempts: int = 3,
    ingestion_id: UUID | None = None,
    item_id: UUID | None = None,
) -> UUID | None:
    """Queue a job, as enqueue does, unless a job has its dedupe key already, whichever job that is: None then. The key
    is read first with no lock (TAKEN), and the job inserted only when no committed job has it (ON CONFLICT DO NOTHING
    still for one queued after that read). The job there is neither locked nor waited for, even when another
    transaction has changed it and not committed yet (an insert that meets its key would wait for that commit), so a
    caller that holds rows the job's owners take after the job (a cancel takes its save's jobs and sets them
    cancelled, then takes the resources the save made) never waits for them: one job for one input, whoever queued it
    (ADR-062 point 1). A job queued after the read and not committed yet is still waited for by the insert: the caller
    keeps those out (the structure job's extraction holds the resource every queuing of its version holds first)."""
    stored = check_payload(job_type, payload)
    params = _job(workspace_id, job_type, stored, dedupe_key, priority, max_attempts, ingestion_id, item_id, None)
    if conn.execute(TAKEN, {"ws": workspace_id, "key": dedupe_key}).scalar_one_or_none() is not None:
        return None  # a committed job has the key, read as it was committed: neither locked nor waited for
    new = conn.execute(INSERT_JOB, params).scalar_one_or_none()  # one queued since the read: nothing inserted
    return None if new is None else UUID(str(new))


def _job(
    workspace_id: UUID,
    job_type: str,
    stored: Mapping[str, Any],
    dedupe_key: str,
    priority: int,
    max_attempts: int,
    ingestion_id: UUID | None,
    item_id: UUID | None,
    job_id: UUID | None,
) -> dict[str, Any]:
    """INSERT_JOB's parameters."""
    return {
        "ws": workspace_id,
        "ingestion": ingestion_id,
        "item": item_id,
        "type": job_type,
        "payload": json.dumps(stored),
        "key": dedupe_key,
        "priority": priority,
        "max": max_attempts,
        "id": job_id,
    }


def _uuid(value: object) -> UUID | None:
    return None if value is None else UUID(str(value))


INSERT_JOB = text("""
INSERT INTO jobs(id, workspace_id, ingestion_id, item_id, type, payload, dedupe_key, priority, max_attempts)
VALUES (COALESCE(CAST(:id AS uuid), gen_random_uuid()), :ws, :ingestion, :item, :type, CAST(:payload AS jsonb), :key,
        :priority, :max)
ON CONFLICT (workspace_id, dedupe_key) DO NOTHING
RETURNING id
""")

# FOR KEY SHARE keeps the job found from being deleted until the caller's transaction ends, without holding up the
# claim and the transitions, which lock with FOR NO KEY UPDATE: a replayed enqueue never delays a heartbeat or a claim.
EXISTING_JOB = text("""
SELECT id, type, payload, ingestion_id, item_id FROM jobs WHERE workspace_id = :ws AND dedupe_key = :key
FOR KEY SHARE
""")
# Whether a committed job has the key (enqueue_unless_taken): a plain read, which neither locks the row nor waits for a
# transaction that changed it and has not committed yet.
TAKEN = text("SELECT 1 FROM jobs WHERE workspace_id = :ws AND dedupe_key = :key")


CLAIM = text("""
WITH candidate AS (
  SELECT id FROM jobs
  WHERE workspace_id = :ws
    AND type = ANY(:types)
    AND state IN ('queued', 'retry_wait')
    AND next_run_at <= now()
    AND attempt < max_attempts
  ORDER BY priority DESC, created_at ASC, id ASC
  FOR NO KEY UPDATE SKIP LOCKED LIMIT 1
)
UPDATE jobs j
SET state = 'running', attempt = attempt + 1,
    lease_token = :token, lease_expires_at = clock_timestamp() + :lease,
    updated_at = clock_timestamp()
FROM candidate c WHERE j.id = c.id
RETURNING j.id, j.workspace_id, j.type, j.payload, j.attempt, j.max_attempts, j.lease_token, j.lease_expires_at
""")

# A lease that ran out with attempts left: the job waits to be retried. One that was the last: see reap.
REAP = text("""
WITH expired AS (
  SELECT id FROM jobs
  WHERE workspace_id = :ws AND state = 'running' AND lease_expires_at <= clock_timestamp()
    AND attempt < max_attempts
  FOR NO KEY UPDATE SKIP LOCKED
)
UPDATE jobs j
SET state = 'retry_wait', next_run_at = now(), lease_token = NULL, lease_expires_at = NULL,
    error_code = :code, updated_at = clock_timestamp()
FROM expired e WHERE j.id = e.id
RETURNING j.id
""")

EXPIRED_FOR_GOOD = text("""
SELECT id, type, payload, lease_token FROM jobs
WHERE workspace_id = :ws AND state = 'running' AND lease_expires_at <= clock_timestamp()
  AND attempt >= max_attempts
""")

FAIL_EXPIRED = text("""
WITH held AS (
  SELECT id FROM jobs
  WHERE id = :id AND workspace_id = :ws AND state = 'running' AND lease_token = :token
    AND lease_expires_at <= clock_timestamp()
  FOR NO KEY UPDATE SKIP LOCKED
)
UPDATE jobs j SET state = 'failed', next_run_at = now(), lease_token = NULL, lease_expires_at = NULL,
    error_code = :code, updated_at = clock_timestamp()
FROM held h WHERE j.id = h.id
RETURNING j.id
""")

# A job whose last lease passed, held for its type's `ends` (none held elsewhere is waited for), and how it then ends.
LOCK_EXPIRED = text("""
SELECT 1 FROM jobs
WHERE id = :id AND workspace_id = :ws AND state = 'running' AND lease_token = :token
  AND lease_expires_at <= clock_timestamp()
FOR NO KEY UPDATE SKIP LOCKED
""")
SUCCEED_EXPIRED = text("""
UPDATE jobs SET state = 'succeeded', lease_token = NULL, lease_expires_at = NULL, error_code = NULL,
    updated_at = clock_timestamp()
WHERE id = :id AND workspace_id = :ws AND state = 'running' AND lease_token = :token
  AND lease_expires_at <= clock_timestamp()
RETURNING id
""")

# How long reaping waits for a row another transaction holds (a write-back of the job it reaps, say) before it leaves
# that job to the next round: the worker's cycle is not held up by one job (closing check F3).
REAP_LOCK_TIMEOUT = text("SET LOCAL lock_timeout = '200ms'")
LOCK_NOT_AVAILABLE = "55P03"  # lock_timeout ran out

# The id of the current transaction (assigned now if it has none): a write-back that commits or rolls back by statement
# leaves the transition in another one.
TRANSACTION_ID = text("SELECT pg_current_xact_id()::text")

# renew, complete, fail and block first take the job's row lock (LOCK), then check the lease in a statement of
# their own. A statement that waits for a row lock does not re-check its conditions when the holder rolls back, so
# a lease that ran out during the wait would still pass a check made in the waiting statement.
LOCK = text("SELECT 1 FROM jobs WHERE id = :id AND workspace_id = :ws FOR NO KEY UPDATE")

STILL_HELD = text("""
SELECT 1 FROM jobs
WHERE id = :id AND workspace_id = :ws AND state = 'running'
  AND lease_token = :token AND lease_expires_at > clock_timestamp()
""")

RENEW = text("""
UPDATE jobs SET lease_expires_at = clock_timestamp() + :lease, updated_at = clock_timestamp()
WHERE id = :id AND workspace_id = :ws AND state = 'running'
  AND lease_token = :token AND lease_expires_at > clock_timestamp()
RETURNING lease_expires_at
""")

SUCCEED = text("""
UPDATE jobs SET state = 'succeeded', lease_token = NULL, lease_expires_at = NULL, error_code = NULL,
    updated_at = clock_timestamp()
WHERE id = :id AND workspace_id = :ws AND state = 'running'
  AND lease_token = :token AND lease_expires_at > clock_timestamp()
RETURNING id
""")

FAIL = text("""
UPDATE jobs SET state = :state, next_run_at = CASE WHEN :again THEN clock_timestamp() + :wait ELSE next_run_at END,
    lease_token = NULL, lease_expires_at = NULL, error_code = :code, updated_at = clock_timestamp()
WHERE id = :id AND workspace_id = :ws AND state = 'running'
  AND lease_token = :token AND lease_expires_at > clock_timestamp()
RETURNING state
""")

BLOCK = text("""
UPDATE jobs SET state = 'blocked', lease_token = NULL, lease_expires_at = NULL, error_code = :code,
    updated_at = clock_timestamp()
WHERE id = :id AND workspace_id = :ws AND state = 'running'
  AND lease_token = :token AND lease_expires_at > clock_timestamp()
RETURNING id
""")


def claim(engine: Engine, workspace_id: UUID, types: Collection[str], *, lease: timedelta = LEASE) -> Claimed | None:
    """Take the next due job of the given types in one workspace and start its lease, or None when none is due.

    A worker names the types it has handlers for, so a job no running worker can handle waits instead of failing.
    """
    if isinstance(types, str):
        raise TypeError("types is a collection of job type names, not one name")
    params = {"ws": workspace_id, "types": list(types), "token": uuid4(), "lease": _positive(lease)}
    with engine.begin() as conn:
        _scope(conn, workspace_id)
        row = conn.execute(CLAIM, params).one_or_none()
    if row is None:
        return None
    return Claimed(
        id=row.id,
        workspace_id=row.workspace_id,
        type=row.type,
        payload=row.payload,
        attempt=row.attempt,
        max_attempts=row.max_attempts,
        lease_token=row.lease_token,
        lease_expires_at=row.lease_expires_at,
    )


def reap(engine: Engine, workspace_id: UUID) -> list[UUID]:
    """End the leases that have passed in one workspace; returns the jobs taken back.

    A job with attempts left waits to be retried. A job whose last lease ran out fails for good, each in a transaction
    of its own: its type's record first, then the job's row, locked and checked again (still running on that lease),
    which is the order a worker's write-back takes (the type's rows, then the job's), so the two never wait on each
    other in a circle (R8-04). Reaping does not wait for either: a row another transaction holds past
    REAP_LOCK_TIMEOUT, or a job row held at all, leaves the job to the next round, its record rolled back with it; so
    does a job that finished, was renewed or was reaped meanwhile. A job type with `ends` is asked first, holding the
    job's row (one held elsewhere is left to the next round): succeeded or failed as its records say, a job they say
    is still under way (`waiting`, or a failure `under_way`) left to the next round, else failed lease_expired. The
    rows a type takes first (`JobType.first`) come before all of that, within the same timeout.
    """
    with engine.begin() as conn:
        _scope(conn, workspace_id)
        taken: list[UUID] = list(conn.execute(REAP, {"ws": workspace_id, "code": LEASE_EXPIRED}).scalars())
        last = conn.execute(EXPIRED_FOR_GOOD, {"ws": workspace_id}).all()
    for row in last:
        after: AfterCommit | None = None
        with engine.connect() as conn:
            transaction = conn.begin()
            try:
                _scope(conn, workspace_id)
                conn.execute(REAP_LOCK_TIMEOUT)
                params = {"id": row.id, "ws": workspace_id, "token": row.lease_token, "code": LEASE_EXPIRED}
                declared = _TYPES.get(row.type)
                _first(conn, row.type, workspace_id, row.id)  # within REAP_LOCK_TIMEOUT too
                verdict = None
                if declared is not None and declared.ends is not None:
                    if conn.execute(LOCK_EXPIRED, params).scalar_one_or_none() is None:
                        transaction.rollback()
                        continue  # held elsewhere, or no longer expired on that lease: the next round
                    verdict = declared.ends(Writes(conn), workspace_id, row.id, row.payload)
                if verdict is not None and (
                    verdict.state == "waiting" or (verdict.state == "failed" and verdict.under_way)
                ):
                    transaction.rollback()
                    continue  # still under way: the next round
                if verdict is not None and verdict.state == "succeeded":
                    end = "succeeded"
                    reaped = conn.execute(SUCCEED_EXPIRED, params).scalar_one_or_none() is not None
                else:
                    end = "failed"
                    if verdict is not None and verdict.code:
                        params["code"] = _code(verdict.code)
                    _when_failed(conn, row.type, workspace_id, row.payload, params["code"])
                    reaped = conn.execute(FAIL_EXPIRED, params).scalar_one_or_none() is not None
                if reaped:
                    after = _ended(conn, row.type, workspace_id, row.id, row.payload, end)
            except OperationalError as error:
                transaction.rollback()
                if getattr(error.orig, "sqlstate", None) != LOCK_NOT_AVAILABLE:
                    raise
                continue  # a row held past the timeout: the next round
            if not reaped:
                transaction.rollback()
                continue
            transaction.commit()
        if after is not None:
            after()
        taken.append(row.id)
    return taken


def _when_failed(conn: Connection, job_type: str, workspace_id: UUID, payload: Mapping[str, Any], code: str) -> None:
    """The job type's own record of a job that failed for good, in the transaction that marks it failed."""
    declared = _TYPES.get(job_type)
    if declared is not None and declared.when_failed is not None:
        declared.when_failed(Writes(conn), workspace_id, payload, code)


def _first(conn: Connection, job_type: str, workspace_id: UUID, job_id: UUID) -> bool:
    """The rows the job type takes before the job's own (`JobType.first`), if it names any: whether it does."""
    declared = _TYPES.get(job_type)
    if declared is None or declared.first is None:
        return False
    _plain(declared.first(Writes(conn), workspace_id, job_id))
    return True


def _ended(
    conn: Connection, job_type: str, workspace_id: UUID, job_id: UUID, payload: Mapping[str, Any], end: str
) -> AfterCommit | None:
    """The job type's own record of how a job ended for good (`JobType.ended`), in the transaction that ends it, once
    the job's row says so; with what it returns to run once that transaction is committed."""
    declared = _TYPES.get(job_type)
    if declared is not None and declared.ended is not None:
        return declared.ended(Writes(conn), workspace_id, job_id, payload, end)
    return None


def _held(job: Claimed) -> dict[str, Any]:
    return {"id": job.id, "ws": job.workspace_id, "token": job.lease_token}


@contextmanager
def _scoped(engine: Engine, job: Claimed) -> Iterator[Connection]:
    """A transaction scoped to the job's workspace."""
    with engine.begin() as conn:
        _scope(conn, job.workspace_id)
        yield conn


@contextmanager
def _holding(engine: Engine, job: Claimed) -> Iterator[Connection]:
    """A transaction scoped to the job's workspace that holds the job's row lock (the heartbeat's)."""
    with _scoped(engine, job) as conn:
        conn.execute(LOCK, _held(job))
        yield conn


@contextmanager
def _ending(engine: Engine, job: Claimed, write: WriteBack | None = None) -> Iterator[Connection]:
    """A transaction scoped to the job's workspace for fail, which ends the job: the rows its type takes first, then,
    with `write`, the lease checked and `write` run (_write_then), then the job's row lock. With no `write`, the job's
    row is taken right after those rows and the lease is checked under it by the caller's statement alone, as before
    JobType.first: a check before the lock would read the expiry a renew of the same lease has not committed yet, and
    lose the failure (the T006 slice 9 port's review round 3 F03)."""
    with _scoped(engine, job) as conn:
        if write is None:
            _first(conn, job.type, job.workspace_id, job.id)
            conn.execute(LOCK, _held(job))
        else:
            _write_then(conn, job, write)
        yield conn


def _write_then(conn: Connection, job: Claimed, write: WriteBack | None) -> None:
    """Check the lease, take the rows the job's type takes first (`JobType.first`), run `write` without holding the
    job's row, then take the row lock for the final check.

    A lease already gone never reaches `write`, nor waits for those rows; once they are taken (they may have waited for
    a transaction that ended the lease meanwhile: a cancel of the save, which takes them first) the lease is checked
    again, so a write-back that stores files never runs for a job already ended (a rollback does not take back what
    storage wrote: ADR-048 point 5; the T006 slice 9 port's review round 3 F01). The caller's final statement checks
    the lease again under the lock.
    """
    _transition(conn, STILL_HELD, _held(job))
    if _first(conn, job.type, job.workspace_id, job.id):
        _transition(conn, STILL_HELD, _held(job))
    if write is not None:
        before = conn.execute(TRANSACTION_ID).scalar_one()
        _plain(write(Writes(conn)))
        if conn.execute(TRANSACTION_ID).scalar_one() != before:
            raise TypeError("a write-back ended the job's transaction; the new state is not recorded")
    conn.execute(LOCK, _held(job))


def _plain(written: object) -> None:
    """What a write-back (or a type's record of a failure) returned: None, or it is refused (TypeError)."""
    if written is not None:  # a coroutine, generator or context manager: its body may not have run
        if isinstance(written, Coroutine | Generator):
            written.close()
        raise TypeError("a write-back must be a plain function returning None")


def _transition(conn: Connection, statement: TextClause, params: dict[str, Any]) -> Any:
    """Run a transition under the row lock; LeaseLost (rolling the transaction back) when the lease is gone."""
    result = conn.execute(statement, params).scalar_one_or_none()
    if result is None:
        raise LeaseLost
    return result


def renew(engine: Engine, job: Claimed, *, lease: timedelta = LEASE) -> datetime:
    """Extend the lease from the database's current time; returns the new expiry. Raises LeaseLost."""
    params = {**_held(job), "lease": _positive(lease)}
    with _holding(engine, job) as conn:
        expires: datetime = _transition(conn, RENEW, params)
    return expires


def complete(
    engine: Engine, job: Claimed, write: WriteBack | None = None, *, before_commit: BeforeCommit | None = None
) -> None:
    """Commit the handler's writes together with `succeeded`, or nothing at all. Raises LeaseLost.

    The lease is checked before the writes run and again, under the row lock and on the database's current time, by
    the statement that marks the job succeeded: writes that take the job past its lease are rolled back with it.
    `before_commit` runs after that statement, under the row lock; whatever it raises rolls everything back.
    """
    with _scoped(engine, job) as conn:
        _write_then(conn, job, write)
        _transition(conn, SUCCEED, _held(job))
        after = _ended(conn, job.type, job.workspace_id, job.id, job.payload, "succeeded")
        if before_commit is not None:
            before_commit()
    if after is not None:
        after()


def fail(
    engine: Engine,
    job: Claimed,
    error_code: str,
    *,
    retryable: bool,
    before_commit: BeforeCommit | None = None,
    not_before: timedelta | None = None,
    write: WriteBack | None = None,
) -> str:
    """Record a failed attempt; returns the new state: retry_wait or failed, or, as a type's `ends` says, succeeded.
    Raises LeaseLost.

    The backoff counts from the database's current time when the failure is recorded; `not_before`, a wait the
    failure itself asks for (a server's Retry-After), makes it at least that long, at most BACKOFF_CAP.
    `write`, what the failure decided (worker.Fail's), is written in the transaction that records it, as complete's
    write-back: the lease checked before it, the job's row taken after it; so a type's `ends` reads it, and its
    `when_failed` record comes after it. `before_commit` as in complete.
    """
    again = retryable and job.attempt < job.max_attempts
    params = {
        **_held(job),
        "state": "retry_wait" if again else "failed",
        "again": again,
        "wait": backoff(job.attempt) if not_before is None else max(backoff(job.attempt), min(not_before, BACKOFF_CAP)),
        "code": _code(error_code),
    }
    declared = _TYPES.get(job.type)
    if declared is not None and declared.ends is not None:
        ends = declared.ends
        after = None
        with _ending(engine, job, write) as conn:
            verdict = ends(Writes(conn), job.workspace_id, job.id, job.payload)
            ended = "succeeded"
            if verdict is not None and verdict.state == "succeeded":
                _transition(conn, SUCCEED, _held(job))
            else:
                if verdict is not None and verdict.state == "failed" and retryable:
                    code = _code(verdict.code or error_code)
                    params |= {"state": "failed", "again": False, "code": code}
                ended = str(_transition(conn, FAIL, params))
            if ended != "retry_wait":
                after = _ended(conn, job.type, job.workspace_id, job.id, job.payload, ended)
            if before_commit is not None:
                before_commit()
        if after is not None:
            after()
        return ended
    if not again and declared is not None and declared.when_failed is not None:
        # The type's record of the end first, then the job row's lock and the lease checked on the database's time,
        # as complete and block write back: a lease lost while the record waited rolls it all back (R3-03).
        when_failed = declared.when_failed

        def recorded(w: Writes) -> None:  # the failure's write, then the type's record of it: each returns None
            if write is not None:
                _plain(write(w))
            _plain(when_failed(w, job.workspace_id, job.payload, params["code"]))

        with _scoped(engine, job) as conn:
            _write_then(conn, job, recorded)
            state: str = _transition(conn, FAIL, params)
            if before_commit is not None:
                before_commit()
        return state
    with _ending(engine, job, write) as conn:
        state = _transition(conn, FAIL, params)
        if before_commit is not None:
            before_commit()
    return state


def block(
    engine: Engine,
    job: Claimed,
    error_code: str,
    write: WriteBack | None = None,
    *,
    before_commit: BeforeCommit | None = None,
) -> None:
    """Park the job outside the queue until whoever blocked it moves it back. Raises LeaseLost.

    `write` records what the job waits for (a connector request, for example) in the same transaction, so the
    request exists exactly when the job is blocked on it. `before_commit` as in complete.
    """
    code = _code(error_code)
    with _scoped(engine, job) as conn:
        _write_then(conn, job, write)
        _transition(conn, BLOCK, {**_held(job), "code": code})
        if before_commit is not None:
            before_commit()
