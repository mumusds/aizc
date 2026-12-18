"""refreshResource's content target (ADR-052), against the live database and a local site the test controls: an
article whose fetch was blocked, or failed for good, has its latest fetch job queued again within retryJob's bound
(ADR-040); getIngestion shows its item processing at once, and the worker ends it as the first time (ADR-050). Anything
else is 409 invalid_state, with nothing changed."""

import json
import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Account, LiveDatabase, browser, sign_in, writes
from fastapi import FastAPI
from jsonschema import Draft202012Validator, FormatChecker
from sqlalchemy import Engine
from test_cancel_retry_api import Background, blockers, cancel, end, issue, waiting
from test_fetch import Site, reply
from test_fetch_job import (
    HTML,
    ITEM_FREE,
    PAGE,
    alone,
    config,
    dns,
    engine,
    fail_three_times,
    fetch_count,
    fetch_job_id,
    fetch_jobs,
    link,
    reached,
    resource_of,
    run,
    saver,
    site,
    sites,
    unlisted,
)
from test_ingestions_api import Saver

from app import jobs, pipeline, worker
from app.api.jobs import ATTEMPTS_MAX

__all__ = ["alone", "config", "dns", "engine", "run", "saver", "site", "sites"]  # fixtures
PATH = "/api/v1/resources/{id}/refresh"
CONTENT = {"target": "content"}
MIB_2 = 2 * 1024 * 1024  # a JSON request's bound (docs/07)


def refresh(
    saver: Saver, resource: Any, body: Any = None, headers: dict[str, str] | None = None, *, valid: bool = True
) -> httpx.Response:
    """refreshResource at the contract's path, its request body checked against RefreshRequest (or found not to
    match it, when `valid` is False), its answer always."""
    sent = CONTENT if body is None else body
    _, _, op = saver.contract.operations["refreshResource"]
    schema = op["requestBody"]["content"]["application/json"]["schema"]
    checker = Draft202012Validator(
        {"$ref": "urn:techvault:openapi" + schema["$ref"]},
        registry=saver.contract.registry,
        format_checker=FormatChecker(),
    )
    assert checker.is_valid(sent) == valid, sent
    response = saver.page.post(
        PATH.replace("{id}", str(resource)),
        content=json.dumps(sent),
        headers=(writes(saver.csrf) if headers is None else headers) | {"Content-Type": "application/json"},
    )
    saver.contract.check("refreshResource", response)
    return response


def blocked(saver: Saver, site: Site, run: Callable[..., None], path: str = "/a") -> tuple[dict[str, Any], str, Any]:
    """A saved article whose page was not found: its fetch job blocked (http_404), its item needing action."""
    url = link(site, path)
    receipt = saver.save(url)
    run()
    assert fetch_jobs(saver)[0][:3] == ("blocked", 1, "http_404")
    return receipt, url, resource_of(saver, url)[0]


def job_row(saver: Saver) -> tuple[Any, ...]:
    """The workspace's one fetch job: state, attempt, max_attempts, error code, lease token, whether it is due."""
    (row,) = saver.rows(
        """SELECT state, attempt, max_attempts, error_code, lease_token, next_run_at <= clock_timestamp()
           FROM jobs WHERE workspace_id = %s AND type = 'fetch'""",
        saver.account.workspace_id,
    )
    return row


def code(response: httpx.Response) -> tuple[int, str]:
    """The status, and the error's code when it is an error ("" for a success)."""
    return response.status_code, response.json()["error"]["code"] if response.status_code >= 400 else ""


def item_of(saver: Saver, receipt: dict[str, Any]) -> tuple[str, str, list[str]]:
    status = saver.status(receipt["ingestion_id"])
    (item,) = status["items"]
    return status["status"], item["status"], item["warnings"]


# ---------------------------------------------------------------- fetched again


def test_a_blocked_article_is_fetched_again_shown_at_once_and_kept_once_its_page_is_there(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    receipt, url, resource = blocked(saver, site, run)
    site.routes["/a"] = reply(200, PAGE, HTML)  # the page is there now
    response = refresh(saver, resource)
    assert response.status_code == 202
    job = fetch_job_id(saver)
    assert response.json() == {"job_id": str(job), "status_url": f"/api/v1/jobs/{job}"}
    # queued, due now, one round more on top of the attempt it made, its error and lease gone
    assert job_row(saver) == ("queued", 1, 4, None, None, True)
    assert item_of(saver, receipt) == ("processing", "processing", [])  # before the worker takes it
    assert resource_of(saver, url)[1:3] == ("needs_action", None)  # the rows wait for the worker
    run()
    assert item_of(saver, receipt) == ("completed", "succeeded", [])
    _, processing, artifact, _, _ = resource_of(saver, url)
    assert processing == "ready" and artifact is not None  # its body version made from it after (ADR-058)
    assert fetch_jobs(saver)[0][:3] == ("succeeded", 2, None)
    assert fetch_count(saver) == 2  # each attempt counted


def test_a_fetch_that_failed_for_good_is_fetched_again(
    saver: Saver, site: Site, engine: Engine, config: Any, run: Callable[..., None]
) -> None:
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    run(fetches=0)
    fail_three_times(saver, engine, config)  # no object store: each write-back raised
    assert job_row(saver)[:4] == ("failed", 3, 3, "handler_error")
    assert refresh(saver, resource_of(saver, url)[0]).status_code == 202
    assert job_row(saver) == ("queued", 3, 6, None, None, True)
    assert item_of(saver, receipt) == ("processing", "processing", [])
    run()
    assert item_of(saver, receipt) == ("completed", "succeeded", [])
    assert resource_of(saver, url)[2] is not None


def test_a_page_still_not_there_blocks_the_job_again(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    receipt, url, resource = blocked(saver, site, run)
    assert refresh(saver, resource).status_code == 202
    run()
    assert fetch_jobs(saver)[0][:3] == ("blocked", 2, "http_404")
    assert item_of(saver, receipt) == ("partial", "needs_action", ["FETCH_BLOCKED"])
    assert resource_of(saver, url)[1:3] == ("needs_action", None)
    assert refresh(saver, resource).status_code == 202  # and again, while attempts are left
    assert job_row(saver)[:3] == ("queued", 2, 5)


def test_an_address_the_fetcher_refuses_is_refused_again_without_a_request(
    saver: Saver, site: Site, run: Callable[..., None], sites: Callable[..., Site], dns: dict[str, list[list[str]]]
) -> None:
    other = unlisted(sites, dns, site)
    url = other.url("/a", host="elsewhere.test")
    receipt = saver.save(url)
    run()
    assert job_row(saver)[:4] == ("blocked", 1, 3, "address_not_allowed")
    assert refresh(saver, resource_of(saver, url)[0]).status_code == 202
    assert item_of(saver, receipt) == ("processing", "processing", [])
    run()
    assert job_row(saver)[:4] == ("blocked", 2, 4, "address_not_allowed")
    assert item_of(saver, receipt) == ("partial", "needs_action", ["FETCH_BLOCKED"])
    assert other.requests == [] and site.requests == []
    assert reached(other)  # its listener would have shown a request


def test_a_job_runs_at_most_twelve_times_however_often_it_is_fetched_again(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    receipt, _, resource = blocked(saver, site, run)
    with saver.db.admin() as su:
        su.execute("UPDATE jobs SET attempt = 11, max_attempts = 11 WHERE id = %s", (fetch_job_id(saver),))
    assert refresh(saver, resource).status_code == 202
    assert job_row(saver)[:3] == ("queued", 11, ATTEMPTS_MAX)  # 11 + 3, cut to 12: one try left
    run()
    assert job_row(saver)[:4] == ("blocked", ATTEMPTS_MAX, ATTEMPTS_MAX, "http_404")
    assert code(refresh(saver, resource)) == (409, "invalid_state")
    assert job_row(saver)[:3] == ("blocked", ATTEMPTS_MAX, ATTEMPTS_MAX)
    assert item_of(saver, receipt) == ("partial", "needs_action", ["FETCH_BLOCKED"])


def test_the_save_fetched_again_can_be_cancelled_before_the_worker_takes_it(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    receipt, _, resource = blocked(saver, site, run)
    assert refresh(saver, resource).status_code == 202
    sent = len(site.requests)
    assert cancel(saver, receipt["ingestion_id"]).status_code == 200  # in progress, as getIngestion shows it
    run()
    assert len(site.requests) == sent
    assert item_of(saver, receipt)[:2] == ("cancelled", "cancelled")
    assert fetch_jobs(saver)[0][0] == "cancelled"


# ---------------------------------------------------------------- nothing to fetch again


def trash(saver: Saver, resource: Any) -> None:
    with saver.db.admin() as su:
        su.execute("UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", (resource,))


def no_article(saver: Saver, resource: Any) -> None:
    with saver.db.admin() as su:
        su.execute("UPDATE resources SET type = 'website', subtype = 'bookmark' WHERE id = %s", (resource,))


def an_original(saver: Saver, resource: Any) -> None:
    with saver.db.admin() as su:
        made = su.execute(
            """INSERT INTO artifacts(workspace_id, object_key, sha256, size_bytes, media_type, state)
               SELECT workspace_id, workspace_id || '/ab/' || repeat('ab', 32), repeat('ab', 32), 1, 'text/html',
                      'available'
               FROM resources WHERE id = %s RETURNING id""",
            (resource,),
        ).fetchone()
        assert made is not None
        su.execute("UPDATE resources SET source_artifact_id = %s WHERE id = %s", (made[0], resource))


def job_state(state: str) -> Callable[[Saver, Any], None]:
    def change(saver: Saver, _resource: Any) -> None:
        held = state == "running"  # a running job holds a lease (the table's CHECK)
        with saver.db.admin() as su:
            su.execute(
                "UPDATE jobs SET state = %s,"
                " lease_token = CASE WHEN %s THEN gen_random_uuid() END,"
                " lease_expires_at = CASE WHEN %s THEN now() + interval '1 minute' END WHERE id = %s",
                (state, held, held, fetch_job_id(saver)),
            )

    change.__name__ = f"job_{state}"
    return change


def no_job(saver: Saver, _resource: Any) -> None:
    """Its row cleared after its retention (docs/16)."""
    with saver.db.admin() as su:
        su.execute("DELETE FROM jobs WHERE id = %s", (fetch_job_id(saver),))


def a_later_job(saver: Saver, resource: Any) -> None:
    """A later fetch job of the resource's, one that succeeded: the latest is the one that counts."""
    later = uuid.uuid4()
    with saver.db.admin() as su:
        su.execute(
            """INSERT INTO jobs(id, workspace_id, type, payload, dedupe_key, state, attempt, created_at)
               SELECT %s, workspace_id, 'fetch', payload, %s, 'succeeded', 1, created_at + interval '1 second'
               FROM jobs WHERE id = %s""",
            (later, f"fetch:later:{later}", fetch_job_id(saver)),
        )


def a_later_job_of_another_type(saver: Saver, resource: Any) -> None:
    """A later job of another stage whose payload names the resource too, failed: only a fetch job is fetched again."""
    later = uuid.uuid4()
    with saver.db.admin() as su:
        su.execute(
            """INSERT INTO jobs(id, workspace_id, type, payload, dedupe_key, state, attempt, created_at)
               SELECT %s, workspace_id, 'usage_rollup', jsonb_build_object('resource_id', %s::text), %s, 'failed', 1,
                      created_at + interval '1 second'
               FROM jobs WHERE id = %s""",
            (later, str(resource), f"usage_rollup:{later}", fetch_job_id(saver)),
        )


def test_only_the_resource_s_fetch_job_is_queued_again(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    _, _, resource = blocked(saver, site, run)
    a_later_job_of_another_type(saver, resource)
    assert refresh(saver, resource).status_code == 202
    assert job_row(saver)[:3] == ("queued", 1, 4)
    assert saver.rows(
        "SELECT state, max_attempts FROM jobs WHERE workspace_id = %s AND type = 'usage_rollup'",
        saver.account.workspace_id,
    ) == [("failed", 3)]


def fetch_rows(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's fetch jobs, oldest first: the resource each is for, its id, state, attempt, max_attempts and
    error code."""
    return saver.rows(
        """SELECT payload->>'resource_id', id, state, attempt, max_attempts, error_code FROM jobs
           WHERE workspace_id = %s AND type = 'fetch' ORDER BY created_at, id""",
        saver.account.workspace_id,
    )


def test_of_two_blocked_articles_only_the_one_asked_for_is_fetched_again(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """Two articles of the workspace, saved one after the other, both blocked: the earlier one fetched again is its
    own job queued again; the later one's job stays as it was."""
    _, _, first = blocked(saver, site, run, "/a")
    _, _, second = blocked(saver, site, run, "/b")
    (a, a_job, *_), later = fetch_rows(saver)
    assert (a, later[0]) == (str(first), str(second))
    answered = refresh(saver, first)
    assert (answered.status_code, answered.json()["job_id"]) == (202, str(a_job))
    assert fetch_rows(saver) == [(a, a_job, "queued", 1, 4, None), later]
    assert later[2:] == ("blocked", 1, 3, "http_404")


def one_failed_of_two(saver: Saver, site: Site, engine: Engine, run: Callable[..., None]) -> tuple[str, Any, Any]:
    """A save of two articles, /a's fetch failed for good, /b's still to come (put off): the save, /a's resource and its
    job. Each job is told by the resource it is for, not by when it was made (one transaction made both)."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    site.routes["/b"] = reply(200, PAGE, HTML)
    ingestion = str(saver.save(f"{link(site, '/a')} {link(site, '/b')}")["ingestion_id"])
    run(fetches=0)
    first, second = (resource_of(saver, link(site, path))[0] for path in ("/a", "/b"))
    job_of = {row[0]: row[1] for row in fetch_rows(saver)}
    put_off = "UPDATE jobs SET next_run_at = now() + interval '1 hour' WHERE id = %s RETURNING id"
    saver.rows(put_off, job_of[str(second)])
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.FETCH])
    assert claimed is not None and claimed.id == job_of[str(first)]
    jobs.fail(engine, claimed, worker.HANDLER_ERROR, retryable=False)
    return ingestion, first, claimed.id


def test_an_article_of_a_cancelled_save_is_invalid_state_and_its_job_left_as_the_cancel_left_it(
    saver: Saver, site: Site, engine: Engine, run: Callable[..., None]
) -> None:
    """Two articles: the first's fetch failed for good, the second's still to come; the save cancelled by a token
    without resource:delete, which keeps both resources and the first's failed job (ADR-040). Fetching the first again
    is 409: its save is over (the worker would end the job at once, sending nothing, and show it succeeded)."""
    ingestion, resource, job = one_failed_of_two(saver, site, engine, run)
    assert cancel(saver, ingestion, issue(saver, ["ingest:write"])[1]).status_code == 200
    before = fetch_rows(saver)
    assert [row[2] for row in before if row[1] == job] == ["failed"]
    assert resource_of(saver, link(site, "/a"))[4] is None  # kept, not in the trash
    assert code(refresh(saver, resource)) == (409, "invalid_state")
    assert fetch_rows(saver) == before
    run()
    assert site.requests == []


@pytest.mark.parametrize("by", ["a token with ingest:write alone", "the browser session"])
def test_a_cancel_committed_while_a_refresh_waited_for_the_job_s_row_is_seen(
    saver: Saver, site: Site, engine: Engine, run: Callable[..., None], by: str
) -> None:
    """The cancel takes its save's jobs' rows (in their ids' order) and the refresh waits for the failed one; the cancel
    commits, keeping that job failed; the refresh then reads the save's state after the row's lock (ADR-052 point 2),
    finds it cancelled and changes nothing. One read before the lock would find the save still going and queue the
    job again. The session's cancel has resource:delete: after the jobs it locks the resources the save made, which
    the refresh read with no lock (one that locked the resource while it waited for the job would wait on the cancel
    as the cancel waits on it)."""
    ingestion, resource, job = one_failed_of_two(saver, site, engine, run)
    token = issue(saver, ["ingest:write"])[1] if by.startswith("a token") else None
    with saver.db.admin() as holder:
        holder.autocommit = False
        # the save's last job in the cancel's order: the cancel waits there, every other row of its save taken
        holder.execute(
            "SELECT id FROM jobs WHERE ingestion_id = %s ORDER BY id DESC LIMIT 1 FOR UPDATE", (uuid.UUID(ingestion),)
        )
        (cancelling,) = held(saver, holder, [lambda: cancel(saver, ingestion, token)])
        (holder_pid,) = holder.execute("SELECT pg_backend_pid()").fetchone() or (0,)
        refreshing = Background(lambda: refresh(saver, resource))
        deadline = time.monotonic() + 10
        while behind(saver, holder_pid) < 2:  # the refresh waits too: on the cancel, or behind it for the same row
            assert time.monotonic() < deadline, "the refresh never waited"
            time.sleep(0.05)
        holder.commit()
    assert cancelling.finish().status_code == 200
    assert code(refreshing.finish()) == (409, "invalid_state")
    assert [row[2:] for row in fetch_rows(saver) if row[1] == job] == [("failed", 1, 3, worker.HANDLER_ERROR)]
    assert (resource_of(saver, link(site, "/a"))[4] is None) == (token is not None)  # the session's put it in the trash
    run()
    assert site.requests == []


def test_a_refresh_reads_its_save_s_state_without_waiting_for_a_cancel_that_holds_the_save(
    saver: Saver, site: Site, engine: Engine, run: Callable[..., None]
) -> None:
    """A cancel takes its save's row first, then its jobs' rows. The refresh takes the job's row, then reads its save's
    state with no lock (ADR-052 point 2): it does not wait for the cancel that holds the save, which would then wait
    for the job's row the refresh holds, the two waiting on each other; it finds the save still going and queues the
    job, which the cancel then ends."""
    ingestion, resource, job = one_failed_of_two(saver, site, engine, run)
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT state FROM ingestions WHERE id = %s FOR UPDATE", (uuid.UUID(ingestion),))  # LOCK_SAVE
        (holder_pid,) = holder.execute("SELECT pg_backend_pid()").fetchone() or (0,)
        refreshing = Background(lambda: refresh(saver, resource))
        deadline = time.monotonic() + 10
        while refreshing.is_alive() and behind(saver, holder_pid) == 0:
            assert time.monotonic() < deadline, "the refresh neither ended nor waited"
            time.sleep(0.05)
        waited = behind(saver, holder_pid)
        holder.commit()
    assert waited == 0, "the refresh waited for the save's row"
    assert refreshing.finish().status_code == 202
    assert [row[2:5] for row in fetch_rows(saver) if row[1] == job] == [("queued", 1, 4)]
    assert cancel(saver, ingestion).status_code == 200
    assert [row[2] for row in fetch_rows(saver) if row[1] == job] == ["cancelled"]


@pytest.mark.parametrize(
    "change",
    [
        trash,
        no_article,
        an_original,
        *(job_state(state) for state in ("queued", "retry_wait", "running", "succeeded", "cancelled")),
        a_later_job,
    ],
    ids=lambda change: change.__name__,
)
def test_an_article_with_nothing_to_fetch_again_is_invalid_state_and_left_as_it_is(
    saver: Saver, site: Site, run: Callable[..., None], change: Callable[[Saver, Any], None]
) -> None:
    _, url, resource = blocked(saver, site, run)
    change(saver, resource)
    jobs_before, resource_before = fetch_jobs(saver), resource_of(saver, url)
    assert code(refresh(saver, resource)) == (409, "invalid_state")
    assert (fetch_jobs(saver), resource_of(saver, url)) == (jobs_before, resource_before)


def test_an_article_whose_job_is_gone_is_invalid_state(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    receipt, _, resource = blocked(saver, site, run)
    no_job(saver, resource)
    assert code(refresh(saver, resource)) == (409, "invalid_state")
    assert fetch_jobs(saver) == []
    assert item_of(saver, receipt) == ("partial", "needs_action", ["FETCH_BLOCKED"])


@pytest.mark.parametrize("text", ["一条笔记，没有链接", "https://github.com/acme/tool", "https://e.org/x 只要链接"])
def test_a_resource_that_was_never_fetched_is_invalid_state(saver: Saver, run: Callable[..., None], text: str) -> None:
    """A note, a repository, and a link saved as its link only (fetch_content false): no fetch job of their own."""
    receipt = saver.save(text, options={"fetch_content": False}) if "只要链接" in text else saver.save(text)
    run()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert item["status"] == "succeeded" and fetch_jobs(saver) == []
    assert code(refresh(saver, item["resource_id"])) == (409, "invalid_state")
    assert fetch_jobs(saver) == []


@pytest.mark.parametrize("target", ["metadata", "ai", "index"])
def test_another_target_is_invalid_state_for_now(
    saver: Saver, site: Site, run: Callable[..., None], target: str
) -> None:
    _, _, resource = blocked(saver, site, run)
    before = fetch_jobs(saver)
    assert code(refresh(saver, resource, {"target": target})) == (409, "invalid_state")
    assert fetch_jobs(saver) == before


# ---------------------------------------------------------------- who may, and what is refused


def test_another_workspace_s_resource_is_as_unknown_as_none_at_all(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    live_app: FastAPI,
    live_db: LiveDatabase,
    make_account: Callable[..., Account],
) -> None:
    _, _, resource = blocked(saver, site, run)
    other = make_account()
    page = browser(live_app)
    stranger = Saver(page, sign_in(page, other), other, live_db, saver.contract)
    theirs = refresh(stranger, resource)
    unknown = refresh(stranger, uuid.uuid4())
    assert code(theirs) == code(unknown) == (404, "not_found")
    assert theirs.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert job_row(saver)[0] == "blocked"


@pytest.mark.parametrize(
    "body", [{}, {"target": "page"}, {"target": "content", "force": True}, {"target": None}, [], "content"]
)
def test_a_body_that_is_no_refresh_request_is_refused(
    saver: Saver, site: Site, run: Callable[..., None], body: Any
) -> None:
    _, _, resource = blocked(saver, site, run)
    assert code(refresh(saver, resource, body, valid=False))[0] == 422
    assert job_row(saver)[0] == "blocked"


def test_a_body_over_2_mib_is_refused_before_it_is_read(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    """docs/07: a JSON request is at most 2 MiB (request_text_max_bytes), counted in bytes before it is read as JSON
    (the middleware createIngestion's body goes through): one byte over is 413 payload_too_large, the job left as it
    is; the same request padded to the limit exactly is read. The limit is docs/07's, not the code's (a body sent in
    chunks: test_ingestions_api's test of the middleware, for this route too)."""
    _, _, resource = blocked(saver, site, run)
    request = json.dumps(CONTENT).encode()

    def sized(size: int) -> bytes:  # the request, white space after it to the size
        return request + b" " * (size - len(request))

    url, headers = PATH.replace("{id}", str(resource)), writes(saver.csrf) | {"Content-Type": "application/json"}
    over = saver.page.post(url, content=sized(MIB_2 + 1), headers=headers)
    saver.contract.check("refreshResource", over)
    assert code(over) == (413, "payload_too_large")
    assert job_row(saver)[0] == "blocked"
    within = saver.page.post(url, content=sized(MIB_2), headers=headers)
    saver.contract.check("refreshResource", within)
    assert within.status_code == 202 and job_row(saver)[0] == "queued"


def test_an_id_that_is_no_uuid_is_refused(saver: Saver) -> None:
    assert code(refresh(saver, "not-a-uuid"))[0] == 422


def test_a_token_needs_resource_write(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    _, _, resource = blocked(saver, site, run)
    _, reader = issue(saver, ["resource:read", "ingest:write", "jobs:read"])
    assert code(refresh(saver, resource, headers=reader)) == (403, "insufficient_scope")
    assert job_row(saver)[0] == "blocked"
    _, writer = issue(saver, ["resource:write"])
    assert refresh(saver, resource, headers=writer).status_code == 202


def test_no_credentials_is_unauthenticated(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI
) -> None:
    _, _, resource = blocked(saver, site, run)
    nobody = Saver(browser(live_app), "", saver.account, saver.db, saver.contract)
    assert code(refresh(nobody, resource, headers={}))[0] == 401
    assert job_row(saver)[0] == "blocked"


def behind(saver: Saver, holder_pid: int) -> int:
    """The backends waiting on the holder's lock, directly or behind another that waits on it (a row's second waiter
    waits on the first one's place in the queue)."""
    stuck, pids = {holder_pid}, waiting(saver)
    while more := {pid for pid in pids if pid not in stuck and set(blockers(saver, pid)) & stuck}:
        stuck |= more
    return len(stuck) - 1


def held(saver: Saver, holder: Any, calls: list[Callable[[], Any]]) -> list[Background]:
    """The calls, each in a thread of its own, once every one of them waits on a lock the holder's connection has."""
    holder_pid = int(holder.execute("SELECT pg_backend_pid()").fetchone()[0])
    asked = [Background(call) for call in calls]
    deadline = time.monotonic() + 10
    while behind(saver, holder_pid) < len(asked):
        assert time.monotonic() < deadline, "the requests never waited"
        time.sleep(0.05)
    return asked


def test_two_refreshes_at_once_queue_the_job_once(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI
) -> None:
    """Two sessions of the user's both wait on the job's row; the first to take it queues the job, the second then
    finds it queued."""
    _, _, resource = blocked(saver, site, run)
    page = browser(live_app)
    other = Saver(page, sign_in(page, saver.account), saver.account, saver.db, saver.contract)
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (fetch_job_id(saver),))
        asked = held(saver, holder, [lambda: refresh(saver, resource), lambda: refresh(other, resource)])
        holder.commit()
    assert sorted(code(call.finish()) for call in asked) == [(202, ""), (409, "invalid_state")]
    assert job_row(saver)[:3] == ("queued", 1, 4)  # one round added, not two


@pytest.mark.parametrize("via", ["session", "token"])
@pytest.mark.parametrize("job", ["blocked", "cancelled"])
def test_a_credential_ended_while_its_request_waited_for_the_job_s_row_changes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], via: str, job: str
) -> None:
    """The credential is looked at again once the job's row is had, before anything found under it is answered: 401,
    even when the job changed meanwhile so that it would be 409 (ADR-052 point 3)."""
    _, _, resource = blocked(saver, site, run)
    headers = issue(saver, ["resource:write"])[1] if via == "token" else None
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (fetch_job_id(saver),))
        (asked,) = held(saver, holder, [lambda: refresh(saver, resource, headers=headers)])
        end(saver, via)
        holder.execute("UPDATE jobs SET state = %s WHERE id = %s", (job, fetch_job_id(saver)))
        holder.commit()
    assert code(asked.finish()) == (401, "unauthenticated")
    assert job_row(saver)[:4] == (job, 1, 3, "http_404")


def test_a_cancel_of_an_item_fetched_again_waits_for_a_request_carrying_its_resource(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """R7-F02, ADR-060 point 7: a page not found (its item needing action) is fetched again (refreshResource): until
    the worker takes its job the item is shown processing (fetching_now), the article's policy still the stricter of
    an article's and a website's, and a cancel ends the item. A request carrying the resource is written meanwhile (its
    row held FOR SHARE, egress.RESOURCES_FOR_SHARE): a cancel by a caller that may only save takes the resource's row
    first (api.ingestions.ENDING: an item needing action is among those it ends), so it waits, the item's row not yet
    taken; once the request is written, the item is cancelled and the resource left as it is."""
    receipt, url, resource = blocked(saver, site, run)
    assert code(refresh(saver, resource)) == (202, "")
    headers = issue(saver, ["ingest:write"])[1]
    ingestion = str(receipt["ingestion_id"])
    items = "SELECT state FROM ingestion_items WHERE ingestion_id = %s"
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT id FROM resources WHERE id = %s FOR SHARE", (resource,))
        (asked,) = held(saver, holder, [lambda: cancel(saver, ingestion, headers)])
        assert len(holder.execute(ITEM_FREE, (ingestion,)).fetchall()) == 1, "the item was taken before its resource"
        assert saver.rows(items, ingestion) == [("needs_action",)]
    assert code(asked.finish()) == (200, "")
    assert saver.rows(items, ingestion) == [("cancelled",)]
    assert resource_of(saver, url)[3:] == ("saved", None)
