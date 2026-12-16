"""Runs a real worker process for tests/integration/test_worker.py, with handlers only the tests know.

usage: TECHVAULT_TEST_WORKER_URL=<database url> python tests/integration/worker_launch.py <lease seconds>
       <step seconds> <gate directory>
The database URL comes from the environment, not the command line, so its password never shows in a process list.
With TECHVAULT_TEST_WORKER_LISTINGS=<file>, each listing of the workspaces adds a line to that file as the loop begins
it (before its database call).

The test job type `test_step` says in its payload what its handler does:
- finish: succeeds at once;
- hang_first: hangs on its first attempt (until the process ends), succeeds on later ones;
- slow_first: sleeps 3 seconds on its first attempt, then succeeds;
- gated: creates `entered-<job>-<attempt>` in the gate directory, waits for `release-<job>-<attempt>`, succeeds;
- gated_write: on its first attempt succeeds with a write-back that creates `writing-<job>`, then waits for
  `release-write-<job>` inside the transaction; later attempts succeed at once;
- hang: never returns.
- hang_in_pool: waits forever for a thread-pool task that never finishes;
- busy_write: on its first attempt succeeds with a write-back that keeps running short statements and never ends;
  later attempts succeed at once;
- hold_gil: runs native code that holds the GIL and never returns;
- hold_gil_briefly: holds the GIL in native code for a few seconds, then succeeds.
The test job type `test_stage` is a two-stage pipeline (J08): the first stage records an artifact and queues the
second stage with a reference to it, in one write-back; the second stage creates `entered-<job>-<attempt>` and, on
its first attempt, hangs; later attempts record a `test_result` that names the artifact.
Every success records which attempt finished it, as a `test_mark` job queued in the write-back.
"""

import logging
import os
import re
import sys
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

from sqlalchemy import Engine, text

from app import jobs, worker

STEP = jobs.JobType(
    "test_step",
    {
        "mode": frozenset(
            {
                "finish",
                "hang_first",
                "slow_first",
                "gated",
                "gated_write",
                "hang",
                "hang_in_pool",
                "busy_write",
                "hold_gil",
                "hold_gil_briefly",
            }
        )
    },
    required=frozenset({"mode"}),
)
MARK = jobs.JobType("test_mark", {"attempt": "int"}, required=frozenset({"attempt"}))
STAGE = jobs.JobType(
    "test_stage", {"stage": frozenset({"first", "second"}), "artifact_id": "uuid"}, required=frozenset({"stage"})
)
RESULT = jobs.JobType("test_result", {"artifact_id": "uuid"}, required=frozenset({"artifact_id"}))


def wait_for_file(path: Path) -> None:
    while not path.exists():
        time.sleep(0.02)


def mark(job: jobs.Claimed, before: Path | None = None) -> worker.Done:
    def write(conn: jobs.Writes) -> None:
        if before is not None:
            (before.parent / f"writing-{job.id}").touch()
            wait_for_file(before)
        jobs.enqueue(conn, job.workspace_id, "test_mark", {"attempt": job.attempt}, dedupe_key=f"mark-{job.attempt}")

    return worker.Done(write)


def busy(conn: jobs.Writes) -> None:
    while True:  # short statements, never idle for long, never done
        conn.execute(text("SELECT 1"))
        time.sleep(0.05)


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
        if mode == "hang_in_pool":
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(threading.Event().wait).result()
        if mode == "busy_write" and job.attempt == 1:
            return worker.Done(busy)
        if mode == "hold_gil":
            re.match(r"(a+)+$", "a" * 64 + "b")  # catastrophic backtracking inside the regex engine
        if mode == "hold_gil_briefly":
            sum(range(4 * 10**8))  # a C loop: no other Python thread runs for a few seconds
        return mark(job)

    return handle


def stages(gates: Path) -> Callable[[jobs.Claimed, threading.Event], worker.Outcome]:
    def handle(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        if job.payload["stage"] == "first":

            def first(conn: jobs.Writes) -> None:
                artifact = jobs.enqueue(
                    conn, job.workspace_id, "test_mark", {"attempt": job.attempt}, dedupe_key=f"artifact-{job.id}"
                )
                jobs.enqueue(
                    conn,
                    job.workspace_id,
                    "test_stage",
                    {"stage": "second", "artifact_id": artifact},
                    dedupe_key=f"second-{job.id}",
                )

            return worker.Done(first)
        (gates / f"entered-{job.id}-{job.attempt}").touch()
        if job.attempt == 1:
            threading.Event().wait()  # until the process is killed
        artifact = job.payload["artifact_id"]

        def second(conn: jobs.Writes) -> None:  # a write-back returns None (slice 1)
            jobs.enqueue(conn, job.workspace_id, "test_result", {"artifact_id": artifact}, dedupe_key="r")

        return worker.Done(second)

    return handle


def main() -> int:
    url = os.environ["TECHVAULT_TEST_WORKER_URL"]
    lease, step, gates = float(sys.argv[1]), float(sys.argv[2]), Path(sys.argv[3])
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    for job_type in (STEP, MARK, STAGE, RESULT):
        jobs.register(job_type)
    listings = os.environ.get("TECHVAULT_TEST_WORKER_LISTINGS")
    if listings:  # a line per listing of the workspaces, as the loop begins it (before its database call)
        lists = worker._workspaces

        def counted(engine: Engine) -> list[uuid.UUID]:
            with open(listings, "a") as out:
                out.write("listing\n")
            return lists(engine)

        worker._workspaces = counted
    handlers = {
        "test_step": worker.Handler(handler(gates), step=timedelta(seconds=step)),
        "test_stage": worker.Handler(stages(gates), step=timedelta(seconds=step)),
    }
    return worker.run(handlers, database_url=url, lease=timedelta(seconds=lease), poll=0.1)


if __name__ == "__main__":
    raise SystemExit(main())
