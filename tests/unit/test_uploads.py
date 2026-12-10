"""An upload's body and its file's type (T033, ADR-083 point 1): the form read as it arrives, exactly a file and a
purpose, its limits; the file's name kept less any path; the type found from the bytes, never from the name or a
declared type."""

import io
import struct
import zipfile
from collections.abc import Iterator

import pytest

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


def zipped(names: list[str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, b"<x/>")
    return buffer.getvalue()


DOCX = zipped(["[Content_Types].xml", "_rels/.rels", "word/document.xml"])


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


@pytest.mark.parametrize(
    ("data", "filename", "found"),
    [
        (b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n1 0 obj", "scan.txt", uploads.PDF),
        (b"\x00\x01\x02 junk before %PDF-1.4\n\xff", None, uploads.PDF),  # a header within the first 1024 bytes
        (DOCX, "file.pdf", uploads.DOCX),
        (uploads.OLE2 + b"\x00" * 504, "old.doc", uploads.DOC),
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
        zipped(["[Content_Types].xml", "xl/workbook.xml"]),  # a spreadsheet
        zipped(["word/document.xml"]),
        uploads.ZIP + b"\x00" * 64,  # no archive behind it
        DOCX[: len(DOCX) // 2],  # cut short: no end record
    ],
)
def test_anything_else_is_no_type_taken(data: bytes) -> None:
    assert uploads.sniff(data, "a.docx") is None


def test_text_whose_character_spans_two_pieces_read_is_text() -> None:
    data = b"a" * (1024 * 1024 - 1) + "藏".encode()
    assert uploads.sniff(data, None) == uploads.TEXT


def test_a_docx_whose_count_is_in_its_zip64_record_is_a_docx() -> None:
    assert uploads.sniff(as_zip64(DOCX), None) == uploads.DOCX


def test_a_zip_of_more_entries_than_a_docx_may_have_is_no_type_and_is_not_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parts = ["[Content_Types].xml", "word/document.xml"]
    many = zipped([*parts, *(f"p/{n}" for n in range(uploads.MAX_ENTRIES - 1))])  # one past
    at_limit = zipped([*parts, *(f"p/{n}" for n in range(uploads.MAX_ENTRIES - 2))])
    listed: list[int] = []
    real = zipfile.ZipFile

    def spy(file: io.BytesIO) -> zipfile.ZipFile:
        listed.append(len(file.getvalue()))
        return real(file)

    monkeypatch.setattr(zipfile, "ZipFile", spy)
    assert uploads.sniff(many, None) is None
    assert listed == []  # the end record's count was enough: nothing listed
    assert uploads.sniff(at_limit, None) == uploads.DOCX
    assert listed == [len(at_limit)]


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
