"""A content version as Markdown (T006 slice 11, ADR-072; docs/36 section 4, docs/17): getContent's `format=markdown`.

CommonMark, with GFM's tables and strikethrough. Deterministic, from the document alone:

- The title comes first as a level-1 heading, unless the first block shown is a heading with the same text.
- Blocks are separated by a blank line. A block marked excluded (a suggestion to exclude, structure.HIDDEN) is left out
  with what is in it; a folded one is kept (folding is how the reader shows it).
- Text is escaped: the characters that could start inline syntax anywhere (ESCAPED), and those that could start a block
  at the start of a line (LINE_START); a line break in a paragraph is a hard break.
- Marks: code as a code span (as many backticks as it needs), links (http, https and mailto only; else their text; a
  link in a link is its text), deletions as ~~, superscripts and subscripts as <sup> and <sub>, TeX math between $.
  Marks nest as their ranges do; one that crosses another's boundary is left out (its text kept).
- Code: fenced as written (docs/36 section 4: backticks, max(3, the longest run in it plus one)), with its language;
  code that ends with a line break (as content.markdown reads a fence) ends its last line with it, the closing fence
  right after (another would read back as an empty line more: the slice 11 port).
  TeX math the same, with the info string `math`; math as shown text is a paragraph.
- Lists: an item's text and the lists in it stay tight; an item with other blocks in it, or a list whose items hold
  paragraphs, is loose. Two lists one after the other take turns between `-` and `+` (`.` and `)`), so they stay two.
- Tables: GFM, the cells' spans written as empty cells; a header row from the first row when it is all header cells,
  else an empty one; a pipe escaped, a line break as <br> (docs/17); its caption a paragraph before it.
- Images: an archived one points at its original (getAsset's path); a missing one at its address when http(s), else
  its alt text alone; an excluded one is left out. Its caption follows it as a paragraph.
"""

import re
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Any
from urllib.parse import quote

ESCAPED = frozenset("\\`*_[]<>#|~$&")
LINE_START = re.compile(r"^([ \t]*)([+=-]|[0-9]{1,9}(?=[.)]))")  # a list's marker, a setext underline, a number's
SCHEMES = ("http://", "https://", "mailto:")
URL_ESCAPES = {"(": "\\(", ")": "\\)", "|": "\\|", "\\": "%5C", "<": "%3C", ">": "%3E"}
LANGUAGE = re.compile(r"[a-z0-9+#.-]{1,30}")  # set_code_language's pattern (contracts/structure_ops.schema.json)
MAX_START = 999_999_999  # an ordered list's number, as CommonMark reads it
ASSET = "/api/v1/assets/{}"
DIVIDER = "***"  # not a setext underline, and not read as a list's marker after `-` or `+`
MARKERS = (("- ", ". "), ("+ ", ") "))  # (bullet, after a number), in turns for lists one after the other

Block = Mapping[str, Any]


def _plain(text: str, at_start: bool, *, cell: bool = False) -> str:
    """Text escaped; a line break hard (in a cell, <br>). `at_start`: the text begins a line."""
    lines = []
    for n, line in enumerate(text.split("\n")):
        escaped = "".join("\\" + c if c in ESCAPED else c for c in line)
        if at_start or n > 0:
            escaped = LINE_START.sub(lambda found: found[1] + "\\" + found[2] if not found[2][0].isdigit()
                                     else found[1] + found[2] + "\\", escaped, count=1)  # fmt: skip
        lines.append(escaped)
    return ("<br>" if cell else "\\\n").join(lines)


def _url(href: Any) -> str | None:
    """A link's address as a destination: http, https or mailto only; its text read back as it is."""
    if not isinstance(href, str) or not href.lower().startswith(SCHEMES):
        return None
    return "".join(URL_ESCAPES.get(c, c if c.isprintable() and not c.isspace() else quote(c)) for c in href)


def _ticks(text: str, least: int) -> str:
    """As many backticks as `text`'s longest run of them plus one, `least` at the least."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    return "`" * max(least, longest + 1)


def _span(mark: Block, text: str, inner: list[Block], cell: bool, linked: bool, at_start: bool) -> str:
    """A mark's text as the mark; `at_start`: it begins a line (a mark written as its text alone is escaped as such)."""
    start, end = mark["start"], mark["end"]
    kind = mark.get("type")
    raw = text[start:end].replace("\n", " ")  # a code span or math is one line (a line break in it reads as a space)
    if kind == "code":
        content = raw.replace("|", "\\|") if cell else raw
        ticks = _ticks(content, 1)
        pad = " " if content.strip(" ") and (content[0] in "` " or content[-1] in "` ") else ""
        return f"{ticks}{pad}{content}{pad}{ticks}"
    if kind == "math" and mark.get("notation") == "tex" and raw.strip() and not set(raw) & {"$", "`", "|"}:
        return f"${raw.strip()}$"
    url = _url(mark.get("href")) if kind == "link" and not linked else None
    bare = url is None and kind not in ("del", "sup", "sub")
    shown = _marked(text, start, end, inner, at_start and bare, cell, linked or url is not None)
    if url:
        return f"[{shown}]({url})"
    if kind == "del":
        return f"~~{shown}~~"
    if kind in ("sup", "sub"):
        return f"<{kind}>{shown}</{kind}>"
    return shown


def _marked(text: str, lo: int, hi: int, marks: list[Block], at_start: bool, cell: bool, linked: bool) -> str:
    """text[lo:hi] with its marks, each within [lo, hi], in order (by start, the longest first). `at_start`: `lo`
    begins a line."""

    def begins(at: int) -> bool:
        return at_start if at == lo else text[at - 1] == "\n"

    out, pos, rest = [], lo, marks
    while rest:
        mark, *rest = rest
        inside = [other for other in rest if other["start"] < mark["end"]]
        rest = [other for other in rest if other["start"] >= mark["end"]]
        out.append(_plain(text[pos : mark["start"]], begins(pos), cell=cell))
        nested = [other for other in inside if other["end"] <= mark["end"]]
        out.append(_span(mark, text, nested, cell, linked, begins(mark["start"])))
        pos = mark["end"]
    out.append(_plain(text[pos:hi], begins(pos), cell=cell))
    return "".join(out)


def inline(text: str, marks: Any, *, cell: bool = False) -> str:
    """A block's (or a cell's) text with its marks, escaped; the white space around it left out."""
    lo, hi = len(text) - len(text.lstrip()), len(text.rstrip())
    valid: list[Block] = [dict(mark, start=max(mark["start"], lo), end=min(mark["end"], hi))
             for mark in (marks if isinstance(marks, list) else [])
             if isinstance(mark, Mapping) and isinstance(mark.get("start"), int) and isinstance(mark.get("end"), int)
             and max(mark["start"], lo) < min(mark["end"], hi)]  # fmt: skip
    valid.sort(key=lambda mark: (mark["start"], -mark["end"]))
    return _marked(text, lo, hi, valid, True, cell, False)


def _fenced(content: str, info: str) -> str:
    fence = _ticks(content, 3)
    ended = "" if content.endswith("\n") else "\n"  # its last line, ended (none when it is empty)
    return f"{fence}{info}\n{content}{ended}{fence}" if content else f"{fence}{info}\n{fence}"


def _indented(body: str, prefix: str, first: str | None = None) -> str:
    """Each line of `body` after `prefix` (an empty line after the prefix stripped), the first after `first`."""
    lines = body.split("\n")
    head = (first if first is not None else prefix) + lines[0]
    return "\n".join([head, *((prefix + line) if line else prefix.rstrip() for line in lines[1:])])


def _cells(rows: Sequence[Any]) -> list[list[str]] | None:
    """The table's rows as a grid, spans written as empty cells; None when `cells` is not rows of cells."""
    grid: dict[tuple[int, int], str] = {}
    for r, row in enumerate(rows):
        if not isinstance(row, list) or not all(isinstance(cell, Mapping) for cell in row):
            return None
        c = 0
        for cell in row:
            while (r, c) in grid:
                c += 1
            across, down = cell.get("colspan", 1), cell.get("rowspan", 1)
            across = across if isinstance(across, int) and across > 0 else 1
            down = down if isinstance(down, int) and down > 0 else 1
            for dr in range(min(down, len(rows) - r)):
                for dc in range(across):
                    grid[(r + dr, c + dc)] = ""
            grid[(r, c)] = inline(str(cell.get("text", "")), cell.get("marks"), cell=True)
            c += across
    width = max((c for _, c in grid), default=-1) + 1
    return [[grid.get((r, c), "") for c in range(width)] for r in range(len(rows))]


def _table(attrs: Mapping[str, Any], text: str) -> str:
    rows = attrs.get("cells")
    grid = _cells(rows) if isinstance(rows, list) and rows else None
    if not grid or not grid[0]:
        return inline(text, None)
    first = rows[0] if isinstance(rows, list) else []
    header = all(isinstance(cell, Mapping) and cell.get("header") is True for cell in first)
    head, body = (grid[0], grid[1:]) if header else ([""] * len(grid[0]), grid)
    lines = ["| " + " | ".join(row) + " |" for row in [head, ["---"] * len(head), *body]]
    caption = attrs.get("caption")
    table = "\n".join(lines)
    return f"{inline(caption, None)}\n\n{table}" if isinstance(caption, str) and caption.strip() else table


def _image(attrs: Mapping[str, Any]) -> str:
    """An archived image from its original; a missing one as a link to its address (docs/17: an image not archived is
    not loaded from elsewhere by default), else its alt text; an excluded one left out."""
    state = attrs.get("image_state")
    if state == "excluded":
        return ""
    alt = inline(str(attrs.get("alt", "")), None)
    if state == "archived" and isinstance(attrs.get("artifact_id"), str):
        shown = f"![{alt}]({ASSET.format(attrs['artifact_id'])})"
    else:
        url = _url(attrs.get("src"))
        shown = f"[{alt or _plain(str(attrs.get('src')), False)}]({url})" if url else alt
    caption = attrs.get("caption")
    return "\n\n".join(part for part in (shown, inline(caption, None) if isinstance(caption, str) else "") if part)


def _starts_tight(block: Block) -> bool:
    """`block` can follow a line of text with no blank line between and still start a block (CommonMark: it may
    interrupt a paragraph; a list only when its first item is not empty and, ordered, starts at 1)."""
    if block["type"] == "list":
        ordered, start = block["attrs"].get("ordered") is True, block["attrs"].get("start", 1)
        items = _shown(block["children"])
        return bool(items) and (not ordered or start == 1) and bool(_item(items[0], False))
    if block["type"] == "math":
        return bool(block["attrs"].get("notation") == "tex")  # fenced
    return block["type"] in ("code", "heading", "divider", "quote")


def _tight(item: Block) -> bool:
    """An item written with no blank line in it: its text and then blocks that may each follow a line of text (two
    quotes one after the other would be read as one)."""
    children = _shown(item["children"])
    return (item["type"] == "list_item" and all(_starts_tight(child) for child in children)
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
        body = _item(item, loose)
        items.append(_indented(body, " " * len(marker), marker) if body else marker.rstrip())
    return ("\n\n" if loose else "\n").join(items)


def _item(item: Block, loose: bool) -> str:
    if item["type"] != "list_item":
        return _blocks([item])
    text = inline(item["text"], item["attrs"].get("marks"))
    return ("\n\n" if loose else "\n").join(part for part in (text, _blocks(item["children"], loose)) if part)


def _block(block: Block) -> str:
    kind, attrs, text = block["type"], block["attrs"], block["text"]
    if kind == "heading":
        level = attrs.get("level")
        shown = inline(text.replace("\n", " "), attrs.get("marks"))
        return f"{'#' * level} {shown}" if isinstance(level, int) and 1 <= level <= 6 and shown else shown
    if kind == "code":
        language = attrs.get("language")
        info = language if isinstance(language, str) and LANGUAGE.fullmatch(language) else ""
        return _fenced(str(attrs.get("raw_code", text)), info)
    if kind == "math":
        return _fenced(text, "math") if attrs.get("notation") == "tex" else inline(text, None)
    if kind == "table":
        return _table(attrs, text)
    if kind == "image":
        return _image(attrs)
    if kind == "divider":
        return DIVIDER
    if kind == "quote":
        body = "\n\n".join(part for part in (inline(text, attrs.get("marks")), _blocks(block["children"])) if part)
        return _indented(body, "> ") if body else ""
    shown = inline(text, attrs.get("marks"))  # a paragraph, a footnote, a list item out of a list
    return "\n\n".join(part for part in (shown, _blocks(block["children"])) if part)


def _shown(blocks: Sequence[Block]) -> list[Block]:
    return [block for block in blocks if block["attrs"].get("excluded") is not True]


def _blocks(blocks: Sequence[Block], loose: bool = True) -> str:
    """Blocks one after the other: a list right after a list of its kind takes the other markers (MARKERS)."""
    parts: list[str] = []
    last: tuple[bool, int] | None = None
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


def markdown(document: Mapping[str, Any]) -> str:
    """The document (a version's, checked when written) as Markdown, ending with a line break."""
    blocks = _shown(document["blocks"])
    title = str(document["title"]).replace("\n", " ")
    first = blocks[0] if blocks else None
    titled = first is not None and first["type"] == "heading" and first["text"].strip() == title.strip()
    body = _blocks(blocks)
    head = "" if titled or not title.strip() else f"# {inline(title, None)}"
    return "\n\n".join(part for part in (head, body) if part) + "\n"
