"""The Markdown stage against the live database (T007 slice 13, ADR-066): a generated article's save queues its markdown
job, which makes the article's first content version from the Markdown its save keeps, written by AI (ADR-065), the
article ready; a run again makes no second version; an article that no longer wants its body is left alone; a
conversion that fails leaves the article failed, its Markdown kept."""

import hashlib
import threading
from collections.abc import Callable
from datetime import UTC, timedelta
from typing import Any

import pytest
from annotated import anchored_on, waiting_elsewhere
from fastapi import FastAPI
from sqlalchemy import Engine
from test_fetch_job import alone, config, dns, engine, saver, site, sites
from test_generated_content_api import MARKDOWN, TITLE, Agent, accepted, article
from test_ingestions_api import Saver

from app import jobs, markdowning, pipeline, worker
from app.config import AppConfig
from app.content import canonical, sandbox

__all__ = ["alone", "config", "dns", "engine", "saver", "site", "sites"]  # fixtures


@pytest.fixture
def run(engine: Engine, config: AppConfig) -> Callable[..., None]:
    """Runs the save jobs, then the markdown jobs (`converts`: the markdown handler's turns at most), each until none
    is left to take now."""
    converts = {markdowning.MARKDOWN: markdowning.handler(config, engine)}

    def go(converts_run: int = 10) -> None:
        while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
            pass
        for _ in range(converts_run):
            if not worker.cycle(engine, converts, timedelta(seconds=30)):
                break

    return go


@pytest.fixture
def agent(saver: Saver, live_app: FastAPI) -> Agent:
    return Agent(saver, live_app, ["ingest:write"])


def save(agent: Agent, **content: Any) -> str:
    """A generated article saved (its title and Markdown the module's unless given); the save's id."""
    body = article()
    body["generated_content"] |= content
    return str(accepted(agent.saver, agent.post(body))["ingestion_id"])


def admin(saver: Saver, sql: str, *params: Any) -> None:
    with saver.db.admin() as su:
        su.execute(sql, params)


def job_of(saver: Saver) -> tuple[Any, ...]:
    """The workspace's one markdown job: state, attempt, error code, payload, save, item, dedupe key."""
    (row,) = saver.rows(
        """SELECT state, attempt, error_code, payload, ingestion_id, item_id, dedupe_key FROM jobs
           WHERE workspace_id = %s AND type = 'markdown'""",
        saver.account.workspace_id,
    )
    return row


def article_of(saver: Saver, ingestion: str) -> tuple[Any, ...]:
    """The save's article: id, processing state, current version, revision, title, language."""
    (row,) = saver.rows(
        """SELECT r.id, r.processing_state, r.current_version_id, r.revision, r.title, r.content_language
           FROM resources r JOIN ingestion_items i ON i.resource_id = r.id WHERE i.ingestion_id = %s""",
        ingestion,
    )
    return row


def versions(saver: Saver) -> list[tuple[Any, ...]]:
    """The workspace's versions: id, author, status, artifact, source hash, parser, pipeline, document, its hash,
    report."""
    return saver.rows(
        """SELECT id, author_kind, status, raw_artifact_id, source_hash, parser_version, pipeline_version,
                  canonical_ast, content_hash, cleaning_report
           FROM content_versions WHERE workspace_id = %s ORDER BY created_at""",
        saver.account.workspace_id,
    )


def test_a_generated_save_queues_its_markdown_job_and_the_job_makes_the_article_s_first_version(
    saver: Saver, agent: Agent, run: Callable[..., None]
) -> None:
    ingestion = save(agent)
    run(converts_run=0)
    resource, state, current, revision, title, language = article_of(saver, ingestion)
    assert (state, current, title) == ("partial", None, TITLE)
    assert job_of(saver) == (
        "queued", 0, None, {"resource_id": str(resource), "ingestion_id": ingestion}, None, None,
        f"markdown:{resource}:{hashlib.sha256(MARKDOWN.encode()).hexdigest()}:1",
    )  # fmt: skip
    run()
    assert job_of(saver)[:3] == ("succeeded", 1, None)
    ((version, author, status, artifact, source, parser, line, made, digest, report),) = versions(saver)
    ((saved_at,),) = saver.rows("SELECT created_at FROM ingestions WHERE id = %s", ingestion)
    assert (author, status, artifact, source) == (
        "ai",
        "validated",
        None,
        hashlib.sha256(MARKDOWN.encode()).hexdigest(),
    )
    assert (parser, line) == (markdowning.PARSER_VERSION, "rules/1")
    assert parser.startswith("markdown/1 markdown-it-py/")
    assert {key: made[key] for key in ("schema_version", "title", "language", "source")} == {
        "schema_version": "1.0", "title": TITLE, "language": "",
        "source": {"kind": "ai_generated", "url": None, "author": "configured-model", "published_at": None,
                   "captured_at": saved_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")},
    }  # fmt: skip
    assert [(b["type"], b["text"]) for b in made["blocks"]] == [
        ("heading", "内存设计"),
        ("paragraph", "整理自两篇收藏：分层缓存与写回。"),
    ]
    assert digest == canonical.document_hash(made)
    canonical.checked(made)
    assert report == {"removed": [], "removed_more": 0, "folded": []}
    assert article_of(saver, ingestion)[1:] == ("ready", version, revision + 1, TITLE, language)
    assert saver.rows("SELECT count(*) FROM version_artifacts WHERE version_id = %s", version) == [(0,)]
    assert saver.rows("SELECT type FROM jobs WHERE workspace_id = %s ORDER BY type", saver.account.workspace_id) == [
        (pipeline.INGEST,),
        (markdowning.MARKDOWN,),
    ]  # no structure job: the Markdown's structure is its author's


def test_with_no_producer_the_version_has_no_author(saver: Saver, agent: Agent, run: Callable[..., None]) -> None:
    save(agent, producer=None)
    run()
    ((made,),) = saver.rows(
        "SELECT canonical_ast FROM content_versions WHERE workspace_id = %s", saver.account.workspace_id
    )
    assert made["source"]["author"] is None


@pytest.mark.parametrize(
    ("given", "markdown", "title"),
    [
        (" 题 目 ", "正文", "题 目"),
        (" ", "正文\n\n## 第一个标题", "第一个标题"),
        (" ", "```\n\n  第一行  \n第二行\n```", "第一行"),
    ],
    ids=["the title given, collapsed", "else the first heading", "else the first line of the first text"],
)
def test_the_version_s_title(
    saver: Saver, agent: Agent, run: Callable[..., None], given: str, markdown: str, title: str
) -> None:
    save(agent, title=given, markdown=markdown)
    run()
    ((made,),) = saver.rows(
        "SELECT canonical_ast FROM content_versions WHERE workspace_id = %s", saver.account.workspace_id
    )
    assert made["title"] == title


def test_a_run_again_makes_no_second_version(saver: Saver, agent: Agent, run: Callable[..., None]) -> None:
    ingestion = save(agent)
    run()
    ((version, *_),) = versions(saver)
    resource = article_of(saver, ingestion)[0]
    # the version made current lost (a restore, say), the job run again: the version there is used again
    admin(saver, "UPDATE resources SET current_version_id = NULL, processing_state = 'partial' WHERE id = %s", resource)
    admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE workspace_id = %s AND type = 'markdown'",
          saver.account.workspace_id)  # fmt: skip
    run()
    assert [row[0] for row in versions(saver)] == [version]
    assert article_of(saver, ingestion)[1:3] == ("ready", version)
    run()  # and once it has its version, nothing at all
    assert len(versions(saver)) == 1


def user_version(saver: Saver, resource: Any) -> None:
    admin(
        saver,
        """WITH made AS (
             INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                          parser_version, pipeline_version, status, author_kind)
             SELECT workspace_id, id, '{}'::jsonb, repeat('c', 64), repeat('c', 64), 'edit/1', 'user/1', 'validated',
                    'user' FROM resources WHERE id = %s RETURNING id, resource_id)
           UPDATE resources r SET current_version_id = made.id FROM made WHERE r.id = made.resource_id""",
        resource,
    )


def gone(saver: Saver, resource: Any) -> None:
    admin(saver, "UPDATE ingestion_items SET resource_id = NULL WHERE resource_id = %s", resource)
    admin(saver, "DELETE FROM resources WHERE id = %s", resource)


@pytest.mark.parametrize(
    "change",
    [
        user_version,
        lambda saver, resource: admin(saver, "UPDATE resources SET source_kind = 'manual' WHERE id = %s", resource),
        lambda saver, resource: admin(
            saver, "UPDATE resources SET type = 'website', subtype = 'bookmark' WHERE id = %s", resource
        ),
        gone,
    ],
    ids=["a version there", "no longer generated", "no longer an article", "gone"],
)
def test_an_article_that_no_longer_wants_its_body_is_not_converted(
    saver: Saver, agent: Agent, run: Callable[..., None], change: Callable[[Saver, Any], None]
) -> None:
    ingestion = save(agent)
    run(converts_run=0)
    change(saver, article_of(saver, ingestion)[0])
    run()
    assert job_of(saver)[:3] == ("succeeded", 1, None)
    assert [row[1] for row in versions(saver)] in ([], ["user"])


def test_an_article_in_the_trash_is_converted(saver: Saver, agent: Agent, run: Callable[..., None]) -> None:
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    admin(saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", resource)
    run()
    assert article_of(saver, ingestion)[1] == "ready" and len(versions(saver)) == 1


def test_an_article_changed_while_its_markdown_was_converted_gets_no_version(
    saver: Saver, agent: Agent, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    real = sandbox.run

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        user_version(saver, resource)
        return real(entry, data, wall_s)

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run()
    assert job_of(saver)[0] == "succeeded"
    assert [row[1] for row in versions(saver)] == ["user"]


def failed_for_good(saver: Saver, ingestion: str, code: str, attempts: int = 1) -> None:
    assert job_of(saver)[:3] == ("failed", attempts, code)
    assert article_of(saver, ingestion)[1:3] == ("failed", None)
    assert versions(saver) == []


def test_markdown_the_child_cannot_take_fails_the_job_at_once_and_keeps_the_markdown(
    saver: Saver, agent: Agent, run: Callable[..., None]
) -> None:
    deep = ">" * 100 + " 太深"
    ingestion = save(agent, markdown=deep)
    run()
    failed_for_good(saver, ingestion, "AST_LIMIT_EXCEEDED")
    ((kept,),) = saver.rows(
        "SELECT raw_payload #>> '{generated_content,markdown}' FROM ingestions WHERE id = %s", ingestion
    )
    assert kept == deep


def test_a_child_out_of_time_is_tried_again_then_fails(
    saver: Saver, agent: Agent, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    ingestion = save(agent)
    monkeypatch.setattr(markdowning, "WALL_S", 0.001)
    run()
    assert job_of(saver)[:3] == ("retry_wait", 1, "PARSER_TIMEOUT")
    for _ in range(2):
        admin(saver, "UPDATE jobs SET next_run_at = now() WHERE workspace_id = %s AND type = 'markdown'",
              saver.account.workspace_id)  # fmt: skip
        run()
    failed_for_good(saver, ingestion, "PARSER_TIMEOUT", attempts=3)


@pytest.mark.parametrize(
    "left",
    ["raw_payload - 'generated_content'", "raw_payload #- '{generated_content,markdown}'"],
    ids=["no generated content", "no Markdown in it"],
)
def test_a_save_without_its_markdown_fails_the_job(
    saver: Saver, agent: Agent, run: Callable[..., None], left: str
) -> None:
    ingestion = save(agent)
    run(converts_run=0)
    admin(saver, f"UPDATE ingestions SET raw_payload = {left} WHERE id = %s", ingestion)  # noqa: S608  # constants
    run()
    failed_for_good(saver, ingestion, "original_unavailable")


def test_a_failed_conversion_leaves_a_version_made_meanwhile_as_it_is(
    saver: Saver, agent: Agent, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    ingestion = save(agent, markdown=">" * 100 + " 太深")
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    real = sandbox.run

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        user_version(saver, resource)
        return real(entry, data, wall_s)

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run()
    assert job_of(saver)[:3] == ("failed", 1, "AST_LIMIT_EXCEEDED")
    assert article_of(saver, ingestion)[1] == "partial"  # not failed: it has a body now
    assert [row[1] for row in versions(saver)] == ["user"]


@pytest.mark.parametrize(
    ("spoil", "code"),
    [
        (lambda found: found["blocks"][0].update(content_hash="0" * 64), "AST_HASH_MISMATCH"),
        (lambda found: found.pop("report"), "PARSER_OUTPUT"),
        (lambda found: found.update(report=[]), "PARSER_OUTPUT"),
        (lambda found: found.update(url=""), "PARSER_OUTPUT"),
        (lambda found: found.update(blocks=[], title=""), "AST_INVALID"),
    ],
    ids=["hash", "no report", "report not an object", "more keys", "no title"],
)
def test_an_answer_that_is_not_a_document_is_not_trusted(
    saver: Saver,
    agent: Agent,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    spoil: Callable[[dict[str, Any]], Any],
    code: str,
) -> None:
    ingestion = save(agent)
    real = sandbox.run

    def spoiled(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        spoil(found)
        return found

    monkeypatch.setattr(sandbox, "run", spoiled)
    run()
    failed_for_good(saver, ingestion, code)


def test_a_lease_lost_while_the_markdown_was_converted_writes_nothing(
    saver: Saver, agent: Agent, run: Callable[..., None], engine: Engine
) -> None:
    ingestion = save(agent)
    run(converts_run=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [markdowning.MARKDOWN])
    assert claimed is not None
    lost = threading.Event()
    lost.set()
    assert isinstance(markdowning.run(engine, claimed, lost), worker.Drop)
    assert (versions(saver), article_of(saver, ingestion)[1:3]) == ([], ("partial", None))


def test_the_version_made_current_takes_the_resource_s_annotations(
    saver: Saver, agent: Agent, run: Callable[..., None]
) -> None:
    """ADR-078 point 3: the version made current takes the resource's annotations, in the same transaction."""
    ingestion = save(agent)
    run(converts_run=0)
    made, *_ = article_of(saver, ingestion)
    note = waiting_elsewhere(saver, made, "分层缓存")
    run()
    assert anchored_on(saver, note) == (article_of(saver, ingestion)[2], "relocated")
