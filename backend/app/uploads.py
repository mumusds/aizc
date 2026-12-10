"""An upload's request body and its file's type (uploadAsset, ADR-083 point 1).

- The body is multipart/form-data, read as it arrives (Form.feed) by python-multipart's streaming parser (the one
  FastAPI and Starlette use; at most 8 header lines a part, 4224 bytes each with their syntax, its defaults; a
  boundary of at most 256 bytes): exactly one part named file, with a file name, and one named purpose, nothing
  else. Anything else (another part, one twice, a part with no name, no boundary, a body cut short or written wrong)
  is Malformed; a file past FILE_MAX_BYTES is TooLarge the moment it goes past, the rest not kept. The file is kept
  in memory (at most 25 MiB), never in a temporary file.
- The file's type is found from its bytes (sniff), never from its name or a declared type: a DOCX (a ZIP whose
  central directory, read entry by entry within bounds, names [Content_Types].xml and word/document.xml, the first
  of which, the one entry inflated, makes the second Word's main document), an old Word file (an OLE2 compound file
  whose directory holds a WordDocument stream), a PDF (%PDF- first, or within its first 1024 bytes of a file that is
  no text), text (UTF-8, a BOM allowed, no NUL): HTML when it begins so past white space, comments and processing
  instructions, however long (R5-04), else by its name's extension HTML or Markdown, else plain text; but text that
  is an SVG image (past its XML prolog, however long, its first element is svg) is an image, T048's (R3-06, R4-06),
  whatever its name; both read once by _markup.
  Anything else is no type taken (None).
- A file name is kept as the part gave it, less any path and control characters, at most 255 characters
  (clean_name).
"""

import codecs
import json
import re
import struct
import unicodedata
import zlib
from dataclasses import dataclass
from pathlib import Path

from python_multipart.exceptions import FormParserError, MultipartParseError
from python_multipart.multipart import MultipartParser, parse_options_header

LIMITS = json.loads((Path(__file__).resolve().parent / "contracts/enums.json").read_text(encoding="utf-8"))["limits"]
FILE_MAX_BYTES: int = LIMITS["file_max_bytes"]  # 25 MiB
BODY_MAX_BYTES = FILE_MAX_BYTES + 64 * 1024  # the file and what frames it: the boundaries, each part's headers
PURPOSE_MAX_BYTES = 64
MAX_ENTRIES = 10_000  # a DOCX's ZIP entries
CONTENT_TYPES_MAX = 1024 * 1024  # a DOCX's [Content_Types].xml, inflated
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
CENTRAL = b"PK\x01\x02"  # a central directory entry
WORD_MAIN = b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
OVERRIDE = re.compile(rb"<(?:[\w.-]+:)?Override\b([^>]*)>")
ATTRIBUTE = re.compile(rb"""([\w.:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
END_OF_CHAIN = 0xFFFFFFFE
STREAM = 2  # a directory entry's type: a stream
WORD_STREAM = "WordDocument\x00".encode("utf-16-le")  # its name as the entry has it, the NUL counted
HTML_STARTS = (b"<!doctype html", b"<html")  # what makes text an HTML page, any case, past its prolog (R5-04)
SVG_IMAGE = "image/svg+xml"  # what _markup calls an SVG image: never a type taken (T048's)
XML_SPACE = frozenset(b" \t\r\n\f")
DOCTYPE_MARK = re.compile(rb"[\[>\"']")  # what a doctype's end is looked for past: its subset, its literals
SUBSET_MARK = re.compile(rb"[\]\"']|<!--|<\?")  # what an internal subset's end is looked for past
SVG_ROOT = re.compile(rb"<(?:[A-Za-z_][\w.-]*:)?svg[\s/>]", re.IGNORECASE)  # svg, any namespace prefix, any case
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


def _markup(text: bytes) -> str | None:
    """What text's markup makes it, read once from the start however long its prolog is, no entity resolved: past
    white space, processing instructions (the XML declaration among them) and comments, a doctype html or an html
    element (HTML_STARTS) is an HTML page (R5-04); past a doctype too (with its internal subset), a first element svg
    (SVG_ROOT) is an SVG image (R4-06); anything else, or a prolog that does not end, is neither (None)."""
    at, end = 0, len(text)
    while True:
        while at < end and text[at] in XML_SPACE:
            at += 1
        if text.startswith(b"<?", at):
            at = _past(text, b"?>", at + 2)
        elif text.startswith(b"<!--", at):
            at = _past(text, b"-->", at + 4)
        elif text[at : at + len(HTML_STARTS[0])].lower().startswith(HTML_STARTS):
            return HTML
        elif text[at : at + 9].lower() == b"<!doctype":
            at = _doctype_end(text, at + 9)
        else:
            return SVG_IMAGE if SVG_ROOT.match(text, at) is not None else None
        if at < 0:
            return None


def _doctype_end(text: bytes, at: int) -> int:
    """Where text goes on past a doctype whose name starts at `at`: past its first > outside its quoted literals and
    its internal subset; -1 when it does not end."""
    while at >= 0:
        found = DOCTYPE_MARK.search(text, at)
        if found is None:
            return -1
        mark = found.group()
        if mark == b">":
            return found.end()
        at = _subset_end(text, found.end()) if mark == b"[" else _past(text, mark, found.end())
    return -1


def _subset_end(text: bytes, at: int) -> int:
    """Where text goes on past an internal subset that starts at `at`: past its ], its quoted literals, comments and
    processing instructions skipped whole; -1 when it does not end."""
    while at >= 0:
        found = SUBSET_MARK.search(text, at)
        if found is None:
            return -1
        mark = found.group()
        if mark == b"]":
            return found.end()
        at = _past(text, {b"<!--": b"-->", b"<?": b"?>"}.get(mark, mark), found.end())
    return -1


def _past(text: bytes, mark: bytes, start: int) -> int:
    """Where text goes on past the next `mark` from `start`; -1 when there is none (or start is -1)."""
    found = -1 if start < 0 else text.find(mark, start)
    return -1 if found < 0 else found + len(mark)


def sniff(data: bytes, filename: str | None) -> str | None:
    """The upload's type from its bytes (the name only tells HTML, Markdown and plain text apart once it is text);
    None for any other kind of file."""
    if data.startswith(PDF_HEAD):
        return PDF
    if data.startswith(ZIP):
        return DOCX if _docx(data) else None
    if data.startswith(OLE2):
        return DOC if _word_document(data) else None
    if _text(data):
        found = _markup(data.removeprefix(codecs.BOM_UTF8))
        if found == SVG_IMAGE:  # an image, not text (T048's)
            return None
        return found or EXTENSIONS.get(Path(filename or "").suffix.lower(), TEXT)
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


@dataclass(frozen=True)
class _Entry:
    """A central directory entry: its name, how it is stored, its two sizes and where its local header is."""

    name: bytes
    flags: int
    method: int
    compressed: int
    size: int
    offset: int


def _directory(data: bytes) -> list[_Entry] | None:
    """The ZIP's central directory, read entry by entry from where its end record (its ZIP64 record, when it has one)
    says it is, each entry's header and name alone: None when there is no end record, when it says there are more than
    MAX_ENTRIES entries (then nothing is read), or the moment what is read disagrees with it (an entry more than it
    counts, so never more than MAX_ENTRIES + 1; fewer; another size; past the file)."""
    at = data.rfind(EOCD, max(0, len(data) - 22 - 0xFFFF))
    if at < 0 or len(data) < at + 22:
        return None
    count, size, start = struct.unpack_from("<HII", data, at + 10)
    locator = at - 20
    if locator >= 0 and data[locator : locator + 4] == LOCATOR:
        (record,) = struct.unpack_from("<Q", data, locator + 8)
        if record + 56 > len(data) or data[record : record + 4] != EOCD64:
            return None
        count, size, start = struct.unpack_from("<QQQ", data, record + 32)
    if count > MAX_ENTRIES or start + size > at:
        return None
    entries: list[_Entry] = []
    here, end = start, start + size
    while here < end:
        if len(entries) == count or here + 46 > end or data[here : here + 4] != CENTRAL:
            return None
        flags, method = struct.unpack_from("<HH", data, here + 8)
        compressed, plain, name, extra, comment = struct.unpack_from("<IIHHH", data, here + 20)
        (offset,) = struct.unpack_from("<I", data, here + 42)
        after = here + 46 + name + extra + comment
        if after > end:
            return None
        entries.append(_Entry(data[here + 46 : here + 46 + name], flags, method, compressed, plain, offset))
        here = after
    return entries if len(entries) == count else None


def _inflated(data: bytes, entry: _Entry) -> bytes | None:
    """An entry's bytes from its local header, inflated to at most CONTENT_TYPES_MAX (as its directory entry says and
    as they come out): None past that, encrypted, stored another way, or not as its entry says."""
    if entry.flags & 1 or max(entry.compressed, entry.size) > CONTENT_TYPES_MAX:
        return None
    if entry.offset + 30 > len(data) or data[entry.offset : entry.offset + 4] != ZIP:
        return None
    name, extra = struct.unpack_from("<HH", data, entry.offset + 26)
    begin = entry.offset + 30 + name + extra
    stored = data[begin : begin + entry.compressed]
    if len(stored) != entry.compressed:
        return None
    if entry.method == 0:
        plain = stored
    elif entry.method == 8:
        try:
            plain = zlib.decompressobj(-15).decompress(stored, CONTENT_TYPES_MAX + 1)
        except zlib.error:
            return None
    else:
        return None
    return plain if len(plain) == entry.size else None


def _word_main(types: bytes) -> bool:
    """Whether [Content_Types].xml makes /word/document.xml Word's main document (an Override saying so); read as
    text, no XML parser run on it."""
    for found in OVERRIDE.finditer(types):
        named = {m[1]: m[2] if m[2] is not None else m[3] for m in ATTRIBUTE.finditer(found[1])}
        part, kind = (named.get(b"PartName") or b"").lower(), (named.get(b"ContentType") or b"").lower()
        if part == b"/word/document.xml" and kind == WORD_MAIN:  # both compared as OPC does, case aside
            return True
    return False


def _docx(data: bytes) -> bool:
    """A ZIP whose central directory (_directory) names both parts every DOCX has, its [Content_Types].xml, the one
    entry inflated, making word/document.xml Word's main document."""
    entries = _directory(data)
    if entries is None:
        return False
    named = {entry.name: entry for entry in entries}
    types = named.get(b"[Content_Types].xml")
    if types is None or b"word/document.xml" not in named:
        return False
    inflated = _inflated(data, types)
    return inflated is not None and _word_main(inflated)


def _word_document(data: bytes) -> bool:
    """An OLE2 compound file whose directory holds a stream named WordDocument: an old Word file (old Excel and
    PowerPoint files hold others). Its header, DIFAT, FAT and directory chain are read as the format has them; no
    sector is read past the file, and a chain that loops or leaves the file, or a FAT sector listed twice or past it
    (so more of them than the file has), ends the reading (False)."""
    if len(data) < 512:
        return False
    (shift,) = struct.unpack_from("<H", data, 30)
    if shift not in (9, 12):
        return False
    size = 1 << shift
    sectors = (len(data) - 1) // size  # the header is the first; a last sector may be short

    def sector(n: int) -> bytes:
        return data[(n + 1) * size : (n + 2) * size].ljust(size, b"\x00")

    fat_count, first_directory = struct.unpack_from("<II", data, 44)
    first_difat, difat_count = struct.unpack_from("<II", data, 68)
    fat_ids = list(struct.unpack_from("<109I", data, 76))
    seen: set[int] = set()
    at = first_difat
    for _ in range(difat_count):
        if at >= sectors or at in seen:
            return False
        seen.add(at)
        ids = struct.unpack(f"<{size // 4}I", sector(at))
        fat_ids.extend(ids[:-1])
        at = ids[-1]
    fat: list[int] = []
    for n in fat_ids[:fat_count]:
        if n >= sectors or n in seen:
            return False
        seen.add(n)
        if len(fat) < sectors:  # past that, enough to follow any chain within the file: no more read
            fat.extend(struct.unpack(f"<{size // 4}I", sector(n)))
    at, walked = first_directory, set()
    while at != END_OF_CHAIN:
        if at >= sectors or at >= len(fat) or at in walked:
            return False
        walked.add(at)
        block = sector(at)
        for entry in range(0, size, 128):
            (length,) = struct.unpack_from("<H", block, entry + 64)
            named = length == len(WORD_STREAM) and block[entry : entry + length] == WORD_STREAM
            if named and block[entry + 66] == STREAM:
                return True
        at = fat[at]
    return False


def title_of(name: str | None, media_type: str) -> str:
    """A saved file's document title (ADR-083 point 2): its name less its last extension (a name that is all
    extension, as .bashrc, kept whole); with no name, or nothing but spaces left, its type's name."""
    stem = (name or "").strip()
    dot = stem.rfind(".")
    stem = stem[:dot].strip() if dot > 0 else stem
    return stem or TYPE_NAMES[media_type]
