"""The structure job (T007 slice 9, ADR-062) against the live database, the parsing child, a local site the test
controls and the fake model as a remote entry: a page's version made by rules is shown to the model in part (the
prompt, the schema, the version's id and its blocks, bounded), and what a reply that is the contract's proposes is
applied where the document allows it and kept as a new current version; any other reply is asked once more, then
dropped; a result not faithful to the version, a version no longer current, or no model, leaves the rules version as
it is."""

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from conftest import ROOT, LiveDatabase
from sqlalchemy import Engine, event
from sqlalchemy.exc import OperationalError
from test_ai_settings_api import add_connector
from test_cancel_retry_api import Background, behind, blockers, cancel, issue, waiting
from test_egress import entry, remote_allowed, routing, settings
from test_egress_settlement import add_entry
from test_extract_job import ARTICLE, FILLER, admin, resource, versions
from test_fetch import Site, reply
from test_fetch_job import HTML, alone, config, dns, engine, link, saver, site, sites
from test_ingestions_api import Saver
from test_intent_job import RECORD, Recording

from app import extracting, fetching, jobs, pipeline, structuring, worker
from app.ai import egress, generate, outbound
from app.ai.fake import Request
from app.config import AppConfig
from app.content import canonical, sandbox, structure

__all__ = ["alone", "config", "dns", "engine", "remote_allowed", "saver", "site", "sites"]  # fixtures
SHOWN = [  # ARTICLE's blocks as the model is shown them
    {"id": "b_1", "type": "heading", "parent": None, "protected": False, "text": "标题", "level": 1},
    {"id": "b_2", "type": "paragraph", "parent": None, "protected": False, "text": "正文第一段。"},
    {"id": "b_3", "type": "code", "parent": None, "protected": True, "text": "code  kept"},
    {
        "id": "b_4",
        "type": "paragraph",
        "parent": None,
        "protected": False,
        "text": ("第二段" * 165)[: structuring.CLIP],
    },
]


class Model(Recording):
    """The recording fake, doing what else a test has happen once a request was taken and the egress's locks let go,
    before its reply is read (`after`)."""

    def __init__(self) -> None:
        super().__init__()
        self.after: Callable[[], None] | None = None

    def answer(self, request: Request) -> outbound.Reply:
        if self.after is not None:
            self.after()
        return super().answer(request)


@pytest.fixture
def fake(saver: Saver, live_db: LiveDatabase, remote_allowed: None) -> Model:
    """The fake as the saver's workspace's remote model for public content."""
    settings(live_db, saver.account)
    routing(live_db, saver.account, generation_public=add_entry(live_db, saver.account, "remote", ""))
    return Model()


@pytest.fixture
def run(engine: Engine, config: AppConfig, fake: Model) -> Callable[..., None]:
    """Runs the save, fetch and extract jobs, then (`structures`) the structure jobs, each until none is left now."""
    stages = [pipeline.HANDLERS, {pipeline.FETCH: fetching.handler(config, engine)},
              {extracting.EXTRACT: extracting.handler(config, engine)}]  # fmt: skip
    structures = {structuring.STRUCTURE: structuring.handler(config, engine, fake=fake)}

    def go(structured: bool = True) -> None:
        for handlers in stages + ([structures] if structured else []):
            while worker.cycle(engine, handlers, timedelta(seconds=30)):
                pass

    return go


def saved(saver: Saver, site: Site, run: Callable[..., None], body: bytes = ARTICLE) -> str:
    """An article saved and its page read into its first version (its structure job queued, not run): its link."""
    site.routes["/a"] = reply(200, body, HTML)
    url = link(site, "/a")
    saver.save(url)
    run(structured=False)
    return url


def structure_jobs(saver: Saver) -> list[tuple[Any, ...]]:
    return saver.rows(
        """SELECT id, state, error_code, payload, dedupe_key, ingestion_id, item_id FROM jobs
           WHERE workspace_id = %s AND type = 'structure' ORDER BY created_at""",
        saver.account.workspace_id,
    )


def runs(saver: Saver) -> list[tuple[Any, ...]]:
    return saver.rows(
        """SELECT purpose, prompt_version, state, result->'output_valid' FROM ai_runs
           WHERE workspace_id = %s ORDER BY created_at""",
        saver.account.workspace_id,
    )


def answer(*operations: dict[str, Any], version: Any) -> str:
    return json.dumps(
        {"schema_version": "2.0", "source_version_id": str(version),
         "operations": [{"reason": "理由", **operation} for operation in operations]},
        ensure_ascii=False,
    )  # fmt: skip


def test_an_extraction_queues_a_structure_job_for_the_version_it_made(
    saver: Saver, site: Site, run: Callable[..., None]
) -> None:
    url = saved(saver, site, run)
    made, _, current, *_ = resource(saver, url)
    ((save,),) = saver.rows("SELECT id FROM ingestions WHERE workspace_id = %s", saver.account.workspace_id)
    ((_, state, code, payload, key, ingestion, item),) = structure_jobs(saver)
    assert (state, code, ingestion, item) == ("queued", None, save, None)  # R4-F01: a job of the save, not its item's
    assert payload == {"resource_id": str(made), "version_id": str(current),
                       "requested_by": str(saver.account.user_id)}  # fmt: skip
    assert key == f"structure:{current}:structure-v2"


def test_a_page_kept_as_a_link_gets_no_structure_job(saver: Saver, site: Site, run: Callable[..., None]) -> None:
    saved(saver, site, run, b"<html><body><p>short</p></body></html>")
    assert structure_jobs(saver) == []


def test_the_model_is_shown_the_prompt_the_schema_the_version_and_its_blocks_bounded(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    url = saved(saver, site, run)
    _, _, current, *_ = resource(saver, url)
    fake.reply_for("structure", answer(version=current))
    run()
    prompt = (ROOT / "prompts/structure.md").read_text(encoding="utf-8").rstrip("\n")
    schema = (ROOT / "contracts/structure_ops.schema.json").read_text(encoding="utf-8")
    ((sent,),) = [fake.bodies]
    assert set(sent) == {"model", "messages", "max_tokens", "response_format"}
    assert (sent["model"], sent["max_tokens"], sent["response_format"]) == ("fake-m", 8192, {"type": "json_object"})
    system, user = sent["messages"]
    assert system == {"role": "system", "content": prompt + "\n\n" + schema}
    assert user["role"] == "user"
    assert json.loads(user["content"]) == {"source_version_id": str(current), "blocks": SHOWN}
    assert runs(saver) == [("structure", "structure-v2", "succeeded", True)]


def test_the_model_is_shown_the_first_blocks_only_in_document_order_with_their_parents(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(structuring, "MAX_BLOCKS", 4)
    body = (
        "<html><body><h2>甲</h2><blockquote><p>引</p><pre>x = 1</pre></blockquote><p>后</p>"
        f"<p>{'字' * extracting.SHORT_CHARS}</p></body></html>"
    ).encode()
    url = saved(saver, site, run, body)
    _, _, current, *_ = resource(saver, url)
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_5"]}, version=current))
    run()
    ((sent,),) = [fake.bodies]
    assert json.loads(sent["messages"][1]["content"])["blocks"] == [
        {"id": "b_1", "type": "heading", "parent": None, "protected": False, "text": "甲", "level": 2},
        {"id": "b_2", "type": "quote", "parent": None, "protected": True, "text": ""},
        {"id": "b_3", "type": "paragraph", "parent": "b_2", "protected": False, "text": "引"},
        {"id": "b_4", "type": "code", "parent": "b_2", "protected": True, "text": "x = 1"},
    ]
    assert resource(saver, url)[2] == current  # b_5 was not shown: refused, nothing applied


def test_the_model_is_shown_two_hundred_blocks_of_two_hundred_characters_at_most(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    """R1-F06: MAX_BLOCKS and CLIP as they are, not patched: a page of 201 paragraphs, the first of 201 characters.
    The model is shown the first 200 blocks, the first one's first 200 characters; an operation on the 200th is
    applied, one on the 201st refused (unknown_block: not shown)."""
    paragraphs = ["字" * 201] + [f"这是第{n}段的正文。" for n in range(2, 202)]
    page = "".join(["<html><body>", *(f"<p>{paragraph}</p>" for paragraph in paragraphs), "</body></html>"])
    url = saved(saver, site, run, page.encode())
    _, _, rules, *_ = resource(saver, url)
    ((ast,),) = saver.rows("SELECT canonical_ast FROM content_versions WHERE id = %s", rules)
    assert [(block["id"], block["text"]) for block in ast["blocks"]] == [
        (f"b_{n}", paragraph) for n, paragraph in enumerate(paragraphs, 1)
    ]
    excluded = [{"op": "exclude_suggestion", "block_ids": [f"b_{n}"]} for n in (200, 201)]
    fake.reply_for("structure", answer(*excluded, version=rules))
    run()
    ((sent,),) = [fake.bodies]
    blocks = json.loads(sent["messages"][1]["content"])["blocks"]
    assert [block["id"] for block in blocks] == [f"b_{n}" for n in range(1, 201)]
    assert [block["text"] for block in blocks] == ["字" * 200, *paragraphs[1:200]]
    current, _ = current_of(saver, url)
    ((made, report),) = saver.rows("SELECT canonical_ast, cleaning_report FROM content_versions WHERE id = %s", current)
    assert [block["id"] for block in made["blocks"] if block["attrs"].get("excluded")] == ["b_200"]
    assert report["structure"]["refused"] == [{"at": 1, "code": structure.UNKNOWN}]


def test_a_block_cleaning_folded_is_shown_as_folded(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    url = saved(saver, site, run, f"<html><body>{FILLER}<p>扫码关注我们</p></body></html>".encode())
    _, _, current, *_ = resource(saver, url)
    fake.reply_for("structure", answer(version=current))
    run()
    ((sent,),) = [fake.bodies]
    assert json.loads(sent["messages"][1]["content"])["blocks"] == [
        {"id": "b_1", "type": "paragraph", "parent": None, "protected": False,
         "text": "字" * structuring.CLIP},
        {"id": "b_2", "type": "paragraph", "parent": None, "protected": False, "text": "扫码关注我们", "folded": True},
    ]  # fmt: skip


def test_a_reply_that_is_the_contract_s_is_applied_and_kept_as_the_current_version(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    url = saved(saver, site, run)
    made, _, rules, revision, _, title, artifact = resource(saver, url)
    fake.reply_for(
        "structure",
        answer(
            {"op": "set_heading", "block_ids": ["b_2"], "level": 2},
            {"op": "fold", "block_ids": ["b_3"]},  # frozen: refused alone
            {"op": "set_code_language", "block_ids": ["b_3"], "language": "python", "evidence": "code"},
            {"op": "exclude_suggestion", "block_ids": ["b_4"]},
            version=rules,
        ),
    )
    run()
    ((_, state, code, *_),) = structure_jobs(saver)
    assert (state, code) == ("succeeded", None)
    by_id = {row[0]: row for row in versions(saver)}
    _, _, raw, ast, content_hash, _, parser, _, _, report, _, _ = by_id[rules]
    _, state, current, now, _, now_title, _ = resource(saver, url)
    assert (state, now, now_title) == ("ready", revision + 1, title)
    assert current != rules
    (_, of, new_raw, new_ast, new_hash, new_source, new_parser, new_pipeline, new_fidelity, new_report, new_status,
     new_author) = by_id[current]  # fmt: skip
    canonical.checked(new_ast)
    assert (of, new_raw, new_source, new_parser, new_pipeline) == (
        made,
        raw,
        content_hash,
        parser,
        "rules/1 structure-v2",
    )
    assert (new_hash, new_status, new_author, new_fidelity) == (
        canonical.document_hash(new_ast),
        "validated",
        "parser",
        {},
    )
    assert [(block["id"], block["type"], block["attrs"]) for block in new_ast["blocks"]] == [
        ("b_1", "heading", {"level": 1}),
        ("b_2", "heading", {"level": 2}),
        ("b_3", "code", {"language": "python", "raw_code": "code  kept"}),
        ("b_4", "paragraph", {"excluded": True}),
    ]
    assert {key: new_ast[key] for key in ("title", "language", "source")} == {
        key: ast[key] for key in ("title", "language", "source")
    }
    ((run_id,),) = saver.rows("SELECT id FROM ai_runs WHERE workspace_id = %s", saver.account.workspace_id)
    assert new_report == report | {
        "structure": {
            "run": str(run_id), "prompt_version": "structure-v2",
            "applied": [{"op": "set_heading", "block_ids": ["b_2"], "level": 2},
                        {"op": "set_code_language", "block_ids": ["b_3"], "language": "python"},
                        {"op": "exclude_suggestion", "block_ids": ["b_4"]}],
            "refused": [{"at": 1, "code": structure.FROZEN}],
        }
    }  # fmt: skip
    assert saver.rows("SELECT artifact_id, role FROM version_artifacts WHERE version_id = %s", current) == [
        (artifact, "source")
    ]
    assert runs(saver) == [("structure", "structure-v2", "succeeded", True)]


def admin_retry(saver: Saver, job: Any) -> None:
    """An administrator's retry of a job that failed for good (adminRetryJob: admin_job_action, docs/16)."""
    with saver.db.admin() as su:
        su.execute("SELECT set_config('app.instance_admin', 'on', false)")
        su.execute("SELECT * FROM admin_job_action(%s, 'retry')", (job,))


def current_of(saver: Saver, url: str) -> tuple[Any, int]:
    _, _, current, revision, *_ = resource(saver, url)
    return current, revision


def test_a_reply_not_the_contract_s_is_asked_once_more_then_dropped(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, caplog: pytest.LogCaptureFixture
) -> None:
    url = saved(saver, site, run)
    before = current_of(saver, url)
    fake.reply_for("structure", answer({"op": "rewrite", "block_ids": ["b_2"]}, version=before[0]))
    with caplog.at_level(logging.WARNING):
        run()
    ((job, state, code, *_),) = structure_jobs(saver)
    assert (state, code) == ("failed", "invalid_output")
    assert current_of(saver, url) == before
    assert len(versions(saver)) == 1
    assert runs(saver) == [("structure", "structure-v2", "succeeded", False)] * 2
    assert f"structure reply discarded: not the contract's twice (job {job})" in caplog.messages


def test_a_reply_about_another_version_is_not_the_contract_s(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    url = saved(saver, site, run)
    before = current_of(saver, url)
    fake.answers.extend(  # each call's reply, in turn
        answer({"op": "fold", "block_ids": ["b_2"]}, version=version) for version in (uuid.uuid4(), before[0])
    )
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert runs(saver) == [
        ("structure", "structure-v2", "succeeded", False),
        ("structure", "structure-v2", "succeeded", True),
    ]
    current, revision = current_of(saver, url)
    assert (current != before[0], revision) == (True, before[1] + 1)


@pytest.mark.parametrize("dropped", [False, True], ids=["first", "after a dropped reply"])
def test_a_result_not_faithful_fails_the_job_and_keeps_the_rules_version(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch, dropped: bool
) -> None:
    """Whether it is the first reply's or the second's (the first off the contract): the job fails for it, not for the
    replies dropped, and asks nothing more."""
    url = saved(saver, site, run)
    before = current_of(saver, url)
    real = structure._apply

    def wrong(operation: Any, places: Any) -> None:
        real(operation, places)
        places["b_2"].block["text"] = "改写过的正文"

    monkeypatch.setattr(structure, "_apply", wrong)
    fake.answers.extend(  # each call's reply, in turn
        answer({"op": op, "block_ids": ["b_2"]}, version=before[0]) for op in ["rewrite"] * dropped + ["fold"]
    )
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("failed", structure.REVIEW)]
    assert current_of(saver, url) == before
    assert len(versions(saver)) == 1
    assert runs(saver) == [("structure", "structure-v2", "succeeded", False)] * dropped + [
        ("structure", "structure-v2", "succeeded", True)
    ]  # not asked again


@pytest.mark.parametrize(
    "meanwhile", ["nothing", "another version current", "the key's version validated", "the key's version a candidate"]
)
@pytest.mark.parametrize("last", [False, True], ids=["attempts left", "the last attempt"])
def test_a_result_not_faithful_ends_the_job_whoever_ends_it(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch, last: bool,
    meanwhile: str,
) -> None:  # fmt: skip
    """R1-F02: the lease lost once the reply was marked, before the failure was written back. Whoever ends the job
    after, as the run's record says: the next attempt (attempts left) or the reaper (the last lease) ends it
    CONTENT_REVIEW_REQUIRED, the model not asked again, the rules version as it is. R2-F02: whatever came meanwhile,
    before the version's checks (another version made current; the result's key taken by a version, validated or
    not): the record is read first."""
    url = saved(saver, site, run)
    before = current_of(saver, url)
    ws = saver.account.workspace_id
    real_apply, real_mark = structure._apply, structuring._mark

    def wrong(operation: Any, places: Any) -> None:
        real_apply(operation, places)
        places["b_2"].block["text"] = "改写过的正文"

    def lost(*args: Any, **kwargs: Any) -> bool:  # marked, then the lease another's; R3-F05: the mark's answer
        marked = real_mark(*args, **kwargs)
        assert marked is True
        admin(saver, """UPDATE jobs SET lease_token = gen_random_uuid(),
                                        attempt = CASE WHEN %s THEN max_attempts ELSE attempt END
                        WHERE workspace_id = %s AND type = 'structure'""", last, ws)  # fmt: skip
        return marked

    monkeypatch.setattr(structure, "_apply", wrong)
    monkeypatch.setattr(structuring, "_mark", lost)
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=before[0]))
    run()
    assert [row[1] for row in structure_jobs(saver)] == ["running"]  # its failure not written back: the lease lost
    current = before[0]
    if meanwhile == "another version current":
        current = another_version(saver, url, before[0])
    elif meanwhile != "nothing":
        key_version(saver, before[0], "validated" if meanwhile == "the key's version validated" else "candidate")
    admin(saver, """UPDATE jobs SET lease_expires_at = now() - interval '1 minute'
                    WHERE workspace_id = %s AND type = 'structure'""", ws)  # fmt: skip
    run()  # reaped: taken up again, or (the last lease) ended
    assert [row[1:3] for row in structure_jobs(saver)] == [("failed", structure.REVIEW)]
    revision = before[1] + (meanwhile == "another version current")  # R3-F05: the test's own change alone
    assert (current_of(saver, url), len(fake.calls)) == ((current, revision), 1)
    assert len(versions(saver)) == (1 if meanwhile == "nothing" else 2)


@pytest.mark.parametrize(
    ("dropped", "switched"),
    [(0, False), (1, False), (0, True)],
    ids=["the first reply", "after a dropped reply", "another version made current meanwhile"],
)
def test_a_result_not_faithful_whose_mark_is_refused_twice_still_fails_the_job(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch, dropped: int,
    switched: bool,
) -> None:  # fmt: skip
    """R3-F03: the mark of a result not faithful refused twice (the database unreachable for a moment): the result is
    still not faithful, so the attempt still fails the job CONTENT_REVIEW_REQUIRED, its failure written back under its
    lease (jobs.fail), not as a handler's error to be retried: the model not asked again, and, after a dropped reply,
    not invalid_output either. R5-F02: the failure carries the mark (worker.Fail's write, in the transaction that
    records it, before the job's records are read): the run says its result was not faithful, so the job fails so
    though another version was made current while the model answered (R4-F03), and an administrator's retry ends it
    so again, the model not asked."""
    url = saved(saver, site, run)
    before = current_of(saver, url)
    made: list[Any] = []

    def switch() -> None:
        fake.after = None
        made.append(another_version(saver, url, before[0]))

    fake.after = switch if switched else None
    real_apply, real_marked = structure._apply, structuring._marked
    refused: list[Any] = []

    def wrong(operation: Any, places: Any) -> None:
        real_apply(operation, places)
        places["b_2"].block["text"] = "改写过的正文"

    def refusing(engine: Engine, job: Any, made: Any, valid: bool, faithful: bool, lost: threading.Event) -> bool:
        if not faithful:
            refused.append(made)
            raise OperationalError("UPDATE ai_runs", {}, ConnectionError("the database refused it"))
        return real_marked(engine, job, made, valid, faithful, lost)

    monkeypatch.setattr(structure, "_apply", wrong)
    monkeypatch.setattr(structuring, "_marked", refusing)
    fake.answers.extend(
        [answer({"op": "rewrite", "block_ids": ["b_2"]}, version=before[0])] * dropped
        + [answer({"op": "fold", "block_ids": ["b_2"]}, version=before[0])]
    )
    run()
    assert len(refused) == 2
    now = (made[0], before[1] + 1) if switched else before
    assert (current_of(saver, url), len(fake.calls)) == (now, 1 + dropped)
    assert [row[1:3] for row in structure_jobs(saver)] == [("failed", structure.REVIEW)]
    marked = [("structure", "structure-v2", "succeeded", False)] * dropped + [
        ("structure", "structure-v2", "succeeded", True)
    ]
    assert runs(saver) == marked
    ((job, *_),) = structure_jobs(saver)
    admin_retry(saver, job)
    run()
    assert (current_of(saver, url), len(fake.calls), runs(saver)) == (now, 1 + dropped, marked)
    assert [row[1:3] for row in structure_jobs(saver)] == [("failed", structure.REVIEW)]


def test_a_reply_read_by_an_attempt_that_lost_its_lease_is_not_marked(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2-F03: an attempt read its reply, then lost its lease before it marked it (paused past it, say): it writes
    nothing, neither the mark (here: its result not faithful) nor the job's end. Its run stays read and never checked,
    a reply not taken; the next attempt asks once more and keeps a good reply."""
    url = saved(saver, site, run)
    before = current_of(saver, url)
    ws = saver.account.workspace_id
    real_apply, real_mark = structure._apply, structuring._mark

    def wrong(operation: Any, places: Any) -> None:
        real_apply(operation, places)
        places["b_2"].block["text"] = "改写过的正文"

    def late(*args: Any, **kwargs: Any) -> Any:  # the lease another's, then the mark
        admin(saver, "UPDATE jobs SET lease_token = gen_random_uuid() WHERE workspace_id = %s AND type = 'structure'",
              ws)  # fmt: skip
        return real_mark(*args, **kwargs)

    monkeypatch.setattr(structure, "_apply", wrong)
    monkeypatch.setattr(structuring, "_mark", late)
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=before[0]))
    run()
    assert [row[1] for row in structure_jobs(saver)] == ["running"]
    assert runs(saver) == [("structure", "structure-v2", "succeeded", None)]  # read, never checked
    monkeypatch.setattr(structure, "_apply", real_apply)
    monkeypatch.setattr(structuring, "_mark", real_mark)
    admin(saver, """UPDATE jobs SET lease_expires_at = now() - interval '1 minute'
                    WHERE workspace_id = %s AND type = 'structure'""", ws)  # fmt: skip
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    current, revision = current_of(saver, url)
    assert (current != before[0], revision, len(fake.calls)) == (True, before[1] + 1, 2)
    assert runs(saver) == [
        ("structure", "structure-v2", "succeeded", None),
        ("structure", "structure-v2", "succeeded", True),
    ]


def test_a_mark_waits_for_the_job_s_row_and_checks_the_lease_after_it(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """R2-F03: a mark takes the job's row lock first, then checks the lease: another transaction that holds the row
    and ends the lease (as the reaper would) is waited for, and the mark, the lease gone once that committed, writes
    nothing. Checked without the lock, it would read the lease as it was and write the mark."""
    saved(saver, site, run)
    ws = uuid.UUID(str(saver.account.workspace_id))
    claimed = jobs.claim(engine, ws, [structuring.STRUCTURE])
    assert claimed is not None
    ((made,),) = saver.rows(RECORD, ws, claimed.id, "structure", *UNCHECKED)
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (claimed.id,))
        holder.execute("UPDATE jobs SET lease_expires_at = now() - interval '1 minute' WHERE id = %s", (claimed.id,))
        marking = behind(saver, holder, lambda: structuring._mark(engine, claimed, made, False, threading.Event()))
    assert marking.finish() is False
    assert [row[2:] for row in runs(saver)] == [("succeeded", None)]


def waits_on(saver: Saver, holder: Any) -> None:
    """Until a connection waits on a lock the holder's connection has."""
    holder_pid = int(holder.execute("SELECT pg_backend_pid()").fetchone()[0])
    deadline = time.monotonic() + 10
    while not any(holder_pid in blockers(saver, pid) for pid in waiting(saver)):
        assert time.monotonic() < deadline, "nothing waited"
        time.sleep(0.05)


def past_the_lease(saver: Saver, job: Any) -> None:
    """Waits until the database's clock is past the job's lease (the deadline only ends a hang; nothing is timed)."""
    deadline = time.monotonic() + 30
    while not saver.rows("SELECT clock_timestamp() > lease_expires_at FROM jobs WHERE id = %s", job)[0][0]:
        assert time.monotonic() < deadline, "the lease never ran out"
        time.sleep(0.1)


def test_a_mark_that_waits_for_its_run_s_row_past_the_lease_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """R3-F02: a mark checks the lease again after its own writes, before it commits: one that waited for its run's row
    (another transaction holds it) while the lease ran out writes nothing, and the job's next holder reads the reply
    as never checked. Checked only before its writes, it would commit the mark (here: the result not faithful) past
    the lease."""
    saved(saver, site, run)
    ws = uuid.UUID(str(saver.account.workspace_id))
    claimed = jobs.claim(engine, ws, [structuring.STRUCTURE], lease=timedelta(seconds=2))
    assert claimed is not None
    ((made,),) = saver.rows(RECORD, ws, claimed.id, "structure", *UNCHECKED)
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM ai_runs WHERE id = %s FOR UPDATE", (made,))
        marking = behind(
            saver, holder, lambda: structuring._mark(engine, claimed, made, True, threading.Event(), faithful=False)
        )
        past_the_lease(saver, claimed.id)
    assert marking.finish() is False
    assert [row[2:] for row in runs(saver)] == [("succeeded", None)]
    assert saver.rows("SELECT result FROM ai_runs WHERE id = %s", made) == [({},)]


def test_a_mark_that_waits_for_its_run_s_row_while_the_heartbeat_gives_the_lease_up_writes_nothing(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """Landing review R1 F01 (ADR-050 point 2): the heartbeat gives the lease up (`lost`) while the mark waits for its
    run's row, the database still holding the lease: under the job's row lock, before its commit, the mark sees it and
    writes nothing (here: the result not faithful), the job left running for its lease's holder or the reaper. Checked
    on the database's time alone, it would commit the mark, and the next attempt would end the job by it."""
    saved(saver, site, run)
    ws = uuid.UUID(str(saver.account.workspace_id))
    claimed = jobs.claim(engine, ws, [structuring.STRUCTURE])
    assert claimed is not None
    ((made,),) = saver.rows(RECORD, ws, claimed.id, "structure", *UNCHECKED)
    lost = threading.Event()
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM ai_runs WHERE id = %s FOR UPDATE", (made,))
        marking = behind(saver, holder, lambda: structuring._mark(engine, claimed, made, True, lost, faithful=False))
        lost.set()
    assert marking.finish() is False
    assert saver.rows("SELECT result FROM ai_runs WHERE id = %s", made) == [({},)]
    held = "SELECT state, clock_timestamp() < lease_expires_at, lease_token = %s FROM jobs WHERE id = %s"
    assert saver.rows(held, claimed.lease_token, claimed.id) == [("running", True, True)]


def test_a_mark_whose_lease_the_heartbeat_gave_up_before_it_began_takes_no_connection(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine
) -> None:
    """Landing review R2 F02 (ADR-062 point 3): the heartbeat gave the lease up before the mark began: it takes no
    connection, so holds no row of the job's and waits for none of its run's (a cancel or the reaper not kept waiting by
    an attempt already given up), writes nothing and says so. Checked only under the job's row lock, it would take one,
    lock the job's row and update its run's before rolling back."""
    saved(saver, site, run)
    ws = uuid.UUID(str(saver.account.workspace_id))
    claimed = jobs.claim(engine, ws, [structuring.STRUCTURE])
    assert claimed is not None
    ((made,),) = saver.rows(RECORD, ws, claimed.id, "structure", *UNCHECKED)
    lost, taken = threading.Event(), list[None]()
    lost.set()

    def took(*_: Any) -> None:
        taken.append(None)

    event.listen(engine, "checkout", took)
    try:
        assert structuring._mark(engine, claimed, made, True, lost, faithful=False) is False
    finally:
        event.remove(engine, "checkout", took)
    assert taken == []
    assert saver.rows("SELECT result FROM ai_runs WHERE id = %s", made) == [({},)]


def test_a_result_not_faithful_seen_once_the_heartbeat_gave_the_lease_up_is_not_marked(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig, fake: Model,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Landing review R3 F01 (ADR-062 point 3): through the worker's handler, the heartbeat gives the lease up as the
    model answers, the database still holding it; the reply is the contract's and its result not faithful: neither
    its mark (passing, not faithful) nor the failure is written, the attempt dropped, the job left running. Its next
    holder reads the reply as never checked, asks once more and keeps a good reply. With the handler's event not passed
    on to that mark, it would commit, and the job end CONTENT_REVIEW_REQUIRED by it."""
    url = saved(saver, site, run)
    before = current_of(saver, url)
    ws = uuid.UUID(str(saver.account.workspace_id))
    real_apply = structure._apply

    def wrong(operation: Any, places: Any) -> None:
        real_apply(operation, places)
        places["b_2"].block["text"] = "改写过的正文"

    monkeypatch.setattr(structure, "_apply", wrong)
    claimed = jobs.claim(engine, ws, [structuring.STRUCTURE])
    assert claimed is not None
    lost = threading.Event()
    fake.after = lost.set
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=before[0]))
    assert isinstance(structuring.handler(config, engine, fake=fake).run(claimed, lost), worker.Drop)
    marks = "SELECT result->'output_valid', result->'faithful' FROM ai_runs WHERE workspace_id = %s ORDER BY created_at"
    assert saver.rows(marks, ws) == [(None, None)]  # neither mark written
    assert [row[1] for row in structure_jobs(saver)] == ["running"]
    monkeypatch.setattr(structure, "_apply", real_apply)
    fake.after = None
    admin(saver, "UPDATE jobs SET lease_expires_at = now() - interval '1 minute' WHERE id = %s", claimed.id)
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert (current_of(saver, url)[0] != before[0], len(fake.calls)) == (True, 2)
    assert saver.rows(marks, ws) == [(None, None), (True, None)]  # only a result not faithful is marked so


def test_an_attempt_whose_lease_the_heartbeat_gave_up_asks_and_marks_nothing_more(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, config: AppConfig, fake: Model,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Landing review R1 F01 (ADR-050 point 2): the heartbeat gives the lease up as the model answers, the database
    still holding it: a reply off the contract is not marked (the mark not begun), the model not asked again, the
    attempt dropped, its job left running; given up before it began, or while it read the version (landing review R2
    F01), the attempt asks nothing. Each through the worker's handler, which passes its event on (landing review R4
    F01). The next holder reads the reply as never checked, a reply not taken, and asks once more."""
    url = saved(saver, site, run)
    before = current_of(saver, url)
    ws = uuid.UUID(str(saver.account.workspace_id))
    claimed = jobs.claim(engine, ws, [structuring.STRUCTURE])
    assert claimed is not None
    given_up = threading.Event()
    given_up.set()
    assert isinstance(structuring.handler(config, engine, fake=fake).run(claimed, given_up), worker.Drop)
    assert (fake.calls, runs(saver)) == ([], [])
    real_read, reading = structuring._read, threading.Event()

    def read_then_lost(*args: Any) -> Any:
        got = real_read(*args)
        reading.set()  # the heartbeat gives the lease up as the version is read
        return got

    monkeypatch.setattr(structuring, "_read", read_then_lost)
    assert isinstance(structuring.handler(config, engine, fake=fake).run(claimed, reading), worker.Drop)
    assert (fake.calls, runs(saver)) == ([], [])
    monkeypatch.setattr(structuring, "_read", real_read)
    lost = threading.Event()
    fake.after = lost.set
    fake.reply_for("structure", answer({"op": "rewrite", "block_ids": ["b_2"]}, version=before[0]))  # off the contract
    assert isinstance(structuring.handler(config, engine, fake=fake).run(claimed, lost), worker.Drop)
    assert (len(fake.calls), runs(saver)) == (1, [("structure", "structure-v2", "succeeded", None)])
    assert [row[1] for row in structure_jobs(saver)] == ["running"]
    fake.after = None
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=before[0]))
    admin(saver, "UPDATE jobs SET lease_expires_at = now() - interval '1 minute' WHERE id = %s", claimed.id)
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert (current_of(saver, url) != before, len(fake.calls)) == (True, 2)


@pytest.mark.parametrize(
    "operations",
    [
        [],
        [{"op": "fold", "block_ids": ["b_3"]}, {"op": "set_heading", "block_ids": ["b_9"], "level": 2}],
        [{"op": "set_heading", "block_ids": ["b_1"], "level": 1}],  # the heading it was: the same body
    ],
    ids=["none", "all refused", "nothing changed"],
)
def test_a_reply_that_changes_nothing_writes_no_version(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, operations: list[dict[str, Any]]
) -> None:
    url = saved(saver, site, run)
    before = current_of(saver, url)
    fake.reply_for("structure", answer(*operations, version=before[0]))
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert (current_of(saver, url), len(versions(saver))) == (before, 1)
    assert runs(saver) == [("structure", "structure-v2", "succeeded", True)]


def test_with_no_model_nothing_is_asked_and_the_rules_version_stays(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, live_db: LiveDatabase
) -> None:
    routing(live_db, saver.account, generation_public=None)
    url = saved(saver, site, run)
    before = current_of(saver, url)
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert (current_of(saver, url), fake.calls, runs(saver)) == (before, [], [])


@pytest.mark.parametrize("how", ["its own policy disabled", "generation off", "local_only, no private model"])
def test_content_no_model_may_take_is_not_asked_about(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, live_db: LiveDatabase, how: str
) -> None:
    """R1-F07: the version's content is routed as any generation's: the resource's own policy disabled, the workspace's
    generation off, or local_only with nothing in the private slot: nothing is asked, the rules version stays."""
    url = saved(saver, site, run)
    before = current_of(saver, url)
    made, *_ = resource(saver, url)
    if how == "generation off":
        settings(live_db, saver.account, enabled=False)
    else:
        admin(saver, "UPDATE resources SET ai_policy = %s WHERE id = %s",
              "disabled" if how == "its own policy disabled" else "local_only", made)  # fmt: skip
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=before[0]))
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert (current_of(saver, url), fake.calls, runs(saver)) == (before, [], [])


def test_content_for_a_connector_s_model_has_the_job_wait(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, live_db: LiveDatabase
) -> None:
    """R1-F07: local_only content whose private slot is a connector's: the job waits for it (T052), nothing asked."""
    url = saved(saver, site, run)
    before = current_of(saver, url)
    made, *_ = resource(saver, url)
    admin(saver, "UPDATE resources SET ai_policy = 'local_only' WHERE id = %s", made)
    lan = entry(live_db, saver.account, "connector", "", connector=add_connector(live_db, saver.account))
    routing(live_db, saver.account, generation_private=lan)
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("blocked", generate.WAITING_CONNECTOR)]
    assert (current_of(saver, url), fake.calls, runs(saver)) == (before, [], [])


def test_a_policy_tightened_after_a_reply_was_dropped_holds_for_the_next_ask(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    """R1-F07: the first reply off the contract; meanwhile the resource made local_only, nothing in the private slot:
    the job routes again before it asks again, and asks nothing more."""
    url = saved(saver, site, run)
    before = current_of(saver, url)
    made, *_ = resource(saver, url)

    def tighten() -> None:
        fake.after = None
        admin(saver, "UPDATE resources SET ai_policy = 'local_only' WHERE id = %s", made)

    fake.after = tighten
    fake.reply_for("structure", answer({"op": "rewrite", "block_ids": ["b_2"]}, version=before[0]))
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert (current_of(saver, url), len(fake.calls)) == (before, 1)
    assert runs(saver) == [("structure", "structure-v2", "succeeded", False)]


def another_version(saver: Saver, url: str, current: Any) -> Any:
    """A user's version of the resource, a copy of `current`, made its current one (as an edit would): its id."""
    made, *_ = resource(saver, url)
    with saver.db.admin() as su:
        row = su.execute(
            """INSERT INTO content_versions(workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash,
                                           source_hash, parser_version, pipeline_version, status, author_kind)
               SELECT workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash, content_hash,
                      'edit/1', 'user/1', 'validated', 'user'
               FROM content_versions WHERE id = %s RETURNING id""",
            (current,),
        ).fetchone()
        assert row is not None
        su.execute(
            "UPDATE resources SET current_version_id = %s, revision = revision + 1 WHERE id = %s", (row[0], made)
        )
    return row[0]


def make_current(saver: Saver, url: str, version: Any) -> None:
    made, *_ = resource(saver, url)
    admin(saver, "UPDATE resources SET current_version_id = %s, revision = revision + 1 WHERE id = %s", version, made)


def test_a_version_no_longer_current_is_not_asked_about(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    url = saved(saver, site, run)
    rules, _ = current_of(saver, url)
    edited = another_version(saver, url, rules)
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert (current_of(saver, url)[0], fake.calls, len(versions(saver))) == (edited, [], 2)


def test_a_version_made_current_while_the_model_was_asked_is_kept(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    url = saved(saver, site, run)
    rules, _ = current_of(saver, url)
    edited: list[Any] = []
    fake.after = lambda: edited.append(another_version(saver, url, rules))
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert (current_of(saver, url)[0], len(versions(saver))) == (edited[0], 2)
    assert runs(saver) == [("structure", "structure-v2", "succeeded", True)]


def test_the_resource_s_time_is_the_write_back_s_after_its_lock(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    """R1-F05: another transaction holds the resource's row while the write-back waits for it, and sets the
    resource's time then: the write-back's time is later than that (its statement's, after the lock), its revision one
    more. The transaction's start, before the wait, would set the time back."""
    url = saved(saver, site, run)
    made, _, rules, revision, *_ = resource(saver, url)
    stamped: list[Any] = []
    locked = threading.Event()

    def hold() -> None:
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (made,))
            ((pid,),) = holder.execute("SELECT pg_backend_pid()").fetchall()
            locked.set()
            deadline = time.monotonic() + 10
            while not any(pid in blockers(saver, waiter) for waiter in waiting(saver)):
                assert time.monotonic() < deadline, "the write-back never waited"
                time.sleep(0.05)
            stamped.extend(row[0] for row in holder.execute(
                "UPDATE resources SET updated_at = clock_timestamp() WHERE id = %s RETURNING updated_at", (made,)
            ).fetchall())  # fmt: skip

    holding: list[Background] = []

    def after() -> None:  # the call taken, the egress's locks let go: the row held before the reply is read
        fake.after = None
        holding.append(Background(hold))
        assert locked.wait(10)

    fake.after = after
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    run()
    holding[0].finish()
    assert len(stamped) == 1
    ((updated, now, current),) = saver.rows(
        "SELECT updated_at, revision, current_version_id FROM resources WHERE id = %s", made
    )
    assert (current != rules, updated > stamped[0], now) == (True, True, revision + 1)


def another_body(saver: Saver, url: str, rules: Any, fake: Model, monkeypatch: pytest.MonkeyPatch) -> None:
    """The version current when the job read it, another (its body edited) when the model was asked, and this one
    again by the time it answered."""
    real = structuring._read
    other = saver.rows("SELECT canonical_ast FROM content_versions WHERE id = %s", rules)[0][0]
    other["blocks"][1]["text"] = "另一个版本的正文"
    other["blocks"][1]["content_hash"] = canonical.block_hash(other["blocks"][1])

    def read(engine: Engine, job: Any) -> Any:
        found = real(engine, job)
        edited = another_version(saver, url, rules)
        admin(saver, "UPDATE content_versions SET canonical_ast = %s, content_hash = %s WHERE id = %s",
              json.dumps(other), canonical.document_hash(other), edited)  # fmt: skip
        return found

    monkeypatch.setattr(structuring, "_read", read)
    fake.after = lambda: make_current(saver, url, rules)


@pytest.mark.parametrize("valid", [True, False], ids=["the contract's", "off the contract"])
def test_a_body_made_of_another_version_is_not_applied_to_this_one(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch, valid: bool
) -> None:
    """The version current when the job read it, another when the model was asked, and this one again by the time it
    answered: the operations were proposed on the other's body. Whatever the reply (R1-F03: one off the contract too),
    nothing of it is applied and the model is not asked again; its record says whether it passed."""
    url = saved(saver, site, run)
    rules, _ = current_of(saver, url)
    another_body(saver, url, rules, fake, monkeypatch)
    fake.reply_for("structure", answer({"op": "fold" if valid else "rewrite", "block_ids": ["b_2"]}, version=rules))
    _, revision = current_of(saver, url)
    run()
    ((sent,),) = [fake.bodies]
    assert json.loads(sent["messages"][1]["content"])["blocks"][1]["text"] == "另一个版本的正文"
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert (current_of(saver, url), len(versions(saver))) == ((rules, revision + 2), 2)  # this test's two changes
    assert runs(saver) == [("structure", "structure-v2", "succeeded", valid)]


def test_a_model_that_gives_no_reply_is_asked_again_later(
    saver: Saver, site: Site, run: Callable[..., None], live_db: LiveDatabase
) -> None:
    routing(
        live_db, saver.account, generation_public=add_entry(live_db, saver.account, "remote", "", model="fake-down")
    )
    url = saved(saver, site, run)
    before = current_of(saver, url)
    ((job, *_),) = structure_jobs(saver)
    ((attempts,),) = saver.rows("SELECT max_attempts FROM jobs WHERE id = %s", job)
    for attempt in range(1, attempts + 1):  # R2-F05: each attempt asks once more, its calls with no reply not counted
        admin(saver, "UPDATE jobs SET next_run_at = now() WHERE id = %s", job)
        run()
        state = "retry_wait" if attempt < attempts else "failed"
        assert [row[1:3] for row in structure_jobs(saver)] == [(state, "http_status")]
        assert [row[2] for row in runs(saver)] == ["failed"] * attempt
    assert current_of(saver, url) == before


def key_version(saver: Saver, rules: Any, status: str) -> Any:
    """A version of the result's key (the rules version's input, parser, and pipeline with this prompt), a copy of the
    rules version's body, `status`: its id."""
    with saver.db.admin() as su:
        row = su.execute(
            """INSERT INTO content_versions(workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash,
                                           source_hash, parser_version, pipeline_version, status, author_kind)
               SELECT workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash, content_hash,
                      parser_version, pipeline_version || ' structure-v2', %s, 'parser'
               FROM content_versions WHERE id = %s RETURNING id""",
            (status, rules),
        ).fetchone()
    assert row is not None
    return row[0]


def structured(saver: Saver, site: Site, run: Callable[..., None], fake: Model) -> tuple[str, Any, Any]:
    """An article whose structure job made a version (b_2 folded), the rules version then made current again and the
    job queued again (a run again): its link, the rules version and the one made."""
    url = saved(saver, site, run)
    rules, _ = current_of(saver, url)
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    run()
    made, _ = current_of(saver, url)
    make_current(saver, url, rules)
    ((job, *_),) = structure_jobs(saver)
    admin(saver, "UPDATE jobs SET state = 'queued', attempt = 0, next_run_at = now() WHERE id = %s", job)
    return url, rules, made


def test_a_run_again_takes_the_version_its_key_already_has(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    """R1-F01: the version this one's key already has, validated, is made current, the model not asked (as an
    extraction uses the version there, ADR-058 point 3)."""
    url, _, made = structured(saver, site, run, fake)
    _, revision = current_of(saver, url)
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert (current_of(saver, url), len(versions(saver))) == ((made, revision + 1), 2)
    assert len(fake.calls) == 1


@pytest.mark.parametrize("status", ["candidate", "rejected"])
def test_a_version_its_key_has_that_is_not_validated_is_not_made_current(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, status: str
) -> None:
    """R1-F01: the version this one's key already has, not validated, holds the key a result would take: it is not
    made current, and the job fails (version_not_validated), the model not asked, the rules version current."""
    url, rules, made = structured(saver, site, run, fake)
    before = current_of(saver, url)
    admin(saver, "UPDATE content_versions SET status = %s WHERE id = %s", status, made)
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("failed", "version_not_validated")]
    assert current_of(saver, url) == before
    assert sorted((row[0], row[10]) for row in versions(saver)) == sorted([(rules, "validated"), (made, status)])
    assert len(fake.calls) == 1


def test_the_version_its_key_has_is_read_under_its_row_s_lock(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    """R1-F01: the version its key has is made current under its row's lock (FOR SHARE): another transaction that
    holds the row and rejects the version is waited for, and the write-back reads it as committed: it is not made
    current, the write-back refused (its lease runs out), and the next attempt fails the job (version_not_validated).
    Read without the lock, the write-back would make the rejected version current."""
    url, rules, made = structured(saver, site, run, fake)
    before = current_of(saver, url)
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("UPDATE content_versions SET status = 'rejected' WHERE id = %s", (made,))
        structuring_run = behind(saver, holder, run)
    structuring_run.finish()
    assert ([row[1] for row in structure_jobs(saver)], current_of(saver, url)) == (["running"], before)
    admin(saver, """UPDATE jobs SET lease_expires_at = now() - interval '1 minute'
                    WHERE workspace_id = %s AND type = 'structure'""", saver.account.workspace_id)  # fmt: skip
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("failed", "version_not_validated")]
    assert current_of(saver, url) == before
    assert sorted((row[0], row[10]) for row in versions(saver)) == sorted([(rules, "validated"), (made, "rejected")])


DROPPED, UNCHECKED = ("succeeded", '{"output_valid": false}'), ("succeeded", "{}")


@pytest.mark.parametrize("dropped", [False, True], ids=["the first reply", "after a dropped reply"])
@pytest.mark.parametrize("last", [False, True], ids=["attempts left", "the last attempt"])
def test_a_version_not_validated_that_takes_the_key_while_the_model_answers_fails_the_job(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, last: bool, dropped: bool
) -> None:
    """R2-F04: another transaction writes the result's key as a candidate while the model answers. The write-back
    finds it there and refuses it (it raises: its lease runs out); whoever ends the job after, the next attempt or the
    reaper, ends it version_not_validated, before the replies' count (the reply whose write-back failed is not marked:
    read and never checked)."""
    url = saved(saver, site, run)
    rules, _ = current_of(saver, url)
    ((job, *_),) = structure_jobs(saver)
    if dropped:
        saver.rows(RECORD, saver.account.workspace_id, job, "structure", *DROPPED)
    if last:
        admin(saver, "UPDATE jobs SET attempt = max_attempts - 1 WHERE id = %s", job)

    def taken() -> None:
        fake.after = None
        key_version(saver, rules, "candidate")

    fake.after = taken
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    run()
    assert ([row[1] for row in structure_jobs(saver)], current_of(saver, url)[0]) == (["running"], rules)
    admin(saver, "UPDATE jobs SET lease_expires_at = now() - interval '1 minute' WHERE id = %s", job)
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("failed", "version_not_validated")]
    assert (current_of(saver, url)[0], len(fake.calls)) == (rules, 1)


@pytest.mark.parametrize(
    ("meanwhile", "during", "end", "asked"),
    [
        ("the key's version validated", 2, ("succeeded", None), 2),
        ("the key's version a candidate", 2, ("failed", "version_not_validated"), 2),
        ("another version current", 1, ("succeeded", None), 1),
    ],
)
def test_after_a_dropped_reply_the_version_is_read_again_before_the_model_is_asked_or_the_job_ends(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, caplog: pytest.LogCaptureFixture, meanwhile: str,
    during: int, end: tuple[str, Any], asked: int,
) -> None:  # fmt: skip
    """R3-F04: replies that are not the contract's, and while the model gives one (the `during`th), the version changes:
    the next pass reads it before anything else. The key's version written during the second reply: validated, it is
    made current (the job succeeds); not validated, the job fails version_not_validated; never invalid_output, and no
    warning. Another version made current during the first: the model is not asked again."""
    url = saved(saver, site, run)
    rules, revision = current_of(saver, url)
    expected = {"current": rules, "revision": revision}

    def changed() -> None:
        if len(fake.calls) < during:  # this call counted already
            return
        fake.after = None
        if meanwhile == "another version current":
            expected["current"], expected["revision"] = another_version(saver, url, rules), revision + 1
            return
        made = key_version(saver, rules, "validated" if meanwhile == "the key's version validated" else "candidate")
        if meanwhile == "the key's version validated":
            expected["current"], expected["revision"] = made, revision + 1

    fake.after = changed
    fake.reply_for("structure", answer({"op": "rewrite", "block_ids": ["b_2"]}, version=rules))
    with caplog.at_level(logging.WARNING):
        run()
    assert [row[1:3] for row in structure_jobs(saver)] == [end]
    assert (current_of(saver, url), len(fake.calls)) == ((expected["current"], expected["revision"]), asked)
    assert "structure reply discarded" not in caplog.text


@pytest.mark.parametrize(
    ("meanwhile", "end"),
    [
        ("another version current", ("succeeded", None)),
        ("the key's version a candidate", ("failed", "version_not_validated")),
        ("the key's version validated", ("failed", "lease_expired")),
        ("its save cancelled", ("succeeded", None)),
    ],
)
def test_a_job_whose_last_lease_ran_out_ends_as_its_version_says(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, meanwhile: str, end: tuple[str, Any]
) -> None:
    """R2: the reaper decides as the next attempt would, in the same order: after a result not faithful, the version
    no longer current (nothing to do: succeeded), then the result's key (a version not validated: failed so; a
    validated one, which the next attempt would make current, none left: lease_expired), and only then the replies'
    count (two dropped here). R5-F01: a job whose save was cancelled (an administrator's retry after it) has nothing
    to do, as one whose version is no longer current."""
    url = saved(saver, site, run)
    rules, _ = current_of(saver, url)
    ((job, *_),) = structure_jobs(saver)
    ws = saver.account.workspace_id
    for _ in range(2):
        saver.rows(RECORD, ws, job, "structure", *DROPPED)
    if meanwhile == "another version current":
        another_version(saver, url, rules)
    elif meanwhile == "its save cancelled":
        admin(saver, "UPDATE ingestions SET state = 'cancelled' WHERE workspace_id = %s", ws)
    else:
        key_version(saver, rules, "candidate" if meanwhile == "the key's version a candidate" else "validated")
    admin(saver, """UPDATE jobs SET state = 'running', attempt = max_attempts, lease_token = gen_random_uuid(),
                                    lease_expires_at = now() - interval '1 minute' WHERE id = %s""", job)  # fmt: skip
    jobs.reap(engine, uuid.UUID(str(ws)))
    assert [row[1:3] for row in structure_jobs(saver)] == [end]


@pytest.mark.parametrize(
    ("records", "code"),
    [
        ([DROPPED, DROPPED], "invalid_output"),
        ([DROPPED], "lease_expired"),
        ([DROPPED, UNCHECKED], "invalid_output"),  # R1-F04: a reply read and never checked, as the worker counts it
        ([DROPPED, ("running", "{}")], "lease_expired"),  # in flight: no reply read
    ],
    ids=["two dropped", "one dropped", "one dropped, one never checked", "one dropped, one in flight"],
)
def test_a_job_whose_last_lease_ran_out_after_its_replies_were_dropped_failed_for_them(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, caplog: pytest.LogCaptureFixture,
    records: list[tuple[str, str]], code: str,
) -> None:  # fmt: skip
    """The reaper ends it as its records say (JobType.ends): not lease_expired once both replies were dropped, or read
    and never checked (its attempt's lease ran out: R1-F04, as the worker counts them before it asks), with the same
    warning; a call in flight read no reply."""
    saved(saver, site, run)
    ((job, *_),) = structure_jobs(saver)
    ws = saver.account.workspace_id
    for state, result in records:
        saver.rows(RECORD, ws, job, "structure", state, result)
    saver.rows(
        """UPDATE jobs SET state = 'running', attempt = max_attempts, lease_token = gen_random_uuid(),
                           lease_expires_at = now() - interval '1 minute'
           WHERE id = %s RETURNING id""",
        job,
    )
    with caplog.at_level(logging.WARNING):
        jobs.reap(engine, uuid.UUID(str(ws)))
    assert [row[1:3] for row in structure_jobs(saver)] == [("failed", code)]
    discarded = f"structure reply discarded: not the contract's twice (job {job})"
    assert (discarded in caplog.messages) is (code == "invalid_output")


@pytest.mark.parametrize(
    ("earlier", "asked"),
    [
        ([DROPPED], 1), ([UNCHECKED], 1), ([("running", "{}")], 2), ([("reserved", "{}")], 2),
        ([("failed", '{"error": "timed_out"}')], 2), ([("unknown", '{"error": "interrupted"}')], 2),
        ([DROPPED, DROPPED], 0),
    ],
    ids=["one dropped", "one never checked", "one in flight", "one reserved", "one failed", "one unknown",
         "two dropped"],
)  # fmt: skip
def test_a_job_taken_up_again_asks_only_as_often_as_its_spent_replies_leave(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, earlier: list[tuple[str, str]], asked: int
) -> None:
    """R1-F04: the worker counts the job's calls before each ask as the reaper does: an earlier attempt's reply
    dropped, or read and never checked, leaves one more ask; two leave none. R2-F01, R2-F05: a call with no reply read,
    in flight (its attempt's lease lost: its reply, should one come, is never marked) or ended without one, is not
    counted: two more asks."""
    url = saved(saver, site, run)
    before = current_of(saver, url)
    ((job, *_),) = structure_jobs(saver)
    for state, result in earlier:
        saver.rows(RECORD, saver.account.workspace_id, job, "structure", state, result)
    fake.reply_for("structure", answer({"op": "rewrite", "block_ids": ["b_2"]}, version=before[0]))
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("failed", "invalid_output")]
    assert (current_of(saver, url), len(fake.calls)) == (before, asked)


@pytest.mark.parametrize("via", ["session", "token"])
@pytest.mark.parametrize("when", ["before the call", "once the version was read", "while the model answers"])
def test_a_save_cancelled_while_in_progress_cancels_its_structure_job(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch, via: str,
    when: str,
) -> None:  # fmt: skip
    """R3-F01, R4-F01, ADR-040: a save of two pages, one read into its version (its structure job queued), the other
    waiting for another attempt, is cancelled, by a browser session (what it made goes to the trash) or by a token that
    may only save (what it made stays). Its structure job, one of its jobs, is cancelled with it, its lease cleared:
    cancelled before the call, it is never taken; once the attempt read the version, the egress sends nothing (the
    lease gone); while the model answers, the write-back is refused. The model asked at most that once, no version
    written."""
    site.routes["/a"] = reply(200, ARTICLE, HTML)
    site.routes["/b"] = reply(503, b"", HTML)
    url = link(site, "/a")
    receipt = saver.save(f"{url} {link(site, '/b')}")
    run(structured=False)
    assert saver.status(receipt["ingestion_id"])["status"] == "processing"
    rules, _ = current_of(saver, url)
    headers = issue(saver, ["ingest:write"])[1] if via == "token" else None

    def cancelled() -> None:
        fake.after = None
        assert cancel(saver, receipt["ingestion_id"], headers).status_code == 200

    real_read = structuring._read

    def read_then_cancelled(engine: Engine, job: Any) -> Any:
        found = real_read(engine, job)
        monkeypatch.setattr(structuring, "_read", real_read)
        cancelled()
        return found

    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    if when == "before the call":
        cancelled()
    elif when == "once the version was read":
        monkeypatch.setattr(structuring, "_read", read_then_cancelled)
    else:
        fake.after = cancelled
    run()
    assert (current_of(saver, url)[0], len(fake.calls)) == (rules, 1 if when == "while the model answers" else 0)
    assert [row[0] for row in versions(saver)] == [rules]
    assert [row[1:3] for row in structure_jobs(saver)] == [("cancelled", None)]


def test_a_resource_another_save_points_to_is_structured_though_one_save_is_cancelled(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    """R3-F01, ADR-040: a page saved once and read into its version, then saved again with a page that waits for
    another attempt (the first page merged into its resource: two saves point to it), and that second save cancelled:
    the structure job is the first save's (R4-F01), so it asks the model and makes the result current."""
    url = saved(saver, site, run)
    ((first,),) = saver.rows("SELECT id FROM ingestions WHERE workspace_id = %s", saver.account.workspace_id)
    site.routes["/b"] = reply(503, b"", HTML)
    receipt = saver.save(f"{url} {link(site, '/b')}")
    run(structured=False)
    assert saver.status(receipt["ingestion_id"])["status"] == "processing"
    rules, revision = current_of(saver, url)  # after the merge, which writes the resource too
    sources = """SELECT count(*) FROM resource_sources s JOIN resources r ON r.workspace_id = s.workspace_id
                                                                AND r.id = s.resource_id
                 WHERE r.workspace_id = %s AND r.original_url = %s"""
    assert saver.rows(sources, saver.account.workspace_id, url) == [(2,)]
    assert cancel(saver, receipt["ingestion_id"], issue(saver, ["ingest:write"])[1]).status_code == 200
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    run()
    assert [(row[1], row[2], row[5]) for row in structure_jobs(saver)] == [("succeeded", None, first)]
    current, now = current_of(saver, url)
    assert (current != rules, now, len(fake.calls)) == (True, revision + 1, 1)


def test_a_version_whose_structure_job_another_save_queued_keeps_that_job(
    saver: Saver, site: Site, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R4-F01: one job for one input: an extraction that comes to a version whose structure job another save queued
    (here the resource's current version cleared and the page's extraction run again: the version found made before,
    docs/09 section 4, and made current again; the job's save another one by then) succeeds, and leaves that job as it
    is (its save, its payload): jobs.DuplicateJob is not the extraction's failure."""
    url = saved(saver, site, run)
    made, *_ = resource(saver, url)
    ws = saver.account.workspace_id
    ((first,),) = saver.rows("SELECT id FROM ingestions WHERE workspace_id = %s", ws)
    site.routes["/c"] = reply(503, b"", HTML)
    other = saver.save(link(site, "/c"))["ingestion_id"]
    run(structured=False)
    ((job, _, _, payload, *_),) = structure_jobs(saver)
    admin(saver, "UPDATE jobs SET ingestion_id = %s WHERE id = %s", other, job)
    admin(saver, "UPDATE resources SET current_version_id = NULL WHERE id = %s", made)
    admin(
        saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE workspace_id = %s AND type = 'extract'", ws
    )
    real_queue, queued = structuring.queue, []

    def queue(*args: Any) -> None:
        queued.append(args[-1])
        real_queue(*args)

    monkeypatch.setattr(structuring, "queue", queue)
    run(structured=False)
    assert saver.rows("SELECT state, error_code FROM jobs WHERE workspace_id = %s AND type = 'extract'", ws) == [
        ("succeeded", None)
    ]
    assert queued == [first]  # the page's version reached again, queued for its own save
    assert [(row[0], row[1], row[3], str(row[5])) for row in structure_jobs(saver)] == [(job, "queued", payload, other)]
    assert str(current_of(saver, url)[0]) == payload["version_id"]


def test_the_write_back_takes_its_save_s_row_first_as_a_cancel_does(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    """R3-F01, R4-F02, ADR-040: the write-back locks its job's save (FOR SHARE) before the resource, in the order a
    cancel takes its rows (the save's, its jobs', the resources it made). A cancel that holds the save's row is waited
    for, and the write-back holds nothing the cancel takes next (the job's row, the resource's: taken without waiting
    here); once the cancel committed, its lease cleared, the write-back is refused: the job cancelled, nothing made
    current. Without that lock the write-back would not wait; taking the resource first, it would hold it while it
    waits."""
    url = saved(saver, site, run)
    rules, _ = current_of(saver, url)
    made, *_ = resource(saver, url)
    ((ingestion,),) = saver.rows("SELECT id FROM ingestions WHERE workspace_id = %s", saver.account.workspace_id)
    ((job, *_),) = structure_jobs(saver)
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", (ingestion,))
        holder.execute("UPDATE ingestions SET state = 'cancelled' WHERE id = %s", (ingestion,))
        structuring_run = behind(saver, holder, run)
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE NOWAIT", (job,))
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE NOWAIT", (made,))
        holder.execute(
            "UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL WHERE id = %s", (job,)
        )
    structuring_run.finish()
    assert [row[1:3] for row in structure_jobs(saver)] == [("cancelled", None)]
    assert ((current_of(saver, url)[0], len(fake.calls)), [row[0] for row in versions(saver)]) == ((rules, 1), [rules])


def test_a_save_merged_and_cancelled_while_the_write_back_waits_leaves_its_job_s_save_deciding(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    """R4-F02, ADR-040: the write-back waits for a cancel that holds its job's save; meanwhile another save merges the
    page into its resource. The first cancel commits (its jobs' part held a moment longer, so the write-back, past the
    save's row, waits at the job's row, which it takes before the resource's), and the other save is cancelled too,
    waiting for nothing: every source of the resource cancelled. The job is the first save's: its cancel cleared its
    lease, so the write-back is refused, nothing made current. Judged by the resource's sources (round 3), the save
    merged meanwhile was not among those the write-back locked, yet counted as kept when the resource's row was read:
    the result was made current."""
    site.routes["/a"] = reply(200, ARTICLE, HTML)
    site.routes["/b"] = reply(503, b"", HTML)
    site.routes["/c"] = reply(503, b"", HTML)
    url = link(site, "/a")
    first = saver.save(f"{url} {link(site, '/b')}")["ingestion_id"]
    run(structured=False)
    rules, _ = current_of(saver, url)
    made, *_ = resource(saver, url)
    ((job, *_),) = structure_jobs(saver)
    ws, headers = saver.account.workspace_id, issue(saver, ["ingest:write"])[1]
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    with saver.db.admin() as held, held.transaction():
        with saver.db.admin() as cancelling, cancelling.transaction():
            cancelling.execute("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", (first,))
            structuring_run = behind(saver, cancelling, run)
            with saver.db.admin() as probe, probe.transaction():  # the write-back holds neither row while it waits
                probe.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE NOWAIT", (job,))
                probe.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE NOWAIT", (made,))
            held.execute("SELECT 1 FROM jobs WHERE id = %s FOR NO KEY UPDATE", (job,))
            other = saver.save(f"{url} {link(site, '/c')}")["ingestion_id"]
            run(structured=False)
            sources = "SELECT count(*) FROM resource_sources WHERE workspace_id = %s AND resource_id = %s"
            assert saver.rows(sources, ws, made) == [(2,)]
            cancelling.execute("UPDATE ingestions SET state = 'cancelled' WHERE id = %s", (first,))
            held.execute("""UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL
                            WHERE ingestion_id = %s AND state IN ('queued', 'retry_wait', 'running', 'blocked')""",
                         (first,))  # fmt: skip
        waits_on(saver, held)
        assert cancel(saver, other, headers).status_code == 200
    structuring_run.finish()
    states = "SELECT state FROM ingestions WHERE workspace_id = %s"
    assert saver.rows(states, ws) == [("cancelled",), ("cancelled",)]
    assert ((current_of(saver, url)[0], len(fake.calls)), [row[0] for row in versions(saver)]) == ((rules, 1), [rules])
    assert [row[1:3] for row in structure_jobs(saver)] == [("cancelled", None)]


@pytest.mark.parametrize("failed", ["the structure job", "the extract job"])
def test_a_job_of_a_cancelled_save_an_administrator_retries_structures_nothing(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch, failed: str
) -> None:
    """R5-F01, ADR-040: a cancel leaves a job that failed for good as it was, and an administrator may retry it after.
    A save of two pages, one read into its version, the other waiting for another attempt, whose structure job (no
    budget left) or the extract job of its page (the parser crashed) failed, is cancelled by a token that may only
    save (what it made stays), and that job retried by an administrator: a structure job of the cancelled save does
    nothing (as one whose version is no longer current: it succeeds), and the extraction queues none for it. The model
    is not asked, no version written by it."""
    site.routes["/a"] = reply(200, ARTICLE, HTML)
    site.routes["/b"] = reply(503, b"", HTML)
    url = link(site, "/a")
    receipt = saver.save(f"{url} {link(site, '/b')}")
    ws, kind = saver.account.workspace_id, "structure" if failed == "the structure job" else "extract"

    def crashed(*_: Any) -> Any:
        raise sandbox.Failed("PARSER_CRASHED")

    def exhausted(*_: Any, **__: Any) -> Any:
        raise egress.Blocked("budget_exhausted")

    with monkeypatch.context() as patched:
        if kind == "extract":
            patched.setattr(sandbox, "run", crashed)
        else:
            patched.setattr(generate, "step", exhausted)
        run()
    ((job, state),) = saver.rows("SELECT id, state FROM jobs WHERE workspace_id = %s AND type = %s", ws, kind)
    assert state == "failed"
    assert cancel(saver, receipt["ingestion_id"], issue(saver, ["ingest:write"])[1]).status_code == 200
    assert saver.rows("SELECT state FROM jobs WHERE id = %s", job) == [("failed",)]  # a cancel leaves it as it was
    admin_retry(saver, job)
    run(structured=False)
    rules, _ = current_of(saver, url)  # the extraction's, retried: made current, its save cancelled or not
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    run()
    assert (len(fake.calls), [row[0] for row in versions(saver)]) == (0, [rules])
    ended = [("succeeded", None)] if kind == "structure" else []
    assert [row[1:3] for row in structure_jobs(saver)] == ended


def test_the_write_back_takes_its_job_s_row_before_the_resource_s_as_an_egress_does(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R5-F03: an egress's last check holds the job's row (FOR SHARE: the lease checked) while it locks the resources
    the request is about. The write-back takes its job's row after its save's and before the resource's: a transaction
    that holds the job's row as an egress does (the next attempt's, the lease taken over) is waited for with nothing
    of the resource held, so it takes the resource's row; once it let go, the write-back goes on and the result is
    made current. Taking the job's row last, it would hold the resource while it waits: each would wait for the
    other."""
    url = saved(saver, site, run)
    rules, _ = current_of(saver, url)
    made, *_ = resource(saver, url)
    ((job, *_),) = structure_jobs(saver)
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    real_applied = structure.applied
    with saver.db.admin() as egressing, egressing.transaction():

        def applied(*args: Any, **kwargs: Any) -> Any:  # the reply read and settled, the egress's locks let go
            egressing.execute("SELECT 1 FROM jobs WHERE id = %s FOR SHARE", (job,))
            return real_applied(*args, **kwargs)

        monkeypatch.setattr(structure, "applied", applied)
        structuring_run = behind(saver, egressing, run)
        egressing.execute("SELECT 1 FROM resources WHERE id = %s FOR SHARE NOWAIT", (made,))
    structuring_run.finish()
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert (current_of(saver, url)[0] != rules, len(fake.calls)) == (True, 1)


def test_the_result_s_write_back_marks_its_run_before_it_takes_the_resource_s_row(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R8-F02: the result's write-back marks its run (its save's and its job's rows taken first) before it takes the
    resource's row (ADR-062 point 2, step 5). A transaction that holds the run's row once the egress settled it (as a
    model entry's removal updates the runs that name it) is waited for with nothing of the resource held, so it takes
    the resource's row without waiting; once it let go, the write-back goes on and the result is made current. Taking
    the resource first, the write-back would hold it while it waits for the run's row: with an intent job's write-back
    (its run's row, then the resources) and a model entry's removal (the runs), they could wait in a circle."""
    url = saved(saver, site, run)
    rules, _ = current_of(saver, url)
    made, *_ = resource(saver, url)
    ws = saver.account.workspace_id
    ((job, *_),) = structure_jobs(saver)
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    real_applied = structure.applied
    with saver.db.admin() as removing, removing.transaction():

        def applied(*args: Any, **kwargs: Any) -> Any:  # the reply read and settled: its run's row held
            removing.execute("SELECT 1 FROM ai_runs WHERE workspace_id = %s AND job_id = %s FOR UPDATE", (ws, job))
            return real_applied(*args, **kwargs)

        monkeypatch.setattr(structure, "applied", applied)
        structuring_run = behind(saver, removing, run)
        removing.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE NOWAIT", (made,))
    structuring_run.finish()
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert (current_of(saver, url)[0] != rules, len(fake.calls)) == (True, 1)
    marked = saver.rows("SELECT result->'output_valid' FROM ai_runs WHERE workspace_id = %s AND job_id = %s", ws, job)
    assert marked == [(True,)]


@pytest.mark.parametrize("held", ["its save's row", "its job's row"])
@pytest.mark.parametrize("ending", ["the result", "its failure", "nothing changed", "another version's body"])
def test_every_write_back_takes_its_save_s_and_its_job_s_rows_before_its_run_s(
    saver: Saver,
    site: Site,
    run: Callable[..., None],
    fake: Model,
    monkeypatch: pytest.MonkeyPatch,
    ending: str,
    held: str,
) -> None:
    """R6-F02, R7-F02: an intent job's write-back locks its save's row, then its run's (suggest._store); removing a
    model entry updates the runs that name it (ai_runs.provider_config_id, ON DELETE SET NULL). Every write-back of the
    structure job (the result kept; the failure, which carries the mark, R5-F02; only the run's mark: nothing changed,
    or the body another version's) locks its job's save, then its job's row, before its run's: a transaction that holds
    the save's row, or the job's (FOR SHARE, as an egress holds it; taken as the write-back begins, after the failure's
    own mark, which takes the job's row as well), is waited for with nothing of the run's held, so the run's row is
    taken without waiting; once the holder let go, the write-back goes on. Marking the run first, it would hold the
    run's row while it waits: with an intent job's write-back and a model entry's removal, the three could wait for one
    another in a circle."""
    url = saved(saver, site, run)
    rules, _ = current_of(saver, url)
    ws = saver.account.workspace_id
    ((ingestion,),) = saver.rows("SELECT id FROM ingestions WHERE workspace_id = %s", ws)
    ((job, *_),) = structure_jobs(saver)
    if ending == "its failure":
        real_apply = structure._apply

        def wrong(operation: Any, places: Any) -> None:
            real_apply(operation, places)
            places["b_2"].block["text"] = "改写过的正文"

        monkeypatch.setattr(structure, "_apply", wrong)
    elif ending == "another version's body":
        another_body(saver, url, rules, fake, monkeypatch)
    operations = [] if ending == "nothing changed" else [{"op": "fold", "block_ids": ["b_2"]}]
    fake.reply_for("structure", answer(*operations, version=rules))
    with saver.db.admin() as holder, holder.transaction():
        if held == "its save's row":
            holder.execute("SELECT 1 FROM ingestions WHERE id = %s FOR UPDATE", (ingestion,))
        else:
            real_noted = structuring._noted

            def noted(*args: Any, **kwargs: Any) -> None:  # the write-back begun, the job's row held first
                holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR SHARE", (job,))
                real_noted(*args, **kwargs)

            monkeypatch.setattr(structuring, "_noted", noted)
        structuring_run = behind(saver, holder, run)
        ((made,),) = saver.rows("SELECT id FROM ai_runs WHERE workspace_id = %s AND job_id = %s", ws, job)
        with saver.db.admin() as probe, probe.transaction():
            probe.execute("SELECT 1 FROM ai_runs WHERE id = %s FOR UPDATE NOWAIT", (made,))
    structuring_run.finish()
    end = ("failed", structure.REVIEW) if ending == "its failure" else ("succeeded", None)
    assert [row[1:3] for row in structure_jobs(saver)] == [end]
    assert (current_of(saver, url)[0] == rules, len(fake.calls)) == (ending != "the result", 1)
    marked = saver.rows("SELECT result->'output_valid', result->'faithful' FROM ai_runs WHERE id = %s", made)
    assert marked == [(True, False if ending == "its failure" else None)]


def done_or_behind(saver: Saver, holder: Any, call: Callable[[], Any]) -> Background:
    """The call, started in a thread of its own, once it is done or waits on a lock the holder's connection has."""
    holder_pid = int(holder.execute("SELECT pg_backend_pid()").fetchone()[0])
    asked = Background(call)
    deadline = time.monotonic() + 10
    while asked.is_alive() and not any(holder_pid in blockers(saver, pid) for pid in waiting(saver)):
        assert time.monotonic() < deadline, "neither done nor waiting"
        time.sleep(0.05)
    return asked


@pytest.mark.parametrize("cancel", ["its jobs held", "its jobs set cancelled"])
def test_an_extraction_waits_on_no_structure_job_another_save_has_for_its_version(
    saver: Saver, site: Site, run: Callable[..., None], cancel: str
) -> None:
    """R6-F03, R7-F01, ADR-040: the extraction's write-back holds the resource (extracting._kept) when it queues the
    version's structure job. That job another save's (made so as in R4-F01's test), whose cancel holds its jobs
    (LOCK_JOBS, FOR UPDATE), sets them cancelled (CANCEL_JOBS) and then takes the resources the save made (MADE):
    queuing locks nothing of the job there and waits for no change to it (its key read first, with no lock:
    jobs.enqueue_unless_taken), so the extraction does not wait on the cancel, which then takes the resource without
    waiting, and the job is as the cancel left it. Looking the job up (jobs.enqueue: FOR KEY SHARE), or inserting it
    with its key taken (an insert that meets a key waits for the transaction that changed the row there), the
    extraction would wait for the cancel, holding the resource the cancel takes next: each would wait for the other."""
    url = saved(saver, site, run)
    made, *_ = resource(saver, url)
    ws = saver.account.workspace_id
    site.routes["/c"] = reply(503, b"", HTML)
    other = saver.save(link(site, "/c"))["ingestion_id"]
    run(structured=False)
    ((job, _, _, payload, *_),) = structure_jobs(saver)
    admin(saver, "UPDATE jobs SET ingestion_id = %s WHERE id = %s", other, job)
    admin(saver, "UPDATE resources SET current_version_id = NULL WHERE id = %s", made)
    admin(
        saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE workspace_id = %s AND type = 'extract'", ws
    )
    with saver.db.admin() as cancelling, cancelling.transaction():
        cancelling.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (job,))
        if cancel == "its jobs set cancelled":
            cancelling.execute(
                "UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL WHERE id = %s",
                (job,),
            )
        extraction = done_or_behind(saver, cancelling, lambda: run(structured=False))
        cancelling.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE NOWAIT", (made,))
    extraction.finish()
    assert saver.rows("SELECT state, error_code FROM jobs WHERE workspace_id = %s AND type = 'extract'", ws) == [
        ("succeeded", None)
    ]
    left = "queued" if cancel == "its jobs held" else "cancelled"
    assert [(row[0], row[1], row[3], str(row[5])) for row in structure_jobs(saver)] == [(job, left, payload, other)]
    assert str(current_of(saver, url)[0]) == payload["version_id"]
