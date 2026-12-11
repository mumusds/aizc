"""Saving uploaded files (T033, ADR-083 point 2) against the live database and an object store in the test's own
directory: createIngestion's asset_ids, each file an item after the links, made into a document by the first job (a
file saved before merged into its document), the receipt and the preview of a file's item; what the save does not
take is refused by its field before anything is written."""

import functools
import hashlib
import json
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import compound_files
import pytest
from conftest import ROOT, Account, Contract, LiveDatabase, browser, sign_in, writes
from fastapi import FastAPI
from sqlalchemy import Engine, text
from test_cancel_retry_api import Background, blockers, cancel, issue, waiting
from test_ingestion_preview import preview
from test_ingestions_api import Saver

from app import jobs, pipeline, storage, uploads, worker
from app.api.ingestions import LINK_LISTS
from app.config import AppConfig
from app.db import WORKSPACE_SETTING, create_db_engine
from app.main import create_app

REPO = "https://github.com/acme/tool"
PDF = b"%PDF-1.7\n1 0 obj"


@pytest.fixture
def app(live_config: AppConfig, tmp_path: Path) -> Iterator[FastAPI]:
    root = tmp_path / "objects"
    root.mkdir(mode=0o700)
    made = create_app(live_config.model_copy(update={"object_store_path": root}))
    yield made
    made.state.engine.dispose()


@pytest.fixture
def saver(app: FastAPI, live_db: LiveDatabase, make_account: Callable[..., Account], contract: Contract) -> Saver:
    page = browser(app)
    account = make_account()
    return Saver(page, sign_in(page, account), account, live_db, contract)


@pytest.fixture
def engine(live_db: LiveDatabase) -> Iterator[Engine]:
    made = create_db_engine(live_db.app_url, pool_size=2)
    yield made
    made.dispose()


@pytest.fixture
def run(engine: Engine) -> Callable[[], None]:
    """Runs the save's first job (pipeline.HANDLERS) until none is left to take."""

    def run() -> None:
        while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
            pass

    return run


def uploaded(saver: Saver, data: bytes, name: str) -> str:
    response = saver.page.post(
        "/api/v1/assets", files={"file": (name, data, "application/octet-stream")}, data={"purpose": "upload"},
        headers=writes(saver.csrf),
    )  # fmt: skip
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def save(saver: Saver, files: list[str], text: str | None = None, **fields: Any) -> Any:
    body = {"source_kind": "manual", "client": "web", "asset_ids": files, **fields}
    return saver.post(body if text is None else {**body, "input_text": text})


def documents(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's documents by title (code points): id, title, source file, state, note, AI policy, whether in
    the trash."""
    return saver.rows(
        """SELECT id, title, source_artifact_id, processing_state, user_note, ai_policy, deleted_at IS NOT NULL
           FROM resources WHERE workspace_id = %s AND type = 'document'
           ORDER BY title COLLATE "C" """,
        saver.account.workspace_id,
    )


def file_state(saver: Saver, file: str) -> str:
    ((state,),) = saver.rows("SELECT state FROM artifacts WHERE id = %s", uuid.UUID(file))
    return str(state)


def test_files_are_items_after_the_links_each_a_document_noted_and_tagged_as_a_link_s_item(
    saver: Saver, run: Callable[[], None]
) -> None:
    notes, report = uploaded(saver, b"# notes", "会议记录.md"), uploaded(saver, PDF, "report.final.pdf")
    response = save(saver, [notes, report], f"{REPO} 看看这两份 #资料", options={"ai_policy": "remote_allowed"})
    assert response.status_code == 202, response.text
    ingestion = saver.contract.check("createIngestion", response)["ingestion_id"]
    assert [file_state(saver, f) for f in (notes, report)] == ["available", "available"]  # saved: no longer waiting
    before = saver.status(ingestion)["items"]  # the first job not run: a file's item is its document to be
    assert [(i["status"], i["resource_type"], i["title"]) for i in before] == [
        ("queued", "project", REPO), ("queued", "document", "会议记录"), ("queued", "document", "report.final"),
    ]  # fmt: skip
    run()
    after = saver.status(ingestion)
    assert after["status"] == "processing"
    assert [(i["status"], i["resource_type"], i["title"], i["tags"]) for i in after["items"][1:]] == [
        ("processing", "document", "会议记录", ["资料"]), ("processing", "document", "report.final", ["资料"]),
    ]  # fmt: skip
    made = documents(saver)
    assert [row[1:] for row in made] == [
        ("report.final", uuid.UUID(report), "partial", "看看这两份", "remote_allowed", False),
        ("会议记录", uuid.UUID(notes), "partial", "看看这两份", "remote_allowed", False),
    ]
    items = {i["resource_id"]: i["id"] for i in after["items"][1:]}
    sha = {f: saver.rows("SELECT sha256 FROM artifacts WHERE id = %s", uuid.UUID(f))[0][0] for f in (notes, report)}
    assert saver.rows(
        """SELECT dedupe_key, payload, ingestion_id, item_id, state FROM jobs
           WHERE workspace_id = %s AND type = 'convert' ORDER BY dedupe_key""",
        saver.account.workspace_id,
    ) == sorted(
        (
            f"convert:{items[str(row[0])]}:{sha[str(row[2])]}:1",  # the convert version (R6-03)
            {"resource_id": str(row[0]), "item_id": items[str(row[0])]},
            uuid.UUID(ingestion),
            uuid.UUID(items[str(row[0])]),
            "queued",
        )
        for row in made
    )


def test_files_alone_make_no_item_of_the_text_whose_words_are_their_note(saver: Saver, run: Callable[[], None]) -> None:
    only = uploaded(saver, b"plain words", "words.txt")
    ingestion = save(saver, [only], "只是备注", hints={"note": "另写的"}).json()["ingestion_id"]
    run()
    (item,) = saver.status(ingestion)["items"]
    assert (item["resource_type"], item["title"]) == ("document", "words")
    assert [row[4] for row in documents(saver)] == ["只是备注\n\n另写的"]
    bare = uploaded(saver, b"<!doctype html><p>x</p>", "pages/")  # no name left once its path goes: its type's
    assert [i["title"] for i in saver.status(save(saver, [bare]).json()["ingestion_id"])["items"]] == ["HTML"]


def test_a_file_saved_before_is_merged_into_its_document_wherever_it_is(saver: Saver, run: Callable[[], None]) -> None:
    file = uploaded(saver, PDF, "a.pdf")
    save(saver, [file], "第一次")
    run()
    ((document, *_),) = documents(saver)
    with_body(saver, document)  # converted (the convert job is the next slice's): a merge and no more
    saver.rows(
        "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s RETURNING id", document
    )  # in the trash
    (shown,) = saver.contract.check("previewIngestion", preview(saver, {"asset_ids": [file], "source_kind": "manual"}))[
        "items"
    ]
    assert (shown["status"], shown["resource_id"], shown["title"]) == ("existing", str(document), "a")
    again = save(saver, [file], "第二次").json()["ingestion_id"]
    run()
    (item,) = saver.status(again)["items"]
    assert (item["status"], item["resource_id"]) == ("duplicate", str(document))
    assert [row[4:] for row in documents(saver)] == [("第一次\n\n第二次", "inherit", False)]  # back from the trash


def converts(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's convert jobs, oldest first: save, item, payload, dedupe key, state."""
    return saver.rows(
        """SELECT ingestion_id, item_id, payload, dedupe_key, state FROM jobs
           WHERE workspace_id = %s AND type = 'convert' ORDER BY created_at, id""",
        saver.account.workspace_id,
    )


def item_ids(saver: Saver, ingestion: str) -> list[uuid.UUID]:
    return [row[0] for row in saver.rows(
        "SELECT id FROM ingestion_items WHERE ingestion_id = %s ORDER BY ordinal", uuid.UUID(ingestion)
    )]  # fmt: skip


def test_a_file_merged_into_its_document_still_without_a_body_queues_its_own_conversion(
    saver: Saver, run: Callable[[], None]
) -> None:
    """ADR-083 point 2: the save that made the document may be cancelled, its convert job with it (ADR-040, R1-01);
    the later save's item has its own job, so the document still gets its body. The item waits for that job, which
    ends it, marked merged (R2-04: what the conversion finds is on this save's receipt)."""
    data = b"# shared"
    file = uploaded(saver, data, "a.md")
    first = save(saver, [file], "第一次").json()["ingestion_id"]
    run()
    second = save(saver, [file], "第二次").json()["ingestion_id"]
    run()
    ((document, *_),) = documents(saver)
    (mine,), (theirs,) = item_ids(saver, first), item_ids(saver, second)
    sha = hashlib.sha256(data).hexdigest()
    assert [row[:4] for row in converts(saver)] == [
        (uuid.UUID(first), mine, {"resource_id": str(document), "item_id": str(mine)}, f"convert:{mine}:{sha}:1"),
        (uuid.UUID(second), theirs, {"resource_id": str(document), "item_id": str(theirs), "merged": "yes"},
         f"convert:{theirs}:{sha}:1"),
    ]  # fmt: skip
    (item,) = saver.status(second)["items"]
    assert (item["status"], item["resource_id"]) == ("processing", str(document))
    assert saver.status(second)["status"] == "processing"
    assert [row[4:] for row in documents(saver)] == [("第一次\n\n第二次", "inherit", False)]  # merged already
    assert cancel(saver, first).status_code == 200
    assert [row[4] for row in converts(saver)] == ["cancelled", "queued"]  # the second's job stays
    assert [row[0] for row in documents(saver)] == [document]  # kept: the second save has it (ADR-040)


def test_a_file_merged_into_its_document_with_a_body_queues_no_conversion(
    saver: Saver, run: Callable[[], None]
) -> None:
    file = uploaded(saver, b"# shared", "a.md")
    save(saver, [file])
    run()
    ((document, *_),) = documents(saver)
    with_body(saver, document)
    again = save(saver, [file]).json()["ingestion_id"]
    run()
    assert [row[0] for row in converts(saver)] == [uuid.UUID(save_of(saver, document))]
    (item,) = saver.status(again)["items"]
    assert item["status"] == "duplicate"


def save_of(saver: Saver, document: uuid.UUID) -> str:
    ((ingestion,),) = saver.rows(
        "SELECT ingestion_id FROM resource_sources WHERE resource_id = %s ORDER BY captured_at, id LIMIT 1", document
    )
    return str(ingestion)


def with_body(saver: Saver, document: uuid.UUID) -> None:
    """The document given a current content version, as the convert job gives it one (a later slice's)."""
    with saver.db.admin() as su:
        su.execute(
            """WITH made AS (
                   INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                                parser_version, pipeline_version, status, author_kind)
                   SELECT workspace_id, id, '{}'::jsonb, repeat('a', 64), repeat('b', 64), 'test', 'rules/1',
                          'validated', 'parser'
                   FROM resources WHERE id = %s RETURNING id, resource_id)
               UPDATE resources r SET current_version_id = made.id FROM made WHERE r.id = made.resource_id""",
            (document,),
        )


@pytest.mark.parametrize(
    ("first", "then", "kept"),
    [
        ("remote_allowed", "local_only", "local_only"),  # this save's content private: the document no looser
        ("local_only", "remote_allowed", "local_only"),
        ("remote_allowed", "disabled", "disabled"),
    ],
)
def test_a_file_merged_into_its_document_takes_the_stricter_ai_policy(
    saver: Saver, run: Callable[[], None], first: str, then: str, kept: str
) -> None:
    """ADR-083 point 2: a file's merge follows a link's (pipeline.merged_policy, R1-05): the content this save brings
    (its note) is no less private than it asked, nor the document's less than it was."""
    file = uploaded(saver, b"# shared", "a.md")
    save(saver, [file], "公开的说明", options={"ai_policy": first})
    run()
    save(saver, [file], "私人的说明", options={"ai_policy": then})
    run()
    assert [row[4:6] for row in documents(saver)] == [("公开的说明\n\n私人的说明", kept)]


def test_a_new_file_is_previewed_as_its_document_titled_for_a_browser_session_only(saver: Saver) -> None:
    file = uploaded(saver, b"# x", "x.md")
    body = {"input_text": REPO, "asset_ids": [file], "source_kind": "manual"}
    shown = saver.contract.check("previewIngestion", preview(saver, body))["items"]
    assert [(i["status"], i["resource_type"], i["resource_id"], i["title"]) for i in shown] == [
        ("new", "project", None, REPO), ("new", "document", None, "x"),
    ]  # fmt: skip
    tokened = preview(saver, body, issue(saver, ["ingest:write"])[1])
    assert [i["title"] for i in saver.contract.check("previewIngestion", tokened)["items"]] == [None, None]
    assert saver.rows("SELECT count(*) FROM ingestions WHERE workspace_id = %s", saver.account.workspace_id) == [(0,)]


def stashed(saver: Saver, app: FastAPI, data: bytes, media_type: str) -> str:
    """An original stored as the fetch job stores one (available, not an upload)."""
    ws = saver.account.workspace_id
    with app.state.engine.begin() as conn:
        conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})
        return str(storage.put(conn, app.state.config, ws, data, media_type).id)


@pytest.mark.parametrize("which", ["another workspace's", "none", "quarantined", "deleted", "a fetched page"])
def test_a_file_the_save_does_not_take_is_refused_by_its_field_and_nothing_is_written(
    saver: Saver, app: FastAPI, make_account: Callable[..., Account], contract: Contract, which: str
) -> None:
    mine = uploaded(saver, b"mine", "mine.txt")
    if which == "another workspace's":
        page = browser(app)
        other = make_account()
        files = [mine, uploaded(Saver(page, sign_in(page, other), other, saver.db, contract), b"theirs", "t.txt")]
    elif which == "none":
        files = [mine, str(uuid.uuid4())]
    elif which in ("quarantined", "deleted"):
        saver.rows("UPDATE artifacts SET state = %s WHERE id = %s RETURNING id", which, uuid.UUID(mine))
        files = [mine]
    else:
        files = [mine, stashed(saver, app, b"WARC/1.1\r\n\r\n", "application/warc")]
    for answered in (save(saver, files, "说明"), preview(saver, {"asset_ids": files, "source_kind": "manual"})):
        assert answered.status_code == 422
        assert answered.json()["error"]["details"] == {"fields": ["body.asset_ids"]}
    assert saver.counts() == (0, 0, 0)
    assert file_state(saver, mine) == ("staged" if which not in ("quarantined", "deleted") else which)


@pytest.mark.parametrize(("links", "files"), [(199, 1), (200, 1), (180, 20), (181, 20)])
def test_links_and_files_are_counted_together_at_most_200_items(saver: Saver, links: int, files: int) -> None:
    """ADR-083 point 2 (R1-04): the text's links and the files are the items, at most batch_max_items; one more is 422
    naming the fields written and the limit, before anything is written or a file made available."""
    named = [uploaded(saver, f"file {n}".encode(), f"{n}.txt") for n in range(files)]
    text = "\n".join(f"https://example.org/{n}" for n in range(links))
    asked = {"input_text": text, "asset_ids": named, "source_kind": "manual"}
    taken = links + files <= 200
    for answered in (preview(saver, asked), save(saver, named, text)):
        if taken:
            assert answered.status_code in (200, 202), answered.text
            continue
        assert answered.status_code == 422
        details = answered.json()["error"]["details"]
        assert details == {"fields": ["body.asset_ids", "body.input_text"], "limit": "batch_max_items"}
    if taken:
        assert saver.rows(
            "SELECT count(*) FROM ingestion_items WHERE workspace_id = %s", saver.account.workspace_id
        ) == [(links + files,)]
    else:
        assert saver.counts() == (0, 0, 0)
        assert {file_state(saver, file) for file in named} == {"staged"}


@pytest.mark.parametrize("extract", ["github", "any"])
def test_files_with_a_link_list_are_refused_until_t049(saver: Saver, extract: str) -> None:
    """ADR-083 point 2 (R1-07): /开源 and /网页 with a file read its lines as links (T049, ADR-082); until then the
    file is not saved as a note: 422 naming body.asset_ids, nothing written. contracts/examples.json's own request."""
    (example,) = [
        each["value"] for each in json.loads((ROOT / "contracts/examples.json").read_text(encoding="utf-8"))
        if each["name"] == "command_open_source_with_link_file"
    ]  # fmt: skip
    file = uploaded(saver, b"https://github.com/acme/tool a tool\n", "links.txt")
    asked = {**example, "asset_ids": [file], "options": {**example["options"], "link_extract": extract}}
    for answered in (preview(saver, asked), saver.post(asked)):
        assert answered.status_code == 422
        assert answered.json()["error"]["details"] == {"fields": ["body.asset_ids"]}
    assert saver.counts() == (0, 0, 0)
    assert file_state(saver, file) == "staged"
    text_only = {key: value for key, value in asked.items() if key != "asset_ids"} | {"input_text": REPO}
    assert preview(saver, text_only).status_code == 200  # a link list in the text alone: taken, as before
    assert saver.post(text_only).status_code == 202
    plain = {key: value for key, value in asked.items() if key != "command"}
    plain["options"] = {**asked["options"], "link_extract": "none"}
    assert saver.post(plain).status_code == 202  # no link list asked for: the file is a note


@pytest.mark.parametrize("command", sorted(LINK_LISTS))
def test_files_with_the_bar_s_link_list_command_are_refused_until_t049(
    saver: Saver, run: Callable[[], None], command: str
) -> None:
    """ADR-083 point 2 (R2-02): the command bar sends /开源's and /网页's command, with the hints and options
    contracts/commands.json gives it (App.saveOf), and no link_extract; their files are link lists all the same. The
    request as the bar builds it is refused, naming body.asset_ids, and no document is made; the same request less its
    command is previewed and saved as before (R3-04: the command alone decides)."""
    commands = json.loads((ROOT / "contracts/commands.json").read_text(encoding="utf-8"))["commands"]
    (entry,) = [each for each in commands if each["id"] == command]
    assert "link_extract" not in entry["options"]
    file = uploaded(saver, b"https://github.com/acme/tool\n", "links.txt")
    asked = {"source_kind": "manual", "client": "web", "command": command, "hints": {**entry["hints"]},
             "options": {**entry["options"]}, "asset_ids": [file]}  # fmt: skip
    for answered in (preview(saver, asked), saver.post(asked)):
        assert answered.status_code == 422
        assert answered.json()["error"]["details"] == {"fields": ["body.asset_ids"]}
    run()
    assert documents(saver) == []
    assert saver.counts() == (0, 0, 0)
    assert file_state(saver, file) == "staged"
    plain = {key: value for key, value in asked.items() if key != "command"}
    assert preview(saver, plain).status_code == 200
    assert saver.post(plain).status_code == 202
    run()
    assert [(source, state) for _, _, source, state, *_ in documents(saver)] == [(uuid.UUID(file), "partial")]


def test_files_together_at_most_100_mib(saver: Saver) -> None:
    size = uploads.FILE_MAX_BYTES  # four of the largest make the limit exactly
    assert 4 * size == uploads.BATCH_MAX_BYTES
    big = [uploaded(saver, bytes([ord("a") + n]) * size, f"{n}.txt") for n in range(4)]
    one_more = uploaded(saver, b"e", "e.txt")
    refused = save(saver, [*big, one_more])
    assert refused.status_code == 422
    error = saver.contract.check("createIngestion", refused)["error"]
    assert error["details"] == {"fields": ["body.asset_ids"], "limit": "batch_files_max_bytes"}
    assert save(saver, big).status_code == 202


def test_a_file_named_again_counts_again_in_the_total(saver: Saver, run: Callable[[], None]) -> None:
    """ADR-083 point 2 (R6-02): batch_files_max_bytes bounds the bytes of one drop (docs/31); the same bytes dropped
    five times were sent five times, one upload though they are. Four namings of a 25 MiB file make 100 MiB exactly;
    a fifth is over, in the preview and the save alike, and nothing is written."""
    one = uploaded(saver, b"a" * uploads.FILE_MAX_BYTES, "big.txt")
    other = uploaded(saver, b"b", "small.txt")
    for named in ([one] * 5, [one] * 4 + [other], [*[one] * 2, other, *[one] * 2]):
        asked = {"source_kind": "manual", "asset_ids": named}
        for answered in (preview(saver, asked), saver.post(asked)):
            assert answered.status_code == 422, named
            assert answered.json()["error"]["details"] == {
                "fields": ["body.asset_ids"],
                "limit": "batch_files_max_bytes",
            }
    run()
    assert saver.counts() == (0, 0, 0)
    assert file_state(saver, one) == "staged"
    asked = {"source_kind": "manual", "asset_ids": [one] * 4}
    assert preview(saver, asked).status_code == 200
    assert saver.post(asked).status_code == 202


def test_a_save_that_names_its_file_twice_is_cancelled_and_its_document_goes_to_the_trash(
    saver: Saver, run: Callable[[], None]
) -> None:
    """ADR-083 point 2 (R7-02): the second naming merges into the document the first made, in the same save: no user's
    change, its user revision still its first, so a cancel of the save before the conversion moves the document to the
    trash (ADR-040). One another save merged into has another source and a user revision more: it stays. A save that
    names twice a file whose document another save made adds one for each naming: the document has another source."""

    def user_revision(document: Any) -> int:
        ((revision,),) = saver.rows("SELECT user_revision FROM resources WHERE id = %s", document)
        return int(revision)

    file = uploaded(saver, b"# twice", "a.md")
    ingestion = str(save(saver, [file, file]).json()["ingestion_id"])
    run()
    ((document, *_, trashed),) = documents(saver)
    assert (user_revision(document), trashed) == (1, False)
    assert cancel(saver, ingestion).status_code == 200
    assert [(row[0], row[6]) for row in documents(saver)] == [(document, True)]

    other = uploaded(saver, b"# kept", "b.md")
    first = str(save(saver, [other]).json()["ingestion_id"])
    run()
    assert save(saver, [other]).status_code == 202
    run()
    kept = next(row[0] for row in documents(saver) if row[2] == uuid.UUID(other))
    assert user_revision(kept) == 2
    assert cancel(saver, first).status_code == 200
    assert [(row[0], row[6]) for row in documents(saver)] == [(document, True), (kept, False)]

    third = uploaded(saver, b"# third", "c.md")
    assert save(saver, [third]).status_code == 202
    run()
    assert save(saver, [third, third]).status_code == 202
    run()
    merged = next(row[0] for row in documents(saver) if row[2] == uuid.UUID(third))
    assert user_revision(merged) == 3


def test_the_same_bytes_dropped_twice_are_two_items_and_one_document(saver: Saver, run: Callable[[], None]) -> None:
    """ADR-083 point 2 (R4-02): two files of the same bytes are one upload; named twice in asset_ids, each naming is an
    item, in order, as a link written twice is: the preview has the second repeated, the save makes one document and
    merges the second item into it (its body still to come: a convert job of its own, marked merged, R2-04)."""
    first, again = uploaded(saver, b"# same", "a.md"), uploaded(saver, b"# same", "copy of a.md")
    assert first == again
    asked = {"source_kind": "manual", "client": "web", "asset_ids": [first, again]}
    items = saver.contract.check("previewIngestion", preview(saver, asked))["items"]
    assert [(i["status"], i["resource_id"], i["resource_type"], i["title"]) for i in items] == [
        ("new", None, "document", "a"), ("repeated", None, "document", "a"),
    ]  # fmt: skip
    response = saver.post(asked)
    assert response.status_code == 202, response.text
    run()
    ((document, *_),) = documents(saver)
    received = saver.status(response.json()["ingestion_id"])["items"]
    assert [(i["status"], i["resource_id"]) for i in received] == [("processing", str(document))] * 2
    converts = saver.rows(
        """SELECT i.ordinal, j.payload ->> 'merged' FROM jobs j
           JOIN ingestion_items i ON i.workspace_id = j.workspace_id AND i.id = j.item_id
           WHERE j.workspace_id = %s AND j.type = 'convert' ORDER BY i.ordinal""",
        saver.account.workspace_id,
    )
    assert converts == [(0, None), (1, pipeline.MERGED)]
    later = saver.contract.check("previewIngestion", preview(saver, asked))["items"]
    assert [(i["status"], i["resource_id"]) for i in later] == [
        ("existing", str(document)), ("repeated", str(document)),
    ]  # fmt: skip


def test_an_old_word_file_is_previewed_and_saved_as_a_document(saver: Saver, run: Callable[[], None]) -> None:
    """ADR-083 point 2 (R4-04): old DOC is among the types a save takes; its original is kept and not converted
    (DOC_LEGACY: the convert job's)."""
    doc = uploaded(saver, compound_files.doc(), "旧报告.doc")
    asked = {"source_kind": "manual", "client": "web", "asset_ids": [doc]}
    (item,) = saver.contract.check("previewIngestion", preview(saver, asked))["items"]
    assert (item["status"], item["resource_type"], item["title"]) == ("new", "document", "旧报告")
    assert saver.post(asked).status_code == 202
    run()
    assert [(str(row[2]), row[3]) for row in documents(saver)] == [(doc, "partial")]


def test_a_file_gone_before_the_first_job_fails_its_item_alone(saver: Saver, run: Callable[[], None]) -> None:
    kept, gone = uploaded(saver, b"kept", "kept.txt"), uploaded(saver, b"gone", "gone.txt")
    ingestion = save(saver, [kept, gone]).json()["ingestion_id"]
    saver.rows("UPDATE artifacts SET state = 'quarantined' WHERE id = %s RETURNING id", uuid.UUID(gone))
    run()
    assert [(i["status"], i["warnings"]) for i in saver.status(ingestion)["items"]] == [
        ("processing", []), ("failed", [pipeline.ITEM_FAILED]),
    ]  # fmt: skip
    assert [row[1] for row in documents(saver)] == ["kept"]


def behind(saver: Saver, holder_pid: int) -> int:
    """The backends waiting on the holder's lock, directly or behind another that waits on it (a row's second waiter
    waits on the first one's place in the queue)."""
    stuck, pids = {holder_pid}, waiting(saver)
    while more := {pid for pid in pids if pid not in stuck and set(blockers(saver, pid)) & stuck}:
        stuck |= more
    return len(stuck) - 1


def first_job(engine: Engine, job: jobs.Claimed) -> None:
    """A save's first job run and written back, as the worker does."""
    done = pipeline._ingest(job, threading.Event())
    assert isinstance(done, worker.Done)
    jobs.complete(engine, job, done.write)


def test_two_saves_of_one_file_at_once_make_one_document(saver: Saver, engine: Engine) -> None:
    """Each save's first job holds the file's row while it looks for its document and makes one: the second waits,
    then finds the first's and merges into it; that one has no body yet, so the merged item waits for its own
    conversion too (R2-04)."""
    file = uploaded(saver, PDF, "a.pdf")
    first, second = (save(saver, [file], note).json()["ingestion_id"] for note in ("一", "二"))
    made = []
    with saver.db.admin() as holder:
        holder.autocommit = False
        holder.execute("SELECT 1 FROM artifacts WHERE id = %s FOR UPDATE", (uuid.UUID(file),))
        (holder_pid,) = holder.execute("SELECT pg_backend_pid()").fetchone() or (0,)
        for waiters in (1, 2):  # the first save's job, then the second's, each once it waits for the file
            job = jobs.claim(engine, saver.account.workspace_id, [pipeline.INGEST])
            assert job is not None
            made.append(Background(functools.partial(first_job, engine, job)))
            deadline = time.monotonic() + 10
            while behind(saver, holder_pid) < waiters:
                assert time.monotonic() < deadline, "the save never waited for the file"
                time.sleep(0.05)
        holder.commit()
    for call in made:
        call.finish()
    assert [row[4] for row in documents(saver)] == ["一\n\n二"]
    states = sorted(i["status"] for key in (first, second) for i in saver.status(key)["items"])
    assert states == ["processing", "processing"]
