"""Code made whole before a page is cleaned (T046, ADR-068; docs/36): the contract's vectors and the tutorial page as
the product's extractor reads them, char for char; a result written out again as a plain block reads the same; no
cleaning step reaches into code; a model's operations change none of it but its language."""

import html
import json
from collections.abc import Mapping
from typing import Any

import pytest
from conftest import ROOT
from test_content_structure import document, run

from app.content import canonical, fidelity, structure
from app.content import extract as extracting

VECTORS = json.loads((ROOT / "contracts" / "vectors" / "code_block.json").read_text(encoding="utf-8"))["cases"]
TUTORIAL = ROOT / "fixtures" / "code_blocks" / "tutorial_page.html"
EXPECTED = json.loads((ROOT / "fixtures" / "code_blocks" / "tutorial_page.expected.json").read_text(encoding="utf-8"))


def blocks(page: str) -> list[Mapping[str, Any]]:
    return list(canonical.walk(extracting.extract(page, "https://blog.example/post")["blocks"]))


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
    ],
)
def test_cleaning_never_reaches_into_code(page: str, code: str) -> None:
    found = extracting.extract(page, "https://blog.example/post")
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


@pytest.mark.parametrize(
    "control",
    ["<textarea>WRITTEN</textarea>", "<select><option>CHOSEN</option></select>",
     "<datalist><option>LISTED</option></datalist>", "<input value='TYPED'>", "<button>PRESSED</button>",
     "<output name='total'>COMPUTED</output>"],
)  # fmt: skip
def test_what_a_form_s_control_holds_is_no_code(control: str) -> None:
    """ADR-084 point 6 (R1-02): code is made whole before the page is cleaned, so a control in it would give it what
    was typed in or chosen: none of that is read, nor what an output shows, worked out from it (extract review
    R5-01)."""
    assert codes(f"<pre>x = 1\n{control}y = 2</pre>") == [{"language": None, "code": "x = 1\ny = 2"}]


@pytest.mark.parametrize(
    "page",
    [
        "<pre><textarea class='line'>WRITTEN</textarea><span class='line'>x = 1</span>"
        "<span class='line'>y = 2</span></pre>",
        "<pre><select><option class='line'>CHOSEN</option></select><span class='line'>x = 1</span>"
        "<span class='line'>y = 2</span></pre>",
        "<pre><ol><li>x = 1</li><li>y = 2</li></ol><select><li>CHOSEN</li></select></pre>",
        "<pre><span class='line'>x = 1</span><template><span class='line'>HIDDEN</span></template>"
        "<span class='line'>y = 2</span></pre>",
    ],
)
def test_a_line_of_code_in_a_form_s_control_is_none(page: str) -> None:
    """ADR-084 point 6 (extract review R1-01): code read line by line takes its lines from the whole block (a LINES
    class, an <li>): one that is a form's control, or in one, or in what no page shows, is no line, as its text is none
    when the block is read from the top."""
    assert codes(page) == [{"language": None, "code": "x = 1\ny = 2"}]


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


UNREAD = ["noscript", "iframe", "object", "applet", "video", "audio", "canvas", "svg", "dialog", "frameset",
          "noembed", "noframes"]  # fmt: skip


@pytest.mark.parametrize("element", UNREAD)
@pytest.mark.parametrize(
    "page",
    [
        "<pre>x = 1\n<{0}>HIDDEN</{0}>y = 2</pre>",
        "<pre><span class='line'>x = 1</span><{0}><span class='line'>HIDDEN</span></{0}>"
        "<span class='line'>y = 2</span></pre>",
        "<pre><ol><li>x = 1</li><li>y = 2</li></ol><{0}><li>HIDDEN</li></{0}></pre>",
    ],
)
def test_what_cleaning_drops_is_no_code(element: str, page: str) -> None:
    """ADR-084 point 6 (extract review R2-02): code is made whole before the page is cleaned, and its text replaces it,
    so it reads nothing the page does not show as text, which cleaning drops (a frame's, an object's or a medium's
    fallback, noembed's and noframes' among them: extract review R3-05; a graphic's, a dialog's): read from the top,
    or line by line (a LINES class, an <li>). Navigation is shown, and stays code (ADR-068:
    test_cleaning_never_reaches_into_code)."""
    assert codes(page.format(element)) == [{"language": None, "code": "x = 1\ny = 2"}]
