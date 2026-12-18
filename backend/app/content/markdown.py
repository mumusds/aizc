"""Markdown as blocks (T007 slice 11, ADR-064; docs/10 section 6): an AI-written article's original (ADR-039), later
an uploaded Markdown file (T033).

Deterministic, no model; run in the parsing child (child.py, entry `markdown`). The Markdown is rendered to HTML by
markdown-it-py's js-default preset (CommonMark; tables and strikethrough on; bare addresses not made links, no
typographic replacements), put in a page that holds only its title and an <article>, and cleaned into blocks by
extract.extract (ADR-056, ADR-057) with no address of its own: a relative link or image is no address (its text is
kept), an absolute http(s) one is. One set of rules makes blocks from HTML and from Markdown. Two changes to the preset
(ADR-064 point 1): raw HTML is recognised, each HTML block, inline tag and comment whole, and rendered as its text, so
nothing in it becomes an element and no Markdown in it is parsed; a footnote's definition ([^label]: text, not
CommonMark) is a paragraph of text, not the link reference CommonMark would read it as. Two more (review round 2): TeX
between dollars is text as written, not read as Markdown, and display math (`$$` lines) is one paragraph; a table row
keeps the cells past its header's that the table rule drops.

The parser skips what is nested deeper than its bound (maxNesting); a document with a token as deep as that bound less
one is refused instead, AST_LIMIT_EXCEEDED, before anything could be skipped. The input is {"title": str, "markdown":
str} as UTF-8 JSON with each field once, each string whole (no lone surrogate); anything else is MARKDOWN_INPUT.
"""

import html
import json
from collections.abc import Sequence
from typing import Any

from markdown_it import MarkdownIt
from markdown_it.common.utils import escapeHtml, mdTrim
from markdown_it.renderer import RendererProtocol
from markdown_it.rules_block import paragraph, reference, table
from markdown_it.rules_block.state_block import StateBlock
from markdown_it.rules_block.table import escapedSplit, getLine
from markdown_it.rules_inline.state_inline import StateInline
from markdown_it.token import Token
from markdown_it.utils import OptionsDict

from app.content import extract
from app.content.canonical import LIMIT, Invalid

INPUT = "MARKDOWN_INPUT"
FIELDS = frozenset({"title", "markdown"})


def _footnote(state: StateBlock, start: int, end: int, silent: bool) -> bool:
    """A footnote's definition, `[^label]: text`, is a paragraph of text: read as the link reference CommonMark has it
    be, its text would be the address of the links to it, dropped as a relative one (R1-F01). Only where the reference
    rule would take the line (asked silent, it changes nothing); another link reference is read as before."""
    at = state.bMarks[start] + state.tShift[start]
    if not state.src.startswith("[^", at) or not reference(state, start, end, True):
        return False
    return silent or paragraph(state, start, end, False)


def _math(state: StateInline, silent: bool) -> bool:
    """TeX between dollars is text as written, not read as Markdown (ADR-064 point 1, R2-F01): read as Markdown, `*`
    would make emphasis and a backslash would escape the next character, so `$a*b*c$` lost its stars and `$\\{1,2\\}$`
    its backslashes. As pandoc has it: `$…$` when the opening `$` has no space after it and the closing one no space or
    backslash before it and no digit after it (`$5 and $6` is no math); `$$…$$` to the next `$$`."""
    src, at, last = state.src, state.pos, state.posMax
    if src[at] != "$":
        return False
    if src.startswith("$$", at):
        close = src.find("$$", at + 2, last)
        if close <= at + 2:  # none, or nothing between
            return False
        end = close + 2
    else:
        if at + 1 >= last or src[at + 1].isspace():
            return False
        close = at
        while True:
            close = src.find("$", close + 1, last)
            if close == -1:
                return False
            after = src[close + 1] if close + 1 < last else ""
            if not src[close - 1].isspace() and src[close - 1] != "\\" and not after.isdigit():
                break
        end = close + 1
    if not silent:
        state.push("text", "", 0).content = src[at:end]
    state.pos = end
    return True


def _display_math(state: StateBlock, start: int, end: int, silent: bool) -> bool:
    """Display math, a line that begins with `$$` and the lines up to the first with `$$` again (no blank line between),
    is one paragraph, read as text by _math (R2-F01): it ends a paragraph as a code fence does, and none of its lines
    starts a list, a quote or a heading. A line with both `$$` is left to its paragraph."""
    if state.is_code_block(start):
        return False
    at, stop = state.bMarks[start] + state.tShift[start], state.eMarks[start]
    if not state.src.startswith("$$", at) or state.src.find("$$", at + 2, stop) != -1:
        return False
    line = start + 1
    while line < end:
        first, last = state.bMarks[line] + state.tShift[line], state.eMarks[line]
        if first >= last or state.sCount[line] < state.blkIndent:  # a blank line, or its container ends: no math
            return False
        if state.src.find("$$", first, last) != -1:
            break
        line += 1
    else:
        return False
    if silent:
        return True
    state.line = line + 1
    state.push("paragraph_open", "p", 1).map = [start, state.line]
    inline = state.push("inline", "", 0)
    inline.content = state.getLines(start, state.line, state.blkIndent, False).strip()
    inline.map, inline.children = [start, state.line], []
    state.push("paragraph_close", "p", -1)
    return True


def _cells(state: StateBlock, line: int) -> list[str]:
    """A table row's cells as the table rule splits them (one leading and one trailing pipe make no cell)."""
    columns = escapedSplit(mdTrim(getLine(state, line)))
    if columns and columns[0] == "":
        columns.pop(0)
    if columns and columns[-1] == "":
        columns.pop()
    return columns


def _table(state: StateBlock, start: int, end: int, silent: bool) -> bool:
    """A GFM table whose rows keep all their cells (R2-F04): the table rule drops a row's cells past the header's (GFM:
    "the excess is ignored"), so their text was lost; here each is a cell of its own after the row's others."""
    first = len(state.tokens)
    if not table(state, start, end, silent):
        return False
    tokens, at = state.tokens, first
    while at < len(tokens):
        row = tokens[at].map
        if tokens[at].type == "tr_open" and row and row[0] > start + 1:  # a row of the body
            close = next(i for i in range(at, len(tokens)) if tokens[i].type == "tr_close")
            td_open, inline, td_close = tokens[at + 1 : at + 4]
            more = _cells(state, row[0])[(close - at - 1) // 3 :]
            tokens[close:close] = [
                made
                for text in more
                for made in (td_open.copy(attrs={}), inline.copy(content=mdTrim(text), children=[]), td_close.copy())
            ]
            at = close + 3 * len(more)
        at += 1
    return True


def _as_text(self: RendererProtocol, tokens: Sequence[Token], index: int, options: OptionsDict, env: Any) -> str:
    """Raw HTML as its text: an inline tag or comment escaped where it stands, an HTML block a paragraph (R1-F02)."""
    token = tokens[index]
    written = escapeHtml(token.content)
    return written if token.type == "html_inline" else f"<p>{written}</p>\n"


PARSER = MarkdownIt("js-default", {"html": True})  # recognised whole, rendered as text (_as_text)
PARSER.block.ruler.before("reference", "footnote_text", _footnote)
PARSER.block.ruler.at("table", _table, {"alt": ["paragraph", "reference"]})
PARSER.block.ruler.before(
    "fence", "display_math", _display_math, {"alt": ["paragraph", "reference", "blockquote", "list"]}
)
PARSER.inline.ruler.before("escape", "math_text", _math)
PARSER.add_render_rule("html_block", _as_text)
PARSER.add_render_rule("html_inline", _as_text)
NESTING: int = PARSER.options["maxNesting"]


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """An object with each field once (R1-F03: a field written twice was read as its last value, the first unchecked;
    NaN and Infinity, which Python reads and JSON has not, can only be a field's value, refused as not a string)."""
    given = dict(pairs)
    if len(given) != len(pairs):
        raise ValueError("a field twice")
    return given


def page(title: str, markdown: str) -> str:
    """The Markdown rendered, as the one <article> of a page titled `title`."""
    env: dict[str, Any] = {}
    tokens = PARSER.parse(markdown, env)
    if any(token.level >= NESTING - 1 for token in tokens):
        raise Invalid(LIMIT)
    body = PARSER.renderer.render(tokens, PARSER.options, env)
    return f"<html><head><title>{html.escape(title)}</title></head><body><article>{body}</article></body></html>"


def read(data: bytes) -> tuple[str, str]:
    """The title and the Markdown the input gives, or Invalid(MARKDOWN_INPUT)."""
    try:
        given = json.loads(data.decode("utf-8"), object_pairs_hook=_once)
    except (UnicodeDecodeError, ValueError, RecursionError):  # not UTF-8, not JSON, nested past Python's bound
        raise Invalid(INPUT) from None
    if not isinstance(given, dict) or given.keys() != FIELDS:
        raise Invalid(INPUT)
    title, markdown = given["title"], given["markdown"]
    if not isinstance(title, str) or not isinstance(markdown, str):
        raise Invalid(INPUT)
    try:
        title.encode("utf-8"), markdown.encode("utf-8")  # a lone surrogate is no text a version can hold
    except UnicodeEncodeError:
        raise Invalid(INPUT) from None
    return title, markdown


def blocks(data: bytes) -> dict[str, Any]:
    """The input's Markdown as extract.extract gives a page: its title, blocks and what cleaning folded."""
    title, markdown = read(data)
    return extract.extract(page(title, markdown), "")
