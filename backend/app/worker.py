"""Background worker process.

Job claiming, leases and handlers arrive with the jobs task (T019). Until then the worker only starts,
waits and shuts down cleanly on SIGTERM or SIGINT, which is what the container runtime relies on.
"""

import logging
import signal
import threading
from types import FrameType

log = logging.getLogger("techvault.worker")


def run(stop: threading.Event | None = None) -> int:
    stop = stop or threading.Event()

    def request_stop(signum: int, _frame: FrameType | None) -> None:
        log.info("worker received %s, stopping", signal.Signals(signum).name)
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    log.info("worker started; no job handlers are registered yet")
    stop.wait()
    log.info("worker stopped")
    return 0
