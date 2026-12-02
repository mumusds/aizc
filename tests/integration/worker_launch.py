"""Runs a real worker process for tests/integration/test_worker.py, with handlers only the tests know.

usage: python tests/integration/worker_launch.py <database url> <lease seconds> <step seconds>

The test job type `test_step` says in its payload what its handler does:
- finish: succeeds at once;
- hang_first: hangs on its first attempt (until the process is killed), succeeds on later ones;
- slow_first: sleeps 3 seconds on its first attempt, then succeeds;
- hang: never returns.
Every success records which attempt finished it, as a `test_mark` job queued in the same transaction.
"""

import logging
import sys
import threading
import time
from datetime import timedelta

from sqlalchemy import Connection

from app import jobs, worker
from app.db import create_db_engine

STEP = jobs.JobType(
    "test_step", {"mode": frozenset({"finish", "hang_first", "slow_first", "hang"})}, required=frozenset({"mode"})
)
MARK = jobs.JobType("test_mark", {"attempt": "int"}, required=frozenset({"attempt"}))


def mark(job: jobs.Claimed) -> worker.Done:
    def write(conn: Connection) -> None:
        jobs.enqueue(conn, job.workspace_id, "test_mark", {"attempt": job.attempt}, dedupe_key=f"mark-{job.attempt}")

    return worker.Done(write)


def handle(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    mode = job.payload["mode"]
    if mode == "hang" or (mode == "hang_first" and job.attempt == 1):
        threading.Event().wait()  # until the process ends
    if mode == "slow_first" and job.attempt == 1:
        time.sleep(3)
    return mark(job)


def main() -> int:
    url, lease, step = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    jobs.register(STEP)
    jobs.register(MARK)
    handlers = {"test_step": worker.Handler(handle, step=timedelta(seconds=step))}
    return worker.run(handlers, engine=create_db_engine(url, pool_size=2), lease=timedelta(seconds=lease), poll=0.1)


if __name__ == "__main__":
    raise SystemExit(main())
