"""The extract stage (T007 slice 5, ADR-058): a fetched page's original cleaned into its resource's first content
version.

The fetch job queues one extract job (queue) in the write-back that keeps a page's original, and leaves the page's
item processing: the extract job ends it, succeeded whatever comes of the extraction (its link and original are
there), so the receipt follows the save until the page is read (ADR-058 point 2). An attempt:

1. reads the resource: one gone, no longer an article, pointing at another original, or with a content version
   already, is not extracted (one in the trash is: it may be restored), and only the item ends;
2. reads the original (storage.read: its size and hash checked) and hands it to the parsing child's `extract` entry
   (app.content.sandbox; ADR-055 to ADR-057), outside any transaction;
3. makes the document of the child's answer, its source the record's (the URI the final request was for, WARC-Date as
   the time it was captured) with the resource's source kind, and checks it whole (canonical.checked): the child's
   answer is not trusted;
4. ends. The version is written (validated, by the parser), the original its source artifact, and made the resource's
   current one, the resource ready and titled by the page (ADR-059: when its title is still the link the save gave
   it), and the item ends, in the transaction that ends the job: the save's row first (the order a fetch and a cancel
   take), then the resource's, which is checked again under its lock. A child out of time
   (PARSER_TIMEOUT) and a store that cannot be read are tried again; any other failure fails the job with its code,
   and an extraction failed for good leaves the resource failed (when_failed), its link and original kept, and ends
   the item.
"""

import json
import threading
from collections.abc import Mapping
from importlib.metadata import version
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app import jobs, pipeline, storage, worker
from app.config import AppConfig
from app.content import canonical, sandbox
from app.content.canonical import Invalid
from app.db import WORKSPACE_SETTING

EXTRACT = "extract"
EXTRACT_VERSION = 1  # the dedupe key's pipeline version (docs/09 section 3), and the parser's
PARSER_VERSION = f"extract/{EXTRACT_VERSION} bs4/{version('beautifulsoup4')}"
PIPELINE_VERSION = "rules/1"  # cleaning by rules alone: no model's structure operations yet
WALL_S = sandbox.WALL_S
RETRIED = frozenset({"PARSER_TIMEOUT"})
STORAGE_UNAVAILABLE = "storage_unavailable"
ORIGINAL_UNAVAILABLE = "original_unavailable"
ORIGINAL_CORRUPT = "original_corrupt"
OUTPUT = "PARSER_OUTPUT"  # an answer that is not what the entry gives (sandbox.answer's code for it)
ANSWER = frozenset(
    {"url", "captured_at", "encoding", "title", "language", "author", "published_at", "blocks", "report"}
)  # what child._extract answers

RESOURCE = """SELECT type, source_artifact_id, current_version_id, source_kind FROM resources
              WHERE workspace_id = :ws AND id = :id"""
READ = text(RESOURCE)
LOCK_RESOURCE = text(RESOURCE + " FOR UPDATE")
LINK = text("SELECT input_url FROM ingestion_items WHERE workspace_id = :ws AND id = :id")  # as written
# A run again of the same original, parser and pipeline uses the version there (docs/06: the same content reuses it).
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
ADD_SOURCE = text(
    """INSERT INTO version_artifacts(workspace_id, version_id, artifact_id, role)
       VALUES (:ws, :version, :artifact, 'source') ON CONFLICT DO NOTHING"""
)
# docs/06: a version made current in one transaction, the resource's revision one more. Its title becomes the page's
# when it is still the one the save gave it, the link as written (ADR-059).
MAKE_CURRENT = text(
    """UPDATE resources SET current_version_id = :version, processing_state = 'ready', revision = revision + 1,
                            content_language = COALESCE(NULLIF(:language, ''), content_language),
                            title = CASE WHEN title = CAST(:saved AS text) THEN COALESCE(CAST(:title AS text), title)
                                         ELSE title END,
                            updated_at = now()
       WHERE workspace_id = :ws AND id = :id"""
)
FAIL_RESOURCE = text(
    """UPDATE resources SET processing_state = 'failed', updated_at = now()
       WHERE workspace_id = :ws AND id = :id AND current_version_id IS NULL AND processing_state = 'partial'"""
)


def _failed(w: jobs.Writes, ws: UUID, payload: Mapping[str, Any], code: str) -> None:
    """An extraction failed for good (its own failure, its attempts used up, its handler raising each time): the
    resource has no body it can show, so it is failed while it still has no version (docs/09 section 2); its item ends
    succeeded, its link and original there."""
    item, resource = UUID(str(payload["item_id"])), UUID(str(payload["resource_id"]))
    pipeline.lock_save(w, ws, item)
    w.execute(FAIL_RESOURCE, {"ws": ws, "id": resource})
    pipeline.end_fetch(w, ws, item, resource, blocked=False)


jobs.register(
    jobs.JobType(
        EXTRACT, {"resource_id": "uuid", "item_id": "uuid", "artifact_id": "uuid"},
        frozenset({"resource_id", "item_id", "artifact_id"}), when_failed=_failed,
    )
)  # fmt: skip


# The job's dedupe key: stage, item, the original's hash (its input), pipeline version (docs/09 section 3).
# getIngestion works it out from an item's row and its resource's original too, between these two ends.
EXTRACT_KEY_HEAD, EXTRACT_KEY_TAIL = f"{EXTRACT}:", f":{EXTRACT_VERSION}"


def extract_key(item: UUID, sha256: str) -> str:
    return f"{EXTRACT_KEY_HEAD}{item}:{sha256}{EXTRACT_KEY_TAIL}"


def queue(w: jobs.Writes, ws: UUID, ingestion: UUID, item: UUID, resource: UUID, original: storage.Stored) -> None:
    """The extract job of an original just kept, in the write-back that keeps it (docs/16 section 3); the item waits
    for it."""
    jobs.enqueue(
        w, ws, EXTRACT, {"resource_id": str(resource), "item_id": str(item), "artifact_id": str(original.id)},
        dedupe_key=extract_key(item, original.sha256), ingestion_id=ingestion, item_id=item,
    )  # fmt: skip


def wanted(row: Any, artifact: UUID) -> bool:
    """Whether the resource is there, still an article, pointing at this original, with no version yet."""
    return (
        row is not None
        and row.type == "article"
        and row.source_artifact_id == artifact
        and row.current_version_id is None
    )


def _ended(ws: UUID, item: UUID, resource: UUID) -> jobs.WriteBack:
    """The item ended with no version written: succeeded, its link and original there."""
    return lambda w: pipeline.end_fetch(w, ws, item, resource, blocked=False)


def _scope(conn: Connection, ws: UUID) -> None:
    conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})


def document(found: Any, kind: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The child's answer as a document checked whole (canonical.checked), and the cleaning report; Invalid with
    PARSER_OUTPUT for an answer not of the entry's shape, with the check's code for a document that fails it."""
    if (
        not isinstance(found, dict)
        or set(found) != ANSWER
        or not isinstance(found["report"], dict)
        or not isinstance(found["encoding"], str)
    ):
        raise Invalid(OUTPUT)
    source = {"kind": kind, "url": found["url"], "author": found["author"], "published_at": found["published_at"],
              "captured_at": found["captured_at"]}  # fmt: skip
    made = {"schema_version": "1.0", "title": found["title"], "language": found["language"], "source": source,
            "blocks": found["blocks"]}  # fmt: skip
    canonical.checked(made)
    return made, {"encoding": found["encoding"], **found["report"]}


def page_title(made: Mapping[str, Any]) -> str | None:
    """The document's title when the page gave one: not its address, which cleaning puts there for a page with no title
    and no heading (ADR-056; ADR-059 point 1)."""
    title: str = made["title"]
    return None if title == made["source"]["url"] else title


def _kept(
    ws: UUID,
    item: UUID,
    resource: UUID,
    original: storage.Stored,
    made: dict[str, Any],
    report: dict[str, Any],
    saved: str | None,
) -> jobs.WriteBack:
    """The version written and made the resource's current one, when the resource still wants it (wanted); the item
    ends either way. `saved`: the title the save gave the resource (its link's)."""

    def write(w: jobs.Writes) -> None:
        pipeline.lock_save(w, ws, item)
        if wanted(w.execute(LOCK_RESOURCE, {"ws": ws, "id": resource}).one_or_none(), original.id):
            _version(w, ws, resource, original, made, report, saved)
        pipeline.end_fetch(w, ws, item, resource, blocked=False)

    return write


def _version(
    w: jobs.Writes,
    ws: UUID,
    resource: UUID,
    original: storage.Stored,
    made: dict[str, Any],
    report: dict[str, Any],
    saved: str | None,
) -> None:
    """A version of the checked document, the original its source, made the resource's current one (docs/06), the
    resource titled by the page when its title is still `saved` (ADR-059)."""
    params = {"ws": ws, "resource": resource, "artifact": original.id, "source": original.sha256,
              "parser": PARSER_VERSION, "pipeline": PIPELINE_VERSION}  # fmt: skip
    made_id = w.execute(
        ADD_VERSION,
        params | {"ast": json.dumps(made), "hash": canonical.document_hash(made), "report": json.dumps(report)},
    ).scalar_one_or_none()
    current = made_id if made_id is not None else w.execute(SAME_VERSION, params).scalar_one()
    w.execute(ADD_SOURCE, {"ws": ws, "version": current, "artifact": original.id})
    w.execute(
        MAKE_CURRENT,
        {"ws": ws, "id": resource, "version": current, "language": made["language"], "saved": saved,
         "title": page_title(made)},
    )  # fmt: skip


def run(engine: Engine, config: AppConfig, job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    ws = job.workspace_id
    resource, item = UUID(str(job.payload["resource_id"])), UUID(str(job.payload["item_id"]))
    artifact = UUID(str(job.payload["artifact_id"]))
    with engine.begin() as conn:
        _scope(conn, ws)
        row = conn.execute(READ, {"ws": ws, "id": resource}).one_or_none()
        if row is None or not wanted(row, artifact):
            return worker.Done(write=_ended(ws, item, resource))
        written = conn.execute(LINK, {"ws": ws, "id": item}).scalar_one_or_none()
        try:
            original, data = storage.read(conn, config, ws, artifact)
        except storage.StorageUnavailable:
            return worker.Retry(STORAGE_UNAVAILABLE)
        except storage.NotAvailable:
            return worker.Fail(ORIGINAL_UNAVAILABLE)
        except storage.Corrupt:
            return worker.Fail(ORIGINAL_CORRUPT)
    try:
        found = sandbox.run("extract", data, WALL_S)
    except sandbox.Failed as failed:
        return worker.Retry(failed.code) if failed.code in RETRIED else worker.Fail(failed.code)
    if lost.is_set():
        return worker.Drop("lease lost while the page was cleaned")
    try:
        made, report = document(found, row.source_kind)
    except Invalid as wrong:
        return worker.Fail(wrong.code)
    saved = None if written is None else pipeline.title_of({}, "", written)  # the save's title (pipeline._resource)
    return worker.Done(write=_kept(ws, item, resource, original, made, report, saved))


def handler(config: AppConfig, engine: Engine | None = None) -> worker.Handler:
    """The worker's handler of extract jobs; its own engine, as the worker's, unless given."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    return worker.Handler(lambda job, lost: run(calls, config, job, lost))
