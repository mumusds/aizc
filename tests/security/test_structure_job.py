"""The structure job (T007 slice 9, ADR-062) against the live database, the parsing child, a local site the test
controls and the fake model as a remote entry: a page's version made by rules is shown to the model in part (the
prompt, the schema, the version's id and its blocks, bounded), and what a reply that is the contract's proposes is
applied where the document allows it and kept as a new current version; any other reply is asked once more, then
dropped; a result not faithful to the version, a version no longer current, or no model, leaves the rules version as
it is."""

import json
import logging
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from annotated import anchored_on, waiting_elsewhere
from conftest import ROOT, LiveDatabase
from sqlalchemy import Engine
from test_egress import remote_allowed, routing, settings
from test_egress_settlement import add_entry
from test_extract_job import ARTICLE, FILLER, admin, resource, versions
from test_fetch import Site, reply
from test_fetch_job import HTML, alone, config, dns, engine, link, saver, site, sites
from test_ingestions_api import Saver
from test_intent_job import RECORD, Recording

from app import extracting, fetching, jobs, pipeline, structuring, worker
from app.ai import outbound
from app.ai.fake import Request
from app.config import AppConfig
from app.content import canonical, structure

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
    ((_, state, code, payload, key, ingestion, item),) = structure_jobs(saver)
    assert (state, code, ingestion, item) == ("queued", None, None, None)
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


def test_a_result_not_faithful_fails_the_job_and_keeps_the_rules_version(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = saved(saver, site, run)
    before = current_of(saver, url)
    real = structure._apply

    def wrong(operation: Any, places: Any) -> list[str]:
        merged = real(operation, places)
        places["b_2"].block["text"] = "改写过的正文"
        return merged

    monkeypatch.setattr(structure, "_apply", wrong)
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=before[0]))
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("failed", structure.REVIEW)]
    assert current_of(saver, url) == before
    assert len(versions(saver)) == 1
    assert runs(saver) == [("structure", "structure-v2", "succeeded", True)]  # not asked again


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


def test_a_body_made_of_another_version_is_not_applied_to_this_one(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The version current when the job read it, another when the model was asked, and this one again by the time it
    answered: the operations were proposed on the other's body."""
    url = saved(saver, site, run)
    rules, _ = current_of(saver, url)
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
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    run()
    ((sent,),) = [fake.bodies]
    assert json.loads(sent["messages"][1]["content"])["blocks"][1]["text"] == "另一个版本的正文"
    assert [row[1:3] for row in structure_jobs(saver)] == [("succeeded", None)]
    assert (current_of(saver, url)[0], len(versions(saver))) == (rules, 2)


def test_a_model_that_gives_no_reply_is_asked_again_later(
    saver: Saver, site: Site, run: Callable[..., None], live_db: LiveDatabase
) -> None:
    routing(
        live_db, saver.account, generation_public=add_entry(live_db, saver.account, "remote", "", model="fake-down")
    )
    url = saved(saver, site, run)
    before = current_of(saver, url)
    run()
    assert [row[1:3] for row in structure_jobs(saver)] == [("retry_wait", "http_status")]
    assert current_of(saver, url) == before


def test_a_run_again_takes_the_version_its_key_already_has(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    url = saved(saver, site, run)
    rules, _ = current_of(saver, url)
    fake.reply_for("structure", answer({"op": "fold", "block_ids": ["b_2"]}, version=rules))
    run()
    structured, _ = current_of(saver, url)
    make_current(saver, url, rules)
    ((job, *_),) = structure_jobs(saver)
    admin(saver, "UPDATE jobs SET state = 'queued', attempt = 0, next_run_at = now() WHERE id = %s", job)
    run()
    assert (current_of(saver, url)[0], len(versions(saver))) == (structured, 2)
    assert len(fake.calls) == 2


@pytest.mark.parametrize(("dropped", "code"), [(2, "invalid_output"), (1, "lease_expired")])
def test_a_job_whose_last_lease_ran_out_after_its_replies_were_dropped_failed_for_them(
    saver: Saver, site: Site, run: Callable[..., None], engine: Engine, caplog: pytest.LogCaptureFixture,
    dropped: int, code: str,
) -> None:  # fmt: skip
    """The reaper ends it as its records say (JobType.ends), as the intent job's: not lease_expired once both replies
    were dropped, with the same warning."""
    saved(saver, site, run)
    ((job, *_),) = structure_jobs(saver)
    ws = saver.account.workspace_id
    for _ in range(dropped):
        saver.rows(RECORD, ws, job, "structure", "succeeded", '{"output_valid": false}')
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


def test_the_version_made_current_takes_the_resource_s_annotations(
    saver: Saver, site: Site, run: Callable[..., None], fake: Model
) -> None:
    """ADR-078 point 3: the version made current takes the resource's annotations, in the same transaction."""
    url = saved(saver, site, run)
    made, _, rules, *_ = resource(saver, url)
    fake.reply_for("structure", answer({"op": "set_heading", "block_ids": ["b_2"], "level": 2}, version=rules))
    note = waiting_elsewhere(saver, made, "正文第一段")
    run()
    current = resource(saver, url)[2]
    assert current != rules and anchored_on(saver, note) == (current, "relocated")
