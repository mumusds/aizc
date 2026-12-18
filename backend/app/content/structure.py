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
  none but the last holding blocks (those would part the texts), into the first: their texts joined (with nothing
  between two characters of a wide script, a space otherwise), their marks moved along, the blocks the last holds
  moved to the first (NOT_TEXT, NOT_ADJACENT, FOLDED);
- `fold` and `exclude_suggestion` mark a block `attrs.folded` or `attrs.excluded` (kept, shown on request: nothing is
  removed); never a frozen block or one holding one (FROZEN);
- `set_code_language` sets a code block's `attrs.language`, its only change a model may make to a frozen block
  (NOT_CODE).

Code, math and table blocks are frozen wherever they sit: no other operation names them, or a block that holds one.
The result is then checked whole, or none of it is taken (REVIEW, docs/05: a broken version is not made current):
canonical.checked (each changed block's hash made anew first), every block of the version still there or merged into
one before it by a merge the document allowed (as it was named then, not as applying it left it), each block's text
and marks as they were (a paragraph others merged into: worked out anew from theirs, the joints as the rule has them,
each one's marks where its text now is), the words where a merge joined texts (numbers with their decimal points,
code identifiers, negations: docs/10 section 5), and the frozen blocks and the text kept (fidelity.preserved). Marks
(attrs.marks: attrs is open in the contract) are read only in the shape the cleaning writes them; any other, or any
error applying the operations or checking the result (a field gone, a value JSON has not, a tree that cannot be
walked, a block a later operation names broken by one before), is REVIEW too. The operations are applied to a copy
that shares nothing, not even what the document given shares between its blocks.
"""

import json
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
WORD = re.compile(r"\w+(?:[.,]\w+)*")  # in a text with its wide characters made spaces (_words)


def _wide(char: str) -> bool:
    """Of a script written with no space between its words: East Asian wide as written, and still so as NFKC has it
    (ADR-061 point 3: full-width digits and Latin letters are wide as written, but words of a script written with
    spaces; half-width katakana are narrow as written)."""
    if unicodedata.east_asian_width(char) not in WIDE:
        return False
    return all(unicodedata.east_asian_width(found) in WIDE for found in unicodedata.normalize("NFKC", char))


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
    if any(not isinstance(block["attrs"], dict) for block in blocks):
        raise Invalid(REVIEW)  # broken by an operation before, applied wrongly: none of its attributes can be read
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
        at = next((n for n, block in enumerate(siblings) if block is blocks[0]), None)
        if at is None:
            raise Invalid(REVIEW)  # not where it was: an operation before took it out, applied wrongly
        following = siblings[at : at + len(blocks)]
        if len(following) < len(blocks) or any(
            found is not block for found, block in zip(following, blocks, strict=True)
        ):
            return NOT_ADJACENT
        if any(block["children"] for block in blocks[:-1]):
            return NOT_ADJACENT  # blocks it holds come between its text and the next one's
        if any(block["attrs"].get(name) for block in blocks for name in HIDDEN):
            return FOLDED
    return None


def _joint(left: str, right: str) -> str:
    """What joins two texts merged: nothing between two characters of a wide script, a space otherwise."""
    if not left or not right:
        return ""
    return "" if _wide(left[-1]) and _wide(right[0]) else " "


def _offset(value: object) -> bool:
    return type(value) is int and value >= 0


def _marks(block: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The block's marks as the cleaning writes them (extract): a list of objects, each with a type, a start and an end
    in its text, a link's address a string. attrs is open in the contract, so a checked document may hold anything
    there: REVIEW when it does, no other error."""
    marks = block["attrs"].get("marks", [])
    if not isinstance(marks, list):
        raise Invalid(REVIEW)
    for mark in marks:
        if not (
            isinstance(mark, dict)
            and isinstance(mark.get("type"), str)
            and _offset(mark.get("start"))
            and _offset(mark.get("end"))
            and mark["start"] <= mark["end"] <= len(block["text"])
            and (mark["type"] != "link" or isinstance(mark.get("href"), str))
        ):
            raise Invalid(REVIEW)
    return marks


def _merge(blocks: list[dict[str, Any]]) -> None:
    """The paragraphs joined into the first (its id and origin kept), their marks moved along, in the order the
    paragraphs had them, and the blocks the last holds moved to the first (none before it holds any); the caller takes
    the rest out."""
    first = blocks[0]
    text, marks = first["text"], list(_marks(first))
    for block in blocks[1:]:
        text += _joint(text, block["text"])
        marks += [{**mark, "start": mark["start"] + len(text), "end": mark["end"] + len(text)}
                  for mark in _marks(block)]  # fmt: skip
        text += block["text"]
    first["text"] = text
    if marks:
        first["attrs"]["marks"] = marks
    first["children"] = blocks[-1]["children"]  # the same list: where those blocks are stays true (_places)


def _apply(operation: Operation, places: Mapping[str, _Place]) -> None:
    """`operation` applied in place."""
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
    elif operation.op == "set_code_language":
        blocks[0]["attrs"]["language"] = operation.language
    else:
        name = "folded" if operation.op == "fold" else "excluded"
        for block in blocks:
            block["attrs"][name] = True


def _words(text: str) -> list[str]:
    """The words of a text as NFKC has it: runs of letters, digits and underscores, a point or a comma between two of
    them within the word (1.5, 1,000, obj.method), wide characters aside (a merge joins those with nothing between
    them). Numbers, code identifiers and negations (docs/10 section 5) are among them; one joined to another, or split,
    changes them."""
    text = unicodedata.normalize("NFKC", text)
    return WORD.findall("".join(" " if unicodedata.east_asian_width(char) in WIDE else char for char in text))


def _expected(parts: Sequence[Mapping[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """A block's text and marks once `parts` (the block, then those merged into it, as the version has them) are
    joined, worked out anew, not taken from the merge: the texts with nothing between them only where both characters
    are of a wide script (or one text is empty), a space otherwise; each one's marks, all they carry, moved to where its
    text now starts. One part (a block nothing was merged into): its text and marks as they were."""
    text, marks = "", []
    for part in parts:
        if text and part["text"] and not (_wide(text[-1]) and _wide(part["text"][0])):
            text += " "
        marks += [{**mark, "start": mark["start"] + len(text), "end": mark["end"] + len(text)}
                  for mark in _marks(part)]  # fmt: skip
        text += part["text"]
    return text, marks


def _faithful(before: Sequence[Any], after: Sequence[Any], merges: Mapping[str, Sequence[str]]) -> bool:
    """Whether `after` keeps `before`: every block still there, in its order, but those `merges` (each paragraph's id,
    and those the document allowed to be merged into it) took out; each block's text and marks (_expected: so the
    links keep their text and addresses, the formulas their MathML); where a merge joined texts, their words (a check
    of their own: the rule of the joint may be wrong; every other block's text is the same whole, its words too); the
    frozen blocks and the text (fidelity.preserved). Strings are compared, nothing compiled from them, and no list of
    every word of the document is made."""
    gone = {block_id for merged in merges.values() for block_id in merged}
    old = {block["id"]: block for block in canonical.walk(before)}
    made = list(canonical.walk(after))
    if [block_id for block_id in old if block_id not in gone] != [block["id"] for block in made]:
        return False
    for block in made:
        parts = [old[block["id"]], *(old[block_id] for block_id in merges.get(block["id"], ()))]
        if (block["text"], _marks(block)) != _expected(parts):
            return False
        if len(parts) > 1 and [word for part in parts for word in _words(part["text"])] != _words(block["text"]):
            return False
    return fidelity.preserved(before, after)


def applied(document: Mapping[str, Any], reply: Reply, offered: Collection[str] | None = None) -> Applied:
    """The reply's operations applied to a copy of the checked `document` (see the module's docstring); REVIEW when the
    result is not faithful to it, or when applying them or checking it fails (ADR-061 point 4)."""
    named: set[str] = set()
    done: list[int] = []
    refused: list[tuple[int, str]] = []
    # The blocks that may be gone: those each merge names after its first, taken when the document allowed it, before
    # it is applied (whatever applying it did, to the document or to the operation); no other operation takes one out.
    merges: dict[str, tuple[str, ...]] = {}
    try:
        # The JSON the document is, read back: a copy that shares nothing, not even an attrs object blocks of the
        # document given share in memory (canonical.checked takes it): an operation changes the blocks it names only.
        made = json.loads(json.dumps(dict(document), allow_nan=False))
        places = _places(made["blocks"])
        for n, operation in enumerate(reply.operations):
            code = _refused(operation, places, named, offered)
            if code is not None:
                refused.append((n, code))
                continue
            named |= set(operation.block_ids)
            if operation.op == "merge_adjacent":
                merges[operation.block_ids[0]] = tuple(operation.block_ids[1:])
            _apply(operation, places)
            done.append(n)
        for block in canonical.walk(made["blocks"]):
            block["content_hash"] = canonical.block_hash(block)  # type: ignore[index]
        canonical.checked(made)  # first: what follows reads a document in the contract's shape
        if not _faithful(document["blocks"], made["blocks"], merges):
            raise Invalid(REVIEW)
    except (Invalid, KeyError, IndexError, TypeError, ValueError, RecursionError):
        # A tree it cannot walk, a field gone, a value JSON has not (canonical_json: ValueError, TypeError): not taken
        # either, whether applying an operation, checking a later one or checking the result met it.
        raise Invalid(REVIEW) from None
    return Applied(made, done, refused)
