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
    ],
    ids=["a fence left open", "code spans that touch", "a deletion not read as one", "TeX that a reader would link"],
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
        {"type": "code", "start": 20, "end": 23},  # crosses the deletion's end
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


def test_marks_nest_as_deep_as_max_nesting_and_deeper_ones_are_their_text() -> None:
    """R1-11: the recursion is bounded; a mark past MAX_NESTING within others is its text."""
    deep = [{"type": "sup", "start": 0, "end": 10} for _ in range(1000)]
    try:  # an unbounded recursion fails the assertion below, not the run
        shown: str = written(block("paragraph", "x" * 10, marks=deep))
    except RecursionError:
        shown = "RecursionError"
    kept = export.MAX_NESTING + 1
    assert shown == "# T\n\n" + "<sup>" * kept + "x" * 10 + "</sup>" * kept + "\n"
    cell = {"text": "x" * 10, "header": False, "colspan": 2, "marks": deep}  # a safe HTML table's cell: the same bound
    try:
        shown = written(block("table", "", cells=[[cell]]))
    except RecursionError:
        shown = "RecursionError"
    sups = "<sup>" * kept + "x" * 10 + "</sup>" * kept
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
