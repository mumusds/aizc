"""Anchors (T027, ADR-078; docs/10 section 7): which blocks are anchored and their text, the words around a quote, a new
anchor's check, and where a quote is placed in another version, or not."""

from typing import Any

import pytest

from app import annotating


def block(
    id_: str, type_: str, text: str = "", children: list[dict[str, Any]] | None = None, **attrs: Any
) -> dict[str, Any]:
    return {"id": id_, "type": type_, "text": text, "attrs": attrs, "children": children or []}


def test_the_anchored_blocks_and_their_text_in_reading_order() -> None:
    document = {
        "blocks": [
            block("b_h", "heading", "标题", level=2),
            block("b_p", "paragraph", "正文一段"),
            block("b_l", "list", children=[block("b_i", "list_item", "列表项", [block("b_n", "paragraph", "嵌套")])]),
            block("b_q", "quote", children=[block("b_qp", "paragraph", "引用的话")]),
            block("b_c", "code", "x = 1  # 块文字", raw_code="x  =  1"),
            block("b_t", "table", "a\tb\nc\td"),
            block("b_img", "image", "图", image_state="missing", artifact_id=None, alt="图"),
            block("b_m", "math", "e = mc^2"),
            block("b_f", "footnote", "脚注"),
            block("b_d", "divider"),
            block("b_x", "paragraph", "被排除的", excluded=True),
            block("b_xl", "list", excluded=True, children=[block("b_xi", "list_item", "排除的列表里的项")]),
            block("b_folded", "paragraph", "折起来的", folded=True),
        ]
    }
    assert annotating.texts(document) == {
        "b_h": "标题",
        "b_p": "正文一段",
        "b_i": "列表项",
        "b_n": "嵌套",
        "b_qp": "引用的话",
        "b_c": "x  =  1",  # code as the reader shows it: its raw code
        "b_m": "e = mc^2",
        "b_f": "脚注",
        "b_folded": "折起来的",  # folded is shown once opened
    }
    assert list(annotating.texts(document)) == ["b_h", "b_p", "b_i", "b_n", "b_qp", "b_c", "b_m", "b_f", "b_folded"]


def test_the_words_around_a_quote_are_at_most_32_characters_each_side() -> None:
    body = "a" * 40 + "QUOTE" + "b" * 40
    assert annotating.around(body, 40, 45) == ("a" * 32, "b" * 32)
    assert annotating.around("xQUOTEy", 1, 6) == ("x", "y")
    assert annotating.around("QUOTE", 0, 5) == ("", "")


@pytest.mark.parametrize(
    ("quote", "prefix", "suffix", "held"),
    [
        ("向量", "先看", "检索", True),
        ("向量", "", "", True),
        ("向量", "后看", "检索", False),  # the words before it are not these
        ("向量", "先看", "搜索", False),  # nor after it
        ("向量", "看", "检", True),  # fewer words around it, still right around it
        ("向量", "先", "检", False),  # a word near it, not next to it
        ("向量", "再看", "数据库", True),  # the second time it is there
        ("没有", "", "", False),
        ("", "", "", False),  # an empty quote highlights nothing
    ],
)
def test_a_new_anchor_is_its_quote_with_its_words_around_it(quote: str, prefix: str, suffix: str, held: bool) -> None:
    assert annotating.anchored("先看向量检索，再看向量数据库", quote, prefix, suffix) is held


def test_a_quote_may_overlap_itself() -> None:
    assert annotating.anchored("哈哈哈", "哈哈", "哈", "") is True  # the second 哈哈 starts inside the first
    assert annotating.place({"b_1": "哈哈哈"}, "哈哈", "哈", "") == ("b_1", 1)


def test_a_quote_found_once_goes_there_whatever_its_words_around_it() -> None:
    blocks = {"b_1": "第一段", "b_2": "这里说到 HNSW 索引"}
    assert annotating.place(blocks, "HNSW", "别的前文", "别的后文") == ("b_2", 5)


def test_a_quote_found_more_than_once_goes_where_its_words_around_it_are() -> None:
    blocks = {"b_1": "用 HNSW 建索引", "b_2": "再用 HNSW 查询", "b_3": "HNSW"}
    assert annotating.place(blocks, "HNSW", "再用 ", " 查询") == ("b_2", 3)
    assert annotating.place(blocks, "HNSW", "", "") is None  # each place has no words before or after: all three
    assert annotating.place({"b_1": "a HNSW b HNSW b"}, "HNSW", "a ", " b") == ("b_1", 2)


@pytest.mark.parametrize(
    "blocks",
    [
        {"b_1": "没有它"},  # nowhere
        {"b_1": "同样 HNSW 同样", "b_2": "同样 HNSW 同样"},  # in two places its words around it do not tell apart
        {"b_1": "同样 HNSW 同样 HNSW 同样"},  # twice in one block, the same words around each
    ],
)
def test_a_quote_not_placed_for_sure_is_not_placed(blocks: dict[str, str]) -> None:
    assert annotating.place(blocks, "HNSW", "同样 ", " 同样") is None
