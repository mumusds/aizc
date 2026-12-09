"""refreshResource's content target (ADR-052, ADR-063), against the live database and a local site the test controls:
an article whose fetch was blocked, or failed for good, has its latest fetch job queued again within retryJob's bound
(ADR-040); getIngestion shows its item processing at once, and the worker ends it as the first time (ADR-050). An
article whose page was kept but could not be read has its latest extract job queued again within the same bound, and is
ready once it is read. Anything else is 409 invalid_state, with nothing changed."""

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
    record_of,
    resource_of,
    run,
    saver,
    site,
    sites,
    unlisted,
)
from test_ingestions_api import Saver

from app import extracting, jobs, pipeline, worker
from app.api.jobs import ATTEMPTS_MAX
from app.config import AppConfig
from app.content import sandbox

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


# ---------------------------------------------------------------- read again (ADR-063)


def due_now(saver: Saver) -> None:
    """The workspace's extract jobs waiting to be tried again made due (as test_extract_job.due_now: that module imports
    this one, so this one does not import it)."""
    with saver.db.admin() as su:
        su.execute(
            "UPDATE jobs SET next_run_at = now() WHERE workspace_id = %s AND type = 'extract' AND state = 'retry_wait'",
            (saver.account.workspace_id,),
        )


def extract_job(saver: Saver) -> tuple[Any, ...]:
    """The workspace's one extract job: id, state, attempt, max_attempts, error code, lease token, whether it is due."""
    (row,) = saver.rows(
        """SELECT id, state, attempt, max_attempts, error_code, lease_token, next_run_at <= clock_timestamp()
           FROM jobs WHERE workspace_id = %s AND type = 'extract'""",
        saver.account.workspace_id,
    )
    return row


def out_of_time(saver: Saver, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, times: int = 3) -> None:
    """The extract jobs run `times` times with the parsing child out of time each time, then made due again."""
    with monkeypatch.context() as patched:
        patched.setattr(extracting, "WALL_S", 0.001)
        for _ in range(times):
            run()
            due_now(saver)


def unread(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, page: bytes = PAGE
) -> tuple[dict[str, Any], str, Any]:
    """A saved article whose page was kept and could not be read: its extract job failed for good (the parsing child
    out of time three times), the resource failed, the item succeeded."""
    site.routes["/a"] = reply(200, page, HTML)
    url = link(site, "/a")
    receipt = saver.save(url)
    out_of_time(saver, run, monkeypatch)
    assert extract_job(saver)[1:5] == ("failed", 3, 3, "PARSER_TIMEOUT")
    resource, state, original, *_ = resource_of(saver, url)
    assert (state, original is not None, item_of(saver, receipt)) == ("failed", True, ("completed", "succeeded", []))
    return receipt, url, resource


@pytest.mark.parametrize("target", ["metadata", "ai", "index"])
def test_another_target_is_invalid_state_for_an_article_to_read_again(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    """R3-F02: an article the content target reads again (its extraction failed for good) is 409 for another target,
    as one to fetch again is: its jobs and the resource as they were (the target is checked before either branch)."""
    _, _, resource = unread(saver, site, run, monkeypatch)
    jobs = "SELECT * FROM jobs WHERE workspace_id = %s ORDER BY id"
    row = "SELECT * FROM resources WHERE id = %s"
    before = (saver.rows(jobs, saver.account.workspace_id), saver.rows(row, resource))
    assert code(refresh(saver, resource, {"target": target})) == (409, "invalid_state")
    assert (saver.rows(jobs, saver.account.workspace_id), saver.rows(row, resource)) == before


def current_version(saver: Saver, resource: Any) -> Any:
    ((version,),) = saver.rows("SELECT current_version_id FROM resources WHERE id = %s", resource)
    return version


def test_an_article_that_could_not_be_read_is_read_again_and_made_ready(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    receipt, url, resource = unread(saver, site, run, monkeypatch)
    answered = refresh(saver, resource)
    job = extract_job(saver)
    assert answered.status_code == 202
    assert answered.json() == {"job_id": str(job[0]), "status_url": f"/api/v1/jobs/{job[0]}"}
    assert job[1:] == ("queued", 3, 6, None, None, True)
    assert resource_of(saver, url)[1] == "failed"  # until the job ends (ADR-063 point 3)
    run()
    assert extract_job(saver)[1:3] == ("succeeded", 4)
    assert resource_of(saver, url)[1] == "ready"
    assert current_version(saver, resource) is not None
    assert item_of(saver, receipt) == ("completed", "succeeded", [])


def test_an_extraction_runs_at_most_twelve_times_however_often_it_is_read_again(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, url, resource = unread(saver, site, run, monkeypatch)
    with saver.db.admin() as su:
        su.execute("UPDATE jobs SET attempt = 11, max_attempts = 11 WHERE id = %s", (extract_job(saver)[0],))
    assert refresh(saver, resource).status_code == 202
    assert extract_job(saver)[1:4] == ("queued", 11, ATTEMPTS_MAX)  # 11 + 3, cut to 12: one try left
    out_of_time(saver, run, monkeypatch, times=1)
    assert extract_job(saver)[1:5] == ("failed", ATTEMPTS_MAX, ATTEMPTS_MAX, "PARSER_TIMEOUT")
    assert code(refresh(saver, resource)) == (409, "invalid_state")
    assert extract_job(saver)[1:4] == ("failed", ATTEMPTS_MAX, ATTEMPTS_MAX)
    assert resource_of(saver, url)[1] == "failed"


def a_version(saver: Saver, resource: Any) -> None:
    """A version made current meanwhile (a user's, say): the resource has its body (a document as any version's, with
    no image left to archive: ADR-071)."""
    source = {"kind": "manual", "url": None, "captured_at": "2026-12-09T00:00:00Z"}
    document = {"schema_version": "1.0", "title": "正文", "language": "zh", "source": source, "blocks": []}
    with saver.db.admin() as su:
        made = su.execute(
            """INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                           parser_version, pipeline_version, status, author_kind)
               SELECT workspace_id, id, %s::jsonb, repeat('c', 64), repeat('c', 64), 'edit/1', 'user/1',
                      'validated', 'user'
               FROM resources WHERE id = %s RETURNING id""",
            (json.dumps(document), resource),
        ).fetchone()
        assert made is not None
        su.execute("UPDATE resources SET current_version_id = %s WHERE id = %s", (made[0], resource))


def extract_state(state: str) -> Callable[[Saver, Any], None]:
    def change(saver: Saver, _resource: Any) -> None:
        held = state == "running"  # a running job holds a lease (the table's CHECK)
        with saver.db.admin() as su:
            su.execute(
                "UPDATE jobs SET state = %s,"
                " lease_token = CASE WHEN %s THEN gen_random_uuid() END,"
                " lease_expires_at = CASE WHEN %s THEN now() + interval '1 minute' END WHERE id = %s",
                (state, held, held, extract_job(saver)[0]),
            )

    change.__name__ = f"extract_{state}"
    return change


def deleted_only(saver: Saver, resource: Any) -> None:
    """Its library state deleted, no time of deletion recorded: either one keeps it from being read again."""
    with saver.db.admin() as su:
        su.execute("UPDATE resources SET library_state = 'deleted' WHERE id = %s", (resource,))


def dated_only(saver: Saver, resource: Any) -> None:
    """A time of deletion recorded, its library state not deleted."""
    with saver.db.admin() as su:
        su.execute("UPDATE resources SET deleted_at = now() WHERE id = %s", (resource,))


def no_extract_job(saver: Saver, _resource: Any) -> None:
    """Its row cleared after its retention (docs/16)."""
    with saver.db.admin() as su:
        su.execute("DELETE FROM jobs WHERE id = %s", (extract_job(saver)[0],))


def a_later_extract_job(saver: Saver, _resource: Any) -> None:
    """A later extract job of the resource's, one that succeeded: the latest is the one that counts."""
    later = uuid.uuid4()
    with saver.db.admin() as su:
        su.execute(
            """INSERT INTO jobs(id, workspace_id, type, payload, dedupe_key, state, attempt, created_at)
               SELECT %s, workspace_id, 'extract', payload, %s, 'succeeded', 1, created_at + interval '1 second'
               FROM jobs WHERE id = %s""",
            (later, f"extract:later:{later}", extract_job(saver)[0]),
        )


@pytest.mark.parametrize(
    "change",
    [
        trash,
        deleted_only,
        dated_only,
        no_article,
        a_version,
        *(extract_state(state) for state in ("queued", "retry_wait", "running", "blocked", "succeeded", "cancelled")),
        no_extract_job,
        a_later_extract_job,
    ],
    ids=lambda change: change.__name__,
)
def test_an_article_with_nothing_to_read_again_is_invalid_state_and_left_as_it_is(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch,
    change: Callable[[Saver, Any], None],
) -> None:  # fmt: skip
    _, url, resource = unread(saver, site, run, monkeypatch)
    change(saver, resource)
    every_job = "SELECT id, state, attempt, max_attempts FROM jobs WHERE workspace_id = %s ORDER BY id"
    jobs_before, resource_before = saver.rows(every_job, saver.account.workspace_id), resource_of(saver, url)
    assert code(refresh(saver, resource)) == (409, "invalid_state")
    assert (saver.rows(every_job, saver.account.workspace_id), resource_of(saver, url)) == (
        jobs_before,
        resource_before,
    )


def test_a_failed_fetch_of_an_article_with_its_page_kept_is_not_fetched_again(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its original there, a later fetch job of its failed (R2-F02: made later than its extract job): its extraction
    is what is done again, not a fetch; the fetch job is left as it is."""
    _, _, resource = unread(saver, site, run, monkeypatch)
    extract = extract_job(saver)[0]
    with saver.db.admin() as su:
        su.execute(
            """UPDATE jobs SET state = 'failed', error_code = 'fetch_failed',
                              created_at = (SELECT created_at FROM jobs WHERE id = %s) + interval '1 second'
               WHERE workspace_id = %s AND type = 'fetch'""",
            (extract, saver.account.workspace_id),
        )
    fetches = "SELECT * FROM jobs WHERE workspace_id = %s AND type = 'fetch' ORDER BY id"  # every column (R3-F03)
    before = saver.rows(fetches, saver.account.workspace_id)
    ((later,),) = saver.rows(
        "SELECT f.created_at > e.created_at FROM jobs f, jobs e WHERE f.workspace_id = %s AND f.type = 'fetch'"
        " AND e.id = %s",
        saver.account.workspace_id,
        extract,
    )
    assert later
    answered = refresh(saver, resource)
    assert code(answered) == (202, "")
    assert answered.json()["job_id"] == str(extract)
    assert extract_job(saver)[1:4] == ("queued", 3, 6)
    assert saver.rows(fetches, saver.account.workspace_id) == before


SHORT = "<html><head><title>短页</title></head><body><p>短</p></body></html>".encode()  # too little body (ADR-060)


def extract_job_of(saver: Saver, resource: Any) -> tuple[Any, ...]:
    """The resource's one extract job: id, state, attempt, max_attempts, error code, lease token, whether it is due."""
    (row,) = saver.rows(
        """SELECT id, state, attempt, max_attempts, error_code, lease_token, next_run_at <= clock_timestamp()
           FROM jobs WHERE workspace_id = %s AND type = 'extract' AND payload->>'resource_id' = %s""",
        saver.account.workspace_id,
        str(resource),
    )
    return row


def structure_jobs_of(saver: Saver, resource: Any) -> list[tuple[Any, ...]]:
    """The states of the resource's structure jobs (ADR-062)."""
    return saver.rows(
        "SELECT state FROM jobs WHERE workspace_id = %s AND type = 'structure' AND payload->>'resource_id' = %s",
        saver.account.workspace_id,
        str(resource),
    )


def test_an_article_put_in_the_trash_while_its_refresh_waits_for_its_job_is_not_read_again(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1-F01: a cancel of a save in progress by a caller that may delete (ADR-040) holds every job of the save
    (LOCK_JOBS, FOR UPDATE), the failed extract job of an article it made among them, then puts what the save made in
    the trash (TRASH) and commits. A refresh of that article that read it before, not in the trash, and waited for the
    job's row finds it in the trash once it has the row: 409, the job left failed, nothing read (the worker reads an
    article in the trash: extracting.wanted, ADR-058). The cancel's steps are taken here by a transaction of the
    test's, as the cancel takes them: the job's row first; once the refresh waits for it, the resource's row, which the
    refresh does not hold (R2-F01: NOWAIT), put in the trash; then the commit."""
    _, url, resource = unread(saver, site, run, monkeypatch)
    with saver.db.admin() as cancelling:
        cancelling.autocommit = False
        cancelling.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (extract_job(saver)[0],))
        (asked,) = held(saver, cancelling, [lambda: refresh(saver, resource)])
        cancelling.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE NOWAIT", (resource,))
        cancelling.execute(
            """UPDATE resources SET library_state = 'deleted', deleted_at = clock_timestamp(), revision = revision + 1
               WHERE id = %s""",
            (resource,),
        )
        cancelling.commit()
    answered = code(asked.finish())
    run()
    assert (answered, extract_job(saver)[1:5], current_version(saver, resource)) == (
        (409, "invalid_state"),
        ("failed", 3, 3, "PARSER_TIMEOUT"),
        None,
    )
    assert resource_of(saver, url)[1] == "failed"


def done_or_waiting(saver: Saver, holder: Any, call: Callable[[], Any]) -> Background:
    """The call, started in a thread of its own, once it is done or waits on a lock the holder's connection has."""
    holder_pid = int(holder.execute("SELECT pg_backend_pid()").fetchone()[0])
    asked = Background(call)
    deadline = time.monotonic() + 10
    while asked.is_alive() and not any(holder_pid in blockers(saver, pid) for pid in waiting(saver)):
        assert time.monotonic() < deadline, "neither done nor waiting"
        time.sleep(0.05)
    return asked


def test_a_refresh_reading_an_article_again_waits_for_no_one_holding_its_resource(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2-F01: refreshResource reads the resource, before the job's row and again after it, with no lock (ADR-063 point
    1): a transaction that holds the resource's row (FOR UPDATE, as a cancel's MADE takes it) does not hold it up, and
    the job is queued again. Locking the resource there, a refresh that held it would wait for the job's row a cancel
    holds while the cancel waits for the resource: each for the other."""
    _, _, resource = unread(saver, site, run, monkeypatch)
    with saver.db.admin() as holding:
        holding.autocommit = False
        holding.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (resource,))
        asked = done_or_waiting(saver, holding, lambda: refresh(saver, resource))
        waited = asked.is_alive()
        holding.commit()
    assert (waited, code(asked.finish())) == (False, (202, ""))
    assert extract_job(saver)[1:4] == ("queued", 3, 6)


def test_an_article_of_a_save_cancelled_by_a_caller_that_may_only_save_is_read_again_with_no_structure_job(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1-F01: a cancel by a caller that may only save leaves what the save made (ADR-040), and the failed extract job
    of an article among it (CANCEL_JOBS ends only jobs not ended). The article is read again (ADR-063 point 1) and made
    ready with its version; its save cancelled, no structure job is queued for it (ADR-062, extracting.SAVER)."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    receipt = saver.save(f"{link(site, '/a')} {link(site, '/b')}")  # /b not found: its item needs action
    out_of_time(saver, run, monkeypatch)
    resource, gone = resource_of(saver, link(site, "/a"))[0], resource_of(saver, link(site, "/b"))[0]
    assert extract_job_of(saver, resource)[1:5] == ("failed", 3, 3, "PARSER_TIMEOUT")
    assert code(refresh(saver, gone)) == (202, "")  # its page fetched again: the save in progress again
    assert code(cancel(saver, str(receipt["ingestion_id"]), issue(saver, ["ingest:write"])[1])) == (200, "")
    assert extract_job_of(saver, resource)[1:5] == ("failed", 3, 3, "PARSER_TIMEOUT")
    assert code(refresh(saver, resource)) == (202, "")
    assert extract_job_of(saver, resource)[1:4] == ("queued", 3, 6)
    run()
    assert extract_job_of(saver, resource)[1:3] == ("succeeded", 4)
    assert (resource_of(saver, link(site, "/a"))[1], current_version(saver, resource) is not None) == ("ready", True)
    assert structure_jobs_of(saver, resource) == []


def test_an_article_read_again_stays_failed_while_its_job_runs_and_waits_to_be_tried_again(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R4-F01: until the job read again ends, the resource stays failed and the receipt as it was (ADR-063 point 3):
    while the job runs (read from another connection as the parsing child is started, each try: the job, the
    resource, and the receipt whole, R5-F01) and while it waits to be tried again after a fourth try out of time; the
    fifth reads it, and the resource is ready."""
    receipt, url, resource = unread(saver, site, run, monkeypatch)
    unread_receipt = saver.status(receipt["ingestion_id"])
    assert code(refresh(saver, resource)) == (202, "")
    seen: list[tuple[Any, ...]] = []
    child = sandbox.run

    def watched(*arguments: Any, **named: Any) -> Any:
        shown = saver.status(receipt["ingestion_id"])  # the job running, its child not started
        seen.append((extract_job(saver)[1], resource_of(saver, url)[1], shown))
        return child(*arguments, **named)

    monkeypatch.setattr(sandbox, "run", watched)
    with monkeypatch.context() as patched:
        patched.setattr(extracting, "WALL_S", 0.001)
        run()
    assert extract_job(saver)[1:5] == ("retry_wait", 4, 6, "PARSER_TIMEOUT")
    assert resource_of(saver, url)[1] == "failed"
    assert saver.status(receipt["ingestion_id"]) == unread_receipt
    due_now(saver)
    run()
    assert extract_job(saver)[1:3] == ("succeeded", 5)
    assert resource_of(saver, url)[1] == "ready"
    assert seen == [("running", "failed", unread_receipt), ("running", "failed", unread_receipt)]


def test_the_input_as_written_is_kept_when_its_page_is_not_read_and_when_it_is_read_again(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, config: AppConfig
) -> None:
    """R4-F02: T007's acceptance (when parsing fails the user's input is still there, and can be tried again): a link
    in text over lines with spaces around it, a note over two lines and a tag in the hints. The request as stored
    (ingestions.raw_payload) is as it was before any job ran, and the resource's source keeps the text as written
    (resource_sources.raw_input): after the extraction failed for good, while it is queued again, and once it is read;
    the resource's original is the same one throughout, its row as it was (available) and storage reading it the same
    (R5-F02)."""
    site.routes["/a"] = reply(200, PAGE, HTML)
    url = link(site, "/a")
    written = f"  先存着：\n{url}\n\n  回头再看  \n"
    hints = {"note": "两行的\n备注", "tags": ["稍后读"]}
    receipt = saver.save(written, hints=hints)
    ingestion = receipt["ingestion_id"]
    ((asked,),) = saver.rows("SELECT raw_payload FROM ingestions WHERE id = %s", ingestion)
    assert (asked["input_text"], asked["hints"]) == (written, hints)

    def kept() -> tuple[Any, ...]:
        """The request as stored, the resource's sources, its original's reference and row, and the original read."""
        ((stored,),) = saver.rows("SELECT raw_payload FROM ingestions WHERE id = %s", ingestion)
        sources = saver.rows("SELECT * FROM resource_sources WHERE ingestion_id = %s ORDER BY id", ingestion)
        original = resource_of(saver, url)[2]
        row = saver.rows("SELECT * FROM artifacts WHERE id = %s", original)
        return stored, sources, original, row, record_of(saver, config, original)

    out_of_time(saver, run, monkeypatch)
    assert extract_job(saver)[1:5] == ("failed", 3, 3, "PARSER_TIMEOUT")
    resource, state, original, *_ = resource_of(saver, url)
    assert (state, original is not None) == ("failed", True)
    failed = kept()
    sources = saver.rows("SELECT resource_id, raw_input FROM resource_sources WHERE ingestion_id = %s", ingestion)
    assert (failed[0], sources) == (asked, [(resource, written)])
    assert saver.rows("SELECT state, deleted_at FROM artifacts WHERE id = %s", original) == [("available", None)]
    assert code(refresh(saver, resource)) == (202, "")
    assert kept() == failed
    run()
    assert resource_of(saver, url)[1] == "ready" and current_version(saver, resource) is not None
    assert kept() == failed


def test_a_short_page_read_again_after_its_item_ended_is_kept_as_an_article(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1-F02: a page with too little body is kept as a link only while its item is still processing (ADR-060 point
    2, extracting.LINKABLE). Read again after its extraction failed for good, its item ended (succeeded), it is given
    its version as an article is: still an article, ready, its version current, its structure job queued (its save not
    cancelled, ADR-062). The receipt, read whole (R2-F03, R3-F01): its item titled by the link before; while the job is
    queued, as it was; after, as it was but for the item's title, the page's (ADR-059)."""
    receipt, url, resource = unread(saver, site, run, monkeypatch, SHORT)
    unread_receipt = saver.status(receipt["ingestion_id"])
    (item,) = unread_receipt["items"]
    assert (unread_receipt["status"], item["status"], item["warnings"]) == ("completed", "succeeded", [])
    assert (item["resource_id"], item["resource_type"], item["title"]) == (str(resource), "article", url)
    assert code(refresh(saver, resource)) == (202, "")
    assert extract_job(saver)[1] == "queued"
    assert saver.status(receipt["ingestion_id"]) == unread_receipt  # queued: the receipt as it was, all of it
    run()
    read_receipt = {**unread_receipt, "items": [{**item, "title": "短页"}]}
    assert saver.status(receipt["ingestion_id"]) == read_receipt
    ((kind,),) = saver.rows("SELECT type FROM resources WHERE id = %s", resource)
    made = current_version(saver, resource) is not None
    assert (kind, resource_of(saver, url)[1], made) == ("article", "ready", True)
    assert structure_jobs_of(saver, resource) == [("queued",)]
    assert item_of(saver, receipt) == ("completed", "succeeded", [])


@pytest.mark.parametrize("tries", [3, 1])
def test_only_the_article_s_own_extract_job_is_read_again(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, tries: int
) -> None:
    """R1-F03: the extract job queued again is the latest of the article's own (ADR-063 point 1), not the workspace's:
    another article's, made later and read, is left as it is. A job that failed at its first try (as an original found
    corrupt fails it; set so here) has a round added to that one attempt."""
    _, _, resource = unread(saver, site, run, monkeypatch)
    mine = extract_job_of(saver, resource)
    if tries == 1:
        with saver.db.admin() as su:
            su.execute("UPDATE jobs SET attempt = 1, error_code = 'original_corrupt' WHERE id = %s", (mine[0],))
    site.routes["/b"] = reply(200, PAGE, HTML)
    saver.save(link(site, "/b"))
    run()
    other = resource_of(saver, link(site, "/b"))[0]
    theirs = """SELECT id, state, attempt, max_attempts, error_code, payload, next_run_at, updated_at FROM jobs
                WHERE workspace_id = %s AND type = 'extract' AND payload->>'resource_id' = %s"""
    before = saver.rows(theirs, saver.account.workspace_id, str(other))
    assert [row[1] for row in before] == ["succeeded"]
    answered = refresh(saver, resource)
    assert code(answered) == (202, "")
    assert answered.json()["job_id"] == str(mine[0])
    assert extract_job_of(saver, resource)[1:] == ("queued", tries, tries + 3, None, None, True)
    assert saver.rows(theirs, saver.account.workspace_id, str(other)) == before
