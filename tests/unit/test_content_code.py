"""Code made whole before a page is cleaned (T046, ADR-068; docs/36): the contract's vectors and the tutorial page as
the product's extractor reads them, char for char; a result written out again as a plain block reads the same; no
cleaning step reaches into code; a model's operations change none of it but its language."""

import html
import itertools
import json
from collections import Counter
from collections.abc import Iterator, Mapping
from typing import Any

import pytest
from bs4.element import PageElement, Tag
from conftest import ROOT
from test_content_structure import document, run

from app.content import canonical, fidelity, structure
from app.content import code as code_blocks
from app.content import extract as extracting

VECTORS = json.loads((ROOT / "contracts" / "vectors" / "code_block.json").read_text(encoding="utf-8"))["cases"]
TUTORIAL = ROOT / "fixtures" / "code_blocks" / "tutorial_page.html"
EXPECTED = json.loads((ROOT / "fixtures" / "code_blocks" / "tutorial_page.expected.json").read_text(encoding="utf-8"))


def extracted(page: str) -> dict[str, Any]:
    """The page as the product reads it. It must be read: an exception is this assertion's failure, its error chained
    (the T046 landing: a step 0 that breaks the tree fails here as an assertion, not as an error of the run)."""
    try:
        return extracting.extract(page, "https://blog.example/post")
    except Exception as error:
        raise AssertionError(f"the page was not read: {error!r}") from error


def blocks(page: str) -> list[Mapping[str, Any]]:
    return list(canonical.walk(extracted(page)["blocks"]))


def codes(page: str) -> list[dict[str, Any]]:
    """The page's code blocks as the vectors write them; each block's text its raw_code."""
    found = [block for block in blocks(page) if block["type"] == "code"]
    assert all(block["text"] == block["attrs"]["raw_code"] for block in found)
    return [{"language": block["attrs"].get("language"), "code": block["text"]} for block in found]


def written(found: list[dict[str, Any]]) -> str:
    """Code blocks written out the plain way: <pre><code class="language-x">, the code escaped."""
    out = []
    for block in found:
        named = f' class="language-{block["language"]}"' if block["language"] else ""
        out.append(f"<pre><code{named}>{html.escape(block['code'])}</code></pre>")
    return "".join(out)


@pytest.mark.parametrize("case", VECTORS, ids=[case["name"] for case in VECTORS])
def test_the_contract_s_code_block_vectors(case: dict[str, Any]) -> None:
    assert codes(case["html"]) == case["expect"]


def test_the_tutorial_page_s_code_char_for_char_and_none_of_its_decoration() -> None:
    page = TUTORIAL.read_text(encoding="utf-8")
    assert codes(page) == EXPECTED
    found = blocks(page)
    assert not [block for block in found if block["type"] in ("list", "list_item", "table")]  # line numbers, gutters
    assert not [block for block in found if "复制" in block["text"]]  # the copy button
    assert [block["text"] for block in found if block["type"] == "paragraph"][-1] == "行内代码 SET LOCAL 不是代码块。"


@pytest.mark.parametrize("case", [*VECTORS, {"name": "tutorial", "html": TUTORIAL.read_text(encoding="utf-8")}],
                         ids=[*[case["name"] for case in VECTORS], "tutorial"])  # fmt: skip
def test_code_written_out_again_the_plain_way_reads_the_same(case: dict[str, Any]) -> None:
    once = codes(case["html"])
    assert codes(written(once)) == once


@pytest.mark.parametrize(
    ("page", "code"),
    [
        ('<pre><code><span class="ad">x</span> = 1</code></pre>', "x = 1"),  # a class cleaning takes for advertising
        ('<pre><span aria-hidden="true">$ </span>ls</pre>', "$ ls"),  # hidden from a screen reader, not the eye
        ("<pre><nav>a</nav>b<img src=t.gif width=1></pre>", "ab"),  # what cleaning drops
        ("<pre>扫码关注</pre>", "扫码关注"),  # a call to follow, kept as code, not folded
        # a cell classed code with no <pre>: step 0 reads it before cleaning too (the T046 landing; one cell, a layout)
        ('<table><tr><td class="code"><span class="ad">x</span> = 1</td></tr></table>', "x = 1"),
        ('<table><tr><td class="code"><span aria-hidden="true">$ </span>ls</td></tr></table>', "$ ls"),
    ],
)
def test_cleaning_never_reaches_into_code(page: str, code: str) -> None:
    found = extracted(page)
    assert [(b["type"], b["text"], b["attrs"]) for b in found["blocks"]] == [("code", code, {"raw_code": code})]
    assert found["report"]["removed"] == []


@pytest.mark.parametrize(
    ("page", "code"),
    [
        ("<pre>\n\n  a\r\n\r\n  b\rc \xa0\n\n</pre>", "  a\n\n  b\nc"),  # blank lines first, space last, line ends
        ("<pre>a　\t</pre>", "a"),
        ("<pre>a<!-- note --><script>x()</script><style>p{}</style>b</pre>", "ab"),  # no page shows them
        ("<pre><code>a</code><code>b<br>c</code></pre>", "a\nb\nc"),  # a line each, a <br> a line break in one too
        ("<pre><code>a\nb</code></pre>", "a\nb"),  # one <code>: its text
        ("<pre>$ <code>ls</code></pre>", "$ ls"),  # with what is around it
        (
            '<pre><span class="line"><span class="cl">a</span><span class="cl">b</span></span>'
            '<span class="code-line">c</span></pre>',
            "ab\nc",
        ),  # the outermost lines
        ("<pre><ul><li>a</li><li><b>b</b></li></ul></pre>", "a\nb"),
        ('<pre>a<button>复制</button><span class="copy-hint">Copy</span><span class="lineno">1</span></pre>', "a"),
    ],
)
def test_code_lines_and_its_edges(page: str, code: str) -> None:
    assert codes(page) == [{"language": None, "code": code}]


DECORATION = [
    "gutter",
    "lineno",
    "linenos",
    "line-number",
    "line-numbers-rows",
    "hljs-ln-numbers",
    "code-snippet__line-index",
    "copy",
]  # docs/36 section 3.2


@pytest.mark.parametrize("word", DECORATION)
def test_decoration_in_code_is_no_code(word: str) -> None:
    assert codes(f'<pre>x = 1<span class="a {word}-b">9</span></pre>') == [{"language": None, "code": "x = 1"}]


@pytest.mark.parametrize("page", ["<pre></pre>", "<pre> \n\xa0</pre>", "<pre><button>复制</button></pre>"])
def test_a_container_with_no_code_is_no_block(page: str) -> None:
    assert blocks(f"<p>a</p>{page}") == blocks("<p>a</p>")


@pytest.mark.parametrize("empty", ["<pre></pre>", "<pre> \n\xa0</pre>", "<pre><button>复制</button></pre>"])
@pytest.mark.parametrize(
    ("page", "found"),
    [
        ("<div>前{}后</div>", [("paragraph", "前"), ("paragraph", "后")]),
        ("<h2>前{}后</h2>", [("heading", "前"), ("heading", "后")]),
        ("<ul><li>前{}后</li></ul>", [("list", ""), ("list_item", "前"), ("paragraph", "后")]),
        ("<table><tr><td>前{}后<td>乙<tr><td>丙<td>丁</table>", [("table", "前\n后\t乙\n丙\t丁")]),
    ],
    ids=["in a container", "in a heading", "in a list item", "in a table's cell"],
)
def test_a_pre_with_no_code_still_parts_the_text_around_it(empty: str, page: str, found: list[tuple[str, str]]) -> None:
    """The T046 landing (ADR-068 point 1): a <pre> with no code is no block, but the text before and after it is not
    run together, as the page shows it on two lines."""
    assert [(block["type"], block["text"]) for block in blocks(page.format(empty))] == found


def test_code_in_a_formula_is_the_formula_s_as_written() -> None:
    """The T046 landing (ADR-068 point 1, ADR-057 points 6 and 7): a <pre> in MathML is no container of code; the
    formula's MathML is the page's, the decoration in it and the space after it too."""
    written = (
        '<math display="block"><mi>x</mi><annotation-xml><pre><button>复制</button>y </pre></annotation-xml></math>'
    )
    [math] = blocks(written)
    assert (math["type"], math["attrs"]["mathml"]) == ("math", written)


@pytest.mark.parametrize(
    ("page", "language"),
    [
        ("<pre class='x language-ts'><code class='language-js'>t</code></pre>", "ts"),  # the container first
        ("<pre><code class='hljs lang-Rust'>t</code></pre>", "rust"),
        ("<pre class='brush: bash; gutter: false'>t</pre>", "bash"),
        ("<pre data-language='SQL' class='language-js'>t</pre>", "sql"),  # an attribute before a class
        ("<div data-lang='go'><div><div><div><div><div><pre>t</pre></div></div></div></div></div></div>", "go"),
        (
            "<div data-lang='go'><div><div><div><div><div><div><pre>t</pre></div></div></div></div></div></div></div>",
            None,
        ),  # 7 up: too far
        ("<pre><i></i><i></i><i></i><i></i><code class='language-js'>t</code></pre>", None),  # its 5th element
        ("<pre data-lang='Python 3'>t</pre>", None),  # set_code_language could not set it
        ("<pre class='language-a_b'>t</pre>", None),
        (f"<pre class='language-{'x' * 31}'>t</pre>", None),
        ("<pre data-lang=''><code class='language-c++'>t</code></pre>", "c++"),
    ],
)
def test_a_language_is_the_page_s_never_guessed(page: str, language: str | None) -> None:
    assert codes(page) == [{"language": language, "code": "t"}]


@pytest.mark.parametrize(
    ("page", "found"),
    [
        # a <pre> of line numbers in a gutter, with no code beside it
        ('<table><tr><td class="gutter"><pre>1\n2</pre></td><td>说明</td></tr></table>', ["说明"]),
        # layout classes far up, or with code in them, are no gutter (the reference reads every ancestor)
        ('<div class="row no-gutters"><div class="col"><pre>x = 1</pre></div></div>', ["x = 1"]),
        ('<div class="line-numbers"><pre>print(1)</pre></div>', ["print(1)"]),
        ('<pre class="line-numbers">1\n2</pre>', ["1\n2"]),  # code that is numbers, in a numbered <pre>
        ('<div><div class="gutter">注</div><pre>x</pre></div>', ["注", "x"]),  # says more than numbers: not a column
    ],
)
def test_line_numbers_are_numbers_in_a_column_near_the_code(page: str, found: list[str]) -> None:
    assert [block["text"] for block in blocks(page) if block["text"]] == found


def test_a_column_two_cells_up_is_the_code_s_pygments() -> None:
    page = (
        '<table class="highlighttable"><tr><td class="linenos"><div class="linenodiv"><pre>1\n2</pre></div></td>'
        '<td class="code"><div class="highlight"><pre><span></span>a\nb</pre></div></td></tr></table>'
    )
    found = blocks(f"<article><p>前</p>{page}</article>")  # the table in the body: no column left in it as a cell
    assert [(block["type"], block["text"]) for block in found] == [("paragraph", "前"), ("code", "a\nb")]


@pytest.mark.parametrize(
    ("page", "found"),
    [
        ('<div class="lineno">1</div><div><div><div><div><pre>x</pre></div></div></div></div>', ["1", "x"]),
        ('<div class="lineno"><div><div><div><pre>1</pre></div></div></div></div>', ["1"]),  # its 4th ancestor
    ],
)
def test_numbers_further_off_are_not_the_code_s_column(page: str, found: list[str]) -> None:
    assert [block["text"] for block in blocks(f"<article>{page}</article>")] == found


def test_a_cell_classed_code_in_a_table_of_data_stays_a_cell() -> None:
    found = blocks('<table><tr><th>状态</th><th>含义</th></tr><tr><td class="code">404</td><td>没有</td></tr></table>')
    assert [(block["type"], block["text"]) for block in found] == [("table", "状态\t含义\n404\t没有")]


def test_a_code_block_is_where_the_page_had_its_code() -> None:
    page = (
        '<div><p>a</p><pre class="x">b</pre><table><tr><td class="gutter">1</td><td class="code">c</td></tr></table>'
        '<table><tr><td class="gutter">1</td><td class="code"><pre>d</pre></td></tr></table></div>'
    )
    found = {block["text"]: block["origin"]["locator"] for block in blocks(page)}
    assert (found["b"], found["c"], found["d"]) == (
        "div > pre",
        "div > table:nth-of-type(1) > tr > td:nth-of-type(2)",  # the cell: the code was all of it
        "div > table:nth-of-type(2) > tr > td:nth-of-type(2) > pre",
    )


def test_a_model_changes_no_code_but_its_language() -> None:
    page = TUTORIAL.read_text(encoding="utf-8")
    made = document(page)
    ids = [block["id"] for block in canonical.walk(made["blocks"]) if block["type"] == "code"]
    for op in ("fold", "exclude_suggestion", "set_heading", "merge_adjacent"):
        found = run(page, {"op": op, "block_ids": ids[:1], "level": 2})
        assert found.refused == [(0, structure.FROZEN)] and found.document == made
    found = run(page, {"op": "set_code_language", "block_ids": [ids[-1]], "language": "console"})
    assert fidelity.frozen(found.document["blocks"]) == fidelity.frozen(made["blocks"])
    assert [b["attrs"].get("language") for b in canonical.walk(found.document["blocks"]) if b["type"] == "code"] == [
        "sql", "python", "sql", "console",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("pre", "rule"),
    [
        ('<pre aria-hidden="true">隐藏</pre>', "hidden"),
        ('<pre data-ad="1">广告</pre>', "advertising"),
        ('<pre class="ad">广告</pre>', "advertising"),
        ('<pre id="ads">广告</pre>', "advertising"),
    ],
)
def test_a_pre_s_own_attributes_are_still_cleaned_by(pre: str, rule: str) -> None:
    """T046 review round 1 F01: step 0's <pre> is where the page's was, with its attributes: one the page hides or
    marks as advertising is dropped and recorded as before (ADR-056 point 3); only what is in it is code's."""
    found = extracted(f"<article><p>正文正文正文正文</p>{pre}</article>")
    assert [(b["type"], b["text"]) for b in found["blocks"]] == [("paragraph", "正文正文正文正文")]
    assert found["report"]["removed"] == [{"rule": rule, "locator": "article > pre", "chars": 2}]


@pytest.mark.parametrize("between", ["", "<p>中间</p>"])
def test_highlighted_cells_with_no_pre_are_no_paragraphs_that_pick_the_body(between: str) -> None:
    """T046 review round 1 F02: the <pre> step 0 puts in a cell classed code is none of the page's paragraphs: with no
    article or main, a cell of code is not the body, and the heading and every example are read."""
    table = next(case["html"] for case in VECTORS if case["name"] == "syntaxhighlighter_table_without_pre")
    found = [(b["type"], b["text"]) for b in blocks(f"<h1>教程</h1>{table}{between}{table}")]
    middle = [("paragraph", "中间")] if between else []
    assert found == [("heading", "教程"), ("code", "a = 1\nb = a + 1"), *middle, ("code", "a = 1\nb = a + 1")]


@pytest.mark.parametrize(
    "page",
    [
        '<pre>x</pre><pre class="lineno">1</pre>',
        '<pre class="lineno">1</pre><pre>x</pre>',
        '<pre>x<pre class="copy">y</pre></pre>',
        '<pre>x<pre class="gutter">1</pre></pre>',
    ],
)
def test_a_pre_taken_out_is_not_read_again_nor_one_of_numbers_made_code(page: str) -> None:
    """T046 review round 1 F03: a <pre> step 0 has taken out (a column beside the code, decoration in it) is not read
    again (it broke the page); one of numbers before the code is still its column when the code's turn comes."""
    assert codes(page) == [{"language": None, "code": "x"}]


@pytest.mark.parametrize(
    ("page", "code", "language"),
    [
        ('<pre>keep<script class="line">ignore</script></pre>', "keep", None),
        ("<pre>keep<template><li>t</li></template></pre>", "keep", None),
        ('<pre><script></script><style></style><i></i><b></b><code class="language-py">x</code></pre>', "x", "py"),
    ],
)
def test_what_no_page_shows_makes_no_line_and_takes_no_place(page: str, code: str, language: str | None) -> None:
    """T046 review round 1 F04: a line, an item or one of the first elements looked at for a language is one the page
    shows: none in what holds none of its content (SILENT), as the reference removes scripts and styles first."""
    assert codes(page) == [{"language": language, "code": code}]


@pytest.mark.parametrize(
    ("label", "language"),
    [
        ("language-copybook", "copybook"),
        ("lang-copybook", "copybook"),
        ("brush: copybook", "copybook"),
        ("brush:copybook", "copybook"),
        ("brush: lineno; toolbar: false", "lineno"),
        ("toolbar:false;brush:copybook", "copybook"),
        ("toolbar:false;brush: copybook", "copybook"),
    ],
)
def test_a_language_that_names_a_decoration_word_is_no_decoration(label: str, language: str) -> None:
    """T046 review round 1 F05, rounds 2 and 3 F04 and F06: a class that labels the code's language (`language-x`,
    `lang-x`, `brush: x`, one in a list of options too) is no decoration, whatever word it holds; the code it labels is
    kept, written out the plain way and read again too (a Markdown fence writes it so)."""
    found = codes(f'<pre><code class="{label}">01 PAYLOAD PIC X.</code></pre>')
    assert found == [{"language": language, "code": "01 PAYLOAD PIC X."}]
    assert codes(written(found)) == found


@pytest.mark.parametrize("label", ["toolbar:false;brush:js", "brush: js"])
def test_decoration_beside_a_language_label_is_still_decoration(label: str) -> None:
    """T046 review round 3 F06: only the classes a language label is in are kept from decoration; a copy button and
    line numbers beside it still go."""
    page = f'<pre><span class="copy-btn">复制</span><span class="lineno">1</span><code class="{label}">x</code></pre>'
    assert codes(page) == [{"language": "js", "code": "x"}]


@pytest.mark.parametrize(("label", "language"), [(" language-json", "json"), ("", None)])
@pytest.mark.parametrize("order", [("42", "43"), ("43", "42"), ("1", "2", "3")])
def test_code_made_already_is_no_column_of_the_code_after_it(
    order: tuple[str, ...], label: str, language: str | None
) -> None:
    """T046 review round 2 F01: what is a line-number column is told on the page as written, before step 0 changes
    it: code it has made already, numbers in a <pre> that keeps the page's classes, is no column of the next code
    (with no language given too: one that gives it says it is code, round 3 F02)."""
    page = "".join(f'<pre class="line-numbers{label}"><button>复制</button><code>{n}</code></pre>' for n in order)
    assert codes(page) == [{"language": language, "code": n} for n in order]


@pytest.mark.parametrize(
    ("page", "found"),
    [
        (
            '<table class="no-gutters"><tr><td>10</td><td>20</td></tr></table><pre class="lineno">1</pre><pre>x</pre>',
            [("table", "10\t20"), ("code", "x")],
        ),
        (
            '<pre>x</pre><pre class="lineno">1</pre><table class="gutter"><tr><td>3</td><td>4</td></tr></table>',
            [("code", "x"), ("table", "3\t4")],
        ),
        ('<pre class="lineno">1</pre><pre class="lineno">2</pre>', [("code", "1"), ("code", "2")]),
        (
            '<table class="no-gutters"><tr><td>10</td><td>20</td></tr></table><pre class="lineno">1</pre>',
            [("table", "10\t20"), ("code", "1")],
        ),
    ],
)
def test_only_code_takes_the_columns_beside_it(page: str, found: list[tuple[str, str]]) -> None:
    """T046 review round 2 F02: a <pre> that is a column (a DECOR class, nothing but numbers) takes no column of its
    own: one beside code is that code's column, and what is beside it stays the page's (a table of numbers, with code
    after them or none: the last case, round 3 F08); two of them side by side, with no code, are both read, as the
    page wrote them."""
    assert [(b["type"], b["text"]) for b in blocks(f"<article>{page}</article>")] == found


@pytest.mark.parametrize(
    ("page", "found"),
    [
        ('<div class="gutter"><pre>1</pre></div><pre class="line-numbers">42</pre>', [("code", "42")]),
        ('<pre class="line-numbers">42</pre><div class="gutter"><pre>1</pre></div>', [("code", "42")]),
        (
            '<table><tr><td class="gutter"><pre>1</pre></td>'
            '<td class="code line-numbers"><span class="line">4</span><span class="line">2</span></td></tr></table>',
            [("code", "4\n2")],
        ),
    ],
)
def test_code_in_a_column_takes_nothing_beside_it(page: str, found: list[tuple[str, str]]) -> None:
    """T046 review round 3 F01: a <pre> in a gutter is no code a column is beside, and takes nothing: the numbers in a
    numbered <pre> beside the gutter, and a cell classed code, are read as code (they were neither read nor taken out,
    and the page was not read)."""
    assert [(b["type"], b["text"]) for b in blocks(f"<article>{page}</article>")] == found


@pytest.mark.parametrize(
    ("pre", "language"),
    [
        ('<pre class="line-numbers language-json"><code>42</code></pre>', "json"),
        ('<pre class="line-numbers">42</pre>', None),
    ],
)
def test_code_that_says_it_is_code_takes_its_gutter_whatever_it_says(pre: str, language: str | None) -> None:
    """T046 review round 3 F02: code that gives its language, or sits in a cell classed code, is no line-number column,
    though it says nothing but numbers in a numbered <pre>: it takes the gutter cell beside it, and the table is read
    as the layout it is."""
    page = f'<table><tr><td class="gutter">1</td><td class="code">{pre}</td></tr></table>'
    found = blocks(f"<article>{page}</article>")
    assert [(b["type"], b["text"], b["attrs"].get("language")) for b in found] == [("code", "42", language)]


@pytest.mark.parametrize(
    "numbers",
    [
        '<pre class="line-numbers language-json"><code>42</code></pre>',
        '<pre class="line-numbers"><code class="language-json">42</code></pre>',
        '<pre class="line-numbers" data-lang="json">42</pre>',
    ],
)
@pytest.mark.parametrize("after", [False, True])
def test_code_that_gives_its_language_is_no_column_of_code_beside_it(numbers: str, after: bool) -> None:
    """T046 review round 3 F02: numbers in a numbered <pre> that give their language, on the <pre> or on an element
    in it, are code, not the column of the code beside them."""
    page = f"<pre>x</pre>{numbers}" if after else f"{numbers}<pre>x</pre>"
    code, json = {"language": None, "code": "x"}, {"language": "json", "code": "42"}
    assert codes(f"<article>{page}</article>") == ([code, json] if after else [json, code])


@pytest.mark.parametrize(
    ("between", "region", "rule"),
    [
        ("<style>p {}</style>", 'class="ad"', "advertising"),
        ("", 'class="ad"', "advertising"),
        ("<style>p {}</style>", 'aria-hidden="true"', "hidden"),
    ],
)
def test_code_cleaning_drops_takes_no_column_outside_what_it_drops(between: str, region: str, rule: str) -> None:
    """T046 review round 3 F03: code in what step 2 drops (an advert, a hidden element) takes no column outside it: the
    numbers in a numbered <pre> the page shows are read, the advert is dropped and recorded as before."""
    page = f'<pre class="line-numbers">42</pre>{between}<div {region}><pre>x</pre></div>'
    found = extracted(f"<article><p>正文正文正文正文</p>{page}</article>")
    assert [(b["type"], b["text"]) for b in found["blocks"]] == [("paragraph", "正文正文正文正文"), ("code", "42")]
    assert found["report"]["removed"] == [{"rule": rule, "locator": "article > div", "chars": 1}]


@pytest.mark.parametrize("gutter", ["1", '<pre><span aria-hidden="true">x</span>1</pre>'])
def test_code_the_page_shows_takes_a_gutter_cleaning_drops(gutter: str) -> None:
    """T046 review round 3 F03: only the code's own side is bounded: code the page shows still takes a gutter beside it
    the page hides. Fix unit round 1 F05: one whose <pre> has a hidden letter too: cleaning drops all of the gutter, so
    the letter is not code it keeps (closing check C-F01 is for a <pre> cleaning keeps)."""
    page = f'<table><tr><td class="gutter" aria-hidden="true">{gutter}</td>'
    page += '<td class="code"><pre>x</pre></td></tr></table>'
    assert [(b["type"], b["text"]) for b in blocks(f"<article>{page}</article>")] == [("code", "x")]


@pytest.mark.parametrize("template", ["", "<template><pre>ignore</pre></template>"])
def test_a_pre_no_page_shows_leaves_a_cell_classed_code_its_code(template: str) -> None:
    """T046 review round 3 F04: a <pre> in a template in a cell classed code is none of the page's: the cell is still
    where the code is, and takes the gutter beside it, as with no template."""
    page = (
        f'<table><tr><td class="gutter">1<br>2</td><td class="code">{template}'
        '<span class="line">a</span><span class="line">b</span></td></tr></table>'
    )
    assert [(b["type"], b["text"]) for b in blocks(f"<article>{page}</article>")] == [("code", "a\nb")]


@pytest.mark.parametrize(
    ("script", "found"),
    [
        ('<script type="math/tex; mode=display">x</script>', [("code", "42"), ("math", "x"), ("code", "y")]),
        ('<script type="math/tex">x</script>', [("code", "42"), ("paragraph", "x"), ("code", "y")]),
        ("<script>var a;</script>", [("code", "y")]),
    ],
)
def test_math_a_page_writes_as_a_script_stands_between_code_and_a_column(
    script: str, found: list[tuple[str, str]]
) -> None:
    """T046 review round 3 F05: math written as a TeX script, display or inline, is a formula in its place (ADR-057
    point 6), so it stands between code and the numbers before it; any other script is no content and stands between
    nothing."""
    page = f'<pre class="line-numbers">42</pre>{script}<pre>y</pre>'
    assert [(b["type"], b["text"]) for b in blocks(f"<article>{page}</article>")] == found


@pytest.mark.parametrize(
    ("page", "found"),
    [
        (
            '<table><tr><td class="code"><div><pre class="line-numbers">42</pre><pre>x</pre></div></td></tr></table>',
            [("code", "42"), ("code", "x")],
        ),
        (
            '<table><tr><td class="gutter">1</td>'
            '<td class="code"><div class="highlight"><pre class="line-numbers">42</pre></div></td></tr></table>',
            [("code", "42")],
        ),
        (
            '<table><tr><td class="code"><table><tr><td><pre class="lineno">1</pre><pre>x</pre></td></tr></table>'
            "</td></tr></table>",
            [("code", "x")],
        ),
    ],
)
def test_code_wrapped_in_a_cell_classed_code_is_code(page: str, found: list[tuple[str, str]]) -> None:
    """T046 review round 4 F01: a <pre> whose cell is classed code is code however it is wrapped in the cell (Pygments'
    div.highlight): no column of the code beside it, and it takes the gutter cell beside its own. Its cell is the
    nearest: line numbers in a table of their own in such a cell are still the column of the code beside them."""
    assert [(b["type"], b["text"]) for b in blocks(f"<article>{page}</article>")] == found


@pytest.mark.parametrize(
    ("pre", "rule", "locator"),
    [
        ('<pre aria-hidden="true">1</pre>', "hidden", "article > div > pre"),
        ('<div class="ad"><pre>1</pre></div>', "advertising", "article > div > div"),
    ],
)
def test_code_cleaning_drops_is_in_no_column_outside_what_it_drops(pre: str, rule: str, locator: str) -> None:
    """T046 review round 4 F02: code that step 2 drops (hidden, or in an advert) is in no column outside what is
    dropped: the text around it, numbers in a layout class, is read, and the drop recorded as before."""
    found = extracted(f'<article><div class="no-gutters"><p>42</p>{pre}</div></article>')
    assert [(b["type"], b["text"]) for b in found["blocks"]] == [("paragraph", "42")]
    assert found["report"]["removed"] == [{"rule": rule, "locator": locator, "chars": 1}]


@pytest.mark.parametrize(
    ("before", "found"),
    [
        ('<script type="math/tex; mode=display" class="lineno">2</script>', [("math", "2"), ("code", "y")]),
        (
            '<div class="no-gutters"><script type="math/tex; mode=display">e=mc^2</script></div>',
            [("math", "e=mc^2"), ("code", "y")],
        ),
        ('<math class="lineno" display="block"><mn>2</mn></math>', [("math", "2"), ("code", "y")]),
        ('<div class="lineno"><math><mn>2</mn></math></div>', [("paragraph", "2"), ("code", "y")]),
    ],
)
def test_a_formula_is_no_column_nor_what_holds_one(before: str, found: list[tuple[str, str]]) -> None:
    """T046 review round 4 F03: math the page writes, as a TeX script or MathML, classed as line numbers or in an
    element so classed, is a formula, not the column of the code after it."""
    assert [(b["type"], b["text"]) for b in blocks(f"<article>{before}<pre>y</pre></article>")] == found


@pytest.mark.parametrize("label", ["language-{.line-numbers}", "language-{.python,linenos=true}", "lang-{copy}"])
def test_a_label_no_language_reads_is_still_no_decoration(label: str) -> None:
    """T046 review round 4 F04: a class that labels a language set_code_language could not set (a Markdown fence's
    info string, as written) is no decoration either: the code is kept, with no language."""
    assert codes(f'<pre><code class="{label}">  f()\n</code></pre>') == [{"language": None, "code": "  f()"}]


@pytest.mark.parametrize(
    "named", ["brush: js copy-btn", "copy-btn brush: js", "toolbar:false;brush:js copy", "lineno language-js"]
)
def test_a_label_keeps_only_its_own_classes_from_decoration(named: str) -> None:
    """T046 review round 4 F06: on one element, the classes a language label is in are kept from decoration, and no
    other: a copy button or line numbers that also labels the language still goes."""
    assert codes(f'<pre><span class="{named}">复制</span>x</pre>') == [{"language": "js", "code": "x"}]


@pytest.mark.parametrize(
    "page",
    [
        '<table><tr><td class="code"><div class="no-gutters"><pre>42</pre></div></td></tr></table>',
        '<table><tr><td class="gutter">1</td>'
        '<td class="code"><div class="line-numbers"><pre>42</pre></div></td></tr></table>',
    ],
)
def test_what_wraps_code_in_a_cell_classed_code_is_no_column(page: str) -> None:
    """T046 review round 5 F01: an element in a cell classed code, the wrapper of its code, is code too, whatever its
    class says: not a column taken out with the code in it; the gutter cell beside is still the code's column."""
    assert [(b["type"], b["text"]) for b in blocks(f"<article>{page}</article>")] == [("code", "42")]


@pytest.mark.parametrize("gutter", ['<td class="gutter"><pre class="lineno">1</pre></td>', ""])
@pytest.mark.parametrize("pre", ['<pre class="line-numbers">{}</pre>', "<pre>{}</pre>"])
def test_highlighted_tables_with_a_pre_are_no_paragraphs_that_pick_the_body(pre: str, gutter: str) -> None:
    """T046 review round 5 F02: a highlighter's <pre> in its cell classed code is none of the page's paragraphs either
    (as one step 0 puts in a cell with none, round 1 F02): with no article or main, the first example is not the body,
    and the heading, the text and every example are read. With no gutter cell too (line numbers turned off): its cell
    classed code tells it, not a column taken out (round 8 F02's; round 8's mutation check)."""
    table = f'<table><tr>{gutter}<td class="code"><div class="highlight">{{}}'
    table = table.format(pre) + "</div></td></tr></table>"
    page = f"<h1>示例</h1>{table.format('a = 1')}<p>再</p>{table.format('b = 2')}"
    found = [(b["type"], b["text"]) for b in blocks(page)]
    assert found == [("heading", "示例"), ("code", "a = 1"), ("paragraph", "再"), ("code", "b = 2")]


@pytest.mark.parametrize(
    ("page", "found"),
    [
        (
            '<pre class="line-numbers">42</pre><pre class="line-numbers"><script type="math/tex">z</script></pre>',
            [("code", "42")],
        ),
        (
            '<pre class="line-numbers">42</pre><pre class="line-numbers">43<script type="math/tex">z</script></pre>',
            [("code", "42"), ("code", "43")],
        ),
        ('<pre>x = 1</pre><pre class="line-numbers">1<script type="math/tex">z</script></pre>', [("code", "x = 1")]),
        ('<div class="lineno"><template><math><mn>2</mn></math></template>1</div><pre>x</pre>', [("code", "x")]),
    ],
)
def test_a_formula_in_code_or_in_what_no_page_shows_is_none(page: str, found: list[tuple[str, str]]) -> None:
    """T046 review round 5 F03: a TeX script in a <pre> is code's, dropped as a script (ADR-057 point 6), and math in
    a template is not shown: neither makes what holds it a formula. A <pre> of numbers whose script is code's is a
    column of nothing, not code that takes the code of numbers beside it; with numbers in it, it is still numbers: both
    read beside the other <pre> of numbers, and the column of the code before it; numbers with math in a template
    beside them are the column of the code after them."""
    assert [(b["type"], b["text"]) for b in blocks(f"<article>{page}</article>")] == found


@pytest.mark.parametrize(
    ("page", "found"),
    [
        (
            '<div class="row no-gutters"><img src="https://blog.example/a.png" alt="架构图"></div><pre>x</pre>',
            [("image", "", "架构图"), ("code", "x", None)],
        ),
        (
            '<table><tr><td class="gutter"><img src="https://blog.example/a.png" alt="图"></td><td><pre>x</pre></td>'
            "</tr></table>",
            [("table", "图\tx", None)],
        ),
        ('<hr class="gutter"><pre>x</pre>', [("divider", "", None), ("code", "x", None)]),
        (
            '<img class="gutter" src="https://blog.example/a.png" alt="图"><pre>x</pre>',
            [("image", "", "图"), ("code", "x", None)],
        ),
    ],
)
def test_an_image_or_a_rule_is_in_no_column(page: str, found: list[tuple[str, str, str | None]]) -> None:
    """T046 review round 5 F04: an element with no text is no column when it is, or holds, an image or a rule the page
    shows: the image is read, with its alt text, before the code (a WeChat snippet's empty items are still a column)."""
    read = [(b["type"], b["text"], b["attrs"].get("alt")) for b in blocks(f"<article>{page}</article>")]
    assert read == found


@pytest.mark.parametrize("label", ["language-js;brush: copybook", "lang-js;brush: gutter"])
def test_a_brush_label_in_a_language_s_class_is_still_a_label(label: str) -> None:
    """T046 review round 5 F05: a `brush:` that starts in the class of a language label is a label too, its value in
    the next class: no decoration, the code kept."""
    assert codes(f'<pre><code class="{label}">x</code></pre>') == [{"language": "js", "code": "x"}]


def test_a_cell_is_none_across_a_table_of_its_own() -> None:
    """T046 review round 5 F06: what is in a table in a cell classed code but in none of its cells (its caption) is not
    in the code cell: line numbers there are no code, but the column of the code beside them."""
    page = '<table><tr><td class="code"><table><caption><pre class="lineno">1</pre><pre>x</pre></caption>'
    page += "<tr><td>a</td><td>b</td></tr></table></td></tr></table>"
    (table,) = blocks(f"<article>{page}</article>")
    assert (table["type"], table["text"], table["attrs"]["caption"]) == ("table", "a\tb", "x")


@pytest.mark.parametrize(
    "pre",
    [
        '<pre class="line-numbers" data-lang="">42</pre>',
        '<pre class="line-numbers" data-language="">42</pre>',
        '<pre class="line-numbers"><code class="language-{.line-numbers}">42</code></pre>',
        '<pre class="line-numbers"><code class="lang-{x}">42</code></pre>',
    ],
)
def test_a_label_no_language_reads_still_says_numbers_are_code(pre: str) -> None:
    """T046 review round 5 F07: code of numbers in a class of line numbers that labels a language, whatever the label
    says (empty, or no language set_code_language could set), says it is code: no column of the code beside it."""
    assert codes(f"<article>{pre}<pre>x</pre></article>") == [
        {"language": None, "code": "42"},
        {"language": None, "code": "x"},
    ]


def test_whether_an_element_is_a_column_is_read_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """T046 review round 3 F07: a gutter beside many containers is read once, not once for each (that was the square
    of the page's lines)."""
    told: list[int] = []
    numbers = code_blocks._numbers

    def counted(tag: Any, dropped: Any) -> bool:
        told.append(id(tag))
        return numbers(tag, dropped)

    monkeypatch.setattr(code_blocks, "_numbers", counted)
    lines = 200
    gutter = "".join(f"{n}<br>" for n in range(lines))
    code = "".join(f"<pre>x{n}</pre>" for n in range(lines))
    found = codes(f'<article><table><tr><td class="gutter">{gutter}</td><td>{code}</td></tr></table></article>')
    assert [block["code"] for block in found] == [f"x{n}" for n in range(lines)]
    assert told and max(Counter(told).values()) == 1


FRAGMENTS = [
    '<div class="gutter"><pre>1</pre></div>',
    '<pre class="lineno">2</pre>',
    '<pre class="line-numbers">42</pre>',
    "<pre>x</pre>",
    '<div class="ad"><pre>y</pre></div>',
    "<style>p {}</style>",
    '<script type="math/tex">z</script>',
    '<table><tr><td class="gutter">3</td><td class="code"><span class="line">c</span></td></tr></table>',
]


@pytest.mark.parametrize("first", FRAGMENTS)
def test_code_and_columns_in_any_order_are_read(first: str) -> None:
    """T046 review round 3 F01: every page of three of these, in any order, is read (codes: no error), and each <pre>
    of code the page shows that is no column is a code block of its own."""
    for rest in itertools.product(FRAGMENTS, repeat=2):
        page = first + "".join(rest)
        found = [block["code"] for block in codes(f"<article>{page}</article>")]
        assert found.count("x") == page.count("<pre>x</pre>"), page


@pytest.mark.parametrize(
    ("page", "code"),
    [
        ('<pre class="line-numbers">42</pre><template><pre>hidden</pre></template>', "42"),
        ('<template><pre>hidden</pre></template><pre class="line-numbers">42</pre>', "42"),
        ('<pre class="lineno">1</pre><script>var a;</script><pre>x</pre>', "x"),
        ('<pre>x</pre><style>p {}</style><pre class="lineno">1</pre>', "x"),
    ],
)
def test_code_no_page_shows_is_none_and_stands_beside_nothing(page: str, code: str) -> None:
    """T046 review round 2 F03: a <pre> in what holds none of a page's content (SILENT: a template) is no code, and
    takes no column of the code the page shows; nor does such an element stand between code and its column."""
    assert codes(f"<article>{page}</article>") == [{"language": None, "code": code}]


def test_spaces_within_code_are_kept_however_long() -> None:
    """T046 review round 1 F06: the edges are trimmed and nothing within; a long run of spaces inside is kept whole
    (the trimming is linear: a regular expression for the end tried every space as its start)."""
    code = "a" + " " * 100_000 + "b"
    assert codes(f"<pre>{code}  \n</pre>") == [{"language": None, "code": code}]


def kinds(page: str) -> list[tuple[str, str]]:
    return [(block["type"], block["text"]) for block in blocks(page)]


def test_code_in_a_table_of_data_counts_for_the_body() -> None:
    """T046 review round 6 F01: the <pre> step 0 puts in the place of the page's <pre> in a cell classed code is a
    paragraph where its table holds data, as the page's was (the table is read whole, as any part, ADR-057 point 2):
    with no article, the heading and the table are read, not a note beside them only. Round 7 F03: one made for a cell
    of text is not (test_a_cell_of_code_text_weighs_for_the_body_what_its_text_did)."""
    page = '<h1>状态码</h1><table><tr><td class="code"><pre>404</pre></td><td>Not Found</td></tr></table>'
    page += "<aside><p>注</p></aside>"
    assert kinds(page) == [("heading", "状态码"), ("table", "404\tNot Found"), ("paragraph", "注")]


def test_a_cell_of_code_text_weighs_for_the_body_what_its_text_did() -> None:
    """T046 review round 7 F03: the <pre> step 0 makes for a cell classed code with no <pre> (its text) is no
    paragraph: the cell weighs what its text did, nothing. Else a code cell of a table of data in a <div> outweighed
    the page's paragraphs, and the body was the table alone; and a page whose cell of code text is all its table has,
    beside a note, reads as it would with a cell of plain text (round 6 took that cell for a paragraph)."""
    page = '<h1>状态</h1><div><table><tr><td class="code">404</td><td>没有</td></tr></table></div><p>注</p><pre>x</pre>'
    assert kinds(page) == [("heading", "状态"), ("table", "404\t没有"), ("paragraph", "注"), ("code", "x")]
    beside = (
        '<h1>状态码</h1><table><tr><td class="code">404</td><td>Not Found</td></tr></table><aside><p>注</p></aside>'
    )
    assert kinds(beside) == kinds(beside.replace('<td class="code">', "<td>"))


@pytest.mark.parametrize("cell", ['<td class="code"><pre>404</pre></td>', '<td class="code">404</td>'])
def test_a_row_of_numbers_with_code_in_it_is_no_column(cell: str) -> None:
    """T046 review round 6 F02: a row of numbers classed no-gutters holds a code cell: it is no line-number column, and
    the status code stays in its table (ADR-068 point 3)."""
    page = f'<article><p>前</p><table><tr><th>状态</th><th>次数</th></tr><tr class="no-gutters">{cell}<td>2</td></tr>'
    page += "</table><p>后</p></article>"
    assert kinds(page) == [("paragraph", "前"), ("table", "状态\t次数\n404\t2"), ("paragraph", "后")]


@pytest.mark.parametrize(
    "empty",
    ['<pre class="line-numbers" data-lang=""></pre>', '<pre data-lang="js"><button>复制</button></pre>'],
)
def test_a_container_with_no_code_takes_no_column(empty: str) -> None:
    """T046 review round 6 F03: a container that says it is code but has none once its decoration is out (an empty one
    labelled a language, one with a copy button only) takes no column beside it: the code of numbers is read."""
    page = f'<article><p>前</p><pre class="line-numbers">42</pre>{empty}<p>后</p></article>'
    assert kinds(page) == [("paragraph", "前"), ("code", "42"), ("paragraph", "后")]


@pytest.mark.parametrize(
    ("page", "found"),
    [
        (
            '<pre class="line-numbers">42</pre><pre class="line-numbers">43<img src="t.gif" width="1"></pre>',
            [("code", "42"), ("code", "43")],
        ),
        (
            '<pre class="line-numbers">42</pre>'
            '<pre class="line-numbers">43<img src="https://blog.example/a.png" alt="图"></pre>',
            [("code", "42"), ("code", "43")],
        ),
        (
            '<pre>x = 1</pre><pre class="line-numbers">1<img src="https://blog.example/a.png" alt="图"></pre>',
            [("code", "x = 1")],
        ),
        (
            '<table><tr><td class="gutter"><pre>1</pre><img src="t.gif" height="1"></td>'
            '<td class="code"><pre>x = 1</pre></td></tr></table>',
            [("code", "x = 1")],
        ),
    ],
)
def test_an_image_in_code_or_one_cleaning_drops_is_no_content_of_a_column(
    page: str, found: list[tuple[str, str]]
) -> None:
    """T046 review round 6 F04: what keeps an element from being a column is an image or rule cleaning keeps, not one in
    code (its text is read, ADR-068 point 5) nor a tracking pixel (dropped, ADR-056): the two <pre>s of numbers are
    both read, with a pixel or an image kept in the second; a <pre> of numbers with an image in it is the column of the
    code before it; the gutter with a pixel in it is still the highlighter's column."""
    assert kinds(f"<article><p>前</p>{page}<p>后</p></article>") == [("paragraph", "前"), *found, ("paragraph", "后")]


@pytest.mark.parametrize(
    "index",
    [
        '<ul class="code-snippet__line-index"><li></li><li></li><li></li></ul>',
        '<ul class="code-snippet__line-index"><li>1</li><li>2</li><li>3</li></ul>',
    ],
)
def test_line_numbers_in_a_cell_classed_code_are_still_a_column(index: str) -> None:
    """T046 review round 6 F05: in a cell classed code, what wraps the code is no column (round 5 F01), but a column of
    line numbers beside the code is: taken out, empty or not, as out of any cell (the WeChat snippet in a cell)."""
    snippet = (
        f'<section class="code-snippet__fix code-snippet__js">{index}<pre class="code-snippet__js" data-lang="python">'
        '<code><span class="code-snippet_outer">import os</span></code><code><span class="code-snippet_outer"><br>'
        '</span></code><code><span class="code-snippet_outer">    print(os.getcwd())</span></code></pre></section>'
    )
    page = f'<article><p>前</p><table><tr><td class="code">{snippet}</td></tr></table><p>后</p></article>'
    assert kinds(page) == [("paragraph", "前"), ("code", "import os\n\n    print(os.getcwd())"), ("paragraph", "后")]
    assert codes(page) == [{"language": "python", "code": "import os\n\n    print(os.getcwd())"}]


@pytest.mark.parametrize("named", ["brush:js;brush: copybook", "brush: js;brush:copybook", "brush:js; brush:copybook"])
def test_each_brush_label_in_the_classes_is_one(named: str) -> None:
    """T046 review round 6 F06: a `brush:` label ends at a `;`: a second one after it is a label of its own, and the
    word after it (copybook) no decoration that takes the code out."""
    page = f'<article><p>前</p><pre><code class="{named}">x</code></pre><p>后</p></article>'
    assert codes(page) == [{"language": "js", "code": "x"}]


@pytest.mark.parametrize(
    ("inner", "found"),
    [('<pre class="copy">复制</pre>', [("code", "42")]), ("<pre>x = 1</pre>", [("code", "x = 1")])],
)
def test_a_container_in_another_is_none(inner: str, found: list[tuple[str, str]]) -> None:
    """T046 review round 7 F01 (ADR-068 point 1): a <pre> in a <pre> is no container of its own, but the outer one's
    code or decoration. A copy button's <pre> in an empty <pre> took the numbers beside it as its column, the outer
    one did not, and the page failed (KeyError): the outer one has no code once its decoration is out, the numbers are
    code. With code in it, the outer one takes them out."""
    page = f'<article><p>前</p><pre class="line-numbers">42</pre><pre>{inner}</pre><p>后</p></article>'
    assert kinds(page) == [("paragraph", "前"), *found, ("paragraph", "后")]


@pytest.mark.parametrize(
    ("page", "found"),
    [
        (
            '<pre class="line-numbers">42</pre><pre class="line-numbers">43<template><pre data-lang="js">x</pre>'
            "</template></pre>",
            [("code", "42"), ("code", "43")],
        ),
        (
            '<table><tr><td class="gutter"><pre>1</pre><template><pre data-lang="js">x</pre></template></td>'
            '<td class="code"><pre>x = 1</pre></td></tr></table>',
            [("code", "x = 1")],
        ),
    ],
)
def test_code_in_a_template_does_not_make_a_column_hold_code(page: str, found: list[tuple[str, str]]) -> None:
    """T046 review round 7 F02: what holds code is no column only for code the page shows: a labelled <pre> in a
    template in a <pre> of numbers, or in a gutter cell, is none (SILENT). The numbers stay a code of their own beside
    other numbers, and the gutter a column of the highlighter's table."""
    assert kinds(f"<article><p>前</p>{page}<p>后</p></article>") == [("paragraph", "前"), *found, ("paragraph", "后")]


@pytest.mark.parametrize(
    ("pre", "found"),
    [
        ('<pre><span>JS</span><span class="line"><br></span></pre>', [("code", "42")]),
        ("<pre><span>JS</span><ol><li></li></ol></pre>", [("code", "42")]),
        ('<pre><span>JS</span><span class="line">x</span></pre>', [("code", "x")]),
        ('<pre><span class="copy"><span class="line">复制</span></span></pre>', [("code", "42")]),
        ('<pre><ol class="copy"><li>复制</li></ol></pre>', [("code", "42")]),
    ],
)
def test_a_container_takes_a_column_only_with_code_in_what_is_read_of_it(
    pre: str, found: list[tuple[str, str]]
) -> None:
    """T046 review round 7 F04: whether a container has code is told from what text() reads of it, its lines or its
    items when it has them, not from all its text: a label beside an empty line, or an empty item, is no code, and
    the numbers beside it stay code; a line with code takes them out. A line or an item in decoration is none, as
    text() reads none: a copy button's is no code."""
    page = f'<article><p>前</p><pre class="line-numbers">42</pre>{pre}<p>后</p></article>'
    assert kinds(page) == [("paragraph", "前"), *found, ("paragraph", "后")]


@pytest.mark.parametrize(
    "script",
    [
        '<script type="math/tex" aria-hidden="true">z</script>',
        '<script type="math/tex" data-ad="1">z</script>',
        '<math aria-hidden="true"><mn>2</mn></math>',
        '<math aria-hidden="true"><mi>z</mi></math>',
        '<math data-ad="1"><mi>z</mi></math>',
        '<span aria-hidden="true">z</span>',
    ],
)
def test_a_formula_cleaning_drops_keeps_nothing_from_being_a_column(script: str) -> None:
    """T046 review round 7 F05: a TeX script cleaning drops (hidden, an advert) is no formula the page shows, nor is
    MathML it drops: the gutter it is in is a column all the same, its <pre> of numbers in it takes nothing, and the
    code beside the gutter is read. Round 8 F04: nor does what it says count, a letter in hidden MathML or in a hidden
    element (round 7 tried a number only: the letter kept the gutter from being a column, its code, 1, took the code
    beside it, 42, out, and 42 was lost)."""
    page = f'<article><p>前</p><div class="gutter"><pre>1</pre>{script}</div><pre class="line-numbers">42</pre>'
    page += "<p>后</p></article>"
    assert kinds(page) == [("paragraph", "前"), ("code", "42"), ("paragraph", "后")]


def test_each_item_of_code_is_a_line_of_its_own_read_once() -> None:
    """T046 review round 7 F06: each <li> of code is a line of its own text, the items in it lines of their own: no
    item's text is read again for the items around it (200 items, each in the one before, held 200 times the text of
    the innermost, past the text a block may have)."""
    assert codes("<pre><ol><li>a<ol><li>b</li></ol></li><li>c</li></ol></pre>") == [
        {"language": None, "code": "a\nb\nc"}
    ]
    deep = "<pre>" + "<ol><li>" * 200 + "a" * 2001 + "</li></ol>" * 200 + "</pre>"
    assert codes(deep) == [{"language": None, "code": "a" * 2001}]


@pytest.mark.parametrize("cell", ["<p>404</p>", "<ol><li>404</li></ol>", "<div><p>404</p></div>"])
def test_a_cell_of_code_with_a_paragraph_weighs_for_the_body_as_its_paragraph_did(cell: str) -> None:
    """T046 review round 8 F01: the <pre> step 0 makes for a cell classed code that holds a paragraph (a <p>, an <li>)
    is a paragraph where its table holds data, as the cell's paragraph was: with no article, the heading and the table
    are read, not the note beside them only (round 7 F03 took any cell with no <pre> for a cell of text). A cell of
    text, or one whose paragraph cleaning drops or no page shows, weighs nothing still."""
    page = f'<h1>状态码</h1><table><tr><td class="code">{cell}</td><td>Not Found</td></tr></table>'
    page += "<aside><p>注</p></aside>"
    assert kinds(page) == [("heading", "状态码"), ("table", "404\tNot Found"), ("paragraph", "注")]
    for text in (
        "404",
        '404<p aria-hidden="true">x</p>',
        "404<template><p>x</p></template>",
        "404<math><mtext><p>x</p></mtext></math>",
    ):
        assert kinds(page.replace(cell, text)) == [("paragraph", "注")], text


@pytest.mark.parametrize(("gutter", "cell"), [("td", "td"), ("td", 'td class="highlight"'), ("td", "th"), ("th", "td")])
def test_code_whose_gutter_cell_is_taken_out_weighs_as_the_highlighter_s(gutter: str, cell: str) -> None:
    """T046 review round 8 F02: code in a cell beside a gutter cell it takes out is a highlighter's (its table lays
    out the code), whatever its cell is classed, a header cell too, the gutter's or the code's: its <pre> is no
    paragraph of a layout table, and the page's heading, paragraphs and each example are read, not the first example
    only (round 6 asked the code cell to be classed code)."""
    end = cell.split()[0]
    numbers = f'<{gutter} class="gutter"><pre>1\n2</pre></{gutter}>'
    example = f"<table><tr>{numbers}<{cell}><pre>a = 1\nb = a + 1</pre></{end}></tr></table>"
    found = kinds(f"<h1>教程</h1>{example}<p>中间</p>{example}")
    assert found == [
        ("heading", "教程"),
        ("code", "a = 1\nb = a + 1"),
        ("paragraph", "中间"),
        ("code", "a = 1\nb = a + 1"),
    ]


def test_link_text_in_code_weighs_nothing_for_the_body() -> None:
    """T046 review round 8 F03: step 0's <pre> weighs what the page's did: no text in a link counts (its code is one
    string, and the link's text in it counted), so a link in an aside's code does not outweigh the article. An anchor
    with no href is no link: its text counts, as it did."""
    page = '<article><h1>标题</h1><p>正文</p></article><aside><pre><a href="/api">identifier</a></pre></aside>'
    assert kinds(page) == [("heading", "标题"), ("paragraph", "正文")]
    assert kinds(page.replace(' href="/api"', "")) == [("code", "identifier")]
    divided = '<div><h1>标题</h1><p>正文</p></div><div><pre><a href="/api">identifier</a></pre></div>'
    assert kinds(divided) == [("heading", "标题"), ("paragraph", "正文")]


@pytest.mark.parametrize(
    ("code", "found"),
    [
        ('<pre><a href="/api">identifier</a></pre>', [("paragraph", "正文一二"), ("paragraph", "正文三四")]),
        ('<pre>x<span aria-hidden="true">hidden-text-long</span></pre>', [("code", "xhidden-text-long")]),
        (
            '<pre><span class="copy">复制复制复制复制复制复制</span>x</pre>',
            [("paragraph", "正文一二"), ("paragraph", "正文三四")],
        ),
        ("<pre>x<template>hidden-text-long</template></pre>", [("paragraph", "正文一二"), ("paragraph", "正文三四")]),
        (
            '<table><tr><td class="code">x<span aria-hidden="true">hidden-text-long</span></td><td>y</td></tr></table>',
            [("paragraph", "正文一二"), ("paragraph", "正文三四")],
        ),
    ],
)
def test_code_weighs_for_the_page_what_the_page_s_container_did(code: str, found: list[tuple[str, str]]) -> None:
    """T046 review round 8 F03: what step 0's code counts in the page as a whole (whether the article holds half of
    its text) is what the page's container did: no link's text; in a <pre>, a hidden element's (step 2 keeps it in
    code, and it is code), none of what no page shows nor of its decoration (a copy button's: no content, step 0 takes
    it out); in a cell of code text, none of what step 2 drops there. The article holds half of the page's text when
    a link's text in the aside's code, a template's or a copy button's in it, or a hidden element's in a cell does not
    count, and is the body; else the note beside it was. With a hidden element's text in the aside's <pre>, the aside
    holds more."""
    page = "<article><div><p>正文一二</p></div><div><p>正文三四</p></div></article><div><p>旁注旁注旁注</p></div>"
    assert kinds(f"{page}<aside>{code}</aside>") == found


@pytest.mark.parametrize("wrapper", ["copy", ""])
def test_the_classes_around_lines_are_read_once_however_many_lines(
    monkeypatch: pytest.MonkeyPatch, wrapper: str
) -> None:
    """T046 review round 8 F05: finding a container's lines (whether it has code once its decoration is out, and its
    text) reads each element's classes as often for many lines as for one: each line read its ancestors' classes
    again, and an element with many classes around many lines, a decoration or not, took time as their product."""
    read: list[int] = []
    classes = code_blocks.classes

    def counted(tag: Any) -> list[str]:
        read.append(id(tag))
        return classes(tag)

    monkeypatch.setattr(code_blocks, "classes", counted)

    def most(lines: int) -> int:
        read.clear()
        many = " ".join([wrapper, *(f"c{n}" for n in range(50))])
        page = f'<pre><span class="{many}">' + '<span class="line">x</span>' * lines + "</span>a = 1</pre>"
        code = "a = 1" if wrapper else "\n".join(["x"] * lines)
        assert codes(page) == [{"language": None, "code": code}]
        return max(Counter(read).values())

    assert most(200) == most(1)


@pytest.mark.parametrize(
    ("pre", "found"),
    [
        ("<pre>JS<code></code><code></code></pre>", [("code", "42")]),
        ("<pre>JS<code> </code><code>\n</code></pre>", [("code", "42")]),
        ('<pre><code>x</code><code>y</code><span class="line"></span></pre>', [("code", "x\ny")]),
        ("<pre><code>x</code><code>y</code><ol><li></li></ol></pre>", [("code", "x\ny")]),
    ],
)
def test_a_container_of_codes_takes_a_column_only_with_code_in_them(pre: str, found: list[tuple[str, str]]) -> None:
    """T046 review round 8 F06: a container with more than one <code> right in it is read as those (text()), and
    whether it has code is told from them: a label beside empty ones is no code, and the numbers beside it stay code;
    codes with code take them out, an empty line or item beside them is no reason not to."""
    page = f'<article><p>前</p><pre class="line-numbers">42</pre>{pre}<p>后</p></article>'
    assert kinds(page) == [("paragraph", "前"), *found, ("paragraph", "后")]


@pytest.mark.parametrize(
    ("page", "found"),
    [
        ('<pre class="line-numbers"><span aria-hidden="true">x = </span>42</pre><pre>next</pre>', ["x = 42", "next"]),
        ('<div class="gutter"><pre><span aria-hidden="true">x</span>1</pre></div><pre>42</pre>', ["x1", "42"]),
        ('<div class="gutter"><span aria-hidden="true">x</span>1</div><pre>42</pre>', ["42"]),
    ],
)
def test_a_hidden_element_s_text_in_a_pre_is_code_whether_it_is_a_column(page: str, found: list[str]) -> None:
    """T046 closing check C-F01: what is hidden in a <pre> is code (step 2 keeps it there, ADR-056 point 3), so it
    counts in whether the <pre>, or a column around it, says nothing but numbers: the <pre> of `x = 42` is code, not a
    column the next code takes out, and a gutter whose <pre> says `x1` is none. One hidden outside a <pre> still does
    not count (review round 8 F04). The whole document (fix unit round 1 F07): no number is left as a paragraph."""
    assert kinds(f"<article><p>例</p>{page}</article>") == [("paragraph", "例"), *(("code", code) for code in found)]


@pytest.mark.parametrize(
    ("body", "cell", "found"),
    [
        ("正文", "404<p>注</p>", [("paragraph", "正文")]),
        ("正文正文", "<div><p>注注注</p></div><div><p>注注注</p></div>", [("paragraph", "正文正文")]),
        ("正文", "<div><p>注注注</p></div>", [("table", "注注注\t没有")]),
        ("正文正文", "<div><p>注注</p></div>" * 5, [("table", "注" * 10 + "\t没有")]),
    ],
)
def test_a_cell_of_code_s_paragraphs_weigh_for_the_body_what_they_did_on_the_page(
    body: str, cell: str, found: list[tuple[str, str]]
) -> None:
    """T046 closing check C-F02: the paragraphs of a cell of code in a table of data weigh what they did on the page,
    each its parent and half of it its parent's parent, not the cell's whole text (`404注` outweighed the body's
    `正文`), nor all of them on the cell (two <div>s of three characters each weighed the cell six). One in the cell
    still stands for it: where it outweighs the body, the table is read, from outside it, as a cell of text's is; and
    the cell weighs half of what each of its children's paragraphs did (five <div>s of two outweigh the body's four)."""
    page = f'<div><p>{body}</p></div><aside><table><tr><td class="code">{cell}</td><td>没有</td></tr></table></aside>'
    assert kinds(page) == found
    assert [kind for kind, _ in kinds(page.replace('<td class="code">', "<td>"))] == [kind for kind, _ in found]


@pytest.mark.parametrize(
    "pre",
    [
        "<pre>SQL<code></code><code></code></pre>",
        '<pre>SQL<span class="line"></span></pre>',
        "<pre>SQL<ol><li></li></ol></pre>",
        '<table><tr><td class="code"><p><math><mi>abcdef</mi></math></p><code>a</code><code>b</code></td>'
        "<td>x</td></tr></table>",
    ],
)
def test_what_step_0_leaves_out_of_code_weighs_nothing_for_the_body(pre: str) -> None:
    """T046 closing check C-F03: a container weighs for the body only the text step 0 reads of it as code: its
    <code>s (WeChat), its lines or its items, else all of it. Text beside them weighed for an empty <pre>, and an aside
    with nothing to read outweighed the article: nothing was read. In a cell, a paragraph and a formula beside its
    <code>s weigh nothing either (the cell was the body, its table read and not the article). What it reads still
    weighs."""
    assert kinds(f"<article><p>正文</p></article><aside>{pre}</aside>") == [("paragraph", "正文")]
    kept = "<pre>S<code>xyz</code><code>uvw</code></pre>"
    assert kinds(f"<article><p>正文</p></article><aside>{kept}</aside>") == [("code", "xyz\nuvw")]


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("td", ['<td class="code">', "<td>"])
def test_a_cell_of_code_s_paragraphs_weigh_where_they_were_on_the_page(first: bool, td: str) -> None:
    """T046 closing check C-F02: a cell of code's paragraphs weigh where they were on the page, so that between parts
    weighing alike the first in the page is the body, as with a cell of text: the table's, whole page read, when the
    table comes first; the paragraph after it alone when it comes first."""
    table = f"<table><tr>{td}<div><p>注注注</p></div></td><td>没有</td></tr></table>"
    note = "<div><p>正文正</p></div>"
    found = [("table", "注注注\t没有"), ("paragraph", "正文正")] if first else [("paragraph", "正文正")]
    assert kinds(table + note if first else note + table) == found


def test_a_cell_of_code_s_paragraphs_weigh_nothing_in_a_table_that_lays_out_the_page() -> None:
    """T046 closing check C-F02: a cell of code's paragraphs weigh as they did on the page in a table of data only; in
    one that lays out the page they weigh nothing, as its code does (review round 1 F02: else the cell is the body,
    its code alone read); a cell of text's paragraph there is the body."""
    page = '<div><p>正文</p></div><aside><table><tr><td class="code"><p>注注注</p></td></tr></table></aside>'
    assert kinds(page) == [("paragraph", "正文")]
    assert kinds(page.replace('<td class="code">', "<td>")) == [("paragraph", "注注注")]


FORMULA = '<math><semantics><mi>{0}</mi><annotation encoding="application/x-tex">{0}</annotation></semantics></math>'


@pytest.mark.parametrize(
    ("body", "cell", "found"),
    [
        ("<div><p>正文很长</p></div>", "<p>" + FORMULA.format("abc") + "</p>", [("paragraph", "正文很长")]),
        (
            "<article><div><p>正文一二</p></div><div><p>正文三四</p></div></article><div><p>旁注旁注旁注</p></div>",
            FORMULA.format("a"),
            [("paragraph", "正文一二"), ("paragraph", "正文三四")],
        ),
    ],
)
def test_a_formula_in_a_cell_of_code_weighs_once_as_step_3_reads_it(
    body: str, cell: str, found: list[tuple[str, str]]
) -> None:
    """T046 closing check C-F04: a formula in a cell of code (no <pre>) weighs its text as step 3 reads a formula, once
    (its TeX when the page gives it, ADR-057 point 4), not the text its MathML shows and its TeX each: as a paragraph
    of a table of data, the cell outweighed the body's `正文很长`; in the page as a whole, the article fell short of
    half of its text, and the note beside it was the body."""
    page = f'{body}<aside><table><tr><td class="code">{cell}</td><td>x</td></tr></table></aside>'
    assert kinds(page) == found


TEX = '<math><semantics><mi>{0}</mi><annotation encoding="application/x-tex">{1}</annotation></semantics></math>'


@pytest.mark.parametrize(
    ("body", "cell", "found"),
    [
        ("<div><p>正文</p></div>", "<p>" + TEX.format("x", "abc") + "</p>", [("table", "")]),
        (
            "<article><div><p>正文一二</p></div><div><p>正文三四</p></div></article>",
            TEX.format("x", "abcdefghij"),
            [("paragraph", "正文一二")],
        ),
    ],
)
def test_a_formula_in_a_cell_of_code_weighs_its_tex(body: str, cell: str, found: list[tuple[str, str]]) -> None:
    """T046 fix unit round 1 F06: a formula in a cell of code weighs once, and its TeX (`abc`), not the text its MathML
    shows (`x`): as a paragraph of a table of data the cell outweighs the body's `正文` (its code text aside, only the
    table being the body is asserted); in the page as a whole, its ten characters of TeX bring the article below half
    of the page's text (its `x`, or nothing, would not), and the article is not the body. As a cell of text."""
    page = f'{body}<aside><table><tr><td class="code">{cell}</td><td>y</td></tr></table></aside>'
    for each in (page, page.replace('<td class="code">', "<td>")):
        assert [(kind, text if kind != "table" else "") for kind, text in kinds(each)] == found


@pytest.mark.parametrize(
    ("link", "found"), [('<a href="/api">', [("paragraph", "正文")]), ("<a>", [("table", "abcdef\tx")])]
)
def test_a_cell_of_code_s_paragraphs_in_a_link_weigh_nothing(link: str, found: list[tuple[str, str]]) -> None:
    """T046 fix unit round 1 F01: a cell of code's paragraphs in a link (an <a> with an href around its table) weigh
    nothing for the body, as any text in a link (ADR-056 point 5) and as a cell of text's: the body is `正文`, not the
    table beside it. An anchor with no href is no link: the table is the body, as with a cell of text."""
    page = f'<div><p>正文</p></div><aside>{link}<table><tr><td class="code"><p>abcdef</p></td>'
    page += "<td>x</td></tr></table></a></aside>"
    assert kinds(page) == found
    assert kinds(page.replace('<td class="code">', "<td>")) == found


@pytest.mark.parametrize(
    "formula",
    [
        '<math><mi>x</mi><mi aria-hidden="true">abc</mi></math>',
        '<math><semantics><mi>x</mi><annotation encoding="application/x-tex" aria-hidden="true">abcdef</annotation>'
        "</semantics></math>",
        '<math><mi>x</mi><annotation encoding="application/x-tex"><span aria-hidden="true">abc</span></annotation>'
        "</math>",
        '<math><mi>x</mi><annotation encoding="application/x-tex"><script>abc</script></annotation></math>',
    ],
)
def test_what_step_2_drops_in_a_formula_in_a_cell_of_code_weighs_nothing(formula: str) -> None:
    """T046 fix unit round 1 F03: a formula in a cell of code weighs as step 3 reads it once step 2 has cleaned it: a
    hidden element's text, a hidden TeX, weigh nothing (the formula is `x`), as in a cell of text; the body is `正文`,
    not the table beside it. Round 2 F01: what step 2 drops in a TeX annotation (a hidden element, a script) neither:
    the annotation is blank once cleaned, and the formula weighs its text, `x`."""
    page = f'<div><p>正文</p></div><aside><table><tr><td class="code"><p>{formula}</p></td>'
    page += "<td>y</td></tr></table></aside>"
    assert kinds(page) == [("paragraph", "正文")]
    assert kinds(page.replace('<td class="code">', "<td>")) == [("paragraph", "正文")]


@pytest.mark.parametrize(
    ("body", "cell", "found"),
    [
        ("正文", '<p><math><mi class="line">abc</mi></math></p>', [("table", "abc\ty")]),
        ("正文", '<p class="line">abc</p>', [("table", "abc\ty")]),
        ("正文正", "<p><math><mi>abcdef</mi></math></p><code>z</code><code>w</code>", [("paragraph", "正文正")]),
        ("正文", '<p><math><mi class="line">a</mi><mi>bcde</mi></math></p>', [("paragraph", "正文")]),
    ],
)
def test_a_line_step_0_reads_in_a_formula_weighs_its_text(body: str, cell: str, found: list[tuple[str, str]]) -> None:
    """T046 fix unit round 1 F04: a line (an element a LINES class names) in a formula in a cell of code is what step 0
    reads of the cell, and weighs its text for the body: the table (`abc`) outweighs a body of `正文`, as with the line
    outside the formula. A formula step 0 does not read (the cell's code is its two <code>s, `zw`) weighs nothing: the
    body is `正文正`. Round 2 F04: the line weighs its own text, not the formula's: a line `a` in a formula `abcde`
    weighs 1, and the body is `正文`."""
    page = f'<div><p>{body}</p></div><aside><table><tr><td class="code">{cell}</td><td>y</td></tr></table></aside>'
    assert kinds(page) == found


@pytest.mark.parametrize(
    "cell",
    [
        '<math><mtext class="line"><p>abcdef</p></mtext></math>',
        '<span class="line">ab</span><math><mtext class="line"><p>abcdef</p></mtext></math>',
    ],
)
def test_a_paragraph_in_a_formula_step_0_reads_in_part_weighs_nothing(cell: str) -> None:
    """T046 fix unit round 1 F04: walking a formula for the lines step 0 reads in it, a paragraph in the formula (a <p>
    in its <mtext>) still gives no weight, as no paragraph in a formula does (ADR-068 point 1): the body is `正文`,
    not the table, as with a cell of text."""
    page = f'<div><p>正文</p></div><aside><table><tr><td class="code">{cell}</td><td>y</td></tr></table></aside>'
    assert kinds(page) == [("paragraph", "正文")]
    assert kinds(page.replace('<td class="code">', "<td>")) == [("paragraph", "正文")]


def test_a_cell_of_code_s_paragraphs_look_up_no_ancestors_for_a_formula(monkeypatch: pytest.MonkeyPatch) -> None:
    """T046 fix unit round 2 F03: weighing a cell of code's paragraphs (_code_score) tells whether each is in a formula
    as the walk passes it down, and looks up no ancestors for it: deep in the page, the ancestors extraction walks are
    as many for 200 paragraphs in the cell as for 50. Each paragraph looked up its ancestors for a formula, the
    paragraphs times the depth."""
    walked = [0]

    def counted(self: PageElement) -> Iterator[Tag]:
        parent = self.parent
        while parent is not None:
            walked[0] += 1
            yield parent
            parent = parent.parent

    monkeypatch.setattr(PageElement, "parents", property(counted))
    body = "正文" * 300

    def cost(paragraphs: int) -> int:
        walked[0] = 0
        cell = '<table><tr><td class="code">' + "<p>x</p>" * paragraphs + "</td><td>y</td></tr></table>"
        found = kinds("<div>" * 100 + cell + "</div>" * 100 + f"<p>{body}</p>")
        assert found == [("table", "x" * paragraphs + "\ty"), ("paragraph", body)]  # the page, read whole
        return walked[0]

    assert cost(200) == cost(50)


@pytest.mark.parametrize(
    "decoration",
    ["<button>复制</button>", '<span class="copy">复制</span>', '<span class="line-number">行</span>', ""],
)
def test_a_gutter_s_copy_button_does_not_keep_it_from_being_a_column(decoration: str) -> None:
    """T046 fix unit round 1 F02: what step 0 takes out of a <pre> as decoration (a copy button) is not what a gutter
    says: the gutter whose <pre> holds a copy button and `1` is a column, taken out with it, and the code beside it is
    `42`, as with no button. Counted, the gutter was code, and its `1` took the code `42` as its column. Round 2 F05:
    decoration by its class too (a `copy` class, a DECOR class), as step 0 takes it out."""
    page = f'<div class="gutter"><pre>{decoration}1</pre></div><pre class="line-numbers">42</pre>'
    assert kinds(f"<article><p>例</p>{page}</article>") == [("paragraph", "例"), ("code", "42")]


@pytest.mark.parametrize(
    ("gutter", "code"),
    [
        ('<span aria-hidden="true">x</span><span class="line">1</span>', "42"),
        ('<span aria-hidden="true">x</span><code>1</code><code>2</code>', "42"),
        ('<span aria-hidden="true">x</span><ol><li>1</li></ol>', "42"),
        ('<span class="copy"><span class="line">x</span></span>1', "42"),
        ('<span aria-hidden="true">x</span><span class="line">1a</span>', "1a"),
    ],
)
def test_what_step_0_does_not_read_of_a_gutter_s_pre_does_not_keep_it_from_being_a_column(
    gutter: str, code: str
) -> None:
    """T046 fix unit round 2 F02: in a gutter's <pre>, what a gutter says is what step 0 reads of the <pre> as code
    (its lines, its direct <code>s, its items): a hidden letter beside them, which step 0 leaves out, keeps it no less
    a column; the gutter is taken out, and the code beside it is `42`. Counted, the gutter was code, step 0 read its
    lines alone, and their `1` took the code `42` as its column. Round 3 F05: its decoration out first, as step 0
    takes it out: a line in a copy button is none, and the gutter says `1`; and what it reads is read: lines that say a
    letter are code, the gutter is no column, and the line-number <pre> beside it, all numbers, is its column."""
    page = f'<div class="gutter"><pre>{gutter}</pre></div><pre class="line-numbers">42</pre>'
    page = f"<article><p>例</p>{page}</article>"
    assert kinds(page) == [("paragraph", "例"), ("code", code)]


def test_a_pre_in_a_line_number_pre_is_its_code_for_the_column() -> None:
    """T046 fix unit round 3 F01: a <pre> in a <pre> is the outer one's code (ADR-068 point 1), and what a line-number
    <pre> says is what step 0 reads of the outer one: all its text, `x12`, a <pre>'s two <code>s in it not chosen
    again. Read by them, it said `12`, was taken for a column, and the code after it took it out."""
    page = '<article><pre class="line-numbers"><pre>x<code>1</code><code>2</code></pre></pre><pre>next</pre></article>'
    assert kinds(page) == [("code", "x12"), ("code", "next")]


def test_a_gutter_s_nested_items_and_pres_are_each_read_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """T046 fix unit round 3 F02: what a gutter says is read once, whatever its depth: its <pre>'s items each their
    own text (as _item reads them), a <pre> in one its code, its items not chosen again. Each item was walked with the
    items in it, then each of those again, and each <pre> chose its items again: a gutter of <pre>s and items 12 deep
    said its one `1` 2048 times, 8 times at 4 deep."""
    strings = code_blocks._strings
    said = [0]

    def counted(tag: Tag, **kwargs: Any) -> Iterator[str]:
        for found in strings(tag, **kwargs):
            said[0] += kwargs.get("dropped") is not None and found == "1"
            yield found

    monkeypatch.setattr(code_blocks, "_strings", counted)

    def cost(depth: int) -> int:
        said[0] = 0
        gutter = "<pre><ol><li>" * depth + "1" + "</li></ol></pre>" * depth
        page = f'<article><p>例</p><div class="gutter">{gutter}</div><pre class="line-numbers">42</pre></article>'
        assert kinds(page) == [("paragraph", "例"), ("code", "42")]
        return said[0]

    assert cost(12) == cost(4)


@pytest.mark.parametrize(
    ("formula", "kind"),
    [
        (
            '<math><mi>abc</mi><annotation encoding="application/x-tex">x<pre><span aria-hidden="true">def</span>'
            "</pre></annotation></math>",
            "table",
        ),
        (
            '<math><mi>abc</mi><annotation encoding="application/x-tex">x<pre><script>def</script></pre></annotation>'
            "</math>",
            "paragraph",
        ),
        ('<math><mi>a</mi><mtext><pre><span aria-hidden="true">bcd</span></pre></mtext></math>', "table"),
        (
            '<math><mi>a</mi><mtext><pre><annotation encoding="application/x-tex"><span aria-hidden="true">bcd</span>'
            "</annotation></pre></mtext></math>",
            "table",
        ),
        ('<math><mtext class="line"><pre><span aria-hidden="true">abc</span></pre></mtext></math>', "table"),
        (
            '<math><mi>abc</mi><annotation encoding="application/x-tex"><span aria-hidden="true">zz</span>'
            "</annotation></math>",
            "table",
        ),
        (
            '<math><mi>x</mi><annotation encoding="application/x-tex"><span aria-hidden="true">zz</span></annotation>'
            '<annotation encoding="application/x-tex">defg</annotation></math>',
            "table",
        ),
    ],
)
def test_a_formula_in_a_cell_of_code_weighs_what_step_2_keeps_of_it(formula: str, kind: str) -> None:
    """T046 fix unit round 3 F03: in a cell of code, a formula weighs as step 3 reads it once step 2 has cleaned it,
    and in a <pre>, step 2 keeps all but what holds none of a page's content: a hidden `def` in a <pre> in its TeX
    weighs (`xdef`, 4), and the table outweighs `正文`, as with a plain cell; a script there does not (`x`, 1); a
    hidden `bcd` in a <pre> in its MathML weighs too (`abcd`), in its TeX in a <pre> too (`bcd`), and in a <pre> in a
    line step 0 reads in the formula (`abc`). Round 3 F04: a TeX step 2 leaves blank, the formula weighs its text as
    shown (`abc`, 3: the table), or its next TeX (`defg`, 4: the table, not `x`)."""
    page = f'<div><p>正文</p></div><aside><table><tr><td class="code"><p>{formula}</p></td>'
    page += "<td>y</td></tr></table></aside>"
    assert [found for found, _ in kinds(page)] == [kind]
    assert [found for found, _ in kinds(page.replace('<td class="code">', "<td>"))] == [kind]
