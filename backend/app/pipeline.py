"""What the worker does with a saved input (docs/09, docs/02 section 2): in M1, the first job of an ingestion turns each
of its items into a resource, one per link in a workspace (T011: a link already saved gets the save, which makes no
resource of its own). The later stages (fetching, cleaning, metadata, tags from the text) belong to the tasks that add
them, each a stage of its own after this one (T002, T004, T006, T007, T009, T060).

An item with a link becomes a resource of the link's kind (classify_url; a type the request names first):
- a code repository: project;
- a video page: website, subtype video (D09: the link, title and summary only);
- a site's root: website, subtype bookmark;
- anything else: article, to be fetched by T006 and T007; until then it is the link.
A website made from a link has its page's title and description read by a metadata job (METADATA, app.metadata runs
it; ADR-081 point 1), queued with it; the job makes it ready, whatever comes of the read.
Its title is the link until a later stage reads the real one (docs/31 section 5: "the link first, then the title");
its note is the text written around the links and its #tags (app.intent, ADR-044), with hints.note after it. Its
processing state is partial: the link is saved, what the later stages make of it is not yet there.

An item without a link is the text itself: a note, subtype snippet (docs/02 section 2.2); its title is its first line
(at most TITLE_MAX characters), and its text, #tags and all, is the raw input the search reads (T037); its note is
hints.note alone. It is ready.

An item with a file (an upload, T033, ADR-083 point 2) is a document. Its identity is the file (its artifact): a
document of the workspace's with that file as its source, wherever it is (the trash, the archive), gets the save, as a
link already saved does; else a new document, titled by the file's name less its extension, its source the file
(available since the save was taken, app.api.ingestions), is processing, its convert job (CONVERT) queued with it. Its
note is that of a link's item. The file's row is held while its document is looked for and made, so two saves of one
file make one document.

Every item the save makes gets the user tags its text's #tags and hints.tags name (ADR-044).

Generated content (T015, ADR-039) is one item without a link: an article titled by its own title, source kind
ai_generated, its note the request's hints.note, partial until its markdown job (app.markdowning, ADR-066), queued
with it, makes its body version from the Markdown the ingestion keeps. It has no identity: each save is a resource of
its own. It gets a derived_from relation to each resource it cites that is still there, and, citing any, an explicit
disabled AI policy.

Every resource keeps the raw input it came from (resource_sources.raw_input) and the request's AI policy (applied the
first time any model could read it, docs/12 section 3), and goes into Later when options.read_later asks. Its item
then succeeds; the ingestion completes once every item has.
"""

import hashlib
import json
import logging
import re
import threading
import unicodedata
import uuid
from collections.abc import Callable, Mapping, Sequence
from html.entities import html5
from typing import Any
from urllib.parse import unquote, urlsplit, urlunsplit
from uuid import UUID

from sqlalchemy import Connection, text
from sqlalchemy.exc import DataError, IntegrityError

from app import intent, jobs, links, markdowning, uploads, worker
from app.ai import policy
from app.detect import LIMITS, detect_secret, names_a_key

log = logging.getLogger(__name__)
INGEST = "ingest"
ITEM_FAILED = "ITEM_FAILED"  # an item the first job could not make (its error code)


def _failed(w: jobs.Writes, ws: UUID, payload: Mapping[str, Any], code: str) -> None:
    """The first job failed for good (its retries spent, its last lease lost): the ingestion and its unfinished items
    say so, with the job's error code, so the receipt stays true after the job is cleaned away (R2-02). A retry the
    job failed again after, before it ran (its run and its end are one transaction), finds them failed still: they
    take this failure's code (R5-03). A retry (an administrator's, or the user's retryJob) puts them back to processing
    when the worker takes the job again (_make)."""
    ingestion = UUID(str(payload["ingestion_id"]))
    # the ingestion's row first, then its items: the order the job itself takes them in (_make; closing check F2)
    w.execute(
        text("SELECT 1 FROM ingestions WHERE workspace_id = :ws AND id = :id FOR UPDATE"), {"ws": ws, "id": ingestion}
    )
    w.execute(
        text(
            """UPDATE ingestion_items SET state = 'failed', error_code = :code
               WHERE workspace_id = :ws AND ingestion_id = :id
                 AND (state IN ('queued', 'processing') OR (state = 'failed' AND resource_id IS NULL))"""
        ),
        {"ws": ws, "id": ingestion, "code": code},
    )
    w.execute(
        text(
            """UPDATE ingestions SET state = 'failed', updated_at = now()
               WHERE workspace_id = :ws AND id = :id AND state IN ('accepted', 'processing')"""
        ),
        {"ws": ws, "id": ingestion},
    )


jobs.register(jobs.JobType(INGEST, {"ingestion_id": "uuid"}, frozenset({"ingestion_id"}), when_failed=_failed))
# The next stage of a save with text (ADR-044 point 3): a model's suggested tags (app.ai.suggest runs it). Queued only
# when every item was made or merged and its text is a short input in which detect_secret finds no signal and no link
# carries a credential (`_askable`).
INTENT = "intent"
INTENT_TRIES = 2  # asked once more when a reply does not conform (docs/12 section 6)
INVALID_OUTPUT = "invalid_output"
# this job's replies recorded as not passing (ai_runs.result.output_valid, app.ai.suggest), its earlier attempts' too
INTENT_DROPPED = text(
    """SELECT count(*) FROM ai_runs
       WHERE workspace_id = :ws AND job_id = :job AND purpose = :purpose AND result->>'output_valid' = 'false'"""
)


def _intent_ends(w: jobs.Writes, ws: UUID, job: UUID, _payload: Mapping[str, Any]) -> jobs.Verdict | None:
    """An intent job whose replies were dropped as often as it may ask failed for them, however its last lease ended:
    the reaper ends it invalid_output, not lease_expired (the job's failure is written in a transaction after the
    record of its last reply)."""
    dropped = w.execute(INTENT_DROPPED, {"ws": ws, "job": job, "purpose": INTENT}).scalar_one()
    return jobs.Verdict("failed", INVALID_OUTPUT) if dropped >= INTENT_TRIES else None


def _intent_ended(
    w: jobs.Writes, ws: UUID, job: UUID, _payload: Mapping[str, Any], end: str
) -> jobs.AfterCommit | None:
    """An intent job that failed for good with invalid_output, the worker's or the reaper's end alike, says so in a
    warning with nothing of its content, its id alone (docs/12 section 6), once that end is committed: an end rolled
    back (a write-back's last check failing) logs nothing, and the end that follows logs the one (R4-02)."""
    if end != "failed":
        return None
    code = w.execute(text("SELECT error_code FROM jobs WHERE workspace_id = :ws AND id = :job"), {"ws": ws, "job": job})
    if code.scalar_one() != INVALID_OUTPUT:
        return None
    return lambda: log.warning("intent reply discarded: not the contract's twice (job %s)", job)


jobs.register(
    jobs.JobType(
        INTENT, {"ingestion_id": "uuid", "requested_by": "uuid"}, frozenset({"ingestion_id", "requested_by"}),
        ends=_intent_ends, ended=_intent_ended,
    )
)  # fmt: skip
# The stage after a link's article is made (ADR-050): its page fetched and kept as its original (app.fetching runs it).
# The item stays processing until the fetch job ends it.
FETCH = "fetch"
FETCH_VERSION = 1  # the dedupe key's pipeline version (docs/09 section 3)
FETCH_BLOCKED = "FETCH_BLOCKED"  # the item's error code when the page could not be had (docs/09 section 6)
# A website's page read for its title and description, not kept (ADR-081 point 1; app.metadata runs it). The save's
# receipt does not wait for it: the item is done when the resource is made.
METADATA = "metadata"
# What the metadata job gives a website when it reads nothing (not HTML, a video, a fetch or a read that failed for
# good): ready, its revision one more, its title still the link and no description (ADR-081 point 1).
READY = text(
    """UPDATE resources SET processing_state = 'ready', revision = revision + 1, updated_at = now()
       WHERE workspace_id = :ws AND id = :id AND type = 'website'"""
)
# The ingestion's state from its items (ADR-050 point 1): processing while any has work left; then completed when every
# one was made or merged, failed when every one failed, and partial otherwise (needs_action among them). A cancelled
# ingestion keeps its state: what ended it is the cancel's.
SETTLE = text(
    """UPDATE ingestions g SET updated_at = now(),
              state = CASE WHEN EXISTS (SELECT 1 FROM ingestion_items i WHERE i.workspace_id = g.workspace_id
                                        AND i.ingestion_id = g.id AND i.state IN ('queued', 'processing'))
                           THEN 'processing'
                           WHEN NOT EXISTS (SELECT 1 FROM ingestion_items i WHERE i.workspace_id = g.workspace_id
                                            AND i.ingestion_id = g.id AND i.state NOT IN ('succeeded', 'duplicate'))
                           THEN 'completed'
                           WHEN NOT EXISTS (SELECT 1 FROM ingestion_items i WHERE i.workspace_id = g.workspace_id
                                            AND i.ingestion_id = g.id AND i.state <> 'failed')
                           THEN 'failed'
                           ELSE 'partial' END
       WHERE g.workspace_id = :ws AND g.id = :id AND g.state IN ('accepted', 'processing')"""
)


# The state of a save shown from its items' (getIngestion, cancelIngestion), the rule SETTLE writes.
def state_of(items: Sequence[str]) -> str:
    if any(state in ("queued", "processing") for state in items):
        return "processing"
    if all(state in ("succeeded", "duplicate") for state in items):
        return "completed"
    return "failed" if all(state == "failed" for state in items) else "partial"


# A fetch's item ended: by the fetch job (succeeded, or needs_action with FETCH_BLOCKED) or its failure for good; only
# an item still processing (a cancel ended it first otherwise). Gives its ingestion when it was.
END_FETCH = text(
    """UPDATE ingestion_items SET state = :state, error_code = :code
       WHERE workspace_id = :ws AND id = :item AND state = 'processing' RETURNING ingestion_id"""
)
BLOCK_RESOURCE = text(
    """UPDATE resources SET processing_state = 'needs_action', updated_at = now()
       WHERE workspace_id = :ws AND id = :id AND processing_state IN ('queued', 'processing', 'partial')"""
)
# A fetch job an administrator queued again after it failed for good (admin_job_action) takes its item back, while
# its save is not cancelled: the item processing, its resource back from needs_action, the save processing again.
REOPEN_ITEM = text(
    """UPDATE ingestion_items i SET state = 'processing', error_code = NULL
       WHERE i.workspace_id = :ws AND i.id = :item AND i.state = 'needs_action' AND i.error_code = :blocked
         AND EXISTS (SELECT 1 FROM ingestions g WHERE g.workspace_id = i.workspace_id AND g.id = i.ingestion_id
                     AND g.state <> 'cancelled')
       RETURNING i.ingestion_id"""
)
UNBLOCK_RESOURCE = text(
    """UPDATE resources SET processing_state = 'partial', updated_at = now()
       WHERE workspace_id = :ws AND id = :id AND processing_state = 'needs_action'"""
)
REOPEN_SAVE = text(
    """UPDATE ingestions SET state = 'processing', updated_at = now()
       WHERE workspace_id = :ws AND id = :id AND state IN ('partial', 'failed')"""
)  # failed: every item failed, one of them a file's whose original was lost, converted since (end_file)
# The save's row locked before anything of it is written: the order its first job and cancelIngestion take (the save,
# then its jobs, items and resources), so a fetch's write and a cancel never wait on each other in a circle.
LOCK_SAVE_OF_ITEM = text(
    """SELECT g.id FROM ingestions g
       WHERE g.workspace_id = :ws
         AND g.id = (SELECT i.ingestion_id FROM ingestion_items i WHERE i.workspace_id = :ws AND i.id = :item)
       FOR UPDATE OF g"""
)


def settle(w: jobs.Writes, ws: UUID, ingestion: UUID) -> None:
    """The ingestion's state worked out again from its items (SETTLE)."""
    w.execute(SETTLE, {"ws": ws, "id": ingestion})


def lock_save(w: jobs.Writes, ws: UUID, item: UUID) -> UUID | None:
    """The row of the save an item is of, locked (LOCK_SAVE_OF_ITEM); its id, None for no such item."""
    saved: UUID | None = w.execute(LOCK_SAVE_OF_ITEM, {"ws": ws, "item": item}).scalar_one_or_none()
    return saved


def end_fetch(w: jobs.Writes, ws: UUID, item: UUID, resource: UUID, blocked: bool, merged: bool = False) -> None:
    """A fetch's item ends (by the fetch job, or by the extract job after it once the page is kept: ADR-058):
    succeeded (duplicate, a captured page merged into an article that was there: ADR-084 point 4), or needs_action
    with FETCH_BLOCKED and its resource needs_action (docs/09 section 2: only the link, its body not to be had); its
    ingestion's state follows. An item a cancel ended first stays as the cancel left it, and so do its resource and
    ingestion."""
    lock_save(w, ws, item)
    state, code = ("needs_action", FETCH_BLOCKED) if blocked else ("duplicate" if merged else "succeeded", None)
    ended = w.execute(END_FETCH, {"ws": ws, "item": item, "state": state, "code": code}).one_or_none()
    if ended is None:
        return
    if blocked:
        w.execute(BLOCK_RESOURCE, {"ws": ws, "id": resource})
    settle(w, ws, ended.ingestion_id)


def reopen_fetch(w: jobs.Writes, ws: UUID, item: UUID, resource: UUID) -> None:
    """A fetch job run again after it failed for good: its item, resource and save back to where the fetch began
    (REOPEN_ITEM), so the fetch's end is written onto them as the first time. The save's row first (lock_save)."""
    lock_save(w, ws, item)
    reopened = w.execute(REOPEN_ITEM, {"ws": ws, "item": item, "blocked": FETCH_BLOCKED}).one_or_none()
    if reopened is not None:
        w.execute(UNBLOCK_RESOURCE, {"ws": ws, "id": resource})
        w.execute(REOPEN_SAVE, {"ws": ws, "id": reopened.ingestion_id})


def _fetch_failed(w: jobs.Writes, ws: UUID, payload: Mapping[str, Any], code: str) -> None:
    """A fetch job failed for good (its handler raised, its storage write failed, or its last lease ran out, each time
    it was tried): the link is kept, its body not had, as when the fetch was blocked (ADR-050 point 4)."""
    end_fetch(w, ws, UUID(str(payload["item_id"])), UUID(str(payload["resource_id"])), blocked=True)


jobs.register(
    jobs.JobType(
        FETCH, {"resource_id": "uuid", "item_id": "uuid"}, frozenset({"resource_id", "item_id"}),
        when_failed=_fetch_failed,
    )
)  # fmt: skip


# A fetch job's dedupe key: stage, item, the hash of the item's link as written (its input), pipeline version (docs/09
# section 3). getIngestion works it out from an item's row too, between these two ends, to read the job by it.
FETCH_KEY_HEAD, FETCH_KEY_TAIL = f"{FETCH}:", f":{FETCH_VERSION}"


def fetch_key(item: UUID, link: str) -> str:
    return f"{FETCH_KEY_HEAD}{item}:{hashlib.sha256(link.encode()).hexdigest()}{FETCH_KEY_TAIL}"


def _metadata_failed(w: jobs.Writes, ws: UUID, payload: Mapping[str, Any], code: str) -> None:
    """A metadata job failed for good (the fetch's reason, the read's code, its handler raising each time): the website
    is ready all the same, in the transaction it fails in, its title still the link (ADR-081 point 1)."""
    w.execute(READY, {"ws": ws, "id": UUID(str(payload["resource_id"]))})


jobs.register(jobs.JobType(METADATA, {"resource_id": "uuid"}, frozenset({"resource_id"}), when_failed=_metadata_failed))


def metadata_key(resource: UUID, link: str) -> str:
    """A metadata job's dedupe key: the resource and the hash of its original link (ADR-081 point 1)."""
    return f"{METADATA}:{resource}:{hashlib.sha256(link.encode()).hexdigest()}"


def queue_metadata(w: jobs.Writes | Connection, ws: UUID, resource: UUID, link: str) -> None:
    """The metadata job of a website with this original link, in the caller's transaction (the save's, or migration
    0003's); the same key again queues nothing more."""
    jobs.enqueue(w, ws, METADATA, {"resource_id": str(resource)}, dedupe_key=metadata_key(resource, link))


TITLE_MAX = 500  # resources.title's CHECK
CAPTURE = {"web": "command_bar", "extension": "extension", "cli": "cli", "api": "api", "mcp": "mcp"}
# A request naming no client (it may not: IngestionRequest) is captured the way its source kind says, an extension's
# page the extension's (ADR-084 point 3, save review R1-05); any other source kind, the command bar.
BY_SOURCE = {"extension": "extension", "api": "api"}
DEFAULT_SUBTYPE = {"website": "bookmark", "note": "snippet"}  # a type with subtypes, when none is named or found (D07)
KINDS = {  # classify_url's kind: (type, subtype)
    "project": ("project", None),
    "video": ("website", "video"),
    "website": ("website", "bookmark"),
    "article": ("article", None),
}


FIRST_JOB = uuid.UUID("5d0d1e9a-0b7e-4c3e-9d0b-6f1a2a3b4c5d")  # the namespace of first jobs' ids (uuid5)


def first_job_key(ingestion: UUID) -> str:
    """The dedupe key of an ingestion's first job: one per ingestion (docs/09 section 3)."""
    return f"{INGEST}:{ingestion}"


def first_job_id(ingestion: UUID) -> UUID:
    """The id of an ingestion's first job, derived from the ingestion: a receipt replayed after the retention cleanup
    removed the job still names it (docs/07: receipts are kept for 30 days, jobs may be cleaned after 7; F08)."""
    return uuid.uuid5(FIRST_JOB, str(ingestion))


def _title(value: str) -> str:
    """At most TITLE_MAX characters; a longer one is cut and ends with an ellipsis."""
    return value if len(value) <= TITLE_MAX else value[: TITLE_MAX - 1] + "…"


def _first_line(value: str) -> str:
    return next((line.strip() for line in value.splitlines() if line.strip()), value.strip())


def kind_of(raw: Mapping[str, Any], link: str | None) -> tuple[str, str | None]:
    """The type and subtype an item's resource is given: an article for generated content (ADR-039); else the
    request's type_hint first, then the link's kind (or a snippet for text). getIngestion shows it before the resource
    is made (ADR-037)."""
    if raw.get("generated_content") is not None:
        return ("article", None)
    hints = raw.get("hints") or {}
    options = raw.get("options") or {}
    if link is None:
        kind: tuple[str, str | None] = ("note", "snippet")
    else:
        kind = KINDS[links.classify_url(link)]
        if options.get("fetch_content") is False:  # only the link is kept, whatever it is (R039; R2-04)
            kind = ("website", "bookmark")
    if hints.get("type_hint"):
        # the type the request names; its subtype when it names one, else the one already found for that same type
        # (a link-only save of a website stays a bookmark: R3-04)
        named = hints["type_hint"]
        kind = (named, hints.get("subtype") or (kind[1] if kind[0] == named else None))
    if kind[1] is None and kind[0] in DEFAULT_SUBTYPE:
        # a website is a video or else a bookmark (R4-05); a note, a memo or else a snippet (R5-04)
        kind = (kind[0], DEFAULT_SUBTYPE[kind[0]])
    return kind


def title_of(raw: Mapping[str, Any], input_text: str, link: str | None) -> str:
    """The title an item's resource is given: generated content's own (ADR-039); else its link, or the text's first
    line; "…" when there is neither."""
    generated = raw.get("generated_content")
    if generated is not None:
        return _title(str(generated["title"]))
    return _title((link if link is not None else _first_line(input_text)) or "…")


def notes_of(raw: Mapping[str, Any], around: str) -> tuple[str, str]:
    """The note of a link's item and of a text's, once for the ingestion (every item shares the one string, however
    many items there are): the text around the links as it was written, then the request's own note, whole; neither is
    cut (F05)."""
    note = (raw.get("hints") or {}).get("note") or ""
    return "\n\n".join(part for part in (around, note) if part), note


def _resource(raw: Mapping[str, Any], link: str | None, note: str) -> dict[str, Any]:
    """The resource an item makes: type, subtype, title, link, note (notes_of), state."""
    kind = kind_of(raw, link)
    url = None if link is None else links.openable(link)  # git@host:owner/repo as the https address (R2-06)
    ready = link is None and raw.get("generated_content") is None  # generated content waits for its body version
    return {"type": kind[0], "subtype": kind[1], "title": title_of(raw, str(raw.get("input_text") or ""), link),
            "url": url, "note": note, "state": "ready" if ready else "partial"}  # fmt: skip


CONVERT = "convert"  # a file's job: its text made into the document's body (ADR-083 point 3; app.converting runs it)
MERGED = "yes"  # a convert job's `merged`: its item's file merged into a document still without its body (_join)
FILE_UNREADABLE = "FILE_UNREADABLE"  # a file whose text could not be had: its original kept (ADR-083 point 3)
# A file's item ended by its convert job: succeeded (duplicate, for a file merged into its document: _join), with
# what its item is warned of; only an item still processing (a cancel ended it first otherwise). Gives its ingestion
# when it was.
END_FILE = text(
    """UPDATE ingestion_items SET state = :ended, warnings = CAST(:warnings AS jsonb)
       WHERE workspace_id = :ws AND id = :item AND state = 'processing' RETURNING ingestion_id"""
)


# A file's item that ended unreadable (its job failed for good: _convert_failed), its file converted since by the job
# run again (an administrator's admin_job_action): what that run found replaces it.
RECONVERTED = text(
    """UPDATE ingestion_items SET warnings = CAST(:warnings AS jsonb)
       WHERE workspace_id = :ws AND id = :item AND state = :ended AND warnings = CAST(:unreadable AS jsonb)"""
)
# The codes a convert job fails with when its file can no longer be had: no longer available (quarantined, deleted),
# its bytes not its hash, or the object store still unread once its tries are used up (R3-05). Its item fails
# (FAIL_FILE): the original cannot be downloaded now, so it is not said kept.
ORIGINAL_UNAVAILABLE, ORIGINAL_CORRUPT = "original_unavailable", "original_corrupt"
STORAGE_UNAVAILABLE = "storage_unavailable"
ORIGINAL_LOST = frozenset({ORIGINAL_UNAVAILABLE, ORIGINAL_CORRUPT, STORAGE_UNAVAILABLE})
# A merged capture's item a run of its job ended duplicate, its article in the trash (`ended`: the job failed for
# good with resource_deleted, tried again by an administrator), fails too (extract review R7-02).
FAIL_FILE = text(
    """UPDATE ingestion_items SET state = 'failed', error_code = :failed
       WHERE workspace_id = :ws AND id = :item AND (state = 'processing' OR (:ended AND state = 'duplicate'))
       RETURNING ingestion_id"""
)
# Its save, ended as that item did (completed, or partial with the others), worked out again (SETTLE works out only a
# save not ended), as REOPEN_SAVE does for an item failed before and converted since (extract review R7-02).
REOPEN_ENDED = text(
    """UPDATE ingestions SET state = 'processing', updated_at = now()
       WHERE workspace_id = :ws AND id = :id AND state IN ('completed', 'partial')"""
)
# A file's item failed for its original (FAIL_FILE), its file converted since by the job run again, while its save is
# not cancelled: succeeded (duplicate, merged), with what that run found.
RECOVERED = text(
    """UPDATE ingestion_items i SET state = :ended, error_code = NULL, warnings = CAST(:warnings AS jsonb)
       WHERE i.workspace_id = :ws AND i.id = :item AND i.state = 'failed' AND i.error_code = :failed
         AND EXISTS (SELECT 1 FROM ingestions g WHERE g.workspace_id = i.workspace_id AND g.id = i.ingestion_id
                     AND g.state <> 'cancelled')
       RETURNING i.ingestion_id"""
)


def end_file(
    w: jobs.Writes, ws: UUID, item: UUID, warnings: Sequence[str], converted: bool = False, merged: bool = False
) -> None:
    """A file's item ends (ADR-083 point 3): succeeded, converted or not, with its warnings (duplicate, a file merged
    into its document: R2-04); its ingestion's state follows. The save's row first (lock_save), the order a fetch's end
    and a cancel take. An item a cancel ended first stays as the cancel left it. Converted by its job run again: one
    that ended unreadable takes this run's warnings (RECONVERTED); one that failed for its original ends so with them
    (RECOVERED), its save's state worked out again."""
    lock_save(w, ws, item)
    state = "duplicate" if merged else "succeeded"
    params = {"ws": ws, "item": item, "warnings": json.dumps(list(warnings)), "ended": state}
    ended = w.execute(END_FILE, params).one_or_none()
    if ended is None and converted:
        w.execute(RECONVERTED, params | {"unreadable": json.dumps([FILE_UNREADABLE])})
        ended = w.execute(RECOVERED, params | {"failed": ITEM_FAILED}).one_or_none()
        if ended is not None:
            w.execute(REOPEN_SAVE, {"ws": ws, "id": ended.ingestion_id})
    if ended is not None:
        settle(w, ws, ended.ingestion_id)


def _convert_failed(w: jobs.Writes, ws: UUID, payload: Mapping[str, Any], code: str) -> None:
    """A convert job failed for good (ADR-083 point 3). Its file no longer to be had (ORIGINAL_LOST, the store unread
    each attempt among them): its item fails (ITEM_FAILED). Otherwise (out of time each attempt, a child's answer
    refused, its handler raising): the document keeps its original alone, its item ends succeeded with
    FILE_UNREADABLE."""
    item = UUID(str(payload["item_id"]))
    if code not in ORIGINAL_LOST:
        end_file(w, ws, item, [FILE_UNREADABLE], merged=payload.get("merged") == MERGED)
        return
    fail_file(w, ws, item)


def fail_file(w: jobs.Writes, ws: UUID, item: UUID, ended: bool = False) -> None:
    """A file's item failed for its original, no longer to be had (ITEM_FAILED): the save's row first (lock_save); only
    an item still processing, or one ended duplicate when `ended` (FAIL_FILE's), its save, ended with it, reopened
    first (REOPEN_ENDED); its ingestion's state follows."""
    lock_save(w, ws, item)
    failed = w.execute(FAIL_FILE, {"ws": ws, "item": item, "failed": ITEM_FAILED, "ended": ended}).one_or_none()
    if failed is not None:
        if ended:
            w.execute(REOPEN_ENDED, {"ws": ws, "id": failed.ingestion_id})
        settle(w, ws, failed.ingestion_id)


jobs.register(
    jobs.JobType(
        CONVERT, {"resource_id": "uuid", "item_id": "uuid", "merged": frozenset({MERGED})},
        frozenset({"resource_id", "item_id"}), when_failed=_convert_failed,
    )
)  # fmt: skip
# A file's row is held FOR NO KEY UPDATE: two saves still take it one at a time, but a row naming the file (a version
# made of it, written back under its resource's lock while a save holding the file waits for that resource) only
# takes it KEY SHARE for its foreign key, and goes on (ADR-084 point 3, save review R2-01).
FILE = text(
    """SELECT id, state, media_type, original_filename, sha256 FROM artifacts
       WHERE workspace_id = :ws AND id = :id FOR NO KEY UPDATE"""
)  # an item's file, held: one save at a time looks for, or makes, its document
# A save's files, all of them, in their ids' order, before any of its aliases is claimed (_make): each item's file is
# taken again (FILE) when its item is made.
FILES = text("SELECT id FROM artifacts WHERE workspace_id = :ws AND id = ANY(:ids) ORDER BY id FOR NO KEY UPDATE")
DOCUMENT_OF = text(
    """SELECT id FROM resources WHERE workspace_id = :ws AND type = 'document' AND source_artifact_id = :file
       ORDER BY created_at, id LIMIT 1"""
)


CONVERT_VERSION = 1  # the convert job's dedupe key's pipeline version (docs/09 section 3), and its converters'
CONVERT_KEY_HEAD, CONVERT_KEY_TAIL = f"{CONVERT}:", f":{CONVERT_VERSION}"  # around its item and its file's hash


def convert_versions() -> list[int]:
    """Every convert version there has been, the current one last: a receipt finds a file's convert job queued under
    any of them (ADR-083 point 3, R7-04)."""
    return list(range(1, CONVERT_VERSION + 1))


def convert_key(item: UUID, sha256: str) -> str:
    """A convert job's dedupe key: its item, its file's content and the convert version (ADR-083 point 3, R6-03): a
    newer version queues a new job, not held back by the old one's end."""
    return f"{CONVERT_KEY_HEAD}{item}:{sha256}{CONVERT_KEY_TAIL}"


def _make(w: jobs.Writes, ws: UUID, ingestion: UUID) -> None:
    head = w.execute(
        text("SELECT raw_payload, state, created_by FROM ingestions WHERE workspace_id = :ws AND id = :id FOR UPDATE"),
        {"ws": ws, "id": ingestion},
    ).one_or_none()
    if head is not None and head.state == "failed":
        # The first job was retried after it failed for good (admin_job_action, or the user's retryJob): the items
        # its failure marked are queued again, and the ingestion with them (R3-02). A failed first job wrote nothing
        # else, as its writes and its end are one transaction, so every failed item of this ingestion is one its
        # failure marked.
        w.execute(
            text(
                """UPDATE ingestion_items SET state = 'queued', error_code = NULL
                   WHERE workspace_id = :ws AND ingestion_id = :id AND state = 'failed' AND resource_id IS NULL"""
            ),
            {"ws": ws, "id": ingestion},
        )
        head = w.execute(
            text(
                """UPDATE ingestions SET state = 'processing' WHERE workspace_id = :ws AND id = :id
                   RETURNING raw_payload, state, created_by"""
            ),
            {"ws": ws, "id": ingestion},
        ).one()
    if head is None or head.state not in ("accepted", "processing"):
        return  # gone, cancelled, or done already: a repeat changes nothing
    raw: Mapping[str, Any] = head.raw_payload
    capture = CAPTURE.get(str(raw.get("client")), BY_SOURCE.get(str(raw.get("source_kind")), "command_bar"))
    items = w.execute(
        text(
            """SELECT id, ordinal, input_url, asset_id FROM ingestion_items
               WHERE workspace_id = :ws AND ingestion_id = :id AND state = 'queued' ORDER BY ordinal FOR UPDATE"""
        ),
        {"ws": ws, "id": ingestion},
    ).all()
    files = sorted({item.asset_id for item in items if item.asset_id is not None})
    if files:  # the batch's files, all of them before any alias (below)
        w.execute(FILES, {"ws": ws, "ids": files})
    generated = raw.get("generated_content") is not None  # one article, its note hints.note alone (ADR-039)
    # a capture (ADR-084 point 2): its one item is the page's, with both its link and its file
    paged = any(item.input_url is not None and item.asset_id is not None for item in items)
    # the text's #tags and the rest of it but its links (ADR-044); generated content's text, and a capture's, gives its
    # #tags only: its links make no item and its note is hints.note alone (ADR-039, ADR-084 point 2)
    said = intent.split(str(raw.get("input_text") or ""))
    linked, unlinked = notes_of(raw, "" if generated or paged else said.note)  # once for every item (R2-03)
    known = {item.id: None if item.input_url is None else identity(item.input_url) for item in items}
    digests = {key: None if url is None else hashlib.sha256(url.encode()).hexdigest() for key, url in known.items()}
    made: list[UUID] = []
    merges: list[tuple[UUID, Any, dict[str, Any]]] = []

    # Two saves of the same links and files, in whatever orders, never wait on each other in turn (T011): their files'
    # rows are taken first (FILES, above: a capture's item takes its file's row before its link's alias, save review
    # R1-04), then their aliases claimed in the order of their hashes; the resources already there are then taken in
    # their ids' order, the order every other reader of several resources takes them in (app.ai.egress); tags come
    # after every item. The receipt keeps the order written (ordinal).
    for item in sorted(items, key=lambda item: (digests[item.id] or str(item.asset_id or ""), item.ordinal)):
        note = unlinked if item.input_url is None and item.asset_id is None else linked
        if generated:  # its one item: an article, no alias (ADR-039)
            found = _item(w, item, _article, w, ws, ingestion, raw, capture, item, note)
        elif paged:  # the page's item: a link's, its file the page as captured (ADR-084 point 3)
            found = _item(w, item, _captured, w, ws, ingestion, raw, capture, item, note)
        elif item.asset_id is not None:
            found = _item(w, item, _document, w, ws, ingestion, raw, capture, item, note)
        else:
            found = _item(w, item, _claim, w, ws, ingestion, raw, capture, item, note, known[item.id], digests[item.id])
        if isinstance(found, UUID):
            made.append(found)
        elif found is not None:
            merges.append((found[0], item, found[1]))
    for resource, item, brought in sorted(merges, key=lambda merge: (merge[0], merge[1].ordinal)):
        if _item(w, item, _join, w, ws, ingestion, raw, capture, item, resource, brought) is not None:
            made.append(resource)
    if made:  # no tag for a save none of whose items was made; the text's first, then the request's (ADR-044)
        _tag(w, ws, made, [*said.tags, *((raw.get("hints") or {}).get("tags") or [])])
    if not (generated or paged) and _askable(str(raw.get("input_text") or "")) and _all_made(w, ws, ingestion):
        jobs.enqueue(
            w, ws, INTENT, {"ingestion_id": str(ingestion), "requested_by": str(head.created_by)},
            dedupe_key=f"{INTENT}:{ingestion}", ingestion_id=ingestion,
        )  # fmt: skip
    settle(w, ws, ingestion)


def _item(w: jobs.Writes, item: Any, step: Callable[..., Any], *args: Any) -> Any:
    """One step of an item in a savepoint of its own: an item whose data cannot be made into a resource (a value a
    column refuses, an address no reading can take, a hash another link's alias holds) fails on its own, with its error
    code, and the others are made (F01). Anything else (a timeout, a lost connection) still ends the job, to be
    retried. Gives what the step gives, None when the item failed."""
    w.execute(text("SAVEPOINT item"))
    try:
        done = step(*args)
    except (IntegrityError, DataError, ValueError):
        w.execute(text("ROLLBACK TO SAVEPOINT item"))
        w.execute(
            text("UPDATE ingestion_items SET state = 'failed', error_code = :code WHERE id = :id"),
            {"code": ITEM_FAILED, "id": item.id},
        )
        done = None
    w.execute(text("RELEASE SAVEPOINT item"))
    return done


def _claim(
    w: jobs.Writes,
    ws: UUID,
    ingestion: UUID,
    raw: Mapping[str, Any],
    capture: str,
    item: Any,
    note: str,
    known: str | None,
    digest: str | None,
    page: Any = None,
) -> UUID | tuple[UUID, dict[str, Any]]:
    """An item made into a resource of its own, its alias claimed, its source recorded, the item marked succeeded:
    gives the resource. Or, when its link's alias is taken (the unique alias decides, docs/06 section 3: a save of the
    same link at the same time waits here for the other's commit, then finds it taken), nothing made: gives the
    resource the link has and what this save brings to it (_join). A hash another link's alias holds is no merge but
    an error (docs/06 section 8): the item fails.

    A captured page (`page`, its file's row: _captured) is the original of the article its link makes when the save
    wants its body (ADR-084 point 3): no fetch, its extract job queued instead (captured), the file available, the
    article no looser than local_only nor than it inherits now (_private) unless the save names a policy. Another
    type, or a save keeping the link only, is a link's item, the file left staged. Its link's identity is the one the
    page is found by (`known`: as_captured)."""
    made = _resource(raw, item.input_url, note)
    options = raw.get("options") or {}
    link_only = _link_only(options)
    page = page if made["type"] == "article" and not link_only else None
    asked = options.get("ai_policy", "inherit")
    w.execute(text("SAVEPOINT made"))
    resource = _insert(w, ws, raw, made, asked, None if page is None else page.id)
    if known is not None and digest is not None:
        claimed = w.execute(
            text(
                """INSERT INTO resource_aliases(workspace_id, resource_id, normalized_url, url_hash, kind)
                   VALUES (:ws, :resource, :url, :hash, 'canonical')
                   ON CONFLICT (workspace_id, url_hash) DO NOTHING RETURNING id"""
            ),
            {"ws": ws, "resource": resource, "url": known, "hash": digest},
        ).first()
        if claimed is None:
            w.execute(text("ROLLBACK TO SAVEPOINT made"))  # the resource just made goes: the link has its own
            w.execute(text("RELEASE SAVEPOINT made"))
            found = w.execute(
                text(
                    """SELECT resource_id, normalized_url FROM resource_aliases
                       WHERE workspace_id = :ws AND url_hash = :hash"""
                ),
                {"ws": ws, "hash": digest},
            ).one()
            if found.normalized_url != known:
                raise ValueError("another link's alias holds this link's hash")
            return found.resource_id, made
    w.execute(text("RELEASE SAVEPOINT made"))
    if page is not None:
        if asked == "inherit":
            _private(w, ws, resource)
        _source(w, ws, ingestion, raw, capture, item, resource, "processing")
        captured(w, ws, ingestion, item.id, resource, page)
        return resource
    # its page is fetched next (ADR-050 point 1), unless the request keeps the link only (R039)
    fetched = made["type"] == "article" and made["url"] is not None and not link_only
    _source(w, ws, ingestion, raw, capture, item, resource, "processing" if fetched else "succeeded")
    if fetched:
        jobs.enqueue(
            w, ws, FETCH, {"resource_id": str(resource), "item_id": str(item.id)},
            dedupe_key=fetch_key(item.id, item.input_url), ingestion_id=ingestion, item_id=item.id,
        )  # fmt: skip
    elif made["type"] == "website" and made["url"] is not None:
        queue_metadata(w, ws, resource, made["url"])  # its title and description read (ADR-081 point 1)
    return resource


LOCAL = "local_only"  # a captured page's article at the loosest: no public content (ADR-084 point 3)
USED = text("UPDATE artifacts SET state = 'available' WHERE workspace_id = :ws AND id = :id AND state = 'staged'")
NO_LOOSER = text("UPDATE resources SET ai_policy = :kept WHERE workspace_id = :ws AND id = :id AND ai_policy <> :kept")


def _link_only(options: Mapping[str, Any]) -> bool:
    """Whether a save keeps its links only (R039): nothing fetched, no captured page used (ADR-084 point 3)."""
    return options.get("fetch_content") is False or options.get("archive_policy") == "link_only"


def _private(w: jobs.Writes, ws: UUID, resource: UUID) -> None:
    """A captured page's article no looser than local_only (ADR-084 point 3, R1-01): the policy in effect for it now,
    an inherited one too (the strictest of the members' preferences: disabled when one says so), written on it, so that
    no preference loosened later loosens it; local_only when that is looser. Its row locked already."""
    row = w.execute(text(policy.READ_POLICIES), {"ws": ws, "ids": [resource]}).one()
    now = policy.effective_from_rows([(row.id, row.type, row.ai_policy, row.preferences)], {row.id})[row.id].policy
    kept = now if policy.STRICTNESS[now] > policy.STRICTNESS[LOCAL] else LOCAL
    w.execute(NO_LOOSER, {"ws": ws, "id": resource, "kept": kept})


# Which of these identities a resource of the workspace is known by (its alias: the unique key a save claims, _claim),
# by its whole link, as _claim checks it: a hash another link's alias holds is not this one's.
ALIASES = text("SELECT normalized_url FROM resource_aliases WHERE workspace_id = :ws AND url_hash = ANY(:hashes)")


def captured_identities(url: str) -> list[str]:
    """The identities a capture's page (source_url) may be found by, the one preferred first: its own, then its IRI's
    (links.iri: what a browser percent-encodes written as characters again) when that is another. None for a link
    without one."""
    own = identity(url)
    if own is None:
        return []
    written = identity(links.iri(url))
    return [own] if written is None or written == own else [own, written]


def as_captured(db: jobs.Writes | Connection, ws: UUID, url: str) -> str | None:
    """The identity a capture's page (source_url) is found by (ADR-084 point 3, R3-01): its own when a resource of the
    workspace has it; else its IRI's (links.iri: what a browser percent-encodes written as characters again) when one
    has that, a link written in a text having its identity as written (ADR-044); else its own, the alias a new article
    claims. None for a link without one. Both are looked for in one statement (ALIASES), which sees the aliases as they
    were at one moment: a save of both committed between two reads would leave the page found by its IRI's (save
    review R1-03). The save (_captured) and the preview read it alike."""
    known = captured_identities(url)
    if not known:
        return None
    hashes = [hashlib.sha256(each.encode()).hexdigest() for each in known]
    found = set(db.execute(ALIASES, {"ws": ws, "hashes": hashes}).scalars())
    return next((each for each in known if each in found), known[0])


# The resource an alias has, locked as a merge locks it (_merge): what a capture found by its IRI's holds (R5-01).
HOLD_ALIASED = text(
    """SELECT r.id FROM resource_aliases a
       JOIN resources r ON r.workspace_id = a.workspace_id AND r.id = a.resource_id
       WHERE a.workspace_id = :ws AND a.url_hash = :hash FOR UPDATE OF r"""
)


def _captured(
    w: jobs.Writes,
    ws: UUID,
    ingestion: UUID,
    raw: Mapping[str, Any],
    capture: str,
    item: Any,
    note: str,
) -> UUID | tuple[UUID, dict[str, Any]]:
    """A capture's item (ADR-084 point 3), its file's row held first (the order a file's item takes, then its
    resource's): a link's item (_claim), its file the page as captured, its link known by the identity the page is
    found by (as_captured). A file no longer there to be saved (gone, quarantined, deleted, or no longer a page) fails
    the item, as a file's does.

    Found by its IRI's identity, the resource that has it is held (HOLD_ALIASED: no extraction makes it a website now),
    then both identities are looked for again, in a statement of their own: one saved with the page's own identity
    meanwhile is the one preferred, and is used instead (save review R5-01: the resource found first, made a website
    before the merge locked it, left the page unused though an article had the page's own identity by then)."""
    file = w.execute(FILE, {"ws": ws, "id": item.asset_id}).one_or_none()
    if file is None or file.state not in ("staged", "available") or file.media_type != uploads.HTML:
        raise ValueError("the item's file is no longer there to be saved")
    known = as_captured(w, ws, item.input_url)
    if known is not None and known != identity(item.input_url):
        # found by its IRI's: that resource held as a merge holds it, then both looked for again (R5-01). One whose
        # own identity has a resource by then is merged into that, the first let go before (a row's lock taken after
        # a savepoint goes when it is rolled back to): this save holds one resource, not one and then another out of
        # their ids' order, which a batch's merges keep (_make; save review R6-01)
        w.execute(text("SAVEPOINT held"))
        w.execute(HOLD_ALIASED, {"ws": ws, "hash": hashlib.sha256(known.encode()).hexdigest()})
        again = as_captured(w, ws, item.input_url)
        if again != known:
            w.execute(text("ROLLBACK TO SAVEPOINT held"))
        w.execute(text("RELEASE SAVEPOINT held"))
        known = again
    digest = None if known is None else hashlib.sha256(known.encode()).hexdigest()
    return _claim(w, ws, ingestion, raw, capture, item, note, known, digest, file)


def captured(
    w: jobs.Writes, ws: UUID, ingestion: UUID, item: UUID, resource: UUID, page: Any, merged: bool = False
) -> None:
    """A captured page used for its article: the file available, the extract job of this item queued (app.extracting,
    ADR-084 point 4), marked merged for an article that was there (_join), whose original the page becomes only when
    that job writes the page's version (R3-02)."""
    from app import extracting  # it imports this module: the extract job's own queue, read when called

    w.execute(USED, {"ws": ws, "id": page.id})
    extracting.queue(w, ws, ingestion, item, resource, page.id, page.sha256, merged=merged)


def _insert(
    w: jobs.Writes, ws: UUID, raw: Mapping[str, Any], made: Mapping[str, Any], ai_policy: str, file: UUID | None = None
) -> UUID:
    """The resource an item makes (_resource), with the request's source kind and Later, this AI policy, and the file
    it is made from, if any."""
    resource: UUID = w.execute(
        text(
            """INSERT INTO resources(workspace_id, type, subtype, title, source_kind, processing_state,
                                     original_url, user_note, ai_policy, read_later_at, source_artifact_id)
               VALUES (:ws, :type, :subtype, :title, :source_kind, :state, :url, :note, :ai_policy,
                       CASE WHEN :later THEN now() END, :file)
               RETURNING id"""
        ),
        {
            "ws": ws,
            **made,
            "file": file,
            "source_kind": raw.get("source_kind", "manual"),
            "ai_policy": ai_policy,
            "later": bool((raw.get("options") or {}).get("read_later", False)),
        },
    ).scalar_one()
    return resource


def _article(
    w: jobs.Writes, ws: UUID, ingestion: UUID, raw: Mapping[str, Any], capture: str, item: Any, note: str
) -> UUID:
    """Generated content's item made into its article (ADR-039), its source recorded, the item marked succeeded.

    The resources it cites that are still here are locked first, in their ids' order (the order every reader of
    several resources takes them in), so that a permanent deletion of one waits for this transaction rather than fail
    it; one gone before is left out. Each still here gets a derived_from relation from the article. An article citing
    any (still here or not) is explicitly disabled for every model, so it is never looser than what it came from,
    whatever they become; one citing none takes the policy asked for."""
    cited = raw["generated_content"].get("source_resource_ids") or []
    present = (
        w.execute(
            text("SELECT id FROM resources WHERE workspace_id = :ws AND id = ANY(:ids) ORDER BY id FOR KEY SHARE"),
            {"ws": ws, "ids": cited},
        )
        .scalars()
        .all()
    )
    asked = (raw.get("options") or {}).get("ai_policy", "inherit")
    resource = _insert(w, ws, raw, _resource(raw, None, note), "disabled" if cited else asked)
    for source in present:
        w.execute(
            text(
                """INSERT INTO relations(workspace_id, source_resource_id, target_resource_id, relation_type)
                   VALUES (:ws, :article, :source, 'derived_from')"""
            ),
            {"ws": ws, "article": resource, "source": source},
        )
    _source(w, ws, ingestion, raw, capture, item, resource, "succeeded")
    markdowning.queue(w, ws, ingestion, resource, str(raw["generated_content"]["markdown"]))  # its body (ADR-066)
    return resource


def _document(
    w: jobs.Writes, ws: UUID, ingestion: UUID, raw: Mapping[str, Any], capture: str, item: Any, note: str
) -> UUID | tuple[UUID, dict[str, Any]]:
    """A file's item (ADR-083 point 2), its file's row held: made into a document of its own, its source recorded, the
    item processing and its convert job queued: gives the document. Or, when a document of the workspace's has this
    file as its source already (wherever it is), nothing made: gives that one and what this save brings to it (_join).
    A file no longer there to be saved (gone, quarantined or deleted since the request was taken) fails the item."""
    file = w.execute(FILE, {"ws": ws, "id": item.asset_id}).one_or_none()
    if file is None or file.state not in ("staged", "available"):
        raise ValueError("the item's file is no longer there to be saved")
    title = _title(uploads.title_of(file.original_filename, file.media_type))
    made = {"type": "document", "subtype": None, "title": title, "url": None, "note": note, "state": "partial"}
    there = w.execute(DOCUMENT_OF, {"ws": ws, "file": file.id}).scalar_one_or_none()
    if there is not None:
        return there, made
    resource = _insert(w, ws, raw, made, (raw.get("options") or {}).get("ai_policy", "inherit"), file.id)
    _source(w, ws, ingestion, raw, capture, item, resource, "processing")
    jobs.enqueue(
        w, ws, CONVERT, {"resource_id": str(resource), "item_id": str(item.id)},
        dedupe_key=convert_key(item.id, file.sha256), ingestion_id=ingestion, item_id=item.id,
    )  # fmt: skip
    return resource


def _join(
    w: jobs.Writes,
    ws: UUID,
    ingestion: UUID,
    raw: Mapping[str, Any],
    capture: str,
    item: Any,
    resource: UUID,
    made: Mapping[str, Any],
) -> UUID:
    """An item whose link's resource, or file's document, is there already: that one given what this save brings
    (_merge), its source recorded, the item marked duplicate. A document still without its body (the save that made
    it cancelled, its convert job with it, say) gets a convert job of this item's (ADR-083 point 2, R1-01), marked
    merged: the item is processing till that job ends it, as a new document's item is, so this save's receipt has
    what the conversion found (R2-04). A captured page merged into an article is read for it (ADR-084 point 3:
    _recaptured), unless the save keeps the link only (R1-04); its item is processing till the page's extract job,
    marked merged, ends it duplicate, as a file's merged into its document (R1-05)."""
    _merge(w, ws, ingestion, resource, made, raw.get("options") or {})
    if item.asset_id is not None and item.input_url is not None:
        page = None if _link_only(raw.get("options") or {}) else _recaptured(w, ws, item, resource)
        _source(w, ws, ingestion, raw, capture, item, resource, "duplicate" if page is None else "processing")
        if page is not None:
            captured(w, ws, ingestion, item.id, resource, page, merged=True)
        return resource
    sha256 = None
    if item.asset_id is not None:
        sha256 = w.execute(BODILESS, {"ws": ws, "id": resource, "file": item.asset_id}).scalar_one_or_none()
    _source(w, ws, ingestion, raw, capture, item, resource, "duplicate" if sha256 is None else "processing")
    if sha256 is not None:
        jobs.enqueue(
            w, ws, CONVERT, {"resource_id": str(resource), "item_id": str(item.id), "merged": MERGED},
            dedupe_key=convert_key(item.id, sha256), ingestion_id=ingestion, item_id=item.id,
        )  # fmt: skip
    return resource


# An article a captured page is merged into (ADR-084 point 3); another type is left as it is.
RECAPTURED = text("SELECT 1 FROM resources WHERE workspace_id = :ws AND id = :id AND type = 'article'")
PAGE = text("SELECT id, sha256 FROM artifacts WHERE workspace_id = :ws AND id = :id")


def _recaptured(w: jobs.Writes, ws: UUID, item: Any, resource: UUID) -> Any:
    """A captured page merged into the resource its link has (its row locked: _merge), when that is an article
    (RECAPTURED): its policy no looser than local_only nor than it inherits now (_private); gives the page's row
    (PAGE), for its extract job, which makes the page the article's original when it writes the page's version (R3-02:
    till then the article keeps its original and versions, and a job cancelled or failed leaves them so). Another
    type keeps its type (docs/02 section 1): None, the page not used, its file left staged."""
    if w.execute(RECAPTURED, {"ws": ws, "id": resource}).one_or_none() is None:
        return None
    _private(w, ws, resource)
    return w.execute(PAGE, {"ws": ws, "id": item.asset_id}).one()


# A file's document with no content version yet: its file's hash (the convert job's key), else nothing.
BODILESS = text(
    """SELECT a.sha256 FROM resources r JOIN artifacts a ON a.workspace_id = r.workspace_id AND a.id = :file
       WHERE r.workspace_id = :ws AND r.id = :id AND r.current_version_id IS NULL"""
)


def _source(
    w: jobs.Writes,
    ws: UUID,
    ingestion: UUID,
    raw: Mapping[str, Any],
    capture: str,
    item: Any,
    resource: UUID,
    state: str,
) -> None:
    w.execute(
        text(
            """INSERT INTO resource_sources(workspace_id, resource_id, ingestion_id, source_url, capture_method,
                                            raw_input)
               VALUES (:ws, :resource, :ingestion, :url, :capture, :raw_input)"""
        ),
        {
            "ws": ws,
            "resource": resource,
            "ingestion": ingestion,
            # the page it was captured from when the request names one, else the item's link (F09)
            "url": raw.get("source_url") or item.input_url,
            "capture": capture,
            "raw_input": str(raw.get("input_text") or ""),
        },
    )
    w.execute(
        text("UPDATE ingestion_items SET state = :state, resource_id = :resource WHERE id = :id"),
        {"state": state, "resource": resource, "id": item.id},
    )


DOT_SEGMENT = re.compile(r"(?:\.|%2e){1,2}", re.IGNORECASE)  # "." or "..", written plainly or escaped
NAME_ROOM = 100  # tags.normalized_name's length (database/001_initial.sql)
# the pages of a GitHub repository a link may open besides its own (docs/11 A02: anchors kept as evidence), as the
# third segment of its path; any other third segment is no repository's page (marketplace/actions/<name>, say)
REPO_PAGES = frozenset(
    {
        "tree", "blob", "raw", "blame", "commit", "commits", "compare", "issues", "pull", "pulls", "wiki", "releases",
        "tags", "branches", "actions", "discussions", "projects", "security", "pulse", "graphs", "network",
        "stargazers", "watchers", "forks", "labels", "milestones", "deployments", "packages", "activity",
    }
)  # fmt: skip
# GitHub's own namespaces, which are no owner's: links.GITHUB_RESERVED and more; a page there is no repository's
GITHUB_SITE = links.GITHUB_RESERVED | frozenset(
    {
        "codespaces", "apps", "notifications", "organizations", "enterprise", "enterprises", "readme", "trending",
        "security", "new", "account", "dashboard", "signup", "logout", "join", "site", "team", "copilot", "solutions",
        "resources", "partners", "stars", "watching", "events", "issues", "pulls", "discussions", "sessions", "contact",
        "customer-stories", "mobile", "home",
    }
)  # fmt: skip
DIGESTED = re.compile(rf".{{{NAME_ROOM - 65}}}~[0-9a-f]{{64}}", re.DOTALL)  # tag_key's form for a name too long


def identity(link: str) -> str | None:
    """The URL a link's resource is known by in its workspace (docs/11 A02, A03), or None for a link without one, which
    makes a resource of its own each time; never a reason for the save to fail.

    Any http(s) link is itself, conservatively normalised (links.canonical_url, which refuses what it cannot take as
    written, control characters included), its host as the address it is saved under has it (links.openable: IDNA
    without transitional mapping, so faß.example stays itself), its path, query and fragment as written (a signed
    query keeps its bytes, docs/11 A10). A host that normalising changes from the saved address's (one openable
    leaves as written, say) gives no identity: the link would otherwise be known by another site's address.

    A GitHub link is its repository, https://github.com/<owner>/<name> lower-cased, without .git (its repository_id is
    T004's), only where nothing else can be meant: no query, no fragment, no dot segment, an owner that is not one of
    GitHub's own namespaces, and a path that is the repository's own or one of its pages (REPO_PAGES). Any other GitHub
    page is known by its own link: at worst it is not merged with its repository, never merged with something else.
    In git's SCP form only a GitHub repository, exactly owner/name, has one."""
    try:
        return _identity(link)
    except ValueError:
        return None


def _identity(link: str) -> str | None:
    if any(ord(c) < 32 or ord(c) == 127 for c in link):
        return None  # canonical_url refuses these as written (openable would escape them)
    scp = links.SCP.fullmatch(link)
    if scp is not None:  # git's SCP form: the path as written (links.SCP keeps one .git out of its group)
        segments = link.split(":", 1)[1].split("/")
        host = scp.group(1).lower().removesuffix(".")  # the root dot, one at most
        repository = _repository(host, None, segments) if len(segments) == 2 else None
        return None if repository is None else f"https://github.com/{repository}"
    raw, opened = urlsplit(link), urlsplit(links.openable(link))
    host = (opened.hostname or "").removesuffix(".")
    url = links.canonical_url(urlunsplit((raw.scheme, opened.netloc, raw.path, raw.query, raw.fragment)))
    parts = urlsplit(url)
    if parts.hostname != host.lower():
        return None
    segments = parts.path.removeprefix("/").removesuffix("/").split("/")  # an empty segment stays, and fails
    if (
        not parts.query
        and not parts.fragment
        and (len(segments) == 2 or (len(segments) > 2 and segments[2] in REPO_PAGES))
    ):
        repository = _repository(parts.hostname, parts.port, segments)
        if repository is not None:
            return f"https://github.com/{repository}"
    return url


def _repository(host: str | None, port: int | None, segments: list[str]) -> str | None:
    """owner/name of the GitHub repository a link's host, port and path segments (as written) are, lower-cased, one
    .git dropped, each checked once that is done; None if it is no repository's: another host or a port (no evidence
    of the same), a dot segment, GitHub's own namespace, or a name not plainly one (empty, a dot segment, .git again:
    the link is then known by itself, and the identity stays what it is when worked out again)."""
    if host != "github.com" or port is not None or len(segments) < 2:
        return None
    if any(DOT_SEGMENT.fullmatch(segment) for segment in segments):
        return None
    if not (segments[0].isascii() and segments[1].isascii()):  # lower() would make some letters ASCII (K is k)
        return None
    owner, name = segments[0].lower(), segments[1].lower().removesuffix(".git")
    if owner in GITHUB_SITE or not links.OWNER.fullmatch(owner):
        return None
    if name in ("", ".", "..") or name.endswith(".git") or not links.REPO.fullmatch(name):
        return None
    return f"{owner}/{name}"


def _merge(
    w: jobs.Writes, ws: UUID, ingestion: UUID, resource: UUID, made: Mapping[str, Any], options: Mapping[str, Any]
) -> None:
    """The resource a link already has, given what this save brings (docs/02 section 2.3, docs/06 section 3): its note
    after what is there unless it is there already as a whole (nothing is overwritten); read later when asked, again if
    it was read; back in the library (saved) whatever state it was in, deleted, archived or only discovered, as the
    prototype does (design/web/app.js); an AI policy no looser for this save's content or the resource's
    (merged_policy); its revision up, as for any change, and its user revision too unless this save made it and is its
    one source (a link or file named again in the save that made it: no user's change, so a cancel of the save still
    trashes it, ADR-083 point 2, R7-02); its times those of this statement, after the row's lock (now() is the
    transaction's start, which may come before the resource was made)."""
    held = w.execute(  # the row first, locked: merges of one resource take turns
        text("SELECT id FROM resources WHERE workspace_id = :ws AND id = :id FOR UPDATE"), {"ws": ws, "id": resource}
    ).one()
    row = w.execute(text(policy.READ_POLICIES), {"ws": ws, "ids": [held.id]}).one()
    this_save = uuid.uuid4()  # this save's own policy, worked out as if it made a resource of its own
    effective = policy.effective_from_rows(
        [
            (row.id, row.type, row.ai_policy, row.preferences),
            (this_save, made["type"], options.get("ai_policy", "inherit"), row.preferences),
        ],
        {row.id, this_save},
    )
    merged = merged_policy(
        row.ai_policy,
        options.get("ai_policy", "inherit"),
        effective[row.id],
        effective[this_save],
        made["type"] == row.type,
    )
    w.execute(
        text(
            """UPDATE resources SET updated_at = statement_timestamp(), deleted_at = NULL,
                      revision = revision + 1,
                      user_revision = user_revision + CASE WHEN EXISTS (
                              SELECT 1 FROM resource_sources s WHERE s.workspace_id = :ws AND s.resource_id = :id
                                                                 AND s.ingestion_id = :ingestion)
                          AND NOT EXISTS (
                              SELECT 1 FROM resource_sources s WHERE s.workspace_id = :ws AND s.resource_id = :id
                                                                 AND s.ingestion_id IS DISTINCT FROM :ingestion)
                          THEN 0 ELSE 1 END,
                      library_state = 'saved',
                      ai_policy = :merged,
                      read_later_at = CASE WHEN :later AND (read_later_at IS NULL OR read_later_done_at IS NOT NULL)
                                           THEN statement_timestamp() ELSE read_later_at END,
                      read_later_done_at = CASE WHEN :later THEN NULL ELSE read_later_done_at END,
                      user_note = CASE
                          WHEN :note = '' OR position(:block IN E'\\n\\n' || user_note || E'\\n\\n') > 0
                              THEN user_note
                          WHEN user_note = '' THEN :note
                          ELSE user_note || E'\\n\\n' || :note END
               WHERE workspace_id = :ws AND id = :id"""
        ),
        {
            "ws": ws,
            "id": resource,
            "ingestion": ingestion,
            "merged": merged,
            "later": bool(options.get("read_later", False)),
            "note": made["note"],
            "block": f"\n\n{made['note']}\n\n",
        },
    )


def merged_policy(stored: str, asked: str, old: policy.Effective, new: policy.Effective, same_type: bool) -> str:
    """The resource's ai_policy once a save's content joins it: no looser for either side's content, now or after a
    preference changes. Content saved without an explicit choice gets no explicit grant from the other's (ADR-028:
    explicit_per_resource sends remote only what a resource itself allows); an explicit private choice stays explicit;
    both on inherit stay so unless this save's type is kept stricter now, which is then made explicit. A save on
    inherit whose type is not the resource's cannot be stood for by the resource's inherit (another type's preference):
    the result is then explicit, and private at least (local_only), whatever the preferences say now (D14)."""

    def stricter(a: str, b: str) -> str:
        return a if policy.STRICTNESS[a] >= policy.STRICTNESS[b] else b

    if asked == "inherit" and not same_type:
        return stricter(stricter(old.policy, new.policy), "local_only")
    if asked == "inherit" and stored == "inherit":
        return new.policy if policy.STRICTNESS[new.policy] > policy.STRICTNESS[old.policy] else "inherit"
    if asked == "inherit":
        return "inherit" if stored == "remote_allowed" else stricter(stored, new.policy)
    if stored == "inherit":
        return "inherit" if asked == "remote_allowed" else stricter(asked, old.policy)
    return stricter(stored, asked)


def tag_key(name: str) -> str:
    """A tag's normalized name: NFKC, case folded, the spaces around it dropped. One too long for the column (NFKC and
    folding can lengthen a name the API allows) keeps its first characters and the SHA-256 of all of it: never cut so
    that two tags become one. A name that reads like such a key is written as one too, so the two kinds never meet."""
    normal = unicodedata.normalize("NFKC", name).casefold().strip()  # NFKC can make a space of its own
    if len(normal) <= NAME_ROOM and not DIGESTED.fullmatch(normal):
        return normal
    return f"{normal[: NAME_ROOM - 65]}~{hashlib.sha256(normal.encode()).hexdigest()}"


def _tag(w: jobs.Writes, ws: UUID, resources: list[UUID], names: list[str]) -> None:
    """The save's tags on its resources, the user's (its text's, then its request's): one tag per normalized name,
    shown as it was first written, taken in the order of their normalized names, after every item is made, so that two
    saves never wait on each other's tags or aliases in turn. A resource's tag from AI of the same key goes: the user's
    stands for it (ADR-044 point 3). The resources are locked first, in id order, as the intent job locks them before
    it stores the AI's (suggest._store): a merge has its resource locked already, one made here is no one else's yet."""
    first: dict[str, str] = {}
    for name in names:
        key = tag_key(name)
        if key:
            first.setdefault(key, name)  # shown as first written, spaces and all
    if first:
        w.execute(
            text("SELECT id FROM resources WHERE workspace_id = :ws AND id = ANY(:ids) ORDER BY id FOR UPDATE"),
            {"ws": ws, "ids": sorted(set(resources))},
        )
    for key in sorted(first):
        w.execute(
            text(
                """INSERT INTO tags(workspace_id, name, normalized_name) VALUES (:ws, :name, :key)
                   ON CONFLICT (workspace_id, normalized_name) DO NOTHING"""
            ),
            {"ws": ws, "name": first[key], "key": key},
        )
        for resource in sorted(set(resources)):
            w.execute(
                text(
                    """INSERT INTO resource_tags(workspace_id, resource_id, tag_id, assignment_source)
                       SELECT :ws, :resource, id, 'user' FROM tags WHERE workspace_id = :ws AND normalized_name = :key
                       ON CONFLICT DO NOTHING"""
                ),
                {"ws": ws, "resource": resource, "key": key},
            )
            w.execute(
                text(
                    """DELETE FROM resource_tags r USING tags t
                       WHERE r.workspace_id = :ws AND r.resource_id = :resource AND r.assignment_source = 'ai'
                         AND t.workspace_id = :ws AND t.id = r.tag_id AND t.normalized_name = :key"""
                ),
                {"ws": ws, "resource": resource, "key": key},
            )


# Bot webhooks whose credential is in their path, of the services docs/33's reminder channels name (ADR-044 point 3):
# a host, its subdomains too, and what the webhook's path starts with there, lowercased (None: any path), versioned
# API paths too (Discord's /api/v10/webhooks/).
WEBHOOKS: dict[str, re.Pattern[str] | None] = {
    "hooks.slack.com": None, "api.telegram.org": None, "oapi.dingtalk.com": None, "qyapi.weixin.qq.com": None,
    "open.feishu.cn": re.compile("/open-apis/bot/"), "open.larksuite.com": re.compile("/open-apis/bot/"),
    "discord.com": re.compile(r"/api(?:/v[0-9]+)?/webhooks/"),
    "discordapp.com": re.compile(r"/api(?:/v[0-9]+)?/webhooks/"),
}  # fmt: skip


SCHEME = re.compile(r"(?i:https?):[/\\]*")  # as a browser reads one: any slashes or backslashes after it, or none
QUERY = re.compile("[?#]")


def _written(input_text: str) -> list[str]:
    """Every http(s) URL as written, one from each scheme with something after it, to the first character no link
    holds: a nested one too (a redirect's target in its query), in the text and in it unescaped once (%3A%2F%2F). A
    Markdown link's target ends where the save reads it to end (`links.target_end`: two links side by side are two,
    R3-02); its label that is a URL ends where the label does ("]("). In a Markdown autolink's target, one from each
    scheme runs to the target's end: it may hold spaces that end a link in a sentence (U+00A0, re-checks 3, 4). The
    targets are the text's and the text's unescaped once, and the text's each unescaped once within its own bounds (the
    text unescaped whole may end one at a %20, re-check 5): none unescaped twice (slice 4 R1-01)."""
    written = [auto.group()[1:-1] for auto in AUTOLINK.finditer(input_text)]
    unescaped = [auto.group()[1:-1] for auto in AUTOLINK.finditer(unquote(input_text))]
    found = [
        target[scheme.start() :]
        for target in (*written, *map(unquote, written), *unescaped)
        for scheme in SCHEME.finditer(target)
        if scheme.end() < len(target)
    ]
    for source in (input_text, unquote(input_text)):
        for scheme in SCHEME.finditer(source):
            start = scheme.start()
            if scheme.end() == len(source) or links.HARD_STOP.match(source, scheme.end()):
                continue  # a scheme alone is no URL
            end = links.target_end(source, start) if source[start - 2 : start] == "](" else None
            if end is None:
                stop = links.HARD_STOP.search(source, start)
                end = stop.start() if stop else len(source)
                if source[start - 1 : start] == "[" and (label := source.find("](", start, end)) != -1:
                    end = label
            found.append(source[start:end])
    return list(dict.fromkeys(found))


# HTML markup (a tag, a comment, a declaration, a processing instruction) or a character reference: what a browser or
# a Markdown renderer reads in such a text, and so the links in it, is not the text as written (an href's &amp; or
# &quot;, a CDATA a browser reads as a bogus comment, &#127; dropped from a host): the text cannot be checked whole,
# and is not asked about (ADR-044 point 3, re-check 1). A Markdown autolink <https://...> is no tag (CommonMark: a
# scheme of 2 to 32 characters, then anything but ASCII controls, the space and angle brackets: U+00A0 it may hold,
# re-check 3); any other "<" and a letter starts one, as in HTML, whatever the name holds (<x-card.v2>: re-check 2).
AUTOLINK = re.compile(r"<[A-Za-z][A-Za-z0-9+.-]{1,31}:[^\x00-\x20\x7f<>]*>")
TAG = re.compile(r"</?[A-Za-z]|<[!?]")
NUMERIC_REFERENCE = re.compile(r"&#(?:[0-9]|[xX][0-9A-Fa-f])")
NAMED_REFERENCE = re.compile(r"&([A-Za-z][A-Za-z0-9]*)(;?)")


def _marked_up(input_text: str) -> bool:
    """Whether the text has HTML markup or a character reference (see AUTOLINK): a named one as HTML5's table has
    it, with its semicolon, or a name the table takes without one (&copy, &amp, &reg in &region), a name it has not
    (&buffer;) being text (re-check 2)."""
    if TAG.search(AUTOLINK.sub(" ", input_text)) or NUMERIC_REFERENCE.search(input_text):
        return True
    for found in NAMED_REFERENCE.finditer(input_text):
        name, semicolon = found.groups()
        if semicolon and f"{name};" in html5:
            return True
        if any(name[:length] in html5 for length in range(1, len(name) + 1)):  # a legacy name: no semicolon needed
            return True
    return False


def _browsed(link: str) -> str:
    """An http(s) link as a browser reads it (the URL standard, for its special schemes): whatever slashes and
    backslashes follow the scheme, none too, are "//", and a backslash before the query or the fragment is a slash."""
    scheme = SCHEME.match(link)
    if scheme is None:
        return link
    rest = link[scheme.end() :]
    query = QUERY.search(rest)
    cut = query.start() if query else len(rest)
    return f"{link[: scheme.end()].partition(':')[0].lower()}://{rest[:cut].replace(chr(92), '/')}{rest[cut:]}"


def _resolved(path: str) -> str:
    """A path as a browser opens it (the URL standard): its "." and ".." segments, escaped (%2e) or not, resolved."""
    kept: list[str] = []
    segments = path.split("/")[1:]
    for at, segment in enumerate(segments):
        dots = segment.lower().replace("%2e", ".")
        if dots in (".", ".."):
            if dots == ".." and kept:
                kept.pop()
            if at == len(segments) - 1:
                kept.append("")  # the directory it leaves: /a/b/.. is /a/
        else:
            kept.append(segment)
    return "/" + "/".join(kept)


def _askable(input_text: str) -> bool:
    """Whether a model may be asked about the text (ADR-044 point 3): a short input as docs/32 has it, the only one
    checked whole, no longer as written than a short one may be (docs/32 counts neither blank lines nor the spaces at
    its ends; the model copies them all), in which detect_secret finds no signal, strong or weak (a long text is looked
    at for private-key blocks only), with no HTML markup or character reference (`_marked_up`), and no link carries a
    credential (`_credentialed`)."""
    if not input_text or len(input_text) > LIMITS["secret_short_max_chars"] or _marked_up(input_text):
        return False
    found = detect_secret(input_text)
    if not found["short"] or found["strength"] is not None:
        return False
    spans = [input_text[start:end] for start, end in links.link_spans(input_text)]
    # every URL as written too: a Markdown link's label, a redirect's target, is no link the save reads, yet goes to
    # the model with the text
    return not any(_credentialed(link) for link in [*spans, *_written(input_text)])


def _credentialed(link: str) -> bool:
    """Whether a link carries a credential, opened as the save opens it: user information, a field of its query or
    fragment named as a signature's (`links.SIGNED`) or a key's (`names_a_key`), or a bot webhook's path (`WEBHOOKS`).
    detect_secret sees no signal in it, yet whoever has it may read or post with it. A link that cannot be read is
    taken as one, and so is one without a host a browser reaches (R3-01). A webhook's path is read as written and as a
    browser resolves it."""
    browsed = _browsed(link)
    opened = links.openable(browsed)
    try:
        parts = urlsplit(opened)
    except ValueError:
        return True
    # the host as written, before openable takes an IP literal's brackets off (R5-01); a git@ address has one opened
    host = (links.reached_host(browsed if SCHEME.match(browsed) else opened) or "").rstrip(".")
    if not host or "@" in parts.netloc:
        return True
    names = {unquote(pair.split("=", 1)[0]) for part in (parts.query, parts.fragment) for pair in part.split("&")}
    if any(name.lower() in links.SIGNED or names_a_key(name) for name in names):
        return True
    for listed, path in WEBHOOKS.items():
        if host == listed or host.endswith(f".{listed}"):
            return path is None or any(path.match(seen.lower()) for seen in (parts.path, _resolved(parts.path)))
    return False


def _all_made(w: jobs.Writes, ws: UUID, ingestion: UUID) -> bool:
    """Whether every item of the save was made or merged: an item without a resource keeps its link from the model's
    routing, so a save with one gets no suggested tags (ADR-044 point 3)."""
    return not w.execute(
        text(
            """SELECT EXISTS (SELECT 1 FROM ingestion_items
                              WHERE workspace_id = :ws AND ingestion_id = :id AND resource_id IS NULL)"""
        ),
        {"ws": ws, "id": ingestion},
    ).scalar_one()


def _ingest(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    ingestion = UUID(str(job.payload["ingestion_id"]))
    return worker.Done(write=lambda w: _make(w, job.workspace_id, ingestion))


HANDLERS: Mapping[str, worker.Handler] = {INGEST: worker.Handler(_ingest)}
