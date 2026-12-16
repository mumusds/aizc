"""A stored original read back (T007 slice 2, ADR-055): the WARC record the fetch job writes (fetching.warc_record),
and the encoding its body is decoded in, chosen as the WHATWG sniffing algorithm does, simplified."""

import hashlib
import re
from datetime import UTC, datetime

import pytest

from app import fetch, fetching
from app.config import AppConfig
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


@pytest.mark.parametrize("charset", ["iso_8859-2:1987", 'a "b" \\c', "x y"])
def test_a_charset_that_is_no_token_is_read_back_from_its_quoted_string(charset: str) -> None:
    """warc_record writes such a charset as a quoted string, its " and \\ escaped (ADR-050 point 3): read back as the
    reply named it (landing review R1 F01)."""
    written = record(b"<p>x</p>", charset=charset)
    assert b'; charset="' in written
    assert page.read_record(written) == Captured("https://e.org/a?b=1", "text/html", charset, b"<p>x</p>", WHEN)


def test_a_page_sent_in_an_encoding_named_by_a_quoted_string_is_decoded_in_it() -> None:
    body = "<p>Zażółć gęślą jaźń</p>".encode("iso-8859-2")
    captured = page.read_record(record(body, charset="ISO_8859-2:1987"))
    assert page.encoding(captured) == "ISO-8859-2"
    assert page.decoded(captured) == "<p>Zażółć gęślą jaźń</p>"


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
        # every field warc_record writes, each as it writes it, in its order, and no other (R1-F05)
        ("no record id", re.sub(rb"WARC-Record-ID: [^\r]*\r\n", b"", good)),
        ("a record id no UUID URN", re.sub(rb"<urn:uuid:[^>]*>", b"<urn:x:1>", good)),
        ("a record id in capitals", re.sub(rb"<urn:uuid:[^>]*>", lambda m: m[0].upper(), good)),
        ("no date", good.replace(b"WARC-Date: 2026-12-08T09:00:00Z\r\n", b"", 1)),
        ("a date that never was", good.replace(b"2026-12-08T09:00:00Z", b"2026-02-30T09:00:00Z", 1)),
        ("a date with an offset", good.replace(b"2026-12-08T09:00:00Z", b"2026-12-08T09:00:00+00:00", 1)),
        ("a date with a fraction", good.replace(b"2026-12-08T09:00:00Z", b"2026-12-08T09:00:00.5Z", 1)),
        # WARC-Date as warc_record writes it, a time that was (ADR-058 point 5)
        ("a date with a space", good.replace(b"2026-12-08T09:00:00Z", b"2026-12-08 09:00:00Z", 1)),
        ("a date to the minute", good.replace(b"2026-12-08T09:00:00Z", b"2026-12-08T09:00Z", 1)),
        ("a date with a lower z", good.replace(b"2026-12-08T09:00:00Z", b"2026-12-08T09:00:00z", 1)),
        ("a leap second", good.replace(b"2026-12-08T09:00:00Z", b"2016-12-31T23:59:60Z", 1)),
        ("no type", good.replace(b"Content-Type: text/html\r\n", b"", 1)),
        ("a type in capitals", good.replace(b"Content-Type: text/html", b"Content-Type: TEXT/HTML", 1)),
        ("a type no media type", good.replace(b"Content-Type: text/html", b"Content-Type: html", 1)),
        ("a type with another parameter", good.replace(b"Content-Type: text/html", b"Content-Type: text/html; a=b", 1)),
        # a charset quoted only as warc_record quotes one: a name that is no token, " and \\ escaped, nothing else
        ("a token quoted", good.replace(b"text/html", b'text/html; charset="utf-8"', 1)),
        ("an empty quoted charset", good.replace(b"text/html", b'text/html; charset=""', 1)),
        ("a quote not escaped", good.replace(b"text/html", b'text/html; charset="a"b"', 1)),
        ("another escape", good.replace(b"text/html", b'text/html; charset="a\\:b"', 1)),
        ("a quoted charset not closed", good.replace(b"text/html", b'text/html; charset="a:b', 1)),
        ("a tab in a quoted charset", good.replace(b"text/html", b'text/html; charset="a\tb"', 1)),
        ("a length with a leading zero", good.replace(b"Content-Length: 8", b"Content-Length: 08", 1)),
        ("a length past what int reads", good.replace(b"Content-Length: 8", b"Content-Length: " + b"9" * 5000, 1)),
        ("a length with a sign", good.replace(b"Content-Length: 8", b"Content-Length: +8", 1)),
        ("fields in another order", _swapped(head) + b"\r\n\r\n" + rest),
        ("a field it does not write", head + b"\r\nWARC-Payload-Digest: sha1:AAAA\r\n\r\n" + rest),
        ("a field name in another case", good.replace(b"WARC-Type: resource", b"warc-type: resource", 1)),
        ("a field with no space", good.replace(b"WARC-Type: resource", b"WARC-Type:resource", 1)),
        ("a target no URI", good.replace(b"https://e.org/a?b=1", b"e.org/a", 1)),
        ("a target not http", good.replace(b"https://e.org/a?b=1", b"file:///etc/passwd", 1)),
        ("a target with a space", good.replace(b"https://e.org/a?b=1", b"https://e.org/a b", 1)),
        ("a target with a host no URI has", good.replace(b"https://e.org/a?b=1", b"https://[zz]/a", 1)),
        ("a target with a % and a space", good.replace(b"https://e.org/a?b=1", b"https://e.org/a%zz b", 1)),
        # only a URI fetch.request_uri writes (R3-F06)
        ("a target with a lone % in its host", good.replace(b"https://e.org/a?b=1", b"https://e%zz.org/a", 1)),
        ("a target with user information", good.replace(b"https://e.org/a?b=1", b"https://u@e.org/a", 1)),
        ("a target with a fragment", good.replace(b"https://e.org/a?b=1", b"https://e.org/a#f", 1)),
        ("a target with no host", good.replace(b"https://e.org/a?b=1", b"https://:443/a", 1)),
        ("a target with no path", good.replace(b"https://e.org/a?b=1", b"https://e.org", 1)),
        ("a target with a port not a number", good.replace(b"https://e.org/a?b=1", b"https://e.org:x/a", 1)),
        # in brackets only an IPv6 address, a port only as request_uri writes one (closing check C-F02)
        ("a target with an IPvFuture host", good.replace(b"https://e.org/a?b=1", b"https://[v1.example]/a", 1)),
        ("a target with a zone", good.replace(b"https://e.org/a?b=1", b"https://[fe80::1%25eth0]/a", 1)),
        ("a target with a port past 65535", good.replace(b"https://e.org/a?b=1", b"https://e.org:65536/a", 1)),
        ("a target with port 0", good.replace(b"https://e.org/a?b=1", b"https://e.org:0/a", 1)),
        ("a target with a port with a leading 0", good.replace(b"https://e.org/a?b=1", b"https://e.org:0443/a", 1)),
        ("a target with a port past what int reads", good.replace(b"e.org/a?b=1", b"e.org:" + b"9" * 5000 + b"/a", 1)),
        ("an end of other bytes", good[:-4] + b"\r\n\r\r"),
    ]


def _swapped(head: bytes) -> bytes:
    lines = head.split(b"\r\n")
    lines[4], lines[5] = lines[5], lines[4]  # the type before the target
    return b"\r\n".join(lines)


@pytest.mark.parametrize(
    "url", ["https://e.org/a%zz", "https://e.org/100%?q=%", "https://e.org/%7?%%41", "http://e.org/%"]
)
def test_a_page_fetched_from_an_address_with_a_lone_percent_is_read_back(offline_config: AppConfig, url: str) -> None:
    """The fetch sends a % that starts no escape as the address had it (fetch.PATH_SAFE), and warc_record writes the
    URI it asked for (ADR-050 point 3): such a record is read back, its URI as written (R2-F05)."""
    uri = fetch.request_uri(offline_config, url)
    fetched = fetch.Page(url=url, status=200, media_type="text/html", charset=None, body=b"<p>x</p>")
    assert page.read_record(fetching.warc_record(fetched, uri, STARTED)) == Captured(
        uri, "text/html", None, b"<p>x</p>", WHEN
    )


@pytest.mark.parametrize(
    "uri", ["https://[2001:db8::1]/a", "http://[::1]:8080/a?b", "https://e.org:65535/a", "http://e.org:1/"]
)
def test_a_target_with_an_ipv6_address_or_a_port_is_read_back(uri: str) -> None:
    # as fetch.request_uri writes them: the controls of closing check C-F02
    fetched = fetch.Page(url=uri, status=200, media_type="text/html", charset=None, body=b"<p>x</p>")
    assert page.read_record(fetching.warc_record(fetched, uri, STARTED)).url == uri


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
        ("<meta charset=gbk>汉字".encode("gbk"), None, "GBK"),  # a <meta> in the first 1024 bytes
        (b"<meta http-equiv='Content-Type' content='text/html; charset=Shift_JIS'>", None, "Shift_JIS"),
        ("<meta charset=gbk>汉字".encode("gbk"), "utf-8", "UTF-8"),  # the reply's charset before a <meta>
        (b"\xef\xbb\xbf<meta charset=gbk>", "gbk", "UTF-8"),  # a byte order mark before both
        (b"\xff\xfe<\x00p\x00>\x00", "utf-8", "UTF-16LE"),
        (b"\xfe\xff\x00<\x00p\x00>", None, "UTF-16BE"),
        (b" " * 1024 + b"<meta charset=gbk>", None, "UTF-8"),  # a <meta> past the first 1024 bytes is not read
        (b" " * 1010 + b"<meta charset=gbk>", None, "UTF-8"),  # nor one the 1024th byte cuts
        (b"<p>x</p>", None, "UTF-8"),  # nothing named: UTF-8
        (b"<p>x</p>", "latin1", "windows-1252"),  # as the WHATWG standard maps the label
        (b"<p>x</p>", "GB2312", "GBK"),
        (b"<p>x</p>", "utf-16", "UTF-16LE"),
        (b"<meta charset=utf-16>", None, "UTF-8"),  # a <meta> read as ASCII is not UTF-16
        (b"<meta charset=x-user-defined>", None, "windows-1252"),
        (b"<p>x</p>", "x-user-defined", "x-user-defined"),  # in the reply it is
        (b"<p>x</p>", "iso-2022-kr", "replacement"),
        (b"<p>x</p>", "utf-7", "UTF-8"),  # no encoding the standard has: passed over
        (b"<meta charset=utf-7>", None, "UTF-8"),
        (b"<p>x</p>", "base64", "UTF-8"),  # a bytes-to-bytes codec is no text encoding
        (b"<meta charset=rot13>", "nonsense", "UTF-8"),
        # labels are the standard's, not Python's (R1-F07)
        (b"<p>x</p>", "iso-8859-9", "windows-1254"),
        (b"<p>x</p>", "ISO_8859-1:1987", "windows-1252"),
        (b"<p>x</p>", "\tKoi8-R ", "KOI8-R"),  # ASCII whitespace around it left out, ASCII case ignored
        (b"<meta charset=gbk>", "utf_8", "GBK"),  # Python's names that are no label: passed over
        (b"<meta charset=gbk>", "latin_1", "GBK"),
        (b"<meta charset=gbk>", "u8", "GBK"),
        (b"<meta charset=gb_2312-80>", "cp936", "GBK"),
        # the HTML standard's prescan (R1-F06)
        (b"<!-- <meta charset=gbk> --><title>t</title>", None, "UTF-8"),  # a comment is passed over
        (b"<!-- a > <meta charset=gbk> -->", None, "UTF-8"),  # to its -->, not its first >
        (b"<!--><meta charset=gbk>", None, "GBK"),  # <!--> ends where it begins
        (b"<!-- -- -> <meta charset=big5> --><meta charset=gbk>", None, "GBK"),
        (b"<meta data-charset=gbk>", None, "UTF-8"),  # another attribute's name
        (b"<meta name=charset content=gbk>", None, "UTF-8"),
        (b"<meta charset=utf-7><meta charset=gbk>", None, "GBK"),  # a <meta> of no encoding: the next one
        (b"<meta charset><meta charset=gbk>", None, "GBK"),
        (b"<meta content='text/html; charset=gbk'>", None, "UTF-8"),  # content wants http-equiv
        (b"<meta http-equiv=refresh content='text/html; charset=gbk'>", None, "UTF-8"),
        (b"<meta content='text/html; charset=gbk' http-equiv=CONTENT-TYPE>", None, "GBK"),  # in either order
        (b"<meta charset=gbk charset=big5>", None, "GBK"),  # the first attribute of a name
        (b"<meta charset=big5 http-equiv=content-type content='charset=gbk'>", None, "Big5"),
        (b"<meta http-equiv=content-type content='charset=gbk' charset=big5>", None, "Big5"),
        (b"<meta charset=nonsense http-equiv=content-type content='charset=gbk'>", None, "UTF-8"),
        (b'<a title="<meta charset=big5>"><meta charset=gbk>', None, "GBK"),  # inside another tag's value
        (b"<script>'<meta charset=gbk>'</script>", None, "GBK"),  # the prescan reads no script apart
        (b"<metadata charset=gbk>", None, "UTF-8"),
        (b"<meta/charset=gbk>", None, "GBK"),
        (b"<META\tCHARSET = 'GBK'>", None, "GBK"),
        (b'<meta charset="gbk>', None, "UTF-8"),  # a quote never closed: the bytes ran out
        (b"<meta http-equiv=content-type content=\"text/html; charset='gbk'\">", None, "GBK"),
        (b"<meta http-equiv=content-type content='text/html; charset=\"gbk'>", None, "UTF-8"),
        (b"<meta http-equiv=content-type content='text/html; charsetx; charset = gbk;x'>", None, "GBK"),
        (b"</p charset=gbk><? <meta charset=big5> ?><meta charset=gbk>", None, "GBK"),
        (b'<?xml version="1.0" encoding="windows-1251"?><p>', None, "windows-1251"),  # an XML declaration
        (b'<?xml version="1.0" encoding="windows-1251"?><meta charset=gbk>', None, "GBK"),
        (b"<?xml version='1.0' encoding='utf-16'?>", None, "UTF-8"),
        (b'<?xml version="1.0" encoding=" windows-1251"?>', None, "UTF-8"),  # no space or control in it
        (b'<!x encoding="windows-1251">', None, "UTF-8"),  # an XML declaration first, or none
        (b'<p><?xml version="1.0" encoding="windows-1251"?>', None, "UTF-8"),
        (b"<\x00?\x00x\x00m\x00l\x00", None, "UTF-16LE"),
        (b"\x00<\x00?\x00x\x00m\x00l", None, "UTF-16BE"),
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


COMMENTED = "<!-- <meta charset=gbk> --><title>标题</title>"
SECOND = "<meta charset=utf-7><meta charset=gbk>标题"


@pytest.mark.parametrize(
    ("body", "charset", "text"),
    [
        (COMMENTED.encode(), None, COMMENTED),  # a <meta> in a comment is not read: UTF-8
        (SECOND.encode("gbk"), None, SECOND),  # a <meta> of no encoding passed over for the next
        (b"<p>\xfd</p>", "iso-8859-9", "<p>\u0131</p>"),  # windows-1254: a dotless i, not ISO-8859-9 read as Latin-1
        (b"a\x80\xff", "x-user-defined", "a\uf780\uf7ff"),  # past ASCII: U+F780 to U+F7FF
        (b"<p>x</p>", "iso-2022-kr", "\ufffd"),  # replacement: one U+FFFD for the whole body
        (b"", "hz-gb-2312", ""),
    ],
)
def test_the_body_is_decoded_as_the_standard_decodes_its_encoding(body: bytes, charset: str | None, text: str) -> None:
    assert page.decoded(captured(body, charset)) == text


# Every label of the WHATWG Encoding standard and the name of its encoding, one "label<TAB>name" line each in label
# order, joined by line feeds: the SHA-256 of that text, made from https://encoding.spec.whatwg.org/encodings.json
# (SHA-256 078212b3697f60b81225b6671bd9da2604497abff0aa8e96e4d46605c02ac9e7) and not from page.ENCODINGS (R2-F09).
STANDARD_LABELS = "be7315d3c49c8beba66db5ec3287d1917afa921787b4cb8b28456773d3d504d2"


def test_the_labels_are_the_standard_s_each_naming_its_encoding() -> None:
    lines = "\n".join(f"{label}\t{name}" for label, name in sorted(page.LABELS.items()))
    assert hashlib.sha256(lines.encode()).hexdigest() == STANDARD_LABELS


def test_every_label_of_the_standard_names_its_encoding() -> None:
    assert len(page.LABELS) == 228  # the WHATWG Encoding standard's labels (encodings.json), every one
    assert {page.LABELS[label] for label in ("866", "csiso2022kr", "x-mac-ukrainian", "logical", "ucs-2")} == {
        "IBM866", "replacement", "x-mac-cyrillic", "ISO-8859-8-I", "UTF-16LE"
    }  # fmt: skip
    for name, (codec, labels) in page.ENCODINGS.items():
        assert all(page.LABELS[label] == name for label in labels.split())
        if codec is not None:  # a codec Python has
            assert "x".encode(codec).decode(codec) == "x"
