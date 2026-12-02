"""Background worker process (T019): takes jobs from the jobs table and runs their handlers.

Each cycle walks every workspace once, in a random order, so no fixed order can starve a workspace across restarts.
In each it first reaps the leases that ran out, then claims at most one due job of a type it has a handler for and
runs it, so one busy workspace cannot starve the others (docs/16 section 4); priorities within a workspace come from
the claim's ORDER BY.

A handler and its write-back (jobs.complete, fail or block) run in one thread under a step time, while a heartbeat
renews the job's lease every third of it (docs/16 section 2: long jobs renew, they do not hold a long lock). What
bounds each wait:
- The step time covers the handler and its write-back. When it is up and the thread still runs, the heartbeat stops
  and the worker exits with EXIT_STUCK: Python cannot stop the thread, and the process exit closes its database
  connections, which rolls back any write-back and frees the job's row. Its supervisor starts a fresh worker; the
  job's lease runs out and the job goes back to the queue, or ends failed when its attempts are used up.
- The worker's database sessions end any statement, and any transaction left idle, after one lease
  (statement_timeout, idle_in_transaction_session_timeout). A worker paused or cut off inside a write-back
  therefore loses its row lock within a lease, and another worker can reap and take over the job.
- Connecting gives up after CONNECT_TIMEOUT, so a database that accepts connections and never answers cannot keep
  the worker from its stop signals.
- The heartbeat tells the handler its lease is lost (the `lost` event) when renewal is refused, and also when no
  renewal has succeeded within the last confirmed lease: from then on another worker may hold the job.
A worker killed outright (kill -9, a crash, the machine) leaves its job to the lease expiry. Either way no job stays
running past its lease (plus one lease for a held row) while some worker runs: every worker reaps before it claims.

The handler returns what happened (Done, Retry, Fail, Block); the write-back refuses it with LeaseLost when the lease
is no longer this worker's. An exception from the handler, or from the write-back it supplied, is a retryable
failure with error_code handler_error. Only job ids, codes and exception type names are logged.

Stop signals (SIGTERM, SIGINT) are blocked before any thread starts and never caught by a signal handler (a handler
that logs can interrupt a log write and fail; see tests/unit/test_cli.py). The worker checks for one before each
claim and waits for one between cycles: a stop request lets the running job finish within its step time, then the
worker stops without claiming another. An unreachable database is waited out; a role that could bypass row-level
security ends the worker.

Known limit: a database server that stops answering on an established connection is not bounded here (the
statement timeout runs on that server). The worker then waits until the operating system gives up the connection
or its supervisor kills it; the job's lease runs out either way.
"""

import logging
import random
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
from app.db import RuntimeRoleError, create_db_engine

log = logging.getLogger("techvault.worker")

STOP_SIGNALS = {signal.SIGTERM, signal.SIGINT}
EXIT_STUCK = 3
DEFAULT_STEP = timedelta(minutes=10)
CONNECT_TIMEOUT = 5  # seconds, libpq connect_timeout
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
    """`run` gets the job and an event that is set when its lease is lost; it should then stop early.

    `step` bounds the handler together with its write-back.
    """

    run: Callable[[jobs.Claimed, threading.Event], Outcome]
    step: timedelta = DEFAULT_STEP


class _Stuck(Exception):
    def __init__(self, job_id: UUID) -> None:
        super().__init__(job_id)
        self.job_id = job_id


def worker_engine(database_url: str, lease: timedelta) -> Engine:
    """The worker's engine: every statement, and every idle transaction, ends after one lease."""
    bound = max(int(lease.total_seconds() * 1000), 1)
    options = f"-c statement_timeout={bound} -c idle_in_transaction_session_timeout={bound}"
    return create_db_engine(
        database_url, pool_size=2, connect_args={"connect_timeout": CONNECT_TIMEOUT, "options": options}
    )


class _Heartbeat:
    """Renews the lease every third of it until `done` is set; sets `lost` once the lease may be someone else's."""

    def __init__(self, engine: Engine, job: jobs.Claimed, lease: timedelta, claimed_at: float) -> None:
        self.engine, self.job, self.lease = engine, job, lease
        self.confirmed_until = claimed_at + lease.total_seconds()  # measured from before the claim: conservative
        self.lost, self.done = threading.Event(), threading.Event()

    def beat(self) -> None:
        while not self.done.wait(self.lease.total_seconds() / 3):
            asked = time.monotonic()
            try:
                jobs.renew(self.engine, self.job, lease=self.lease)
                self.confirmed_until = asked + self.lease.total_seconds()
            except jobs.LeaseLost:
                self.lost.set()
                return
            except DBAPIError:
                log.warning("job %s: lease not renewed, database unavailable", self.job.id)
            if time.monotonic() >= self.confirmed_until:
                self.lost.set()  # unconfirmed past its lease: another worker may have it now
                return


def _workspaces(engine: Engine) -> list[UUID]:
    with engine.begin() as conn:
        found = [row.id for row in conn.execute(text("SELECT id FROM workspaces ORDER BY id"))]
    random.shuffle(found)  # fairness, not security
    return found


def _write_back(engine: Engine, job: jobs.Claimed, outcome: Outcome | Exception) -> None:
    try:
        try:
            if isinstance(outcome, Exception):
                raise outcome
            if isinstance(outcome, Done):
                jobs.complete(engine, job, outcome.write)
            elif isinstance(outcome, Retry):
                jobs.fail(engine, job, outcome.code, retryable=True)
            elif isinstance(outcome, Fail):
                jobs.fail(engine, job, outcome.code, retryable=False)
            else:
                jobs.block(engine, job, outcome.code, outcome.write)
        except (jobs.LeaseLost, DBAPIError):
            raise
        except Exception as exc:  # the handler, or the write-back it supplied (rolled back by now)
            log.warning("job %s: handler raised %s", job.id, type(exc).__name__)
            jobs.fail(engine, job, HANDLER_ERROR, retryable=True)
    except jobs.LeaseLost:
        log.info("job %s: lease lost, result dropped", job.id)
    except DBAPIError:
        log.warning("job %s: result not written, database unavailable; its lease will run out", job.id)


def run_job(engine: Engine, job: jobs.Claimed, handler: Handler, lease: timedelta, claimed_at: float) -> None:
    """Run one claimed job and write its outcome back under a heartbeat. Raises _Stuck past the step time."""
    beat = _Heartbeat(engine, job, lease, claimed_at)

    def call() -> None:
        try:
            outcome: Outcome | Exception = handler.run(job, beat.lost)
        except Exception as exc:  # written back as a failed attempt
            outcome = exc
        _write_back(engine, job, outcome)

    renewing = threading.Thread(target=beat.beat, name=f"lease-{job.id}", daemon=True)
    working = threading.Thread(target=call, name=f"job-{job.id}", daemon=True)
    renewing.start()
    working.start()
    working.join(handler.step.total_seconds())
    beat.done.set()
    if working.is_alive():
        raise _Stuck(job.id)
    renewing.join(lease.total_seconds())  # an in-flight renewal ends within its statement timeout


def stop_requested() -> bool:
    return bool(STOP_SIGNALS & signal.sigpending())


def cycle(engine: Engine, handlers: Mapping[str, Handler], lease: timedelta) -> bool:
    """One pass over the workspaces; True when a job ran. Stops early when a stop signal is pending."""
    worked = False
    for workspace in _workspaces(engine):
        if stop_requested():
            break
        jobs.reap(engine, workspace)
        if not handlers:
            continue
        claimed_at = time.monotonic()
        job = jobs.claim(engine, workspace, list(handlers), lease=lease)
        if job is not None:
            run_job(engine, job, handlers[job.type], lease, claimed_at)
            worked = True
    return worked


def run(
    handlers: Mapping[str, Handler] | None = None,
    *,
    database_url: str | None = None,
    lease: timedelta = jobs.LEASE,
    poll: float = 1.0,
) -> int:
    signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)  # before any thread starts, so all of them inherit it
    handlers = dict(handlers or {})
    if database_url is None:  # a configuration error ends the process here, as it does for serve and migrate
        from app.config import load_app_config

        database_url = load_app_config().database_url
    engine = worker_engine(database_url, lease)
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
