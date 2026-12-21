"""The images job (T006 slice 9, ADR-070) against the live database, the parsing child and a local site the test
controls: once a page's structure job ended, the images of its current version still missing are fetched, the ones
whose bytes are an image the reader shows kept as originals, and a new current version points at them; anything else
leaves the image missing, its address kept."""

import hashlib
import io
import json
import select
import socket
import threading
import time
import types
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any, cast

import psycopg
import pytest
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import OperationalError
from test_cancel_retry_api import Background, behind, blockers, cancel, issue, waiting
from test_egress import remote_allowed
from test_extract_job import FILLER, admin, resource, versions
from test_fetch import Site, reply
from test_fetch_job import HTML, alone, config, dns, engine, fetch_count, link, saver, site, sites, wait_until
from test_ingestions_api import Saver
from test_structure_job import Model, admin_retry, answer, fake, structure_jobs

from app import extracting, fetching, imaging, jobs, pipeline, storage, structuring, worker
from app.ai import egress, generate
from app.config import AppConfig
from app.content import canonical

__all__ = ["alone", "config", "dns", "engine", "fake", "remote_allowed", "saver", "site", "sites"]  # fixtures

PNG = b"\x89PNG\r\n\x1a\n" + b"a png"
JPEG = b"\xff\xd8\xff\xe0" + b"a jpeg"
TEXT = ("Content-Type", "text/plain")  # what the site says each image is: never believed


@pytest.mark.parametrize(
    ("data", "media_type"),
    [
        (PNG, "image/png"), (JPEG, "image/jpeg"), (b"GIF87a.", "image/gif"), (b"GIF89a.", "image/gif"),
        (b"RIFF\0\0\0\0WEBPVP8 ", "image/webp"), (b"RIFX\0\0\0\0WEBPVP8 ", None), (b"\0\0\0\x1cftypavif", "image/avif"),
        (b"\0\0\0\x1cftypavis", "image/avif"),
        (b"\x89PNG\r\n\x1a", None), (b"\xff\xd8", None), (b"GIF88a.", None), (b"RIFF\0\0\0\0WAVE", None),
        (b"\0\0\0\x1cftypheic", None), (b"\0\0\0\x1cmoovavif", None), (b"<svg xmlns='http://www.w3.org/2000/svg'/>",
                                                                       None),
        (b"", None),
    ],
)  # fmt: skip
def test_an_image_is_known_by_its_first_bytes(data: bytes, media_type: str | None) -> None:
    assert imaging.kind(data) == media_type


@pytest.fixture
def run(engine: Engine, config: AppConfig) -> Callable[..., None]:
    """Runs the save, fetch, extract and structure jobs (the model `asked`, else none), then (`imaged`) the images
    jobs, each until none is left to take now."""
    stages = [pipeline.HANDLERS, {pipeline.FETCH: fetching.handler(config, engine)},
              {extracting.EXTRACT: extracting.handler(config, engine)}]  # fmt: skip
    images = {imaging.IMAGES: imaging.handler(config, engine)}

    def go(imaged: bool = True, asked: Model | None = None, structured: bool = True) -> None:
        structures = {structuring.STRUCTURE: structuring.handler(config, engine, fake=asked or Model())}
        for handlers in [*stages, *([structures] if structured else []), *([images] if imaged else [])]:
            while worker.cycle(engine, handlers, timedelta(seconds=30)):
                pass

    return go


def saved(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    *sources: str,
    asked: Model | None = None,
    structured: bool = True,
) -> str:
    """An article with images at these addresses (a path: the site's) saved, read and (`structured`) structured, its
    images job queued, not run: its link."""
    shown = "".join(f'<p><img src="{link(site, src) if src.startswith("/") else src}" alt="图{n}"></p>'
                    for n, src in enumerate(sources))  # fmt: skip
    body = f"<html><body><article><h1>标题</h1>{shown}{FILLER}</article></body></html>"
    page = f"/page/{sum(path.startswith('/page/') for path in site.routes)}"  # a page of its own: another resource
    site.routes[page] = reply(200, body.encode(), HTML)
    url = link(site, page)
    saver.save(url)
    run(imaged=False, asked=asked, structured=structured)
    return url


def version(saver: Saver, version_id: Any) -> dict[str, Any]:
    (row,) = [found for found in versions(saver) if found[0] == version_id]
    names = ("id", "resource", "raw", "ast", "hash", "source", "parser", "pipeline", "fidelity", "cleaning", "status",
             "author")  # fmt: skip
    return dict(zip(names, row, strict=True))


def images(document: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(block["attrs"]) for block in canonical.walk(document["blocks"]) if block["type"] == "image"]


def current(saver: Saver, url: str) -> dict[str, Any]:
    return version(saver, resource(saver, url)[2])


def requested(site: Site) -> list[str]:
    return [path for _, path, _ in site.requests if not path.startswith("/page/")]


def image_artifacts(saver: Saver) -> list[tuple[Any, ...]]:
    return saver.rows(
        "SELECT id, media_type, sha256, state FROM artifacts WHERE workspace_id = %s AND media_type LIKE 'image/%%'",
        saver.account.workspace_id,
    )


def registered(saver: Saver, version_id: Any) -> set[tuple[str, str]]:
    rows = saver.rows("SELECT artifact_id, role FROM version_artifacts WHERE version_id = %s", version_id)
    return {(str(artifact), role) for artifact, role in rows}


def stored(saver: Saver, engine: Engine, config: AppConfig, artifact: Any) -> tuple[str, bytes]:
    with engine.begin() as conn:
        fetching._scope(conn, saver.account.workspace_id)
        found, data = storage.read(conn, config, saver.account.workspace_id, uuid.UUID(str(artifact)))
    return found.media_type, data


def save_of(saver: Saver) -> Any:
    """The workspace's one save."""
    ((ingestion,),) = saver.rows("SELECT id FROM ingestions WHERE workspace_id = %s", saver.account.workspace_id)
    return ingestion


def images_jobs(saver: Saver) -> list[tuple[Any, ...]]:
    return saver.rows(
        """SELECT state, payload, dedupe_key, ingestion_id, item_id FROM jobs
           WHERE workspace_id = %s AND type = 'images' ORDER BY created_at""",
        saver.account.workspace_id,
    )


def test_a_structure_job_ended_queues_the_images_job(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    """Review round 1 F01, F12: the job's payload is the structure job's version, its input (the structure job made
    another current here); a job of that job's save, its key after no images job."""
    url = saved(saver, site, run, "/p.png", structured=False)
    made, _, first, *_ = resource(saver, url)
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_3"]}, version=first))
    run(imaged=False, asked=fake)
    assert [state for _, state, *_ in structure_jobs(saver)] == ["succeeded"]
    assert resource(saver, url)[2] != first
    payload = {"resource_id": str(made), "version_id": str(first)}
    assert images_jobs(saver) == [("queued", payload, f"images:{first}:images/1:after:none", save_of(saver), None)]


def test_a_structure_job_failed_for_good_queues_it_too(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    fake.answers = ["not json", "not json"]
    url = saved(saver, site, run, "/p.png", asked=fake)
    made, _, first, *_ = resource(saver, url)
    assert [(state, code) for _, state, code, *_ in structure_jobs(saver)] == [("failed", "invalid_output")]
    assert images_jobs(saver) == [("queued", {"resource_id": str(made), "version_id": str(first)},
                                   f"images:{first}:images/1:after:none", save_of(saver), None)]  # fmt: skip


def test_a_structure_job_the_reaper_ends_queues_it_too(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """Review round 1 F12: a structure job whose last lease ran out, ended by the reaper, queues it as the worker's
    end does."""
    url = saved(saver, site, run, "/p.png", structured=False)
    made, _, first, *_ = resource(saver, url)
    ((job, *_),) = structure_jobs(saver)
    admin(saver, """UPDATE jobs SET state = 'running', attempt = max_attempts, lease_token = gen_random_uuid(),
                                    lease_expires_at = now() - interval '1 minute' WHERE id = %s""", job)  # fmt: skip
    jobs.reap(engine, uuid.UUID(str(saver.account.workspace_id)))
    assert [state for _, state, *_ in structure_jobs(saver)] == ["failed"]
    assert images_jobs(saver) == [("queued", {"resource_id": str(made), "version_id": str(first)},
                                   f"images:{first}:images/1:after:none", save_of(saver), None)]  # fmt: skip


def exhausted(*_: Any, **__: Any) -> Any:
    raise egress.Blocked("budget_exhausted")


def unavailable(*_: Any, **__: Any) -> Any:
    raise storage.StorageUnavailable


def no_model(*_: Any, **__: Any) -> Any:
    return generate.Skipped("no_model")


def unanswered(*_: Any, **__: Any) -> Any:
    raise egress.Blocked("timed_out")  # suggest.UNANSWERED: tried again while attempts are left


def raising(*_: Any, **__: Any) -> Any:
    raise RuntimeError("the call raised")


def library_row(saver: Saver, made: Any) -> tuple[Any, ...]:
    """The resource's current version, revision, library state and deletion time."""
    ((*row,),) = saver.rows(
        "SELECT current_version_id, revision, library_state, deleted_at FROM resources WHERE id = %s", made
    )
    return tuple(row)


def two_pages_one_failed(
    saver: Saver, site: Site, engine: Engine, fake: Model, monkeypatch: pytest.MonkeyPatch, run: Callable[..., None]
) -> tuple[str, str]:
    """A save of two pages with an image each: the first read and its structure job failed for good (no budget left),
    its images job queued; the second's page still to fetch, so the save is in progress. Its id and the first's link."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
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
    with monkeypatch.context() as patched:
        patched.setattr(generate, "step", exhausted)
        run(imaged=False, asked=fake)
    ((_, state, code, *_),) = structure_jobs(saver)
    assert (state, code) == ("failed", "budget_exhausted")
    assert [state for state, *_ in images_jobs(saver)] == ["queued"]
    return ingestion, url


@pytest.mark.parametrize("caller", ["may delete", "may only save"])
def test_the_images_job_is_cancelled_with_its_save(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, fake: Model, monkeypatch: pytest.MonkeyPatch,
    caller: str,
) -> None:  # fmt: skip
    """Review round 1 F01, ADR-040: a save of two pages, the first read and its structure job failed for good (its
    images job queued), the second's page still to fetch, is in progress; its cancel, by a caller that may delete or one
    that may only save, cancels the images job as the save's other jobs: nothing is fetched, no version written. The
    structure job an administrator retries after the cancel ends and queues none."""
    ingestion, url = two_pages_one_failed(saver, site, engine, fake, monkeypatch, run)
    ((job, *_),) = structure_jobs(saver)
    first = resource(saver, url)[2]
    headers = issue(saver, ["ingest:write"])[1] if caller == "may only save" else None
    assert cancel(saver, ingestion, headers).status_code == 200
    before = resource(saver, url)[2:4]  # in the trash when the caller may delete: its revision one more
    assert before[0] == first
    run(asked=fake)
    assert [state for state, *_ in images_jobs(saver)] == ["cancelled"]
    assert requested(site) == [] and image_artifacts(saver) == []
    assert resource(saver, url)[2:4] == before
    admin_retry(saver, job)
    run(asked=fake)
    assert [state for _, state, *_ in structure_jobs(saver)] == ["succeeded"]
    assert [state for state, *_ in images_jobs(saver)] == ["cancelled"]


@pytest.mark.parametrize("caller", ["may delete", "may only save"])
def test_an_images_job_of_a_cancelled_save_an_administrator_retries_does_nothing(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, fake: Model, monkeypatch: pytest.MonkeyPatch,
    caller: str,
) -> None:  # fmt: skip
    """Review round 2 F01, ADR-040: the images job of a save in progress failed for good (the store unavailable, its one
    attempt spent); the save is cancelled, by a caller that may delete or one that may only save, which leaves a job
    failed for good as it was; an administrator retries the images job after. It ends succeeded having done nothing:
    no image asked for again or counted, nothing stored, no version, the resource as the cancel left it (in the trash,
    its revision one more, when the caller may delete)."""
    ingestion, url = two_pages_one_failed(saver, site, engine, fake, monkeypatch, run)
    (job,) = images_job_ids(saver)
    admin(saver, "UPDATE jobs SET max_attempts = 1 WHERE id = %s", job)
    with monkeypatch.context() as patched:
        patched.setattr(storage, "put", unavailable)
        run(asked=fake)
    assert images_jobs_coded(saver) == [("failed", worker.HANDLER_ERROR)]
    assert requested(site) == ["/p.png"]
    headers = issue(saver, ["ingest:write"])[1] if caller == "may only save" else None
    assert cancel(saver, ingestion, headers).status_code == 200
    assert images_jobs_coded(saver) == [("failed", worker.HANDLER_ERROR)]  # left as it was
    made = resource(saver, url)[0]
    before, made_before, counted = library_row(saver, made), len(versions(saver)), fetch_count(saver)
    assert (before[2] == "deleted") == (caller == "may delete")
    admin_retry(saver, job)
    run(asked=fake)
    assert images_jobs_coded(saver) == [("succeeded", None)]
    assert requested(site) == ["/p.png"] and fetch_count(saver) == counted
    assert image_artifacts(saver) == [] and len(versions(saver)) == made_before
    assert library_row(saver, made) == before


def test_the_images_write_back_takes_its_save_s_row_first_as_a_cancel_does(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 2 F02, ADR-040: every transition that ends an images job takes its save's row (FOR SHARE) first,
    before its write-back and its job's row, in the order a cancel takes its rows (the save's, its jobs', the resources
    it made). A cancel that holds the save's row as the write-back begins is waited for, the write-back holding nothing
    the cancel takes next (the job's row, the resource's: taken here without waiting); once the cancel committed, the
    job's lease cleared, the write-back is refused: the job cancelled, nothing stored, no version. Taking the resource
    first, it would hold it while the cancel waited for it. Review round 3 F01: the lease is checked again once the
    save's row is taken, before the write-back: no image is put in storage (a rollback leaves what was put there), and
    the write-back does not begin (it sends nothing of its own: the structure jobs' rows not asked for)."""
    url = saved(saver, site, run, "/a.png")
    made, _, first, *_ = resource(saver, url)
    ingestion = save_of(saver)
    (job,) = images_job_ids(saver)
    put, puts = storage.put, []

    def counting(*args: Any, **kwargs: Any) -> Any:
        puts.append(args[3:4])
        return put(*args, **kwargs)

    monkeypatch.setattr(storage, "put", counting)
    free: list[Any] = []
    locked = threading.Event()
    holding: list[Background] = []

    def cancelling() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", (ingestion,))
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            locked.set()
            wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "never waited")
            free.extend(holder.execute("SELECT id FROM jobs WHERE id = %s FOR UPDATE SKIP LOCKED", (job,)).fetchall())
            free.extend(
                holder.execute("SELECT id FROM resources WHERE id = %s FOR UPDATE SKIP LOCKED", (made,)).fetchall()
            )
            holder.execute("UPDATE ingestions SET state = 'cancelled' WHERE id = %s", (ingestion,))
            holder.execute(
                "UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL WHERE id = ANY(%s)",
                ([row[0] for row in free],),
            )

    def image_then_cancel(out: io.BufferedIOBase) -> None:
        holding.append(Background(cancelling))
        assert locked.wait(10)
        out.write(reply(200, PNG, TEXT))

    site.routes["/a.png"] = image_then_cancel
    began: list[bool] = []

    def beginning(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        if sent(context, imaging.LOCK_STRUCTURING):
            began.append(True)

    event.listen(engine, "after_cursor_execute", beginning)
    try:
        run()
    finally:
        event.remove(engine, "after_cursor_execute", beginning)
    holding[0].finish()
    assert began == []  # the write-back's first statement never sent
    assert free == [(job,), (made,)]
    assert images_jobs_coded(saver) == [("cancelled", None)]
    assert resource(saver, url)[2] == first and len(versions(saver)) == 1 and image_artifacts(saver) == []
    assert puts == []  # nothing put in storage either


def admin_cancel(saver: Saver, job: Any) -> None:
    """An administrator's cancel of one job (adminCancelJob: admin_job_action, which takes the job's row only)."""
    with saver.db.admin() as su:
        su.execute("SELECT set_config('app.instance_admin', 'on', false)")
        su.execute("SELECT * FROM admin_job_action(%s, 'cancel')", (job,))


def test_an_administrator_s_cancel_while_the_write_back_waits_for_the_resource_stores_nothing(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 4 F01: the write-back waits for the resource's row (another transaction holds it) and an
    administrator cancels the images job meanwhile, alone (admin_job_action takes its row only, not the save's). Once
    the resource is free, the write-back takes the job's row and finds the lease gone before anything is stored: no
    `storage.put`, no version, the job cancelled. With the lease checked only before those waits, it would store the
    image and be rolled back at its last statement, the file left in storage."""
    url = saved(saver, site, run, "/a.png")
    made, _, first, *_ = resource(saver, url)
    (job,) = images_job_ids(saver)
    put, puts = storage.put, []

    def counting(*args: Any, **kwargs: Any) -> Any:
        puts.append(args[3:4])
        return put(*args, **kwargs)

    monkeypatch.setattr(storage, "put", counting)
    locked = threading.Event()
    holding: list[Background] = []

    def holding_the_resource() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            locked.set()
            wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "never waited")
            admin_cancel(saver, job)  # committed in its own transaction while the write-back waits

    def image_then_hold(out: io.BufferedIOBase) -> None:
        holding.append(Background(holding_the_resource))
        assert locked.wait(10)
        out.write(reply(200, PNG, TEXT))

    site.routes["/a.png"] = image_then_hold
    run()
    holding[0].finish()
    assert images_jobs_coded(saver) == [("cancelled", None)]
    assert resource(saver, url)[2] == first and len(versions(saver)) == 1 and image_artifacts(saver) == []
    assert puts == []


@pytest.mark.parametrize("there", ["an image to store", "the key's version"])
def test_a_lease_given_up_while_the_write_back_waits_for_the_resource_stores_nothing(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig,
    monkeypatch: pytest.MonkeyPatch, there: str,
) -> None:  # fmt: skip
    """Review round 4 F01: the heartbeat gives the lease up (`lost`, the database still holding it) while the
    write-back waits for the resource's row: once that is free, the write-back finds it given up before anything is
    stored: LeaseLost, no `storage.put`, no version (the worker's own look at `lost` comes only before the write-back
    and right before the commit). Round 5's look before each image is stored would find it too with an image to
    store; with the key's version there (made current as it was made, nothing to store, review round 1 F05) only the
    look under the job's row does: that version is not made current."""
    site.routes["/a.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/a.png")
    made, _, first, *_ = resource(saver, url)
    if there == "the key's version":
        run()  # a.png archived in a version of the first's key, then the first made current again
        admin(saver, "UPDATE resources SET current_version_id = %s WHERE id = %s", first, made)
        queued_again(saver, engine, made, first)
    asked, made_before, stored_before = requested(site), len(versions(saver)), image_artifacts(saver)
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    lost, locked = threading.Event(), threading.Event()
    outcome = imaging.run(engine, config, job, lost)
    assert isinstance(outcome, worker.Done) and outcome.write is not None
    assert requested(site) == asked + (["/a.png"] if there == "an image to store" else [])
    put, puts = storage.put, []

    def counting(*args: Any, **kwargs: Any) -> Any:
        puts.append(args[3:4])
        return put(*args, **kwargs)

    monkeypatch.setattr(storage, "put", counting)

    def hold() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            locked.set()
            wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "never waited")
            lost.set()

    holding = Background(hold)
    raised: list[type[BaseException]] = []
    try:
        assert locked.wait(10)
        try:
            jobs.complete(engine, job, outcome.write)
        except jobs.LeaseLost as error:
            raised.append(type(error))
    finally:
        holding.finish()
    assert raised == [jobs.LeaseLost]
    assert puts == []
    assert resource(saver, url)[2] == first
    assert len(versions(saver)) == made_before and image_artifacts(saver) == stored_before


def until(condition: Callable[[], bool]) -> bool:
    """Whether `condition` holds within ten seconds (polled), for a test that asserts it once it is known."""
    deadline = time.monotonic() + 10
    while not condition():
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
    return True


def test_an_administrator_s_cancel_under_way_as_the_write_back_takes_the_job_s_row_is_waited_for(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 5 F03: an administrator's cancel of the images job takes its row (FOR UPDATE) while the write-back
    waits for the resource's row, and has not committed when the resource is free. The write-back waits for it at the
    job's row (it takes the row, HOLD_JOB, before it checks the lease) and, once it commits, finds the job cancelled
    before anything is stored: no `storage.put`, no version. With the lease checked without the row, it would read the
    lease as it was before the cancel, store the image, and be rolled back at its last statement, the file left."""
    url = saved(saver, site, run, "/a.png")
    made, _, first, *_ = resource(saver, url)
    (job,) = images_job_ids(saver)
    put, puts = storage.put, []

    def counting(*args: Any, **kwargs: Any) -> Any:
        puts.append(args[3:4])
        return put(*args, **kwargs)

    monkeypatch.setattr(storage, "put", counting)
    locked = threading.Event()
    holding: list[Background] = []
    waited: list[bool] = []

    def holding_then_cancelling() -> None:
        with saver.db.admin() as canceller:
            canceller.autocommit = False
            with saver.db.admin() as holder, holder.transaction():
                holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
                ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
                locked.set()
                wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "never waited")
                canceller.execute("SELECT set_config('app.instance_admin', 'on', true)")
                canceller.execute("SELECT * FROM admin_job_action(%s, 'cancel')", (job,))  # its row, not committed
                ((cancelling,),) = canceller.execute("SELECT pg_backend_pid()").fetchall()
            # the resource is free: the write-back takes it, then waits for the cancel at the job's row
            waited.append(until(lambda: any(cancelling in blockers(saver, waiter) for waiter in waiting(saver))))
            canceller.commit()

    def image_then_hold(out: io.BufferedIOBase) -> None:
        holding.append(Background(holding_then_cancelling))
        assert locked.wait(10)
        out.write(reply(200, PNG, TEXT))

    site.routes["/a.png"] = image_then_hold
    run()
    holding[0].finish()
    assert waited == [True]
    assert puts == []  # the cancel seen before anything was stored
    assert images_jobs_coded(saver) == [("cancelled", None)]
    assert resource(saver, url)[2] == first and len(versions(saver)) == 1 and image_artifacts(saver) == []


class Taken(Exception):
    """A row's lock got by a probe, which lets it go at once (its transaction rolled back)."""


def test_the_heartbeat_renews_while_the_write_back_stores_and_an_administrator_waits(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 5 F01: from once the resource is taken to its commit, the write-back holds the job's row FOR KEY
    SHARE. As it stores an image, the heartbeat's renewal could take the row (FOR NO KEY UPDATE, as jobs.renew does):
    storing waits for other transactions' artifacts rows, and a lease not renewed meanwhile is given up. An
    administrator's action could not (FOR UPDATE, as admin_job_action takes it): it waits for the commit (review round
    5 F03, ADR-070 point 1). Then the image is kept, the job succeeds."""
    site.routes["/a.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/a.png")
    (job,) = images_job_ids(saver)
    put, could = storage.put, []
    taking = {  # the heartbeat's lock on the row, then an administrator's
        "NO KEY UPDATE": "SELECT 1 FROM jobs WHERE id = %s FOR NO KEY UPDATE NOWAIT",
        "UPDATE": "SELECT 1 FROM jobs WHERE id = %s FOR UPDATE NOWAIT",
    }

    def probing(*args: Any, **kwargs: Any) -> Any:
        with saver.db.admin() as other:
            for mode, statement in taking.items():
                try:
                    with other.transaction():  # rolled back as it leaves, a lock got or not
                        other.execute(statement, (job,))
                        raise Taken
                except Taken:
                    could.append((mode, True))
                except psycopg.errors.LockNotAvailable:
                    could.append((mode, False))
        return put(*args, **kwargs)

    monkeypatch.setattr(storage, "put", probing)
    run()
    assert could == [("NO KEY UPDATE", True), ("UPDATE", False)]
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived"]
    assert images_jobs_coded(saver) == [("succeeded", None)]


def test_a_lease_given_up_while_an_image_is_stored_stores_no_other(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Review round 5 F01: the heartbeat gives the lease up (`lost`) as the write-back stores the first of two images
    (storing may wait for other transactions' artifacts rows): the second is not stored, LeaseLost, no version (the
    worker's own look at `lost` comes only right before the commit, after every image was stored)."""
    site.routes["/a.png"] = reply(200, PNG, TEXT)
    site.routes["/b.jpg"] = reply(200, JPEG, TEXT)
    url = saved(saver, site, run, "/a.png", "/b.jpg")
    _, _, first, *_ = resource(saver, url)
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    lost = threading.Event()
    outcome = imaging.run(engine, config, job, lost)
    assert isinstance(outcome, worker.Done) and outcome.write is not None
    assert requested(site) == ["/a.png", "/b.jpg"]
    put, puts = storage.put, []

    def given_up_meanwhile(*args: Any, **kwargs: Any) -> Any:
        puts.append(args[3:4])
        lost.set()  # as this one waited for an artifacts row
        return put(*args, **kwargs)

    monkeypatch.setattr(storage, "put", given_up_meanwhile)
    raised: list[type[BaseException]] = []
    try:
        jobs.complete(engine, job, outcome.write)
    except jobs.LeaseLost as error:
        raised.append(type(error))
    assert raised == [jobs.LeaseLost]
    assert puts == [(PNG,)]  # the first only
    assert resource(saver, url)[2] == first and len(versions(saver)) == 1 and image_artifacts(saver) == []


@pytest.mark.parametrize("how", ["no model", "no budget", "no reply, its last attempt", "raised, its last attempt"])
def test_a_structure_job_s_end_takes_its_save_s_row_first_as_a_cancel_does(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    """Review round 2 F03, ADR-040: however a structure job ends with nothing of its own to write back (no model: done;
    no budget: failed; a model that does not answer, or a call that raises, at its last attempt: failed), its save's
    row is taken first (FOR SHARE), before the job's, which its end takes and then refers to the save in the images
    job it queues. A cancel holding the save's row is waited for, the end holding nothing the cancel takes next (the
    job's row: taken here without waiting); once the cancel committed, the job's lease cleared, the end is refused:
    the job cancelled, no images job queued. Taking the job's row first, the end would wait for the save's row while
    the cancel waited for the job's."""
    url = saved(saver, site, run, "/p.png", structured=False)
    ingestion = save_of(saver)
    ((job, *_),) = structure_jobs(saver)
    admin(saver, "UPDATE jobs SET max_attempts = 1 WHERE id = %s", job)
    monkeypatch.setattr(generate, "step", {"no model": no_model, "no budget": exhausted,
                                           "no reply, its last attempt": unanswered,
                                           "raised, its last attempt": raising}[how])  # fmt: skip
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", (ingestion,))
        ending = behind(saver, holder, lambda: run(imaged=False, asked=fake))
        free = holder.execute("SELECT id FROM jobs WHERE id = %s FOR UPDATE SKIP LOCKED", (job,)).fetchall()
        holder.execute("UPDATE ingestions SET state = 'cancelled' WHERE id = %s", (ingestion,))
        holder.execute(
            "UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL WHERE id = ANY(%s)",
            ([row[0] for row in free],),
        )  # the job's row, when it was free: held by the end, the cancel would wait for it, as it waits for the save
    ending.finish()
    assert free == [(job,)]
    assert [row[1:3] for row in structure_jobs(saver)] == [("cancelled", None)]
    assert images_jobs(saver) == [] and resource(saver, url)[1] == "ready"


def test_the_reaper_takes_a_structure_job_s_save_s_row_first(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 2 F03: the reaper, ending a structure job whose last lease ran out, takes its save's row first too,
    before the job's (its waits bounded by REAP_LOCK_TIMEOUT: 10 s here, so that the wait shows). A transaction that
    holds the save's row finds the job's row free; once it let go, the job ends failed and queues the images job."""
    url = saved(saver, site, run, "/p.png", structured=False)
    ingestion = save_of(saver)
    ((job, *_),) = structure_jobs(saver)
    admin(saver, """UPDATE jobs SET state = 'running', attempt = max_attempts, lease_token = gen_random_uuid(),
                                    lease_expires_at = now() - interval '1 minute' WHERE id = %s""", job)  # fmt: skip
    monkeypatch.setattr(jobs, "REAP_LOCK_TIMEOUT", text("SET LOCAL lock_timeout = '10s'"))
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", (ingestion,))
        reaping = behind(saver, holder, lambda: jobs.reap(engine, uuid.UUID(str(saver.account.workspace_id))))
        free = holder.execute("SELECT id FROM jobs WHERE id = %s FOR UPDATE SKIP LOCKED", (job,)).fetchall()
    assert reaping.finish() == [job]
    assert free == [(job,)]
    assert [row[1] for row in structure_jobs(saver)] == ["failed"]
    assert [state for state, *_ in images_jobs(saver)] == ["queued"] and resource(saver, url)[1] == "ready"


@pytest.mark.parametrize("when", ["before it runs", "while it fetches"])
def test_images_wait_for_a_structure_job_an_administrator_retried(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch, when: str
) -> None:
    """Review round 1 F08: a structure job failed for good (no budget left) queued the images job; an administrator
    retries it. While it is under way the images job writes nothing (fetching nothing when it is under way before it
    runs); its end queues another images job, after the first, which archives the images in the version the structure
    job made."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    with monkeypatch.context() as patched:
        patched.setattr(generate, "step", exhausted)
        url = saved(saver, site, run, "/p.png", asked=fake)
    first = resource(saver, url)[2]
    ((job, state, code, *_),) = structure_jobs(saver)
    assert (state, code) == ("failed", "budget_exhausted")

    def retried_then_image(out: io.BufferedIOBase) -> None:
        admin_retry(saver, job)
        out.write(reply(200, PNG, TEXT))

    if when == "before it runs":
        admin_retry(saver, job)
    else:
        site.routes["/p.png"] = retried_then_image
    run(structured=False)
    ((state, *_),) = images_jobs(saver)
    assert state == "succeeded" and resource(saver, url)[2] == first and len(versions(saver)) == 1
    assert requested(site) == ([] if when == "before it runs" else ["/p.png"])
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_3"]}, version=first))
    run(asked=fake)
    pipeline_of = f"{version(saver, first)['pipeline']} {structuring.PROMPT_VERSION}"
    structured = [found for found in versions(saver) if found[7] == pipeline_of]
    (_, later) = images_jobs(saver)
    after = images_job_ids(saver)[0]
    assert (later[0], later[2]) == ("succeeded", f"images:{first}:images/1:after:{after}")
    new = current(saver, url)
    assert [image["image_state"] for image in images(new["ast"])] == ["archived"]
    assert len(structured) == 1 and new["source"] == structured[0][4]


def under_way(saver: Saver, engine: Engine, job: Any, state: str) -> None:
    """The structure job, failed for good, retried by an administrator and then under way as `state`: taken by a
    worker (running, its lease held, not ended), waiting for another attempt, or waiting for a connector."""
    admin_retry(saver, job)
    if state == "running":
        taken = jobs.claim(engine, saver.account.workspace_id, [structuring.STRUCTURE])
        assert taken is not None and taken.id == job
    else:
        admin(saver, "UPDATE jobs SET state = %s WHERE id = %s", state, job)


@pytest.mark.parametrize("when", ["before it runs", "while it fetches"])
@pytest.mark.parametrize("state", ["running", "retry_wait", "blocked"])
def test_images_write_nothing_while_the_retried_structure_job_is_under_way(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, fake: Model, monkeypatch: pytest.MonkeyPatch,
    state: str, when: str,
) -> None:  # fmt: skip
    """Review round 2 F07: the structure job an administrator retried is under way otherwise than queued (a worker took
    it, its lease held; it waits for another attempt; it waits for a connector), before the images job runs or while it
    fetches: the images job writes nothing (fetching nothing when it is so before it runs) and succeeds."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    with monkeypatch.context() as patched:
        patched.setattr(generate, "step", exhausted)
        url = saved(saver, site, run, "/p.png", asked=fake)
    before = resource(saver, url)[2:4]
    ((job, *_),) = structure_jobs(saver)

    def under_way_then_image(out: io.BufferedIOBase) -> None:
        under_way(saver, engine, job, state)
        out.write(reply(200, PNG, TEXT))

    if when == "before it runs":
        under_way(saver, engine, job, state)
    else:
        site.routes["/p.png"] = under_way_then_image
    run(structured=False)
    assert images_jobs_coded(saver) == [("succeeded", None)]
    assert resource(saver, url)[2:4] == before and len(versions(saver)) == 1 and image_artifacts(saver) == []
    assert requested(site) == ([] if when == "before it runs" else ["/p.png"])
    assert [row[1] for row in structure_jobs(saver)] == [state]


def test_a_structure_job_under_way_is_not_held_while_the_write_back_waits_for_the_resource(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig, fake: Model,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Review round 6 F01: the structure job an administrator retried is taken by a worker (running, its lease held)
    once the images are fetched, and another transaction holds the resource's row as the write-back comes. The
    write-back ends at the structure job's row, read under way as it is locked (LOCK_STRUCTURING), before it waits for
    the resource: the structure job's heartbeat renews its lease meanwhile, waiting for nothing; the images job
    succeeds and writes nothing. Locking that row and then waiting for the resource, the write-back held the renewal
    (FOR NO KEY UPDATE, against its FOR SHARE) until the resource was let go: past the lease, the structure job's
    answer was lost. Review round 7 F04: the write-back ends while the resource is still held, its row never asked
    for (LOCK_RESOURCE not sent): waiting for it, then ended by STRUCTURING under it, it read the same."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    with monkeypatch.context() as patched:
        patched.setattr(generate, "step", exhausted)
        url = saved(saver, site, run, "/p.png", asked=fake)
    made, _, first, *_ = resource(saver, url)
    ((structure, *_),) = structure_jobs(saver)
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    outcome = imaging.run(engine, config, job, threading.Event())
    assert isinstance(outcome, worker.Done) and outcome.write is not None
    write = outcome.write
    admin_retry(saver, structure)
    taken = jobs.claim(engine, saver.account.workspace_id, [structuring.STRUCTURE])
    assert taken is not None and taken.id == structure
    locked, release = threading.Event(), threading.Event()
    resource_asked: list[bool] = []

    def asking(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        if sent(context, imaging.LOCK_RESOURCE):
            resource_asked.append(True)

    def hold() -> None:
        with saver.db.admin() as holding, holding.transaction():
            holding.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
            locked.set()
            release.wait(20)

    renewed: list[Any] = []
    threads = [Background(hold)]
    event.listen(engine, "before_cursor_execute", asking)
    try:
        assert locked.wait(10)
        writing = Background(lambda: jobs.complete(engine, job, write))
        threads.append(writing)
        wait_until(lambda: not writing.is_alive(), "the write-back did not end while the resource was held")
        threads.append(Background(lambda: renewed.append(jobs.renew(engine, taken))))
        wait_until(lambda: bool(renewed) or bool(waiting(saver)), "the renewal neither ended nor waited")
        assert renewed  # with no wait for the write-back
    finally:
        release.set()
        for each in threads:
            each.finish()
        event.remove(engine, "before_cursor_execute", asking)
    assert resource_asked == []
    assert images_jobs_coded(saver) == [("succeeded", None)]
    assert resource(saver, url)[2] == first and len(versions(saver)) == 1 and image_artifacts(saver) == []
    assert [row[1] for row in structure_jobs(saver)] == ["running"]


def test_a_structure_job_under_way_renews_and_ends_while_the_write_back_waits_for_its_own_job_s_row(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig, fake: Model,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Review round 7 F01: the write-back ends at a structure job under way (LOCK_STRUCTURING), then takes its own
    job's row before it commits (jobs.LOCK), which an administrator's action holds, not committed yet
    (admin_job_action takes it FOR UPDATE). Meanwhile the structure job's heartbeat renews its lease and the job ends,
    waiting for nothing: the write-back holds its row FOR KEY SHARE, not FOR SHARE as before, which held the renewal
    (FOR NO KEY UPDATE) until the administrator's transaction ended. Then the images job succeeds, writing nothing,
    and the images are queued again, as the structure job's end queues them (point 1). Review round 8 F03: whether
    the renewal and the end are done is taken as it is while the write-back waits, not read once it is let go."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    with monkeypatch.context() as patched:
        patched.setattr(generate, "step", exhausted)
        url = saved(saver, site, run, "/p.png", asked=fake)
    first = resource(saver, url)[2]
    ((structure, *_),) = structure_jobs(saver)
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    outcome = imaging.run(engine, config, job, threading.Event())
    assert isinstance(outcome, worker.Done) and outcome.write is not None
    write = outcome.write
    admin_retry(saver, structure)
    taken = jobs.claim(engine, saver.account.workspace_id, [structuring.STRUCTURE])
    assert taken is not None and taken.id == structure
    locked, release = threading.Event(), threading.Event()
    holder: list[int] = []

    def hold() -> None:
        with saver.db.admin() as holding, holding.transaction():
            holding.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (job.id,))  # as admin_job_action takes it
            ((pid,),) = holding.execute("SELECT pg_backend_pid()").fetchall()
            holder.append(pid)
            locked.set()
            release.wait(20)

    renewed: list[Any] = []
    ended: list[bool] = []
    threads = [Background(hold)]
    try:
        assert locked.wait(10)
        writing = Background(lambda: jobs.complete(engine, job, write))
        threads.append(writing)
        wait_until(
            lambda: any(holder[0] in blockers(saver, each) for each in waiting(saver)),
            "the write-back did not wait for its own job's row",
        )
        threads.append(Background(lambda: renewed.append(jobs.renew(engine, taken))))
        wait_until(lambda: bool(renewed) or len(waiting(saver)) > 1, "the renewal neither ended nor waited")

        def end() -> None:
            jobs.complete(engine, taken)
            ended.append(True)

        threads.append(Background(end))
        wait_until(lambda: bool(ended) or len(waiting(saver)) > 1, "the structure job's end neither ended nor waited")
        meanwhile = (bool(renewed), bool(ended), writing.is_alive())  # as they were then (review round 8 F03)
    finally:
        release.set()
        for each in threads:
            each.finish()
    assert meanwhile == (True, True, True)  # both with no wait, as the write-back still waited
    assert [row[1] for row in structure_jobs(saver)] == ["succeeded"]
    assert images_jobs_coded(saver) == [("succeeded", None), ("queued", None)]  # the end's, after the first
    assert resource(saver, url)[2] == first and len(versions(saver)) == 1 and image_artifacts(saver) == []


@pytest.mark.parametrize("state", ["queued", "failed"])
def test_a_structure_job_queued_while_the_write_back_waits_for_the_resource_is_seen_under_it(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig,
    monkeypatch: pytest.MonkeyPatch, state: str,
) -> None:  # fmt: skip
    """Review round 7 F04: a structure job of the resource queued once the write-back has locked its structure jobs
    (none under way then: LOCK_STRUCTURING reads none) is seen under the resource's lock (read again there): nothing is
    stored, the current version stays, the image is still missing; the images job succeeds. Review round 8 F04: it is
    queued as the write-back waits for the resource (the transaction that holds it queues the job and commits), so a
    look before the resource's lock would miss it. Review round 8 F02: one failed by then (its attempts over, with no
    write-back) is not under way, and LOCK_STRUCTURING did not lock it: an administrator's retry of it would not wait
    for the write-back, so the write-back ends there too."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/p.png")
    made, _, first, *_ = resource(saver, url)
    ((structure, ended, *_),) = structure_jobs(saver)
    assert ended in ("succeeded", "failed")  # ended: LOCK_STRUCTURING ends nothing here
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    outcome = imaging.run(engine, config, job, threading.Event())
    assert isinstance(outcome, worker.Done) and outcome.write is not None
    write = outcome.write
    stored: list[bool] = []
    put = storage.put

    def putting(*args: Any, **kwargs: Any) -> Any:
        stored.append(True)
        return put(*args, **kwargs)

    monkeypatch.setattr(storage, "put", putting)
    locked, queue = threading.Event(), threading.Event()
    holder: list[int] = []

    def hold() -> None:
        with saver.db.admin() as holding, holding.transaction():
            holding.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
            ((pid,),) = holding.execute("SELECT pg_backend_pid()").fetchall()
            holder.append(pid)
            locked.set()
            assert queue.wait(20)
            holding.execute(
                """INSERT INTO jobs(workspace_id, ingestion_id, type, payload, dedupe_key, state)
                   SELECT workspace_id, ingestion_id, type, payload, dedupe_key || ':again', %s
                   FROM jobs WHERE id = %s""",
                (state, structure),
            )

    threads = [Background(hold)]
    try:
        assert locked.wait(10)
        threads.append(Background(lambda: jobs.complete(engine, job, write)))
        wait_until(
            lambda: any(holder[0] in blockers(saver, each) for each in waiting(saver)),
            "the write-back did not wait for the resource",
        )
    finally:
        queue.set()
        for each in threads:
            each.finish()
    assert stored == []
    assert [row[1] for row in structure_jobs(saver)] == [ended, state]
    assert images_jobs_coded(saver) == [("succeeded", None)]
    assert resource(saver, url)[2] == first and len(versions(saver)) == 1 and image_artifacts(saver) == []
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["missing"]


def test_an_administrator_s_retry_of_the_structure_job_waits_for_the_images_write_back(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 2 F04: the write-back locks the resource's structure jobs that may be under way again, a failed one
    too, before the resource, and holds them to its commit: an administrator's retry of the structure job that comes
    as the images are stored waits for the write-back (the job still failed meanwhile), then queues it; it runs on a
    version no longer current, so it asks nothing and makes nothing, and the version the images job made stays."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    with monkeypatch.context() as patched:
        patched.setattr(generate, "step", exhausted)
        url = saved(saver, site, run, "/p.png", asked=fake)
    first = resource(saver, url)[2]
    ((job, *_),) = structure_jobs(saver)
    storing, go_on = threading.Event(), threading.Event()
    put = storage.put

    def pausing(*args: Any, **kwargs: Any) -> Any:
        storing.set()
        assert go_on.wait(10)
        return put(*args, **kwargs)

    monkeypatch.setattr(storage, "put", pausing)
    imaging_run = Background(lambda: run(structured=False))
    try:
        assert storing.wait(10)
        retrying = Background(lambda: admin_retry(saver, job))
        wait_until(lambda: not retrying.is_alive() or bool(waiting(saver)), "the retry neither ended nor waited")
        meanwhile = ([row[1] for row in structure_jobs(saver)], retrying.is_alive())
    finally:
        go_on.set()
        imaging_run.finish()
    retrying.finish()
    assert meanwhile == (["failed"], True)
    archived = resource(saver, url)[2]
    assert archived != first and [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived"]
    run(asked=fake)
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)] and fake.calls == []
    assert resource(saver, url)[2] == archived


def test_the_images_write_back_takes_the_structure_jobs_rows_before_the_resource_s(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 3 F04: the write-back locks the resource's structure jobs that may be retried before the resource
    (ADR-070 point 3; a structure job's own write-back locks its row, then the resource). Another transaction holds the
    failed structure job's row as the image is fetched: the write-back waits for it, holding nothing of the resource
    (taken here without waiting); once it is let go, the write-back goes on and the image is archived."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    with monkeypatch.context() as patched:
        patched.setattr(generate, "step", exhausted)
        url = saved(saver, site, run, "/p.png", asked=fake)
    made, _, first, *_ = resource(saver, url)
    ((structure, *_),) = structure_jobs(saver)
    free: list[Any] = []
    locked = threading.Event()
    holding: list[Background] = []

    def holding_the_structure_job() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (structure,))
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            locked.set()
            wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "never waited")
            free.extend(
                holder.execute("SELECT id FROM resources WHERE id = %s FOR UPDATE SKIP LOCKED", (made,)).fetchall()
            )

    def image_while_held(out: io.BufferedIOBase) -> None:
        holding.append(Background(holding_the_structure_job))
        assert locked.wait(10)
        out.write(reply(200, PNG, TEXT))

    site.routes["/p.png"] = image_while_held
    run(structured=False)
    holding[0].finish()
    assert free == [(made,)]
    archived = resource(saver, url)[2]
    assert archived != first and [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived"]


def test_each_image_has_its_own_time_within_fetch_time(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 3 F05, ADR-070 point 2 step 4: an image's request has TIMEOUT at most, whatever FETCH_TIME leaves.
    TIMEOUT 1 s, FETCH_TIME 10 s: the first image answers after 2 s and is left missing; the next is asked for and
    archived; both counted, the job succeeds."""

    def slow(out: io.BufferedIOBase) -> None:
        time.sleep(2)  # past TIMEOUT below, well within FETCH_TIME
        out.write(reply(200, PNG, TEXT))

    site.routes["/slow.png"] = slow
    site.routes["/after.png"] = reply(200, JPEG, TEXT)
    monkeypatch.setattr(imaging, "TIMEOUT", 1.0)
    monkeypatch.setattr(imaging, "FETCH_TIME", 10.0)
    url = saved(saver, site, run, "/slow.png", "/after.png")
    counted = fetch_count(saver)
    run()
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["missing", "archived"]
    assert requested(site) == ["/slow.png", "/after.png"]
    assert fetch_count(saver) == counted + 2
    assert images_jobs_coded(saver) == [("succeeded", None)]


COUNT_SENDS = (("wait", imaging.BOUND), ("counter", fetching.COUNT), ("job", fetching.LOCK_JOB))


def sent(context: Any, clause: Any) -> bool:
    """Whether the statement an engine's cursor ran is `clause`, one of the app's text() statements."""
    compiled = getattr(context, "compiled", None)
    return compiled is not None and str(compiled.statement) == str(clause)


# What the count sends until the time runs out there: a wait's bound set, the counter's row, the job's row.
RUNS_OUT = {
    "the counter's row's bound": ["wait"],
    "the counter's row": ["wait", "counter"],
    "the job's row's bound": ["wait", "counter", "wait"],
    "the job's row": ["wait", "counter", "wait", "job"],
}


@pytest.mark.parametrize("after", list(RUNS_OUT))
def test_the_time_running_out_within_the_count_counts_nothing(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch, after: str
) -> None:
    """Review round 3 F02: the count looks at the time FETCH_TIME leaves before each wait and before it commits. The
    time runs out just as the counter's row, or the job's, is taken (both free, so no wait times out): no wait begins
    after that (the job's row not asked for once the time is up at the counter's), the count is rolled back, nothing
    asked for, the image left missing, the job succeeds. Review round 4 F02: the same when the time runs out as a
    wait's bound is set (its own round trip): that wait does not begin."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/p.png")
    counted = fetch_count(saver)
    real, ahead = time.monotonic, [0.0]
    monkeypatch.setattr(imaging, "time", types.SimpleNamespace(monotonic=lambda: real() + ahead[0]))
    seen: list[str] = []  # what the count sent, and where the time ran out

    def running_out(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        seen.extend(name for name, clause in COUNT_SENDS if sent(context, clause))
        if seen == RUNS_OUT[after] and not ahead[0]:
            ahead[0] = imaging.FETCH_TIME + 1  # the time is up as this statement returns
            seen.append("time up")

    event.listen(engine, "after_cursor_execute", running_out)
    try:
        run()
    finally:
        event.remove(engine, "after_cursor_execute", running_out)
    assert ahead[0] > 0  # the time did run out there
    assert seen == [*RUNS_OUT[after], "time up"]  # no bound set and no row asked for once the time is up
    assert requested(site) == [] and fetch_count(saver) == counted
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["missing"]
    assert images_jobs_coded(saver) == [("succeeded", None)]


def test_a_count_committed_as_the_time_runs_out_is_asked_for(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 3 F02: a request counted is asked for, with what was left as the count was decided (its last look
    before the commit). The time runs out as the count's transaction commits: the image is still asked for and kept,
    counted once, the job succeeds. Review round 4 F03: the job's row took all but 10 s of FETCH_TIME, so the request
    has those 10 s at most (less than TIMEOUT): what was left after both waits, not before the job's, nor after the
    commit."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/p.png")
    counted = fetch_count(saver)
    real, ahead = time.monotonic, [0.0]
    monkeypatch.setattr(imaging, "time", types.SimpleNamespace(monotonic=lambda: real() + ahead[0]))
    got, timeouts = imaging._got, []

    def timed(config: AppConfig, src: str, timeout: float, sending: Any) -> Any:
        timeouts.append(timeout)
        return got(config, src, timeout, sending)

    monkeypatch.setattr(imaging, "_got", timed)
    seen: list[str] = []

    def counting(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        seen.extend(name for name, clause in COUNT_SENDS if sent(context, clause))
        if seen == ["wait", "counter", "wait", "job"] and not ahead[0]:
            ahead[0] = imaging.FETCH_TIME - 10  # the job's row took all but 10 s

    def committing(conn: Any) -> None:
        if "job" in seen and ahead[0] < imaging.FETCH_TIME:
            ahead[0] = imaging.FETCH_TIME + 1  # the time is up as the count commits

    event.listen(engine, "after_cursor_execute", counting)
    event.listen(engine, "commit", committing)
    try:
        run()
    finally:
        event.remove(engine, "after_cursor_execute", counting)
        event.remove(engine, "commit", committing)
    assert ahead[0] > imaging.FETCH_TIME  # the time did run out there
    assert len(timeouts) == 1 and 0 < timeouts[0] <= 10 < imaging.TIMEOUT
    assert requested(site) == ["/p.png"] and fetch_count(saver) == counted + 1
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived"]
    assert images_jobs_coded(saver) == [("succeeded", None)]


def test_the_job_s_row_s_wait_has_what_the_counter_s_left(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 2 F05: each of the count's waits has a bound of its own (lock_timeout, and statement_timeout since
    review round 5 F02: imaging.BOUND; both read back as set on the count's connection, review round 6 F03: the bound
    asked for proved neither), what FETCH_TIME leaves as it begins. The counter's row takes half of
    FETCH_TIME (the clock moved on as it is taken): the job's row's wait has less than that half, not the counter's
    (with that, a wait past the end is rolled back only after it: the look before the commit of round 3 F02). Then the
    image is asked for and kept, the job succeeds."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/p.png")
    real, ahead = time.monotonic, [0.0]
    monkeypatch.setattr(imaging, "time", types.SimpleNamespace(monotonic=lambda: real() + ahead[0]))
    timeouts: list[str] = []  # the bound each statement the count sent was given
    settings: list[tuple[Any, ...]] = []  # each bound as set: lock_timeout, statement_timeout, and the bound
    waits: list[tuple[str, str]] = []  # each row the count asked for, with the bound in effect

    def waiting_for(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        if sent(context, imaging.BOUND):
            timeouts.append(parameters["left"])
            read = "SELECT current_setting('lock_timeout')::interval, current_setting('statement_timeout')::interval"
            settings.append((*cursor.connection.execute(read).fetchone(), parameters["left"]))
        elif sent(context, fetching.COUNT) and not waits:
            waits.append(("counter", timeouts[-1]))
            ahead[0] = imaging.FETCH_TIME / 2  # the counter's row took half the time
        elif sent(context, fetching.LOCK_JOB) and len(waits) == 1:
            waits.append(("job", timeouts[-1]))

    event.listen(engine, "after_cursor_execute", waiting_for)
    try:
        run()
    finally:
        event.remove(engine, "after_cursor_execute", waiting_for)
    assert [row for row, _ in waits] == ["counter", "job"]
    assert len(settings) == 2  # each wait's bound in effect for its locks and for its statement (review round 6 F03)
    for lock, whole, left in settings:
        assert lock == whole == timedelta(milliseconds=int(left.removesuffix("ms"))), (lock, whole, left)
    (_, first), (_, then) = waits
    half = imaging.FETCH_TIME * 1000 / 2
    assert int(then.removesuffix("ms")) < half < int(first.removesuffix("ms"))
    assert requested(site) == ["/p.png"]
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived"]
    assert images_jobs_coded(saver) == [("succeeded", None)]


def test_a_count_that_waits_for_the_table_then_the_row_ends_by_its_bound(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """Review round 5 F02: lock_timeout is timed per lock, and the count's statement takes two in turn: the counters'
    table's (another transaction holds it in SHARE mode for half the time left) and then the counter's row (another
    holds it past the end). The statement is bounded as a whole (statement_timeout, imaging.BOUND): it is cancelled
    once the time left is past, not after a second full wait for the row; nothing counted, None (the image not asked
    for). The row is let go about 10 s past the end in any case: a count with no bound at all gets it then and ends (its
    own look at the time leaves nothing counted), its statement not cancelled."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    saved(saver, site, run, "/p.png")
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    counted = fetch_count(saver)
    ended: list[str | None] = []  # how the count's statement ended, when it failed

    def failing(context: Any) -> None:
        if context.execution_context is not None and sent(context.execution_context, fetching.COUNT):
            ended.append(getattr(context.original_exception, "sqlstate", None))

    row_locked, locked, returned = threading.Event(), threading.Event(), threading.Event()

    def row_held() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM usage_counters WHERE workspace_id = %s FOR UPDATE",
                           (saver.account.workspace_id,))  # fmt: skip
            row_locked.set()
            returned.wait(13.0)  # till the count returns, or about 10 s past its end (3 s after it begins)

    def table_held() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("LOCK TABLE usage_counters IN SHARE MODE")
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            locked.set()
            wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "no count waited")
            time.sleep(1.5)  # half the time left: then the row is waited for

    event.listen(engine, "handle_error", failing)
    holding: list[Background] = []
    outcome: list[object] = []
    try:
        holding.append(Background(row_held))
        assert row_locked.wait(10)
        holding.append(Background(table_held))
        assert locked.wait(10)
        try:
            outcome.append(imaging._counted(engine, job, time.monotonic() + 3.0, threading.Event()))
        except OperationalError as error:  # inspected below
            outcome.append(getattr(error.orig, "sqlstate", None))
    finally:
        returned.set()
        for each in holding:
            each.finish()
        event.remove(engine, "handle_error", failing)
    assert outcome == [None]  # the time ran out: nothing counted, not raised
    assert ended == [imaging.QUERY_CANCELED]  # by its bound, not by a second lock_timeout of the row's (55P03)
    assert fetch_count(saver) == counted


@pytest.mark.parametrize("rollback", ["at once", "past the bound"])
def test_a_count_cancelled_before_its_bound_is_past_is_raised(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, rollback: str
) -> None:
    """Review round 5 F02: a statement of the count cancelled while its time is not past (not by its bound: an
    operator's pg_cancel_backend) is raised as it was before the bound, not taken as the time running out. Review round
    6 F02: told by when the error came back, not once the transaction is rolled back: with the rollback done past the
    bound (the database slow to answer it), the cancel is raised all the same."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    saved(saver, site, run, "/p.png")
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    counted = fetch_count(saver)
    locked = threading.Event()

    def cancelling() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM usage_counters WHERE workspace_id = %s FOR UPDATE",
                           (saver.account.workspace_id,))  # fmt: skip
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            locked.set()
            wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "no count waited")
            (count,) = [waiter for waiter in waiting(saver) if pid in blockers(saver, waiter)]
            holder.execute("SELECT pg_cancel_backend(%s)", (count,))

    end = time.monotonic() + (30.0 if rollback == "at once" else 5.0)

    def slow(conn: Any) -> None:
        time.sleep(max(0.0, end - time.monotonic()) + 0.5)  # done past the bound

    if rollback == "past the bound":
        event.listen(engine, "rollback", slow)
    holding = Background(cancelling)
    raised: list[str | None] = []
    try:
        assert locked.wait(10)
        try:
            imaging._counted(engine, job, end, threading.Event())
        except OperationalError as error:
            raised.append(getattr(error.orig, "sqlstate", None))
    finally:
        holding.finish()
        if rollback == "past the bound":
            event.remove(engine, "rollback", slow)
    assert raised == [imaging.QUERY_CANCELED]
    assert fetch_count(saver) == counted


@pytest.mark.parametrize("where", ["checkout", "commit"])
def test_a_cancel_of_anything_but_the_count_s_statements_is_raised(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, where: str
) -> None:
    """Review round 7 F02: only a cancel of the count's statements is told against their bound. One as the connection
    is taken (the pool's checkout) or as the count commits is raised as it came, whatever the time: taken for the
    bound's, the images fetched so far were written back and the job succeeded, the database's error hidden. Both are
    the database's own cancels (a statement_timeout of 1 ms, then a statement that outlasts it); nothing counted."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    saved(saver, site, run, "/p.png")
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    counted = fetch_count(saver)
    cancelled: list[bool] = []

    def at_checkout(dbapi_connection: Any, record: Any, proxy: Any) -> None:
        if not cancelled:
            cancelled.append(True)
            with dbapi_connection.cursor() as cursor:
                cursor.execute("SELECT set_config('statement_timeout', '1', true)")
                cursor.execute("SELECT pg_sleep(0.2)")

    def at_commit(conn: Any) -> None:
        if not cancelled:
            cancelled.append(True)
            conn.exec_driver_sql("SELECT set_config('statement_timeout', '1', true)")
            conn.exec_driver_sql("SELECT pg_sleep(0.2)")

    hook = at_checkout if where == "checkout" else at_commit
    event.listen(engine, where, hook)
    raised: list[str | None] = []
    try:
        try:
            imaging._counted(engine, job, time.monotonic() + 30.0, threading.Event())
        except OperationalError as error:
            raised.append(getattr(error.orig, "sqlstate", None))
    finally:
        event.remove(engine, where, hook)
    assert cancelled == [True]
    assert raised == [imaging.QUERY_CANCELED]
    assert fetch_count(saver) == counted


def test_a_count_s_bound_is_counted_from_once_it_is_set(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """Review round 7 F03: the count's bound is counted from once it is set, as the statement is sent. Setting it
    takes 3 s here (its round trip slow), and an operator cancels the count's statement (pg_cancel_backend) 1 s past
    the end as counted from before the setting, 2 s before the statement's own bound can cancel it: the cancel is
    raised as it came, not taken as the time running out; nothing counted."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    saved(saver, site, run, "/p.png")
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    counted = fetch_count(saver)
    end = time.monotonic() + 5.0
    set_slowly: list[bool] = []

    def slow(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        if sent(context, imaging.BOUND) and not set_slowly:
            set_slowly.append(True)
            time.sleep(3.0)  # the setting's round trip: the statement is sent 3 s after its bound was worked out

    locked = threading.Event()

    def cancelling() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM usage_counters WHERE workspace_id = %s FOR UPDATE",
                           (saver.account.workspace_id,))  # fmt: skip
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            locked.set()
            wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "no count waited")
            (count,) = [waiter for waiter in waiting(saver) if pid in blockers(saver, waiter)]
            time.sleep(max(0.0, end + 1.0 - time.monotonic()))  # past `end`, 2 s before the statement's own bound
            holder.execute("SELECT pg_cancel_backend(%s)", (count,))

    holding = Background(cancelling)
    raised: list[str | None] = []
    event.listen(engine, "after_cursor_execute", slow)
    try:
        assert locked.wait(10)
        try:
            imaging._counted(engine, job, end, threading.Event())
        except OperationalError as error:
            raised.append(getattr(error.orig, "sqlstate", None))
    finally:
        holding.finish()
        event.remove(engine, "after_cursor_execute", slow)
    assert set_slowly == [True]
    assert raised == [imaging.QUERY_CANCELED]
    assert fetch_count(saver) == counted


@pytest.mark.parametrize("which", ["the second bound's setting", "the lease's look"])
def test_a_count_s_statement_is_told_against_the_bound_in_force_as_it_is_sent(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, which: str
) -> None:
    """Review round 8 F01: each of the count's statements under a bound is told against its own, the bound in force as
    it is sent, counted from then: the second bound's setting runs under the first bound, the lease's look
    (STILL_HELD) under the last. The statement before it takes 3 s here (the count, or the job's row), and the one
    under test runs on (held at the server by a pg_sleep) until an operator cancels it (pg_cancel_backend) 1 s past
    the end, past the bound of the statement before, 2 s before its own bound can cancel it: the cancel is raised as it
    came, not taken as the time running out; nothing counted."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    saved(saver, site, run, "/p.png")
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    counted = fetch_count(saver)
    setting = which == "the second bound's setting"
    before, under_test, nth = (fetching.COUNT, imaging.BOUND, 2) if setting else (fetching.LOCK_JOB, jobs.STILL_HELD, 1)
    end = time.monotonic() + 5.0
    slowed: list[bool] = []
    sends: list[bool] = []
    held: list[int] = []  # the count's backend, as the statement under test is sent

    def slow(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> None:
        if sent(context, before) and not slowed:
            slowed.append(True)
            time.sleep(3.0)  # the statement before took 3 s: the one under test is sent 3 s into the bound before

    def holding(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool) -> tuple[str, Any]:
        if sent(context, under_test):
            sends.append(True)
            if len(sends) == nth:
                held.append(cursor.connection.info.backend_pid)
                nap = f"SELECT held.* FROM ({statement}) AS held CROSS JOIN pg_sleep(10)"  # noqa: S608  # the app's own
                return nap, parameters
        return statement, parameters

    cancelled: list[bool] = []

    def cancelling() -> None:
        active = "SELECT 1 FROM pg_stat_activity WHERE pid = %s AND state = 'active' AND query LIKE '%%pg_sleep%%'"
        wait_until(lambda: bool(held) and bool(saver.rows(active, held[0])), "the statement under test was not sent")
        time.sleep(max(0.0, end + 1.0 - time.monotonic()))  # past `end`, 2 s before the statement's own bound
        with saver.db.admin() as operator:
            ((done,),) = operator.execute("SELECT pg_cancel_backend(%s)", (held[0],)).fetchall()
            cancelled.append(done)

    event.listen(engine, "after_cursor_execute", slow)
    event.listen(engine, "before_cursor_execute", holding, retval=True)
    canceller = Background(cancelling)
    raised: list[str | None] = []
    try:
        try:
            imaging._counted(engine, job, end, threading.Event())
        except OperationalError as error:
            raised.append(getattr(error.orig, "sqlstate", None))
    finally:
        canceller.finish()
        event.remove(engine, "before_cursor_execute", holding)
        event.remove(engine, "after_cursor_execute", slow)
    assert (slowed, len(sends), cancelled) == ([True], nth, [True])
    assert raised == [imaging.QUERY_CANCELED]
    assert fetch_count(saver) == counted


def images_job_ids(saver: Saver) -> list[Any]:
    rows = saver.rows(
        "SELECT id FROM jobs WHERE workspace_id = %s AND type = 'images' ORDER BY created_at",
        saver.account.workspace_id,
    )
    return [row[0] for row in rows]


def test_the_images_are_kept_and_a_new_current_version_points_at_them(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    site.routes["/j.jpg"] = reply(200, JPEG, ("Content-Type", "image/png"))
    url = saved(saver, site, run, "/p.png", "/j.jpg", "/p.png")
    _, _, first, revision, *_ = resource(saver, url)
    old = version(saver, first)
    counted = fetch_count(saver)
    run()
    _, state, now, revised, *_ = resource(saver, url)
    assert (state, revised) == ("ready", revision + 1) and now != first
    new = version(saver, now)
    assert (
        new["status"],
        new["author"],
        new["raw"],
        new["source"],
        new["parser"],
        new["pipeline"],
        new["cleaning"],
    ) == ("validated", "parser", old["raw"], old["hash"], old["parser"], f"{old['pipeline']} images/1", old["cleaning"])
    assert new["hash"] == canonical.document_hash(new["ast"])
    canonical.checked(new["ast"])
    kept = [shown["artifact_id"] for shown in images(new["ast"])]
    assert kept[0] == kept[2] != kept[1]
    assert [stored(saver, engine, config, artifact) for artifact in kept[:2]] == [
        ("image/png", PNG),
        ("image/jpeg", JPEG),
    ]
    for block, was in zip(canonical.walk(new["ast"]["blocks"]), canonical.walk(old["ast"]["blocks"]), strict=True):
        if block["type"] != "image":
            assert block == was
            continue
        assert was["attrs"]["image_state"] == "missing" and was["attrs"]["artifact_id"] is None
        assert block["attrs"] == {
            **was["attrs"],
            "image_state": "archived",
            "artifact_id": block["attrs"]["artifact_id"],
        }
        assert block["content_hash"] == canonical.block_hash(block) != was["content_hash"]
        assert {**block, "attrs": None, "content_hash": None} == {**was, "attrs": None, "content_hash": None}
    assert {**new["ast"], "blocks": None} == {**old["ast"], "blocks": None}
    assert registered(saver, now) == {(str(old["raw"]), "source"), (kept[0], "image"), (kept[1], "image")}
    assert requested(site) == ["/p.png", "/j.jpg"]  # each address once
    assert fetch_count(saver) == counted + 2
    assert [row[0] for row in images_jobs(saver)] == ["succeeded"]


def big(out: io.BufferedIOBase) -> None:
    out.write(reply(200, PNG + b"\0" * (10 * 1024 * 1024)))


def test_what_is_not_an_image_the_reader_shows_is_left_missing(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    site.routes["/error.png"] = reply(500, PNG, TEXT)
    site.routes["/page.png"] = reply(200, b"<html><body>not an image</body></html>", ("Content-Type", "image/png"))
    site.routes["/big.png"] = big
    sources = ["/gone.png", "/error.png", "/page.png", "http://10.0.0.1/inside.png", "/big.png", "/p.png"]
    url = saved(saver, site, run, *sources)
    counted = fetch_count(saver)
    run()
    shown = images(current(saver, url)["ast"])
    assert [(image["image_state"], image["artifact_id"] is None) for image in shown] == [
        ("missing", True)] * 5 + [("archived", False)]  # fmt: skip
    assert [image["src"] for image in shown] == [link(site, src) if src.startswith("/") else src for src in sources]
    assert [media for _, media, *_ in image_artifacts(saver)] == ["image/png"]
    assert fetch_count(saver) == counted + 6  # the address refused too


def test_none_taken_or_none_there_writes_no_version(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    pages = [saved(saver, site, run, "/gone.png"), saved(saver, site, run),
             saved(saver, site, run, "data:image/gif;base64,R0lGODlhAQABAAAAACw=")]  # fmt: skip
    assert "src" not in images(current(saver, pages[2])["ast"])[0]  # a placeholder's address is none (ADR-056)
    before = [resource(saver, url)[2:4] for url in pages]
    counted = fetch_count(saver)
    run()
    assert [resource(saver, url)[2:4] for url in pages] == before
    assert len(versions(saver)) == 3
    assert fetch_count(saver) == counted + 1  # the missing image's request; none for the others
    assert [row[0] for row in images_jobs(saver)] == ["succeeded"] * 3


@pytest.mark.parametrize("when", ["before", "while fetching"])
def test_a_resource_with_no_current_version_is_left(
    saver: Saver, site: Site, run: Callable[..., None], when: str
) -> None:
    url = saved(saver, site, run, "/p.png")
    made = resource(saver, url)[0]

    def unset() -> None:
        admin(saver, "UPDATE resources SET current_version_id = NULL WHERE id = %s", made)

    def image(out: io.BufferedIOBase) -> None:
        unset()
        out.write(reply(200, PNG, TEXT))

    site.routes["/p.png"] = image
    if when == "before":
        unset()
    run()
    assert resource(saver, url)[2] is None and len(versions(saver)) == 1
    assert image_artifacts(saver) == []
    assert [row[0] for row in images_jobs(saver)] == ["succeeded"]


def queued_again(saver: Saver, engine: Engine, made: Any, version_id: Any) -> None:
    """The resource's images job queued again, as a structure job's end queues it, of no save."""
    with engine.begin() as conn:
        fetching._scope(conn, saver.account.workspace_id)
        imaging.queue(jobs.Writes(conn), saver.account.workspace_id, made, version_id, None)


def test_a_run_again_on_the_same_version_uses_the_version_there(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """Review round 1 F05: the version the key has is made current as it was made, nothing fetched: the images it
    archived are its own, registered with it (a.png here); none of another run's (b.png, which the site has now)."""
    site.routes["/a.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/a.png", "/b.png")
    made, _, first, *_ = resource(saver, url)
    run()
    archived, revision = resource(saver, url)[2:4]
    kept = registered(saver, archived)
    admin(saver, "UPDATE resources SET current_version_id = %s WHERE id = %s", first, made)
    site.routes["/b.png"] = reply(200, JPEG, TEXT)
    queued_again(saver, engine, made, first)
    asked = len(requested(site))
    run()
    assert resource(saver, url)[2:4] == (archived, revision + 1)
    assert len(versions(saver)) == 2 and registered(saver, archived) == kept
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived", "missing"]
    assert len(requested(site)) == asked and [state for state, *_ in images_jobs(saver)] == ["succeeded"] * 2


@pytest.mark.parametrize("status", ["candidate", "rejected"])
def test_a_key_held_by_a_version_not_validated_fails_the_job(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, status: str
) -> None:
    """Review round 1 F04: the version the key has, not validated, is never made current: the job fails
    (version_not_validated), nothing fetched, the version as it was (as an extraction's, ADR-058 point 3)."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/p.png")
    made, _, first, *_ = resource(saver, url)
    run()
    archived = resource(saver, url)[2]
    admin(saver, "UPDATE content_versions SET status = %s WHERE id = %s", status, archived)
    admin(saver, "UPDATE resources SET current_version_id = %s WHERE id = %s", first, made)
    queued_again(saver, engine, made, first)
    before, asked = resource(saver, url)[2:4], len(requested(site))
    run()
    assert [(state, code) for state, *_, code in images_jobs_coded(saver)] == [
        ("succeeded", None), ("failed", "version_not_validated")]  # fmt: skip
    assert resource(saver, url)[2:4] == before and len(requested(site)) == asked


def images_jobs_coded(saver: Saver) -> list[tuple[Any, ...]]:
    return saver.rows(
        "SELECT state, error_code FROM jobs WHERE workspace_id = %s AND type = 'images' ORDER BY created_at",
        saver.account.workspace_id,
    )


def test_at_most_max_images_addresses_are_fetched(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("a", "b", "c"):
        site.routes[f"/{name}.png"] = reply(200, PNG + name.encode(), TEXT)
    monkeypatch.setattr(imaging, "MAX_IMAGES", 2)
    url = saved(saver, site, run, "/a.png", "/a.png", "/b.png", "/c.png")
    run()
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived"] * 3 + ["missing"]
    assert requested(site) == ["/a.png", "/b.png"]


def taken_of(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """The addresses of the images each write-back is given, as they were taken: the images held in memory."""
    seen: list[list[str]] = []
    kept = imaging._kept

    def recording(config: AppConfig, job: Any, lost: Any, resource: Any, taken: Any) -> Any:
        seen.append(sorted(taken))
        return kept(config, job, lost, resource, taken)

    monkeypatch.setattr(imaging, "_kept", recording)
    return seen


def test_the_images_kept_add_up_to_max_total_at_most(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """MAX_TOTAL bounds what is taken too (held until the write-back), not only what is kept: an image that does not
    fit is not taken, a later one that fits is (review round 1 of the port: the write-back checks it again)."""
    sizes = {"a": 100, "b": 300, "c": 200}
    for name, size in sizes.items():
        site.routes[f"/{name}.png"] = reply(200, PNG + b"\0" * (size - len(PNG)), TEXT)
    monkeypatch.setattr(imaging, "MAX_TOTAL", 300)
    url = saved(saver, site, run, "/a.png", "/b.png", "/c.png")
    taken = taken_of(monkeypatch)
    run()
    assert taken == [sorted([link(site, "/a.png"), link(site, "/c.png")])]
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived", "missing", "archived"]
    assert requested(site) == ["/a.png", "/b.png", "/c.png"]
    assert images_jobs_coded(saver) == [("succeeded", None)]


def test_the_images_a_version_archived_count_in_max_total(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 1 F06: MAX_TOTAL bounds a resource's images (docs/09 section 5): those its version has archived
    already count, each once, with those taken now, at the attempt (what is taken) as at the write-back."""
    site.routes["/a.png"] = reply(200, PNG + b"\0" * (250 - len(PNG)), TEXT)
    url = saved(saver, site, run, "/a.png", "/a.png", "/b.png", "/c.png")
    run()
    made, _, middle, *_ = resource(saver, url)
    site.routes["/b.png"] = reply(200, PNG + b"\0" * (100 - len(PNG)), TEXT)
    site.routes["/c.png"] = reply(200, JPEG + b"\0" * (50 - len(JPEG)), TEXT)
    monkeypatch.setattr(imaging, "MAX_TOTAL", 300)
    queued_again(saver, engine, made, middle)
    taken = taken_of(monkeypatch)
    run()
    assert taken == [[link(site, "/c.png")]]
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == [
        "archived", "archived", "missing", "archived"]  # fmt: skip


def test_what_fetch_time_leaves_no_room_for_is_not_fetched(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    def slow(out: io.BufferedIOBase) -> None:
        time.sleep(1.5)  # past FETCH_TIME below: the image's own time is what FETCH_TIME leaves
        out.write(reply(200, PNG, TEXT))

    site.routes["/slow.png"] = slow
    site.routes["/after.png"] = reply(200, JPEG, TEXT)
    monkeypatch.setattr(imaging, "FETCH_TIME", 1.0)
    url = saved(saver, site, run, "/slow.png", "/after.png")
    counted = fetch_count(saver)
    run()
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["missing", "missing"]
    assert requested(site) == ["/slow.png"]
    assert fetch_count(saver) == counted + 1  # the one not sent is not counted either


def without(blocks: list[dict[str, Any]], src: str) -> list[dict[str, Any]]:
    """The blocks but the images of the address, at any depth."""
    return [
        {**block, "children": without(block["children"], src)} for block in blocks if block["attrs"].get("src") != src
    ]


def test_the_write_back_takes_the_version_current_then(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    site.routes["/b.png"] = reply(200, JPEG, TEXT)
    url = saved(saver, site, run, "/a.png", "/b.png")
    made, _, first, *_ = resource(saver, url)
    old = version(saver, first)
    other = {**old["ast"], "title": "另一版", "blocks": without(old["ast"]["blocks"], link(site, "/b.png"))}
    swapped: list[Any] = []

    def first_image(out: io.BufferedIOBase) -> None:  # another version made current while the images are fetched
        with saver.db.admin() as su:
            row = su.execute(
                """INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                                parser_version, pipeline_version, status, author_kind)
                   VALUES (%s, %s, %s::jsonb, %s, repeat('f', 64), %s, 'edit/1', 'validated', 'user') RETURNING id""",
                (saver.account.workspace_id, made, json.dumps(other), canonical.document_hash(other), old["parser"]),
            ).fetchone()
            assert row is not None
            su.execute("UPDATE resources SET current_version_id = %s WHERE id = %s", (row[0], made))
            swapped.append(row[0])
        out.write(reply(200, PNG, TEXT))

    site.routes["/a.png"] = first_image
    run()
    new = current(saver, url)
    assert (new["source"], new["pipeline"], new["ast"]["title"]) == (canonical.document_hash(other), "edit/1 images/1",
                                                                    "另一版")  # fmt: skip
    assert [image["image_state"] for image in images(new["ast"])] == ["archived"]
    assert [media for _, media, *_ in image_artifacts(saver)] == ["image/png"]  # the image no longer there not kept
    assert registered(saver, new["id"]) == {(images(new["ast"])[0]["artifact_id"], "image")}  # no original: none


def test_a_content_quarantined_in_the_workspace_is_left(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    site.routes["/j.jpg"] = reply(200, JPEG, TEXT)
    admin(
        saver,
        """INSERT INTO artifacts(workspace_id, object_key, media_type, sha256, size_bytes, state)
           VALUES (%s, 'quarantined/png', 'image/png', %s, %s, 'quarantined')""",
        saver.account.workspace_id, hashlib.sha256(PNG).hexdigest(), len(PNG),
    )  # fmt: skip
    both = saved(saver, site, run, "/p.png", "/j.jpg")
    only = saved(saver, site, run, "/p.png")
    before = resource(saver, only)[2:4]
    run()
    assert [image["image_state"] for image in images(current(saver, both)["ast"])] == ["missing", "archived"]
    assert resource(saver, only)[2:4] == before  # nothing changed, nothing written


def test_images_archived_before_are_registered_with_the_new_version(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    site.routes["/a.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/a.png", "/b.png")
    run()
    made, _, middle, *_ = resource(saver, url)
    site.routes["/b.png"] = reply(200, JPEG, TEXT)
    queued_again(saver, engine, made, middle)
    run()
    new = current(saver, url)
    kept = [image["artifact_id"] for image in images(new["ast"])]
    assert kept[0] == images(version(saver, middle)["ast"])[0]["artifact_id"]
    assert registered(saver, new["id"]) == {(str(new["raw"]), "source"), (kept[0], "image"), (kept[1], "image")}
    assert requested(site) == ["/a.png", "/b.png", "/b.png"]  # the one archived is not fetched again


@pytest.mark.parametrize("during", ["/a.png", "/b.png"])
def test_a_lease_lost_while_fetching_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig, during: str
) -> None:
    url = saved(saver, site, run, "/a.png", "/b.png")
    before = resource(saver, url)[2:4]
    lost = threading.Event()

    def losing(out: io.BufferedIOBase) -> None:
        lost.set()
        out.write(reply(200, PNG, TEXT))

    after: list[str] = []

    def watching(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if lost.is_set():  # set as the image is answered, before the reply is read
            after.append(statement)

    site.routes["/a.png"] = reply(200, JPEG, TEXT)
    site.routes[during] = losing
    counted = fetch_count(saver)
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    event.listen(engine, "before_cursor_execute", watching)
    try:
        assert isinstance(imaging.run(engine, config, job, lost), worker.Drop)
    finally:
        event.remove(engine, "before_cursor_execute", watching)
    assert requested(site) == ["/a.png", "/b.png"][: ["/a.png", "/b.png"].index(during) + 1]
    assert fetch_count(saver) == counted + len(requested(site))  # none counted after the loss
    # nor a count begun: the next image's is not tried, so no counter's row is waited for or locked (rolled back after)
    assert [statement for statement in after if "usage_counters" in statement] == []
    assert image_artifacts(saver) == [] and resource(saver, url)[2:4] == before


@pytest.mark.parametrize("how", ["taken over", "cancelled", "taken over, answered"])
def test_a_lease_the_database_no_longer_holds_sends_no_request_more(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig, how: str
) -> None:
    """Review round 1 F02: the lease is the database's, checked before each count (as the page fetch's) and as each
    request is written, a redirect's too: taken over or cancelled while the first image is answered (a redirect to
    the next; or an image, and the next image's count finds the lease gone), nothing more is asked or counted,
    nothing written."""
    url = saved(saver, site, run, "/a.png", "/b.png")
    before = resource(saver, url)[2:4]
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    taken_over = "UPDATE jobs SET lease_token = gen_random_uuid() WHERE id = %s"
    cancelled = "UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL WHERE id = %s"
    ending = cancelled if how == "cancelled" else taken_over

    def lost_then_redirect(out: io.BufferedIOBase) -> None:
        admin(saver, ending, job.id)
        out.write(reply(200, JPEG, TEXT) if how.endswith("answered") else reply(302, b"", ("Location", "/b.png")))

    site.routes["/a.png"] = lost_then_redirect
    site.routes["/b.png"] = reply(200, PNG, TEXT)
    counted = fetch_count(saver)
    assert isinstance(imaging.run(engine, config, job, threading.Event()), worker.Drop)
    assert requested(site) == ["/a.png"] and fetch_count(saver) == counted + 1
    assert image_artifacts(saver) == [] and resource(saver, url)[2:4] == before


@pytest.mark.parametrize("path", ["/clip.png", "/to-clip.png", "video page"])
def test_an_image_that_is_a_video_is_neither_asked_for_nor_read(
    saver: Saver, site: Site, run: Callable[..., None], dns: dict[str, list[list[str]]], path: str
) -> None:
    """Review round 1 F03, D09: a video is never downloaded. A reply that is one (its bytes a PNG's here, which read
    would be kept) at the address or where it redirects is not read; a video site's page is not asked for."""
    site.routes["/clip.png"] = reply(200, PNG, ("Content-Type", "video/mp4"))
    site.routes["/to-clip.png"] = reply(302, b"", ("Location", "/clip.png"))
    site.routes["/watch?v=abc"] = reply(200, PNG, TEXT)
    dns["www.youtube.com"] = [["127.0.0.1"]]
    source = f"http://www.youtube.com:{site.port}/watch?v=abc" if path == "video page" else path
    url = saved(saver, site, run, source)
    run()
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["missing"]
    assert image_artifacts(saver) == []
    assert "/watch?v=abc" not in requested(site)


@pytest.mark.parametrize(
    ("path", "asked"),
    [("/clip.png", ["/clip.png"]), ("/to-clip.png", ["/to-clip.png", "/clip.png"]), ("video page", [])],
)
def test_a_video_s_body_is_not_read(
    saver: Saver, site: Site, run: Callable[..., None], dns: dict[str, list[list[str]]], path: str, asked: list[str]
) -> None:
    """Review round 2 F09, D09: a video's body is not read, at the address or where it redirects. The site sends the
    reply's head and the first bytes of its body (a PNG's: read whole, it would be kept), then waits for the fetcher
    to read on or to hang up: it hangs up, the rest never let out. A video site's page is not asked for. The requests,
    in order: the address, and where it redirects."""
    body = PNG + b"\0" * (64 * 1024)
    seen: list[str] = []
    answered = threading.Event()

    def clip(out: io.BufferedIOBase) -> None:
        try:
            head = f"HTTP/1.1 200 OK\r\nContent-Type: video/mp4\r\nContent-Length: {len(body)}\r\n\r\n"
            out.write(head.encode() + body[:1024])
            out.flush()
            connection = cast(Any, out)._sock  # socketserver's writer: the connection itself
            readable, _, _ = select.select([connection], [], [], 10)  # the fetcher hangs up, or waits for the rest
            try:
                hung_up = bool(readable) and connection.recv(1, socket.MSG_PEEK) == b""
            except ConnectionResetError:
                hung_up = True
            seen.append("hung up" if hung_up else "read on")
            if not hung_up:
                out.write(body[1024:])
        finally:
            answered.set()

    site.routes["/clip.png"] = clip
    site.routes["/to-clip.png"] = reply(302, b"", ("Location", "/clip.png"))
    site.routes["/watch?v=abc"] = clip
    dns["www.youtube.com"] = [["127.0.0.1"]]
    source = f"http://www.youtube.com:{site.port}/watch?v=abc" if path == "video page" else path
    url = saved(saver, site, run, source)
    run()
    assert answered.wait(15) == bool(asked)
    assert seen == (["hung up"] if asked else [])
    assert requested(site) == asked
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["missing"]
    assert image_artifacts(saver) == [] and images_jobs_coded(saver) == [("succeeded", None)]


def test_a_count_that_waits_past_fetch_time_counts_and_asks_nothing(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 1 F09: the count's wait for the counter's row is within what FETCH_TIME leaves: past it, the image
    is neither counted nor asked for (the counter's row held from the first image's request on). Review round 2 F08:
    the image taken before is kept, and the job succeeds: a wait past the time is not an error."""
    url = saved(saver, site, run, "/a.png", "/p.png")
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    monkeypatch.setattr(imaging, "FETCH_TIME", 1.0)
    counted = fetch_count(saver)
    locked, released = threading.Event(), threading.Event()
    holding: list[Background] = []

    def hold() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM usage_counters WHERE workspace_id = %s FOR UPDATE",
                           (saver.account.workspace_id,))  # fmt: skip
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            locked.set()
            wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "no count waited")
            assert released.wait(10)

    def image_then_hold(out: io.BufferedIOBase) -> None:
        holding.append(Background(hold))
        assert locked.wait(10)  # the next image's count waits for it
        out.write(reply(200, JPEG, TEXT))

    site.routes["/a.png"] = image_then_hold
    try:
        run()
    finally:
        released.set()
        for each in holding:
            each.finish()
    assert requested(site) == ["/a.png"] and fetch_count(saver) == counted + 1
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived", "missing"]
    assert images_jobs_coded(saver) == [("succeeded", None)]


def test_what_the_count_waited_is_off_the_image_s_time(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 1 F09: the time the count waited for the counter's row is off what FETCH_TIME leaves the image:
    counted and asked for within what is left, an image slower than that is not taken."""

    def slow(out: io.BufferedIOBase) -> None:
        time.sleep(1.0)  # longer than what the count's wait leaves of FETCH_TIME below
        out.write(reply(200, PNG, TEXT))

    site.routes["/p.png"] = slow
    url = saved(saver, site, run, "/p.png")
    monkeypatch.setattr(imaging, "FETCH_TIME", 2.0)
    counted = fetch_count(saver)

    def hold() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM usage_counters WHERE workspace_id = %s FOR UPDATE",
                           (saver.account.workspace_id,))  # fmt: skip
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "no count waited")
            time.sleep(1.5)  # the count waits this long: 0.5 s at most of FETCH_TIME left

    holding = Background(hold)
    try:
        run()
    finally:
        holding.finish()
    assert requested(site) == ["/p.png"] and fetch_count(saver) == counted + 1
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["missing"]


def test_the_count_s_two_waits_together_are_within_fetch_time(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 2 F05: each of the count's waits is within what FETCH_TIME leaves as it begins. The counter's row is
    held 1.2 s, then the job's row 1.5 s more: each shorter than FETCH_TIME (2 s), together longer; the second wait
    outlasts what the first left, and the count is rolled back: nothing counted or asked for, the job succeeds."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/p.png")
    (job,) = images_job_ids(saver)
    monkeypatch.setattr(imaging, "FETCH_TIME", 2.0)
    counted = fetch_count(saver)
    locked, row_held, counter_free = threading.Event(), threading.Event(), threading.Event()
    holding: list[Background] = []

    def hold_row() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (job,))
            row_held.set()
            assert counter_free.wait(10)
            time.sleep(1.5)

    def hold_counter() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM usage_counters WHERE workspace_id = %s FOR UPDATE",
                           (saver.account.workspace_id,))  # fmt: skip
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            locked.set()
            wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "no count waited")
            holding.append(Background(hold_row))  # the job's row, taken while the count waits for the counter's
            assert row_held.wait(10)
            time.sleep(1.2)
        counter_free.set()

    holding.append(Background(hold_counter))
    try:
        assert locked.wait(10)
        run()
    finally:
        counter_free.set()
        for each in list(holding):
            each.finish()
    assert requested(site) == [] and fetch_count(saver) == counted
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["missing"]
    assert images_jobs_coded(saver) == [("succeeded", None)]


def test_a_lease_given_up_while_the_count_waits_counts_nothing(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig
) -> None:
    """Review round 2 F06: the heartbeat gives the lease up (`lost`) while the count waits for the counter's row, the
    database still holding it: the count is rolled back, nothing asked for, nothing written."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/p.png")
    before = resource(saver, url)[2:4]
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    counted = fetch_count(saver)
    lost, locked = threading.Event(), threading.Event()

    def hold() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM usage_counters WHERE workspace_id = %s FOR UPDATE",
                           (saver.account.workspace_id,))  # fmt: skip
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            locked.set()
            wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "no count waited")
            lost.set()

    holding = Background(hold)
    try:
        assert locked.wait(10)
        outcome = imaging.run(engine, config, job, lost)
    finally:
        holding.finish()
    assert isinstance(outcome, worker.Drop)
    assert requested(site) == [] and fetch_count(saver) == counted
    assert image_artifacts(saver) == [] and resource(saver, url)[2:4] == before


def test_a_lease_given_up_as_the_count_commits_asks_for_nothing(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Review round 2 F06: the heartbeat gives the lease up as the count commits (counted while it was held): the image
    is not fetched (no connection made: fetching not begun), nothing written."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/p.png")
    before = resource(saver, url)[2:4]
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    counted = fetch_count(saver)
    lost = threading.Event()
    count, get = imaging._counted, imaging._got
    got: list[str] = []

    def counted_then_lost(*args: Any, **kwargs: Any) -> float | None:
        done = count(*args, **kwargs)
        lost.set()
        return done

    def getting(config: AppConfig, src: str, timeout: float, sending: Any) -> Any:
        got.append(src)
        return get(config, src, timeout, sending)

    monkeypatch.setattr(imaging, "_counted", counted_then_lost)
    monkeypatch.setattr(imaging, "_got", getting)
    assert isinstance(imaging.run(engine, config, job, lost), worker.Drop)
    assert got == [] and requested(site) == [] and fetch_count(saver) == counted + 1
    assert image_artifacts(saver) == [] and resource(saver, url)[2:4] == before


def keyed_while_fetching(saver: Saver, site: Site, run: Callable[..., None], engine: Engine, status: str) -> Any:
    """An article with a.png and b.png, its images archived once (a.png; the site has no b.png then), the version made
    then hidden from the key, its first version current again and its images job queued; b.png, asked for, gives the
    key back to that version, with `status`. Gives (resource, first version, that version, its revision, its images
    registered, the images stored)."""
    site.routes["/a.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/a.png", "/b.png")
    made, _, first, *_ = resource(saver, url)
    run()
    archived, revision = resource(saver, url)[2:4]
    kept, pipeline = registered(saver, archived), version(saver, archived)["pipeline"]
    admin(saver, "UPDATE content_versions SET pipeline_version = 'elsewhere' WHERE id = %s", archived)
    admin(saver, "UPDATE resources SET current_version_id = %s WHERE id = %s", first, made)

    def keyed_then_image(out: io.BufferedIOBase) -> None:
        admin(saver, "UPDATE content_versions SET pipeline_version = %s, status = %s WHERE id = %s",
              pipeline, status, archived)  # fmt: skip
        out.write(reply(200, JPEG, TEXT))

    site.routes["/b.png"] = keyed_then_image
    queued_again(saver, engine, made, first)
    return url, first, archived, revision, kept, image_artifacts(saver)


def test_a_version_the_key_gets_while_fetching_is_made_current_as_it_was_made(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """Review round 1 F05, at the write-back: the version the result's key gets while the images are fetched (another
    run's, validated) is made current as it was made: this run's images are neither stored nor registered with it."""
    url, _, archived, revision, kept, stored_before = keyed_while_fetching(saver, site, run, engine, "validated")
    run()
    assert requested(site)[-2:] == ["/a.png", "/b.png"]  # fetched: the key had no version when the attempt looked
    assert resource(saver, url)[2:4] == (archived, revision + 1)
    assert registered(saver, archived) == kept and image_artifacts(saver) == stored_before


def test_a_version_not_validated_the_key_gets_while_fetching_fails_the_job(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """Review round 1 F04, at the write-back: the version the result's key gets while the images are fetched, a
    candidate, is never made current: the write-back is refused (the attempt tried again), and the next attempt fails
    the job (version_not_validated); nothing stored, the resource as it was."""
    url, first, _, _, _, stored_before = keyed_while_fetching(saver, site, run, engine, "candidate")
    before, made = resource(saver, url)[2:4], len(versions(saver))
    run()
    assert [state for state, _ in images_jobs_coded(saver)] == ["succeeded", "retry_wait"]
    due = "UPDATE jobs SET next_run_at = now() WHERE workspace_id = %s AND type = 'images' AND state = 'retry_wait'"
    admin(saver, due, saver.account.workspace_id)
    run()
    assert images_jobs_coded(saver) == [("succeeded", None), ("failed", "version_not_validated")]
    assert resource(saver, url)[2:4] == before and before[0] == first
    assert len(versions(saver)) == made and image_artifacts(saver) == stored_before


def test_the_write_back_counts_what_the_version_current_then_archived(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 1 F06, at the write-back: the version current when the images are written back has archived more
    than the one the attempt read; what it archived counts, and an image taken that no longer fits is left. The version
    the first run made (b.png archived, 200 bytes) is hidden from the key, so that the attempt on the first version
    fetches; a.png, asked for, makes that version current again."""
    site.routes["/b.png"] = reply(200, JPEG + b"\0" * (200 - len(JPEG)), TEXT)
    url = saved(saver, site, run, "/a.png", "/b.png")  # no a.png on the site yet
    made, _, first, *_ = resource(saver, url)
    run()
    archived = resource(saver, url)[2]
    admin(saver, "UPDATE content_versions SET pipeline_version = 'elsewhere' WHERE id = %s", archived)
    admin(saver, "UPDATE resources SET current_version_id = %s WHERE id = %s", first, made)
    monkeypatch.setattr(imaging, "MAX_TOTAL", 300)

    def switched_then_image(out: io.BufferedIOBase) -> None:
        admin(saver, "UPDATE resources SET current_version_id = %s WHERE id = %s", archived, made)
        out.write(reply(200, PNG + b"\0" * (200 - len(PNG)), TEXT))

    site.routes["/a.png"] = switched_then_image
    site.routes["/b.png"] = reply(404, b"", TEXT)
    taken = taken_of(monkeypatch)
    queued_again(saver, engine, made, first)
    stored_before, made_before = image_artifacts(saver), len(versions(saver))
    run()
    assert taken == [[link(site, "/a.png")]]  # it fit the 300 bytes of the version the attempt read
    assert resource(saver, url)[2] == archived and len(versions(saver)) == made_before
    assert image_artifacts(saver) == stored_before
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["missing", "archived"]
    assert images_jobs_coded(saver)[-1] == ("succeeded", None)  # an image left is no error (review round 2 F08)


def test_the_write_back_waits_for_the_resource_and_reads_its_version_after(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """Review round 1 F07, F11: another transaction holds the resource's row while the write-back waits for it, makes
    another version current and sets the resource's time: the write-back reads the version current after its lock
    (a join locked with the resource would have lost the row), and its time is later than that one's."""
    site.routes["/a.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/a.png")
    made, _, first, *_ = resource(saver, url)
    old = version(saver, first)
    other = {**old["ast"], "title": "另一版"}
    stamped: list[Any] = []
    locked = threading.Event()
    holding: list[Background] = []

    def hold() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            locked.set()
            wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "never waited")
            row = holder.execute(
                """INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                                parser_version, pipeline_version, status, author_kind)
                   VALUES (%s, %s, %s::jsonb, %s, repeat('e', 64), %s, 'edit/1', 'validated', 'user') RETURNING id""",
                (saver.account.workspace_id, made, json.dumps(other), canonical.document_hash(other), old["parser"]),
            ).fetchone()
            assert row is not None
            stamped.extend(found[0] for found in holder.execute(
                """UPDATE resources SET current_version_id = %s, updated_at = clock_timestamp() WHERE id = %s
                   RETURNING updated_at""", (row[0], made)
            ).fetchall())  # fmt: skip

    def image_then_hold(out: io.BufferedIOBase) -> None:
        holding.append(Background(hold))
        assert locked.wait(10)
        out.write(reply(200, PNG, TEXT))

    site.routes["/a.png"] = image_then_hold
    run()
    holding[0].finish()
    new = current(saver, url)
    assert (new["source"], new["pipeline"], new["ast"]["title"]) == (canonical.document_hash(other), "edit/1 images/1",
                                                                    "另一版")  # fmt: skip
    assert [image["image_state"] for image in images(new["ast"])] == ["archived"]
    ((updated,),) = saver.rows("SELECT updated_at FROM resources WHERE id = %s", made)
    assert len(stamped) == 1 and updated > stamped[0]


def test_a_store_that_cannot_keep_them_has_the_job_tried_again(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/p.png")
    before = resource(saver, url)[2:4]
    monkeypatch.setattr(storage, "put", unavailable)
    run()
    assert [state for state, *_ in images_jobs(saver)] == ["retry_wait"]
    assert resource(saver, url)[2:4] == before
