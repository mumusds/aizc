"""Markdown as blocks (T007 slice 11, ADR-064; docs/10 section 6): what each Markdown structure becomes, code fences
kept as written, HTML written in the Markdown kept as text, relative addresses not kept, nothing dropped, the bounds,
and the input's shape. Every result here is checked as a Canonical AST (canonical.checked)."""

import json
from typing import Any

import pytest

from app import markdowning
from app.content import canonical, extract
from app.content import markdown as converting
from app.content.canonical import Invalid


def given(markdown: str, title: str = "T") -> bytes:
    return json.dumps({"title": title, "markdown": markdown}).encode("utf-8")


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


def refused(data: bytes, code: str) -> None:
    with pytest.raises(Invalid) as caught:
        converting.blocks(data)
    assert caught.value.code == code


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


@pytest.mark.parametrize(
    ("markdown", "raw", "language"),
    [
        ('```python extra\ndef f():\t\n    return "<b>"  \n```\n', 'def f():\t\n    return "<b>"', "python"),
        ("~~~\n\n<script>x</script>\n\n  y\n\n\n~~~", "<script>x</script>\n\n  y", None),
        ("````c++\n```\nnot closed\n````", "```\nnot closed", "c++"),
        ("    indented = 1\n      kept\n", "indented = 1\n  kept", None),
        ("```js\nunclosed", "unclosed", "js"),
    ],
    ids=["info string", "tildes and HTML", "a fence in a fence", "indented", "closed by the end"],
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
    ],
    ids=["a script", "an HTML block", "inline HTML and a comment", "an image tag"],
)
def test_html_written_in_markdown_is_its_text(markdown: str, text: str) -> None:
    found = converted(markdown)
    assert every(markdown) == [("paragraph", text, {})]
    assert found["report"]["removed"] == []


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


def test_markdown_gives_no_description_only_what_the_markdown_job_reads() -> None:
    """ADR-081: the description is a fetched page's own; a Markdown original's page has none, and the answer keeps the
    markdown entry's keys (markdowning.ANSWER)."""
    found = converted("<meta name=description content='写在正文里的'>\n\n正文")
    assert set(found) == markdowning.ANSWER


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
    nested = "[" * (converting.NESTING + 20) + "x](https://e.org/a)" + "]" * (converting.NESTING + 20)
    (block,) = every(nested)
    assert block[1].replace("[", "").replace("]", "").replace("(https://e.org/a)", "") == "x"
    assert block[1].count("[") + block[1].count("]") >= 2 * converting.NESTING


@pytest.mark.parametrize(
    "markdown",
    ["x\n\n" * (canonical.MAX_BLOCKS + 1), "x" * (extract.TEXT_MAX + 1)],
    ids=["blocks", "text"],
)
def test_markdown_past_the_ast_s_bounds_is_refused(markdown: str) -> None:
    refused(given(markdown), "AST_LIMIT_EXCEEDED")


@pytest.mark.parametrize(
    "data",
    [
        b"\xff{}",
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
        b'{"title": "T", "markdown": ' + b"[" * 100_000 + b"]" * 100_000 + b"}",
    ],
    ids=[
        "not UTF-8",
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
        "nested past Python's bound",
    ],
)
def test_input_not_of_its_shape_is_a_fixed_code(data: bytes) -> None:
    refused(data, "MARKDOWN_INPUT")
