"""The extract stage (T007 slice 5, ADR-058): a fetched page's original cleaned into its resource's first content
version; a page a client captured (T005, ADR-084 point 4) cleaned the same way into its article's current one.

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
   current one, the resource ready and titled by the page (ADR-059: when its title is still the link the save gave it),
   and its structure job queued (app.structuring, ADR-062); a page with less body than SHORT_CHARS, saved with no type
   named, is kept as a link instead, no version written (ADR-060). The same content read again (its version there:
   docs/06) queues no structure job: nothing changes while that version, or one made of it step by step (the structure
   job's, the images job's), is current; else the newest of them is made current (NEWEST; ADR-084 point 4, R2-03,
   R3-03), and when that is the version itself, its structure job is queued again after the last it had, when that one
   asked no model (structuring.again, R5-07). The version's source hash is that of what the child read (docs/06). The
   item ends, in the transaction that ends the job: the save's row first (the order a fetch and a cancel take), then
   the original's (held as a conversion holds its file, app.converting.held: one no longer available or no longer these
   bytes since it was read fails the job, ORIGINAL_UNAVAILABLE or ORIGINAL_CORRUPT, nothing written; R2-02), then the
   resource's, which is checked again under its lock. A child out of time (PARSER_TIMEOUT) and a store that cannot be
   read are tried again; any other failure fails the job with its code, and an extraction failed for good leaves the
   resource failed (when_failed), its link and original kept, and ends the item.

A captured page's original is its HTML file (uploads.HTML; a fetched page's is a WARC record), queued by the save that
captured it (app.pipeline.captured). It differs in that: the child's `capture` entry reads it, given the page's
address first (the item's source_url), so the address is in the version's source hash too: the same bytes from another
address are another version (R3-04); the version's source is that address, the time the file was received and the
capturing save's source kind, its parser CAPTURE_PARSER; the title replaced (ADR-059) when it is still the link of the
item that made the article; and one merged into an article that was there (the job marked merged) is read whatever
versions and original the article has, unless a capture of the article accepted later (its save's acceptance: R5-03;
merged in, or the one that made it: C5-01) has been read since (superseded; ADR-084 point 4, R3-02), the new version
its current one and the page its original then (MAKE_CURRENT: a new article's only while it points at its page with no
version, R1-03, or at a page read for a save accepted before its own, C5-01: wanted), is never kept as a link, nor
failed by an extraction failed for good (the article's original, versions and state as they were; its item fails
then, ITEM_FAILED: the page not kept, R5-02), and its item, processing till then, ends duplicate otherwise
(pipeline.end_fetch; ADR-084 point 3, R1-05). Nor is a new article's page kept as a link once a capture was merged
into the article, its job not cancelled (MERGED_IN, R2-01).
"""

import hashlib
import json
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC
from importlib.metadata import version
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app import annotating, converting, jobs, pipeline, storage, structuring, uploads, worker
from app.config import AppConfig
from app.content import canonical, sandbox
from app.content.canonical import Invalid
from app.db import WORKSPACE_SETTING

EXTRACT = "extract"
EXTRACT_VERSION = 1  # the dedupe key's pipeline version (docs/09 section 3), and the parser's
PARSER_VERSION = f"extract/{EXTRACT_VERSION} bs4/{version('beautifulsoup4')}"
PIPELINE_VERSION = "rules/1"  # cleaning by rules alone: no model's structure operations yet
CAPTURE = "capture"  # the child's entry for a captured page (ADR-084 point 4)
CAPTURE_VERSION = 1
CAPTURE_PARSER = f"{CAPTURE}/{CAPTURE_VERSION} bs4/{version('beautifulsoup4')}"
WALL_S = sandbox.WALL_S
RETRIED = frozenset({"PARSER_TIMEOUT"})
STORAGE_UNAVAILABLE = "storage_unavailable"
ORIGINAL_UNAVAILABLE = "original_unavailable"
ORIGINAL_CORRUPT = "original_corrupt"
# A captured page merged into an article in the trash: not read, and no read for the article, so no capture accepted
# before it gives way to it (superseded counts succeeded jobs only); its item ends duplicate all the same (ADR-084
# point 4, extract review R3-03, R6-01).
RESOURCE_DELETED = "resource_deleted"
OUTPUT = "PARSER_OUTPUT"  # an answer that is not what the entry gives (sandbox.answer's code for it)
ANSWER = frozenset(
    {"url", "captured_at", "encoding", "title", "language", "author", "published_at", "description", "blocks", "report"}
)  # what child._extract answers
# resources.page_description's CHECK (ADR-081 point 2); the child's bound too (extract.DESCRIPTION_MAX), not imported
# here: the parser's modules stay in the child
DESCRIPTION_MAX = 1000
# docs/09 2.0: a page with less body than this, in characters, is kept as a link (Readability's charThreshold; ADR-060)
SHORT_CHARS = 500

# The resource (_about's parameters); its title; whether it is deleted (a capture merged into it is read only while
# it is not: ADR-084 point 4, extract review R3-03); when the job's file was received (a captured page's, not yet the
# original of an article it was merged into: ADR-084 point 3, R3-02); the links its items were written with (a
# captured page's: ADR-084 point 4, the title to replace while it is still one of them, ADR-059: the article was made
# by one, not always the item accepted first, extract review R1-07); whether a capture of the article accepted after
# this job's (merged in, or the one that made it: C5-01; its item has its file, a fetched page's none) has read it
# since (superseded; the saves' created_at and id, fixed when createIngestion answered 202, not the jobs' own
# order, which a first job tried again turns round, R5-03); and, for a capture's job, whether the original is a file
# read for the article for a save accepted before this one's (earlier: its first job late, merged into the article
# this one made and read first, C5-01). Either other capture's job (`l`, its item `li`) counts once it read its page
# for the resource: it succeeded, and the resource has a version from its file at its address (the one it wrote, or the
# same content it found there: ADR-084 point 4); one that ended writing nothing (the article edited meanwhile, say)
# does not (extract review R1-02).
RESOURCE = """SELECT r.type, r.title, r.source_artifact_id, r.current_version_id, r.source_kind,
                      r.deleted_at IS NOT NULL OR r.library_state = 'deleted' AS deleted, a.created_at AS received,
                      (SELECT array_agg(i.input_url ORDER BY i.created_at, i.ordinal, i.id) FROM ingestion_items i
                       WHERE i.workspace_id = r.workspace_id AND i.resource_id = r.id AND i.input_url IS NOT NULL
                      ) AS links,
                      EXISTS (SELECT 1 FROM jobs l
                              JOIN ingestion_items li ON li.workspace_id = l.workspace_id AND li.id = l.item_id
                              JOIN ingestions lg ON lg.workspace_id = l.workspace_id AND lg.id = l.ingestion_id
                              JOIN jobs j ON j.workspace_id = l.workspace_id AND j.id = :job
                              JOIN ingestions jg ON jg.workspace_id = j.workspace_id AND jg.id = j.ingestion_id
                              WHERE l.workspace_id = r.workspace_id AND l.type = :type AND l.state = 'succeeded'
                                AND EXISTS (SELECT 1 FROM content_versions v
                                            WHERE v.workspace_id = r.workspace_id AND v.resource_id = r.id
                                              AND v.raw_artifact_id::text = l.payload ->> 'artifact_id'
                                              AND v.canonical_ast #>> '{source,url}' = li.input_url)
                                AND l.payload ->> 'resource_id' = r.id::text AND li.asset_id IS NOT NULL
                                AND (lg.created_at, lg.id) > (jg.created_at, jg.id)) AS superseded,
                      EXISTS (SELECT 1 FROM jobs l
                              JOIN ingestion_items li ON li.workspace_id = l.workspace_id AND li.id = l.item_id
                              JOIN ingestions lg ON lg.workspace_id = l.workspace_id AND lg.id = l.ingestion_id
                              JOIN jobs j ON j.workspace_id = l.workspace_id AND j.id = :job
                              JOIN ingestion_items ji ON ji.workspace_id = j.workspace_id AND ji.id = j.item_id
                              JOIN ingestions jg ON jg.workspace_id = j.workspace_id AND jg.id = j.ingestion_id
                              WHERE l.workspace_id = r.workspace_id AND l.type = :type AND ji.asset_id IS NOT NULL
                                AND l.payload ->> 'resource_id' = r.id::text
                                AND l.payload ->> 'artifact_id' = r.source_artifact_id::text
                                AND l.state = 'succeeded'
                                AND EXISTS (SELECT 1 FROM content_versions v
                                            WHERE v.workspace_id = r.workspace_id AND v.resource_id = r.id
                                              AND v.raw_artifact_id::text = l.payload ->> 'artifact_id'
                                              AND v.canonical_ast #>> '{source,url}' = li.input_url)
                                AND (lg.created_at, lg.id) < (jg.created_at, jg.id)) AS earlier
               FROM resources r LEFT JOIN artifacts a ON a.workspace_id = r.workspace_id AND a.id = :artifact
               WHERE r.workspace_id = :ws AND r.id = :id"""
READ = text(RESOURCE)
# The resource's row locked, and nothing read: what it reads is read by a statement of its own after this one (READ),
# which sees what was committed before the lock came (a later capture's job ended with the write-back it waited for); a
# statement that locks and reads at once reads the other jobs as they were when it began.
LOCK_RESOURCE = text("SELECT 1 FROM resources WHERE workspace_id = :ws AND id = :id FOR UPDATE")
# The item's link as written (a capture's: its source_url), the type its save named (hints.type_hint), if any, who
# saved it, and the save's source kind (a captured page's version's, ADR-084 point 4).
ITEM = text(
    """SELECT i.input_url, g.raw_payload #>> '{hints,type_hint}' AS named, g.created_by AS saver,
              g.raw_payload ->> 'source_kind' AS kind
       FROM ingestion_items i JOIN ingestions g ON g.workspace_id = i.workspace_id AND g.id = i.ingestion_id
       WHERE i.workspace_id = :ws AND i.id = :id"""
)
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
# The same content read again (ADR-084 point 4, R2-03, R3-03): its version and those made of it step by step (the
# structure job's, app.structuring; the images job's, app.imaging: each one's source the content of the one before, the
# same parser, its pipeline that one's and a step more): those nothing was made of first, the newest of them first.
# Not by when they were written alone: a version's created_at is when its transaction began, and an images job's
# write-back begun before the structure job's, waiting for the resource while that one committed, makes its version
# of that one's, the older of the two (extract review R3-02).
NEWEST = text(
    """WITH RECURSIVE ours AS (
           SELECT id, content_hash, source_hash, pipeline_version, created_at FROM content_versions
           WHERE workspace_id = :ws AND resource_id = :resource AND id = :version
         UNION
           SELECT v.id, v.content_hash, v.source_hash, v.pipeline_version, v.created_at
           FROM content_versions v
           JOIN ours o ON v.source_hash = o.content_hash AND starts_with(v.pipeline_version, o.pipeline_version || ' ')
           WHERE v.workspace_id = :ws AND v.resource_id = :resource AND v.parser_version = :parser
       )
       SELECT o.id FROM ours o
       ORDER BY EXISTS (SELECT 1 FROM ours m WHERE m.source_hash = o.content_hash
                                                 AND starts_with(m.pipeline_version, o.pipeline_version || ' ')),
                o.created_at DESC, o.id DESC"""
)
# A capture merged into the resource, its extract job not cancelled (ADR-084 point 4, R2-01).
MERGED_IN = text(
    """SELECT EXISTS (SELECT 1 FROM jobs WHERE workspace_id = :ws AND type = :type AND state <> 'cancelled'
                      AND payload ->> 'resource_id' = :resource AND payload ->> 'merged' = :merged)"""
)
ADD_SOURCE = text(
    """INSERT INTO version_artifacts(workspace_id, version_id, artifact_id, role)
       VALUES (:ws, :version, :artifact, 'source') ON CONFLICT DO NOTHING"""
)
# What reading the page gives the resource either way: ready, its revision one more (docs/06), the page's language, and
# the page's title when its title is still the one the save gave it, the link as written (ADR-059).
READ_PAGE = """processing_state = 'ready', revision = revision + 1,
               content_language = COALESCE(NULLIF(:language, ''), content_language),
               title = CASE WHEN title = CAST(:saved AS text) THEN COALESCE(CAST(:title AS text), title) ELSE title END,
               updated_at = now()"""
# docs/06: a version made current in one transaction, the file it was read from the resource's original (a captured
# page merged into an article becomes its original only so: ADR-084 point 3, R3-02).
MAKE_CURRENT = text(
    f"""UPDATE resources SET current_version_id = :version, source_artifact_id = :artifact, {READ_PAGE}
        WHERE workspace_id = :ws AND id = :id"""  # noqa: S608  # only the constant above is put in
)
# The resource's current version is a captured page's content: made from its file at its address (that version, or
# one made of it step by step), whoever wrote it (ADR-084 point 4: the same content current; extract review R1-04).
SAME_CURRENT = text(
    """SELECT EXISTS (SELECT 1 FROM resources r
                      JOIN content_versions v ON v.workspace_id = r.workspace_id AND v.id = r.current_version_id
                      JOIN ingestion_items i ON i.workspace_id = r.workspace_id AND i.id = :item
                      WHERE r.workspace_id = :ws AND r.id = :id AND v.raw_artifact_id = :artifact
                        AND v.canonical_ast #>> '{source,url}' = i.input_url)"""
)
# A captured page's item failed for good (its page merged in, not kept: _failed), its page written since by its job
# run again (an administrator's retry): duplicate, as it ends when written (R5-02). Its save is one item, so it ended
# failed with it and was cancelled by no one since (cancelIngestion refuses a save ended).
RECOVERED = text(
    """UPDATE ingestion_items SET state = 'duplicate', error_code = NULL
       WHERE workspace_id = :ws AND id = :item AND state = 'failed' AND error_code = :failed RETURNING ingestion_id"""
)
# A page with too little body: a link, no version (docs/09 2.0, ADR-060).
AS_LINK = text(
    f"""UPDATE resources SET type = 'website', subtype = 'bookmark', page_description = :description, {READ_PAGE}
        WHERE workspace_id = :ws AND id = :id"""  # noqa: S608  # only the constant above is put in
)
FAIL_RESOURCE = text(
    """UPDATE resources SET processing_state = 'failed', updated_at = now()
       WHERE workspace_id = :ws AND id = :id AND current_version_id IS NULL AND processing_state = 'partial'"""
)


def _failed(w: jobs.Writes, ws: UUID, payload: Mapping[str, Any], code: str) -> None:
    """An extraction failed for good (its own failure, its attempts used up, its handler raising each time): the
    resource has no body it can show, so it is failed while it still has no version (docs/09 section 2); its item ends
    succeeded, its link and original there. An article a captured page was merged into keeps its versions, state and
    original (ADR-084 point 4, R3-02), and the page, not kept, fails its item (ITEM_FAILED, as a file's lost original
    does: pipeline.fail_file; R5-02); one not read as the article is in the trash (RESOURCE_DELETED) ends its item
    duplicate, as a merged one writing nothing does (R3-03, R6-01), and that job, tried again by an administrator and
    failed for good for another cause, fails its item, ended duplicate, all the same (R7-02)."""
    item, resource = UUID(str(payload["item_id"])), UUID(str(payload["resource_id"]))
    pipeline.lock_save(w, ws, item)
    if payload.get("merged") == pipeline.MERGED:
        if code == RESOURCE_DELETED:
            pipeline.end_fetch(w, ws, item, resource, blocked=False, merged=True)
        else:
            pipeline.fail_file(w, ws, item, ended=True)
        return
    w.execute(FAIL_RESOURCE, {"ws": ws, "id": resource})
    pipeline.end_fetch(w, ws, item, resource, blocked=False)


jobs.register(
    jobs.JobType(
        EXTRACT,
        {"resource_id": "uuid", "item_id": "uuid", "artifact_id": "uuid", "merged": frozenset({pipeline.MERGED})},
        frozenset({"resource_id", "item_id", "artifact_id"}), when_failed=_failed,
    )
)  # fmt: skip


# The job's dedupe key: stage, item, the original's hash (its input), pipeline version (docs/09 section 3).
# getIngestion works it out from an item's row and its resource's original too, between these two ends.
EXTRACT_KEY_HEAD, EXTRACT_KEY_TAIL = f"{EXTRACT}:", f":{EXTRACT_VERSION}"


def extract_key(item: UUID, sha256: str) -> str:
    return f"{EXTRACT_KEY_HEAD}{item}:{sha256}{EXTRACT_KEY_TAIL}"


def queue(
    w: jobs.Writes,
    ws: UUID,
    ingestion: UUID,
    item: UUID,
    resource: UUID,
    artifact: UUID,
    sha256: str,
    merged: bool = False,
) -> None:
    """The extract job of an original just kept (a fetched page's, or a captured page's: ADR-084), in the write-back
    that keeps it (docs/16 section 3); the item waits for it, which ends it (duplicate, marked merged: a captured
    page merged into an article that was there, R1-05)."""
    payload = {"resource_id": str(resource), "item_id": str(item), "artifact_id": str(artifact)}
    jobs.enqueue(
        w, ws, EXTRACT, payload | ({"merged": pipeline.MERGED} if merged else {}),
        dedupe_key=extract_key(item, sha256), ingestion_id=ingestion, item_id=item,
    )  # fmt: skip


def _about(ws: UUID, resource: UUID, artifact: UUID, job: UUID) -> dict[str, Any]:
    """RESOURCE's parameters: the job's resource, file and own id."""
    return {"ws": ws, "id": resource, "artifact": artifact, "job": job, "type": EXTRACT}


def wanted(row: Any, artifact: UUID, merged: bool) -> bool:
    """Whether the resource is there, still an article, and wants this original read: a fetched page's, or a new
    article's captured page, while the resource points at it with no version yet; a captured page merged into an
    article (the job marked merged) whatever versions and original it has, while the article is not deleted (ADR-084
    point 4, extract review R3-03: a fetched page's original is read in the trash too, ADR-058); a new article's
    captured page also when the original is a page read for a save accepted before its own (earlier: C5-01). A
    capture never once a capture of the article accepted later has been read (superseded; ADR-084 point 4, R3-02,
    R5-03, C5-01). The same bytes are one file (ADR-058), so a new article's capture whose job comes after a merged
    one's that wrote finds this original too: it writes nothing then (R1-03)."""
    if row is None or row.type != "article":
        return False
    if merged:
        return not row.deleted and not row.superseded
    own = row.source_artifact_id == artifact and row.current_version_id is None
    return own or (row.earlier and not row.superseded)


def _ended(ws: UUID, item: UUID, resource: UUID, merged: bool, artifact: UUID) -> jobs.WriteBack:
    """The item ended with no version written: succeeded (duplicate, merged), its link and original there. A captured
    page merged in whose item failed for good before, its job run again, recovers when its content is current (_same):
    a capture accepted later wrote the same page (ADR-084 point 4, extract review R1-04). The save's row first, then
    the resource's, as _kept takes them."""

    def write(w: jobs.Writes) -> None:
        pipeline.lock_save(w, ws, item)
        same = merged and _same(w, ws, resource, item, artifact)
        pipeline.end_fetch(w, ws, item, resource, blocked=False, merged=merged)
        if same:
            _recovered(w, ws, item)

    return write


def _same(w: jobs.Writes, ws: UUID, resource: UUID, item: UUID, artifact: UUID) -> bool:
    """Whether the resource's current version is this captured page's content (SAME_CURRENT), under its lock."""
    w.execute(LOCK_RESOURCE, {"ws": ws, "id": resource})
    return bool(w.execute(SAME_CURRENT, {"ws": ws, "id": resource, "item": item, "artifact": artifact}).scalar_one())


def _scope(conn: Connection, ws: UUID) -> None:
    conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})


def described(value: Any) -> bool:
    """Whether the child's description is one resources.page_description holds: none, or 1 to 1000 characters with no
    U+0000 (ADR-081 point 2)."""
    return value is None or (isinstance(value, str) and 0 < len(value) <= DESCRIPTION_MAX and "\x00" not in value)


def document(found: Any, kind: str, page: Mapping[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """The child's answer as a document checked whole (canonical.checked), and the cleaning report; Invalid with
    PARSER_OUTPUT for an answer not of the entry's shape, with the check's code for a document that fails it. `page`:
    the source's url and captured_at in place of the child's (a captured page's are the server's, ADR-084 point 4)."""
    if (
        not isinstance(found, dict)
        or set(found) != ANSWER
        or not isinstance(found["report"], dict)
        or not isinstance(found["encoding"], str)
        or not described(found["description"])
    ):
        raise Invalid(OUTPUT)
    source = {"kind": kind, "url": found["url"], "author": found["author"], "published_at": found["published_at"],
              "captured_at": found["captured_at"], **(page or {})}  # fmt: skip
    made = {"schema_version": "1.0", "title": found["title"], "language": found["language"], "source": source,
            "blocks": found["blocks"]}  # fmt: skip
    canonical.checked(made)
    return made, {"encoding": found["encoding"], **found["report"]}


def body_length(made: Mapping[str, Any]) -> int:
    """The characters of a checked document's body: every block's text, nested ones too (a container's own is empty);
    ADR-060 point 1."""
    return sum(len(block["text"]) for block in canonical.walk(made["blocks"]))


@dataclass(frozen=True)
class Cleaned:
    """What an attempt made of the original: the checked document and the cleaning report; the titles the saves gave
    the resource (their links', ADR-059); whether the page is kept as a link (ADR-060), and then its own description
    (ADR-081)."""

    made: dict[str, Any]
    report: dict[str, Any]
    saved: tuple[str, ...]  # the titles its saves gave the resource: each of its items' links (R1-07)
    as_link: bool
    source: str  # the version's source hash: what the child read, a captured page's address first (R3-04)
    description: str | None = None
    saver: UUID | None = None  # who saved the page: the structure job's calls are theirs (ADR-062)
    parser: str = PARSER_VERSION  # the version's parser: a captured page's CAPTURE_PARSER


def page_title(made: Mapping[str, Any]) -> str | None:
    """The document's title when the page gave one: not its address, which cleaning puts there for a page with no title
    and no heading (ADR-056; ADR-059 point 1)."""
    title: str = made["title"]
    return None if title == made["source"]["url"] else title


def _kept(
    ws: UUID, item: UUID, resource: UUID, original: storage.Stored, cleaned: Cleaned, merged: bool, job: UUID
) -> jobs.WriteBack:
    """The version written and made the resource's current one, or the resource kept as a link (not once a capture
    was merged into it: MERGED_IN, R2-01), when its original is still the one read (converting.held: else the job fails
    for it, R2-02) and it still wants its body (wanted); the item ends either way (duplicate, merged: one failed for
    good before, its job run again, ends so too once its page is written, R5-02, or its content is current: _same,
    extract review R1-04). The page's title replaces the resource's while that is one its saves gave it (R1-07)."""

    def write(w: jobs.Writes) -> None:
        pipeline.lock_save(w, ws, item)
        converting.held(w, ws, original)  # quarantined, deleted or changed since it was read: nothing from it
        w.execute(LOCK_RESOURCE, {"ws": ws, "id": resource})
        row = w.execute(READ, _about(ws, resource, original.id, job)).one_or_none()
        written = row is not None and wanted(row, original.id, merged)
        if merged and not written and row is not None and row.deleted:
            raise jobs.Refused(RESOURCE_DELETED)  # moved to the trash while the page was read
        if written and row is not None:
            saved = row.title if row.title in cleaned.saved else None
            page = {"ws": ws, "id": resource, "language": cleaned.made["language"], "saved": saved,
                    "title": page_title(cleaned.made)}  # fmt: skip
            joined = {"ws": ws, "type": EXTRACT, "resource": str(resource), "merged": pipeline.MERGED}
            if cleaned.as_link and not w.execute(MERGED_IN, joined).scalar_one():
                w.execute(AS_LINK, page | {"description": cleaned.description})
            else:
                _version(w, ws, resource, original, cleaned, page, row)
        # the same content current (SAME_CURRENT), under the resource's lock already
        current = {"ws": ws, "id": resource, "item": item, "artifact": original.id}
        same = merged and not written and bool(w.execute(SAME_CURRENT, current).scalar_one())
        pipeline.end_fetch(w, ws, item, resource, blocked=False, merged=merged)
        if merged and (written or same):
            _recovered(w, ws, item)

    return write


def _recovered(w: jobs.Writes, ws: UUID, item: UUID) -> None:
    """A captured page's item failed for good before (_failed), its page written now: duplicate (RECOVERED), its
    save worked out again (pipeline.settle), as a file's item converted by its job run again is (pipeline.end_file)."""
    recovered = w.execute(RECOVERED, {"ws": ws, "item": item, "failed": pipeline.ITEM_FAILED}).one_or_none()
    if recovered is not None:
        w.execute(pipeline.REOPEN_SAVE, {"ws": ws, "id": recovered.ingestion_id})
        pipeline.settle(w, ws, recovered.ingestion_id)


def _version(
    w: jobs.Writes,
    ws: UUID,
    resource: UUID,
    original: storage.Stored,
    cleaned: Cleaned,
    page: dict[str, Any],
    row: Any,
) -> None:
    """A version of the checked document, the original its source, made the resource's current one and the original
    the resource's (docs/06; MAKE_CURRENT), with what the page gives the resource (`page`: READ_PAGE's), and its
    structure job queued (ADR-062). The same content read again, its version there: while it, or one made of it step by
    step, is the resource's current version (`row`), nothing changes (its file the original already: a
    version made current again makes its own file the original, api.versions, R5-04); else the newest of them is made
    current (NEWEST; ADR-084 point 4, R2-03, R3-03), and when that is the version itself, its structure job is queued
    again if the last it had asked no model (structuring.again, R5-07)."""
    made, report = cleaned.made, cleaned.report
    params = {"ws": ws, "resource": resource, "artifact": original.id, "source": cleaned.source,
              "parser": cleaned.parser, "pipeline": PIPELINE_VERSION}  # fmt: skip
    made_id = w.execute(
        ADD_VERSION,
        params | {"ast": json.dumps(made), "hash": canonical.document_hash(made), "report": json.dumps(report)},
    ).scalar_one_or_none()
    if made_id is None:
        there = w.execute(SAME_VERSION, params).scalar_one()
        found = {"ws": ws, "resource": resource, "version": there, "parser": cleaned.parser}
        ours = w.execute(NEWEST, found).scalars().all()
        if row.current_version_id not in ours:
            w.execute(MAKE_CURRENT, page | {"version": ours[0], "artifact": original.id})
            annotating.relocate(w, ws, resource, ours[0])
            if ours[0] == there and cleaned.saver is not None:  # nothing made of it yet: its next stage (R5-07)
                structuring.again(w, ws, resource, there, cleaned.saver)
        return
    w.execute(ADD_SOURCE, {"ws": ws, "version": made_id, "artifact": original.id})
    w.execute(MAKE_CURRENT, page | {"version": made_id, "artifact": original.id})
    annotating.relocate(w, ws, resource, made_id)  # the resource's annotations follow it (ADR-078)
    if cleaned.saver is not None:
        structuring.queue(w, ws, resource, made_id, cleaned.saver)  # the next stage (ADR-062)


def run(engine: Engine, config: AppConfig, job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    ws = job.workspace_id
    resource, item = UUID(str(job.payload["resource_id"])), UUID(str(job.payload["item_id"]))
    artifact = UUID(str(job.payload["artifact_id"]))
    merged = job.payload.get("merged") == pipeline.MERGED  # a captured page merged into an article (ADR-084 point 3)
    with engine.begin() as conn:
        _scope(conn, ws)
        row = conn.execute(READ, _about(ws, resource, artifact, job.id)).one_or_none()
        if row is None or not wanted(row, artifact, merged):
            if merged and row is not None and row.deleted:
                return worker.Fail(RESOURCE_DELETED)
            return worker.Done(write=_ended(ws, item, resource, merged, artifact))
        asked = conn.execute(ITEM, {"ws": ws, "id": item}).one_or_none()
        try:
            original, data = storage.read(conn, config, ws, artifact)
        except storage.StorageUnavailable:
            return worker.Retry(STORAGE_UNAVAILABLE)
        except storage.NotAvailable:
            return worker.Fail(ORIGINAL_UNAVAILABLE)
        except storage.Corrupt:
            return worker.Fail(ORIGINAL_CORRUPT)
    written, named, saver, kind = (
        (asked.input_url, asked.named, asked.saver, asked.kind) if asked is not None else (None, None, None, None)
    )
    captured = original.media_type == uploads.HTML
    # what the child reads, its hash the version's source hash (docs/06): a captured page's address first, source_url,
    # an absolute URI (RFC 3986: ASCII, no line break; an item with none, an empty line, which the child refuses); a
    # fetched page's record as it is, its hash the original's (ADR-058)
    entry = (written or "").encode("ascii") + b"\n" + data if captured else data
    try:
        found = sandbox.run(CAPTURE if captured else "extract", entry, WALL_S)
    except sandbox.Failed as failed:
        return worker.Retry(failed.code) if failed.code in RETRIED else worker.Fail(failed.code)
    if lost.is_set():
        return worker.Drop("lease lost while the page was cleaned")
    try:
        if captured:  # from the item's source_url, when its file was received, by the capturing save (ADR-084)
            # to the microsecond, as a document's (app.converting): two files differ in it, so two pages whose
            # cleaning gives the same text are two contents, sharing nothing made of either (extract review R1-03)
            page = {"url": written, "captured_at": row.received.astimezone(UTC).isoformat()}
            made, report = document(found, kind or row.source_kind, page)
        else:
            made, report = document(found, row.source_kind)
    except Invalid as wrong:
        return worker.Fail(wrong.code)
    # the titles the saves gave the resource (pipeline._resource): this item's link, or for a captured page, any of
    # the links of the items of the article it may have been merged into (whichever made it: R1-07)
    links = (row.links or []) if captured else ([] if written is None else [written])
    saved = tuple(pipeline.title_of({}, "", link) for link in links)
    # /网页 is kept as an article (ADR-060 point 3); so is an article a captured page was merged into, this one or
    # another whose job is not cancelled (_kept: MERGED_IN, ADR-084 point 4, R2-01)
    as_link = body_length(made) < SHORT_CHARS and named != "article"
    cleaned = Cleaned(
        made, report, saved, as_link, hashlib.sha256(entry).hexdigest(), found["description"],
        None if saver is None else UUID(str(saver)), CAPTURE_PARSER if captured else PARSER_VERSION,
    )  # fmt: skip
    return worker.Done(write=_kept(ws, item, resource, original, cleaned, merged, job.id))


def handler(config: AppConfig, engine: Engine | None = None) -> worker.Handler:
    """The worker's handler of extract jobs; its own engine, as the worker's, unless given."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    return worker.Handler(lambda job, lost: run(calls, config, job, lost))
