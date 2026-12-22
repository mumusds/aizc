"""A content version as Markdown (T006 slice 11, ADR-072; docs/36 section 4, docs/17 section 7): what each block and
mark is written as, what is escaped, what is left out. Markdown that the app's own reader parses (content.markdown)
reads back as the blocks it was written from; the rest is checked as text."""

import json
import re
from collections.abc import Iterator
from typing import Any

import pytest
from markdown_it import MarkdownIt

from app.content import canonical, export
from app.content import markdown as converting
from app.content.export import NEWLINE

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
        # review round 1
        "\\![图](https://e.org/x) 与 \\![链](https://e.org/y)\n\n## \\![题](https://e.org/z)\n",
        "| \\![格](https://e.org/w) |\n| --- |\n",
        "字段|值\n---|---\n温度|20|单位是华氏度\n湿度|30",
        "| $a$ | b |\n|---|---|\n| $c  d$ | e |\n\n$\\verb!a  b!$ 与 $x$",
        "[键](https://e.org/?a=1\\&copy;=2) 与 [格](https://e.org/?q=1&r=2)",
        "| [链](https://e.org/?a=\\&lt;) |\n| --- |\n",
        "- A\n- 3. B\n",
        "* + -\n",
        "1. - + - x\n",
        "- a\n  | x |\n  | --- |\n  | 1 |\n- b\n",
        "a  \nb\n---\n\nc\\\nd\n===\n",
        "a ~~.~~ b ~~删~~",
        # review round 2
        "- a\n  > b\n  >\n  | c | d |\n  | --- | --- |\n  | 1 | 2 |\n- e\n",
        "- a\n  ```\n  x\n  ```\n  | c | d |\n  | --- | --- |\n  | 1 | 2 |\n  > q\n",
        "~~[x](https://e.org/)~~ 与 [~~y~~](https://e.org/) 与 ~~[`z`](https://e.org/)~~ 与 [~~`w`~~](https://e.org/)",
        "$x$*th* 与 $y$*2* 与 $a\\\\$ 与 $b$`c`",
    ],
)
def test_markdown_the_reader_parses_reads_back_as_the_blocks_it_was_written_from(markdown: str) -> None:
    before, after = read_back(markdown)
    assert after == before


@pytest.mark.parametrize(
    ("markdown", "written_as", "read_as"),
    [
        (
            "```js\nunclosed",
            "```js\nunclosed\n```",
            [("code", "unclosed\n", {"raw_code": "unclosed\n", "language": "js"}, [])],
        ),
        ("`a`*`b`*", "`ab`", [("paragraph", "ab", {"marks": [{"type": "code", "start": 0, "end": 2}]}, [])]),
        ("*a*~~.~~*b*", "a.b", [("paragraph", "a.b", {}, [])]),
        ("$![a](https://e.org/x)$", "\\!\\[a\\](https://e.org/x)", [("paragraph", "![a](https://e.org/x)", {}, [])]),
        # review round 2
        (
            "~~*~~a~~*~~\n\n后文",
            "~~a~~\n\n后文",
            [("paragraph", "a", {"marks": [{"type": "del", "start": 0, "end": 1}]}, []), ("paragraph", "后文", {}, [])],
        ),
        (
            "x ~~a~~~~b~~ y",
            "x ~~a~~b y",
            [("paragraph", "x ab y", {"marks": [{"type": "del", "start": 2, "end": 3}]}, [])],
        ),
        (
            "~~a ~~b~~ c~~",
            "~~a b c~~",
            [("paragraph", "a b c", {"marks": [{"type": "del", "start": 0, "end": 5}]}, [])],
        ),
        (
            "*1*~~.~~ a\n\n*23*~~)~~ b",
            "1\\. a\n\n23\\) b",
            [("paragraph", "1. a", {}, []), ("paragraph", "23) b", {}, [])],
        ),
    ],
    ids=[
        "a fence left open",
        "code spans that touch",
        "a deletion not read as one",
        "TeX that a reader would link",
        "deletions of one range at a line's start",
        "deletions that touch",
        "a deletion within a deletion",
        "a number and its dot from two pieces",
    ],
)
def test_markdown_the_reader_parses_that_markdown_cannot_write_as_it_was_reads_back_as_adr_072_says(
    markdown: str, written_as: str, read_as: list[Any]
) -> None:
    """ADR-072 point 6's exceptions (review round 1 R1-04, R1-06, R1-07): code with no line break at its end gets one;
    code spans that touch are one; a deletion ~~ would not be read as is its text; TeX with `](` (or `<` and a tag's
    start) is its text: a reader that does not know $ would read a link or an image, or HTML, in it."""
    blocks = parsed("# T\n\n" + markdown)
    assert written(*blocks) == f"# T\n\n{written_as}\n"
    assert shape(parsed(written(*blocks)))[1:] == read_as


def test_markdown_with_no_heading_first_reads_back_with_the_title_added_first() -> None:
    """ADR-072 point 6: the title the export adds is a heading more, first, when read back; the rest as it was."""
    blocks = parsed("正文 `码`\n\n- 项\n")
    assert [b["type"] for b in blocks] == ["paragraph", "list"]
    assert shape(parsed(written(*blocks))) == [("heading", "T", {"level": 1}, []), *shape(blocks)]


def test_the_title_comes_first_unless_the_first_block_shown_is_the_same_heading() -> None:
    assert written(block("paragraph", "正文"), title="题目 #1") == "# 题目 \\#1\n\n正文\n"
    assert written(block("heading", "题目", level=2), block("paragraph", "正文"), title="题目") == "## 题目\n\n正文\n"
    hidden = block("heading", "题目", level=1, excluded=True)
    assert written(hidden, block("paragraph", "正文"), title="题目") == "# 题目\n\n正文\n"
    assert written(title="题目") == "# 题目\n"
    # a line break in either is a space (R1-13); a heading of level 1 or 2 keeps its lines as a setext heading
    assert written(block("heading", "甲\n乙", level=2), title="甲\n乙") == "甲\\\n乙\n---\n"
    assert written(block("heading", "甲\n乙", level=1), title="甲 乙") == "甲\\\n乙\n===\n"
    assert written(block("heading", "甲\n乙", level=3), title="甲\n乙") == "### 甲 乙\n"
    assert written(block("paragraph", "正文"), title="甲\n乙") == "# 甲 乙\n\n正文\n"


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
    text = "  a*b_c`d[e]f<g>h#i|j~k$l&m\\n!o\n- 甲\n+ 乙\n12. 丙\n3) 丁\n===\n---\n> 戊\n"
    assert written(block("paragraph", text)) == (
        "# T\n\na\\*b\\_c\\`d\\[e\\]f\\<g\\>h\\#i\\|j\\~k\\$l\\&m\\\\n\\!o\\\n"
        "\\- 甲\\\n\\+ 乙\\\n12\\. 丙\\\n3\\) 丁\\\n\\===\\\n\\---\\\n\\> 戊\n"
    )
    # a carriage return is a line break, as CommonMark reads one (R1-05): hard, or <br> in a cell, the next line escaped
    assert written(block("paragraph", "a\r- b\r\n+ c")) == "# T\n\na\\\n\\- b\\\n\\+ c\n"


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
        {"type": "sub", "start": 20, "end": 23},  # crosses the deletion's end (code would be cut there: R3-03)
    ]
    shown = written(block("paragraph", "x2 y1 a^2 a$b uvwx de fg", marks=marks))
    assert shown == "# T\n\nx<sup>2</sup> y<sub>1</sub> $a^2$ a\\$b ~~u`v`wx~~ ~~de~~ fg\n"


def test_tex_is_written_as_its_mark_keeps_it_and_as_text_where_a_reader_could_link_it() -> None:
    """R1-07: the mark's `tex` (ADR-057 point 5), not its shown text; text alone when a reader that does not know $
    would read a link, an image or HTML in it."""

    def math(text: str, tex: str) -> str:
        return written(block("paragraph", text, marks=[{"type": "math", "start": 0, "end": len(text), "notation": "tex",
                                                        "tex": tex}]))  # fmt: skip

    assert math("c d", "c  d") == "# T\n\n$c  d$\n"
    assert math("a b", " a b ") == "# T\n\n$a b$\n"
    assert math("x", "![a](https://e.org/x)") == "# T\n\nx\n"
    assert math("x", "a <img src=x>") == "# T\n\nx\n"
    assert math("x", "a < b") == "# T\n\n$a < b$\n"
    assert math("x", "a\nb") == "# T\n\nx\n"


def test_code_spans_that_touch_are_one_and_code_is_cut_where_a_link_begins_or_ends_in_it() -> None:
    """R1-06, R1-09: two code spans with nothing between are one (none could set them apart); a link in code, or on
    the same range, is written around its part of the code."""

    def marked(text: str, *marks: dict[str, Any]) -> str:
        return written(block("paragraph", text, marks=list(marks)))

    code = {"type": "code", "start": 0, "end": 2}
    link = {"type": "link", "start": 0, "end": 2, "href": "https://e.org/a"}
    assert (
        marked("ab", {"type": "code", "start": 0, "end": 1}, {"type": "code", "start": 1, "end": 2}) == "# T\n\n`ab`\n"
    )
    assert marked("ab", code, link) == marked("ab", link, code) == "# T\n\n[`ab`](https://e.org/a)\n"
    inside = {"type": "link", "start": 1, "end": 2, "href": "https://e.org/b"}
    assert marked("abc", {"type": "code", "start": 0, "end": 3}, inside) == "# T\n\n`a`[`b`](https://e.org/b)`c`\n"
    across = {"type": "link", "start": 2, "end": 4, "href": "https://e.org/c"}
    assert marked("abcd", {"type": "code", "start": 0, "end": 3}, across) == "# T\n\n`ab`[`c`d](https://e.org/c)\n"
    over = {"type": "code", "start": 1, "end": 5}  # crosses the first code: left out whole, the part a link cuts too
    in_link = {"type": "link", "start": 3, "end": 5, "href": "https://e.org/d"}
    assert (
        marked("abcde", {"type": "code", "start": 0, "end": 2}, over, in_link) == "# T\n\n`ab`c[de](https://e.org/d)\n"
    )
    unsafe = {"type": "link", "start": 1, "end": 2, "href": "javascript:x"}  # its text: the code is one again
    assert marked("abc", {"type": "code", "start": 0, "end": 3}, unsafe) == "# T\n\n`abc`\n"
    struck = [{"type": "code", "start": 0, "end": 1}, {"type": "del", "start": 1, "end": 2},
              {"type": "code", "start": 1, "end": 2}]  # fmt: skip
    assert marked("ab", *struck) == "# T\n\n`ab`\n"  # ~~ next to a letter outside, punctuation inside: its text


def test_a_deletion_is_written_as_its_text_where_tildes_would_not_be_read_as_one() -> None:
    """R1-06: CommonMark's flanking. Punctuation just inside needs white space, punctuation or an edge just outside."""

    def struck(text: str, start: int, end: int) -> str:
        return written(block("paragraph", text, marks=[{"type": "del", "start": start, "end": end}]))

    assert struck("a.b", 1, 2) == "# T\n\na.b\n"
    assert struck("a . b", 2, 3) == "# T\n\na ~~.~~ b\n"
    assert struck(".", 0, 1) == "# T\n\n~~.~~\n"
    assert struck("a!b", 1, 3) == "# T\n\na\\!b\n"
    assert struck("x.ab", 1, 4) == "# T\n\nx.ab\n"
    assert struck("甲乙丙", 1, 2) == "# T\n\n甲~~乙~~丙\n"
    assert struck("a b c", 1, 4) == "# T\n\na b c\n"  # white space just inside
    assert struck("a.b", 0, 2) == "# T\n\na.b\n"  # punctuation just inside the closing ~~, a letter after it
    assert struck("a, b", 2, 4) == "# T\n\na, b\n"  # white space just inside, punctuation outside: not one either
    assert struck("a ,", 0, 2) == "# T\n\na ,\n"


@pytest.mark.parametrize(("marks", "kept"), [(31, 31), (32, 32), (33, 32), (1000, 32)])
def test_marks_nest_32_deep_and_deeper_ones_are_their_text(marks: int, kept: int) -> None:
    """R1-11, R2-11: the recursion is bounded; ADR-072 point 4 keeps 32 levels (the outer mark the first), a mark
    deeper within others is its text, in Markdown and in a safe HTML table alike. The numbers are ADR-072's, not the
    constant's."""
    deep = [{"type": "sup", "start": 0, "end": 10} for _ in range(marks)]
    try:  # an unbounded recursion fails the assertion below, not the run
        shown: str = written(block("paragraph", "x" * 10, marks=deep))
    except RecursionError:
        shown = "RecursionError"
    sups = "<sup>" * kept + "x" * 10 + "</sup>" * kept
    assert shown == f"# T\n\n{sups}\n"
    cell = {"text": "x" * 10, "header": False, "colspan": 2, "marks": deep}  # a safe HTML table's cell: the same bound
    try:
        shown = written(block("table", "", cells=[[cell]]))
    except RecursionError:
        shown = "RecursionError"
    assert shown == f'# T\n\n<table>\n<tr><td colspan="2">{sups}</td></tr>\n</table>\n'


def test_a_link_is_written_only_for_http_https_and_mailto_and_its_address_reads_back_as_it_is() -> None:
    def link(href: str) -> str:
        return written(block("paragraph", "看这里", marks=[{"type": "link", "start": 0, "end": 3, "href": href}]))

    assert link("javascript:alert(1)") == "# T\n\n看这里\n"
    assert link("data:text/html,x") == "# T\n\n看这里\n"
    assert link("mailto:a@example.com") == "# T\n\n[看这里](mailto:a@example.com)\n"
    assert link("https://example.com/a b(c)|d\\e<f>\n&copy;") == (
        "# T\n\n[看这里](https://example.com/a%20b\\(c\\)\\|d%5Ce%3Cf%3E%0A\\&copy;)\n"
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
    assert written(block("table", "表", cells=cells, caption="表一")) == (  # spans: an HTML table (docs/10 section 2)
        '# T\n\n表一\n\n<table>\n<tr><th colspan="2">甲</th><th>乙</th></tr>\n'
        '<tr><td rowspan="2">a|b</td><td>一<br>二</td><td><code>x|y</code></td></tr>\n'
        "<tr><td>c</td><td>d</td></tr>\n</table>\n"
    )
    flat = [[{"text": "甲", "header": True}, {"text": "乙", "header": True}],
            [{"text": "a|b", "header": False}, {"text": "一\n二", "header": False},
             {"text": "x|y", "header": False, "marks": [{"type": "code", "start": 0, "end": 3}]}],
            [{"text": "c", "header": False}]]  # fmt: skip
    assert written(block("table", "表", cells=flat)) == (  # each row as long as it is
        "# T\n\n| 甲 | 乙 |\n| --- | --- |\n| a\\|b | 一<br>二 | `x\\|y` |\n| c |\n"
    )
    headless = [[{"text": "1", "header": False}, {"text": "2", "header": True}], [{"text": "3", "header": False}]]
    assert written(block("table", "", cells=headless)) == "# T\n\n|  |  |\n| --- | --- |\n| 1 | 2 |\n| 3 |\n"
    wider = [[{"text": "1", "header": False}], [{"text": "2", "header": False}, {"text": "3", "header": False}]]
    assert written(block("table", "", cells=wider)) == (  # R1-03: as wide as the widest row (a reader keeps its cells)
        "# T\n\n|  |  |\n| --- | --- |\n| 1 |\n| 2 | 3 |\n"
    )
    assert written(block("table", "甲\t乙", cells=[])) == "# T\n\n甲\t乙\n"


def test_a_table_gfm_cannot_hold_is_a_safe_html_table_one_block_whatever_its_spans() -> None:
    """R1-02, R1-03, R1-05: a span, code with a line break or white space at the cell's edge: HTML, escaped, its code
    as pre with its line breaks as character references; a link of http(s) or mailto only; the spans as attributes
    (nothing laid out per spanned place: a span of 1000 columns and 65534 rows writes one cell)."""
    pre = [[{"text": "x\n  y", "header": False, "marks": [{"type": "code", "start": 0, "end": 5}]},
            {"text": "  f()\r\n", "header": False, "marks": [{"type": "code", "start": 0, "end": 7}]},
            {"text": "<a>&链", "header": False,
             "marks": [{"type": "link", "start": 3, "end": 5, "href": "https://e.org/?a=1&b=\"2\""},
                       {"type": "link", "start": 0, "end": 1, "href": "javascript:x"},
                       {"type": "del", "start": 4, "end": 5}]}]]  # fmt: skip
    assert written(block("table", "", cells=pre)) == (
        "# T\n\n<table>\n<tr><td><pre><code>x&#10;  y</code></pre></td>"
        "<td><pre><code>  f()&#13;&#10;</code></pre></td>"
        '<td>&lt;a&gt;<a href="https://e.org/?a=1&amp;b=&quot;2&quot;">&amp;<del>链</del></a></td></tr>\n</table>\n'
    )
    alone = [("x\ny", "<pre><code>x&#10;y</code></pre>"), (" x ", "<code> x </code>")]  # a line break; white space
    for text, html in alone:  # each reason alone, in a table that is otherwise one GFM can write
        cells = [[{"text": text, "header": False, "marks": [{"type": "code", "start": 0, "end": 3}]},
                  {"text": "z", "header": False}]]  # fmt: skip
        assert (
            written(block("table", "", cells=cells))
            == f"# T\n\n<table>\n<tr><td>{html}</td><td>z</td></tr>\n</table>\n"
        )
    cut = [[{"text": "a b c", "header": False, "colspan": 2,
             "marks": [{"type": "code", "start": 0, "end": 5},
                       {"type": "link", "start": 2, "end": 3, "href": "https://e.org"}]}]]  # fmt: skip
    assert written(block("table", "", cells=cut)) == (  # R1-09: code cut where a link begins or ends in it
        '# T\n\n<table>\n<tr><td colspan="2"><code>a </code><a href="https://e.org"><code>b</code></a>'
        "<code> c</code></td></tr>\n</table>\n"
    )
    wide = [[{"text": "大", "header": False, "colspan": 1000, "rowspan": 65534}], *([] for _ in range(19999))]
    shown = written(block("table", "大", cells=wide))
    assert shown.startswith('# T\n\n<table>\n<tr><td colspan="1000" rowspan="65534">大</td></tr>\n<tr></tr>\n')
    assert len(shown) == len("# T\n\n<table>\n</table>\n") + len(
        '<tr><td colspan="1000" rowspan="65534">大</td></tr>\n'
    ) + 19999 * len("<tr></tr>\n")


def test_a_safe_html_table_s_marks_are_escaped_and_nest_as_text_s() -> None:
    """R1-03 (docs/10 section 2): in a safe HTML table, code is escaped; a link in a link is its text; a mark that
    crosses another's boundary is left out, its text kept (as _marked has them)."""

    def cell(text: str, *marks: dict[str, Any]) -> str:
        return written(
            block("table", "", cells=[[{"text": text, "header": False, "colspan": 2, "marks": list(marks)}]])
        )

    def table(html: str) -> str:
        return f'# T\n\n<table>\n<tr><td colspan="2">{html}</td></tr>\n</table>\n'

    assert cell("<b>&", {"type": "code", "start": 0, "end": 4}) == table("<code>&lt;b&gt;&amp;</code>")
    outer = {"type": "link", "start": 0, "end": 3, "href": "https://a.example/"}
    inner = {"type": "link", "start": 1, "end": 2, "href": "https://b.example/"}
    assert cell("abc", outer, inner) == table('<a href="https://a.example/">abc</a>')
    crossing = [{"type": "del", "start": 0, "end": 2}, {"type": "sup", "start": 1, "end": 4}]
    assert cell("abcd", *crossing) == table("<del>ab</del>cd")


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
    assert image(image_state="missing", src="mailto:a@example.com") == "# T\n\n图 \\*一\\*\n"  # http(s) only (R1-14)
    read = written(block("image", "识别的 *字*", image_state="archived", artifact_id=ARTIFACT, alt="", caption="说明"))
    assert read == f"# T\n\n![](/api/v1/assets/{ARTIFACT})\n\n说明\n\n识别的 \\*字\\*\n"  # its text, read from it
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
    # an item with no text may start with any list (R1-12); a bullet list first in a `-` item with no text takes `+`
    bare = block("list", "", block("list_item", "", ordered(3)), ordered=False)
    assert written(bare) == "# T\n\n- 3. 乙\n"
    nested = block("list", "", block("list_item", "", block("list", "", block("list_item", "", empty), ordered=False)))
    assert written(nested) == "# T\n\n- + -\n"
    table = block("table", "", cells=[[{"text": "x", "header": True}]])
    assert written(item(table)) == "# T\n\n- 甲\n  | x |\n  | --- |\n"
    captioned = block("table", "", cells=[[{"text": "x", "header": True}]], caption="表一")  # 甲 表一, were it tight
    assert written(item(captioned)) == "# T\n\n- 甲\n\n  表一\n\n  | x |\n  | --- |\n"
    assert (
        written(item(block("heading", "乙", block("paragraph", "丙"), level=3))) == "# T\n\n- 甲\n\n  ### 乙\n\n  丙\n"
    )


def test_what_a_block_holds_follows_it_whatever_the_block() -> None:
    """R1-08: a table's, a heading's, code's, math's, an image's and a divider's blocks are written after it."""
    code = block("code", "x = 1", raw_code="x = 1")
    assert written(block("table", "", code, cells=[])) == "# T\n\n```\nx = 1\n```\n"
    assert written(block("heading", "题", code, level=2)) == "# T\n\n## 题\n\n```\nx = 1\n```\n"
    held = block("paragraph", "附")
    hidden = block("image", "", held, image_state="excluded", alt="", artifact_id=None)
    assert written(hidden) == "# T\n\n附\n"
    assert written(block("code", "y", held, raw_code="y")) == "# T\n\n```\ny\n```\n\n附\n"
    assert written(block("math", "a", held, notation="tex")) == "# T\n\n```math\na\n```\n\n附\n"
    assert written(block("divider", "", held)) == "# T\n\n***\n\n附\n"


# review round 2


def test_a_carriage_return_in_code_in_an_item_or_a_quote_ends_a_line_there_too() -> None:
    """R2-01: CommonMark reads a carriage return alone as a line's end, so the line after it takes the item's or the
    quote's prefix too (else the fence would end there, its closing fence opening another)."""
    code = block("code", "abc\rdef", raw_code="abc\rdef", language="js")
    items = block("list", "", block("list_item", "甲", code), block("list_item", "乙"), ordered=False)
    assert written(items) == "# T\n\n- 甲\n  ```js\n  abc\r  def\n  ```\n- 乙\n"
    assert shape(parsed(written(items)))[1:] == [("list", "", {"ordered": False}, [
        ("list_item", "甲", {}, [("code", "abc\ndef\n", {"raw_code": "abc\ndef\n", "language": "js"}, [])]),
        ("list_item", "乙", {}, []),
    ])]  # fmt: skip
    quoted = block("quote", "", block("math", "a\rb", notation="tex"))
    assert written(quoted, block("paragraph", "后文")) == "# T\n\n> ```math\n> a\r> b\n> ```\n\n后文\n"
    assert shape(parsed(written(quoted, block("paragraph", "后文"))))[1:] == [
        ("quote", "", {}, [("code", "a\nb\n", {"raw_code": "a\nb\n", "language": "math"}, [])]),
        ("paragraph", "后文", {}, []),
    ]


def test_a_deletion_within_a_deletion_or_where_one_ends_is_its_text() -> None:
    """R2-02: no reader tells ~~ within ~~ apart, GFM reads no run of more than two ~, and three at a line's start
    begin a fence: a deletion that begins within one before it (the outer first), or where it ends, is its text."""

    def struck(text: str, *ranges: tuple[int, int]) -> str:
        return written(block("paragraph", text, marks=[{"type": "del", "start": a, "end": b} for a, b in ranges]))

    assert struck("a", (0, 1), (0, 1)) == "# T\n\n~~a~~\n"
    assert struck("ab", (0, 1), (0, 2)) == "# T\n\n~~ab~~\n"  # the outer written, whatever their order
    assert struck("ab", (0, 2), (1, 2)) == "# T\n\n~~ab~~\n"
    assert struck("abc", (0, 3), (1, 2)) == "# T\n\n~~abc~~\n"
    assert struck("ab", (0, 1), (1, 2)) == "# T\n\n~~a~~b\n"
    assert struck("a b", (0, 1), (2, 3)) == "# T\n\n~~a~~ ~~b~~\n"  # apart: both
    assert struck("x\na", (2, 3), (2, 3)) == "# T\n\nx\\\n~~a~~\n"  # at a line's start after a hard break
    link = {"type": "link", "start": 0, "end": 1, "href": "https://e.org/"}
    dels = [{"type": "del", "start": 0, "end": 1}, link, {"type": "del", "start": 0, "end": 1}]
    assert written(block("paragraph", "x", marks=dels)) == "# T\n\n~~[x](https://e.org/)~~\n"
    same = [{"type": "del", "start": 0, "end": 1}, {"type": "del", "start": 0, "end": 1}]
    after = written(block("paragraph", "a", marks=same), block("paragraph", "后文"))  # no fence: the next one is one
    assert shape(parsed(after))[1:] == [
        ("paragraph", "a", {"marks": [{"type": "del", "start": 0, "end": 1}]}, []),
        ("paragraph", "后文", {}, []),
    ]


def test_blocks_that_would_run_together_in_an_item_make_its_list_loose() -> None:
    """R2-03, R2-04: in a tight item a quote before a table ends with an empty `>` line; a table after a list or a
    table, any block after an HTML table, and a setext heading (whose lines the text before it would join) make the
    list loose. Only blocks that write something count."""

    def item(*children: dict[str, Any]) -> dict[str, Any]:
        return block("list", "", block("list_item", "甲", *children), ordered=False)

    grid = [[{"text": "c", "header": True}, {"text": "d", "header": True}],
            [{"text": "1", "header": False}, {"text": "2", "header": False}]]  # fmt: skip
    table, again = (block("table", "", cells=grid) for _ in range(2))
    gfm = "| c | d |\n  | --- | --- |\n  | 1 | 2 |"
    quote = block("quote", "", block("paragraph", "引"))
    assert written(item(quote, table)) == f"# T\n\n- 甲\n  > 引\n  >\n  {gfm}\n"
    assert written(quote, table) == "# T\n\n> 引\n\n" + gfm.replace("\n  ", "\n") + "\n"  # a blank line apart: no `>`
    spans = block("table", "", cells=[[{"text": "x", "header": False, "colspan": 2}]])
    html = '<table>\n  <tr><td colspan="2">x</td></tr>\n  </table>'
    assert written(item(quote, spans)) == f"# T\n\n- 甲\n  > 引\n  >\n  {html}\n"
    assert written(item(table, again)) == f"# T\n\n- 甲\n\n  {gfm}\n\n  {gfm}\n"
    inner = block("list", "", block("list_item", "乙"), ordered=False)
    assert written(item(inner, table)) == f"# T\n\n- 甲\n\n  - 乙\n\n  {gfm}\n"
    code = block("code", "k", raw_code="k")
    assert written(item(spans, code)) == f"# T\n\n- 甲\n\n  {html}\n\n  ```\n  k\n  ```\n"
    assert written(item(code, spans)) == f"# T\n\n- 甲\n  ```\n  k\n  ```\n  {html}\n"  # last: tight
    assert written(item(table, code)) == f"# T\n\n- 甲\n  {gfm}\n  ```\n  k\n  ```\n"
    hidden = block("quote", "", block("paragraph", " "))  # writes nothing: the table follows the list
    assert written(item(inner, hidden, table)) == f"# T\n\n- 甲\n\n  - 乙\n\n  {gfm}\n"
    assert written(item(hidden, inner)) == "# T\n\n- 甲\n  - 乙\n"
    setext = block("heading", "乙\n丙", level=2)
    assert written(item(setext)) == "# T\n\n- 甲\n\n  乙\\\n  丙\n  ---\n"
    assert written(item(block("heading", "乙\n丙", level=3))) == "# T\n\n- 甲\n  ### 乙 丙\n"

    def kinds(written_: str) -> tuple[str, list[str]]:  # the item's text and its blocks' types, as read back
        (got,) = parsed(written_)[1]["children"]
        return got["text"], [child["type"] for child in got["children"]]

    assert kinds(written(item(quote, table))) == ("甲", ["quote", "table"])
    assert kinds(written(item(table, code))) == ("甲", ["table", "code"])
    assert kinds(written(item(table, again))) == ("", ["paragraph", "table", "table"])
    assert kinds(written(item(inner, table))) == ("", ["paragraph", "list", "table"])
    assert kinds(written(item(spans, code))) == ("", ["paragraph", "paragraph", "code"])  # the HTML as text, then code
    assert kinds(written(item(setext))) == ("", ["paragraph", "heading"])


def test_line_starts_are_escaped_on_the_line_as_written() -> None:
    """R2-05: a mark written as its text joins the pieces around it: a number from one and its `.` or `)` from the
    next begin a line as an ordered list's marker would, in a paragraph, after a hard break and in an item."""

    def dotted(text: str, at: int) -> str:
        return written(block("paragraph", text, marks=[{"type": "del", "start": at, "end": at + 1}]))

    assert dotted("1. a", 1) == "# T\n\n1\\. a\n"
    assert dotted("23) a", 2) == "# T\n\n23\\) a\n"
    assert dotted("x\n4. a", 3) == "# T\n\nx\\\n4\\. a\n"
    unsafe = [{"type": "link", "start": 0, "end": 1, "href": "javascript:x"}, {"type": "del", "start": 1, "end": 2}]
    assert written(block("paragraph", "-a", marks=unsafe[:1])) == "# T\n\n\\-a\n"
    held = block("list", "", block("list_item", "甲\n5) 乙", marks=[{"type": "del", "start": 3, "end": 4}]))
    assert written(held) == "# T\n\n- 甲\\\n  5\\) 乙\n"


def test_a_formula_reads_back_whatever_follows_it_and_tex_the_reader_would_not_read_is_text() -> None:
    """R2-06 (content.markdown's _math): an ASCII letter or digit right after the closing $ is a character reference;
    TeX with a digit first, or whose last backslash escapes the closing $, is its text."""

    def math(text: str, end: int, tex: str | None = None) -> str:
        mark = {"type": "math", "start": 0, "end": end, "notation": "tex"} | ({} if tex is None else {"tex": tex})
        return written(block("paragraph", text, marks=[mark]))

    assert math("xth", 1) == "# T\n\n$x$&#116;h\n"
    assert math("x2", 1) == "# T\n\n$x$&#50;\n"
    assert math("x 2", 1) == "# T\n\n$x$ 2\n"
    assert math("x汉", 1) == "# T\n\n$x$汉\n"  # not ASCII: read as it is
    assert math("2x", 2) == "# T\n\n2x\n"
    assert math("a", 1, "a\\") == "# T\n\na\n"
    assert math("a", 1, "a\\\\") == "# T\n\n$a\\\\$\n"
    assert math("a", 1, "a\\\\\\") == "# T\n\na\n"
    marks = [{"type": "math", "start": 0, "end": 1, "notation": "tex"}, {"type": "del", "start": 1, "end": 2}]
    assert written(block("paragraph", "x.y", marks=marks)) == "# T\n\n$x$.y\n"
    code = [{"type": "math", "start": 0, "end": 1, "notation": "tex"}, {"type": "code", "start": 1, "end": 2}]
    assert written(block("paragraph", "xab", marks=code)) == "# T\n\n$x$`a`b\n"
    fallback = [{"type": "math", "start": 0, "end": 1, "notation": "tex"},
                {"type": "link", "start": 1, "end": 3, "href": "ftp://x"}]  # fmt: skip
    assert written(block("paragraph", "xab", marks=fallback)) == "# T\n\n$x$&#97;b\n"
    around = [{"type": "del", "start": 1, "end": 2}, {"type": "math", "start": 1, "end": 2, "notation": "tex"}]
    assert written(block("paragraph", "axb", marks=around)) == "# T\n\na$x$&#98;\n"  # ~~ next to $ and a letter: text
    for each in ("xth", "x2"):
        assert shape(parsed(math(each, 1)))[1:] == [
            ("paragraph", each, {"marks": [{"type": "math", "start": 0, "end": 1, "notation": "tex", "tex": "x"}]}, [])
        ]


def test_tex_in_a_safe_html_table_is_written_as_the_mark_keeps_it() -> None:
    """R2-07: a safe HTML table's formula is its TeX between $, as the mark keeps it, escaped as HTML; TeX with $ or
    a line break in it is its text."""

    def cell(text: str, *marks: dict[str, Any]) -> str:
        return written(block("table", "", cells=[[{"text": text, "header": True, "colspan": 2, "marks": list(marks)}]]))

    def table(html: str) -> str:
        return f'# T\n\n<table>\n<tr><th colspan="2">{html}</th></tr>\n</table>\n'

    def math(tex: str | None, end: int = 3) -> dict[str, Any]:
        return {"type": "math", "start": 0, "end": end, "notation": "tex"} | ({} if tex is None else {"tex": tex})

    assert cell("a b", math("a  b")) == table("$a  b$")
    assert cell("a b", math(None)) == table("$a b$")
    assert cell("a b", math(" a<b ")) == table("$a&lt;b$")
    assert cell("a b", math("a$b")) == table("a b")
    assert cell("a b", math("a\nb")) == table("a b")
    assert cell("2|`", math(None)) == table("$2|`$")  # what Markdown would not hold, HTML does
    link = {"type": "link", "start": 0, "end": 3, "href": "https://e.org/"}
    assert cell("a b", link, math("a  b")) == table('<a href="https://e.org/">$a  b$</a>')
    assert cell("a b", {"type": "math", "start": 0, "end": 3, "notation": "text"}) == table("a b")


def test_a_code_or_tex_block_s_marks_are_not_written_and_text_math_keeps_its_marks() -> None:
    """R2-09: Markdown has no way to put a link or a deletion around a fence: the extractor's marks around a <pre>
    (test_content_extract: a link and a deletion on the code's whole text) are not written. Math as shown text is a
    paragraph with its marks."""
    raw = "  if \U0001f600:\n    f()"
    marks = [{"type": "link", "href": "https://e.org/x", "start": 0, "end": 15}, {"type": "del", "start": 0, "end": 15}]
    assert written(block("code", raw, raw_code=raw, marks=marks)) == f"# T\n\n```\n{raw}\n```\n"
    assert written(block("math", "a_1", notation="tex", marks=marks[1:])) == "# T\n\n```math\na_1\n```\n"
    shown = block("math", "a1 b", notation="text", marks=[{"type": "del", "start": 0, "end": 2}])
    assert written(shown) == "# T\n\n~~a1~~ b\n"


def test_same_range_marks_keep_their_order_with_code_innermost() -> None:
    """R2-08: a deletion around a link stays around it, a link around a deletion too; code holds no mark, so a link or
    a deletion of its range is written around it, whatever their order."""

    def marked(*marks: dict[str, Any]) -> str:
        return written(block("paragraph", "x", marks=list(marks)))

    struck = {"type": "del", "start": 0, "end": 1}
    link = {"type": "link", "start": 0, "end": 1, "href": "https://e.org/"}
    code = {"type": "code", "start": 0, "end": 1}
    assert marked(struck, link) == "# T\n\n~~[x](https://e.org/)~~\n"
    assert marked(link, struck) == "# T\n\n[~~x~~](https://e.org/)\n"
    assert marked(code, struck, link) == "# T\n\n~~[`x`](https://e.org/)~~\n"
    assert marked(link, code, struck) == "# T\n\n[~~`x`~~](https://e.org/)\n"
    sup = {"type": "sup", "start": 0, "end": 1}
    assert marked(sup, struck) == "# T\n\n<sup>~~x~~</sup>\n"
    assert marked(struck, sup) == "# T\n\n~~<sup>x</sup>~~\n"


def test_checking_a_table_for_gfm_reads_each_cell_once_whatever_its_code_ranges(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R2-10: a cell's code ranges are looked up among its line breaks, not each read: n ranges [0, 1) to [0, n) over
    n characters cost no more than a few times n characters read, not n(n+1)/2: those given to NEWLINE, and (R3-08)
    those read from the cell's text itself."""
    n = 5000
    marks = [{"type": "code", "start": 0, "end": end} for end in range(1, n + 1)]
    cells = [[{"text": "x" * n, "header": False, "marks": marks}]]
    table = block("table", "", cells=cells)
    seen, walks = [0], []  # the characters given to patterns; the length of each text read whole
    read = [0]

    def whole(text: str) -> None:  # `text` read whole
        read[0] += len(text)
        walks.append(len(text))

    class Read(str):
        def __str__(self) -> str:
            return self

        def __getitem__(self, at: Any) -> str:
            got = Read(str.__getitem__(self, at))
            whole(got)
            return got

        def __add__(self, other: Any) -> str:
            got = Read(str.__add__(self, other))
            whole(got)
            return got

        def __radd__(self, other: Any) -> str:
            got = Read(str.__add__(other, self))
            whole(got)
            return got

        def __iter__(self) -> Any:
            whole(self)
            return str.__iter__(self)

        def __contains__(self, part: object) -> bool:
            whole(self)
            return str.__contains__(self, part)  # type: ignore[operator]

        def startswith(self, *args: Any) -> bool:
            read[0] += len(self)
            return str.startswith(self, *args)

        def endswith(self, *args: Any) -> bool:
            read[0] += len(self)
            return str.endswith(self, *args)

        def lstrip(self, *args: Any) -> str:  # what it looks at: the white space it takes and one more
            got = str.lstrip(self, *args)
            read[0] += len(self) - len(got) + 1
            return Read(got)

        def rstrip(self, *args: Any) -> str:
            got = str.rstrip(self, *args)
            read[0] += len(self) - len(got) + 1
            return Read(got)

    def looking(name: str) -> Any:  # a method that reads the text whole, a copy of it made where it makes one
        method = getattr(str, name)

        def looked(self: str, *args: Any, **kwargs: Any) -> Any:
            whole(self)
            return made(method(self, *args, **kwargs))

        return looked

    for name in ("find", "count", "index", "rfind", "rindex", "split", "rsplit", "splitlines", "partition",
                 "rpartition", "strip", "replace", "translate", "lower", "upper", "casefold", "swapcase",
                 "expandtabs", "encode", "removeprefix", "removesuffix", "center", "ljust", "rjust", "zfill",
                 "capitalize", "title", "format", "format_map", "join", "__mod__", "__mul__", "__rmul__"):  # fmt: skip
        setattr(Read, name, looking(name))

    class Matched:  # a match: what it gives of the text is a copy, counted as it is read (R7-01)
        def __init__(self, match: re.Match[str]) -> None:
            self.match = match

        def __getattr__(self, name: str) -> Any:
            found = getattr(self.match, name)
            return (lambda *args, **kwargs: made(found(*args, **kwargs))) if callable(found) else made(found)

        def __getitem__(self, group: Any) -> Any:
            return made(self.match[group])

    def made(got: Any) -> Any:  # what a method or a pattern makes: a copy of the text is Read (R6-04, R7-01)
        if isinstance(got, str):
            return Read(got)
        if isinstance(got, (list, tuple)):  # split, partition, subn, findall and the like: their parts too
            return type(got)(made(part) for part in got)
        if isinstance(got, dict):  # groupdict: the groups it names (R8-02)
            return {key: made(value) for key, value in got.items()}
        if isinstance(got, re.Match):
            return Matched(got)
        if isinstance(got, Iterator):  # finditer: its matches as they come
            return map(made, got)
        return got

    class Scanned:  # a pattern: what is given to it counted, by position or by keyword (a whole text given is
        # walked), and what it makes Read
        def __init__(self, pattern: Any) -> None:
            self.pattern = pattern

        def __getattr__(self, name: str) -> Any:
            method = getattr(self.pattern, name)
            if not callable(method):
                return method

            def counted(*args: Any, **kwargs: Any) -> Any:
                for arg in [*args, *kwargs.values()]:
                    if isinstance(arg, str):
                        seen[0] += len(arg)
                        walks.append(len(arg))
                return made(method(*args, **kwargs))  # R7-01: what it makes too

            return counted

    monkeypatch.setattr(export, "NEWLINE", Scanned(NEWLINE))
    assert export.markdown(document(table)) == f"# T\n\n|  |\n| --- |\n| `{'x' * n}` |\n"
    assert seen[0] <= 4 * n

    # R3-08: the cell's own text, what is read from it counted (a slice, a look for a part, a walk over it): the check
    # reads it once, whatever reads each code's range again would read n(n+1)/2 characters. R4-09: str() of it is it,
    # each look for a part is counted. R5-04: a copy of it (a slice, a concatenation, what a method that copies makes)
    # is counted as it is made and is counted again as it is read; every pattern the export holds, and any it compiles
    # or uses through re, counts the characters given to it; and the whole text is walked once (its line breaks found in
    # one walk, the index each code's range is looked up in), by a walk over it or a pattern. R6-03: the patterns are
    # counted as above, NEWLINE too, by position or by keyword; R6-04: so are the strings in a list or tuple a method
    # makes; R7-01: and what a pattern makes (the strings it splits off or gives in a list or tuple, what a match gives
    # of the text); R8-02: and the strings in a dict a match gives (groupdict), and what each of the text's own methods
    # that makes a copy of it makes (removeprefix, removesuffix, center and the like). The counter's own controls below:
    # what reads each code's range again is counted past the bound, whichever of these made the copy it reads (a plain
    # string that a plain string's own method makes of it, as `"".join([text])`, is not followed); one walk of a pattern
    # over the text is the one walk
    class Module:  # export.re: a pattern compiled is counted, and so is one used through a function of re
        def __getattr__(self, name: str) -> Any:
            found = getattr(re, name)
            if name == "compile":
                return lambda *args, **kwargs: Scanned(re.compile(*args, **kwargs))
            if name in ("search", "match", "fullmatch", "findall", "finditer", "sub", "subn", "split"):
                return lambda pattern, *args, **kwargs: getattr(Scanned(re.compile(pattern)), name)(*args, **kwargs)
            return found

    for name, value in vars(export).items():
        if isinstance(value, re.Pattern):
            monkeypatch.setattr(export, name, Scanned(value))
    monkeypatch.setattr(export, "re", Module())

    def cost(check: Any) -> tuple[Any, int, list[int]]:
        """What check(text) gives, of the counted text, and what it read: the characters, the lengths walked whole."""
        read[0] = seen[0] = 0
        walks.clear()
        got = check(Read("x" * n))
        return got, read[0] + seen[0], list(walks)

    got, total, walked = cost(lambda text: export._flat({"text": text, "header": False, "marks": marks}))
    assert got is True
    assert walked.count(n) == 1
    assert n <= total <= 4 * n

    def searched(text: str) -> Any:  # each code's range searched again, by keyword (R6-03)
        return [export.NEWLINE.search(string=text, pos=0, endpos=end) for end in range(1, n + 1)]

    def lines(text: str) -> Any:  # each code's range read again in a copy of a line split off (R6-04)
        return [line[:end].find("\n") for line in text.splitlines(keepends=True) for end in range(1, n + 1)]

    def parted(text: str) -> Any:  # the same, in a copy partition makes
        head = text.partition("\n")[0]
        return [head[:end].find("\n") for end in range(1, n + 1)]

    def split(text: str) -> Any:  # the same, in a line a pattern splits off (R7-01)
        head = export.NEWLINE.split(text)[0]
        return [head[:end].find("\n") for end in range(1, n + 1)]

    def grouped(text: str) -> Any:  # the same, in a match's group
        head = Scanned(re.compile(r"[^\n]*")).match(text).group(0)
        return [head[:end].find("\n") for end in range(1, n + 1)]

    def named(text: str) -> Any:  # the same, in a match's group by its name (R8-02)
        head = Scanned(re.compile(r"(?P<line>[^\n]*)")).match(text).groupdict()["line"]
        return [head[:end].find("\n") for end in range(1, n + 1)]

    def suffixed(text: str) -> Any:  # the same, in a copy removesuffix makes
        head = text.removesuffix("\n")
        return [head[:end].find("\n") for end in range(1, n + 1)]

    for quadratic in (searched, lines, parted, split, grouped, named, suffixed):
        assert cost(quadratic)[1] > 4 * n
    _, total, walked = cost(lambda text: list(export.NEWLINE.finditer(text)))  # one walk, by a pattern
    assert walked.count(n) == 1
    assert total <= 4 * n


@pytest.mark.parametrize(
    ("title", "text"), [("甲\r\n乙", "甲\n乙"), ("甲\n乙", "甲\r\n乙"), ("甲\r乙", "甲\r\n乙"), ("甲 乙", "甲\r\n乙")]
)
def test_a_crlf_is_one_space_where_titles_are_compared(title: str, text: str) -> None:
    """R2-12: as R1-13 has it, each line break in either, a CRLF one, is a space: the same heading first is not
    written twice, and a title written is on one line with a space for each line break."""
    assert written(block("heading", text, level=1), title=title) == "甲\\\n乙\n===\n"
    assert written(block("paragraph", "正文"), title=title) == "# 甲 乙\n\n正文\n"


def test_a_one_line_heading_keeps_its_marks_on_its_text_across_a_crlf() -> None:
    """R2-12: a level 3 heading's CRLF is one space; the marks after it are moved with the text they mark."""
    marks = [{"type": "del", "start": 3, "end": 4}, {"type": "code", "start": 0, "end": 1},
             {"type": "sup", "start": 1, "end": 3}]  # fmt: skip
    assert written(block("heading", "甲\r\n乙", level=3, marks=marks)) == "# T\n\n### `甲`<sup> </sup>~~乙~~\n"
    assert written(block("heading", "甲\r乙\n丙", level=3, marks=[{"type": "del", "start": 4, "end": 5}])) == (
        "# T\n\n### 甲 乙 ~~丙~~\n"
    )


def test_a_document_at_the_reader_s_bounds_reads_back_only_within_them() -> None:
    """R2-13 (ADR-072 point 6): read-back is within the reader's bounds (ADR-056 point 12). The title added makes a
    document of 20,000 blocks one more, refused; of 19,999 it reads back. A fence left open at the end gets a line
    break: 199,999 characters of code read back as 200,000, 200,000 as one more, refused."""
    for count, refused in ((19_999, False), (20_000, True)):
        written_ = written(*[block("paragraph", "段") for _ in range(count)])
        if refused:
            with pytest.raises(canonical.Invalid, match=canonical.LIMIT):
                parsed(written_)
        else:
            assert len(parsed(written_)) == count + 1
    for length, refused in ((199_999, False), (200_000, True)):
        written_ = written(block("heading", "T", level=1), block("code", "x" * length, raw_code="x" * length))
        if refused:
            with pytest.raises(canonical.Invalid, match=canonical.LIMIT):
                parsed(written_)
        else:
            read = [(b["type"], b["text"]) for b in parsed(written_)]
            assert read == [("heading", "T"), ("code", "x" * length + "\n")]


@pytest.mark.parametrize(
    ("markdown", "shown"),
    [
        (
            "- x `a|b`\n  | &#58;---: | &#58;---: |\n  | --- | --- |\n  | c | d |\n",
            "- x `a|b`\n  | \\:---: | \\:---: |\n  | --- | --- |\n  | c | d |\n",
        ),
        ("x|y  \n&#58;-&#58;\n", "x\\|y\\\n\\:-:\n"),
        ("x|y  \n  &#58;-- | &#58;--\n", "x\\|y\\\n\\:-- \\| :--\n"),
    ],
)
def test_a_line_that_would_be_a_table_s_delimiter_row_is_escaped_at_its_start(markdown: str, shown: str) -> None:
    """R3-01: a line written with `:` first could be a delimiter row, which makes the line before it with a pipe in it
    a table's header (a tight item's text before a table whose header cells are `:---:`; a paragraph's line before a
    hard broken `:-:`): its `:` is escaped, as `-` is."""
    source, again = read_back(markdown)
    assert source == again
    assert written(*parsed("# T\n\n" + markdown)) == "# T\n\n" + shown


def test_a_level_2_setext_heading_writes_its_pipes_as_references() -> None:
    """R3-02: a setext heading's last line over `---` (a delimiter row of one cell) would be a table's header if the
    table rule split it into one cell: its text's pipes are written as `&#124;`, at the top, in an item and in a
    quote. A pipe of code or of an address that still makes it one cell writes the heading on one line, as any other
    heading with a line break (its breaks as spaces); a pipe that splits it in two does not."""
    for markdown in ("a  \nb&#124;c\n---\n", "- a  \n  b&#124;c\n  ---\n", "> a  \n> b&#124;c\n> ---\n"):
        source, again = read_back(markdown)
        assert source == again
    assert written(block("heading", "a\nb|c", level=2)) == "# T\n\na\\\nb&#124;c\n---\n"
    assert written(block("heading", "a\nb|c", level=1)) == "# T\n\na\\\nb&#124;c\n===\n"
    code = [{"type": "code", "start": 4, "end": 8}]
    assert written(block("heading", "a\nb x\\|y", level=2, marks=code)) == "# T\n\n## a b `x\\|y`\n"
    link = [{"type": "link", "href": "https://e.org/a|b", "start": 4, "end": 5}]
    assert written(block("heading", "a\nb l", level=2, marks=link)) == "# T\n\n## a b [l](https://e.org/a\\|b)\n"
    split = [{"type": "code", "start": 6, "end": 9}]
    assert written(block("heading", "a|b\nc x|y", level=2, marks=split)) == "# T\n\na&#124;b\\\nc `x|y`\n---\n"


def test_code_is_cut_where_any_other_mark_begins_or_ends_in_it() -> None:
    """R3-03: code holds no mark, so a deletion, a superscript or a link that begins or ends in it cuts it there, each
    piece written within the marks of its range (pieces with nothing written between them are one span again); a
    formula's range is the formula's, written between $ (the code of its range is not written) or, where $ would not
    hold it, as its text with its code. A safe HTML table's code is cut the same."""

    def marked(text: str, *marks: dict[str, Any]) -> str:
        return written(block("paragraph", text, marks=list(marks)))

    code = {"type": "code", "start": 0, "end": 9}
    assert marked("cmd --old", code, {"type": "del", "start": 4, "end": 9}) == "# T\n\n` cmd  `~~`--old`~~\n"
    assert marked("cmd x2", {"type": "code", "start": 0, "end": 6}, {"type": "sup", "start": 5, "end": 6}) == (
        "# T\n\n`cmd x`<sup>`2`</sup>\n"
    )
    assert marked("ab cd", {"type": "code", "start": 0, "end": 5}, {"type": "link", "href": "ftp://x", "start": 1,
                                                                    "end": 4}) == "# T\n\n`ab cd`\n"  # fmt: skip
    tex = {"type": "math", "notation": "tex", "start": 0, "end": 2, "tex": "x^2"}
    assert marked("x2", {"type": "code", "start": 0, "end": 2}, tex) == "# T\n\n$x^2$\n"
    assert marked("x2", tex, {"type": "code", "start": 0, "end": 2}) == "# T\n\n$x^2$\n"
    assert marked("a|b", {"type": "math", "notation": "tex", "start": 0, "end": 3},
                  {"type": "code", "start": 0, "end": 3}) == "# T\n\n`a|b`\n"  # fmt: skip
    read = parsed(marked("cmd --old", code, {"type": "del", "start": 4, "end": 9}))[1]
    assert read["text"] == "cmd --old" and {"type": "del", "start": 4, "end": 9} in read["attrs"]["marks"]
    cells = [[{"text": "cmd --old", "colspan": 2, "marks": [code, {"type": "del", "start": 4, "end": 9}]}]]
    assert written(block("table", "cmd --old", cells=cells)) == (
        '# T\n\n<table>\n<tr><td colspan="2"><code>cmd </code><del><code>--old</code></del></td></tr>\n</table>\n'
    )


@pytest.mark.parametrize(
    ("raw", "item", "quote"),
    [
        ("abc\r", "  abc\r  ```", "> abc\r> ```"),
        ("abc\r\n", "  abc\r\n  ```", "> abc\r\n> ```"),
        ("abc\r\r", "  abc\r\r  ```", "> abc\r>\r> ```"),
    ],
)
def test_code_that_ends_with_a_carriage_return_ends_its_last_line_with_it(raw: str, item: str, quote: str) -> None:
    """R3-04: a lone carriage return is a line's end (R2-01): code that ends with one ends its last line with it, the
    closing fence right after, alone, in an item and in a quote (an empty line there as R2-01 writes one)."""
    code = block("code", raw, raw_code=raw)
    assert written(code) == f"# T\n\n```\n{raw}```\n"
    assert written(block("list", "", block("list_item", "x", code), ordered=False)) == f"# T\n\n- x\n  ```\n{item}\n"
    assert written(block("quote", "", code)) == f"# T\n\n> ```\n{quote}\n"


def test_an_image_written_as_its_text_alone_counts_in_an_item() -> None:
    """R3-05: an image not archived, with no address, alt or caption, writes its text (read from it): it is a block
    that writes something, so the item is loose; after a table its text is a paragraph, not a row of the table or a
    line of the HTML block."""
    image = block("image", "识别文字", image_state="missing", artifact_id=None, alt="", src=None)
    gfm = block("table", "a\tb", cells=[[{"text": "a", "header": True}, {"text": "b", "header": True}],
                                        [{"text": "c"}, {"text": "d"}]])  # fmt: skip
    html = block("table", "a", cells=[[{"text": "a", "colspan": 2}]])
    for before in ([], [gfm], [html]):
        shown = written(block("list", "", block("list_item", "x", *before, image), ordered=False))
        assert shown.endswith("\n\n  识别文字\n") and shown.startswith("# T\n\n- x\n\n")
        (item,) = parsed(shown)[1]["children"]
        assert [(b["type"], b["text"]) for b in item["children"]][-1] == ("paragraph", "识别文字")


@pytest.mark.parametrize(
    "markdown",
    [
        "- a\n- b  \n  c\n  ---\n",
        "- a\n  ## h\n  3. x\n  4. y\n",
        "- a\n  ```\n  x\n  ```\n  3. y\n",
        "- a\n  ***\n  3. y\n",
        "- b  \n  c\n  ---\n  - d\n",
    ],
)
def test_a_block_after_no_text_a_heading_a_fence_or_a_divider_keeps_an_item_tight(markdown: str) -> None:
    """R3-06: only a block after a line of text must interrupt a paragraph: a setext heading first in an item with no
    text, an ordered list from 3 after a heading, a fence or a divider keep the list tight, every item as written."""
    source, again = read_back(markdown)
    assert source == again
    assert written(*parsed("# T\n\n" + markdown)) == "# T\n\n" + markdown.replace("  \n", "\\\n")


@pytest.mark.parametrize(
    ("before", "shown"),
    [
        (block("quote", "q"), "> q"),
        (block("list", "", block("list_item", "b"), ordered=False), "- b"),
        (block("table", "b\tc", cells=[[{"text": "b", "header": True}, {"text": "c", "header": True}]]),
         "| b | c |\n  | --- | --- |"),
    ],
)  # fmt: skip
def test_a_block_after_a_quote_a_list_or_a_table_is_after_text(before: dict[str, Any], shown: str) -> None:
    """R3-06: after a quote, a list or a table (the last line of each may be a paragraph's, or a row), an ordered list
    from 3 would be its lazy line or its row: the item is loose, and reads back with the list of its own."""
    later = block("list", "", block("list_item", "x"), ordered=True, start=3)
    shown_ = written(block("list", "", block("list_item", "a", before, later), ordered=False))
    assert shown_ == f"# T\n\n- a\n\n  {shown}\n\n  3. x\n"
    (item,) = parsed(shown_)[1]["children"]
    assert [(b["type"], b["attrs"].get("start")) for b in item["children"]][-1] == ("list", 3)


def test_a_list_with_an_empty_first_item_after_a_heading_keeps_an_item_tight() -> None:
    """R3-06: a list whose first item is empty may not interrupt a paragraph, but after a heading none is open."""
    held = block("list", "", block("list_item", ""), block("list_item", "b"), ordered=False)
    shown = written(block("list", "", block("list_item", "a", block("heading", "h", level=2), held), ordered=False))
    assert shown == "# T\n\n- a\n  ## h\n  -\n  - b\n"
    (item,) = parsed(shown)[1]["children"]
    assert [(b["type"], [c["text"] for c in b["children"]]) for b in item["children"]] == [
        ("heading", []),
        ("list", ["", "b"]),
    ]


def test_a_crlf_a_mark_ends_or_begins_within_is_one_line_break() -> None:
    """R3-07: a mark's edge between a CR and its LF moves to the CR: the break is written whole, once (a link written
    as its text, a deletion, in a paragraph, a GFM cell and a safe HTML table); code keeps its CRLF."""
    link = {"type": "link", "href": "ftp://x", "start": 0, "end": 2}
    assert written(block("paragraph", "a\r\nb", marks=[link])) == "# T\n\na\\\nb\n"
    assert written(block("paragraph", "a\r\nb", marks=[dict(link, start=2, end=4)])) == "# T\n\na\\\nb\n"
    assert written(block("paragraph", "a\r\nb", marks=[{"type": "del", "start": 0, "end": 2}])) == "# T\n\n~~a~~\\\nb\n"
    assert written(block("table", "a", cells=[[{"text": "a\r\nb", "marks": [link]}]])) == (
        "# T\n\n|  |\n| --- |\n| a<br>b |\n"
    )
    assert written(block("table", "a", cells=[[{"text": "a\r\nb", "colspan": 2, "marks": [link]}]])) == (
        '# T\n\n<table>\n<tr><td colspan="2">a<br>b</td></tr>\n</table>\n'
    )
    code = {"type": "code", "start": 0, "end": 4}
    assert written(block("table", "a", cells=[[{"text": "a\r\nb", "colspan": 2, "marks": [code]}]])) == (
        '# T\n\n<table>\n<tr><td colspan="2"><pre><code>a&#13;&#10;b</code></pre></td></tr>\n</table>\n'
    )


def test_read_back_is_within_the_reader_s_and_the_extractor_s_bounds() -> None:
    """R3-09 (ADR-072 point 6): escaping makes more tokens than the text it escapes (`\\!` is one each): ten
    paragraphs of 49,999 `a!` read (44 tokens) and are written, but what is written is refused (more than TOKENS_MAX).
    A table with a cell of more than 1,000 characters lays out a page (ADR-056, extract.LAYOUT_TEXT): the source is
    not read as a table, nor what is written from it; of 1,000 it is a table both ways."""
    source = parsed("# T\n\n" + "\n\n".join(["a!" * 49_999] * 10))
    assert [b["type"] for b in source] == ["heading", *["paragraph"] * 10]
    with pytest.raises(canonical.Invalid, match=canonical.LIMIT):
        parsed(written(*source))
    for length, table in ((1_000, True), (1_001, False)):
        markdown = f"| a | b |\n| --- | --- |\n| {'x' * length} | d |\n"
        before, again = read_back(markdown)
        assert before == again
        assert ("table" in [b[0] for b in before]) is table


def test_code_cut_where_nothing_is_written_is_one_element_in_an_html_table() -> None:
    """R4-01: in an HTML table, as in Markdown (_rendered), code cut where a mark begins or ends in it is one element
    again where nothing is written between its pieces (a link of a scheme not written, its text alone); code with a
    line break in it is one `pre`, not a `code`, a `pre` and a `code`. A link written, or a deletion, parts it."""

    def table(text: str, mark: dict[str, Any]) -> str:
        cell = {"text": text, "header": False, "colspan": 2, "marks": [{"type": "code", "start": 0, "end": 5}, mark]}
        return written(block("table", "", cells=[[cell]]))

    ftp = {"type": "link", "href": "ftp://e.org", "start": 1, "end": 4}
    row = '# T\n\n<table>\n<tr><td colspan="2">{}</td></tr>\n</table>\n'
    assert table("ab cd", ftp) == row.format("<code>ab cd</code>")
    assert table("a\nb\nc", ftp) == row.format("<pre><code>a&#10;b&#10;c</code></pre>")
    link = ftp | {"href": "https://e.org"}
    assert table("ab cd", link) == row.format(
        '<code>a</code><a href="https://e.org"><code>b c</code></a><code>d</code>'
    )
    struck = {"type": "del", "start": 1, "end": 4}
    assert table("ab cd", struck) == row.format("<code>a</code><del><code>b c</code></del><code>d</code>")


@pytest.mark.parametrize(
    ("text", "level", "marks", "line"),
    [
        ("a\r\nb", 3, [{"type": "del", "start": 0, "end": 2}], "### ~~a~~ b"),
        ("a\nb", 3, [{"type": "del", "start": 0, "end": 1}], "### ~~a~~ b"),
        ("a\r\nc x\\|y", 2, [{"type": "del", "start": 0, "end": 2}, {"type": "code", "start": 5, "end": 9}],
         "## ~~a~~ c `x\\|y`"),
    ],
)  # fmt: skip
def test_a_mark_s_edge_within_a_crlf_is_before_it_in_a_heading_on_one_line(
    text: str, level: int, marks: list[dict[str, Any]], line: str
) -> None:
    """R4-02: a heading written on one line moves a mark's edge within a CRLF before it first, as R3-07 has it for
    text, then writes the line break as a space: a deletion that ends within one is the line's before it, not one that
    ends with a space (no deletion read). A level 2 heading R3-02 writes on one line too."""
    assert written(block("heading", text, level=level, marks=marks)) == f"# T\n\n{line}\n"


@pytest.mark.parametrize(("start", "end", "cell"), [(0, 2, "| `a`<br>b | c |"), (1, 2, "| a<br>b | c |")])
def test_code_whose_edge_is_within_a_crlf_fits_a_gfm_cell(start: int, end: int, cell: str) -> None:
    """R4-03: whether a table is GFM is told from its code as it is written, an edge within a CRLF before it: code `a`
    (to within the CRLF after it), or code of nothing but the CR (none once moved), is no line break in the code, and
    the table stays GFM. Code with the whole CRLF in it does not fit (an HTML table)."""

    def table(start: int, end: int) -> str:
        marks = [{"type": "code", "start": start, "end": end}]
        rows = [[{"text": "a\r\nb", "header": False, "marks": marks}, {"text": "c", "header": False}],
                [{"text": "d", "header": False}, {"text": "e", "header": False}]]  # fmt: skip
        return written(block("table", "", cells=rows))

    assert table(start, end) == f"# T\n\n|  |  |\n| --- | --- |\n{cell}\n| d | e |\n"
    assert table(0, 3).startswith("# T\n\n<table>\n<tr><td><pre><code>a&#13;&#10;</code></pre>b</td>")


def test_a_level_2_heading_written_on_one_line_keeps_an_item_tight() -> None:
    """R4-04: a level 2 heading with a line break that R3-02 writes on one line (its last line, a pipe of code in it,
    would be a table's header) interrupts the item's text as any heading on one line: the list stays tight, and reads
    back so. A level 2 one written as a setext heading does not (its lines would be the text's)."""
    heading = block("heading", "b\nc x\\|y", level=2, marks=[{"type": "code", "start": 4, "end": 8}])
    out = written(block("list", "", block("list_item", "a", heading), block("list_item", "z"), ordered=False))
    assert out == "# T\n\n- a\n  ## b c `x\\|y`\n- z\n"
    items = parsed(out)[1]["children"]
    assert [(item["text"], [child["type"] for child in item["children"]]) for item in items] == [
        ("a", ["heading"]),
        ("z", []),
    ]
    setext = block("heading", "b\nc", level=2)
    out = written(block("list", "", block("list_item", "a", setext), block("list_item", "z"), ordered=False))
    assert out == "# T\n\n- a\n\n  b\\\n  c\n  ---\n\n- z\n"


@pytest.mark.parametrize(
    ("marks", "line", "html"),
    [
        (["tex", "link"], "[$x$](https://e.org)", '<a href="https://e.org">$x$</a>'),
        (["link", "tex"], "[$x$](https://e.org)", '<a href="https://e.org">$x$</a>'),
        (["tex", "del"], "~~$x$~~", "<del>$x$</del>"),
        (["tex", "sup"], "<sup>$x$</sup>", "<sup>$x$</sup>"),
        (["tex", "del", "link"], "~~[$x$](https://e.org)~~", '<del><a href="https://e.org">$x$</a></del>'),
        (["code", "tex", "link"], "[$x$](https://e.org)", '<a href="https://e.org">$x$</a>'),
    ],
)
def test_a_formula_is_written_within_the_marks_of_its_range(marks: list[str], line: str, html: str) -> None:
    """R4-05: a formula written between $ holds no mark, so marks of its range are written around it whatever their
    order (they keep theirs); code of its range is not written (R3-03). In an HTML table too, all of them (R5-06)."""
    each = {
        "tex": {"type": "math", "notation": "tex", "tex": "x"},
        "link": {"type": "link", "href": "https://e.org"},
        "del": {"type": "del"},
        "sup": {"type": "sup"},
        "code": {"type": "code"},
    }
    given = [each[name] | {"start": 0, "end": 1} for name in marks]
    assert written(block("paragraph", "x", marks=given)) == f"# T\n\n{line}\n"
    cell = {"text": "x", "header": False, "colspan": 2, "marks": given}
    assert written(block("table", "", cells=[[cell]])) == (
        f'# T\n\n<table>\n<tr><td colspan="2">{html}</td></tr>\n</table>\n'
    )


def test_a_mark_within_a_formula_s_range_is_not_written() -> None:
    """R4-05: a mark within a formula's range, not the whole of it, is not written: between $ the formula is its TeX
    (ADR-072 point 4). In an HTML table too (R5-06)."""
    marks = [{"type": "math", "notation": "tex", "tex": "abc", "start": 0, "end": 3},
             {"type": "link", "href": "https://e.org", "start": 1, "end": 2}]  # fmt: skip
    assert written(block("paragraph", "abc", marks=marks)) == "# T\n\n$abc$\n"
    cell = {"text": "abc", "header": False, "colspan": 2, "marks": marks}
    assert written(block("table", "", cells=[[cell]])) == (
        '# T\n\n<table>\n<tr><td colspan="2">$abc$</td></tr>\n</table>\n'
    )


def test_a_loose_list_of_one_item_with_one_block_reads_back_tight() -> None:
    """R4-06 (ADR-072 point 6, an exception): a list of one item whose one block is a paragraph is loose, but written
    with no blank line in it (none between items, none between blocks of the item), and reads back tight: the
    paragraph is the item's text. Markdown writes it loose only with a block more that shows nothing (a link reference
    definition after a blank line), which the export does not write."""
    given, back = read_back("- [x][a]\n\n  [a]: https://e.org\n")
    link = [{"type": "link", "href": "https://e.org", "start": 0, "end": 1}]
    assert given[1][3] == [("list_item", "", {}, [("paragraph", "x", {"marks": link}, [])])]
    assert back[1][3] == [("list_item", "x", {"marks": link}, [])]


def test_a_line_break_in_a_gfm_cell_reads_back_as_text() -> None:
    """R4-07 (ADR-072 point 6, an exception): a line break in a GFM cell is written as <br> (docs/17 section 7), which
    the app's reader reads back as its text, raw HTML (ADR-064): the cell is 3 characters longer for each. A cell of
    1,000 characters, a table, is more once read back, and read as a table that lays out the page (its text)."""
    given, back = read_back("| a$$x$$b | c |\n| --- | --- |\n| d | e |\n")
    assert given[1][2]["cells"][0][0]["text"] == "a\nx\nb"
    assert back[1][2]["cells"][0][0]["text"] == "a<br>x<br>b"
    markdown = "| " + "a" * 996 + "$$x$$b | c |\n| --- | --- |\n| d | e |\n"
    given, back = read_back(markdown)
    assert len(given[1][2]["cells"][0][0]["text"]) == 1000
    assert [each[0] for each in given] == ["heading", "table"]
    # R5-05: written whole, and read back as a table that lays out the page: each cell's text, in order, kept
    assert written(*parsed("# T\n\n" + markdown)) == (
        "# T\n\n| " + "a" * 996 + "<br>$x$<br>b | c |\n| --- | --- |\n| d | e |\n"
    )
    formula = [{"type": "math", "start": 1000, "end": 1001, "notation": "tex", "tex": "x"}]
    assert back[1:] == [
        ("paragraph", "a" * 996 + "<br>x<br>b", {"marks": formula}, []),
        ("paragraph", "c", {}, []),
        ("paragraph", "d", {}, []),
        ("paragraph", "e", {}, []),
    ]


def test_a_mark_s_other_keys_are_not_copied_where_it_is_cut() -> None:
    """R4-08: the export works with what it reads of a mark (its type, address, notation, TeX and range): a code mark
    with many keys more, cut by many marks, is written as it is without them, and no piece of it holds them (each was a
    copy of them all, the work n times n)."""
    n = 64
    keys = {f"k{at}": at for at in range(n)}
    marks = [
        {"type": "code", "start": 0, "end": 2 * n},
        *({"type": "sup", "start": 2 * at, "end": 2 * at + 1} for at in range(n)),
    ]
    text = "x" * (2 * n)
    assert written(block("paragraph", text, marks=[marks[0] | keys, *marks[1:]])) == written(
        block("paragraph", text, marks=marks)
    )
    pieces = export._cut(export._valid([marks[0] | keys, *marks[1:]], 0, len(text)))
    assert len(pieces) == 3 * n
    assert all(set(piece) <= {"type", "href", "notation", "tex", "start", "end"} for piece in pieces)


@pytest.mark.parametrize("first", ["tex", "link"])
def test_a_formula_with_a_bracket_in_a_link_written_is_its_text(first: str) -> None:
    """R5-01: TeX with a bracket in it, in a link written, is its text: with the link's own `](` a reader that does not
    know $ would read a link or an image of it (`[$n![a,b)$](u)` an image, loaded as the document opens), whatever
    order the marks have and however deep the formula is in the link. Out of a link, or in one written as its text,
    the formula is between $."""
    tex = {"type": "math", "notation": "tex", "tex": "n![a,b)", "start": 0, "end": 7}
    link = {"type": "link", "href": "https://example.org/lemma", "start": 0, "end": 7}
    out = written(block("paragraph", "n![a,b)", marks=[tex, link] if first == "tex" else [link, tex]))
    assert out == "# T\n\n[n\\!\\[a,b)](https://example.org/lemma)\n"
    assert "<img" not in MarkdownIt("commonmark").render(out)
    for text in ("a]b", "a[b"):  # deeper in the link: within a deletion within it, or it within a deletion
        escaped = text.replace("[", "\\[").replace("]", "\\]")
        marks = [{"type": "link", "href": "https://e.org", "start": 0, "end": 3}, {"type": "del", "start": 0, "end": 3},
                 {"type": "math", "notation": "tex", "tex": text, "start": 0, "end": 3}]  # fmt: skip
        line = f"[~~{escaped}~~](https://e.org)" if first == "link" else f"~~[{escaped}](https://e.org)~~"
        given = marks if first == "link" else [marks[1], marks[2], marks[0]]
        assert written(block("paragraph", text, marks=given)) == f"# T\n\n{line}\n"
    assert written(block("paragraph", "n![a,b)", marks=[tex])) == "# T\n\n$n![a,b)$\n"
    assert written(block("paragraph", "n![a,b)", marks=[tex, link | {"href": "javascript:x"}])) == (
        "# T\n\n$n![a,b)$\n"
    )


def code(start: int, end: int) -> dict[str, Any]:
    return {"type": "code", "start": start, "end": end}


DEEP = [{"type": "sup", "start": 0, "end": 3}] * export.MAX_NESTING  # code within them is its text


@pytest.mark.parametrize(
    ("text", "marks", "cell", "shown"),
    [
        ("ab\nc", [code(0, 2), code(1, 4)], "`ab`<br>c", [code(0, 4)]),  # code that overlaps code before it
        ("ab ", [code(0, 2), code(1, 3)], "`ab`", [code(1, 3)]),  # the same, at the cell's edge
        ("x\ny", [{"type": "math", "notation": "tex", "tex": "z", "start": 0, "end": 3}, code(0, 3)], "$z$",
         [{"type": "math", "notation": "tex", "tex": "z|", "start": 0, "end": 3}, code(0, 3)]),  # within a formula
        ("a\nb", [*DEEP, code(0, 3)], "<sup>" * len(DEEP) + "a<br>b" + "</sup>" * len(DEEP),
         [*DEEP[1:], code(0, 3)]),  # deeper than MAX_NESTING
    ],
)  # fmt: skip
def test_code_not_written_takes_no_table_to_html(
    text: str, marks: list[dict[str, Any]], cell: str, shown: list[dict[str, Any]]
) -> None:
    """R5-02: whether a table is GFM is told from the code written: code that overlaps code before it, code within a
    formula written between $, and code deeper than MAX_NESTING are not written, so a line break or the cell's edge in
    them takes no table to HTML. The same code written (alone, in a formula written as its text, one mark less deep)
    does."""

    def table(marks: list[dict[str, Any]]) -> str:
        rows = [[{"text": text, "header": False, "marks": marks}, {"text": "z", "header": False}],
                [{"text": "d", "header": False}, {"text": "e", "header": False}]]  # fmt: skip
        return written(block("table", "", cells=rows))

    assert table(marks) == f"# T\n\n|  |  |\n| --- | --- |\n| {cell} | z |\n| d | e |\n"
    assert table(shown).startswith("# T\n\n<table>\n<tr><td>")


def tex(start: int, end: int, written: str) -> dict[str, Any]:
    return {"type": "math", "notation": "tex", "tex": written, "start": start, "end": end}


@pytest.mark.parametrize(
    ("text", "marks", "cell", "shown"),
    [
        ("x\r\n", [code(0, 2)], "`x`", [code(0, 3)]),  # its end within the CRLF at the cell's end: none of it held
        ("ab ", [code(0, 3), tex(1, 3, "b")], "`a`$b$", [code(0, 3)]),  # the space held by code within a formula
        ("  ab", [tex(0, 3, "a"), code(0, 4)], "$a$`b`", [code(0, 4)]),  # the same, at the cell's start
    ],
)  # fmt: skip
def test_code_holds_a_cell_s_edge_only_where_it_is_written_holding_it(
    text: str, marks: list[dict[str, Any]], cell: str, shown: list[dict[str, Any]]
) -> None:
    """R6-01: code takes a table to HTML for the white space at a cell's edge only where the code written holds it:
    told once its edges are out of a CRLF (code to within the CRLF at the cell's end holds none of it, as inline writes
    `x`), and by the piece of it at that edge (a formula over the space the code held there leaves the code before it
    with none). Code that holds the whole CRLF, or the space, does."""

    def table(marks: list[dict[str, Any]]) -> str:
        rows = [[{"text": text, "header": False, "marks": marks}, {"text": "z", "header": False}],
                [{"text": "d", "header": False}, {"text": "e", "header": False}]]  # fmt: skip
        return written(block("table", "", cells=rows))

    assert table(marks) == f"# T\n\n|  |  |\n| --- | --- |\n| {cell} | z |\n| d | e |\n"
    assert table(shown).startswith("# T\n\n<table>\n<tr><td>")


def linked(start: int, end: int) -> dict[str, Any]:
    return {"type": "link", "href": "https://e.org", "start": start, "end": end}


@pytest.mark.parametrize(
    ("text", "marks", "cell"),
    [
        ("ab ", [code(0, 3), tex(0, 1, "a")], "$a$<code>b </code>"),  # cut by a formula: its last piece holds the
        # space after
        ("  ab", [code(0, 4), tex(3, 4, "b")], "<code>  a</code>$b$"),  # its first piece holds the space before
        ("ab ", [code(0, 3), linked(0, 1)], '<a href="https://e.org"><code>a</code></a><code>b </code>'),  # by a link
        # R8-01: a formula within it, the piece after it the space alone, or the piece before it
        ("ab ", [code(0, 3), tex(1, 2, "b")], "<code>a</code>$b$<code> </code>"),
        (" ab", [code(0, 3), tex(1, 2, "a")], "<code> </code>$a$<code>b</code>"),
        ("ab\r\n", [code(0, 4), tex(1, 2, "b")], "<code>a</code>$b$<pre><code>&#13;&#10;</code></pre>"),  # a CRLF
        # R8-03: a link that cuts the white space before; a deletion, a superscript that cut it
        ("  ab", [code(0, 4), linked(1, 4)], '<code> </code><a href="https://e.org"><code> ab</code></a>'),
        ("ab ", [code(0, 3), {"type": "del", "start": 0, "end": 1}], "<del><code>a</code></del><code>b </code>"),
        (" ab", [code(0, 3), {"type": "sup", "start": 2, "end": 3}], "<code> a</code><sup><code>b</code></sup>"),
    ],
)  # fmt: skip
def test_a_piece_of_cut_code_holds_the_white_space_its_code_held_at_a_cell_s_edge(
    text: str, marks: list[dict[str, Any]], cell: str
) -> None:
    """R7-02: code cut by another mark (a formula, a link) holds the white space at the cell's edge by its piece there,
    as the code uncut does: the table is HTML, whose cell keeps the space; GFM would leave it out. R8-01: told on the
    cell written whole: a formula within the code leaves the white space to the piece after it (or before it) alone,
    which the cell with its white space left out did not have (`ab ` was GFM's `` `a`$b$ ``, the space lost). R8-03:
    the cell as written, each piece of code with its white space, among the marks that cut it."""
    rows = [[{"text": text, "header": False, "marks": marks}, {"text": "z", "header": False}],
            [{"text": "d", "header": False}, {"text": "e", "header": False}]]  # fmt: skip
    assert written(block("table", "", cells=rows)) == (
        f"# T\n\n<table>\n<tr><td>{cell}</td><td>z</td></tr>\n<tr><td>d</td><td>e</td></tr>\n</table>\n"
    )


def struck(start: int, end: int) -> dict[str, Any]:
    return {"type": "del", "start": start, "end": end}


@pytest.mark.parametrize(
    ("text", "marks", "table"),
    [
        # code [0, 2) within the formula, [1, 5) over it: whole, the one is not written and the other overlaps it; with
        # the space left out both start at 1, and the longer, `b`, the line break and `c`, is written
        (" ab\nc", [code(0, 2), code(1, 5), tex(0, 2, "a")], "<table>\n<tr><td>$a$b<br>c</td>"),
        (" ab\r\nc", [code(0, 2), code(1, 6), tex(0, 2, "a")], "<table>\n<tr><td>$a$b<br>c</td>"),
        (" ab\nc", [code(0, 2), tex(0, 2, "a")], "|  |  |\n| --- | --- |\n| $a$&#98;<br>c |"),  # no code over it
        # a link that crosses a deletion whole holds the formula as GFM writes it: with a bracket in its TeX, $ in a
        # link written does not hold it, and its code is written
        ("  a\nbc", [struck(0, 3), linked(1, 6), tex(3, 6, "[x]"), code(3, 6)],
         "<table>\n<tr><td><del>  a</del>$[x]$</td>"),
        ("  a\r\nbc", [struck(0, 3), linked(1, 7), tex(3, 7, "[x]"), code(3, 7)],
         "<table>\n<tr><td><del>  a</del>$[x]$</td>"),
        ("  a\nbc", [struck(0, 3), linked(1, 6), tex(3, 6, "x"), code(3, 6)],
         "|  |  |\n| --- | --- |\n| [~~a~~$x$](https://e.org) |"),  # no bracket: the formula holds the code
        # R1-01: the same with the white space at the cell's end left out, a CRLF or a space: the link that crosses
        # the deletion whole nests in it
        ("ab\nc\r\n", [struck(0, 5), linked(1, 6), tex(1, 4, "[x]"), code(1, 4)],
         "<table>\n<tr><td><del>a$[x]$</del><br></td>"),
        ("ab\nc ", [struck(0, 4), linked(1, 5), tex(1, 4, "[x]"), code(1, 4)],
         "<table>\n<tr><td><del>a$[x]$</del> </td>"),
        ("ab\nc ", [struck(0, 4), linked(1, 5), tex(1, 4, "x"), code(1, 4)],
         "|  |  |\n| --- | --- |\n| ~~a[$x$](https://e.org)~~ |"),
        # R2-01: a line break in code that only the cell written whole writes: the formula that crosses
        # the deletion whole is left out; with the white space at the cell's end left out it nests in it, holding the
        # code. Code with no line break in it stays GFM
        ("ab\nc ", [struck(0, 4), tex(1, 5, "x"), code(1, 4)],
         "<table>\n<tr><td><del>a<pre><code>b&#10;c</code></pre></del> </td>"),
        ("ab\r\nc ", [struck(0, 5), tex(1, 6, "x"), code(1, 5)],
         "<table>\n<tr><td><del>a<pre><code>b&#13;&#10;c</code></pre></del> </td>"),
        ("ab c ", [struck(0, 4), tex(1, 5, "x"), code(1, 4)], "|  |  |\n| --- | --- |\n| ~~a$x$~~ |"),
        # R3-01: both write code, only one of them with a line break in it. Whole, the two pieces of code overlap and
        # the first, cut by the formula, writes `b`; with the space left out both start at 1 and the longer, cut by
        # it, writes `b`, the line break and `c`
        (" ab\nc", [code(0, 3), code(1, 5), tex(0, 2, "a")], "<table>\n<tr><td>$a$<code>b</code><br>c</td>"),
        (" ab\r\nc", [code(0, 3), code(1, 6), tex(0, 2, "a")], "<table>\n<tr><td>$a$<code>b</code><br>c</td>"),
        (" ab c", [code(0, 3), code(1, 5), tex(0, 2, "a")], "|  |  |\n| --- | --- |\n| $a$`b c` |"),
        # and the other way: whole, the formula that crosses the deletion is left out and its code written across the
        # line break; with the space at the cell's end left out it nests in the deletion and the code before it, `b`,
        # is written
        ("ab\nc ", [struck(0, 4), tex(2, 5, "x"), code(1, 4)],
         "<table>\n<tr><td><del>a<pre><code>b&#10;c</code></pre></del> </td>"),
        ("ab\r\nc ", [struck(0, 5), tex(2, 6, "x"), code(1, 5)],
         "<table>\n<tr><td><del>a<pre><code>b&#13;&#10;c</code></pre></del> </td>"),
        ("ab c ", [struck(0, 4), tex(2, 5, "x"), code(1, 4)], "|  |  |\n| --- | --- |\n| ~~a`b`$x$~~ |"),
        # C-02: a formula over the cell's white space that only $$ holds is its text whole, its code written there;
        # HTML writes the formula, its code and its space not kept. One $ holds is a formula either way
        ("2a ", [code(0, 3), tex(0, 3, "2a")], "<table>\n<tr><td>$2a$</td>"),
        ("a  b ", [code(0, 5), tex(0, 5, "a  b")], "|  |  |\n| --- | --- |\n| $$a  b$$ |"),
    ],
)  # fmt: skip
def test_a_table_is_html_where_the_code_either_the_cell_whole_or_gfm_writes_does_not_fit_a_gfm_cell(
    text: str, marks: list[dict[str, Any]], table: str
) -> None:
    """Closing C-01: whether a table is GFM is told on the cell written whole (R8-01) and on the cell as GFM writes
    it, its white space left out: the two may write different code, and told on the cell whole alone, GFM wrote code
    with a line break in it, the line break folded (`` $a$`b c` ``, the text read back `ab c`), the white space at the
    cell's start left out or (fix unit round 1, R1-01) at its end; and (round 2, R2-01) code with a line break that
    only the cell written whole writes; and (round 3, R3-01) both writing code, only one of them with a line break in
    it, either way round. C-02: the cost as the ADR has it, the output each writes."""
    rows = [[{"text": text, "header": False, "marks": marks}, {"text": "z", "header": False}],
            [{"text": "d", "header": False}, {"text": "e", "header": False}]]  # fmt: skip
    gfm = table.startswith("|")
    rest = " z |\n| d | e |\n" if gfm else "<td>z</td></tr>\n<tr><td>d</td><td>e</td></tr>\n</table>\n"
    assert written(block("table", "", cells=rows)) == f"# T\n\n{table}{rest}"


@pytest.mark.parametrize(
    ("cell", "line"),
    [("$$a  b$$", "$$a  b$$"), ("$$a\tb$$", "$$a\tb$$"), ("$a  b$", "$a  b$"), ("$$ab$$", "$ab$")],
)
def test_a_formula_in_a_gfm_cell_whose_text_is_its_tex_as_written_is_display_math(cell: str, line: str) -> None:
    """R5-03: a formula in a GFM cell whose text is its TeX as written, white space in it that an inline formula's text
    folds (display math in a cell, as extract keeps it), is written between $$ and reads back as it was (`$a  b$` read
    back `a b`); one whose text is folded (an inline formula's), or with no such white space, between $. Out of a cell
    a formula is between $ (a paragraph's text is folded)."""
    markdown = f"| {cell} | c |\n| --- | --- |\n| d | e |\n"
    given, back = read_back(markdown)
    assert back == given
    assert written(*parsed("# T\n\n" + markdown)) == f"# T\n\n| {line} | c |\n| --- | --- |\n| d | e |\n"
    tex = [{"type": "math", "notation": "tex", "tex": "a  b", "start": 0, "end": 4}]
    assert written(block("paragraph", "a  b", marks=tex)) == "# T\n\n$a  b$\n"


@pytest.mark.parametrize(
    "cell", ["$$2  x$$", "$$a  b\\$$", "$$2x$$", "$$a\\$$", "$$a\\\\\\$$", "[$$2  x$$](https://e.org)"]
)
def test_a_formula_in_a_gfm_cell_that_dollar_alone_would_not_hold_is_display_math(cell: str) -> None:
    """R6-02: a formula in a GFM cell whose text is its TeX as written, that $ alone would not hold (a digit first, an
    odd run of backslashes last), is written between $$, which content.markdown reads to the next $$ whatever its TeX
    begins or ends with: it reads back as it was (`$$2  x$$` was its text, `2 x` read back, a link's end moved), with
    no white space to fold too. Its text folded, or out of a cell, it is its text, as R2-06 has it; in a link, with a
    bracket in it, its text too, as between $ (R5-01)."""
    markdown = f"| {cell} | c |\n| --- | --- |\n| d | e |\n"
    given, back = read_back(markdown)
    assert back == given
    assert written(*parsed("# T\n\n" + markdown)) == f"# T\n\n| {cell} | c |\n| --- | --- |\n| d | e |\n"
    rows = [[{"text": "2 x", "header": False, "marks": [tex(0, 3, "2  x")]}]]  # its text folded
    assert written(block("table", "", cells=rows)) == "# T\n\n|  |\n| --- |\n| 2 x |\n"
    assert written(block("paragraph", "2  x", marks=[tex(0, 4, "2  x")])) == "# T\n\n2  x\n"
    link = {"type": "link", "href": "https://e.org", "start": 0, "end": 9}
    rows = [[{"text": "n![a,  b)", "header": False, "marks": [link, tex(0, 9, "n![a,  b)")]}]]
    assert written(block("table", "", cells=rows)) == "# T\n\n|  |\n| --- |\n| [n\\!\\[a,  b)](https://e.org) |\n"
    # R7-03 (ADR-072 point 6): its text as written, the white space in it is folded as it is read back, and the link's
    # end moves with it
    got = parsed(written(block("table", "", cells=rows)))[-1]["attrs"]["cells"][1][0]
    assert (got["text"], got["marks"]) == (
        "n![a, b)",
        [{"type": "link", "href": "https://e.org", "start": 0, "end": 8}],
    )


@pytest.mark.parametrize(
    ("tex_", "cell"),
    [("2|x", "2\\|x"), ("2`x", "2\\`x"), ("2$x", "2\\$x"), ("2<b>x", "2\\<b\\>x"), ("2![a](b)", "2\\!\\[a\\](b)"),
     ("2\nx", "2<br>x"), ("2[x](https://e.org)", "2\\[x\\](https://e.org)")],
)  # fmt: skip
def test_a_formula_in_a_gfm_cell_that_neither_dollar_holds_is_its_text(tex_: str, cell: str) -> None:
    """R7-04: what $ and $$ both refuse (a pipe, a backtick, a $, HTML or what reads as a link or an image, a line
    break) a formula whose text is its TeX as written, that $ alone would not hold (a digit first), is not written
    between $$ either: it is its text, escaped as any (a pipe between $$ ends the cell). R8-04: a link as written
    (`](` with no `!`) too; a reader that does not know $ reads no link or image in the cell."""
    rows = [[{"text": tex_, "header": False, "marks": [tex(0, len(tex_), tex_)]}]]
    out = written(block("table", "", cells=rows))
    assert out == f"# T\n\n|  |\n| --- |\n| {cell} |\n"
    shown = MarkdownIt("commonmark").enable("table").render(out)
    assert "<td>" in shown
    assert "<a " not in shown
    assert "<img" not in shown
