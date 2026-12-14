"""The extract stage (T007 slice 5, ADR-058): a fetched page's original cleaned into its resource's first content
version.

The fetch job queues one extract job (queue) in the write-back that keeps a page's original, and leaves the page's
item processing: the extract job ends it, succeeded whatever comes of the extraction (its link and original are
there), so the receipt follows the save until the page is read (ADR-058 point 2). An attempt:

1. reads the resource: one gone, no longer an article, pointing at another original, or with a content version
   already, is not extracted (one in the trash is: it may be restored), and only the item ends;
2. looks for the version of the same original, parser and pipeline (docs/09 section 4): a validated one is made
   current with no child; one not validated holds the key a new one would take, and the job fails
   (version_not_validated);
3. reads the original (storage.read: its size and hash checked) and hands it to the parsing child's `extract` entry
   (app.content.sandbox; ADR-055 to ADR-057), outside any transaction;
4. makes the document of the child's answer, its source the record's as the parent reads it from the original it
   checked (page.read_record: the URI the final request was for, a lone % in it written %25, and WARC-Date as the
   time it was captured; the child's must be the same; its media type a page's) with the resource's source kind, and
   checks it whole (canonical.checked), its images none the stage archived, and the cleaning report as ADR-056 point 4
   has it, nothing in either that jsonb cannot hold: the child's answer is not trusted;
5. ends. The version is written (validated, by the parser), the original its source artifact, and made the resource's
   current one, the resource ready and titled by the page (ADR-059: when its title is still the link the save gave
   it), and its structure job queued, by who saved the page (app.structuring, ADR-062); a page with less body than
   SHORT_CHARS is kept as a link instead, no version written, while its item is still
   processing, no save of it named it an article and no version of it was written meanwhile (ADR-060; a version
   there, made current at step 2, is not counted: the stage writes one only for a page long enough or saved as an
   article), its AI policy kept as strict as it was (ADR-060 point 7). The item ends, in the transaction that ends
   the job: the save's row first (the order a fetch and a cancel take), the workspace's FOR SHARE (the members'
   preferences, which a page kept as a link takes its policy from: policy.HOLD_PREFERENCES), then the resource's,
   which is checked again under its lock, and a version there read under its own. A child out of time
   (PARSER_TIMEOUT) and a store that cannot be read are tried again; any other failure fails the job with its code,
   and an extraction failed for good leaves the resource failed (when_failed), its link and original kept, and ends
   the item.

The lease lost (the `lost` event: the database may still hold it), nothing is written: the attempt is dropped whatever
it came to (an error it raised too), and a write-back that sees it last, under the locks it waited for (the job's row
the last of them), rolls back (ADR-058 point 4).
"""

import json
import re
import threading
from collections.abc import Callable, Mapping
from importlib.metadata import version
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app import jobs, pipeline, storage, structuring, worker
from app.ai import policy
from app.config import AppConfig
from app.content import canonical, extract, page, sandbox
from app.content.canonical import Invalid
from app.db import WORKSPACE_SETTING, RuntimeRoleError

EXTRACT = "extract"
EXTRACT_VERSION = 1  # the dedupe key's pipeline version (docs/09 section 3), and the parser's
PARSER_VERSION = f"extract/{EXTRACT_VERSION} bs4/{version('beautifulsoup4')}"
PIPELINE_VERSION = "rules/1"  # cleaning by rules alone: no model's structure operations yet
WALL_S = sandbox.WALL_S
RETRIED = frozenset({"PARSER_TIMEOUT"})
STORAGE_UNAVAILABLE = "storage_unavailable"
ORIGINAL_UNAVAILABLE = "original_unavailable"
ORIGINAL_CORRUPT = "original_corrupt"
NOT_VALIDATED = "version_not_validated"
OUTPUT = "PARSER_OUTPUT"  # an answer that is not what the entry gives (sandbox.answer's code for it)
ANSWER = frozenset(
    {"url", "captured_at", "encoding", "title", "language", "author", "published_at", "blocks", "report"}
)  # what child._extract answers
REPORT = frozenset({"removed", "removed_more", "folded"})  # the cleaning report (ADR-056 point 4)
# docs/09 2.0: a page with less body than this, in characters, is kept as a link (Readability's charThreshold; ADR-060)
SHORT_CHARS = 500
REMOVAL = frozenset({"rule", "locator", "chars"})
LOCATOR_MAX = 2048  # extract keeps a locator's last 2048 characters (ADR-056 point 6, as an origin's)
RULES = frozenset({f"tag:{name}" for name in extract.DROPPED - extract.SILENT} | {"hidden", "advertising",
                                                                                   "tracking_pixel"})  # fmt: skip

RESOURCE = """SELECT type, source_artifact_id, current_version_id, source_kind FROM resources
              WHERE workspace_id = :ws AND id = :id"""
READ = text(RESOURCE)
LOCK_RESOURCE = text(RESOURCE + " FOR UPDATE")
LINK = text("SELECT input_url FROM ingestion_items WHERE workspace_id = :ws AND id = :id")  # as written
# Who saved the item's page (its save's creator: the structure job's calls are theirs), and that save (the structure
# job is one of its jobs, cancelled with it: ADR-062); none for a cancelled save (its extraction an administrator
# retried after the cancel: R5-F01).
SAVER = text(
    """SELECT g.created_by, g.id FROM ingestion_items i
       JOIN ingestions g ON g.workspace_id = i.workspace_id AND g.id = i.ingestion_id
       WHERE i.workspace_id = :ws AND i.id = :id AND g.state <> 'cancelled'"""
)
# Whether the page may still be kept as a link (ADR-060 points 2 and 3), read under the save's and the resource's locks:
# its item still processing (its save not ended: an administrator's retry after that reads it as an article, ADR-058
# point 3) and no save of the resource naming it an article, one merged into it while it was read too.
LINKABLE = text(
    f"""SELECT i.state = 'processing' AND NOT {policy.NAMED_ARTICLE}
        FROM ingestion_items i JOIN resources r ON r.workspace_id = i.workspace_id AND r.id = :resource
        WHERE i.workspace_id = :ws AND i.id = :item"""  # noqa: S608
)
# A version's title and source address, each only when it is a JSON string (->> writes any other value as text).
TITLED = text(
    """SELECT CASE WHEN jsonb_typeof(canonical_ast->'title') = 'string' THEN canonical_ast->>'title' END AS title,
              CASE WHEN jsonb_typeof(canonical_ast->'source'->'url') = 'string' THEN canonical_ast->'source'->>'url'
              END AS url
       FROM content_versions WHERE workspace_id = :ws AND id = :id"""
)
CUT_ESCAPE = re.compile(r"%[0-9A-Fa-f]?\Z")  # what is left of an escape a title cut at its length split
# A run again of the same original, parser and pipeline uses the version there (docs/06: the same content reuses it).
ADD_VERSION = text(
    """INSERT INTO content_versions(workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash,
                                   source_hash, parser_version, pipeline_version, cleaning_report, status, author_kind)
       VALUES (:ws, :resource, :artifact, CAST(:ast AS jsonb), :hash, :source, :parser, :pipeline,
               CAST(:report AS jsonb), 'validated', 'parser')
       ON CONFLICT (workspace_id, resource_id, source_hash, parser_version, pipeline_version) DO NOTHING
       RETURNING id"""
)
# The version of an original (by its hash), the parser and the pipeline, whatever its status; the write-back reads it
# under its row's lock, held to the commit: its status is what it makes current.
SAME = """SELECT v.id, v.status FROM content_versions v
          JOIN artifacts a ON a.workspace_id = v.workspace_id AND a.id = :artifact
          WHERE v.workspace_id = :ws AND v.resource_id = :resource AND v.source_hash = a.sha256
            AND v.parser_version = :parser AND v.pipeline_version = :pipeline"""
SAME_VERSION = text(SAME)
LOCK_SAME_VERSION = text(SAME + " FOR SHARE OF v")
ADD_SOURCE = text(
    """INSERT INTO version_artifacts(workspace_id, version_id, artifact_id, role)
       VALUES (:ws, :version, :artifact, 'source') ON CONFLICT DO NOTHING"""
)
# docs/06: a version made current in one transaction, the resource's revision one more, its language the version's
# (none: the resource's as it was), its title the version's when the page gave one (`page`) and the resource's is
# still the one the save gave it (`saved`, ADR-059). Run once the resource's row is locked: its time is after whatever
# that waited for.
MAKE_CURRENT = text(
    """UPDATE resources r SET current_version_id = v.id, processing_state = 'ready', revision = r.revision + 1,
                              content_language = COALESCE(NULLIF(v.canonical_ast->>'language', ''), r.content_language),
                              title = CASE WHEN CAST(:page AS boolean) AND r.title = CAST(:saved AS text)
                                           THEN v.canonical_ast->>'title' ELSE r.title END,
                              updated_at = statement_timestamp()
       FROM content_versions v
       WHERE r.workspace_id = :ws AND r.id = :id AND v.workspace_id = :ws AND v.id = :version"""
)
# A page with too little body (docs/09 2.0, ADR-060): a link, no version; ready, its revision one more, its language
# the page's (none: the resource's as it was), its title the page's as MAKE_CURRENT has it, and its AI policy `pin`
# when one is given (_pinned). Run once the resource's row is locked.
AS_LINK = text(
    """UPDATE resources SET type = 'website', subtype = 'bookmark', processing_state = 'ready', revision = revision + 1,
                            ai_policy = COALESCE(CAST(:pin AS text), ai_policy),
                            content_language = COALESCE(NULLIF(CAST(:language AS text), ''), content_language),
                            title = CASE WHEN CAST(:page AS boolean) AND title = CAST(:saved AS text)
                                         THEN CAST(:title AS text) ELSE title END,
                            updated_at = statement_timestamp()
       WHERE workspace_id = :ws AND id = :id"""
)
FAIL_RESOURCE = text(
    """UPDATE resources SET processing_state = 'failed', updated_at = statement_timestamp()
       WHERE workspace_id = :ws AND id = :id AND current_version_id IS NULL AND processing_state = 'partial'"""
)


def _failed(w: jobs.Writes, ws: UUID, payload: Mapping[str, Any], code: str) -> None:
    """An extraction failed for good (its own failure, its attempts used up, its handler raising each time): the
    resource has no body it can show, so it is failed while it still has no version (docs/09 section 2); its item ends
    succeeded, its link and original there."""
    item, resource = UUID(str(payload["item_id"])), UUID(str(payload["resource_id"]))
    pipeline.lock_save(w, ws, item)
    w.execute(LOCK_RESOURCE, {"ws": ws, "id": resource})  # first: its time is after whatever this waited for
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


def _ended(ws: UUID, item: UUID, resource: UUID, held: Callable[[jobs.Writes], None]) -> jobs.WriteBack:
    """The item ended with no version written: succeeded, its link and original there."""

    def write(w: jobs.Writes) -> None:
        pipeline.end_fetch(w, ws, item, resource, blocked=False)
        held(w)

    return write


def _held(job: jobs.Claimed, lost: threading.Event) -> Callable[[jobs.Writes], None]:
    """A write-back's last check: the job's row taken (jobs takes it next, after the write-back, and then waits for no
    other row), the lease lost, the write-back rolls back (LeaseLost: the worker writes nothing)."""

    def check(w: jobs.Writes) -> None:
        w.execute(jobs.LOCK, {"id": job.id, "ws": job.workspace_id})
        if lost.is_set():
            raise jobs.LeaseLost("lease lost while the write-back waited")

    return check


def _scope(conn: Connection, ws: UUID) -> None:
    conn.execute(text("SELECT set_config(:name, :ws, true)"), {"name": WORKSPACE_SETTING, "ws": str(ws)})


def document(found: Any, kind: str, record: page.Captured) -> tuple[dict[str, Any], dict[str, Any]]:
    """The child's answer as a document checked whole (canonical.checked), and the cleaning report with the encoding;
    Invalid with PARSER_OUTPUT for an answer not of the entry's shape (its source not the record's, its report not as
    ADR-056 point 4 has it, its images not extract's, U+0000 or a lone surrogate anywhere: jsonb cannot hold them),
    with the check's code for a document that fails it. The source is the record's (`record`, read by the parent from
    the original it checked)."""
    if (
        record.media_type not in page.HTML  # the child's NOT_HTML: an answer for it is a lie
        or not isinstance(found, dict)
        or set(found) != ANSWER
        or type(found["encoding"]) is not str
        or found["encoding"] not in page.ENCODINGS
        or (found["url"], found["captured_at"]) != (record.url, record.captured_at)
    ):
        raise Invalid(OUTPUT)
    source = {"kind": kind, "url": page.source_uri(record.url), "author": found["author"],
              "published_at": found["published_at"], "captured_at": record.captured_at}  # fmt: skip
    made = {"schema_version": "1.0", "title": found["title"], "language": found["language"], "source": source,
            "blocks": found["blocks"]}  # fmt: skip
    if not _storable(made) or not _storable(found["report"]):  # first: a lone surrogate fails the check too
        raise Invalid(OUTPUT)
    canonical.checked(made)
    if not _reported(found["report"], made) or not _unarchived(made):
        raise Invalid(OUTPUT)
    return made, {**found["report"], "encoding": found["encoding"]}


def _reported(report: Any, made: dict[str, Any]) -> bool:
    """Whether `report` is a cleaning report as ADR-056 point 4 has it: each removal (at most REPORT_MAX) a rule the
    cleaning records, a locator, a count of characters; how many more were removed, when the list is full; the ids of
    the document's folded blocks, in its order, each a paragraph with attrs.folded true (ADR-056 point 10)."""
    if type(report) is not dict or set(report) != REPORT:
        return False
    removed, more = report["removed"], report["removed_more"]
    if type(removed) is not list or len(removed) > extract.REPORT_MAX or type(more) is not int or more < 0:
        return False
    if more and len(removed) < extract.REPORT_MAX:
        return False
    for removal in removed:
        if type(removal) is not dict or set(removal) != REMOVAL:
            return False
        rule, locator, chars = removal["rule"], removal["locator"], removal["chars"]
        if type(rule) is not str or rule not in RULES or type(locator) is not str:
            return False
        if not 0 < len(locator) <= LOCATOR_MAX or type(chars) is not int or chars < 0:
            return False
    folded = []
    for block in canonical.walk(made["blocks"]):
        if "folded" in block["attrs"]:
            if block["attrs"]["folded"] is not True or block["type"] != "paragraph":
                return False  # only a paragraph folds, as extract marks it
            folded.append(block["id"])
    return bool(report["folded"] == folded)


def _unarchived(made: dict[str, Any]) -> bool:
    """Whether each image of the document is as extract makes it: missing, naming no artifact. The stage archives none;
    one that names an artifact would name one no version_artifacts row holds (docs/06)."""
    return all(
        block["attrs"]["image_state"] == "missing" and block["attrs"]["artifact_id"] is None
        for block in canonical.walk(made["blocks"])
        if block["type"] == "image"
    )


def _storable(value: Any) -> bool:
    """Whether jsonb holds `value` (JSON as json.loads gives it): no U+0000 and no lone surrogate (json.loads gives one
    for its escape; UTF-8 cannot write it) in any of its strings, keys too."""
    stack = [value]
    while stack:
        node = stack.pop()
        if isinstance(node, str):
            if "\x00" in node or not _utf8(node):
                return False
        elif isinstance(node, dict):
            stack.extend(node)
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return True


def _utf8(value: str) -> bool:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _kept(
    ws: UUID,
    item: UUID,
    resource: UUID,
    artifact: UUID,
    keep: Callable[[jobs.Writes], None],
    held: Callable[[jobs.Writes], None],
) -> jobs.WriteBack:
    """The resource given its body (`keep`: a version made current, or the page kept as a link) when it still wants it
    (wanted); the item ends either way. The members' preferences are held before the resource's row is locked
    (policy.HOLD_PREFERENCES): a page kept as a link takes its policy from them (_pinned)."""

    def write(w: jobs.Writes) -> None:
        pipeline.lock_save(w, ws, item)
        w.execute(policy.HOLD_PREFERENCES, {"ws": ws})
        if wanted(w.execute(LOCK_RESOURCE, {"ws": ws, "id": resource}).one_or_none(), artifact):
            keep(w)
        pipeline.end_fetch(w, ws, item, resource, blocked=False)
        held(w)

    return write


def _current(
    ws: UUID, item: UUID, resource: UUID, artifact: UUID, version: Callable[[jobs.Writes], UUID]
) -> Callable[[jobs.Writes], None]:
    """The version (`version` writes or finds it) made the resource's current one, the original its source, and its
    structure job queued by who saved the page, a job of that save (the next stage, ADR-062; none when the save is
    gone or cancelled)."""

    def keep(w: jobs.Writes) -> None:
        current = version(w)
        w.execute(ADD_SOURCE, {"ws": ws, "version": current, "artifact": artifact})
        w.execute(MAKE_CURRENT, {"ws": ws, "id": resource, "version": current, **_titles(w, ws, item, current)})
        saver = w.execute(SAVER, {"ws": ws, "id": item}).one_or_none()
        if saver is not None:
            structuring.queue(w, ws, resource, current, saver.created_by, saver.id)

    return keep


def _short(
    ws: UUID, item: UUID, resource: UUID, artifact: UUID, made: dict[str, Any], version: Callable[[jobs.Writes], None]
) -> Callable[[jobs.Writes], None]:
    """A page with too little body (ADR-060 point 2), under the save's and the resource's locks: kept as a link
    (_as_link) while it may still be (LINKABLE) and no version of the original, parser and pipeline is there (one
    written since the attempt looked); otherwise given its version as an article is (`version`: _current, which uses a
    validated one written meanwhile and tries again on one that is not, ADR-058 point 6)."""
    link = _as_link(ws, item, resource, made)

    def keep(w: jobs.Writes) -> None:
        linkable = w.execute(LINKABLE, {"ws": ws, "item": item, "resource": resource}).scalar_one_or_none()
        if linkable and w.execute(SAME_VERSION, _same(ws, resource, artifact)).one_or_none() is None:
            link(w)
        else:
            version(w)

    return keep


def _as_link(ws: UUID, item: UUID, resource: UUID, made: dict[str, Any]) -> Callable[[jobs.Writes], None]:
    """The page kept as a link (ADR-060): no version, the resource a website's bookmark, titled by the page as a
    version would title it (ADR-059), its AI policy no looser than it was (_pinned)."""

    def keep(w: jobs.Writes) -> None:
        title = made["title"]
        w.execute(
            AS_LINK,
            {"ws": ws, "id": resource, "language": made["language"], "title": title, "saved": _saved(w, ws, item),
             "page": _paged(title, made["source"]["url"]), "pin": _pinned(w, ws, resource)},
        )  # fmt: skip

    return keep


def _pinned(w: jobs.Writes, ws: UUID, resource: UUID) -> str | None:
    """The AI policy a page kept as a link is given (ADR-060 point 7), read under the resource's lock, the members'
    preferences held (_kept): while it might stay an article, the policy it inherited was the stricter of an article's
    and a website's (policy.SETTLING); when that is stricter than a website's alone, it is written on it, explicit, as
    merging a save of another type writes one (pipeline.merged_policy): no automatic rule leaves content easier to
    send than before (docs/12 section 3). None: the policy stays as it is (its own, or inherited and no looser as a
    website's)."""
    row = w.execute(text(policy.READ_POLICIES), {"ws": ws, "ids": [resource]}).one()
    had, has = (
        policy.effective_from_rows([(row.id, kind, row.ai_policy, row.preferences, settling)], {row.id})[row.id].policy
        for kind, settling in ((row.type, row.settling), ("website", False))
    )
    return had if policy.STRICTNESS[had] > policy.STRICTNESS[has] else None


def _titles(w: jobs.Writes, ws: UUID, item: UUID, version: UUID) -> dict[str, Any]:
    """MAKE_CURRENT's `saved` (_saved) and `page`, whether the version's title is the page's (ADR-059 point 1). A
    version made current is read as it is (one there, only its status checked)."""
    found = w.execute(TITLED, {"ws": ws, "id": version}).one()
    return {"saved": _saved(w, ws, item), "page": _paged(found.title, found.url)}


def _saved(w: jobs.Writes, ws: UUID, item: UUID) -> str | None:
    """The title the save gave the resource (pipeline._resource: its item's link as written)."""
    link = w.execute(LINK, {"ws": ws, "id": item}).scalar_one_or_none()
    return None if link is None else pipeline.title_of({}, "", link)


def _paged(title: Any, url: Any) -> bool:
    """Whether a document's title is the page's (page_titled): one with no title a resource can take (a JSON string of
    1 to TITLE_MAX characters) or no source address (a JSON string, not empty), as no version this stage writes is,
    titles nothing."""
    fit = isinstance(title, str) and 0 < len(title) <= extract.TITLE_MAX and isinstance(url, str) and url != ""
    return fit and page_titled(title, url)


def page_titled(title: str, url: str) -> bool:
    """Whether a document's title is the page's: not the address cleaning gives a page with neither a title nor a
    heading (ADR-056), which is the record's URI cut to extract.TITLE_MAX characters. `url` is the source's: that URI
    with each lone % written %25 (page.source_uri), so the title is compared written so too. One of the full length is
    the address when it is the source's start; or when it ends in a % or a % and one hex digit the cut split from an
    escape: the title before it is the source's start, and the source goes on there so (its every % starts an escape:
    a lone one is %25)."""
    written = page.source_uri(title)
    if len(title) < extract.TITLE_MAX:
        return written != url
    if url.startswith(written):
        return False
    cut = CUT_ESCAPE.search(title)
    if cut is None:
        return True
    start = page.source_uri(title[: cut.start()])
    return not (url.startswith(start) and url.startswith(cut.group(), len(start)))


def body_length(made: Mapping[str, Any]) -> int:
    """The characters of a checked document's body: every block's text, nested ones too; a container's is its own (a
    quote's words before its first child), its children's are theirs (docs/10 section 8, ADR-056); ADR-060 point 1."""
    return sum(len(block["text"]) for block in canonical.walk(made["blocks"]))


def _content(made: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    return {"ast": json.dumps(made), "hash": canonical.document_hash(made), "report": json.dumps(report)}


def _same(ws: UUID, resource: UUID, artifact: UUID) -> dict[str, Any]:
    return {"ws": ws, "resource": resource, "artifact": artifact, "parser": PARSER_VERSION,
            "pipeline": PIPELINE_VERSION}  # fmt: skip


def _validated(w: jobs.Writes, same: dict[str, Any]) -> UUID:
    """The validated version of the original, parser and pipeline, under the resource's lock and its own (held to the
    commit). One that is not validated (made so after the attempt looked) raises: the attempt is tried again, and the
    next one fails the job (NOT_VALIDATED)."""
    row = w.execute(LOCK_SAME_VERSION, same).one()
    if row.status != "validated":
        raise RuntimeError(f"the version of this original, parser and pipeline is {row.status}")
    return UUID(str(row.id))


def _written(
    ws: UUID, resource: UUID, original: storage.Stored, made: dict[str, Any], report: dict[str, Any]
) -> Callable[[jobs.Writes], UUID]:
    """A version of the checked document (docs/06); one of the same original, parser and pipeline already there (a
    run that raced this one), that one."""

    def write(w: jobs.Writes) -> UUID:
        same = _same(ws, resource, original.id)
        made_id = w.execute(
            ADD_VERSION, same | {"source": original.sha256, **_content(made, report)}
        ).scalar_one_or_none()
        return UUID(str(made_id)) if made_id is not None else _validated(w, same)

    return write


def run(engine: Engine, config: AppConfig, job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    try:
        outcome = _attempt(engine, config, job, lost)
    except RuntimeRoleError:
        raise  # the worker stops on it, wherever it is found
    except Exception as error:
        if lost.is_set():  # no handler_error written for it either (nor, at the last attempt, the job failed)
            return worker.Drop(f"lease lost; the attempt raised {type(error).__name__}")
        raise
    if lost.is_set():  # whatever the attempt came to (a failure too: the database may still hold the lease)
        return worker.Drop("lease lost while the page was read")
    return outcome


def _attempt(engine: Engine, config: AppConfig, job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    ws, held = job.workspace_id, _held(job, lost)
    resource, item = UUID(str(job.payload["resource_id"])), UUID(str(job.payload["item_id"]))
    artifact = UUID(str(job.payload["artifact_id"]))
    with engine.begin() as conn:
        _scope(conn, ws)
        row = conn.execute(READ, {"ws": ws, "id": resource}).one_or_none()
        if row is None or not wanted(row, artifact):
            return worker.Done(write=_ended(ws, item, resource, held))
        there = conn.execute(SAME_VERSION, _same(ws, resource, artifact)).one_or_none()
        if there is not None:  # made before (docs/09 section 4): used as it is, or none is made
            if there.status != "validated":
                return worker.Fail(NOT_VALIDATED)
            used = _current(ws, item, resource, artifact, lambda w: _validated(w, _same(ws, resource, artifact)))
            return worker.Done(write=_kept(ws, item, resource, artifact, used, held))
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
    try:
        record = page.read_record(data)  # the record's head, as the child read it: a child that read none lied
    except page.NotAPage:
        return worker.Fail(OUTPUT)
    try:
        made, report = document(found, row.source_kind, record)
    except Invalid as wrong:
        return worker.Fail(wrong.code)
    keep = _current(ws, item, resource, artifact, _written(ws, resource, original, made, report))
    if body_length(made) < SHORT_CHARS:
        keep = _short(ws, item, resource, artifact, made, keep)
    return worker.Done(write=_kept(ws, item, resource, artifact, keep, held))


def handler(config: AppConfig, engine: Engine | None = None) -> worker.Handler:
    """The worker's handler of extract jobs; its own engine, as the worker's, unless given."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    return worker.Handler(lambda job, lost: run(calls, config, job, lost))
