"""Background worker process (T019): takes jobs from the jobs table and runs their handlers.

Each cycle walks every workspace once, in a random order, so no fixed order can starve a workspace across restarts.
In each it first reaps the leases that ran out, then claims at most one due job of a type it has a handler for and
runs it, so one busy workspace cannot starve the others (docs/16 section 4); priorities within a workspace come from
the claim's ORDER BY.

A handler and its write-back (jobs.complete, fail or block) run in one thread under a step time, while a heartbeat
renews the job's lease every third of it (docs/16 section 2: long jobs renew, they do not hold a long lock). Every
wait has a bound:
- The step time covers the handler and its write-back. When it is up and the thread still runs, the worker ends
  its process with EXIT_STUCK (os._exit: Python cannot stop the thread, and a normal exit would wait for it or for
  thread pools it uses). The exit closes its database connections, which rolls back any write-back. Its supervisor
  starts a fresh worker; the job's lease runs out and the job goes back to the queue, or ends failed when its
  attempts are used up.
- Every transaction of the worker's database sessions ends after one lease (PostgreSQL 17 transaction_timeout, on
  top of whatever options the connection string sets): a write-back, busy or paused, cannot keep the rows it locked
  for longer.
- Connecting gives up after CONNECT_TIMEOUT. Each database call of the loop itself (listing workspaces, reaping,
  claiming) runs under a watchdog: a call that has not returned after one lease plus two connect timeouts means a
  server that stopped answering an established connection, and the watchdog ends the process with EXIT_STUCK.
- The heartbeat tells the handler its lease is lost (the `lost` event) when renewal is refused, and, from a timer
  of its own, as soon as no renewal has been confirmed within the last confirmed lease, however long a renewal call
  takes: from then on another worker may hold the job.
A worker killed outright (kill -9, a crash, the machine) leaves its job to the lease expiry. Either way no job stays
running past its lease while some worker runs: every worker reaps before it claims.

The handler returns what happened (Done, Retry, Fail, Block); the write-back refuses it with LeaseLost when the lease
is no longer this worker's. An exception from the handler, or from the write-back it supplied (rolled back by then),
is a retryable failure with error_code handler_error. If even that cannot be written, the lease runs out. Only job
ids, codes and exception type names are logged.

Stop signals (SIGTERM, SIGINT) are blocked before any thread starts and never caught by a signal handler (a handler
that logs can interrupt a log write and fail; see tests/unit/test_cli.py). The worker checks for one before each
reap and each claim and waits for one between cycles: a stop request lets the running job finish within its step
time, then the worker stops without claiming another. An unreachable database is waited out; a role that could
bypass row-level security ends the worker.
"""

import logging
import os
import random
import signal
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import NoReturn
from urllib.parse import unquote, urlsplit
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


def exit_stuck(message: str, *args: object) -> NoReturn:
    """End the process with EXIT_STUCK now, even if the log write blocks (a full stderr pipe)."""
    threading.Timer(1.0, os._exit, args=(EXIT_STUCK,)).start()
    log.error(message, *args)
    os._exit(EXIT_STUCK)


def worker_engine(database_url: str, lease: timedelta) -> Engine:
    """The worker's engine: every transaction ends after one lease; connecting gives up after CONNECT_TIMEOUT.

    The options the connection string already sets are kept; transaction_timeout comes last, so it wins.
    """
    pairs = (pair.split("=", 1) for pair in urlsplit(database_url).query.split("&") if pair.startswith("options="))
    existing = " ".join(unquote(value) for _, value in pairs)  # unquote, not unquote_plus: libpq keeps a literal +
    bound = max(int(lease.total_seconds() * 1000), 1)
    options = f"{existing} -c transaction_timeout={bound}".strip()
    return create_db_engine(
        database_url, pool_size=2, connect_args={"connect_timeout": CONNECT_TIMEOUT, "options": options}
    )


def db_bound(lease: timedelta) -> float:
    """How long one database call of the loop may take before the server counts as not answering."""
    return lease.total_seconds() + 2 * CONNECT_TIMEOUT


class Watchdog:
    """Ends the process with EXIT_STUCK when a guarded call outlives its bound."""

    def __init__(self) -> None:
        self._deadline: float | None = None
        self._what = ""
        threading.Thread(target=self._watch, name="watchdog", daemon=True).start()

    @contextmanager
    def guard(self, seconds: float, what: str) -> Iterator[None]:
        self._what, self._deadline = what, time.monotonic() + seconds
        try:
            yield
        finally:
            self._deadline = None

    def _watch(self) -> None:
        while True:
            time.sleep(0.2)
            deadline = self._deadline
            if deadline is not None and time.monotonic() > deadline:
                exit_stuck("the database did not answer (%s); exiting so that a fresh worker takes over", self._what)


@contextmanager
def _unguarded(seconds: float, what: str) -> Iterator[None]:
    yield


class _Heartbeat:
    """Renews the lease every third of it until `done` is set; sets `lost` once the lease may be someone else's."""

    def __init__(self, engine: Engine, job: jobs.Claimed, lease: timedelta, claimed_at: float) -> None:
        self.engine, self.job, self.lease = engine, job, lease
        self.confirmed_until = claimed_at + lease.total_seconds()  # measured from before the claim: conservative
        self.lost, self.done = threading.Event(), threading.Event()

    def beat(self) -> None:
        while not self.done.wait(self.lease.total_seconds() / 3) and not self.lost.is_set():
            asked = time.monotonic()
            try:
                jobs.renew(self.engine, self.job, lease=self.lease)
                self.confirmed_until = asked + self.lease.total_seconds()
            except jobs.LeaseLost:
                self.lost.set()
                return
            except DBAPIError:
                log.warning("job %s: lease not renewed, database unavailable", self.job.id)

    def watch(self) -> None:
        """Independent of how long a renewal call takes: lost once the last confirmed lease has passed."""
        while not self.done.is_set():
            left = self.confirmed_until - time.monotonic()
            if left <= 0:
                self.lost.set()
                return
            self.done.wait(min(left, self.lease.total_seconds() / 3))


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
        except jobs.LeaseLost:
            raise
        except Exception as exc:  # the handler, or its write-back (rolled back), or the database: record it if we can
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
    watching = threading.Thread(target=beat.watch, name=f"watch-{job.id}", daemon=True)
    working = threading.Thread(target=call, name=f"job-{job.id}", daemon=True)
    renewing.start()
    watching.start()
    working.start()
    working.join(handler.step.total_seconds())
    beat.done.set()
    if working.is_alive():
        raise _Stuck(job.id)
    renewing.join(lease.total_seconds())  # an in-flight renewal ends within its transaction timeout


def stop_requested() -> bool:
    return bool(STOP_SIGNALS & signal.sigpending())


def cycle(engine: Engine, handlers: Mapping[str, Handler], lease: timedelta, dog: Watchdog | None = None) -> bool:
    """One pass over the workspaces; True when a job ran. Stops early when a stop signal is pending."""
    guard, bound = (dog.guard if dog else _unguarded), db_bound(lease)
    worked = False
    with guard(bound, "listing workspaces"):
        spaces = _workspaces(engine)
    for workspace in spaces:
        if stop_requested():
            break
        with guard(bound, "reaping"):
            jobs.reap(engine, workspace)
        if stop_requested():
            break
        if not handlers:
            continue
        claimed_at = time.monotonic()
        with guard(bound, "claiming"):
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
    dog = Watchdog()
    log.info("worker started; handlers: %s", ", ".join(sorted(handlers)) or "none")
    available = True
    while True:
        try:
            worked = cycle(engine, handlers, lease, dog)
            if not available:
                log.info("database available again")
            available = True
        except _Stuck as stuck:
            exit_stuck("job %s overran its step time; exiting so that a fresh worker takes over", stuck.job_id)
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
