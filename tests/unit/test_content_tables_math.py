"""Tables and math cleaned into blocks (T007 slice 4, ADR-057; docs/10 section 2): a table of data is one frozen block
of cells, a table that lays out the page is read as containers, math keeps its TeX and the page's MathML. Every page
cleaned here is checked as a Canonical AST (canonical.checked)."""

from typing import Any

import pytest

from app.content import canonical
from app.content import extract as extracting
from app.content.canonical import Invalid

URL = "https://e.org/post/1"


def cleaned(html: str) -> list[dict[str, Any]]:
    found = extracting.extract(html, URL)
    source = {"kind": "manual", "url": URL, "captured_at": "2026-12-08T09:00:00Z"}
    canonical.checked({"schema_version": "1.0", "title": found["title"], "language": found["language"],
                       "source": source, "blocks": found["blocks"]})  # fmt: skip
    blocks: list[dict[str, Any]] = found["blocks"]
    return blocks


def table(html: str) -> dict[str, Any]:
    found = [block for block in cleaned(html) if block["type"] == "table"]
    assert len(found) == 1
    return found[0]


def cells(html: str) -> list[list[str]]:
    return [[cell["text"] for cell in row] for row in table(html)["attrs"]["cells"]]


def test_a_table_of_data_is_one_block_of_its_cells() -> None:
    block = table(
        "<table><caption> 速度 \n对比 </caption><thead><tr><th>库<th colspan=2>QPS</thead>"
        "<tbody><tr><td><a href='/pg'>pgvector</a><td>3.2<td rowspan=2>k</tbody></table>"
    )
    assert block["text"] == "库\tQPS\npgvector\t3.2\tk"
    assert block["attrs"] == {
        "caption": "速度 对比",
        "cells": [
            [{"text": "库", "header": True}, {"text": "QPS", "header": True, "colspan": 2}],
            [
                {"text": "pgvector", "header": False,
                 "marks": [{"type": "link", "start": 0, "end": 8, "href": "https://e.org/pg"}]},
                {"text": "3.2", "header": False},
                {"text": "k", "header": False, "rowspan": 2},
            ],
        ],
    }  # fmt: skip


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<table><tr><td>a<td>b<tr><td>c<td>d</table>", [["a", "b"], ["c", "d"]]),  # ends a browser implies
        ("<table><td>a</td> <td>b</td><tr><td>c</td></tr><td>d</table>", [["a", "b"], ["c"], ["d"]]),
        ("<table><tbody><td>a<td>b</tbody><tfoot><tr><td>f<td>g</tfoot></table>", [["a", "b"], ["f", "g"]]),
        ("<table><tr></tr><tr><td>a<td>b</table>", [["a", "b"]]),
    ],
)
def test_rows_and_cells_are_as_a_browser_builds_them(html: str, expected: list[list[str]]) -> None:
    assert cells(html) == expected


def test_what_is_in_a_table_but_in_no_cell_comes_before_it() -> None:
    blocks = cleaned("<table><tr><td>a<td>b</tr><p>note</p>loose<colgroup><col></colgroup></table>")
    assert [(b["type"], b["text"]) for b in blocks] == [("paragraph", "note"), ("paragraph", "loose"),
                                                        ("table", "a\tb")]  # fmt: skip
    assert cleaned("<table><caption>c</caption><tr></tr></table>") == []


@pytest.mark.parametrize(
    ("name", "value", "span"),
    [("colspan", "2", 2), ("colspan", " 3 ", 3), ("colspan", "1", None), ("colspan", "0", None),
     ("colspan", "x", None), ("colspan", "2px", None), ("colspan", "٢", None), ("colspan", "5000", 1000),
     ("rowspan", "2", 2), ("rowspan", "70000", 65_534), ("rowspan", "0", None)],
)  # fmt: skip
def test_a_span_is_kept_when_it_is_one_a_browser_reads(name: str, value: str, span: int | None) -> None:
    entry = table(f"<table><tr><td {name}='{value}'>a<td>b</table>")["attrs"]["cells"][0][0]
    assert entry.get(name) == span


@pytest.mark.parametrize(
    ("cell", "text", "marks"),
    [
        ("<p>one</p><p>two</p>", "one\ntwo", []),
        ("a<br>b", "a\nb", []),
        ("<ul><li>a<li>b</ul>", "a\nb", []),
        ("<pre>x\n  y</pre>", "x\n  y", [{"type": "code", "start": 0, "end": 5}]),
        ("<img src=/yes.png alt=' ✓ \n  yes '>", "✓ yes", []),
        ("<p> 10<sup>3</sup> </p>", "103", [{"type": "sup", "start": 2, "end": 3}]),
    ],
)
def test_a_cell_s_text_keeps_its_lines_code_and_images_as_text(cell: str, text: str, marks: list[Any]) -> None:
    entry = table(f"<table><tr><td>{cell}<td>b</table>")["attrs"]["cells"][0][0]
    assert (entry["text"], entry.get("marks", [])) == (text, marks)


BODY = "<p>" + "正文的一段话，" * 40 + "</p>"  # the page's body around the table


@pytest.mark.parametrize(
    ("cell", "text", "marks"),
    [
        ("<a href='/a'><pre>    x</pre>note</a>", "    xnote",
         [{"type": "link", "start": 0, "end": 9, "href": "https://e.org/a"}, {"type": "code", "start": 0, "end": 5}]),
        ("<del><pre>  y</pre>z</del>", "  yz",
         [{"type": "del", "start": 0, "end": 4}, {"type": "code", "start": 0, "end": 3}]),
        ("<a href='/a'><pre>    x</pre></a>", "    x",
         [{"type": "link", "start": 0, "end": 5, "href": "https://e.org/a"}, {"type": "code", "start": 0, "end": 5}]),
    ],
)  # fmt: skip
def test_a_mark_around_a_cell_s_code_holds_it_with_its_spaces(cell: str, text: str, marks: list[Any]) -> None:
    """ADR-083 point 3 (closing check C-02, its re-check RC-01): a cell's <pre> keeps its indents, and a mark around it
    (a link, a deletion) is trimmed only of the spaces outside it: it still holds the code, the marks nest (a reader
    shows marks that nest or are apart, not ones that cross); one over the same text holds the code too."""
    row = f"<tr><td>{cell}</td><td>b</td></tr>"
    html = f"<article>{BODY}<table><tr><th>h</th><th>i</th></tr>{row}</table>{BODY}</article>"
    entry = table(html)["attrs"]["cells"][1][0]
    assert (entry["text"], entry.get("marks", [])) == (text, marks)


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<table role=presentation><tr><td>a<td>b</table>", [("paragraph", "a"), ("paragraph", "b")]),
        ("<table role=NONE><tr><td>a<td>b</table>", [("paragraph", "a"), ("paragraph", "b")]),
        ("<table><tr><td><pre>only</pre></table>", [("code", "only")]),  # one cell: a box around content
        ("<table><tr><td><table><tr><td>x<td>y</table><td>b</table>",
         [("table", "x\ty"), ("paragraph", "b")]),
        ("<table><tr><td><h3>T</h3>body<td>b</table>", [("heading", "T"), ("paragraph", "body"), ("paragraph", "b")]),
        ("<table><tr><td>" + "w" * (extracting.LAYOUT_TEXT + 1) + "<td>b</table>",
         [("paragraph", "w" * (extracting.LAYOUT_TEXT + 1)), ("paragraph", "b")]),
        ("<table><tr><td>" + "w" * extracting.LAYOUT_TEXT + "<td>b</table>",
         [("table", "w" * extracting.LAYOUT_TEXT + "\tb")]),
    ],
)  # fmt: skip
def test_a_table_that_lays_out_the_page_is_read_as_containers(html: str, expected: list[Any]) -> None:
    assert [(b["type"], b["text"]) for b in cleaned(html)] == expected


def test_a_cell_is_the_body_only_in_a_table_that_lays_out_the_page() -> None:
    data = cleaned("<h1>T</h1><table><tr><td><p>one</p><p>two</p></td><td><pre>a</pre></td></tr></table>")
    assert [(b["type"], b["text"]) for b in data] == [("heading", "T"), ("table", "one\ntwo\ta")]
    layout = cleaned("<table><tr><td><a href=/>nav</a></td><td><p>" + "text " * 300 + "</p><p>more</p></td></table>")
    assert [b["text"] for b in layout] == [("text " * 300).strip(), "more"]


KATEX = ('<span class="katex"><span class="katex-mathml"><math><semantics><mi>a</mi>'
         '<annotation encoding="Application/X-TeX">{tex}</annotation></semantics></math></span>'
         '<span class="katex-html" aria-hidden="true">rendered</span></span>')  # fmt: skip


def test_display_math_is_a_block_of_its_tex_with_the_page_s_mathml() -> None:
    blocks = cleaned(
        f'<p>before</p><div><span class="katex-display">{KATEX.format(tex=" \\frac{1}{2}\n+ x ")}</span></div>'
    )
    assert [(b["type"], b["text"]) for b in blocks] == [("paragraph", "before"), ("math", "\\frac{1}{2}\n+ x")]
    math = blocks[1]
    assert math["attrs"] == {
        "notation": "tex",
        "mathml": '<math display="block"><semantics><mi>a</mi><annotation encoding="Application/X-TeX"> \\frac{1}{2}'
                  "\n+ x </annotation></semantics></math>",
    }  # fmt: skip
    assert math["origin"]["locator"] == "div > span"  # where the page had it


def test_math_with_no_tex_is_its_text_as_shown() -> None:
    math = cleaned(
        '<math display="BLOCK"><mi>x</mi>\n <mo>+</mo><mn>1</mn>'
        '<annotation encoding="text/x-maple">x plus 1</annotation><annotation-xml>y</annotation-xml></math>'
    )[0]
    assert (math["type"], math["text"], math["attrs"]["notation"]) == ("math", "x +1", "text")
    assert math["attrs"]["mathml"].startswith('<math display="BLOCK"><mi>x</mi>')
    assert cleaned('<math display="block"><annotation encoding="text/x-maple">m</annotation></math>') == []


UNSAFE_MATH = (
    '<math display="block" onclick="send(1)" style="color:red" href="javascript:send(2)">'
    '<mi xlink:href="https://e.org/x" ONMOUSEOVER="send(3)" mathvariant="bold">x</mi>'
    '<mo src="https://e.org/i.png">+</mo><mn altimg="i.png" definitionURL="https://e.org/d" Style="x">1</mn></math>'
)


def test_the_page_s_mathml_keeps_nothing_it_could_run_or_reach() -> None:
    """ADR-084 point 6 (R1-02): its handlers, styles and addresses are not kept, in a block or a mark; the rest as
    written."""
    math = cleaned(UNSAFE_MATH)[0]
    assert math["attrs"]["mathml"] == '<math display="block"><mi mathvariant="bold">x</mi><mo>+</mo><mn>1</mn></math>'
    inline = UNSAFE_MATH.replace(' display="block"', "")
    [mark] = cleaned(f"<p>设 {inline} 为正</p>")[0]["attrs"]["marks"]
    assert mark["mathml"] == '<math><mi mathvariant="bold">x</mi><mo>+</mo><mn>1</mn></math>'


def test_inline_math_is_marked_in_its_paragraph() -> None:
    paragraph = cleaned(f"<p>设 {KATEX.format(tex='a^2  +b')} 为正</p>")[0]
    assert paragraph["text"] == "设 a^2 +b 为正"
    [mark] = paragraph["attrs"]["marks"]
    assert {k: v for k, v in mark.items() if k != "mathml"} == {"type": "math", "start": 2, "end": 8, "notation": "tex"}
    assert mark["mathml"].startswith("<math><semantics><mi>a</mi>")
    shown = cleaned("<p>x <math><mi>y</mi><mo>=</mo><mn>2</mn></math>.</p>")[0]
    assert (shown["text"], shown["attrs"]["marks"][0]["notation"]) == ("x y=2.", "text")


def test_math_a_page_writes_as_a_tex_script_keeps_its_tex_only() -> None:
    blocks = cleaned(
        '<div><p>m <script type="math/tex">x_1</script> and</p>'
        '<script type="math/tex; mode=display">E=mc^2</script><script>no()</script>'
        '<script type="text/javascript">no()</script><script type="application/ld+json">{}</script></div>'
    )
    assert [(b["type"], b["text"]) for b in blocks] == [("paragraph", "m x_1 and"), ("math", "E=mc^2")]
    assert blocks[0]["attrs"]["marks"] == [{"type": "math", "start": 2, "end": 5, "notation": "tex"}]
    assert blocks[1]["attrs"] == {"notation": "tex"}
    assert blocks[1]["origin"]["locator"] == "div > script:nth-of-type(1)"  # where the page had it


def test_mathml_past_a_block_s_bound_is_refused_not_cut_short() -> None:
    huge = "<mi>x</mi>" * (extracting.TEXT_MAX // 10)
    for html in (f"<math display=block>{huge}</math>", f"<p>a <math>{huge}</math></p>"):
        with pytest.raises(Invalid) as caught:
            extracting.extract(html, URL)
        assert caught.value.code == "AST_LIMIT_EXCEEDED"


def mathml_written(page: str, where: str) -> str:
    """The MathML written for the one formula on `page`: its block's (a block), or that of the math mark over it in
    the one paragraph it is in (a paragraph: a formula in a sentence stays in it, ADR-057, though HTML in it holds an
    image or a table; extract review R7-03)."""
    found = cleaned(page)
    if where == "a block":
        assert [b["type"] for b in found] == ["math"]
        return str(found[0]["attrs"]["mathml"])
    (paragraph,) = found
    [mark] = paragraph["attrs"]["marks"]
    assert (paragraph["type"], mark["type"], mark["start"]) == ("paragraph", "math", 2)
    assert (paragraph["text"][:2], paragraph["text"][mark["end"] :]) == ("设 ", " 为正")
    return str(mark["mathml"])


ADDRESSED_MATH = (
    '<math display="block"><semantics><mrow><mi mathvariant="bold">x</mi><mo>+</mo>'
    '<mtext><img srcset="https://e.org/a.png 1x" lowsrc="https://e.org/b.png" alt="a"></mtext></mrow>'
    '<annotation-xml encoding="text/html"><img srcset="https://e.org/c.png 2x" data-src="https://e.org/d.png">'
    '<a ping="https://e.org/p" xml:base="https://e.org/">y</a></annotation-xml></semantics></math>'
)
INLINE_MATH = ADDRESSED_MATH.replace(' display="block"', "")


@pytest.mark.parametrize("where", ["a block", "a paragraph"])
def test_the_page_s_mathml_keeps_only_what_mathml_shows_a_formula_with(where: str) -> None:
    """ADR-084 point 6 (extract review R2-08): an attribute is kept only when MathML shows a formula with it
    (MATH_KEPT): HTML in it (an image in mtext or annotation-xml, a link) keeps no address under any name, srcset
    among them; the rest as written."""
    page = ADDRESSED_MATH if where == "a block" else f"<p>设 {INLINE_MATH} 为正</p>"
    mathml = mathml_written(page, where)
    assert "e.org" not in mathml
    assert '<mi mathvariant="bold">x</mi>' in mathml
    assert '<annotation-xml encoding="text/html">' in mathml


def test_the_page_s_mathml_keeps_what_picks_and_lays_out_the_expression_shown() -> None:
    """ADR-084 point 6 (extract review R3-04): what picks the expression a formula shows (maction's actiontype and
    selection) and lays its table out (mtable's columnwidth) are MathML's own, kept as written."""
    page = (
        '<math display="block"><maction actiontype="toggle" selection="2"><mi>a</mi><mi>b</mi></maction>'
        '<mtable columnwidth="2em auto"><mtr><mtd><mn>1</mn></mtd><mtd><mn>2</mn></mtd></mtr></mtable></math>'
    )
    (mathml,) = [b["attrs"]["mathml"] for b in canonical.walk(cleaned(page)) if b["type"] == "math"]
    assert '<maction actiontype="toggle" selection="2">' in mathml
    assert '<mtable columnwidth="2em auto">' in mathml


def test_a_control_named_as_katex_s_display_math_is_dropped_with_its_formula() -> None:
    """ADR-084 point 6 (extract review round 3, a follow-up): KaTeX's display math is taken as a formula, but not a
    control (a button) whose class names it: cleaning drops that, and what it holds with it."""
    found = cleaned('<p>前</p><button class="katex-display"><math><mi>HIDDEN</mi></math></button><p>后</p>')
    assert [b["type"] for b in found] == ["paragraph", "paragraph"]
    assert "HIDDEN" not in str(found)


@pytest.mark.parametrize("where", ["a block", "a paragraph"])
def test_html_in_a_page_s_mathml_keeps_no_attribute_though_mathml_has_one_so_named(where: str) -> None:
    """ADR-084 point 6 (extract review R4-01, R5-03): MATH_KEPT is MathML's own: a MathML element keeps them (mstyle's
    deprecated background, a color), HTML in the formula keeps none, its background (an image's address) among them:
    annotation-xml's table, and what a browser takes as HTML though MathML has its name, an mstyle in annotation-xml
    whose encoding is HTML, in HTML there (a table's cell) or in a token element (mtext)."""
    math = (
        '<math display="block"><semantics><mrow><mstyle background="#eeeeee"><mi>x</mi></mstyle>'
        '<mtext><mstyle background="https://e.org/m.png">w</mstyle></mtext></mrow>'
        '<annotation-xml encoding="TEXT/HTML"><table background="https://e.org/t.png"><tr>'
        '<td background="https://e.org/c.png"><mstyle background="https://e.org/d.png">y</mstyle></td></tr></table>'
        '<mstyle background="https://e.org/s.png" mathcolor="red">z</mstyle></annotation-xml></semantics></math>'
    )
    page = math if where == "a block" else f"<p>设 {math.replace(' display="block"', '')} 为正</p>"
    mathml = mathml_written(page, where)
    assert "e.org" not in mathml
    assert '<mstyle background="#eeeeee">' in mathml
    assert "<table><tr><td><mstyle>y</mstyle></td></tr></table>" in mathml
    assert ("<mtext><mstyle>w</mstyle></mtext>" in mathml, "<mstyle>z</mstyle>" in mathml) == (True, True)


def test_a_formula_in_html_in_a_formula_keeps_mathml_s_attributes() -> None:
    """ADR-084 point 6 (extract review R6-02): a <math> in HTML a formula holds (in mtext, or in annotation-xml whose
    encoding is HTML) is MathML again, as a browser parses it: its elements keep MathML's attributes (a double-struck
    R), the HTML around it none."""
    found = cleaned(
        '<math display="block"><semantics><mrow><mi>x</mi><mtext><span title="t" style="color:red"><math>'
        '<mi mathvariant="double-struck">R</mi></math></span></mtext></mrow><annotation-xml encoding="text/html">'
        '<div title="d"><math><mi mathvariant="bold">v</mi></math></div></annotation-xml></semantics></math>'
    )
    (mathml,) = [b["attrs"]["mathml"] for b in found if b["type"] == "math"]
    assert '<mtext><span><math><mi mathvariant="double-struck">R</mi></math></span></mtext>' in mathml
    assert '<div><math><mi mathvariant="bold">v</mi></math></div>' in mathml


def test_a_glyph_s_alternative_text_and_an_annotation_s_dictionary_are_kept() -> None:
    """ADR-084 point 6 (extract review R5-04): MathML 3's attributes kept include mglyph's alt (its src, an address,
    goes) and an annotation's cd and name (its src goes)."""
    found = cleaned(
        '<math display="block"><semantics><mrow><mi>x</mi><mi><mglyph src="https://e.org/g.png" alt="fraktur-A"'
        ' width="1em"></mglyph></mi></mrow><annotation encoding="text/plain" cd="arith1" name="plus"'
        ' src="https://e.org/a">x+A</annotation></semantics></math>'
    )
    (mathml,) = [b["attrs"]["mathml"] for b in found if b["type"] == "math"]
    assert "e.org" not in mathml
    assert ('alt="fraktur-A"' in mathml, 'width="1em"' in mathml) == (True, True)
    assert ('cd="arith1"' in mathml, 'name="plus"' in mathml, 'encoding="text/plain"' in mathml) == (True, True, True)


def test_katex_s_display_math_is_the_formula_it_shows_not_one_in_a_control_in_it() -> None:
    """ADR-084 point 6 (extract review R4-02): KaTeX's display math is the first formula in it that is shown: one in
    a control inside it (a button) is dropped with the control, and the one after it is the block."""
    found = cleaned(
        '<p>前</p><div class="katex-display"><button><math><mi>HIDDEN</mi></math></button>'
        f"{KATEX.format(tex='SHOWN')}</div><p>后</p>"
    )
    assert [(b["type"], b["text"]) for b in found] == [("paragraph", "前"), ("math", "SHOWN"), ("paragraph", "后")]
    assert "HIDDEN" not in str(found)
