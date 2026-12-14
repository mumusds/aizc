"""Markdown as blocks (T007 slice 11, ADR-064; docs/10 section 6): an AI-written article's original (ADR-039), later
an uploaded Markdown file (T033).

Deterministic, no model; run in the parsing child (child.py, entry `markdown`). The Markdown is rendered to HTML by
markdown-it-py's js-default preset (CommonMark; tables and strikethrough on; bare addresses not made links, no
typographic replacements), put in a page that holds only its title and an <article>, and cleaned into blocks by
extract.extract (ADR-056, ADR-057) with no address of its own: a relative link or image is no address (its text is
kept), an absolute http(s) one is. One set of rules makes blocks from HTML and from Markdown. Two changes to the preset
(ADR-064 point 1): raw HTML is recognised, each HTML block, inline tag and comment whole, and rendered as its text, so
nothing in it becomes an element and no Markdown in it is parsed; a footnote's definition ([^label]: text, not
CommonMark) is a paragraph of text, not the link reference CommonMark would read it as.

The parser skips what is nested deeper than its bound (maxNesting); a document with a token as deep as that bound less
one is refused instead, AST_LIMIT_EXCEEDED, before anything could be skipped. The input is {"title": str, "markdown":
str} as UTF-8 JSON with each field once, each string whole (no lone surrogate); anything else is MARKDOWN_INPUT.
"""

import html
import json
from collections.abc import Sequence
from typing import Any

from markdown_it import MarkdownIt
from markdown_it.common.utils import escapeHtml
from markdown_it.renderer import RendererProtocol
from markdown_it.rules_block import paragraph, reference
from markdown_it.rules_block.state_block import StateBlock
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


def _as_text(self: RendererProtocol, tokens: Sequence[Token], index: int, options: OptionsDict, env: Any) -> str:
    """Raw HTML as its text: an inline tag or comment escaped where it stands, an HTML block a paragraph (R1-F02)."""
    token = tokens[index]
    written = escapeHtml(token.content)
    return written if token.type == "html_inline" else f"<p>{written}</p>\n"


PARSER = MarkdownIt("js-default", {"html": True})  # recognised whole, rendered as text (_as_text)
PARSER.block.ruler.before("reference", "footnote_text", _footnote)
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
