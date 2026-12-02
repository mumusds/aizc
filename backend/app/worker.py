"""Background worker process (T019): takes jobs from the jobs table and runs their handlers.

Each cycle walks every workspace once. In each it first reaps the leases that ran out, then claims at most one due
job of a type it has a handler for and runs it, so one busy workspace cannot starve the others (docs/16 section 4);
priorities within a workspace come from the claim's ORDER BY.

A handler runs in its own thread while a heartbeat renews the job's lease every third of the lease (docs/16 section
2: long jobs renew, they do not hold a long lock). Each handler has a step time, independent of the lease. When the
step time is up and the handler is still running, the heartbeat stops renewing, so the lease runs out and the job
goes back to the queue, or ends failed when its attempts are used up. Python cannot stop the hung thread, so the
worker then exits with EXIT_STUCK and its supervisor starts a fresh one. A worker killed outright (kill -9, a
crash, the machine) leaves its job to the same lease expiry. Either way no job stays running past its lease while
some worker runs: every worker reaps before it claims.

The handler returns what happened (Done, Retry, Fail, Block); the worker applies it with jobs.complete, fail or
block, which refuse it with LeaseLost when the lease is no longer this worker's. An exception from the handler is a
retryable failure with error_code handler_error. Only job ids and codes are logged.

Stop signals (SIGTERM, SIGINT) are blocked before any thread starts and taken with sigtimedwait between jobs, never
by a signal handler (a handler that logs can interrupt a log write and fail; see tests/unit/test_cli.py). A stop
request lets the running job finish within its step time, then the worker stops. An unreachable database is waited
out while the stop signals are still taken; a role that could bypass row-level security ends the worker.
"""

import logging
import signal
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from app import jobs
from app.db import RuntimeRoleError

log = logging.getLogger("techvault.worker")

STOP_SIGNALS = {signal.SIGTERM, signal.SIGINT}
EXIT_STUCK = 3
DEFAULT_STEP = timedelta(minutes=10)
HANDLER_ERROR = "handler_error"


@dataclass(frozen=True)
class Done:
    """Success; `write` runs in the transaction that marks the job succeeded (next-stage jobs, results)."""

    write: Callable[[Connection], object] | None = None


@dataclass(frozen=True)
class Retry:
    code: str


@dataclass(frozen=True)
class Fail:
    code: str


@dataclass(frozen=True)
class Block:
    """Waits for something outside the queue; `write` records what, in the same transaction."""

    code: str
    write: Callable[[Connection], object] | None = None


Outcome = Done | Retry | Fail | Block


@dataclass(frozen=True)
class Handler:
    """`run` gets the job and an event that is set when its lease is lost; it should then stop early."""

    run: Callable[[jobs.Claimed, threading.Event], Outcome]
    step: timedelta = DEFAULT_STEP


class _Stuck(Exception):
    def __init__(self, job_id: UUID) -> None:
        super().__init__(job_id)
        self.job_id = job_id


class _Heartbeat:
    def __init__(self, engine: Engine, job: jobs.Claimed, lease: timedelta, until: float) -> None:
        self.engine, self.job, self.lease, self.until = engine, job, lease, until
        self.lost, self.done = threading.Event(), threading.Event()

    def beat(self) -> None:
        while not self.done.wait(self.lease.total_seconds() / 3):
            if time.monotonic() >= self.until:
                return  # step time is up: let the lease run out
            try:
                jobs.renew(self.engine, self.job, lease=self.lease)
            except jobs.LeaseLost:
                self.lost.set()
                return
            except DBAPIError:
                log.warning("job %s: lease not renewed, database unavailable", self.job.id)


def _workspaces(engine: Engine) -> list[UUID]:
    with engine.begin() as conn:
        return [row.id for row in conn.execute(text("SELECT id FROM workspaces ORDER BY id"))]


def _apply(engine: Engine, job: jobs.Claimed, outcome: Outcome | BaseException) -> None:
    try:
        if isinstance(outcome, BaseException):
            log.warning("job %s: handler raised %s", job.id, type(outcome).__name__)
            jobs.fail(engine, job, HANDLER_ERROR, retryable=True)
        elif isinstance(outcome, Done):
            jobs.complete(engine, job, outcome.write)
        elif isinstance(outcome, Retry):
            jobs.fail(engine, job, outcome.code, retryable=True)
        elif isinstance(outcome, Fail):
            jobs.fail(engine, job, outcome.code, retryable=False)
        else:
            jobs.block(engine, job, outcome.code, outcome.write)
    except jobs.LeaseLost:
        log.info("job %s: lease lost, result dropped", job.id)


def run_job(engine: Engine, job: jobs.Claimed, handler: Handler, lease: timedelta) -> None:
    """Run one claimed job under a heartbeat and apply its outcome. Raises _Stuck when the step time runs out."""
    beat = _Heartbeat(engine, job, lease, time.monotonic() + handler.step.total_seconds())
    result: list[Outcome | BaseException] = []

    def call() -> None:
        try:
            result.append(handler.run(job, beat.lost))
        except Exception as exc:  # recorded as a failed attempt by _apply
            result.append(exc)

    renewing = threading.Thread(target=beat.beat, name=f"lease-{job.id}", daemon=True)
    working = threading.Thread(target=call, name=f"job-{job.id}", daemon=True)
    renewing.start()
    working.start()
    working.join(handler.step.total_seconds())
    beat.done.set()
    renewing.join()
    if working.is_alive():
        raise _Stuck(job.id)
    _apply(engine, job, result[0])


def cycle(engine: Engine, handlers: Mapping[str, Handler], lease: timedelta) -> bool:
    """One pass over the workspaces; True when a job ran."""
    worked = False
    for workspace in _workspaces(engine):
        jobs.reap(engine, workspace)
        job = jobs.claim(engine, workspace, list(handlers), lease=lease) if handlers else None
        if job is not None:
            run_job(engine, job, handlers[job.type], lease)
            worked = True
    return worked


def run(
    handlers: Mapping[str, Handler] | None = None,
    *,
    engine: Engine | None = None,
    lease: timedelta = jobs.LEASE,
    poll: float = 1.0,
) -> int:
    signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)  # before any thread starts, so all of them inherit it
    handlers = dict(handlers or {})
    if engine is None:  # a configuration error ends the process here, as it does for serve and migrate
        from app.config import load_app_config
        from app.db import create_db_engine

        engine = create_db_engine(load_app_config().database_url, pool_size=2)
    log.info("worker started; handlers: %s", ", ".join(sorted(handlers)) or "none")
    available = True
    while True:
        try:
            worked = cycle(engine, handlers, lease)
            if not available:
                log.info("database available again")
            available = True
        except _Stuck as stuck:
            log.error("job %s overran its step time; exiting so that a fresh worker takes over", stuck.job_id)
            return EXIT_STUCK
        except RuntimeRoleError:
            log.error("the database role could bypass row-level security; stopping")
            return 1
        except DBAPIError:
            if available:
                log.warning("database unavailable; retrying")
            available, worked = False, False
        received = signal.sigtimedwait(STOP_SIGNALS, 0 if worked else poll)
        if received is not None:
            log.info("worker received %s, stopping", signal.Signals(received.si_signo).name)
            log.info("worker stopped")
            return 0
