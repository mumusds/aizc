"""An upload's body and its file's type (T033, ADR-083 point 1): the form read as it arrives, exactly a file and a
purpose, its limits; the file's name kept less any path; the type found from the bytes, never from the name or a
declared type."""

import io
import struct
import zipfile
import zlib
from collections.abc import Callable, Iterator

import pytest
from compound_files import END, STORAGE, STREAM, WORD_FILE, compound

from app import uploads

B = b"XyZ-b0undary"


def part(name: str, value: bytes, filename: str | None = None, *headers: str) -> bytes:
    disposition = f'Content-Disposition: form-data; name="{name}"'
    if filename is not None:
        disposition += f'; filename="{filename}"'
    lines = "\r\n".join((disposition, *headers))
    return b"--" + B + b"\r\n" + lines.encode() + b"\r\n\r\n" + value + b"\r\n"


def body(*parts: bytes, end: bytes = b"--" + B + b"--\r\n") -> bytes:
    return b"".join(parts) + end


def form(data: bytes, pieces: int | None = None) -> uploads.Upload:
    """The body fed whole, or in pieces of the given size."""
    reading = uploads.Form(B)
    step = pieces or len(data) or 1
    for at in range(0, len(data), step):
        reading.feed(data[at : at + step])
    return reading.finish()


def malformed(data: bytes) -> str:
    with pytest.raises(uploads.Malformed) as raised:
        form(data)
    return raised.value.field


FILE = part("file", b"# notes\r\n\r\ntext", "notes.md", "Content-Type: application/x-evil")
PURPOSE = part("purpose", b"note")


@pytest.mark.parametrize("pieces", [None, 1, 7])
def test_a_file_and_its_purpose_are_read_however_the_body_comes(pieces: int | None) -> None:
    upload = form(body(PURPOSE, FILE), pieces)
    assert upload == uploads.Upload(b"# notes\r\n\r\ntext", "notes.md", "note")


def test_the_parts_may_come_in_either_order_and_after_the_end_nothing_is_looked_at() -> None:
    upload = form(body(FILE, PURPOSE, end=b"--" + B + b"--\r\nnot a part at all\r\n--" + B + b"\r\n"))
    assert (upload.filename, upload.purpose) == ("notes.md", "note")


@pytest.mark.parametrize(
    ("data", "field"),
    [
        (body(PURPOSE), "body.file"),
        (body(FILE), "body.purpose"),
        (body(PURPOSE, part("file", b"", "empty.txt")), "body.file"),
        (body(PURPOSE, part("file", b"text")), "body.file"),  # no file name
        (body(PURPOSE, FILE, part("other", b"x")), "body"),
        (body(PURPOSE, FILE, FILE), "body"),
        (body(PURPOSE, PURPOSE, FILE), "body"),
        (body(PURPOSE, b"--" + B + b"\r\nContent-Disposition: form-data\r\n\r\nx\r\n", FILE), "body"),  # no name
        (body(PURPOSE, b"--" + B + b'\r\nContent-Disposition: attachment; name="file"; filename="a"\r\n\r\nx\r\n'),
         "body"),
        (body(PURPOSE, b"--" + B + b"\r\nContent-Type: text/plain\r\n\r\nx\r\n", FILE), "body"),  # no disposition
        (body(PURPOSE, FILE)[:-30], "body"),  # cut short
        (body(PURPOSE, FILE, end=b""), "body"),  # no last boundary
        (b"--" + B + b"\r\nnot a header line\r\n\r\nx\r\n--" + B + b"--\r\n", "body"),
        (body(part("purpose", b"\xff\xfe"), FILE), "body.purpose"),  # not UTF-8
        (body(part("purpose", b"p" * (uploads.PURPOSE_MAX_BYTES + 1)), FILE), "body.purpose"),
    ],
)  # fmt: skip
def test_anything_but_one_file_with_a_name_and_one_purpose_is_malformed(data: bytes, field: str) -> None:
    assert malformed(data) == field


def test_a_purpose_at_its_limit_is_taken() -> None:
    purpose = "p" * uploads.PURPOSE_MAX_BYTES
    assert form(body(part("purpose", purpose.encode()), FILE)).purpose == purpose


def test_a_part_with_more_header_lines_than_the_parser_takes_is_malformed() -> None:
    many = [f"X-Header-{n}: {n}" for n in range(8)]
    assert form(body(PURPOSE, part("file", b"x", "a.txt", *many[:7]))).data == b"x"  # eight lines in all
    assert malformed(body(PURPOSE, part("file", b"x", "a.txt", *many))) == "body"


def test_a_header_line_longer_than_the_parser_takes_is_malformed() -> None:
    assert malformed(body(PURPOSE, part("file", b"x", "a.txt", "X-Long: " + "v" * 5000))) == "body"


def chunks(size: int, piece: int = 1024 * 1024) -> Iterator[bytes]:
    while size > 0:
        yield b"a" * min(piece, size)
        size -= piece


def test_a_file_at_its_limit_is_taken_and_one_byte_past_it_is_too_large_the_moment_it_goes_past() -> None:
    head = part("file", b"", "big.txt")[: -len(b"\r\n")]  # the part's headers, its bytes to follow
    reading = uploads.Form(B)
    reading.feed(part("purpose", b"note") + head)
    for piece in chunks(uploads.FILE_MAX_BYTES):
        reading.feed(piece)
    reading.feed(b"\r\n--" + B + b"--\r\n")
    assert len(reading.finish().data) == uploads.FILE_MAX_BYTES

    reading = uploads.Form(B)
    reading.feed(part("purpose", b"note") + head)
    for piece in chunks(uploads.FILE_MAX_BYTES):
        reading.feed(piece)
    with pytest.raises(uploads.TooLarge):
        reading.feed(b"a")


def test_a_body_past_its_limit_is_too_large_even_after_its_end() -> None:
    reading = uploads.Form(B)
    whole = body(PURPOSE, FILE)
    reading.feed(whole)
    reading.feed(b"x" * (uploads.BODY_MAX_BYTES - len(whole)))
    with pytest.raises(uploads.TooLarge):
        reading.feed(b"x")


@pytest.mark.parametrize(
    ("content_type", "boundary"),
    [
        ("multipart/form-data; boundary=XyZ", b"XyZ"),
        ('Multipart/Form-Data; boundary="a b:c"', b"a b:c"),
        ("multipart/form-data; charset=utf-8; boundary=----x", b"----x"),
    ],
)
def test_the_boundary_is_the_content_type_s(content_type: str, boundary: bytes) -> None:
    assert uploads.boundary_of(content_type) == boundary


@pytest.mark.parametrize(
    "content_type",
    [None, "", "multipart/form-data", 'multipart/form-data; boundary=""', "multipart/mixed; boundary=x",
     "application/json", "application/x-www-form-urlencoded; boundary=x"],
)  # fmt: skip
def test_a_body_that_is_no_form_with_a_boundary_is_malformed(content_type: str | None) -> None:
    with pytest.raises(uploads.Malformed) as raised:
        uploads.boundary_of(content_type)
    assert raised.value.field == "body"


def test_a_boundary_longer_than_the_parser_takes_is_malformed() -> None:
    uploads.Form(b"b" * 256)
    with pytest.raises(uploads.Malformed) as raised:
        uploads.Form(b"b" * 257)
    assert raised.value.field == "body"


@pytest.mark.parametrize(
    ("raw", "kept"),
    [
        ("notes.md", "notes.md"),
        ("C:\\Users\\me\\report.pdf", "report.pdf"),
        ("../../etc/passwd", "passwd"),
        ("a\x00b\x1f\x7fc.txt", "abc.txt"),
        ("  spaced name.txt  ", "spaced name.txt"),
        ("知藏 笔记.docx", "知藏 笔记.docx"),
        ("dir/", None),
        ("", None),
        ("\x01\x02", None),
    ],
)
def test_a_file_name_is_kept_less_its_path_and_control_characters(raw: str, kept: str | None) -> None:
    assert uploads.clean_name(raw) == kept


def test_a_file_name_is_cut_to_its_limit() -> None:
    assert uploads.clean_name("名" * 300) == "名" * uploads.NAME_MAX


# A DOCX, as a ZIP: [Content_Types].xml making /word/document.xml Word's main document.
TYPES_NS = b"http://schemas.openxmlformats.org/package/2006/content-types"


def types(*overrides: bytes, padding: int = 0) -> bytes:
    """A [Content_Types].xml of the given Override elements, `padding` spaces before its end."""
    return (
        b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="' + TYPES_NS + b'">'
        b'<Default Extension="xml" ContentType="application/xml"/>' + b"".join(overrides) + b" " * padding + b"</Types>"
    )


WORD = b'<Override PartName="/word/document.xml" ContentType="' + uploads.WORD_MAIN + b'"/>'


def zipped(entries: list[tuple[str, bytes]], method: int = zipfile.ZIP_DEFLATED) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=method) as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return buffer.getvalue()


def docx(content_types: bytes = types(WORD), *more: str, method: int = zipfile.ZIP_DEFLATED) -> bytes:
    parts = [("[Content_Types].xml", content_types), ("_rels/.rels", b"<x/>"), ("word/document.xml", b"<x/>")]
    return zipped([*parts, *((name, b"<x/>") for name in more)], method)


DOCX = docx()


def central(data: bytes, name: bytes) -> int:
    """Where the central directory entry of `name` begins."""
    at = data.find(uploads.CENTRAL)
    while at >= 0:
        (length,) = struct.unpack_from("<H", data, at + 28)
        if data[at + 46 : at + 46 + length] == name:
            return at
        at = data.find(uploads.CENTRAL, at + 4)
    raise AssertionError(name)


def patched(data: bytes, at: int, layout: str, *values: int) -> bytes:
    return data[:at] + struct.pack(layout, *values) + data[at + struct.calcsize(layout) :]


def in_end(data: bytes, offset: int, layout: str, *values: int) -> bytes:
    """The archive with its end record's field at `offset` changed."""
    return patched(data, data.rfind(uploads.EOCD) + offset, layout, *values)


def as_zip64(data: bytes) -> bytes:
    """The archive with a ZIP64 end record whose count is the entries' and an end record whose count says to look
    there (0xFFFF), as a writer does past 65535 entries."""
    at = data.rfind(uploads.EOCD)
    (count,) = struct.unpack_from("<H", data, at + 10)
    (directory_size, directory_at) = struct.unpack_from("<II", data, at + 12)
    record_at = at
    record = uploads.EOCD64 + struct.pack("<QHHIIQQQQ", 44, 45, 45, 0, 0, count, count, directory_size, directory_at)
    locator = uploads.LOCATOR + struct.pack("<IQI", 0, record_at, 1)
    end = data[at : at + 8] + struct.pack("<HH", 0xFFFF, 0xFFFF) + data[at + 12 :]
    return data[:at] + record + locator + end


DOC = compound(WORD_FILE)
SPREAD = compound([(f"stream {n}", STREAM) for n in range(6)] + [("WordDocument", STREAM)])  # two directory sectors


def in_fat(data: bytes, sector: int, value: int) -> bytes:
    """The 512-byte-sector file with the FAT entry of `sector` (its first FAT sector's) changed."""
    return patched(data, 512 + 4 * sector, "<I", value)


@pytest.mark.parametrize(
    ("data", "filename", "found"),
    [
        (b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj", "scan.txt", uploads.PDF),
        (b"\x00\x01\x02 junk before %PDF-1.4\n\xff", None, uploads.PDF),  # a header within the first 1024 bytes
        (DOCX, "file.pdf", uploads.DOCX),
        (docx(method=zipfile.ZIP_STORED), None, uploads.DOCX),
        (DOC, "old.txt", uploads.DOC),
        (b"<!DOCTYPE html><title>t</title>", "page.txt", uploads.HTML),
        (b"\xef\xbb\xbf \r\n\t<HTML lang=zh>", None, uploads.HTML),
        (b"<p>a fragment</p>", "frag.HTM", uploads.HTML),
        (b"# Title\n\ntext", "notes.md", uploads.MARKDOWN),
        (b"# Title", "notes.Markdown", uploads.MARKDOWN),
        (b"plain words", "words.txt", uploads.TEXT),
        (b"plain words", None, uploads.TEXT),
        ("知藏".encode(), "x.pdf", uploads.TEXT),
        (b"text that mentions %PDF-1.7", None, uploads.TEXT),  # text is text, whatever it says
    ],
)
def test_the_type_is_found_from_the_bytes(data: bytes, filename: str | None, found: str) -> None:
    assert uploads.sniff(data, filename) == found


@pytest.mark.parametrize(
    "data",
    [
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR",
        b"\xff\xd8\xff\xe0\x00\x10JFIF",
        b"text with a NUL\x00 in it",
        b"\xc3\x28 not UTF-8",
        b"\x00\x01\x02" + b"\xff" * 1100 + b"%PDF-1.4",  # a header past the first 1024 bytes
        uploads.ZIP + b"\x00" * 64,  # no archive behind it
        DOCX[: len(DOCX) // 2],  # cut short: no end record
        uploads.OLE2 + b"\x00" * 504,  # a compound file's signature, no file behind it
        uploads.OLE2 + b"\x00" * 100,  # shorter than its header
    ],
)
def test_anything_else_is_no_type_taken(data: bytes) -> None:
    assert uploads.sniff(data, "a.docx") is None


SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


@pytest.mark.parametrize(
    "data",
    [
        SVG,
        b"\xef\xbb\xbf \r\n<SVG>" + SVG[4:],  # a BOM, white space, upper case
        b"<svg/>",
        b'<?xml version="1.0" encoding="UTF-8"?>\n' + SVG,
        b'<?xml version="1.0"?><!-- made by hand -->\n<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN">\n' + SVG,
        b"<!-- " + b"(c) a long notice " * 120 + b"-->\n" + SVG,  # its root past the first 1024 bytes (R4-06)
        b" \r\n" * 700 + SVG,
        b'<?xml version="1.0"?>\n<?xml-stylesheet href="a.css" type="text/css"?>\n' + SVG,  # a processing instruction
        b'<!DOCTYPE svg [\n  <!ENTITY note "a > b">\n  <!-- ] -->\n]>\n' + SVG,  # an internal subset holding a >
        b'<svg:svg xmlns:svg="http://www.w3.org/2000/svg"><svg:rect/></svg:svg>',  # a namespace prefix
        b'<!DOCTYPE svg SYSTEM "http://example.org/a>b[c.dtd">\n' + SVG,  # a literal holding > and [
        b'<!DOCTYPE svg [ <!ENTITY e "]"> <?pi ]?> ]>' + SVG,  # ] in a literal and a processing instruction
    ],
)
@pytest.mark.parametrize("filename", ["image.svg", "notes.txt", "notes.md", "page.html", None])
def test_text_that_begins_as_an_svg_image_is_no_type_whatever_its_name(data: bytes, filename: str | None) -> None:
    assert uploads.sniff(data, filename) is None


@pytest.mark.parametrize(
    ("data", "found"),
    [
        (b"How to draw: <svg> holds the picture.", uploads.TEXT),  # it does not begin so
        (b"<svgs>not an element named svg</svgs>", uploads.TEXT),
        (b"<!DOCTYPE html><body>" + SVG, uploads.HTML),  # a page that holds an image is a page
        (b'<?xml version="1.0"?>\n<note>no image</note>', uploads.TEXT),
        (b"<!-- " + b"x" * 2000 + b" -->\n<note>no image</note>", uploads.TEXT),  # a long prolog, another root
        (b"<!-- a comment that never ends <svg>", uploads.TEXT),
        (b"<!DOCTYPE svg [ <!ENTITY e 'v'> <svg>", uploads.TEXT),  # a doctype that never ends
        (b"<?xml version='1.0' <svg>", uploads.TEXT),
        (b"<svg:svgs/>", uploads.TEXT),
        (b'<!DOCTYPE svg SYSTEM "never closed> <svg>', uploads.TEXT),
    ],
)
def test_text_that_only_mentions_svg_keeps_its_type(data: bytes, found: str) -> None:
    assert uploads.sniff(data, "notes.txt") == found


@pytest.mark.parametrize(
    "data",
    [
        b"<!-- saved from the web -->\n<!DOCTYPE html><html><body><p>words</p></body></html>",
        b"<!-- " + b"(c) a long notice " * 120 + b"-->\n<html lang=zh><p>words</p></html>",  # past the first 1024 bytes
        b'\xef\xbb\xbf<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN">'
        b'\n<html xmlns="http://www.w3.org/1999/xhtml"><body><p>words</p></body></html>',  # an XHTML page
        b"<!--a--><!--b-->\r\n<?php echo 1; ?>\n<HTML><p>words</p></HTML>",
    ],
)
@pytest.mark.parametrize("filename", ["page.txt", "notes.md", None])
def test_an_html_page_past_comments_and_processing_instructions_is_html_whatever_its_name(
    data: bytes, filename: str | None
) -> None:
    """ADR-083 point 1 (R5-04): white space, comments and processing instructions are skipped, however long, before
    the doctype or html element that makes text a page."""
    assert uploads.sniff(data, filename) == uploads.HTML


@pytest.mark.parametrize(
    ("data", "filename", "found"),
    [
        (b"<!-- a comment that never ends <html><p>words</p></html>", "notes.txt", uploads.TEXT),
        (b"<!-- a comment that never ends <html><p>words</p></html>", "page.html", uploads.HTML),
        (b"<?php echo 1; <html><p>words</p></html>", "notes.md", uploads.MARKDOWN),  # an instruction never ended
        (b"<!-- a fragment -->\n<p>words</p>", "notes.txt", uploads.TEXT),  # no doctype, no html element
        (b"Notes on <html> and <!-- comments -->", None, uploads.TEXT),
    ],
)
def test_text_that_is_no_html_page_keeps_the_type_its_name_gives(data: bytes, filename: str | None, found: str) -> None:
    assert uploads.sniff(data, filename) == found


def test_text_whose_character_spans_two_pieces_read_is_text() -> None:
    data = b"a" * (1024 * 1024 - 1) + "藏".encode()
    assert uploads.sniff(data, None) == uploads.TEXT


# DOCX: what [Content_Types].xml says of word/document.xml.


@pytest.mark.parametrize(
    "content_types",
    [
        types(b"<Override ContentType='" + uploads.WORD_MAIN + b"' PartName='/word/document.xml' />"),
        types(b'<ct:Override PartName="/Word/Document.XML" ContentType="' + uploads.WORD_MAIN + b'"/>'),
        types(b'<Override PartName="/docProps/core.xml" ContentType="application/xml"/>', WORD),
        types(b'<Override PartName="/word/document.xml" ContentType="' + uploads.WORD_MAIN.upper() + b'"/>'),
    ],
)
def test_a_docx_is_a_zip_whose_content_types_make_word_document_xml_word_s_main_document(
    content_types: bytes,
) -> None:
    assert uploads.sniff(docx(content_types), None) == uploads.DOCX


@pytest.mark.parametrize(
    "data",
    [
        docx(types()),  # word/document.xml, but nothing says what it is
        docx(b"<x/>"),
        docx(types(b'<Override PartName="/word/other.xml" ContentType="' + uploads.WORD_MAIN + b'"/>')),
        docx(types(b'<Override PartName="/word/document.xml" '
                   b'ContentType="application/vnd.ms-word.document.macroEnabled.main+xml"/>')),  # a .docm
        zipped([("[Content_Types].xml", types(WORD)), ("_rels/.rels", b"<x/>")]),  # no word/document.xml
        zipped([("word/document.xml", b"<x/>")]),  # no [Content_Types].xml
        zipped([("[Content_Types].xml", types(b'<Override PartName="/xl/workbook.xml" ContentType="application/'
                                              b'vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>')),
                ("xl/workbook.xml", b"<x/>")]),  # a spreadsheet
    ],
)  # fmt: skip
def test_a_zip_whose_content_types_do_not_make_word_document_xml_word_s_main_document_is_no_type(data: bytes) -> None:
    assert uploads.sniff(data, "a.docx") is None


@pytest.mark.parametrize("method", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_content_types_of_at_most_a_mebibyte_inflated_are_read_and_one_byte_more_is_no_type(method: int) -> None:
    at_limit = types(WORD)
    at_limit = types(WORD, padding=uploads.CONTENT_TYPES_MAX - len(at_limit))
    assert len(at_limit) == uploads.CONTENT_TYPES_MAX
    assert uploads.sniff(docx(at_limit, method=method), None) == uploads.DOCX
    assert uploads.sniff(docx(at_limit + b" ", method=method), None) is None


class Inflating:
    """zlib as uploads uses it, each piece inflated measured."""

    error = zlib.error

    def __init__(self) -> None:
        self.inflated: list[int] = []

    def decompressobj(self, wbits: int) -> "Inflating.Stream":
        return Inflating.Stream(self, zlib.decompressobj(wbits))

    class Stream:
        def __init__(self, spy: "Inflating", real: "zlib._Decompress") -> None:
            self.spy, self.real = spy, real

        def decompress(self, data: bytes, max_length: int = 0) -> bytes:
            out = self.real.decompress(data, max_length)
            self.spy.inflated.append(len(out))
            return out


def test_content_types_that_inflate_past_what_their_entry_says_are_no_type_and_no_more_is_inflated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The directory entry says a small size; the bytes would inflate to far more: no more than its limit and a byte
    is inflated."""
    data = docx(types(WORD, padding=8 * 1024 * 1024))
    at = central(data, b"[Content_Types].xml")
    spy = Inflating()
    monkeypatch.setattr(uploads, "zlib", spy)
    assert uploads.sniff(patched(data, at + 24, "<I", 100), None) is None
    assert spy.inflated == [uploads.CONTENT_TYPES_MAX + 1]


@pytest.mark.parametrize(
    ("offset", "layout", "change"),
    [
        (8, "<H", lambda value: value | 1),  # encrypted
        (10, "<H", lambda value: 12),  # bzip2: no method a DOCX uses
        (20, "<I", lambda value: value - 1),  # its compressed size short
        (20, "<I", lambda value: 0xFFFFFFF0),  # past the file
        (24, "<I", lambda value: value + 1),  # inflated to other than its size
        (42, "<I", lambda value: value + 1),  # its local header not where it says
        (42, "<I", lambda value: 0xFFFFFF00),  # past the file
    ],
)
def test_content_types_not_stored_as_their_directory_entry_says_are_no_type(
    offset: int, layout: str, change: Callable[[int], int]
) -> None:
    stored = docx(method=zipfile.ZIP_STORED)  # its bytes as they are: each change tells exactly
    at = central(stored, b"[Content_Types].xml") + offset
    (value,) = struct.unpack_from(layout, stored, at)
    assert uploads.sniff(stored, None) == uploads.DOCX
    assert uploads.sniff(patched(stored, at, layout, change(value)), None) is None


def test_content_types_whose_local_header_has_no_signature_are_no_type() -> None:
    later = zipped([("word/document.xml", b"<x/>"), ("[Content_Types].xml", types(WORD))])  # not the first entry
    (local,) = struct.unpack_from("<I", later, central(later, b"[Content_Types].xml") + 42)
    assert local > 0
    assert uploads.sniff(later, None) == uploads.DOCX
    assert uploads.sniff(patched(later, local, "<I", 0x04034B51), None) is None


def test_content_types_whose_deflated_bytes_are_corrupt_are_no_type() -> None:
    data = docx(method=zipfile.ZIP_DEFLATED)
    at = central(data, b"[Content_Types].xml")
    (local,) = struct.unpack_from("<I", data, at + 42)
    name, extra = struct.unpack_from("<HH", data, local + 26)
    begin = local + 30 + name + extra
    assert uploads.sniff(data[:begin] + b"\xff" * 8 + data[begin + 8 :], None) is None


# DOCX: its central directory, read entry by entry.


def test_a_docx_whose_count_is_in_its_zip64_record_is_a_docx() -> None:
    assert uploads.sniff(as_zip64(DOCX), None) == uploads.DOCX


def test_a_zip64_locator_naming_no_record_is_no_type() -> None:
    data = as_zip64(DOCX)
    locator = data.rfind(uploads.LOCATOR)
    assert uploads.sniff(patched(data, locator + 8, "<Q", 3), None) is None
    assert uploads.sniff(patched(data, locator + 8, "<Q", len(data)), None) is None


@pytest.mark.parametrize(
    ("offset", "layout", "change"),
    [
        (8, "<HH", lambda count: (count + 1, count + 1)),  # more entries than it holds
        (8, "<HH", lambda count: (count - 1, count - 1)),  # fewer: an entry left over
        (12, "<I", lambda size: (size + 1,)),  # the directory longer: the end record within it
        (12, "<I", lambda size: (size - 1,)),  # shorter: its last entry runs past it
        (16, "<I", lambda start: (start + 1,)),  # not where it is
        (16, "<I", lambda start: (0xFFFFFF00,)),  # past the file
    ],
)
def test_a_central_directory_not_as_its_end_record_says_is_no_type(
    offset: int, layout: str, change: Callable[[int], tuple[int, ...]]
) -> None:
    (value,) = struct.unpack_from(layout[:2], DOCX, DOCX.rfind(uploads.EOCD) + offset)
    assert uploads.sniff(in_end(DOCX, offset, layout, *change(value)), None) is None


def test_a_directory_whose_entry_has_no_signature_is_no_type() -> None:
    at = central(DOCX, b"word/document.xml")
    assert uploads.sniff(patched(DOCX, at, "<I", 0x03014B50), None) is None


def test_a_directory_after_its_end_record_is_no_type() -> None:
    """The end record within the bytes before what it names: what follows it is not read as its directory."""
    at = DOCX.rfind(uploads.EOCD)
    (start,) = struct.unpack_from("<I", DOCX, at + 16)
    end = patched(DOCX[at : at + 22], 16, "<I", start + 22)
    assert uploads.sniff(DOCX[:start] + end + DOCX[start:at], None) is None


def counted(monkeypatch: pytest.MonkeyPatch) -> list[bytes]:
    """The names of the directory entries read, in the order read."""
    read: list[bytes] = []
    real = uploads._Entry

    def reading(name: bytes, *rest: int) -> object:
        read.append(name)
        return real(name, *rest)

    monkeypatch.setattr(uploads, "_Entry", reading)
    return read


def test_a_directory_is_read_no_further_than_its_count_says(monkeypatch: pytest.MonkeyPatch) -> None:
    data = docx(types(WORD), *(f"p/{n}" for n in range(50)))
    read = counted(monkeypatch)
    assert uploads.sniff(in_end(data, 8, "<HH", 2, 2), None) is None
    assert len(read) == 2  # the third, one past the count, is not read


def test_a_zip_of_more_entries_than_a_docx_may_have_is_no_type_and_its_directory_is_not_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    many = docx(types(WORD), *(f"p/{n}" for n in range(uploads.MAX_ENTRIES - 2)))  # one past
    at_limit = docx(types(WORD), *(f"p/{n}" for n in range(uploads.MAX_ENTRIES - 3)))
    read = counted(monkeypatch)
    assert uploads.sniff(many, None) is None
    assert read == []  # the end record's count was enough
    assert uploads.sniff(at_limit, None) == uploads.DOCX
    assert len(read) == uploads.MAX_ENTRIES


# Old Word files: a compound file whose directory holds a WordDocument stream.


@pytest.mark.parametrize(
    "data",
    [
        DOC,
        compound(WORD_FILE, shift=12),
        SPREAD,  # named in its directory's second sector
        compound(WORD_FILE, unused=14_000),  # its directory past what the header's 109 FAT sectors map: a DIFAT's
    ],
)
def test_a_compound_file_with_a_word_document_stream_is_an_old_word_file(data: bytes) -> None:
    assert uploads.sniff(data, None) == uploads.DOC


@pytest.mark.parametrize(
    "data",
    [
        compound([("Workbook", STREAM), ("\x05SummaryInformation", STREAM)]),  # old Excel
        compound([("PowerPoint Document", STREAM), ("Current User", STREAM)]),  # old PowerPoint
        compound([("WordDocument", STORAGE)]),  # a storage, not a stream
        compound([("WordDocumentX", STREAM), ("Word", STREAM)]),
    ],
)
def test_other_compound_files_are_no_type(data: bytes) -> None:
    assert uploads.sniff(data, "old.doc") is None


@pytest.mark.parametrize(
    "data",
    [
        in_fat(SPREAD, 1, 1),  # its directory's chain loops
        in_fat(SPREAD, 1, 50),  # leaves the file
        in_fat(SPREAD, 1, END),  # ends before the sector naming it
        patched(SPREAD, 48, "<I", 99),  # its first sector past the file
        patched(SPREAD, 44, "<I", 0xFFFFFFFF),  # more FAT sectors than the file has
        patched(DOC, 76, "<I", 99),  # its FAT sector past the file
        patched(patched(DOC, 44, "<I", 2), 80, "<I", 99),  # a second FAT sector, not needed, past the file
        patched(patched(DOC, 44, "<I", 2), 80, "<I", 0),  # the first listed twice
        SPREAD[:1536],  # cut short: its directory's second sector gone
    ],
)
def test_a_compound_file_whose_chains_loop_or_leave_it_is_no_type(data: bytes) -> None:
    assert uploads.sniff(data, None) is None


@pytest.mark.parametrize("shift", [0, 2, 7, 8, 10, 11, 13, 16])
def test_a_compound_file_of_sectors_neither_512_nor_4096_bytes_is_no_type(shift: int) -> None:
    data = patched(patched(DOC, 30, "<H", shift), 48, "<I", 0)  # its directory said to be where its FAT is
    assert uploads.sniff(data, None) is None


def test_a_compound_file_whose_difat_chain_loops_or_leaves_it_is_no_type() -> None:
    large = compound(WORD_FILE, unused=14_000)
    first_difat, count = struct.unpack_from("<II", large, 68)
    assert count == 1
    page = 512 * (first_difat + 1)
    assert uploads.sniff(patched(large, 72, "<I", 2), None) is None  # one more said, its chain ended
    looped = patched(patched(large, 72, "<I", 2), page + 508, "<I", first_difat)
    assert uploads.sniff(looped, None) is None
    assert uploads.sniff(patched(large, 68, "<I", 0xFFFFFF), None) is None


@pytest.mark.parametrize(
    ("name", "media_type", "title"),
    [
        ("report.final.pdf", uploads.PDF, "report.final"),
        ("会议记录.md", uploads.MARKDOWN, "会议记录"),
        ("notes", uploads.TEXT, "notes"),
        (".bashrc", uploads.TEXT, ".bashrc"),  # all extension: kept whole
        ("draft .docx", uploads.DOCX, "draft"),
        (None, uploads.PDF, "PDF"),
        (None, uploads.DOC, "DOC"),
        ("   ", uploads.HTML, "HTML"),
        (None, uploads.MARKDOWN, "Markdown"),
        (None, uploads.TEXT, "TXT"),
    ],
)
def test_a_saved_file_s_document_is_titled_by_its_name_less_its_extension_or_else_its_type(
    name: str | None, media_type: str, title: str
) -> None:
    """ADR-083 point 2."""
    assert uploads.title_of(name, media_type) == title
