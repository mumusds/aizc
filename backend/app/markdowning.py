"""The Markdown stage (T007 slice 13, ADR-066): a generated article's Markdown (ADR-039) made its first content
version, written by AI.

The ingest job queues one markdown job (queue) in the transaction that makes the article; the article's item ends
there as before (ADR-039), and the article is partial until its version is there. An attempt:

1. reads the article: one gone, no longer an article, not generated, or with a content version already, is not
   converted (one in the trash is: it may be restored); reads its Markdown, its title and its producer from the save
   that made it (ingestions.raw_payload's generated_content, ADR-039: the original, kept there): a save without it
   fails the job (ORIGINAL_UNAVAILABLE);
2. hands them to the parsing child's `markdown` entry (app.content.sandbox; ADR-064), outside any transaction;
3. makes the document of the child's answer, source ai_generated with no address, the producer as its author, the time
   of the save as the time it was captured; titled by the answer (the save's title, else the first heading), else by
   the first line of its text; and checks it whole (canonical.checked): the child's answer is not trusted;
4. ends, under the article's lock, while it still has no version: the version written (validated, by AI, ADR-065; no
   artifact: the original is the save's Markdown, its hash the version's source hash) and made current, the article
   ready, its revision one more. A run again of the same Markdown, parser and pipeline uses the version there. No
   structure job: the Markdown's own headings and lists are its author's structure.

A child out of time (PARSER_TIMEOUT) is tried again; any other failure fails the job with its code, and a conversion
failed for good leaves the article failed (when_failed), its Markdown kept in the save.
"""

import hashlib
import json
import threading
from collections.abc import Mapping
from datetime import UTC
from importlib.metadata import version
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app import annotating, jobs, worker
from app.config import AppConfig
from app.content import canonical, sandbox
from app.content.canonical import Invalid
from app.db import WORKSPACE_SETTING

MARKDOWN = "markdown"
MARKDOWN_VERSION = 1  # the dedupe key's pipeline version (docs/09 section 3), and the parser's
PARSER_VERSION = f"markdown/{MARKDOWN_VERSION} markdown-it-py/{version('markdown-it-py')}"
PIPELINE_VERSION = "rules/1"  # no model's operations on it
WALL_S = sandbox.WALL_S
RETRIED = frozenset({"PARSER_TIMEOUT"})
ORIGINAL_UNAVAILABLE = "original_unavailable"
OUTPUT = "PARSER_OUTPUT"  # an answer that is not what the entry gives (sandbox.answer's code for it)
ANSWER = frozenset({"title", "language", "author", "published_at", "blocks", "report"})  # what child._markdown answers
TITLE_MAX = 500  # a document's title (contracts/content.schema.json)

RESOURCE = (
    """SELECT type, source_kind, current_version_id, title FROM resources WHERE workspace_id = :ws AND id = :id"""
)
READ = text(RESOURCE)
LOCK_RESOURCE = text(RESOURCE + " FOR UPDATE")
SAVE = text(
    """SELECT raw_payload -> 'generated_content' AS generated, created_at FROM ingestions
       WHERE workspace_id = :ws AND id = :id"""
)
ADD_VERSION = text(
    """INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,
                                   parser_version, pipeline_version, cleaning_report, status, author_kind)
       VALUES (:ws, :resource, CAST(:ast AS jsonb), :hash, :source, :parser, :pipeline, CAST(:report AS jsonb),
               'validated', 'ai')
       ON CONFLICT (workspace_id, resource_id, source_hash, parser_version, pipeline_version) DO NOTHING
       RETURNING id"""
)
SAME_VERSION = text(
    """SELECT id FROM content_versions
       WHERE workspace_id = :ws AND resource_id = :resource AND source_hash = :source
         AND parser_version = :parser AND pipeline_version = :pipeline"""
)
MAKE_CURRENT = text(
    """UPDATE resources SET current_version_id = :version, processing_state = 'ready', revision = revision + 1,
              content_language = COALESCE(NULLIF(:language, ''), content_language), updated_at = now()
       WHERE workspace_id = :ws AND id = :id"""
)
FAIL_RESOURCE = text(
    """UPDATE resources SET processing_state = 'failed', updated_at = now()
       WHERE workspace_id = :ws AND id = :id AND current_version_id IS NULL AND processing_state = 'partial'"""
)


def _failed(w: jobs.Writes, ws: UUID, payload: Mapping[str, Any], _code: str) -> None:
    """A conversion failed for good: the article has no body it can show, so it is failed while it still has no
    version (docs/09 section 2); its Markdown stays in the save."""
    w.execute(FAIL_RESOURCE, {"ws": ws, "id": UUID(str(payload["resource_id"]))})


jobs.register(
    jobs.JobType(
        MARKDOWN, {"resource_id": "uuid", "ingestion_id": "uuid"}, frozenset({"resource_id", "ingestion_id"}),
        when_failed=_failed,
    )
)  # fmt: skip


def markdown_key(resource: UUID, markdown: str) -> str:
    """The job's dedupe key: stage, article, the Markdown's hash (its input), pipeline version (docs/09 section 3)."""
    return f"{MARKDOWN}:{resource}:{hashlib.sha256(markdown.encode('utf-8')).hexdigest()}:{MARKDOWN_VERSION}"


def queue(w: jobs.Writes, ws: UUID, ingestion: UUID, resource: UUID, markdown: str) -> None:
    """The markdown job of an article just made from a save's generated content, in the transaction that makes it."""
    jobs.enqueue(
        w, ws, MARKDOWN, {"resource_id": str(resource), "ingestion_id": str(ingestion)},
        dedupe_key=markdown_key(resource, markdown),
    )  # fmt: skip


def wanted(row: Any) -> bool:
    """Whether the resource is there, still a generated article, with no version yet."""
    return (
        row is not None
        and row.type == "article"
        and row.source_kind == "ai_generated"
        and row.current_version_id is None
    )


def _scope(conn: Connection, ws: UUID) -> None:
    conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})


def _title(found: Mapping[str, Any]) -> str:
    """The answer's title, else the first line of the first block with text, at most canonical's bound."""
    if found["title"]:
        return str(found["title"])
    texts = (block["text"] for block in canonical.walk(found["blocks"]) if block["text"].strip())
    first = next(texts, "")
    return next((line.strip() for line in first.splitlines() if line.strip()), "")[:TITLE_MAX]


def document(found: Any, producer: Any, captured_at: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The child's answer as a document checked whole (canonical.checked), and its report; Invalid with PARSER_OUTPUT
    for an answer not of the entry's shape, with the check's code for a document that fails it."""
    if not isinstance(found, dict) or set(found) != ANSWER or not isinstance(found["report"], dict):
        raise Invalid(OUTPUT)
    author = producer if isinstance(producer, str) and producer else None
    source = {"kind": "ai_generated", "url": None, "author": author, "published_at": None, "captured_at": captured_at}
    made = {"schema_version": "1.0", "title": _title(found), "language": found["language"], "source": source,
            "blocks": found["blocks"]}  # fmt: skip
    canonical.checked(made)
    return made, found["report"]


def _kept(ws: UUID, resource: UUID, source: str, made: dict[str, Any], report: dict[str, Any]) -> jobs.WriteBack:
    """The version written and made the article's current one, when it still wants its body (wanted)."""

    def write(w: jobs.Writes) -> None:
        if not wanted(w.execute(LOCK_RESOURCE, {"ws": ws, "id": resource}).one_or_none()):
            return
        params = {"ws": ws, "resource": resource, "source": source, "parser": PARSER_VERSION,
                  "pipeline": PIPELINE_VERSION}  # fmt: skip
        made_id = w.execute(
            ADD_VERSION,
            params | {"ast": json.dumps(made), "hash": canonical.document_hash(made), "report": json.dumps(report)},
        ).scalar_one_or_none()
        current = made_id if made_id is not None else w.execute(SAME_VERSION, params).scalar_one()
        w.execute(MAKE_CURRENT, {"ws": ws, "id": resource, "version": current, "language": made["language"]})
        annotating.relocate(w, ws, resource, current)  # the resource's annotations follow it (ADR-078)

    return write


def run(engine: Engine, job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    ws = job.workspace_id
    resource, ingestion = UUID(str(job.payload["resource_id"])), UUID(str(job.payload["ingestion_id"]))
    with engine.begin() as conn:
        _scope(conn, ws)
        if not wanted(conn.execute(READ, {"ws": ws, "id": resource}).one_or_none()):
            return worker.Done()
        save = conn.execute(SAVE, {"ws": ws, "id": ingestion}).one_or_none()
    if save is None or not isinstance(save.generated, dict) or not isinstance(save.generated.get("markdown"), str):
        return worker.Fail(ORIGINAL_UNAVAILABLE)
    generated = save.generated
    markdown, title = generated["markdown"], str(generated.get("title") or "")
    data = json.dumps({"title": title, "markdown": markdown}).encode("utf-8")
    try:
        found = sandbox.run("markdown", data, WALL_S)
    except sandbox.Failed as failed:
        return worker.Retry(failed.code) if failed.code in RETRIED else worker.Fail(failed.code)
    if lost.is_set():
        return worker.Drop("lease lost while the Markdown was converted")
    captured_at = save.created_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        made, report = document(found, generated.get("producer"), captured_at)
    except Invalid as wrong:
        return worker.Fail(wrong.code)
    source = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
    return worker.Done(write=_kept(ws, resource, source, made, report))


def handler(config: AppConfig, engine: Engine | None = None) -> worker.Handler:
    """The worker's handler of markdown jobs; its own engine, as the worker's, unless given."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    return worker.Handler(lambda job, lost: run(calls, job, lost))
