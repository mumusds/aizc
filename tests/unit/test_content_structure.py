"""Structure operations on a version's body (T007 slice 8, ADR-061; docs/10 section 4, prompts/structure.md,
contracts/structure_ops.schema.json): a reply taken only as the contract has it, about the version asked about; each
operation applied only where the document allows it, the others refused one by one; and the result checked whole
(canonical, the frozen blocks and the text kept, every block there or merged, the links the same)."""

import copy
import json
from collections.abc import Callable
from typing import Any

import pytest
from conftest import ROOT
from jsonschema import Draft202012Validator, FormatChecker

from app.ai import adapter
from app.content import canonical, fidelity, structure
from app.content import extract as extracting
from app.content.canonical import Invalid

VERSION = "6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e4f"
SCHEMA = Draft202012Validator(
    json.loads((ROOT / "contracts" / "structure_ops.schema.json").read_text()), format_checker=FormatChecker()
)


def document(html: str) -> dict[str, Any]:
    found = extracting.extract(html, "https://e.org/a")
    made = {"schema_version": "1.0", "title": found["title"], "language": found["language"],
            "source": {"kind": "manual", "url": "https://e.org/a", "captured_at": "2026-12-08T09:00:00Z"},
            "blocks": found["blocks"]}  # fmt: skip
    canonical.checked(made)
    return made


def edited(html: str, change: Callable[[list[dict[str, Any]]], Any]) -> dict[str, Any]:
    """The document of `html` changed where the contract allows (a block holding blocks, attrs an open object), its
    blocks hashed anew, and checked."""
    made = document(html)
    change(made["blocks"])
    for block in canonical.walk(made["blocks"]):
        block["content_hash"] = canonical.block_hash(block)  # type: ignore[index]
    canonical.checked(made)
    return made


def reply(*operations: dict[str, Any]) -> dict[str, Any]:
    return {"schema_version": "2.0", "source_version_id": VERSION,
            "operations": [{"reason": "r", **operation} for operation in operations]}  # fmt: skip


def run(html: str, *operations: dict[str, Any]) -> structure.Applied:
    given = reply(*operations)
    assert SCHEMA.is_valid(given)  # each reply here is the contract's
    return structure.applied(document(html), structure.parsed(given, VERSION))


def shape(found: structure.Applied) -> list[tuple[str, str, str]]:
    return [(block["id"], block["type"], block["text"]) for block in canonical.walk(found.document["blocks"])]


@pytest.mark.parametrize(
    "spoil",
    [
        lambda r: r.update(schema_version="1.0"),
        lambda r: r.update(more=1),
        lambda r: r.update(source_version_id="not-a-uuid"),
        lambda r: r.update(source_version_id="00000000-0000-4000-8000-000000000000"),  # another version's
        lambda r: r["operations"].append({"op": "rewrite", "block_ids": ["b_1"], "reason": "r"}),
        lambda r: r["operations"].append({"op": "fold", "block_ids": [], "reason": "r"}),
        lambda r: r["operations"].append({"op": "fold", "block_ids": [f"b_{n}" for n in range(1, 12)], "reason": "r"}),
        lambda r: r["operations"].append({"op": "fold", "block_ids": ["b_1\n"], "reason": "r"}),
        lambda r: r["operations"].append({"op": "fold", "block_ids": ["b_1"], "reason": ""}),
        lambda r: r["operations"].append({"op": "fold", "block_ids": ["b_1"]}),
        lambda r: r["operations"].append({"op": "fold", "block_ids": ["b_1"], "reason": "r", "text": "new"}),
        lambda r: r["operations"].append({"op": "set_heading", "block_ids": ["b_1"], "reason": "r"}),
        lambda r: r["operations"].append({"op": "set_heading", "block_ids": ["b_1"], "level": 7, "reason": "r"}),
        lambda r: r["operations"].append({"op": "set_heading", "block_ids": ["b_1"], "level": "2", "reason": "r"}),
        lambda r: r["operations"].append({"op": "set_code_language", "block_ids": ["b_1"], "reason": "r"}),
        lambda r: r["operations"].append(
            {"op": "set_code_language", "block_ids": ["b_1", "b_2"], "language": "go", "reason": "r"}
        ),
        lambda r: r["operations"].append(
            {"op": "set_code_language", "block_ids": ["b_1"], "language": "Go", "reason": "r"}
        ),
        lambda r: r["operations"].append(
            {"op": "set_code_language", "block_ids": ["b_1"], "language": "go\n", "reason": "r"}
        ),
        lambda r: r["operations"].append({"op": "fold", "block_ids": ["b_1"], "language": None, "reason": "r"}),
        lambda r: r["operations"].extend([{"op": "fold", "block_ids": ["b_1"], "reason": "r"}] * 100),  # 101
        lambda r: r.pop("operations"),
    ],
)
def test_a_reply_that_is_not_the_contract_s_is_void_all_of_it(spoil: Any) -> None:
    given = reply({"op": "fold", "block_ids": ["b_1"]})
    spoil(given)
    with pytest.raises(Invalid) as caught:
        structure.parsed(given, VERSION)
    assert caught.value.code == structure.OPS_INVALID


def fold(**more: Any) -> dict[str, Any]:
    return {"op": "fold", "block_ids": ["b_1"], "reason": "r", **more}


def labelled(language: Any) -> dict[str, Any]:
    return {"op": "set_code_language", "block_ids": ["b_1"], "language": language, "reason": "r"}


@pytest.mark.parametrize(
    ("operations", "taken"),
    [
        ([fold()] * 100, True), ([fold()] * 101, False),
        ([fold(reason="r" * 500)], True), ([fold(reason="r" * 501)], False), ([fold(reason=5)], False),
        ([fold(evidence="e" * 1000)], True), ([fold(evidence="e" * 1001)], False), ([fold(evidence="")], True),
        ([fold(evidence=5)], False), ([fold(evidence=None)], False), ([fold(evidence=["e"])], False),
        ([labelled("a" * 30)], True), ([labelled("a" * 31)], False), ([labelled("")], False), ([labelled(5)], False),
        ([fold(block_ids=["b_" + "x" * 80])], True), ([fold(block_ids=["b_" + "x" * 81])], False),
        ([fold(block_ids=["b_"])], False), ([fold(block_ids=[5])], False),
        ([fold(block_ids=[f"b_{n}" for n in range(10)])], True),
        ([fold(), fold(evidence="e" * 1001)], False),  # one past a bound voids the others too
    ],
)  # fmt: skip
def test_a_reply_at_each_bound_the_contract_sets_and_one_past_it(operations: list[Any], taken: bool) -> None:
    """R1-05: each bound and type of contracts/structure_ops.schema.json, at it and one past it, as the contract's own
    validator reads them; a reply one past any is void, all of it."""
    given = {"schema_version": "2.0", "source_version_id": VERSION, "operations": operations}
    assert SCHEMA.is_valid(given) is taken
    if taken:
        assert len(structure.parsed(given, VERSION).operations) == len(operations)
    else:
        with pytest.raises(Invalid) as caught:
            structure.parsed(given, VERSION)
        assert caught.value.code == structure.OPS_INVALID


def test_a_reply_names_its_version_in_either_case() -> None:
    given = reply({"op": "fold", "block_ids": ["b_1"]})
    given["source_version_id"] = VERSION.upper()
    assert SCHEMA.is_valid(given)
    assert structure.parsed(given, VERSION).source_version_id == VERSION.upper()


VOID = object()


@pytest.mark.parametrize(
    ("written", "level"),
    [
        ("2", 2), ("2.0", 2), ("2e0", 2), ("20e-1", 2), ("null", None), ("6", 6), ("6.0", 6), ("1", 1),
        ("2.5", VOID), ("true", VOID), ('"2"', VOID), ("7", VOID), ("0", VOID), ("1e999999999", VOID),
    ],
)  # fmt: skip
def test_a_level_is_read_as_the_schema_reads_it_however_the_number_is_written(written: str, level: Any) -> None:
    given = (
        f'{{"schema_version": "2.0", "source_version_id": "{VERSION}", "operations": '
        f'[{{"op": "set_heading", "block_ids": ["b_1"], "level": {written}, "reason": "r"}}]}}'
    )
    assert SCHEMA.is_valid(json.loads(given)) is (level is not VOID)  # the contract's own reading
    for read in (json.loads(given), adapter.parse(given.encode())):  # floats, or every number a Decimal
        if level is VOID:
            with pytest.raises(Invalid):
                structure.parsed(read, VERSION)
        else:
            found = structure.parsed(read, VERSION).operations[0].level
            assert (found, type(found)) == (level, type(level))


def test_set_heading_makes_paragraphs_headings_of_the_level_and_keeps_their_marks() -> None:
    html = "<h3>旧</h3><p>引言<sup>1</sup></p><p>正文</p>"
    found = run(html, {"op": "set_heading", "block_ids": ["b_2", "b_1"], "level": 2})
    assert shape(found) == [("b_1", "heading", "旧"), ("b_2", "heading", "引言1"), ("b_3", "paragraph", "正文")]
    assert [block["attrs"] for block in found.document["blocks"]] == [
        {"level": 2},
        {"level": 2, "marks": [{"type": "sup", "start": 2, "end": 3}]},
        {},
    ]
    assert (found.applied, found.refused) == ([0], [])


def test_merge_adjacent_joins_paragraphs_into_the_first_and_moves_their_marks() -> None:
    found = run(
        "<p>被换行</p><p>拆开的<a href='/x'>一句</a></p><p>and <code>this</code></p><p>after</p>",
        {"op": "merge_adjacent", "block_ids": ["b_1", "b_2", "b_3"]},
    )
    assert shape(found) == [("b_1", "paragraph", "被换行拆开的一句 and this"), ("b_4", "paragraph", "after")]
    assert found.document["blocks"][0]["attrs"]["marks"] == [
        {"type": "link", "start": 6, "end": 8, "href": "https://e.org/x"},
        {"type": "code", "start": 13, "end": 17},
    ]
    html = "<p>被换行</p><p>拆开的<a href='/x'>一句</a></p><p>and <code>this</code></p><p>after</p>"
    assert found.document["blocks"][0]["origin"] == document(html)["blocks"][0]["origin"]  # the first's


@pytest.mark.parametrize(
    ("html", "ids", "code"),
    [
        ("<p>a</p><p>b</p><p>c</p>", ["b_1", "b_3"], structure.NOT_ADJACENT),
        ("<p>a</p><p>b</p>", ["b_2", "b_1"], structure.NOT_ADJACENT),
        ("<blockquote><p>a</p></blockquote><p>b</p>", ["b_2", "b_3"], structure.NOT_ADJACENT),  # other parents
        ("<h2>a</h2><p>b</p>", ["b_1", "b_2"], structure.NOT_TEXT),
        ("<p>a</p>", ["b_1"], structure.NOT_TEXT),
        ("<p>a</p><p>扫码关注我们</p>", ["b_1", "b_2"], structure.FOLDED),  # cleaning folded it (ADR-056 point 10)
        ("<p>a</p><p>b</p>", ["b_1", "b_9"], structure.UNKNOWN),
        ("<p>a</p><p>b</p>", ["b_1", "b_1"], structure.NAMED),
    ],
)
def test_merge_adjacent_is_refused_where_the_paragraphs_do_not_follow_one_another(
    html: str, ids: list[str], code: str
) -> None:
    found = run(html, {"op": "merge_adjacent", "block_ids": ids})
    assert (found.applied, found.refused) == ([], [(0, code)])
    assert found.document == document(html)  # nothing of it applied


IMAGE = "<p>参见下图</p><img src='/i.png' alt=''><p>如上图所示</p><p>c</p><p>d</p>"  # b_1, b_2 (image), b_3..b_5


def held_by(at: int, text: str) -> Callable[[list[dict[str, Any]]], None]:
    """The image (b_2), with `text` (an image's text is what was read off it), made a block of the paragraph at `at`
    among the others (b_1, b_3, b_4, b_5): the contract lets a paragraph hold blocks."""

    def change(blocks: list[dict[str, Any]]) -> None:
        image = blocks.pop(1)
        image["text"] = text
        blocks[at]["children"].append(image)

    return change


@pytest.mark.parametrize("text", ["", "图里的字"], ids=["an image", "an image with text"])
@pytest.mark.parametrize(
    ("at", "ids", "joined", "rest"),
    [(1, ["b_1", "b_3"], "参见下图如上图所示", [("b_4", "paragraph", "c")]),
     (2, ["b_1", "b_3", "b_4"], "参见下图如上图所示 c", [])],
    ids=["two", "three"],
)  # fmt: skip
def test_merge_adjacent_moves_what_the_last_paragraph_holds_after_the_text_joined(
    at: int, ids: list[str], joined: str, rest: list[tuple[str, str, str]], text: str
) -> None:
    """R1-01: the blocks the last paragraph merged holds come after all the text joined, as they came after its text:
    they move to the first paragraph, as they were (their hashes too); another operation is applied with it."""
    given = edited(IMAGE, held_by(at, text))
    ops = reply({"op": "merge_adjacent", "block_ids": ids}, {"op": "fold", "block_ids": ["b_5"]})
    found = structure.applied(given, structure.parsed(ops, VERSION))
    assert (found.applied, found.refused) == ([0, 1], [])
    assert shape(found) == [("b_1", "paragraph", joined), ("b_2", "image", text), *rest, ("b_5", "paragraph", "d")]
    assert found.document["blocks"][0]["children"] == given["blocks"][at]["children"]


@pytest.mark.parametrize("text", ["", "图里的字"], ids=["an image", "an image with text"])
@pytest.mark.parametrize(("at", "ids"), [(0, ["b_1", "b_3"]), (1, ["b_1", "b_3", "b_4"])], ids=["first", "middle"])
def test_merge_adjacent_is_refused_where_what_a_paragraph_holds_parts_the_texts(
    at: int, ids: list[str], text: str
) -> None:
    """R1-01: blocks a paragraph before the last holds come between its text and the next one's; joining the texts
    would move text across them (an image read after the words that point at it). That merge is refused alone
    (NOT_ADJACENT), and another operation applied."""
    given = edited(IMAGE, held_by(at, text))
    ops = reply({"op": "merge_adjacent", "block_ids": ids}, {"op": "fold", "block_ids": ["b_5"]})
    found = structure.applied(given, structure.parsed(ops, VERSION))
    assert (found.applied, found.refused) == ([1], [(0, structure.NOT_ADJACENT)])
    assert shape(found) == shape(structure.Applied(given, [], []))
    assert found.document["blocks"][:-1] == given["blocks"][:-1]


def test_blocks_a_merge_moved_may_be_merged_themselves() -> None:
    """R1-01: the paragraphs the last paragraph merged holds move with it; a later merge of two of them is applied where
    they now are."""

    def change(blocks: list[dict[str, Any]]) -> None:
        blocks[1]["children"] = [blocks.pop(2), blocks.pop(2)]  # b_2 holds b_3 and b_4

    given = edited("<p>a</p><p>b</p><p>c</p><p>d</p>", change)
    ops = reply(
        {"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]}, {"op": "merge_adjacent", "block_ids": ["b_3", "b_4"]}
    )
    found = structure.applied(given, structure.parsed(ops, VERSION))
    assert (found.applied, found.refused) == ([0, 1], [])
    assert shape(found) == [("b_1", "paragraph", "a b"), ("b_3", "paragraph", "c d")]
    assert found.document["blocks"][0]["children"][0]["id"] == "b_3"


@pytest.mark.parametrize("hidden", ["folded", "excluded"])
@pytest.mark.parametrize("at", [0, 1], ids=["the first", "a later one"])
def test_merge_adjacent_is_refused_where_a_paragraph_is_folded_or_excluded(at: int, hidden: str) -> None:
    """R2-06: a paragraph folded or excluded (by cleaning, or by an operation before) is merged with none: merged, it
    would be shown again. That merge is refused alone (FOLDED); another operation is applied."""
    given = edited("<p>a</p><p>b</p><p>c</p>", lambda blocks: blocks[at]["attrs"].update({hidden: True}))
    ops = reply({"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]}, {"op": "fold", "block_ids": ["b_3"]})
    found = structure.applied(given, structure.parsed(ops, VERSION))
    assert (found.applied, found.refused) == ([1], [(0, structure.FOLDED)])
    assert found.document["blocks"][:2] == given["blocks"][:2]


def test_fold_and_exclude_suggestion_mark_blocks_and_remove_nothing() -> None:
    html = "<p>a</p><ul><li>b</li></ul><p>c</p>"
    found = run(html, {"op": "fold", "block_ids": ["b_2"]}, {"op": "exclude_suggestion", "block_ids": ["b_4"]})
    assert shape(found) == shape(structure.Applied(document(html), [], []))
    blocks = found.document["blocks"]
    assert [block["attrs"] for block in blocks] == [{}, {"ordered": False, "folded": True}, {"excluded": True}]
    assert blocks[1]["children"][0]["attrs"] == {}  # the list's item is shown as its list is


@pytest.mark.parametrize("op", ["fold", "exclude_suggestion", "set_heading", "merge_adjacent"])
@pytest.mark.parametrize(
    ("html", "ids"),
    [
        ("<pre>x = 1</pre><p>a</p>", ["b_1"]),
        ("<table><tr><td>a<td>b</table><p>a</p>", ["b_1"]),
        ('<math display="block"><mi>x</mi></math><p>a</p>', ["b_1"]),
        ("<ul><li><pre>x</pre></li></ul><p>a</p>", ["b_1"]),  # a list holding code
        ("<blockquote><p>q</p><pre>x</pre></blockquote><p>a</p>", ["b_1"]),  # a quote holding code
    ],
)
def test_no_operation_but_set_code_language_names_a_frozen_block_or_one_holding_one(
    op: str, html: str, ids: list[str]
) -> None:
    found = run(html, {"op": op, "block_ids": ids, "level": 2})
    assert (found.applied, found.refused) == ([], [(0, structure.FROZEN)])
    assert found.document == document(html)


def test_set_code_language_labels_a_code_block_only_its_frozen_hash_kept() -> None:
    html = "<pre>fn main() {}</pre><p>a</p>"
    found = run(html, {"op": "set_code_language", "block_ids": ["b_1"], "language": "rust"},
                {"op": "set_code_language", "block_ids": ["b_2"], "language": "go"})  # fmt: skip
    code = found.document["blocks"][0]
    assert code["attrs"]["language"] == "rust"
    assert fidelity.frozen(found.document["blocks"]) == fidelity.frozen(document(html)["blocks"])
    assert code["content_hash"] == canonical.block_hash(code) != document(html)["blocks"][0]["content_hash"]
    assert (found.applied, found.refused) == ([0], [(1, structure.NOT_CODE)])


@pytest.mark.parametrize(
    ("operation", "code"),
    [
        ({"op": "set_heading", "block_ids": ["b_2"], "level": 2}, structure.NOT_TEXT),  # a list
        ({"op": "set_heading", "block_ids": ["b_1"], "level": None}, structure.NO_LEVEL),
        ({"op": "fold", "block_ids": ["b_1", "b_7"]}, structure.UNKNOWN),
        ({"op": "fold", "block_ids": ["b_1", "b_1"]}, structure.NAMED),
    ],
)
def test_an_operation_the_document_does_not_allow_is_refused_alone(operation: dict[str, Any], code: str) -> None:
    html = "<p>a</p><ul><li>b</li></ul><p>c</p>"
    found = run(html, operation, {"op": "fold", "block_ids": ["b_4"]})
    assert (found.applied, found.refused) == ([1], [(0, code)])
    assert found.document["blocks"][2]["attrs"] == {"folded": True}  # the other applied


def test_only_blocks_the_model_was_shown_may_be_named_when_they_are_given() -> None:
    given = structure.parsed(
        reply(
            {"op": "fold", "block_ids": ["b_1"]},
            {"op": "fold", "block_ids": ["b_2", "b_3"]},
            {"op": "set_heading", "block_ids": ["b_3"], "level": 2},
        ),
        VERSION,
    )
    html = "<p>a</p><p>b</p><p>c</p>"
    found = structure.applied(document(html), given, offered={"b_1", "b_2"})
    assert (found.applied, found.refused) == ([0], [(1, structure.UNKNOWN), (2, structure.UNKNOWN)])
    assert [block["attrs"] for block in found.document["blocks"]] == [{"folded": True}, {}, {}]
    whole = structure.applied(document(html), given)  # none given: any block of the document
    assert (whole.applied, whole.refused) == ([0, 1], [(2, structure.NAMED)])


def test_a_block_is_named_by_one_applied_operation_only_and_one_merged_away_by_none() -> None:
    found = run(
        "<p>a</p><p>b</p><p>c</p>",
        {"op": "set_heading", "block_ids": ["b_9"], "level": 2},  # refused: it names no block of the version
        {"op": "fold", "block_ids": ["b_3"]},
        {"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]},
        {"op": "set_heading", "block_ids": ["b_3"], "level": 2},  # named by the fold
        {"op": "fold", "block_ids": ["b_2"]},  # merged away
    )
    assert (found.applied, found.refused) == ([1, 2], [(0, structure.UNKNOWN), (3, structure.NAMED),
                                                       (4, structure.NAMED)])  # fmt: skip
    assert shape(found) == [("b_1", "paragraph", "a b"), ("b_3", "paragraph", "c")]


def test_the_document_given_is_left_as_it_was() -> None:
    given = document("<p>a</p><p>b</p><pre>x</pre>")
    kept = copy.deepcopy(given)
    ops = reply({"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]}, {"op": "fold", "block_ids": ["b_1"]},
                {"op": "set_code_language", "block_ids": ["b_3"], "language": "c"})  # fmt: skip
    structure.applied(given, structure.parsed(ops, VERSION))
    assert given == kept


@pytest.mark.parametrize(
    "broken",
    [
        lambda blocks: blocks[0].update(text=blocks[0]["text"] + "!"),  # its text changed
        lambda blocks: blocks[0]["attrs"].pop("marks"),  # a link dropped
        lambda blocks: blocks.append({**copy.deepcopy(blocks[0]), "id": "b_99"}),  # a block more
        lambda blocks: blocks.reverse(),  # their order
        lambda blocks: blocks[1].update(id=blocks[0]["id"]),  # an id twice
        lambda blocks: blocks[1].update(id="b_7"),  # a block of the version gone, another in its place
        lambda blocks: blocks[1].update(type="heading"),  # a heading with no level: no Canonical AST
        lambda blocks: blocks[2]["attrs"].update(raw_code="y"),  # a frozen block changed
        lambda blocks: blocks[1].update(children=None),  # R1-03: no tree to walk (AST_INVALID), not taken either
    ],
)
def test_a_result_that_is_not_faithful_is_not_taken(monkeypatch: pytest.MonkeyPatch, broken: Any) -> None:
    """The result is checked whole (ADR-061 point 4), whatever applied the operations."""
    real = structure._apply

    def breaking(operation: structure.Operation, places: Any) -> None:
        real(operation, places)
        broken(next(iter(places.values())).siblings)  # the document's own blocks

    monkeypatch.setattr(structure, "_apply", breaking)
    with pytest.raises(Invalid) as caught:
        run("<p><a href='/x'>a</a></p><p>b</p><pre>x</pre>", {"op": "fold", "block_ids": ["b_2"]})
    assert caught.value.code == structure.REVIEW


WORDS = "<p>共 10 20 项</p><p>WHERE x NOT IN (1)</p><p>call user_id now</p>"


@pytest.mark.parametrize(
    "spoil",
    [
        lambda blocks: blocks[0].update(text=blocks[0]["text"].replace("10 20", "1020")),
        lambda blocks: blocks[1].update(text=blocks[1]["text"].replace("NOT IN", "NOTIN")),
        lambda blocks: blocks[2].update(text=blocks[2]["text"].replace("user_id", "user_ id")),
        lambda blocks: (blocks[1].update(text=blocks[0]["text"][-1] + blocks[1]["text"]),
                        blocks[0].update(text=blocks[0]["text"][:-1])),
    ],
    ids=["two numbers made one", "a negation run into a word", "an identifier split", "a character moved on"],
)  # fmt: skip
def test_a_result_whose_words_or_block_texts_changed_is_not_taken(monkeypatch: pytest.MonkeyPatch, spoil: Any) -> None:
    """R1-02 (ADR-054's cost, docs/10 section 5): the text with no white space is not all that is kept. Each block keeps
    its text, and the words (numbers, code identifiers, negations) stay in order: a change of white space alone that
    joins or splits them, or a character moved from one block to the next, is caught (REVIEW)."""
    real = structure._apply

    def breaking(operation: structure.Operation, places: Any) -> None:
        real(operation, places)
        spoil(next(iter(places.values())).siblings)  # the document's own blocks

    monkeypatch.setattr(structure, "_apply", breaking)
    with pytest.raises(Invalid) as caught:
        run(WORDS, {"op": "fold", "block_ids": ["b_3"]})
    assert caught.value.code == structure.REVIEW


@pytest.mark.parametrize(
    ("html", "joint"),
    [("<p>共 10</p><p>20 项</p>", ""), ("<p>共１０</p><p>２０项</p>", ""), ("<p>中</p><p>文</p>", "  ")],
    ids=["two numbers", "two full-width numbers", "two spaces"],
)
def test_a_merge_that_runs_two_words_into_one_is_not_taken(
    monkeypatch: pytest.MonkeyPatch, html: str, joint: str
) -> None:
    """R1-02: a merge joins two paragraphs with nothing between them only between two characters of a wide script (as
    NFKC has them), a space otherwise; had it joined two numbers with nothing, full-width ones too, or put two spaces
    at a joint, the result is not taken (REVIEW)."""
    monkeypatch.setattr(structure, "_joint", lambda left, right: joint if left and right else "")
    with pytest.raises(Invalid) as caught:
        run(html, {"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]})
    assert caught.value.code == structure.REVIEW


def test_a_merge_that_makes_one_number_of_two_is_not_taken(monkeypatch: pytest.MonkeyPatch) -> None:
    """R2-04: "1" and ".5" joined with nothing read "1.5", one number, where there were two: the joint is checked as the
    rule has it (nothing only between two characters of a wide script), and so are the words, a number with its
    decimal point one word. Either catches it (REVIEW); merged as the rule has it, "1 .5" is taken."""
    found = run("<p>1</p><p>.5</p>", {"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]})
    assert shape(found) == [("b_1", "paragraph", "1 .5")]
    monkeypatch.setattr(structure, "_joint", lambda left, right: "")
    with pytest.raises(Invalid) as caught:
        run("<p>1</p><p>.5</p>", {"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]})
    assert caught.value.code == structure.REVIEW


@pytest.mark.parametrize(
    "html",
    [
        "<p>共 10</p><p>20 项</p>",
        "<p>共１０</p><p>２０项</p>",
        "<p>1</p><p>.5</p>",
        "<p>1</p><p>,000</p>",
        "<p>1</p><p>e5</p>",
        "<p>0</p><p>xFF</p>",
        "<p>1</p><p>NOT</p>",
        "<p>1</p><p>_000</p>",
        "<p>obj.</p><p>method</p>",
    ],
    ids=[
        "two numbers",
        "two full-width numbers",
        "a decimal",
        "a thousands separator",
        "an exponent",
        "a hex number",
        "a number and a negation",
        "an underscore",
        "an identifier and its member",
    ],
)
def test_the_words_are_checked_whatever_the_rule_of_the_joint_says(monkeypatch: pytest.MonkeyPatch, html: str) -> None:
    """R2-04: the words are a check of their own: had the rule of the joint itself taken digits for a wide script, the
    numbers joined are still caught (REVIEW)."""
    monkeypatch.setattr(structure, "_wide", lambda char: True)
    with pytest.raises(Invalid) as caught:
        run(html, {"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]})
    assert caught.value.code == structure.REVIEW


@pytest.mark.parametrize(("at", "joined"), [(0, "b c"), (1, "a c")], ids=["the first", "a later one"])
def test_merge_adjacent_adds_nothing_next_to_an_empty_text(at: int, joined: str) -> None:
    """A paragraph of no text merged adds nothing at its joint, first or later (the rule: a space only between two
    texts); the check works it out the same way."""
    given = edited("<p>a</p><p>b</p><p>c</p>", lambda blocks: blocks[at].update(text=""))
    ops = reply({"op": "merge_adjacent", "block_ids": ["b_1", "b_2", "b_3"]})
    found = structure.applied(given, structure.parsed(ops, VERSION))
    assert (found.applied, found.refused) == ([0], [])
    assert shape(found) == [("b_1", "paragraph", joined)]


@pytest.mark.parametrize(
    ("html", "joined", "at"),
    [("<p>ｶ</p><p><a href='/x'>ﾀ</a></p>", "ｶ ﾀ", 2), ("<p>カ</p><p><a href='/x'>タ</a></p>", "カタ", 1)],
    ids=["half-width katakana", "full-width katakana"],
)
def test_merge_adjacent_joins_with_nothing_only_what_is_wide_as_written(html: str, joined: str, at: int) -> None:
    """R3-03: a character is of a wide script when it is wide as written and still so as NFKC has it (ADR-061 point
    3): half-width katakana are narrow as written (NFKC makes them wide), so a space joins them, and the later
    paragraph's link moves past it."""
    found = run(html, {"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]})
    assert shape(found) == [("b_1", "paragraph", joined)]
    link = found.document["blocks"][0]["attrs"]["marks"][0]
    assert (link["type"], link["start"], link["end"]) == ("link", at, at + 1)


def test_merge_adjacent_keeps_a_space_between_full_width_digits() -> None:
    """R1-02: full-width digits and Latin letters are wide, but words of a script written with spaces (NFKC makes them
    narrow): two numbers merged keep a space between them; two Chinese characters still join with nothing."""
    found = run("<p>共１０</p><p>２０项</p><p>中</p><p>文</p>", {"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]},
                {"op": "merge_adjacent", "block_ids": ["b_3", "b_4"]})  # fmt: skip
    assert shape(found) == [("b_1", "paragraph", "共１０ ２０项"), ("b_3", "paragraph", "中文")]


# ---------------------------------------------------------------- R1-03: marks it cannot read, a result it cannot walk
JOIN, HIDE = {"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]}, {"op": "fold", "block_ids": ["b_3"]}


@pytest.mark.parametrize(
    ("change", "operation"),
    [
        (lambda blocks: blocks[1]["attrs"].update(marks=None), HIDE),
        (lambda blocks: blocks[0]["attrs"]["marks"][0].pop("href"), HIDE),
        (lambda blocks: blocks[1]["attrs"].update(marks=[{"type": "sup", "start": 0}]), JOIN),
        (lambda blocks: blocks[1]["attrs"].update(marks=[{"type": "sup", "start": "0", "end": 1}]), JOIN),
        (lambda blocks: blocks[1]["attrs"].update(marks=[{"type": "sup", "start": 0, "end": 2}]), JOIN),
        (lambda blocks: blocks[1]["attrs"].update(marks=["sup"]), JOIN),
        (lambda blocks: blocks[1]["attrs"].update(marks=[{"start": 0, "end": 1}]), HIDE),
        (lambda blocks: blocks[1]["attrs"].update(marks=[{"type": "sup", "start": 1, "end": 0}]), JOIN),
        (lambda blocks: blocks[1]["attrs"].update(marks=[{"type": "sup", "start": -1, "end": 1}]), JOIN),
        (lambda blocks: blocks[1]["attrs"].update(marks=[{"type": "sup", "start": True, "end": 1}]), JOIN),
        (lambda blocks: blocks[1]["attrs"].update(marks=[{"type": 5, "start": 0, "end": 1}]), HIDE),
        (lambda blocks: blocks[1]["attrs"].update(marks=[{"type": "sup", "start": 0, "end": True}]), HIDE),
        (lambda blocks: blocks[1]["attrs"].update(marks=""), JOIN),
        (lambda blocks: blocks[1]["attrs"].update(marks={}), JOIN),
    ],
    ids=["marks not a list", "a link with no address", "a mark with no end", "an offset not a number",
         "a mark past the text", "a mark not an object", "a mark of no type", "an end before the start",
         "a negative offset", "an offset true", "a type no string", "an end true", "marks an empty string merged",
         "marks an empty object merged"],
)  # fmt: skip
def test_a_document_whose_marks_cannot_be_read_gives_no_result_and_no_other_error(change: Any, operation: Any) -> None:
    """R1-03: attrs is an open object (contracts/content.schema.json), so a document canonical.checked takes may hold
    marks this module cannot read. Its result is not taken (REVIEW), as a broken one is; no other error."""
    given = edited("<p><a href='/x'>a</a></p><p>b</p><p>c</p>", change)
    with pytest.raises(Invalid) as caught:
        structure.applied(given, structure.parsed(reply(operation), VERSION))
    assert caught.value.code == structure.REVIEW


# ---------------------------------------------------------------- R1-04: the blocks that may be gone, not as told
def test_a_block_lost_is_not_taken_for_one_merged_whatever_applying_says(monkeypatch: pytest.MonkeyPatch) -> None:
    """R1-04: which blocks may be gone comes from the merges the document allowed, not from what applied them (it
    gave back the ids it merged away, and a block lost and given back passed): a block lost (a divider, no text of
    its own) is caught (REVIEW)."""
    real = structure._apply

    def losing(operation: structure.Operation, places: Any) -> None:
        real(operation, places)
        next(iter(places.values())).siblings.pop(1)  # the divider

    monkeypatch.setattr(structure, "_apply", losing)
    with pytest.raises(Invalid) as caught:
        run("<p>a</p><hr><p>b</p>", {"op": "fold", "block_ids": ["b_3"]})
    assert caught.value.code == structure.REVIEW


@pytest.mark.parametrize(
    "spoil",
    [
        lambda blocks: blocks[0].pop("text"),  # a field gone: no hash to make
        lambda blocks: blocks[0]["attrs"].update(size=float("inf")),  # no JSON for it
        lambda blocks: blocks[0]["attrs"].update(size={1, 2}),  # nor for a set
        lambda blocks: blocks[0].update(text="\ud800"),  # nor for a lone surrogate
    ],
    ids=["no text", "an infinite number", "a set", "a lone surrogate"],
)
def test_a_result_it_cannot_hash_is_not_taken_and_no_other_error(monkeypatch: pytest.MonkeyPatch, spoil: Any) -> None:
    """R2-01: any error applying the operations or checking the result is REVIEW (ADR-061 point 4), not only Invalid:
    a field gone, a value JSON has not, whatever applied them."""
    real = structure._apply

    def breaking(operation: structure.Operation, places: Any) -> None:
        real(operation, places)
        spoil(next(iter(places.values())).siblings)  # the document's own blocks

    monkeypatch.setattr(structure, "_apply", breaking)
    with pytest.raises(Invalid) as caught:
        run("<p>a</p><p>b</p><p>c</p>", {"op": "fold", "block_ids": ["b_3"]})
    assert caught.value.code == structure.REVIEW


@pytest.mark.parametrize("error", [KeyError, IndexError, TypeError, ValueError, RecursionError])
def test_an_error_applying_an_operation_gives_no_result_and_no_other_error(
    monkeypatch: pytest.MonkeyPatch, error: type[Exception]
) -> None:
    """R2-01: each kind of error a tree or a value can raise (a field or a place gone, a type or a value it cannot use,
    a tree too deep), met while an operation is applied, is REVIEW too."""

    def failing(operation: structure.Operation, places: Any) -> None:
        raise error("x")

    monkeypatch.setattr(structure, "_apply", failing)
    with pytest.raises(Invalid) as caught:
        run("<p>a</p><p>b</p>", {"op": "fold", "block_ids": ["b_2"]})
    assert caught.value.code == structure.REVIEW


def test_an_operation_that_breaks_what_the_next_names_gives_no_result_and_no_other_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R2-01: an operation applied wrongly may break a block a later one names (its children no list): checking that
    later one is within the bound too (REVIEW, not AST_INVALID)."""
    real = structure._apply

    def breaking(operation: structure.Operation, places: Any) -> None:
        real(operation, places)
        places["b_3"].block["children"] = None

    monkeypatch.setattr(structure, "_apply", breaking)
    with pytest.raises(Invalid) as caught:
        run("<p>a</p><p>b</p><p>c</p>", {"op": "fold", "block_ids": ["b_1"]}, {"op": "fold", "block_ids": ["b_3"]})
    assert caught.value.code == structure.REVIEW


@pytest.mark.parametrize(
    "spoil",
    [
        lambda place: place.siblings.remove(place.block),
        lambda place: place.block.update(attrs=None),
        lambda place: place.block.update(attrs=["folded"]),
    ],
    ids=["taken out of its place", "its attributes none", "its attributes a list"],
)
def test_an_operation_that_breaks_what_a_later_merge_names_gives_no_result_and_no_other_error(
    monkeypatch: pytest.MonkeyPatch, spoil: Any
) -> None:
    """R3-01: an operation applied wrongly may take a paragraph a later merge names out of where it was, or leave it no
    attributes to read: checking that merge finds it so (REVIEW), no other error (StopIteration, AttributeError)."""
    real = structure._apply

    def breaking(operation: structure.Operation, places: Any) -> None:
        real(operation, places)
        if operation.op == "fold":
            spoil(places["b_2"])

    monkeypatch.setattr(structure, "_apply", breaking)
    with pytest.raises(Invalid) as caught:
        run("<p>a</p><p>b</p><p>c</p>", {"op": "fold", "block_ids": ["b_1"]},
            {"op": "merge_adjacent", "block_ids": ["b_2", "b_3"]})  # fmt: skip
    assert caught.value.code == structure.REVIEW


def test_blocks_that_share_their_attributes_are_changed_one_at_a_time() -> None:
    """R3-04: canonical.checked takes a document held in memory whose blocks share one attrs object; an operation on one
    of them changes that one only (the copy the operations are applied to shares nothing): the other's attributes and
    hash as they were, and the document given as it was."""

    def share(blocks: list[dict[str, Any]]) -> None:
        blocks[1]["attrs"] = blocks[0]["attrs"]

    given = edited("<p>a</p><p>b</p><p>c</p>", share)
    assert given["blocks"][1]["attrs"] is given["blocks"][0]["attrs"]
    before = copy.deepcopy(given)
    found = structure.applied(given, structure.parsed(reply({"op": "fold", "block_ids": ["b_1"]}), VERSION), ["b_1"])
    assert (found.applied, found.refused) == ([0], [])
    assert found.document["blocks"][0]["attrs"] == {**before["blocks"][0]["attrs"], "folded": True}
    assert found.document["blocks"][1:] == before["blocks"][1:]  # attrs, hash and all
    assert given == before


def test_the_words_are_read_only_where_a_merge_joined_texts(monkeypatch: pytest.MonkeyPatch) -> None:
    """R3-05: the words are compared where a merge joined texts, not over the whole document twice (every other block's
    text is compared whole already): two lists of every word of a document of many blocks would be held at once."""
    real = structure.WORD
    read: list[int] = []

    class Counting:
        def findall(self, text: str) -> list[str]:
            read.append(len(text))
            return real.findall(text)

    monkeypatch.setattr(structure, "WORD", Counting())
    given = document("".join(f"<p>{n} {'id ' * 500}</p>" for n in range(20)))
    texts = [block["text"] for block in given["blocks"]]
    structure.applied(given, structure.parsed(reply({"op": "fold", "block_ids": ["b_9"]}), VERSION))
    assert read == []
    ops = reply({"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]})
    assert structure.applied(given, structure.parsed(ops, VERSION)).applied == [0]
    assert 0 < sum(read) <= 2 * (len(texts[0]) + len(texts[1]) + 1)


MARKED = "<p>see</p><p><a href='/x'>A</a>B <math><mi>y</mi></math></p><p>c</p>"


def moved(blocks: list[dict[str, Any]]) -> None:
    link = blocks[0]["attrs"]["marks"][0]
    link.update(start=link["start"] + 1, end=link["end"] + 1)  # from "A" to "B"


@pytest.mark.parametrize(
    ("spoil", "operation"),
    [
        (moved, {"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]}),
        (lambda blocks: blocks[1]["attrs"]["marks"].pop(), {"op": "fold", "block_ids": ["b_3"]}),
        (lambda blocks: blocks[1]["attrs"]["marks"][1].update(mathml="<math><mi>z</mi></math>"),
         {"op": "fold", "block_ids": ["b_3"]}),
        (lambda blocks: blocks[1]["attrs"]["marks"][0].update(type="code"), {"op": "fold", "block_ids": ["b_3"]}),
        (lambda blocks: blocks[1]["attrs"]["marks"][0].update(href="/y"), {"op": "fold", "block_ids": ["b_3"]}),
        (lambda blocks: blocks[0]["attrs"]["marks"][0].update(href="/y"),
         {"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]}),
    ],
    ids=["a link moved onto other text", "a formula dropped", "a formula's MathML changed", "a mark's type changed",
         "a link's address changed", "a link's address changed once merged"],
)  # fmt: skip
def test_a_result_whose_marks_changed_is_not_taken(monkeypatch: pytest.MonkeyPatch, spoil: Any, operation: Any) -> None:
    """R2-02: each block keeps its marks, as they were (type, place, address, MathML); a paragraph merged into, each
    one's marks where its text now is. A link moved onto other text, a formula dropped or changed, is caught (REVIEW),
    though the addresses of the links are the same and in the same order."""
    real = structure._apply

    def breaking(operation: structure.Operation, places: Any) -> None:
        real(operation, places)
        spoil(next(iter(places.values())).siblings)  # the document's own blocks

    monkeypatch.setattr(structure, "_apply", breaking)
    with pytest.raises(Invalid) as caught:
        run(MARKED, operation)
    assert caught.value.code == structure.REVIEW


def test_a_block_lost_is_not_taken_though_applying_names_it_merged(monkeypatch: pytest.MonkeyPatch) -> None:
    """R2-03: the blocks a merge may take out are those it named when the document allowed it, before it was applied:
    a merge that also loses a divider and adds it to its own operation's blocks is caught (REVIEW)."""
    real = structure._apply

    def losing(operation: structure.Operation, places: Any) -> None:
        real(operation, places)
        lost = next(iter(places.values())).siblings.pop(1)  # the divider, after the paragraphs merged
        operation.block_ids.append(lost["id"])

    monkeypatch.setattr(structure, "_apply", losing)
    with pytest.raises(Invalid) as caught:
        run("<p>a</p><p>b</p><hr><p>c</p>", {"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]})
    assert caught.value.code == structure.REVIEW


def test_the_result_is_checked_with_no_pattern_made_of_its_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """R2-05: the texts are compared as strings: nothing is compiled from them (a pattern per block would stay in the
    re module's cache of a long-running worker). The module's re is taken away while it checks a result with a merge
    and long blocks of other texts."""
    html = "".join(f"<p>{n} {'x' * 5000}</p>" for n in range(20))
    given = document(html)
    ops = reply({"op": "merge_adjacent", "block_ids": ["b_1", "b_2"]}, {"op": "fold", "block_ids": ["b_9"]})
    read = structure.parsed(ops, VERSION)
    monkeypatch.setattr(structure, "re", None)
    found = structure.applied(given, read)
    assert (found.applied, found.refused) == ([0, 1], [])


def test_the_result_is_a_canonical_document_its_changed_blocks_hashed_anew() -> None:
    found = run("<p>a</p><p>b</p>", {"op": "set_heading", "block_ids": ["b_1"], "level": 1})
    canonical.checked(found.document)
    heading = found.document["blocks"][0]
    assert heading["content_hash"] == canonical.block_hash(heading)
    assert canonical.document_hash(found.document) != canonical.document_hash(document("<p>a</p><p>b</p>"))
