"""The Canonical AST (T007 slice 1, ADR-054): contracts/content.schema.json as strict, the patterns matched whole, the
tree's bounds, ids once a version, each block's payload hash, a version's hash; and what keeps a body faithful from one
version to the next (fidelity, as validation/reference.py's validate_preservation)."""

import copy
import json
from collections.abc import Callable
from typing import Any

import pytest
from conftest import ROOT
from jsonschema import Draft202012Validator, FormatChecker

from app.content import canonical, fidelity
from app.content.canonical import Invalid

SCHEMA = Draft202012Validator(
    json.loads((ROOT / "contracts/content.schema.json").read_text("utf-8")), format_checker=FormatChecker()
)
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
    parsed = canonical.checked(FIXTURE)
    assert [b.id for b in parsed.blocks] == ["b_intro", "b_code", "b_image"]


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


# ---------------------------------------------------------------- the tree


def nested(depth: int) -> dict[str, Any]:
    """A list `depth` levels below the top, each level's block an id of its own."""
    deepest = block("paragraph", "底", id=f"b_{depth}")
    for level in range(depth - 1, -1, -1):
        deepest = block("quote", "", id=f"b_{level}", children=[deepest])
    return deepest


def test_thirty_two_levels_below_the_top_and_no_more() -> None:
    canonical.checked(document(nested(canonical.MAX_DEPTH)))
    assert code(lambda: canonical.checked(document(nested(canonical.MAX_DEPTH + 1)))) == canonical.LIMIT


def test_twenty_thousand_blocks_in_all_and_no_more() -> None:
    top = [block("list", "", id=f"b_l{n}", children=[]) for n in range(4)]
    for n in range(canonical.MAX_BLOCKS - 4):
        top[n % 4]["children"].append(block("list_item", "", id=f"b_i{n}"))
    canonical.checked(document(*top))
    top[0]["children"].append(block("list_item", "", id="b_more"))
    assert code(lambda: canonical.checked(document(*top))) == canonical.LIMIT


def test_a_block_that_is_its_own_ancestor_is_refused() -> None:
    loop = block("quote", "", id="b_loop")
    loop["children"].append(loop)
    assert code(lambda: canonical.checked(document(loop))) == canonical.CYCLE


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
    for change in (_set(("title",), "另一个"), _set(("blocks", 0, "id"), "b_other"), _set(("source", "kind"), "api")):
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


def test_a_container_s_text_is_its_own() -> None:
    before = [block("quote", "引言", id="b_q", children=[block("paragraph", "正文", id="b_p")])]
    after = [block("quote", "引言正文", id="b_q", children=[block("paragraph", "正文", id="b_p")])]
    assert not fidelity.preserved(before, after)  # its children's text once more is text added


def test_fidelity_walks_within_the_bounds() -> None:
    with pytest.raises(Invalid) as caught:
        fidelity.preserved([nested(canonical.MAX_DEPTH + 1)], body())
    assert caught.value.code == canonical.LIMIT
