"""Markdown as blocks (T007 slice 11, ADR-064; docs/10 section 6): what each Markdown structure becomes, code fences
kept as written, HTML written in the Markdown kept as text, relative addresses not kept, nothing dropped, the bounds,
and the input's shape. Every result here is checked as a Canonical AST (canonical.checked). The input is fed as UTF-8,
as written (R1-F04)."""

import json
from typing import Any

import pytest

from app.content import canonical, extract
from app.content import markdown as converting
from app.content.canonical import Invalid


def given(markdown: str, title: str = "T") -> bytes:
    return json.dumps({"title": title, "markdown": markdown}, ensure_ascii=False).encode("utf-8")


def converted(markdown: str, title: str = "T") -> dict[str, Any]:
    found = converting.blocks(given(markdown, title))
    source = {"kind": "ai_generated", "url": None, "author": found["author"], "published_at": found["published_at"],
              "captured_at": "2026-12-09T09:00:00Z"}  # fmt: skip
    canonical.checked({"schema_version": "1.0", "title": found["title"], "language": found["language"],
                       "source": source, "blocks": found["blocks"]})  # fmt: skip
    return found


def every(markdown: str) -> list[tuple[str, str, dict[str, Any]]]:
    """Each block in document order: its type, text and attrs (its id, hash and locator left out)."""
    return [(b["type"], b["text"], b["attrs"]) for b in canonical.walk(converted(markdown)["blocks"])]


def tree(blocks: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    """Each block with its children, nested as in the result: its type, text and where the page had it (R1-F05)."""
    return [(b["type"], b["text"], b["origin"]["locator"], tree(b.get("children", []))) for b in blocks]


def answer(data: bytes) -> Any:
    """What the conversion gives for `data`: its result, or `refused: <code>` for an `Invalid`, a value an assertion
    compares (a mutant counts as killed only by a failed assertion). Any other exception passes through: a crash is no
    refusal, and no assertion (the parsing child's own tests see what such a crash answers)."""
    try:
        return converting.blocks(data)
    except Invalid as refusal:
        return f"refused: {refusal.code}"


def refused(data: bytes, code: str) -> None:
    assert answer(data) == f"refused: {code}"


ARTICLE = """# 向量检索入门

副标题
------

检索之前先把文本切块，
每块不超过 512 个字。\x20\x20
第二行

**粗体**、*斜体*、`code`、~~旧的~~ 与 &amp; &copy; &#x4e2d;。

[绝对](https://e.org/a "说明") [相对](/rel) [邮件](mailto:a@e.org) <https://e.org/auto> https://e.org/bare

![图](https://e.org/i.png "图题") ![相对图](i.png)

1. 一
2. 二
   - 甲
   - 乙

> 引用一段
>
> > 再引一段

***

| 列 | 值 |
|:--|--:|
| a | 1 |
| b |  |
"""


def test_each_markdown_structure_becomes_the_block_its_html_would() -> None:
    found = converted(ARTICLE)
    assert (found["title"], found["language"], found["author"], found["published_at"]) == ("T", "", None, None)
    assert found["report"] == {"removed": [], "removed_more": 0, "folded": []}
    assert every(ARTICLE) == [
        ("heading", "向量检索入门", {"level": 1}),
        ("heading", "副标题", {"level": 2}),  # setext
        ("paragraph", "检索之前先把文本切块， 每块不超过 512 个字。\n第二行", {}),  # a soft break, then a hard one
        ("paragraph", "粗体、斜体、code、旧的 与 & © 中。",
         {"marks": [{"type": "code", "start": 6, "end": 10}, {"type": "del", "start": 11, "end": 13}]}),
        ("paragraph", "绝对 相对 邮件 https://e.org/auto https://e.org/bare",
         {"marks": [{"type": "link", "start": 0, "end": 2, "href": "https://e.org/a"},
                    {"type": "link", "start": 6, "end": 8, "href": "mailto:a@e.org"},
                    {"type": "link", "start": 9, "end": 27, "href": "https://e.org/auto"}]}),
        ("image", "", {"image_state": "missing", "artifact_id": None, "alt": "图", "src": "https://e.org/i.png"}),
        ("image", "", {"image_state": "missing", "artifact_id": None, "alt": "相对图"}),
        ("list", "", {"ordered": True}),
        ("list_item", "一", {}),
        ("list_item", "二", {}),
        ("list", "", {"ordered": False}),
        ("list_item", "甲", {}),
        ("list_item", "乙", {}),
        ("quote", "", {}),
        ("paragraph", "引用一段", {}),
        ("quote", "", {}),
        ("paragraph", "再引一段", {}),
        ("divider", "", {}),
        ("table", "列\t值\na\t1\nb\t",
         {"cells": [[{"text": "列", "header": True}, {"text": "值", "header": True}],
                    [{"text": "a", "header": False}, {"text": "1", "header": False}],
                    [{"text": "b", "header": False}, {"text": "", "header": False}]]}),
    ]  # fmt: skip


def test_text_is_kept_as_written_no_typography_no_bare_address_linked() -> None:
    written = '"引号" -- (c) ... https://e.org/x'
    assert every(written) == [("paragraph", written, {})]


def test_nesting_is_kept_as_written_each_block_where_the_article_had_it() -> None:
    """R1-F05: a quote in a quote, beside a quote of its own; a list in an item: nested as written, not side by side.
    Each block's origin is where the page's one <article> had it (ADR-064 point 3)."""
    a = "html > body > article"
    assert tree(converted("> 外\n>\n> > 内\n\n> 并列\n\n1. 一\n   - 甲\n2. 二\n")["blocks"]) == [
        ("quote", "", f"{a} > blockquote:nth-of-type(1)", [
            ("paragraph", "外", f"{a} > blockquote:nth-of-type(1) > p", []),
            ("quote", "", f"{a} > blockquote:nth-of-type(1) > blockquote", [
                ("paragraph", "内", f"{a} > blockquote:nth-of-type(1) > blockquote > p", []),
            ]),
        ]),
        ("quote", "", f"{a} > blockquote:nth-of-type(2)", [
            ("paragraph", "并列", f"{a} > blockquote:nth-of-type(2) > p", []),
        ]),
        ("list", "", f"{a} > ol", [
            ("list_item", "一", f"{a} > ol > li:nth-of-type(1)", [
                ("list", "", f"{a} > ol > li:nth-of-type(1) > ul", [
                    ("list_item", "甲", f"{a} > ol > li:nth-of-type(1) > ul > li", []),
                ]),
            ]),
            ("list_item", "二", f"{a} > ol > li:nth-of-type(2)", []),
        ]),
    ]  # fmt: skip


def test_text_not_in_ascii_is_read_as_utf_8() -> None:
    """R1-F04: the input as UTF-8, not escaped to ASCII: a title and text outside the BMP, a mark's offsets after it."""
    data = '{"title": " 𝄞 标题 ", "markdown": "𝄞 `代码` 😀 [链](https://e.org/)"}'.encode()
    found = answer(data)
    assert isinstance(found, dict), found
    assert found["title"] == "𝄞 标题"
    assert [(b["type"], b["text"], b["attrs"]) for b in found["blocks"]] == [
        ("paragraph", "𝄞 代码 😀 链",
         {"marks": [{"type": "code", "start": 2, "end": 4},
                    {"type": "link", "href": "https://e.org/", "start": 7, "end": 8}]}),
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("markdown", "expected"),
    [
        ("正文[^1]。\n\n[^1]: 只支持本地。",
         [("paragraph", "正文[^1]。", {}), ("paragraph", "[^1]: 只支持本地。", {})]),
        ("正文[^1]。\n\n[^1]: 只 支持 本地。",
         [("paragraph", "正文[^1]。", {}), ("paragraph", "[^1]: 只 支持 本地。", {})]),
        ("- [^n]: 列表里的脚注", [("list", "", {"ordered": False}), ("list_item", "[^n]: 列表里的脚注", {})]),
        (
            "看[这里][a]与[^1]。\n\n[a]: https://e.org/x\n[^1]: 注一\n\n[b]: https://e.org/y\n\n[b]",
            [
                ("paragraph", "看这里与[^1]。",
                 {"marks": [{"type": "link", "href": "https://e.org/x", "start": 1, "end": 3}]}),
                ("paragraph", "[^1]: 注一", {}),
                ("paragraph", "b", {"marks": [{"type": "link", "href": "https://e.org/y", "start": 0, "end": 1}]}),
            ],
        ),
        ("[^注] 开头的标题\n---", [("heading", "[^注] 开头的标题", {"level": 2})]),
    ],
    ids=["no spaces", "spaces", "in a list item", "beside link references", "no definition"],
)  # fmt: skip
def test_a_footnote_s_definition_is_its_text_a_link_reference_still_a_link(
    markdown: str, expected: list[tuple[str, str, dict[str, Any]]]
) -> None:
    """R1-F01: `[^label]: text` (a footnote, not CommonMark; ADR-064's cost) is a paragraph of text, not the link
    reference CommonMark reads it as (its text the relative address of the links to it, so dropped). A link reference is
    still read, before a footnote's definition and on its own; a line starting with [^ that defines nothing is read as
    before."""
    assert every(markdown) == expected


@pytest.mark.parametrize(
    ("markdown", "raw", "language"),
    [
        ('```python extra\ndef f():\t\n    return "<b>"  \n```\n', 'def f():\t\n    return "<b>"', "python"),
        ("~~~\n\n<script>x</script>\n\n  y\n\n\n~~~", "<script>x</script>\n\n  y", None),
        ("````c++\n```\nnot closed\n````", "```\nnot closed", "c++"),
        ("    indented = 1\n      kept\n", "indented = 1\n  kept", None),
        ("```js\nunclosed", "unclosed", "js"),
        ("```{.line-numbers}\n  f()\n```\n", "  f()", None),
        ("```{.python,linenos=true}\n  f()\n```\n", "  f()", None),
    ],
    ids=[
        "info string",
        "tildes and HTML",
        "a fence in a fence",
        "indented",
        "closed by the end",
        "an info string no language reads",
        "one with a decoration word",
    ],
)
def test_code_is_kept_as_written_but_for_blank_lines_before_and_space_after(
    markdown: str, raw: str, language: str | None
) -> None:
    """As any page's code (ADR-068): the line end a fence closes on, and blank lines it opens on, are no code's."""
    (block,) = every(markdown)
    assert block == ("code", raw, {"raw_code": raw} | ({"language": language} if language else {}))


@pytest.mark.parametrize(
    ("markdown", "text"),
    [
        ("<script>alert(1)</script>", "<script>alert(1)</script>"),
        ('<div onclick="x">\nhi\n</div>', '<div onclick="x"> hi </div>'),
        (
            '文字 <span style="display:none">内联</span> <!-- 注释 -->',
            '文字 <span style="display:none">内联</span> <!-- 注释 -->',
        ),
        ("<img src=https://e.org/t.png width=1>", "<img src=https://e.org/t.png width=1>"),
        ("前 <!-- ![示意图](https://e.org/p.png) --> 后", "前 <!-- ![示意图](https://e.org/p.png) --> 后"),
        ('<span title="![x](https://e.org/p.png)">字</span>', '<span title="![x](https://e.org/p.png)">字</span>'),
        ('a &amp; <a title="&amp;">b</a>', 'a & <a title="&amp;">b</a>'),
    ],
    ids=[
        "a script",
        "an HTML block",
        "inline HTML and a comment",
        "an image tag",
        "an image in a comment",
        "an image in an attribute",
        "an entity in a tag",
    ],
)
def test_html_written_in_markdown_is_its_text(markdown: str, text: str) -> None:
    """A tag or comment is text as written, whole: no Markdown in it is read (R1-F02), no entity in it decoded."""
    found = converted(markdown)
    assert every(markdown) == [("paragraph", text, {})]
    assert found["report"]["removed"] == []


def test_an_html_block_is_text_to_where_commonmark_ends_it() -> None:
    """R1-F02: a comment over a blank line is one block of text, no image or emphasis made of what it holds; a div's
    block ends at its blank line (CommonMark), so what follows is Markdown."""
    written = "<!--\n![示意图](https://e.org/p.png)\n\n**更多**\n-->\n\n<div>\n\n**粗** 字\n\n</div>"
    assert every(written) == [
        ("paragraph", "<!-- ![示意图](https://e.org/p.png) **更多** -->", {}),
        ("paragraph", "<div>", {}),
        ("paragraph", "粗 字", {}),
        ("paragraph", "</div>", {}),
    ]


@pytest.mark.parametrize(
    ("title", "markdown", "expected"),
    [
        ('a <b>b</b> &amp; "c"', "# H", 'a <b>b</b> &amp; "c"'),
        ("  标题\n一 ", "# H", "标题 一"),
        ("", "text\n\n## 第一个标题\n\n# 第二个", "第一个标题"),
    ],
    ids=["as given", "collapsed", "none, its first heading"],
)
def test_the_title_is_the_one_given_then_the_first_heading(title: str, markdown: str, expected: str) -> None:
    assert converted(markdown, title)["title"] == expected


def test_with_no_title_and_no_heading_the_title_is_left_empty() -> None:
    """A Canonical AST's title is never empty: the job that writes the version gives it the resource's (ADR-064)."""
    assert converting.blocks(given("no heading", ""))["title"] == ""


AI_ARTICLE = """## 为什么要切块

模型一次读的字数有限，**长文**要先切开。切块的大小影响召回：

- 太小，上下文断了；
- 太大，混进无关的句子。

> 经验值：每块 300 到 500 字，相邻两块重叠 50 字。

### 代码

```python
chunks = split(text, size=400, overlap=50)
```

| 方法 | 召回率 |
|---|---|
| 固定长度 | 0.71 |
| 按段落 | 0.78 |

最后，[原文](https://e.org/paper) 里有完整的实验。关注作者看更多。
"""
AI_GOLDEN = ["为什么要切块", "模型一次读的字数有限，长文要先切开。切块的大小影响召回：", "太小，上下文断了；",
             "太大，混进无关的句子。", "经验值：每块 300 到 500 字，相邻两块重叠 50 字。", "代码",
             "chunks = split(text, size=400, overlap=50)", "方法\t召回率\n固定长度\t0.71\n按段落\t0.78",
             "最后，原文 里有完整的实验。关注作者看更多。"]  # fmt: skip


def test_an_ai_written_article_keeps_all_its_text() -> None:
    """docs/10 section 5's retention (golden characters kept / golden characters): all of it, each block whole."""
    texts = [block[1] for block in every(AI_ARTICLE)]
    assert sum(len(g) for g in AI_GOLDEN if g in texts) / sum(len(g) for g in AI_GOLDEN) == 1.0
    assert [text for text in texts if text] == AI_GOLDEN


def math(start: int, end: int, tex: str) -> dict[str, Any]:
    """An inline formula's mark: its TeX as written (the block's text has it with its spaces folded)."""
    return {"type": "math", "start": start, "end": end, "notation": "tex", "tex": tex}


@pytest.mark.parametrize(
    ("markdown", "expected"),
    [
        ("公式 $a*b*c$ 和 $\\{1,2\\}$",
         [("paragraph", "公式 a*b*c 和 \\{1,2\\}", {"marks": [math(3, 8, "a*b*c"), math(11, 18, "\\{1,2\\}")]})]),
        ("行内 $$x_1 * y_1 \\\\ z$$ 也是",
         [("paragraph", "行内", {}), ("math", "x_1 * y_1 \\\\ z", {"notation": "tex"}), ("paragraph", "也是", {})]),
        ("其中：\n$$\n\\begin{aligned}\na &= b \\\\\n- c &= d\n\\end{aligned}\n$$\n后文 *强调*",
         [("paragraph", "其中：", {}),
          ("math", "\\begin{aligned}\na &= b \\\\\n- c &= d\n\\end{aligned}", {"notation": "tex"}),
          ("paragraph", "后文 强调", {})]),
        ("> $$\n> a*b \\\\\n> $$", [("quote", "", {}), ("math", "a*b \\\\", {"notation": "tex"})]),
        ("[看 $x*y$ 这里](https://e.org/a)",
         [("paragraph", "看 x*y 这里",
           {"marks": [{"type": "link", "href": "https://e.org/a", "start": 0, "end": 8}, math(2, 5, "x*y")]})]),
        ("# 标题 $x$\n\n- 项 $y$",
         [("heading", "标题 x", {"level": 1, "marks": [math(3, 4, "x")]}), ("list", "", {"ordered": False}),
          ("list_item", "项 y", {"marks": [math(2, 3, "y")]})]),
        ("| $a$ | b |\n|---|---|\n| $c  d$ | e |",
         [("table", "a\tb\nc d\te",
           {"cells": [[{"text": "a", "header": True, "marks": [math(0, 1, "a")]}, {"text": "b", "header": True}],
                      [{"text": "c d", "header": False, "marks": [math(0, 3, "c  d")]},
                       {"text": "e", "header": False}]]})]),
        ("公式$x$表示", [("paragraph", "公式x表示", {"marks": [math(2, 3, "x")]})]),
        ("$\\verb!a  b!$ 与 $$x  +  y$$ 后",
         [("paragraph", "\\verb!a b! 与", {"marks": [math(0, 10, "\\verb!a  b!")]}),
          ("math", "x  +  y", {"notation": "tex"}), ("paragraph", "后", {})]),
        ("价格 $5 与 $10，*强调*", [("paragraph", "价格 $5 与 $10，强调", {})]),
        ("价格 $5 与 $10，见 [说明](https://e.org/)，再看 $x$。",
         [("paragraph", "价格 $5 与 $10，见 说明，再看 x。",
           {"marks": [{"type": "link", "href": "https://e.org/", "start": 14, "end": 16}, math(20, 21, "x")]})]),
        ("价格 $5 与 $10，公式是$a*b*c$",
         [("paragraph", "价格 $5 与 $10，公式是a*b*c", {"marks": [math(15, 20, "a*b*c")]})]),
        ("$a $b$", [("paragraph", "$a b", {"marks": [math(3, 4, "b")]})]),
        ("$$ $$ 后是 [说明](https://e.org/) 和 $$a*b*c$$",
         [("paragraph", "$$ $$ 后是 说明 和",
           {"marks": [{"type": "link", "href": "https://e.org/", "start": 9, "end": 11}]}),
          ("math", "a*b*c", {"notation": "tex"})]),
        ("$2x$，见[说明](https://e.org/)和$a*b*c$",
         [("paragraph", "$2x$，见说明和a*b*c",
           {"marks": [{"type": "link", "href": "https://e.org/", "start": 6, "end": 8}, math(9, 14, "a*b*c")]})]),
        ("$x$th 与 $y$", [("paragraph", "$x$th 与 y", {"marks": [math(8, 9, "y")]})]),
        ("从 $5*到*$6", [("paragraph", "从 $5到$6", {})]),
        ("$x$5 与 $2x$", [("paragraph", "$x$5 与 $2x$", {})]),
        ("$ a*b*c$ 不是", [("paragraph", "$ abc$ 不是", {})]),
        ("$a *b* $ 后", [("paragraph", "$a b $ 后", {})]),
        ("\\$a*b*c$ 不是公式", [("paragraph", "$abc$ 不是公式", {})]),
        ("$a\\$*b*$ 价", [("paragraph", "a\\$*b* 价", {"marks": [math(0, 6, "a\\$*b*")]})]),
        ("$a\\\\$ 后", [("paragraph", "a\\\\ 后", {"marks": [math(0, 3, "a\\\\")]})]),
        ("$$ $$ 空", [("paragraph", "$$ $$ 空", {})]),
        ("$a</script>b$ 与 $c<!--d$ 与 $e</SCRIPT f$ 与 $a<b$",
         [("paragraph", "$a</script>b$ 与 $c<!--d$ 与 $e</SCRIPT f$ 与 a<b", {"marks": [math(43, 46, "a<b")]})]),
        ("路径 $HOME。<!-- 标价为 US$，![示意图](https://e.org/p.png) --> 后",
         [("paragraph", "路径 $HOME。<!-- 标价为 US$，![示意图](https://e.org/p.png) --> 后", {})]),
        ("$$a <!-- b $$ ![图](https://e.org/p.png) --> 与 $x$",
         [("paragraph", "$$a <!-- b $$ ![图](https://e.org/p.png) --> 与 x", {"marks": [math(46, 47, "x")]})]),
        ("$a <b <!-- c$ ![图](https://e.org/p.png) --> 后",
         [("paragraph", "$a <b <!-- c$ ![图](https://e.org/p.png) --> 后", {})]),
        ("$<!-- 注 --> *强调*$ 后", [("paragraph", "$<!-- 注 --> *强调*$ 后", {})]),
        ('路径 $HOME。<span title="US$，![图](https://e.org/p.png)">正文</span>',
         [("paragraph", '路径 $HOME。<span title="US$，![图](https://e.org/p.png)">正文</span>', {})]),
        ('路径 $$HOME。<span title="US$$，![图](https://e.org/p.png)">正文</span> 与 $x$',
         [("paragraph", '路径 $$HOME。<span title="US$$，![图](https://e.org/p.png)">正文</span> 与 x',
           {"marks": [math(67, 68, "x")]})]),
        ("$x <b>$ 后", [("paragraph", "x <b> 后", {"marks": [math(0, 5, "x <b>")]})]),
        ('路径 $HOME。<b>标题</b><span title="US$，![图](https://e.org/p.png)">后',
         [("paragraph", '路径 $HOME。<b>标题</b><span title="US$，![图](https://e.org/p.png)">后', {})]),
        ("$$\n- a\n\n$$",
         [("paragraph", "$$", {}), ("list", "", {"ordered": False}), ("list_item", "a", {}), ("paragraph", "$$", {})]),
    ],
    ids=["inline", "inline between $$: display math", "display math", "display math in a quote", "in a link text",
         "in a heading and a list item", "in a table's cells", "between words", "TeX's spaces as written",
         "dollars before digits",
         "a closing dollar not valid is not looked past", "a dollar before a digit opens nothing",
         "the first dollar after the opening one decides", "a formula not read: its closing dollars open nothing",
         "a digit-led formula not read, then a link", "a letter after the closing dollar",
         "a closing dollar before a digit",
         "a digit after the closing dollar or the opening one", "a space after the opening dollar",
         "a space before the closing dollar", "an escaped dollar", "a dollar escaped inside",
         "a closing dollar after an escaped backslash", "blank TeX", "what would end the script",
         "a comment begun in what is no formula, ended past its closing dollar",
         "the same between double dollars",
         "a tag not ended before the comment", "a comment ended within what is no formula",
         "a tag begun in a formula, ended past its closing dollar", "the tag between double dollars",
         "a tag ended at the closing dollar: TeX",
         "a whole tag in the TeX, then one ended past its closing dollar",
         "a blank line: no display math"],
)  # fmt: skip
def test_math_between_dollars_is_a_formula_its_tex_as_written(
    markdown: str, expected: list[tuple[str, str, Any]]
) -> None:
    """ADR-064 point 1 (R2-F01, R3-F01, R3-F02): TeX between dollars is a formula (a math mark, display math a math
    block) whose TeX is as written: not read as Markdown (no emphasis, no escapes), its spaces not folded; display
    math ends the paragraph before it and starts no list or quote; dollars that make no formula are text, and a
    closing dollar that is not valid ends the search for one. A comment begun in what is no formula and ended past
    its closing dollar is a comment whole, as text: the image written in it is no image (R6-F01); one ended within it
    leaves the rest of it text as written, its stars no emphasis. A tag begun in what would be a formula and ended
    past its closing dollar makes none: the tag is whole, as text, the image in its attribute no image (R7-F01); a tag
    ended within the TeX, at its closing dollar too, is TeX."""
    assert every(markdown) == expected


def test_each_formula_is_a_tex_script_in_a_span_of_its_own() -> None:
    """A formula is written as the TeX script extract makes math of (ADR-057), its TeX as written, display math with
    mode=display; each in a <span> of its own: extract puts a <math> in a script's place at a cost of the siblings
    before it, so a paragraph of many formulas would cost their square (R3-F03)."""
    assert converting.page("T", "$a  b$ 与 $$c$$") == (
        '<html><head><title>T</title></head><body><article><p><span><script type="math/tex">a  b</script></span> 与 '
        '<span><script type="math/tex; mode=display">c</script></span></p>\n</article></body></html>'
    )


def test_a_pipe_escaped_in_a_table_s_cell_is_a_pipe_in_code_and_formulas_too() -> None:
    """GFM: a table's rows are split into cells before what is in them is read, and `\\|` in a cell is a pipe, in code
    and formulas too (ADR-064's cost, R4-F02: a norm in a cell is written `\\Vert`). Out of a table, TeX as written."""
    (table,) = converted("| $\\|v\\|$ | `a\\|b` |\n|---|---|\n| x | y |")["blocks"]
    assert table["attrs"]["cells"][0] == [
        {"text": "|v|", "header": True, "marks": [math(0, 3, "|v|")]},
        {"text": "a|b", "header": True, "marks": [{"type": "code", "start": 0, "end": 3}]},
    ]
    assert every("$\\|v\\|$") == [("paragraph", "\\|v\\|", {"marks": [math(0, 5, "\\|v\\|")]})]


def test_a_table_row_keeps_the_cells_past_its_header_s() -> None:
    """R2-F04: GFM drops a row's cells past the header's; their text is kept, each a cell after the row's others."""
    for markdown, rows in [
        (
            "字段|值\n---|---\n温度|20|单位是华氏度\n湿度|30",
            [["字段", "值"], ["温度", "20", "单位是华氏度"], ["湿度", "30"]],
        ),
        ("| a | b |\n|---|---|\n| 1 | 2 | *三* | 4 |", [["a", "b"], ["1", "2", "三", "4"]]),
    ]:
        (table,) = converted(markdown)["blocks"]
        assert [[cell["text"] for cell in row] for row in table["attrs"]["cells"]] == rows
    # a table still ends the paragraph before it, as GFM has it
    assert [(b[0], b[1]) for b in every("前文\n字段|值\n---|---\n温度|20|华氏")] == [
        ("paragraph", "前文"),
        ("table", "字段\t值\n温度\t20\t华氏"),
    ]


@pytest.mark.parametrize(
    ("markdown", "blocks"),
    [
        ('~~~md title="A|B"\n---|---\na*b*c|d\n~~~\n后文',
         [("code", "---|---\na*b*c|d", {"raw_code": "---|---\na*b*c|d", "language": "md"}),
          ("paragraph", "后文", {})]),
        ("<!-- A|B\n---|---\n[示例](https://e.org/) | **文字**\n-->",
         [("paragraph", "<!-- A|B ---|--- [示例](https://e.org/) | **文字** -->", {})]),
        ("$$|x|\n-|-\na*b*c|$$", [("math", "|x|\n-|-\na*b*c|", {"notation": "tex"})]),
        ("# A|B\n-|-", [("heading", "A|B", {"level": 1}), ("paragraph", "-|-", {})]),
        ("> A|B\n-|-", [("quote", "", {}), ("paragraph", "A|B -|-", {})]),
        ("- A|B\n-|-", [("list", "", {"ordered": False}), ("list_item", "A|B -|-", {})]),
    ],
    ids=["a code fence", "an HTML comment", "display math", "a heading", "a quote", "a list"],
)  # fmt: skip
def test_a_line_that_starts_another_block_is_no_table_s_header(
    markdown: str, blocks: list[tuple[str, str, dict[str, Any]]]
) -> None:
    """R5-F01: GFM reads a table's header from a paragraph's line. A line that starts another block (a code fence, an
    HTML block, display math, a heading, a quote, a list) is that block's, and a delimiter row after it is no table's:
    a fence's lines stay its code as written, a comment stays text (no link in it), a formula's TeX stays as written."""
    assert every(markdown) == blocks


@pytest.mark.parametrize(
    ("markdown", "texts", "held"),
    [
        ("a|b|c\n-|-|-\n|\n\n前|后\n-|-\n1|2|3|4", ["a\tb\tc\n\t\t", "前\t后\n1\t2\t3\t4"], 10),
        ("前|后\n-|-\n1|2|3|4\n\na|b|c|d|e|f\n-|-|-|-|-|-", ["前\t后\n1\t2\t3\t4", "a\tb\tc\td\te\tf"], 12),
    ],
    ids=["the last cell one past its row's header's", "the last cell a header's, its table of no rows"],
)
def test_tables_with_more_cells_in_all_than_an_answer_holds_are_refused_as_they_are_parsed(
    monkeypatch: pytest.MonkeyPatch, markdown: str, texts: list[str], held: int
) -> None:
    """R5-F02: the table rule fills a short row with empty cells (up to 65536 a table), so a short document can be
    made of more tokens than the child's memory holds before any of its HTML is counted. The cells of all the
    document's tables, those filled in and those past the header's too, are counted as each table is parsed; past
    CELLS_MAX, as many as an answer holds (a cell of a table of data is at least CELL_SKELETON bytes of it outside its
    strings), the document is refused while it is parsed. Here twelve cells in two tables, the one past the bound
    either one past its row's header's (counted before the row's are added; 3 + 3 filled in before, 2 + 2 + 2 past the
    header's) or one of a header (counted once its table is made: a table of no rows has no row to count it at).
    R8-F02: the block step run alone into a list of the test's own holds what was made when it refused: a row's cells
    past its header's are refused before they are added (10 held, the row's 2 not among them); a table's own, once
    the table rule has made them (12)."""
    from app.content import child

    def parsed() -> Any:
        try:
            tokens = converting.PARSER.parse(markdown, {})
        except Invalid as refusal:
            return f"refused: {refusal.code}"
        return sum(token.type in ("th_open", "td_open") for token in tokens)

    def outcome() -> Any:
        found = answer(given(markdown))
        return found if isinstance(found, str) else [block["text"] for block in found["blocks"]]

    def made_when_refused() -> Any:
        tokens: list[Any] = []
        try:
            converting.PARSER.block.parse(markdown, converting.PARSER, {}, tokens)
        except Invalid:
            return sum(token.type in ("th_open", "td_open") for token in tokens)
        return "all made"

    bound = converting.CELLS_MAX
    monkeypatch.setattr(converting, "CELLS_MAX", 12)
    at_the_bound = [parsed(), outcome()]
    monkeypatch.setattr(converting, "CELLS_MAX", 11)
    assert [bound, at_the_bound, parsed(), made_when_refused(), outcome()] == [
        child.SKELETON_MAX // extract.CELL_SKELETON,
        [12, texts],
        "refused: AST_LIMIT_EXCEEDED",
        held,
        "refused: AST_LIMIT_EXCEEDED",
    ]


def tokens_in(tokens: list[Any]) -> int:
    """Every token, each one's children too, and theirs (an image's description is its children)."""
    return sum(1 + tokens_in(token.children or []) for token in tokens)


TOKENS = """# 标题

段落有 *强调*、[链接](https://例子.测试/) 与 ![图 *一* 里面 ![二](b.png)](a.png)

- 项
-
- 再一项

> 引用
> > 引用里的引用

a|b
-|-
1|2

最后一段"""


@pytest.mark.parametrize(
    ("markdown", "count", "kinds"),
    [
        (TOKENS, 82, ["heading", "paragraph", "image", "list", "quote", "table", "paragraph"]),
        ("*a* " * 10 + "![图](x)", 45, ["paragraph", "image"]),
        ("|a|\n|-|\n|x|x", 22, ["table"]),
    ],
    ids=["blocks, inline content and descriptions", "an image after text", "a row's cell past its header's"],
)
def test_the_tokens_the_parser_makes_are_counted_up_to_their_bound(
    monkeypatch: pytest.MonkeyPatch, markdown: str, count: int, kinds: list[str]
) -> None:
    """The parser makes a Python object of some 300 bytes for each token, so a document of many (nested empty quotes,
    empty list items) can be past the child's memory before any HTML is counted. The tokens of the whole document,
    its blocks', its inline content's, an image's description's (one in another's too) and the last one made, are
    counted once each: up to TOKENS_MAX the document is converted, one more and it is refused. The tokens made
    (env["made"]) are the parsed document's, each one's children too; for an image after text, trying its description
    counts none again (R6-F03); a row's cell past its header's is three, counted before it is added (R7-F02)."""
    bound = converting.TOKENS_MAX
    monkeypatch.setattr(converting, "TOKENS_MAX", 10**9)
    env: dict[str, Any] = {}
    parsed = tokens_in(converting.PARSER.parse(markdown, env))

    def outcome() -> Any:
        found = answer(given(markdown))
        return found if isinstance(found, str) else [block["type"] for block in found["blocks"]]

    monkeypatch.setattr(converting, "TOKENS_MAX", env["made"])
    at_the_bound = outcome()
    monkeypatch.setattr(converting, "TOKENS_MAX", env["made"] - 1)
    assert [bound, parsed, env["made"], at_the_bound, outcome()] == [
        1_000_000,
        count,
        count,
        kinds,
        "refused: AST_LIMIT_EXCEEDED",
    ]


@pytest.mark.parametrize(
    ("step", "markdown"),
    [
        ("blocks", "#\n" * 1000),
        ("blocks", "-\n" * 1000),
        ("blocks", (">" * 98 + "\n\n") * 100),
        ("blocks", "|a|\n|-|\n" + "x\n" * 1000),
        ("blocks", "|a|\n|-|\n" + "|x" * 1000 + "\n"),
        ("inline", "*a* " * 1000),
        ("inline", "*a* " * 10 + "![" + "*a* " * 5 + "](x)"),
    ],
    ids=["empty headings", "empty list items", "quotes in quotes", "a long table", "a row of many cells",
         "single-letter emphasis", "an image after text"],
)  # fmt: skip
def test_the_tokens_are_counted_as_they_are_made(monkeypatch: pytest.MonkeyPatch, step: str, markdown: str) -> None:
    """A document of more tokens than TOKENS_MAX is refused before one past it is made, not once all are (by then the
    child's memory would be gone): the document's own blocks are counted as each is made, an empty list item's too, a
    quote's, a table's, whose rows the table rule makes before it returns (R6-F02: a column of 1000 rows), and a row's
    cells past the header's, before they are added (a row of 1000); inline content's as each is made, an image's
    description's with the text's before it (some 40 tokens, then 20 in the description: neither alone is past 50,
    and the image is the last of it). The parser's block or inline step is run alone into a list of the test's own,
    which holds what was made when it refused (the description's are parsed into a list of their own)."""
    monkeypatch.setattr(converting, "TOKENS_MAX", 50)
    tokens: list[Any] = []

    def made() -> str:
        try:
            if step == "blocks":
                converting.PARSER.block.parse(markdown, converting.PARSER, {}, tokens)
            else:
                converting.PARSER.inline.parse(markdown, converting.PARSER, {"made": 0}, tokens)
        except Invalid as refusal:
            return refusal.code
        return "all made"

    assert (made(), len(tokens) <= 50) == ("AST_LIMIT_EXCEEDED", True)


@pytest.mark.parametrize(
    ("markdown", "alt"),
    [("![`id` 不可为空](ref.png)", "id 不可为空"), ("![<!-- 唯一信息 -->](ref.png)", "<!-- 唯一信息 -->"),
     ("![<b>粗</b>字](ref.png)", "<b>粗</b>字"), ("![图 $x*y$ 与 `c`](ref.png)", "图 $x*y$ 与 c"),
     ("![图 $\\verb!a  b!$](ref.png)", "图 $\\verb!a b!$")],
    ids=["inline code", "a comment", "a tag", "a formula, as written", "a formula's spaces folded as all the text's"],
)  # fmt: skip
def test_an_image_s_alternative_text_keeps_code_and_html_as_text(markdown: str, alt: str) -> None:
    """ADR-064 points 1 and 2: a relative image is no address, its alternative text kept, HTML in it as text and a
    formula in it as written, dollars too (R3-F02); its whitespace folded as any alternative text's is (ADR-056, R4-F03:
    an image holds no formula's mark)."""
    assert every(markdown) == [("image", "", {"image_state": "missing", "artifact_id": None, "alt": alt})]


def test_u_0000_is_replaced_as_commonmark_says() -> None:
    assert every("a\x00b") == [("paragraph", "a�b", {})]


def test_markdown_nested_where_the_parser_would_skip_it_is_refused_not_cut_short() -> None:
    deep = ">" * converting.NESTING + " deep"
    assert "deep" not in converting.PARSER.render(deep)  # what the parser does at its bound: the text is gone
    refused(given(deep), "AST_LIMIT_EXCEEDED")
    refused(given("".join("  " * n + "- x\n" for n in range(converting.NESTING // 2))), "AST_LIMIT_EXCEEDED")


def test_markdown_nested_within_the_ast_s_depth_is_kept_and_past_it_refused() -> None:
    at = ">" * canonical.MAX_DEPTH + " deep"  # the innermost paragraph a level below its quote
    assert [block[1] for block in every(at) if block[1]] == ["deep"]
    refused(given(">" + at), "AST_LIMIT_EXCEEDED")


def test_inline_markup_nested_past_the_parser_s_bound_is_kept_as_text() -> None:
    """Every character but the innermost link's own syntax kept, in order, the link a mark (R2-F05)."""
    nested = "[" * (converting.NESTING + 20) + "x](https://e.org/a)" + "]" * (converting.NESTING + 20)
    left = converting.NESTING + 19
    link = {"type": "link", "href": "https://e.org/a", "start": left, "end": left + 1}
    assert every(nested) == [("paragraph", "[" * left + "x" + "]" * (left + 1), {"marks": [link]})]


@pytest.mark.parametrize(
    "markdown",
    ["x\n\n" * (canonical.MAX_BLOCKS + 1), "x" * (extract.TEXT_MAX + 1)],
    ids=["blocks", "text"],
)
def test_markdown_past_the_ast_s_bounds_is_refused(markdown: str) -> None:
    refused(given(markdown), "AST_LIMIT_EXCEEDED")


@pytest.mark.parametrize(
    ("markdown", "texts"),
    [
        ("[a][r] [b][r]\n\n[r]: https://e.org/" + "x" * 100, ["a b"]),
        ("```\n<a&b> " + "x" * 100 + "\n```", ["<a&b> " + "x" * 100]),  # no line end after code (ADR-068)
        ("    <a&b> " + "x" * 100, ["<a&b> " + "x" * 100]),
        ("<div>\n" + "x" * 100 + "\n</div>", ["<div> " + "x" * 100 + " </div>"]),
        ("中文𝄞" * 40, ["中文𝄞" * 40]),
        ("a" * 100 + "\n\n" + "b" * 100, ["a" * 100, "b" * 100]),
    ],
    ids=[
        "inline tokens: a reference link",
        "a code fence",
        "an indented code block",
        "an HTML block",
        "characters, not bytes: text outside the BMP",
        "the whole document: two paragraphs, each within the bound",
    ],
)
def test_markdown_whose_html_is_past_a_page_s_bound_is_refused(
    monkeypatch: pytest.MonkeyPatch, markdown: str, texts: list[str]
) -> None:
    """ADR-064 point 4 (R4-F04): the HTML is bounded as a fetched page is (fetch.MAX_BODY, in characters), counted as
    each token is rendered, inline or block, its own renderer's or markdown-it's: a reference link writes its address
    each time it is used. At the bound the Markdown is converted; one character past it, refused. Characters, not
    UTF-8 bytes, and the whole document's, not each paragraph's (R5-F03)."""
    from app import fetch

    bound = converting.PAGE_MAX
    html = converting.PARSER.render(markdown)

    def outcome() -> Any:
        found = answer(given(markdown))
        return found if isinstance(found, str) else [block["text"] for block in found["blocks"]]

    monkeypatch.setattr(converting, "PAGE_MAX", len(html))
    at_the_bound = outcome()
    monkeypatch.setattr(converting, "PAGE_MAX", len(html) - 1)
    assert [bound, at_the_bound, outcome()] == [fetch.MAX_BODY, texts, "refused: AST_LIMIT_EXCEEDED"]


@pytest.mark.parametrize(
    "data",
    [
        b"\xff{}",
        b'{"title": "T", "markdown": "\xff"}',
        json.dumps({"title": "T", "markdown": "x"}).encode("utf-16"),
        b'{"title": "T", "markdown": "x"',
        b"[]",
        b'"x"',
        b"null",
        b'{"title": "T"}',
        b'{"markdown": "x"}',
        b'{"title": "T", "markdown": "x", "url": "https://e.org/"}',
        b'{"title": null, "markdown": "x"}',
        b'{"title": "T", "markdown": ["x"]}',
        b'{"title": "T", "markdown": "a\\ud800b"}',
        b'{"title": "\\udfff", "markdown": "x"}',
        b'{"title": "T", "markdown": NaN, "markdown": "x"}',
        b'{"title": "\\ud800", "title": "T", "markdown": "x"}',
        b'{"title": "T", "markdown": "x", "markdown": "x"}',
        b'{"title": "T", "markdown": ' + b"[" * 100_000 + b"]" * 100_000 + b"}",
    ],
    ids=[
        "not UTF-8",
        "not UTF-8 in a string",
        "UTF-16",
        "not JSON",
        "a list",
        "a string",
        "null",
        "no Markdown",
        "no title",
        "another field",
        "a title not a string",
        "Markdown not a string",
        "a lone surrogate",
        "a lone surrogate in the title",
        "a field twice hiding NaN",
        "a field twice hiding a lone surrogate",
        "a field twice the same",
        "nested past Python's bound",
    ],
)
def test_input_not_of_its_shape_is_a_fixed_code(data: bytes) -> None:
    refused(data, "MARKDOWN_INPUT")
