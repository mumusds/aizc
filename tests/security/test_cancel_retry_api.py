"""cancelIngestion, retryJob and getJob against the live database (R035, R019, T035, ADR-040): a cancel stops what is
not yet committed and deletes nothing, another save's resources least of all; a failed save job is retried within its
bound and makes its items once; neither reaches another workspace."""

import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Account, Contract, LiveDatabase, Stages, bearer, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker
from sqlalchemy import text as sql
from test_ingestions_api import PATH, Saver

from app import jobs, pipeline, worker
from app.api.jobs import ATTEMPTS_MAX
from app.db import create_db_engine

REPO = "https://github.com/acme/tool"
JOBS = "/api/v1/jobs"
PID = sql("SELECT pg_backend_pid()")


@pytest.fixture
def saver(live_app: FastAPI, live_db: LiveDatabase, make_account: Callable[..., Account], contract: Contract) -> Saver:
    account = make_account()
    page = browser(live_app)
    return Saver(page, sign_in(page, account), account, live_db, contract)


@pytest.fixture
def engine(live_db: LiveDatabase) -> Iterator[Any]:
    made = create_db_engine(live_db.app_url, pool_size=2)
    yield made
    made.dispose()


@pytest.fixture
def run_jobs(engine: Any, stages: Stages) -> Callable[[], None]:
    """Runs the save's stages (conftest.stages) until no job is left to take."""
    handlers = stages(engine)

    def run() -> None:
        while worker.cycle(engine, handlers, timedelta(seconds=30)):
            pass

    return run


def id_schema(contract: Contract, operation_id: str) -> dict[str, Any]:
    """The operation's one path parameter, as the contract declares it; nothing else is asked of the request (no other
    required parameter, no body)."""
    _, _, op = contract.operations[operation_id]
    parameters = op.get("parameters", [])
    assert {(p["in"], p["name"]) for p in parameters if p.get("required")} == {("path", "id")}, parameters
    assert not op.get("requestBody", {}).get("required", False)
    (schema,) = [p["schema"] for p in parameters if (p["in"], p["name"]) == ("path", "id")]
    return dict(schema)


def call(
    saver: Saver, operation_id: str, ident: str, headers: dict[str, str] | None = None, *, valid: bool = True
) -> httpx.Response:
    """The operation at the contract's own method and path, its request checked against the contract (the id in its
    format) unless `valid` is False, its answer always."""
    method, path, _ = saver.contract.operations[operation_id]
    checker = Draft202012Validator(id_schema(saver.contract, operation_id), format_checker=FormatChecker())
    assert checker.is_valid(ident) == valid, ident
    if headers is None and method != "get":
        headers = writes(saver.csrf)
    response = saver.page.request(method.upper(), path.replace("{id}", ident), headers=headers)
    saver.contract.check(operation_id, response)
    return response


def cancel(saver: Saver, ingestion_id: str, headers: dict[str, str] | None = None) -> httpx.Response:
    return call(saver, "cancelIngestion", ingestion_id, headers)


def retry(saver: Saver, job_id: str, headers: dict[str, str] | None = None) -> httpx.Response:
    return call(saver, "retryJob", job_id, headers)


def job(saver: Saver, job_id: str) -> dict[str, Any]:
    response = call(saver, "getJob", job_id)
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()
    return found


def code(response: httpx.Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def fail_for_good(engine: Any, saver: Saver, job_id: str) -> None:
    """The save's first job taken and failed for good, as a handler that cannot go on would (the test double)."""
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST])
    assert claimed is not None and str(claimed.id) == job_id
    jobs.fail(engine, claimed, "handler_error", retryable=False)


def resources(saver: Saver) -> list[tuple[Any, ...]]:
    return saver.rows(
        "SELECT id, original_url FROM resources WHERE workspace_id = %s ORDER BY original_url",
        saver.account.workspace_id,
    )


def sources(saver: Saver, resource: Any) -> list[Any]:
    rows = saver.rows("SELECT ingestion_id FROM resource_sources WHERE resource_id = %s ORDER BY captured_at", resource)
    return [str(row[0]) for row in rows]


def blockers(saver: Saver, pid: int) -> list[int]:
    return [int(row[0]) for row in saver.rows("SELECT unnest(pg_blocking_pids(%s))", pid)]


def waiting(saver: Saver) -> list[int]:
    """The backends of this database waiting on a lock."""
    rows = saver.rows(
        "SELECT pid FROM pg_stat_activity WHERE wait_event_type = 'Lock' AND datname = current_database()"
    )
    return [int(row[0]) for row in rows]


def issue(saver: Saver, scopes: list[str]) -> tuple[str, dict[str, str]]:
    """An access token of the account's, with these scopes: its id and its Authorization header."""
    issued = saver.page.post(
        "/api/v1/tokens",
        json={"name": "agent", "scopes": scopes, "expires_at": "2099-01-01T00:00:00Z"},
        headers=writes(saver.csrf),
    )
    assert issued.status_code == 201, issued.text
    return issued.json()["info"]["id"], bearer(issued.json()["token"])


class Background(threading.Thread):
    """A call in a thread of its own, whose exception the test sees when it joins."""

    def __init__(self, call: Callable[[], Any]) -> None:
        super().__init__(daemon=True)
        self.call = call
        self.error: BaseException | None = None
        self.result: Any = None
        self.start()

    def run(self) -> None:
        try:
            self.result = self.call()
        except BaseException as exc:  # re-raised in the test's own thread
            self.error = exc

    def finish(self, timeout: float = 30) -> Any:
        self.join(timeout)
        assert not self.is_alive(), "still running"
        if self.error is not None:
            raise self.error
        return self.result


def behind(saver: Saver, holder: Any, call: Callable[[], Any]) -> Background:
    """The call, started in a thread of its own, once it waits on a lock the holder's connection has."""
    holder_pid = int(holder.execute("SELECT pg_backend_pid()").fetchone()[0])
    asked = Background(call)
    deadline = time.monotonic() + 10
    while not any(holder_pid in blockers(saver, pid) for pid in waiting(saver)):
        assert time.monotonic() < deadline, "the request never waited"
        time.sleep(0.05)
    return asked


# ---------------------------------------------------------------- cancelling a save


def test_a_save_cancelled_before_the_worker_makes_nothing_and_shows_cancelled(
    saver: Saver, run_jobs: Callable[[], None]
) -> None:
    receipt = saver.save(f"两个链接 {REPO} https://e.org/a")
    response = cancel(saver, receipt["ingestion_id"])
    assert (response.status_code, response.json()) == (200, {"ok": True})
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [i["status"] for i in status["items"]]) == ("cancelled", ["cancelled", "cancelled"])
    assert saver.rows("SELECT state, lease_token FROM jobs WHERE id = %s", receipt["job_id"]) == [("cancelled", None)]
    run_jobs()
    assert resources(saver) == []
    assert saver.status(receipt["ingestion_id"])["status"] == "cancelled"
    # a repeat (an answer lost on the way) is answered the same, and changes nothing
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200
    assert saver.rows("SELECT state FROM ingestions WHERE id = %s", receipt["ingestion_id"]) == [("cancelled",)]


def test_cancelling_a_save_deletes_nothing_another_save_points_to(saver: Saver, run_jobs: Callable[[], None]) -> None:
    """R035: a resource another save made stays, with its source, its alias and its tags, whether the cancel comes
    before the second save is made or after (then 409: nothing is in progress)."""
    first = saver.save(REPO, hints={"tags": ["工具"]})
    run_jobs()
    ((resource, _),) = resources(saver)
    alias = saver.rows("SELECT normalized_url FROM resource_aliases WHERE resource_id = %s", resource)
    tagged = saver.rows("SELECT count(*) FROM resource_tags WHERE resource_id = %s", resource)
    shown = "SELECT library_state, deleted_at, revision, updated_at FROM resources WHERE id = %s"
    before = saver.rows(shown, resource)
    assert before[0][:2] == ("saved", None)

    second = saver.save(f"又一次 {REPO} https://e.org/new")
    assert cancel(saver, second["ingestion_id"]).status_code == 200
    run_jobs()
    assert [row[0] for row in resources(saver)] == [resource]  # the new link not made, the shared one there
    assert sources(saver, resource) == [first["ingestion_id"]]
    assert saver.rows(shown, resource) == before  # in the library as it was: not trashed, not touched at all

    third = saver.save(REPO)
    run_jobs()
    assert saver.status(third["ingestion_id"])["items"][0]["status"] == "duplicate"
    assert code(cancel(saver, third["ingestion_id"])) == (409, "invalid_state")
    assert [row[0] for row in resources(saver)] == [resource]
    assert sources(saver, resource) == [first["ingestion_id"], third["ingestion_id"]]
    assert saver.rows("SELECT normalized_url FROM resource_aliases WHERE resource_id = %s", resource) == alias
    assert saver.rows("SELECT count(*) FROM resource_tags WHERE resource_id = %s", resource) == tagged
    assert saver.status(third["ingestion_id"])["status"] == "completed"


def test_a_cancel_after_the_worker_took_the_job_rolls_its_write_back_back(saver: Saver, engine: Any) -> None:
    """The cancel commits first: the job's lease is cleared, so its write-back, made after, is rolled back whole."""
    receipt = saver.save(f"{REPO} https://e.org/a")
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST])
    assert claimed is not None
    assert job(saver, receipt["job_id"])["state"] == "running"
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200
    held = saver.rows("SELECT state, lease_token, lease_expires_at FROM jobs WHERE id = %s", receipt["job_id"])
    assert held == [("cancelled", None, None)]  # its lease cleared, as an administrator's cancel does
    ingestion = uuid.UUID(receipt["ingestion_id"])
    with pytest.raises(jobs.LeaseLost):
        jobs.complete(engine, claimed, lambda w: pipeline._make(w, saver.account.workspace_id, ingestion))
    assert resources(saver) == []
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [i["status"] for i in status["items"]]) == ("cancelled", ["cancelled", "cancelled"])
    assert job(saver, receipt["job_id"])["state"] == "cancelled"


def test_a_cancel_that_commits_while_the_worker_s_write_back_runs_rolls_it_back_at_its_final_check(
    saver: Saver, engine: Any
) -> None:
    """The worker has checked its lease and begun its write-back, not yet holding the save's row; the cancel commits
    then. The write-back finds the save cancelled, and its final check, under the job's row lock, finds the job
    cancelled: the whole of it is rolled back (LeaseLost), and the job stays cancelled."""
    receipt = saver.save(f"{REPO} https://e.org/a")
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST])
    assert claimed is not None
    begun, go_on = threading.Event(), threading.Event()
    ingestion = uuid.UUID(receipt["ingestion_id"])

    def write(w: jobs.Writes) -> None:
        begun.set()  # past the first lease check
        assert go_on.wait(30)
        pipeline._make(w, saver.account.workspace_id, ingestion)

    done = Background(lambda: jobs.complete(engine, claimed, write))
    assert begun.wait(30)
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200  # nothing of the worker's in its way
    go_on.set()
    with pytest.raises(jobs.LeaseLost):
        done.finish()
    assert resources(saver) == []
    assert saver.rows("SELECT state, lease_token FROM jobs WHERE id = %s", receipt["job_id"]) == [("cancelled", None)]
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [i["status"] for i in status["items"]]) == ("cancelled", ["cancelled", "cancelled"])


def test_a_cancel_that_comes_while_the_worker_writes_waits_for_it_and_finds_the_save_done(
    saver: Saver, engine: Any
) -> None:
    """The worker's write-back holds the save's row: the cancel waits for it, then finds the save completed (409),
    and everything the worker made stays. Two repositories: no page to fetch, so the save ends with its first job (an
    article's waits for its fetch, ADR-050; test_fetch_job has those)."""
    receipt = saver.save(f"{REPO} https://github.com/acme/other")
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST])
    assert claimed is not None
    written, go_on = threading.Event(), threading.Event()
    ingestion = uuid.UUID(receipt["ingestion_id"])
    worker_pid: list[int] = []

    def write(w: jobs.Writes) -> None:
        worker_pid.append(int(w.execute(PID).scalar_one()))
        pipeline._make(w, saver.account.workspace_id, ingestion)
        written.set()
        assert go_on.wait(30)

    done = Background(lambda: jobs.complete(engine, claimed, write))
    assert written.wait(30)
    asked = Background(lambda: cancel(saver, receipt["ingestion_id"]))
    deadline = time.monotonic() + 10
    while not any(worker_pid[0] in blockers(saver, pid) for pid in waiting(saver)):
        assert time.monotonic() < deadline, "the cancel never waited for the worker"
        time.sleep(0.05)
    go_on.set()
    done.finish()
    assert code(asked.finish()) == (409, "invalid_state")
    assert len(resources(saver)) == 2
    assert saver.status(receipt["ingestion_id"])["status"] == "completed"
    assert job(saver, receipt["job_id"])["state"] == "succeeded"


def test_a_save_that_ended_cannot_be_cancelled(saver: Saver, run_jobs: Callable[[], None], engine: Any) -> None:
    done = saver.save(REPO)
    run_jobs()
    assert code(cancel(saver, done["ingestion_id"])) == (409, "invalid_state")
    failed = saver.save("https://e.org/failed")
    fail_for_good(engine, saver, failed["job_id"])
    assert saver.status(failed["ingestion_id"])["status"] == "failed"
    assert code(cancel(saver, failed["ingestion_id"])) == (409, "invalid_state")
    assert saver.rows("SELECT state FROM ingestions WHERE id = %s", failed["ingestion_id"]) == [("failed",)]


def test_a_save_made_in_part_cannot_be_cancelled(
    saver: Saver, run_jobs: Callable[[], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """One item failed for its own data, the other made: the save is partial, ended (409), and stays as it is."""
    wiki, other = "https://en.wikipedia.org/wiki/Function_(mathematics)", "https://e.org/made"
    made = pipeline._resource

    def refused_for_the_wiki(raw: dict[str, Any], link: str | None, around: str) -> dict[str, Any]:
        out = made(raw, link, around)
        return out | {"subtype": "memo"} if link == wiki else out  # an article cannot be a memo: the CHECK refuses

    receipt = saver.save(f"见 {wiki} 另 {other}")
    monkeypatch.setattr(pipeline, "_resource", refused_for_the_wiki)
    run_jobs()
    shown = saver.status(receipt["ingestion_id"])
    assert (shown["status"], [i["status"] for i in shown["items"]]) == ("partial", ["failed", "succeeded"])
    assert code(cancel(saver, receipt["ingestion_id"])) == (409, "invalid_state")
    assert saver.status(receipt["ingestion_id"]) == shown
    assert saver.rows("SELECT state FROM ingestions WHERE id = %s", receipt["ingestion_id"]) == [("partial",)]
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", receipt["job_id"]) == [("succeeded",)]


def test_a_failed_save_retried_can_be_cancelled_before_the_worker_takes_it(
    saver: Saver, run_jobs: Callable[[], None], engine: Any
) -> None:
    receipt = saver.save("https://e.org/again")
    fail_for_good(engine, saver, receipt["job_id"])
    assert retry(saver, receipt["job_id"]).status_code == 202
    assert saver.status(receipt["ingestion_id"])["status"] == "processing"
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [(i["status"], i["warnings"]) for i in status["items"]]) == (
        "cancelled",
        [("cancelled", [])],
    )
    assert saver.rows(
        "SELECT state, error_code FROM ingestion_items WHERE ingestion_id = %s", receipt["ingestion_id"]
    ) == [("cancelled", None)]
    run_jobs()
    assert resources(saver) == []
    assert code(retry(saver, receipt["job_id"])) == (409, "invalid_state")  # cancelled: not failed


@pytest.mark.parametrize(
    ("state", "after"),
    [
        ("queued", "cancelled"),
        ("retry_wait", "cancelled"),
        ("running", "cancelled"),
        ("blocked", "cancelled"),
        ("succeeded", "succeeded"),
        ("failed", "failed"),
        ("cancelled", "cancelled"),
    ],
)
def test_a_cancel_ends_each_job_of_the_save_not_yet_ended_and_leaves_the_others(
    saver: Saver, state: str, after: str
) -> None:
    """Every job of the save still to run (queued, waiting to retry, running, blocked) is cancelled with its lease
    cleared, so no worker takes it again; one already ended keeps its state."""
    receipt = saver.save(REPO)
    other = another_job(saver, receipt["ingestion_id"], state)
    bystander = saver.save("https://e.org/b")  # another save of the workspace, in progress too: not this cancel's
    its_job = another_job(saver, bystander["ingestion_id"], state)
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200
    rows = saver.rows("SELECT state, lease_token, lease_expires_at FROM jobs WHERE id = %s", other)
    assert rows == [(after, None, None)]
    assert job(saver, str(other))["state"] == after
    assert job(saver, receipt["job_id"])["state"] == "cancelled"
    assert job(saver, bystander["job_id"])["state"] == "queued"
    assert job(saver, str(its_job))["state"] == state
    status = saver.status(bystander["ingestion_id"])
    assert (status["status"], [i["status"] for i in status["items"]]) == ("accepted", ["queued"])


@pytest.mark.parametrize("ended", ["completed", "failed"])
def test_another_job_of_an_ended_save_does_not_make_it_cancellable(
    saver: Saver, run_jobs: Callable[[], None], engine: Any, ended: str
) -> None:
    """Only the save's first job, queued again after a failure, makes an ended save one in progress (as getIngestion
    shows it): another job of the save, queued, does not."""
    receipt = saver.save(REPO)
    if ended == "completed":
        run_jobs()
    else:
        fail_for_good(engine, saver, receipt["job_id"])
    other = another_job(saver, receipt["ingestion_id"])
    shown = saver.status(receipt["ingestion_id"])["status"]
    assert shown == ended
    assert code(cancel(saver, receipt["ingestion_id"])) == (409, "invalid_state")
    assert saver.status(receipt["ingestion_id"])["status"] == shown
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", other) == [("queued",)]
    assert job(saver, receipt["job_id"])["state"] == ("succeeded" if ended == "completed" else "failed")


def test_a_cancel_keeps_each_item_s_result_already_committed(saver: Saver) -> None:
    """Only the items with work left are cancelled: one whose data could not be made into a resource (ITEM_FAILED)
    keeps its state and code, as a staged pipeline (M2) may commit it before the rest; one failed with its job, waiting
    for the job queued again, is cancelled with it."""
    receipt = saver.save("https://e.org/a https://e.org/b https://e.org/c")
    first, second, third = (item["id"] for item in saver.status(receipt["ingestion_id"])["items"])
    with saver.db.admin() as su:
        su.execute("UPDATE ingestions SET state = 'processing' WHERE id = %s", (receipt["ingestion_id"],))
        su.execute(
            "UPDATE ingestion_items SET state = 'failed', error_code = %s WHERE id = %s", (pipeline.ITEM_FAILED, first)
        )
        su.execute("UPDATE ingestion_items SET state = 'failed', error_code = 'handler_error' WHERE id = %s", (second,))
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200
    rows = saver.rows(
        "SELECT id, state, error_code FROM ingestion_items WHERE ingestion_id = %s ORDER BY ordinal",
        receipt["ingestion_id"],
    )
    assert [(str(row[0]), row[1], row[2]) for row in rows] == [
        (first, "failed", pipeline.ITEM_FAILED),
        (second, "cancelled", None),
        (third, "cancelled", None),
    ]
    status = saver.status(receipt["ingestion_id"])  # as getIngestion shows them: each item by its own result
    assert (status["status"], [(i["status"], i["warnings"]) for i in status["items"]]) == (
        "cancelled",
        [("failed", [pipeline.ITEM_FAILED]), ("cancelled", []), ("cancelled", [])],
    )


def another_job(saver: Saver, ingestion_id: str, state: str = "queued") -> uuid.UUID:
    """Another job of the save, of a type no handler here takes: no worker of another test runs it."""
    other = uuid.uuid4()
    running = state == "running"  # a running job holds a lease
    with saver.db.admin() as su:
        su.execute(
            "INSERT INTO jobs(id, workspace_id, ingestion_id, type, payload, dedupe_key, state, attempt,"
            " lease_token, lease_expires_at) VALUES (%s, %s, %s, 'usage_rollup', '{}', %s, %s, 1,"
            " CASE WHEN %s THEN gen_random_uuid() END, CASE WHEN %s THEN now() + interval '5 minutes' END)",
            (other, saver.account.workspace_id, ingestion_id, f"another:{other}", state, running, running),
        )
    return other


@pytest.mark.parametrize("retried", [False, True])
def test_a_save_whose_job_an_administrator_cancelled_is_cancelled_whole_by_the_user_s_cancel(
    saver: Saver, engine: Any, retried: bool
) -> None:
    """An administrator cancelled the save's first job (before it ran, or after a retry of it): getIngestion shows the
    save cancelled, though its own row still says accepted or failed. The user's cancel answers 200 and makes it so:
    the save, its items with work left and its other jobs not ended become cancelled."""
    receipt = saver.save(f"{REPO} https://e.org/a")
    if retried:
        fail_for_good(engine, saver, receipt["job_id"])
        assert retry(saver, receipt["job_id"]).status_code == 202
    other = another_job(saver, receipt["ingestion_id"])
    with saver.db.admin() as su:
        su.execute("SELECT set_config('app.instance_admin', 'on', false)")
        su.execute("SELECT * FROM admin_job_action(%s, 'cancel')", (receipt["job_id"],))
    assert saver.status(receipt["ingestion_id"])["status"] == "cancelled"
    assert saver.rows("SELECT state FROM ingestions WHERE id = %s", receipt["ingestion_id"]) == [
        ("failed" if retried else "accepted",)
    ]
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200
    assert saver.rows("SELECT state FROM ingestions WHERE id = %s", receipt["ingestion_id"]) == [("cancelled",)]
    items = saver.rows(
        "SELECT state, error_code FROM ingestion_items WHERE ingestion_id = %s ORDER BY ordinal",
        receipt["ingestion_id"],
    )
    assert items == [("cancelled", None), ("cancelled", None)]
    assert saver.rows("SELECT state, lease_token FROM jobs WHERE id = %s", other) == [("cancelled", None)]
    assert job(saver, receipt["job_id"])["state"] == "cancelled"
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200  # again: nothing more to do


ENDS = {
    "session": ("UPDATE sessions SET revoked_at = now() WHERE user_id = %s", "user_id"),
    "token": ("UPDATE api_tokens SET revoked_at = now() WHERE user_id = %s", "user_id"),
    "user": ("UPDATE users SET disabled_at = now() WHERE id = %s", "user_id"),
    "workspace": ("UPDATE workspaces SET disabled_at = now() WHERE id = %s", "workspace_id"),
}


def end(saver: Saver, who: str) -> None:
    """The caller's credential revoked, or its user or workspace disabled, as an administrator does. Its wait for a
    row's lock is bounded (LockNotAvailable past it): a request that holds that row while it waits for a lock the test
    holds fails the test, not hangs it."""
    statement, whose = ENDS[who]
    with saver.db.admin() as su:
        su.execute("SET lock_timeout = '10s'")
        su.execute(statement, (getattr(saver.account, whose),))


@pytest.mark.parametrize("ended", ["revoked", "user", "workspace"])
@pytest.mark.parametrize("via", ["session", "token"])
@pytest.mark.parametrize("what", ["cancel", "cancel at the jobs", "retry"])
def test_a_credential_ended_while_its_request_waited_for_a_lock_writes_nothing(
    saver: Saver, engine: Any, what: str, via: str, ended: str
) -> None:
    """The request waits on a lock someone else holds: a cancel on the save's row, or on its job's (the second it
    takes, as a worker's heartbeat may hold it), a retry on the job's. Its browser session, or its access token, is
    revoked meanwhile, or its user or workspace is disabled: once the lock is let go the request is refused 401, as a
    new one would be, and nothing changed."""
    receipt = saver.save(REPO)
    if what == "retry":
        fail_for_good(engine, saver, receipt["job_id"])
    headers = issue(saver, ["ingest:write", "jobs:read"])[1] if via == "token" else None
    held = ("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", receipt["ingestion_id"])
    if what != "cancel":
        held = ("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", receipt["job_id"])
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute(held[0], (held[1],))
        asked = behind(
            saver,
            holder,
            lambda: (
                retry(saver, receipt["job_id"], headers)
                if what == "retry"
                else cancel(saver, receipt["ingestion_id"], headers)
            ),
        )
        end(saver, via if ended == "revoked" else ended)
        holder.commit()
    assert code(asked.finish()) == (401, "unauthenticated")
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", receipt["job_id"]) == [
        ("failed" if what == "retry" else "queued",)
    ]
    assert saver.rows("SELECT state FROM ingestions WHERE id = %s", receipt["ingestion_id"]) == [
        ("failed" if what == "retry" else "accepted",)
    ]
    agent = saver.page if via == "session" else TestClient(saver.page.app)
    assert agent.get(f"{JOBS}/{receipt['job_id']}", headers=headers or {}).status_code == 401  # as a new request


@pytest.mark.parametrize("via", ["session", "token"])
@pytest.mark.parametrize("what", ["cancel", "retry"])
def test_a_revocation_under_way_when_the_request_checks_its_credential_is_waited_for(
    saver: Saver, engine: Any, what: str, via: str
) -> None:
    """A revocation of the request's session (its use not recorded for a while, so recorded last) or access token is
    under way, not committed, when the request checks its credential after its locks. The request waits for it, and
    once it commits is refused 401: nothing it would write is committed after the revocation."""
    receipt = saver.save(REPO)
    if what == "retry":
        fail_for_good(engine, saver, receipt["job_id"])
    headers = issue(saver, ["ingest:write"])[1] if via == "token" else None
    with saver.db.admin() as su:
        su.execute(
            "UPDATE sessions SET last_seen_at = now() - interval '1 hour' WHERE user_id = %s", (saver.account.user_id,)
        )
    with saver.db.admin() as holder:
        holder.autocommit = False
        table = "sessions" if via == "session" else "api_tokens"
        holder.execute(f"UPDATE {table} SET revoked_at = now() WHERE user_id = %s", (saver.account.user_id,))  # noqa: S608
        asked = behind(
            saver,
            holder,
            lambda: (
                retry(saver, receipt["job_id"], headers)
                if what == "retry"
                else cancel(saver, receipt["ingestion_id"], headers)
            ),
        )
        holder.commit()
    assert code(asked.finish()) == (401, "unauthenticated")
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", receipt["job_id"]) == [
        ("failed" if what == "retry" else "queued",)
    ]
    assert saver.rows("SELECT state FROM ingestions WHERE id = %s", receipt["ingestion_id"]) == [
        ("failed" if what == "retry" else "accepted",)
    ]


@pytest.mark.parametrize("via", ["session", "token"])
@pytest.mark.parametrize("what", ["cancel", "retry"])
def test_a_credential_that_ran_out_while_the_request_waited_for_its_row_is_refused(
    saver: Saver, engine: Any, what: str, via: str
) -> None:
    """The request's session or access token runs out while the request waits for the credential's row, which another
    transaction holds and then rolls back (nothing changed in the row): the check after the wait sees the time, 401,
    and nothing is written."""
    receipt = saver.save(REPO)
    if what == "retry":
        fail_for_good(engine, saver, receipt["job_id"])
    headers = issue(saver, ["ingest:write"])[1] if via == "token" else None
    table = "sessions" if via == "session" else "api_tokens"
    with saver.db.admin() as su:
        su.execute(
            f"UPDATE {table} SET expires_at = clock_timestamp() + interval '2 seconds' WHERE user_id = %s",  # noqa: S608
            (saver.account.user_id,),
        )
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute(f"SELECT 1 FROM {table} WHERE user_id = %s FOR UPDATE", (saver.account.user_id,))  # noqa: S608
        asked = behind(
            saver,
            holder,
            lambda: (
                retry(saver, receipt["job_id"], headers)
                if what == "retry"
                else cancel(saver, receipt["ingestion_id"], headers)
            ),
        )
        deadline = time.monotonic() + 10
        while saver.rows(
            f"SELECT 1 FROM {table} WHERE user_id = %s AND expires_at > clock_timestamp()",  # noqa: S608
            saver.account.user_id,
        ):
            assert time.monotonic() < deadline, "the credential never ran out"
            time.sleep(0.05)
        holder.rollback()
    assert code(asked.finish()) == (401, "unauthenticated")
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", receipt["job_id"]) == [
        ("failed" if what == "retry" else "queued",)
    ]
    assert saver.rows("SELECT state FROM ingestions WHERE id = %s", receipt["ingestion_id"]) == [
        ("failed" if what == "retry" else "accepted",)
    ]


@pytest.mark.parametrize("what", ["cancel", "retry"])
def test_a_caller_ended_while_it_waited_learns_nothing_of_what_it_waited_for(
    saver: Saver, engine: Any, what: str
) -> None:
    """While the request waits, the holder of the lock ends the save (cancel) or cancels the job (retry), and the
    caller's session is revoked: the answer is 401, not what it found under the lock (200, 409)."""
    receipt = saver.save(REPO)
    if what == "retry":
        fail_for_good(engine, saver, receipt["job_id"])
    with saver.db.admin() as holder:
        holder.autocommit = False
        if what == "cancel":
            holder.execute("UPDATE ingestions SET state = 'cancelled' WHERE id = %s", (receipt["ingestion_id"],))
        else:
            holder.execute("UPDATE jobs SET state = 'cancelled' WHERE id = %s", (receipt["job_id"],))
        asked = behind(
            saver,
            holder,
            lambda: cancel(saver, receipt["ingestion_id"]) if what == "cancel" else retry(saver, receipt["job_id"]),
        )
        end(saver, "session")
        holder.commit()
    assert code(asked.finish()) == (401, "unauthenticated")


@pytest.mark.parametrize("what", ["cancel", "retry"])
def test_a_job_s_time_never_goes_back_when_its_request_waited_for_a_lock(saver: Saver, engine: Any, what: str) -> None:
    """The request begins, then waits on a lock; meanwhile the worker takes the job (cancel), or fails it for good
    (retry), at its own time. The request's change, written after, is dated after that, not at its own start."""
    receipt = saver.save(REPO)
    if what == "retry":
        assert jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST]) is not None
    held = ("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", receipt["ingestion_id"])
    if what == "retry":
        held = ("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", receipt["job_id"])
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute(held[0], (held[1],))
        asked = behind(
            saver,
            holder,
            lambda: cancel(saver, receipt["ingestion_id"]) if what == "cancel" else retry(saver, receipt["job_id"]),
        )
        time.sleep(0.05)  # the request's transaction began some time before the worker's change
        if what == "cancel":
            assert jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST]) is not None
            ((before,),) = saver.rows("SELECT updated_at FROM jobs WHERE id = %s", receipt["job_id"])
        else:
            (before,) = holder.execute(  # type: ignore[misc]
                "UPDATE jobs SET state = 'failed', lease_token = NULL, lease_expires_at = NULL,"
                " error_code = 'handler_error', updated_at = clock_timestamp() WHERE id = %s RETURNING updated_at",
                (receipt["job_id"],),
            ).fetchone()
        holder.commit()
    assert asked.finish().status_code == (200 if what == "cancel" else 202)
    after = job(saver, receipt["job_id"])
    assert after["state"] == ("cancelled" if what == "cancel" else "queued")
    ((written,),) = saver.rows("SELECT updated_at FROM jobs WHERE id = %s", receipt["job_id"])
    assert written >= before, (written, before)
    if what == "cancel":
        ((saved,),) = saver.rows("SELECT updated_at FROM ingestions WHERE id = %s", receipt["ingestion_id"])
        assert saved >= before, (saved, before)


def saver_again(saver: Saver) -> Saver:
    """The same account signed in again on a page of its own."""
    page = TestClient(saver.page.app, base_url=str(saver.page.base_url), headers=dict(saver.page.headers))
    return Saver(page, sign_in(page, saver.account), saver.account, saver.db, saver.contract)


# ---------------------------------------------------------------- retrying a failed save job


def test_a_failed_save_job_is_retried_and_makes_its_items_once(
    saver: Saver, run_jobs: Callable[[], None], engine: Any
) -> None:
    """R035: the raw input is kept, field by field, when the processing fails, and the retry makes it from that input:
    the source holds the whole text. The count is not reset."""
    words = f"第一行备注\n重试 {REPO} 第二行\n  第三行，原样  "
    receipt = saver.save(words, hints={"tags": ["重试"], "note": "给自己的话"}, options={"read_later": True})
    payload = "SELECT raw_payload FROM ingestions WHERE id = %s"
    asked = saver.rows(payload, receipt["ingestion_id"])
    assert asked[0][0]["input_text"] == words
    fail_for_good(engine, saver, receipt["job_id"])
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [i["status"] for i in status["items"]]) == ("failed", ["failed"])
    assert saver.rows(payload, receipt["ingestion_id"]) == asked
    before = job(saver, receipt["job_id"])
    assert (before["state"], before["stage"], before["attempt"], before["error_code"]) == (
        "failed",
        "ingest",
        1,
        "handler_error",
    )
    bystander = saver.save("https://e.org/other")  # another failed save of the workspace: not this retry's
    fail_for_good(engine, saver, bystander["job_id"])
    its_job = job(saver, bystander["job_id"])

    response = retry(saver, receipt["job_id"])
    assert response.status_code == 202
    assert response.json() == {"job_id": receipt["job_id"], "status_url": f"{JOBS}/{receipt['job_id']}"}
    queued = saver.page.get(response.json()["status_url"])
    assert queued.status_code == 200
    queued_job = saver.contract.check("getJob", queued)
    assert (queued_job["state"], queued_job["attempt"], queued_job["max_attempts"], queued_job["error_code"]) == (
        "queued",
        1,
        4,
        None,
    )
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [i["status"] for i in status["items"]]) == ("processing", ["queued"])

    run_jobs()
    status = saver.status(receipt["ingestion_id"])
    assert (status["status"], [(i["status"], i["warnings"]) for i in status["items"]]) == (
        "completed",
        [("succeeded", [])],
    )
    ((resource, _),) = resources(saver)
    assert saver.rows(payload, receipt["ingestion_id"]) == asked
    assert saver.rows("SELECT raw_input FROM resource_sources WHERE resource_id = %s", resource) == [(words,)]
    assert job(saver, bystander["job_id"]) == its_job  # neither queued again nor run
    assert saver.status(bystander["ingestion_id"])["status"] == "failed"
    after = job(saver, receipt["job_id"])
    assert (after["state"], after["attempt"]) == ("succeeded", 2)
    assert code(retry(saver, receipt["job_id"])) == (409, "invalid_state")  # succeeded: nothing to retry


def test_a_job_runs_at_most_twelve_times_however_many_retries_are_asked(saver: Saver, engine: Any) -> None:
    receipt = saver.save("https://e.org/stubborn")
    fail_for_good(engine, saver, receipt["job_id"])
    with saver.db.admin() as su:
        su.execute("UPDATE jobs SET attempt = %s, max_attempts = %s WHERE id = %s", (10, 10, receipt["job_id"]))
    assert retry(saver, receipt["job_id"]).status_code == 202
    assert job(saver, receipt["job_id"])["max_attempts"] == ATTEMPTS_MAX  # 10 + 3, cut to 12
    with saver.db.admin() as su:  # one try left after the eleventh: a twelfth, and no thirteenth
        su.execute("UPDATE jobs SET state = 'failed', attempt = 11 WHERE id = %s", (receipt["job_id"],))
    assert retry(saver, receipt["job_id"]).status_code == 202
    assert job(saver, receipt["job_id"])["max_attempts"] == ATTEMPTS_MAX
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST])
    assert claimed is not None and claimed.attempt == ATTEMPTS_MAX
    assert jobs.fail(engine, claimed, "temporary", retryable=True) == "failed"  # no attempt left for a retry_wait
    assert jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST]) is None
    with saver.db.admin() as su:
        su.execute("UPDATE jobs SET state = 'failed', attempt = %s WHERE id = %s", (ATTEMPTS_MAX, receipt["job_id"]))
    assert code(retry(saver, receipt["job_id"])) == (409, "invalid_state")
    assert (job(saver, receipt["job_id"])["state"], job(saver, receipt["job_id"])["attempt"]) == ("failed", 12)
    # an administrator's retry starts the count again (ADR-011); the user's never does
    with saver.db.admin() as su:
        su.execute("SELECT set_config('app.instance_admin', 'on', false)")
        su.execute("SELECT * FROM admin_job_action(%s, 'retry')", (receipt["job_id"],))
    assert job(saver, receipt["job_id"])["attempt"] == 0


@pytest.mark.parametrize("state", ["queued", "running", "retry_wait", "blocked", "succeeded", "cancelled"])
def test_only_a_failed_job_is_retried(saver: Saver, state: str) -> None:
    receipt = saver.save(REPO)
    held = state == "running"  # a running job holds a lease (the table's CHECK)
    with saver.db.admin() as su:
        su.execute(
            "UPDATE jobs SET state = %s,"
            " lease_token = CASE WHEN %s THEN gen_random_uuid() END,"
            " lease_expires_at = CASE WHEN %s THEN now() + interval '1 minute' END WHERE id = %s",
            (state, held, held, receipt["job_id"]),
        )
    assert code(retry(saver, receipt["job_id"])) == (409, "invalid_state")
    assert job(saver, receipt["job_id"])["state"] == state


def test_a_failed_job_of_another_type_is_not_the_user_s_to_retry(saver: Saver) -> None:
    other = uuid.uuid4()
    with saver.db.admin() as su:
        su.execute(
            "INSERT INTO jobs(id, workspace_id, type, payload, dedupe_key, state, attempt)"
            " VALUES (%s, %s, 'usage_rollup', '{}', %s, 'failed', 1)",
            (other, saver.account.workspace_id, f"usage_rollup:{other}"),
        )
    assert code(retry(saver, str(other))) == (409, "invalid_state")
    assert job(saver, str(other))["stage"] == "usage_rollup"  # no stage of its own: its type


def test_a_job_s_stage_is_its_payload_s_when_it_has_one(saver: Saver) -> None:
    """getJob gives the stage as admin_jobs does: the payload's own, then the type; never the rest of the payload."""
    staged = uuid.uuid4()
    with saver.db.admin() as su:
        su.execute(
            "INSERT INTO jobs(id, workspace_id, type, payload, dedupe_key, state)"
            " VALUES (%s, %s, 'usage_rollup', jsonb_build_object('stage', 'fetch', 'secret', %s::text), %s, 'queued')",
            (staged, saver.account.workspace_id, "payload-only", f"usage_rollup:{staged}"),
        )
    found = job(saver, str(staged))
    assert (found["stage"], found["state"], found["attempt"]) == ("fetch", "queued", 0)
    assert "payload" not in found and "payload-only" not in found.values()


# ---------------------------------------------------------------- who may


def test_another_workspace_s_save_and_job_are_not_found(
    saver: Saver, live_app: FastAPI, make_account: Callable[..., Account], contract: Contract, engine: Any
) -> None:
    receipt = saver.save(REPO)
    fail_for_good(engine, saver, receipt["job_id"])
    other_page, someone = browser(live_app), make_account()
    other = Saver(other_page, sign_in(other_page, someone), someone, saver.db, contract)
    assert code(cancel(other, receipt["ingestion_id"])) == (404, "not_found")
    assert code(retry(other, receipt["job_id"])) == (404, "not_found")
    response = other.page.get(f"{JOBS}/{receipt['job_id']}")
    assert code(response) == (404, "not_found")
    contract.check("getJob", response)
    missing = str(uuid.uuid4())
    assert code(cancel(saver, missing)) == (404, "not_found")
    assert code(retry(saver, missing)) == (404, "not_found")
    assert job(saver, receipt["job_id"])["state"] == "failed"
    assert saver.rows("SELECT state FROM ingestions WHERE id = %s", receipt["ingestion_id"]) == [("failed",)]


@pytest.mark.parametrize("operation", ["cancelIngestion", "retryJob", "getJob"])
@pytest.mark.parametrize(
    "value",
    [
        "0123456789abcdef0123456789abcdef",
        "{01234567-89ab-cdef-0123-456789abcdef}",
        "urn:uuid:01234567-89ab-cdef-0123-456789abcdef",
        "not-a-job",
    ],
)
def test_an_id_in_the_path_is_a_hyphenated_uuid(saver: Saver, operation: str, value: str) -> None:
    """The path's id is the contract's (format uuid, hyphenated): what its schema refuses the server refuses too, 422
    before any lookup; a hyphenated one in capitals is a uuid, here of nothing (404)."""
    assert code(call(saver, operation, value, valid=False)) == (422, "invalid_request")
    assert code(call(saver, operation, "01234567-89AB-CDEF-0123-456789ABCDEF")) == (404, "not_found")


def test_tokens_need_ingest_write_to_cancel_or_retry_and_jobs_read_to_read(
    saver: Saver, live_app: FastAPI, engine: Any
) -> None:
    agent = TestClient(live_app)
    (_, reader), (_, writer) = issue(saver, ["jobs:read"]), issue(saver, ["ingest:write"])
    failed = saver.save("https://e.org/failed")
    fail_for_good(engine, saver, failed["job_id"])
    waiting_save = saver.save(REPO)

    assert code(agent.post(f"{PATH}/{waiting_save['ingestion_id']}/cancel", headers=reader)) == (
        403,
        "insufficient_scope",
    )
    assert code(agent.post(f"{JOBS}/{failed['job_id']}/retry", headers=reader)) == (403, "insufficient_scope")
    assert code(agent.get(f"{JOBS}/{failed['job_id']}", headers=writer)) == (403, "insufficient_scope")
    assert agent.get(f"{JOBS}/{failed['job_id']}", headers=reader).status_code == 200

    assert agent.post(f"{PATH}/{waiting_save['ingestion_id']}/cancel", headers=writer).status_code == 200
    assert agent.post(f"{JOBS}/{failed['job_id']}/retry", headers=writer).status_code == 202
    assert saver.status(waiting_save["ingestion_id"])["status"] == "cancelled"
    assert saver.status(failed["ingestion_id"])["status"] == "processing"


def test_a_browser_write_without_its_csrf_token_is_refused(saver: Saver, engine: Any) -> None:
    receipt = saver.save(REPO)
    fail_for_good(engine, saver, receipt["job_id"])
    origin_only = {"Origin": writes(saver.csrf)["Origin"]}
    assert code(saver.page.post(f"{JOBS}/{receipt['job_id']}/retry", headers=origin_only))[0] == 403
    queued = saver.save("https://e.org/queued")
    assert code(saver.page.post(f"{PATH}/{queued['ingestion_id']}/cancel", headers=origin_only))[0] == 403
    assert job(saver, receipt["job_id"])["state"] == "failed"
    assert saver.status(queued["ingestion_id"])["status"] == "accepted"
