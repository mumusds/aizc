"""A page cleaned into blocks (T007 slices 3 and 4, ADR-056 and ADR-057; docs/10 sections 2, 3 and 8).

Deterministic, no model; run in the parsing child (child.py). In order:

0. Code first (docs/36 section 2, ADR-068; code.py), once step 1 has built the tree as a browser does, before the page
   is cleaned or its body read (the page's title, language, base, author and date are read before, and where each
   element is, for its locator: none of it code): each code container (a <pre>, a cell classed `code` with no <pre> of
   the page's; none in a formula, none in what no page shows) is told, on the page as written, from the line-number
   column it is in or those beside it (only code that is read takes those, none across what step 2 drops), then read:
   its language, its lines, the decoration in it and those columns taken out. It gives way to a <pre> of its code
   alone, with the page's attributes (one hidden or marked as advertising is dropped in step 2), which no later step
   reads into; one with no code to an empty <pre>, no block, that parts the text around it as the page's did (a cell
   with no code is left empty); a <pre> of line numbers in a highlighter's gutter goes. A <pre> put in a cell classed
   `code` is none of the page's paragraphs (step 3), but one in the place of the page's own <pre> in a table of data,
   which is one as the page's was (T046 review round 6 F01; round 7 F03: one made for a cell of text took the body);
   the paragraphs of a cell of code (a <p>, an <li>) weigh in a table of data what they did on the page (round 8 F01,
   closing check C-F02). Each <pre> step 0 makes weighs for the body what the page's container did, of what step 0
   reads of it as code (closing check C-F03): no link's text, a formula in a cell once as step 3 reads it (C-F04).
1. The tree as a browser builds it where html.parser does not: an element a browser closes when the next of its kind
   starts (`<p>a<p>b`, `<li>a<li>b`, a <dt> or <dd> in another, a cell in a cell, a row in a row or a cell; a group of
   rows, a caption or columns in a group, a row or a cell) is moved out of the one it was parsed into, with what follows
   it; so is what is not a column (<col>) in a column group, and what follows it. A tree, so repaired, nested deeper
   than DOM_DEPTH is refused (AST_LIMIT_EXCEEDED).
2. What is dropped: scripts, styles, frames, embedded objects, media, form controls, navigation, dialogs, elements
   marked aria-hidden, tracking pixels (an image 0 or 1 pixel wide or high), and advertising the page marks as such
   (`data-ad`, a class or id that is an advertising token). Each drop is recorded (rule, where, characters of text; no
   text), except tags that hold none of the page's content (SILENT). Content hidden by a style or the `hidden`
   attribute is kept: a page fetched without running its scripts holds its body that way (a WeChat article's, the rest
   of a "read more"). A form, a header, a footer or an aside is content when it is in the body. In a <pre> (step 0's:
   its code alone) nothing is dropped but what holds none of the page's content (SILENT): code is kept as step 0 made
   it (D11). Math a page writes as a `math/tex` script is a <math> element in its place, not dropped (unless it is
   hidden or an advert, or in code); then KaTeX's display math is the <math> in it (none in code). A formula is read
   whole: what is in it is no block, no part of the body, no text but what it shows.
3. The body: the page's <article> with the most text (text outside links only: an <a> with an href; all of the text of
   one in a link; no whitespace of any kind counts) if it holds at least half of the page's, else each <main> or
   role=main the same way, else the element whose paragraphs hold the most text, else (and with no text outside links in
   the page) the whole page; read from outside the outermost list, table, paragraph, quote, code, formula or heading it
   is in,
   and from the nearest block, container or custom element around an inline element (unless the page names it its main).
4. Its content as blocks, in document order: headings, paragraphs, lists and their items, code (step 0's, with its
   language when the page gave one), tables (each cell's text, whether a header, its spans; a table that lays out the
   page, not data, is read as containers), math (its TeX when the page gives it, else its text, and the page's MathML),
   images (where the page says to load them from, with alt and caption; not fetched here), quotes, dividers. A
   container's text is its own; what follows a nested block in it is a paragraph. A heading's text is headings of its
   level around what in it is a block but no container (an image, code…); a figure's own caption that is text alone (no
   block, no mark) is its first own image's, else it is read where it is. An inline element with a mark that holds a
   block is read as a container, its mark on the text of each block in it (a code block's too, as written); one with
   none parts no text, nor does one in a list: an item in it is the list's own (a mark on it, if it has one). A custom
   element (a hyphen in its name) is a container, outside a heading. Whitespace is collapsed as a browser shows it (none
   before or after a <br>, a line break), a CDATA section is text in XHTML only, and links, code, superscripts,
   subscripts, deletions and inline math are marks on the text (code-point offsets, the outer first). A short paragraph
   that asks the reader to follow or scan (PROMO) is kept, folded. Ids are b_1, b_2, … in document order; each block's
   hash is canonical.block_hash. Past the AST's bounds (a block's text, its children, its depth, the blocks in all) the
   page is refused, AST_LIMIT_EXCEEDED, never cut short; so is a page whose answer is past what the worker reads
   (child.SKELETON_MAX outside its strings) or the child may write (child.OUTPUT_MAX): counted from below as its blocks
   are made (a link's address resolved and counted only then, one by one, each address written once resolved once; a
   mark around many blocks is on each), refused once past, and checked whole by the child's entry.
"""

import ipaddress
import json
import re
import sys
from array import array
from bisect import bisect_left
from collections import Counter
from collections.abc import Callable, Container, Iterable, Iterator, Mapping, Sequence
from itertools import accumulate, takewhile
from typing import Any, cast
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from bs4.element import CData, NavigableString, PageElement, PreformattedString, Tag

from app.api.schemas import moment_bound
from app.content import code as code_blocks
from app.content.canonical import LIMIT, MAX_BLOCKS, Invalid, block_hash, walk
from app.content.child import OUTPUT_MAX, SKELETON_MAX, outside
from app.links import FORBIDDEN_HOST, REFERENCE, resolve

DOM_DEPTH = 1024  # elements nested in the page
CHILDREN_MAX = 10_000  # a block's children (contracts/content.schema.json)
TEXT_MAX = 200_000  # a block's text
REPORT_MAX = 1_000  # drops recorded one by one; past it, counted
TITLE_MAX = 500
AUTHOR_MAX = 200
URL_MAX = 4_096  # a link's or an image's address; a longer one is not kept
PROMO_MAX = 120  # a paragraph longer than this is no such call, whatever it says

DROPPED = frozenset({"script", "style", "noscript", "template", "title", "link", "meta", "iframe", "frame", "frameset",
                     "object", "embed", "applet", "video", "audio", "canvas", "svg", "input", "button", "select",
                     "textarea", "nav", "dialog"})  # fmt: skip
SILENT = code_blocks.SILENT  # none of the page's content
HEADINGS = {f"h{n}": n for n in range(1, 7)}
# A table's parts are containers when the table lays out the page (_laid_out); a table of data is a block of its own.
CONTAINERS = frozenset({"html", "head", "body", "article", "main", "section", "div", "header", "footer", "aside",
                        "address", "center", "details", "summary", "dl", "dt", "dd", "form", "fieldset", "hgroup",
                        "picture", "p", "figcaption",
                        "caption", "thead", "tbody", "tfoot", "tr", "td", "th"})  # fmt: skip
BLOCKS = CONTAINERS | HEADINGS.keys() | {"ul", "ol", "li", "pre", "blockquote", "hr", "figure", "img", "table"}
# Blocks that are no container: one in a heading or a figure's caption is a block of its own, not their text.
OWN_BLOCKS = frozenset({"ul", "ol", "li", "pre", "blockquote", "hr", "figure", "img", "table"})
# Read whole, never the body; a table only when it holds data (_part): its rows and cells are in it.
PARTS = frozenset({"p", "ul", "ol", "li", "dl", "dt", "dd", "blockquote", "pre", "figure", "figcaption", "math"})
# The parent kinds an element closes (as a browser does).
CLOSED_BY = {"p": {"p"}, "li": {"li"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"}, "td": {"td", "th"}, "th": {"td", "th"},
             "tr": {"tr", "td", "th"}}  # fmt: skip
CELLS = frozenset({"td", "th"})
SECTIONS = frozenset({"thead", "tbody", "tfoot"})
ASIDE = ("caption", "colgroup", "col")  # in a table, none of its rows: its caption, its columns (nothing in them shown)
# A group of rows, a caption, columns: each closes a group, a row, a cell.
CLOSED_BY.update({key: {*SECTIONS, "tr", "td", "th"} for key in (*SECTIONS, *ASIDE)})
# A table's parts: one dropped keeps its place, empty (its spans kept), as rows, groups and columns are laid out.
PLACES = frozenset({"tr", *CELLS, *SECTIONS, *ASIDE})
# Read whole, what is in them none of the page's blocks, tables or headings: a formula (its MathML), code (as written).
UNSEARCHED = ("math", "pre")
LAYOUT_TEXT = 1_000  # a cell with more text than this lays out a page: it holds no datum
SPANS = {"colspan": 1_000, "rowspan": 65_534}  # as HTML clamps them
TEX = "application/x-tex"
AD_TOKENS = frozenset({"ad", "ads", "advert", "adverts", "advertisement", "advertising", "adsbygoogle", "ad-slot",
                       "ad-banner", "ad-container", "ad-wrapper", "sponsor", "sponsored"})  # fmt: skip
PROMO = re.compile(
    r"关注(公众号|我们|账号)|扫码(关注|添加)|长按(识别|扫码)|二维码关注|点击(上方|下方)?(蓝字)?关注|欢迎关注"
)
MARKS = {"code": "code", "kbd": "code", "samp": "code", "tt": "code", "sup": "sup", "sub": "sub", "del": "del",
         "s": "del", "strike": "del"}  # fmt: skip
SPACE = re.compile(r"[ \t\n\f\r]+")  # ASCII whitespace, collapsed as HTML shows it (not U+00A0, not U+3000)
ANY_SPACE = re.compile(r"\s+")  # whitespace of any kind (str.isspace, as str.strip takes it): U+00A0, U+3000 too
NOT_SPACE = re.compile(r"\S")
LAZY = ("data-src", "data-original", "data-lazy-src", "data-actualsrc", "src")  # an image's address, first found
# srcset's first candidate (HTML's parse a srcset attribute): past whitespace and commas, up to whitespace
SRCSET_FIRST = re.compile(r"[\t\n\f\r ,]*([^\t\n\f\r ]+)")
START = re.compile(r"(-?)0*([0-9]{1,10})")  # a list's start: an integer, leading zeros or not
NEWLINES = ("\r\n", "\n", "\r")  # a newline as written; HTML reads each as one
LINK_SCHEMES = ("http", "https", "mailto")
NOT_THE_PAGE = ["template", "noscript", "svg", "math"]  # a <base> in one is none of the page's
TABS = re.compile(r"[\t\n\r]")  # in an address, none of it (WHATWG URL: a browser removes them)
AROUND = "".join(map(chr, range(0x21)))  # C0 controls and the space: stripped from an address's ends (WHATWG URL)
LANGUAGE = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*")
# The least each block and each mark puts in the answer outside its strings (child.outside): their keys, as the child
# writes them (json.dumps)
BLOCK_SKELETON = cast(int, outside(json.dumps({"id": "", "type": "", "text": "", "attrs": {}, "children": [],
                                               "origin": {"locator": ""}, "content_hash": ""})))  # fmt: skip
MARK_SKELETON = cast(int, outside(json.dumps({"type": "", "start": 0, "end": 0})))
CELL_SKELETON = cast(int, outside(json.dumps({"text": "", "header": False})))


def _collapsed(text: str) -> str:
    return SPACE.sub(" ", text).strip(" ")


def _written(value: str) -> int:
    """How long `value` is written in the answer, without its quotes: as the child writes it (json.dumps, ASCII: a
    non-BMP character is 12 bytes)."""
    return len(json.dumps(value)) - 2


def _authority(address: str) -> str | None:
    return cast(re.Match[str], REFERENCE.match(address)).group(2)  # every string matches: each part may be absent


def _names_authority(reference: str) -> bool:
    """Whether `reference` gives the authority it resolves to (one with a scheme is taken as it is, // names one)
    rather than taking the base's."""
    found = cast(re.Match[str], REFERENCE.match(reference))
    return found.group(1) is not None or found.group(2) is not None


def _url(base: str, value: Any, schemes: tuple[str, ...]) -> str | None:
    """`value` read as a browser reads an address (its tabs and newlines removed, the C0 controls and spaces at its
    ends stripped: WHATWG URL) and resolved against `base` as RFC 3986 says (links.resolve: one with a scheme is taken
    as it is, empty path segments kept), if it is an address of one of `schemes`, not too long; an http or https one
    with a host (an IPv6 address in brackets, or a name with no space of any kind, control character, % or other
    character no host holds) and a port that is one. Its authority is the one
    it names, or the base's: none that its path alone makes (https:/.//x)."""
    if not isinstance(value, str):
        return None
    written = TABS.sub("", value).strip(AROUND)
    if not written:
        return None
    try:
        found = resolve(base, written)
        parts = urlsplit(found)
        _ = parts.port  # a port that is none (not digits, past 65535) raises
    except ValueError:
        return None
    if _authority(found) != _authority(written if _names_authority(written) else base):
        return None  # a host its path alone makes: https:/.//x, its dot segments removed, would read as one
    if parts.scheme not in schemes or len(found) > URL_MAX:
        return None
    host = parts.hostname
    if parts.scheme in ("http", "https") and (not host or not _a_host(host, parts.netloc)):
        return None
    return found


def _a_host(host: str, netloc: str) -> bool:
    """In brackets, an IPv6 address with no zone (as links.reached_host takes it: an IPvFuture, fe80::1%25eth0 is
    none); else a name with none of the characters no host holds: WHATWG's forbidden host code points
    (links.FORBIDDEN_HOST: a space, |, ^, \\, < and the rest), a control character, %, or any other space (U+00A0,
    U+3000…)."""
    if netloc.rpartition("@")[2].startswith("["):
        try:
            return ipaddress.IPv6Address(host).scope_id is None
        except ValueError:
            return False
    return host.isprintable() and not any(c in FORBIDDEN_HOST for c in host)


def _bounded(soup: BeautifulSoup) -> None:
    stack: list[tuple[Tag, int]] = [(soup, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > DOM_DEPTH:
            raise Invalid(LIMIT)
        stack.extend((child, depth + 1) for child in node.children if isinstance(child, Tag))


def _pre_newlines(soup: BeautifulSoup) -> None:
    """The newline right after a <pre>'s start tag (LF, CRLF or CR) is not its text, as HTML parses it; only that one,
    before anything in the <pre> is moved or dropped."""
    for pre in soup.find_all("pre"):
        first = pre.contents[0] if pre.contents else None
        if not isinstance(first, NavigableString) or isinstance(first, PreformattedString):
            continue
        newline = next((n for n in NEWLINES if first.startswith(n)), None)
        if newline is not None:
            rest = str(first)[len(newline) :]
            if rest:
                first.replace_with(NavigableString(rest))
            else:
                first.extract()


def _unnest(soup: BeautifulSoup) -> None:
    """Step 1 (see the module's docstring)."""
    for group in soup.find_all("colgroup"):  # it holds columns alone: what is not one ends it
        rest = next((child for child in group.children if not (isinstance(child, Tag) and child.name == "col")), None)
        if rest is not None:
            group.insert_after(*[rest, *rest.next_siblings])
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
            name = _identifier(child.name)
            steps[id(child)] = name if total[child.name] == 1 else f"{name}:nth-of-type({seen[child.name]})"
    return steps


def _identifier(name: str) -> str:
    """A tag name as CSS reads it as an identifier (CSSOM, serialize an identifier): html.parser's may hold characters
    CSS reads otherwise (`my-card.v1`: `.` a class; `x:y`: `:` a pseudo-class). Its names begin with an ASCII letter
    and hold no NUL, so CSSOM's rules for a leading digit or hyphen and for NUL never apply."""
    out = []
    for char in name:
        if ord(char) <= 0x1F or ord(char) == 0x7F:
            out.append(f"\\{ord(char):x} ")  # a control character: its code point
        elif ord(char) >= 0x80 or char in "-_" or (char.isascii() and char.isalnum()):
            out.append(char)
        else:
            out.append(f"\\{char}")
    return "".join(out)


def _is_block(tag: Tag, kinds: frozenset[str] = BLOCKS) -> bool:
    """Whether `tag` is a block of `kinds`, or display math (a <math> shown as a block is one, as an image is)."""
    return tag.name in kinds or (tag.name == "math" and str(tag.get("display", "")).strip().lower() == "block")


def _holds(tag: Tag, wanted: Callable[[Tag], bool]) -> bool:
    """Whether an element in `tag` is `wanted`, what is in math or code not searched (UNSEARCHED): a formula is read
    whole (an HTML element in an annotation is its MathML, none of the page's blocks), code is text as written."""
    stack = [] if tag.name in UNSEARCHED else list(tag.contents)
    while stack:
        node = stack.pop()
        if isinstance(node, Tag):
            if wanted(node):
                return True
            if node.name not in UNSEARCHED:
                stack.extend(node.contents)
    return False


def _formula(math: Tag, *, cleaned: bool = False, in_pre: bool = False) -> tuple[str, str]:
    """A formula's text and its notation, in one walk of it: its own TeX (`tex`: its first annotation in
    application/x-tex that is not blank; not one in a formula in it, nor in an annotation), else its text as shown
    (`text`: its strings, annotations left out, whitespace collapsed). `cleaned`: as step 2 leaves it, nothing in what
    it drops (a formula not cleaned yet, read for the body: T046 fix unit round 1 F03, a hidden element's text or a
    hidden TeX in a cell of code counted, and the cell outweighed the page's paragraphs), in its TeX too (round 2 F01:
    a hidden element's text or a script in the annotation counted); in a <pre>, as step 2 keeps all there but what
    holds none of a page's content (_drops; `in_pre`: whether the formula is in one; round 3 F03: a hidden element's
    text in a <pre> in the TeX did not count, and the cell of code weighed less than its plain cell)."""
    shown: list[str] = []
    stack: list[tuple[PageElement, bool, bool]] = [(child, True, in_pre) for child in reversed(math.contents)]
    while stack:
        node, own, pre = stack.pop()
        if isinstance(node, Tag):
            if cleaned and _drops(node, pre):
                continue
            if node.name == "annotation":
                if (
                    own
                    and str(node.get("encoding", "")).strip().lower() == TEX
                    and (tex := _note_text(node, cleaned=cleaned, in_pre=pre).strip())
                ):
                    return tex, "tex"
            elif node.name != "annotation-xml":
                inside = pre or node.name == "pre"
                stack.extend((child, own and node.name != "math", inside) for child in reversed(node.contents))
        elif isinstance(node, NavigableString) and not isinstance(node, PreformattedString):
            shown.append(str(node))
    return _collapsed("".join(shown)), "text"


def _note_text(note: Tag, *, cleaned: bool = False, in_pre: bool = False) -> str:
    """An annotation's own text: its strings, not those of a formula or an annotation in it (comments are none); with
    `cleaned`, none in what step 2 drops either (_drops; `in_pre`: whether the annotation is in a <pre>: _formula)."""
    parts: list[str] = []
    stack: list[tuple[PageElement, bool]] = [(child, in_pre) for child in reversed(note.contents)]
    while stack:
        node, pre = stack.pop()
        if isinstance(node, Tag):
            if node.name not in ("math", "annotation", "annotation-xml") and not (cleaned and _drops(node, pre)):
                inside = pre or node.name == "pre"
                stack.extend((child, inside) for child in reversed(node.contents))
        elif isinstance(node, NavigableString) and not isinstance(node, PreformattedString):
            parts.append(str(node))
    return "".join(parts)


def _tex_script(tag: Tag) -> bool | None:
    """For math a page writes as a TeX script (type math/tex, as MathJax 2 does), whether it is display math (a
    parameter mode=display); None for any other element."""
    if tag.name != "script":
        return None
    kind, *parameters = str(tag.get("type", "")).split(";")
    if kind.strip().lower() != "math/tex":
        return None
    return any([part.strip().lower() for part in parameter.split("=", 1)] == ["mode", "display"]
               for parameter in parameters)  # fmt: skip


def _pre_text(pre: Tag) -> str:
    """A <pre>'s text as written: its strings and line breaks (the newline right after <pre> is gone already:
    _pre_newlines)."""
    parts = []
    for node in pre.descendants:
        if isinstance(node, Tag) and node.name == "br":
            parts.append("\n")
        elif isinstance(node, NavigableString) and not isinstance(node, PreformattedString):
            parts.append(str(node))
    return "".join(parts)


def _rows(table: Tag) -> tuple[list[list[Tag]], list[PageElement], dict[int, int]]:
    """A table's rows, each its cells (cells outside a row make one, as a browser does: a row, a group, a caption or
    columns end it); what is in the table but in no cell (a browser shows it before the table, and the row it was in
    goes on: _stray); and how many of the rows a cell spans when more than one (_downs)."""
    groups: list[list[list[Tag]]] = []  # each group's rows, those of no cell too (a row span covers them)
    stray: list[PageElement] = []
    implied = loose = False  # a row of cells outside one is open; a group of rows in no group is
    for section in table.children:
        if isinstance(section, Tag) and section.name in ASIDE:
            implied = loose = False
            continue
        is_section = isinstance(section, Tag) and section.name in SECTIONS
        if is_section:
            groups.append([])
            implied = loose = False  # a group of rows starts a row of its own, and ends one
        for node in section.children if is_section and isinstance(section, Tag) else [section]:
            if not (isinstance(node, Tag) and node.name in ("tr", *CELLS)):
                if _stray(node):
                    stray.append(node)
                continue
            if not is_section and not loose:  # rows in the table: a group of their own (a browser's <tbody>)
                groups.append([])
                loose = True
            if node.name == "tr":
                groups[-1].append([cell for cell in node.children if isinstance(cell, Tag) and cell.name in CELLS])
                stray.extend(n for n in node.children if _stray(n) and not (isinstance(n, Tag) and n.name in CELLS))
                implied = False
            else:
                if not implied:
                    groups[-1].append([])
                    implied = True
                groups[-1][-1].append(node)
        if is_section:
            implied = False
    return [row for group in groups for row in group if row], stray, _downs(groups)


def _holding(nodes: list[PageElement], within: Tag) -> Tag:
    """The nearest element that holds all of `nodes` (they are in `within`): `within` at most."""
    where = cast(Tag, nodes[0].parent)
    for node in nodes[1:]:
        above = {id(tag) for tag in takewhile(lambda tag: tag is not within, node.parents)}  # what holds it, below
        while where is not within and id(where) not in above:
            where = cast(Tag, where.parent)
    return where


def _stray(node: PageElement) -> bool:
    """What a browser moves out of a table, to show before it: anything but ASCII whitespace alone (that stays in the
    table, not shown; U+00A0 is no such whitespace)."""
    return not (isinstance(node, NavigableString) and SPACE.fullmatch(node))


def _span(cell: Tag, name: str) -> int | None:
    """A cell's span as HTML reads it (ASCII digits alone; past six digits, leading zeros aside, past its bound), up
    to its bound (SPANS); none if it gives none."""
    value = str(cell.get(name, "")).strip()
    # past six digits (leading zeros aside) a span is past its bound: no more of them is read
    return min(int(value.lstrip("0")[:6] or "0"), SPANS[name]) if re.fullmatch(r"[0-9]+", value) else None


def _downs(groups: list[list[list[Tag]]]) -> dict[int, int]:
    """How many of the rows kept a cell spans, where more than one, as a browser lays it out: its rowspan (0: to its
    group's end), never past its group's end; a row of no cell is none, so a span over one is one row less."""
    downs: dict[int, int] = {}
    for group in groups:
        kept = [0]  # kept[i]: the group's rows with a cell before row i
        for row in group:
            kept.append(kept[-1] + bool(row))
        for at, row in enumerate(group):
            for cell in row:
                span = _span(cell, "rowspan")
                end = len(group) if span == 0 else min(at + (span or 1), len(group))
                if kept[end] - kept[at] > 1:
                    downs[id(cell)] = kept[end] - kept[at]
    return downs


def _laid_out(table: Tag, rows: list[list[Tag]], base: str) -> bool:
    """Whether a table lays out the page rather than holding data: it says so (role), it has one cell, or a cell holds
    a table, a heading or more text than a datum (its text read as a cell's; no address resolved, nothing counted)."""
    if str(table.get("role", "")).strip().lower() in ("presentation", "none"):
        return True
    cells = [cell for row in rows for cell in row]
    return len(cells) == 1 or any(
        _holds(cell, lambda tag: tag.name == "table" or tag.name in HEADINGS)
        or len(_cell_text(cell, base)) > LAYOUT_TEXT
        for cell in cells
    )


def _in(tag: Tag, root: Tag) -> bool:
    """Whether `tag` is still in `root`: not taken out, nor in something taken out."""
    return any(parent is root for parent in tag.parents)


def _cell_text(cell: Tag, base: str) -> str:
    probe = _Inline(base, cell=True)
    probe.gather(cell)
    return probe.text()[0]  # its marks not trimmed: none is kept


def _part(tag: Tag, data: Container[int]) -> bool:
    """Whether `tag` is part of a block read whole: never the body. A table is when it holds data (`data`: what is
    found in one, a cell or a row, is read from outside it); one that lays out the page is containers (_laid_out)."""
    if tag.name == "table":
        return id(tag) in data
    return tag.name in PARTS


_classes = code_blocks.classes


def _tokens(tag: Tag) -> set[str]:
    return {name.lower() for name in [*_classes(tag), str(tag.get("id") or "")]}


def _why_dropped(tag: Tag) -> str | None:
    return f"tag:{tag.name}" if tag.name in DROPPED else _why_hidden(tag)


def _drops(tag: Tag, in_pre: bool) -> bool:
    """Whether step 2 drops `tag` (_Cleaner.drop): what _why_dropped names; in a <pre> (`in_pre`: whether one is around
    it), only what holds none of a page's content (SILENT): there all else is code as written (D11). Not told here: a
    TeX script out of a formula, which step 2 makes a formula of (the callers read formulas, or no script)."""
    return _why_dropped(tag) is not None and (tag.name in SILENT or not in_pre)


def _why_hidden(tag: Tag) -> str | None:
    """Why the page's content in `tag` is not read: hidden, an advert, a tracking pixel."""
    if str(tag.get("aria-hidden", "")).strip().lower() == "true":
        return "hidden"
    if tag.has_attr("data-ad") and str(tag.get("data-ad")).strip().lower() not in ("false", "0"):
        return "advertising"
    if _tokens(tag) & AD_TOKENS:
        return "advertising"
    if tag.name == "img" and any(str(tag.get(side, "")).strip() in ("0", "1") for side in ("width", "height")):
        return "tracking_pixel"
    return None


def _is_link(tag: PageElement) -> bool:
    return isinstance(tag, Tag) and tag.name == "a" and tag.has_attr("href")


def _flows(tag: Tag) -> bool:
    """An element read in the text around it (an inline element: a span, a link, an element not known), not one that
    parts it (a block, a container, or a custom element: a hyphen in its name, a web component a page lays out)."""
    return not _is_block(tag) and "-" not in tag.name


def _parts(tag: Tag) -> bool:
    """Whether `tag` parts the text around it outside a heading: a block, a container, a custom element (_flows)."""
    return not _flows(tag)


def _score(tag: Tag, read: dict[int, int], written: Mapping[int, int] | None = None) -> int:
    """Characters of text outside links (an <a> with an href; an anchor with none is no link), whitespace of any kind
    not counted (U+00A0, U+3000 too: how much of it shows is the page's style, and whitespace alone makes no
    paragraph); none for a `tag` in a link. A formula's is the text it is read as (_formula), once, kept in `read`
    (each formula is read once for all the candidates it is in); in code, its text as written (_pre_text). A <pre>
    step 0 made, `tag` too, counts what the page's container it took the place of did (`written`, _code_score: T046
    review round 8 F03, its code is one string, and the links in it counted)."""
    lineage = (tag, *tag.parents)
    if any(_is_link(node) for node in lineage):
        return 0
    count = 0
    stack: list[tuple[PageElement, bool]] = [(tag, any(node.name == "pre" for node in lineage))]
    while stack:
        node, code = stack.pop()
        if isinstance(node, Tag):
            if written is not None and id(node) in written:
                count += written[id(node)]
            elif node.name == "math" and not code:
                if id(node) not in read:
                    read[id(node)] = len(ANY_SPACE.sub("", _formula(node)[0]))
                count += read[id(node)]
            elif node is tag or not _is_link(node):
                stack.extend((child, code or node.name == "pre") for child in node.contents)
        elif isinstance(node, NavigableString) and not isinstance(node, PreformattedString):
            count += len(ANY_SPACE.sub("", node))
    return count


# by step 0's <pre> in a cell of code: each element the cell's paragraphs weighed on the page, by how much, and the one
# it stands for (_code_score)
Held = Mapping[int, list[tuple[Tag, float, Tag]]]


def _code_score(container: Tag) -> tuple[int, list[tuple[Tag, float, Tag]]]:
    """What the page's code container, its decoration out, counted for the body (step 3, _score), of what step 0 reads
    of it as its code (code_blocks.read; T046 closing check C-F03: text it leaves out, beside a WeChat snippet's
    <code>s, counted for an empty <pre>, and an aside with nothing to read outweighed the article): the characters of
    its text outside links, whitespace not counted, nothing in what holds none of a page's content (SILENT) nor in a
    comment; in a cell (no <pre>), nothing in what step 2 drops either (review round 8 F03), and a formula step 0 reads
    whole its text as step 3 reads it once cleaned, once (_formula; closing check C-F04: the text its MathML shows and
    its TeX each counted, and a cell of code outweighed the page's paragraphs; fix unit round 1 F03), one it reads in
    part what it reads in it (fix unit round 1 F04: a line in a formula counted nothing). And, in a cell, what each of
    its paragraphs (a <p> or an <li>; none in a link, a formula or what step 2 drops) gave the elements step 3 weighs
    (_found), counted the same way: its parent its count, its parent's parent half of it; one in the cell stands for the
    cell, as step 0 takes it out (closing check C-F02: the cell, a paragraph in it, weighed all of its text, and
    outweighed the page's paragraphs). One walk: each element's count is the sum of its children's, and whether it is
    in a formula is passed down (fix unit round 2 F03: each paragraph looked up its ancestors for one, the paragraphs
    times the depth), and whether it is in a <pre>, where step 2 drops only what holds none of a page's content
    (_drops; a cell of code is in none: containers are the outermost; round 3 F03)."""
    cell = container.name != "pre"
    kept = {id(tag) for tag in code_blocks.read(container)[0]}
    given: list[tuple[Tag, float, Tag]] = []
    total = 0
    counts: list[int] = []  # what each element under way counted so far, the innermost last
    formulas: list[bool] = []  # whether each element under way is in a formula, the innermost last
    stack: list[tuple[PageElement, bool, bool, bool] | Tag] = [(container, False, False, False)]  # a Tag: walked
    while stack:
        item = stack.pop()
        if isinstance(item, Tag):
            count = counts.pop()
            in_formula = formulas.pop()
            if counts:
                counts[-1] += count
            else:
                total = count
            if cell and item.name in ("p", "li") and not in_formula:  # none in a formula, walked
                parent = item.parent
                for tag, share in ((parent, 1.0), (parent.parent if parent is not None else None, 0.5)):
                    if isinstance(tag, Tag):
                        given.append((tag, share * count, tag if tag is container.parent else container))
            continue
        node, inside, in_formula, in_pre = item
        if isinstance(node, Tag):
            if node is not container and (node.name in SILENT or _is_link(node) or (cell and _drops(node, in_pre))):
                continue
            inside = inside or id(node) in kept
            if cell and node.name == "math" and inside:  # once, as step 3 reads it once cleaned (fix unit round 1 F03)
                counts[-1] += len(ANY_SPACE.sub("", _formula(node, cleaned=True, in_pre=in_pre)[0]))
                continue  # one not read whole: what step 0 reads in it, as text (fix unit round 1 F04)
            counts.append(0)
            formulas.append(in_formula)
            stack.append(node)
            in_formula = in_formula or node.name == "math"
            in_pre = in_pre or node.name == "pre"
            stack.extend((child, inside, in_formula, in_pre) for child in reversed(node.contents))
        elif isinstance(node, NavigableString) and not isinstance(node, PreformattedString) and inside:
            counts[-1] += len(ANY_SPACE.sub("", node))
    return total, given


def _root(
    soup: BeautifulSoup,
    data: Container[int],
    made: Container[int] = (),
    pres: Container[int] = (),
    written: Mapping[int, int] | None = None,
    held: Held | None = None,
) -> Tag:
    """Step 3 (see the module's docstring): the part found, read whole from outside the outermost list, table,
    paragraph, quote, code or heading it is in, through any wrapper (an article in a quote, a main that is a <pre>, a
    quote in a <div> in a heading); an inline element (a span around paragraphs) read whole from the block or container
    around it, as its text runs on with the text around it (step 4), unless the page names it its main: then it is
    the body, in a paragraph or a heading too (closing check C-F02), not in code, read whole as written (D11), and not
    a formula, read whole from its block as any formula is (ADR-057; landing review R1 F02)."""
    whole = soup  # the whole page, outside its <body> too, as its candidates are found in it (a browser moves what
    # follows </body> into the body)
    found = _found(soup, whole, made, data, pres, written, held)
    if _flows(found) and found.name != "math" and found.get("role") == "main" and found.find_parent("pre") is None:
        return found
    outer: Tag | None = None
    node: PageElement | None = found
    while isinstance(node, Tag) and not isinstance(node, BeautifulSoup):
        if _part(node, data) or node.name in HEADINGS:
            outer = node
        node = node.parent
    root = found if outer is None else outer.parent  # it is read whole, as a block of the body
    while isinstance(root, Tag) and not isinstance(root, BeautifulSoup) and _flows(root) and root.get("role") != "main":
        root = root.parent
    return root if isinstance(root, Tag) and not isinstance(root, BeautifulSoup) else whole


def _found(
    soup: BeautifulSoup,
    whole: Tag,
    made: Container[int] = (),
    data: Container[int] = (),
    pres: Container[int] = (),
    written: Mapping[int, int] | None = None,
    held: Held | None = None,
) -> Tag:
    """The part of the page with the most of its text (step 3); `made`: <pre>s step 0 put in cells classed code, none
    of the page's paragraphs where their table lays out the page (review round 1 F02 and round 5 F02: a cell of code
    would be the body, and the rest of the page lost); those in the place of the page's <pre> (`pres`) in a table of
    data (`data`) are, as the page's was: the table is read whole from outside it (_part; review round 6 F01: else a
    note beside the table was the body); one made for a cell is not, as its text was not (round 7 F03: a code cell of
    a table of data outweighed the page's paragraphs, and the body was the table alone), but the paragraphs the cell
    held (a <p>, an <li>) weigh in a table of data what they did on the page, where they were (`held`, _code_score:
    the <pre> made in their place; round 8 F01: they no longer counted, and the body was a note beside the table;
    closing check C-F02). Each <pre> step 0 made counts what the page's container did (`written`, _score)."""
    read: dict[int, int] = {}
    half = _score(whole, read, written) / 2
    if not half:
        return whole  # no text outside links in the page: no part holds more of it than another
    inside: set[int] = set()  # what is in a formula: no candidate
    for math in soup.find_all("math"):
        if id(math) not in inside:  # an inner one's are in the outer one's
            inside.update(map(id, math.find_all(True)))

    def found(wanted: Any) -> list[Tag]:
        return [tag for tag in soup.find_all(wanted) if id(tag) not in inside]

    mains = found(lambda tag: tag.name == "main" or tag.get("role") == "main")  # each, in document order
    for candidates in (found("article"), mains):
        if candidates:
            best = max(candidates, key=lambda tag: _score(tag, read, written))
            if _score(best, read, written) >= half:
                return best
    scores: dict[int, tuple[float, Tag]] = {}

    def counted(tag: Tag) -> bool:
        table = tag.find_parent("table") if id(tag) in pres else None
        return id(tag) not in made or (table is not None and id(table) in data)

    for paragraph in found(["p", "pre", "li"]):
        given = held.get(id(paragraph), []) if held is not None else []
        if given and any(_is_link(node) for node in paragraph.parents):
            given = []  # in a link: no paragraph of it counts, as _score (fix unit round 1 F01)
        table = paragraph.find_parent("table") if given else None
        for weighed, amount, stands in given if table is not None and id(table) in data else ():
            # as the page had them, an element step 0 took out of the cell standing for it
            scores[id(weighed)] = (scores.get(id(weighed), (0.0, stands))[0] + amount, stands)
        if not counted(paragraph):
            continue
        score = _score(paragraph, read, written)
        for parent, share in ((paragraph.parent, 1.0), (paragraph.parent.parent if paragraph.parent else None, 0.5)):
            if isinstance(parent, Tag):  # the page itself too: with no <body>, what is at its top is in it
                scores[id(parent)] = (scores.get(id(parent), (0.0, parent))[0] + share * score, parent)
    best_scored = max(scores.values(), key=lambda pair: pair[0], default=None)
    return best_scored[1] if best_scored and best_scored[0] > 0 else whole


def _preorder(blocks: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    stack = list(reversed(blocks))
    while stack:
        block = stack.pop()
        yield block
        stack.extend(reversed(block["children"]))


class _Inline:
    """Text gathered for one block: whitespace collapsed as shown, marks at code-point offsets."""

    def __init__(self, base: str, around: tuple[dict[str, Any], ...] = (), page: "_Cleaner | None" = None,
                 cell: bool = False, caption: bool = False) -> None:  # fmt: skip
        self.base = base
        self.around = around  # the marks of inline elements around the block this text is (a link around a card)
        self.page = page  # the page read, for its MathML (none: a probe, no MathML kept)
        self.cell = cell  # a table's cell: a block in it starts a line, a <pre> is code as written, an image its alt
        self.caption = caption  # a table's caption: no mark kept, so a formula's TeX is as written (ADR-057 point 4)
        self.parts: list[str] = []
        self.marks: list[dict[str, Any]] = []
        self.kept: list[dict[str, Any]] = []  # the code marks of <pre>s in a cell: their text as written, ends too
        self.length = 0
        self.spaced = True  # nothing yet, or a space last: a space is not doubled

    def add(self, text: str, *, as_is: bool = False) -> None:
        if not as_is:
            text = SPACE.sub(" ", text)
            if self.spaced and text.startswith(" "):
                text = text[1:]
        if text:
            self.parts.append(text)
            self.length += len(text)
            self.spaced = text.endswith((" ", "\n"))

    def newline(self) -> None:
        """A line break (<br>): a space before it is not shown, as one after it is not (the line ends there); one in
        code is (as written)."""
        if self.parts and self.parts[-1].endswith(" ") and self.length > (self.kept[-1]["end"] if self.kept else 0):
            self.parts[-1] = self.parts[-1][:-1]
            self.length -= 1
        self.add("\n", as_is=True)

    def gather(self, node: PageElement) -> None:
        if isinstance(node, NavigableString):
            if not isinstance(node, PreformattedString):  # comments, CDATA, declarations: not shown
                self.add(str(node))
            return
        if not isinstance(node, Tag):
            return
        if node.name == "br":
            self.newline()
            return
        if self.cell and node.name == "img":  # its text equivalent (a ✓ in a comparison table), in its line
            self.add(_collapsed(str(node.get("alt") or "")))
            return
        lined = self.cell and _parts(node)  # a block in a cell, a custom element too (R1 F03): a line of its own
        if lined:
            self.line()
        start = self.length
        if node.name == "math":  # its TeX when the page gives it, else its text (as written: display math in a cell,
            # any in a table's caption, where no mark keeps it)
            text, notation = _formula(node)
            self.add(text, as_is=lined or self.caption)
            math = {"type": "math", "start": start, "end": self.length, "notation": notation}
            mathml = self.page.mathml(node) if self.page is not None else None
            # no MathML (a TeX script; a blank one marks no text): its TeX as written, as the text is collapsed
            self.marks.append({**math, "mathml": mathml} if mathml else {**math, "tex": text})
        elif node.name == "pre" and not lined:  # code in a table's caption: its text as written, collapsed as it is
            self.add(_pre_text(node))
        elif node.name == "pre":  # code in a cell, as written
            self.add(_pre_text(node), as_is=True)
            if self.length > start:  # code of no text holds no line
                self.kept.append({"type": "code", "start": start, "end": self.length})
                self.marks.append(self.kept[-1])
        else:
            kind = _written_mark(node)
            mark = None if kind is None else {**kind, "start": start}
            if mark is not None:
                self.marks.append(mark)  # before what it holds: outer before inner
            for child in node.children:
                self.gather(child)
            if mark is not None:
                mark["end"] = self.length
        if lined:
            self.line()

    def line(self) -> None:
        """A block in a cell starts and ends a line."""
        if self.parts and not self.parts[-1].endswith("\n"):
            self.newline()

    def holds_mark(self) -> bool:
        """Whether done() keeps a mark: one around the text, or one of its own over a character that is not whitespace
        (trimmed, it still holds it). Told by one count of the text's whitespace: no index of where marks' ends stop,
        no bound (the text is no block's)."""
        text, lead = self.text()
        if not NOT_SPACE.search(text):
            return False
        if self.around:
            return True
        spaces = array("i", accumulate(map(str.isspace, text), initial=0)) if self.marks else array("i")
        for mark in self.marks:
            start, end = max(mark["start"] - lead, 0), min(mark["end"] - lead, len(text))
            if end > start and end - start > spaces[end] - spaces[start]:
                return True
        return False

    def text(self) -> tuple[str, int]:
        """The text, leading and trailing spaces and line breaks left out (not code's in a cell: as written), and how
        many characters were left out before it."""
        whole = "".join(self.parts)
        first, last = (self.kept[0]["start"], self.kept[-1]["end"]) if self.kept else (len(whole), 0)
        lead = min(len(whole) - len(whole.lstrip(" \n")), first)
        return whole[lead : max(len(whole.rstrip(" \n")), last)], lead

    def done(self) -> tuple[str, list[dict[str, Any]]]:
        """The text (text), and its marks, each without the spaces and line breaks at its ends (not a cell's code),
        outer before inner; a mark over no text, or whitespace alone (U+00A0, U+3000 too), is none. Where a mark's ends
        may stop is found in one pass over the text, for all of its marks. Whitespace alone holds no mark and is no
        text (a cell's is as the cell has it); other text past a block's bound is refused before then
        (AST_LIMIT_EXCEEDED: no index of it)."""
        text, lead = self.text()
        if not NOT_SPACE.search(text):  # no text (a paragraph's, a quote's, an item's); a cell's as it has it
            return text if self.cell else "", []
        if len(text) > TEXT_MAX:
            raise Invalid(LIMIT)
        marks = _spanning(self.around, text)
        stops: list[int] = []  # where a mark's ends may stop: a character not a space or a line break, or code's
        spaces = array("i")  # spaces[i]: the whitespace of any kind before i (U+00A0, U+3000 too, as NOT_SPACE's)
        if self.marks:
            kept = bytearray(len(text))  # code's characters: no mark's end is trimmed into them
            for code in self.kept:
                kept[code["start"] - lead : code["end"] - lead] = b"\x01" * (code["end"] - code["start"])
            stops = [at for at, char in enumerate(text) if char not in " \n" or kept[at]]
            spaces = array("i", accumulate(map(str.isspace, text), initial=0))
        for mark in self.marks:
            start, end = max(mark["start"] - lead, 0), min(mark["end"] - lead, len(text))
            first, after = bisect_left(stops, start), bisect_left(stops, end)  # the first stop in it, the first past
            start, end = (stops[first], stops[after - 1] + 1) if first < after else (0, 0)
            if end - start > spaces[end] - spaces[start]:  # it holds a character that is not whitespace
                marks.append({**mark, "start": start, "end": end})
        return text, sorted(marks, key=lambda m: (m["start"], -m["end"]))  # stable: of one range, the outer first


def _spanning(around: Iterable[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    """The marks of inline elements around a block, each on all of its `text`; none on whitespace alone (U+00A0, U+3000
    too)."""
    return [{**mark, "start": 0, "end": len(text)} for mark in around] if NOT_SPACE.search(text) else []


def _written_mark(tag: Tag) -> dict[str, Any] | None:
    """The mark an inline element puts on its text, as the page writes it: a link's address as written (`as_written`),
    resolved only once its block is made (_Cleaner.block), so a run of text holds no more addresses than the page."""
    if tag.name == "a":
        return {"type": "link", "as_written": tag.get("href")} if tag.has_attr("href") else None
    return {"type": MARKS[tag.name]} if tag.name in MARKS else None


class _Cleaner:
    def __init__(self, soup: BeautifulSoup, base: str) -> None:
        self.soup, self.base = soup, base
        self.steps = _steps(soup)
        self.count = 0
        self.removed: list[dict[str, Any]] = []
        self.more = 0
        self.skip: set[int] = set()
        self.resolved: dict[str, str | None] = {}  # each link's address as written, once resolved (None: no address)
        self.around: list[dict[str, Any]] = []  # the marks of the inline elements around the blocks being read
        self.level: int | None = None  # in a heading: its level, the level of the text read in it
        self.skeleton = self.size = 0  # the answer so far, from below: bytes outside its strings, and in its strings
        self.images: dict[int, dict[str, Any]] = {}  # each <img> read, by id: its block
        self.made: set[int] = set()  # <math> made from a TeX script: no MathML of the page's
        self.kept: list[PageElement] = []  # what they replaced or code first took out, kept so that no id is reused
        self.codes: dict[int, tuple[str, str | None, Tag]] = {}  # by step 0's <pre>: its code, language, origin
        self.cells: set[int] = set()  # step 0's <pre>s in cells classed code (a highlighter's too): no paragraphs,
        self.pres: set[int] = set()  # but those in the place of the page's <pre> in a table of data (_found); what
        # each step 0's <pre> counts for the body: what the page's container did (_code_score); what the paragraphs
        # of a cell of code weighed (_code_score, _found)
        self.written: dict[int, int] = {}
        self.held: dict[int, list[tuple[Tag, float, Tag]]] = {}
        # each table of data's rows, what is in no cell, how many rows its cells span
        self.data: dict[int, tuple[list[list[Tag]], list[PageElement], dict[int, int]]] = {}
        self.unread: set[int] = set()  # what a table of data reads as text (a cell, its caption) or leaves out
        self.holding: dict[bool, dict[int, bool]] = {True: {}, False: {}}  # holds_block's, by id, in a heading or not

    def inline(self, *, cell: bool = False) -> _Inline:
        return _Inline(self.base, tuple(self.around), self, cell)

    def holds_block(self, tag: Tag, is_block: Callable[[Tag], bool]) -> bool:
        """Whether a block (`is_block`, as blocks_of tells one: in a heading or not) is in `tag`, what is in math or
        code not searched (_holds). Each element's answer is kept for where it was asked: an element is searched once,
        however many inline elements around it are read through (blocks_of)."""
        known = self.holding[self.level is not None]
        if id(tag) not in known:
            order: list[Tag] = []  # `tag` and what is in it not known yet, each before what is in it
            stack = [tag]
            while stack:
                node = stack.pop()
                order.append(node)
                if node.name not in UNSEARCHED:
                    stack.extend(child for child in node.contents if isinstance(child, Tag) and id(child) not in known)
            for node in reversed(order):  # what is in an element before it
                known[id(node)] = node.name not in UNSEARCHED and any(
                    is_block(child) or known[id(child)] for child in node.contents if isinstance(child, Tag)
                )
        return known[id(tag)]

    def mathml(self, math: Tag) -> str | None:
        """The page's own MathML for `math` (within its bound: bounded)."""
        return None if id(math) in self.made else str(math)

    def bounded(self, root: Tag) -> None:
        """Each formula in the body (not one in code: text as written) within a block's text bound, its MathML the
        page's: past it the page is refused, whether the formula is shown or not, wherever it is read (ADR-057 point
        7); a formula in it is in its MathML."""
        stack = [root]
        while stack:
            node = stack.pop()
            if node.name == "math":
                if id(node) not in self.made and len(str(node)) > TEXT_MAX:
                    raise Invalid(LIMIT)
            elif node.name != "pre":
                stack.extend(child for child in node.children if isinstance(child, Tag))

    def tex(self, script: Tag, display: bool) -> None:
        """Math written as a `math/tex` script as a <math> element in its place, of its TeX alone."""
        math = self.soup.new_tag("math", attrs={"display": "block"} if display else {})
        note = self.soup.new_tag("annotation", attrs={"encoding": TEX})
        note.string = script.get_text()
        math.append(note)
        self.replace(script, math)
        self.made.add(id(math))

    def formulas(self) -> None:
        """KaTeX's display math, once what it hides is dropped (its rendering): the <math> in it is display math,
        where it is (nothing else in the wrapper is lost). Not in a formula: it is the formula's MathML, as written (so
        in code in one; in code alone it is code, read as written, and the mark shows nothing)."""
        for wrapper in self.soup.find_all(class_="katex-display"):
            shown = wrapper.find("math")
            if isinstance(shown, Tag) and shown.find_parent("math") is None:
                shown["display"] = "block"

    def tables(self) -> None:
        """Which tables hold data (the rest lay out the page: _laid_out), each one's rows, and what it reads as text or
        leaves out (no block is made of it). One in a formula (its MathML) or in code (text as written) is neither: what
        is in them is not searched."""
        tables: list[Tag] = []
        stack: list[Tag] = [self.soup]
        while stack:
            node = stack.pop()
            if node.name == "table":
                tables.append(node)
            if node.name not in UNSEARCHED:
                stack.extend(reversed([child for child in node.contents if isinstance(child, Tag)]))
        for table in tables:
            rows, stray, downs = _rows(table)
            if not _laid_out(table, rows, self.base):
                self.data[id(table)] = rows, stray, downs
                self.unread.update(id(cell) for row in rows for cell in row)
                self.unread.update(id(tag) for tag in table.children if isinstance(tag, Tag) and tag.name in ASIDE)

    def code_first(self) -> None:
        """Step 0 (see the module's docstring). What each container is, the column it is in or those its code takes
        out, is told on the page as written, before step 0 changes it (code_blocks.plan; review round 2 F01: code made
        already, keeping the page's classes, was taken for the next code's column); no code takes a column across what
        step 2 drops (round 3 F03), and math a page writes as a TeX script stands between code and what is beside it
        (round 3 F05). A column some code takes out is not read as a container: that code takes it out (round 2 F02: a
        <pre> of numbers took a table beside it; only code that is read takes any, round 3 F01); nor is one taken out
        already (a column, decoration, or in one taken out: round 1 F03, it broke the page)."""
        parts = code_blocks.plan(
            self.soup,
            dropped=lambda tag: _why_dropped(tag) is not None,
            formula=lambda tag: _tex_script(tag) is not None and _why_hidden(tag) is None,  # one cleaning keeps
        )
        beside = {id(tag) for _, _, claimed in parts for tag in claimed}
        for container, numbers, claimed in parts:
            if id(container) in beside or not _in(container, self.soup):
                continue
            if numbers is not None:
                self.cut(numbers)
                continue
            language = code_blocks.language(container)
            for tag in [*code_blocks.decorations(container), *claimed]:
                self.cut(tag)  # a column two codes take is taken out once (extract leaves one taken out as it is)
            written, given = _code_score(container)  # its decoration out (no content): before a cell's contents are cut
            text = code_blocks.text(container)
            for child in [] if container.name == "pre" else list(container.contents):
                self.cut(child)  # a cell keeps its place in its table; the code is in it
            if not text and container.name != "pre":
                continue  # a cell with no code: left empty, in its place
            made = self.soup.new_tag("pre")  # with no code, empty: it parts the text around it as the page's did
            if text:
                made.string = text
            if (
                container.name != "pre"
                or code_blocks.in_code_cell(container)
                or any(tag.name in ("td", "th") for tag in claimed)  # its gutter cell taken out (review round 8 F02)
            ):
                self.cells.add(id(made))  # a highlighter's <pre> in its cell too (review round 5 F02)
                if container.name == "pre":
                    self.pres.add(id(made))
            self.written[id(made)] = written
            if given:
                self.held[id(made)] = given  # a cell's <p>s and <li>s (round 8 F01)
            if container.name == "pre":
                # with the page's attributes: one it hides or marks as advertising is dropped (review round 1 F01)
                made.attrs = dict(container.attrs)  # the page's is kept unchanged, taken out (self.kept)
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
        """Where `tag` was in the page: its path from the top, as a CSS selector; its last 2048 characters. The page
        itself (with no <body>, what is at its top is in it) is :root."""
        if tag is self.soup:
            return ":root"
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
            display = _tex_script(tag)
            if display is not None and tag.find_parent(["pre", "math"]) is None:  # math, unless hidden or an advert
                # (in code, or in a formula's MathML, a script, which holds none of their text: nothing made for it)
                why = _why_hidden(tag)
                if why is None:
                    self.tex(tag, display)
                    continue
            else:
                why = _why_dropped(tag)
            if why is None:
                continue
            if tag.name not in SILENT and tag.find_parent("pre") is not None:
                continue  # code as written (D11): in a <pre>, only what holds none of the page's content goes
            if tag.name not in SILENT or not why.startswith("tag:"):
                if len(self.removed) < REPORT_MAX:
                    chars = len(_collapsed(tag.get_text()))
                    self.removed.append({"rule": why, "locator": self.locator(tag), "chars": chars})
                    self.spend(0, (why, self.removed[-1]["locator"]))
                else:
                    self.more += 1
            if tag.name in PLACES and tag.find_parent("table") is not None and tag.find_parent("math") is None:
                # its place kept, empty: a row span over it, the group it ends, its cell's column (ADR-057 point 3);
                # not in a formula, whose MathML is the page's (nothing put in it)
                self.replace(
                    tag, self.soup.new_tag(tag.name, attrs={k: str(v) for k, v in tag.attrs.items() if k in SPANS})
                )
            tag.decompose()

    def block(self, kind: str, tag: Tag, text: str = "", attrs: dict[str, Any] | None = None,
              children: list[dict[str, Any]] | None = None, counted: bool = False) -> dict[str, Any]:  # fmt: skip
        """A block of `kind` where `tag` is; its text counted in the answer now, unless it was as it was made
        (`counted`: a table's, as its cells are)."""
        self.count += 1
        children = children or []
        if self.count > MAX_BLOCKS or len(text) > TEXT_MAX or len(children) > CHILDREN_MAX:
            raise Invalid(LIMIT)
        locator = self.locator(tag)
        attrs = attrs or {}
        if "marks" in attrs:
            attrs["marks"] = self.marks(attrs["marks"])
            if not attrs["marks"]:
                del attrs["marks"]
        # what the block adds to the answer, from below: its keys, its strings as written (its text, where it is, its
        # attributes'); its marks' are counted as they are resolved
        strings = [v for v in attrs.values() if isinstance(v, str)]
        self.spend(BLOCK_SKELETON, [*([] if counted else [text]), locator, *strings])
        return {"type": kind, "text": text, "attrs": attrs, "children": children,
                "origin": {"locator": locator}}  # fmt: skip

    def marks(self, marks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """`marks` as written: each link's address resolved (one that is none, no mark) and each mark counted as it
        is, one by one (a mark around many blocks is on each), so past the bound the page is refused before the next
        address is made (ADR-056 point 12); an address written once is resolved once (a link around many blocks)."""
        out: list[dict[str, Any]] = []
        for mark in marks:
            if "as_written" in mark:
                written = str(mark["as_written"])
                if written not in self.resolved:
                    self.resolved[written] = _url(self.base, written, LINK_SCHEMES)
                href = self.resolved[written]
                if href is None:
                    continue
                mark = {"type": "link", "href": href, "start": mark["start"], "end": mark["end"]}
            self.spend(MARK_SKELETON, [v for k, v in mark.items() if k != "type" and isinstance(v, str)])
            out.append(mark)
        return out

    def spend(self, skeleton: int, strings: Iterable[str]) -> None:
        """Counts what goes into the answer, from below: past what the worker reads (SKELETON_MAX outside its strings)
        or the child may write (OUTPUT_MAX), the page is refused now, not once every block is made (ADR-056 point
        12)."""
        self.skeleton += skeleton
        self.size += sum(map(_written, strings))
        if self.skeleton > SKELETON_MAX or self.skeleton + self.size > OUTPUT_MAX:
            raise Invalid(LIMIT)

    def paragraph(self, inline: _Inline, where: Tag) -> list[dict[str, Any]]:
        """A paragraph of `inline`'s text; in a heading, a heading of its level."""
        text, marks = inline.done()
        if not text:  # whitespace alone is no text (done())
            return []
        attrs: dict[str, Any] = {"marks": marks} if marks else {}
        if self.level is not None:
            return [self.block("heading", where, text, {"level": self.level, **attrs})]
        if len(text) <= PROMO_MAX and PROMO.search(text):
            attrs["folded"] = True
        return [self.block("paragraph", where, text, attrs)]

    def blocks_of(self, nodes: Iterable[PageElement], where: Tag, own: _Inline | None = None,
                  held: bool = False) -> list[dict[str, Any]]:  # fmt: skip
        """`nodes` as blocks; inline content before the first block goes to `own` when one is given (a container's
        own text), else to a paragraph. An inline element that holds a block is read as a container if it has a mark
        (its mark on each block in it), else its content is read with what is around it (so are a container and a
        custom element in a heading: its text). A paragraph is where `where` is; `held`: where its text was, the
        nearest element in `where` that holds what of `nodes` it is read from (what a table shows before it; an inline
        element read through is where it is, not what is in it), a comment nowhere."""
        out: list[dict[str, Any]] = []
        run = own if own is not None else self.inline()
        read: list[PageElement] = []  # what the run's text is read from (held): what of `nodes` shows some
        within: dict[int, PageElement] = {}  # what is in an inline element read through (held): what of `nodes` it is
        # a block: outside a heading, an element that parts the text (a block, a container, a custom element, with
        # text alone too: closing check C-F01), or one that holds one; in a heading, only a block that is no container
        # is one of its own (a table, when it holds data: one that lays out the page is containers): the rest is the
        # heading's text
        kinds = OWN_BLOCKS if self.level is not None else BLOCKS

        def is_block(tag: Tag) -> bool:
            if self.level is None:
                return _parts(tag)
            return _is_block(tag, kinds) and (tag.name != "table" or id(tag) in self.data)

        def settle() -> None:
            out.extend(self.paragraph(run, _holding(read, where) if read else where))

        stack = list(reversed(list(nodes)))
        while stack:
            node = stack.pop()
            if isinstance(node, Tag) and id(node) in self.skip:
                continue
            if isinstance(node, Tag) and (is_block(node) or self.holds_block(node, is_block)):
                if not is_block(node) and _written_mark(node) is None:
                    # an inline element with no mark (a container, in a heading): the text before and after the
                    # block in it runs on with the text around it
                    if held:
                        within.update((id(child), within.get(id(node), node)) for child in node.children)
                    stack.extend(reversed(list(node.children)))
                    continue
                if run is not own:
                    settle()
                run = self.inline()
                read.clear()
                out.extend(self.of(node))
            else:
                before = len(run.parts)
                run.gather(node)
                if held and NOT_SPACE.search("".join(run.parts[before:])):  # it shows text (not whitespace alone)
                    read.append(within.get(id(node), node))
        if run is not own:
            settle()
        return out

    def of(self, tag: Tag) -> list[dict[str, Any]]:
        """`tag`'s blocks: a heading's text is a heading of its level, around any block in it that is no container (an
        image, code…), which is read as a block of its own, outside the heading."""
        level = self.level
        self.level = HEADINGS.get(tag.name, None if tag.name in OWN_BLOCKS else level)
        try:
            return self.blocks(tag)
        finally:
            self.level = level

    def blocks(self, tag: Tag) -> list[dict[str, Any]]:
        if tag.name in ("ul", "ol"):
            return self.list_of(tag)
        if tag.name == "li":
            return [self.item(tag)]
        if tag.name == "pre":  # step 0's: no block when it has no code
            return [self.code(tag)] if self.codes[id(tag)][0] else []
        if tag.name == "table":
            return self.table_of(tag)
        if tag.name == "math":
            return self.formula(tag)
        if tag.name == "blockquote":
            own = self.inline()
            children = self.blocks_of(tag.children, tag, own)
            text, marks = own.done()
            if not text and not children:
                return []
            return [self.block("quote", tag, text, {"marks": marks} if marks else {}, children)]
        if tag.name == "hr":
            return [self.block("divider", tag)]
        if tag.name == "figure":
            return self.figure(tag)
        if tag.name == "img":
            return [self.image(tag)]
        kind = None if tag.name in BLOCKS else _written_mark(tag)  # a heading: a container of its level
        if kind is None:
            return self.blocks_of(tag.children, tag)  # a container, or an inline element that holds a block
        self.around.append(kind)  # an inline element around blocks: its mark is on each one's text
        try:
            return self.blocks_of(tag.children, tag)
        finally:
            self.around.pop()

    def item(self, li: Tag) -> dict[str, Any]:
        own = self.inline()
        children = self.blocks_of(li.children, li, own)
        text, marks = own.done()
        return self.block("list_item", li, text, {"marks": marks} if marks else {}, children)

    def list_of(
        self, tag: Tag, within: Sequence[PageElement] | None = None, outer: Sequence[Tag] = ()
    ) -> list[dict[str, Any]]:
        """A list; what is in it but not in an item belongs to the item before it (a list nested straight in a list,
        as pages write it), or to an item of its own when it comes first. An item in an inline element in it (a span
        or a link around items) is one of the list's own: the element's mark, if it has one, is on each item, and on
        what is in it but not in an item, read as a container's (step 4), where the page has it (closing check
        C-F04). What is loose is read here, not in a function of its own: a list straight in a list costs the call
        stack what an element does (closing check C-F03). `within`: only these of what is in it (what the body the
        page names its main holds, an inline element in the list: _root), read as the list's own; `outer`: the marked
        elements between the list and them, the body itself too, outermost first, whose marks are already on (review
        R2 F02, R3 F01)."""
        items: list[dict[str, Any]] = []
        loose: list[PageElement] = []
        sources = [tag, *outer]  # where what is loose is: the list, or the marked elements it is in, innermost last
        opened = len(sources)  # those opened here are closed here
        # None: the end of a marked element, or of the list (the one at the bottom)
        stack: list[PageElement | None] = [None, *reversed(list(tag.children if within is None else within))]
        while stack:
            child = stack.pop()
            item = isinstance(child, Tag) and child.name == "li"
            wrapper = isinstance(child, Tag) and _flows(child) and _holds(child, lambda tag: tag.name == "li")
            kind = _written_mark(cast(Tag, child)) if wrapper else None
            if wrapper and kind is None:  # an element with no mark around items: as if it were not there
                stack.extend(reversed(list(cast(Tag, child).children)))
                continue
            if child is not None and not item and not wrapper:
                loose.append(child)
                continue
            # an item, a marked element's start or end, the list's end: what is loose so far is settled
            found = self.blocks_of(loose, sources[-1])
            loose.clear()
            if found and items:
                items[-1]["children"].extend(found)
                if len(items[-1]["children"]) > CHILDREN_MAX:
                    raise Invalid(LIMIT)
            elif found:
                items.append(self.block("list_item", tag, "", {}, found))
            if item:
                items.append(self.item(cast(Tag, child)))
            elif kind is not None:
                self.around.append(kind)
                sources.append(cast(Tag, child))
                stack.extend([None, *reversed(list(cast(Tag, child).children))])
            elif len(sources) > opened:
                sources.pop()
                self.around.pop()
        if not items:
            return []
        attrs: dict[str, Any] = {"ordered": tag.name == "ol"}
        start = START.fullmatch(str(tag.get("start", "")).strip()) if tag.name == "ol" else None
        if start and -(2**31) <= (value := int(start[1] + start[2])) < 2**31:
            attrs["start"] = value
        return [self.block("list", tag, "", attrs, items)]

    def code(self, pre: Tag) -> dict[str, Any]:
        """Step 0's code, as it made it (every <pre> left is one of step 0's): its text, raw_code the same, the marks
        of the inline elements around it on all of it, and its language when the page gave one; where the page had the
        container."""
        text, language, origin = self.codes[id(pre)]
        attrs: dict[str, Any] = {"raw_code": text, "marks": _spanning(self.around, text)}  # on all of it, as written
        if language:
            attrs["language"] = language
        return self.block("code", origin, text, attrs)

    def figure(self, figure: Tag) -> list[dict[str, Any]]:
        """A figure's content. Its own captions (not an inner figure's, nor one in another caption or in a heading,
        whose text it is) that are read where they are (reached) and are text alone (no block, no mark) are its first
        own image's caption, read as text is (a <br> a line break), when it has an image that is read as one (reached);
        else, and any other caption, read where they are, each once."""
        own = [tag for tag in figure.find_all(["img", "figcaption"])
               if tag.find_parent("figure") is figure and self.reached(tag, figure)]  # fmt: skip
        images = [tag for tag in own if tag.name == "img"]
        if not images:  # no caption is told: each is read where it is
            return self.blocks_of(figure.children, figure)
        captions = [
            tag for tag in own
            if tag.name == "figcaption" and tag.find_parent(["figure", "figcaption", "pre", *HEADINGS]) is figure
            and not _holds(tag, _parts) and not self.marked(tag, figure)
        ]  # fmt: skip
        self.skip.update(id(caption) for caption in captions)
        out = self.blocks_of(figure.children, figure)
        inline = _Inline(self.base)
        for caption in captions:
            inline.add(" ")
            inline.gather(caption)
        text = inline.text()[0]
        if text:
            self.spend(0, (text,))
            self.images[id(images[0])]["attrs"]["caption"] = text
        return out

    def reached(self, tag: Tag, figure: Tag) -> bool:
        """Whether `tag` in `figure` is read where it is, as its blocks are: not in code (text as written), in math
        (read whole) or in what a table of data reads as text (a cell, its caption) or leaves out (its columns)."""
        between = takewhile(lambda node: node is not figure, tag.parents)
        return not any(node.name in ("pre", "math") or id(node) in self.unread for node in between)

    def marked(self, caption: Tag, figure: Tag) -> bool:
        """Whether `caption`'s text, read where it is, has a mark, as the page writes it (a link is one whatever its
        address: none is resolved to tell): of its own, of an inline element between it and `figure`, or around the
        figure; one over no text or whitespace alone is none (_Inline.done). What it says would be lost as a plain
        caption."""
        between: list[dict[str, Any]] = []
        for node in caption.parents:
            if node is figure:
                break
            kind = _written_mark(node)
            if kind is not None:
                between.insert(0, kind)  # the outer first
        probe = _Inline(self.base, (*self.around, *between))
        probe.gather(caption)
        return probe.holds_mark()

    def table_of(self, table: Tag) -> list[dict[str, Any]]:
        """A table of data as one block: its cells row by row (`cells`), its caption; its text the cells' text, a tab
        between cells and a line between rows. What is in it but in no cell comes first, as a browser shows it. A table
        that lays out the page (_laid_out) is read as containers."""
        if id(table) not in self.data:
            return self.blocks_of(table.children, table)
        rows, stray, downs = self.data[id(table)]
        before = self.blocks_of(stray, table, held=True)  # as a browser shows it, each paragraph where it was
        if not rows:
            return before
        cells: list[list[dict[str, Any]]] = []
        length = 0  # the table's text so far: its cells', a tab or a line before each but the first
        for row in rows:
            cells.append([])
            for cell in row:
                if len(cells) > 1 or cells[0]:
                    self.spend(0, ("\t",))  # the tab or line before it, in the table's text (as many bytes)
                    length += 1
                cells[-1].append(self.cell(cell, downs.get(id(cell), 1), TEXT_MAX - length))
                length += len(cells[-1][-1]["text"])
        attrs: dict[str, Any] = {"cells": cells}
        # its captions, each read on its own as a figure's are (math its TeX or text, its MathML bounded with the
        # body's; no mark), those with text a space apart
        captions: list[str] = []
        for caption in table.children:
            if isinstance(caption, Tag) and caption.name == "caption":
                inline = _Inline(self.base, caption=True)
                inline.gather(caption)
                if text := inline.text()[0]:
                    captions.append(text)
        if captions:
            attrs["caption"] = " ".join(captions)
        text = "\n".join("\t".join(cell["text"] for cell in row) for row in cells)
        return [*before, self.block("table", table, text, attrs, counted=True)]

    def cell(self, cell: Tag, down: int, room: int) -> dict[str, Any]:
        """A cell's text (a block in it a line of its own), its marks (an inline element's around the table too),
        whether a header, its spans (`down`: the rows it spans, _downs); counted as it is made, as a block is. Its text
        past `room` (what the table's text may still hold: a block's) is refused before its addresses are resolved."""
        inline = self.inline(cell=True)
        inline.gather(cell)
        text, marks = inline.done()
        if len(text) > room:
            raise Invalid(LIMIT)
        entry: dict[str, Any] = {"text": text, "header": cell.name == "th"}
        if (across := _span(cell, "colspan") or 1) > 1:
            entry["colspan"] = across
        if down > 1:
            entry["rowspan"] = down
        self.spend(CELL_SKELETON, (text, text))  # its cell's, and the table's text (ADR-056 point 12)
        resolved = self.marks(marks)
        if resolved:
            entry["marks"] = resolved
        return entry

    def formula(self, math: Tag) -> list[dict[str, Any]]:
        """A math block (_formula): its TeX (`notation` tex), else its text as shown (`notation` text); the page's
        MathML in `mathml` (within its bound: bounded, whether or not the formula is shown); an inline element's mark
        around it on all of its text."""
        text, notation = _formula(math)
        if not text:
            return []
        mathml = self.mathml(math)
        attrs: dict[str, Any] = {"notation": notation, "marks": _spanning(self.around, text)}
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
            first = SRCSET_FIRST.match(str(img.get("srcset") or img.get("data-srcset") or ""))
            source = _url(self.base, first[1].rstrip(","), ("http", "https")) if first else None
        if source:
            attrs["src"] = source
        block = self.block("image", img, "", attrs)
        self.images[id(img)] = block
        return block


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


def _published(value: str) -> str | None:
    """`value` if it is an RFC 3339 date-time that exists, as ADR-054 checks one (moment_bound), else None."""
    try:
        moment_bound(value)
    except ValueError:
        return None
    return value


def extract(html: str, url: str, xhtml: bool = False) -> dict[str, Any]:
    """The page at `url` as blocks, with its title, language, author, publication time and what cleaning removed and
    folded (see the module's docstring); `xhtml`: the page is XHTML (application/xhtml+xml), read as XML reads it: a
    CDATA section is text, a <pre>'s first newline is kept (a blank line before the code: step 0 drops it)."""
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 4 * DOM_DEPTH + 1000))  # a block per element, nested
    # U+0000 as U+FFFD, before parsing: the HTML tokenizer writes it so in tag names, attributes, comments and raw text,
    # and replaced, not left out, it joins nothing into a tag or a character reference (ADR-058 point 4); a version's
    # jsonb cannot hold it
    soup = BeautifulSoup(html.replace("\x00", "\ufffd"), "html.parser")
    if xhtml:  # XML: a CDATA section is text, as written (in HTML it is a comment)
        for section in [node for node in soup.descendants if isinstance(node, CData)]:
            section.replace_with(NavigableString(str(section)))
    title_tag = next((t for t in soup.find_all("title") if t.find_parent("svg") is None), None)
    html_tag = soup.find("html")
    language = str(html_tag.get("lang") or "").strip() if isinstance(html_tag, Tag) else ""
    # the first <base> with an address that is the page's: not in a template (no part of the document), a noscript
    # (text, as a browser running scripts reads it), svg or math (no HTML element there)
    base_tag = next((tag for tag in soup.find_all("base", href=True) if tag.find_parent(NOT_THE_PAGE) is None), None)
    base = (_url(url, base_tag.get("href"), ("http", "https")) if isinstance(base_tag, Tag) else None) or url
    author = _meta(soup, "name", "author")
    published = _published(_meta(soup, "property", "article:published_time"))
    title = _collapsed(title_tag.get_text()) if title_tag else ""
    if not xhtml:  # the HTML parser's rule; an XML parser keeps a <pre>'s first newline
        _pre_newlines(soup)
    _unnest(soup)
    _bounded(soup)  # as a browser builds the page: <p>x<p>y… are not nested
    cleaner = _Cleaner(soup, base)
    cleaner.code_first()
    cleaner.drop()
    cleaner.formulas()
    cleaner.tables()
    root = _root(soup, cleaner.data, cleaner.cells, cleaner.pres, cleaner.written, cleaner.held)
    cleaner.bounded(root)
    # the body the page names its main, an inline element in a list (around its items, or loose in it) with nothing
    # but inline elements between: read as the list's own, its items and what is not in one as the list reads them,
    # its mark on each, what is loose located at the marked element it is in, the body too (review R1 F02, R2 F01,
    # R2 F02, R3 F01)
    holder = next((node for node in root.parents if not _flows(node)), None) if _flows(root) else None
    listed = holder if holder is not None and holder.name in ("ul", "ol") else None
    between: list[Tag] = []  # the inline elements between the list and the body, innermost first
    for node in root.parents if listed is not None else ():
        if node is listed:
            break
        between.append(node)
    for node in reversed([root, *root.parents]):  # the body in a link, or a link itself: its mark is on its blocks
        kind = _written_mark(node) if node.name not in BLOCKS else None
        if kind is not None:
            cleaner.around.append(kind)
        # the body the page names its main in a heading (_root): its text is the heading's, but in a block that is no
        # container in it (a quote, a list, a figure, a table that holds data), as _Cleaner.of reads it (review R1 F01)
        own = node.name in OWN_BLOCKS and (node.name != "table" or id(node) in cleaner.data)
        cleaner.level = HEADINGS.get(node.name, None if own else cleaner.level)
    if listed is not None:
        marked = [node for node in reversed([root, *between]) if _written_mark(node) is not None]
        blocks = cleaner.list_of(listed, list(root.children), marked)
    else:
        blocks = cleaner.blocks_of(root.children, root)
    _number(blocks)
    if not title:
        title = next((b["text"] for b in _preorder(blocks) if b["type"] == "heading"), "") or url
    return {
        "title": title[:TITLE_MAX],
        "language": language if len(language) <= 32 and LANGUAGE.fullmatch(language) else "",
        "author": author[:AUTHOR_MAX] or None,
        "published_at": published,
        "blocks": blocks,
        "report": {
            "removed": cleaner.removed,
            "removed_more": cleaner.more,
            "folded": [b["id"] for b in _preorder(blocks) if b["attrs"].get("folded")],
        },
    }
