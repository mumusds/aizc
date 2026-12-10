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
- DOCX (`file_docx`): its ZIP checked first from its central directory, nothing inflated (at most ZIP_ENTRIES_MAX
  entries, ZIP_TOTAL_MAX bytes inflated in all, each at most ZIP_RATIO_MAX times its compressed size, no name that is
  absolute or holds `..`); then Mammoth makes it HTML (no external file opened, no style map of the document's own:
  DOCX_STYLE_MAP), cleaned as an HTML file is. Its code is kept (J05, R2-09): a paragraph in one of CODE_STYLES, or
  whose every run is in a MONOSPACE font, is code, the paragraphs of a run of them one `pre`, a line each (empty ones
  too: Mammoth is told to keep empty paragraphs, which cleaning drops elsewhere), its spaces and tabs as written, so
  cleaning makes it a code block (T046); a table is Mammoth's, its merged cells colspan and rowspan (ADR-057). Its
  images are not kept: none is opened, and the item is warned PARTIAL_MEDIA when it had any.
- PDF (`file_pdf`): pypdf reads it (its own bounds on inflating and on objects). An encrypted one is PDF_ENCRYPTED;
  one none of whose pages holds a character that is neither white space nor NUL (one of no pages too) is PDF_NO_TEXT
  (a scan, most likely): any text at all is read, however little. Else each page's text (extract_text) is split into
  paragraphs at blank lines, the lines of one joined (directly where both sides are CJK, with a space otherwise), each
  paragraph's origin its page (`page:<n>`, from 1). Its layout is guessed: the item is warned CONTENT_REVIEW_REQUIRED.

The input is UTF-8, a BOM allowed (the upload took nothing else as text); anything else, or past the AST's bounds (a
block's text, the blocks in all), is refused with a fixed code and no content.
"""

import io
import re
import zipfile
from typing import Any, cast

from app.content import extract, markdown
from app.content.canonical import LIMIT, MAX_BLOCKS, Invalid, block_hash, walk

UNREADABLE = "FILE_UNREADABLE"
PDF_ENCRYPTED, PDF_NO_TEXT = "PDF_ENCRYPTED", "PDF_NO_TEXT"
PARTIAL_MEDIA, REVIEW = "PARTIAL_MEDIA", "CONTENT_REVIEW_REQUIRED"  # the item's warnings (docs/09 section 6)
ZIP_ENTRIES_MAX = 10_000
ZIP_TOTAL_MAX = 50 * 1024 * 1024
ZIP_RATIO_MAX = 100
# DOCX code (ADR-083 point 3, R2-09): the paragraph styles that are code, by name or by their usual ids, and the fonts
# a paragraph is code in when every run of it is (compared in lower case).
CODE_STYLES = ("Code", "Code Block", "Source Code", "HTML Preformatted")
MONOSPACE = frozenset(
    {"consolas", "courier", "courier new", "menlo", "monaco", "lucida console", "dejavu sans mono", "liberation mono",
     "source code pro", "fira code", "jetbrains mono", "cascadia code", "cascadia mono", "sf mono", "noto sans mono"}
)  # fmt: skip
DOCX_STYLE_MAP = "\n".join(
    f"{matcher} => pre:separator('\\n')"
    for name in CODE_STYLES
    for matcher in (f"p[style-name='{name}']", f"p.{name.replace(' ', '')}")
)
# CJK: the radicals, symbols and punctuation, kana, bopomofo, Hangul, the unified ideographs and their extensions,
# compatibility ideographs and forms, full-width forms. Lines of a paragraph meet with no space between two of these.
CJK = re.compile(
    "[\u2e80-\u2fdf\u3000-\u303f\u3040-\u30ff\u3100-\u312f\u3130-\u318f\u31a0-\u31ff\u3400-\u4dbf"
    "\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\ufe30-\ufe4f\uff00-\uffef\U00020000-\U0003ffff]"
)
BLANK = re.compile(r"\n[^\S\n]*\n")  # a line of white space alone, or none, between two lines
LINE = re.compile(r"\r\n|\r|\n")
NO_REPORT: dict[str, Any] = {"removed": [], "removed_more": 0, "folded": []}


def _text(data: bytes) -> str:
    """The file's text: UTF-8, its BOM dropped; U+0000 left out (a version's jsonb cannot hold it)."""
    try:
        return data.decode("utf-8-sig").replace("\x00", "")
    except UnicodeDecodeError:
        raise Invalid(UNREADABLE) from None


def _cleaned(page: str, by_content: bool = True) -> dict[str, Any]:
    """What extract.extract gives a page with no address, as an entry's answer: no title, no description; warned
    CONTENT_REVIEW_REQUIRED when a table of a Word file's held a table in a cell, read as that cell's text (R8-02)."""
    found = extract.extract(page, "", by_content)
    warnings = [REVIEW] if found.get("tables_in_cells") else []
    return {"language": found["language"], "author": found["author"], "published_at": found["published_at"],
            "blocks": found["blocks"], "report": found["report"], "warnings": warnings}  # fmt: skip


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


def zip_checked(data: bytes) -> None:
    """A DOCX's ZIP as its central directory has it, nothing inflated (see the module's docstring), or Invalid."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, EOFError):
        raise Invalid(UNREADABLE) from None
    if len(entries) > ZIP_ENTRIES_MAX or sum(entry.file_size for entry in entries) > ZIP_TOTAL_MAX:
        raise Invalid(UNREADABLE)
    for entry in entries:
        name = entry.filename.replace("\\", "/")
        if name.startswith("/") or re.match(r"[A-Za-z]:", name) or ".." in name.split("/"):
            raise Invalid(UNREADABLE)
        if entry.file_size > ZIP_RATIO_MAX * max(entry.compress_size, 1):
            raise Invalid(UNREADABLE)


def docx_file(data: bytes) -> dict[str, Any]:
    import mammoth

    zip_checked(data)
    images = 0

    def not_kept(image: Any) -> list[Any]:  # never opened: inside the file or outside it
        nonlocal images
        images += 1
        return []

    def code_font(paragraph: Any) -> Any:  # every run monospace: code, as a code style is
        runs = mammoth.transforms.get_descendants_of_type(paragraph, mammoth.documents.Run)
        if runs and all(run.font and run.font.lower() in MONOSPACE for run in runs):
            return paragraph.copy(style_id="Code", style_name="Code")
        return paragraph

    try:
        made = mammoth.convert_to_html(
            io.BytesIO(data), external_file_access=False, include_embedded_style_map=False, convert_image=not_kept,
            style_map=DOCX_STYLE_MAP, transform_document=mammoth.transforms.paragraph(code_font),
            ignore_empty_paragraphs=False,
        )  # fmt: skip
    except Exception:  # whatever Mammoth raises for a file it cannot read: answered with a fixed code, no content
        raise Invalid(UNREADABLE) from None
    # a Word table is data whatever its cells hold, long text, a heading (R3-03, R4-01) or a table, which is that
    # cell's text (R8-02); one cell still lays it out
    found = _cleaned(f"<html><body><article>{made.value}</article></body></html>", by_content=False)
    found["warnings"] = ([PARTIAL_MEDIA] if images else []) + found["warnings"]
    return found


def joined(lines: list[str]) -> str:
    """A paragraph's lines as one text: each stripped, those left empty dropped, two meeting directly where both sides
    are CJK, with a space otherwise."""
    text = ""
    for line in (line.strip() for line in lines):
        if line:
            text += line if not text or (CJK.match(text[-1]) and CJK.match(line[0])) else " " + line
    return text


def paragraphs(page: str) -> list[str]:
    """A page's text as paragraphs: split at blank lines, the lines of each joined."""
    lines = page.replace("\r\n", "\n").replace("\r", "\n")
    return [said for part in BLANK.split(lines) if (said := joined(part.split("\n")))]


def pdf_file(data: bytes) -> dict[str, Any]:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise Invalid(PDF_ENCRYPTED)
        pages = [page.extract_text() or "" for page in reader.pages]
    except Invalid:
        raise
    except Exception:  # whatever pypdf raises for a file it cannot read: answered with a fixed code, no content
        raise Invalid(UNREADABLE) from None
    if not any(text.replace("\x00", "").strip() for text in pages):  # nothing but white space (NUL is dropped)
        raise Invalid(PDF_NO_TEXT)
    blocks: list[dict[str, Any]] = []
    for n, page in enumerate(pages, start=1):
        for said in paragraphs(page.replace("\x00", "")):
            if len(blocks) >= MAX_BLOCKS or len(said) > extract.TEXT_MAX:
                raise Invalid(LIMIT)
            blocks.append({"type": "paragraph", "text": said, "attrs": {}, "children": [],
                           "origin": {"locator": f"page:{n}", "page": n}})  # fmt: skip
    numbered(blocks)
    return {"language": "", "author": None, "published_at": None, "blocks": blocks, "report": NO_REPORT,
            "warnings": [REVIEW]}  # fmt: skip


def numbered(blocks: list[dict[str, Any]]) -> None:
    """Ids in document order (b_1, b_2, …) and each block's hash, as extract gives a page's."""
    for n, found in enumerate(walk(blocks), start=1):
        block = cast(dict[str, Any], found)
        block["id"] = f"b_{n}"
        block["content_hash"] = block_hash(block)
