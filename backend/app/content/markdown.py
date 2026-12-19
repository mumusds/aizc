"""Markdown as blocks (T007 slice 11, ADR-064; docs/10 section 6): an AI-written article's original (ADR-039), later
an uploaded Markdown file (T033).

Deterministic, no model; run in the parsing child (child.py, entry `markdown`). The Markdown is rendered to HTML by
markdown-it-py's js-default preset (CommonMark; tables and strikethrough on; bare addresses not made links, no
typographic replacements), put in a page that holds only its title and an <article>, and cleaned into blocks by
extract.extract (ADR-056, ADR-057) with no address of its own: a relative link or image is no address (its text is
kept), an absolute http(s) one is. One set of rules makes blocks from HTML and from Markdown. Two changes to the preset
(ADR-064 point 1): raw HTML is recognised, each HTML block, inline tag and comment whole, and rendered as its text, so
nothing in it becomes an element and no Markdown in it is parsed; a footnote's definition ([^label]: text, not
CommonMark) is a paragraph of text, not the link reference CommonMark would read it as. Two more (review rounds 2
and 3): TeX between dollars is a formula, its TeX as written (not read as Markdown, its spaces not folded), and
display math (`$$` lines) is one block; a table row keeps the cells past its header's that the table rule drops, and a
table starts only where no other block does (review round 5: GFM reads a table's header from a paragraph's line; the
table rule, first in the preset, took a fence's, an HTML block's or display math's first line for one).

The parser skips what is nested deeper than its bound (maxNesting); a document with a token as deep as that bound less
one is refused instead, AST_LIMIT_EXCEEDED, before anything could be skipped. So is one whose tables have more cells in
all than an answer can hold (CELLS_MAX), as they are parsed, one for which the parser would make more tokens than the
child's memory holds (TOKENS_MAX), before each is made, and one whose HTML would be longer than a fetched page may be
(PAGE_MAX), as it is rendered. The input is {"title": str, "markdown": str} as UTF-8 JSON with each field once, each
string whole (no lone surrogate); anything else is MARKDOWN_INPUT.
"""

import html
import json
import re
from collections.abc import Sequence
from typing import Any, Literal

from markdown_it import MarkdownIt
from markdown_it.common.utils import escapeHtml, mdTrim
from markdown_it.parser_block import ParserBlock
from markdown_it.parser_inline import ParserInline
from markdown_it.renderer import RendererHTML, RendererProtocol
from markdown_it.rules_block import paragraph, reference, table
from markdown_it.rules_block.state_block import StateBlock
from markdown_it.rules_block.table import escapedSplit, getLine
from markdown_it.rules_inline import html_inline
from markdown_it.rules_inline.state_inline import StateInline
from markdown_it.token import Token
from markdown_it.utils import EnvType, OptionsDict

from app.content import extract
from app.content.canonical import LIMIT, Invalid
from app.content.child import SKELETON_MAX

INPUT = "MARKDOWN_INPUT"
FIELDS = frozenset({"title", "markdown"})
MATH = "math_tex"  # a formula's token (_math)
PAGE_MAX = 10 * 1024 * 1024  # the Markdown's HTML, in characters: a fetched page's bound once decoded (fetch.MAX_BODY)
# All tables' cells in a document, those filled in for a short row too: no more than an answer holds, each cell of a
# table of data at least CELL_SKELETON bytes of it outside its strings (extract, ADR-056 point 12; review round 5).
CELLS_MAX = SKELETON_MAX // extract.CELL_SKELETON
CELL_OPENS = frozenset({"th_open", "td_open"})
# The tokens the parser makes for a document (its blocks', its inline content's, an image's description's), counted
# before each is made (_made): each is a Python object of some 300 bytes, and 1,500,000 characters of nested empty
# quotes (98 `>` a line) make 2,940,000 of them, 966 MB to parse, past the child's memory before any HTML is counted.
# This repository's Markdown makes one for every 2 (tables of short cells) to 22 characters.
TOKENS_MAX = 1_000_000
SCRIPT_END = re.compile(r"</script|<!--", re.IGNORECASE)


def _footnote(state: StateBlock, start: int, end: int, silent: bool) -> bool:
    """A footnote's definition, `[^label]: text`, is a paragraph of text: read as the link reference CommonMark has it
    be, its text would be the address of the links to it, dropped as a relative one (R1-F01). Only where the reference
    rule would take the line (asked silent, it changes nothing); another link reference is read as before."""
    at = state.bMarks[start] + state.tShift[start]
    if not state.src.startswith("[^", at) or not reference(state, start, end, True):
        return False
    return silent or paragraph(state, start, end, False)


def _escaped(src: str, at: int) -> bool:
    """Whether the character at `at` is escaped: an odd run of backslashes before it."""
    run = at
    while run > 0 and src[run - 1] == "\\":
        run -= 1
    return (at - run) % 2 == 1


def _math(state: StateInline, silent: bool) -> bool:
    """TeX between dollars is a formula, its TeX as written (ADR-064 point 1, R2-F01, R3-F01 to R3-F03, R4-F01): read
    as Markdown, `*` would make emphasis and a backslash would escape the next character; as text, cleaning would fold
    its spaces. `$$…$$` to the next `$$`, display math. `$…$` when the opening `$` has no space and no digit after it
    (a price, `$5`, opens nothing) and the first unescaped `$` after it closes it: no space before it, no ASCII letter
    or digit after it, else there is no formula here (a closing `$` that is not valid is not looked past, so a scan
    ends at the next `$`). A formula of blank TeX, or one holding `</script` or `<!--` (no TeX does; they would end or
    change the script it is written as, _as_script), is text as written, its dollars with it: its closing ones open
    nothing. Raw HTML that begins between the dollars and ends past the closing one makes no formula of them, the
    blank or refused TeX's (R6-F01) and any other's alike (R7-F01: `$HOME。<span title="US$，![图](u)">` would end a
    formula in the attribute and read the tag's second half as Markdown, an image): the text is to where the HTML
    begins, the HTML raw HTML whole (_html_past)."""
    src, at, last = state.src, state.pos, state.posMax
    if src[at] != "$":
        return False
    display = src.startswith("$$", at)
    start = at + 2 if display else at + 1
    if display:
        close = src.find("$$", start, last)
        if close == -1:
            return False
        end = close + 2
    else:
        if start >= last or src[start].isspace() or src[start].isdigit():
            return False
        close = src.find("$", start, last)
        while close != -1 and _escaped(src, close):
            close = src.find("$", close + 1, last)
        after = src[close + 1] if close + 1 < last else ""
        if close == -1 or src[close - 1].isspace() or (after.isascii() and after.isalnum()):
            return False
        end = close + 1
    tex, html = src[start:close], _html_past(state, start, close)
    if html == -1 and tex.strip() and not SCRIPT_END.search(tex):
        if not silent:
            token = state.push(MATH, "script", 0)
            token.content, token.markup, token.meta = tex, src[at:start], {"display": display}
    else:
        end = end if html == -1 else html
        if not silent:
            state.push("text", "", 0).content = src[at:end]
    state.pos = end
    return True


def _html_past(state: StateInline, start: int, close: int) -> int:
    """Where raw HTML (an inline tag or comment, as the html_inline rule takes it) begins that starts between a
    formula's dollars (its TeX from `start`) and ends past its closing dollar (at `close`), or -1 (R6-F01, R7-F01):
    there is no formula, its text stops there, and the HTML is whole, as text (ADR-064 point 1);
    `$HOME。<!-- 标价为 US$，![图](u) -->` would otherwise end its text at `US$` and read the comment's second half as
    Markdown, an image, as would `$HOME。<span title="US$，![图](u)">` a formula. HTML that ends within the TeX is TeX,
    or text in what is no formula. The state's position is left where the search ended: the caller sets it."""
    src = state.src
    at = src.find("<", start, close)
    while at != -1:
        state.pos = at
        if html_inline(state, True):
            if state.pos > close:
                return at
            at = src.find("<", state.pos, close)
        else:
            at = src.find("<", at + 1, close)
    return -1


def _display_math(state: StateBlock, start: int, end: int, silent: bool) -> bool:
    """Display math, a line that begins with `$$` and the lines up to the first with `$$` again (no blank line between),
    is one paragraph, its formula read by _math (R2-F01): it ends a paragraph as a code fence does, and none of its
    lines starts a list, a quote or a heading. A line with both `$$` is left to its paragraph."""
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
    "the excess is ignored"), so their text was lost; here each is a cell of its own after the row's others. The
    cells are counted across the document as each table is made: the rule fills a short row with empty cells, up to
    65536 a table, so a short document can be made of more tokens than the child's memory holds, before any HTML is
    counted (R5-F02); past CELLS_MAX, Invalid(LIMIT). The rule's own tokens are counted as it makes them (_Block), a
    row's cells past the header's, and their tokens, before they are added (R6-F02: one row of 700,000 pipes)."""
    first = len(state.tokens)
    if not table(state, start, end, silent):
        return False
    tokens, at = state.tokens, first
    cells = state.env.get("cells", 0) + sum(token.type in CELL_OPENS for token in tokens[first:])
    if cells > CELLS_MAX:
        raise Invalid(LIMIT)
    while at < len(tokens):
        row = tokens[at].map
        if tokens[at].type == "tr_open" and row and row[0] > start + 1:  # a row of the body
            close = next(i for i in range(at, len(tokens)) if tokens[i].type == "tr_close")
            td_open, inline, td_close = tokens[at + 1 : at + 4]
            more = _cells(state, row[0])[(close - at - 1) // 3 :]
            cells += len(more)
            if cells > CELLS_MAX:
                raise Invalid(LIMIT)
            _made(state.env, 3 * len(more))
            tokens[close:close] = [
                made
                for text in more
                for made in (td_open.copy(attrs={}), inline.copy(content=mdTrim(text), children=[]), td_close.copy())
            ]
            at = close + 3 * len(more)
        at += 1
    state.env["cells"] = cells
    return True


def _as_text(self: RendererProtocol, tokens: Sequence[Token], index: int, options: OptionsDict, env: Any) -> str:
    """Raw HTML as its text: an inline tag or comment escaped where it stands, an HTML block a paragraph (R1-F02)."""
    token = tokens[index]
    written = escapeHtml(token.content)
    return written if token.type == "html_inline" else f"<p>{written}</p>\n"


def _as_script(self: RendererProtocol, tokens: Sequence[Token], index: int, options: OptionsDict, env: Any) -> str:
    """A formula as the TeX script extract makes math of (ADR-057): its TeX as written, display math with mode=display
    (a block where it stands); _math keeps out what would end the script."""
    token = tokens[index]
    kind = "math/tex; mode=display" if token.meta["display"] else "math/tex"
    return f'<span><script type="{kind}">{token.content}</script></span>'


class _Renderer(RendererHTML):
    """HTML as markdown-it renders it, but within a page's bound, PAGE_MAX, counted as each token is rendered: a
    reference link writes its address again each time it is used, so a short document could render to more than the
    child's memory holds; past the bound, Invalid(LIMIT) (ADR-064 point 4, R4-F04). A formula in an image's
    alternative text is its Markdown as written."""

    def _within(self, part: str, env: Any) -> str:
        env["written"] = env.get("written", 0) + len(part)
        if env["written"] > PAGE_MAX:
            raise Invalid(LIMIT)
        return part

    def render(self, tokens: Sequence[Token], options: OptionsDict, env: Any) -> str:
        written = []
        for index, token in enumerate(tokens):
            if token.type == "inline":
                if token.children:
                    written.append(self.renderInline(token.children, options, env))  # counted there
            elif token.type in self.rules:
                written.append(self._within(self.rules[token.type](tokens, index, options, env), env))
            else:
                written.append(self._within(self.renderToken(tokens, index, options, env), env))
        return "".join(written)

    def renderInline(self, tokens: Sequence[Token], options: OptionsDict, env: Any) -> str:
        written = []
        for index, token in enumerate(tokens):
            if token.type in self.rules:
                written.append(self._within(self.rules[token.type](tokens, index, options, env), env))
            else:
                written.append(self._within(self.renderToken(tokens, index, options, env), env))
        return "".join(written)

    def renderInlineAsText(self, tokens: Sequence[Token] | None, options: OptionsDict, env: Any) -> str:
        written = [
            f"{token.markup}{token.content}{token.markup}"
            if token.type == MATH
            else RendererHTML.renderInlineAsText(self, [token], options, env)
            for token in tokens or []
        ]
        return "".join(written)


PARSER = MarkdownIt("js-default", {"html": True}, renderer_cls=_Renderer)  # raw HTML recognised whole, as text


def _made(env: EnvType, tokens: int = 1) -> None:
    """Before `tokens` more are made: past TOKENS_MAX tokens made in all (env["made"]), the document is refused,
    Invalid(LIMIT) (ADR-064 point 4). Every token is counted once, as it is made: a block's, inline content's, an
    image's description's (parsed apart, into the image's children), the cells a table's row has past its header's."""
    made = env.get("made", 0) + tokens
    if made > TOKENS_MAX:
        raise Invalid(LIMIT)
    env["made"] = made


class _Block(StateBlock):
    """The block state, each token counted before it is made (_made): in a quote and a list item too, and in a table,
    which the table rule makes whole, a row at a time, before it returns (R6-F02: one column of 690,000 rows is
    1,380,000 characters and 3,450,000 tokens)."""

    def push(self, ttype: str, tag: str, nesting: Literal[-1, 0, 1]) -> Token:
        _made(self.env)
        return super().push(ttype, tag, nesting)


class _Inline(StateInline):
    """The inline state, each token counted before it is made (_made), its pending text's too: an image's description
    is parsed into a state of its own, its tokens counted as they are made, and trying the description (silent) makes
    none, so nothing is counted twice (R6-F03: the text's tokens before an image were counted again as its description
    was tried, and a document within the bound was refused)."""

    def pushPending(self) -> Token:
        _made(self.env)
        return super().pushPending()

    def push(self, ttype: str, tag: str, nesting: Literal[-1, 0, 1]) -> Token:
        if self.pending:
            self.pushPending()
        _made(self.env)
        return super().push(ttype, tag, nesting)


class _Blocks(ParserBlock):
    """The preset's block parser, its state a _Block."""

    def parse(self, src: str, md: MarkdownIt, env: EnvType, outTokens: list[Token]) -> list[Token] | None:
        if not src:
            return None
        state = _Block(src, md, env, outTokens)
        self.tokenize(state, state.line, state.lineMax)
        return state.tokens


class _Inlines(ParserInline):
    """The preset's inline parser, its state an _Inline."""

    def parse(self, src: str, md: MarkdownIt, env: EnvType, tokens: list[Token]) -> list[Token]:
        state = _Inline(src, md, env, tokens)
        self.tokenize(state)
        for rule in self.ruler2.getRules(""):
            rule(state)
        return state.tokens


# The tokens made, counted before each is (TOKENS_MAX): the preset's parsers, their states counting
_BLOCKS, _INLINES = _Blocks(), _Inlines()
_BLOCKS.ruler, _INLINES.ruler, _INLINES.ruler2 = PARSER.block.ruler, PARSER.inline.ruler, PARSER.inline.ruler2
PARSER.block, PARSER.inline = _BLOCKS, _INLINES
PARSER.block.ruler.before("reference", "footnote_text", _footnote)
# A table's header is a paragraph's line (GFM): tried after every block that starts on its own line (a fence, display
# math, an HTML block, a heading, a list, a quote), not first as in the preset (R5-F01).
PARSER.block.ruler.disable("table")
PARSER.block.ruler.before("lheading", "gfm_table", _table, {"alt": ["paragraph", "reference"]})
PARSER.block.ruler.before(
    "fence", "display_math", _display_math, {"alt": ["paragraph", "reference", "blockquote", "list"]}
)
PARSER.inline.ruler.before("escape", "math_text", _math)
PARSER.add_render_rule("html_block", _as_text)
PARSER.add_render_rule("html_inline", _as_text)
PARSER.add_render_rule(MATH, _as_script)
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
