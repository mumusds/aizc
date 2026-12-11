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
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from annotated import anchored_on, waiting_elsewhere
from sqlalchemy import Engine
from test_egress import remote_allowed
from test_extract_job import FILLER, admin, resource, versions
from test_fetch import Site, reply
from test_fetch_job import HTML, alone, config, dns, engine, fetch_count, link, saver, site, sites
from test_ingestions_api import Saver
from test_structure_job import Model, fake, structure_jobs

from app import extracting, fetching, imaging, jobs, pipeline, storage, structuring, worker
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

    def go(imaged: bool = True, asked: Model | None = None) -> None:
        structures = {structuring.STRUCTURE: structuring.handler(config, engine, fake=asked or Model())}
        for handlers in [*stages, structures, *([images] if imaged else [])]:
            while worker.cycle(engine, handlers, timedelta(seconds=30)):
                pass

    return go


def saved(saver: Saver, site: Site, run: Callable[..., None], *sources: str, asked: Model | None = None) -> str:
    """An article with images at these addresses (a path: the site's) saved, read and structured, its images job
    queued, not run: its link."""
    shown = "".join(f'<p><img src="{link(site, src) if src.startswith("/") else src}" alt="图{n}"></p>'
                    for n, src in enumerate(sources))  # fmt: skip
    body = f"<html><body><article><h1>标题</h1>{shown}{FILLER}</article></body></html>"
    page = f"/page/{sum(path.startswith('/page/') for path in site.routes)}"  # a page of its own: another resource
    site.routes[page] = reply(200, body.encode(), HTML)
    url = link(site, page)
    saver.save(url)
    run(imaged=False, asked=asked)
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


def images_jobs(saver: Saver) -> list[tuple[Any, ...]]:
    return saver.rows(
        """SELECT state, payload, dedupe_key, ingestion_id, item_id FROM jobs
           WHERE workspace_id = %s AND type = 'images' ORDER BY created_at""",
        saver.account.workspace_id,
    )


def test_a_structure_job_ended_queues_the_images_job(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    url = saved(saver, site, run, "/p.png")
    made, _, first, *_ = resource(saver, url)
    assert [state for _, state, *_ in structure_jobs(saver)] == ["succeeded"]
    payload = {"resource_id": str(made), "version_id": str(first)}
    assert images_jobs(saver) == [("queued", payload, f"images:{first}:images/1:after:none", None, None)]


def test_a_structure_job_failed_for_good_queues_it_too(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    fake.answers = ["not json", "not json"]
    url = saved(saver, site, run, "/p.png", asked=fake)
    made, _, first, *_ = resource(saver, url)
    assert [(state, code) for _, state, code, *_ in structure_jobs(saver)] == [("failed", "invalid_output")]
    assert images_jobs(saver) == [("queued", {"resource_id": str(made), "version_id": str(first)},
                                   f"images:{first}:images/1:after:none", None, None)]  # fmt: skip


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


def test_a_run_again_on_the_same_version_uses_the_version_there(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/p.png")
    made, _, first, *_ = resource(saver, url)
    run()
    archived, revision = resource(saver, url)[2:4]
    admin(saver, "UPDATE resources SET current_version_id = %s WHERE id = %s", first, made)
    with engine.begin() as conn:  # queued again for the same version: a key of its own
        fetching._scope(conn, saver.account.workspace_id)
        jobs.enqueue(jobs.Writes(conn), saver.account.workspace_id, imaging.IMAGES,
                     {"resource_id": str(made), "version_id": str(first)}, dedupe_key="images:again")  # fmt: skip
    run()
    assert resource(saver, url)[2:4] == (archived, revision + 1)
    assert len(versions(saver)) == 2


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


def test_the_images_kept_add_up_to_max_total_at_most(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    sizes = {"a": 100, "b": 300, "c": 200}
    for name, size in sizes.items():
        site.routes[f"/{name}.png"] = reply(200, PNG + b"\0" * (size - len(PNG)), TEXT)
    monkeypatch.setattr(imaging, "MAX_TOTAL", 300)
    url = saved(saver, site, run, "/a.png", "/b.png", "/c.png")
    run()
    assert [image["image_state"] for image in images(current(saver, url)["ast"])] == ["archived", "missing", "archived"]
    assert requested(site) == ["/a.png", "/b.png", "/c.png"]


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
    with engine.begin() as conn:
        fetching._scope(conn, saver.account.workspace_id)
        imaging.queue(jobs.Writes(conn), saver.account.workspace_id, made, middle)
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
    ((_, payload, *_),) = images_jobs(saver)
    job = jobs.Claimed(uuid.uuid4(), saver.account.workspace_id, imaging.IMAGES, payload, 1, 3, uuid.uuid4(),
                       datetime.now(UTC))  # fmt: skip
    assert isinstance(imaging.run(engine, config, job, lost), worker.Drop)
    assert requested(site) == ["/a.png", "/b.png"][: ["/a.png", "/b.png"].index(during) + 1]
    assert image_artifacts(saver) == [] and resource(saver, url)[2:4] == before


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


def test_the_version_made_current_takes_the_resource_s_annotations(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    """ADR-078 point 3: the version made current takes the resource's annotations, in the same transaction."""
    site.routes["/p.png"] = reply(200, PNG, TEXT)
    url = saved(saver, site, run, "/p.png")
    made, _, first, *_ = resource(saver, url)
    note = waiting_elsewhere(saver, made, "标题")
    run()
    current = resource(saver, url)[2]
    assert current != first and anchored_on(saver, note) == (current, "relocated")
