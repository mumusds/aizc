"""A content version as Markdown (T006 slice 11, ADR-072; docs/36 section 4, docs/10 section 2, docs/17): getContent's
`format=markdown`.

CommonMark, with GFM's tables and strikethrough. Deterministic, from the document alone, its work bounded by the
document's size:

- The title comes first as a level-1 heading, unless the first block shown is a heading with the same text (a line
  break in either, CRLF one too, read as a space).
- Blocks are separated by a blank line; the blocks a block holds follow it, whatever it is (code in a table, say). A
  block marked excluded (a suggestion to exclude, structure.HIDDEN) is left out with what is in it; a folded one is
  kept (folding is how the reader shows it).
- Text is escaped: the characters that could start inline syntax anywhere (ESCAPED, `!` among them: `![` begins an
  image), and those that could start a block at the start of a line (LINE_START: a table's delimiter row with `:`
  first too, R3-01), the line as written whole (a number from one piece, its `.` from the next); a line break (a
  carriage return too, as CommonMark reads one) in a paragraph is a hard break, written whole where a mark's edge is
  within a CRLF (R3-07).
- Marks: code as a code span (as many backticks as it needs); code spans that would touch are written as one (no
  Markdown sets two apart; in an HTML table one element, R4-01), and code is cut where another mark begins or ends in
  it, each piece within the marks of its range (a link, R1-09; any other, R3-03: code holds none; a formula's range is
  the formula's). Links: http,
  https and mailto only, else their text; a link in a link is its text; `&` escaped in the address.
  Deletions as ~~, or their text alone where ~~ would not be read as one (CommonMark's flanking: punctuation just
  inside, a letter or digit of the text just outside), within another deletion or where one ends (no reader tells
  `~~` within `~~` apart; GFM reads no run of more than two; `~~~` begins a line's fence). Superscripts and
  subscripts as <sup> and <sub>. TeX math between $, its TeX as the mark keeps it, or its text where $ would not hold it
  (content.markdown's rule: no digit first, no backslash before the closing $; in a link written, no bracket, R5-01), an
  ASCII letter or digit right after it as a character reference; in a GFM cell, one whose text is its TeX as written,
  white space an inline formula's would fold in it (display math's, R5-03) or that $ alone would not hold (a digit
  first, a backslash last: R6-02), between $$, which content.markdown reads to the next $$. Marks of the same range keep
  their order (a formula within the others, code within it: R4-05); they nest as their ranges do, at most MAX_NESTING
  deep (deeper ones are their text); one that crosses another's boundary is left out (its text kept), and one within a
  formula written between $ is not written.
- Headings: `#` to `######`; one of level 1 or 2 with a line break in it as a setext heading (its lines hard broken,
  its text's pipes as `&#124;`: a level 2 one's last line over `---` is a table's header if the table rule splits it
  into one cell, and then, a pipe of code or an address doing so, it is on one line, R3-02, and interrupts a paragraph
  as any heading on one line, R4-04), any other's line breaks as spaces (a mark's edge within a CRLF before it, R4-02).
- Code: fenced as written (docs/36 section 4: backticks, max(3, the longest run in it plus one)), with its language;
  code that ends with a line break (as content.markdown reads a fence; a carriage return too, R3-04) ends its last
  line with it, the closing fence
  right after (another would read back as an empty line more: the slice 11 port); code with none gets one (only a fence
  left open at the end reads so). TeX math the same, with the info string `math`; math as shown text is a paragraph.
  Neither fence can hold a mark (a link or a deletion of the whole block is not written).
- Lists: an item's text and the blocks that may each follow the line before them stay tight; an item with other
  blocks in it, or a list whose items hold paragraphs, is loose (a block first in an item with no text, or after a
  heading, a fence or a divider, need not interrupt a paragraph, R3-06). Blocks that
  would run together on lines next to each other make it loose too: two quotes, a table after a list or a table, any
  block after an HTML table; a quote before a table ends with an empty `>` line. Two lists one after the other take
  turns between `-` and `+` (`.` and `)`), so they stay two; a bullet list that starts a `-` item with no text takes
  `+` (three `-` on a line are a divider). A loose list of one item with one block in it has no blank line to write
  and reads back tight (R4-06).
- Tables: GFM when every cell is one (no span) and its code, as it is written (R4-03, R5-02: the code not written does
  not count; R6-01: the white space at a cell's edge only where the code written holds it; R8-01: told on the cell
  written whole, its white space kept; closing C-01: and as GFM writes it), fits a GFM cell (no line break in it, no
  white space at the cell's edges): each row as long as it is; a header row from the first row when it is all header
  cells, else an empty one; a pipe escaped, a line break as <br> (docs/17; the app's reader reads it back as its text,
  R4-07). Any other table as a safe HTML table (docs/10 section 2): its spans as attributes, its text escaped, its marks
  as code, a, del, sup and sub (nested and cut as text's), TeX math between $, code with a line break in it as pre (its
  line breaks as character references, so that the table stays one HTML block). Its caption a paragraph before it.
- Images: an archived one points at its original (getAsset's path); a missing one at its address when http(s), else
  its alt text alone; an excluded one is left out. Its caption, then its text (read from the image), each a paragraph
  after it.
"""

import html
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any
from urllib.parse import quote

from markdown_it.rules_block.table import escapedSplit

ESCAPED = frozenset("\\`*_[]<>#|~$&!")
# A list's marker, a setext underline, a table's delimiter row (`-`, or `:` first: R3-01; `|` is always escaped), a
# number's
LINE_START = re.compile(r"^([ \t]*)([+=:-]|[0-9]{1,9}(?=[.)]))")
NEWLINE = re.compile(r"\r\n|\r|\n")  # a line ending, as CommonMark reads one
SCHEMES = ("http://", "https://", "mailto:")
IMAGE_SCHEMES = ("http://", "https://")
URL_ESCAPES = {"(": "\\(", ")": "\\)", "|": "\\|", "&": "\\&", "\\": "%5C", "<": "%3C", ">": "%3E"}
UNSAFE_TEX = re.compile(r"\]\(|<[A-Za-z/!?]")  # a link, an image or HTML, to a reader that does not know $
FOLDED = re.compile(r"[ \t\n\f\r]+")  # white space an inline formula's text is folded at, to a space (extract.SPACE)
LANGUAGE = re.compile(r"[a-z0-9+#.-]{1,30}")  # set_code_language's pattern (contracts/structure_ops.schema.json)
MAX_START = 999_999_999  # an ordered list's number, as CommonMark reads it
READ = ("type", "href", "notation", "tex")  # what the export reads of a mark, besides its range (_valid)
MAX_NESTING = 32  # marks within marks written as such; deeper ones are their text (a bounded recursion)
ASSET = "/api/v1/assets/{}"
DIVIDER = "***"  # not a setext underline, and not read as a list's marker after `-` or `+`
MARKERS = (("- ", ". "), ("+ ", ") "))  # (bullet, after a number), in turns for lists one after the other

Block = Mapping[str, Any]


@dataclass(frozen=True)
class _Code:
    """Code, `text`[`start`:`end`], written once the pieces around it are known (code that touches code is one span);
    its text is read only then."""

    text: str
    start: int
    end: int


@dataclass(frozen=True)
class _Math:
    """A formula's TeX, written between $ once what follows it is known: content.markdown reads no formula whose
    closing $ an ASCII letter or digit follows, so such a character is written as a character reference (R2-06).
    `display`: between $$ (R5-03)."""

    tex: str
    display: bool = False


Piece = str | _Code | _Math


def _plain(text: str, *, cell: bool = False, bar: str = "\\|") -> str:
    """Text escaped, a pipe as `bar`; a line break hard (in a cell, <br>). A line's start is escaped once the line is
    whole (_line_starts)."""
    lines = (
        "".join(bar if c == "|" else "\\" + c if c in ESCAPED else c for c in line) for line in NEWLINE.split(text)
    )
    return ("<br>" if cell else "\\\n").join(lines)


def _start(found: re.Match[str]) -> str:
    return found[1] + "\\" + found[2] if not found[2][0].isdigit() else found[1] + found[2] + "\\"


def _line_starts(written: str, *, first: bool = True) -> str:
    """Each line of written inline Markdown escaped at its start where it could start a block (LINE_START), the line
    as a reader sees it: a number from one piece and its `.` from the next (a mark written as its text) are seen
    together (R2-05). Its line breaks are its hard breaks (code, addresses and TeX hold none). `first`: the first line
    begins a line too."""
    lines = written.split("\n")
    return "\n".join(LINE_START.sub(_start, line, count=1) if n or first else line for n, line in enumerate(lines))


def _url(href: Any, schemes: tuple[str, ...] = SCHEMES) -> str | None:
    """A link's address as a destination: of `schemes` only; its text read back as it is."""
    if not isinstance(href, str) or not href.lower().startswith(schemes):
        return None
    return "".join(URL_ESCAPES.get(c, c if c.isprintable() and not c.isspace() else quote(c)) for c in href)


def _ticks(text: str, least: int) -> str:
    """As many backticks as `text`'s longest run of them plus one, `least` at the least."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    return "`" * max(least, longest + 1)


def _loose(c: str) -> bool:
    """A character a delimiter run may stand next to and still open or close it whatever is on its other side
    (CommonMark's flanking): none (an edge), white space, punctuation or a symbol."""
    return c == "" or c.isspace() or unicodedata.category(c)[0] in "PS"


def _edge(pieces: list[Piece], at: int) -> str:
    """The first (`at` 0) or last (-1) character the pieces write; "" for none."""
    for piece in pieces if at == 0 else reversed(pieces):
        if isinstance(piece, _Code):
            return "`"
        if isinstance(piece, _Math):
            return "$"
        if piece:
            return piece[at]
    return ""


def _struck(shown: list[Piece], before: str, after: str) -> bool:
    """`~~` around `shown` is read as a deletion: what is just inside is not white space, and punctuation there has
    white space, punctuation or an edge just outside (`before`, `after`: the text's characters there)."""
    first, last = _edge(shown, 0), _edge(shown, -1)
    return (first != "" and not first.isspace() and not last.isspace()
            and (not _loose(first) or _loose(before)) and (not _loose(last) or _loose(after)))  # fmt: skip


def _tex(mark: Block, text: str) -> str | None:
    """A TeX formula's TeX as its mark keeps it (ADR-057 point 5; its text where it keeps none), the white space
    around it left out; None for a mark of another kind, or blank TeX."""
    if mark.get("type") != "math" or mark.get("notation") != "tex":
        return None
    tex = mark.get("tex")
    return (tex if isinstance(tex, str) else text[mark["start"] : mark["end"]]).strip() or None


def _dollars(tex: str, linked: bool, display: bool = False) -> bool:
    """TeX that reads back as written between $ (between $$ when `display`): no $, backtick, pipe (a cell's end) or
    line break; nothing a reader that does not know $ reads as a link, an image or HTML (UNSAFE_TEX), and in a link
    written (`linked`) no bracket, which with the link's own `](` would be one (R5-01: `[$n![a,b)$](u)` is an image).
    Between $ alone, also not a digit first (content.markdown: `$5` opens nothing) and no backslash escaping the closing
    $ (R2-06); content.markdown reads $$ to the next $$, whatever is first or last (R6-02: `$$2  x$$` in a GFM cell was
    its text, its white space folded when read back, _span)."""
    backslashes = len(tex) - len(tex.rstrip("\\"))
    return (not set(tex) & {"$", "`", "|", "\r", "\n", *("[]" if linked else "")} and not UNSAFE_TEX.search(tex)
            and (display or (not tex[0].isdigit() and backslashes % 2 == 0)))  # fmt: skip


def _span(mark: Block, text: str, inner: list[Block], cell: bool, linked: bool, depth: int, bar: str) -> list[Piece]:
    """A mark's text as the mark."""
    start, end = mark["start"], mark["end"]
    kind = mark.get("type")
    if kind == "code":  # a code span is one line (a line break in it reads as a space, _rendered)
        return [_Code(text, start, end)]
    tex = _tex(mark, text)
    if tex is not None:
        # in a cell, a formula whose text is its TeX as written between $$ where $ would fold its white space (R5-03)
        # or would not hold it (R6-02): read as display math, to the next $$, as written
        whole = cell and tex == text[start:end]
        if _dollars(tex, linked) and not (whole and FOLDED.sub(" ", tex) != tex):
            return [_Math(tex)]
        if whole and _dollars(tex, linked, display=True):
            return [_Math(tex, display=True)]
    url = _url(mark.get("href")) if kind == "link" and not linked else None
    shown = _marked(text, start, end, inner, cell, linked or url is not None, depth + 1, bar)
    if url:
        return ["[", *shown, f"]({url})"]
    if kind == "del" and _struck(shown, text[start - 1] if start else "", text[end] if end < len(text) else ""):
        return ["~~", *shown, "~~"]
    if kind in ("sup", "sub"):
        return [f"<{kind}>", *shown, f"</{kind}>"]
    return shown


def _marked(
    text: str, lo: int, hi: int, marks: list[Block], cell: bool, linked: bool, depth: int, bar: str = "\\|"
) -> list[Piece]:
    """text[lo:hi] with its marks, each within [lo, hi], in order (by start, the longest first): a mark's own are the
    ones after it that start before its end, those that end past it left out. At `depth` MAX_NESTING (the marks
    within as many) they are its text. A pipe in its text as `bar`."""
    if depth >= MAX_NESTING:
        marks = []
    out: list[Piece] = []
    pos, i = lo, 0
    while i < len(marks):
        mark, j = marks[i], i + 1
        while j < len(marks) and marks[j]["start"] < mark["end"]:
            j += 1
        nested = [other for other in marks[i + 1 : j] if other["end"] <= mark["end"]]
        out.append(_plain(text[pos : mark["start"]], cell=cell, bar=bar))
        out.extend(_span(mark, text, nested, cell, linked, depth, bar))
        pos, i = mark["end"], j
    out.append(_plain(text[pos:hi], cell=cell, bar=bar))
    return out


def _code_span(content: str, cell: bool) -> str:
    content = content.replace("|", "\\|") if cell else content
    ticks = _ticks(content, 1)
    pad = " " if content.strip(" ") and (content[0] in "` " or content[-1] in "` ") else ""
    return f"{ticks}{pad}{content}{pad}{ticks}"


def _rendered(pieces: list[Piece], cell: bool) -> str:
    """The pieces written, code that touches code as one span, an ASCII letter or digit right after a formula as a
    character reference."""
    out: list[str] = []
    code: str | None = None
    formula = False  # the last written is a formula
    for piece in pieces:
        if isinstance(piece, _Code):
            content = NEWLINE.sub(" ", piece.text[piece.start : piece.end])
            code = content if code is None else code + content
        elif piece:
            if code is not None:
                out.append(_code_span(code, cell))
                code, formula = None, False
            if isinstance(piece, _Math):
                dollars = "$$" if piece.display else "$"
                out.append(f"{dollars}{piece.tex}{dollars}")
                formula = True
                continue
            if formula and piece[0].isascii() and piece[0].isalnum():
                piece = f"&#{ord(piece[0])};{piece[1:]}"
            out.append(piece)
            formula = False
    if code is not None:
        out.append(_code_span(code, cell))
    return "".join(out)


def _valid(marks: Any, lo: int, hi: int) -> list[Block]:
    """The marks with a range, held within [lo, hi]; the empty ones left out. Each with what the export reads of it
    alone (READ): a mark's other keys are not copied again wherever it is cut or moved (R4-08: a code mark with many
    keys cut by many marks copied them all for each piece)."""
    return [{key: mark[key] for key in READ if key in mark}
            | {"start": max(mark["start"], lo), "end": min(mark["end"], hi)}
            for mark in (marks if isinstance(marks, list) else [])
            if isinstance(mark, Mapping) and isinstance(mark.get("start"), int) and isinstance(mark.get("end"), int)
            and max(mark["start"], lo) < min(mark["end"], hi)]  # fmt: skip


def _whole(text: str, marks: list[Block]) -> list[Block]:
    """The marks with an edge within a CRLF moved to its start, the empty ones then left out: a line break is written
    whole (R3-07: a CRLF a mark cut in two was two)."""

    def at(n: int) -> int:
        return n - 1 if n > 0 and text[n - 1 : n + 1] == "\r\n" else n

    moved = (dict(mark, start=at(mark["start"]), end=at(mark["end"])) for mark in marks)
    return [mark for mark in moved if mark["start"] < mark["end"]]


def _held(marks: list[Block], lo: int, hi: int) -> list[Block]:
    """The marks held within [lo, hi], the empty ones left out. `lo` and `hi` fall between no CR and its LF (the white
    space at the text's ends is taken out whole, a CRLF in it too), so a range held and then moved out of a CRLF
    (_whole) is the one moved and then held (R7-05)."""
    return [dict(mark, start=max(mark["start"], lo), end=min(mark["end"], hi))
            for mark in marks if max(mark["start"], lo) < min(mark["end"], hi)]  # fmt: skip


def _cut(marks: list[Block]) -> list[Block]:
    """Code that overlaps code before it left out (never written); the rest cut where another mark begins or ends in
    it (a link, R1-09; a deletion, a superscript or subscript, a formula, R3-03): code holds no mark, so each piece is
    written within the marks of its range (pieces that touch with nothing written between them are one span again,
    _rendered, _html_rendered). Sorted by start, the longest first; marks of the same range in their order, a formula
    after the others (R4-05: written between $, it holds no mark, so one of its range after it was not written) and
    code after it (R2-08)."""
    bounds = sorted({at for mark in marks if mark.get("type") != "code" for at in (mark["start"], mark["end"])})
    out, reach = [], -1
    for mark in sorted(marks, key=lambda mark: (mark["start"], -mark["end"])):
        if mark.get("type") != "code":
            out.append(mark)
        elif mark["start"] >= reach:
            reach = mark["end"]
            cuts = bounds[bisect_right(bounds, mark["start"]) : bisect_left(bounds, mark["end"])]
            out.extend(dict(mark, start=a, end=b) for a, b in pairwise([mark["start"], *cuts, mark["end"]]))
    out.sort(key=lambda mark: (mark["start"], -mark["end"], _inner(mark)))
    return out


def _inner(mark: Block) -> int:
    """Of marks of the same range, how far within the others `mark` is written (_cut): code 2, a formula 1."""
    kind = mark.get("type")
    return 2 if kind == "code" else 1 if kind == "math" else 0


def _apart(marks: list[Block]) -> list[Block]:
    """The marks without a deletion that begins within one before it (in _cut's order: the outer first) or where it
    ends, its text kept: Markdown cannot tell `~~` within `~~` apart (`~~a~~b~~c~~` is two deletions side by side), GFM
    reads no run of more than two (two that touch), and a line that begins with three is a fence's (R2-02)."""
    reach = -1  # where the last deletion kept ends
    out = []
    for mark in marks:
        if mark.get("type") == "del":
            if mark["start"] <= reach:
                continue
            reach = mark["end"]
        out.append(mark)
    return out


def _moved(text: str, marks: Any) -> list[Block]:
    """The marks with a range in `text` (_valid), moved out of its CRLFs (_whole)."""
    return _whole(text, _valid(marks, 0, len(text)))


def _edges(text: str) -> tuple[int, int]:
    """Where `text` begins and ends, the white space around it left out."""
    return len(text) - len(text.lstrip()), len(text.rstrip())


def _pieces(text: str, moved: list[Block], lo: int, hi: int, *, cell: bool = False, bar: str = "\\|") -> list[Piece]:
    """text[lo:hi] with its marks (_moved) as pieces: a block's (or a cell's) text, the white space around it left out
    (inline), or a cell written whole (_flat)."""
    return _marked(text, lo, hi, _apart(_cut(_held(moved, lo, hi))), cell, False, 0, bar)


def inline(text: str, marks: Any, *, cell: bool = False, bar: str = "\\|") -> str:
    """A block's (or a cell's) text with its marks, escaped (a pipe as `bar`); the white space around it left out."""
    lo, hi = _edges(text)
    return _line_starts(_rendered(_pieces(text, _moved(text, marks), lo, hi, cell=cell, bar=bar), cell))


def _fenced(content: str, info: str) -> str:
    fence = _ticks(content, 3)
    ended = "" if content.endswith(("\n", "\r")) else "\n"  # its last line, ended (a lone CR ends one too, R3-04)
    return f"{fence}{info}\n{content}{ended}{fence}" if content else f"{fence}{info}\n{fence}"


def _indented(body: str, prefix: str, first: str | None = None) -> str:
    """Each line of `body` after `prefix` (an empty line after the prefix stripped), the first after `first`; each
    line ends as it did, a carriage return as one (CommonMark reads it as a line's end, R2-01)."""
    lines, ends = NEWLINE.split(body), NEWLINE.findall(body)
    out = [(first if first is not None else prefix) + lines[0]]
    out.extend(end + ((prefix + line) if line else prefix.rstrip()) for end, line in zip(ends, lines[1:], strict=True))
    return "".join(out)


def _rows(attrs: Mapping[str, Any]) -> list[list[Block]] | None:
    """The table's rows of cells; None when `cells` is not rows of cells, or no row has one."""
    rows = attrs.get("cells")
    if not isinstance(rows, list) or not any(isinstance(row, list) and row for row in rows):
        return None
    if not all(isinstance(row, list) and all(isinstance(cell, Mapping) for cell in row) for row in rows):
        return None
    return rows


def _flat(cell: Block) -> bool:
    """A cell GFM can write: one cell (no span), its code with no line break and no white space at the cell's edges
    (which GFM leaves out), the code as inline writes it (R4-03: an edge within a CRLF at its start; R5-02: not code
    that overlaps code before it, within a formula written between $, or deeper than MAX_NESTING, none of which is
    written). Told on the cell written whole, its white space kept, and on the cell as GFM writes it, its white space
    left out: code written whole in that white space holds what GFM leaves out (R6-01: not code a formula over it
    holds; R8-01: `ab ` all code but a formula over `b` lost its last space to GFM, the piece that holds it not written
    with the white space left out), and code either writes takes the table to HTML, for the two may keep different code
    (closing C-01: of code that overlaps code the one that starts first is kept, and the white space left out may
    change which: ` ab`, a line break and `c` with code [0, 2) and [1, 5) and a formula over [0, 2) is no code whole,
    but `b`, the line break and `c` as GFM writes it, the line break folded). A formula over the cell's white space
    that only $$ holds (a digit first, an odd run of backslashes last: R6-02) is its text written whole, its range more
    than its TeX: its code then counts, and the table is HTML where GFM held it (`2a ` all code and all a formula, GFM's
    `$$2a$$`; HTML writes the formula by its own rule, `$2a$`, its code and its space not kept either: C-02). Each
    code's range is looked up among the cell's line breaks, found once, not read (R2-10); the cell's marks are taken
    and moved out of its CRLFs once for both."""
    if any(cell.get(name, 1) != 1 for name in ("colspan", "rowspan")):
        return False
    found = cell.get("text", "")
    text = found if isinstance(found, str) else str(found)
    lo, hi = _edges(text)
    breaks = [at for at, c in enumerate(text) if c in "\r\n"]
    moved = _moved(text, cell.get("marks"))
    codes = (piece for start, end in ((0, len(text)), (lo, hi))
             for piece in _pieces(text, moved, start, end, cell=True) if isinstance(piece, _Code))  # fmt: skip
    return all(lo <= code.start and code.end <= hi and bisect_left(breaks, code.start) == bisect_left(breaks, code.end)
               for code in codes)  # fmt: skip


def _gfm_rows(attrs: Mapping[str, Any]) -> list[list[Block]] | None:
    """The table's rows when GFM can write it (every cell _flat), else None."""
    rows = _rows(attrs)
    return rows if rows is not None and all(_flat(each) for row in rows for each in row) else None


def _gfm(rows: list[list[Block]]) -> str:
    def line(cells: list[str]) -> str:
        return "| " + " | ".join(cells) + " |"

    def cell(each: Block) -> str:
        return inline(str(each.get("text", "")), each.get("marks"), cell=True)

    first = rows[0]
    header = bool(first) and all(each.get("header") is True for each in first)
    head = [cell(each) for each in first] if header else [""] * max(len(row) for row in rows)
    body = rows[1:] if header else rows
    return "\n".join([line(head), line(["---"] * len(head)), *(line([cell(each) for each in row]) for row in body)])


def _html_text(text: str) -> str:
    return NEWLINE.sub("<br>", html.escape(text, quote=False))


def _html_span(mark: Block, text: str, inner: list[Block], linked: bool, depth: int) -> list[str | _Code]:
    """A mark's text as the mark, in HTML: code as a piece of its own, written once the pieces around it are known
    (_html_rendered)."""
    start, end = mark["start"], mark["end"]
    kind = mark.get("type")
    if kind == "code":
        return [_Code(text, start, end)]
    tex = _tex(mark, text)  # its TeX as the mark keeps it, as _span writes it (R2-07); HTML reads no Markdown in it
    if tex is not None and not set(tex) & {"$", "\r", "\n"}:
        return [f"${html.escape(tex, quote=False)}$"]
    href = mark.get("href") if kind == "link" and not linked and _url(mark.get("href")) else None
    shown = _html_marked(text, start, end, inner, linked or href is not None, depth + 1)
    if href is not None:
        address = "".join(c if c.isprintable() and not c.isspace() else quote(c) for c in href)
        return [f'<a href="{html.escape(address)}">', *shown, "</a>"]
    return [f"<{kind}>", *shown, f"</{kind}>"] if kind in ("del", "sup", "sub") else shown


def _html_marked(text: str, lo: int, hi: int, marks: list[Block], linked: bool, depth: int) -> list[str | _Code]:
    """text[lo:hi] with its marks as HTML, nested as _marked has them."""
    if depth >= MAX_NESTING:
        marks = []
    out: list[str | _Code] = []
    pos, i = lo, 0
    while i < len(marks):
        mark, j = marks[i], i + 1
        while j < len(marks) and marks[j]["start"] < mark["end"]:
            j += 1
        nested = [other for other in marks[i + 1 : j] if other["end"] <= mark["end"]]
        out.append(_html_text(text[pos : mark["start"]]))
        out.extend(_html_span(mark, text, nested, linked, depth))
        pos, i = mark["end"], j
    out.append(_html_text(text[pos:hi]))
    return out


def _html_code(code: str) -> str:
    """Code as `code`; with a line break in it as `pre`, its line breaks as character references (one HTML block)."""
    escaped = html.escape(code, quote=False)
    if not NEWLINE.search(escaped):
        return f"<code>{escaped}</code>"
    return "<pre><code>" + escaped.replace("\r", "&#13;").replace("\n", "&#10;") + "</code></pre>"


def _html_rendered(pieces: list[str | _Code]) -> str:
    """The pieces written, code that touches code as one element, as _rendered has it in Markdown (R4-01: code cut where
    a mark written as its text begins or ends in it was written as many elements, a `pre` among them)."""
    out: list[str] = []
    code: str | None = None
    for piece in pieces:
        if isinstance(piece, _Code):
            content = piece.text[piece.start : piece.end]
            code = content if code is None else code + content
        elif piece:
            if code is not None:
                out.append(_html_code(code))
                code = None
            out.append(piece)
    if code is not None:
        out.append(_html_code(code))
    return "".join(out)


def _html(rows: list[list[Block]]) -> str:
    """A safe HTML table (docs/10 section 2): one HTML block, no blank line in it."""
    lines = ["<table>"]
    for row in rows:
        cells = []
        for each in row:
            tag = "th" if each.get("header") is True else "td"
            spans = "".join(f' {name}="{value}"' for name in ("colspan", "rowspan")
                            if isinstance(value := each.get(name), int) and value > 1)  # fmt: skip
            text = str(each.get("text", ""))
            marks = _cut(_whole(text, _valid(each.get("marks"), 0, len(text))))  # as text's (R3-03, R3-07)
            cells.append(f"<{tag}{spans}>{_html_rendered(_html_marked(text, 0, len(text), marks, False, 0))}</{tag}>")
        lines.append("<tr>" + "".join(cells) + "</tr>")
    return "\n".join([*lines, "</table>"])


def _table(attrs: Mapping[str, Any], text: str) -> str:
    rows = _rows(attrs)
    if rows is None:
        return inline(text, None)
    flat = _gfm_rows(attrs)
    table = _gfm(flat) if flat is not None else _html(rows)
    caption = attrs.get("caption")
    return f"{inline(caption, None)}\n\n{table}" if isinstance(caption, str) and caption.strip() else table


def _image(attrs: Mapping[str, Any], text: str) -> str:
    """An archived image from its original; a missing one as a link to its address (docs/17: an image not archived is
    not loaded from elsewhere by default), else its alt text; an excluded one left out. Its caption and its text (read
    from it) after it."""
    state = attrs.get("image_state")
    if state == "excluded":
        return ""
    alt = inline(str(attrs.get("alt", "")), None)
    if state == "archived" and isinstance(attrs.get("artifact_id"), str):
        shown = f"![{alt}]({ASSET.format(attrs['artifact_id'])})"
    else:
        url = _url(attrs.get("src"), IMAGE_SCHEMES)
        address = _line_starts(_plain(str(attrs.get("src"))), first=False)
        shown = f"[{alt or address}]({url})" if url else alt
    caption = attrs.get("caption")
    parts = (shown, inline(caption, None) if isinstance(caption, str) else "", inline(text, attrs.get("marks")))
    return "\n\n".join(part for part in parts if part)


def _setext(attrs: Mapping[str, Any], text: str) -> str | None:
    """A heading as a setext heading, when it is written as one, else None: of level 1 or 2, a line break in its text
    (its lines hard broken, its text's pipes as references, R3-02); not a level 2 one whose last line, a pipe of code
    or an address in it, over `---` would be a table's header (it is on one line, as any other)."""
    level = attrs.get("level")
    if not (isinstance(level, int) and 1 <= level <= 2 and NEWLINE.search(text.strip()) is not None):
        return None
    shown = inline(text, attrs.get("marks"), bar="&#124;")
    if level == 2 and _a_header(shown.rsplit("\n", 1)[-1]):
        return None
    return f"{shown}\n{'===' if level == 1 else '---'}"


def _starts_tight(block: Block, after_text: bool) -> bool:
    """`block` can be written on the line after the one before it with no blank line between and still start a block
    (a table, GFM or HTML, with no caption before it), and has no block of its own after it. `after_text`: that line
    may be a paragraph's, which CommonMark lets it interrupt only so: a list when its first item is not empty and,
    ordered, starts at 1; a heading not a setext one, whose lines the paragraph's would join (R2-04). After a heading,
    a fence or a divider no paragraph is open: any of them starts (R3-06)."""
    kind = block["type"]
    if kind not in ("list", "quote") and _shown(block["children"]):
        return False  # what it holds follows a blank line
    if kind == "list":
        ordered, start = block["attrs"].get("ordered") is True, block["attrs"].get("start", 1)
        items = _shown(block["children"])
        return bool(items) and (not after_text or ((not ordered or start == 1) and _writes(items[0])))
    if kind == "math":
        return bool(block["attrs"].get("notation") == "tex")  # fenced
    if kind == "table":
        caption = block["attrs"].get("caption")
        return _rows(block["attrs"]) is not None and not (isinstance(caption, str) and caption.strip())
    if kind == "heading":  # one written on one line interrupts a paragraph (R4-04: a level 2 one, R3-02's)
        return not after_text or _setext(block["attrs"], block["text"]) is None
    return kind in ("code", "divider", "quote")


def _writes(block: Block) -> bool:
    """Whether `block` writes anything where _blocks writes it (a list: a marker at least), found without writing it:
    a list's check of its first item stays as cheap as a walk of it, however deep its lists go."""
    kind, attrs = block["type"], block["attrs"]
    if kind == "list":
        return bool(_shown(block["children"]))
    if any(_writes(child) for child in _shown(block["children"])):
        return True
    if kind in ("code", "divider") or (kind == "math" and attrs.get("notation") == "tex"):
        return True
    if kind == "table" and _rows(attrs) is not None:
        return True
    if kind == "image":
        if attrs.get("image_state") == "excluded":
            return False
        if (attrs.get("image_state") == "archived" and isinstance(attrs.get("artifact_id"), str)) or _url(
            attrs.get("src"), IMAGE_SCHEMES
        ):
            return True
        caption = attrs.get("caption")  # or its text (read from it), as _image writes it (R3-05)
        return bool(str(attrs.get("alt", "")).strip() or (isinstance(caption, str) and caption.strip())
                    or block["text"].strip())  # fmt: skip
    return bool(block["text"].strip())


def _runs_on(a: Block, b: Block) -> bool:
    """`b` on the line after `a` would not start a block of its own (R2-03): two quotes are one; a table after a list
    is the list's text (a paragraph's lazy line), after a table its rows; whatever follows an HTML table is in its
    HTML block, which runs to a blank line. (A table after a quote is not: the quote ends with an empty `>` line.)"""
    first, then = a["type"], b["type"]
    if first == "table":
        return then == "table" or _gfm_rows(a["attrs"]) is None
    return bool(first == then == "quote" or (first == "list" and then == "table"))


def _tight(item: Block) -> bool:
    """An item written with no blank line in it: its text and then blocks that may each follow the line before them,
    none running on into the one before it. A block is after text (_starts_tight) when it is the first after the item's
    text, or after a quote, a list or a table (their last line may be a paragraph's, which a line that cannot interrupt
    one would continue); the first with no text before it, or one after a heading, a fence or a divider, is not (R3-06:
    a setext heading, or an ordered list from 3, may start there). Only the blocks that write something count: those
    that do not are not written."""
    if item["type"] != "list_item":
        return False
    children = [child for child in _shown(item["children"]) if _writes(child)]
    after = [bool(item["text"].strip()), *(a["type"] in ("quote", "list", "table") for a in children)]
    return (all(_starts_tight(child, after[n]) for n, child in enumerate(children))
            and not any(_runs_on(a, b) for a, b in pairwise(children)))  # fmt: skip


def _list(block: Block, turn: int) -> str:
    attrs = block["attrs"]
    ordered = attrs.get("ordered") is True
    start = attrs.get("start", 1)
    number = start if isinstance(start, int) and 0 <= start <= MAX_START else 1
    shown = _shown(block["children"])
    loose = not all(_tight(item) for item in shown)
    items = []
    for item in shown:
        marker = f"{number}{MARKERS[turn][1]}" if ordered else MARKERS[turn][0]
        number = min(number + 1, MAX_START)
        body = _item(item, loose, dashed=marker == "- ")
        items.append(_indented(body, " " * len(marker), marker) if body else marker.rstrip())
    return ("\n\n" if loose else "\n").join(items)


def _item(item: Block, loose: bool, *, dashed: bool = False) -> str:
    """An item's text and blocks; `dashed`: it is after a `-` (a bullet list first in it, with no text, takes `+`)."""
    if item["type"] != "list_item":
        return _blocks([item])
    text = inline(item["text"], item["attrs"].get("marks"))
    held = _blocks(item["children"], loose, after_dash=dashed and not text)
    return ("\n\n" if loose else "\n").join(part for part in (text, held) if part)


def _block(block: Block) -> str:
    kind, attrs, text = block["type"], block["attrs"], block["text"]
    if kind == "quote":
        body = "\n\n".join(part for part in (inline(text, attrs.get("marks")), _blocks(block["children"])) if part)
        return _indented(body, "> ") if body else ""
    if kind == "heading":
        own = _heading(attrs, text)
    elif kind == "code":
        language = attrs.get("language")
        info = language if isinstance(language, str) and LANGUAGE.fullmatch(language) else ""
        own = _fenced(str(attrs.get("raw_code", text)), info)
    elif kind == "math":
        own = _fenced(text, "math") if attrs.get("notation") == "tex" else inline(text, attrs.get("marks"))
    elif kind == "table":
        own = _table(attrs, text)
    elif kind == "image":
        own = _image(attrs, text)
    elif kind == "divider":
        own = DIVIDER
    else:  # a paragraph, a footnote, a list item out of a list
        own = inline(text, attrs.get("marks"))
    return "\n\n".join(part for part in (own, _blocks(block["children"])) if part)


def _one_line(text: str, marks: Any) -> tuple[str, list[Block]]:
    """`text` on one line, each line break a space (a CRLF one too, R2-12), its marks moved with what they mark, an
    edge within a CRLF to its start first, as inline has it (R4-02: a deletion to within one ended on its space)."""
    pairs = [found.start() for found in re.finditer("\r\n", text)]

    def moved(at: int) -> int:  # less one for each CRLF wholly before `at`
        return at - bisect_left(pairs, at - 1)

    return NEWLINE.sub(" ", text), [dict(mark, start=moved(mark["start"]), end=moved(mark["end"]))
                                    for mark in _whole(text, _valid(marks, 0, len(text)))]  # fmt: skip


def _a_header(line: str) -> bool:
    """`line` would be a table's header over a delimiter row of one cell (a level 2 setext heading's underline): it has
    a pipe, and the table rule splits it into one cell (markdown-it's escapedSplit; one leading and one trailing pipe
    make none)."""
    found = line.strip()
    if "|" not in found:
        return False
    cells = escapedSplit(found)
    if cells and cells[0] == "":
        cells.pop(0)
    if cells and cells[-1] == "":
        cells.pop()
    return len(cells) == 1


def _heading(attrs: Mapping[str, Any], text: str) -> str:
    level = attrs.get("level")
    if not (isinstance(level, int) and 1 <= level <= 6):
        return inline(text, attrs.get("marks"))
    setext = _setext(attrs, text)
    if setext is not None:
        return setext
    shown = inline(*_one_line(text, attrs.get("marks")))  # one line: its breaks as spaces, its marks kept
    return f"{'#' * level} {shown}" if shown else ""


def _shown(blocks: Sequence[Block]) -> list[Block]:
    return [block for block in blocks if block["attrs"].get("excluded") is not True]


def _blocks(blocks: Sequence[Block], loose: bool = True, *, after_dash: bool = False) -> str:
    """Blocks one after the other: a list right after a list of its kind takes the other markers (MARKERS); a bullet
    list first, `after_dash` (on the line of a `-` with nothing between), takes `+`. Not `loose` (an item's, on lines
    next to each other): a quote before a table ends with an empty `>` line, else the table's first line would be the
    quote's (R2-03)."""
    parts: list[str] = []
    last: tuple[bool, int] | None = (False, 0) if after_dash else None
    quoted = False  # the last part is a quote
    for block in _shown(blocks):
        if block["type"] == "list":
            ordered = block["attrs"].get("ordered") is True
            turn = 1 - last[1] if last is not None and last[0] == ordered else 0
            part = _list(block, turn)
            if part:
                parts.append(part)
                last, quoted = (ordered, turn), False
        elif part := _block(block):
            if quoted and not loose and block["type"] == "table":
                parts[-1] += "\n>"
            parts.append(part)
            last, quoted = None, block["type"] == "quote"
    return ("\n\n" if loose else "\n").join(parts)


def _same(a: str, b: str) -> bool:
    return NEWLINE.sub(" ", a).strip() == NEWLINE.sub(" ", b).strip()


def markdown(document: Mapping[str, Any]) -> str:
    """The document (a version's, checked when written) as Markdown, ending with a line break."""
    blocks = _shown(document["blocks"])
    title = str(document["title"])
    first = blocks[0] if blocks else None
    titled = first is not None and first["type"] == "heading" and _same(first["text"], title)
    body = _blocks(blocks)
    head = "" if titled or not title.strip() else f"# {inline(NEWLINE.sub(' ', title), None)}"
    return "\n\n".join(part for part in (head, body) if part) + "\n"
