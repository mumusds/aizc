"""Tables and math cleaned into blocks (T007 slice 4, ADR-057; docs/10 section 2): a table of data is one frozen block
of cells, a table that lays out the page is read as containers, math keeps its TeX and the page's MathML. Every page
cleaned here is checked as a Canonical AST (canonical.checked)."""

import bisect
import itertools
import json
import re
import sys
from types import CodeType
from typing import Any

import pytest
from bs4 import BeautifulSoup, Tag

from app.content import canonical
from app.content import extract as extracting
from app.content.canonical import Invalid

URL = "https://e.org/post/1"


def extracted(html: str) -> dict[str, Any]:
    """The whole result, its blocks checked as a Canonical AST."""
    found: dict[str, Any] = extracting.extract(html, URL)
    source = {"kind": "manual", "url": URL, "captured_at": "2026-12-08T09:00:00Z"}
    canonical.checked({"schema_version": "1.0", "title": found["title"], "language": found["language"],
                       "source": source, "blocks": found["blocks"]})  # fmt: skip
    return found


def cleaned(html: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = extracted(html)["blocks"]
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
        "<tbody><tr><td><a href='/pg'>pgvector</a><td>3.2<td rowspan=2>k<tr><td>pg<td>2.9</tbody></table>"
    )
    assert block["text"] == "库\tQPS\npgvector\t3.2\tk\npg\t2.9"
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
            [{"text": "pg", "header": False}, {"text": "2.9", "header": False}],
        ],
    }  # fmt: skip


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<table><tr><td>a<td>b<tr><td>c<td>d</table>", [["a", "b"], ["c", "d"]]),  # ends a browser implies
        ("<table><td>a</td> <td>b</td><tr><td>c</td></tr><td>d</table>", [["a", "b"], ["c"], ["d"]]),
        ("<table><tbody><td>a<td>b</tbody><tfoot><tr><td>f<td>g</tfoot></table>", [["a", "b"], ["f", "g"]]),
        ("<table><tr></tr><tr><td>a<td>b</table>", [["a", "b"]]),
        ("<table><thead><th>A<th>B</thead><tbody><td>1<td>2</tbody></table>", [["A", "B"], ["1", "2"]]),
        ("<table><tbody><td>a</tbody><tbody><td>b</tbody></table>", [["a"], ["b"]]),
        ("<table><td>a</td><tbody><td>b</tbody><td>c</table>", [["a"], ["b"], ["c"]]),  # a group ends a row
        ("<table><tbody><tr><td>1<td>2<tbody><tr><td>3<td>4</table>", [["1", "2"], ["3", "4"]]),  # a group ends one
        ("<table><td>A</td><!-- note --><td>B</td></table>", [["A", "B"]]),  # a comment ends no row
        ("<table><td>A</td><p>note</p><td>B</td></table>", [["A", "B"]]),  # nor what is shown before the table
        ("<table><td>a</td><caption>c</caption><td>b</td></table>", [["a"], ["b"]]),  # a caption ends one
        ("<table><td>a</td><colgroup></colgroup><td>b</td></table>", [["a"], ["b"]]),  # so do columns
        ("<table><colgroup><col><col><tbody><tr><td>a<td>b</tbody></table>", [["a", "b"]]),  # columns left open
        ("<table><colgroup><col><tr><td>a<td>b</table>", [["a", "b"]]),
        ("<table><colgroup><col><td>a<td>b</table>", [["a", "b"]]),
        ("<table><tbody><td>a</td><caption>c</caption><td>b</td></tbody></table>", [["a"], ["b"]]),  # in a group
        ("<table><tbody><td>a</td><col><td>b</td></tbody></table>", [["a"], ["b"]]),
        ("<table><tr><td>a</td><colgroup><col></colgroup><td>b</td></tr></table>", [["a"], ["b"]]),  # in a row
    ],
)
def test_rows_and_cells_are_as_a_browser_builds_them(html: str, expected: list[list[str]]) -> None:
    assert cells(html) == expected


def test_what_is_in_a_table_but_in_no_cell_comes_before_it() -> None:
    blocks = cleaned("<table><tr><td>a<td>b</tr><p>note</p>loose<colgroup><col></colgroup></table>")
    assert [(b["type"], b["text"]) for b in blocks] == [("paragraph", "note"), ("paragraph", "loose"),
                                                        ("table", "a\tb")]  # fmt: skip
    assert cleaned("<table><caption>c</caption><tr></tr></table>") == []
    # whitespace alone in a table is in it, not shown (HTML: "in table text"); U+00A0 is no such whitespace
    shown = cleaned("<table><span>not</span> <em>equal</em>\u00a0<b>!</b><tr><td>1<td>2</table>")
    assert [(b["type"], b["text"]) for b in shown] == [("paragraph", "notequal\u00a0!"), ("table", "1\t2")]
    shown = cleaned("<table><tr><span>not</span> <em>equal</em>\u00a0<b>!</b><td>1<td>2</table>")  # in a row too
    assert [(b["type"], b["text"]) for b in shown] == [("paragraph", "notequal\u00a0!"), ("table", "1\t2")]
    shown = cleaned("<table><colgroup><col>note<tr><td>1<td>2</table>")  # columns end at what is not one
    assert [(b["type"], b["text"]) for b in shown] == [("paragraph", "note"), ("table", "1\t2")]
    shown = cleaned("<figure><table><tr><td>a<td>b</tr><colgroup><img src=/c.png></colgroup></table>"
                    "<figcaption>结果</figcaption></figure>")  # fmt: skip
    assert [(b["type"], b["attrs"].get("caption")) for b in shown] == [("image", "结果"), ("table", None)]


@pytest.mark.parametrize(
    ("html", "before"),
    [("<table><tbody><tr>说明<td>A<td>B</tr></tbody></table>", [("说明", "table > tbody > tr")]),
     ("<table><tbody>说明<tr><td>A<td>B</tr></tbody></table>", [("说明", "table > tbody")]),
     ("<table>说明<tr><td>A<td>B</tr></table>", [("说明", "table")]),
     ("<table><tr>甲<td>1</tr><tr>乙<td>2</tr></table>", [("甲乙", "table")]),
     ("<div><table><tr>甲<td>1</tr><tr><td>2</tr></table></div>", [("甲", "div > table > tr:nth-of-type(1)")]),
     ("<table><tbody><tr>甲<td>1</td></tr><tr><hr>乙<td>2</td></tr></tbody></table>",
      [("甲", "table > tbody > tr:nth-of-type(1)"), ("", "table > tbody > tr:nth-of-type(2) > hr"),
       ("乙", "table > tbody > tr:nth-of-type(2)")]),
     ("<table><tr>甲<td>1</tr><tr><img src=/i.png>乙<td>2</tr></table>",
      [("甲", "table > tr:nth-of-type(1)"), ("", "table > tr:nth-of-type(2) > img"),
       ("乙", "table > tr:nth-of-type(2)")]),
     ("<table><tr>甲<td>1</tr><tr><!-- 注 --><td>2</tr></table>", [("甲", "table > tr:nth-of-type(1)")]),
     ("<table><tr>甲<td>1</td></tr><tr><span><!-- 注 --></span><td>2</td></tr></table>",
      [("甲", "table > tr:nth-of-type(1)")]),
     ("<table><tr>甲<td>1</tr><tr><a href=/x></a><td>2</tr></table>", [("甲", "table > tr:nth-of-type(1)")]),
     ("<table><tr>甲<td>1</tr><tr><math></math><td>2</tr></table>", [("甲", "table > tr:nth-of-type(1)")]),
     ("<table><tr>甲<td>1</tr><tr>\u00a0<td>2</tr></table>", [("甲\u00a0", "table > tr:nth-of-type(1)")]),
     ("<table><tr><span>甲</span><td>1<td>2</tr></table>", [("甲", "table > tr")]),
     ("<table><tr><span>甲<math display=block></math></span><td>1<td>2</tr></table>", [("甲", "table > tr")]),
     ("<table><tr><span><math display=block></math>甲</span><td>1<td>2</tr></table>", [("甲", "table > tr")]),
     ("<table><tr><span><span>甲<img src=/i.png></span></span><td>1</tr><tr>乙<td>2</tr></table>",
      [("甲", "table > tr:nth-of-type(1)"), ("", "table > tr:nth-of-type(1) > span > span > img"),
       ("乙", "table > tr:nth-of-type(2)")])],
    ids=["in a row", "in a group", "in the table", "in two rows: one run, as a browser shows it", "in one of rows",
         "parted by a rule", "parted by an image", "a comment in another row", "a comment in an element",
         "an empty link", "an empty formula", "whitespace alone in another row", "in an element",
         "in an element read through, an empty formula after", "in an element read through, an empty formula before",
         "in elements read through, an image in them"],
)  # fmt: skip
def test_what_is_in_no_cell_is_where_it_was(html: str, before: list[tuple[str, str]]) -> None:
    """ADR-057 point 3 (ADR-056 point 6): what a browser shows before the table is read as it shows it (a run across
    rows is one); each paragraph of it is where all of its text was: the nearest element that holds what shows text
    in it (not whitespace alone: a comment, an empty element, U+00A0 alone are nowhere), as the table has it (an inline
    element read through, for a block in it, is where it is: in its row)."""
    found = cleaned(html)
    assert [(b["text"], b["origin"]["locator"]) for b in found if b["type"] != "table"] == before


def test_a_caption_or_columns_a_group_a_row_or_a_cell_holds_are_the_table_s() -> None:
    """ADR-057 point 1: a caption or columns in a group, a row or a cell is moved out, as a browser does."""
    found = cleaned("<table><tbody><td>a<caption>说明</caption><td>b</tbody></table>")
    assert [b["type"] for b in found] == ["table"]
    assert found[0]["attrs"]["caption"] == "说明"


@pytest.mark.parametrize(
    ("html", "caption"),
    [("<table><caption>销售额</caption><tr><td>甲<td>100</tr><caption>单位：万元</caption></table>",
      "销售额 单位：万元"),
     ("<table><caption> </caption><tr><td>甲<td>100</tr><caption>单位</caption></table>", "单位"),
     ("<table><caption>销售额</caption><tr><td>甲<td>100<caption>单位</caption></table>", "销售额 单位"),
     ("<table><caption>销售额<br></caption><caption><br>单位</caption><tr><td>甲<td>100</table>", "销售额 单位"),
     ("<table><caption>销售额</caption><caption><br></caption><caption>单位</caption><tr><td>甲<td>100</table>",
      "销售额 单位"),
     ("<table><caption>销售额<br>万元</caption><caption>单位</caption><tr><td>甲<td>100</table>", "销售额\n万元 单位")],
    ids=["two", "the first empty", "one moved out of a cell", "breaks at their ends", "one of a break alone between",
         "a break in one"],
)  # fmt: skip
def test_a_table_s_captions_are_its_caption_one_after_another(html: str, caption: str) -> None:
    """ADR-057 point 3: a table's captions, each read on its own, once (as a figure's: ADR-056 point 9; its ends
    trimmed), those with text one after another, a space apart; a browser shows each."""
    assert table(html)["attrs"]["caption"] == caption


def test_a_group_a_page_leaves_open_ends_at_the_next() -> None:
    """ADR-057 point 1: a group (thead, tbody, tfoot) in a group, a row or a cell is moved out, as a browser does."""
    found = cleaned("<table><thead><tr><th>A<th colspan=2>B</tr><tbody><tr><td>1<td>2</tbody></table>")
    assert [b["type"] for b in found] == ["table"]
    assert found[0]["attrs"]["cells"] == [
        [{"text": "A", "header": True}, {"text": "B", "header": True, "colspan": 2}],
        [{"text": "1", "header": False}, {"text": "2", "header": False}],
    ]


@pytest.mark.parametrize(
    ("name", "value", "span"),
    [("colspan", "2", 2), ("colspan", " 3 ", 3), ("colspan", "1", None), ("colspan", "0", None),
     ("colspan", "x", None), ("colspan", "2px", None), ("colspan", "٢", None), ("colspan", "5000", 1000),
     ("rowspan", "2", 2), ("rowspan", "70000", 3), ("rowspan", "0", 3), ("colspan", "0002", 2),
     ("colspan", "0" * 4300 + "2", 2), ("rowspan", "0" * 5000, 3), ("colspan", "9" * 5000, 1000),
     ("rowspan", "1" + "0" * 5000, 3), ("colspan", "1000", 1000), ("colspan", "1001", 1000),
     ("rowspan", "1", None), ("rowspan", "x", None), ("rowspan", "2px", None)],
)  # fmt: skip
def test_a_span_is_kept_when_it_is_one_a_browser_reads(name: str, value: str, span: int | None) -> None:
    """ADR-057 point 3: a row span is as far as its group goes (0: to its end); here, three rows."""
    entry = table(f"<table><tr><td {name}='{value}'>a<td>b<tr><td>c<tr><td>d</table>")["attrs"]["cells"][0][0]
    assert entry.get(name) == span


@pytest.mark.parametrize(
    ("value", "span"),
    [("70000", 65_534), ("65534", 65_534), ("65535", 65_534), ("1" + "0" * 5000, 65_534), ("0", 0), ("x", None)],
)
def test_a_row_span_is_read_up_to_html_s_bound(value: str, span: int | None) -> None:
    cell = BeautifulSoup(f"<td rowspan='{value}'>a", "html.parser").td
    assert isinstance(cell, Tag)
    assert extracting._span(cell, "rowspan") == span


@pytest.mark.parametrize(
    ("html", "spans"),
    [("<table><tr><td rowspan=2>A<td rowspan=2>B<tr><tr><td>C<td>D</table>", [[None, None], [None, None]]),
     ("<table><tr><td rowspan=3>A<td>B<tr><tr><td>C</table>", [[2, None], [None]]),
     ("<table><tbody><tr><td rowspan=0>A<td>B<tr><td>C<tr><td>D</tbody><tbody><tr><td>E<td>F</tbody></table>",
      [[3, None], [None], [None], [None, None]]),
     ("<table><thead><tr><th rowspan=3>A<th>B</thead><tbody><tr><td>C<td>D</tbody></table>",
      [[None, None], [None, None]]),
     ("<table><tr><td rowspan=0>A<td>B<tr><td>C<tbody><tr><td>E<td>F</table>", [[2, None], [None], [None, None]]),
     ("<table><tr><td rowspan=0>A<td>B</tr><caption>c</caption><tr><td>C<td>D</table>",
      [[None, None], [None, None]]),
     ("<table><tr><td>X</tr><tbody><tr><td rowspan=0>A<td>B</tbody><tr><td>C<td>D</table>",
      [[None], [None, None], [None, None]])],
    ids=["over a row of no cell", "a row of no cell inside", "0: to its group's end", "not past its group",
         "rows in the table a group", "a caption ends their group", "a group ends theirs"],
)  # fmt: skip
def test_a_row_span_covers_the_rows_it_does_in_a_browser(html: str, spans: list[list[int | None]]) -> None:
    """ADR-057 point 3 (docs/10 section 2: merged cells as they are): a row span within its group, over the rows
    kept (a row of no cell is none, and no row of the span)."""
    assert [[cell.get("rowspan") for cell in row] for row in table(html)["attrs"]["cells"]] == spans


@pytest.mark.parametrize(
    ("html", "texts", "spans", "wide", "removed"),
    [("<table><tr><td rowspan=2>A<td>B</tr><tr class=ad><td>广告</tr><tr><td>C<td>D</tr></table>",
      [["A", "B"], ["C", "D"]], [[None, None], [None, None]], {}, [("advertising", "table > tr:nth-of-type(2)", 2)]),
     ("<table><tr><td rowspan=2>A<td>B</tr><tr aria-hidden=true><td>x</tr><tr><td>C<td>D</tr></table>",
      [["A", "B"], ["C", "D"]], [[None, None], [None, None]], {}, [("hidden", "table > tr:nth-of-type(2)", 1)]),
     ("<table><tr><td rowspan=3>A<td>B</tr><tr class=ad><td>广告</tr><tr><td>C</tr></table>",
      [["A", "B"], ["C"]], [[2, None], [None]], {}, [("advertising", "table > tr:nth-of-type(2)", 2)]),
     ("<table><tr><td rowspan=0>A<td>B</tr><tbody class=ad><tr><td>广告</tbody><tr><td>C<td>D</table>",
      [["A", "B"], ["C", "D"]], [[None, None], [None, None]], {}, [("advertising", "table > tbody", 2)]),
     ("<table><tr><td rowspan=0>A<td>B</tr><caption aria-hidden=true>c</caption><tr><td>C<td>D</table>",
      [["A", "B"], ["C", "D"]], [[None, None], [None, None]], {}, [("hidden", "table > caption", 1)]),
     ("<table><tr><td rowspan=2>A<td class=ad>广告<td colspan=2 aria-hidden=true>x<td>B<tr><td>C<td>D</table>",
      [["A", "", "", "B"], ["C", "D"]], [[2, None, None, None], [None, None]], {(0, 2): 2},
      [("advertising", "table > tr:nth-of-type(1) > td:nth-of-type(2)", 2),
       ("hidden", "table > tr:nth-of-type(1) > td:nth-of-type(3)", 1)]),
     ("<table><tr><td>A<td class=ad rowspan=2 colspan=2>广告<td>B<tr><td>C<td>D<tr><td>E<td>F<td>G<td>H</table>",
      [["A", "", "B"], ["C", "D"], ["E", "F", "G", "H"]], [[None, 2, None], [None, None], [None] * 4], {(0, 1): 2},
      [("advertising", "table > tr:nth-of-type(1) > td:nth-of-type(2)", 2)])],
    ids=["an advert's row", "a hidden row", "a row inside a span", "an advert's group", "a hidden caption",
         "cells dropped", "a cell of its own spans dropped"],
)  # fmt: skip
def test_a_part_of_a_table_dropped_keeps_its_place(html: str, texts: Any, spans: Any, wide: Any, removed: Any) -> None:
    """ADR-057 point 3 (ADR-056 point 3): a row, a cell, a group, a caption or columns dropped keeps its place in the
    table, empty (its content is dropped and recorded, each where it was): rows and groups end where they did, a span
    covers what it did, a cell's column is where it was (its own spans kept)."""
    found = extracted(html)
    [block] = [b for b in found["blocks"] if b["type"] == "table"]
    assert [[cell["text"] for cell in row] for row in block["attrs"]["cells"]] == texts
    assert [[cell.get("rowspan") for cell in row] for row in block["attrs"]["cells"]] == spans
    assert {(r, c): cell["colspan"] for r, row in enumerate(block["attrs"]["cells"]) for c, cell in enumerate(row)
            if "colspan" in cell} == wide  # fmt: skip
    assert found["report"]["removed"] == [{"rule": r, "locator": at, "chars": n} for r, at, n in removed]


@pytest.mark.parametrize(
    "html", ["<p>a<td class=ad>x</td>b</p>", "<div>a<tr class=ad><td>x</tr>b</div>"], ids=["a cell", "a row"]
)
def test_a_part_of_no_table_dropped_leaves_nothing(html: str) -> None:
    """ADR-057 point 3: a row or a cell in no table keeps no place when dropped (nothing lays it out): the text
    around it is one paragraph."""
    assert _kinds(html) == [("paragraph", "ab")]


@pytest.mark.parametrize(
    ("cell", "text", "marks"),
    [
        ("<p>one</p><p>two</p>", "one\ntwo", []),
        ("a<br>b", "a\nb", []),
        ("<ul><li>a<li>b</ul>", "a\nb", []),
        ("<pre>x\n  y</pre>", "x\n  y", [{"type": "code", "start": 0, "end": 5}]),
        ("<img src=/yes.png alt=' ✓ \n  yes '>", "✓ yes", []),
        ("<p> 10<sup>3</sup> </p>", "103", [{"type": "sup", "start": 2, "end": 3}]),
        ("说明 <pre>x</pre>结尾", "说明\nx\n结尾", [{"type": "code", "start": 3, "end": 4}]),  # code a line of its own
        # as written, its indentation too; no space after it (ADR-068 point 1)
        ("<pre>  f()\n</pre>", "  f()", [{"type": "code", "start": 0, "end": 5}]),
        ("<pre>a </pre>b", "a\nb", [{"type": "code", "start": 0, "end": 1}]),
        (
            "<pre>a</pre><pre>b</pre>",
            "a\nb",
            [{"type": "code", "start": 0, "end": 1}, {"type": "code", "start": 2, "end": 3}],
        ),
        ("a<img alt=✓>b", "a✓b", []),  # an image's alt is text in its line
        ("a<pre></pre>", "a", []),  # code of no text keeps no line
        ("a<pre></pre>b", "a\nb", []),  # though between text it is a block, as an empty paragraph is
        ("a<p></p>b", "a\nb", []),
        ("<pre>\n</pre>b", "b", []),  # nor one of the newline a <pre> starts with
        (
            "<del><pre>  x </pre></del>",
            "  x",
            [{"type": "del", "start": 0, "end": 3}, {"type": "code", "start": 0, "end": 3}],
        ),
        (
            "<a href=/l><pre> y\n</pre></a>",
            " y",
            [{"type": "link", "start": 0, "end": 2, "href": "https://e.org/l"}, {"type": "code", "start": 0, "end": 2}],
        ),
    ],
)
def test_a_cell_s_text_keeps_its_lines_code_and_images_as_text(cell: str, text: str, marks: list[Any]) -> None:
    entry = table(f"<table><tr><td>{cell}<td>b</table>")["attrs"]["cells"][0][0]
    assert (entry["text"], entry.get("marks", [])) == (text, marks)


@pytest.mark.parametrize(
    ("custom", "container"),
    [("1<x-value>2</x-value>3", "1<div>2</div>3"), ("<del>1<x-v>2</x-v></del>3", "<del>1<div>2</div></del>3"),
     ("<x-a>1</x-a><x-a><b>2</b></x-a>", "<div>1</div><div><b>2</b></div>")],
)  # fmt: skip
def test_a_custom_element_in_a_cell_is_a_line_as_a_container_is(custom: str, container: str) -> None:
    """The S3 fix reads a custom element as a container (closing check C-F01); so does a cell (ADR-057 point 3):
    its text a line of its own, the marks where a <div> has them (landing review R1 F03)."""

    def entry(cell: str) -> dict[str, Any]:
        found: dict[str, Any] = table(f"<table><tr><td>{cell}<td>b</table>")["attrs"]["cells"][0][0]
        return found

    assert entry(custom) == entry(container)
    assert "\n" in entry(custom)["text"]


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<table role=presentation><tr><td>a<td>b</table>", [("paragraph", "a"), ("paragraph", "b")]),
        ("<table role=NONE><tr><td>a<td>b</table>", [("paragraph", "a"), ("paragraph", "b")]),
        ("<table><tr><td><pre>only</pre></table>", [("code", "only")]),  # one cell: a box around content
        ("<table><tr><td><table><tr><td>x<td>y</table><td>b</table>",
         [("table", "x\ty"), ("paragraph", "b")]),
        ("<table><tr><td><h3>T</h3>body<td>b</table>", [("heading", "T"), ("paragraph", "body"), ("paragraph", "b")]),
        ("<table><tr><td>" + "w" * 1001 + "<td>b</table>", [("paragraph", "w" * 1001), ("paragraph", "b")]),
        ("<table><tr><td>" + "w" * 1000 + "<td>b</table>", [("table", "w" * 1000 + "\tb")]),
        ("<table><tr><td><pre><table><tr><td>甲<td>乙</table></pre><td>丙</table>", [("table", "甲乙\t丙")]),
        ("<table><tr><td><pre><h2>甲</h2></pre><td>丙</table>", [("table", "甲\t丙")]),
    ],
)  # fmt: skip
def test_a_table_that_lays_out_the_page_is_read_as_containers(html: str, expected: list[Any]) -> None:
    assert [(b["type"], b["text"]) for b in cleaned(html)] == expected


@pytest.mark.parametrize("group", ["", "thead", "tbody", "tfoot"], ids=["rows", "in thead", "in tbody", "in tfoot"])
def test_a_cell_is_the_body_only_in_a_table_that_lays_out_the_page(group: str) -> None:
    """ADR-057 point 2 (ADR-056 point 5): a table of data, its cells, rows and groups are no body (it climbs out of
    them); in a table that lays out the page they are containers: a cell is the body, and neither its row nor its group
    makes the body climb out to the table (the navigation beside it is not read)."""
    start, end = (f"<{group}>", f"</{group}>") if group else ("", "")
    data = cleaned(f"<h1>T</h1><table>{start}<tr><td><p>one</p><p>two</p></td><td><pre>a</pre></td></tr>{end}</table>")
    assert [(b["type"], b["text"]) for b in data] == [("heading", "T"), ("table", "one\ntwo\ta")]
    cell = "<td><p>" + "text " * 300 + "</p><p>more</p></td>"
    layout = cleaned(f"<table>{start}<tr><td><a href=/>nav</a></td>{cell}</tr>{end}</table>")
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
    assert math["origin"]["locator"] == "div > span > span > span:nth-of-type(1) > math"  # where the page has it


def test_math_with_no_tex_is_its_text_as_shown() -> None:
    math = cleaned(
        '<math display="BLOCK"><mi>x</mi>\n <mo>+</mo><mn>1</mn>'
        '<annotation encoding="text/x-maple">x plus 1</annotation><annotation-xml>y</annotation-xml></math>'
    )[0]
    assert (math["type"], math["text"], math["attrs"]["notation"]) == ("math", "x +1", "text")
    assert math["attrs"]["mathml"].startswith('<math display="BLOCK"><mi>x</mi>')
    assert cleaned('<math display="block"><annotation encoding="text/x-maple">m</annotation></math>') == []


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
    assert blocks[0]["attrs"]["marks"] == [{"type": "math", "start": 2, "end": 5, "notation": "tex", "tex": "x_1"}]
    assert blocks[1]["attrs"] == {"notation": "tex"}
    assert blocks[1]["origin"]["locator"] == "div > script:nth-of-type(1)"  # where the page had it


def test_mathml_past_a_block_s_bound_is_refused_not_cut_short() -> None:
    huge = "<mi>x</mi>" * 20_000
    for html in (f"<math display=block>{huge}</math>", f"<p>a <math>{huge}</math></p>"):
        with pytest.raises(Invalid) as caught:
            extracting.extract(html, URL)
        assert caught.value.code == "AST_LIMIT_EXCEEDED"


@pytest.mark.parametrize(
    ("html", "mark"),
    [("<a href='/t'><table><tr><td>甲<td>乙</table></a>", {"type": "link", "href": "https://e.org/t"}),
     ("<del><table><tr><td>甲<td>乙</table></del>", {"type": "del"})],
    ids=["a link", "a deletion"],
)  # fmt: skip
def test_an_inline_element_around_a_table_marks_each_cell(html: str, mark: dict[str, Any]) -> None:
    """ADR-056 point 6: an inline element with a mark around blocks puts it on each one's text; a table's text is its
    cells', so each cell has it (ADR-057 point 3); a cell of whitespace alone, none."""
    rows = table(html.replace("<td>乙", "<td>乙<td>\u00a0"))["attrs"]["cells"]
    assert [cell.get("marks") for cell in rows[0]] == [[{**mark, "start": 0, "end": 1}]] * 2 + [None]


def test_cells_count_in_the_answer_as_they_are_made(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-056 point 12, ADR-057 point 7: a table's cells are in the answer besides its text, counted as each is made;
    with 10,000 bytes for the answer, 100 cells of 40 characters (about 4,100 in the table's text, as many again in
    its cells and their keys) are refused, 80 and 50 are not (80 would be, were the table's text counted again)."""
    monkeypatch.setattr(extracting, "OUTPUT_MAX", 10_000)

    def page(cells: int) -> str:
        return "<table>" + ("<tr>" + ("<td>" + "x" * 40 + "</td>") * (cells // 2) + "</tr>") * 2 + "</table>"

    with pytest.raises(Invalid):
        extracting.extract(page(100), URL)
    assert [len(row) for row in table(page(50))["attrs"]["cells"]] == [25, 25]
    assert [len(row) for row in table(page(80))["attrs"]["cells"]] == [40, 40]


def test_inline_math_s_mathml_counts_in_the_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-057 point 7: an inline formula's MathML is in its mark, counted as the mark is; with 10,000 bytes for the
    answer, 12,000 characters of it (an annotation, not shown: the text is "x") are refused, 4,000 are not."""

    def page(size: int) -> str:
        return f"<p>设 <math><mi>x</mi><annotation-xml>{'y' * size}</annotation-xml></math> 为</p>"

    monkeypatch.setattr(extracting, "OUTPUT_MAX", 10_000)
    with pytest.raises(Invalid):
        extracting.extract(page(12_000), URL)
    found = cleaned(page(4_000))[0]
    assert (found["text"], found["attrs"]["marks"][0]["type"]) == ("设 x 为", "math")


@pytest.mark.parametrize(
    ("html", "expected"),
    [("<h2>欧拉公式<math display=block><mi>e</mi></math></h2>", [("heading", "欧拉公式"), ("math", "e")]),
     ("<figure><img src=/i.png><figcaption>如图<math display=block><mi>x</mi></math></figcaption></figure>",
      [("image", ""), ("paragraph", "如图"), ("math", "x")]),
     ("<figure><img src=/i.png><figcaption>如图<math display=block></math></figcaption></figure>",
      [("image", ""), ("paragraph", "如图")])],
    ids=["in a heading", "in a figure's caption", "empty, in a figure's caption"],
)  # fmt: skip
def test_display_math_is_a_block_where_slice_3_asks_for_one(html: str, expected: list[Any]) -> None:
    """Display math is a block as an image is (ADR-057 point 4): in a heading, a block of its own outside the heading's
    text (ADR-056 point 6); a figure's caption that holds it is no image's caption, read where it is (point 9)."""
    found = cleaned(html)
    assert [(b["type"], b["text"]) for b in found] == expected
    assert "caption" not in found[0]["attrs"]


def _kinds(html: str) -> list[tuple[str, str]]:
    return [(b["type"], b["text"]) for b in cleaned(html)]


@pytest.mark.parametrize(
    ("html", "expected"),
    [("<figure><table><tr><td><img src=/y.png alt=是><td>否</table><figcaption>结果</figcaption></figure>",
      [("table", "是\t否"), ("paragraph", "结果")]),
     ("<figure><table><caption><img src=/c.png>说明</caption><tr><td>a<td>b</table><figcaption>结果</figcaption>"
      "</figure>", [("table", "a\tb"), ("paragraph", "结果")]),
     ("<figure><p>x<math><mi>y</mi><annotation-xml><img src=/m.png></annotation-xml></math></p>"
      "<figcaption>结果</figcaption></figure>", [("paragraph", "xy"), ("paragraph", "结果")])],
    ids=["in a cell", "in a table's caption", "in math"],
)  # fmt: skip
def test_a_figure_s_caption_is_no_image_s_that_is_not_read_as_one(html: str, expected: list[Any]) -> None:
    """ADR-056 point 9: a figure's caption is its first image's that is read as one; an image a table of data reads
    as text or leaves out, or one in math, is none: the caption is read where it is."""
    assert _kinds(html) == expected


def test_a_figure_s_caption_goes_to_its_first_image_read_as_one() -> None:
    found = cleaned("<figure><table><tr><td><img src=/y.png alt=是><td>否</table><img src=/a.png>"
                    "<figcaption>结果</figcaption></figure>")  # fmt: skip
    assert [(b["type"], b["text"], b["attrs"].get("caption")) for b in found] == [
        ("table", "是\t否", None), ("image", "", "结果")]  # fmt: skip


@pytest.mark.parametrize(
    ("html", "expected"),
    [("<figure><img src=/a.png><table><tr><td><figcaption>格</figcaption><td>b</table></figure>",
      [("image", "", None), ("table", "格\tb", None)]),
     ("<figure><img src=/a.png><p>x<math><mi>y</mi><annotation-xml><figcaption>注</figcaption></annotation-xml>"
      "</math></p></figure>", [("image", "", None), ("paragraph", "xy", None)])],
    ids=["in a cell", "in math"],
)  # fmt: skip
def test_a_caption_read_as_text_elsewhere_is_no_image_s(html: str, expected: list[Any]) -> None:
    """A caption a table of data reads as a cell's text, or one in math, is read there alone (each once)."""
    assert [(b["type"], b["text"], b["attrs"].get("caption")) for b in cleaned(html)] == expected


def test_display_math_in_a_cell_is_a_line_of_its_tex_as_written() -> None:
    cell = ("前<math display=block><mi>x</mi><annotation encoding='application/x-tex'> a  +\n b </annotation></math>"
            "后")  # fmt: skip
    entry = table(f"<table><tr><td>{cell}<td>b</table>")["attrs"]["cells"][0][0]
    assert entry["text"] == "前\na  +\n b\n后"
    [mark] = entry["marks"]
    assert ({k: v for k, v in mark.items() if k != "mathml"}, "mathml" in mark) == (
        {"type": "math", "start": 2, "end": 9, "notation": "tex"}, True)  # fmt: skip


def test_math_in_code_is_code_as_written() -> None:
    """ADR-056 points 3 and 8: in a <pre> a script goes (it holds none of the code's text) and the rest is as written;
    neither way a page writes math is read as a formula there."""
    assert _kinds("<pre>a<script type='math/tex'>x</script>b</pre>") == [("code", "ab")]
    assert _kinds("<pre>a<span class=katex-display><math><mi>x</mi></math>r</span>b</pre>") == [("code", "axrb")]
    for html in ("<pre class=katex-display>before<math><mi>x</mi></math>after</pre>",
                 "<div class=katex-display><pre>before<math><mi>x</mi></math>after</pre></div>"):  # fmt: skip
        [code] = cleaned(html)
        assert (code["type"], code["text"], code["attrs"]["raw_code"]) == ("code", "beforexafter", "beforexafter")


@pytest.mark.parametrize(
    "inner",
    [
        '<pre class="katex-display"><math><mi>y</mi></math></pre>',
        '<span class="katex-display"><math><mi>y</mi></math></span>',
    ],
    ids=["in code", "not in code"],
)
def test_katex_in_a_formula_is_the_formula_s_mathml_as_written(inner: str) -> None:
    """ADR-057 points 6 and 7: KaTeX's math in a formula's MathML is not marked: the formula's MathML is the page's,
    as written, and so is its length (exactly 200,000 characters kept)."""
    frame = f'<math display="block"><mi>x</mi><annotation-xml>{inner}<mtext></mtext></annotation-xml></math>'
    html = frame.replace("<mtext></mtext>", "<mtext>" + "z" * (200_000 - len(frame)) + "</mtext>")
    [math] = cleaned(html)
    assert math["attrs"]["mathml"] == html
    assert len(math["attrs"]["mathml"]) == 200_000


@pytest.mark.parametrize("size", [200_000, 200_001])
@pytest.mark.parametrize(
    ("before", "dropped", "after", "rule"),
    [("</tr>", "<tr aria-hidden=true><td>隐</td></tr>", "</table>", "hidden"),
     ("</td>", "<td class=ad colspan=2>广告</td>", "</tr></table>", "advertising")],
    ids=["a hidden row", "an advert's cell"],
)  # fmt: skip
def test_a_table_s_part_dropped_in_a_formula_leaves_no_place(
    before: str, dropped: str, after: str, rule: str, size: int
) -> None:
    """ADR-057 points 3, 4 and 7: a table in a formula's annotation is its MathML, read whole: a part of it dropped
    (and recorded) leaves no place there (nothing is put in a formula), so the MathML is the page's but for it, and
    so is its length (200,000 characters kept, 200,001 refused)."""
    frame = ('<math display="block"><mi>x</mi><annotation-xml encoding="text/html"><table><tr><td>y</td></tr></table>'
             "<mtext></mtext></annotation-xml></math>")  # fmt: skip
    kept = frame.replace("<mtext></mtext>", "<mtext>" + "z" * (size - len(frame)) + "</mtext>")
    page = kept.replace(before + after, before + dropped + after)
    if size > 200_000:
        with pytest.raises(Invalid) as caught:
            extracting.extract(page, URL)
        assert caught.value.code == "AST_LIMIT_EXCEEDED"
    else:
        found = extracted(page)
        assert [b["attrs"]["mathml"] for b in found["blocks"]] == [kept]
        assert [entry["rule"] for entry in found["report"]["removed"]] == [rule]


@pytest.mark.parametrize("size", [200_000, 200_001])
def test_a_tex_script_in_a_formula_is_the_formula_s(size: int) -> None:
    """ADR-057 points 4, 6 and 7: a TeX script in a formula is none of its own: it is in the formula's MathML, and goes
    as any script does (ADR-056 point 3); nothing is made in its place, so the MathML is the page's but for it, and so
    is its length (200,000 characters kept, 200,001 refused; the script's long attribute is not in it)."""
    frame = (
        '<math display="block"><mi>x</mi><annotation-xml encoding="text/html"><mtext></mtext></annotation-xml></math>'
    )
    kept = frame.replace("<mtext></mtext>", "<mtext>" + "z" * (size - len(frame)) + "</mtext>")
    script = '<script type="math/tex" data-note="' + "n" * 100 + '">T</script>'
    page = kept.replace("<mtext>", script + "<mtext>")
    if size > 200_000:
        with pytest.raises(Invalid) as caught:
            extracting.extract(page, URL)
        assert caught.value.code == "AST_LIMIT_EXCEEDED"
    else:
        [math] = cleaned(page)
        assert (math["text"], math["attrs"]["mathml"]) == ("x", kept)  # an annotation is not shown


def test_what_is_beside_katex_s_math_is_read() -> None:
    """ADR-057 point 6: KaTeX's display math is the <math> in it, marked as display math where it is; nothing else in
    the wrapper is lost."""
    found = cleaned("<p>t</p><div class=katex-display>说明<math><mi>x</mi></math>后</div>")
    assert [(b["type"], b["text"]) for b in found] == [("paragraph", "t"), ("paragraph", "说明"), ("math", "x"),
                                                       ("paragraph", "后")]  # fmt: skip
    assert found[2]["origin"]["locator"] == "div > math"
    hidden = "<span aria-hidden=true><math><mi>r</mi></math></span>"  # its rendering first: dropped before it is read
    assert _kinds(f"<p>t</p><div class=katex-display>{hidden}<math><mi>x</mi></math></div>") == [
        ("paragraph", "t"), ("math", "x")]  # fmt: skip


@pytest.mark.parametrize(
    ("html", "removed"),
    [("<p>t</p><div class=katex-display aria-hidden=true><math><mi>x</mi></math></div>",
      [{"rule": "hidden", "locator": "div", "chars": 1}]),
     ("<p>t</p><div class='katex-display ad'><math><mi>x</mi></math></div>",
      [{"rule": "advertising", "locator": "div", "chars": 1}]),
     ("<p>t</p><div><script type=math/tex aria-hidden=true>x</script></div>",
      [{"rule": "hidden", "locator": "div > script", "chars": 1}])],
    ids=["hidden", "an advert", "a hidden script"],
)  # fmt: skip
def test_math_the_cleaning_rules_drop_is_dropped_and_recorded(html: str, removed: list[Any]) -> None:
    found = extracted(html)
    assert ([(b["type"], b["text"]) for b in found["blocks"]], found["report"]["removed"]) == (
        [("paragraph", "t")], removed)  # fmt: skip


def test_katex_s_hidden_rendering_is_dropped_and_recorded() -> None:
    found = extracted(f'<div><span class="katex-display">{KATEX.format(tex="x")}</span></div>')
    assert [(b["type"], b["text"]) for b in found["blocks"]] == [("math", "x")]
    assert found["report"]["removed"] == [
        {"rule": "hidden", "locator": "div > span > span > span:nth-of-type(2)", "chars": 8}]  # fmt: skip


@pytest.mark.parametrize(
    "html",
    ["<p>前<math><mi>x</mi><annotation-xml><div>备用说明</div></annotation-xml></math>后</p>",
     "<p>前<span><math><mi>x</mi><annotation-xml><div>备用说明</div></annotation-xml></math></span>后</p>"],
    ids=["in a paragraph", "in an inline element"],
)  # fmt: skip
def test_what_is_in_math_is_no_block(html: str) -> None:
    """A formula is read whole (ADR-057 point 5): a block in its annotations is none of the page's."""
    [paragraph] = cleaned(html)
    assert (paragraph["text"], [m["type"] for m in paragraph["attrs"]["marks"]]) == ("前x后", ["math"])
    assert "备用说明" in paragraph["attrs"]["marks"][0]["mathml"]
    listed = cleaned("<ul><li>a</li><math><mi>x</mi><annotation-xml><li>b</li></annotation-xml></math></ul>")
    assert [[c["text"] for c in item["children"]] for item in listed[0]["children"]] == [["x"]]
    with pytest.raises(Invalid) as caught:
        extracting.extract(f"<p>a<math><mi>x</mi><annotation-xml><div>{'y' * 200_000}</div></annotation-xml></math>",
                           URL)  # fmt: skip
    assert caught.value.code == "AST_LIMIT_EXCEEDED"


def test_the_body_is_never_in_math_nor_scored_by_what_math_does_not_show() -> None:
    assert _kinds("<math display=block role=main><mi>x</mi><annotation encoding='application/x-tex'>y</annotation>"
                  "</math>") == [("math", "y")]  # fmt: skip
    article = (
        "<article><p>短</p><p>a<math><mi>x</mi><annotation-xml>" + "z" * 500 + "</annotation-xml></math></p></article>"
    )
    assert _kinds(article + "<main><p>" + "正文" * 30 + "</p></main>") == [("paragraph", "正文" * 30)]
    inside = "<p>前<math><mi>x</mi><annotation-xml><article>" + "长" * 100 + "</article></annotation-xml></math></p>"
    assert _kinds(inside + "<main><p>" + "正文" * 10 + "</p></main>") == [("paragraph", "正文" * 10)]
    main = "<p>前<math><mi>x</mi><annotation-xml><main>" + "长" * 100 + "</main></annotation-xml></math></p>"
    assert _kinds(main + "<div><main><p>" + "正文" * 10 + "</p></main></div>") == [("paragraph", "正文" * 10)]
    paragraph = "<div><p>前<math><mi>x</mi><annotation-xml><p>" + "长" * 100 + "</p></annotation-xml></math></p></div>"
    assert _kinds(paragraph + "<div><p>" + "正文" * 10 + "</p></div>") == [("paragraph", "正文" * 10)]


@pytest.mark.parametrize(
    ("cell", "laid_out"),
    [("<p><math><mi>x</mi><annotation-xml>" + "q" * 1001 + "</annotation-xml></math></p>", False),
     ("<img src=/i.png alt='" + "a" * 1001 + "'>", True), ("<img src=/i.png alt='" + "a" * 1000 + "'>", False),
     ("<p>" + "w" * 500 + "</p><p>" + "w" * 500 + "</p>", True), ("<p>" + "w" * 500 + "</p>" + "w" * 499, False),
     ("<x-a>" + "w" * 500 + "</x-a><x-a>" + "w" * 500 + "</x-a>", True),
     ("<x-a>" + "w" * 500 + "</x-a>" + "w" * 499, False),
     ("<pre>  " + "w" * 999 + "</pre>", True), ("<pre> " + "w" * 999 + "</pre>", False),
     ("<math><mi>x</mi><annotation-xml><h2>h</h2><table><tr><td>1<td>2</table></annotation-xml></math>", False)],
    ids=["an annotation", "an alt past", "an alt at", "lines past", "lines at", "custom lines past", "custom lines at",
         "code past", "code at", "in math"],
)  # fmt: skip
def test_a_cell_lays_out_the_page_by_its_text_as_read(cell: str, laid_out: bool) -> None:
    """ADR-057 point 2: a cell's text (as point 3 reads it) of more than 1000 characters, or a heading or a table in it
    (none in math: read whole), lays out the page."""
    tables = [b["text"] for b in cleaned(f"<table><tr><td>{cell}<td>b</table>") if b["type"] == "table"]
    assert [text.endswith("\tb") for text in tables] == ([] if laid_out else [True])


def test_display_math_in_an_inline_element_has_its_marks() -> None:
    """ADR-056 point 6: an inline element's mark is on each block's text in it, a formula's too."""
    [math] = cleaned("<a href='/manual'><del><math display='block'><mi>100</mi></math></del></a>")
    assert math["attrs"]["marks"] == [{"type": "link", "start": 0, "end": 3, "href": "https://e.org/manual"},
                                      {"type": "del", "start": 0, "end": 3}]  # fmt: skip
    [script] = cleaned("<p><del><script type='math/tex; mode=display'>E</script></del></p>")
    assert (script["type"], script["attrs"]["marks"]) == ("math", [{"type": "del", "start": 0, "end": 1}])


@pytest.mark.parametrize(
    "html",
    ["<p>x</p><math display=block><annotation-xml>" + "y" * 200_001 + "</annotation-xml></math>",
     "<table><caption>c<math><mi>x</mi><annotation-xml>" + "y" * 200_001 + "</annotation-xml></math></caption>"
     "<tr><td>a<td>b</table>",
     "<figure><img src=/i.png><figcaption>说明<math><annotation-xml>" + "y" * 200_001 + "</annotation-xml></math>"
     "</figcaption></figure>",
     "<table><caption>c<math><mi>x</mi><annotation-xml>" + "y" * 200_001 + "</annotation-xml></math></caption>"
     "<tr></tr></table>"],
    ids=["shown as nothing", "in a table's caption", "in a figure's caption", "in a table with no row"],
)  # fmt: skip
def test_mathml_past_its_bound_is_refused_wherever_it_is(html: str) -> None:
    with pytest.raises(Invalid) as caught:
        extracting.extract(html, URL)
    assert caught.value.code == "AST_LIMIT_EXCEEDED"


def test_mathml_of_200_000_characters_is_kept_one_more_is_not() -> None:
    def page(size: int) -> str:
        frame = '<math display="block"><mi>x</mi><annotation-xml></annotation-xml></math>'
        return frame.replace("</annotation-xml>", "y" * (size - len(frame)) + "</annotation-xml>")

    assert len(cleaned(page(200_000))[0]["attrs"]["mathml"]) == 200_000
    with pytest.raises(Invalid):
        extracting.extract(page(200_001), URL)


def test_a_table_s_caption_is_read_as_text_is() -> None:
    caption = "c <math><mi>x</mi><annotation encoding='application/x-tex'>\\xi</annotation></math><br>d"
    assert table(f"<table><caption>{caption}</caption><tr><td>a<td>b</table>")["attrs"]["caption"] == "c \\xi\nd"
    assert "caption" not in table("<table><caption> <br> </caption><tr><td>a<td>b</table>")["attrs"]


@pytest.mark.parametrize(
    ("html", "expected"),
    [("<math display='block'><mi>x</mi><annotation encoding='application/x-tex'> </annotation></math>",
      [("math", "x", "text")]),
     ("<math display='block'><mi>x</mi><annotation encoding='application/x-tex'> </annotation>"
      "<annotation encoding='application/x-tex'>\\xi</annotation></math>", [("math", "\\xi", "tex")]),
     ("<p>a <math><mi>x</mi><annotation encoding='application/x-tex'>\u00a0</annotation></math> b</p>",
      [("paragraph", "a x b", "text")])],
    ids=["display", "a later one", "inline"],
)  # fmt: skip
def test_blank_tex_is_none(html: str, expected: list[Any]) -> None:
    """ADR-057 point 4: a formula is left out only when it has neither TeX nor text; blank TeX is none."""
    found = cleaned(html)
    notation = [b["attrs"].get("notation") or b["attrs"]["marks"][0]["notation"] for b in found]
    assert [(b["type"], b["text"], n) for b, n in zip(found, notation, strict=True)] == expected


@pytest.mark.parametrize(
    ("kind", "expected"),
    [("math/text", [("paragraph", "a b")]), ("math/texx", [("paragraph", "a b")]),
     ("math/tex; x-mode=display", [("paragraph", "a x b")]), ("math/tex; mode=displayed", [("paragraph", "a x b")]),
     ("Math/TeX ; Mode=Display", [("paragraph", "a"), ("math", "x"), ("paragraph", "b")])],
)  # fmt: skip
def test_a_tex_script_is_one_by_its_type_and_mode(kind: str, expected: list[Any]) -> None:
    assert _kinds(f"<p>a <script type='{kind}'>x</script> b</p>") == expected


def test_cells_and_their_addresses_are_counted_one_by_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-056 point 12, ADR-057 point 7: past the bound the page is refused as a cell is made, before the cells and
    addresses after it; an address over whitespace alone is not resolved, one around the table is resolved once."""
    made: list[str] = []
    resolve = extracting._url

    def counted(base: str, value: Any, schemes: tuple[str, ...]) -> str | None:
        made.append(str(value))
        return resolve(base, value, schemes)

    monkeypatch.setattr(extracting, "_url", counted)
    monkeypatch.setattr(extracting, "OUTPUT_MAX", 6_000)
    row = "".join(f"<td><a href='/{n:03}'>{'x' * 40}</a>" for n in range(100))
    with pytest.raises(Invalid) as caught:
        extracting.extract(f"<table><tr>{row}<tr>{row}</table>", URL)
    assert caught.value.code == "AST_LIMIT_EXCEEDED"
    assert 0 < len(made) < 100  # the cells after, and their addresses, not made
    made.clear()
    cleaned("<a href='/t'><table><tr><td><a href='/blank'> </a>甲<td>乙<td>丙</table></a>")
    assert made == ["/t"]


@pytest.mark.parametrize(
    "inner",
    ["{t}", "<span>{t}</span>", "<a href='/t'>{t}</a>", "<del>{t}</del>"],
    ids=["in it", "in an element of no mark", "in a link", "in a deletion"],
)
def test_a_table_of_data_in_a_heading_is_a_block_of_its_own(inner: str) -> None:
    """ADR-057 point 3 (ADR-056 point 6): a table of data in a heading is a block of its own, read outside the
    heading's text, which is a heading before and after it; a mark around it is on its cells; the page's title, with
    no <title>, is its first heading."""
    data = "<table><tr><td>x<td>y</table>"
    found = extracted(f"<h2>前{inner.format(t=data)}后</h2>")
    blocks = found["blocks"]
    assert [(b["type"], b["text"], b["attrs"].get("level")) for b in blocks] == [
        ("heading", "前", 2), ("table", "x\ty", None), ("heading", "后", 2)]  # fmt: skip
    marks = [cell.get("marks") for cell in blocks[1]["attrs"]["cells"][0]]
    if "href" in inner:
        assert marks == [[{"type": "link", "start": 0, "end": 1, "href": "https://e.org/t"}]] * 2
    elif "del" in inner:
        assert marks == [[{"type": "del", "start": 0, "end": 1}]] * 2
    else:
        assert marks == [None, None]
    assert found["title"] == "前"


@pytest.mark.parametrize(
    "layout",
    ['<table role="presentation"><tr><td>1</td><td>2</td></tr></table>', "<table><tr><td>1<b>2</b></td></tr></table>"],
    ids=["it says so", "one cell"],
)
def test_a_table_that_lays_out_in_a_heading_is_the_heading_s_text(layout: str) -> None:
    """ADR-057 point 2 (ADR-056 point 6): a table that lays out the page is containers; in a heading, its text is the
    heading's, as a <div>'s is (the page's title, with no <title>, too); a block in it that is no container is one
    of its own, outside the heading."""
    found = extracted(f"<h2>前{layout}后</h2>")
    assert [(b["type"], b["text"], b["attrs"].get("level")) for b in found["blocks"]] == [("heading", "前12后", 2)]
    assert found["title"] == "前12后"
    found = extracted(f"<h2>前{layout.replace('2', '2<img src=/i.png>')}后</h2>")
    assert [(b["type"], b["attrs"].get("level")) for b in found["blocks"]] == [("heading", 2), ("image", None),
                                                                               ("heading", 2)]  # fmt: skip
    assert [b["text"] for b in found["blocks"] if b["type"] == "heading"] == ["前12", "后"]


def test_code_in_a_table_s_caption_is_its_text_as_written() -> None:
    """ADR-057 point 3: code in a table's caption is its text as written (math in it too), collapsed as the
    caption's is; none of its MathML is bounded (point 7)."""
    math = "<math><mi>x</mi><annotation encoding='application/x-tex'>T</annotation></math>"
    assert table(f"<table><caption>见<pre>{math}  y</pre></caption><tr><td>1<td>2</table>")["attrs"]["caption"] == (
        "见xT y")  # fmt: skip
    huge = "<math>" + "<mi>x</mi>" * 20_000 + "</math>"
    assert table(f"<table><caption><pre>{huge}</pre></caption><tr><td>1<td>2</table>")["attrs"]["caption"] == (
        "x" * 20_000)  # fmt: skip


def test_a_tex_annotation_s_text_is_its_own() -> None:
    """ADR-057 point 4: a TeX annotation's text is its own, not a formula's or an annotation's in it; one of none is
    blank (the next is taken)."""
    tex = "<annotation encoding='application/x-tex'>{}</annotation>"
    nested = "<math>" + tex.format("bad") + "</math>"
    for html, expected in ((tex.format(nested) + tex.format("good"), "good"), (tex.format(f"a{nested}b"), "ab"),
                           (tex.format("a<math><mi>z</mi></math>b"), "ab"), (tex.format("a<!-- c -->b"), "ab"),
                           (tex.format("a<annotation-xml>bad</annotation-xml>"), "a")):  # fmt: skip
        [math] = cleaned(f"<math display=block><mi>x</mi>{html}</math>")
        assert (math["text"], math["attrs"]["notation"]) == (expected, "tex")


def test_a_table_s_text_counts_as_its_cells_are_made(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-056 point 12, ADR-057 point 7: a cell's text is in the answer twice (its cell's, the table's): with 10,000
    bytes for the answer, six cells of 1,000 characters are past it before the seventh is made (its address is not
    resolved)."""
    made: list[str] = []
    resolve = extracting._url

    def counted(base: str, value: Any, schemes: tuple[str, ...]) -> str | None:
        made.append(str(value))
        return resolve(base, value, schemes)

    monkeypatch.setattr(extracting, "_url", counted)
    monkeypatch.setattr(extracting, "OUTPUT_MAX", 10_000)
    cells = "".join("<td>" + "x" * 1_000 for _ in range(6)) + "<td><a href='/seventh'>y</a>"
    with pytest.raises(Invalid) as caught:
        extracting.extract(f"<table><tr>{cells}<td>z</table>", URL)
    assert caught.value.code == "AST_LIMIT_EXCEEDED"
    assert made == []


def test_a_cell_counts_its_keys_its_text_twice_and_the_tab_before_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-056 point 12, ADR-057 point 7: one more cell of "xy" in a row adds to the answer, as it is counted, its
    keys, its text twice (its cell's, the table's) and the tab before it in the table's text: the least answer a page
    of 11 such cells is let through with is that much more than one of 10."""

    def least(cells: int) -> int:
        html = "<table><tr>" + "<td>xy" * cells + "</table>"
        low, high = 0, 100_000
        while low < high:  # the least OUTPUT_MAX the page is not refused with
            middle = (low + high) // 2
            monkeypatch.setattr(extracting, "OUTPUT_MAX", middle)
            try:
                extracted(html)
            except Invalid as refused:
                assert refused.code == "AST_LIMIT_EXCEEDED"
                low = middle + 1
            else:
                high = middle
        return low

    assert least(11) - least(10) == extracting.CELL_SKELETON + 2 * len("xy") + len("\\t")  # a tab, as JSON writes it


@pytest.mark.parametrize(
    ("after", "kept"),
    [("<td><a href='/late'>" + "y" * 801 + "</a>", True), ("<td>" + "x" * 802 + "<td><a href='/late'>y</a>", False),
     ("<td>" + "x" * 801 + "<td><a href='/late'>y</a>", False),
     ("<td>" + "x" * 801 + "<tr><td><a href='/late'>y</a>", False),
     ("<td><a href='/late'>" + "y" * 802 + "</a>", False)],
    ids=["at the bound", "past it", "at it, a cell after", "at it, a row after", "past it, in a link"],
)  # fmt: skip
def test_a_table_past_a_block_s_text_is_refused_as_its_cells_are_made(
    monkeypatch: pytest.MonkeyPatch, after: str, kept: bool
) -> None:
    """ADR-057 point 7: a table's text (its cells', a tab or a line between them) is bounded as a block's, as its
    cells are made: once past 200,000 characters (a cell's text or the tab or line before one) no address is resolved;
    200,000 are kept."""
    made: list[str] = []
    resolve = extracting._url

    def counted(base: str, value: Any, schemes: tuple[str, ...]) -> str | None:
        made.append(str(value))
        return resolve(base, value, schemes)

    monkeypatch.setattr(extracting, "_url", counted)
    full = "".join("<td>" + "x" * 1_000 for _ in range(199))  # 199,000 characters, 198 tabs, and one before the next
    if kept:
        block = table(f"<table><tr>{full}{after}</table>")
        assert (len(block["text"]), made) == (200_000, ["/late"])
    else:
        with pytest.raises(Invalid) as caught:
            extracting.extract(f"<table><tr>{full}{after}</table>", URL)
        assert (caught.value.code, made) == ("AST_LIMIT_EXCEEDED", [])


def test_addresses_in_cells_count_in_the_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-056 point 12, ADR-057 point 7: a cell's resolved addresses are in the answer: 40 cells whose links are 200
    characters longer are refused where those with short ones are not (the text is the same)."""

    def page(path: str) -> str:
        return "<table><tr>" + "".join(f"<td><a href='/{n:02}{path}'>x</a>" for n in range(40)) + "</table>"

    monkeypatch.setattr(extracting, "OUTPUT_MAX", 6_000)
    assert len(table(page(""))["attrs"]["cells"][0]) == 40
    with pytest.raises(Invalid) as caught:
        extracting.extract(page("p" * 200), URL)
    assert caught.value.code == "AST_LIMIT_EXCEEDED"


def test_a_tex_script_s_tex_counts_in_the_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-057 point 5: the TeX a mark keeps is in the answer: with 4,000 bytes for it, a TeX script of 5,000 spaces
    between two letters is refused, one of 1,000 is not (either shows as "x y")."""

    def page(spaces: int) -> str:
        return f"<p>设 <script type='math/tex'>x{' ' * spaces}y</script> 为</p>"

    monkeypatch.setattr(extracting, "OUTPUT_MAX", 4_000)
    assert cleaned(page(1_000))[0]["text"] == "设 x y 为"
    with pytest.raises(Invalid) as caught:
        extracting.extract(page(5_000), URL)
    assert caught.value.code == "AST_LIMIT_EXCEEDED"


@pytest.mark.parametrize("size", [200_000, 200_001])
def test_a_paragraph_past_its_bound_is_refused_before_its_marks_are_trimmed(
    monkeypatch: pytest.MonkeyPatch, size: int
) -> None:
    """ADR-056 point 12: a paragraph of more text than a block may hold is refused before an index of its text is made
    for its marks (no count of its whitespace taken); one of as much as it may hold is kept, its mark trimmed."""
    counts: list[int] = []
    real = itertools.accumulate

    def counted(*args: Any, **kwargs: Any) -> Any:
        counts.append(size)
        return real(*args, **kwargs)

    monkeypatch.setattr(extracting, "accumulate", counted)
    page = "<p><del>a</del>" + "x" * (size - 1) + "</p>"
    if size > extracting.TEXT_MAX:
        with pytest.raises(Invalid) as caught:
            extracting.extract(page, URL)
        assert (caught.value.code, counts) == ("AST_LIMIT_EXCEEDED", [])
    else:
        [paragraph] = cleaned(page)
        assert (paragraph["attrs"]["marks"], counts) == ([{"type": "del", "start": 0, "end": 1}], [size])


@pytest.mark.parametrize(
    "html",
    [
        "<figure><img src=/i.png><figcaption>{t}</figcaption></figure>",
        "<table><caption>{t}</caption><tr><td>1<td>2</table>",
    ],
    ids=["a figure's", "a table's"],
)
def test_a_caption_is_no_block_s_text(html: str) -> None:
    """ADR-057 point 7 (ADR-056 points 9 and 12): a caption is an attribute, not a block's text: past a block's bound
    (200,000 characters) it is kept (the answer's size bounds it)."""
    found = [b for b in cleaned(html.format(t="x" * 200_001)) if b["type"] in ("image", "table")]
    assert [len(b["attrs"]["caption"]) for b in found] == [200_001]


@pytest.mark.parametrize("space", ["\u3000", "\u00a0"])
def test_a_paragraph_of_whitespace_alone_past_the_bound_is_none(space: str) -> None:
    """ADR-056 points 5 and 12: whitespace alone (of any kind) makes no paragraph, however long, a mark around it or
    not: the bound is a block's text's, and no block is made of it."""
    for paragraph in (space * 200_001, f"<del>{space * 200_001}</del>"):
        assert _kinds(f"<p>正文</p><p>{paragraph}</p>") == [("paragraph", "正文")]


@pytest.mark.parametrize("image", ["", "<img src=/i.png>"], ids=["no image", "an image"])
def test_a_marked_caption_past_the_bound_is_refused_before_its_marks_are_trimmed(
    monkeypatch: pytest.MonkeyPatch, image: str
) -> None:
    """ADR-057 point 7 (ADR-056 points 9 and 12): a caption with a mark is read where it is, a paragraph: past a
    block's bound it is refused before any mark is trimmed (no index of where their ends stop); whether it has a mark
    is told, when an image could take it, by one count of its whitespace."""
    counts: list[str] = []
    accumulated, trimmed = itertools.accumulate, bisect.bisect_left

    def counted(*args: Any, **kwargs: Any) -> Any:
        counts.append("accumulate")
        return accumulated(*args, **kwargs)

    def bisected(*args: Any, **kwargs: Any) -> Any:
        counts.append("bisect")
        return trimmed(*args, **kwargs)

    monkeypatch.setattr(extracting, "accumulate", counted)
    monkeypatch.setattr(extracting, "bisect_left", bisected)
    with pytest.raises(Invalid) as caught:
        extracting.extract(f"<figure>{image}<figcaption><del>a</del>{'x' * 200_000}</figcaption></figure>", URL)
    assert (caught.value.code, counts) == ("AST_LIMIT_EXCEEDED", ["accumulate"] if image else [])


class _Spent(Exception):
    pass


def test_marks_are_trimmed_in_one_pass_over_the_text() -> None:
    """A cell of 512 marks around 20,000 line breaks (read as containers: past 1,000 characters): its marks are trimmed
    in one pass over its text when it is read, and not when it is measured (no clock: the instructions run in
    _Inline.done are counted, and the run stopped past 400,000; it takes about 280,000 on Python 3.12, twice that if
    the cell is measured with its marks, hundreds of times that with a pass over the text for each mark)."""
    monitoring = sys.monitoring
    tool, run = 3, 0

    def instruction(code: CodeType, offset: int) -> None:
        nonlocal run
        run += 1
        if run > 400_000:
            raise _Spent

    cell = "<td>a" + "<del>" * 512 + "<br>" * 20_000 + "</del>" * 512 + "b"
    done = extracting._Inline.done.__code__
    monitoring.use_tool_id(tool, "a test")
    try:
        monitoring.register_callback(tool, monitoring.events.INSTRUCTION, instruction)
        monitoring.set_local_events(tool, done, monitoring.events.INSTRUCTION)
        found = cleaned(f"<table><tr>{cell}<td>c</table>")
    finally:
        monitoring.set_local_events(tool, done, 0)
        monitoring.register_callback(tool, monitoring.events.INSTRUCTION, None)
        monitoring.free_tool_id(tool)
    assert [b["type"] for b in found] == ["paragraph", "paragraph"]
    assert len(found[0]["text"]) == 20_002


@pytest.mark.parametrize("space", ["\u3000", "\u00a0"])
def test_marks_over_wide_whitespace_are_told_in_one_pass(monkeypatch: pytest.MonkeyPatch, space: str) -> None:
    """512 marks around 20,000 U+3000 (or U+00A0: no line breaks, so none are trimmed): whether a mark holds text is
    found without a search of its text for each mark (the characters NOT_SPACE searches are counted: under ten times
    the text's, where a search per mark would be 512 times it)."""
    real = extracting.NOT_SPACE
    searched = 0

    class Counted:
        def search(self, text: str, start: int = 0, end: int | None = None) -> Any:
            nonlocal searched
            end = len(text) if end is None else end
            searched += max(end - start, 0)
            return real.search(text, start, end)

    monkeypatch.setattr(extracting, "NOT_SPACE", Counted())
    found = cleaned("<p>a" + "<del>" * 512 + space * 20_000 + "</del>" * 512 + "b</p>")
    assert len(found[0]["text"]) == 20_002
    assert searched < 200_000


def test_mathml_is_bounded_in_the_body_only() -> None:
    """ADR-057 point 7: the page's MathML is bounded where it is read, in the body; a formula out of the body is not
    read, nor one a page writes as a TeX script (it has no MathML: its TeX is a block's text, or a mark's)."""
    aside = "<aside><math><annotation-xml>" + "y" * 200_001 + "</annotation-xml></math></aside>"
    assert _kinds("<article><p>" + "正文" * 10 + "</p></article>" + aside) == [("paragraph", "正文" * 10)]
    code = "<pre>a<math>" + "<mi>x</mi>" * 20_000 + "</math></pre>"  # code: its text as written, no MathML
    assert _kinds(code) == [("code", "a" + "x" * 20_000)]
    tex = "x" * 199_990
    [paragraph] = cleaned(f"<p>a <script type='math/tex'>{tex}</script></p>")
    assert paragraph["attrs"]["marks"] == [{"type": "math", "start": 2, "end": 199_992, "notation": "tex", "tex": tex}]


def test_a_formula_s_tex_is_its_own() -> None:
    """ADR-057 point 4: a formula's TeX is its own annotation's, not one in a formula in it (its MathML)."""
    inner = "<annotation-xml><math><annotation encoding='application/x-tex'>bad</annotation></math></annotation-xml>"
    [math] = cleaned(f"<math display=block><mi>x</mi>{inner}<annotation encoding='application/x-tex'>good</annotation>"
                     "</math>")  # fmt: skip
    assert (math["text"], math["attrs"]["notation"]) == ("good", "tex")
    [math] = cleaned(f"<math display=block><mi>x</mi>{inner}</math>")
    assert (math["text"], math["attrs"]["notation"]) == ("x", "text")
    assert "bad" in math["attrs"]["mathml"]
    nested = "<mrow><math><annotation encoding='application/x-tex'>bad</annotation></math></mrow>"  # first in it
    [math] = cleaned(f"<math display=block>{nested}<annotation encoding='application/x-tex'>good</annotation></math>")
    assert (math["text"], math["attrs"]["notation"]) == ("good", "tex")
    [math] = cleaned(f"<math display=block><mi>x</mi><!-- not shown -->{nested}</math>")
    assert (math["text"], math["attrs"]["notation"]) == ("x", "text")


def test_an_inline_tex_script_keeps_its_tex_as_written() -> None:
    """ADR-057 points 5 and 6: inline math a page writes as a TeX script has no MathML; its mark keeps its TeX as
    written (a newline ends a TeX comment), as the paragraph's text is collapsed."""
    marks = [cleaned(f"<p>a <script type='math/tex'>{tex}</script> c</p>")[0]["attrs"]["marks"]
             for tex in (" a%note\n+b ", "a%note +b")]  # fmt: skip
    assert [mark[0]["tex"] for mark in marks] == ["a%note\n+b", "a%note +b"]
    assert "tex" not in cleaned(f"<p>设 {KATEX.format(tex='a')} 为</p>")[0]["attrs"]["marks"][0]  # its MathML has it


def test_code_scores_as_written() -> None:
    """ADR-056 point 5: math in code is code (its text as written) when the body is scored, not a formula; so in a
    candidate in code."""
    code = "<article><pre><math><mi>123456</mi><annotation encoding='application/x-tex'>x</annotation></math></pre>"
    assert _kinds(code + "</article><main>ab</main>") == [("code", "123456x")]
    soup = BeautifulSoup(code.replace("<math>", "<p>a<math>").replace("</pre>", "</p></pre>"), "html.parser")
    assert isinstance(soup.p, Tag)
    assert extracting._score(soup.p, {}) == len("a123456x")


@pytest.mark.parametrize(
    ("tex", "expected"),
    [("abcde", [("math", "abcde")]), ("abc", [("paragraph", "四个字符")]), ("a b c", [("paragraph", "四个字符")])],
    ids=["five against four", "three against four", "three and two spaces against four"],
)
def test_a_formula_scores_its_text_once(tex: str, expected: list[Any]) -> None:
    """ADR-057 point 4: a formula scores the text it is read as (its TeX, not what it shows: x), once; an article of
    it holds half the page's text or not."""
    math = f"<math display=block><mi>x</mi><annotation encoding='application/x-tex'>{tex}</annotation></math>"
    assert _kinds(f"<article>{math}</article><main>四个字符</main>") == expected


def test_a_formula_named_the_main_is_read_from_its_block() -> None:
    math = "<math display=block role=main><mi>x</mi><annotation encoding='application/x-tex'>" + "t" * 20
    assert _kinds(f"<div>{math}</annotation></math><p>旁注</p></div><aside><p>其他十个字其他十个字</p></aside>") == [
        ("math", "t" * 20), ("paragraph", "旁注")]  # fmt: skip


def test_an_inline_formula_named_the_main_is_read_from_its_block() -> None:
    """The main the page names inline is the body alone (the S3 fix, closing check C-F02), but not a formula: it is read
    whole, its TeX and its MathML, from the block it is in, as one shown as a block is (landing review R1 F02)."""
    tex = "\\frac{a}{b}" * 3
    found = cleaned(f"<div><p>注<math role=main><mi>x</mi><annotation encoding='application/x-tex'>{tex}</annotation>"
                    "<annotation-xml><div>不是正文</div></annotation-xml></math></p></div>")  # fmt: skip
    assert [(b["type"], b["text"]) for b in found] == [("paragraph", "注" + tex)]
    (mark,) = found[0]["attrs"]["marks"]
    assert (mark["type"], mark["notation"], mark["start"], mark["end"]) == ("math", "tex", 1, 1 + len(tex))
    assert mark["mathml"].startswith("<math")
    assert "<annotation-xml><div>不是正文</div></annotation-xml>" in mark["mathml"]


def test_a_formula_is_read_once_however_deep_the_candidates(monkeypatch: pytest.MonkeyPatch) -> None:
    """A formula in 40 nested candidates for the body is read once to score them (and once for its mark)."""
    calls: list[int] = []
    read = extracting._formula

    def counted(math: Any) -> tuple[str, str]:
        calls.append(1)
        return read(math)

    monkeypatch.setattr(extracting, "_formula", counted)
    page = "<div role=main>" * 40 + "<p>a<math>" + "<mi>x</mi>" * 50 + "</math></p>" + "</div>" * 40
    assert _kinds(page) == [("paragraph", "a" + "x" * 50)]
    assert len(calls) == 2


def test_a_caption_with_a_block_only_in_math_is_the_image_s() -> None:
    """ADR-057 point 4: a block in a formula's annotation is none of the page's; a caption of text alone (the formula
    shows nothing: no mark) is the image's."""
    found = cleaned("<figure><img src=/i.png><figcaption>图注<math><annotation-xml><div>备用</div></annotation-xml>"
                    "</math></figcaption></figure>")  # fmt: skip
    assert [(b["type"], b["attrs"].get("caption")) for b in found] == [("image", "图注")]


TEX_AS_WRITTEN = "x%note\n+y  z"  # a line break ends a TeX comment; two spaces


@pytest.mark.parametrize(
    "formula",
    ["<math display=block><semantics><mi>x</mi><annotation encoding='application/x-tex'>{t}</annotation></semantics>"
     "</math>", "<script type='math/tex; mode=display'>{t}</script>",
     "<math><mi>x</mi><annotation encoding='application/x-tex'>{t}</annotation></math>",
     "<script type='math/tex'>{t}</script>"],
    ids=["display MathML", "display script", "inline MathML", "inline script"],
)  # fmt: skip
def test_a_formula_in_a_table_s_caption_keeps_its_tex_as_written(formula: str) -> None:
    """ADR-057 points 3 and 4: a caption keeps no mark, so a formula in it is its TeX as written (its ends trimmed): a
    line break ends a TeX comment, spaces are as the page wrote them; the text around it is collapsed."""
    caption = "式  " + formula.format(t=f" {TEX_AS_WRITTEN} ") + "  完"
    found = table(f"<table><caption>{caption}</caption><tr><td>a<td>b</table>")
    assert found["attrs"]["caption"] == f"式 {TEX_AS_WRITTEN} 完"


def _tree(blocks: list[dict[str, Any]]) -> list[Any]:
    return [(b["type"], b["text"], _tree(b["children"])) for b in blocks]


@pytest.mark.parametrize("size", [200_000, 200_001])
@pytest.mark.parametrize(
    ("html", "expected"),
    [("<blockquote>{w}<p>正文</p></blockquote>", [("quote", "", [("paragraph", "正文", [])])]),
     ("<ul><li>{w}<p>正文</p></li></ul>", [("list", "", [("list_item", "", [("paragraph", "正文", [])])])]),
     ("<ul><li>{w}</li></ul>", [("list", "", [("list_item", "", [])])])],
    ids=["a quote", "an item", "an item alone"],
)  # fmt: skip
def test_a_quote_or_an_item_of_whitespace_alone_has_no_text_past_the_bound_or_not(
    html: str, expected: list[Any], size: int
) -> None:
    """ADR-057 point 7: whitespace alone (U+3000) is no text of a paragraph's, nor of a quote's or an item's, however
    long: their text is empty, their blocks kept, the page not refused."""
    assert _tree(cleaned(html.format(w="\u3000" * size))) == expected


def test_a_table_in_a_formula_or_in_code_is_not_told_data_or_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-057 points 2 and 4: a table in a formula (its MathML) or in code (text as written) is read as neither: no
    cell of it is measured to tell, no formula in it is read. A table of data in one that lays out the page is told."""
    measured: list[str] = []
    measure = extracting._cell_text
    read: list[str] = []
    formula = extracting._formula

    def measured_cell(cell: Tag, base: str) -> str:
        measured.append(cell.get_text())
        return measure(cell, base)

    def read_formula(math: Tag) -> tuple[str, str]:
        read.append(str(math.get("id", "")))
        return formula(math)

    monkeypatch.setattr(extracting, "_cell_text", measured_cell)
    monkeypatch.setattr(extracting, "_formula", read_formula)
    inner = "<table><tr><td>甲<math id=inner><mi>y</mi></math><td>乙</table>"
    page = (f"<p>正文</p><math display=block><mi>x</mi><annotation-xml encoding='text/html'>{inner}</annotation-xml>"
            f"</math><pre>{inner}</pre>")  # fmt: skip
    assert _kinds(page) == [("paragraph", "正文"), ("math", "x"), ("code", "甲y乙")]
    assert (measured, "inner" in read) == ([], False)
    assert _kinds("<table><tr><td><table><tr><td>丙<td>丁</table><td>旁</table>") == [
        ("table", "丙\t丁"), ("paragraph", "旁")]  # fmt: skip
    assert measured == ["丙", "丁"]


def test_cells_count_outside_the_answer_s_strings_as_they_are_made(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-056 point 12, ADR-057 point 7: a cell's keys are what the worker reads outside the answer's strings
    (SKELETON_MAX, the answer's size left as it is), counted as the cell is made: one more cell adds as many bytes as a
    cell's JSON outside its strings (their quotes counted); past the bound, the cells after are not made, their
    addresses not resolved."""
    keys = len(re.sub(r'"[^"]*"', '""', json.dumps({"text": "xy", "header": False})))
    made: list[str] = []
    resolve = extracting._url

    def counted(base: str, value: Any, schemes: tuple[str, ...]) -> str | None:
        made.append(str(value))
        return resolve(base, value, schemes)

    def least(cells: int) -> int:
        html = "<table><tr>" + "<td>xy" * cells + "</table>"
        low, high = 0, 100_000
        while low < high:  # the least SKELETON_MAX the page is not refused with
            middle = (low + high) // 2
            monkeypatch.setattr(extracting, "SKELETON_MAX", middle)
            try:
                extracted(html)
            except Invalid as refused:
                assert refused.code == "AST_LIMIT_EXCEEDED"
                low = middle + 1
            else:
                high = middle
        return low

    assert least(11) - least(10) == keys
    monkeypatch.setattr(extracting, "_url", counted)
    page = "<table><tr>" + "<td>xy" * 10 + "<td><a href='/late'>y</a></table>"
    monkeypatch.setattr(extracting, "SKELETON_MAX", least(5))
    with pytest.raises(Invalid) as caught:
        extracting.extract(page, URL)
    assert (caught.value.code, made) == ("AST_LIMIT_EXCEEDED", [])
    monkeypatch.setattr(extracting, "SKELETON_MAX", least(10) + 1_000)
    assert (len(table(page)["attrs"]["cells"][0]), made) == (11, ["/late"])


@pytest.mark.parametrize(("blank", "expected"), [("<br>", "A\nB"), ("\u3000", "A \u3000 B")],
                         ids=["a line break", "U+3000"])  # fmt: skip
def test_a_caption_of_whitespace_alone_in_a_mark_is_the_image_s(blank: str, expected: str) -> None:
    """ADR-056 point 9: a mark over whitespace alone is none, around a caption too: a caption of whitespace alone in a
    deletion is the image's, as the others are (its line break, its U+3000 between theirs)."""
    found = cleaned(f"<figure><img src=/i.png><figcaption>A</figcaption><del><figcaption>{blank}</figcaption></del>"
                    "<figcaption>B</figcaption></figure>")  # fmt: skip
    assert [(b["type"], b["attrs"].get("caption")) for b in found] == [("image", expected)]


@pytest.mark.parametrize(
    ("caption", "expected"),
    [("<br>摄影 <a href='/p'>甲</a>", [("image", "", None, []), ("paragraph", "摄影 甲", None, ["link"])]),
     ("<br>a<del> </del>bc", [("image", "", "a bc", [])])],
    ids=["a link of one letter at its end", "a deleted space"],
)  # fmt: skip
def test_a_caption_s_marks_are_told_on_its_text_as_trimmed(caption: str, expected: list[Any]) -> None:
    """ADR-056 point 9: whether a caption has a mark is told on its text as trimmed (the line break it starts with left
    out): a link over its last letter is one (the caption is read where it is, the link kept); a deleted space is none
    (the caption is the image's)."""
    found = cleaned(f"<figure><img src=/i.png><figcaption>{caption}</figcaption></figure>")
    assert [(b["type"], b["text"], b["attrs"].get("caption"), [m["type"] for m in b["attrs"].get("marks", [])])
            for b in found] == expected  # fmt: skip


def test_a_heading_s_text_in_an_element_with_an_image_is_where_the_heading_is() -> None:
    """ADR-056 point 6: a heading's text in an element of no mark that holds an image is the heading's, where the
    heading is (not the element its text is in); the image is a block of its own."""
    found = cleaned("<h2><span>标题<img src=/i.png alt=''></span></h2>")
    assert [(b["type"], b["text"], b["origin"]["locator"]) for b in found] == [
        ("heading", "标题", "h2"), ("image", "", "h2 > span > img")]  # fmt: skip


@pytest.mark.parametrize(
    ("html", "expected"),
    [("<div>前<table role=presentation>中</table>后</div>",
      [("paragraph", "前", "div"), ("paragraph", "中", "div > table"), ("paragraph", "后", "div")]),
     ("<h2>前<table role=presentation>中</table>后</h2>", [("heading", "前中后", "h2")]),
     ("<div>前<table role=presentation><caption>说明</caption>中</table>后</div>",
      [("paragraph", "前", "div"), ("paragraph", "说明", "div > table > caption"), ("paragraph", "中", "div > table"),
       ("paragraph", "后", "div")])],
    ids=["in a container", "in a heading: its text", "its caption a container too"],
)  # fmt: skip
def test_a_table_that_lays_out_text_alone_is_a_container(html: str, expected: list[Any]) -> None:
    """ADR-057 point 2: a table that says it lays out the page is a container, though no cell is in it: its text is a
    paragraph of its own, apart from the text around it, or in a heading the heading's; its caption is read (a table
    of data with no row keeps only what is in no cell)."""
    found = cleaned(html)
    assert [(b["type"], b["text"], b["origin"]["locator"]) for b in found] == expected


def test_a_table_in_code_in_a_cell_is_its_text(monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR-057 point 2 (ADR-056 point 8): a table or a heading in code in a cell is the code's text, as written: the
    table it is in still holds data, both cells kept, the code marked."""
    found = table("<table><tr><td><pre><table><tr><td>甲<td>乙</table></pre><td>丙</table>")
    assert found["attrs"]["cells"] == [
        [{"text": "甲乙", "header": False, "marks": [{"type": "code", "start": 0, "end": 2}]},
         {"text": "丙", "header": False}]]  # fmt: skip


@pytest.mark.parametrize(
    ("block", "kind"),
    [("<math display=block><mi>x</mi></math>", "math"), ("<img src=/i.png>", "image")],
    ids=["display math", "an image"],
)
def test_a_block_in_elements_read_through_is_searched_once(
    monkeypatch: pytest.MonkeyPatch, block: str, kind: str
) -> None:
    """ADR-056 point 6, ADR-057 point 4: 512 elements of no mark, one in another, around a block and 20,000 line
    breaks are read through, each searched for a block once: as many tests of what a block is with the block first as
    with it last, at most a few for each element of the page (not each again for each element around it)."""
    tests = [0]
    told = extracting._is_block

    def counted(tag: Tag, kinds: frozenset[str] = extracting.BLOCKS) -> bool:
        tests[0] += 1
        return told(tag, kinds)

    monkeypatch.setattr(extracting, "_is_block", counted)
    found: list[int] = []
    for body in (block + "<br>" * 20_000, "<br>" * 20_000 + block):
        tests[0] = 0
        page = "<p>正文</p>" + "<span>" * 512 + body + "</span>" * 512
        assert [b["type"] for b in cleaned(page)] == ["paragraph", kind]
        found.append(tests[0])
    assert max(found) < 4 * (512 + 20_000 + 2)


@pytest.mark.parametrize("size", [200_000, 200_001])
@pytest.mark.parametrize(
    "html", ["<pre>{t}</pre>", "<script type='math/tex; mode=display'>{t}</script>"], ids=["code", "a TeX script"]
)
def test_a_block_s_text_past_its_bound_is_refused_where_the_block_is_made(html: str, size: int) -> None:
    """ADR-056 point 12, ADR-057 point 7: a block's text is bounded where the block is made, not a paragraph's alone:
    code of 200,001 characters, or the TeX of a script's formula (no MathML of the page's to bound), refuses the page;
    200,000 are kept."""
    page = html.format(t="x" * size)
    if size == 200_000:
        assert [len(b["text"]) for b in cleaned(page)] == [size]
    else:
        with pytest.raises(Invalid) as caught:
            extracting.extract(page, URL)
        assert caught.value.code == "AST_LIMIT_EXCEEDED"


def test_a_container_in_a_heading_is_its_text_in_a_link_around_blocks() -> None:
    """ADR-056 point 6: in a heading a container is the heading's text, its marks kept, though the link around the
    heading (a card) is read as a container of blocks: whether an element holds a block is told for where it is read
    (in a heading, only a block that is no container is one), not as it was told outside the heading."""
    found = cleaned("<a href=/p><h2>标<del>题<div>副</div></del></h2><p>摘要</p></a>")
    assert [(b["type"], b["text"], [(m["type"], m["start"], m["end"]) for m in b["attrs"].get("marks", [])])
            for b in found] == [("heading", "标题副", [("link", 0, 3), ("del", 1, 3)]),
                                ("paragraph", "摘要", [("link", 0, 2)])]  # fmt: skip


@pytest.mark.parametrize(
    ("cell", "text"),
    [("\u00a0", "\u00a0"), ("\u3000", "\u3000"), ("<pre>  </pre>", ""), ("<del>\u00a0</del>", "\u00a0"), (" ", "")],
    ids=["U+00A0", "U+3000", "code of spaces", "U+00A0 deleted", "an ASCII space"],
)
def test_a_cell_of_whitespace_alone_is_as_the_cell_has_it(cell: str, text: str) -> None:
    """ADR-057 points 3 and 7: whitespace alone is no paragraph's text, but a cell's text is as the cell has it: U+00A0
    and U+3000 are text as any other (an ASCII space is not shown); code of spaces alone is no code (ADR-068 point 1);
    no mark is over whitespace alone."""
    entry = table(f"<table><tr><td>{cell}<td>乙</table>")["attrs"]["cells"][0][0]
    assert entry == {"text": text, "header": False}
