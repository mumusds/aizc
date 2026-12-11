"""The convert stage (T033, ADR-083 point 3): an uploaded file's text made into its document's first content version.

The save's first job queues one convert job for each document a file's item makes (pipeline._document), the item
processing until it ends. An attempt:

1. reads the document: one gone, no longer a document, or with a content version already, is not converted (one in
   the trash is: it may be restored), and only the item ends; nor is one whose item's save was cancelled, an
   administrator's retry after the cancel included (as the fetch job does: R7-03), and nothing is written;
2. reads its file (storage.read: its size and hash checked; only an available one). An old Word file (DOC) is not
   read further: the item ends with DOC_LEGACY. Any other kind goes to the parsing child's entry for it (ENTRIES;
   app.content.convert, ADR-055: no token, no key, no network, its memory and time bounded), outside any transaction;
3. makes the document of the child's answer, titled as the resource is (its file's name: ADR-083 point 2), its source
   the resource's kind with no address, the file's arrival as the time it was captured, and checks it whole
   (canonical.checked): the child's answer is not trusted;
4. ends. Under the save's lock, then the file's (FOR SHARE: the order the first job takes a file's row and then its
   document's), then the document's (the order a cancel takes): a file no longer available or no longer these bytes
   (quarantined, deleted or changed since it was read) rolls the write-back back and fails the job as below, as when the
   file was read so (jobs.Refused: R2-03, R5-02), for an administrator to retry once the file is back. A save cancelled
   since the job began gets nothing written (R7-03). While the document still wants its body: the version written
   (validated, by the parser, the file its source artifact, its hash the source hash, the converter and its version the
   parser's) and made current, the document ready, its revision one more, its language the file's, and its structure job
   queued (app.structuring, ADR-062). The item ends succeeded with the answer's warnings; an item whose file was merged
   into its document (the job marked merged: pipeline._join) ends duplicate with them (R2-04), here and below.

A file it does not take (DOC_LEGACY; a PDF the child finds encrypted, PDF_ENCRYPTED, or with no text, PDF_NO_TEXT)
leaves the document partial, its original alone, and the item succeeded with that warning: nothing is left for the
user to do. A child out of time (PARSER_TIMEOUT) and a store that cannot be read are tried again; any other failure
fails the job with its code (pipeline._convert_failed). A file no longer available or corrupt (ORIGINAL_UNAVAILABLE,
ORIGINAL_CORRUPT), or a store still unread once the tries are used up (STORAGE_UNAVAILABLE, R3-05), fails its item
(ITEM_FAILED): its original cannot be downloaded now. Otherwise (a child that refuses the file, an answer that is not
the entry's or not a document, a child out of time each attempt) the item ends with FILE_UNREADABLE, the document
partial, its original kept. Run again by an administrator and converted, an item ended either way succeeds with that
run's warnings (pipeline.end_file). A file kept and not read is checked under its lock in its write-back too, and fails
its job the same way: the item says its original is kept only while it is.
"""

import json
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app import annotating, jobs, pipeline, storage, structuring, uploads, worker
from app.config import AppConfig
from app.content import canonical, sandbox
from app.content.canonical import Invalid
from app.db import WORKSPACE_SETTING

CONVERT = pipeline.CONVERT
CONVERT_VERSION = pipeline.CONVERT_VERSION  # the producers' convert/<n>, the one its jobs' dedupe key has (R6-03)
BS4 = f"bs4/{version('beautifulsoup4')}"
# Each kind the child converts: its entry (child.ENTRIES) and the version's parser (the converter and its version).
ENTRIES: Mapping[str, tuple[str, str]] = {
    uploads.MARKDOWN: ("file_markdown", f"convert/{CONVERT_VERSION} markdown-it-py/{version('markdown-it-py')} {BS4}"),
    uploads.HTML: ("file_html", f"convert/{CONVERT_VERSION} {BS4}"),
    uploads.TEXT: ("file_text", f"convert/{CONVERT_VERSION} text"),
    uploads.DOCX: ("file_docx", f"convert/{CONVERT_VERSION} mammoth/{version('mammoth')} {BS4}"),
    uploads.PDF: ("file_pdf", f"convert/{CONVERT_VERSION} pypdf/{version('pypdf')}"),
}
DOC_LEGACY = "DOC_LEGACY"  # an old Word file: kept, not read (ADR-083 point 3)
# What the child finds a PDF it does not take to be: kept, not read, the item warned so (ADR-083 point 3).
UNSUPPORTED = frozenset({"PDF_ENCRYPTED", "PDF_NO_TEXT"})
PIPELINE_VERSION = "rules/1"  # no model's operations on it
WALL_S = sandbox.WALL_S
RETRIED = frozenset({"PARSER_TIMEOUT"})
# Its item fails on these (pipeline.ORIGINAL_LOST), the store's once its tries are used up.
STORAGE_UNAVAILABLE = pipeline.STORAGE_UNAVAILABLE
ORIGINAL_UNAVAILABLE, ORIGINAL_CORRUPT = pipeline.ORIGINAL_UNAVAILABLE, pipeline.ORIGINAL_CORRUPT
OUTPUT = "PARSER_OUTPUT"  # an answer that is not what the entry gives (sandbox.answer's code for it)
ANSWER = frozenset({"language", "author", "published_at", "blocks", "report", "warnings"})  # what the entries answer

RESOURCE = """SELECT r.type, r.source_artifact_id, r.current_version_id, r.source_kind, r.title, a.created_at AS came
              FROM resources r LEFT JOIN artifacts a ON a.workspace_id = r.workspace_id AND a.id = r.source_artifact_id
              WHERE r.workspace_id = :ws AND r.id = :id"""
READ = text(RESOURCE)
LOCK_RESOURCE = text(RESOURCE + " FOR UPDATE OF r")
# A run again of the same file, converter and pipeline uses the version there (docs/06: the same content reuses it).
ADD_VERSION = text(
    """INSERT INTO content_versions(workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash,
                                   source_hash, parser_version, pipeline_version, cleaning_report, status, author_kind)
       VALUES (:ws, :resource, :artifact, CAST(:ast AS jsonb), :hash, :source, :parser, :pipeline,
               CAST(:report AS jsonb), 'validated', 'parser')
       ON CONFLICT (workspace_id, resource_id, source_hash, parser_version, pipeline_version) DO NOTHING
       RETURNING id"""
)
SAME_VERSION = text(
    """SELECT id FROM content_versions
       WHERE workspace_id = :ws AND resource_id = :resource AND source_hash = :source
         AND parser_version = :parser AND pipeline_version = :pipeline"""
)
# The file the attempt read, held in the write-back: still available, still these bytes (R2-03).
HELD = text("SELECT state, sha256 FROM artifacts WHERE workspace_id = :ws AND id = :id FOR SHARE")
ADD_SOURCE = text(
    """INSERT INTO version_artifacts(workspace_id, version_id, artifact_id, role)
       VALUES (:ws, :version, :artifact, 'source') ON CONFLICT DO NOTHING"""
)
MAKE_CURRENT = text(
    """UPDATE resources SET current_version_id = :version, processing_state = 'ready', revision = revision + 1,
              content_language = COALESCE(NULLIF(:language, ''), content_language), updated_at = now()
       WHERE workspace_id = :ws AND id = :id"""
)
SAVER = text(
    """SELECT g.created_by, g.state FROM ingestion_items i JOIN ingestions g ON g.workspace_id = i.workspace_id
              AND g.id = i.ingestion_id
       WHERE i.workspace_id = :ws AND i.id = :id"""
)  # who saved the item (the structure job's caller) and whether the save was cancelled


def _of_file(row: Any, artifact: UUID | None) -> bool:
    """Whether the resource is there, still a document from a file (this one, when given)."""
    return (
        row is not None
        and row.type == "document"
        and row.source_artifact_id is not None
        and (artifact is None or row.source_artifact_id == artifact)
    )


def wanted(row: Any, artifact: UUID | None = None) -> bool:
    """Whether the resource is there, still a document from a file (this one, when given), with no version yet."""
    return _of_file(row, artifact) and row.current_version_id is None


def bodied(row: Any, artifact: UUID | None = None) -> bool:
    """Whether the resource is there, still a document from a file (this one, when given), with its body already
    (another job of its file's made it)."""
    return _of_file(row, artifact) and row.current_version_id is not None


@dataclass(frozen=True)
class Converted:
    """What an attempt made of the file: the checked document, the cleaning report, the version's parser, the item's
    warnings, and who saved it (the structure job's calls are theirs, ADR-062)."""

    made: dict[str, Any]
    report: dict[str, Any]
    parser: str
    warnings: list[str]
    saver: UUID | None


def document(found: Any, row: Any) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """The child's answer as a document checked whole (canonical.checked), its cleaning report and its warnings;
    Invalid with PARSER_OUTPUT for an answer not of the entries' shape, with the check's code for a document that
    fails it."""
    if (
        not isinstance(found, dict)
        or set(found) != ANSWER
        or not isinstance(found["report"], dict)
        or not isinstance(found["warnings"], list)
        or not all(isinstance(code, str) for code in found["warnings"])
    ):
        raise Invalid(OUTPUT)
    came: datetime = row.came
    source = {"kind": row.source_kind, "url": None, "author": found["author"], "published_at": found["published_at"],
              "captured_at": came.astimezone(UTC).isoformat()}  # fmt: skip
    made = {"schema_version": "1.0", "title": row.title, "language": found["language"], "source": source,
            "blocks": found["blocks"]}  # fmt: skip
    canonical.checked(made)
    return made, found["report"], list(found["warnings"])


def _scope(conn: Connection, ws: UUID) -> None:
    conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})


def held(w: jobs.Writes, ws: UUID, original: storage.Stored) -> None:
    """Nothing when the file read is still there to be its document's original, its row held (HELD); else jobs.Refused
    with what it is now, as storage.read would say: ORIGINAL_UNAVAILABLE no longer available (quarantined, deleted),
    ORIGINAL_CORRUPT not the hash read (R5-02)."""
    row = w.execute(HELD, {"ws": ws, "id": original.id}).one_or_none()
    if row is None or row.state != "available":
        raise jobs.Refused(ORIGINAL_UNAVAILABLE)
    if row.sha256 != original.sha256:
        raise jobs.Refused(ORIGINAL_CORRUPT)


def _ended(
    ws: UUID,
    item: UUID,
    merged: bool,
    warnings: Sequence[str] = (),
    original: storage.Stored | None = None,
    converted: bool = False,
) -> jobs.WriteBack:
    """The item ended with no version written, with these warnings; when the file was read (`original`), only while it
    is still there (held), else the job fails for it. `converted`: its document has its body (another job made it), so
    an item that failed for its original, or ended unreadable, ends as converted (pipeline.end_file)."""

    def write(w: jobs.Writes) -> None:
        pipeline.lock_save(w, ws, item)
        if original is not None:
            held(w, ws, original)
        pipeline.end_file(w, ws, item, warnings, converted=converted, merged=merged)

    return write


def _kept(
    ws: UUID, item: UUID, resource: UUID, original: storage.Stored, converted: Converted, merged: bool
) -> jobs.WriteBack:
    """The version written and made the document's current one, when its file is still there (held: else the job
    fails for it) and it still wants its body (wanted); the item ends either way."""

    def write(w: jobs.Writes) -> None:
        pipeline.lock_save(w, ws, item)
        save = w.execute(SAVER, {"ws": ws, "id": item}).one_or_none()
        if save is not None and save.state == "cancelled":  # cancelled since the job began: nothing written (R7-03)
            return
        held(w, ws, original)  # quarantined, deleted or changed since it was read: no body from it (R2-03, R5-02)
        document = w.execute(LOCK_RESOURCE, {"ws": ws, "id": resource}).one_or_none()
        made = wanted(document, original.id)
        if made:
            _version(w, ws, resource, original, converted)
        done = made or bodied(document, original.id)  # its body made here, or by another job meanwhile
        # this run's warnings go with the body it made; one another job made, or none wanted, ends it with none (C-05)
        pipeline.end_file(w, ws, item, converted.warnings if made else (), converted=done, merged=merged)

    return write


def _version(w: jobs.Writes, ws: UUID, resource: UUID, original: storage.Stored, converted: Converted) -> None:
    made = converted.made
    params = {"ws": ws, "resource": resource, "artifact": original.id, "source": original.sha256,
              "parser": converted.parser, "pipeline": PIPELINE_VERSION}  # fmt: skip
    made_id = w.execute(
        ADD_VERSION,
        params
        | {"ast": json.dumps(made), "hash": canonical.document_hash(made), "report": json.dumps(converted.report)},
    ).scalar_one_or_none()
    current = made_id if made_id is not None else w.execute(SAME_VERSION, params).scalar_one()
    w.execute(ADD_SOURCE, {"ws": ws, "version": current, "artifact": original.id})
    w.execute(MAKE_CURRENT, {"ws": ws, "id": resource, "version": current, "language": made["language"]})
    annotating.relocate(w, ws, resource, current)  # the document's annotations follow it (ADR-078)
    if converted.saver is not None:
        structuring.queue(w, ws, resource, current, converted.saver)  # the next stage (ADR-062)


def run(engine: Engine, config: AppConfig, job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    ws = job.workspace_id
    resource, item = UUID(str(job.payload["resource_id"])), UUID(str(job.payload["item_id"]))
    merged = job.payload.get("merged") == pipeline.MERGED
    with engine.begin() as conn:
        _scope(conn, ws)
        row = conn.execute(READ, {"ws": ws, "id": resource}).one_or_none()
        save = conn.execute(SAVER, {"ws": ws, "id": item}).one_or_none()
        cancelled = save is not None and save.state == "cancelled"  # the item's save: nothing converted (R7-03)
        if row is None or not wanted(row) or cancelled:
            # its body there already (another job of its file's made it): the item ends as converted, so a job an
            # administrator retried never succeeds with its item failed (R5-02)
            return worker.Done(write=_ended(ws, item, merged, converted=not cancelled and bodied(row)))
        saver = None if save is None else save.created_by
        try:
            original, data = storage.read(conn, config, ws, row.source_artifact_id)
        except storage.StorageUnavailable:
            return worker.Retry(STORAGE_UNAVAILABLE)
        except storage.NotAvailable:
            return worker.Fail(ORIGINAL_UNAVAILABLE)
        except storage.Corrupt:
            return worker.Fail(ORIGINAL_CORRUPT)
    if original.media_type == uploads.DOC:
        return worker.Done(write=_ended(ws, item, merged, [DOC_LEGACY], original))
    entry, parser = ENTRIES.get(original.media_type, (None, ""))
    if entry is None:  # no converter for its kind
        return worker.Fail(pipeline.FILE_UNREADABLE)
    try:
        found = sandbox.run(entry, data, WALL_S)
    except sandbox.Failed as failed:
        if failed.code in UNSUPPORTED:
            return worker.Done(write=_ended(ws, item, merged, [failed.code], original))
        return worker.Retry(failed.code) if failed.code in RETRIED else worker.Fail(failed.code)
    if lost.is_set():
        return worker.Drop("lease lost while the file was converted")
    try:
        made, report, warnings = document(found, row)
    except Invalid as wrong:
        return worker.Fail(wrong.code)
    converted = Converted(made, report, parser, warnings, None if saver is None else UUID(str(saver)))
    return worker.Done(write=_kept(ws, item, resource, original, converted, merged))


def handler(config: AppConfig, engine: Engine | None = None) -> worker.Handler:
    """The worker's handler of convert jobs; its own engine, as the worker's, unless given."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    return worker.Handler(lambda job, lost: run(calls, config, job, lost))
