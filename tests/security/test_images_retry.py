"""refreshResource's content target for images not fetched (T006 slice 10, ADR-071), against the live database and a
local site the test controls: a resource whose current version has images still missing, with their addresses, not a
generated article, has an images job queued after its latest, none of its own and no structure job under way, of the
save its latest was of (cancelled with it); once run, the images now there are archived. Anything else is 409
invalid_state, with no job queued."""

import dataclasses
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from conftest import Contract, LiveDatabase, browser, sign_in
from fastapi import FastAPI
from sqlalchemy import Engine
from test_cancel_retry_api import cancel, end, issue
from test_content_api import as_a_browser_sees_it
from test_extract_job import FILLER, admin, resource
from test_fetch import Site, reply
from test_fetch_job import HTML, alone, config, dns, engine, link, saver, site, sites
from test_images_job import JPEG, PNG, TEXT, current, images, images_jobs, requested, run, save_of, saved
from test_ingestions_api import Saver
from test_refresh_api import code, held, refresh
from test_structure_job import structure_jobs

from app import pipeline, worker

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


def test_a_cancel_that_commits_while_a_retry_waits_for_the_save_makes_it_409(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-071 point 2: the retry takes the save of the latest images job before that job, as a cancel does; one that
    waited for a cancel reads the resource again after it, and finds it in the trash: nothing is queued."""
    _, made = with_one_missing(saver, site, run)
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", (save_of(saver),))  # as a cancel does
        (asked,) = held(saver, holder, [lambda: refresh(saver, made)])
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
