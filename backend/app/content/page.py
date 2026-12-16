"""A fetched page as its original holds it (T007 slice 2, ADR-055): the WARC record the fetch job stored (ADR-050 point
3, fetching.warc_record), read back, and its body decoded as a browser would choose its encoding.

`read_record` takes a record as warc_record writes it, and only that: its seven lines in their order, each field's
value as it writes them, the body exactly Content-Length long and then the record's end. It gives the URI the page came
from (as fetch.request_uri writes it: a % that starts no escape in its path or query taken as the fetch sent it), when
it was fetched (WARC-Date, as the fetch job writes it: ADR-058 point 5), its media type and charset as the reply named
them (a charset that is no token is written as a quoted string, its " and \\ escaped: read unescaped), and the body;
anything else is NotAPage, with a fixed code.

`encoding` takes the steps of the WHATWG encoding sniffing algorithm a server can take: a byte order mark, then the
reply's charset, then the HTML standard's prescan of the first 1024 bytes (a <meta>, failing that an XML declaration),
then UTF-8. Labels are the WHATWG Encoding standard's (ENCODINGS, LABELS), no other; each encoding is decoded with the
Python codec closest to it (GBK with GB18030, as the standard decodes it; Big5 with Big5-HKSCS, Shift_JIS with cp932,
EUC-KR with cp949), replacement and x-user-defined as the standard defines them. Bytes the encoding cannot decode
become U+FFFD.
"""

import codecs
import ipaddress
import re
from datetime import datetime
from typing import NamedTuple, cast

from app.links import absolute_uri

HTML = frozenset({"text/html", "application/xhtml+xml"})
BOMS = ((codecs.BOM_UTF8, "UTF-8"), (codecs.BOM_UTF16_BE, "UTF-16BE"), (codecs.BOM_UTF16_LE, "UTF-16LE"))
PRESCAN = 1024
_LOWER = r"[!#$%&'*+\-.^_`|~0-9a-z]+"  # an RFC 9110 token as fetch.MEDIA_TYPE has it, lowercased
_CHARSET = r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+"  # a token, as warc_record writes a charset that is one
_QUOTED = r'(?:[ !#-\[\]-~]|\\[\\"])+'  # else a quoted string: visible ASCII and spaces, " and \ escaped
_ESCAPED = re.compile(r'\\([\\"])')  # a quoted-pair in it
_LONE_PERCENT = re.compile(r"%(?![0-9A-Fa-f]{2})")
# The URI fetch.request_uri writes: http or https, a host (a name or address, an IPv6 address in brackets) with a port
# or none and no user information, a path, a query or none, no fragment.
TARGET = re.compile(
    r"(?P<origin>https?://(?:\[(?P<address>[^/?#@\]]+)\]|[^/?#@:\[\]]+)(?::(?P<port>[0-9]+))?)"
    r"(?P<rest>/[^?#]*(?:\?[^#]*)?)"
)
# The head warc_record writes, line by line (ASCII; the body's length is checked against the body).
HEAD = re.compile(
    r"WARC/1\.1\r\n"
    r"WARC-Type: resource\r\n"
    r"WARC-Record-ID: <urn:uuid:[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}>\r\n"
    r"WARC-Date: (?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)\r\n"
    r"WARC-Target-URI: (?P<uri>[!-~]+)\r\n"
    rf'Content-Type: (?P<media>{_LOWER}/{_LOWER})(?:; charset=(?:(?P<charset>{_CHARSET})|"(?P<quoted>{_QUOTED})"))?\r\n'
    r"Content-Length: (?P<length>0|[1-9][0-9]*)"
)
# The WHATWG Encoding standard's encodings (https://encoding.spec.whatwg.org/encodings.json): each one's Python codec
# (None: decoded() does it) and its labels.
ENCODINGS: dict[str, tuple[str | None, str]] = {
    "UTF-8": ("utf-8", "unicode-1-1-utf-8 unicode11utf8 unicode20utf8 utf-8 utf8 x-unicode20utf8"),
    "IBM866": ("cp866", "866 cp866 csibm866 ibm866"),
    "ISO-8859-2": ("iso8859-2", "csisolatin2 iso-8859-2 iso-ir-101 iso8859-2 iso88592 iso_8859-2 iso_8859-2:1987 "
        "l2 latin2"),
    "ISO-8859-3": ("iso8859-3", "csisolatin3 iso-8859-3 iso-ir-109 iso8859-3 iso88593 iso_8859-3 iso_8859-3:1988 "
        "l3 latin3"),
    "ISO-8859-4": ("iso8859-4", "csisolatin4 iso-8859-4 iso-ir-110 iso8859-4 iso88594 iso_8859-4 iso_8859-4:1988 "
        "l4 latin4"),
    "ISO-8859-5": ("iso8859-5", "csisolatincyrillic cyrillic iso-8859-5 iso-ir-144 iso8859-5 iso88595 iso_8859-5 "
        "iso_8859-5:1988"),
    "ISO-8859-6": ("iso8859-6", "arabic asmo-708 csiso88596e csiso88596i csisolatinarabic ecma-114 iso-8859-6 "
        "iso-8859-6-e iso-8859-6-i iso-ir-127 iso8859-6 iso88596 iso_8859-6 "
        "iso_8859-6:1987"),
    "ISO-8859-7": ("iso8859-7", "csisolatingreek ecma-118 elot_928 greek greek8 iso-8859-7 iso-ir-126 iso8859-7 "
        "iso88597 iso_8859-7 iso_8859-7:1987 sun_eu_greek"),
    "ISO-8859-8": ("iso8859-8", "csiso88598e csisolatinhebrew hebrew iso-8859-8 iso-8859-8-e iso-ir-138 iso8859-8 "
        "iso88598 iso_8859-8 iso_8859-8:1988 visual"),
    "ISO-8859-8-I": ("iso8859-8", "csiso88598i iso-8859-8-i logical"),
    "ISO-8859-10": ("iso8859-10", "csisolatin6 iso-8859-10 iso-ir-157 iso8859-10 iso885910 l6 latin6"),
    "ISO-8859-13": ("iso8859-13", "iso-8859-13 iso8859-13 iso885913"),
    "ISO-8859-14": ("iso8859-14", "iso-8859-14 iso8859-14 iso885914"),
    "ISO-8859-15": ("iso8859-15", "csisolatin9 iso-8859-15 iso8859-15 iso885915 iso_8859-15 l9"),
    "ISO-8859-16": ("iso8859-16", "iso-8859-16"),
    "KOI8-R": ("koi8-r", "cskoi8r koi koi8 koi8-r koi8_r"),
    "KOI8-U": ("koi8-u", "koi8-ru koi8-u"),
    "macintosh": ("mac-roman", "csmacintosh mac macintosh x-mac-roman"),
    "windows-874": ("cp874", "dos-874 iso-8859-11 iso8859-11 iso885911 tis-620 windows-874"),
    "windows-1250": ("cp1250", "cp1250 windows-1250 x-cp1250"),
    "windows-1251": ("cp1251", "cp1251 windows-1251 x-cp1251"),
    "windows-1252": ("cp1252", "ansi_x3.4-1968 ascii cp1252 cp819 csisolatin1 ibm819 iso-8859-1 iso-ir-100 "
        "iso8859-1 iso88591 iso_8859-1 iso_8859-1:1987 l1 latin1 us-ascii windows-1252 "
        "x-cp1252"),
    "windows-1253": ("cp1253", "cp1253 windows-1253 x-cp1253"),
    "windows-1254": ("cp1254", "cp1254 csisolatin5 iso-8859-9 iso-ir-148 iso8859-9 iso88599 iso_8859-9 "
        "iso_8859-9:1989 l5 latin5 windows-1254 x-cp1254"),
    "windows-1255": ("cp1255", "cp1255 windows-1255 x-cp1255"),
    "windows-1256": ("cp1256", "cp1256 windows-1256 x-cp1256"),
    "windows-1257": ("cp1257", "cp1257 windows-1257 x-cp1257"),
    "windows-1258": ("cp1258", "cp1258 windows-1258 x-cp1258"),
    "x-mac-cyrillic": ("mac-cyrillic", "x-mac-cyrillic x-mac-ukrainian"),
    "GBK": ("gb18030", "chinese csgb2312 csiso58gb231280 gb2312 gb_2312 gb_2312-80 gbk iso-ir-58 x-gbk"),
    "gb18030": ("gb18030", "gb18030"),
    "Big5": ("big5hkscs", "big5 big5-hkscs cn-big5 csbig5 x-x-big5"),
    "EUC-JP": ("euc_jp", "cseucpkdfmtjapanese euc-jp x-euc-jp"),
    "ISO-2022-JP": ("iso2022_jp", "csiso2022jp iso-2022-jp"),
    "Shift_JIS": ("cp932", "csshiftjis ms932 ms_kanji shift-jis shift_jis sjis windows-31j x-sjis"),
    "EUC-KR": ("cp949", "cseuckr csksc56011987 euc-kr iso-ir-149 korean ks_c_5601-1987 ks_c_5601-1989 ksc5601 "
        "ksc_5601 windows-949"),
    "replacement": (None, "csiso2022kr hz-gb-2312 iso-2022-cn iso-2022-cn-ext iso-2022-kr replacement"),
    "UTF-16BE": ("utf-16-be", "unicodefffe utf-16be"),
    "UTF-16LE": ("utf-16-le", "csunicode iso-10646-ucs-2 ucs-2 unicode unicodefeff utf-16 utf-16le"),
    "x-user-defined": (None, "x-user-defined"),
}  # fmt: skip
LABELS = {label: name for name, (_, labels) in ENCODINGS.items() for label in labels.split()}
SPACE = b"\t\n\x0c\r "  # ASCII whitespace
WHITESPACE = ("\t", "\n", "\x0c", "\r", " ")
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
_USER_DEFINED = {byte: 0xF780 + byte - 0x80 for byte in range(0x80, 0x100)}  # x-user-defined past ASCII


class NotAPage(ValueError):
    """An original that is not a page's WARC record as the fetch job stores it; `code` says how, with no content."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Captured(NamedTuple):
    url: str  # WARC-Target-URI: the URI the final request was for
    media_type: str  # type/subtype, lowercased; application/octet-stream when the reply named none
    charset: str | None  # as the reply named it
    body: bytes
    captured_at: str  # WARC-Date: when the fetch began, UTC, to the second


def read_record(record: bytes) -> Captured:
    """The page a stored original holds (see the module's docstring)."""
    head, separator, rest = record.partition(b"\r\n\r\n")
    try:
        found = HEAD.fullmatch(head.decode("ascii")) if separator else None
    except UnicodeDecodeError:
        found = None
    if found is None or not rest.endswith(b"\r\n\r\n") or found["length"] != str(len(rest) - 4):
        raise NotAPage("WARC_INVALID")  # the length compared as text: no int of any number of digits
    uri = found["uri"]
    if not _moment(found["date"]) or not _target(uri):
        raise NotAPage("WARC_INVALID")
    charset = found["charset"]
    if found["quoted"] is not None:
        charset = _ESCAPED.sub(r"\1", found["quoted"])
        if re.fullmatch(_CHARSET, charset):  # warc_record quotes a name only when it is no token
            raise NotAPage("WARC_INVALID")
    return Captured(uri, found["media"], charset, rest[:-4], found["date"])


def _target(uri: str) -> bool:
    """Whether `uri` is one fetch.request_uri writes (TARGET): an absolute URI by RFC 3986 once each % in its path or
    query that starts no escape is taken as "%25" (source_uri: fetch.PATH_SAFE keeps such a % as the address had it,
    the server took it, and warc_record wrote it so; ADR-050 point 3). Its host is checked as it is; in brackets only an
    IPv6 address (no IPvFuture, which request_uri never writes; absolute_uri takes no zone), and a port only as
    request_uri writes one, 1 to 65535 with no leading 0 (C-F02)."""
    found = TARGET.fullmatch(uri)
    if found is None or not absolute_uri(source_uri(uri)):
        return False
    port = found["port"]
    return _ipv6(found["address"]) and (port is None or (port[0] != "0" and len(port) <= 5 and int(port) <= 65_535))


def source_uri(uri: str) -> str:
    """A record's target URI (one _target takes) as a document's source has it: each % in its path or query that
    starts no escape written "%25" (canonical.checked takes every % as one), its escapes and an empty query as they
    are (ADR-058 point 4)."""
    found = TARGET.fullmatch(uri)
    return uri if found is None else found["origin"] + _LONE_PERCENT.sub("%25", found["rest"])


def _ipv6(address: str | None) -> bool:
    """Whether a host in brackets is an IPv6 address (None: the host is not in brackets)."""
    if address is None:
        return True
    try:
        ipaddress.IPv6Address(address)
    except ValueError:
        return False
    return True


def _moment(value: str) -> bool:
    """Whether `value`, written as warc_record writes a time, is a time that was (no 30 February, no leap second)."""
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _named(label: str | None) -> str | None:
    """The encoding a label names (the Encoding standard's get an encoding), None for none."""
    if label is None:
        return None
    return LABELS.get(label.strip("\t\n\x0c\r ").translate(_ASCII_LOWER))


def encoding(captured: Captured) -> str:
    """The encoding the page's body is decoded in, by its name in the Encoding standard (see the module's docstring)."""
    for bom, name in BOMS:
        if captured.body.startswith(bom):
            return name
    return _named(captured.charset) or prescan(captured.body[:PRESCAN]) or "UTF-8"


def decoded(captured: Captured) -> str:
    """The page's body as text, its byte order mark left out."""
    name = encoding(captured)
    body = captured.body
    for bom, bom_name in BOMS:
        if name == bom_name and body.startswith(bom):
            body = body[len(bom) :]
    if name == "replacement":  # labels of encodings no browser decodes (ISO-2022-KR, HZ): one U+FFFD for it all
        return "\ufffd" if body else ""
    if name == "x-user-defined":
        return body.decode("latin-1").translate(_USER_DEFINED)
    return body.decode(cast(str, ENCODINGS[name][0]), errors="replace")  # every other encoding has a codec


class _Out(Exception):
    """The prescan ran out of bytes."""


def prescan(data: bytes) -> str | None:
    """The encoding `data` declares, by the HTML standard's prescan of a byte stream (13.2.3.2): a UTF-16 XML
    declaration's first bytes; else the first <meta> that declares an encoding the standard has, comments and other
    markup passed over as that algorithm does (a UTF-16 one read as UTF-8, x-user-defined as windows-1252); else, once
    the bytes run out (a tag cut off by the end of `data` among them), an XML declaration's (get an XML encoding)."""
    if data.startswith(b"<\x00?\x00x\x00"):
        return "UTF-16LE"
    if data.startswith(b"\x00<\x00?\x00x"):
        return "UTF-16BE"
    try:
        return _meta_charset(data)
    except _Out:
        return _xml_encoding(data)


def _at(data: bytes, at: int) -> int:
    if at >= len(data):
        raise _Out
    return data[at]


def _letter(data: bytes, at: int) -> bool:
    return at < len(data) and (0x41 <= data[at] <= 0x5A or 0x61 <= data[at] <= 0x7A)


def _meta_charset(data: bytes) -> str:
    """The prescan's loop: an encoding, or _Out."""
    at = 0
    while True:
        if at >= len(data):
            raise _Out
        if data.startswith(b"<!--", at):
            at = data.find(b"-->", at + 2)  # its > preceded by two -, which may be <!--'s own
            if at < 0:
                raise _Out
            at += 2
        elif data[at : at + 5].lower() == b"<meta" and at + 5 < len(data) and data[at + 5] in SPACE + b"/":
            found, at = _meta(data, at + 5)
            if found is not None:
                return found
        elif data[at] == 0x3C and (_letter(data, at + 1) or (data[at + 1 : at + 2] == b"/" and _letter(data, at + 2))):
            while _at(data, at) not in SPACE and data[at] != 0x3E:
                at += 1
            name, _, at = _attribute(data, at)
            while name is not None:
                name, _, at = _attribute(data, at)
        elif data[at : at + 2] in (b"<!", b"</", b"<?"):
            at = data.find(b">", at + 1)
            if at < 0:
                raise _Out
        at += 1


def _meta(data: bytes, at: int) -> tuple[str | None, int]:
    """The encoding a <meta> whose attributes start at `at` declares (None for none, or none the standard has) and
    where its attributes end."""
    names: set[str] = set()
    pragma, need = False, None
    charset: str | None = None  # "" once a charset attribute named no encoding (the algorithm's failure)
    while True:
        name, value, at = _attribute(data, at)
        if name is None:
            break
        if name in names:
            continue
        names.add(name)
        if name == "http-equiv" and value == "content-type":
            pragma = True
        elif name == "content" and charset is None:
            found = _from_content(value)
            if found is not None:
                charset, need = found, True
        elif name == "charset":
            charset, need = _named(value) or "", False
    if need is None or (need and not pragma) or not charset:
        return None, at
    return {"UTF-16BE": "UTF-8", "UTF-16LE": "UTF-8", "x-user-defined": "windows-1252"}.get(charset, charset), at


def _lower(byte: int) -> int:
    return byte + 0x20 if 0x41 <= byte <= 0x5A else byte


def _attribute(data: bytes, at: int) -> tuple[str | None, str, int]:
    """The HTML standard's get an attribute at `at`: its name and value (A to Z lowercased) and where it ends; a None
    name at a > (no more attributes)."""
    while _at(data, at) in SPACE or data[at] == 0x2F:
        at += 1
    if data[at] == 0x3E:
        return None, "", at
    name = bytearray()
    while True:
        byte = _at(data, at)
        if byte == 0x3D and name:
            at += 1
            break
        if byte in SPACE:
            while _at(data, at) in SPACE:
                at += 1
            if data[at] != 0x3D:
                return name.decode("latin-1"), "", at
            at += 1
            break
        if byte in (0x2F, 0x3E):
            return name.decode("latin-1"), "", at
        name.append(_lower(byte))
        at += 1
    while _at(data, at) in SPACE:
        at += 1
    value = bytearray()
    quote = data[at]
    if quote in (0x22, 0x27):
        at += 1
        while (byte := _at(data, at)) != quote:
            value.append(_lower(byte))
            at += 1
        return name.decode("latin-1"), value.decode("latin-1"), at + 1
    if quote == 0x3E:
        return name.decode("latin-1"), "", at
    while True:
        value.append(_lower(data[at]))
        at += 1
        if _at(data, at) in SPACE or data[at] == 0x3E:
            return name.decode("latin-1"), value.decode("latin-1"), at


def _from_content(value: str) -> str | None:
    """The HTML standard's extracting a character encoding from a meta element's content (already lowercased)."""
    at = 0
    while (at := value.find("charset", at)) >= 0:
        at += 7
        while value[at : at + 1] in WHITESPACE:
            at += 1
        if value[at : at + 1] != "=":
            continue
        at += 1
        while value[at : at + 1] in WHITESPACE:
            at += 1
        if at >= len(value):
            return None
        if value[at] in "\"'":
            end = value.find(value[at], at + 1)
            return _named(value[at + 1 : end]) if end >= 0 else None
        end = at
        while end < len(value) and value[end] not in "\t\n\x0c\r ;":
            end += 1
        return _named(value[at:end])
    return None


def _xml_encoding(data: bytes) -> str | None:
    """The HTML standard's get an XML encoding: what an XML declaration at the very start says, UTF-16 as UTF-8."""
    end = data.find(b">")
    if not data.startswith(b"<?xml") or end < 0:
        return None
    at = data.find(b"encoding", 0, end)
    if at < 0:
        return None
    at += 8
    while at < len(data) and data[at] <= 0x20:
        at += 1
    if data[at : at + 1] != b"=":
        return None
    at += 1
    while at < len(data) and data[at] <= 0x20:
        at += 1
    quote = data[at : at + 1]
    close = data.find(quote, at + 1) if quote in (b'"', b"'") else -1
    if close < 0 or any(byte <= 0x20 for byte in data[at + 1 : close]):
        return None
    found = _named(data[at + 1 : close].decode("latin-1"))
    return "UTF-8" if found in ("UTF-16BE", "UTF-16LE") else found
