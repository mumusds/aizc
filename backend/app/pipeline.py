"""What the worker does with a saved input (docs/09, docs/02 section 2): in M1, the first job of an ingestion turns each
of its items into a resource. The later stages (fetching, cleaning, metadata, tags, de-duplication) belong to the
tasks that add them, each a stage of its own after this one (T002, T004, T006, T007, T009, T011, T060).

An item with a link becomes a resource of the link's kind (classify_url; a type the request names first):
- a code repository: project;
- a video page: website, subtype video (D09: the link, title and summary only);
- a site's root: website, subtype bookmark;
- anything else: article, to be fetched by T006 and T007; until then it is the link.
Its title is the link until a later stage reads the real one (docs/31 section 5: "the link first, then the title");
its note is the text written around the links, with hints.note after it. Its processing state is partial: the link is
saved, what the later stages make of it is not yet there.

An item without a link is the text itself: a note, subtype snippet (docs/02 section 2.2); its title is its first line
(at most TITLE_MAX characters), and its text is the raw input the search reads (T037). It is ready.

Every resource keeps the raw input it came from (resource_sources.raw_input) and the request's AI policy (applied the
first time any model could read it, docs/12 section 3), and goes into Later when options.read_later asks. Its item
then succeeds; the ingestion completes once every item has.
"""

import threading
from collections.abc import Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import text

from app import jobs, links, worker

INGEST = "ingest"
jobs.register(jobs.JobType(INGEST, {"ingestion_id": "uuid"}, frozenset({"ingestion_id"})))
TITLE_MAX = 500  # resources.title's CHECK
NOTE_MAX = 20000  # Hints.note's maxLength
CAPTURE = {"web": "command_bar", "extension": "extension", "cli": "cli", "api": "api", "mcp": "mcp"}
KINDS = {  # classify_url's kind: (type, subtype)
    "project": ("project", None),
    "video": ("website", "video"),
    "website": ("website", "bookmark"),
    "article": ("article", None),
}


def first_job_key(ingestion: UUID) -> str:
    """The dedupe key of an ingestion's first job: one per ingestion (docs/09 section 3)."""
    return f"{INGEST}:{ingestion}"


def _title(value: str) -> str:
    """At most TITLE_MAX characters; a longer one is cut and ends with an ellipsis."""
    return value if len(value) <= TITLE_MAX else value[: TITLE_MAX - 1] + "…"


def _first_line(value: str) -> str:
    return next((line.strip() for line in value.splitlines() if line.strip()), value.strip())


def _resource(raw: Mapping[str, Any], link: str | None) -> dict[str, Any]:
    """The resource an item makes: type, subtype, title, link, note, state."""
    text_in = str(raw.get("input_text") or "")
    hints = raw.get("hints") or {}
    if link is None:
        kind: tuple[str, str | None] = ("note", "snippet")
        title, note, state = _first_line(text_in), "", "ready"
    else:
        kind = KINDS[links.classify_url(link)]
        title, note, state = link, links.note_of(text_in), "partial"
    if hints.get("type_hint"):
        kind = (hints["type_hint"], hints.get("subtype"))
    extra = hints.get("note") or ""
    note = "\n\n".join(part for part in (note, extra) if part)[:NOTE_MAX]
    return {"type": kind[0], "subtype": kind[1], "title": _title(title or link or "…"), "url": link, "note": note,
            "state": state}  # fmt: skip


def _make(w: jobs.Writes, ws: UUID, ingestion: UUID) -> None:
    head = w.execute(
        text("SELECT raw_payload, state FROM ingestions WHERE workspace_id = :ws AND id = :id FOR UPDATE"),
        {"ws": ws, "id": ingestion},
    ).one_or_none()
    if head is None or head.state not in ("accepted", "processing"):
        return  # gone, cancelled, or done already: a repeat changes nothing
    raw: Mapping[str, Any] = head.raw_payload
    options = raw.get("options") or {}
    capture = CAPTURE.get(str(raw.get("client")), "api" if raw.get("source_kind") == "api" else "command_bar")
    items = w.execute(
        text(
            """SELECT id, input_url FROM ingestion_items
               WHERE workspace_id = :ws AND ingestion_id = :id AND state = 'queued' ORDER BY ordinal FOR UPDATE"""
        ),
        {"ws": ws, "id": ingestion},
    ).all()
    for item in items:
        made = _resource(raw, item.input_url)
        resource: UUID = w.execute(
            text(
                """INSERT INTO resources(workspace_id, type, subtype, title, source_kind, processing_state,
                                         original_url, user_note, ai_policy, read_later_at)
                   VALUES (:ws, :type, :subtype, :title, :source_kind, :state, :url, :note, :ai_policy,
                           CASE WHEN :later THEN now() END)
                   RETURNING id"""
            ),
            {
                "ws": ws,
                **made,
                "source_kind": raw.get("source_kind", "manual"),
                "ai_policy": options.get("ai_policy", "inherit"),
                "later": bool(options.get("read_later", False)),
            },
        ).scalar_one()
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
                "url": item.input_url,
                "capture": capture,
                "raw_input": str(raw.get("input_text") or ""),
            },
        )
        w.execute(
            text("UPDATE ingestion_items SET state = 'succeeded', resource_id = :resource WHERE id = :id"),
            {"resource": resource, "id": item.id},
        )
    w.execute(
        text("UPDATE ingestions SET state = 'completed', updated_at = now() WHERE workspace_id = :ws AND id = :id"),
        {"ws": ws, "id": ingestion},
    )


def _ingest(job: jobs.Claimed, lost: threading.Event) -> worker.Outcome:
    ingestion = UUID(str(job.payload["ingestion_id"]))
    return worker.Done(write=lambda w: _make(w, job.workspace_id, ingestion))


HANDLERS: Mapping[str, worker.Handler] = {INGEST: worker.Handler(_ingest)}
