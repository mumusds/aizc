"""The images job (T006 slice 9, ADR-070) against the live database, the parsing child and a local site the test
controls: once a page's structure job ended, the images of its current version still missing are fetched, the ones
whose bytes are an image the reader shows kept as originals, and a new current version points at them; anything else
leaves the image missing, its address kept."""

import hashlib
import io
import json
import threading
import time
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import Engine
from test_cancel_retry_api import Background, blockers, cancel, issue, waiting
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


@pytest.mark.parametrize("caller", ["may delete", "may only save"])
def test_the_images_job_is_cancelled_with_its_save(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, fake: Model, monkeypatch: pytest.MonkeyPatch,
    caller: str,
) -> None:  # fmt: skip
    """Review round 1 F01, ADR-040: a save of two pages, the first read and its structure job failed for good (its
    images job queued), the second's page still to fetch, is in progress; its cancel, by a caller that may delete or one
    that may only save, cancels the images job as the save's other jobs: nothing is fetched, no version written. The
    structure job an administrator retries after the cancel ends and queues none."""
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
    ((job, state, code, *_),) = structure_jobs(saver)
    assert (state, code) == ("failed", "budget_exhausted")
    assert [state for state, *_ in images_jobs(saver)] == ["queued"]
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


def exhausted(*_: Any, **__: Any) -> Any:
    raise egress.Blocked("budget_exhausted")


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

    def recording(config: AppConfig, ws: Any, resource: Any, taken: Any) -> Any:
        seen.append(sorted(taken))
        return kept(config, ws, resource, taken)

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

    site.routes["/a.png"] = reply(200, JPEG, TEXT)
    site.routes[during] = losing
    counted = fetch_count(saver)
    job = jobs.claim(engine, saver.account.workspace_id, [imaging.IMAGES])
    assert job is not None
    assert isinstance(imaging.run(engine, config, job, lost), worker.Drop)
    assert requested(site) == ["/a.png", "/b.png"][: ["/a.png", "/b.png"].index(during) + 1]
    assert fetch_count(saver) == counted + len(requested(site))  # none counted after the loss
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


def test_a_count_that_waits_past_fetch_time_counts_and_asks_nothing(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review round 1 F09: the count's wait for the counter's row is within what FETCH_TIME leaves: past it, the image
    is neither counted nor asked for (the page's count, which holds the row here, is all there is)."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/p.png")
    monkeypatch.setattr(imaging, "FETCH_TIME", 1.0)
    counted = fetch_count(saver)
    released = threading.Event()

    def hold() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM usage_counters WHERE workspace_id = %s FOR UPDATE",
                           (saver.account.workspace_id,))  # fmt: skip
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            wait_until(lambda: any(pid in blockers(saver, waiter) for waiter in waiting(saver)), "no count waited")
            assert released.wait(10)

    holding = Background(hold)
    try:
        run()
    finally:
        released.set()
        holding.finish()
    assert requested(site) == [] and fetch_count(saver) == counted
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["missing"]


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

    def unavailable(*_: Any, **__: Any) -> Any:
        raise storage.StorageUnavailable

    monkeypatch.setattr(storage, "put", unavailable)
    run()
    assert [state for state, *_ in images_jobs(saver)] == ["retry_wait"]
    assert resource(saver, url)[2:4] == before
