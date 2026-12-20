"""A content version as Markdown (T006 slice 11, ADR-072; docs/36 section 4, docs/10 section 2, docs/17): getContent's
`format=markdown`.

CommonMark, with GFM's tables and strikethrough. Deterministic, from the document alone, its work bounded by the
document's size:

- The title comes first as a level-1 heading, unless the first block shown is a heading with the same text (a line
  break in either read as a space).
- Blocks are separated by a blank line; the blocks a block holds follow it, whatever it is (code in a table, say). A
  block marked excluded (a suggestion to exclude, structure.HIDDEN) is left out with what is in it; a folded one is
  kept (folding is how the reader shows it).
- Text is escaped: the characters that could start inline syntax anywhere (ESCAPED, `!` among them: `![` begins an
  image), and those that could start a block at the start of a line (LINE_START); a line break (a carriage return too,
  as CommonMark reads one) in a paragraph is a hard break.
- Marks: code as a code span (as many backticks as it needs); code spans that would touch are written as one (no
  Markdown sets two apart), and code is cut where a link written as one begins or ends in it, the link around its
  part. Links: http, https and mailto only, else their text; a link in a link is its text; `&` escaped in the address.
  Deletions as ~~, or their text alone where ~~ would not be read as one (CommonMark's flanking: punctuation just
  inside, a letter or digit of the text just outside). Superscripts and subscripts as <sup> and <sub>. TeX math
  between $, its TeX as the mark keeps it, or its text where $ would not hold it. Marks nest as their ranges do, at
  most MAX_NESTING deep (deeper ones are their text); one that crosses another's boundary is left out (its text kept).
- Headings: `#` to `######`; one of level 1 or 2 with a line break in it as a setext heading (its lines hard broken),
  any other's line breaks as spaces.
- Code: fenced as written (docs/36 section 4: backticks, max(3, the longest run in it plus one)), with its language;
  code that ends with a line break (as content.markdown reads a fence) ends its last line with it, the closing fence
  right after (another would read back as an empty line more: the slice 11 port); code with none gets one (only a fence
  left open at the end reads so). TeX math the same, with the info string `math`; math as shown text is a paragraph.
- Lists: an item's text and the lists in it stay tight; an item with other blocks in it, or a list whose items hold
  paragraphs, is loose (an item with no text may start with any list). Two lists one after the other take turns
  between `-` and `+` (`.` and `)`), so they stay two; a bullet list that starts a `-` item with no text takes `+`
  (three `-` on a line are a divider).
- Tables: GFM when every cell is one (no span) and its code fits a GFM cell (no line break in it, no white space at
  the cell's edges): each row as long as it is; a header row from the first row when it is all header cells, else an
  empty one; a pipe escaped, a line break as <br> (docs/17). Any other table as a safe HTML table (docs/10 section 2):
  its spans as attributes, its text escaped, its marks as code, a, del, sup and sub, code with a line break in it as
  pre (its line breaks as character references, so that the table stays one HTML block). Its caption a paragraph
  before it.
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

ESCAPED = frozenset("\\`*_[]<>#|~$&!")
LINE_START = re.compile(r"^([ \t]*)([+=-]|[0-9]{1,9}(?=[.)]))")  # a list's marker, a setext underline, a number's
NEWLINE = re.compile(r"\r\n|\r|\n")  # a line ending, as CommonMark reads one
SCHEMES = ("http://", "https://", "mailto:")
IMAGE_SCHEMES = ("http://", "https://")
URL_ESCAPES = {"(": "\\(", ")": "\\)", "|": "\\|", "&": "\\&", "\\": "%5C", "<": "%3C", ">": "%3E"}
UNSAFE_TEX = re.compile(r"\]\(|<[A-Za-z/!?]")  # a link, an image or HTML, to a reader that does not know $
LANGUAGE = re.compile(r"[a-z0-9+#.-]{1,30}")  # set_code_language's pattern (contracts/structure_ops.schema.json)
MAX_START = 999_999_999  # an ordered list's number, as CommonMark reads it
MAX_NESTING = 32  # marks within marks written as such; deeper ones are their text (a bounded recursion)
ASSET = "/api/v1/assets/{}"
DIVIDER = "***"  # not a setext underline, and not read as a list's marker after `-` or `+`
MARKERS = (("- ", ". "), ("+ ", ") "))  # (bullet, after a number), in turns for lists one after the other

Block = Mapping[str, Any]


@dataclass(frozen=True)
class _Code:
    """A code span's text, written once the pieces around it are known (code that touches code is one span)."""

    content: str


Piece = str | _Code


def _plain(text: str, at_start: bool, *, cell: bool = False) -> str:
    """Text escaped; a line break hard (in a cell, <br>). `at_start`: the text begins a line."""
    lines = []
    for n, line in enumerate(NEWLINE.split(text)):
        escaped = "".join("\\" + c if c in ESCAPED else c for c in line)
        if at_start or n > 0:
            escaped = LINE_START.sub(lambda found: found[1] + "\\" + found[2] if not found[2][0].isdigit()
                                     else found[1] + found[2] + "\\", escaped, count=1)  # fmt: skip
        lines.append(escaped)
    return ("<br>" if cell else "\\\n").join(lines)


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
        if piece:
            return piece[at]
    return ""


def _struck(shown: list[Piece], before: str, after: str) -> bool:
    """`~~` around `shown` is read as a deletion: what is just inside is not white space, and punctuation there has
    white space, punctuation or an edge just outside (`before`, `after`: the text's characters there)."""
    first, last = _edge(shown, 0), _edge(shown, -1)
    return (first != "" and not first.isspace() and not last.isspace()
            and (not _loose(first) or _loose(before)) and (not _loose(last) or _loose(after)))  # fmt: skip


def _span(
    mark: Block, text: str, inner: list[Block], cell: bool, linked: bool, at_start: bool, depth: int
) -> list[Piece]:
    """A mark's text as the mark; `at_start`: it begins a line (a mark written as its text alone is escaped as such)."""
    start, end = mark["start"], mark["end"]
    kind = mark.get("type")
    if kind == "code":  # a code span is one line (a line break in it reads as a space)
        return [_Code(NEWLINE.sub(" ", text[start:end]))]
    if kind == "math" and mark.get("notation") == "tex":
        tex = mark.get("tex")
        tex = (tex if isinstance(tex, str) else text[start:end]).strip()
        if tex and not set(tex) & {"$", "`", "|", "\r", "\n"} and not UNSAFE_TEX.search(tex):
            return [f"${tex}$"]
    url = _url(mark.get("href")) if kind == "link" and not linked else None
    bare = url is None and kind not in ("sup", "sub")  # a deletion may be written as its text alone
    shown = _marked(text, start, end, inner, at_start and bare, cell, linked or url is not None, depth + 1)
    if url:
        return ["[", *shown, f"]({url})"]
    if kind == "del" and _struck(shown, text[start - 1] if start else "", text[end] if end < len(text) else ""):
        return ["~~", *shown, "~~"]
    if kind in ("sup", "sub"):
        return [f"<{kind}>", *shown, f"</{kind}>"]
    return shown


def _marked(
    text: str, lo: int, hi: int, marks: list[Block], at_start: bool, cell: bool, linked: bool, depth: int
) -> list[Piece]:
    """text[lo:hi] with its marks, each within [lo, hi], in order (by start, the longest first): a mark's own are the
    ones after it that start before its end, those that end past it left out. `at_start`: `lo` begins a line."""

    def begins(at: int) -> bool:
        return at_start if at == lo else text[at - 1] in "\r\n"

    if depth > MAX_NESTING:
        marks = []
    out: list[Piece] = []
    pos, i = lo, 0
    while i < len(marks):
        mark, j = marks[i], i + 1
        while j < len(marks) and marks[j]["start"] < mark["end"]:
            j += 1
        nested = [other for other in marks[i + 1 : j] if other["end"] <= mark["end"]]
        out.append(_plain(text[pos : mark["start"]], begins(pos), cell=cell))
        out.extend(_span(mark, text, nested, cell, linked, begins(mark["start"]), depth))
        pos, i = mark["end"], j
    out.append(_plain(text[pos:hi], begins(pos), cell=cell))
    return out


def _code_span(content: str, cell: bool) -> str:
    content = content.replace("|", "\\|") if cell else content
    ticks = _ticks(content, 1)
    pad = " " if content.strip(" ") and (content[0] in "` " or content[-1] in "` ") else ""
    return f"{ticks}{pad}{content}{pad}{ticks}"


def _rendered(pieces: list[Piece], cell: bool) -> str:
    """The pieces written, code that touches code as one span."""
    out: list[str] = []
    code: str | None = None
    for piece in pieces:
        if isinstance(piece, _Code):
            code = piece.content if code is None else code + piece.content
        elif piece:
            if code is not None:
                out.append(_code_span(code, cell))
                code = None
            out.append(piece)
    if code is not None:
        out.append(_code_span(code, cell))
    return "".join(out)


def _valid(marks: Any, lo: int, hi: int) -> list[Block]:
    """The marks with a range, held within [lo, hi]; the empty ones left out."""
    return [dict(mark, start=max(mark["start"], lo), end=min(mark["end"], hi))
            for mark in (marks if isinstance(marks, list) else [])
            if isinstance(mark, Mapping) and isinstance(mark.get("start"), int) and isinstance(mark.get("end"), int)
            and max(mark["start"], lo) < min(mark["end"], hi)]  # fmt: skip


def _cut(marks: list[Block]) -> list[Block]:
    """Code that overlaps code before it left out (never written); the rest cut where a link written as one begins or
    ends in it. Sorted by start, the longest first, a link before what has its range."""
    bounds = sorted({at for mark in marks if mark.get("type") == "link" and _url(mark.get("href"))
                     for at in (mark["start"], mark["end"])})  # fmt: skip
    out, reach = [], -1
    for mark in sorted(marks, key=lambda mark: (mark["start"], -mark["end"])):
        if mark.get("type") != "code":
            out.append(mark)
        elif mark["start"] >= reach:
            reach = mark["end"]
            cuts = bounds[bisect_right(bounds, mark["start"]) : bisect_left(bounds, mark["end"])]
            out.extend(dict(mark, start=a, end=b) for a, b in pairwise([mark["start"], *cuts, mark["end"]]))
    out.sort(key=lambda mark: (mark["start"], -mark["end"], mark.get("type") != "link"))
    return out


def inline(text: str, marks: Any, *, cell: bool = False) -> str:
    """A block's (or a cell's) text with its marks, escaped; the white space around it left out."""
    lo, hi = len(text) - len(text.lstrip()), len(text.rstrip())
    return _rendered(_marked(text, lo, hi, _cut(_valid(marks, lo, hi)), True, cell, False, 0), cell)


def _fenced(content: str, info: str) -> str:
    fence = _ticks(content, 3)
    ended = "" if content.endswith("\n") else "\n"  # its last line, ended (none when it is empty)
    return f"{fence}{info}\n{content}{ended}{fence}" if content else f"{fence}{info}\n{fence}"


def _indented(body: str, prefix: str, first: str | None = None) -> str:
    """Each line of `body` after `prefix` (an empty line after the prefix stripped), the first after `first`."""
    lines = body.split("\n")
    head = (first if first is not None else prefix) + lines[0]
    return "\n".join([head, *((prefix + line) if line else prefix.rstrip() for line in lines[1:])])


def _rows(attrs: Mapping[str, Any]) -> list[list[Block]] | None:
    """The table's rows of cells; None when `cells` is not rows of cells, or no row has one."""
    rows = attrs.get("cells")
    if not isinstance(rows, list) or not any(isinstance(row, list) and row for row in rows):
        return None
    if not all(isinstance(row, list) and all(isinstance(cell, Mapping) for cell in row) for row in rows):
        return None
    return rows


def _flat(cell: Block) -> bool:
    """A cell GFM can write: one cell (no span), its code with no line break and no white space at the cell's edges."""
    if any(cell.get(name, 1) != 1 for name in ("colspan", "rowspan")):
        return False
    text = str(cell.get("text", ""))
    lo, hi = len(text) - len(text.lstrip()), len(text.rstrip())
    return all(lo <= mark["start"] and mark["end"] <= hi and not NEWLINE.search(text[mark["start"] : mark["end"]])
               for mark in _valid(cell.get("marks"), 0, len(text)) if mark.get("type") == "code")  # fmt: skip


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


def _html_span(mark: Block, text: str, inner: list[Block], linked: bool, depth: int) -> str:
    start, end = mark["start"], mark["end"]
    kind = mark.get("type")
    if kind == "code":
        code = html.escape(text[start:end], quote=False)
        if not NEWLINE.search(code):
            return f"<code>{code}</code>"
        return "<pre><code>" + code.replace("\r", "&#13;").replace("\n", "&#10;") + "</code></pre>"
    href = mark.get("href") if kind == "link" and not linked and _url(mark.get("href")) else None
    shown = _html_marked(text, start, end, inner, linked or href is not None, depth + 1)
    if href is not None:
        address = "".join(c if c.isprintable() and not c.isspace() else quote(c) for c in href)
        return f'<a href="{html.escape(address)}">{shown}</a>'
    return f"<{kind}>{shown}</{kind}>" if kind in ("del", "sup", "sub") else shown


def _html_marked(text: str, lo: int, hi: int, marks: list[Block], linked: bool, depth: int) -> str:
    """text[lo:hi] with its marks as HTML, nested as _marked has them."""
    if depth > MAX_NESTING:
        marks = []
    out, pos, i = [], lo, 0
    while i < len(marks):
        mark, j = marks[i], i + 1
        while j < len(marks) and marks[j]["start"] < mark["end"]:
            j += 1
        nested = [other for other in marks[i + 1 : j] if other["end"] <= mark["end"]]
        out.append(_html_text(text[pos : mark["start"]]))
        out.append(_html_span(mark, text, nested, linked, depth))
        pos, i = mark["end"], j
    out.append(_html_text(text[pos:hi]))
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
            marks = _valid(each.get("marks"), 0, len(text))
            marks.sort(key=lambda mark: (mark["start"], -mark["end"], mark.get("type") != "link"))
            cells.append(f"<{tag}{spans}>{_html_marked(text, 0, len(text), marks, False, 0)}</{tag}>")
        lines.append("<tr>" + "".join(cells) + "</tr>")
    return "\n".join([*lines, "</table>"])


def _table(attrs: Mapping[str, Any], text: str) -> str:
    rows = _rows(attrs)
    if rows is None:
        return inline(text, None)
    table = _gfm(rows) if all(_flat(each) for row in rows for each in row) else _html(rows)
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
        shown = f"[{alt or _plain(str(attrs.get('src')), False)}]({url})" if url else alt
    caption = attrs.get("caption")
    parts = (shown, inline(caption, None) if isinstance(caption, str) else "", inline(text, attrs.get("marks")))
    return "\n\n".join(part for part in parts if part)


def _starts_tight(block: Block) -> bool:
    """`block` can follow a line of text with no blank line between and still start a block (CommonMark: it may
    interrupt a paragraph; a list only when its first item is not empty and, ordered, starts at 1; a table, GFM or
    HTML, with no caption before it), and has no block of its own after it."""
    kind = block["type"]
    if kind not in ("list", "quote") and _shown(block["children"]):
        return False  # what it holds follows a blank line
    if kind == "list":
        ordered, start = block["attrs"].get("ordered") is True, block["attrs"].get("start", 1)
        items = _shown(block["children"])
        return bool(items) and (not ordered or start == 1) and _writes(items[0])
    if kind == "math":
        return bool(block["attrs"].get("notation") == "tex")  # fenced
    if kind == "table":
        caption = block["attrs"].get("caption")
        return _rows(block["attrs"]) is not None and not (isinstance(caption, str) and caption.strip())
    return kind in ("code", "heading", "divider", "quote")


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
        caption = attrs.get("caption")
        return bool(str(attrs.get("alt", "")).strip() or (isinstance(caption, str) and caption.strip()))
    return bool(block["text"].strip())


def _tight(item: Block) -> bool:
    """An item written with no blank line in it: its text and then blocks that may each follow a line of text (two
    quotes one after the other would be read as one); with no text, its first block may be any list."""
    if item["type"] != "list_item":
        return False
    children = _shown(item["children"])
    texted = bool(item["text"].strip())
    return (all(_starts_tight(child) or (n == 0 and not texted and child["type"] == "list")
                for n, child in enumerate(children))
            and not any(a["type"] == b["type"] == "quote" for a, b in pairwise(children)))  # fmt: skip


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
        own = _fenced(text, "math") if attrs.get("notation") == "tex" else inline(text, None)
    elif kind == "table":
        own = _table(attrs, text)
    elif kind == "image":
        own = _image(attrs, text)
    elif kind == "divider":
        own = DIVIDER
    else:  # a paragraph, a footnote, a list item out of a list
        own = inline(text, attrs.get("marks"))
    return "\n\n".join(part for part in (own, _blocks(block["children"])) if part)


def _heading(attrs: Mapping[str, Any], text: str) -> str:
    level = attrs.get("level")
    if not (isinstance(level, int) and 1 <= level <= 6):
        return inline(text, attrs.get("marks"))
    if level <= 2 and NEWLINE.search(text.strip()):  # a setext heading keeps its lines, hard broken
        return f"{inline(text, attrs.get('marks'))}\n{'===' if level == 1 else '---'}"
    shown = inline(re.sub(r"[\r\n]", " ", text), attrs.get("marks"))  # one line: its breaks as spaces, its marks kept
    return f"{'#' * level} {shown}" if shown else ""


def _shown(blocks: Sequence[Block]) -> list[Block]:
    return [block for block in blocks if block["attrs"].get("excluded") is not True]


def _blocks(blocks: Sequence[Block], loose: bool = True, *, after_dash: bool = False) -> str:
    """Blocks one after the other: a list right after a list of its kind takes the other markers (MARKERS); a bullet
    list first, `after_dash` (on the line of a `-` with nothing between), takes `+`."""
    parts: list[str] = []
    last: tuple[bool, int] | None = (False, 0) if after_dash else None
    for block in _shown(blocks):
        if block["type"] == "list":
            ordered = block["attrs"].get("ordered") is True
            turn = 1 - last[1] if last is not None and last[0] == ordered else 0
            part = _list(block, turn)
            if part:
                parts.append(part)
                last = (ordered, turn)
        elif part := _block(block):
            parts.append(part)
            last = None
    return ("\n\n" if loose else "\n").join(parts)


def _same(a: str, b: str) -> bool:
    return re.sub(r"[\r\n]", " ", a).strip() == re.sub(r"[\r\n]", " ", b).strip()


def markdown(document: Mapping[str, Any]) -> str:
    """The document (a version's, checked when written) as Markdown, ending with a line break."""
    blocks = _shown(document["blocks"])
    title = str(document["title"])
    first = blocks[0] if blocks else None
    titled = first is not None and first["type"] == "heading" and _same(first["text"], title)
    body = _blocks(blocks)
    head = "" if titled or not title.strip() else f"# {inline(re.sub(r'[\r\n]', ' ', title), None)}"
    return "\n\n".join(part for part in (head, body) if part) + "\n"
