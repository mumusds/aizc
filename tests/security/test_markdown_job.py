"""The Markdown stage against the live database (T007 slice 13, ADR-066): a generated article's save queues its markdown
job, which makes the article's first content version from the Markdown its save keeps, written by AI (ADR-065), the
article ready; a run again makes no second version; an article that no longer wants its body is left alone; a
conversion that fails leaves the article failed, its Markdown kept."""

import copy
import hashlib
import inspect
import json
import threading
import time
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import Connection, Engine, event, text
from test_cancel_retry_api import Background, behind, blockers, waiting
from test_fetch_job import admin_job, alone, config, dns, engine, saver, site, sites
from test_generated_content_api import MARKDOWN, TITLE, Agent, accepted, add_resource, article
from test_ingestions_api import Saver
from test_refresh_api import refresh

from app import jobs, markdowning, pipeline, worker
from app.config import AppConfig
from app.content import canonical, sandbox
from app.db import RuntimeRoleError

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


def queued_again(saver: Saver) -> None:
    """The workspace's markdown job queued again, due now (an administrator's retry, or a run after a restore)."""
    admin(saver, "UPDATE jobs SET state = 'queued', next_run_at = now() WHERE workspace_id = %s AND type = 'markdown'",
          saver.account.workspace_id)  # fmt: skip


def due_now(saver: Saver) -> None:
    admin(saver, "UPDATE jobs SET next_run_at = now() WHERE workspace_id = %s AND type = 'markdown'",
          saver.account.workspace_id)  # fmt: skip


def counted(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The entries the parsing child is started for from now on, each as it is (the child runs)."""
    calls: list[str] = []
    real = sandbox.run

    def counting(entry: str, data: bytes, wall_s: float) -> Any:
        calls.append(entry)
        return real(entry, data, wall_s)

    monkeypatch.setattr(sandbox, "run", counting)
    return calls


def unused(entry: str, data: bytes, wall_s: float) -> Any:
    raise AssertionError("the Markdown converted again")


def came_to(call: Callable[[], Any]) -> str:
    """What the call came to, as a value: the name of the exception it raised, whatever it is, else 'returned'."""
    try:
        call()
    except Exception as error:
        return type(error).__name__
    return "returned"


def raised(call: Callable[[], Any], kind: type[BaseException]) -> str:
    """What the call came to, as a value: the name of `kind` when it raised one (the refusal looked for), else
    'returned'; anything else it raises is raised."""
    try:
        call()
    except kind:
        return kind.__name__
    return "returned"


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
    # R4-F05: the save's time made one apart from its updated_at and from the conversion's, fractions of a second too
    admin(saver, "UPDATE ingestions SET created_at = '2001-02-03 04:05:06.789+00' WHERE id = %s", ingestion)
    run()
    assert job_of(saver)[:3] == ("succeeded", 1, None)
    ((version, author, status, artifact, source, parser, line, made, digest, report),) = versions(saver)
    assert (author, status, artifact, source) == (
        "ai",
        "validated",
        None,
        hashlib.sha256(MARKDOWN.encode()).hexdigest(),
    )
    assert (parser, line) == ("markdown/1 markdown-it-py/4.3.0", "rules/1")  # R2-F03: as written, the locked library's
    assert {key: made[key] for key in ("schema_version", "title", "language", "source")} == {
        "schema_version": "1.0", "title": TITLE, "language": "",
        "source": {"kind": "ai_generated", "url": None, "author": "configured-model", "published_at": None,
                   "captured_at": "2001-02-03T04:05:06Z"},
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


@pytest.mark.parametrize("left", ["omitted", "null"])
def test_with_no_producer_the_version_has_no_author(
    saver: Saver, agent: Agent, run: Callable[..., None], left: str
) -> None:
    body = article()
    if left == "omitted":
        del body["generated_content"]["producer"]
    else:
        body["generated_content"]["producer"] = None
    accepted(agent.saver, agent.post(body))
    run()
    authors = saver.rows(
        "SELECT jsonb_typeof(canonical_ast #> '{source,author}') FROM content_versions WHERE workspace_id = %s",
        saver.account.workspace_id,
    )
    assert (job_of(saver)[:3], authors) == (("succeeded", 1, None), [("null",)])  # one version, its author null


@pytest.mark.parametrize(
    ("given", "markdown", "title"),
    [
        (" 题 目 ", "正文", "题 目"),
        (" ", "正文\n\n## 第一个标题", "第一个标题"),
        (" ", "```\n\n  第一行  \n第二行\n```", "第一行"),
        (" ", "***\n\n![](a.png)\n\n  第二块的字  ", "第二块的字"),
        (" ", "> 引用里的第一行\n\n顶层的段落", "引用里的第一行"),
        (" ", "- 列表里的第一项\n\n顶层的段落", "列表里的第一项"),
    ],
    ids=[
        "the title given, collapsed",
        "else the first heading",
        "else the first line of the first text",
        "else that of the first block with text",
        "a block in a quote before a top-level one",
        "an item of a list before a top-level block",
    ],
)
def test_the_version_s_title(
    saver: Saver, agent: Agent, run: Callable[..., None], given: str, markdown: str, title: str
) -> None:
    """ADR-066 point 2: the save's title, else the first line of the first block with text, in document order: one
    in a quote or a list before a top-level block with text too (R5-F04)."""
    save(agent, title=given, markdown=markdown)
    run()
    made = saver.rows(
        "SELECT canonical_ast->>'title' FROM content_versions WHERE workspace_id = %s", saver.account.workspace_id
    )
    assert made == [(title,)]  # one version, its title: no version at all fails this assertion too


def test_the_version_takes_the_save_s_title_not_the_article_s_as_edited(
    saver: Saver, agent: Agent, run: Callable[..., None]
) -> None:
    """R5-F04: ADR-066 point 2: the version's title is the save's, as the child is given it: the article retitled
    after the save and before its conversion, its first version has the save's title, and the article keeps its own."""
    ingestion = save(agent, title="存入时的标题")
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    admin(saver, "UPDATE resources SET title = '后来改的标题' WHERE id = %s", resource)
    run()
    made = saver.rows(
        "SELECT canonical_ast->>'title' FROM content_versions WHERE workspace_id = %s", saver.account.workspace_id
    )
    assert (made, article_of(saver, ingestion)[1], article_of(saver, ingestion)[4]) == (
        [("存入时的标题",)],
        "ready",
        "后来改的标题",
    )


def test_a_run_again_makes_no_second_version(
    saver: Saver, agent: Agent, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1-F03, R1-F09: the version made current lost (a restore, say), the job run again: the version there is used
    again with no child (none could be started now); and once the article has its version, a run again does
    nothing at all."""
    ingestion = save(agent)
    run()
    ((version, *_),) = versions(saver)
    resource, _, _, revision, *_ = article_of(saver, ingestion)
    admin(saver, "UPDATE resources SET current_version_id = NULL, processing_state = 'partial' WHERE id = %s", resource)
    monkeypatch.setattr(sandbox, "run", unused)
    queued_again(saver)
    run()
    assert job_of(saver)[:3] == ("succeeded", 2, None)
    assert [row[0] for row in versions(saver)] == [version]
    assert article_of(saver, ingestion)[1:4] == ("ready", version, revision + 1)
    queued_again(saver)
    run()
    assert job_of(saver)[:3] == ("succeeded", 3, None)
    assert [row[0] for row in versions(saver)] == [version]
    assert article_of(saver, ingestion)[1:4] == ("ready", version, revision + 1)


USER_VERSION = """WITH made AS (
                    INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                                 parser_version, pipeline_version, status, author_kind)
                    SELECT workspace_id, id, '{}'::jsonb, repeat('c', 64), repeat('c', 64), 'edit/1', 'user/1',
                           'validated', 'user' FROM resources WHERE id = %s RETURNING id, resource_id)
                  UPDATE resources r SET current_version_id = made.id FROM made WHERE r.id = made.resource_id"""


def user_version(saver: Saver, resource: Any) -> None:
    admin(saver, USER_VERSION, resource)


NO_LONGER_GENERATED = "UPDATE resources SET source_kind = 'manual' WHERE id = %s"
NO_LONGER_AN_ARTICLE = "UPDATE resources SET type = 'website', subtype = 'bookmark' WHERE id = %s"
WHOLE = "SELECT to_jsonb(r) FROM resources r WHERE id = %s"


def no_longer_generated(saver: Saver, resource: Any) -> None:
    admin(saver, NO_LONGER_GENERATED, resource)


def no_longer_an_article(saver: Saver, resource: Any) -> None:
    admin(saver, NO_LONGER_AN_ARTICLE, resource)


def whole(saver: Saver, resource: Any) -> list[dict[str, Any]]:
    """The resource's whole row as the database has it (R3-F05: every column), none once it is gone."""
    return [row[0] for row in saver.rows(WHOLE, resource)]


def another_state(saver: Saver, resource: Any) -> None:
    admin(saver, "UPDATE resources SET processing_state = 'processing' WHERE id = %s", resource)


def gone(saver: Saver, resource: Any) -> None:
    admin(saver, "UPDATE ingestion_items SET resource_id = NULL WHERE resource_id = %s", resource)
    admin(saver, "DELETE FROM resources WHERE id = %s", resource)


@pytest.mark.parametrize(
    "change",
    [user_version, no_longer_generated, no_longer_an_article, gone],
    ids=["a version there", "no longer generated", "no longer an article", "gone"],
)
def test_an_article_that_no_longer_wants_its_body_is_not_converted(
    saver: Saver,
    agent: Agent,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[Saver, Any], None],
) -> None:
    """R1-F09: no child is started for it, and the article and its versions are as the change left them."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    change(saver, resource)
    before = (versions(saver), whole(saver, resource))
    calls = counted(monkeypatch)
    run()
    assert job_of(saver)[:3] == ("succeeded", 1, None)
    assert (calls, versions(saver), whole(saver, resource)) == ([], *before)


def test_an_article_in_the_trash_is_converted(saver: Saver, agent: Agent, run: Callable[..., None]) -> None:
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    admin(saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", resource)
    run()
    assert article_of(saver, ingestion)[1] == "ready" and len(versions(saver)) == 1


@pytest.mark.parametrize(
    ("kind", "kept"),
    [("as saved", ("inherit", "saved", False)), ("citing a resource", ("disabled", "saved", False)),
     ("local only", ("local_only", "saved", False)), ("in the trash", ("inherit", "deleted", True))],
)  # fmt: skip
def test_the_conversion_changes_only_the_article_s_body(
    saver: Saver, agent: Agent, run: Callable[..., None], kind: str, kept: tuple[str, str, bool]
) -> None:
    """R4-F03: making the version current changes the article's current version, state, revision and time, nothing
    else (its language too here: the version has none): an article that cites resources stays disabled for every
    model (ADR-039), one saved for local models only stays so (D14), one in the trash stays there (deleted, its
    deletion time as it was)."""
    body = article(add_resource(saver)) if kind == "citing a resource" else article()
    if kind == "local only":
        body["options"] = {"ai_policy": "local_only"}
    ingestion = str(accepted(agent.saver, agent.post(body))["ingestion_id"])
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    if kind == "in the trash":
        admin(saver, "UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", resource)
    (before,) = whole(saver, resource)
    run()
    (after,) = whole(saver, resource)
    changed = sorted(key for key in after if after[key] != before[key])
    assert (before["ai_policy"], before["library_state"], before["deleted_at"] is not None) == kept
    assert (changed, after["processing_state"]) == (
        ["current_version_id", "processing_state", "revision", "updated_at"],
        "ready",
    )


# Leading indentation (an indented code block, its code indented within it too), spaces at a line's end (in the code
# and in the text), a blank line inside the code, CRLF and a last newline (R4-F04, R5-F02).
AS_WRITTEN = "    def 函数():  \r\n        return 1\r\n\r\n    # 空行以后\r\n\r\n正文行尾有空格  \r\n第二行\r\n"
# the code as written (the parser reads CRLF as a line end), but for the space after it (ADR-068 point 1)
CODE = "def 函数():  \n    return 1\n\n# 空行以后"


def test_the_markdown_is_taken_as_it_was_written(
    saver: Saver, agent: Agent, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R4-F04: ADR-039, ADR-066 points 1 and 2: the Markdown as written is the original: its SHA-256 (of the string as
    saved, nothing trimmed or folded) is in the job's dedupe key and the version's source hash, the child is given it
    as it is, the save keeps it as it is, and its indented code is code, as written. R5-F02: D11, ADR-064 point 3: the
    code's own indentation, the spaces at its lines' ends and its blank line kept, in the block's text and its
    raw_code (what docs/36 section 5 copies); one version, its document as written read back checked whole, its hash
    the version's. R8-F03: the blocks read back are first compared whole with the child's answer, and the document
    checked, before any field is read (as R7-F04 has it): a field missing is an assertion's failure, not a KeyError."""
    ingestion = save(agent, markdown=AS_WRITTEN)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    given, answered, real = list[str](), list[Any](), sandbox.run

    def recorded(entry: str, data: bytes, wall_s: float) -> Any:
        given.append(json.loads(data)["markdown"])
        found = real(entry, data, wall_s)
        answered.append(copy.deepcopy(found["blocks"]))  # as the child answered, before the stage reads it
        return found

    monkeypatch.setattr(sandbox, "run", recorded)
    run()
    digest = hashlib.sha256(AS_WRITTEN.encode("utf-8")).hexdigest()
    made = versions(saver)
    kept = saver.rows("SELECT raw_payload #>> '{generated_content,markdown}' FROM ingestions WHERE id = %s", ingestion)
    assert (job_of(saver)[6], [row[4] for row in made], given, kept) == (
        f"markdown:{resource}:{digest}:1",
        [digest],  # one version, of the Markdown as written
        [AS_WRITTEN],
        [(AS_WRITTEN,)],
    )
    document, content_hash = made[0][7], made[0][8]
    assert answered == [document.get("blocks")]
    assert came_to(lambda: canonical.checked(document)) == "returned"
    assert (
        canonical.document_hash(document),
        [(block["type"], block["text"], block["attrs"]) for block in document["blocks"]],
    ) == (
        content_hash,
        [("code", CODE, {"raw_code": CODE}), ("paragraph", "正文行尾有空格\n第二行", {})],
    )  # the code as written, in its text and its raw_code; two spaces at a text line's end are a hard break


NESTED = (
    "> 引用的第一段\n>\n> - 引用里的列表项\n\n"
    "- 第一项\n\n  第一项的第二段\n\n"
    "- 第二项\n\n  ```py\n  列表里的代码  \n  ```\n\n"
    "顶层的段落\n"
)
NESTED_TREE = [
    ("quote", "", {}, [
        ("paragraph", "引用的第一段", {}, []),
        ("list", "", {"ordered": False}, [("list_item", "引用里的列表项", {}, [])]),
    ]),
    ("list", "", {"ordered": False}, [
        ("list_item", "", {}, [("paragraph", "第一项", {}, []), ("paragraph", "第一项的第二段", {}, [])]),
        ("list_item", "", {}, [
            ("paragraph", "第二项", {}, []),
            ("code", "列表里的代码", {"language": "py", "raw_code": "列表里的代码"}, []),  # no space after it (ADR-068)
        ]),
    ]),
    ("paragraph", "顶层的段落", {}, []),
]  # fmt: skip
TABLE = "表格以前的段落\n\n| 名称 | 说明 |\n| --- | --- |\n| 甲 |  |\n| 乙 | 第二行的说明 |\n\n表格以后的段落\n"
PICTURED_AND_LINKED = (
    "图片以前，见[文档](https://e.org/doc)与 `代码`。\n\n"
    "![顶层的图](https://e.org/a.png)\n\n"
    "> 引文\n>\n> ![引用里的图](https://e.org/b.png)\n"
)
PICTURED_AND_LINKED_TREE: list[tuple[Any, ...]] = [
    ("paragraph", "图片以前，见文档与 代码。", {"marks": [
        {"type": "link", "start": 6, "end": 8, "href": "https://e.org/doc"},
        {"type": "code", "start": 10, "end": 12},
    ]}, []),
    ("image", "", {"src": "https://e.org/a.png", "alt": "顶层的图", "image_state": "missing", "artifact_id": None}, []),
    ("quote", "", {}, [
        ("paragraph", "引文", {}, []),
        ("image", "", {"src": "https://e.org/b.png", "alt": "引用里的图", "image_state": "missing",
                       "artifact_id": None}, []),
    ]),
]  # fmt: skip
TABLE_TREE: list[tuple[Any, ...]] = [
    ("paragraph", "表格以前的段落", {}, []),
    ("table", "名称\t说明\n甲\t\n乙\t第二行的说明", {"cells": [
        [{"header": True, "text": "名称"}, {"header": True, "text": "说明"}],
        [{"header": False, "text": "甲"}, {"header": False, "text": ""}],
        [{"header": False, "text": "乙"}, {"header": False, "text": "第二行的说明"}],
    ]}, []),
    ("paragraph", "表格以后的段落", {}, []),
]  # fmt: skip


def tree(blocks: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    return [(block["type"], block["text"], block["attrs"], tree(block["children"])) for block in blocks]


@pytest.mark.parametrize(
    ("markdown", "title", "blocks"),
    [
        (NESTED, "引用的第一段", NESTED_TREE),
        (TABLE, "表格以前的段落", TABLE_TREE),
        (PICTURED_AND_LINKED, "图片以前，见文档与 代码。", PICTURED_AND_LINKED_TREE),
    ],
    ids=["quotes and lists", "a table", "images and inline marks"],
)
def test_the_blocks_are_written_whole(
    saver: Saver,
    agent: Agent,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    markdown: str,
    title: str,
    blocks: list[tuple[Any, ...]],
) -> None:
    """R6-F03: ADR-064 point 3, ADR-066 point 2: a quote and lists, with the paragraphs, the list and the code in
    them, are written into the version whole, as the child answered them: every block, every field of it, in order,
    at every depth; the document read back checked whole, its hash the version's. R7-F05: so is a table with its
    header and an empty cell, between two paragraphs (ADR-057 point 3: its text and its cells). R8-F02: so are images,
    at the top level and in a quote (their address, alt text, state and no artifact), and a paragraph's marks (a
    link with its address, inline code: their offsets). R7-F04: the blocks read
    back are first compared whole with the child's answer, and the document checked, before any field is read: a
    field missing is an assertion's failure, not a KeyError."""
    save(agent, title=" ", markdown=markdown)
    run(converts_run=0)
    answered, real = list[Any](), sandbox.run

    def recorded(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        answered.append(copy.deepcopy(found["blocks"]))  # as the child answered, before the stage reads it
        return found

    monkeypatch.setattr(sandbox, "run", recorded)
    run()
    made = versions(saver)
    assert len(made) == 1
    document, content_hash = made[0][7], made[0][8]
    assert answered == [document.get("blocks")]
    assert came_to(lambda: canonical.checked(document)) == "returned"
    assert (canonical.document_hash(document), document["title"], tree(document["blocks"])) == (
        content_hash,
        title,
        blocks,
    )


@pytest.mark.parametrize(
    "change",
    [user_version, no_longer_generated, no_longer_an_article],
    ids=["a version made", "no longer generated", "no longer an article"],
)
def test_an_article_changed_while_its_markdown_was_converted_gets_no_version(
    saver: Saver,
    agent: Agent,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[Saver, Any], None],
) -> None:
    """R3-F06: while the child converts, the article gets a version, stops being a generated one, or stops being an
    article: the write-back, under the article's lock, finds it no longer wants its body: no version is written, the
    job succeeds, the article's whole row as the change left it."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    real, left = sandbox.run, []

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        change(saver, resource)
        left.extend(whole(saver, resource))
        return real(entry, data, wall_s)

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run()
    assert job_of(saver)[:3] == ("succeeded", 1, None)
    assert [row[1] for row in versions(saver)] == (["user"] if change is user_version else [])
    assert (len(left), whole(saver, resource)) == (1, left)


@pytest.mark.parametrize(
    "change",
    [USER_VERSION, NO_LONGER_GENERATED, NO_LONGER_AN_ARTICLE],
    ids=["a version", "not generated", "not an article"],
)
def test_the_write_back_checks_the_article_under_its_lock(
    saver: Saver, agent: Agent, run: Callable[..., None], change: str
) -> None:
    """R1-F08, R3-F06: another transaction holds the article's row and gives it a version (or makes it no longer a
    generated article, or no longer an article); the write-back waits for it (FOR UPDATE), then reads it as committed:
    no version of its own, the job succeeds, the article's whole row as the other left it. Read without the lock, the
    write-back would see the article as it was, and make its own version current once the other committed."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (resource,))
        holder.execute(change, (resource,))
        left = [row[0] for row in holder.execute(WHOLE, (resource,)).fetchall()]
        conversion = behind(saver, holder, lambda: run(converts_run=1))
    conversion.finish()
    assert job_of(saver)[:3] == ("succeeded", 1, None)
    assert [row[1] for row in versions(saver)] == (["user"] if change == USER_VERSION else [])
    assert (len(left), whole(saver, resource)) == (1, left)


DEEP = ">" * 100 + " 太深"


def failed_for_good(saver: Saver, ingestion: str, code: str, attempts: int = 1) -> None:
    assert job_of(saver)[:3] == ("failed", attempts, code)
    assert article_of(saver, ingestion)[1:3] == ("failed", None)
    assert versions(saver) == []


def test_markdown_the_child_cannot_take_fails_the_job_at_once_and_keeps_the_markdown(
    saver: Saver, agent: Agent, run: Callable[..., None]
) -> None:
    ingestion = save(agent, markdown=DEEP)
    run()
    failed_for_good(saver, ingestion, "AST_LIMIT_EXCEEDED")
    ((kept,),) = saver.rows(
        "SELECT raw_payload #>> '{generated_content,markdown}' FROM ingestions WHERE id = %s", ingestion
    )
    assert kept == DEEP


@pytest.mark.parametrize("code", ["PARSER_CRASHED", "PARSER_OUTPUT", "MARKDOWN_INPUT", "AST_LIMIT_EXCEEDED"])
def test_a_child_s_failure_other_than_its_time_fails_the_job_at_once(
    saver: Saver, agent: Agent, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    """R4-F06: ADR-066 point 4: only PARSER_TIMEOUT is tried again; the child's run failing with any other code (the
    sandbox's own, the markdown entry's) would fail again for the same Markdown: through the worker, the job fails at
    its first attempt with that code, the article failed, its Markdown still in the save."""
    ingestion = save(agent)

    def failing(entry: str, data: bytes, wall_s: float) -> Any:
        raise sandbox.Failed(code)

    monkeypatch.setattr(sandbox, "run", failing)
    run()
    failed_for_good(saver, ingestion, code)
    kept = saver.rows("SELECT raw_payload #>> '{generated_content,markdown}' FROM ingestions WHERE id = %s", ingestion)
    assert kept == [(MARKDOWN,)]


def test_a_child_out_of_time_is_tried_again_then_fails(
    saver: Saver, agent: Agent, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-066 point 4: PARSER_TIMEOUT is tried again after the job's backoff (R5-F05: 30 s after the first attempt,
    60 s after the second, jobs.backoff; no wait of the handler's own), the article partial with no version meanwhile;
    the third attempt fails the job and the article."""
    ingestion = save(agent)
    run(converts_run=0)
    monkeypatch.setattr(markdowning, "WALL_S", 0.001)
    waited = []
    for _ in range(2):
        run(converts_run=1)
        ((state, attempt, code, wait),) = saver.rows(
            """SELECT state, attempt, error_code, EXTRACT(EPOCH FROM next_run_at - updated_at) FROM jobs
               WHERE workspace_id = %s AND type = 'markdown'""",
            saver.account.workspace_id,
        )
        waited.append((state, attempt, code, round(float(wait)), article_of(saver, ingestion)[1:3], versions(saver)))
        due_now(saver)
    assert waited == [
        ("retry_wait", 1, "PARSER_TIMEOUT", 30, ("partial", None), []),
        ("retry_wait", 2, "PARSER_TIMEOUT", 60, ("partial", None), []),
    ]
    run(converts_run=1)
    failed_for_good(saver, ingestion, "PARSER_TIMEOUT", attempts=3)


def test_an_administrator_s_retry_of_a_failed_conversion_makes_the_article_ready(
    saver: Saver, agent: Agent, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1-F12: the conversion failed for good (the article failed), refreshResource does not convert it again (a
    generated article has no page to read again: 409), and an administrator's retry does: the article ready, one
    version, the Markdown and the receipt as they were. R5-F03: ADR-066 point 1: the receipt as the save left it
    (completed, its item succeeded), taken before the conversion: the same once it failed for good, once retried, and
    once it succeeded."""
    ingestion = save(agent)
    run(converts_run=0)
    receipt = saver.status(ingestion)
    assert (receipt["status"], [item["status"] for item in receipt["items"]]) == ("completed", ["succeeded"])
    wall = markdowning.WALL_S
    monkeypatch.setattr(markdowning, "WALL_S", 0.001)
    run()
    for _ in range(2):
        due_now(saver)
        run()
    failed_for_good(saver, ingestion, "PARSER_TIMEOUT", attempts=3)
    monkeypatch.setattr(markdowning, "WALL_S", wall)
    resource = article_of(saver, ingestion)[0]
    assert (refresh(saver, resource).status_code, saver.status(ingestion)) == (409, receipt)
    assert job_of(saver)[:3] == ("failed", 3, "PARSER_TIMEOUT")
    ((job,),) = saver.rows(
        "SELECT id FROM jobs WHERE workspace_id = %s AND type = 'markdown'", saver.account.workspace_id
    )
    admin_job(saver, job, "retry")
    assert (job_of(saver)[0], saver.status(ingestion)) == ("queued", receipt)
    run()
    assert job_of(saver)[0] == "succeeded"
    assert [row[1:3] for row in versions(saver)] == [("ai", "validated")]
    ((version, *_),) = versions(saver)
    assert article_of(saver, ingestion)[1:3] == ("ready", version)
    ((kept,),) = saver.rows(
        "SELECT raw_payload #>> '{generated_content,markdown}' FROM ingestions WHERE id = %s", ingestion
    )
    assert (kept, saver.status(ingestion)) == (MARKDOWN, receipt)


@pytest.mark.parametrize(
    "change",
    [None, user_version, no_longer_generated, no_longer_an_article, another_state],
    ids=["as it was", "a version there", "no longer generated", "no longer an article", "no longer partial"],
)
def test_the_last_lease_run_out_fails_only_a_generated_article_with_no_version(
    saver: Saver, agent: Agent, run: Callable[..., None], engine: Engine, change: Callable[[Saver, Any], None] | None
) -> None:
    """R1-F04, R1-F12: the job's last lease run out, the reaper fails it (lease_expired), and the article with it while
    it is still a partial generated article with no version; one changed meanwhile (R2-F06: a version made current,
    no longer generated, no longer an article, no longer partial) is left as it is, its whole row (R3-F05: every
    column); the one failed keeps the rest of its row."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    if change is not None:
        change(saver, resource)
    (left,) = whole(saver, resource)
    ws = uuid.UUID(str(saver.account.workspace_id))
    claimed = jobs.claim(engine, ws, [markdowning.MARKDOWN])
    assert claimed is not None
    admin(saver, "UPDATE jobs SET attempt = max_attempts, lease_expires_at = now() - interval '1 minute' WHERE id = %s",
          claimed.id)  # fmt: skip
    jobs.reap(engine, ws)
    assert (job_of(saver)[0], job_of(saver)[2]) == ("failed", jobs.LEASE_EXPIRED)
    (now,) = whole(saver, resource)
    if change is None:  # failed, its time taken anew: the rest of its row as it was
        rest = {key for key in left if key not in ("processing_state", "updated_at")}
        assert (now["processing_state"], now["updated_at"] != left["updated_at"]) == ("failed", True)
        assert {key: now[key] for key in rest} == {key: left[key] for key in rest}
    else:
        assert now == left


@pytest.mark.parametrize(
    "left",
    [
        "raw_payload - 'generated_content'",
        "raw_payload #- '{generated_content,markdown}'",
        "jsonb_set(raw_payload, '{generated_content,markdown}', '7')",
        """jsonb_set(raw_payload, '{generated_content,markdown}', '{"a": 1}')""",
        "jsonb_set(raw_payload, '{generated_content,markdown}', 'null')",
    ],
    ids=["no generated content", "no Markdown in it", "a number", "an object", "null"],
)
def test_a_save_without_its_markdown_fails_the_job(
    saver: Saver, agent: Agent, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, left: str
) -> None:
    """R1-F11: a save with no Markdown, or one that is not text, fails the job at once; no child is started."""
    ingestion = save(agent)
    run(converts_run=0)
    admin(saver, f"UPDATE ingestions SET raw_payload = {left} WHERE id = %s", ingestion)  # noqa: S608  # constants
    calls = counted(monkeypatch)
    run()
    failed_for_good(saver, ingestion, "original_unavailable")
    assert calls == []


@pytest.mark.parametrize(
    "change",
    [user_version, no_longer_generated, no_longer_an_article, another_state],
    ids=["a version made", "no longer generated", "no longer an article", "no longer partial"],
)
def test_a_failed_conversion_leaves_an_article_changed_meanwhile_as_it_is(
    saver: Saver,
    agent: Agent,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[Saver, Any], None],
) -> None:
    """R1-F04: while the child ran, the article got a body, stopped being a generated article, or (R2-F06) left the
    partial state; the conversion that fails leaves it as the change did (R3-F05: its whole row), not failed: it is no
    longer the job's to fail."""
    ingestion = save(agent, markdown=DEEP)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    real, left = sandbox.run, []

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        change(saver, resource)
        left.extend(whole(saver, resource))
        return real(entry, data, wall_s)

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run()
    assert job_of(saver)[:3] == ("failed", 1, "AST_LIMIT_EXCEEDED")
    assert [row[1] for row in versions(saver)] == (["user"] if change is user_version else [])
    assert (len(left), whole(saver, resource)) == (1, left)  # R3-F05: its whole row


def rehashed(block: dict[str, Any], **fields: Any) -> None:
    """The block with these fields, its hash made again: it passes canonical.checked's hash check."""
    block.update(fields)
    block["content_hash"] = canonical.block_hash(block)


def untitled(change: Callable[[dict[str, Any]], Any]) -> Callable[[dict[str, Any]], None]:
    """The answer with no title, changed so: its title is looked for in its blocks' text."""

    def spoil(found: dict[str, Any]) -> None:
        found["title"] = ""
        change(found)

    return spoil


@pytest.mark.parametrize(
    ("spoil", "code"),
    [
        (lambda found: found["blocks"][0].update(content_hash="0" * 64), "AST_HASH_MISMATCH"),
        (lambda found: found.pop("report"), "PARSER_OUTPUT"),
        (lambda found: found.update(report=[]), "PARSER_OUTPUT"),
        (lambda found: found.update(url=""), "PARSER_OUTPUT"),
        (lambda found: found.update(blocks=[], title=""), "AST_INVALID"),
        (lambda found: found.update(title=7), "PARSER_OUTPUT"),
        (untitled(lambda found: found["blocks"][0].pop("text")), "AST_INVALID"),
        (untitled(lambda found: found["blocks"][0].update(text=None)), "AST_INVALID"),
        (untitled(lambda found: found.update(blocks=None)), "AST_INVALID"),
        (lambda found: rehashed(found["blocks"][1], text="正文\x00"), "PARSER_OUTPUT"),
        (lambda found: found["report"].update(removed=[{"rule": "made-up", "locator": "p", "chars": 1}]),
         "PARSER_OUTPUT"),
        (lambda found: found["report"].update(removed=[{"rule": "tag:nav", "locator": "\x00", "chars": 1}]),
         "PARSER_OUTPUT"),
        (lambda found: found["report"].update(removed_more=-1), "PARSER_OUTPUT"),
        (lambda found: found["report"].update(folded=["b_1"]), "PARSER_OUTPUT"),
        (lambda found: found["report"].update(encoding="utf-8"), "PARSER_OUTPUT"),
    ],
    ids=[
        "hash", "no report", "report not an object", "more keys", "no title", "a title not text",
        "no title, a block with no text", "no title, a block's text null", "no title, blocks null", "U+0000 in a block",
        "a removal no rule makes", "U+0000 in the report", "fewer than none more", "folded not so marked",
        "more in the report",
    ],
)  # fmt: skip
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


def test_a_title_from_the_text_is_at_most_a_title_s_bound(saver: Saver, agent: Agent, run: Callable[..., None]) -> None:
    """R1-F05: with no title and no heading, the first line of the text titles the version, cut to 500 characters."""
    save(agent, title=" ", markdown="甲" * 600)
    run()
    made = saver.rows(
        "SELECT canonical_ast->>'title' FROM content_versions WHERE workspace_id = %s", saver.account.workspace_id
    )
    assert made == [("甲" * 500,)]  # R2-F07: ADR-066's bound as written


def test_a_folded_promotion_is_kept_in_the_version(saver: Saver, agent: Agent, run: Callable[..., None]) -> None:
    """R1-F06: the report is checked, and a true one kept: a follow promotion folded (ADR-056 point 10), listed."""
    save(agent, markdown="# 标题\n\n正文第一段。\n\n欢迎关注我们")
    run()
    assert [row[1:3] for row in versions(saver)] == [("ai", "validated")]
    ((*_, made, _, report),) = versions(saver)
    assert [(b["id"], b["text"]) for b in canonical.walk(made["blocks"]) if b["attrs"].get("folded")] == [
        ("b_3", "欢迎关注我们")
    ]
    assert report == {"removed": [], "removed_more": 0, "folded": ["b_3"]}


PICTURED = "# 图\n\n> 引文\n>\n> ![甲](https://e.org/a.png)\n\n![乙](https://e.org/b.png)"


@pytest.mark.parametrize(
    ("where", "state", "named"),
    [
        (lambda blocks: blocks[2], "archived", True),
        (lambda blocks: blocks[1]["children"][1], "archived", True),
        (lambda blocks: blocks[2], "missing", True),
        (lambda blocks: blocks[1]["children"][1], "excluded", False),
    ],
    ids=["archived", "archived in a quote", "missing naming an artifact", "excluded"],
)
def test_an_image_the_stage_did_not_make_is_not_trusted(
    saver: Saver,
    agent: Agent,
    run: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
    where: Callable[[list[Any]], dict[str, Any]],
    state: str,
    named: bool,
) -> None:
    """R1-F06: the stage archives no image: one that names an artifact would name one no version_artifacts row holds
    (docs/06), one in another state is not the stage's; the child lied (PARSER_OUTPUT), however well its hash is
    made. As the child makes them, each image is missing, naming no artifact."""
    ingestion = save(agent, markdown=PICTURED)
    real = sandbox.run
    seen: list[tuple[Any, ...]] = []

    def made_up(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        images = [block["attrs"] for block in canonical.walk(found["blocks"]) if block["type"] == "image"]
        seen.extend((image["image_state"], image["artifact_id"], image["alt"]) for image in images)
        image = where(found["blocks"])
        assert image["type"] == "image"
        rehashed(
            image, attrs=image["attrs"] | {"image_state": state, "artifact_id": str(uuid.uuid4()) if named else None}
        )
        return found

    monkeypatch.setattr(sandbox, "run", made_up)
    run()
    assert seen == [("missing", None, "甲"), ("missing", None, "乙")]
    failed_for_good(saver, ingestion, "PARSER_OUTPUT")


def rejected_version(saver: Saver, resource: Any, status: str, ast: str = "{}") -> None:
    """A version of the save's Markdown, the stage's parser and pipeline, as another run might have written it."""
    admin(
        saver,
        """INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                        parser_version, pipeline_version, status, author_kind)
           SELECT workspace_id, id, CAST(%s AS jsonb), repeat('0', 64), %s, %s, %s, %s, 'ai' FROM resources
           WHERE id = %s""",
        ast,
        hashlib.sha256(MARKDOWN.encode()).hexdigest(),
        markdowning.PARSER_VERSION,
        markdowning.PIPELINE_VERSION,
        status,
        resource,
    )


@pytest.mark.parametrize("status", ["candidate", "rejected"])
def test_a_version_there_that_is_not_validated_is_not_made_current(
    saver: Saver, agent: Agent, run: Callable[..., None], status: str
) -> None:
    """R1-F02: the version of the same Markdown, parser and pipeline, not validated, holds the key a new one would
    take: it is not made current, and the job fails (version_not_validated), the article failed."""
    ingestion = save(agent)
    run()
    ((version, *_),) = versions(saver)
    resource = article_of(saver, ingestion)[0]
    admin(saver, "UPDATE resources SET current_version_id = NULL, processing_state = 'partial' WHERE id = %s", resource)
    admin(saver, "UPDATE content_versions SET status = %s WHERE id = %s", status, version)
    queued_again(saver)
    run(converts_run=1)
    assert job_of(saver)[:3] == ("failed", 2, "version_not_validated")
    assert [(row[0], row[2]) for row in versions(saver)] == [(version, status)]
    assert article_of(saver, ingestion)[1:3] == ("failed", None)


@pytest.mark.parametrize("status", ["candidate", "rejected"])
def test_a_version_not_validated_written_meanwhile_is_not_made_current(
    saver: Saver, agent: Agent, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    """R1-F02: while the child ran, the version of the same Markdown, parser and pipeline was written, not validated:
    the write-back finds it under its row's lock and does not make it current; the attempt is tried again
    (handler_error), and the next fails the job (version_not_validated) with no child. R6-F02: a candidate as a
    rejected one, its status left as it was."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    real = sandbox.run

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        rejected_version(saver, resource, status)
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run(converts_run=1)
    assert job_of(saver)[:3] == ("retry_wait", 1, "handler_error")
    assert article_of(saver, ingestion)[1:3] == ("partial", None)
    monkeypatch.setattr(sandbox, "run", unused)
    due_now(saver)
    run(converts_run=1)
    assert job_of(saver)[:3] == ("failed", 2, "version_not_validated")
    assert (article_of(saver, ingestion)[1:3], [row[2] for row in versions(saver)]) == (("failed", None), [status])


def test_a_version_written_meanwhile_is_used(
    saver: Saver, agent: Agent, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1-F02: while the child ran, another run wrote the validated version of the same Markdown, parser and pipeline
    (its language another): the write-back finds it (the key's conflict) under its row's lock and makes it current at
    once, the article's language that version's. R7-F03: the article had a language of its own, another: the
    version's replaces it (the article's is kept only when the version has none)."""
    ingestion = save(agent)
    run(converts_run=0)
    admin(saver, "UPDATE resources SET content_language = 'fr' WHERE id = %s", article_of(saver, ingestion)[0])
    resource, _, _, revision, _, language = article_of(saver, ingestion)
    assert language == "fr"
    real = sandbox.run

    def meanwhile(entry: str, data: bytes, wall_s: float) -> Any:
        found = real(entry, data, wall_s)
        rejected_version(saver, resource, "validated", '{"language": "en"}')
        return found

    monkeypatch.setattr(sandbox, "run", meanwhile)
    run(converts_run=1)
    assert job_of(saver)[:3] == ("succeeded", 1, None)
    assert [row[2] for row in versions(saver)] == ["validated"]
    ((there, *_),) = versions(saver)
    assert article_of(saver, ingestion)[1:4] + article_of(saver, ingestion)[5:] == ("ready", there, revision + 1, "en")


@pytest.mark.parametrize("status", ["candidate", "rejected"])
def test_a_version_used_is_read_under_its_row_s_lock(
    saver: Saver, agent: Agent, run: Callable[..., None], status: str
) -> None:
    """R1-F02: the version there is made current under its row's lock (FOR SHARE): another transaction that holds
    the row and rejects the version is waited for, and the write-back reads it as committed: it is not made current,
    the attempt is tried again (handler_error) and the next fails the job (version_not_validated). Read without the
    lock, the write-back would not wait, and would make the rejected version current. R6-F02: one made a candidate
    again the same way."""
    ingestion = save(agent)
    run()
    ((version, *_),) = versions(saver)
    resource = article_of(saver, ingestion)[0]
    admin(saver, "UPDATE resources SET current_version_id = NULL, processing_state = 'partial' WHERE id = %s", resource)
    queued_again(saver)
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("UPDATE content_versions SET status = %s WHERE id = %s", (status, version))
        conversion = behind(saver, holder, lambda: run(converts_run=1))
    conversion.finish()
    assert job_of(saver)[:3] == ("retry_wait", 2, "handler_error")
    assert article_of(saver, ingestion)[1:3] == ("partial", None)
    due_now(saver)
    run(converts_run=1)
    assert job_of(saver)[:3] == ("failed", 3, "version_not_validated")
    assert [(row[0], row[2]) for row in versions(saver)] == [(version, status)]
    assert article_of(saver, ingestion)[1:3] == ("failed", None)


@pytest.mark.parametrize("failing", ["AST_LIMIT_EXCEEDED", "PARSER_TIMEOUT"])
def test_a_lease_lost_while_the_child_failed_writes_nothing(
    saver: Saver,
    agent: Agent,
    run: Callable[..., None],
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    failing: str,
) -> None:
    """R1-F01: the lease lost while the child ran, its failure is not written either: the attempt is dropped."""
    ingestion = save(agent, markdown=DEEP) if failing == "AST_LIMIT_EXCEEDED" else save(agent)
    if failing == "PARSER_TIMEOUT":
        monkeypatch.setattr(markdowning, "WALL_S", 0.001)  # no child starts that soon
    run(converts_run=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [markdowning.MARKDOWN])
    assert claimed is not None
    lost, failed_with = threading.Event(), []
    real = sandbox.run

    def losing(entry: str, data: bytes, wall_s: float) -> Any:
        lost.set()  # the heartbeat finds the lease lost while the child runs
        try:
            return real(entry, data, wall_s)
        except sandbox.Failed as failed:
            failed_with.append(failed.code)
            raise

    monkeypatch.setattr(sandbox, "run", losing)
    outcome = markdowning.run(engine, claimed, lost)
    assert (type(outcome).__name__, failed_with) == ("Drop", [failing])
    assert (versions(saver), article_of(saver, ingestion)[1:3]) == ([], ("partial", None))


# R5-F01: each read of the attempt, by a part of its statement's SQL (markdowning's READ, SAVE and SAME_VERSION).
READS = {
    "reading the article": "SELECT type, source_kind, current_version_id FROM resources",
    "reading the save": "raw_payload -> 'generated_content' AS generated",
    "using the version there": "SELECT id, status FROM content_versions",
}


@pytest.mark.parametrize("where", ["reading the article", "reading the save", "using the version there", "checking"])
def test_a_lease_lost_anywhere_in_the_attempt_writes_nothing(
    saver: Saver,
    agent: Agent,
    run: Callable[..., None],
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    where: str,
) -> None:
    """R1-F01: the heartbeat finds the lease lost (the database may still hold it) as the attempt reads the article
    (one that no longer wants its body), reads the save (with no Markdown), finds the version there, or checks the
    child's answer: the attempt is dropped, whatever it came to. R5-F01: each read's statement seen run first, the
    lease found lost once it has (the engine's own after_cursor_execute event): an attempt that looked at the lease
    only before its reads would return what it read."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    lost = threading.Event()
    if where == "reading the article":
        no_longer_generated(saver, resource)
    elif where == "reading the save":
        admin(saver, "UPDATE ingestions SET raw_payload = raw_payload - 'generated_content' WHERE id = %s", ingestion)
    elif where == "using the version there":
        run()
        admin(saver, "UPDATE resources SET current_version_id = NULL, processing_state = 'partial' WHERE id = %s",
              resource)  # fmt: skip
        queued_again(saver)
    if where == "checking":
        real_document = markdowning.document

        def document(found: Any, producer: Any, captured_at: str) -> Any:
            lost.set()  # after the child answered
            return real_document(found, producer, captured_at)

        monkeypatch.setattr(markdowning, "document", document)
    seen: list[str] = []

    def read(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if where in READS and READS[where] in statement:
            seen.append(where)
            lost.set()  # once the attempt has read it

    before = (versions(saver), whole(saver, resource))
    claimed = jobs.claim(engine, saver.account.workspace_id, [markdowning.MARKDOWN])
    assert claimed is not None
    event.listen(engine, "after_cursor_execute", read)
    try:
        came = type(markdowning.run(engine, claimed, lost)).__name__
    finally:
        event.remove(engine, "after_cursor_execute", read)
    assert (came, seen) == ("Drop", [where] if where in READS else [])
    assert (versions(saver), whole(saver, resource)) == before


def test_an_attempt_that_raised_once_the_lease_was_lost_writes_nothing(
    saver: Saver, agent: Agent, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1-F01: the heartbeat finds the lease lost, and the attempt then raises (here the child cannot be started):
    the attempt is dropped (it returns Drop, not the error: the worker, too, would drop it, R3-F01), and the worker
    writes nothing, not even at the job's last attempt (no handler_error, the article not failed)."""
    ingestion = save(agent)
    run(converts_run=0)
    admin(saver, "UPDATE jobs SET attempt = max_attempts - 1 WHERE workspace_id = %s AND type = 'markdown'",
          saver.account.workspace_id)  # fmt: skip
    events, returned = list[threading.Event](), list[str]()

    def unstartable(entry: str, data: bytes, wall_s: float) -> Any:
        events[0].set()  # the worker's own event: its heartbeat finds the lease lost
        raise OSError("the child cannot be started")

    def handled(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        events.append(lost)
        outcome = markdowning.run(engine, claimed, lost)
        returned.append(type(outcome).__name__)  # an error raised instead is not recorded
        return outcome

    monkeypatch.setattr(sandbox, "run", unstartable)
    assert worker.cycle(engine, {markdowning.MARKDOWN: worker.Handler(handled)}, timedelta(seconds=30))
    assert returned == ["Drop"]
    assert job_of(saver)[:3] == ("running", 3, None)
    assert article_of(saver, ingestion)[1:3] == ("partial", None)


def test_a_lease_lost_while_the_worker_logs_the_attempt_s_error_writes_nothing(
    saver: Saver, agent: Agent, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R4-F01: the attempt raises (the child cannot be started) while the lease is still held, so it is the worker's
    to write as handler_error; the heartbeat finds the lease lost as the worker logs the error. The worker looks at
    the heartbeat once that log and its last check are done, right before jobs.fail: it writes nothing, at the job's
    last attempt too (the job left running with no error code, the article's whole row as it was)."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    admin(saver, "UPDATE jobs SET attempt = max_attempts - 1 WHERE workspace_id = %s AND type = 'markdown'",
          saver.account.workspace_id)  # fmt: skip
    left = whole(saver, resource)
    events, logged, real = list[threading.Event](), list[str](), worker.log.warning

    def warning(message: str, *args: Any) -> None:
        if message.startswith("job %s: handler raised"):
            events[0].set()  # the worker's own event: its heartbeat finds the lease lost as this is logged
            logged.append(str(args[1]))
        real(message, *args)

    def unstartable(entry: str, data: bytes, wall_s: float) -> Any:
        raise OSError("the child cannot be started")

    def handled(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        events.append(lost)
        return markdowning.run(engine, claimed, lost)

    monkeypatch.setattr(sandbox, "run", unstartable)
    monkeypatch.setattr(worker.log, "warning", warning)
    assert worker.cycle(engine, {markdowning.MARKDOWN: worker.Handler(handled)}, timedelta(seconds=30))
    assert (logged, job_of(saver)[:3], whole(saver, resource)) == (["OSError"], ("running", 3, None), left)


def test_an_unsafe_role_found_is_raised_though_the_lease_was_lost(
    saver: Saver, agent: Agent, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R1-F01: the worker stops on a role that could bypass row-level security, wherever it is found: that error is
    not dropped with the attempt."""
    save(agent)
    run(converts_run=0)
    claimed = jobs.claim(engine, saver.account.workspace_id, [markdowning.MARKDOWN])
    assert claimed is not None
    lost = threading.Event()

    def unsafe(entry: str, data: bytes, wall_s: float) -> Any:
        lost.set()
        raise RuntimeRoleError("found")

    monkeypatch.setattr(sandbox, "run", unsafe)
    assert raised(lambda: markdowning.run(engine, claimed, lost), RuntimeRoleError) == "RuntimeRoleError"


# The waits of other backends behind this one's locks cancelled (as a lock or statement timeout would end them).
CANCEL_WAITING = """SELECT pg_cancel_backend(pid) FROM pg_stat_activity
                    WHERE pg_backend_pid() = ANY(pg_blocking_pids(pid))"""


def sqlstate_behind(error: BaseException | None) -> Any:
    """The SQLSTATE of the database error a LeaseLost was raised for (its context): 57014 for a cancelled wait."""
    behind_it = getattr(error, "__context__", None)
    return getattr(getattr(behind_it, "orig", None), "sqlstate", None)


@pytest.mark.parametrize("then", ["let go", "cancelled"])
@pytest.mark.parametrize(
    ("comes_to", "waits_for"), [("a version", "resources"), ("a version", "jobs"), ("no version", "jobs")]
)
def test_a_lease_lost_while_the_write_back_waited_writes_nothing(
    saver: Saver, agent: Agent, run: Callable[..., None], engine: Engine, comes_to: str, waits_for: str, then: str
) -> None:
    """R1-F01: the attempt came to a version, or to none (the article no longer a generated one); its write-back
    waits for a row another transaction holds (the article's, or the job's, which the write-back takes last), and
    the heartbeat finds the lease lost meanwhile: under the locks it waited for, the write-back sees it and rolls
    back (LeaseLost), the job and the article as the database has them. R3-F01: its wait ended by an error instead
    (cancelled), the write-back raises LeaseLost all the same, the one with nothing to write too: not an error the
    worker would write as handler_error."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    if comes_to == "no version":
        no_longer_generated(saver, resource)
    claimed = jobs.claim(engine, saver.account.workspace_id, [markdowning.MARKDOWN])
    assert claimed is not None
    lost = threading.Event()
    outcome = markdowning.run(engine, claimed, lost)
    assert isinstance(outcome, worker.Done)
    lock = {
        "resources": ("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", resource),
        "jobs": ("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", claimed.id),
    }[waits_for]
    with saver.db.admin() as holder, holder.transaction():
        holder.execute(lock[0], (lock[1],))
        written = behind(saver, holder, lambda: jobs.complete(engine, claimed, outcome.write))
        lost.set()
        if then == "cancelled":  # R4-F02: the one wait cancelled, the write-back over while the lock is still held
            cancelled = holder.execute(CANCEL_WAITING).fetchall()
            written.join(10)
            assert (cancelled, written.is_alive()) == ([(True,)], False)
    assert came_to(written.finish) == "LeaseLost"
    assert sqlstate_behind(written.error) == {"let go": None, "cancelled": "57014"}[then]
    assert (job_of(saver)[0], versions(saver), article_of(saver, ingestion)[1:3]) == ("running", [], ("partial", None))


@pytest.mark.parametrize("ends", ["with its version", "failed for good"])
def test_the_article_is_never_dated_before_what_its_write_back_waited_for(
    saver: Saver, agent: Agent, run: Callable[..., None], ends: str
) -> None:
    """R1-F07: the write-back waits for the article's row, which another transaction holds and dates; the article's
    updated_at is after that date (R2-F05: after, not the same: a write-back that left the time as it was would keep
    that date): it is taken once the row is locked, with its version and when the conversion fails for good."""
    ingestion = save(agent) if ends == "with its version" else save(agent, markdown=DEEP)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (resource,))
        conversion = behind(saver, holder, lambda: run(converts_run=1))
        dated = holder.execute(
            "UPDATE resources SET updated_at = clock_timestamp() WHERE id = %s RETURNING updated_at", (resource,)
        ).fetchone()
    assert dated is not None
    conversion.finish()
    ((state, changed),) = saver.rows("SELECT processing_state, updated_at FROM resources WHERE id = %s", resource)
    assert (state, changed > dated[0]) == ("ready" if ends == "with its version" else "failed", True)


def test_a_write_back_that_raised_once_the_lease_was_lost_writes_nothing(
    saver: Saver, agent: Agent, run: Callable[..., None], engine: Engine
) -> None:
    """R2-F01: the version there is used; its write-back waits for that version's row, which another transaction holds
    and rejects; the heartbeat finds the lease lost meanwhile, and the write-back then raises (the version no longer
    validated): the worker writes nothing, not even at the job's last attempt (no handler_error, the article not
    failed)."""
    ingestion = save(agent)
    run()
    ((version, *_),) = versions(saver)
    resource = article_of(saver, ingestion)[0]
    admin(saver, "UPDATE resources SET current_version_id = NULL, processing_state = 'partial' WHERE id = %s", resource)
    queued_again(saver)
    admin(saver, "UPDATE jobs SET attempt = max_attempts - 1 WHERE workspace_id = %s AND type = 'markdown'",
          saver.account.workspace_id)  # fmt: skip
    events: list[threading.Event] = []

    def handled(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        events.append(lost)
        return markdowning.run(engine, claimed, lost)

    handlers = {markdowning.MARKDOWN: worker.Handler(handled)}
    with saver.db.admin() as holder, holder.transaction():
        holder.execute("UPDATE content_versions SET status = 'rejected' WHERE id = %s", (version,))
        conversion = behind(saver, holder, lambda: worker.cycle(engine, handlers, timedelta(seconds=30)))
        events[0].set()  # the worker's own event: its heartbeat finds the lease lost
    conversion.finish()
    assert (job_of(saver)[:3], article_of(saver, ingestion)[1:3]) == (("running", 3, None), ("partial", None))


def held_behind(saver: Saver, holder: Any) -> None:
    """Once a backend waits on a lock the holder's connection has."""
    holder_pid = int(holder.execute("SELECT pg_backend_pid()").fetchone()[0])
    deadline = time.monotonic() + 10
    while not any(holder_pid in blockers(saver, pid) for pid in waiting(saver)):
        assert time.monotonic() < deadline, "the write-back never waited"
        time.sleep(0.05)


@pytest.mark.parametrize("raising", ["taking the job's row, nothing to write", "a write-back of no check of its own"])
def test_a_last_attempt_whose_write_back_raised_once_the_lease_was_lost_is_left_running(
    saver: Saver, agent: Agent, run: Callable[..., None], engine: Engine, raising: str
) -> None:
    """R3-F01: at the job's last attempt the heartbeat finds the lease lost (the database still holds it), and the
    write-back then raises: the Markdown one with nothing to write (the article no longer a generated one), its wait
    for the job's row ended by an error (cancelled, as a timeout would end it); or one that checks nothing itself
    (any job's: the worker's own check, which also covers an error before the write-back's function is called). The
    worker writes nothing: the job is left running, with no error code, for the reaper; the article as it was."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    no_longer_generated(saver, resource)
    left = whole(saver, resource)
    admin(saver, "UPDATE jobs SET attempt = max_attempts - 1 WHERE workspace_id = %s AND type = 'markdown'",
          saver.account.workspace_id)  # fmt: skip
    events: list[threading.Event] = []
    ran, taken, ended = threading.Event(), threading.Event(), list[Any]()

    def unchecked(lost: threading.Event) -> Callable[[jobs.Writes], None]:
        def write(w: jobs.Writes) -> None:
            lost.set()  # the heartbeat finds the lease lost as the write-back runs
            raise RuntimeError("raised once the lease was lost")

        return write

    def handled(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        events.append(lost)
        outcome = markdowning.run(engine, claimed, lost)
        if raising != "taking the job's row, nothing to write":
            return worker.Done(write=unchecked(lost))
        ran.set()
        taken.wait(10)  # the job's row held by then
        assert isinstance(outcome, worker.Done) and outcome.write is not None
        written = outcome.write

        def recorded(w: jobs.Writes) -> None:
            try:
                written(w)
            except Exception as error:
                ended.append((type(error).__name__, sqlstate_behind(error)))
                raise

        return worker.Done(write=recorded)

    handlers = {markdowning.MARKDOWN: worker.Handler(handled)}
    if raising != "taking the job's row, nothing to write":
        worker.cycle(engine, handlers, timedelta(seconds=30))
    else:
        conversion = Background(lambda: worker.cycle(engine, handlers, timedelta(seconds=30)))
        assert ran.wait(10)
        with saver.db.admin() as holder, holder.transaction():
            holder.execute("SELECT 1 FROM jobs WHERE workspace_id = %s AND type = 'markdown' FOR UPDATE",
                           (saver.account.workspace_id,))  # fmt: skip
            taken.set()
            held_behind(saver, holder)
            events[0].set()  # the worker's own event: its heartbeat finds the lease lost
            # R4-F02: the one wait cancelled, the worker over while the lock is still held
            cancelled = holder.execute(CANCEL_WAITING).fetchall()
            conversion.join(10)
            ended.append((cancelled, conversion.is_alive()))
        conversion.finish()
        assert ended == [("LeaseLost", "57014"), ([(True,)], False)]
    assert (job_of(saver)[:3], whole(saver, resource)) == (("running", 3, None), left)


LAST_STATEMENTS = {
    "the transaction's id read again": ("SELECT pg_current_xact_id()::text", 2),
    "the job marked succeeded": ("UPDATE jobs SET state = 'succeeded'", 1),
}


@pytest.mark.parametrize("comes_to", ["a version", "no version"])
@pytest.mark.parametrize("when", list(LAST_STATEMENTS))
def test_a_lease_lost_once_the_write_back_s_last_check_is_done_writes_nothing(
    saver: Saver, agent: Agent, run: Callable[..., None], engine: Engine, when: str, comes_to: str
) -> None:
    """R6-F01: ADR-066 point 2: the write-back's own last check is done (the job's row taken, the lease looked at),
    and the heartbeat finds the lease lost (the database still holds it) as the job's own statements run after it:
    the transaction's id read again, or the job marked succeeded. The worker looks at the heartbeat once more, after
    the job is marked succeeded and before the commit: the write-back rolls back, the job left running with no error
    code, the versions and the article's whole row as they were; the attempt with nothing to write (the article no
    longer a generated one) too."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    if comes_to == "no version":
        no_longer_generated(saver, resource)
    before = (versions(saver), whole(saver, resource))
    fragment, nth = LAST_STATEMENTS[when]
    events, ran = list[threading.Event](), list[str]()

    def handled(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        events.append(lost)
        return markdowning.run(engine, claimed, lost)

    def statement(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if events and fragment in statement:
            ran.append(when)
            if len(ran) == nth:
                events[0].set()  # the worker's own event: its heartbeat finds the lease lost once this has run

    event.listen(engine, "after_cursor_execute", statement)
    try:
        worker.cycle(engine, {markdowning.MARKDOWN: worker.Handler(handled)}, timedelta(seconds=30))
    finally:
        event.remove(engine, "after_cursor_execute", statement)
    assert (ran, job_of(saver)[:3]) == ([when] * nth, ("running", 1, None))
    assert (versions(saver), whole(saver, resource)) == before


ENDS_MARKED = "test_ends_marked"


ENDING: list[Callable[[], None]] = []  # what a test does once the record of an end is written


def end_marked(w: jobs.Writes, ws: uuid.UUID, job_id: uuid.UUID, payload: Any, end: str) -> None:
    """The type's record of how its job ended, in the database: a job of the type keyed by the one that ended."""
    jobs.enqueue(w, ws, ENDS_MARKED, {}, dedupe_key=f"ended-{job_id}")
    for then in ENDING:
        then()


jobs.register(jobs.JobType(ENDS_MARKED, {}, ends=lambda *_: None, ended=end_marked))


@pytest.mark.parametrize("when", ["the job marked succeeded", "its end recorded"])
def test_a_success_with_nothing_to_write_is_rolled_back_with_its_record_once_the_lease_is_lost(
    saver: Saver, engine: Engine, when: str
) -> None:
    """R7-F01: ADR-066 point 2 (R6-F01), for every job's success: one with no write-back of its own (worker.Done(), as
    an AI probe's), of a type that records how its jobs end (`ended`, in the transaction that ends the job). The
    heartbeat finds the lease lost once the job is marked succeeded: the worker's last look, right before the commit,
    rolls it all back, the type's record of the end too; the job left running with no error code. R8-F01: or once the
    record of the end is written (its insert returned): the last look comes after it, right before the commit, so it
    is rolled back with the job."""
    ws = saver.account.workspace_id
    with engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.workspace_id', :ws, true)"), {"ws": str(ws)})
        jobs.enqueue(conn, ws, ENDS_MARKED, {}, dedupe_key="to end")
    events, ran = list[threading.Event](), list[str]()

    def handled(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        events.append(lost)
        return worker.Done()

    def statement(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if when == "the job marked succeeded" and events and "UPDATE jobs SET state = 'succeeded'" in statement:
            ran.append(when)
            events[0].set()  # the worker's own event: its heartbeat finds the lease lost once this has run

    def recorded() -> None:
        if when == "its end recorded" and events:
            ran.append(when)
            events[0].set()  # once the record's insert has returned

    event.listen(engine, "after_cursor_execute", statement)
    ENDING.append(recorded)
    try:
        worker.cycle(engine, {ENDS_MARKED: worker.Handler(handled)}, timedelta(seconds=30))
        found = saver.rows(
            "SELECT dedupe_key, state, attempt, error_code FROM jobs WHERE workspace_id = %s AND type = %s",
            ws,
            ENDS_MARKED,
        )
    finally:
        ENDING.remove(recorded)
        event.remove(engine, "after_cursor_execute", statement)
        admin(saver, "UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL"
              " WHERE workspace_id = %s AND type = %s AND state = 'running'", ws, ENDS_MARKED)  # fmt: skip
    assert (ran, found) == ([when], [("to end", "running", 1, None)])


class StepClock:
    """The worker's `time` while a test runs (every name the real module's): once `armed`, reading the step clock in
    the last check of a write-back (worker._before_commit's), which has looked at the lease just before, sets the
    attempt's own event, as if its heartbeat found the lease lost right then; once (`set`)."""

    def __init__(self, armed: Callable[[], bool], events: list[threading.Event]) -> None:
        self.armed, self.events, self.set = armed, events, list[str]()

    def __getattr__(self, name: str) -> Any:
        return getattr(time, name)

    def monotonic(self) -> float:
        frame = inspect.currentframe()
        caller = frame.f_back if frame is not None else None
        in_check = caller is not None and caller.f_code.co_qualname == "_before_commit.<locals>.check"
        if in_check and self.armed() and not self.set:
            self.set.append("set")
            self.events[0].set()  # the worker's own event: its heartbeat finds the lease lost as the clock is read
        return time.monotonic()


def test_a_lease_lost_as_the_success_s_last_check_reads_the_step_clock_writes_nothing(
    saver: Saver, agent: Agent, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T007 S7-S14 landing review F01 (ADR-066 point 2, R6-F01): once the job is marked succeeded, the worker's last
    check under the job's row lock (worker._before_commit) looks at the heartbeat and then reads the step clock; the
    heartbeat finds the lease lost as the clock is read (the database still holds it). The heartbeat is looked at
    once more after that check, the last thing before the commit: the write-back rolls back, the job left running
    with no error code, the versions and the article's whole row as they were."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    before = (versions(saver), whole(saver, resource))
    events, marked = list[threading.Event](), list[str]()

    def handled(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        events.append(lost)
        return markdowning.run(engine, claimed, lost)

    def statement(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if events and "UPDATE jobs SET state = 'succeeded'" in statement:
            marked.append("succeeded")

    clock = StepClock(lambda: bool(marked), events)
    monkeypatch.setattr(worker, "time", clock)
    event.listen(engine, "after_cursor_execute", statement)
    try:
        worker.cycle(engine, {markdowning.MARKDOWN: worker.Handler(handled)}, timedelta(seconds=30))
    finally:
        event.remove(engine, "after_cursor_execute", statement)
    assert (marked, clock.set, job_of(saver)[:3]) == (["succeeded"], ["set"], ("running", 1, None))
    assert (versions(saver), whole(saver, resource)) == before


def test_a_lease_lost_as_the_last_check_before_failing_reads_the_step_clock_begins_no_failure(
    saver: Saver, agent: Agent, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T007 S7-S14 landing review F02 (ADR-066 point 2, R3-F01, R4-F01): the attempt raises (the child cannot be
    started) while the lease is still held; the worker logs it and makes its last check (worker._before_commit: the
    lease, then the step clock), and the heartbeat finds the lease lost as the clock is read. The worker looks at the
    heartbeat once more right before jobs.fail and does not begin it (no jobs.fail, so no connection for it nor wait
    for the article's row), at the job's last attempt too: the job left running with no error code, the article's
    whole row as it was."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    admin(saver, "UPDATE jobs SET attempt = max_attempts - 1 WHERE workspace_id = %s AND type = 'markdown'",
          saver.account.workspace_id)  # fmt: skip
    left = whole(saver, resource)
    events, logged, failing = list[threading.Event](), list[str](), list[str]()
    real_warning, real_fail = worker.log.warning, jobs.fail

    def warning(message: str, *args: Any) -> None:
        if message.startswith("job %s: handler raised"):
            logged.append(str(args[1]))
        real_warning(message, *args)

    def fail(*args: Any, **kwargs: Any) -> Any:
        failing.append("jobs.fail")
        return real_fail(*args, **kwargs)

    def unstartable(entry: str, data: bytes, wall_s: float) -> Any:
        raise OSError("the child cannot be started")

    def handled(claimed: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
        events.append(lost)
        return markdowning.run(engine, claimed, lost)

    clock = StepClock(lambda: bool(logged), events)
    monkeypatch.setattr(sandbox, "run", unstartable)
    monkeypatch.setattr(worker.log, "warning", warning)
    monkeypatch.setattr(jobs, "fail", fail)
    monkeypatch.setattr(worker, "time", clock)
    assert worker.cycle(engine, {markdowning.MARKDOWN: worker.Handler(handled)}, timedelta(seconds=30))
    assert (logged, clock.set, failing) == (["OSError"], ["set"], [])
    assert (job_of(saver)[:3], whole(saver, resource)) == (("running", 3, None), left)


OTHER_VERSION = """INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                                parser_version, pipeline_version, status, author_kind)
                   SELECT workspace_id, id, '{"language": "fr"}'::jsonb, repeat('0', 64), %s, %s, %s, %s, 'ai'
                   FROM resources WHERE id = %s RETURNING id"""


@pytest.mark.parametrize("status", ["validated", "rejected"])
@pytest.mark.parametrize("differs", ["Markdown", "parser", "pipeline"])
def test_a_version_of_other_markdown_parser_or_pipeline_is_neither_used_nor_in_the_way(
    saver: Saver, agent: Agent, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch, differs: str, status: str
) -> None:
    """R2-F03: a version of the article that differs from the Markdown's in one of the three (its source hash, its
    parser, its pipeline: an earlier parser's, say), validated or rejected, is not the version of this Markdown,
    parser and pipeline: not used, and not in the way. The child converts the Markdown, and the version written is
    made current; the other is left as it was."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    key = {
        "Markdown": (hashlib.sha256(b"# other").hexdigest(), markdowning.PARSER_VERSION, markdowning.PIPELINE_VERSION),
        "parser": (hashlib.sha256(MARKDOWN.encode()).hexdigest(), "markdown/1 markdown-it-py/0.0.1", "rules/1"),
        "pipeline": (hashlib.sha256(MARKDOWN.encode()).hexdigest(), markdowning.PARSER_VERSION, "rules/0"),
    }[differs]
    with saver.db.admin() as su:
        found = su.execute(OTHER_VERSION, (*key, status, resource)).fetchall()
    assert len(found) == 1
    ((other,),) = found
    calls = counted(monkeypatch)
    run()
    assert (calls, job_of(saver)[:3]) == (["markdown"], ("succeeded", 1, None))
    made = [row for row in versions(saver) if row[0] != other]
    assert [(row[1], row[2], row[4], row[5], row[6]) for row in made] == [
        ("ai", "validated", hashlib.sha256(MARKDOWN.encode()).hexdigest(), markdowning.PARSER_VERSION, "rules/1")
    ]
    assert article_of(saver, ingestion)[1:3] == ("ready", made[0][0])
    left = saver.rows(
        "SELECT status, source_hash, parser_version, pipeline_version FROM content_versions WHERE id = %s", other
    )
    assert left == [(status, *key)]


def test_an_article_s_language_is_kept_when_its_version_has_none(
    saver: Saver, agent: Agent, run: Callable[..., None]
) -> None:
    """R2-F05: the version's language empty (the Markdown says none), the article keeps the language it had."""
    ingestion = save(agent)
    run(converts_run=0)
    resource = article_of(saver, ingestion)[0]
    admin(saver, "UPDATE resources SET content_language = 'fr' WHERE id = %s", resource)
    run()
    ((version, *_),) = versions(saver)
    ((language,),) = saver.rows("SELECT canonical_ast->>'language' FROM content_versions WHERE id = %s", version)
    assert (language, article_of(saver, ingestion)[1:3], article_of(saver, ingestion)[5]) == (
        "",
        ("ready", version),
        "fr",
    )


MARKDOWN_REFUSED = """CREATE OR REPLACE FUNCTION test_markdown_refused() RETURNS trigger LANGUAGE plpgsql
                      AS $$ BEGIN RAISE EXCEPTION 'refused by the test'; END $$"""
REFUSE_MARKDOWN = """CREATE TRIGGER test_markdown_refused BEFORE INSERT ON jobs FOR EACH ROW
                     WHEN (NEW.type = 'markdown' AND NEW.workspace_id = '{workspace}'::uuid)
                     EXECUTE FUNCTION test_markdown_refused()"""
NO_MARKDOWN_REFUSAL = (
    "DROP TRIGGER IF EXISTS test_markdown_refused ON jobs",
    "DROP FUNCTION IF EXISTS test_markdown_refused()",
)


def test_the_article_and_its_markdown_job_are_made_in_one_transaction(
    saver: Saver, agent: Agent, run: Callable[..., None]
) -> None:
    """R2-F04: ADR-066 point 1: the save's job makes the article and queues its markdown job in one transaction; the
    database refusing the job (a fault for this test, in this workspace only, dropped whatever happens), the article
    is not made either: no article without its job, which another worker could take as gone."""
    with saver.db.admin() as su:
        su.execute(MARKDOWN_REFUSED)
        su.execute(REFUSE_MARKDOWN.format(workspace=uuid.UUID(str(saver.account.workspace_id))))
    try:
        save(agent)
        run(converts_run=0)
        made = saver.rows(
            """SELECT (SELECT count(*) FROM resources WHERE workspace_id = %s AND source_kind = 'ai_generated'),
                      (SELECT count(*) FROM jobs WHERE workspace_id = %s AND type = 'markdown')""",
            saver.account.workspace_id,
            saver.account.workspace_id,
        )
    finally:
        with saver.db.admin() as su:
            for statement in NO_MARKDOWN_REFUSAL:
                su.execute(statement)
    assert made == [(0, 0)]


def test_the_markdown_is_converted_outside_any_transaction(
    saver: Saver, agent: Agent, run: Callable[..., None], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2-F04, R3-F04: ADR-066 point 2: the child converts the Markdown outside any transaction: as it is started, the
    thread that runs the attempt has none open on the worker's engine (its transactions counted by the engine's own
    events, by thread: begun, less committed or rolled back), the read's ended and no other begun."""
    save(agent)
    run(converts_run=0)
    begun: dict[threading.Thread, int] = {}
    held: list[int] = []

    def began(conn: Connection) -> None:
        begun[threading.current_thread()] = begun.get(threading.current_thread(), 0) + 1

    def ended(conn: Connection) -> None:
        begun[threading.current_thread()] = begun.get(threading.current_thread(), 0) - 1

    real = sandbox.run

    def seen(entry: str, data: bytes, wall_s: float) -> Any:
        held.append(begun.get(threading.current_thread(), 0))
        return real(entry, data, wall_s)

    monkeypatch.setattr(sandbox, "run", seen)
    listened = (("begin", began), ("commit", ended), ("rollback", ended))
    for name, listener in listened:
        event.listen(engine, name, listener)
    try:
        run()
    finally:
        for name, listener in listened:
            event.remove(engine, name, listener)
    assert (held, job_of(saver)[:3]) == ([0], ("succeeded", 1, None))


def test_a_save_rolled_back_after_its_markdown_job_was_queued_leaves_neither(
    saver: Saver, agent: Agent, run: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R3-F03: ADR-066 point 1, the other way round: the job queued for real (the queue returned), the save's
    write-back then rolls back at its last check before COMMIT (a fault for this test, once): neither the article nor
    its job is there; and at that point another connection does not see the job (one that did could be taken by
    another worker while the article cannot be seen, and left behind by the rollback)."""
    ws = saver.account.workspace_id
    made = """SELECT (SELECT count(*) FROM resources WHERE workspace_id = %s AND source_kind = 'ai_generated'),
                     (SELECT count(*) FROM jobs WHERE workspace_id = %s AND type = 'markdown')"""
    real, seen = worker._before_commit, list[tuple[Any, ...]]()

    def faulted_once(deadline: float, lost: threading.Event) -> jobs.BeforeCommit:
        check = real(deadline, lost)

        def checked() -> None:
            check()
            if not seen:
                seen.extend(saver.rows(made, ws, ws))  # another connection's
                raise RuntimeError("a fault for this test, as the save commits")

        return checked

    monkeypatch.setattr(worker, "_before_commit", faulted_once)
    save(agent)
    run(converts_run=0)
    left = saver.rows("SELECT state, error_code FROM jobs WHERE workspace_id = %s", ws)
    assert (seen, saver.rows(made, ws, ws), left) == ([(0, 0)], [(0, 0)], [("retry_wait", worker.HANDLER_ERROR)])


def test_two_saves_of_the_same_markdown_each_get_a_version_of_their_own(
    saver: Saver, agent: Agent, run: Callable[..., None]
) -> None:
    """R3-F02: ADR-039: two saves of the same generated Markdown (other titles, other producers) make two articles;
    each job makes its own article's version: the version of the same Markdown, parser and pipeline is looked for in
    its own article only (another article's is not its own, and could not be its current version). Both jobs succeed,
    each article ready with a version of its own, its save's title and producer."""
    saved = [
        save(agent, title=title, producer=producer)
        for title, producer in (("第一篇", "a-model"), ("第二篇", "b-model"))
    ]
    run()
    jobs_left = saver.rows(
        "SELECT state, attempt, error_code FROM jobs WHERE workspace_id = %s AND type = 'markdown'",
        saver.account.workspace_id,
    )
    made = []
    for ingestion in saved:
        resource, state, current, *_ = article_of(saver, ingestion)
        version = saver.rows(
            """SELECT resource_id = %s, canonical_ast->>'title', canonical_ast->'source'->>'author'
               FROM content_versions WHERE id = %s""",
            resource,
            current,
        )
        made.append((state, version))  # its own article's
    assert jobs_left == [("succeeded", 1, None)] * 2
    assert made == [("ready", [(True, "第一篇", "a-model")]), ("ready", [(True, "第二篇", "b-model")])]
    assert len(versions(saver)) == 2
