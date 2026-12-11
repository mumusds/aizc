"""A page cleaned into blocks (T007 slices 3 and 4, ADR-056 and ADR-057; docs/10 sections 2, 3 and 8).

Deterministic, no model; run in the parsing child (child.py). In order:

0. Code first (docs/36 section 2, ADR-068; code.py): each code container (a <pre>, a cell classed `code` with no
   <pre>) is read before anything else reads the page: its language, its lines, the decoration in it and the
   line-number columns beside it taken out. It gives way to a <pre> of its code alone, which no later step reads into;
   one with no code goes, and so does a <pre> of line numbers in a highlighter's gutter.
1. The tree as a browser builds it where html.parser does not: an element a browser closes when the next of its kind
   starts (`<p>a<p>b`, `<li>a<li>b`, a <dt> or <dd> in another, a cell in a cell, a row in a row or a cell) is moved
   out of the one it was parsed into, with what follows it. A tree nested deeper than DOM_DEPTH is refused
   (AST_LIMIT_EXCEEDED). Math a page writes as a `math/tex` script, and KaTeX's display math, become <math> elements.
2. What is dropped: scripts, styles, frames, embedded objects, media, form controls, navigation, dialogs, elements
   marked aria-hidden, tracking pixels (an image 0 or 1 pixel wide or high), and advertising the page marks as such
   (`data-ad`, a class or id that is an advertising token). Each drop is recorded (rule, where, characters of text; no
   text), except tags that hold none of the page's content (SILENT). Content hidden by a style or the `hidden`
   attribute is kept: a page fetched without running its scripts holds its body that way (a WeChat article's, the rest
   of a "read more"). A form, a header, a footer or an aside is content when it is in the body.
3. The body: the page's <article> with the most text (link text not counted) if it holds at least half of the page's,
   else its <main> the same way, else the element whose paragraphs hold the most text, else the whole page.
4. Its content as blocks, in document order: headings, paragraphs, lists and their items, code (step 0's, with its
   language when the page gave one), tables (each cell's text, whether a header, its spans; a table that lays out the
   page, not data, is read as containers), math (its TeX when the page gives it, else its text, and the page's
   MathML), images (where the page says to load them from, with alt and caption; not fetched here), quotes, dividers.
   A container's text is its own; what follows a nested block in it is a paragraph. An inline element that holds a
   block is read as a container. Whitespace is collapsed as a browser shows it, a <br> is a line break, and links,
   code, superscripts, subscripts, deletions and inline math are marks on the text (code-point offsets). A short
   paragraph that asks the reader to follow or scan (PROMO) is kept, folded. Ids are b_1, b_2, … in document order;
   each block's hash is canonical.block_hash. Past the AST's bounds (a block's text, its children, its depth, the
   blocks in all) the page is refused, AST_LIMIT_EXCEEDED, never cut short.
"""

import copy
import re
import sys
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import datetime
from typing import Any, cast
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from bs4.element import NavigableString, PageElement, PreformattedString, Tag

from app.content import code as code_blocks
from app.content.canonical import DATE_TIME, LIMIT, MAX_BLOCKS, Invalid, block_hash, walk

DOM_DEPTH = 1024  # elements nested in the page
CHILDREN_MAX = 10_000  # a block's children (contracts/content.schema.json)
TEXT_MAX = 200_000  # a block's text
REPORT_MAX = 1_000  # drops recorded one by one; past it, counted
TITLE_MAX = 500
AUTHOR_MAX = 200
DESCRIPTION_MAX = 1000  # resources.page_description's CHECK (ADR-081 point 2)
URL_MAX = 4_096  # a link's or an image's address; a longer one is not kept
PROMO_MAX = 120  # a paragraph longer than this is no such call, whatever it says

# What cleaning drops: what the page does not show as text (app.content.code.UNREAD, which code, made whole first, does
# not read either: a form's controls and what they offer, a datalist's options, an option or optgroup outside a select
# too, ADR-084 point 6, R2-04), and navigation; none of them body, the text around them is.
DROPPED = code_blocks.UNREAD | {"nav"}
SILENT = code_blocks.SILENT  # none of the page's content
# The attributes MathML shows a formula with (MathML Core and MathML 3's presentation and annotation attributes), the
# only ones a page's MathML keeps: none that runs (on...), styles or holds an address, under any name, nor HTML's in it
# (an image's srcset in mtext or annotation-xml): ADR-084 point 6, R1-02, extract review R2-08. MathML 3's
# presentation attributes all (maction's choice, a table's layout, elementary math, line breaking, the deprecated
# font and color ones: R3-04) and MathML 4's intent and arg, but none naming an address (href, src, altimg, and
# altimg's size with it, definitionURL, macros) or another element (id, xref, indenttarget); mglyph's alt and an
# annotation's cd and name too (R5-04). Names as the parser gives them, in lower case.
MATH_KEPT = frozenset({"accent", "accentunder", "actiontype", "align", "alignmentscope", "alt", "alttext", "arg",
                       "background", "bevelled", "cd", "charalign", "charspacing", "close", "color", "columnalign",
                       "columnlines", "columnspacing", "columnspan", "columnwidth", "crossout", "decimalpoint",
                       "denomalign", "depth", "dir", "display", "displaystyle", "edge", "encoding", "equalcolumns",
                       "equalrows", "fence", "fontfamily", "fontsize", "fontstyle", "fontweight", "form", "frame",
                       "framespacing", "groupalign", "height", "indentalign", "indentalignfirst", "indentalignlast",
                       "indentshift", "indentshiftfirst", "indentshiftlast", "infixlinebreakstyle", "intent", "largeop",
                       "leftoverhang", "length", "linebreak", "linebreakmultchar", "linebreakstyle", "lineleading",
                       "linethickness", "location", "longdivstyle", "lquote", "lspace", "mathbackground", "mathcolor",
                       "mathsize", "mathvariant", "maxsize", "maxwidth", "mediummathspace", "minlabelspacing",
                       "minsize", "mode", "movablelimits", "mslinethickness", "name", "notation", "numalign", "open",
                       "overflow", "position", "rightoverhang", "rowalign", "rowlines", "rowspacing", "rowspan",
                       "rquote", "rspace", "scriptlevel", "scriptminsize", "scriptsizemultiplier", "selection",
                       "separator", "separators", "shift", "side", "stackalign", "stretchy", "subscriptshift",
                       "superscriptshift", "symmetric", "thickmathspace", "thinmathspace", "valign",
                       "verythickmathspace", "verythinmathspace", "veryverythickmathspace", "veryverythinmathspace",
                       "voffset", "width", "xmlns"})  # fmt: skip
# MathML's elements (MathML 3's presentation and annotation ones, MathML Core's): MATH_KEPT is theirs. Any other in a
# formula, HTML in annotation-xml or mtext, keeps no attribute: a name MathML has may be an address in HTML, a table's
# background (extract review R4-01); so does one of their names where a browser parses HTML (_math_elements).
MATH_ELEMENTS = frozenset({"annotation", "annotation-xml", "maction", "maligngroup", "malignmark", "math", "menclose",
                           "merror", "mfenced", "mfrac", "mglyph", "mi", "mlabeledtr", "mlongdiv", "mmultiscripts",
                           "mn", "mo", "mover", "mpadded", "mphantom", "mprescripts", "mroot", "mrow", "ms",
                           "mscarries", "mscarry", "msgroup", "msline", "mspace", "msqrt", "msrow", "mstack", "mstyle",
                           "msub", "msubsup", "msup", "mtable", "mtd", "mtext", "mtr", "munder", "munderover", "none",
                           "semantics"})  # fmt: skip
# Where a browser parses HTML in a formula (HTML's integration points): a token element's content but mglyph and
# malignmark, and annotation-xml's whose encoding is HTML's (R5-03).
TOKENS = frozenset({"mi", "mn", "mo", "ms", "mtext"})
IN_TOKENS = frozenset({"mglyph", "malignmark"})
HTML_ENCODINGS = frozenset({"text/html", "application/xhtml+xml"})
HEADINGS = {f"h{n}": n for n in range(1, 7)}
CONTAINERS = frozenset(
    {
        "html",
        "head",
        "body",
        "article",
        "main",
        "section",
        "div",
        "header",
        "footer",
        "aside",
        "address",
        "center",
        "details",
        "summary",
        "dl",
        "dt",
        "dd",
        "form",
        "fieldset",
        "hgroup",
        "picture",
        "p",
        "figcaption",
        "caption",
        "thead",
        "tbody",
        "tfoot",
        "tr",
        "td",
        "th",
    }
)  # a layout table's parts; fmt: skip
BLOCKS = CONTAINERS | HEADINGS.keys() | {"ul", "ol", "li", "pre", "blockquote", "hr", "figure", "img", "table"}
PARTS = frozenset(
    {
        "p",
        "ul",
        "ol",
        "li",
        "dl",
        "dt",
        "dd",
        "table",
        "caption",
        "thead",
        "tbody",
        "tfoot",
        "tr",
        "blockquote",
        "pre",
        "figure",
        "figcaption",
    }
)  # read whole, never the body; fmt: skip
CLOSED_BY = {
    "p": {"p"},
    "li": {"li"},
    "dt": {"dt", "dd"},
    "dd": {"dt", "dd"},
    "td": {"td", "th"},
    "th": {"td", "th"},
    "tr": {"tr", "td", "th"},
}  # parent kinds the element closes; fmt: skip
CELLS = frozenset({"td", "th"})
SECTIONS = frozenset({"thead", "tbody", "tfoot"})
LAYOUT_TEXT = 1_000  # a cell with more text than this lays out a page: it holds no datum
SPANS = (("colspan", 1_000), ("rowspan", 65_534))  # as HTML clamps them
TEX = "application/x-tex"
AD_TOKENS = frozenset({"ad", "ads", "advert", "adverts", "advertisement", "advertising", "adsbygoogle", "ad-slot",
                       "ad-banner", "ad-container", "ad-wrapper", "sponsor", "sponsored"})  # fmt: skip
PROMO = re.compile(
    r"关注(公众号|我们|账号)|扫码(关注|添加)|长按(识别|扫码)|二维码关注|点击(上方|下方)?(蓝字)?关注|欢迎关注"
)
MARKS = {"code": "code", "kbd": "code", "samp": "code", "tt": "code", "sup": "sup", "sub": "sub", "del": "del",
         "s": "del", "strike": "del"}  # fmt: skip
SPACE = re.compile(r"[ \t\n\f\r]+")  # ASCII whitespace, collapsed as HTML shows it (not U+00A0, not U+3000)
LAZY = ("data-src", "data-original", "data-lazy-src", "data-actualsrc", "src")  # an image's address, first found
LANGUAGE = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*")


def _collapsed(text: str) -> str:
    return SPACE.sub(" ", text).strip(" ")


def _url(base: str, value: Any, schemes: tuple[str, ...]) -> str | None:
    """`value` resolved against `base` if it is an address of one of `schemes`, not too long."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        found = urljoin(base, value.strip())
        scheme = urlsplit(found).scheme
    except ValueError:
        return None
    return found if scheme in schemes and len(found) <= URL_MAX else None


def _bounded(soup: BeautifulSoup) -> None:
    stack: list[tuple[Tag, int]] = [(soup, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > DOM_DEPTH:
            raise Invalid(LIMIT)
        stack.extend((child, depth + 1) for child in node.children if isinstance(child, Tag))


def _unnest(soup: BeautifulSoup) -> None:
    """Step 1 (see the module's docstring)."""
    for tag in soup.find_all(list(CLOSED_BY)):
        parent = tag.parent
        while isinstance(parent, Tag) and parent.name in CLOSED_BY[tag.name]:
            parent.insert_after(*[tag, *tag.next_siblings])
            parent = tag.parent


def _steps(soup: BeautifulSoup) -> dict[int, str]:
    """Each element's step below its parent: its name, with :nth-of-type(n) when the parent has several of it."""
    steps: dict[int, str] = {}
    for parent in [soup, *soup.find_all(True)]:
        children = [child for child in parent.children if isinstance(child, Tag)]
        total, seen = Counter(child.name for child in children), Counter[str]()
        for child in children:
            seen[child.name] += 1
            steps[id(child)] = child.name if total[child.name] == 1 else f"{child.name}:nth-of-type({seen[child.name]})"
    return steps


def _is_block(tag: Tag) -> bool:
    return tag.name in BLOCKS or (tag.name == "math" and str(tag.get("display", "")).strip().lower() == "block")


def _holds_block(tag: Tag) -> bool:
    """Whether a block of the page's (_is_block) is within `tag`, not looking into a formula: what an inline <math>
    holds (HTML in mtext, or in annotation-xml: an image, a table) is the formula's, which stays in its paragraph's
    marks (ADR-057; extract review R7-03), and a <math> holds none; a <math> that is a block is one."""
    stack = [tag]
    while stack:
        here = stack.pop()
        if here.name == "math":
            continue
        for child in here.find_all(True, recursive=False):
            if _is_block(child):
                return True
            stack.append(child)
    return False


def _tex(math: Tag) -> str | None:
    """The TeX a <math> carries (an annotation in application/x-tex), if any."""
    for note in math.find_all("annotation"):
        if str(note.get("encoding", "")).strip().lower() == TEX:
            return note.get_text().strip()
    return None


def _math_text(math: Tag) -> str:
    """A <math>'s text as shown: its strings, annotations left out."""
    shown = math.find_all(string=lambda s: not isinstance(s, PreformattedString))
    return _collapsed("".join(s for s in shown if s.find_parent(["annotation", "annotation-xml"]) is None))


def _pre_text(pre: Tag) -> str:
    """A <pre>'s text as written: its strings and line breaks, the newline right after <pre> left out as HTML does."""
    parts = []
    for node in pre.descendants:
        if isinstance(node, Tag) and node.name == "br":
            parts.append("\n")
        elif isinstance(node, NavigableString) and not isinstance(node, PreformattedString):
            parts.append(str(node))
    raw = "".join(parts)
    first = pre.contents[0] if pre.contents else None
    if isinstance(first, NavigableString) and not isinstance(first, PreformattedString) and first.startswith("\n"):
        raw = raw[1:]
    return raw


def _rows(table: Tag) -> tuple[list[list[Tag]], list[PageElement]]:
    """A table's rows, each its cells (cells outside a row make one, as a browser does), and what is in the table but
    in no cell (a browser shows it before the table)."""
    rows: list[list[Tag]] = []
    stray: list[PageElement] = []
    implied = False
    for section in table.children:
        if isinstance(section, Tag) and section.name in ("caption", "colgroup", "col"):
            continue
        is_section = isinstance(section, Tag) and section.name in SECTIONS
        for node in section.children if is_section and isinstance(section, Tag) else [section]:
            if isinstance(node, Tag) and node.name == "tr":
                rows.append([cell for cell in node.children if isinstance(cell, Tag) and cell.name in CELLS])
                stray.extend(n for n in node.children if not (isinstance(n, Tag) and n.name in CELLS))
                implied = False
            elif isinstance(node, Tag) and node.name in CELLS:
                if not implied:
                    rows.append([])
                    implied = True
                rows[-1].append(node)
            elif not (isinstance(node, NavigableString) and not node.strip()):
                stray.append(node)
                implied = False
    return [row for row in rows if row], stray


def _laid_out(table: Tag, rows: list[list[Tag]], by_content: bool = True) -> bool:
    """Whether a table lays out the page rather than holding data: it says so (role), it has one cell, or
    (`by_content`) a cell holds a table, a heading or more text than a datum."""
    if str(table.get("role", "")).strip().lower() in ("presentation", "none"):
        return True
    cells = [cell for row in rows for cell in row]
    return len(cells) == 1 or (
        by_content
        and any(
            cell.find("table") is not None
            or cell.find(list(HEADINGS)) is not None
            or len(_collapsed(cell.get_text())) > LAYOUT_TEXT
            for cell in cells
        )
    )


_classes = code_blocks.classes


def _tokens(tag: Tag) -> set[str]:
    return {name.lower() for name in [*_classes(tag), str(tag.get("id") or "")]}


def _why_dropped(tag: Tag) -> str | None:
    if tag.name in DROPPED:
        return f"tag:{tag.name}"
    if str(tag.get("aria-hidden", "")).strip().lower() == "true":
        return "hidden"
    if tag.has_attr("data-ad") and str(tag.get("data-ad")).strip().lower() not in ("false", "0"):
        return "advertising"
    if _tokens(tag) & AD_TOKENS:
        return "advertising"
    if tag.name == "img" and any(str(tag.get(side, "")).strip() in ("0", "1") for side in ("width", "height")):
        return "tracking_pixel"
    return None


def _math_elements(math: Tag) -> Iterator[tuple[Tag, bool]]:
    """Each element of a formula, the formula first, with whether it is MathML's as a browser parses it (extract review
    R5-03): one MathML names in MathML's, but in a token element (but mglyph, malignmark) or in annotation-xml whose
    encoding is HTML's, where a browser parses HTML; all in an element that is not MathML's are not either, but a
    <math> there, a formula again (R6-02)."""
    stack = [(math, math.name in MATH_ELEMENTS)]
    while stack:
        tag, mathml = stack.pop()
        html = tag.name == "annotation-xml" and SPACE.sub("", str(tag.get("encoding", ""))).lower() in HTML_ENCODINGS
        token = tag.name in TOKENS
        yield tag, mathml
        for child in tag.find_all(True, recursive=False):
            inside = mathml and child.name in MATH_ELEMENTS and not html and (not token or child.name in IN_TOKENS)
            stack.append((child, child.name == "math" or inside))


def _dropped_within(tag: Tag, top: Tag) -> bool:
    """Whether cleaning drops the tag, or an ancestor of it below `top` (extract review R4-02)."""
    node: Tag | None = tag
    while node is not None and node is not top:
        if _why_dropped(node) is not None:
            return True
        node = node.parent
    return False


def _score(tag: Tag) -> int:
    """Characters of text, less those of link text."""
    links = sum(len(_collapsed(a.get_text())) for a in tag.find_all("a"))
    return len(_collapsed(tag.get_text())) - links


def _root(soup: BeautifulSoup) -> Tag:
    """Step 3 (see the module's docstring)."""
    whole = soup.body or soup
    half = _score(whole) / 2
    mains = [found for found in (soup.find("main"), soup.find(attrs={"role": "main"})) if isinstance(found, Tag)]
    for candidates in (soup.find_all("article"), mains):
        if candidates:
            best = max(candidates, key=_score)
            if _score(best) >= half:
                return best
    scores: dict[int, tuple[float, Tag]] = {}
    for paragraph in soup.find_all(["p", "pre", "li"]):
        score = _score(paragraph)
        for parent, share in ((paragraph.parent, 1.0), (paragraph.parent.parent if paragraph.parent else None, 0.5)):
            if isinstance(parent, Tag) and not isinstance(parent, BeautifulSoup):
                scores[id(parent)] = (scores.get(id(parent), (0.0, parent))[0] + share * score, parent)
    best_scored = max(scores.values(), key=lambda pair: pair[0], default=None)
    if not best_scored or best_scored[0] <= 0:
        return whole
    root = best_scored[1]
    while _part(root) and isinstance(root.parent, Tag) and not isinstance(root.parent, BeautifulSoup):
        root = root.parent  # a list, a table of data or a paragraph is read whole, as a block of the body
    return whole if _part(root) else root


def _part(tag: Tag) -> bool:
    """Whether `tag` is part of a block read whole: never the body. A cell is, unless its table lays out the page."""
    if tag.name not in CELLS:
        return tag.name in PARTS
    table = tag.find_parent("table")
    return table is not None and not _laid_out(table, _rows(table)[0])


def _preorder(blocks: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    stack = list(reversed(blocks))
    while stack:
        block = stack.pop()
        yield block
        stack.extend(reversed(block["children"]))


class _Inline:
    """Text gathered for one block: whitespace collapsed as shown, marks at code-point offsets; in a table's cell (or a
    heading), a block in it starts a line, a <pre> keeps its text as written and an image is its alt."""

    def __init__(self, page: "_Cleaner") -> None:
        self.page = page
        self.parts: list[str] = []
        self.marks: list[dict[str, Any]] = []
        self.length = 0
        self.spaced = True  # nothing yet, or a space last: a space is not doubled
        self.written: list[tuple[int, int]] = []  # each <pre>'s text, kept as written (D11)

    def add(self, text: str, *, as_is: bool = False) -> None:
        if not as_is:
            text = SPACE.sub(" ", text)
            if self.spaced and text.startswith(" "):
                text = text[1:]
        if text:
            self.parts.append(text)
            self.length += len(text)
            self.spaced = text.endswith((" ", "\n"))

    def gather(self, node: PageElement) -> None:
        if isinstance(node, NavigableString):
            if not isinstance(node, PreformattedString):  # comments, CDATA, declarations: not shown
                self.add(str(node))
            return
        if not isinstance(node, Tag):
            return
        if node.name == "br":
            self.add("\n", as_is=True)
            return
        start = self.length
        if node.name == "math":
            tex = _tex(node)
            self.add(_math_text(node) if tex is None else tex)
            mark = {"type": "math", "start": start, "end": self.length, "notation": "text" if tex is None else "tex"}
            mathml = self.page.mathml(node)
            self.marks.append({**mark, "mathml": mathml} if mathml else mark)
            return
        if node.name == "pre":
            self.add(_pre_text(node), as_is=True)
            self.marks.append({"type": "code", "start": start, "end": self.length})
            self.written.append((start, self.length))
            return
        if node.name == "img":  # in a cell or a heading: its text equivalent (a ✓ in a comparison table)
            self.add(_collapsed(str(node.get("alt") or "")))
            return
        lined = _is_block(node)
        if lined:
            self.line()
        for child in node.children:
            self.gather(child)
        if lined:
            self.line()
        if node.name == "a":
            href = _url(self.page.base, node.get("href"), ("http", "https", "mailto"))
            if href:
                self.marks.append({"type": "link", "start": start, "end": self.length, "href": href})
        elif node.name in MARKS:
            self.marks.append({"type": MARKS[node.name], "start": start, "end": self.length})

    def line(self) -> None:
        if self.parts and not self.parts[-1].endswith("\n"):
            self.add("\n", as_is=True)

    def done(self) -> tuple[str, list[dict[str, Any]]]:
        """The text, leading and trailing spaces and line breaks left out, and its marks, each without the spaces at
        its ends, outer before inner. A <pre>'s text is kept as written, its indents too (D11: a cell's code that starts
        with an indent keeps it, closing check C-02): no mark is trimmed of the spaces in it, so its code mark keeps
        them, and a mark around it still holds it (re-check RC-01: marks nest, none cross); inline code is trimmed as
        any mark is. Of marks over the same text the code is innermost: a code mark holds no other where it is shown
        (the reader, the Markdown export), so a link around it is kept."""
        whole = "".join(self.parts)
        lead = min([len(whole) - len(whole.lstrip(" \n")), *(start for start, _ in self.written)])
        text = whole[lead : max([len(whole.rstrip(" \n")), *(end for _, end in self.written)])]
        written = [(start - lead, end - lead) for start, end in self.written]

        def bare(at: int) -> bool:  # a space or a line break outside every <pre>'s text
            return text[at] in " \n" and not any(start <= at < end for start, end in written)

        marks = []
        for mark in self.marks:
            start, end = max(mark["start"] - lead, 0), min(mark["end"] - lead, len(text))
            while start < end and bare(start):
                start += 1
            while end > start and bare(end - 1):
                end -= 1
            if end > start:
                marks.append({**mark, "start": start, "end": end})
        return text, sorted(marks, key=lambda m: (m["start"], -m["end"], m["type"] == "code", m["type"]))


class _Cleaner:
    def __init__(self, soup: BeautifulSoup, base: str, by_content: bool = True) -> None:
        self.soup, self.base, self.by_content = soup, base, by_content
        self.steps = _steps(soup)
        self.count = 0
        self.removed: list[dict[str, Any]] = []
        self.more = 0
        self.tables_in_cells = 0  # tables of data with a table in a cell, read as that cell's text (not by_content)
        self.skip: set[int] = set()
        self.made: set[int] = set()  # <math> made from a TeX script: no MathML of the page's
        self.kept: list[PageElement] = []  # what they replaced or code first took out, kept so that no id is reused
        self.codes: dict[int, tuple[str, str | None, Tag]] = {}  # by step 0's <pre>: its code, language, origin

    def inline(self) -> _Inline:
        return _Inline(self)

    def mathml(self, math: Tag) -> str | None:
        """The page's own MathML for `math`, each of MathML's elements with the attributes MathML shows it with only
        (MATH_KEPT), any other element in it (HTML, _math_elements) with none: nothing it could run or reach (R4-01,
        R5-03); past a block's text bound the page is refused."""
        if id(math) in self.made:
            return None
        kept = copy.copy(math)  # a copy: the page's own is read on
        for tag, mathml in _math_elements(kept):
            allowed = MATH_KEPT if mathml else frozenset()
            for name in [name for name in tag.attrs if name.lower() not in allowed]:
                del tag[name]
        markup = str(kept)
        if len(markup) > TEXT_MAX:
            raise Invalid(LIMIT)
        return markup

    def formulas(self) -> None:
        """Math written as a `math/tex` script, or as KaTeX's display math, as <math> elements in their place."""
        for script in self.soup.find_all("script"):
            kind = SPACE.sub("", str(script.get("type", ""))).lower()
            if not kind.startswith("math/tex"):
                continue
            math = self.soup.new_tag("math", attrs={"display": "block"} if "mode=display" in kind else {})
            note = self.soup.new_tag("annotation", attrs={"encoding": TEX})
            note.string = script.get_text()
            math.append(note)
            self.replace(script, math)
            self.made.add(id(math))
        for wrapper in self.soup.find_all(class_="katex-display"):
            if wrapper.decomposed or _why_dropped(wrapper) is not None:  # a control so named is dropped (R3 follow-up)
                continue
            # the first formula in it that cleaning keeps: none in a control (a button) in it (R4-02)
            shown = next((math for math in wrapper.find_all("math") if not _dropped_within(math, wrapper)), None)
            if isinstance(shown, Tag):
                shown["display"] = "block"
                self.replace(wrapper, shown.extract())

    def code_first(self) -> None:
        """Step 0 (see the module's docstring)."""
        for container in code_blocks.containers(self.soup):  # one taken out with another before it changes nothing
            numbers = code_blocks.column(container)
            if numbers is not None:
                self.cut(numbers)
                continue
            language = code_blocks.language(container)
            for tag in [*code_blocks.decorations(container), *code_blocks.columns(container)]:
                self.cut(tag)
            text = code_blocks.text(container)
            for child in [] if container.name == "pre" else list(container.contents):
                self.cut(child)  # a cell keeps its place in its table; the code is in it
            if not text:
                if container.name == "pre":
                    self.cut(container)
                continue
            made = self.soup.new_tag("pre")
            made.string = text
            if container.name == "pre":
                self.replace(container, made)
            else:
                container.append(made)
            self.codes[id(made)] = (text, language, made if container.name == "pre" else container)

    def cut(self, node: PageElement) -> None:
        self.kept.append(node.extract())

    def replace(self, old: Tag, new: Tag) -> None:
        old.replace_with(new)
        self.steps[id(new)] = self.steps[id(old)]  # where the page had it
        self.kept.append(old)

    def locator(self, tag: Tag) -> str:
        """Where `tag` was in the page: its path from the top, as a CSS selector; its last 2048 characters."""
        path: list[str] = []
        node: PageElement | None = tag
        while isinstance(node, Tag) and node is not self.soup:
            path.append(self.steps[id(node)])
            node = node.parent
        return " > ".join(reversed(path))[-2048:]

    def drop(self) -> None:
        """Step 2 (see the module's docstring)."""
        for tag in self.soup.find_all(True):
            if tag.decomposed:
                continue
            why = _why_dropped(tag)
            if why is None:
                continue
            if tag.name not in SILENT or not why.startswith("tag:"):
                if len(self.removed) < REPORT_MAX:
                    chars = len(_collapsed(tag.get_text()))
                    self.removed.append({"rule": why, "locator": self.locator(tag), "chars": chars})
                else:
                    self.more += 1
            tag.decompose()

    def block(self, kind: str, tag: Tag, text: str = "", attrs: dict[str, Any] | None = None,
              children: list[dict[str, Any]] | None = None) -> dict[str, Any]:  # fmt: skip
        self.count += 1
        children = children or []
        if self.count > MAX_BLOCKS or len(text) > TEXT_MAX or len(children) > CHILDREN_MAX:
            raise Invalid(LIMIT)
        return {"type": kind, "text": text, "attrs": attrs or {}, "children": children,
                "origin": {"locator": self.locator(tag)}}  # fmt: skip

    def paragraph(self, inline: _Inline, where: Tag) -> list[dict[str, Any]]:
        text, marks = inline.done()
        if not text.strip():
            return []
        attrs: dict[str, Any] = {"marks": marks} if marks else {}
        if len(text) <= PROMO_MAX and PROMO.search(text):
            attrs["folded"] = True
        return [self.block("paragraph", where, text, attrs)]

    def blocks_of(self, nodes: Iterable[PageElement], where: Tag, own: _Inline | None = None) -> list[dict[str, Any]]:
        """`nodes` as blocks; inline content before the first block goes to `own` when one is given (a container's
        own text), else to a paragraph."""
        out: list[dict[str, Any]] = []
        run = own if own is not None else self.inline()
        for node in list(nodes):
            if isinstance(node, Tag) and id(node) in self.skip:
                continue
            if isinstance(node, Tag) and (_is_block(node) or _holds_block(node)):
                if run is not own:
                    out.extend(self.paragraph(run, where))
                run = self.inline()
                out.extend(self.of(node))
            else:
                run.gather(node)
        if run is not own:
            out.extend(self.paragraph(run, where))
        return out

    def of(self, tag: Tag) -> list[dict[str, Any]]:
        if tag.name in HEADINGS:
            inline = self.inline()
            inline.gather(tag)
            text, marks = inline.done()
            attrs = {"level": HEADINGS[tag.name], **({"marks": marks} if marks else {})}
            return [self.block("heading", tag, text, attrs)] if text.strip() else []
        if tag.name in ("ul", "ol"):
            return self.list_of(tag)
        if tag.name == "li":
            return [self.item(tag)]
        if tag.name == "pre":
            return [self.code(tag)]
        if tag.name == "table":
            return self.table_of(tag)
        if tag.name == "math":
            return self.formula(tag)
        if tag.name == "blockquote":
            own = self.inline()
            children = self.blocks_of(tag.children, tag, own)
            text, marks = own.done()
            if not text.strip() and not children:
                return []
            return [self.block("quote", tag, text, {"marks": marks} if marks else {}, children)]
        if tag.name == "hr":
            return [self.block("divider", tag)]
        if tag.name == "figure":
            return self.figure(tag)
        if tag.name == "img":
            return [self.image(tag)]
        return self.blocks_of(tag.children, tag)  # a container, or an inline element that holds a block

    def item(self, li: Tag) -> dict[str, Any]:
        own = self.inline()
        children = self.blocks_of(li.children, li, own)
        text, marks = own.done()
        return self.block("list_item", li, text, {"marks": marks} if marks else {}, children)

    def list_of(self, tag: Tag) -> list[dict[str, Any]]:
        """A list; what is in it but not in an item belongs to the item before it (a list nested straight in a list,
        as pages write it), or to an item of its own when it comes first."""
        items: list[dict[str, Any]] = []
        loose: list[PageElement] = []
        for child in [*tag.children, None]:
            if child is None or (isinstance(child, Tag) and child.name == "li"):
                found = self.blocks_of(loose, tag)
                loose = []
                if found and items:
                    items[-1]["children"].extend(found)
                    if len(items[-1]["children"]) > CHILDREN_MAX:
                        raise Invalid(LIMIT)
                elif found:
                    items.append(self.block("list_item", tag, "", {}, found))
                if child is not None:
                    items.append(self.item(child))
            else:
                loose.append(child)
        if not items:
            return []
        attrs: dict[str, Any] = {"ordered": tag.name == "ol"}
        start = str(tag.get("start", "")).strip()
        if tag.name == "ol" and re.fullmatch(r"-?[0-9]{1,9}", start):
            attrs["start"] = int(start)
        return [self.block("list", tag, "", attrs, items)]

    def code(self, pre: Tag) -> dict[str, Any]:
        """Step 0's code, as it made it (every <pre> left is one of step 0's): its text, raw_code the same, and its
        language when the page gave one; where the page had the container."""
        text, language, origin = self.codes[id(pre)]
        return self.block("code", origin, text, {"raw_code": text, **({"language": language} if language else {})})

    def figure(self, figure: Tag) -> list[dict[str, Any]]:
        """A figure's content; its caption, when it shows an image, is that first image's."""
        if figure.find("img") is None:
            return self.blocks_of(figure.children, figure)
        captions = figure.find_all("figcaption")
        self.skip.update(id(caption) for caption in captions)
        out = self.blocks_of(figure.children, figure)
        caption = _collapsed(" ".join(caption.get_text() for caption in captions))
        if caption:
            first = next((block for block in _preorder(out) if block["type"] == "image"), None)
            if first is not None:
                first["attrs"]["caption"] = caption
            else:
                inline = self.inline()
                inline.add(caption)
                out.extend(self.paragraph(inline, captions[0]))
        return out

    def table_of(self, table: Tag) -> list[dict[str, Any]]:
        """A table of data as one block: its cells row by row (`cells`), its caption; its text the cells' text, a tab
        between cells and a line between rows. What is in it but in no cell comes first, as a browser shows it. A table
        that lays out the page (_laid_out) is read as containers."""
        rows, stray = _rows(table)
        if _laid_out(table, rows, self.by_content):
            return self.blocks_of(table.children, table)
        before = self.blocks_of(stray, table)
        if not rows:
            return before
        if any(cell.find("table") is not None for row in rows for cell in row):
            self.tables_in_cells += 1  # a Word file's (R8-02): the table in the cell is its text, a line for each cell
        cells = [[self.cell(cell) for cell in row] for row in rows]
        attrs: dict[str, Any] = {"cells": cells}
        caption = next((c for c in table.children if isinstance(c, Tag) and c.name == "caption"), None)
        if caption is not None and _collapsed(caption.get_text()):
            attrs["caption"] = _collapsed(caption.get_text())
        text = "\n".join("\t".join(cell["text"] for cell in row) for row in cells)
        return [*before, self.block("table", table, text, attrs)]

    def cell(self, cell: Tag) -> dict[str, Any]:
        inline = self.inline()
        inline.gather(cell)
        text, marks = inline.done()
        entry: dict[str, Any] = {"text": text, "header": cell.name == "th"}
        for name, most in SPANS:
            value = str(cell.get(name, "")).strip()
            if re.fullmatch(r"[0-9]+", value) and int(value) > 1:
                entry[name] = min(int(value), most)
        if marks:
            entry["marks"] = marks
        return entry

    def formula(self, math: Tag) -> list[dict[str, Any]]:
        """A math block: its TeX when the page gives it (`notation` tex), else its text as shown (`notation` text);
        the page's MathML in `mathml`."""
        tex = _tex(math)
        text = _math_text(math) if tex is None else tex
        if not text:
            return []
        attrs: dict[str, Any] = {"notation": "text" if tex is None else "tex"}
        mathml = self.mathml(math)
        if mathml:
            attrs["mathml"] = mathml
        return [self.block("math", math, text, attrs)]

    def image(self, img: Tag) -> dict[str, Any]:
        attrs: dict[str, Any] = {
            "image_state": "missing",
            "artifact_id": None,
            "alt": _collapsed(str(img.get("alt") or "")),
        }
        source = next(filter(None, (_url(self.base, img.get(name), ("http", "https")) for name in LAZY)), None)
        if source is None:
            first = str(img.get("srcset") or img.get("data-srcset") or "").split(",")[0].split()
            source = _url(self.base, first[0], ("http", "https")) if first else None
        if source:
            attrs["src"] = source
        return self.block("image", img, "", attrs)


def _number(blocks: list[dict[str, Any]]) -> None:
    """Ids in document order (b_1, b_2, …), and each block's hash; blocks nested past the AST's depth are refused
    (canonical.walk), before any of it is written out."""
    for n, found in enumerate(walk(blocks), start=1):
        block = cast(dict[str, Any], found)
        block["id"] = f"b_{n}"
        block["content_hash"] = block_hash(block)


def _meta(soup: BeautifulSoup, key: str, value: str) -> str:
    found = soup.find("meta", attrs={key: value})
    return str(found.get("content") or "").strip() if isinstance(found, Tag) else ""


def _description(soup: BeautifulSoup) -> str | None:
    """The page's own description (ADR-081 point 1): <meta name="description">, else og:description, its whitespace
    collapsed; at most DESCRIPTION_MAX characters, a longer one cut to one less and ended with an ellipsis; none when
    both are missing or empty."""
    for key, value in (("name", "description"), ("property", "og:description")):
        found = _collapsed(_meta(soup, key, value))
        if found:
            return found if len(found) <= DESCRIPTION_MAX else found[: DESCRIPTION_MAX - 1] + "…"
    return None


def _published(value: str) -> str | None:
    if not DATE_TIME.fullmatch(value):
        return None
    try:
        datetime.fromisoformat(value.upper().replace("Z", "+00:00"))
    except ValueError:
        return None
    return value


def extract(html: str, url: str, by_content: bool = True) -> dict[str, Any]:
    """The page at `url` as blocks, with its title, language, author, publication time, own description (ADR-081) and
    what cleaning removed and folded (see the module's docstring). Not `by_content`: what a cell holds, a heading or
    more text than a datum, does not make its table one that lays out the page (a Word file's tables, ADR-083 point 3,
    R3-03 and R4-01: they lay out no page; a heading in a cell is that cell's text; the file's body is one <article>,
    so step 3 takes it and reads no table cell as part of a block)."""
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 4 * DOM_DEPTH + 1000))  # a block per element, nested
    # U+0000 left out: a browser ignores it in a page's body, and a version's jsonb cannot hold it (ADR-058 point 4)
    soup = BeautifulSoup(html.replace("\x00", ""), "html.parser")
    _bounded(soup)
    title_tag = next((t for t in soup.find_all("title") if t.find_parent("svg") is None), None)
    html_tag = soup.find("html")
    language = str(html_tag.get("lang") or "").strip() if isinstance(html_tag, Tag) else ""
    base_tag = soup.find("base", href=True)
    # a page with no address (an uploaded file's, a Markdown text's) takes none from its <base> either (ADR-083)
    base = (_url(url, base_tag.get("href"), ("http", "https")) if url and isinstance(base_tag, Tag) else None) or url
    author = _meta(soup, "name", "author")
    published = _published(_meta(soup, "property", "article:published_time"))
    description = _description(soup)
    title = _collapsed(title_tag.get_text()) if title_tag else ""
    _unnest(soup)
    cleaner = _Cleaner(soup, base, by_content)
    cleaner.code_first()
    cleaner.formulas()
    cleaner.drop()
    root = _root(soup)
    blocks = cleaner.blocks_of(root.children, root)
    _number(blocks)
    if not title:
        title = next((b["text"] for b in _preorder(blocks) if b["type"] == "heading"), "") or url
    return {
        "title": title[:TITLE_MAX],
        "language": language if len(language) <= 32 and LANGUAGE.fullmatch(language) else "",
        "author": author[:AUTHOR_MAX] or None,
        "published_at": published,
        "description": description,
        "blocks": blocks,
        "report": {
            "removed": cleaner.removed,
            "removed_more": cleaner.more,
            "folded": [b["id"] for b in _preorder(blocks) if b["attrs"].get("folded")],
        },
        **({} if by_content else {"tables_in_cells": cleaner.tables_in_cells}),
    }
