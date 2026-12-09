"""A stored original read back (T007 slice 2, ADR-055): the WARC record the fetch job writes (fetching.warc_record),
and the encoding its body is decoded in, chosen as the WHATWG sniffing algorithm does, simplified."""

from datetime import UTC, datetime

import pytest

from app import fetch, fetching
from app.content import page
from app.content.page import Captured, NotAPage

STARTED = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
WHEN = "2026-12-08T09:00:00Z"  # WARC-Date as warc_record writes STARTED


def record(body: bytes, media_type: str = "text/html", charset: str | None = None) -> bytes:
    fetched = fetch.Page(url="https://e.org/a?b=1", status=200, media_type=media_type, charset=charset, body=body)
    return fetching.warc_record(fetched, "https://e.org/a?b=1", STARTED)


@pytest.mark.parametrize("charset", [None, "utf-8", "GBK"])
@pytest.mark.parametrize("body", [b"", b"<p>x</p>", b"\r\n\r\nWARC/1.1\r\n\r\n", bytes(range(256))])
def test_the_fetch_job_s_record_is_read_back_as_it_was_written(body: bytes, charset: str | None) -> None:
    assert page.read_record(record(body, charset=charset)) == Captured(
        "https://e.org/a?b=1", "text/html", charset, body, WHEN
    )


def test_a_reply_that_named_no_type_is_read_with_none() -> None:
    assert page.read_record(record(b"x", media_type="")) == Captured(
        "https://e.org/a?b=1", "application/octet-stream", None, b"x", WHEN
    )


def _broken() -> list[tuple[str, bytes]]:
    good = record(b"<p>x</p>")
    head, _, rest = good.partition(b"\r\n\r\n")
    return [
        ("no head", b"<p>x</p>"),
        ("another version", good.replace(b"WARC/1.1", b"WARC/1.0", 1)),
        ("another record type", good.replace(b"WARC-Type: resource", b"WARC-Type: response", 1)),
        ("no length", good.replace(b"Content-Length: 8\r\n", b"", 1)),
        ("a length not a number", good.replace(b"Content-Length: 8", b"Content-Length: 8x", 1)),
        ("a length too long", good.replace(b"Content-Length: 8", b"Content-Length: 9", 1)),
        ("a length too short", good.replace(b"Content-Length: 8", b"Content-Length: 7", 1)),
        ("no end", good[:-4]),
        ("bytes after its end", good + b"x"),
        ("no target", good.replace(b"WARC-Target-URI: https://e.org/a?b=1\r\n", b"", 1)),
        ("a field twice", head + b"\r\nWARC-Type: resource\r\n\r\n" + rest),
        ("a line that is no field", head + b"\r\nnothing\r\n\r\n" + rest),
        ("a head not ASCII", good.replace(b"https://e.org/a?b=1", "https://例.org/".encode(), 1)),
        # WARC-Date (ADR-058 point 4): there, as warc_record writes it, a time that was
        ("no date", good.replace(f"WARC-Date: {WHEN}\r\n".encode(), b"", 1)),
        ("a date with an offset", good.replace(WHEN.encode(), b"2026-12-08T09:00:00+00:00", 1)),
        ("a date with a space", good.replace(WHEN.encode(), b"2026-12-08 09:00:00Z", 1)),
        ("a date to the minute", good.replace(WHEN.encode(), b"2026-12-08T09:00Z", 1)),
        ("a date with fractions", good.replace(WHEN.encode(), b"2026-12-08T09:00:00.5Z", 1)),
        ("a date with a lower z", good.replace(WHEN.encode(), b"2026-12-08T09:00:00z", 1)),
        ("no such day", good.replace(WHEN.encode(), b"2026-02-30T09:00:00Z", 1)),
        ("a leap second", good.replace(WHEN.encode(), b"2016-12-31T23:59:60Z", 1)),
    ]


@pytest.mark.parametrize(("name", "broken"), _broken(), ids=[name for name, _ in _broken()])
def test_anything_but_such_a_record_is_not_a_page(name: str, broken: bytes) -> None:
    with pytest.raises(NotAPage) as caught:
        page.read_record(broken)
    assert caught.value.code == "WARC_INVALID"


def captured(body: bytes, charset: str | None = None) -> Captured:
    return Captured("https://e.org/a", "text/html", charset, body, WHEN)


@pytest.mark.parametrize(
    ("body", "charset", "expected"),
    [
        ("<meta charset=gbk>汉字".encode("gbk"), None, "gb18030"),  # a <meta> in the first 1024 bytes
        (b"<meta http-equiv='Content-Type' content='text/html; charset=Shift_JIS'>", None, "cp932"),
        ("<meta charset=gbk>汉字".encode("gbk"), "utf-8", "utf-8"),  # the reply's charset before a <meta>
        (b"\xef\xbb\xbf<meta charset=gbk>", "gbk", "utf-8"),  # a byte order mark before both
        (b"\xff\xfe<\x00p\x00>\x00", "utf-8", "utf-16-le"),
        (b"\xfe\xff\x00<\x00p\x00>", None, "utf-16-be"),
        (b" " * 1024 + b"<meta charset=gbk>", None, "utf-8"),  # a <meta> past the first 1024 bytes is not read
        (b"<p>x</p>", None, "utf-8"),  # nothing named: UTF-8
        (b"<p>x</p>", "latin1", "cp1252"),  # as the WHATWG standard maps the label
        (b"<p>x</p>", "GB2312", "gb18030"),
        (b"<p>x</p>", "utf-16", "utf-16-le"),
        (b"<meta charset=utf-16>", None, "utf-8"),  # a <meta> read as ASCII is not UTF-16
        (b"<p>x</p>", "utf-7", "utf-8"),  # no encoding the standard has: passed over
        (b"<meta charset=utf-7>", None, "utf-8"),
        (b"<p>x</p>", "base64", "utf-8"),  # a bytes-to-bytes codec is no text encoding
        (b"<meta charset=rot13>", "nonsense", "utf-8"),
    ],
)
def test_the_encoding_is_chosen_as_a_browser_chooses_it(body: bytes, charset: str | None, expected: str) -> None:
    assert page.encoding(captured(body, charset)) == expected


def test_the_body_is_decoded_its_byte_order_mark_left_out_and_bad_bytes_replaced() -> None:
    assert page.decoded(captured("﻿正文".encode())) == "正文"
    assert page.decoded(captured("正文".encode("utf-16-le"), "utf-16")) == "正文"
    assert page.decoded(captured(b"\xff\xfe" + "正文".encode("utf-16-le"))) == "正文"
    assert page.decoded(captured(b"a\xffb")) == "a�b"
    assert page.decoded(captured("<meta charset=gbk>汉字".encode("gbk"))) == "<meta charset=gbk>汉字"
