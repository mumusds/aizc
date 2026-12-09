"""A fetched page as its original holds it (T007 slice 2, ADR-055): the WARC record the fetch job stored (ADR-050 point
3, fetching.warc_record), read back, and its body decoded as a browser would choose its encoding.

`read_record` takes the record's bytes and gives the URI the page came from, when it was fetched (WARC-Date, which WARC
1.1 requires of every record, as the fetch job writes it: ADR-058 point 4), its media type and charset as the reply
named them, and the body; anything else is NotAPage, with a fixed code. `decoded` picks the encoding in the order the
WHATWG encoding sniffing algorithm does, simplified: a byte order mark, then the reply's charset, then a <meta> in the
first 1024 bytes, then UTF-8. A label is read as the WHATWG Encoding standard maps it where Python's codec differs
(gb2312 and gbk are decoded as GB18030, latin1 and ascii as windows-1252, a UTF-16 label in a <meta> as UTF-8); a
label of no encoding that standard has (UTF-7, a bytes-to-bytes codec) is passed over. Bytes the encoding cannot
decode become U+FFFD.
"""

import codecs
import re
from datetime import datetime
from typing import NamedTuple

HTML = frozenset({"text/html", "application/xhtml+xml"})
BOMS = ((codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be"))
PRESCAN = 1024
MOMENT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")  # WARC-Date as warc_record writes it
META = re.compile(rb"<meta\b[^>]*?charset\s*=\s*[\"']?\s*([A-Za-z0-9._:-]+)", re.IGNORECASE)
# WHATWG labels whose decoder is not the Python codec of the same name.
LABELS = {
    "gb2312": "gb18030", "gbk": "gb18030", "x-gbk": "gb18030", "chinese": "gb18030", "csgb2312": "gb18030",
    "iso-ir-58": "gb18030", "gb_2312": "gb18030", "gb_2312-80": "gb18030",
    "iso-8859-1": "cp1252", "latin1": "cp1252", "l1": "cp1252", "ascii": "cp1252", "us-ascii": "cp1252",
    "iso8859-1": "cp1252", "iso_8859-1": "cp1252", "windows-1252": "cp1252", "cp1252": "cp1252",
    "big5": "big5hkscs", "big5-hkscs": "big5hkscs", "x-x-big5": "big5hkscs", "cn-big5": "big5hkscs",
    "shift_jis": "cp932", "sjis": "cp932", "windows-31j": "cp932", "x-sjis": "cp932", "ms_kanji": "cp932",
    "euc-kr": "cp949", "ks_c_5601-1987": "cp949", "windows-949": "cp949",
    "utf8": "utf-8", "unicode-1-1-utf-8": "utf-8", "utf-16": "utf-16-le", "unicode": "utf-16-le",
    "windows-874": "cp874", "x-mac-cyrillic": "mac-cyrillic", "iso-8859-8-i": "iso8859-8", "x-cp1251": "cp1251",
}  # fmt: skip
# The WHATWG Encoding standard's encodings, as Python names their codecs: no other is used (Python's own include
# bytes-to-bytes codecs, base64 among them, that are no text encoding at all).
ALLOWED = frozenset(
    codecs.lookup(name).name
    for name in (
        "utf-8", "cp866", "iso8859-2", "iso8859-3", "iso8859-4", "iso8859-5", "iso8859-6", "iso8859-7", "iso8859-8",
        "iso8859-10", "iso8859-13", "iso8859-14", "iso8859-15", "iso8859-16", "koi8-r", "koi8-u", "mac-roman",
        "cp874", "cp1250", "cp1251", "cp1252", "cp1253", "cp1254", "cp1255", "cp1256", "cp1257", "cp1258",
        "mac-cyrillic", "gb18030", "big5hkscs", "euc_jp", "iso2022_jp", "cp932", "cp949", "utf-16-le", "utf-16-be",
    )
)  # fmt: skip


class NotAPage(ValueError):
    """An original that is not a page's WARC record as the fetch job stores it; `code` says how, with no content."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Captured(NamedTuple):
    url: str  # WARC-Target-URI: the URI the final request was for
    media_type: str  # type/subtype, lowercased; "" when the reply named none
    charset: str | None  # as the reply named it
    body: bytes
    captured_at: str  # WARC-Date: when the fetch began, UTC, to the second


def read_record(record: bytes) -> Captured:
    """The page a stored original holds (see the module's docstring)."""
    head, separator, rest = record.partition(b"\r\n\r\n")
    if not separator:
        raise NotAPage("WARC_INVALID")
    try:
        lines = head.decode("ascii").split("\r\n")
    except UnicodeDecodeError:
        raise NotAPage("WARC_INVALID") from None
    if lines[0] != "WARC/1.1":
        raise NotAPage("WARC_INVALID")
    fields: dict[str, str] = {}
    for line in lines[1:]:
        name, colon, value = line.partition(":")
        if not colon or name.lower() in fields:
            raise NotAPage("WARC_INVALID")
        fields[name.lower()] = value.strip()
    length = fields.get("content-length", "")
    if fields.get("warc-type") != "resource" or not length.isdigit() or "warc-target-uri" not in fields:
        raise NotAPage("WARC_INVALID")
    if not _moment(fields.get("warc-date", "")):
        raise NotAPage("WARC_INVALID")
    size = int(length)
    if len(rest) != size + 4 or rest[size:] != b"\r\n\r\n":
        raise NotAPage("WARC_INVALID")
    media, _, params = fields.get("content-type", "").partition(";")
    charset = None
    for param in params.split(";"):
        key, _, value = param.partition("=")
        if key.strip().lower() == "charset" and value.strip():
            charset = value.strip().strip('"')
    return Captured(fields["warc-target-uri"], media.strip().lower(), charset, rest[:size], fields["warc-date"])


def _moment(value: str) -> bool:
    """Whether `value` is a time as warc_record writes it, one that was (no 30 February, no leap second)."""
    if not MOMENT.fullmatch(value):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _codec(label: str | None, *, from_meta: bool = False) -> str | None:
    """The Python codec a WHATWG label decodes with, or None for one not to use."""
    if not label:
        return None
    name = label.strip().lower()
    if from_meta and name.startswith(("utf-16", "utf-32", "ucs-2", "unicode")):
        return "utf-8"  # a <meta> read as ASCII cannot be in UTF-16
    name = LABELS.get(name, name)
    try:
        found = codecs.lookup(name).name
    except LookupError:
        return None
    return found if found in ALLOWED else None


def encoding(captured: Captured) -> str:
    """The encoding the page's body is decoded with (see the module's docstring)."""
    for bom, name in BOMS:
        if captured.body.startswith(bom):
            return name
    chosen = _codec(captured.charset)
    if chosen:
        return chosen
    found = META.search(captured.body[:PRESCAN])
    chosen = _codec(found.group(1).decode("ascii"), from_meta=True) if found else None
    return chosen or "utf-8"


def decoded(captured: Captured) -> str:
    """The page's body as text, its byte order mark left out."""
    name = encoding(captured)
    body = captured.body
    for bom, bom_name in BOMS:
        if name == bom_name and body.startswith(bom):
            body = body[len(bom) :]
    return body.decode(name, errors="replace")
