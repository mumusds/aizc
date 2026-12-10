"""An upload's request body and its file's type (uploadAsset, ADR-083 point 1).

- The body is multipart/form-data, read as it arrives (Form.feed) by python-multipart's streaming parser (the one
  FastAPI and Starlette use; at most 8 header lines a part, 4224 bytes each with their syntax, its defaults; a
  boundary of at most 256 bytes): exactly one part named file, with a file name, and one named purpose, nothing
  else. Anything else (another part, one twice, a part with no name, no boundary, a body cut short or written wrong)
  is Malformed; a file past FILE_MAX_BYTES is TooLarge the moment it goes past, the rest not kept. The file is kept
  in memory (at most 25 MiB), never in a temporary file.
- The file's type is found from its bytes (sniff), never from its name or a declared type: a DOCX (a ZIP whose
  central directory names [Content_Types].xml and word/document.xml, read without inflating anything, at most
  MAX_ENTRIES entries), an old Word file (OLE2), a PDF (%PDF- first, or within its first 1024 bytes of a file that
  is no text), text (UTF-8, a BOM allowed, no NUL): HTML when it begins so, else by its name's extension HTML or
  Markdown, else plain text. Anything else is no type taken (None).
- A file name is kept as the part gave it, less any path and control characters, at most 255 characters
  (clean_name).
"""

import codecs
import io
import json
import struct
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path

from python_multipart.exceptions import FormParserError, MultipartParseError
from python_multipart.multipart import MultipartParser, parse_options_header

LIMITS = json.loads((Path(__file__).resolve().parent / "contracts/enums.json").read_text(encoding="utf-8"))["limits"]
FILE_MAX_BYTES: int = LIMITS["file_max_bytes"]  # 25 MiB
BODY_MAX_BYTES = FILE_MAX_BYTES + 64 * 1024  # the file and what frames it: the boundaries, each part's headers
PURPOSE_MAX_BYTES = 64
MAX_ENTRIES = 10_000  # a DOCX's ZIP entries
NAME_MAX = 255

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
DOC = "application/msword"
HTML, MARKDOWN, TEXT = "text/html", "text/markdown", "text/plain"
TYPES = frozenset({PDF, DOCX, DOC, HTML, MARKDOWN, TEXT})  # what an upload may be (createIngestion's asset_ids too)
# a document's title when its file has no name (ADR-083 point 2)
TYPE_NAMES = {PDF: "PDF", DOCX: "DOCX", DOC: "DOC", HTML: "HTML", MARKDOWN: "Markdown", TEXT: "TXT"}
BATCH_MAX_BYTES: int = LIMITS["batch_files_max_bytes"]  # the files of one save together, 100 MiB
OLE2 = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP = b"PK\x03\x04"
EOCD, EOCD64, LOCATOR = b"PK\x05\x06", b"PK\x06\x06", b"PK\x06\x07"
HTML_STARTS = (b"<!doctype html", b"<html")
EXTENSIONS = {".html": HTML, ".htm": HTML, ".md": MARKDOWN, ".markdown": MARKDOWN}


class Malformed(Exception):
    """422: the body is not the form uploadAsset takes; `field` is the one at fault."""

    def __init__(self, field: str) -> None:
        super().__init__(field)
        self.field = field


class TooLarge(Exception):
    """413: the body, or its file, is past its limit."""


@dataclass(frozen=True)
class Upload:
    data: bytes
    filename: str | None  # clean_name's: None when nothing is left of it
    purpose: str


def boundary_of(content_type: str | None) -> bytes:
    """The boundary of a multipart/form-data body, Malformed when it is no such body or names none."""
    kind, options = parse_options_header(content_type)
    boundary = options.get(b"boundary", b"")
    if kind != b"multipart/form-data" or not boundary:
        raise Malformed("body")
    return boundary


class Form:
    """One request body's parts, fed as they arrive; `finish` gives the upload once the body has ended whole."""

    def __init__(self, boundary: bytes) -> None:
        self.received = 0
        self.parts: dict[str, bytearray] = {}
        self.filename: str | None = None
        self.ended = False
        self._header: tuple[bytearray, bytearray] = (bytearray(), bytearray())
        self._headers: dict[str, bytes] = {}
        self._name: str | None = None
        try:
            self.parser = MultipartParser(
                boundary,
                {
                    "on_part_begin": self._begin,
                    "on_header_field": lambda data, start, end: self._header[0].extend(data[start:end]),
                    "on_header_value": lambda data, start, end: self._header[1].extend(data[start:end]),
                    "on_header_end": self._header_end,
                    "on_headers_finished": self._headers_finished,
                    "on_part_data": self._data,
                    "on_end": self._end,
                },
            )
        except FormParserError:  # a boundary longer than 256 bytes
            raise Malformed("body") from None

    def feed(self, chunk: bytes) -> None:
        self.received += len(chunk)
        if self.received > BODY_MAX_BYTES:
            raise TooLarge
        if self.ended:
            return  # the epilogue, after the last boundary: not looked at
        try:
            self.parser.write(chunk)
        except MultipartParseError:
            raise Malformed("body") from None

    def finish(self) -> Upload:
        if not self.ended:  # the parser does not check that the body ended with its last boundary
            raise Malformed("body")
        if "file" not in self.parts:
            raise Malformed("body.file")
        if "purpose" not in self.parts:
            raise Malformed("body.purpose")
        if not self.parts["file"]:
            raise Malformed("body.file")
        try:
            purpose = self.parts["purpose"].decode("utf-8")
        except UnicodeDecodeError:
            raise Malformed("body.purpose") from None
        return Upload(bytes(self.parts.pop("file")), self.filename, purpose)

    def _begin(self) -> None:
        self._headers, self._name = {}, None

    def _header_end(self) -> None:
        field, value = self._header
        self._headers[field.decode("latin-1").lower()] = bytes(value)
        self._header = (bytearray(), bytearray())

    def _headers_finished(self) -> None:
        kind, options = parse_options_header(self._headers.get("content-disposition"))
        name = options.get(b"name")
        if kind != b"form-data" or name not in (b"file", b"purpose") or name.decode() in self.parts:
            raise Malformed("body")
        self._name = name.decode()
        if self._name == "file":
            if b"filename" not in options:
                raise Malformed("body.file")
            self.filename = clean_name(options[b"filename"].decode("utf-8", errors="replace"))
        self.parts[self._name] = bytearray()

    def _data(self, data: bytes, start: int, end: int) -> None:
        if self._name is None:
            raise Malformed("body")
        kept = self.parts[self._name]
        if self._name == "file" and len(kept) + end - start > FILE_MAX_BYTES:
            raise TooLarge
        if self._name == "purpose" and len(kept) + end - start > PURPOSE_MAX_BYTES:
            raise Malformed("body.purpose")
        kept.extend(data[start:end])

    def _end(self) -> None:
        self.ended = True


def clean_name(raw: str) -> str | None:
    """The name less any path (what follows the last / or \\), less control characters, trimmed, at most NAME_MAX
    characters; None when nothing is left."""
    last = raw.replace("\\", "/").rsplit("/", 1)[-1]
    kept = "".join(c for c in last if unicodedata.category(c) != "Cc").strip()
    return kept[:NAME_MAX] or None


def sniff(data: bytes, filename: str | None) -> str | None:
    """The upload's type from its bytes (the name only tells HTML, Markdown and plain text apart once it is text);
    None for any other kind of file."""
    if data.startswith(PDF_HEAD):
        return PDF
    if data.startswith(ZIP):
        return DOCX if _docx(data) else None
    if data.startswith(OLE2):
        return DOC
    if _text(data):
        head = data.removeprefix(codecs.BOM_UTF8)[:1024].lstrip(b" \t\r\n\f").lower()
        if head.startswith(HTML_STARTS):
            return HTML
        return EXTENSIONS.get(Path(filename or "").suffix.lower(), TEXT)
    if PDF_HEAD in data[:1024]:  # a PDF reader takes a header anywhere in the first 1024 bytes
        return PDF
    return None


PDF_HEAD = b"%PDF-"


def _text(data: bytes) -> bool:
    """UTF-8 (a BOM allowed) with no NUL; decoded a piece at a time, so no copy of the whole is made."""
    if b"\x00" in data:
        return False
    decoder = codecs.getincrementaldecoder("utf-8")()
    view = memoryview(data)
    try:
        for at in range(0, len(data), 1024 * 1024):
            decoder.decode(view[at : at + 1024 * 1024])
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return False
    return True


def _entries(data: bytes) -> int | None:
    """How many entries the ZIP's central directory says it has (its ZIP64 record's count when it has one), read from
    its end record; None when there is no end record."""
    at = data.rfind(EOCD, max(0, len(data) - 22 - 0xFFFF))
    if at < 0 or len(data) < at + 22:
        return None
    (count,) = struct.unpack_from("<H", data, at + 10)
    locator = at - 20
    if locator >= 0 and data[locator : locator + 4] == LOCATOR:
        (record,) = struct.unpack_from("<Q", data, locator + 8)
        if record + 56 > len(data) or data[record : record + 4] != EOCD64:
            return None
        (count,) = struct.unpack_from("<Q", data, record + 32)
    return int(count)


def _docx(data: bytes) -> bool:
    """A ZIP of at most MAX_ENTRIES entries whose central directory names both parts every DOCX has. Nothing is
    inflated: only the names are read."""
    entries = _entries(data)
    if entries is None or entries > MAX_ENTRIES:
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
    except (zipfile.BadZipFile, ValueError, OSError, EOFError, struct.error):
        return False
    return len(names) <= MAX_ENTRIES and {"[Content_Types].xml", "word/document.xml"} <= names


def title_of(name: str | None, media_type: str) -> str:
    """A saved file's document title (ADR-083 point 2): its name less its last extension (a name that is all
    extension, as .bashrc, kept whole); with no name, or nothing but spaces left, its type's name."""
    stem = (name or "").strip()
    dot = stem.rfind(".")
    stem = stem[:dot].strip() if dot > 0 else stem
    return stem or TYPE_NAMES[media_type]
