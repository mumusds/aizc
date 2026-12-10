"""An uploaded file's text as blocks (T033, ADR-083 point 3): run in the parsing child (child.py), one entry per kind of
file, the file's bytes as its input.

Deterministic, no model. Each gives the document's language, author, publication time, blocks and cleaning report
(what extract.extract gives a page, less its title and description: an uploaded document is titled by its file's name)
and the warnings its item takes (`warnings`):

- Markdown (`file_markdown`): rendered as markdown.page renders an AI-written article's, then cleaned (ADR-064).
- HTML (`file_html`): cleaned as a fetched page is (ADR-056), with no address of its own: a relative link or image is
  no address, an absolute http(s) one is kept as written (an image is never fetched for a document: app.imaging).
- Text (`file_text`): each line that is not blank a paragraph, its text with the line's ends stripped, in order; lines
  end at CR LF, LF or CR. Its origin is the line's number (`line:<n>`, from 1).

The input is UTF-8, a BOM allowed (the upload took nothing else as text); anything else, or past the AST's bounds (a
block's text, the blocks in all), is refused with a fixed code and no content.
"""

import re
from typing import Any, cast

from app.content import extract, markdown
from app.content.canonical import LIMIT, MAX_BLOCKS, Invalid, block_hash, walk

UNREADABLE = "FILE_UNREADABLE"
LINE = re.compile(r"\r\n|\r|\n")
NO_REPORT: dict[str, Any] = {"removed": [], "removed_more": 0, "folded": []}


def _text(data: bytes) -> str:
    """The file's text: UTF-8, its BOM dropped; U+0000 left out (a version's jsonb cannot hold it)."""
    try:
        return data.decode("utf-8-sig").replace("\x00", "")
    except UnicodeDecodeError:
        raise Invalid(UNREADABLE) from None


def _cleaned(page: str) -> dict[str, Any]:
    """What extract.extract gives a page with no address, as an entry's answer: no title, no description."""
    found = extract.extract(page, "")
    return {"language": found["language"], "author": found["author"], "published_at": found["published_at"],
            "blocks": found["blocks"], "report": found["report"], "warnings": []}  # fmt: skip


def markdown_file(data: bytes) -> dict[str, Any]:
    return _cleaned(markdown.page("", _text(data)))


def html_file(data: bytes) -> dict[str, Any]:
    return _cleaned(_text(data))


def text_file(data: bytes) -> dict[str, Any]:
    blocks: list[dict[str, Any]] = []
    for n, line in enumerate(LINE.split(_text(data)), start=1):
        said = line.strip()
        if not said:
            continue
        if len(blocks) >= MAX_BLOCKS or len(said) > extract.TEXT_MAX:
            raise Invalid(LIMIT)
        blocks.append({"type": "paragraph", "text": said, "attrs": {}, "children": [],
                       "origin": {"locator": f"line:{n}"}})  # fmt: skip
    numbered(blocks)
    return {"language": "", "author": None, "published_at": None, "blocks": blocks, "report": NO_REPORT,
            "warnings": []}  # fmt: skip


def numbered(blocks: list[dict[str, Any]]) -> None:
    """Ids in document order (b_1, b_2, …) and each block's hash, as extract gives a page's."""
    for n, found in enumerate(walk(blocks), start=1):
        block = cast(dict[str, Any], found)
        block["id"] = f"b_{n}"
        block["content_hash"] = block_hash(block)
