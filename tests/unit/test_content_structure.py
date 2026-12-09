"""Structure operations on a version's body (T007 slice 8, ADR-061; docs/10 section 4, prompts/structure.md,
contracts/structure_ops.schema.json): a reply taken only as the contract has it, about the version asked about; each
operation applied only where the document allows it, the others refused one by one; and the result checked whole
(canonical, the frozen blocks and the text kept, every block there or merged, the links the same)."""

import copy
import json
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
        lambda r: r["operations"].extend([{"op": "fold", "block_ids": ["b_1"], "reason": "r"}] * 101),
        lambda r: r.pop("operations"),
    ],
)
def test_a_reply_that_is_not_the_contract_s_is_void_all_of_it(spoil: Any) -> None:
    given = reply({"op": "fold", "block_ids": ["b_1"]})
    spoil(given)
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
        ("2", 2), ("2.0", 2), ("2e0", 2), ("20e-1", 2), ("null", None),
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
    ],
)
def test_a_result_that_is_not_faithful_is_not_taken(monkeypatch: pytest.MonkeyPatch, broken: Any) -> None:
    """The result is checked whole (ADR-061 point 4), whatever applied the operations."""
    real = structure._apply

    def breaking(operation: structure.Operation, places: Any) -> list[str]:
        merged = real(operation, places)
        broken(next(iter(places.values())).siblings)  # the document's own blocks
        return merged

    monkeypatch.setattr(structure, "_apply", breaking)
    with pytest.raises(Invalid) as caught:
        run("<p><a href='/x'>a</a></p><p>b</p><pre>x</pre>", {"op": "fold", "block_ids": ["b_2"]})
    assert caught.value.code == structure.REVIEW


def test_the_result_is_a_canonical_document_its_changed_blocks_hashed_anew() -> None:
    found = run("<p>a</p><p>b</p>", {"op": "set_heading", "block_ids": ["b_1"], "level": 1})
    canonical.checked(found.document)
    heading = found.document["blocks"][0]
    assert heading["content_hash"] == canonical.block_hash(heading)
    assert canonical.document_hash(found.document) != canonical.document_hash(document("<p>a</p><p>b</p>"))
