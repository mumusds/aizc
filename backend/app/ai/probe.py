"""AI probes (testAIProvider, ADR-036 point 6): what a probe job holds and what each of its attempts sends.

A probe is an `ai_probe` job, at most MAX_ATTEMPTS attempts. Its payload holds references only (T019): the entry, the
version the user confirmed (the entry's fingerprint, app.ai.fingerprint.version), the total the user allowed for the
probe and its retries in whole cents (0 to 100, from the validated two-decimal amount), and who asked. Its dedupe key
is the request's Idempotency-Key within the workspace, so a retried request finds the job its first try queued.

Each attempt sends a synthetic request that holds no resource content, through every check of the egress: a user
message `ping` with `max_tokens` 1 for a generation entry, the input `ping` for an embedding entry, and `ping` as
the query and the one document for a rerank entry.

The worker runs each attempt (`handler`): the egress decides it under the settings row's and the job row's locks,
records its run with the job, and sends it. A run that ended `ok` ends the job succeeded, one that ended `failed` (on
the entry) ends it failed, and `none` retries while attempts are left; the egress's refusals for the job (the version
confirmed, what was allowed, the day's budget) end it failed, and an entry repriced, changed or gone by the last hop
ends it `provider_changed`. While a run of the job still in flight holds part of what is left, or the entry's role
the request was made for is not the confirmed entry's, the attempt is decided again within the same claim, its locks
let go and its lease renewed meanwhile, so no attempt is used. An attempt whose lease is lost writes nothing back, and
the job's last attempt leaves to the reaper what it cannot decide (a run still in flight, the database's error).

However an attempt ends the job other than succeeded, the job's runs have the last word, read under the job's row
lock in the transaction that ends it (`_ends`, the job type's `ends`), which is the lock settling a run takes first:
one that ended ok ends it succeeded, one that ended failed ends a retry failed. The reaper asks the same of a job
whose last lease passed, and leaves it running while a run of it is still in flight within its grace, even beside one
that ended failed: only an ok ends it sooner (ADR-036 point 6).
"""

import logging
import math
import threading
import time
from collections.abc import Mapping
from datetime import timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError

from app import jobs, worker
from app.ai import adapter, egress, fingerprint
from app.ai.fake import Fake
from app.config import AppConfig
from app.db import RuntimeRoleError, set_context

AI_PROBE = "ai_probe"
MAX_ATTEMPTS = 3
PURPOSE, PROMPT_VERSION = "probe", "probe-1"  # what its runs record
TIMEOUT = 30.0  # seconds: each attempt's call, from which a later attempt's grace for it counts
PAUSE = 1.0  # seconds between decisions while a run of the job in flight holds part of what is left
# Past this, no run of the job can still count as in flight (its time limit and the grace, with room): an attempt
# decided once more after it and still waiting (the runs' clock is the database's, this one the worker's) ends as a
# failed attempt, or, on the job's last, leaves the job to the reaper, which waits for runs in flight (ADR-036 point 6).
WAIT_BOUND = TIMEOUT + egress.PROBE_GRACE + 30.0
# The handler's: waiting, a pause, one last decision and its call, and writing back.
STEP = timedelta(seconds=WAIT_BOUND + PAUSE + TIMEOUT + 60.0)
# The egress's refusals after which the attempt is decided again within the claim: not an attempt (ADR-036 point 6).
AGAIN = frozenset({"probe_waits", "role_changed"})
# The egress's refusals that end the job failed, whatever its run's outcome (ADR-036 point 6).
JOB_FAILURES = frozenset({"provider_changed", "max_cost_exhausted", "budget_exhausted"})
# The last hop's refusals of an entry whose prices or identity changed since the attempt reserved, or that is gone:
# another version than the one confirmed, so the job ends provider_changed, whichever step saw it (ADR-036 point 6).
CHANGED = frozenset({"price_changed", "entry_changed", "entry_not_found"})
READ_ROLE = "SELECT role FROM provider_configs WHERE workspace_id = :ws AND id = :id"
log = logging.getLogger(__name__)


def _ends(writes: jobs.Writes, workspace_id: UUID, job_id: UUID, payload: Mapping[str, Any]) -> jobs.Verdict | None:
    """How a probe job ends, by its runs as they stand under the job's row lock (ADR-036 point 6; T029 slice 4c-2):
    one ended ok, succeeded; one ended failed, failed with the first such run's error, `under_way` while another is
    still in flight within its call's time limit and the grace (it may yet end ok: the reaper waits for it, R3-01); one
    in flight so, waiting (the reaper leaves the job for its next round); else nothing to say."""
    params = {"ws": workspace_id, "job": job_id, "most": egress.PROBE_MOST, "timeout": TIMEOUT}
    runs = writes.execute(text(egress.PROBE_RUNS), params | {"grace": egress.PROBE_GRACE}).one()
    if runs.ok:
        return jobs.Verdict("succeeded")
    if runs.failed:
        return jobs.Verdict("failed", runs.failed_error or "probe_failed", under_way=runs.in_flight)
    return jobs.Verdict("waiting") if runs.in_flight else None


# A time as the database writes one into JSON (to_jsonb of a timestamptz, as settling a run writes it): a date (a year
# of four digits or more, ` BC` after the offset for one before the first), a time and its offset, one fixed, finite
# instant. PostgreSQL takes `now`, `today`, `infinity` and the like as a timestamptz too; none of them is when a result
# was checked (R1-02, R3-02).
WRITTEN_TIME = (
    r"^[0-9]{4,}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?(Z|[+-][0-9]{2}(:[0-9]{2}){0,2})( BC)?$"
)


def _time_in(obj: str, key: str) -> str:
    """SQL: whether the JSON object `obj` holds at `key` a time as WRITTEN_TIME says."""
    found = f"{obj}->>'{key}'"
    return (f"jsonb_typeof({obj}->'{key}') = 'string' AND {found} ~ '{WRITTEN_TIME}'"
            f" AND pg_input_is_valid({found}, 'timestamptz')")  # fmt: skip


def _uuid_in(obj: str, key: str) -> str:
    """SQL: whether the JSON object `obj` holds a uuid at `key`."""
    return f"jsonb_typeof({obj}->'{key}') = 'string' AND pg_input_is_valid({obj}->>'{key}', 'uuid')"


# The run that decided a probe job's end (ADR-036 point 6, write-back): of its runs that ended ok (it succeeded) or
# failed (it failed), the first, as PROBE_RUNS takes the error of the first failed one, with when it was checked: the
# database's time its result was settled, recorded in the run (`checked_at`), whoever ends the job. The time is kept as
# the run's text, and taken as a timestamptz only in the database: not every time PostgreSQL holds fits a Python
# datetime (one in the year 9999 with a negative offset is in the year 10000 in UTC, R2-01).
DECIDED = f"""SELECT id, result->>'checked_at' AS checked_at FROM ai_runs
              WHERE workspace_id = :ws AND job_id = :job AND result->>'probe_outcome' = :outcome
                AND {_time_in("result", "checked_at")}
              ORDER BY created_at, id LIMIT 1"""  # noqa: S608
# How a probe job ended, read in the transaction that ends it: one that ended `provider_changed` leaves its entry's
# health as it was (ADR-036 point 6), though a run of the version confirmed failed before the entry was changed (and
# the entry was changed back since, R1-03).
ENDED_AS = "SELECT error_code FROM jobs WHERE workspace_id = :ws AND id = :job"
KEEPS_HEALTH = frozenset({"provider_changed"})
# How long writing a result waits for its entry's row, held by a save of the entry or by a last hop writing another
# probe's request (at most its call's time limit): past it, the job's end is not written now (the worker writes its
# outcome back once more, then leaves it to its lease and the reaper, which writes it once the row is free). A shorter
# wait already set (the reaper's) stands. It bounds taking the row in all: the entries' table's lock first (one wait,
# which lock_timeout bounds, R4-01), then the row's within what is left, as that statement's statement_timeout too:
# lock_timeout times each wait apart, and the row may be held by several transactions at once (last hops, FOR SHARE)
# that let it go one after another, or that more keep joining (R3-01). Past it, a last try that does not wait, the
# table's lock held by then: the row still held raises LockNotAvailable, as one wait running out does, which the worker
# and the reaper take as a row held. The reaper raises any other error, a statement cancelled before its time limit
# too (pg_cancel_backend, R4-02). The statement's time limit is set back once the row is taken.
RECORD_LOCK_WAIT = TIMEOUT + 5.0  # seconds
RECORD_LOCK_TIMEOUT = """SELECT set_config('lock_timeout', CASE
    WHEN current_setting('lock_timeout')::interval > interval '0'
         AND current_setting('lock_timeout')::interval <= make_interval(secs => :most)
    THEN current_setting('lock_timeout') ELSE CAST(CAST(:most * 1000 AS bigint) AS text) END, true)"""
TIMEOUTS_NOW = """SELECT EXTRACT(epoch FROM current_setting('lock_timeout')::interval) AS wait,
                          current_setting('statement_timeout') AS was,
                          EXTRACT(epoch FROM current_setting('statement_timeout')::interval) AS was_seconds"""
ENTRIES_TABLE_LOCK = "LOCK TABLE provider_configs IN ROW SHARE MODE"  # as taking a row FOR NO KEY UPDATE takes it
STATEMENT_TIMEOUT_SET = "SELECT set_config('statement_timeout', :ms, true)"
STATEMENT_TIMEOUT_BACK = "SELECT set_config('statement_timeout', :was, true)"
QUERY_CANCELED = "57014"  # statement_timeout ran out
# The entry, its row locked, as its fingerprint is worked out (app.ai.fingerprint): after the job's row, as settling a
# run and reserving an attempt take them.
ENTRY_FOR_RECORD = f"""SELECT location, role, provider_type, base_url AS stored_base_url, model_name, connector_id,
                              {fingerprint.stored()}
                       FROM provider_configs WHERE workspace_id = :ws AND id = :id FOR NO KEY UPDATE"""  # noqa: S608
ENTRY_FOR_RECORD_NOWAIT = ENTRY_FOR_RECORD + " NOWAIT"
# Whether the entry's capabilities hold a result as RECORD writes one: all five of its fields, each of its kind (R1-01).
_PROBE = "capabilities->'probe'"
WRITTEN_RESULT = " AND ".join([
    "jsonb_typeof(capabilities) = 'object'", f"jsonb_typeof({_PROBE}) = 'object'",
    f"jsonb_typeof({_PROBE}->'healthy') = 'boolean'", _time_in(_PROBE, "checked_at"), _uuid_in(_PROBE, "job_id"),
    _uuid_in(_PROBE, "run_id"), f"jsonb_typeof({_PROBE}->'version') = 'string'",
    f"{_PROBE}->>'version' ~ '^[0-9a-f]{{64}}$'",
])  # fmt: skip
# The probe's result in the entry's capabilities, unless the one there was checked later (or at the same time, by a run
# whose id is not smaller): a reaper ending an old job does not overwrite a later probe's result. One there that is not
# a result as written here counts as older. The time is the deciding run's own text (DECIDED), passed twice: one
# parameter used as text and as a timestamptz would be taken as a timestamptz, and written back as its own rendering.
RECORD = f"""UPDATE provider_configs
    SET capabilities = jsonb_set(CASE WHEN jsonb_typeof(capabilities) = 'object' THEN capabilities ELSE '{{}}' END,
                                 '{{probe}}', jsonb_build_object('healthy', CAST(:healthy AS boolean),
                                                                 'checked_at', CAST(:checked_text AS text),
                                                                 'job_id', CAST(:job AS uuid),
                                                                 'run_id', CAST(:run AS uuid),
                                                                 'version', CAST(:version AS text)))
    WHERE workspace_id = :ws AND id = :id
      AND CASE WHEN {WRITTEN_RESULT}
               THEN (({_PROBE}->>'checked_at')::timestamptz, ({_PROBE}->>'run_id')::uuid)
                    < (CAST(:checked_at AS timestamptz), CAST(:run AS uuid))
               ELSE true END"""  # noqa: S608


def _record(writes: jobs.Writes, workspace_id: UUID, job_id: UUID, payload: Mapping[str, Any], end: str) -> None:
    """How a probe job ended, written to its entry's capabilities (`probe`: whether it is healthy, when it was checked,
    the job's and the deciding run's ids, and the version probed; ADR-036 point 6, write-back): by the run that decided
    it (DECIDED), only while the entry is still the version the probe was confirmed for, and only over an older result
    (RECORD). A job that ended on no result of the entry (`lease_expired`, `max_cost_exhausted` and the like) leaves
    the entry's health as it was, and so does one that ended `provider_changed`, whatever its runs say (ENDED_AS). The
    entry's row is waited for (a save of it is ordered with the result), up to RECORD_LOCK_WAIT: past it, the end of
    the job is rolled back and written later."""
    if end != "succeeded":
        ended_as = writes.execute(text(ENDED_AS), {"ws": workspace_id, "job": job_id}).scalar_one()
        if ended_as in KEEPS_HEALTH:
            return
    outcome = "ok" if end == "succeeded" else "failed"
    decided = writes.execute(text(DECIDED), {"ws": workspace_id, "job": job_id, "outcome": outcome}).one_or_none()
    if decided is None:
        return
    entry = payload["provider_config_id"]
    found = _entry_for_record(writes, workspace_id, entry)
    if found is None or fingerprint.version(dict(found)) != payload["provider_version"]:
        return  # gone, or another version: the result is not this entry's (ADR-036 point 6)
    writes.execute(
        text(RECORD),
        {"ws": workspace_id, "id": entry, "healthy": outcome == "ok", "checked_at": decided.checked_at,
         "checked_text": decided.checked_at, "job": job_id, "run": decided.id, "version": payload["provider_version"]},
    )  # fmt: skip


def _entry_for_record(writes: jobs.Writes, workspace_id: UUID, entry: UUID) -> Any:
    """The entry, its row locked (ENTRY_FOR_RECORD), waited for at most RECORD_LOCK_WAIT (or the shorter wait already
    set) in all: the table's lock, then the row's within what is left of the wait (or the shorter statement time limit
    already set); past it, one last try that does not wait. A savepoint keeps the transaction going past the statement
    cancelled, its time limit set back with it."""
    params = {"ws": workspace_id, "id": entry}
    writes.execute(text(RECORD_LOCK_TIMEOUT), {"most": RECORD_LOCK_WAIT})
    now: Any = writes.execute(text(TIMEOUTS_NOW)).one()
    end = time.monotonic() + float(now.wait)
    writes.execute(text(ENTRIES_TABLE_LOCK))
    left = end - time.monotonic()
    was_seconds = float(now.was_seconds)
    limit = was_seconds if 0 < was_seconds <= left else left
    writes.execute(text("SAVEPOINT entry_for_record"))
    writes.execute(text(STATEMENT_TIMEOUT_SET), {"ms": str(max(1, math.ceil(limit * 1000)))})
    started = time.monotonic()
    try:
        found = writes.execute(text(ENTRY_FOR_RECORD), params).mappings().one_or_none()
    except OperationalError as error:
        if getattr(error.orig, "sqlstate", None) != QUERY_CANCELED or time.monotonic() - started < limit:
            raise  # another error, or cancelled before its time limit: as it is (R4-02)
        writes.execute(text("ROLLBACK TO SAVEPOINT entry_for_record"))  # its statement_timeout set back too
        found = writes.execute(text(ENTRY_FOR_RECORD_NOWAIT), params).mappings().one_or_none()
    else:
        writes.execute(text(STATEMENT_TIMEOUT_BACK), {"was": now.was})
    writes.execute(text("RELEASE SAVEPOINT entry_for_record"))
    return found


JOB = jobs.JobType(
    AI_PROBE,
    {"provider_config_id": "uuid", "provider_version": "hex64", "max_cost_cents": "int", "requested_by": "uuid"},
    required=frozenset({"provider_config_id", "provider_version", "max_cost_cents", "requested_by"}),
    ends=_ends,
    ended=_record,
)
jobs.register(JOB)


def dedupe_key(idempotency_key: str) -> str:
    """The job's dedupe key: the request's Idempotency-Key, within the workspace and this job type."""
    return f"{AI_PROBE}:{idempotency_key}"


def request(role: str) -> dict[str, Any]:
    """What an attempt sends to an entry of this role, before the egress adds the model name."""
    if role == "generation":
        return {"messages": [{"role": "user", "content": "ping"}], "max_tokens": 1}
    if role == "embedding":
        return {"input": "ping"}
    return {"query": "ping", "documents": ["ping"]}


def attempt_ceiling(role: str, prices: adapter.Prices) -> Decimal | None:
    """The most one attempt can cost at these prices (ADR-036 point 3), or None when it is not known. Only a
    generation has a ceiling: a remote entry only generates, and the egress refuses any other remote call."""
    return adapter.ceiling(request(role), prices) if role == "generation" else None


def cents(amount: float) -> int:
    """A validated amount of at most two decimals (ADR-030 point 1) in whole cents, exactly."""
    whole = Decimal(repr(amount)).scaleb(2)
    if whole != whole.to_integral_value():
        raise ValueError("at most two decimal places")
    return int(whole)


def dollars(cents: int) -> Decimal:
    """What a payload's whole cents allow, in dollars, exactly."""
    return Decimal(cents).scaleb(-2)


def attempt(engine: Engine, job: jobs.Claimed) -> egress.Call:
    """The call an attempt of the probe job makes: the request for the entry's role, as the user who asked."""
    payload = job.payload
    entry, user = UUID(str(payload["provider_config_id"])), UUID(str(payload["requested_by"]))
    with engine.begin() as conn:
        set_context(conn, workspace_id=job.workspace_id, user_id=user)
        role = conn.execute(text(READ_ROLE), {"ws": job.workspace_id, "id": entry}).scalar_one_or_none()
    # An entry gone is not sent to whatever the request: the egress ends the job on its runs, or provider_changed.
    role = role or "generation"
    held = egress.Probe(
        job.id, job.lease_token, str(payload["provider_version"]), dollars(int(payload["max_cost_cents"])), TIMEOUT,
        role,
    )  # fmt: skip
    return egress.Call(job.workspace_id, user, entry, (), PURPOSE, PROMPT_VERSION, request(role), held)


def _ended(refused: egress.Blocked) -> worker.Outcome:
    """What an attempt the egress did not complete does to the job (ADR-036 point 6)."""
    if refused.reason == "lease_lost":
        return worker.Drop(refused.reason)  # the job is not this attempt's: nothing written back
    if refused.reason in CHANGED:
        return worker.Fail("provider_changed")
    if refused.reason in JOB_FAILURES or refused.outcome == "failed":
        return worker.Fail(refused.reason)
    return worker.Retry(refused.reason)  # `none`, or no run: says nothing of the entry


def _runs(engine: Engine, job: jobs.Claimed) -> Any:
    """The job's runs now, as the egress reads them (PROBE_RUNS): whether one ended ok or failed (the first failed
    one's error), and whether one is still in flight within its call's time limit and the grace."""
    params = {"ws": job.workspace_id, "job": job.id, "most": egress.PROBE_MOST, "timeout": TIMEOUT}
    with engine.begin() as conn:
        set_context(conn, workspace_id=job.workspace_id, user_id=UUID(str(job.payload["requested_by"])))
        return conn.execute(text(egress.PROBE_RUNS), params | {"grace": egress.PROBE_GRACE}).one()


def _settled(engine: Engine, job: jobs.Claimed) -> worker.Outcome | None:
    """What the job's runs decide, now: succeeded on one that ended ok, failed on one that ended failed, else None."""
    runs = _runs(engine, job)
    if runs.ok:
        return worker.Done()
    return worker.Fail(runs.failed_error or "probe_failed") if runs.failed else None


def _unless_settled(
    engine: Engine, job: jobs.Claimed, ending: worker.Outcome, lost: threading.Event, pause: float, until: float
) -> worker.Outcome:
    """An attempt about to end the job other than succeeded reads the job's runs again: one that ended ok meanwhile
    (sent while this attempt's was in flight, say) ends it succeeded, and one that ended failed ends it failed rather
    than retried (ADR-036 point 6, R2-01). A retry on the job's last attempt would end it failed: while a run of the
    job is still in flight it waits for that run within the claim, sending nothing, and past the bound leaves the job to
    the reaper, which waits too (ADR-036 point 6: the last claim does not fail a probe that then succeeds; R4-01).
    A run settled after this last read is seen by the write-back, which reads the runs again under the job's row lock
    (`_ends`)."""
    if isinstance(ending, worker.Done | worker.Drop):
        return ending
    while True:
        runs = _runs(engine, job)
        if runs.ok:
            return worker.Done()
        if isinstance(ending, worker.Fail):
            return ending
        if runs.failed:
            return worker.Fail(runs.failed_error or "probe_failed")
        if job.attempt < job.max_attempts or not runs.in_flight:
            return ending
        if time.monotonic() >= until:
            return worker.Drop(ending.code)
        if lost.wait(pause):
            return worker.Drop("lease_lost")


def run(
    engine: Engine, config: AppConfig, job: jobs.Claimed, lost: threading.Event, *, fake: Fake | None = None,
    pause: float = PAUSE,
) -> worker.Outcome:  # fmt: skip
    """One attempt of a probe job (`_attempt`). What it raised (the database's error, say) is as any handler's
    exception, but on the job's last attempt: nothing is written back, and the reaper ends the job (ADR-036 point 6)."""
    try:
        return _attempt(engine, config, job, lost, fake, pause)
    except RuntimeRoleError:
        raise  # the worker stops on it (R4-02)
    except Exception as exc:
        if job.attempt < job.max_attempts:
            raise
        log.warning("probe job %s: its last attempt raised %s; left to the reaper", job.id, type(exc).__name__)
        return worker.Drop("handler_error")


def _attempt(
    engine: Engine, config: AppConfig, job: jobs.Claimed, lost: threading.Event, fake: Fake | None, pause: float
) -> worker.Outcome:
    """Decided again (its request made again) while a run of the job in flight holds part of what is left, or its
    request was made for a role not the confirmed entry's. The bound is checked after a decision, never on one made
    before a pause: a run that ended while the attempt paused decides the job (R1-01). Every ending but succeeded reads
    the job's runs again (`_unless_settled`), and so does an attempt that raised, reading the role too (R3-02,
    R3-03)."""
    until = time.monotonic() + WAIT_BOUND
    while True:
        try:
            call = attempt(engine, job)
            if lost.is_set():  # seen lost while the role was read: nothing more is decided or sent (R2-03)
                return worker.Drop("lease_lost")
            egress.send(engine, config, call, timeout=TIMEOUT, fake=fake)
        except egress.ProbeSettled as settled:  # a run of the job already ended ok or failed: nothing sent
            if settled.reason == "probe_ok":
                return worker.Done()
            return _unless_settled(engine, job, worker.Fail(settled.error or settled.reason), lost, pause, until)
        except egress.Blocked as refused:
            if refused.reason not in AGAIN:
                return _unless_settled(engine, job, _ended(refused), lost, pause, until)
            waited = refused.reason
        except RuntimeRoleError:
            raise  # the role is unsafe: nothing more is read (R4-02)
        except Exception:  # the database's, say: its run may have been settled, the commit's reply lost (R2-02)
            decided = _settled(engine, job)  # raises in turn: then as what the attempt raised
            if decided is None:
                raise
            return decided
        else:
            return worker.Done()
        if time.monotonic() >= until:
            if job.attempt >= job.max_attempts:  # the reaper ends it, once runs in flight ended (ADR-036 point 6)
                return worker.Drop(waited)
            return _unless_settled(engine, job, worker.Retry(waited), lost, pause, until)
        # Its locks are let go and the heartbeat renews its lease meanwhile: waiting is not an attempt.
        if lost.wait(pause):
            return worker.Drop("lease_lost")  # the lease may be someone else's: nothing written back (R1-02)


def handler(config: AppConfig, engine: Engine | None = None, *, fake: Fake | None = None) -> worker.Handler:
    """The worker's handler of probe jobs; its own engine, as the worker's (one lease per transaction), unless given.
    `fake`: the fake model a test registered (ADR-036 point 10); never in production. Its outcome is kept: the job's
    runs hold it (R3-01)."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    return worker.Handler(lambda job, lost: run(calls, config, job, lost, fake=fake), step=STEP, keeps_outcome=True)
