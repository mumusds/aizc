"""refreshResource's content target for images not fetched (T006 slice 10, ADR-071), against the live database and a
local site the test controls: a resource whose current version has images still missing, with their addresses, has an
images job queued after its latest, none of its own under way; once run, the images now there are archived. Anything
else is 409 invalid_state, with no job queued."""

from collections.abc import Callable
from typing import Any

import pytest
from conftest import Contract, LiveDatabase, browser, sign_in
from fastapi import FastAPI
from test_extract_job import admin, resource
from test_fetch import Site, reply
from test_fetch_job import alone, config, dns, engine, saver, site, sites
from test_images_job import JPEG, PNG, TEXT, current, images, images_jobs, requested, run, saved
from test_ingestions_api import Saver
from test_refresh_api import code, held, refresh

__all__ = ["alone", "config", "dns", "engine", "run", "saver", "site", "sites"]  # fixtures


def with_one_missing(saver: Saver, site: Site, run: Callable[..., None]) -> tuple[str, Any]:
    """An article whose first image was not there when its images job ran, and whose second was archived: its link
    and id."""
    site.routes["/q.png"] = reply(200, JPEG, TEXT)
    url = saved(saver, site, run, "/p.png", "/q.png")
    run()
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["missing", "archived"]
    return url, resource(saver, url)[0]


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
    again = Saver(page, sign_in(page, saver.account), saver.account, live_db, contract)
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (first,))  # both wait for the latest job's row
        asked = held(saver, holder, [lambda: refresh(saver, made), lambda: refresh(again, made)])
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
    run()
    made = {url: resource(saver, url)[0] for url in (done, none, placeholder, trashed, unversioned)}
    admin(saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", made[trashed])
    admin(saver, "UPDATE resources SET type = 'note', current_version_id = NULL WHERE id = %s", made[unversioned])
    before = jobs_of(saver)
    for url, resource_id in made.items():
        assert code(refresh(saver, resource_id)) == (409, "invalid_state"), url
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
