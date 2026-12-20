"""Background worker process (T019): takes jobs from the jobs table and runs their handlers.

Each cycle walks every workspace once, in a random order, so no fixed order can starve a workspace across restarts.
In each it first reaps the leases that ran out, then claims at most one due job of a type it has a handler for and
runs it, so one busy workspace cannot starve the others (docs/16 section 4); priorities within a workspace come from
the claim's ORDER BY.

A handler and its write-back (jobs.complete, fail or block) run in one thread under a step time, while a heartbeat
renews the job's lease every third of it, counted from before the claim (docs/16 section 2: long jobs renew, they do
not hold a long lock). Every wait has a bound:
- The step time covers the handler and its write-back. When it is up and the thread still runs, the worker ends
  its process with EXIT_STUCK (os._exit: Python cannot stop the thread, and a normal exit would wait for it or for
  thread pools it uses). The exit closes its database connections, which rolls back any write-back. Its supervisor
  starts a fresh worker; the job's lease runs out and the job goes back to the queue, or ends failed when its
  attempts are used up. A renewal still running once the job is over ends the process the same way.
- A watchdog process, forked before any thread starts, holds a deadline for each database call of the loop and for
  each phase of a job (one lease plus two connect timeouts for a database call; the step time plus two connect
  timeouts for the handler and its write-back). When a deadline passes it kills the worker with SIGKILL, before it
  writes anything. It is a separate process, so a handler stuck in native code that holds the GIL, or a server that
  stopped answering an established connection, cannot keep it from acting. It also writes the stuck exit's note,
  so the worker never waits on stderr to exit; handing it the note never blocks either (a full or closed pipe
  loses it). The worker refuses to run as PID 1, which no process in its PID
  namespace can kill: in a container it runs under an init (compose `init: true`).
- The step time is fixed before the handler starts. A handler that comes back after it (native code holding the GIL
  can delay everything else) has its result dropped, not written back, and the worker exits with EXIT_STUCK. Every
  write-back (complete, fail, block) checks the step time again after its final statement, under the job's row
  lock, right before COMMIT, and rolls back past it; nothing more is recorded for the attempt then. A handler's own
  writes run before that with what is left of the step as their statement timeout. Known limit: the COMMIT itself
  can still wait (a deferred constraint check behind a locked row, for one), holding the job's row lock meanwhile,
  and lands once through. What fences a job is its lease, which the final statement checks under that lock.
- Every transaction of the worker's database sessions ends after one lease (PostgreSQL 17 transaction_timeout,
  added to the options the connection string sets): a write-back, busy or paused, cannot keep the rows it locked
  for longer. Connecting gives up after CONNECT_TIMEOUT.
- The heartbeat tells the handler its lease is lost (the `lost` event) when renewal is refused, and, from a timer
  of its own, as soon as no renewal has been confirmed within the last confirmed lease, however long a renewal call
  takes: from then on another worker may hold the job. Renewals, failed ones too, stay a third of the lease apart. A
  claim whose reply came so late that its first renewal is due is renewed before the handler starts; unless the
  database confirms that renewal, the handler never starts. The handler's own thread checks the lease once more
  right before it calls the handler, so a pause between the main thread's checks and that call cannot start it late.
  A lease the heartbeat has given up writes nothing back: the write-back looks at `lost` before it begins and last,
  under the job's row lock, with the lease's own check (ADR-050 point 2).
- The loop's own log lines are written under the watchdog (LOG_BOUND): a stderr nobody reads ends the worker rather
  than blocking it. The stuck exit writes its note without blocking.
A worker killed outright (kill -9, a crash, the machine) leaves its job to the lease expiry. Either way no job stays
running past its lease while some worker runs: every worker reaps before it claims. The exceptions are a job whose
type's records say something of it is still under way (an AI probe's run in flight within its grace): reaping leaves
it running until they say how it ends, or the grace passes; and one whose end its type records on a row held past
the reaper's wait (an AI probe's result on its entry): the next round ends it (jobs.reap, ADR-036 point 6).

The handler returns what happened (Done, Retry, Fail, Block), or Drop to write nothing back; the write-back refuses the
others with LeaseLost when the lease is no longer this worker's. An exception from the handler, or from the write-back
it supplied (rolled back by then), is a retryable failure with error_code handler_error, unless the attempt's heartbeat
has found its lease lost (the `lost` event; ADR-058 point 4, ADR-066 R3-F01): then nothing is written. That is looked
at once the error is logged and the last check made, right before jobs.fail, nothing that can wait between (R4-F01).
If even that cannot be written, the lease runs out. Only job ids, codes and exception type names are logged.

Stop signals (SIGTERM, SIGINT) are blocked before any thread starts and never caught by a signal handler (a handler
that logs can interrupt a log write and fail; see tests/unit/test_cli.py). The worker checks for one before each
claim, after reaping, and waits for one between cycles: a stop request lets the running job finish within its step
time, then the worker stops without claiming another. An unreachable database is waited out. A role that could
bypass row-level security ends the worker, wherever a new connection finds it: in the loop, the heartbeat, the
handler (whatever became of its lease or step time meanwhile) or the write-back. Once a thread has found it, no
write-back of the running job goes through: one about to start is skipped, one under way rolls back at its check
before COMMIT (the same check as the step time's).
"""

import logging
import math
import os
import random
import select
import signal
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, NoReturn, cast
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from app import jobs
from app.db import RuntimeRoleError, create_db_engine, sqlalchemy_url

log = logging.getLogger("techvault.worker")

STOP_SIGNALS = {signal.SIGTERM, signal.SIGINT}
EXIT_STUCK = 3
DEFAULT_STEP = timedelta(minutes=10)
CONNECT_TIMEOUT = 5  # seconds, libpq connect_timeout
LOG_BOUND = 5.0  # seconds a log line of the loop may take before the watchdog ends the worker
HANDLER_ERROR = "handler_error"


@dataclass(frozen=True)
class Done:
    """Success; `write` runs in the transaction that marks the job succeeded (next-stage jobs, results)."""

    write: jobs.WriteBack | None = None


@dataclass(frozen=True)
class Retry:
    """A failure worth another attempt; `after`, when given, the least wait before it (a server's Retry-After)."""

    code: str
    after: timedelta | None = None


@dataclass(frozen=True)
class Fail:
    """A failure for good; `write` (what it decided), when given, is written with it (jobs.fail)."""

    code: str
    write: jobs.WriteBack | None = None


@dataclass(frozen=True)
class Block:
    """Waits for something outside the queue; `write` records what, in the same transaction."""

    code: str
    write: jobs.WriteBack | None = None


@dataclass(frozen=True)
class Drop:
    """Nothing is written back: the job stays as the database has it, for whoever holds its lease now, or for the
    reaper once the lease runs out. For a handler that saw its lease lost (the `lost` event set while the database may
    still hold the renewal), or that leaves the job's end to the reaper."""

    code: str


Outcome = Done | Retry | Fail | Block | Drop


@dataclass(frozen=True)
class Handler:
    """`run` gets the job and an event that is set when its lease is lost; it should then stop early.

    `step` bounds the handler together with its write-back.

    `keeps_outcome`: the job's own records hold what the handler decided (a probe's runs, ADR-036 point 6), so an
    outcome whose write-back raised is written back once more and, raising again, left to the lease (the reaper), never
    recorded as the handler's error over it (T029 slice 4b-2, R3-01).
    """

    run: Callable[[jobs.Claimed, threading.Event], Outcome]
    step: timedelta = DEFAULT_STEP
    keeps_outcome: bool = False


class _Stuck(Exception):
    def __init__(self, job_id: UUID) -> None:
        super().__init__(job_id)
        self.job_id = job_id


class _PastStep(Exception):
    """A write-back reached its final statements after the step time: rolled back, result dropped."""


def _note(line: str) -> None:
    """Write one line to stderr without blocking; a full or closed stderr drops it."""
    try:
        os.set_blocking(2, False)
        os.write(2, f"{line}\n".encode())
    except OSError:
        pass


def exit_stuck(dog: "Watchdog", job_id: UUID) -> NoReturn:
    """End the process with EXIT_STUCK now, whatever handing over the note raises. The watchdog writes the note:
    stderr may block, even a regular file."""
    try:
        dog.note(f"ERROR {log.name} job {job_id} overran its step time; exiting so that a fresh worker takes over")
    finally:
        os._exit(EXIT_STUCK)


def worker_engine(database_url: str, lease: timedelta) -> Engine:
    """The worker's engine: every transaction ends after one lease; connecting gives up after CONNECT_TIMEOUT.

    The options in the connection string are read the way the engine reads them, kept, and transaction_timeout comes
    last, so it wins.
    """
    given = make_url(sqlalchemy_url(database_url)).query.get("options", ())
    existing = " ".join((given,) if isinstance(given, str) else given)
    bound = max(int(lease.total_seconds() * 1000), 1)
    options = f"{existing} -c transaction_timeout={bound}".strip()
    return create_db_engine(
        database_url, pool_size=2, connect_args={"connect_timeout": CONNECT_TIMEOUT, "options": options}
    )


def db_bound(lease: timedelta) -> float:
    """How long one database call of the loop may take before the server counts as not answering."""
    return lease.total_seconds() + 2 * CONNECT_TIMEOUT


class Watchdog:
    """A process forked before any thread starts; it kills this one with SIGKILL when an armed deadline passes."""

    def __init__(self) -> None:
        read, self._pipe = os.pipe()
        parent = os.getpid()
        if os.fork() == 0:
            os.close(self._pipe)
            _watch(read, parent)
        os.close(read)

    @contextmanager
    def guard(self, seconds: float, what: str) -> Iterator[None]:
        os.write(self._pipe, f"arm {seconds:.3f} {what}\n".encode())
        try:
            yield
        except _Stuck:
            raise  # no disarm: the worker exits next, and a full or closed pipe must not stop it; the deadline stands
        except BaseException:
            os.write(self._pipe, b"disarm\n")
            raise
        os.write(self._pipe, b"disarm\n")

    def note(self, line: str) -> None:
        """Have the watchdog write one line to stderr. On the way out only: it leaves the pipe non-blocking, so a full
        pipe raises instead of waiting (as does a closed one)."""
        os.set_blocking(self._pipe, False)
        os.write(self._pipe, f"note {line}\n".encode())


def _watch(read: int, parent: int) -> NoReturn:
    """The watchdog process: plain system calls only; it ends when the worker closes the pipe or dies."""
    deadline: float | None = None
    what, pending = "", b""
    while True:
        wait = None if deadline is None else max(deadline - time.monotonic(), 0)
        if not select.select([read], [], [], wait)[0]:
            os.kill(parent, signal.SIGKILL)  # first: a blocked or closed stderr must not stop it
            try:
                os.set_blocking(2, False)
                os.write(2, f"worker watchdog: {what} took too long; killed the worker\n".encode())
            except OSError:
                pass
            os._exit(0)
        chunk = os.read(read, 4096)
        if not chunk:
            os._exit(0)
        pending += chunk
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            words = line.decode().split(" ", 2)
            if words[0] == "arm":
                deadline, what = time.monotonic() + float(words[1]), words[2]
            elif words[0] == "note":
                _note(line.decode()[len("note ") :])
            else:
                deadline = None


@contextmanager
def _unguarded(seconds: float, what: str) -> Iterator[None]:
    yield


Guard = Callable[[float, str], AbstractContextManager[None]]


class _Fatal:
    """A role that could bypass row-level security, found by a background thread; the loop stops on it."""

    found = threading.Event()


class _Heartbeat:
    """Renews the lease every third of it until `done` is set; sets `lost` once the lease may be someone else's."""

    def __init__(self, engine: Engine, job: jobs.Claimed, lease: timedelta, claimed_at: float) -> None:
        self.engine, self.job, self.lease = engine, job, lease
        self.confirmed_at = claimed_at  # measured from before the claim: conservative
        self.attempted_at = claimed_at  # renewals, failed ones too, stay a third of the lease apart
        self.lost, self.done = threading.Event(), threading.Event()

    @property
    def confirmed_until(self) -> float:
        return self.confirmed_at + self.lease.total_seconds()

    def renew_now(self) -> bool:
        """True when the database confirmed the renewal."""
        asked = self.attempted_at = time.monotonic()
        try:
            jobs.renew(self.engine, self.job, lease=self.lease)
        except jobs.LeaseLost:
            self.lost.set()
        except RuntimeRoleError:
            _Fatal.found.set()
            self.lost.set()
        except DBAPIError:
            log.warning("job %s: lease not renewed, database unavailable", self.job.id)
        else:
            self.confirmed_at = asked
            return True
        return False

    def beat(self) -> None:
        while not self.lost.is_set():
            due = self.attempted_at + self.lease.total_seconds() / 3
            if self.done.wait(max(due - time.monotonic(), 0)):
                return
            self.renew_now()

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


def _within(write: jobs.WriteBack | None, deadline: float) -> jobs.WriteBack:
    """The handler's write-back under what is left of the step as its statement timeout, the final ones too."""

    def bounded(conn: jobs.Writes) -> Any:
        left_ms = math.ceil((deadline - time.monotonic()) * 1000)  # up: a cancel never comes before the step time
        if left_ms <= 0:  # 0 would mean no timeout at all
            raise _PastStep
        conn.execute(text("SELECT set_config('statement_timeout', :ms, true)"), {"ms": str(left_ms)})
        if write is not None:
            written = cast(Callable[[jobs.Writes], object], write)(conn)
            if written is not None:  # a coroutine, generator or context manager: jobs refuses it and rolls back
                return written

    return bounded


def _before_commit(deadline: float, lost: threading.Event) -> jobs.BeforeCommit:
    """The last check of every write-back, under the job's row lock: no unsafe role found, the lease not given up by
    the heartbeat (`lost`, on the worker's own clock, which may be before the database's: a write-back that waited,
    for a row lock say, while it was given up writes nothing), the step time not past."""

    def check() -> None:
        if _Fatal.found.is_set():
            raise RuntimeRoleError("found by a worker thread")
        if lost.is_set():
            raise jobs.LeaseLost
        if time.monotonic() > deadline:
            raise _PastStep

    return check


def _unless_lost(last: jobs.BeforeCommit, lost: threading.Event) -> jobs.BeforeCommit:
    """A success's last check: `last`, then the attempt's heartbeat, once the job is marked succeeded, right before
    the commit: the lease lost (the database may still hold it), everything rolls back (LeaseLost). A write-back's
    own last check comes before the job's own statements, and the heartbeat may find the lease lost as they run
    (ADR-066 point 2, R6-F01). `last` looks at the heartbeat too, before it reads the step clock; this looks once
    more after it, so the heartbeat is the last thing looked at before the commit (the T007 S7-S14 landing kept it,
    review F01). A failure's write-back looks in `last` (ADR-050 point 2, ADR-058's costs) and at the database's
    fence."""

    def check() -> None:
        last()
        if lost.is_set():
            raise jobs.LeaseLost("lease lost before the success was committed")

    return check


def _write(
    engine: Engine, job: jobs.Claimed, outcome: Done | Retry | Fail | Block, deadline: float, lost: threading.Event
) -> None:
    last = _before_commit(deadline, lost)  # every write-back's last check, under the job's row lock
    if isinstance(outcome, Done):
        jobs.complete(engine, job, _within(outcome.write, deadline), before_commit=_unless_lost(last, lost))
    elif isinstance(outcome, Retry):
        jobs.fail(engine, job, outcome.code, retryable=True, before_commit=last, not_before=outcome.after)
    elif isinstance(outcome, Fail):
        written = None if outcome.write is None else _within(outcome.write, deadline)
        jobs.fail(engine, job, outcome.code, retryable=False, before_commit=last, write=written)
    else:
        jobs.block(engine, job, outcome.code, _within(outcome.write, deadline), before_commit=last)


def _write_back(
    engine: Engine,
    job: jobs.Claimed,
    outcome: Outcome | Exception,
    deadline: float,
    lost: threading.Event,
    keeps_outcome: bool = False,
) -> None:
    if _Fatal.found.is_set():
        log.info("job %s: the database role is unsafe, result dropped", job.id)
        return
    if isinstance(outcome, Drop):
        log.info("job %s: %s, nothing written back", job.id, outcome.code)
        return
    if lost.is_set():  # given up since the handler returned: no transaction begun for it
        log.info("job %s: lease lost, result dropped", job.id)
        return
    last = _before_commit(deadline, lost)
    try:
        try:
            if isinstance(outcome, Exception):
                raise outcome
            _write(engine, job, outcome, deadline, lost)
        except (jobs.LeaseLost, RuntimeRoleError, _PastStep):
            raise
        except Exception as exc:
            if keeps_outcome and not isinstance(outcome, Exception):  # what the handler decided stays (R3-01)
                log.warning("job %s: its write-back raised %s, written back once more", job.id, type(exc).__name__)
                last()
                try:
                    _write(engine, job, outcome, deadline, lost)
                except (jobs.LeaseLost, RuntimeRoleError, _PastStep):
                    raise
                except Exception as again:
                    log.warning("job %s: it raised %s again; its lease will run out", job.id, type(again).__name__)
                return
            # the handler, or its write-back (rolled back), or the database: record it if we can
            log.warning("job %s: handler raised %s", job.id, type(exc).__name__)
            last()  # no new transaction for what would be rolled back; checked again under the lock
            if lost.is_set():  # the lease may be someone else's: nothing written (R3-F01); looked at last (R4-F01)
                log.info("job %s: lease lost, result dropped (it raised %s)", job.id, type(exc).__name__)
                return
            jobs.fail(engine, job, HANDLER_ERROR, retryable=True, before_commit=last)
    except _PastStep:
        log.warning("job %s: write-back past its step time, rolled back", job.id)
    except jobs.LeaseLost:
        log.info("job %s: lease lost, result dropped", job.id)
    except RuntimeRoleError:
        _Fatal.found.set()
    except DBAPIError:
        log.warning("job %s: result not written, database unavailable; its lease will run out", job.id)


def run_job(
    engine: Engine,
    job: jobs.Claimed,
    handler: Handler,
    lease: timedelta,
    claimed_at: float,
    guard: Guard | None = None,
) -> None:
    """Run one claimed job and write its outcome back under a heartbeat. Raises _Stuck past the step time.

    `guard` (the watchdog's) bounds each phase: a late claim's first renewal by one database call, the handler and its
    write-back by the step time plus a margin, the last renewal by one database call.
    """
    guard = guard or _unguarded
    beat = _Heartbeat(engine, job, lease, claimed_at)
    if time.monotonic() >= claimed_at + lease.total_seconds() / 3:
        with guard(db_bound(lease), f"renewing job {job.id}"):  # the claim's reply came late
            if not beat.renew_now():
                log.info("job %s: lease not confirmed before its handler started", job.id)
                return
    deadline = time.monotonic() + handler.step.total_seconds()  # fixed before the handler can take the GIL
    late = threading.Event()

    def call() -> None:
        if beat.lost.is_set() or time.monotonic() >= beat.confirmed_until:  # right before the call, in its thread
            log.info("job %s: lease lost before its handler started", job.id)
            return
        try:
            outcome: Outcome | Exception = handler.run(job, beat.lost)
        except RuntimeRoleError:  # the handler's own new connection found it: the worker stops, whatever became of
            _Fatal.found.set()  # the lease or the step time meanwhile; nothing is written back
            return
        except Exception as exc:  # written back as a failed attempt
            outcome = exc
        if time.monotonic() > deadline:
            late.set()
            log.warning("job %s: handler finished past its step time, result dropped", job.id)
            return
        _write_back(engine, job, outcome, deadline, beat.lost, handler.keeps_outcome)

    renewing = threading.Thread(target=beat.beat, name=f"lease-{job.id}", daemon=True)
    watching = threading.Thread(target=beat.watch, name=f"watch-{job.id}", daemon=True)
    working = threading.Thread(target=call, name=f"job-{job.id}", daemon=True)
    with guard(handler.step.total_seconds() + 2 * CONNECT_TIMEOUT, f"job {job.id}"):
        renewing.start()
        watching.start()
        working.start()
        working.join(max(deadline - time.monotonic(), 0))
        beat.done.set()
        if working.is_alive() or late.is_set():  # it may have come back late before this thread got to run
            raise _Stuck(job.id)
    with guard(db_bound(lease), f"the last renewal of job {job.id}"):
        renewing.join(lease.total_seconds())  # an in-flight renewal ends within its transaction timeout
        if renewing.is_alive():
            raise _Stuck(job.id)  # its connection stopped answering: do not leave it behind


def stop_requested() -> bool:
    return bool(STOP_SIGNALS & signal.sigpending())


def cycle(engine: Engine, handlers: Mapping[str, Handler], lease: timedelta, dog: Watchdog | None = None) -> bool:
    """One pass over the workspaces; True when a job ran. Stops early when a stop signal is pending."""
    guard, bound = (dog.guard if dog else _unguarded), db_bound(lease)
    worked = False
    with guard(bound, "listing workspaces"):
        spaces = _workspaces(engine)
    for workspace in spaces:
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
            run_job(engine, job, handlers[job.type], lease, claimed_at, guard)
            worked = True
        if _Fatal.found.is_set():
            raise RuntimeRoleError("found by a worker thread")
    return worked


def run(
    handlers: Mapping[str, Handler] | None = None,
    *,
    database_url: str | None = None,
    lease: timedelta = jobs.LEASE,
    poll: float = 1.0,
) -> int:
    signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)  # before any thread starts, so all of them inherit it
    if os.getpid() == 1:
        log.error("the worker must not be PID 1 (its watchdog could not kill it); run it under an init")
        return 1
    handlers = dict(handlers or {})
    if database_url is None:  # a configuration error ends the process here, as it does for serve and migrate
        from app.config import load_app_config

        database_url = load_app_config().database_url
    dog = Watchdog()  # forked while this process still has one thread

    def say(level: int, message: str, *args: object) -> None:
        with dog.guard(LOG_BOUND, "writing the log"):
            log.log(level, message, *args)

    engine = worker_engine(database_url, lease)
    say(logging.INFO, "worker started; handlers: %s", ", ".join(sorted(handlers)) or "none")
    available = True
    while True:
        try:
            worked = cycle(engine, handlers, lease, dog)
            if not available:
                say(logging.INFO, "database available again")
            available = True
        except _Stuck as stuck:
            exit_stuck(dog, stuck.job_id)
        except RuntimeRoleError:
            say(logging.ERROR, "the database role could bypass row-level security; stopping")
            return 1
        except DBAPIError:
            if available:
                say(logging.WARNING, "database unavailable; retrying")
            available, worked = False, False
        received = signal.sigtimedwait(STOP_SIGNALS, 0 if worked else poll)
        if received is not None:
            say(logging.INFO, "worker received %s, stopping", signal.Signals(received.si_signo).name)
            say(logging.INFO, "worker stopped")
            return 0
