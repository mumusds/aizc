"""Background worker process.

Job claiming, leases and handlers arrive with the jobs task (T019). Until then the worker only starts,
waits and shuts down cleanly on SIGTERM or SIGINT, which is what the container runtime relies on.

The stop signals are blocked and then waited for with sigwait, not caught by a handler: a handler runs in the main
thread between any two bytecodes, so one that logs can interrupt a log line being written and fail with a reentrant
write, and one that sets a threading.Event can find its lock held by the same thread; either way the worker missed
the signal and never stopped. A blocked signal stays pending until sigwait takes it, so one sent right after start
is not lost either.
"""

import logging
import signal

log = logging.getLogger("techvault.worker")

STOP_SIGNALS = {signal.SIGTERM, signal.SIGINT}


def run() -> int:
    signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)  # before any thread starts, so all of them inherit it
    log.info("worker started; no job handlers are registered yet")
    received = signal.sigwait(STOP_SIGNALS)
    log.info("worker received %s, stopping", signal.Signals(received).name)
    log.info("worker stopped")
    return 0
