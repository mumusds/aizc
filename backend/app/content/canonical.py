"""The Canonical AST (contracts/content.schema.json; docs/10 sections 2 and 8; ADR-054).

`checked` takes a document as JSON gives it and gives back that same document, as it was given (what is hashed is what
is stored, nothing filled in; review R3-01), or raises Invalid with a fixed code:
the tree walked within its bounds first, one block at a time (depth at most 32 below the top, 20,000 blocks in all;
AST_LIMIT_EXCEEDED, never cut short, the rest not laid out first); the document one that can be written as JSON (no NaN
or infinity, no lone surrogate, nothing JSON has not, not nested past what can be written); the schema, as strict (no
other field, no value of another type), with the patterns matched whole (`re.fullmatch`: a `$` lets a trailing newline
through) and the formats as their RFCs have them (the repo's one reading of each: `app.links.absolute_uri`,
`app.api.schemas.moment_bound`); every block's id once in the version; and every block's `content_hash` its payload's
hash (`block_hash`). A version's own hash (`content_versions.content_hash`) is the hash of the whole document as checked
(`document_hash`). Every hash is of `canonical_json`, which writes each number by its decimal value, whatever notation
PostgreSQL's jsonb gives it back in: a version read back from the table hashes as it did when written.
"""

import hashlib
import json
import re
from collections.abc import Iterator, Mapping, Sequence
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.api.schemas import moment_bound
from app.links import absolute_uri

SCHEMA_VERSION = "1.0"
MAX_DEPTH = 32  # below the top level (docs/10 section 8): a top-level block is at 0
MAX_BLOCKS = 20_000  # in the whole tree
BLOCK_ID = re.compile(r"b_[A-Za-z0-9_-]{1,80}")
HASH = re.compile(r"[0-9a-f]{64}")

# Fixed codes, safe to record (no content).
LIMIT, CYCLE, INVALID, DUPLICATE_ID, HASH_MISMATCH = (
    "AST_LIMIT_EXCEEDED", "AST_CYCLE", "AST_INVALID", "AST_DUPLICATE_ID", "AST_HASH_MISMATCH",
)  # fmt: skip


class Invalid(ValueError):
    """A document that is not a Canonical AST; `code` says why, and holds nothing of the document."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _whole(pattern: re.Pattern[str]) -> AfterValidator:
    def check(value: str) -> str:
        if not pattern.fullmatch(value):
            raise ValueError(f"does not match {pattern.pattern} as a whole")
        return value

    return AfterValidator(check)


def _uri(value: str) -> str:
    if not absolute_uri(value):  # RFC 3986's absolute URI, as the links are read (extract review R1-01)
        raise ValueError("not an absolute URI")
    return value


def _date_time(value: str) -> str:
    moment_bound(value)  # RFC 3339's, as the API reads it: a moment that exists, its leap seconds too
    return value


def _uuid(value: str) -> str:
    if len(value) != 36 or str(UUID(value)) != value.lower():
        raise ValueError("not a UUID")
    return value


BlockId = Annotated[str, _whole(BLOCK_ID)]
Hash = Annotated[str, _whole(HASH)]
Uri = Annotated[str, AfterValidator(_uri)]
DateTime = Annotated[str, AfterValidator(_date_time)]
Uuid = Annotated[str, AfterValidator(_uuid)]
Kind = Literal["heading", "paragraph", "list", "list_item", "code", "table", "image", "math", "quote", "divider",
               "footnote"]  # fmt: skip


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _Attrs(BaseModel):
    """A block type's own attributes; any other is allowed (`attrs` is an open object)."""

    model_config = ConfigDict(extra="allow", strict=True)


class CodeAttrs(_Attrs):
    raw_code: str
    language: str | None = Field(default=None)

    @model_validator(mode="after")
    def _language_is_text(self) -> "CodeAttrs":
        if "language" in self.model_fields_set and self.language is None:
            raise ValueError("language, when given, is text")
        return self


class HeadingAttrs(_Attrs):
    level: Annotated[int, Field(ge=1, le=6)]


class ImageAttrs(_Attrs):
    image_state: Literal["archived", "missing", "excluded"]
    artifact_id: Uuid | None
    alt: str
    caption: str | None = None

    @model_validator(mode="after")
    def _archived_has_its_artifact(self) -> "ImageAttrs":
        if "caption" in self.model_fields_set and self.caption is None:
            raise ValueError("caption, when given, is text")
        if self.image_state == "archived" and self.artifact_id is None:
            raise ValueError("an archived image names its artifact")
        return self


ATTRS: Mapping[str, type[_Attrs]] = {"code": CodeAttrs, "heading": HeadingAttrs, "image": ImageAttrs}


class Origin(_Strict):
    locator: Annotated[str, Field(max_length=2048)]
    page: Annotated[int, Field(ge=1)] | None = None


class Block(_Strict):
    id: BlockId
    type: Kind
    text: Annotated[str, Field(max_length=200_000)]
    attrs: dict[str, Any]
    children: Annotated[list["Block"], Field(max_length=10_000)]
    origin: Origin
    content_hash: Hash

    @model_validator(mode="after")
    def _attrs_of_its_type(self) -> "Block":
        shape = ATTRS.get(self.type)
        if shape is not None:
            shape.model_validate(self.attrs)
        return self


class Source(_Strict):
    kind: Literal["manual", "extension", "api", "import", "ai_generated", "discovered", "feed"]
    url: Uri | None
    author: str | None = None
    published_at: DateTime | None = None
    captured_at: DateTime


class Document(_Strict):
    schema_version: Literal["1.0"]
    title: Annotated[str, Field(min_length=1, max_length=500)]
    language: Annotated[str, Field(max_length=32)]
    source: Source
    blocks: Annotated[list[Block], Field(max_length=MAX_BLOCKS)]


def _as_stored(value: Any) -> Any:
    """A JSON value by its decimal values (review R2-01, R3-05): jsonb keeps a number's decimal value, and the notation
    it gives it back in may change (`1e+20` back as the integer `100000000000000000000`, `-0.0` as `0.0`; the driver
    may give an int or a float), so a number whose decimal value has no fraction is written as that integer (`1e20`,
    `100.0`, `-0.0` as `100000000000000000000`, `100`, `0`; the decimal the float is written as, not its binary value);
    any other number, text, truth and null as they are. Only JSON's own kinds, as JSON gives them (a dict with text
    keys, a list, text, an int, a float, a truth, null; review R3-02, R4-01): TypeError for anything else, a tuple, a
    mapping or a number of another kind included, which `json.dumps` would write otherwise or not at all."""
    kind = type(value)
    if kind is dict:
        if not all(type(key) is str for key in value):
            raise TypeError("an object's keys are text")
        return {key: _as_stored(item) for key, item in value.items()}
    if kind is list:
        return [_as_stored(item) for item in value]
    if kind is float:  # finite or not: NaN and infinity are left for json to refuse
        return int(Decimal(repr(value))) if value.is_integer() else value
    if value is None or kind is str or kind is int or kind is bool:
        return value
    raise TypeError(f"JSON has no {kind.__name__}")


def canonical_json(value: Any) -> bytes:
    """The one serialization every hash is of: sorted keys, no spaces, UTF-8 as written, each number as jsonb gives it
    back (`_as_stored`); JSON's values only (ValueError for NaN or infinity, as for a lone surrogate, which UTF-8 cannot
    write; TypeError for what JSON has not)."""
    stored = _as_stored(value)
    return json.dumps(stored, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def block_hash(block: Mapping[str, Any]) -> str:
    """A block's payload hash: its type, text and attributes (not its id, origin or children, which a version may
    change; validation/reference.py `block_hash`)."""
    return hashlib.sha256(canonical_json({key: block[key] for key in ("type", "text", "attrs")})).hexdigest()


_DONE = object()  # a level's siblings all read


def walk(blocks: Sequence[Any]) -> Iterator[Mapping[str, Any]]:
    """Every block, in document order, within the bounds (LIMIT); a block that is its own ancestor is CYCLE, anything
    not a JSON object (a dict) with a JSON array (a list) of children INVALID, nothing read from it first (R4-02,
    R5-01); the sequence given is read as given. Lazily: a caller may stop early, the bounds hold for what it saw. One
    block at a time, each level's siblings read as it goes: past the bounds, the rest is never laid out (R1-03)."""
    levels: list[tuple[Iterator[Any], frozenset[int]]] = [(iter(blocks), frozenset())]
    seen = 0
    while levels:
        siblings, ancestors = levels[-1]
        block = next(siblings, _DONE)
        if block is _DONE:
            levels.pop()
            continue
        if len(levels) - 1 > MAX_DEPTH or seen >= MAX_BLOCKS:
            raise Invalid(LIMIT)
        if id(block) in ancestors:
            raise Invalid(CYCLE)
        if type(block) is not dict or type(block.get("children")) is not list:  # JSON's own object and array (R5-01)
            raise Invalid(INVALID)
        seen += 1
        yield block
        levels.append((iter(block["children"]), ancestors | {id(block)}))


def checked(document: Mapping[str, Any]) -> Mapping[str, Any]:
    """The document it was given, once it is one the contract has (see the module's docstring), or Invalid."""
    blocks = document.get("blocks") if type(document) is dict else None  # nothing read from what is not (R4-02)
    if type(blocks) is not list:  # nothing read through a list of another kind (R5-01)
        raise Invalid(INVALID)
    every = list(walk(blocks))  # bounded before anything recurses into it
    try:
        canonical_json(document)  # what every hash is of; nothing JSON cannot write (R1-02)
        Document.model_validate(document)
    except (ValueError, TypeError, RecursionError):  # a ValidationError is a ValueError
        raise Invalid(INVALID) from None
    ids = [block["id"] for block in every]
    if len(set(ids)) != len(ids):
        raise Invalid(DUPLICATE_ID)
    if any(block["content_hash"] != block_hash(block) for block in every):
        raise Invalid(HASH_MISMATCH)
    return document


def document_hash(document: Mapping[str, Any]) -> str:
    """A version's hash (content_versions.content_hash): of the whole document, as `checked` took it."""
    return hashlib.sha256(canonical_json(document)).hexdigest()
