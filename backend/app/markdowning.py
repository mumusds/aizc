"""The Markdown stage (T007 slice 13, ADR-066): a generated article's Markdown (ADR-039) made its first content
version, written by AI.

The ingest job queues one markdown job (queue) in the transaction that makes the article; the article's item ends
there as before (ADR-039), and the article is partial until its version is there. An attempt:

1. reads the article: one gone, no longer an article, not generated, or with a content version already, is not
   converted (one in the trash is: it may be restored); reads its Markdown, its title and its producer from the save
   that made it (ingestions.raw_payload's generated_content, ADR-039: the original, kept there): a save without its
   Markdown as text fails the job (ORIGINAL_UNAVAILABLE);
2. looks for the version of the same Markdown (by its hash), parser and pipeline (docs/09 section 4): a validated one
   is made current with no child; one not validated holds the key a new one would take, and the job fails
   (version_not_validated);
3. hands the title and the Markdown to the parsing child's `markdown` entry (app.content.sandbox; ADR-064), outside
   any transaction;
4. makes the document of the child's answer, source ai_generated with no address, the producer as its author, the time
   of the save as the time it was captured; titled by the answer (the save's title, else the first heading), else by
   the first line of its text; and checks it whole (canonical.checked), its images none the stage archived, and the
   cleaning report as ADR-056 point 4 has it, nothing in either that jsonb cannot hold (extracting's checks: the entry
   answers what extract.extract gives): the child's answer is not trusted;
5. ends, under the article's lock, while it still wants its body: the version written (validated, by AI, ADR-065; no
   artifact: the original is the save's Markdown, its hash the version's source hash), or the one there read under its
   own lock, and made current, the article ready, its revision one more. No structure job: the Markdown's own
   headings and lists are its author's structure.

A child out of time (PARSER_TIMEOUT) is tried again; any other failure fails the job with its code, and a conversion
failed for good leaves the article failed (when_failed) while it is still a generated article with no version, its
Markdown kept in the save. The article's time is taken once its row is locked, whatever that waited for.

The lease lost (the `lost` event: the database may still hold it), nothing is written: the attempt is dropped whatever
it came to (an error it raised too), and a write-back that sees it last, under the locks it waited for (the job's row
the last of them), rolls back (ADR-058 point 4, as extracting's), as does one that raises once it is lost, the one with
nothing to write too (R3-F01; the worker, too, writes no handler_error once it is lost). Once the job is being failed
(jobs.fail), the worker's last check under the job's row lock looks at the heartbeat as for every write-back, and the
database's lease fences it: lost, the failure and the article's ending roll back together (ADR-050 point 2, ADR-058's
costs).
"""

import hashlib
import json
import threading
from collections.abc import Callable, Mapping
from datetime import UTC
from importlib.metadata import version
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app import extracting, jobs, worker
from app.config import AppConfig
from app.content import canonical, sandbox
from app.content.canonical import INVALID, Invalid
from app.db import WORKSPACE_SETTING, RuntimeRoleError

MARKDOWN = "markdown"
MARKDOWN_VERSION = 1  # the dedupe key's pipeline version (docs/09 section 3), and the parser's
PARSER_VERSION = f"markdown/{MARKDOWN_VERSION} markdown-it-py/{version('markdown-it-py')}"
PIPELINE_VERSION = "rules/1"  # no model's operations on it
WALL_S = sandbox.WALL_S
RETRIED = frozenset({"PARSER_TIMEOUT"})
ORIGINAL_UNAVAILABLE = "original_unavailable"
NOT_VALIDATED = "version_not_validated"  # as extracting's (ADR-058 point 4)
OUTPUT = "PARSER_OUTPUT"  # an answer that is not what the entry gives (sandbox.answer's code for it)
ANSWER = frozenset({"title", "language", "author", "published_at", "blocks", "report"})  # what child._markdown answers
TITLE_MAX = 500  # a document's title (contracts/content.schema.json)

RESOURCE = """SELECT type, source_kind, current_version_id FROM resources WHERE workspace_id = :ws AND id = :id"""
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
# The version of the same Markdown (by its hash), parser and pipeline, whatever its status; the write-back reads it
# under its row's lock, held to the commit: its status is what it makes current.
SAME = """SELECT id, status FROM content_versions
          WHERE workspace_id = :ws AND resource_id = :resource AND source_hash = :source
            AND parser_version = :parser AND pipeline_version = :pipeline"""
SAME_VERSION = text(SAME)
LOCK_SAME_VERSION = text(SAME + " FOR SHARE")
# docs/06: a version made current, the article's revision one more, its language the version's (none: the article's as
# it was). Run once the article's row is locked: its time is after whatever that waited for.
MAKE_CURRENT = text(
    """UPDATE resources r SET current_version_id = v.id, processing_state = 'ready', revision = r.revision + 1,
                              content_language = COALESCE(NULLIF(v.canonical_ast->>'language', ''), r.content_language),
                              updated_at = statement_timestamp()
       FROM content_versions v
       WHERE r.workspace_id = :ws AND r.id = :id AND v.workspace_id = :ws AND v.id = :version"""
)
FAIL_RESOURCE = text(
    """UPDATE resources SET processing_state = 'failed', updated_at = statement_timestamp()
       WHERE workspace_id = :ws AND id = :id AND type = 'article' AND source_kind = 'ai_generated'
         AND current_version_id IS NULL AND processing_state = 'partial'"""
)


def _failed(w: jobs.Writes, ws: UUID, payload: Mapping[str, Any], _code: str) -> None:
    """A conversion failed for good: the article, still a generated one with no version, has no body it can show, so
    it is failed (docs/09 section 2); its Markdown stays in the save."""
    resource = UUID(str(payload["resource_id"]))
    w.execute(LOCK_RESOURCE, {"ws": ws, "id": resource})  # first: its time is after whatever this waited for
    w.execute(FAIL_RESOURCE, {"ws": ws, "id": resource})


jobs.register(
    jobs.JobType(
        MARKDOWN, {"resource_id": "uuid", "ingestion_id": "uuid"}, frozenset({"resource_id", "ingestion_id"}),
        when_failed=_failed,
    )
)  # fmt: skip


def markdown_key(resource: UUID, markdown: str) -> str:
    """The job's dedupe key: stage, article, the Markdown's hash (its input), pipeline version (docs/09 section 3)."""
    return f"{MARKDOWN}:{resource}:{_hash(markdown)}:{MARKDOWN_VERSION}"


def _hash(markdown: str) -> str:
    return hashlib.sha256(markdown.encode("utf-8")).hexdigest()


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
    """The answer's title (text, as checked), else the first line of the first block with text, at most canonical's
    bound; Invalid (AST_INVALID, as canonical.checked has it) for blocks, or a block's text, that cannot be read so."""
    if found["title"]:
        return str(found["title"])
    if type(found["blocks"]) is not list:
        raise Invalid(INVALID)
    for block in canonical.walk(found["blocks"]):
        if type(block.get("text")) is not str:
            raise Invalid(INVALID)
        line = next((line.strip() for line in block["text"].splitlines() if line.strip()), "")
        if line:
            return line[:TITLE_MAX]
    return ""


def document(found: Any, producer: Any, captured_at: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The child's answer as a document checked whole (canonical.checked), and its report; Invalid with PARSER_OUTPUT
    for an answer not of the entry's shape (its title not text, its report not as ADR-056 point 4 has it, its images
    not extract's, U+0000 or a lone surrogate anywhere: jsonb cannot hold them; extracting's checks, the entry answering
    what extract.extract gives), with the check's code for a document that fails it."""
    if not isinstance(found, dict) or set(found) != ANSWER or type(found["title"]) is not str:
        raise Invalid(OUTPUT)
    author = producer if isinstance(producer, str) and producer else None
    source = {"kind": "ai_generated", "url": None, "author": author, "published_at": None, "captured_at": captured_at}
    made = {"schema_version": "1.0", "title": found["title"], "language": found["language"], "source": source,
            "blocks": found["blocks"]}  # fmt: skip
    if not extracting._storable(made) or not extracting._storable(found["report"]):
        raise Invalid(OUTPUT)
    made["title"] = _title(found)
    canonical.checked(made)
    if not extracting._reported(found["report"], made) or not extracting._unarchived(made):
        raise Invalid(OUTPUT)
    return made, found["report"]


def _same(ws: UUID, resource: UUID, source: str) -> dict[str, Any]:
    return {"ws": ws, "resource": resource, "source": source, "parser": PARSER_VERSION, "pipeline": PIPELINE_VERSION}


def _validated(w: jobs.Writes, same: dict[str, Any]) -> UUID:
    """The validated version of the Markdown, parser and pipeline, under its row's lock (held to the commit). One that
    is not validated (made so after the attempt looked) raises: the attempt is tried again, and the next one fails the
    job (NOT_VALIDATED)."""
    row = w.execute(LOCK_SAME_VERSION, same).one()
    if row.status != "validated":
        raise RuntimeError(f"the version of this Markdown, parser and pipeline is {row.status}")
    return UUID(str(row.id))


def _written(same: dict[str, Any], made: dict[str, Any], report: dict[str, Any]) -> Callable[[jobs.Writes], UUID]:
    """A version of the checked document; one of the same Markdown, parser and pipeline already there (a run that
    raced this one), that one."""

    def write(w: jobs.Writes) -> UUID:
        content = {"ast": json.dumps(made), "hash": canonical.document_hash(made), "report": json.dumps(report)}
        made_id = w.execute(ADD_VERSION, same | content).scalar_one_or_none()
        return UUID(str(made_id)) if made_id is not None else _validated(w, same)

    return write


def _guarded(write: Callable[[jobs.Writes], None], lost: threading.Event) -> jobs.WriteBack:
    """Each of the stage's write-backs, the one with nothing to write too: whatever it raises once the heartbeat has
    found the lease lost is LeaseLost (R2-F01, R3-F01: an error the worker would write as handler_error, at the last
    attempt failing the article, though the attempt's lease is gone); an unsafe role is raised as it is."""

    def guarded(w: jobs.Writes) -> None:
        try:
            write(w)
        except (jobs.LeaseLost, RuntimeRoleError):
            raise
        except Exception as error:
            if lost.is_set():
                raise jobs.LeaseLost(f"lease lost; the write-back raised {type(error).__name__}") from None
            raise

    return guarded


def _kept(
    ws: UUID,
    resource: UUID,
    version: Callable[[jobs.Writes], UUID],
    held: Callable[[jobs.Writes], None],
    lost: threading.Event,
) -> jobs.WriteBack:
    """The version (`version` writes or finds it) made the article's current one, when it still wants its body
    (wanted, read under its lock); the lease checked last (held); guarded (_guarded)."""

    def write(w: jobs.Writes) -> None:
        if wanted(w.execute(LOCK_RESOURCE, {"ws": ws, "id": resource}).one_or_none()):
            w.execute(MAKE_CURRENT, {"ws": ws, "id": resource, "version": version(w)})
        held(w)

    return _guarded(write, lost)


def run(engine: Engine, job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    """An attempt (see the module's docstring); the lease lost (the `lost` event: the database may still hold it),
    nothing at all, whatever the attempt came to (an error it raised too), a role that could bypass row-level security
    aside."""
    try:
        outcome = _attempt(engine, job, lost)
    except RuntimeRoleError:
        raise  # the worker stops on it, wherever it is found
    except Exception as error:
        if lost.is_set():  # no handler_error written for it either (nor, at the last attempt, the job failed)
            return worker.Drop(f"lease lost; the attempt raised {type(error).__name__}")
        raise
    if lost.is_set():
        return worker.Drop("lease lost while the Markdown was converted")
    return outcome


def _attempt(engine: Engine, job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    ws, held = job.workspace_id, extracting._held(job, lost)
    resource, ingestion = UUID(str(job.payload["resource_id"])), UUID(str(job.payload["ingestion_id"]))
    with engine.begin() as conn:
        _scope(conn, ws)
        if not wanted(conn.execute(READ, {"ws": ws, "id": resource}).one_or_none()):
            return worker.Done(write=_guarded(held, lost))  # nothing to write but the lease's check
        save = conn.execute(SAVE, {"ws": ws, "id": ingestion}).one_or_none()
        if save is None or not isinstance(save.generated, dict) or type(save.generated.get("markdown")) is not str:
            return worker.Fail(ORIGINAL_UNAVAILABLE)
        generated = save.generated
        markdown = generated["markdown"]
        same = _same(ws, resource, _hash(markdown))
        there = conn.execute(SAME_VERSION, same).one_or_none()
    if there is not None:  # made before (docs/09 section 4): used as it is, or none is made
        if there.status != "validated":
            return worker.Fail(NOT_VALIDATED)
        return worker.Done(write=_kept(ws, resource, lambda w: _validated(w, same), held, lost))
    data = json.dumps({"title": str(generated.get("title") or ""), "markdown": markdown}).encode("utf-8")
    try:
        found = sandbox.run("markdown", data, WALL_S)
    except sandbox.Failed as failed:
        return worker.Retry(failed.code) if failed.code in RETRIED else worker.Fail(failed.code)
    captured_at = save.created_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        made, report = document(found, generated.get("producer"), captured_at)
    except Invalid as wrong:
        return worker.Fail(wrong.code)
    return worker.Done(write=_kept(ws, resource, _written(same, made, report), held, lost))


def handler(config: AppConfig, engine: Engine | None = None) -> worker.Handler:
    """The worker's handler of markdown jobs; its own engine, as the worker's, unless given."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    return worker.Handler(lambda job, lost: run(calls, job, lost))
