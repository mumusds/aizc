"""The Canonical AST (T007 slice 1, ADR-054): contracts/content.schema.json as strict, the patterns matched whole, the
tree's bounds, ids once a version, each block's payload hash, a version's hash; and what keeps a body faithful from one
version to the next (fidelity, as validation/reference.py's validate_preservation)."""

import collections
import copy
import enum
import hashlib
import json
import sys
import tracemalloc
import weakref
from collections.abc import Callable, Iterator
from types import FrameType
from typing import Any

import pytest
from conftest import ROOT
from jsonschema import Draft202012Validator, FormatChecker

from app.content import canonical, fidelity
from app.content.canonical import Invalid

CONTENT_SCHEMA: dict[str, Any] = json.loads((ROOT / "contracts/content.schema.json").read_text("utf-8"))
SCHEMA = Draft202012Validator(CONTENT_SCHEMA, format_checker=FormatChecker())
FIXTURE: dict[str, Any] = json.loads((ROOT / "fixtures/canonical_article.json").read_text("utf-8"))
UUID = "11111111-1111-4111-8111-111111111111"


def block(kind: str, text: str = "", attrs: dict[str, Any] | None = None, **over: Any) -> dict[str, Any]:
    """A block of `kind`, its hash its payload's; `id` and `children` as given."""
    made: dict[str, Any] = {
        "id": over.pop("id", f"b_{kind}"),
        "type": kind,
        "text": text,
        "attrs": attrs if attrs is not None else {},
        "children": over.pop("children", []),
        "origin": {"locator": "article"},
        **over,
    }
    made.setdefault("content_hash", canonical.block_hash(made))
    return made


def document(*blocks: dict[str, Any]) -> dict[str, Any]:
    return {**copy.deepcopy(FIXTURE), "blocks": list(blocks)}


def code(raised: Callable[[], Any]) -> str:
    with pytest.raises(Invalid) as caught:
        raised()
    return caught.value.code


# ---------------------------------------------------------------- the schema, as strict


def test_the_fixture_is_a_canonical_ast_and_its_hashes_are_its_blocks() -> None:
    SCHEMA.validate(FIXTURE)
    assert canonical.checked(FIXTURE) is FIXTURE
    assert [b["id"] for b in canonical.walk(FIXTURE["blocks"])] == ["b_intro", "b_code", "b_image"]


@pytest.mark.parametrize("optional", ["left out", "null"])
def test_checked_gives_back_the_document_it_was_given_as_given(optional: str) -> None:
    # nothing filled in (an author, a publication time, a page left out stay left out): what is hashed is what is
    # stored (review R3-01)
    doc = copy.deepcopy(FIXTURE)
    if optional == "null":
        doc["source"] |= {"author": None, "published_at": None}
        doc["blocks"][0]["origin"]["page"] = None
    given = copy.deepcopy(doc)
    assert canonical.checked(doc) is doc
    assert doc == given
    assert canonical.document_hash(canonical.checked(doc)) == canonical.document_hash(given)


def _set(path: tuple[Any, ...], value: Any) -> Callable[[dict[str, Any]], None]:
    def change(doc: dict[str, Any]) -> None:
        at: Any = doc
        for key in path[:-1]:
            at = at[key]
        at[path[-1]] = value

    return change


def _drop(path: tuple[Any, ...]) -> Callable[[dict[str, Any]], None]:
    def change(doc: dict[str, Any]) -> None:
        at: Any = doc
        for key in path[:-1]:
            at = at[key]
        del at[path[-1]]

    return change


def _rehash(doc: dict[str, Any]) -> None:
    for b in canonical.walk(doc["blocks"]):
        b["content_hash"] = canonical.block_hash(b)  # type: ignore[index]


# Each a change the contract's schema refuses; every block's hash made its payload's again after the change.
REFUSED: list[tuple[str, Callable[[dict[str, Any]], None]]] = [
    ("another schema version", _set(("schema_version",), "1.1")),
    ("no title", _drop(("title",))),
    ("an empty title", _set(("title",), "")),
    ("a title too long", _set(("title",), "x" * 501)),
    ("a language too long", _set(("language",), "x" * 33)),
    ("another field", _set(("summary",), "x")),
    ("no source", _drop(("source",))),
    ("a source of another kind", _set(("source", "kind"), "rss")),
    ("a source without its url", _drop(("source", "url"))),
    ("another source field", _set(("source", "via"), "x")),
    ("blocks not a list", _set(("blocks",), {})),
    ("a block's id not of its form", _set(("blocks", 0, "id"), "intro")),
    ("a block's id too long", _set(("blocks", 0, "id"), "b_" + "x" * 81)),
    ("a block of another type", _set(("blocks", 0, "type"), "html")),
    ("a block's text not text", _set(("blocks", 0, "text"), 1)),
    ("a block's text too long", _set(("blocks", 0, "text"), "x" * 200_001)),
    ("a block's attrs not an object", _set(("blocks", 0, "attrs"), [])),
    ("a block without its origin", _drop(("blocks", 0, "origin"))),
    ("an origin without its locator", _set(("blocks", 0, "origin"), {"page": 1})),
    ("an origin's page 0", _set(("blocks", 0, "origin", "page"), 0)),
    ("an origin's page as text", _set(("blocks", 0, "origin", "page"), "3")),
    ("an origin's page a number not whole", _set(("blocks", 0, "origin", "page"), 3.5)),
    ("an origin's page true", _set(("blocks", 0, "origin", "page"), True)),
    ("an author not text", _set(("source", "author"), 7)),
    ("an origin's locator too long", _set(("blocks", 0, "origin", "locator"), "x" * 2049)),
    ("another block field", _set(("blocks", 0, "html"), "<p>")),
    ("a code block without its raw code", _set(("blocks", 1, "attrs"), {"language": "python"})),
    ("a code block's raw code not text", _set(("blocks", 1, "attrs", "raw_code"), None)),
    ("a code block's language not text", _set(("blocks", 1, "attrs", "language"), None)),
    ("an image without its state", _drop(("blocks", 2, "attrs", "image_state"))),
    ("an image of another state", _set(("blocks", 2, "attrs", "image_state"), "broken")),
    ("an image without its alt", _drop(("blocks", 2, "attrs", "alt"))),
    ("an image without its artifact field", _drop(("blocks", 2, "attrs", "artifact_id"))),
    ("an image's artifact not a UUID", _set(("blocks", 2, "attrs", "artifact_id"), "x")),
    ("an archived image without its artifact", _set(("blocks", 2, "attrs", "image_state"), "archived")),
    ("an image's caption not text", _set(("blocks", 2, "attrs", "caption"), 1)),
    ("an image's caption null", _set(("blocks", 2, "attrs", "caption"), None)),
    ("an image's alt null", _set(("blocks", 2, "attrs", "alt"), None)),
]


@pytest.mark.parametrize(("name", "change"), REFUSED, ids=[name for name, _ in REFUSED])
def test_what_the_schema_refuses_is_refused(name: str, change: Callable[[dict[str, Any]], None]) -> None:
    doc = copy.deepcopy(FIXTURE)
    change(doc)
    if isinstance(doc.get("blocks"), list):
        _rehash(doc)
    assert list(SCHEMA.iter_errors(doc)), f"the schema takes it: {name}"
    assert code(lambda: canonical.checked(doc)) == canonical.INVALID


# Formats the schema names, asserted here; the schema's checker in this environment has none for uri or date-time.
FORMATS: list[tuple[str, Callable[[dict[str, Any]], None]]] = [
    ("a relative source url", _set(("source", "url"), "/a/b")),
    ("a source url with a space", _set(("source", "url"), "https://e.org/a b")),
    ("a source url with a % that escapes nothing", _set(("source", "url"), "https://example.org/%GG")),
    ("a capture time whose zone is 60 minutes past", _set(("source", "captured_at"), "2026-01-02T03:04:05+00:60")),
    ("a capture time at a second 60 that was no leap second", _set(("source", "captured_at"), "2026-01-02T23:59:60Z")),
    ("a capture time that is no time", _set(("source", "captured_at"), "yesterday")),
    ("a capture time without its zone", _set(("source", "captured_at"), "2026-09-14T09:00:00")),
    ("a capture time on no day", _set(("source", "captured_at"), "2026-02-30T09:00:00Z")),
    ("a publication time that is no time", _set(("source", "published_at"), "2026")),
    (
        "an image's artifact a UUID without its hyphens",
        _set(("blocks", 2, "attrs", "artifact_id"), UUID.replace("-", "")),
    ),
]


@pytest.mark.parametrize(("name", "change"), FORMATS, ids=[name for name, _ in FORMATS])
def test_the_schema_s_formats_are_asserted(name: str, change: Callable[[dict[str, Any]], None]) -> None:
    doc = copy.deepcopy(FIXTURE)
    change(doc)
    _rehash(doc)
    assert code(lambda: canonical.checked(doc)) == canonical.INVALID


# Values in the formats the schema names, as RFC 3986 and RFC 3339 have them (the repo's one reading of each:
# app.links.absolute_uri, app.api.schemas.moment_bound; extract review R1-01).
ALLOWED_FORMATS: list[tuple[str, tuple[Any, ...], str]] = [
    ("a url with its space escaped", ("source", "url"), "https://e.org/a%20b"),
    ("a mailto url", ("source", "url"), "mailto:a@e.org"),
    ("a urn", ("source", "url"), "urn:isbn:0451450523"),
    ("a leap second", ("source", "captured_at"), "2016-12-31T23:59:60Z"),
    ("a leap second in another zone", ("source", "captured_at"), "2016-12-31T15:59:60-08:00"),
    ("a time in lower case with its fraction", ("source", "published_at"), "2026-01-02t03:04:05.123z"),
]


@pytest.mark.parametrize(("name", "path", "value"), ALLOWED_FORMATS, ids=[name for name, _, _ in ALLOWED_FORMATS])
def test_the_schema_s_formats_take_what_their_rfcs_take(name: str, path: tuple[Any, ...], value: str) -> None:
    doc = copy.deepcopy(FIXTURE)
    _set(path, value)(doc)
    canonical.checked(doc)


@pytest.mark.parametrize("level", [1, 6])
def test_a_heading_has_its_level_from_one_to_six(level: int) -> None:
    canonical.checked(document(block("heading", "标题", {"level": level})))


@pytest.mark.parametrize("wrong", [0, 7, True, "1", None], ids=repr)
def test_a_heading_s_level_out_of_range_or_not_an_integer_is_refused(wrong: Any) -> None:
    doc = document(block("heading", "标题", {"level": wrong}))
    assert list(SCHEMA.iter_errors(doc))
    assert code(lambda: canonical.checked(doc)) == canonical.INVALID


def test_a_heading_without_its_level_is_refused_and_one_of_1_0_too() -> None:
    doc = document(block("heading", "标题"))
    assert list(SCHEMA.iter_errors(doc)) and code(lambda: canonical.checked(doc)) == canonical.INVALID
    # JSON Schema counts 1.0 an integer; a level here is one as JSON writes integers (ADR-054)
    assert code(lambda: canonical.checked(document(block("heading", "标题", {"level": 1.0})))) == canonical.INVALID


def test_an_origin_s_page_is_one_as_json_writes_integers() -> None:
    doc = copy.deepcopy(FIXTURE)
    doc["blocks"][0]["origin"]["page"] = 3.0
    SCHEMA.validate(doc)  # JSON Schema counts 3.0 an integer; not here, as with a heading's level (ADR-054)
    assert code(lambda: canonical.checked(doc)) == canonical.INVALID


@pytest.mark.parametrize("kind", CONTENT_SCHEMA["properties"]["source"]["properties"]["kind"]["enum"])
def test_every_source_kind_the_contract_has_is_taken(kind: str) -> None:
    doc = copy.deepcopy(FIXTURE)
    doc["source"]["kind"] = kind
    SCHEMA.validate(doc)
    assert canonical.checked(doc) is doc


SCHEMA_BLOCK: dict[str, Any] = CONTENT_SCHEMA["$defs"]["Block"]
NEEDED_ATTRS: dict[str, dict[str, Any]] = {
    "code": {"raw_code": "x\n"},
    "heading": {"level": 2},
    "image": {"image_state": "missing", "artifact_id": None, "alt": "图"},
}
IMAGE_STATES: list[str] = next(
    rule["then"]["properties"]["attrs"]["properties"]["image_state"]["enum"]
    for rule in SCHEMA_BLOCK["allOf"]
    if "image_state" in rule["then"]["properties"]["attrs"].get("required", [])
)


@pytest.mark.parametrize("kind", SCHEMA_BLOCK["properties"]["type"]["enum"])
def test_every_block_type_the_contract_has_is_taken(kind: str) -> None:
    # review R5-03
    doc = document(block(kind, "文", NEEDED_ATTRS.get(kind, {})))
    SCHEMA.validate(doc)
    assert canonical.checked(doc) is doc


OTHER_ATTRS: list[tuple[str, dict[str, Any]]] = [
    ("code", {"raw_code": "x\n", "language": "python", "highlight": [1]}),
    ("heading", {"level": 2, "marks": [{"start": 0, "end": 1}]}),
    ("image", {"image_state": "missing", "artifact_id": None, "alt": "图", "width": 640}),
]


@pytest.mark.parametrize(("kind", "attrs"), OTHER_ATTRS, ids=[kind for kind, _ in OTHER_ATTRS])
def test_a_typed_block_takes_attributes_of_its_own_and_others_too(kind: str, attrs: dict[str, Any]) -> None:
    # `attrs` is an open object for every type (review R6-03)
    doc = document(block(kind, "文", attrs))
    SCHEMA.validate(doc)
    assert canonical.checked(doc) is doc


@pytest.mark.parametrize("state", IMAGE_STATES)
def test_every_image_state_the_contract_has_is_taken(state: str) -> None:
    attrs = {"image_state": state, "artifact_id": UUID if state == "archived" else None, "alt": "图"}
    doc = document(block("image", "", attrs))
    SCHEMA.validate(doc)
    assert canonical.checked(doc) is doc


def test_what_the_schema_allows_is_allowed() -> None:
    archived = block("image", "", {"image_state": "archived", "artifact_id": UUID, "alt": "图", "caption": "说明"})
    other = block("table", "a|b", {"cells": [["a", "b"]], "anything": None}, id="b_table")  # attrs are open
    nested = block("list", "", children=[block("list_item", "一", id="b_one")], id="b_list")
    doc = document(archived, other, nested)
    doc["source"] = {
        **doc["source"],
        "url": "https://e.org/a",
        "author": None,
        "published_at": "2026-01-02T03:04:05+08:00",
    }
    doc["blocks"][0]["origin"]["page"] = 3
    SCHEMA.validate(doc)
    canonical.checked(doc)


@pytest.mark.parametrize(
    ("path", "value"),
    [(("blocks", 0, "id"), "b_intro\n"), (("blocks", 0, "content_hash"), FIXTURE["blocks"][0]["content_hash"] + "\n")],
    ids=["an id", "a hash"],
)
def test_a_pattern_is_matched_whole_a_trailing_newline_included(path: tuple[Any, ...], value: str) -> None:
    doc = copy.deepcopy(FIXTURE)
    _set(path, value)(doc)
    # The schema's `$` lets a trailing newline through as Python's re.search reads it (ADR-045 point 11): not here.
    assert code(lambda: canonical.checked(doc)) == canonical.INVALID


def _deep() -> list[Any]:
    deep: list[Any] = []
    for _ in range(100_000):
        deep = [deep]
    return deep


UNWRITABLE: list[tuple[str, Callable[[], Any]]] = [
    ("infinity", lambda: json.loads("1e400")),
    ("minus infinity", lambda: json.loads("-1e400")),
    ("not a number", lambda: float("nan")),
    ("a lone surrogate", lambda: json.loads('"\\ud800"')),
    ("nesting too deep to write", _deep),
    ("bytes", lambda: b"x"),
    ("a set", lambda: {"x"}),
    ("an object whose key is not text", lambda: {1: "x"}),
    ("a mapping that is not a JSON object", lambda: collections.UserDict({"x": 1})),
    ("a whole number of a float's own kind", lambda: Whole.ONE),
    ("a number with a fraction of a float's own kind", lambda: Whole.HALF),
    ("text of its own kind", lambda: Text.WORD),
    ("a tuple", lambda: ("a", "b")),
]


class Whole(float, enum.Enum):
    ONE = 1.0
    HALF = 0.5


class Text(enum.StrEnum):
    WORD = "词"


@pytest.mark.parametrize(("name", "value"), UNWRITABLE, ids=[name for name, _ in UNWRITABLE])
def test_a_document_that_cannot_be_written_as_json_is_refused(name: str, value: Callable[[], Any]) -> None:
    # in a block's open attributes, nested; its hash whatever it may be (none can be written)
    odd = block("table", "a|b", {"cells": [["a", "b"]]}, id="b_odd")
    odd["attrs"]["result"] = {"x": [value()]}
    odd["content_hash"] = "0" * 64
    assert code(lambda: canonical.checked(document(odd))) == canonical.INVALID


@pytest.mark.parametrize("where", ["title", "text"])
def test_a_lone_surrogate_in_text_is_refused(where: str) -> None:
    lone = json.loads('"\\udc00"')
    doc = document(block("paragraph", "正文"))
    if where == "title":
        doc["title"] = "题" + lone
    else:
        doc["blocks"][0]["text"] = "正" + lone
        doc["blocks"][0]["content_hash"] = "0" * 64  # none can be written
    assert code(lambda: canonical.checked(doc)) == canonical.INVALID


# A number as written, and as PostgreSQL's jsonb gives it back (it keeps a number's decimal value and reads one with no
# fraction back as an integer; review R2-01): each pair is one number, and hashes alike.
SAME_NUMBER: list[tuple[str, str]] = [
    ("1e20", "100000000000000000000"),
    ("1e300", "1" + "0" * 300),
    ("1.7976931348623157e308", "17976931348623157" + "0" * 292),
    ("100.0", "100"),
    ("1E2", "100"),
    ("-0.0", "0"),
    ("-0", "0"),
    ("1.5e-7", "0.00000015"),
    ("0.1", "0.10"),
]


@pytest.mark.parametrize(("written", "read_back"), SAME_NUMBER, ids=[written for written, _ in SAME_NUMBER])
def test_a_number_hashes_as_its_value_whatever_its_notation(written: str, read_back: str) -> None:
    one, other = json.loads(written), json.loads(read_back)
    assert canonical.canonical_json({"n": [one]}) == canonical.canonical_json({"n": [other]})
    made = [block("table", "n", {"n": value, "cells": []}) for value in (one, other)]
    assert canonical.block_hash(made[0]) == canonical.block_hash(made[1])
    assert fidelity.frozen(made[:1]) == fidelity.frozen(made[1:])


def test_whole_numbers_past_a_float_s_precision_are_written_whole() -> None:
    # 2**53 and the next: a float has no room for the second (review R6-01)
    assert canonical.canonical_json({"n": 9007199254740992}) == b'{"n":9007199254740992}'
    assert canonical.canonical_json({"n": 9007199254740993}) == b'{"n":9007199254740993}'
    before = [block("table", "n", {"cells": [[9007199254740992]]}, id="b_t")]
    after = [block("table", "n", {"cells": [[9007199254740993]]}, id="b_t")]
    assert canonical.block_hash(before[0]) != canonical.block_hash(after[0])
    assert fidelity.frozen(before) != fidelity.frozen(after)
    assert not fidelity.preserved(before, after)


def test_a_number_with_a_fraction_and_a_truth_stay_as_they_are() -> None:
    assert (
        canonical.canonical_json([1.5e-07, 0.1, -2.5, True, False, 1, None]) == b"[1.5e-07,0.1,-2.5,true,false,1,null]"
    )


def test_the_one_serialization_takes_json_s_own_kinds_alone() -> None:
    for value in (("a", "b"), collections.UserDict({"x": 1}), Whole.ONE, Text.WORD, b"x"):
        with pytest.raises(TypeError):
            canonical.canonical_json({"x": [value]})


def test_the_one_serialization_writes_no_number_json_has_not() -> None:
    for value in (float("inf"), float("-inf"), float("nan")):
        with pytest.raises(ValueError):
            canonical.canonical_json({"x": value})


# ---------------------------------------------------------------- the tree


def test_the_codes_are_the_ones_adr_054_writes() -> None:
    loop = block("quote", "", id="b_loop")
    loop["children"].append(loop)
    changed = block("paragraph", "原文")
    changed["text"] += "改"
    cases = [
        ("AST_LIMIT_EXCEEDED", document(nested(33))),
        ("AST_CYCLE", document(loop)),
        ("AST_INVALID", {"blocks": "x"}),
        ("AST_DUPLICATE_ID", document(block("paragraph", "一", id="b_a"), block("paragraph", "二", id="b_a"))),
        ("AST_HASH_MISMATCH", document(changed)),
    ]
    for written, doc in cases:
        with pytest.raises(Invalid) as caught:
            canonical.checked(doc)
        assert (caught.value.code, str(caught.value)) == (written, written)  # the code, and nothing of the document


def nested(depth: int) -> dict[str, Any]:
    """A list `depth` levels below the top, each level's block an id of its own."""
    deepest = block("paragraph", "底", id=f"b_{depth}")
    for level in range(depth - 1, -1, -1):
        deepest = block("quote", "", id=f"b_{level}", children=[deepest])
    return deepest


def test_thirty_two_levels_below_the_top_and_no_more() -> None:
    canonical.checked(document(nested(32)))  # docs/10 section 8, as written there
    assert code(lambda: canonical.checked(document(nested(33)))) == canonical.LIMIT


def test_twenty_thousand_blocks_in_all_and_no_more() -> None:
    # two lists of 9,999 items each and the lists: 20,000 (docs/10 section 8), no list past the schema's 10,000
    top = [block("list", "", id=f"b_l{n}", children=[]) for n in range(2)]
    for n in range(19_998):
        top[n % 2]["children"].append(block("list_item", "", id=f"b_i{n}"))
    canonical.checked(document(*top))
    top[0]["children"].append(block("list_item", "", id="b_more"))
    assert code(lambda: canonical.checked(document(*top))) == canonical.LIMIT


def test_twenty_thousand_blocks_at_the_top_and_no_more() -> None:
    top = [block("paragraph", "", id=f"b_{n}") for n in range(20_000)]
    canonical.checked(document(*top))
    assert code(lambda: canonical.checked(document(*top, block("paragraph", "", id="b_more")))) == canonical.LIMIT


def test_a_block_has_ten_thousand_children_and_no_more() -> None:
    def wide(count: int) -> dict[str, Any]:
        return document(
            block("list", "", id="b_l", children=[block("list_item", "", id=f"b_i{n}") for n in range(count)])
        )

    canonical.checked(wide(10_000))
    doc = wide(10_001)  # 10,002 blocks in all, within the tree's 20,000: the schema's maxItems refuses it
    assert list(SCHEMA.iter_errors(doc))
    assert code(lambda: canonical.checked(doc)) == canonical.INVALID


class Counted(list[Any]):
    """A list that counts how many of its items have been read through it."""

    read = 0

    def __iter__(self) -> Iterator[Any]:
        for item in super().__iter__():
            self.read += 1
            yield item


def test_the_walk_reads_no_block_past_the_limit() -> None:
    # the 20,001st block is past the limit (review R2-04); walk reads the sequence it is given as it goes (checked
    # gives it a document's own list; a block's children are read the same way, one level's iterator each)
    siblings = Counted([block("paragraph", "叶")] * 30_000)
    with pytest.raises(Invalid) as caught:
        for _ in canonical.walk(siblings):
            pass
    assert (caught.value.code, siblings.read) == ("AST_LIMIT_EXCEEDED", 20_001)


def _lines_walked(doc: dict[str, Any]) -> int:
    """How many lines of canonical.walk ran while `checked` refused the document (sys.settrace: a count, not a time)."""
    walk_code, count, found = canonical.walk.__code__, 0, sys.gettrace()

    def tracer(frame: FrameType, event: str, arg: Any) -> Any:
        nonlocal count
        if frame.f_code is not walk_code:
            return None
        count += event == "line"
        return tracer

    sys.settrace(tracer)
    try:
        with pytest.raises(Invalid) as caught:
            canonical.checked(doc)
    finally:
        sys.settrace(found)  # the tracer the thread had (a debugger, coverage) back, not none (CLOSE-02)
    assert caught.value.code == "AST_LIMIT_EXCEEDED"
    return count


def test_the_line_count_puts_back_the_tracer_it_found() -> None:
    # closing check CLOSE-02: a tracer installed before the probe still gets the events after it
    seen: list[str] = []

    def outer(frame: FrameType, event: str, arg: Any) -> Any:
        seen.append(frame.f_code.co_name)
        return None

    def after_the_probe() -> None:
        pass

    doc = copy.deepcopy(FIXTURE)
    doc["blocks"] = [block("paragraph", "叶")] * 20_001
    previous = sys.gettrace()
    sys.settrace(outer)
    try:
        _lines_walked(doc)
        left = sys.gettrace()
        after_the_probe()
    finally:
        sys.settrace(previous)
    assert left is outer
    assert "after_the_probe" in seen


@pytest.mark.parametrize("where", ["top", "nested"])
def test_the_walk_stops_at_the_same_place_whatever_lies_past_the_limit(where: str) -> None:
    # two documents alike up to the limit, one with twice as many blocks past it: the walk does the same work on each,
    # so nothing past the limit is read, under a block too (review R6-02)
    leaf = block("paragraph", "叶")

    def wide(count: int) -> dict[str, Any]:
        doc = copy.deepcopy(FIXTURE)
        siblings = [leaf] * count
        doc["blocks"] = siblings if where == "top" else [block("list", "", id="b_wide", children=siblings)]
        return doc

    assert _lines_walked(wide(30_000)) == _lines_walked(wide(60_000))


class Uncomparable:
    """Past the limit, where nothing is read: compared with anything (`{} in children`), it fails the test."""

    def __eq__(self, other: object) -> bool:
        raise AssertionError("compared past the limit")

    __ne__ = __eq__


BAD = ["None", "a block that fails a comparison", "a block with no list of children", "a block with no children"]


def bad_block(bad: str, parent: Any = None) -> Any:
    """What lies past a limit: no block at all, a block that fails any comparison, a block whose children are no list
    (review R3-01), a block with no children at all (review R4-02), or its own parent."""
    if bad == "None":
        return None
    if bad == "a block that fails a comparison":
        return Uncomparable()
    if bad == "a block with no list of children":
        return block("paragraph", "坏", children=None)
    if bad == "a block with no children":
        return {key: value for key, value in block("paragraph", "坏").items() if key != "children"}
    return parent


@pytest.mark.parametrize("bad", BAD)
@pytest.mark.parametrize("where", ["top", "nested"])
def test_a_bad_block_past_the_limit_is_never_looked_at(where: str, bad: str) -> None:
    # closing check CLOSE-01: past the limit nothing is read, not by a scan of a whole level either (`None in
    # children`, `{} in children` run in C: a line count does not see them, and a None no scan for something else,
    # review R1-01); the refusal is the limit's, not the bad block's
    siblings: list[Any] = [block("paragraph", "叶")] * 30_000 + [bad_block(bad)]
    doc = copy.deepcopy(FIXTURE)
    doc["blocks"] = siblings if where == "top" else [block("list", "", id="b_wide", children=siblings)]
    assert code(lambda: canonical.checked(doc)) == canonical.LIMIT


@pytest.mark.parametrize("bad", ["None", "a block with no list of children", "a block with no children"])
@pytest.mark.parametrize("where", ["top", "nested"])
def test_a_bad_first_block_of_a_level_past_the_limit_is_refused_for_what_it_is(where: str, bad: str) -> None:
    # the walk reads block by block (ADR-054 point 3): a bad block before the limit is refused for what it is, though
    # its level holds more blocks than the limit; no count of a whole level comes first (review R3, a follow-up)
    siblings: list[Any] = [bad_block(bad)] + [block("paragraph", "叶")] * 30_000
    doc = copy.deepcopy(FIXTURE)
    doc["blocks"] = siblings if where == "top" else [block("list", "", id="b_wide", children=siblings)]
    assert code(lambda: canonical.checked(doc)) == canonical.INVALID


PAST = ["a block past the 20,000th", "a child past the 20,000th", "a block 33 levels down"]


@pytest.mark.parametrize(
    ("where", "bad"),
    [(where, bad) for where in PAST for bad in BAD] + [(where, "its own parent") for where in PAST[1:]],
)
def test_the_first_block_past_a_limit_is_refused_by_it_whatever_it_is(where: str, bad: str) -> None:
    # review R1-02, R2-01, R3-01: the block that first goes past a limit is past it, so nothing is done with it, not
    # even a comparison, a look at its children or among its ancestors: the limit refuses it even when it is no block
    # at all, has no list of children, or is its own parent
    leaf = block("paragraph", "叶")
    doc = copy.deepcopy(FIXTURE)
    parent: Any = None
    if where == "a block past the 20,000th":
        level = doc["blocks"] = [leaf] * canonical.MAX_BLOCKS
    elif where == "a child past the 20,000th":
        parent = block("list", "", id="b_wide", children=[leaf] * (canonical.MAX_BLOCKS - 1))
        level, doc["blocks"] = parent["children"], [parent]
    else:
        top = parent = nested(canonical.MAX_DEPTH)
        while parent["children"]:
            parent = parent["children"][0]
        level, doc["blocks"] = parent["children"], [top]
    level.append(bad_block(bad, parent))
    assert code(lambda: canonical.checked(doc)) == canonical.LIMIT


AFTER = ["subtrees that fill the count, at the top", "subtrees that fill the count, in a block",
         "a subtree past the depth, at the top", "a subtree past the depth, in a block"]  # fmt: skip


@pytest.mark.parametrize("bad", BAD)
@pytest.mark.parametrize("where", AFTER)
def test_a_bad_block_after_a_subtree_that_goes_past_a_limit_is_never_looked_at(where: str, bad: str) -> None:
    # review R4-01: the bounds are on the walk in document order, across subtrees: once the blocks before it fill the
    # count, or one of them is past the depth, a sibling after them is past the limit too, though its own level holds
    # few blocks; nothing reads it first (no scan of a level up to the count, or up to what is left of it)
    leaf = block("paragraph", "叶")

    def wide(name: str, count: int) -> dict[str, Any]:
        return block("list", "", id=name, children=[leaf] * count)

    if where == "subtrees that fill the count, at the top":  # two lists of 1 + 9,999: 20,000 blocks before it
        level: list[Any] = [wide("b_a", 9_999), wide("b_b", 9_999)]
    elif where == "subtrees that fill the count, in a block":  # 1 + 10,000 + 9,999 = 20,000 blocks before it
        level = [wide("b_a", 9_999), wide("b_b", 9_998)]
    elif where == "a subtree past the depth, at the top":
        level = [nested(canonical.MAX_DEPTH + 1)]
    else:  # under the block at the top, its deepest block is 33 levels down
        level = [nested(canonical.MAX_DEPTH)]
    level.append(bad_block(bad))
    doc = copy.deepcopy(FIXTURE)
    doc["blocks"] = level if where.endswith("at the top") else [block("list", "", id="b_wide", children=level)]
    assert code(lambda: canonical.checked(doc)) == canonical.LIMIT


class Unreadable(list[Any]):
    """A list of another kind, which may not be read through."""

    def __iter__(self) -> Iterator[Any]:
        raise TypeError("not to be read")


@pytest.mark.parametrize("where", ["the blocks", "a block's children"])
def test_a_list_of_another_kind_is_refused_before_it_is_read(where: str) -> None:
    # review R5-01
    odd = Unreadable([block("paragraph", "一")])
    doc = copy.deepcopy(FIXTURE)
    doc["blocks"] = odd if where == "the blocks" else [block("list", "", id="b_l", children=odd)]
    assert code(lambda: canonical.checked(doc)) == "AST_INVALID"


@pytest.mark.parametrize("where", ["top", "nested"])
def test_the_walk_stops_at_the_limit_without_laying_out_the_rest(where: str) -> None:
    # a million siblings: the walk reads them one at a time, and refuses at the 20,001st block without first taking
    # up room for every other one (extract review R1-03); less than a pointer's worth (8 bytes) a sibling, at most
    leaf = block("paragraph", "叶")
    siblings = [leaf] * 1_000_000
    doc = copy.deepcopy(FIXTURE)
    doc["blocks"] = siblings if where == "top" else [block("list", "", id="b_wide", children=siblings)]
    tracemalloc.start()
    try:
        assert code(lambda: canonical.checked(doc)) == canonical.LIMIT
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 8 * len(siblings), peak


def test_a_block_that_is_its_own_ancestor_is_refused() -> None:
    loop = block("quote", "", id="b_loop")
    loop["children"].append(loop)
    assert code(lambda: canonical.checked(document(loop))) == canonical.CYCLE


@pytest.mark.parametrize("where", ["the document", "a block"])
@pytest.mark.parametrize("odd", [weakref.WeakKeyDictionary, lambda: collections.UserDict({"blocks": []})],
                         ids=["a WeakKeyDictionary", "a UserDict"])  # fmt: skip
def test_a_mapping_that_is_not_a_json_object_is_refused_before_it_is_read(where: str, odd: Callable[[], Any]) -> None:
    # a WeakKeyDictionary's get raises for a text key (review R4-02); a UserDict's does not
    doc: Any = odd() if where == "the document" else document(odd())
    assert code(lambda: canonical.checked(doc)) == "AST_INVALID"


def test_a_block_with_no_list_of_children_is_refused() -> None:
    odd = block("quote", "")
    odd["children"] = None
    assert code(lambda: canonical.checked(document(odd))) == canonical.INVALID
    assert code(lambda: canonical.checked({"blocks": "x"})) == canonical.INVALID


def test_an_id_is_once_a_version_nested_ones_too() -> None:
    twice = document(
        block("paragraph", "一", id="b_a"), block("quote", "", id="b_q", children=[block("paragraph", "二", id="b_a")])
    )
    assert code(lambda: canonical.checked(twice)) == canonical.DUPLICATE_ID


@pytest.mark.parametrize("where", ["top", "nested"])
def test_a_block_s_hash_is_its_payload_s(where: str) -> None:
    inner = block("paragraph", "原文")
    outer = block("quote", "引", id="b_q", children=[inner])
    changed = inner if where == "nested" else outer
    changed["text"] += "改"  # its hash now another payload's
    assert code(lambda: canonical.checked(document(outer))) == canonical.HASH_MISMATCH


def test_a_block_s_hash_is_of_its_type_text_and_attrs_alone() -> None:
    one = block("code", "x\n", {"raw_code": "x\n", "language": "python"})
    other = {**one, "id": "b_other", "origin": {"locator": "elsewhere"}, "children": [block("paragraph", "子")]}
    assert canonical.block_hash(one) == canonical.block_hash(other) == canonical.block_hash(dict(reversed(one.items())))
    for key, value in (("type", "math"), ("text", "y\n"), ("attrs", {"raw_code": "x\n", "language": "go"})):
        assert canonical.block_hash({**one, key: value}) != canonical.block_hash(one)
    assert FIXTURE["blocks"][1]["content_hash"] == canonical.block_hash(FIXTURE["blocks"][1])  # the fixture's own


def test_a_version_s_hash_is_of_the_whole_document_whatever_its_keys_order() -> None:
    again = json.loads(json.dumps(FIXTURE, sort_keys=True))
    assert canonical.document_hash(FIXTURE) == canonical.document_hash(dict(reversed(again.items())))
    # the fixture's canonical JSON as another program writes it: `jq -cS . fixtures/canonical_article.json | tr -d
    # '\n' | sha256sum` (sorted keys, no spaces, UTF-8 as written)
    assert canonical.document_hash(FIXTURE) == "ab41bdb9832c80fc9a1ae8b430bf167f9c71edb7a11eae848ffc21aac29a89e6"


def _add_child(doc: dict[str, Any]) -> None:
    doc["blocks"][0]["children"].append(block("paragraph", "子", id="b_child"))


def _reorder(doc: dict[str, Any]) -> None:
    doc["blocks"].reverse()


# Each part of a version: each changes its hash (ADR-054 point 4).
VERSION_PARTS: list[tuple[str, Callable[[dict[str, Any]], None]]] = [
    ("the title", _set(("title",), "另一个")),
    ("the language", _set(("language",), "en")),
    ("the source's kind", _set(("source", "kind"), "api")),
    ("the source's url", _set(("source", "url"), "https://e.org/a")),
    ("the source's author", _set(("source", "author"), "某人")),
    ("the capture time", _set(("source", "captured_at"), "2026-09-14T09:00:01Z")),
    ("a block's id", _set(("blocks", 0, "id"), "b_other")),
    ("a block's text", _set(("blocks", 0, "text"), "另一句")),
    ("a block's attrs", _set(("blocks", 1, "attrs", "language"), "go")),
    ("a block's hash", _set(("blocks", 0, "content_hash"), "0" * 64)),
    ("a block's origin", _set(("blocks", 0, "origin", "locator"), "article p")),
    ("a block's page", _set(("blocks", 0, "origin", "page"), 2)),
    ("a block's children", _add_child),
    ("the blocks' order", _reorder),
]


@pytest.mark.parametrize(("name", "change"), VERSION_PARTS, ids=[name for name, _ in VERSION_PARTS])
def test_a_version_s_hash_changes_with_each_of_its_parts(name: str, change: Callable[[dict[str, Any]], None]) -> None:
    doc = copy.deepcopy(FIXTURE)
    change(doc)
    assert canonical.document_hash(doc) != canonical.document_hash(FIXTURE)


# ---------------------------------------------------------------- fidelity (validation/reference.py's cases too)


def body() -> list[dict[str, Any]]:
    return [
        block("paragraph", "原作者观点保持。", id="b_p"),
        block("code", "print(1)\n", {"raw_code": "print(1)\n"}, id="b_c"),
        block("math", "x <= 5", id="b_m"),
        block("table", "speed|3.2", {"cells": [["speed", "3.2"]]}, id="b_t"),
    ]


def test_whitespace_in_text_is_no_change() -> None:
    after = body()
    after[0]["text"] = "原作者\n观点保持。"
    assert fidelity.preserved(body(), after)


@pytest.mark.parametrize("index", [0, 1, 2, 3])
def test_a_word_more_in_any_block_is_a_change(index: int) -> None:
    after = body()
    after[index]["text"] += "新的事实"
    assert not fidelity.preserved(body(), after)


def test_a_code_block_s_indentation_is_kept() -> None:
    after = body()
    after[1]["attrs"]["raw_code"] = "  print(1)\n"
    assert not fidelity.preserved(body(), after)


def test_a_code_block_s_language_alone_may_change_and_nothing_else_s() -> None:
    before, after = body(), body()
    after[1]["attrs"]["language"] = "python"
    assert fidelity.preserved(before, after) and fidelity.frozen(before) == fidelity.frozen(after)
    before[3]["attrs"]["language"], after[3]["attrs"]["language"] = "zh", "en"
    assert not fidelity.preserved(before, after)


def reference_frozen_hash(b: dict[str, Any]) -> str:
    """validation/reference.py's frozen_hash, written out: its type, its text and its attributes but a code block's
    language, as a JSON array."""
    attrs = {key: value for key, value in b["attrs"].items() if not (b["type"] == "code" and key == "language")}
    payload = [b["type"], b["text"], json.dumps(attrs, ensure_ascii=False, sort_keys=True, separators=(",", ":"))]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def test_frozen_is_the_frozen_blocks_hashes_in_document_order() -> None:
    inner_code = block("code", "a = 1\n", {"raw_code": "a = 1\n", "language": "python"}, id="b_ic")
    inner_math = block("math", "e^{i\\pi}", {"display": "block"}, id="b_im")
    table = block("table", "a|b", {"cells": [["a", "b"]]}, id="b_t")
    tree = [
        block("paragraph", "前", id="b_p"),
        block("list", "", id="b_l", children=[block("list_item", "", id="b_li", children=[inner_code])]),
        block("quote", "", id="b_q", children=[inner_math]),
        table,
    ]
    assert fidelity.frozen(tree) == [reference_frozen_hash(b) for b in (inner_code, inner_math, table)]
    assert fidelity.frozen([block("paragraph", "无")]) == []


def test_a_frozen_block_comes_before_the_frozen_blocks_inside_it() -> None:
    # document order is a block, then what it holds (review R5-02)
    def code_block() -> dict[str, Any]:
        return block("code", "x = 1\n", {"raw_code": "x = 1\n"}, id="b_c")

    holding = [block("table", "", {"cells": [["x = 1"]]}, id="b_t", children=[code_block()])]
    assert fidelity.frozen(holding) == [reference_frozen_hash(holding[0]), reference_frozen_hash(code_block())]
    moved = [code_block(), block("table", "", {"cells": [["x = 1"]]}, id="b_t")]  # the text the same
    assert not fidelity.preserved(holding, moved)


@pytest.mark.parametrize(
    ("index", "text"), [(1, "print( 1)\n"), (2, "x<=5"), (3, "speed | 3.2")], ids=["code", "math", "table"]
)
def test_whitespace_inside_a_frozen_block_is_a_change(index: int, text: str) -> None:
    after = body()
    after[index]["text"] = text  # the text of the whole body the same, whitespace aside
    assert not fidelity.preserved(body(), after)


@pytest.mark.parametrize(("index", "key", "value"), [(2, "display", "block"), (3, "cells", [["speed", "3.3"]])],
                         ids=["math", "table"])  # fmt: skip
def test_a_frozen_block_s_attributes_alone_changed_is_a_change(index: int, key: str, value: Any) -> None:
    after = body()
    after[index]["attrs"][key] = value
    assert not fidelity.preserved(body(), after)


@pytest.mark.parametrize("container", ["list", "quote", "table"])
def test_frozen_blocks_inside_other_blocks_are_frozen(container: str) -> None:
    def tree(raw: str) -> list[dict[str, Any]]:
        inner = block("code", raw, {"raw_code": raw}, id="b_inner")
        return [block(container, "", {"cells": []} if container == "table" else {}, id="b_outer", children=[inner])]

    assert fidelity.preserved(tree("a = 1\n"), tree("a = 1\n"))
    assert not fidelity.preserved(tree("a = 1\n"), tree("a  = 1\n"))  # whitespace inside code is content


def test_frozen_blocks_keep_their_order_and_number() -> None:
    reordered = body()
    reordered[1], reordered[2] = reordered[2], reordered[1]
    assert not fidelity.preserved(body(), reordered)
    # the same text, other attributes: their order alone tells them apart
    tables = [block("table", "a|b", {"cells": [["a", "b"]]}, id="b_1"),
              block("table", "a|b", {"cells": [["a", "b"]], "spans": [[1, 2]]}, id="b_2")]  # fmt: skip
    assert not fidelity.preserved(tables, list(reversed(tables)))
    assert not fidelity.preserved(body(), [b for b in body() if b["type"] != "math"])


@pytest.mark.parametrize("container", ["quote", "list"])
def test_a_nested_block_s_text_changed_alone_is_a_change(container: str) -> None:
    # validation/test_reference.py's test_nested_paragraph_text_preservation (review R2-03)
    def tree(text: str) -> list[dict[str, Any]]:
        return [block(container, "引", id="b_c", children=[block("paragraph", text, id="b_p")])]

    assert fidelity.preserved(tree("A"), tree("A"))
    assert not fidelity.preserved(tree("A"), tree("B"))


@pytest.mark.parametrize("change", ["dropped", "added"])
def test_a_frozen_block_with_no_text_dropped_or_added_is_a_change(change: str) -> None:
    # its content all in its attributes: the text alone would not tell (review R3-03)
    empty = block("table", "", {"cells": [["a", "b"]]}, id="b_empty")
    with_it = [*body(), empty]
    before, after = (with_it, body()) if change == "dropped" else (body(), with_it)
    assert not fidelity.preserved(before, after)


def test_paragraphs_merged_with_their_text_in_order_are_no_change() -> None:
    two = [block("paragraph", "第一句。", id="b_1"), block("paragraph", "第二句。", id="b_2")]
    assert fidelity.preserved(two, [block("paragraph", "第一句。第二句。", id="b_1")])
    assert not fidelity.preserved(two, [block("paragraph", "第二句。第一句。", id="b_1")])


def test_a_container_s_text_is_its_own() -> None:
    before = [block("quote", "引言", id="b_q", children=[block("paragraph", "正文", id="b_p")])]
    after = [block("quote", "引言正文", id="b_q", children=[block("paragraph", "正文", id="b_p")])]
    assert not fidelity.preserved(before, after)  # its children's text once more is text added


def test_fidelity_walks_within_the_bounds() -> None:
    with pytest.raises(Invalid) as caught:
        fidelity.preserved([nested(canonical.MAX_DEPTH + 1)], body())
    assert caught.value.code == canonical.LIMIT
