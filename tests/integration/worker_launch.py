"""Runs a real worker process for tests/integration/test_worker.py, with handlers only the tests know.

usage: python tests/integration/worker_launch.py <database url> <lease seconds> <step seconds> <gate directory>

The test job type `test_step` says in its payload what its handler does:
- finish: succeeds at once;
- hang_first: hangs on its first attempt (until the process ends), succeeds on later ones;
- slow_first: sleeps 3 seconds on its first attempt, then succeeds;
- gated: creates `entered-<job>-<attempt>` in the gate directory, waits for `release-<job>-<attempt>`, succeeds;
- gated_write: on its first attempt succeeds with a write-back that creates `writing-<job>`, then waits for
  `release-write-<job>` inside the transaction; later attempts succeed at once;
- hang: never returns.
Every success records which attempt finished it, as a `test_mark` job queued in the write-back.
"""

import logging
import sys
import threading
import time
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

from sqlalchemy import Connection

from app import jobs, worker

STEP = jobs.JobType(
    "test_step",
    {"mode": frozenset({"finish", "hang_first", "slow_first", "gated", "gated_write", "hang"})},
    required=frozenset({"mode"}),
)
MARK = jobs.JobType("test_mark", {"attempt": "int"}, required=frozenset({"attempt"}))


def wait_for_file(path: Path) -> None:
    while not path.exists():
        time.sleep(0.02)


def mark(job: jobs.Claimed, before: Path | None = None) -> worker.Done:
    def write(conn: Connection) -> None:
        if before is not None:
            (before.parent / f"writing-{job.id}").touch()
            wait_for_file(before)
        jobs.enqueue(conn, job.workspace_id, "test_mark", {"attempt": job.attempt}, dedupe_key=f"mark-{job.attempt}")

    return worker.Done(write)


def handler(gates: Path) -> Callable[[jobs.Claimed, threading.Event], worker.Outcome]:
    def handle(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        mode = job.payload["mode"]
        if mode == "hang" or (mode == "hang_first" and job.attempt == 1):
            threading.Event().wait()  # until the process ends
        if mode == "slow_first" and job.attempt == 1:
            time.sleep(3)
        if mode == "gated":
            (gates / f"entered-{job.id}-{job.attempt}").touch()
            wait_for_file(gates / f"release-{job.id}-{job.attempt}")
        if mode == "gated_write" and job.attempt == 1:
            return mark(job, before=gates / f"release-write-{job.id}")
        return mark(job)

    return handle


def main() -> int:
    url, lease, step, gates = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), Path(sys.argv[4])
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    jobs.register(STEP)
    jobs.register(MARK)
    handlers = {"test_step": worker.Handler(handler(gates), step=timedelta(seconds=step))}
    return worker.run(handlers, database_url=url, lease=timedelta(seconds=lease), poll=0.1)


if __name__ == "__main__":
    raise SystemExit(main())
