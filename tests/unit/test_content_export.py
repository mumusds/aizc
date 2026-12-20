"""A content version as Markdown (T006 slice 11, ADR-072; docs/36 section 4, docs/17 section 7): what each block and
mark is written as, what is escaped, what is left out. Markdown that the app's own reader parses (content.markdown)
reads back as the blocks it was written from; the rest is checked as text."""

import json
from typing import Any

import pytest

from app.content import canonical, export
from app.content import markdown as converting

ARTIFACT = "0b9a3d3e-6a51-4c8e-9d43-3f1c2a7e5b10"


def block(kind: str, text: str = "", *children: dict[str, Any], **attrs: Any) -> dict[str, Any]:
    made = {"id": "b_0", "type": kind, "text": text, "attrs": attrs, "children": list(children),
            "origin": {"locator": "/"}}  # fmt: skip
    return made | {"content_hash": canonical.block_hash(made)}


def document(*blocks: dict[str, Any], title: str = "T") -> dict[str, Any]:
    """A document as a version holds it: checked (canonical.checked), its blocks numbered in order."""
    source = {"kind": "manual", "url": None, "captured_at": "2026-12-09T09:00:00Z"}
    found: dict[str, Any] = {"schema_version": "1.0", "title": title, "language": "zh", "source": source,
                             "blocks": list(blocks)}  # fmt: skip
    for n, each in enumerate(canonical.walk(found["blocks"])):
        each["id"] = f"b_{n}"  # type: ignore[index]
    canonical.checked(found)
    return found


def written(*blocks: dict[str, Any], title: str = "T") -> str:
    return export.markdown(document(*blocks, title=title))


def parsed(markdown: str) -> list[dict[str, Any]]:
    return list(converting.blocks(json.dumps({"title": "T", "markdown": markdown}).encode())["blocks"])


def shape(blocks: list[Any]) -> list[Any]:
    """The blocks without their ids, hashes and locators (a block's id is its place in what was parsed)."""
    return [(b["type"], b["text"], b["attrs"], shape(b["children"])) for b in blocks]


def read_back(markdown: str) -> list[Any]:
    """`markdown`'s blocks, as written and as parsed again (the title is the first heading, so none is added)."""
    blocks = parsed("# T\n\n" + markdown)
    return [shape(blocks), shape(parsed(written(*blocks)))]


@pytest.mark.parametrize(
    "markdown",
    [
        "正文 *星号* _下划线_ [方括号] <尖括号> #井号 |竖线| ~波浪~ $美元$ &amp; \\\\反斜杠 !感叹 `代码`",
        "第一行\\\n第二行\\\n\\- 不是列表\\\n1\\. 不是列表\\\n\\> 不是引用",
        "x `` `a` `` y ``` a ` `` b ``` z",
        "[链 ~~删~~ `码`](https://example.com/a(b)?q=1&r=2) 与 [信](mailto:a@example.com) ~~删除~~",
        "## 1. 不是列表 \\#\n\n###### 六级",
        "3. 三\n4. 四\n   - 嵌套 `码`\n   - [链](https://example.com/)\n",
        "- 甲\n\n- 乙\n",
        "- 甲\n\n- 乙\n\n  丙\n",
        "- 甲\n- 乙\n\n* 丙\n\n1. 丁\n\n1) 戊\n",
        "-\n- 乙\n",
        "- 甲\n  ```py\n  x = 1\n  ```\n- 乙\n  > 引\n- 丙\n  ## 题\n  ***\n",
        "- 甲\n  3. 不是嵌套\n",
        "- 1. 嵌套有序\n\n+ 乙\n",
        "> 引用 ~~删~~\n> - 列表\n>\n> ```js\n> y\n> ```\n",
        "````python\nx = '```'\n````\n\n~~~\na\n~~~\n\n```\n```\n",
        "***\n\n---\n\n___\n\n- ***\n",
        "| 甲 | 乙\\|丙 |\n| --- | --- |\n| `x\\|y` | 2 |\n| 3 | [链](https://example.com/) |\n",
    ],
)
def test_markdown_the_reader_parses_reads_back_as_the_blocks_it_was_written_from(markdown: str) -> None:
    before, after = read_back(markdown)
    assert after == before


def test_the_title_comes_first_unless_the_first_block_shown_is_the_same_heading() -> None:
    assert written(block("paragraph", "正文"), title="题目 #1") == "# 题目 \\#1\n\n正文\n"
    assert written(block("heading", "题目", level=2), block("paragraph", "正文"), title="题目") == "## 题目\n\n正文\n"
    hidden = block("heading", "题目", level=1, excluded=True)
    assert written(hidden, block("paragraph", "正文"), title="题目") == "# 题目\n\n正文\n"
    assert written(title="题目") == "# 题目\n"


def test_an_excluded_block_is_left_out_with_what_is_in_it_and_a_folded_one_is_kept() -> None:
    hidden, folded = (
        block("quote", "", block("paragraph", "藏"), excluded=True),
        block("quote", "", block("paragraph", "内层"), folded=True),
    )
    shown = written(hidden, folded, block("divider"))
    assert shown == "# T\n\n> 内层\n\n***\n"
    items = block("list", "", block("list_item", "甲", excluded=True), block("list_item", "乙"))
    assert written(items) == "# T\n\n- 乙\n"


def test_text_is_escaped_where_it_could_start_markdown_and_a_line_break_is_a_hard_break() -> None:
    text = "  a*b_c`d[e]f<g>h#i|j~k$l&m\\n\n- 甲\n+ 乙\n12. 丙\n3) 丁\n===\n---\n> 戊\n"
    assert written(block("paragraph", text)) == (
        "# T\n\na\\*b\\_c\\`d\\[e\\]f\\<g\\>h\\#i\\|j\\~k\\$l\\&m\\\\n\\\n\\- 甲\\\n\\+ 乙\\\n12\\. 丙\\\n3\\) 丁\\\n"
        "\\===\\\n\\---\\\n\\> 戊\n"
    )


def test_a_line_after_a_mark_is_escaped_at_its_start_too() -> None:
    after = block("paragraph", "甲 乙\n- 丙\n1. 丁", marks=[{"type": "code", "start": 0, "end": 1}])
    assert written(after) == "# T\n\n`甲` 乙\\\n\\- 丙\\\n1\\. 丁\n"


def test_code_is_fenced_as_written_with_a_fence_longer_than_any_run_of_backticks_in_it() -> None:
    code = block("code", "x", raw_code="a\n```\nb", language="python")
    assert written(code) == "# T\n\n````python\na\n```\nb\n````\n"
    assert written(block("code", "x", raw_code="``````")) == "# T\n\n```````\n``````\n```````\n"
    # a line break that ends it ends its last line (the slice 11 port): none added, an empty line kept
    assert written(block("code", "x", raw_code="a\n", language="py")) == "# T\n\n```py\na\n```\n"
    assert written(block("code", "x", raw_code="a\n\n")) == "# T\n\n```\na\n\n```\n"
    assert written(block("code", "", raw_code="", language="c++ `x`")) == "# T\n\n```\n```\n"  # not a language
    assert written(block("math", "a_1^2", notation="tex")) == "# T\n\n```math\na_1^2\n```\n"
    assert written(block("math", "a1 * b", notation="text")) == "# T\n\na1 \\* b\n"


def test_marks_are_written_as_they_nest_and_one_that_crosses_another_is_left_out() -> None:
    marks = [
        {"type": "sup", "start": 1, "end": 2},
        {"type": "sub", "start": 4, "end": 5},
        {"type": "math", "start": 6, "end": 9, "notation": "tex"},
        {"type": "math", "start": 10, "end": 13, "notation": "tex"},
        {"type": "del", "start": 14, "end": 18},
        {"type": "code", "start": 15, "end": 16},
        {"type": "del", "start": 19, "end": 21},
        {"type": "code", "start": 20, "end": 23},  # crosses the deletion's end
    ]
    shown = written(block("paragraph", "x2 y1 a^2 a$b uvwx de fg", marks=marks))
    assert shown == "# T\n\nx<sup>2</sup> y<sub>1</sub> $a^2$ a\\$b ~~u`v`wx~~ ~~de~~ fg\n"


def test_a_link_is_written_only_for_http_https_and_mailto_and_its_address_reads_back_as_it_is() -> None:
    def link(href: str) -> str:
        return written(block("paragraph", "看这里", marks=[{"type": "link", "start": 0, "end": 3, "href": href}]))

    assert link("javascript:alert(1)") == "# T\n\n看这里\n"
    assert link("data:text/html,x") == "# T\n\n看这里\n"
    assert link("mailto:a@example.com") == "# T\n\n[看这里](mailto:a@example.com)\n"
    assert link("https://example.com/a b(c)|d\\e<f>\n") == (
        "# T\n\n[看这里](https://example.com/a%20b\\(c\\)\\|d%5Ce%3Cf%3E%0A)\n"
    )
    nested = [{"type": "link", "start": 0, "end": 3, "href": "https://a.example/"},
              {"type": "link", "start": 1, "end": 2, "href": "https://b.example/"}]  # fmt: skip
    assert written(block("paragraph", "看这里", marks=nested)) == "# T\n\n[看这里](https://a.example/)\n"
    unsafe = [{"type": "link", "start": 0, "end": 3, "href": "javascript:x"},
              {"type": "link", "start": 4, "end": 8, "href": "javascript:y"}]  # fmt: skip
    at_line_starts = block("paragraph", "- a\n1. b", marks=unsafe)
    assert written(at_line_starts) == "# T\n\n\\- a\\\n1\\. b\n"


def test_a_table_keeps_its_grid_header_caption_pipes_and_line_breaks() -> None:
    cells = [
        [{"text": "甲", "header": True, "colspan": 2}, {"text": "乙", "header": True}],
        [{"text": "a|b", "header": False, "rowspan": 2}, {"text": "一\n二", "header": False},
         {"text": "x|y", "header": False, "marks": [{"type": "code", "start": 0, "end": 3}]}],
        [{"text": "c", "header": False}, {"text": "d", "header": False}],
    ]  # fmt: skip
    assert written(block("table", "表", cells=cells, caption="表一")) == (
        "# T\n\n表一\n\n| 甲 |  | 乙 |\n| --- | --- | --- |\n| a\\|b | 一<br>二 | `x\\|y` |\n|  | c | d |\n"
    )
    headless = [[{"text": "1", "header": False}, {"text": "2", "header": True}]]
    assert written(block("table", "", cells=headless)) == "# T\n\n|  |  |\n| --- | --- |\n| 1 | 2 |\n"
    assert written(block("table", "甲\t乙", cells=[])) == "# T\n\n甲\t乙\n"


def test_an_image_from_its_original_or_as_a_link_to_its_address_and_an_excluded_one_is_left_out() -> None:
    def image(**attrs: Any) -> str:
        return written(block("image", "", **({"artifact_id": None, "alt": "图 *一*"} | attrs)))

    assert image(image_state="archived", artifact_id=ARTIFACT, caption="说明") == (
        f"# T\n\n![图 \\*一\\*](/api/v1/assets/{ARTIFACT})\n\n说明\n"
    )
    assert image(image_state="missing", src="https://example.com/a b.png") == (
        "# T\n\n[图 \\*一\\*](https://example.com/a%20b.png)\n"
    )
    assert image(image_state="missing", alt="", src="https://example.com/*.png") == (
        "# T\n\n[https://example.com/\\*.png](https://example.com/*.png)\n"
    )
    assert image(image_state="missing", src="ftp://example.com/a.png") == "# T\n\n图 \\*一\\*\n"
    assert image(image_state="missing") == "# T\n\n图 \\*一\\*\n"
    assert image(image_state="excluded", src="https://example.com/a.png", caption="说明") == "# T\n"


def test_list_numbers_and_markers() -> None:
    def ordered(start: Any, *texts: str) -> dict[str, Any]:
        return block("list", "", *(block("list_item", text) for text in texts), ordered=True, start=start)

    assert written(ordered(0, "甲", "乙")) == "# T\n\n0. 甲\n1. 乙\n"
    assert written(ordered(999_999_999, "甲", "乙")) == "# T\n\n999999999. 甲\n999999999. 乙\n"
    assert written(ordered(1_000_000_000, "甲")) == "# T\n\n1. 甲\n"
    assert written(ordered(10, "甲\n乙")) == "# T\n\n10. 甲\\\n    乙\n"

    def bullets() -> dict[str, Any]:
        return block("list", "", block("list_item", "甲"), ordered=False)

    assert written(bullets(), bullets(), bullets(), ordered(1, "乙"), ordered(1, "丙")) == (
        "# T\n\n- 甲\n\n+ 甲\n\n- 甲\n\n1. 乙\n\n1) 丙\n"
    )
    assert written(block("list", "", block("list_item", ""), block("list_item", "乙"))) == "# T\n\n-\n- 乙\n"


def test_white_space_around_a_block_s_text_is_left_out_and_its_marks_kept_within_what_is_left() -> None:
    marks = [{"type": "del", "start": 0, "end": 5}, {"type": "code", "start": 8, "end": 11}]
    assert written(block("paragraph", " \n 甲乙 \n x \n", marks=marks)) == "# T\n\n~~甲乙~~ \\\n `x`\n"
    assert written(block("paragraph", " \n "), block("heading", "", level=2)) == "# T\n"


def test_an_item_stays_tight_only_when_what_follows_its_text_may_follow_a_line_of_text() -> None:
    def item(*children: dict[str, Any]) -> dict[str, Any]:
        return block("list", "", block("list_item", "甲", *children), ordered=False)

    def ordered(start: int) -> dict[str, Any]:
        return block("list", "", block("list_item", "乙"), ordered=True, start=start)

    assert written(item(ordered(1))) == "# T\n\n- 甲\n  1. 乙\n"
    assert written(item(ordered(3))) == "# T\n\n- 甲\n\n  3. 乙\n"  # read as text after 甲, were it tight
    empty = block("list", "", block("list_item", ""), ordered=False)
    assert written(item(empty)) == "# T\n\n- 甲\n\n  -\n"  # a setext underline, were it tight
    quotes = (block("quote", "", block("paragraph", "一")), block("quote", "", block("paragraph", "二")))
    assert written(item(*quotes)) == "# T\n\n- 甲\n\n  > 一\n\n  > 二\n"  # one quote, were it tight
    assert written(item(block("paragraph", "乙"))) == "# T\n\n- 甲\n\n  乙\n"
