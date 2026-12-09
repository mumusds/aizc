"""Structure operations a model proposes on a version's body (T007 slice 8, ADR-061; docs/10 section 4, docs/36
section 4, prompts/structure.md, contracts/structure_ops.schema.json): checked, applied, and the result checked again.

`parsed` takes a reply as JSON gives it and returns it as the contract has it (strict: no other field, no value of
another type but a level written 2.0, which the schema counts an integer; the patterns matched whole), for the version
it was asked about; anything else voids the whole reply (OPS_INVALID, no lenient reading). `applied` applies its
operations in order to a copy of the version's document. An operation the document does not allow is refused on its
own, with a code, and the others are applied:

- every block it names is in the document, among those `offered` (the blocks the model was shown) when given, and
  named once, by it alone (none an earlier operation named or merged away: UNKNOWN, NAMED);
- `set_heading` makes a paragraph or a heading a heading of `level` (NOT_TEXT, NO_LEVEL);
- `merge_adjacent` joins paragraphs that follow one another under one parent, in that order, none folded or excluded,
  into the first: their texts joined (with nothing between two characters of a wide script, a space otherwise), their
  marks moved along (NOT_TEXT, NOT_ADJACENT, FOLDED);
- `fold` and `exclude_suggestion` mark a block `attrs.folded` or `attrs.excluded` (kept, shown on request: nothing is
  removed); never a frozen block or one holding one (FROZEN);
- `set_code_language` sets a code block's `attrs.language`, its only change a model may make to a frozen block
  (NOT_CODE).

Code, math and table blocks are frozen wherever they sit: no other operation names them, or a block that holds one.
The result is then checked whole, or none of it is taken (REVIEW, docs/05: a broken version is not made current):
canonical.checked (each changed block's hash made anew first), the frozen blocks and the text kept (fidelity.preserved),
every block of the version still there or merged into one before it, and the links the same, in the same order.
"""

import copy
import math
import re
import unicodedata
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

from app.content import canonical, fidelity
from app.content.canonical import BlockId, Invalid, Uuid

SCHEMA_VERSION = "2.0"
OPS_INVALID = "STRUCTURE_OUTPUT"  # a reply that is not the contract's, or not about this version: void, all of it
REVIEW = "CONTENT_REVIEW_REQUIRED"  # docs/05, docs/09 section 6: the operations broke the body; none is taken
# An operation refused on its own (Applied.refused):
UNKNOWN, NAMED, NOT_TEXT, NO_LEVEL = "unknown_block", "named_twice", "not_text", "no_level"
NOT_ADJACENT, FOLDED, FROZEN, NOT_CODE = "not_adjacent", "folded", "frozen", "not_code"
TEXT = frozenset({"paragraph", "heading"})  # what set_heading makes a heading
HIDDEN = ("folded", "excluded")  # the attributes fold and exclude_suggestion set
WIDE = frozenset({"W", "F"})  # East Asian width of a script written with no space between its words
LANGUAGE = re.compile(r"[a-z0-9+#.-]{1,30}")


def _language(value: str) -> str:
    if LANGUAGE.fullmatch(value) is None:  # whole: a "$" lets a trailing newline through
        raise ValueError("not a language label")
    return value


def _whole(value: object) -> object:
    """A level written as a number with no fractional part (2.0, or 2 read as a Decimal, as adapter.parse reads every
    number) as an int: draft 2020-12 counts it an integer. Anything else is left as it is, for the strict check to
    refuse; a number far out of range is never made an int."""
    if isinstance(value, float) and math.isfinite(value) and value.is_integer() and abs(value) < 100:
        return int(value)
    if isinstance(value, Decimal) and value.is_finite() and value.adjusted() < 2:  # under 100: never past the context
        return int(value) if value == value.to_integral_value() else value
    return value


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Operation(_Strict):
    op: Literal["set_heading", "merge_adjacent", "fold", "exclude_suggestion", "set_code_language"]
    block_ids: Annotated[list[BlockId], Field(min_length=1, max_length=10)]
    level: Annotated[int, BeforeValidator(_whole), Field(ge=1, le=6)] | None = None
    reason: Annotated[str, Field(min_length=1, max_length=500)]
    evidence: Annotated[str, Field(max_length=1000)] = ""
    language: Annotated[str, AfterValidator(_language)] | None = None


class Reply(_Strict):
    schema_version: Literal["2.0"]
    source_version_id: Uuid
    operations: Annotated[list[Operation], Field(max_length=100)]


def parsed(reply: Any, version: str) -> Reply:
    """The reply as the contract has it, about `version`; OPS_INVALID otherwise. The contract's own conditions on an
    operation (set_code_language: a language, one block; set_heading: a level, which may be null) are checked too."""
    try:
        found = Reply.model_validate(reply)
    except ValidationError:
        raise Invalid(OPS_INVALID) from None
    if found.source_version_id.lower() != version.lower():
        raise Invalid(OPS_INVALID)
    for operation in found.operations:
        named = operation.model_fields_set
        if operation.op == "set_code_language" and ("language" not in named or len(operation.block_ids) > 1):
            raise Invalid(OPS_INVALID)
        if operation.op == "set_heading" and "level" not in named:
            raise Invalid(OPS_INVALID)
        if "language" in named and operation.language is None:
            raise Invalid(OPS_INVALID)  # the schema's language is a string, never null
    return found


@dataclass
class _Place:
    """Where a block is: the list holding it (its parent's children, or the document's blocks)."""

    block: dict[str, Any]
    siblings: list[dict[str, Any]]


@dataclass(frozen=True)
class Applied:
    """The document with the operations applied; which were (their places in the reply) and which were refused, each
    with its code."""

    document: dict[str, Any]
    applied: list[int]
    refused: list[tuple[int, str]]


def _places(blocks: list[dict[str, Any]]) -> dict[str, _Place]:
    places: dict[str, _Place] = {}
    stack = [blocks]
    while stack:
        siblings = stack.pop()
        for block in siblings:
            places[block["id"]] = _Place(block, siblings)
            stack.append(block["children"])
    return places


def holds_frozen(block: Mapping[str, Any]) -> bool:
    """Whether the block is frozen, or holds a frozen block."""
    return any(found["type"] in fidelity.FROZEN for found in canonical.walk([block]))


def _refused(
    operation: Operation, places: Mapping[str, _Place], named: set[str], offered: Collection[str] | None
) -> str | None:
    """Why the document does not allow `operation`, or None."""
    ids = operation.block_ids
    if any(block_id not in places or (offered is not None and block_id not in offered) for block_id in ids):
        return UNKNOWN
    if len(set(ids)) < len(ids) or named & set(ids):
        return NAMED
    blocks = [places[block_id].block for block_id in ids]
    if operation.op == "set_code_language":
        return None if blocks[0]["type"] == "code" else NOT_CODE
    if any(holds_frozen(block) for block in blocks):
        return FROZEN
    if operation.op == "set_heading":
        if operation.level is None:
            return NO_LEVEL
        return None if all(block["type"] in TEXT for block in blocks) else NOT_TEXT
    if operation.op == "merge_adjacent":
        if len(blocks) < 2 or any(block["type"] != "paragraph" for block in blocks):
            return NOT_TEXT
        siblings = places[ids[0]].siblings
        at = next(n for n, block in enumerate(siblings) if block is blocks[0])
        following = siblings[at : at + len(blocks)]
        if len(following) < len(blocks) or any(
            found is not block for found, block in zip(following, blocks, strict=True)
        ):
            return NOT_ADJACENT
        if any(block["attrs"].get(name) for block in blocks for name in HIDDEN):
            return FOLDED
    return None


def _joint(left: str, right: str) -> str:
    """What joins two texts merged: nothing between two characters of a wide script, a space otherwise."""
    if not left or not right:
        return ""
    wide = unicodedata.east_asian_width(left[-1]) in WIDE and unicodedata.east_asian_width(right[0]) in WIDE
    return "" if wide else " "


def _merge(blocks: list[dict[str, Any]]) -> None:
    """The paragraphs joined into the first (its id and origin kept), their marks moved along; the rest emptied of
    their text, to be taken out by the caller."""
    first = blocks[0]
    text, marks = first["text"], list(first["attrs"].get("marks", []))
    for block in blocks[1:]:
        text += _joint(text, block["text"])
        marks += [{**mark, "start": mark["start"] + len(text), "end": mark["end"] + len(text)}
                  for mark in block["attrs"].get("marks", [])]  # fmt: skip
        text += block["text"]
    first["text"] = text
    if marks:
        first["attrs"]["marks"] = sorted(marks, key=lambda m: (m["start"], -m["end"], m["type"]))


def _apply(operation: Operation, places: Mapping[str, _Place]) -> list[str]:
    """`operation` applied in place; the ids it merged away."""
    blocks = [places[block_id].block for block_id in operation.block_ids]
    if operation.op == "set_heading":
        for block in blocks:
            block["type"] = "heading"
            block["attrs"]["level"] = operation.level
    elif operation.op == "merge_adjacent":
        _merge(blocks)
        siblings = places[operation.block_ids[0]].siblings
        gone = {id(block) for block in blocks[1:]}
        siblings[:] = [block for block in siblings if id(block) not in gone]
        return operation.block_ids[1:]
    elif operation.op == "set_code_language":
        blocks[0]["attrs"]["language"] = operation.language
    else:
        name = "folded" if operation.op == "fold" else "excluded"
        for block in blocks:
            block["attrs"][name] = True
    return []


def _links(blocks: Sequence[Any]) -> list[str]:
    return [mark["href"] for block in canonical.walk(blocks) for mark in block["attrs"].get("marks", [])
            if mark.get("type") == "link"]  # fmt: skip


def applied(document: Mapping[str, Any], reply: Reply, offered: Collection[str] | None = None) -> Applied:
    """The reply's operations applied to a copy of the checked `document` (see the module's docstring); REVIEW when the
    result is not faithful to it."""
    made = copy.deepcopy(dict(document))
    places = _places(made["blocks"])
    named: set[str] = set()
    done: list[int] = []
    refused: list[tuple[int, str]] = []
    merged: list[str] = []
    for n, operation in enumerate(reply.operations):
        code = _refused(operation, places, named, offered)
        if code is not None:
            refused.append((n, code))
            continue
        named |= set(operation.block_ids)
        merged += _apply(operation, places)
        done.append(n)
    for block in canonical.walk(made["blocks"]):
        block["content_hash"] = canonical.block_hash(block)  # type: ignore[index]
    before = [block["id"] for block in canonical.walk(document["blocks"])]
    after = [block["id"] for block in canonical.walk(made["blocks"])]
    if (
        [block_id for block_id in before if block_id not in set(merged)] != after
        or not fidelity.preserved(document["blocks"], made["blocks"])
        or _links(document["blocks"]) != _links(made["blocks"])
    ):
        raise Invalid(REVIEW)
    try:
        canonical.checked(made)
    except Invalid:
        raise Invalid(REVIEW) from None
    return Applied(made, done, refused)
