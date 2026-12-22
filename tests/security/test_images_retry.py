"""refreshResource's content target for images not fetched (T006 slice 10, ADR-071), against the live database and a
local site the test controls: a resource whose current version has images still missing, with their addresses, not a
generated article, has an images job queued after its latest, none of its own and no structure job under way, of the
save its latest was of, or its structure job's (cancelled with it); once run, the images now there are archived.
Anything else is 409 invalid_state, with no job queued."""

import dataclasses
import itertools
import json
import threading
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from conftest import Contract, LiveDatabase, browser, sign_in
from fastapi import FastAPI
from sqlalchemy import Engine, event
from test_cancel_retry_api import Background, cancel, end, issue, waiting
from test_content_api import as_a_browser_sees_it
from test_extract_job import FILLER, admin, resource, versions
from test_fetch import Site, reply
from test_fetch_job import HTML, admin_job, alone, config, dns, engine, link, saver, site, sites
from test_images_job import JPEG, PNG, TEXT, current, images, images_jobs, requested, run, save_of, saved
from test_ingestions_api import Saver
from test_refresh_api import behind, code, done_or_waiting, held, refresh
from test_structure_job import structure_jobs

from app import imaging, jobs, pipeline, worker
from app.api import resources

__all__ = ["alone", "config", "dns", "engine", "run", "saver", "site", "sites"]  # fixtures


def with_one_missing(saver: Saver, site: Site, run: Callable[..., None]) -> tuple[str, Any]:
    """An article whose first image was not there when its images job ran, and whose second was archived: its link
    and id."""
    site.routes["/q.png"] = reply(200, JPEG, TEXT)
    url = saved(saver, site, run, "/p.png", "/q.png")
    run()
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["missing", "archived"]
    return url, resource(saver, url)[0]


def as_a_browser(saver: Saver) -> Saver:
    """The saver's session on a page that gets a server error as its 500, as a browser does (not raised here): a retry
    that fails in the server fails the test's assertions on its answer."""
    return dataclasses.replace(saver, page=as_a_browser_sees_it(saver.page))


def jobs_of(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's images jobs, oldest first: id, state, payload, dedupe key."""
    return saver.rows(
        """SELECT id, state, payload, dedupe_key FROM jobs WHERE workspace_id = %s AND type = 'images'
           ORDER BY created_at""",
        saver.account.workspace_id,
    )


def other_session(saver: Saver, live_app: FastAPI, live_db: LiveDatabase, contract: Contract) -> tuple[Saver, Any]:
    """Another session of the same user, on a page that sees a server error as its 500: it and its session's id."""
    sessions = "SELECT id FROM sessions WHERE user_id = %s"
    before = {row[0] for row in saver.rows(sessions, saver.account.user_id)}
    page = browser(live_app)
    other = as_a_browser(Saver(page, sign_in(page, saver.account), saver.account, live_db, contract))
    (session,) = {row[0] for row in saver.rows(sessions, saver.account.user_id)} - before
    return other, session


def waits(saver: Saver, holder: Any, count: int) -> None:
    """Until `count` backends wait on the holder's lock, directly or behind one another."""
    holder_pid = int(holder.execute("SELECT pg_backend_pid()").fetchone()[0])
    deadline = time.monotonic() + 10
    while behind(saver, holder_pid) < count:
        assert time.monotonic() < deadline, "the requests never waited"
        time.sleep(0.05)


def test_a_retry_queues_an_images_job_after_the_latest_and_the_image_now_there_is_archived(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    url, made = with_one_missing(saver, site, run)
    ((first, *_),) = jobs_of(saver)
    version = resource(saver, url)[2]
    response = refresh(saver, made)
    assert response.status_code == 202
    ((_, *_), (job, state, payload, key)) = jobs_of(saver)
    assert response.json() == {"job_id": str(job), "status_url": f"/api/v1/jobs/{job}"}
    assert (state, payload) == ("queued", {"resource_id": str(made), "version_id": str(version)})
    assert key == f"images:{version}:images/1:after:{first}"
    assert images_jobs(saver)[1][3:] == (save_of(saver), None)  # of the save its latest images job was of
    site.routes["/p.png"] = reply(200, PNG, TEXT)  # the site has it now
    run()
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived", "archived"]
    assert requested(site) == ["/p.png", "/q.png", "/p.png"]  # the one archived is not fetched again
    assert resource(saver, url)[1] == "ready"


@pytest.mark.parametrize("state", ["queued", "running", "retry_wait"])
def test_a_retry_while_one_is_under_way_is_409_and_one_after_it_ended_queues_another(
    saver: Saver, site: Site, run: Callable[..., None], state: str
) -> None:
    _, made = with_one_missing(saver, site, run)
    assert refresh(saver, made).status_code == 202
    ((_, *_), (retried, *_)) = jobs_of(saver)
    admin(
        saver,
        """UPDATE jobs SET state = %s, lease_token = CASE WHEN %s THEN gen_random_uuid() END,
                          lease_expires_at = CASE WHEN %s THEN now() + interval '1 minute' END
           WHERE id = %s""",
        state, state == "running", state == "running", retried,
    )  # fmt: skip
    assert code(refresh(saver, made)) == (409, "invalid_state")
    assert len(jobs_of(saver)) == 2
    admin(saver, "UPDATE jobs SET state = 'queued', lease_token = NULL, lease_expires_at = NULL WHERE id = %s", retried)
    run()  # still not there
    assert [row[1] for row in jobs_of(saver)] == ["succeeded", "succeeded"]
    assert refresh(saver, made).status_code == 202
    *_, (_, state_now, _, key) = jobs_of(saver)
    assert (state_now, key.rsplit(":", 1)[1]) == ("queued", str(retried))


@pytest.mark.parametrize("state", ["queued", "running", "retry_wait"])
def test_a_retry_while_the_latest_images_job_is_under_way_is_409_and_does_not_wait_for_its_row(
    saver: Saver, site: Site, run: Callable[..., None], state: str
) -> None:
    """ADR-071 point 2: whether an images job is under way is read before the locks too. The latest one queued, running
    or waiting to be tried again, its row held (as a worker's claim, the job's end or an administrator's action holds
    it): the retry answers 409 at once, and does not wait to find it ended and queue another. The 409 alone does not
    tell it: once a retry has its turn, it answers 409 for a job still under way after another latest too
    (resources.AFTER_ANOTHER, review round 7 F01)."""
    _, made = with_one_missing(saver, site, run)
    ((first, *_),) = jobs_of(saver)
    admin(
        saver,
        """UPDATE jobs SET state = %s, lease_token = CASE WHEN %s THEN gen_random_uuid() END,
                          lease_expires_at = CASE WHEN %s THEN now() + interval '1 minute' END
           WHERE id = %s""",
        state, state == "running", state == "running", first,
    )  # fmt: skip
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (first,))
        asked = done_or_waiting(saver, holder, lambda: refresh(as_a_browser(saver), made))
        waited = asked.is_alive()
        holder.execute(
            "UPDATE jobs SET state = 'succeeded', lease_token = NULL, lease_expires_at = NULL WHERE id = %s", (first,)
        )
        holder.commit()
    assert (waited, code(asked.finish())) == (False, (409, "invalid_state"))
    assert len(jobs_of(saver)) == 1


@pytest.mark.parametrize("when", ["before", "while the retry waits"])
def test_a_retry_while_an_older_images_job_an_administrator_retried_is_under_way_is_409(
    saver: Saver, site: Site, run: Callable[..., None], when: str
) -> None:
    """ADR-071 point 1 (review round 1 F02): every images job of the resource, not only the latest. The first one
    failed for good, a retry queued and ran a second; an administrator retries the first: a retry then is 409, whether
    the administrator's committed before it, or while it waited for the first job's row (the retry holds them all)."""
    _, made = with_one_missing(saver, site, run)
    ((first, *_),) = jobs_of(saver)
    admin(saver, "UPDATE jobs SET state = 'failed', error_code = 'storage_unavailable' WHERE id = %s", first)
    assert refresh(saver, made).status_code == 202
    run()  # still not there
    assert [row[1] for row in jobs_of(saver)] == ["failed", "succeeded"]
    page = as_a_browser(saver)
    if when == "before":
        admin_job(saver, first, "retry")
        assert code(refresh(page, made)) == (409, "invalid_state")
    else:
        with saver.db.admin() as holder:
            holder.autocommit = False
            holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (first,))  # as admin_job_action takes it
            (asked,) = held(saver, holder, [lambda: refresh(page, made)])
            holder.execute("UPDATE jobs SET state = 'queued', attempt = 0, error_code = NULL WHERE id = %s", (first,))
            holder.commit()
        assert code(asked.finish()) == (409, "invalid_state")
    assert [row[1] for row in jobs_of(saver)] == ["queued", "succeeded"]


def test_two_retries_at_once_queue_one(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, live_db: LiveDatabase, contract: Contract
) -> None:
    _, made = with_one_missing(saver, site, run)
    ((first, *_),) = jobs_of(saver)
    page = browser(live_app)  # another session of the same user
    again = as_a_browser(Saver(page, sign_in(page, saver.account), saver.account, live_db, contract))
    one = as_a_browser(saver)
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (first,))  # both wait for the latest job's row
        asked = held(saver, holder, [lambda: refresh(one, made), lambda: refresh(again, made)])
        holder.commit()
    answers = [call.finish() for call in asked]
    assert [answer.status_code for answer in answers] == [202, 202]
    assert answers[0].json() == answers[1].json()
    assert len(jobs_of(saver)) == 2


def test_two_retries_at_once_queue_one_while_the_first_s_job_archives_an_image(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, live_db: LiveDatabase, contract: Contract
) -> None:
    """ADR-071 point 2 (review round 1 F03): the key is of what was read before the locks. Two sessions wait for the
    latest images job's row; the first queues a job and commits; the second, its session's row held, waits on; the
    first's job runs and archives one of the two images, a new current version. The second answers the first's job."""
    site.routes["/q.png"] = site.routes["/p.png"] = reply(404, b"", TEXT)
    url = saved(saver, site, run, "/p.png", "/q.png")
    run()
    made, version = resource(saver, url)[0], resource(saver, url)[2]
    ((first, *_),) = jobs_of(saver)
    again, session = other_session(saver, live_app, live_db, contract)
    with saver.db.admin() as latest, saver.db.admin() as signed_in:
        latest.autocommit = signed_in.autocommit = False
        latest.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (first,))
        signed_in.execute("SELECT 1 FROM sessions WHERE id = %s FOR UPDATE", (session,))
        (earlier,) = held(saver, latest, [lambda: refresh(as_a_browser(saver), made)])
        later = Background(lambda: refresh(again, made))
        waits(saver, latest, 2)  # behind the first in the row's queue
        latest.commit()
        one = earlier.finish()
        waits(saver, signed_in, 1)  # the first job's row had, its session's not
        site.routes["/p.png"] = reply(200, PNG, TEXT)
        run()
        assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived", "missing"]
        assert resource(saver, url)[2] != version
        signed_in.commit()
    two = later.finish()
    assert [one.status_code, two.status_code] == [202, 202]
    assert one.json() == two.json()
    assert [str(row[0]) for row in jobs_of(saver)] == [str(first), one.json()["job_id"]]


def test_a_retry_that_began_before_the_job_it_is_after_is_the_latest_after_it(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, live_db: LiveDatabase, contract: Contract,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """ADR-071 point 2 (review round 1 F04): a retry whose transaction began before another session's retry queued, and
    its job ran, is after that job, and made the latest after it, though the column's default (its transaction's start)
    is before it: the next retry is after this one, and queues a new job."""
    _, made = with_one_missing(saver, site, run)
    other, _ = other_session(saver, live_app, live_db, contract)
    began, go = threading.Event(), threading.Event()
    real = resources.images_left

    def paused(*args: Any) -> bool:  # the first request, held after its transaction began, before the locks
        if not began.is_set():
            began.set()
            assert go.wait(10)
        return real(*args)

    monkeypatch.setattr(resources, "images_left", paused)
    earlier = Background(lambda: refresh(as_a_browser(saver), made))
    assert began.wait(10)
    queued = refresh(other, made)
    assert queued.status_code == 202
    run()  # still not there: it ends
    go.set()
    answer = earlier.finish()
    assert answer.status_code == 202
    *_, (between, *_), (last, state, _, key) = jobs_of(saver)
    assert (str(between), str(last), state) == (queued.json()["job_id"], answer.json()["job_id"], "queued")
    assert key.rsplit(":", 1)[1] == str(between)
    times = saver.rows(
        """SELECT created_at, updated_at FROM jobs WHERE workspace_id = %s AND type = 'images' ORDER BY created_at""",
        saver.account.workspace_id,
    )  # review round 2 F04: created in order, none updated before it was created (the one moved after, queued still)
    assert all(one[0] < next_one[0] for one, next_one in itertools.pairwise(times))
    assert all(updated >= created for created, updated in times)
    run()
    after = refresh(saver, made)
    assert after.status_code == 202
    *_, (newest, state, _, key) = jobs_of(saver)
    assert (str(newest), state, key.rsplit(":", 1)[1]) == (after.json()["job_id"], "queued", str(last))


def test_nothing_left_to_archive_is_409(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    site.routes["/q.png"] = reply(200, JPEG, TEXT)
    done = saved(saver, site, run, "/q.png")
    none = saved(saver, site, run)
    placeholder = saved(saver, site, run, "data:image/gif;base64,R0lGODlhAQABAAAAACw=")
    trashed = saved(saver, site, run, "/p.png")
    unversioned = saved(saver, site, run, "/p.png")
    generated = saved(saver, site, run, "/p.png")
    run()
    made = {url: resource(saver, url)[0] for url in (done, none, placeholder, trashed, unversioned, generated)}
    admin(saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", made[trashed])
    admin(saver, "UPDATE resources SET type = 'note', current_version_id = NULL WHERE id = %s", made[unversioned])
    admin(saver, "UPDATE resources SET source_kind = 'ai_generated' WHERE id = %s", made[generated])  # ADR-070
    before = jobs_of(saver)
    page = as_a_browser(saver)
    for url, resource_id in made.items():
        assert code(refresh(page, resource_id)) == (409, "invalid_state"), url
    assert jobs_of(saver) == before


def test_another_workspace_s_resource_is_not_found(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, live_db: LiveDatabase, contract: Contract,
    make_account: Callable[..., Any],
) -> None:  # fmt: skip
    _, made = with_one_missing(saver, site, run)
    account = make_account()
    page = browser(live_app)
    other = Saver(page, sign_in(page, account), account, live_db, contract)
    assert code(refresh(other, made)) == (404, "not_found")
    assert len(images_jobs(saver)) == 1


@pytest.mark.parametrize("state", ["queued", "running", "retry_wait", "blocked"])
def test_a_retry_while_a_structure_job_is_under_way_is_409(
    saver: Saver, site: Site, run: Callable[..., None], state: str
) -> None:
    """ADR-071 point 1: an images job would do nothing then (ADR-070 point 1); the structure job's end queues one."""
    _, made = with_one_missing(saver, site, run)
    ((structure, *_),) = structure_jobs(saver)
    admin(
        saver,
        """UPDATE jobs SET state = %s, lease_token = CASE WHEN %s THEN gen_random_uuid() END,
                          lease_expires_at = CASE WHEN %s THEN now() + interval '1 minute' END
           WHERE id = %s""",
        state, state == "running", state == "running", structure,
    )  # fmt: skip
    assert code(refresh(saver, made)) == (409, "invalid_state")
    assert len(jobs_of(saver)) == 1
    admin(saver, "UPDATE jobs SET state = 'succeeded', lease_token = NULL, lease_expires_at = NULL WHERE id = %s",
          structure)  # fmt: skip
    assert refresh(saver, made).status_code == 202


@pytest.mark.parametrize("caller", ["may delete", "may only save"])
def test_a_retry_while_its_save_is_in_progress_is_cancelled_with_it(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, caller: str
) -> None:
    """ADR-071 point 2, ADR-040: a save of two pages, the first read, structured and its images job run (its image not
    there), the second's page still to fetch, is in progress; a retry of the first's images queues a job of that save,
    which its cancel cancels: nothing is fetched. After the cancel a retry is 409 when the cancel put the article in the
    trash (a caller that may delete), else queues a job of no save, which fetches the image."""
    shown = f'<p><img src="{link(site, "/p.png")}" alt="图"></p>'
    body = f"<html><body><article><h1>标题</h1>{shown}{FILLER}</article></body></html>".encode()
    site.routes["/page/a"] = site.routes["/page/b"] = reply(200, body, HTML)
    url = link(site, "/page/a")
    ingestion = str(saver.save(f"{url} {link(site, '/page/b')}")["ingestion_id"])
    while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
        pass
    saver.rows(
        """UPDATE jobs SET next_run_at = now() + interval '1 hour' FROM ingestion_items i
           WHERE i.id = jobs.item_id AND jobs.ingestion_id = %s AND jobs.type = 'fetch' AND i.ordinal = 1
           RETURNING jobs.id""",
        ingestion,
    )
    run()
    assert [state for state, *_ in images_jobs(saver)] == ["succeeded"] and requested(site) == ["/p.png"]
    made = resource(saver, url)[0]
    assert refresh(saver, made).status_code == 202
    assert [(state, str(save)) for state, _, _, save, _ in images_jobs(saver)] == [
        ("succeeded", ingestion), ("queued", ingestion)
    ]  # fmt: skip
    headers = issue(saver, ["ingest:write"])[1] if caller == "may only save" else None
    assert cancel(saver, ingestion, headers).status_code == 200
    assert [state for state, *_ in images_jobs(saver)] == ["succeeded", "cancelled"]
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    run()
    assert requested(site) == ["/p.png"]  # the cancelled job fetched nothing
    if caller == "may delete":
        assert code(refresh(saver, made)) == (409, "invalid_state")
        assert len(images_jobs(saver)) == 2
        return
    assert refresh(saver, made).status_code == 202
    *_, (state, _, _, save, _) = images_jobs(saver)
    assert (state, save) == ("queued", None)  # its save was cancelled: none of its own
    run()
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived"]


def test_a_first_retry_after_an_administrator_cancelled_the_structure_job_is_of_its_save(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """ADR-071 point 2 (review round 1 F01): a save of two pages, the first read, its structure job cancelled by an
    administrator (so no images job was queued: ADR-070 point 1), the second's page still to fetch. A retry of the
    first's images queues a job of the save its structure job was of, which the save's cancel cancels: nothing is
    fetched, no version written."""
    shown = f'<p><img src="{link(site, "/p.png")}" alt="图"></p>'
    body = f"<html><body><article><h1>标题</h1>{shown}{FILLER}</article></body></html>".encode()
    site.routes["/page/a"] = site.routes["/page/b"] = reply(200, body, HTML)
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    url = link(site, "/page/a")
    ingestion = str(saver.save(f"{url} {link(site, '/page/b')}")["ingestion_id"])
    while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
        pass
    saver.rows(
        """UPDATE jobs SET next_run_at = now() + interval '1 hour' FROM ingestion_items i
           WHERE i.id = jobs.item_id AND jobs.ingestion_id = %s AND jobs.type = 'fetch' AND i.ordinal = 1
           RETURNING jobs.id""",
        ingestion,
    )
    run(structured=False, imaged=False)
    ((structure, *_),) = structure_jobs(saver)
    admin_job(saver, structure, "cancel")
    made, _, version, *_ = resource(saver, url)
    assert images_jobs(saver) == []
    assert refresh(saver, made).status_code == 202
    assert [(state, str(save)) for state, _, _, save, _ in images_jobs(saver)] == [("queued", ingestion)]
    assert cancel(saver, ingestion).status_code == 200
    assert [state for state, *_ in images_jobs(saver)] == ["cancelled"]
    run()
    assert requested(site) == []
    assert resource(saver, url)[2] == version


def another_version_current(saver: Saver, resource_id: Any) -> None:
    """Another version made current (a user's edit, say), with the current one's document: its image still missing."""
    with saver.db.admin() as su:
        made = su.execute(
            """INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                           parser_version, pipeline_version, status, author_kind)
               SELECT v.workspace_id, v.resource_id, v.canonical_ast, v.content_hash, v.source_hash, v.parser_version,
                      'another/1', v.status, v.author_kind
               FROM content_versions v JOIN resources r ON r.current_version_id = v.id WHERE r.id = %s RETURNING id""",
            (resource_id,),
        ).fetchone()
        assert made is not None
        su.execute("UPDATE resources SET current_version_id = %s WHERE id = %s", (made[0], resource_id))


@pytest.mark.parametrize(
    "version", ["as it was", "made current while the first read", "made current after the second's read"]
)
def test_two_first_retries_at_once_with_no_images_job_answer_one_job(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, live_db: LiveDatabase, contract: Contract,
    version: str,
) -> None:  # fmt: skip
    """ADR-071 point 2: the resource has no images job (its structure job cancelled by an administrator), so two first
    retries at once lock no job's row and do not wait for each other there. The first has queued its job and not
    committed; the second finds no job with the key (none committed) and waits for the first's commit for its turn
    (resources.TURN, review round 6 F01), then inserts nothing: it answers the first's job, read by its key. One job,
    the same receipt. The S10 port's round 4
    check: since round 4 F02 the key's version decides only this. The same when another version is made current while
    the first read (after its read of the resource at the request's start, before its read of the latest): its key is
    of the version current at that read, as the second's is; and when it is made current once the second has read,
    before its locks: the second's key is of the version it read then, as the first's is (a key of the version current
    at the start, or after the locks, is another, and its job another)."""
    url = saved(saver, site, run, "/p.png", structured=False)
    ((structure, *_),) = structure_jobs(saver)
    admin_job(saver, structure, "cancel")
    made = resource(saver, url)[0]
    assert images_jobs(saver) == []
    again, _ = other_session(saver, live_app, live_db, contract)
    inserted, go_on = threading.Event(), threading.Event()
    began, began_on = threading.Event(), threading.Event()
    read, read_on = threading.Event(), threading.Event()

    def pausing(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if statement.lstrip().startswith("INSERT INTO jobs") and not inserted.is_set():
            inserted.set()  # the first's job queued, its transaction still open
            assert go_on.wait(10)
        elif (
            version == "made current while the first read"
            and not began.is_set()
            and statement.lstrip().startswith("SELECT type, source_artifact_id, current_version_id")
        ):
            began.set()  # the first's read of the resource at the request's start (RESOURCE)
            assert began_on.wait(10)
        elif (
            version == "made current after the second's read"
            and inserted.is_set()
            and not read.is_set()
            and "type = 'images'" in statement
            and "FOR UPDATE" not in statement
        ):
            read.set()  # the second's read before the locks (LATEST_IMAGES)
            assert read_on.wait(10)

    event.listen(live_app.state.engine, "after_cursor_execute", pausing)
    try:
        first = Background(lambda: refresh(as_a_browser(saver), made))
        if version == "made current while the first read":
            assert began.wait(10)
            another_version_current(saver, made)
            began_on.set()
        assert inserted.wait(10)
        second = Background(lambda: refresh(again, made))
        if version == "made current after the second's read":
            assert read.wait(10)
            another_version_current(saver, made)
            read_on.set()
        deadline = time.monotonic() + 10
        while second.is_alive() and not waiting(saver):  # until the second's insert waits for the first's commit
            assert time.monotonic() < deadline, "the second retry neither ended nor waited"
            time.sleep(0.05)
        go_on.set()
        one, two = first.finish(), second.finish()
    finally:
        go_on.set()
        began_on.set()
        read_on.set()
        # Removed once both have ended: removed while the first still runs the engine's listeners (it waited in this
        # one), it changes their deque under that loop, a RuntimeError in the first's request (its 500).
        event.remove(live_app.state.engine, "after_cursor_execute", pausing)
    assert [one.status_code, two.status_code] == [202, 202]
    assert one.json() == two.json()
    assert [str(row[0]) for row in jobs_of(saver)] == [one.json()["job_id"]]


def test_a_cancel_that_commits_while_a_retry_waits_for_the_save_makes_it_409(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-071 point 2: the retry takes the save of the latest images job before that job, as a cancel does: the cancel
    then takes every job of the save with no wait (review round 1 F05). One that waited for a cancel reads the resource
    again after it, and finds it in the trash: nothing is queued."""
    _, made = with_one_missing(saver, site, run)
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", (save_of(saver),))  # as a cancel does
        (asked,) = held(saver, holder, [lambda: refresh(saver, made)])
        jobs = holder.execute("SELECT id FROM jobs WHERE ingestion_id = %s ORDER BY id", (save_of(saver),)).fetchall()
        free = holder.execute(  # as the cancel's LOCK_JOBS takes them next: the retry holds none, it waits for the save
            "SELECT id FROM jobs WHERE ingestion_id = %s ORDER BY id FOR UPDATE SKIP LOCKED", (save_of(saver),)
        ).fetchall()
        assert free == jobs and len(jobs) > 1
        holder.execute("UPDATE ingestions SET state = 'cancelled' WHERE id = %s", (save_of(saver),))
        holder.execute("UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", (made,))
        holder.commit()
    assert code(asked.finish()) == (409, "invalid_state")
    assert len(jobs_of(saver)) == 1


@pytest.mark.parametrize("via", ["session", "token"])
def test_a_credential_ended_while_a_retry_waited_for_the_latest_images_job_queues_nothing(
    saver: Saver, site: Site, run: Callable[..., None], via: str
) -> None:
    """ADR-071 point 2: the credential is looked at again once the latest images job's row is had: 401, no job."""
    _, made = with_one_missing(saver, site, run)
    ((first, *_),) = jobs_of(saver)
    headers = issue(saver, ["resource:write"])[1] if via == "token" else None
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (first,))
        (asked,) = held(saver, holder, [lambda: refresh(saver, made, headers=headers)])
        end(saver, via)
        holder.commit()
    assert code(asked.finish()) == (401, "unauthenticated")
    assert len(jobs_of(saver)) == 1


@pytest.mark.parametrize("other", ["commits", "rolls back"])
@pytest.mark.parametrize("ended", ["user", "workspace"])
@pytest.mark.parametrize("via", ["session", "token"])
def test_a_credential_ended_while_a_first_retry_s_insert_waited_queues_nothing(
    saver: Saver, site: Site, run: Callable[..., None], via: str, ended: str, other: str
) -> None:
    """Review round 2 F01: a first retry (no images job: an administrator cancelled the structure job) locks no job's
    row, and its insert waits for another transaction that has a job with its key and has not committed (another retry
    at once). The credential's user or workspace is disabled meanwhile: once the insert is through the credential is
    looked at again: 401, nothing queued by this request, whether the other commits (its job left as it is) or rolls
    back (no job). Not a revocation: the request has held the credential's row since it first looked at it after the
    locks (auth.still_signed_in), so a revocation waits for the request's commit (end's lock_timeout would fail it)."""
    url = saved(saver, site, run, "/p.png", structured=False)
    ((structure, *_),) = structure_jobs(saver)
    admin_job(saver, structure, "cancel")
    made, _, version, *_ = resource(saver, url)
    assert jobs_of(saver) == []
    key = f"{imaging.IMAGES}:{version}:{imaging.STEP}:after:none"
    payload = json.dumps({"resource_id": str(made), "version_id": str(version)})
    headers = issue(saver, ["resource:write"])[1] if via == "token" else None
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute(
            "INSERT INTO jobs(workspace_id, type, payload, dedupe_key) VALUES (%s, 'images', %s::jsonb, %s)",
            (saver.account.workspace_id, payload, key),
        )
        (asked,) = held(saver, holder, [lambda: refresh(saver, made, headers=headers)])
        end(saver, ended)
        if other == "commits":
            holder.commit()
        else:
            holder.rollback()
    assert code(asked.finish()) == (401, "unauthenticated")
    assert len(jobs_of(saver)) == (1 if other == "commits" else 0)


def test_a_first_retry_whose_insert_waited_for_a_transaction_with_its_key_answers_that_job_once_it_commits(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """Review round 8, the survivor of its mutant run: a first retry (no images job: an administrator cancelled the
    structure job) whose insert waits for another transaction that has a job with its key and takes no turn (as review
    round 2 F01's test has it), which then commits: past KEYED, the insert finds the key taken, and the job with it is
    answered (202, that job; nothing else queued). Since round 8 another retry that committed as this one waited for
    its turn is answered at KEYED, before the insert."""
    url = saved(saver, site, run, "/p.png", structured=False)
    ((structure, *_),) = structure_jobs(saver)
    admin_job(saver, structure, "cancel")
    made, _, version, *_ = resource(saver, url)
    assert jobs_of(saver) == []
    key = f"{imaging.IMAGES}:{version}:{imaging.STEP}:after:none"
    payload = json.dumps({"resource_id": str(made), "version_id": str(version)})
    with saver.db.admin() as holder:
        holder.autocommit = False
        inserted = holder.execute(
            "INSERT INTO jobs(workspace_id, type, payload, dedupe_key) VALUES (%s, 'images', %s::jsonb, %s)"
            " RETURNING id",
            (saver.account.workspace_id, payload, key),
        ).fetchone()
        assert inserted is not None
        other = inserted[0]
        (asked,) = held(saver, holder, [lambda: refresh(as_a_browser(saver), made)])  # a server error as its 500
        holder.commit()
    answer = asked.finish()
    assert code(answer) == (202, "")
    assert answer.json()["job_id"] == str(other)
    assert [(job, state, kept) for job, state, _, kept in jobs_of(saver)] == [(other, "queued", key)]


def test_an_administrator_s_retry_of_the_structure_job_waits_for_a_retry_that_holds_its_locks(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI
) -> None:
    """Review round 2 F02: the retry holds the resource's structure jobs that may be under way (a failed one, which an
    administrator may retry) from before the images jobs' rows to its commit (the images write-back takes them so once
    the slice 9 port's review round 2 F04 is in, which this branch's base has not: review round 3 F04). An
    administrator's retry of the failed structure job while the retry has its locks waits for it: the retry's job is
    queued (202), then the structure job; its end would queue its images job after this one, not after the same job."""
    _, made = with_one_missing(saver, site, run)
    ((structure, *_),) = structure_jobs(saver)
    admin(saver, "UPDATE jobs SET state = 'failed' WHERE id = %s", structure)
    locked, go_on = threading.Event(), threading.Event()

    def pausing(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if "AS ours" in statement and not locked.is_set():
            locked.set()  # the retry has its locks, nothing queued yet
            assert go_on.wait(10)

    event.listen(live_app.state.engine, "after_cursor_execute", pausing)
    try:
        asked = Background(lambda: refresh(as_a_browser(saver), made))
        assert locked.wait(10)
        retried = Background(lambda: admin_job(saver, structure, "retry"))
        deadline, waited = time.monotonic() + 10, False
        while retried.is_alive() and time.monotonic() < deadline:  # until it ends, or waits for the retry's locks
            if waiting(saver):
                waited = True
                break
            time.sleep(0.05)
        go_on.set()
        answer = asked.finish()
        retried.finish()
    finally:
        go_on.set()
        # Removed once both have ended (the request ran the engine's listeners: see the two-first-retries test).
        event.remove(live_app.state.engine, "after_cursor_execute", pausing)
    assert waited  # the administrator's retry waited for the retry's locks
    assert answer.status_code == 202
    assert [state for _, state, *_ in jobs_of(saver)] == ["succeeded", "queued"]
    assert [state for _, state, *_ in structure_jobs(saver)] == ["queued"]


@pytest.mark.parametrize("before", ["an images job", "none"])
def test_a_retry_that_read_before_another_committed_answers_its_job(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, live_db: LiveDatabase, contract: Contract,
    before: str,
) -> None:  # fmt: skip
    """Review round 2 F03: whether an images job is under way and which is the latest are read in one statement before
    the locks. A retry that read them before another session's retry queued its job and committed (both read the
    same) answers that job by the key once it has the locks: 202 both, the same receipt, one job queued; whether the
    resource had an images job, or none (an administrator cancelled its structure job)."""
    if before == "an images job":
        _, made = with_one_missing(saver, site, run)
    else:
        url = saved(saver, site, run, "/p.png", structured=False)
        ((structure, *_),) = structure_jobs(saver)
        admin_job(saver, structure, "cancel")
        made = resource(saver, url)[0]
    had = len(jobs_of(saver))
    other, _ = other_session(saver, live_app, live_db, contract)
    read, go_on = threading.Event(), threading.Event()

    def pausing(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if "type = 'images'" in statement and "FOR UPDATE" not in statement and not read.is_set():
            read.set()  # the first retry's read of the images jobs before the locks
            assert go_on.wait(10)

    event.listen(live_app.state.engine, "after_cursor_execute", pausing)
    try:
        first = Background(lambda: refresh(as_a_browser(saver), made))
        assert read.wait(10)
        second = refresh(other, made)  # read, locked, queued and committed meanwhile
        go_on.set()
        answer = first.finish()
    finally:
        go_on.set()
        event.remove(live_app.state.engine, "after_cursor_execute", pausing)  # once the first has ended
    assert [second.status_code, answer.status_code] == [202, 202]
    assert answer.json() == second.json()
    assert len(jobs_of(saver)) == had + 1


def test_a_first_retry_after_its_save_was_cancelled_is_of_no_save(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """ADR-071 point 2 (review round 2 F05): an administrator cancelled the first page's structure job (no images job
    was queued), then a caller that may only save cancelled the save of two pages (the article kept, not in the
    trash): a first retry queues a job of no save (202), which fetches the image and archives it."""
    shown = f'<p><img src="{link(site, "/p.png")}" alt="图"></p>'
    body = f"<html><body><article><h1>标题</h1>{shown}{FILLER}</article></body></html>".encode()
    site.routes["/page/a"] = site.routes["/page/b"] = reply(200, body, HTML)
    url = link(site, "/page/a")
    ingestion = str(saver.save(f"{url} {link(site, '/page/b')}")["ingestion_id"])
    while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
        pass
    saver.rows(
        """UPDATE jobs SET next_run_at = now() + interval '1 hour' FROM ingestion_items i
           WHERE i.id = jobs.item_id AND jobs.ingestion_id = %s AND jobs.type = 'fetch' AND i.ordinal = 1
           RETURNING jobs.id""",
        ingestion,
    )
    run(structured=False, imaged=False)
    ((structure, *_),) = structure_jobs(saver)
    admin_job(saver, structure, "cancel")
    made = resource(saver, url)[0]
    assert images_jobs(saver) == []
    assert cancel(saver, ingestion, issue(saver, ["ingest:write"])[1]).status_code == 200
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    assert refresh(saver, made).status_code == 202
    assert [(state, save) for state, _, _, save, _ in images_jobs(saver)] == [("queued", None)]
    run()
    assert requested(site) == ["/p.png"]
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived"]


def cancelled_with_a_failed_structure_job(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, images_failed: bool = False
) -> tuple[str, Any, str, Any]:
    """A save of two pages, the first read, structured and its images job run (its image not there), its structure job
    failed for good (and its images job, `images_failed`, before the cancel), the second's page still to fetch,
    cancelled by a caller that may only save (the article kept, its jobs that had ended left as they were): the
    first's link, its resource, the save and the structure job."""
    shown = f'<p><img src="{link(site, "/p.png")}" alt="图"></p>'
    body = f"<html><body><article><h1>标题</h1>{shown}{FILLER}</article></body></html>".encode()
    site.routes["/page/a"] = site.routes["/page/b"] = reply(200, body, HTML)
    url = link(site, "/page/a")
    ingestion = str(saver.save(f"{url} {link(site, '/page/b')}")["ingestion_id"])
    while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
        pass
    saver.rows(
        """UPDATE jobs SET next_run_at = now() + interval '1 hour' FROM ingestion_items i
           WHERE i.id = jobs.item_id AND jobs.ingestion_id = %s AND jobs.type = 'fetch' AND i.ordinal = 1
           RETURNING jobs.id""",
        ingestion,
    )
    run()
    ((structure, *_),) = structure_jobs(saver)
    admin(saver, "UPDATE jobs SET state = 'failed' WHERE id = %s", structure)
    if images_failed:
        admin(
            saver,
            "UPDATE jobs SET state = 'failed', error_code = 'storage_unavailable'"
            " WHERE workspace_id = %s AND type = 'images'",
            saver.account.workspace_id,
        )
    assert cancel(saver, ingestion, issue(saver, ["ingest:write"])[1]).status_code == 200
    assert [state for _, state, *_ in structure_jobs(saver)] == ["failed"]
    assert [(state, str(save)) for state, _, _, save, _ in images_jobs(saver)] == [
        ("failed" if images_failed else "succeeded", ingestion)
    ]
    return url, resource(saver, url)[0], ingestion, structure


def saves_of(saver: Saver) -> list[tuple[str, str | None]]:
    """The workspace's images jobs, oldest first: state, and the save each is of (None: of none)."""
    return [(state, None if save is None else str(save)) for state, _, _, save, _ in images_jobs(saver)]


def test_a_retry_whose_latest_images_job_is_of_no_save_takes_the_cancelled_save_s_row_before_its_jobs(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """Review round 3 F01: after its save was cancelled (its failed structure job and its images job left as they
    were), a first retry queued a job of no save, which ran. A second retry, its latest images job of no save, takes
    the row of the save those jobs are of before any job's, as a cancel does (the save's row, then its jobs' in id
    order): one that holds the save's row as a cancel repeated does is waited for, then takes every job of the save
    with no wait. Taking the structure job, then the images jobs, with no save's row, it waited for the cancel that
    waited for it. The retry then queues its job of no save."""
    _, made, ingestion, _ = cancelled_with_a_failed_structure_job(saver, site, run, engine)
    assert refresh(saver, made).status_code == 202
    run()  # the job of no save, its image still not there
    assert saves_of(saver) == [("succeeded", ingestion), ("succeeded", None)]
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", (ingestion,))  # as a cancel does first
        (asked,) = held(saver, holder, [lambda: refresh(as_a_browser(saver), made)])
        jobs = holder.execute("SELECT id FROM jobs WHERE ingestion_id = %s ORDER BY id", (ingestion,)).fetchall()
        free = holder.execute(  # as the cancel's LOCK_JOBS takes them next: the retry holds none of them
            "SELECT id FROM jobs WHERE ingestion_id = %s ORDER BY id FOR UPDATE SKIP LOCKED", (ingestion,)
        ).fetchall()
        holder.rollback()
    answer = asked.finish()
    assert free == jobs and len(jobs) > 2
    assert answer.status_code == 202
    assert saves_of(saver) == [("succeeded", ingestion), ("succeeded", None), ("queued", None)]


@pytest.mark.parametrize("when", ["before the retry", "before the images job runs", "while it fetches"])
def test_an_administrator_s_retry_of_a_cancelled_save_s_structure_job_is_not_waited_for(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, when: str
) -> None:
    """Review round 3 F02: after the save was cancelled, an administrator retries its failed structure job before a
    retry of the images, or before the images job of no save that retry queued runs, or while it fetches the image.
    That structure job writes nothing and queues no images job (its save cancelled), so neither the retry nor the
    images job waits for it: 202, the image fetched and archived; the structure job then does nothing. Waited for,
    the retry was 409, or the job did nothing, or dropped the image it fetched, and none was queued after."""
    url, made, ingestion, structure = cancelled_with_a_failed_structure_job(saver, site, run, engine)
    retried: list[str] = []

    def retry_the_structure_job() -> None:
        admin_job(saver, structure, "retry")
        retried.append(when)

    def retried_then_the_image(wfile: Any) -> None:
        retry_the_structure_job()
        wfile.write(reply(200, PNG, TEXT))

    if when == "before the retry":
        retry_the_structure_job()
    asked = refresh(saver, made).status_code
    if when == "before the images job runs":
        retry_the_structure_job()
    site.routes["/p.png"] = retried_then_the_image if when == "while it fetches" else reply(200, PNG, TEXT)
    run(structured=False)  # the images job alone: the structure job retried is queued still
    after_images = (
        [state for _, state, *_ in structure_jobs(saver)],
        [image["image_state"] for image in images(current(saver, url)["ast"])],
    )
    run()  # the structure job retried: its save cancelled, it does nothing and queues no images job
    assert (asked, retried) == (202, [when])
    assert after_images == (["queued"], ["archived"])
    assert requested(site) == ["/p.png", "/p.png"]  # the first images job's, then this one's
    assert [state for _, state, *_ in structure_jobs(saver)] == ["succeeded"]
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived"]
    assert saves_of(saver) == [("succeeded", ingestion), ("succeeded", None)]


@pytest.mark.parametrize("retried", ["with its structure job", "alone"])
def test_an_administrator_s_retry_of_a_cancelled_save_s_images_job_fetches_nothing(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, retried: str
) -> None:
    """Review round 4 F01: the save was cancelled after its structure job and its images job had failed: the cancel
    leaves both as they were, failed, of the save (review round 5 F03: the images job failed before the cancel, as it
    is to be retried). An administrator retries the images job, with the structure job or alone, the image now there.
    The images job runs while the structure job is still queued, or with it failed: its save cancelled, it does
    nothing (imaging.CANCELLED): nothing fetched, no version made, the resource's revision as it was, one images job;
    the structure job retried then does nothing either. With that structure job not waited for (review round 3 F02)
    and no look at the job's own save, it fetched the image and made a version current."""
    url, _, ingestion, structure = cancelled_with_a_failed_structure_job(saver, site, run, engine, images_failed=True)
    ((images_job, *_),) = jobs_of(saver)
    before, made_before = resource(saver, url)[2:4], len(versions(saver))
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    if retried == "with its structure job":
        admin_job(saver, structure, "retry")
    admin_job(saver, images_job, "retry")
    run(structured=False)  # the images job alone: the structure job, if retried, is queued still
    after_images = ([state for _, state, *_ in structure_jobs(saver)], [row[1] for row in jobs_of(saver)])
    run()  # the structure job, if retried: its save cancelled, it does nothing and queues no images job
    structure_then = "queued" if retried == "with its structure job" else "failed"
    assert after_images == ([structure_then], ["succeeded"])
    assert requested(site) == ["/p.png"]  # the first run's only
    assert resource(saver, url)[2:4] == before and len(versions(saver)) == made_before
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["missing"]
    assert [state for _, state, *_ in structure_jobs(saver)] == [
        "succeeded" if retried == "with its structure job" else "failed"
    ]
    assert saves_of(saver) == [("succeeded", ingestion)]


def test_a_retry_that_read_the_version_before_the_latest_images_job_ended_answers_the_job_of_one_that_read_after(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, live_db: LiveDatabase, contract: Contract
) -> None:
    """Review round 3 F03: the key is the version and the latest images job read in one statement. A retry read the
    resource (its version with two images missing) while the latest images job was queued; that job then ran, made a
    version with one of them archived current, and ended. The retry then read that job as the latest, ended, and
    another session's retry read the same and queued its job: the first answers that job by the key (202 both, the
    same receipt, one job queued). Keyed by the version it read first, it found that job under way: 409."""
    site.routes["/q.png"] = reply(200, JPEG, TEXT)
    url = saved(saver, site, run, "/p.png", "/q.png", "/r.png")
    run()
    made = resource(saver, url)[0]
    assert refresh(saver, made).status_code == 202  # the latest images job, queued
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    other, _ = other_session(saver, live_app, live_db, contract)
    # the first retry's read of the resource (resources.RESOURCE), then of the images jobs (resources.LATEST_IMAGES)
    parts = ("library_state, source_kind FROM resources", "AS under_way")
    reached = {part: threading.Event() for part in parts}
    go_on = {part: threading.Event() for part in parts}

    def pausing(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        for part in parts:
            if part in statement and not reached[part].is_set():
                reached[part].set()
                assert go_on[part].wait(10)

    event.listen(live_app.state.engine, "after_cursor_execute", pausing)
    try:
        first = Background(lambda: refresh(as_a_browser(saver), made))
        assert reached[parts[0]].wait(10)
        run()  # the latest images job: the first image archived, in a version made current; the third still missing
        archived = [image["image_state"] for image in images(current(saver, url)["ast"])]
        go_on[parts[0]].set()
        assert reached[parts[1]].wait(10)
        second = refresh(other, made)  # read, locked, queued and committed meanwhile
        go_on[parts[1]].set()
        answer = first.finish()
    finally:
        for part in parts:
            go_on[part].set()
        event.remove(live_app.state.engine, "after_cursor_execute", pausing)  # once the first has ended
    assert archived == ["archived", "archived", "missing"]
    assert [second.status_code, answer.status_code] == [202, 202]
    assert answer.json() == second.json()
    assert [state for state, *_ in images_jobs(saver)] == ["succeeded", "succeeded", "queued"]


@pytest.mark.parametrize("then", ["queued", "ended"])
def test_a_retry_that_read_before_an_administrator_retried_the_latest_answers_the_job_queued_after_it(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, live_db: LiveDatabase, contract: Contract,
    then: str,
) -> None:  # fmt: skip
    """Review round 4 F02: a retry read the latest images job (failed) and the current version; an administrator then
    retried that job in place (its id the same), and it archived an image in a version made current. Another session's
    retry read that job and the new version and queued a job after it, keyed by the new version. The first retry,
    under the locks, answers that job, still queued or ended: a job after the same latest, whatever version it was
    keyed by (202 both, the same receipt, one job queued). By its whole key, it found that job under way (409), or,
    once it had ended, none with its key, and queued another after the same one."""
    site.routes["/q.png"] = reply(200, JPEG, TEXT)
    url = saved(saver, site, run, "/p.png", "/q.png", "/r.png")
    run()
    made = resource(saver, url)[0]
    assert refresh(saver, made).status_code == 202
    (latest,) = [job for job, state, *_ in jobs_of(saver) if state == "queued"]
    admin(saver, "UPDATE jobs SET state = 'failed', error_code = 'storage_unavailable' WHERE id = %s", latest)
    other, _ = other_session(saver, live_app, live_db, contract)
    part = "AS under_way"  # the first retry's read of the images jobs and the version (resources.LATEST_IMAGES)
    reached, go_on = threading.Event(), threading.Event()

    def pausing(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if part in statement and not reached.is_set():
            reached.set()
            assert go_on.wait(10)

    event.listen(live_app.state.engine, "after_cursor_execute", pausing)
    try:
        first = Background(lambda: refresh(as_a_browser(saver), made))
        assert reached.wait(10)
        admin_job(saver, latest, "retry")
        site.routes["/p.png"] = reply(200, PNG, TEXT)
        run()  # the latest, retried in place: the first image archived in a version made current; the third missing
        archived = [image["image_state"] for image in images(current(saver, url)["ast"])]
        second = refresh(other, made)  # read, locked, queued and committed meanwhile
        if then == "ended":
            run()  # the second's job: the third still missing
        go_on.set()
        answer = first.finish()
    finally:
        go_on.set()
        event.remove(live_app.state.engine, "after_cursor_execute", pausing)  # once the first has ended
    assert archived == ["archived", "archived", "missing"]
    assert [second.status_code, answer.status_code] == [202, 202]
    assert answer.json() == second.json()
    last = "queued" if then == "queued" else "succeeded"
    assert [state for state, *_ in images_jobs(saver)] == ["succeeded", "succeeded", last]


def turn_held_by(saver: Saver, pid: int) -> int | None:
    """The backend holding the advisory lock (a retry's turn, resources.TURN) backend `pid` waits for; None when it
    waits for none."""
    rows = saver.rows(
        """SELECT held.pid FROM pg_locks waiting JOIN pg_locks held
             ON held.locktype = 'advisory' AND held.granted AND held.database = waiting.database
            AND held.classid = waiting.classid AND held.objid = waiting.objid AND held.objsubid = waiting.objsubid
           WHERE waiting.pid = %s AND waiting.locktype = 'advisory' AND NOT waiting.granted""",
        pid,
    )
    return int(rows[0][0]) if rows else None


def wrote_jobs(saver: Saver, pid: int) -> bool:
    """Whether backend `pid`'s transaction has written a job's row (an insert takes ROW EXCLUSIVE on the table; the
    locks a retry takes before its turn, FOR SHARE and FOR UPDATE, take ROW SHARE)."""
    return bool(
        saver.rows(
            "SELECT 1 FROM pg_locks WHERE pid = %s AND relation = 'jobs'::regclass AND mode = 'RowExclusiveLock'", pid
        )
    )


def first_retries(saver: Saver, site: Site, run: Callable[..., None]) -> tuple[str, Any]:
    """An article whose image is missing, its structure job cancelled by an administrator: no images job, so first
    retries lock no job's row (ADR-071 point 2). Its link and id."""
    url = saved(saver, site, run, "/p.png", structured=False)
    ((structure, *_),) = structure_jobs(saver)
    admin_job(saver, structure, "cancel")
    assert images_jobs(saver) == []
    return url, resource(saver, url)[0]


@pytest.mark.parametrize("version", ["the same", "another made current"])
def test_a_first_retry_that_found_nothing_answers_another_s_job_that_ran_meanwhile(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, live_db: LiveDatabase, contract: Contract,
    version: str,
) -> None:  # fmt: skip
    """Review round 5 F01: with no images job, a first retry found no job after the same latest under its locks
    (FOUND); before it read the resource again, another session's retry queued its job and committed, and that job ran
    and archived the image. The first then finds nothing left to fetch and answers that job, after the same latest
    (FOUND once more): 202 both, the same receipt, one job. Answered 409 before: with no job to lock, the two do not
    wait for each other. Review round 6 F03: the same when another version was made current after the first read
    (the two keys are not the same: ADR-071's cost, where each queued one, needs images left when the first reads
    again)."""
    url, made = first_retries(saver, site, run)
    again, _ = other_session(saver, live_app, live_db, contract)
    found, go_on = threading.Event(), threading.Event()

    def pausing(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if "AS ours" in statement and not found.is_set():
            found.set()  # the first's FOUND: nothing after the same latest committed yet
            assert go_on.wait(20)

    event.listen(live_app.state.engine, "after_cursor_execute", pausing)
    try:
        first = Background(lambda: refresh(as_a_browser(saver), made))
        assert found.wait(10)
        if version == "another made current":
            another_version_current(saver, made)
        second = refresh(again, made)  # to its commit: its FOUND is not paused
        site.routes["/p.png"] = reply(200, PNG, TEXT)
        run(structured=False)  # the second's job: the image archived
        archived = [image["image_state"] for image in images(current(saver, url)["ast"])]
        go_on.set()
        one = first.finish()
    finally:
        go_on.set()
        event.remove(live_app.state.engine, "after_cursor_execute", pausing)
    assert archived == ["archived"]
    assert [one.status_code, second.status_code] == [202, 202]
    assert one.json() == second.json()
    assert [str(row[0]) for row in jobs_of(saver)] == [second.json()["job_id"]]


def test_an_images_job_a_structure_job_s_end_queues_after_one_set_later_is_made_the_latest(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """Review round 5 F02: a structure job's end queues the images job after the latest (imaging.queue) and makes it
    the latest by created_at (imaging.LATER), as a user's retry does. Here the latest's time is later than the queue's
    transaction's start (the database's clock set back since it was queued): the job queued after it is made later
    still, and once it ended, a retry reads it as the latest and queues one more after it. Left at its transaction's
    start, the job it is after stayed the latest, and every retry after answered the ended job after it (FOUND)."""
    url = saved(saver, site, run, "/p.png")
    run()  # its images job: the image not there
    made, _, version, *_ = resource(saver, url)
    ((latest, *_),) = jobs_of(saver)
    admin(saver, "UPDATE jobs SET created_at = now() + interval '1 hour' WHERE id = %s", latest)
    with engine.begin() as conn:  # as the structure job's write-back does (structuring: imaging.queue)
        imaging._scope(conn, saver.account.workspace_id)
        imaging.queue(jobs.Writes(conn), saver.account.workspace_id, made, version, save_of(saver))
    [_, (after, _, _, key)] = jobs_of(saver)  # oldest first: the latest, then the one after it
    assert key.endswith(f":after:{latest}")
    run(structured=False)  # it runs: the image still not there
    answer = refresh(saver, made)
    assert answer.status_code == 202
    ids = [row[0] for row in jobs_of(saver)]
    assert ids[:2] == [latest, after] and len(ids) == 3 and answer.json()["job_id"] == str(ids[2])
    assert jobs_of(saver)[2][3].endswith(f":after:{after}")


def test_a_first_retry_that_read_before_another_version_answers_the_job_of_one_that_read_after(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, live_db: LiveDatabase, contract: Contract
) -> None:
    """Review round 5 F04, the first of two timings: with no images job, a first retry read the version and no
    latest (LATEST_IMAGES); another version was then made current, and another session's retry read that one, queued
    its job and committed before the first's FOUND: the first answers it by its key's last part (after none), whatever
    version it was keyed by. 202 both, the same receipt, one job."""
    _, made = first_retries(saver, site, run)
    again, _ = other_session(saver, live_app, live_db, contract)
    read, go_on = threading.Event(), threading.Event()

    def pausing(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if "AS under_way" in statement and not read.is_set():
            read.set()  # the first's read before the locks
            assert go_on.wait(20)

    event.listen(live_app.state.engine, "after_cursor_execute", pausing)
    try:
        first = Background(lambda: refresh(as_a_browser(saver), made))
        assert read.wait(10)
        another_version_current(saver, made)
        second = refresh(again, made)
        go_on.set()
        one = first.finish()
    finally:
        go_on.set()
        event.remove(live_app.state.engine, "after_cursor_execute", pausing)
    assert [one.status_code, second.status_code] == [202, 202]
    assert one.json() == second.json()
    assert [str(row[0]) for row in jobs_of(saver)] == [second.json()["job_id"]]


@pytest.mark.parametrize("second", ["committed", "not committed"])
def test_two_first_retries_past_their_finds_queue_two_and_one_that_read_before_both_answers_the_earliest(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, live_db: LiveDatabase, contract: Contract,
    second: str,
) -> None:  # fmt: skip
    """Review round 5 F04, the second timing (ADR-071's cost): with no images job, a first retry is past its FOUND
    (nothing found) when another version is made current and another session's retry, reading that one, queues its job
    and commits; the first then queues its own, keyed by the version it read (no key in common): two jobs, both after
    none, the first's made the later (LATER). A third retry read before both (no latest): under its locks it finds both
    after the same latest and answers the earliest, the second's (FOUND's order). Review round 6 F01: the same when the
    second has queued its job and made it the latest but not committed as the first reads the resource again: the
    first waits for its turn (resources.TURN) until the second commits, then its LATER sees the second's job (with no
    turn, each LATER saw no other job, not committed: both kept their transactions' start, the first's the earlier,
    and it was the earliest though committed last). F02: each job's key is of the version its retry read before the
    locks, its payload of the version current when it read the resource again (the first's: the second's version).
    Review round 7 F02: the first waits for the turn the second holds, and has written no job's row then (the turn is
    taken before the insert: one taken after it, before LATER, gave the same order and receipts here)."""
    url, made = first_retries(saver, site, run)
    before = resource(saver, url)[2]
    again, _ = other_session(saver, live_app, live_db, contract)
    third, _ = other_session(saver, live_app, live_db, contract)
    read, read_on = threading.Event(), threading.Event()
    found, found_on = threading.Event(), threading.Event()
    later, later_on = threading.Event(), threading.Event()
    pids: dict[str, int] = {}

    def pausing(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if "AS under_way" in statement and not read.is_set():
            read.set()  # the third's read before the locks: no latest
            assert read_on.wait(30)
        elif "AS ours" in statement and not found.is_set():
            pids["first"] = cursor.connection.info.backend_pid
            found.set()  # the first's FOUND (the third waits before its own): nothing
            assert found_on.wait(30)
        elif second == "not committed" and "SET created_at" in statement and not later.is_set():
            pids["second"] = cursor.connection.info.backend_pid
            later.set()  # the second's job queued and made the latest (LATER), its transaction still open
            assert later_on.wait(30)

    event.listen(live_app.state.engine, "after_cursor_execute", pausing)
    try:
        before_both = Background(lambda: refresh(third, made))
        assert read.wait(10)
        first = Background(lambda: refresh(as_a_browser(saver), made))
        assert found.wait(10)
        another_version_current(saver, made)
        after = resource(saver, url)[2]
        if second == "committed":
            two = refresh(again, made)
            found_on.set()
        else:
            asked = Background(lambda: refresh(again, made))
            assert later.wait(10)
            found_on.set()
            deadline = time.monotonic() + 10
            while first.is_alive() and turn_held_by(saver, pids["first"]) is None:  # until it waits for a turn
                assert time.monotonic() < deadline, "the first retry neither ended nor waited"
                time.sleep(0.05)
            waited_for, wrote = turn_held_by(saver, pids["first"]), wrote_jobs(saver, pids["first"])
            later_on.set()
            two = asked.finish()
        one = first.finish()
        read_on.set()
        last = before_both.finish()
    finally:
        found_on.set()
        later_on.set()
        read_on.set()
        event.remove(live_app.state.engine, "after_cursor_execute", pausing)
    if second == "not committed":
        assert (waited_for, wrote) == (pids["second"], False)
    assert [one.status_code, two.status_code, last.status_code] == [202, 202, 202]
    assert one.json() != two.json()
    assert [str(row[0]) for row in jobs_of(saver)] == [two.json()["job_id"], one.json()["job_id"]]
    assert last.json() == two.json()
    keyed = {str(job): (key, payload["version_id"]) for job, _, payload, key in jobs_of(saver)}
    assert keyed[one.json()["job_id"]] == (f"images:{before}:images/1:after:none", str(after))
    assert keyed[two.json()["job_id"]] == (f"images:{after}:images/1:after:none", str(after))


@pytest.mark.parametrize("ended", ["no", "user"])
def test_a_retry_after_an_ended_job_answers_409_for_a_late_first_retry_s_job_committed_as_it_waited_its_turn(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, live_db: LiveDatabase, contract: Contract,
    ended: str,
) -> None:  # fmt: skip
    """Review round 7 F01: with no images job, a first retry is past its FOUND when another version is made current;
    another session's retry queues its job (after none) and commits, and that job runs and ends, the image still not
    there. The first then queues its own (after none, keyed by the version it read: no key in common) and, before it
    commits, a third session's retry reads the ended job as the latest, finds nothing after it under its locks, and
    waits for its turn (resources.TURN). Once the first commits, its job is under way after another latest than the
    third read: the third answers 409, as it would have had it read the first's job before its locks (one under way),
    and queues nothing. It queued a job after the ended one before, and the first's and its own were both under way,
    both to fetch the same images. The user disabled as the third waits: once it has its turn the credential is looked
    at again, 401 (the turn may have waited for another retry's commit). Review round 8 F02: the third waits for the
    turn the first holds (its backend, recorded at its FOUND), and does not end before it does."""
    _, made = first_retries(saver, site, run)
    again, _ = other_session(saver, live_app, live_db, contract)
    third, _ = other_session(saver, live_app, live_db, contract)
    found, found_on = threading.Event(), threading.Event()
    armed, later, later_on = threading.Event(), threading.Event(), threading.Event()
    pids: dict[str, int] = {}

    def pausing(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if "AS ours" in statement and not found.is_set():
            found.set()  # the first's FOUND: nothing
            assert found_on.wait(30)
        elif armed.is_set() and "SET created_at" in statement and not later.is_set():
            pids["first"] = cursor.connection.info.backend_pid
            later.set()  # the first's job queued and made the latest (LATER), its transaction still open
            assert later_on.wait(30)
        elif later.is_set() and "AS ours" in statement and "third" not in pids:
            pids["third"] = cursor.connection.info.backend_pid  # the third's FOUND: nothing after the ended job

    event.listen(live_app.state.engine, "after_cursor_execute", pausing)
    try:
        first = Background(lambda: refresh(as_a_browser(saver), made))
        assert found.wait(10)
        another_version_current(saver, made)
        two = refresh(again, made)  # to its commit: its FOUND and LATER are not paused
        run(structured=False)  # its job: the image still not there
        ran = [(str(row[0]), row[1]) for row in jobs_of(saver)]
        armed.set()
        found_on.set()
        assert later.wait(10)
        asked = Background(lambda: refresh(third, made))
        deadline = time.monotonic() + 10
        while "third" not in pids or turn_held_by(saver, pids["third"]) is None:  # until the third waits for its turn
            assert asked.is_alive(), "the third retry ended before it waited for its turn"
            assert time.monotonic() < deadline, "the third retry never waited for its turn"
            time.sleep(0.05)
        waited_for = turn_held_by(saver, pids["third"])
        if ended == "user":
            end(saver, "user")  # the first is past its last look at the credential: it commits its job
        later_on.set()
        one = first.finish()
        last = asked.finish()
    finally:
        found_on.set()
        later_on.set()
        event.remove(live_app.state.engine, "after_cursor_execute", pausing)
    assert waited_for == pids["first"]
    assert ran == [(two.json()["job_id"], "succeeded")]
    assert [one.status_code, two.status_code] == [202, 202]
    assert code(last) == ((409, "invalid_state") if ended == "no" else (401, "unauthenticated"))
    assert [(str(row[0]), row[1]) for row in jobs_of(saver)] == [
        (two.json()["job_id"], "succeeded"),
        (one.json()["job_id"], "queued"),
    ]


@pytest.mark.parametrize(
    ("when", "at", "ended"),
    [
        ("after_cursor_execute", "AS ours", False),
        ("before_cursor_execute", "pg_advisory_xact_lock(", False),
        ("after_cursor_execute", "AS ours", True),
    ],
    ids=["past its FOUND", "before its turn", "past its FOUND, its user disabled"],
)
def test_a_first_retry_answers_the_job_with_its_key_once_it_has_its_turn_though_one_after_that_job_is_under_way(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    live_app: FastAPI,
    live_db: LiveDatabase,
    contract: Contract,
    when: str,
    at: str,
    ended: bool,
) -> None:
    """Review round 8 F01: with no images job, a first retry is past its FOUND (nothing) when another session's retry,
    reading the same version (the same key), queues its job and commits, and that job runs and ends, the image still
    not there; a third session's retry then reads the ended job as the latest and queues one after it. Once the first
    has its turn, the job with its key is answered (ADR-071 point 2): 202, the second's receipt, nothing queued. It
    answered 409 before: once it had its turn, AFTER_ANOTHER found the third's job under way after another latest.
    The closing check's C-F01: the first held also just before it takes its turn (TURN), the job with its key looked
    for only once the turn is had: looked for before the turn (nothing then), it would answer 409 the same way. The
    fix unit's round 1 F01: on the first's connection the turn is taken, then the job with its key looked for, once
    (looked for before the turn as well, and answered when found then, the first held past its FOUND would answer the
    same, never having taken its turn); and its user disabled as it is held past its FOUND, once it has its turn the
    credential is looked at again: 401, nothing queued, the job with its key not looked for."""
    _, made = first_retries(saver, site, run)
    again, _ = other_session(saver, live_app, live_db, contract)
    third, _ = other_session(saver, live_app, live_db, contract)
    found, found_on = threading.Event(), threading.Event()
    dialect = live_app.state.engine.dialect
    names = {
        str(resources.TURN.compile(dialect=dialect)): "TURN",
        str(resources.KEYED.compile(dialect=dialect)): "KEYED",
    }
    pids: dict[str, int] = {}
    ran: list[tuple[int, str]] = []

    def pausing(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if at in statement and not found.is_set():
            pids["first"] = cursor.connection.info.backend_pid
            found.set()  # the first's FOUND (nothing), or the first's TURN not yet run
            assert found_on.wait(30)

    def told(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if statement in names:  # every session's: the first's told apart by its backend below
            ran.append((cursor.connection.info.backend_pid, names[statement]))

    event.listen(live_app.state.engine, "after_cursor_execute", told)
    event.listen(live_app.state.engine, when, pausing)
    try:
        first = Background(lambda: refresh(as_a_browser(saver), made))
        assert found.wait(10)
        two = refresh(again, made)  # the same version read, the same key; to its commit
        run(structured=False)  # its job: the image still not there
        last = refresh(third, made)  # after the ended job, to its commit
        if ended:
            end(saver, "user")  # the first holds its session's row, not its user's
        found_on.set()
        one = first.finish()
    finally:
        found_on.set()
        event.remove(live_app.state.engine, when, pausing)
        event.remove(live_app.state.engine, "after_cursor_execute", told)
    assert code(one) == ((401, "unauthenticated") if ended else (202, ""))
    assert [two.status_code, last.status_code] == [202, 202]
    assert two.json() != last.json()
    if not ended:
        assert one.json() == two.json()
    assert [name for pid, name in ran if pid == pids["first"]] == (["TURN"] if ended else ["TURN", "KEYED"])
    rows = [(str(job), state, key) for job, state, _, key in jobs_of(saver)]
    assert [(job, state) for job, state, _ in rows] == [
        (two.json()["job_id"], "succeeded"),
        (last.json()["job_id"], "queued"),
    ]
    assert [key.rpartition(":after:")[2] for *_, key in rows] == ["none", two.json()["job_id"]]


def test_a_retry_answers_409_for_a_first_retry_s_job_committed_after_its_locks_though_it_ended_before_its_turn(
    saver: Saver, site: Site, run: Callable[..., None], live_app: FastAPI, live_db: LiveDatabase, contract: Contract
) -> None:
    """Review round 8 F03: as round 7 F01's, but the first's job commits after the third has its locks (the ended
    job's row alone: the first's was not committed) and before the third's FOUND, and it runs to its end, the image
    still not there, once the third is past its FOUND. FOUND saw it under way after another latest: 409, nothing
    queued (review round 1 F02: one under way, found after the locks). Without that, the third found nothing, and once
    it had its turn the first's job had ended (AFTER_ANOTHER found none): it queued one more after the ended job."""
    _, made = first_retries(saver, site, run)
    again, _ = other_session(saver, live_app, live_db, contract)
    third, _ = other_session(saver, live_app, live_db, contract)
    found, found_on = threading.Event(), threading.Event()
    armed, later, later_on = threading.Event(), threading.Event(), threading.Event()
    locked, locked_on = threading.Event(), threading.Event()
    seen, seen_on = threading.Event(), threading.Event()

    def pausing(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if "AS ours" in statement and not found.is_set():
            found.set()  # the first's FOUND: nothing
            assert found_on.wait(30)
        elif armed.is_set() and "SET created_at" in statement and not later.is_set():
            later.set()  # the first's job queued and made the latest (LATER), its transaction still open
            assert later_on.wait(30)
        elif later.is_set() and "type = 'images'" in statement and "FOR UPDATE" in statement and not locked.is_set():
            locked.set()  # the third's LOCK_IMAGES: the ended job's row, the first's job not committed
            assert locked_on.wait(30)
        elif locked.is_set() and "AS ours" in statement and not seen.is_set():
            seen.set()  # the third's FOUND, the first's job committed
            assert seen_on.wait(30)

    event.listen(live_app.state.engine, "after_cursor_execute", pausing)
    try:
        first = Background(lambda: refresh(as_a_browser(saver), made))
        assert found.wait(10)
        another_version_current(saver, made)
        two = refresh(again, made)  # to its commit: its FOUND and LATER are not paused
        run(structured=False)  # its job: the image still not there
        armed.set()
        found_on.set()
        assert later.wait(10)
        asked = Background(lambda: refresh(third, made))
        assert locked.wait(10)
        later_on.set()
        one = first.finish()  # its job committed, after the third's locks
        locked_on.set()
        assert seen.wait(10)
        run(structured=False)  # the first's job, as the third is past its FOUND: the image still not there
        ran = [(str(row[0]), row[1]) for row in jobs_of(saver)]
        seen_on.set()
        last = asked.finish()
    finally:
        found_on.set()
        later_on.set()
        locked_on.set()
        seen_on.set()
        event.remove(live_app.state.engine, "after_cursor_execute", pausing)
    assert [one.status_code, two.status_code] == [202, 202]
    assert ran == [(two.json()["job_id"], "succeeded"), (one.json()["job_id"], "succeeded")]
    assert code(last) == (409, "invalid_state")
    assert [(str(row[0]), row[1]) for row in jobs_of(saver)] == ran
