"""Anchors of highlights and notes (T027, ADR-078; docs/10 section 7): a quote in one block of a content version, with
the words around it, and where it goes when another version becomes current.

A block's text is what the reader shows of it: `attrs.raw_code` for code, its `text` otherwise. Only a block shown as
one run of text is anchored (ANCHORED): not a table (its cells are one text with tabs and line breaks), not an image,
and not a block left out of the reading (`attrs.excluded`), nor anything within one. A quote is placed by the words
around it: up to CONTEXT characters before it and after it in its block. No offset is kept (the contract has none):
where the quote is, is where its prefix, the quote and its suffix are found one after another.

relocate moves a resource's annotations anchored on another version than `version` to it, in the transaction that
makes `version` current: a quote found once in the new version's anchored blocks, or found more than once but once
only with its prefix before it and its suffix after it, goes there (relocated, its words around it read anew); a quote
found nowhere, or in places its words around it do not tell apart, stays where it was (needs_action): never moved to a
place that may be the wrong one. One anchored on `version` that was waiting for its user (needs_action) is exact
again: its own version is the current one (the user restored it).

The caller has just written the resource's row (its current version) in this transaction and holds it: an annotation
of the resource is created or changed only by one who takes that row first (FOR SHARE, app.api.annotations), so none
is written while they are moved.
"""

from collections.abc import Iterable, Mapping
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import CursorResult, Executable, text

CONTEXT = 32  # characters of the block kept before and after a quote
ANCHORED = frozenset({"heading", "paragraph", "list_item", "code", "footnote", "math"})


class Statements(Protocol):
    """Runs statements in the transaction that makes a version current: a connection, or a job's write-back."""

    def execute(self, statement: Executable, parameters: Mapping[str, Any] | None = None, /) -> CursorResult[Any]: ...


def texts(document: Mapping[str, Any]) -> dict[str, str]:
    """Each anchored block's text, by its id, in reading order."""
    found: dict[str, str] = {}

    def walk(blocks: Iterable[Mapping[str, Any]]) -> None:
        for block in blocks:
            if block["attrs"].get("excluded") is True:
                continue
            if block["type"] in ANCHORED:
                found[block["id"]] = block["attrs"]["raw_code"] if block["type"] == "code" else block["text"]
            walk(block["children"])

    walk(document["blocks"])
    return found


def around(block: str, start: int, end: int) -> tuple[str, str]:
    """The words before and after block[start:end]: its prefix and its suffix."""
    return block[max(0, start - CONTEXT) : start], block[end : end + CONTEXT]


def _starts(block: str, quote: str) -> list[int]:
    found, at = [], block.find(quote)
    while at != -1:
        found.append(at)
        at = block.find(quote, at + 1)
    return found


def _framed(block: str, start: int, quote: str, prefix: str, suffix: str) -> bool:
    return block[:start].endswith(prefix) and block[start + len(quote) :].startswith(suffix)


def anchored(block: str, quote: str, prefix: str, suffix: str) -> bool:
    """Whether the block holds the quote with its prefix before it and its suffix after it (a new anchor's check)."""
    return quote != "" and any(_framed(block, start, quote, prefix, suffix) for start in _starts(block, quote))


def place(blocks: Mapping[str, str], quote: str, prefix: str, suffix: str) -> tuple[str, int] | None:
    """Where the quote is in these blocks, told apart by its words around it if need be; None when it is nowhere or in
    places they do not tell apart."""
    found = [(block, start) for block, body in blocks.items() for start in _starts(body, quote)]
    if len(found) > 1:
        found = [(block, start) for block, start in found if _framed(blocks[block], start, quote, prefix, suffix)]
    return found[0] if len(found) == 1 else None


def relocate(conn: Statements, ws: UUID, resource: UUID, version: UUID) -> None:
    """Moves the resource's annotations to `version`, now its current one, where each can be placed for sure."""
    ((document,),) = conn.execute(
        text("SELECT canonical_ast FROM content_versions WHERE workspace_id = :ws AND resource_id = :r AND id = :v"),
        {"ws": ws, "r": resource, "v": version},
    ).all()
    blocks = texts(document)
    conn.execute(
        text(
            """UPDATE annotations SET anchor_state = 'exact', revision = revision + 1, updated_at = now()
               WHERE workspace_id = :ws AND resource_id = :r AND version_id = :v AND anchor_state = 'needs_action'"""
        ),
        {"ws": ws, "r": resource, "v": version},
    )
    elsewhere = conn.execute(
        text(
            """SELECT id, quote, prefix, suffix, anchor_state FROM annotations
               WHERE workspace_id = :ws AND resource_id = :r AND version_id <> :v"""
        ),
        {"ws": ws, "r": resource, "v": version},
    ).all()
    for row in elsewhere:
        spot = place(blocks, row.quote, row.prefix, row.suffix)
        if spot is None:
            if row.anchor_state != "needs_action":
                conn.execute(
                    text(
                        """UPDATE annotations SET anchor_state = 'needs_action', revision = revision + 1,
                                  updated_at = now()
                           WHERE workspace_id = :ws AND id = :id"""
                    ),
                    {"ws": ws, "id": row.id},
                )
            continue
        block, start = spot
        prefix, suffix = around(blocks[block], start, start + len(row.quote))
        conn.execute(
            text(
                """UPDATE annotations SET version_id = :v, block_id = :block, prefix = :prefix, suffix = :suffix,
                          anchor_state = 'relocated', revision = revision + 1, updated_at = now()
                   WHERE workspace_id = :ws AND id = :id"""
            ),
            {"ws": ws, "id": row.id, "v": version, "block": block, "prefix": prefix, "suffix": suffix},
        )
