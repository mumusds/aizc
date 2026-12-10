"""Markdown as blocks (T007 slice 11, ADR-064; docs/10 section 6): an AI-written article's original (ADR-039), later
an uploaded Markdown file (T033).

Deterministic, no model; run in the parsing child (child.py, entry `markdown`). The Markdown is rendered to HTML by
markdown-it-py's js-default preset (CommonMark; raw HTML off, so a tag written in the Markdown is text; tables and
strikethrough on; bare addresses not made links, no typographic replacements), put in a page that holds only its title
and an <article>, and cleaned into blocks by extract.extract (ADR-056, ADR-057) with no address of its own: a relative
link or image is no address (its text is kept), an absolute http(s) one is. One set of rules makes blocks from HTML and
from Markdown.

The parser skips what is nested deeper than its bound (maxNesting); a document with a token as deep as that bound less
one is refused instead, AST_LIMIT_EXCEEDED, before anything could be skipped. The input is {"title": str, "markdown":
str} as UTF-8 JSON, each string whole (no lone surrogate); anything else is MARKDOWN_INPUT.
"""

import html
import json
from typing import Any

from markdown_it import MarkdownIt

from app.content import extract
from app.content.canonical import LIMIT, Invalid

PARSER = MarkdownIt("js-default")
NESTING: int = PARSER.options["maxNesting"]
INPUT = "MARKDOWN_INPUT"
FIELDS = frozenset({"title", "markdown"})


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
        given = json.loads(data.decode("utf-8"))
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
    """The input's Markdown as extract.extract gives a page: its title, blocks and what cleaning folded; no description
    (the page made of it has none of its own, only its title)."""
    title, markdown = read(data)
    found = extract.extract(page(title, markdown), "")
    del found["description"]
    return found
