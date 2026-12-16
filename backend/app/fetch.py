"""The public web fetcher (T006; ADR-047; docs/17 section 2; docs/09 section 5). Pages and images, and later
favicons and linked PDFs, are fetched only through `fetch`; the model egress (app.ai.outbound) lends it its lookup,
its address check and its pinned connections.

- Only http and https, each on its default port (80, 443). User info, ASCII control characters, backslashes and IPv6
  zones are refused; the host is the one a browser reaches (links.reached_host). A host that ends in a number must be
  written as a plain dotted-quad IPv4 address: any other spelling (0x7f.1, 2130706433, 127.1, a trailing dot,
  full-width digits) is refused as an obfuscated address.
- The name is resolved once per hop, on a resolver pool of its own; every address it resolves to must be public
  (outbound.is_public), and the connection goes only to those addresses, each exactly as resolved, so a rebinding
  name cannot swap them. TLS checks the certificate against the name. A test site of fetch_test_allow is let through,
  its port included; that list is empty except in development and tests.
- GET with a fixed User-Agent and Accept-Encoding: gzip; no cookies, no credentials, no proxy from the environment.
  A redirect (301, 302, 303, 307, 308) is followed at most MAX_REDIRECTS times, each hop checked as the first was;
  its body is read and checked as a 2xx reply's, then dropped, and its Location is resolved as RFC 3986 says (empty
  path segments kept, the fragment carried over when the Location has none).
- Every header line (of interim replies too) and trailer line must be a field line (no folding, no stray CR), and the
  framing must be unambiguous (RFC 9112 section 6; Transfer-Encoding only from HTTP/1.1); the media type does not
  matter. An explicit empty query ("?") is sent as it is.
- Only a 2xx reply is taken. Its body is read up to MAX_BODY bytes as received, and again once gzip is undone; past
  either the fetch fails, so a cut body is never taken as whole. A body short of its Content-Length, headers cut off
  at end of file, and a gzip stream that does not end fail too. A body with neither Content-Length nor chunked
  encoding ends where the connection does (HTTP/1.1 allows it), unless the deadline cut it.
- One deadline covers the lookups, connections and reads of every hop.
- A caller may have its say before each request is written (`sending`: the first hop's and every redirect's), once
  the connection is made: what it raises ends the fetch there, nothing written to that address. It is given the
  address the request is for and the deadline (on time.monotonic's clock): what it waits for counts against it.

Refused means nothing was sent to the address it names; Failed means the exchange did not give a usable reply. Both
carry a fixed reason code, safe to record, that the fetching job maps to error codes and remedies.
"""

import contextlib
import datetime
import functools
import http.client
import ipaddress
import re
import socket
import ssl
import time
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from urllib.parse import quote, urlsplit

from app.ai import outbound
from app.config import AppConfig, ProxyEndpoint
from app.links import reached_host

MAX_BODY = 10 * 1024 * 1024  # a page once decoded, or an image (docs/09 section 5)
MAX_REDIRECTS = 5
MAX_PROXY_REPLY = 64 * 1024  # the egress proxy's reply to CONNECT, its status line and field lines together
READ_CHUNK = 64 * 1024
DEFAULT_PORT = {"http": 80, "https": 443}
REDIRECTS = frozenset({301, 302, 303, 307, 308})
USER_AGENT = "techvault-fetch/1"
PATH_SAFE = "/%:@!$&'()*+,;=~"  # existing escapes are kept; anything else a URI does not hold is escaped as UTF-8
# RFC 9110 section 5: a field line is a token, a colon and a value of visible characters, spaces and tabs (obs-text
# included); a line of folding, or one without a colon, is none. RFC 9112 section 2.2 lets a bare LF end a line.
TOKEN = rb"[!#$%&'*+\-.^_`|~0-9A-Za-z]++"
FIELD_LINE = re.compile(TOKEN + rb":[\t\x20-\x7e\x80-\xff]*+\r?\n")
MAX_TRAILER_LINES = 100  # as many as http.client allows header lines
# RFC 9112 section 7.1: hex digits, extensions (; name, or ; name = token or quoted-string, whitespace allowed only
# around ; and =), CRLF; nothing else. Every quantifier is possessive and no two parts can take the same byte, so a
# line is matched in one pass: a match cannot be cut short by the deadline, which only shuts the socket down.
QUOTED = rb'"(?:[\t \x21\x23-\x5b\x5d-\x7e\x80-\xff]|\\[\t \x21-\x7e\x80-\xff])*+"'
EXTENSION = rb"[ \t]*+;[ \t]*+" + TOKEN + rb"(?:[ \t]*+=[ \t]*+(?:" + TOKEN + rb"|" + QUOTED + rb"))?+"
CHUNK_SIZE = re.compile(rb"([0-9A-Fa-f]++)(?:" + EXTENSION + rb")*+\r\n")
# RFC 3986 appendix B: the five parts of a reference, each None when absent (not only when empty)
REFERENCE = re.compile(r"^(?:([^:/?#]+):)?(?://([^/?#]*))?([^?#]*)(?:\?([^#]*))?(?:#(.*))?$", re.S)
DIGITS = re.compile(rb"[0-9]++")
# RFC 9112 section 4: the version, a three-digit status code, then a reason phrase after a space (a bare CRLF after
# the code is taken too, as browsers do)
STATUS_LINE = re.compile(rb"HTTP/1\.[0-9] [1-9][0-9]{2}(?: [\t\x20-\x7e\x80-\xff]*+)?\r?\n")
MEDIA_TYPE = re.compile(r"[!#$%&'*+\-.^_`|~0-9a-z]+/[!#$%&'*+\-.^_`|~0-9a-z]+")  # token/token, lowercased


class Refused(Exception):
    """An address the fetcher does not reach; nothing was sent to it. `reason` is a fixed code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Failed(Exception):
    """The fetch did not give a usable reply. `status` is that of the last reply whose status line came, if any;
    `retry_after`, for a 429 or 503 reply, the seconds its Retry-After field asks the client to wait (_retry_after)."""

    def __init__(self, reason: str, status: int | None = None, retry_after: float | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status
        self.retry_after = retry_after


RETRY_AFTER_STATUSES = frozenset({429, 503})  # the statuses RFC 9110 section 10.2.3 and RFC 6585 give it with
RETRY_AFTER_MAX = 10**9  # seconds; a longer number is taken as this (the job caps its wait at an hour anyway)
RETRY_AFTER_DIGITS = 9  # a number with more significant digits is at least RETRY_AFTER_MAX (ten digits)


def _retry_after(response: http.client.HTTPResponse) -> float | None:
    """The wait a 429 or 503 reply asks for in its one Retry-After field (RFC 9110 section 10.2.3): a number of
    seconds (leading zeros and all), or an HTTP date in any of its three forms, each in GMT (section 5.6.7; seconds
    from now, none when it has passed). None for any other status, for no field or more than one, and for a value that
    is neither."""
    if response.status not in RETRY_AFTER_STATUSES:
        return None
    values = response.headers.get_all("Retry-After") or []
    if len(values) != 1:
        return None
    value = values[0].strip(" \t")
    if value.isascii() and value.isdigit():
        digits = value.lstrip("0") or "0"
        return float(RETRY_AFTER_MAX if len(digits) > RETRY_AFTER_DIGITS else min(int(digits), RETRY_AFTER_MAX))
    now = datetime.datetime.now(datetime.UTC)
    when = http_date(value, now)
    return None if when is None else max(0.0, (when - now).total_seconds())


_DAY = "(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)"
_WEEKDAY = "(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)"
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_MONTH = f"({'|'.join(_MONTHS)})"
_TIME = r"([0-9]{2}):([0-9]{2}):([0-9]{2})"
# RFC 9110 section 5.6.7, case-sensitive, ASCII digits only: each form's pattern, and its groups of day, month, year,
# hour, minute, second
HTTP_DATES = (
    (re.compile(rf"{_DAY}, ([0-9]{{2}}) {_MONTH} ([0-9]{{4}}) {_TIME} GMT"), (1, 2, 3, 4, 5, 6)),  # IMF-fixdate
    (re.compile(rf"{_WEEKDAY}, ([0-9]{{2}})-{_MONTH}-([0-9]{{2}}) {_TIME} GMT"), (1, 2, 3, 4, 5, 6)),  # rfc850-date
    (re.compile(rf"{_DAY} {_MONTH} ( [0-9]|[0-9]{{2}}) {_TIME} ([0-9]{{4}})"), (2, 1, 6, 3, 4, 5)),  # asctime-date
)


def http_date(value: str, now: datetime.datetime) -> datetime.datetime | None:
    """An HTTP date in one of its three forms (RFC 9110 section 5.6.7), in GMT; None for anything else, a day that
    does not exist included. A two-digit year makes the latest date that is not more than 50 years after `now` (one
    that would be is the century before's); a second of 60 is a leap second's (the next minute's first, or the latest
    instant a datetime holds after the year 9999's last minute)."""
    for pattern, order in HTTP_DATES:
        found = pattern.fullmatch(value)
        if found is None:
            continue
        day, month, year, hour, minute, second = (found.group(index) for index in order)
        number, months, days = int(year), _MONTHS.index(month) + 1, int(day)
        hours, minutes, seconds = int(hour), int(minute), int(second)
        if hours > 23 or minutes > 59 or seconds > 60:
            return None
        if len(year) == 2:
            number = now.year + 50 - (now.year + 50 - number) % 100
            limit = (now.year + 50, now.month, now.day, now.hour, now.minute, now.second)
            if (number, months, days, hours, minutes, seconds) > limit:
                number -= 100
        try:
            start = datetime.datetime(number, months, days, hours, minutes, tzinfo=datetime.UTC)
        except ValueError:
            return None
        try:
            return start + datetime.timedelta(seconds=seconds)
        except OverflowError:  # the leap second of 31 December 9999: past what a datetime holds, the last it does
            return datetime.datetime.max.replace(tzinfo=datetime.UTC)
    return None


@dataclass(frozen=True)
class Page:
    url: str  # the address the body came from, after redirects
    status: int
    media_type: str  # type/subtype, lowercased; "" when the reply named none or no valid one
    charset: str | None
    body: bytes  # the content coding undone


class _BodyTooLarge(Exception):
    pass


class _BadFraming(http.client.HTTPException):
    """A header or trailer line, a chunk's size line or its end is not what RFC 9110 and RFC 9112 allow."""


class _Recorded:
    """The reply's file, keeping the lines read while `on`: the final header block as it came, before the MIME
    parser http.client hands it to reads it its own way (a line without a colon there ends the headers unseen, and a
    multipart type makes it look for parts in a body it is not given)."""

    def __init__(self, fp: Any) -> None:
        self.fp = fp
        self.lines: list[bytes] = []
        self.on = True

    def readline(self, *args: Any) -> bytes:
        line: bytes = self.fp.readline(*args)
        if self.on:
            self.lines.append(line)
        return line

    def __getattr__(self, name: str) -> Any:
        return getattr(self.fp, name)


class _PageResponse(outbound._BoundedResponse):
    """The egress's bounded reply, read strictly where http.client is lenient: every line of each header block (the
    interim replies' included) and of a chunked body's trailer must be a field line (RFC 9110 section 5); a chunk's
    size line must be hex digits, then well-formed extensions, then CRLF (http.client takes whatever int(size, 16)
    takes: 0x5, +5, 5_0); a chunk's data must be followed by CRLF (http.client tosses the two bytes unread); a size
    past MAX_BODY is too large; a trailer has at most MAX_TRAILER_LINES lines."""

    def begin(self) -> None:
        self._version = ""  # of the status line last read, as sent: http.client reads HTTP/1.2 as 1.1
        self._recorded = _Recorded(self.fp)
        self.fp = cast(Any, self._recorded)
        try:
            super().begin()
            # every parameter is read to find the charset; a multipart type's the email parser has read already
            self.charset: str | None = self.headers.get_content_charset()
        except ValueError:  # a continuation number int() refuses (more than 4300 digits), a NUL in a charset's name
            self._close_conn()  # type: ignore[attr-defined]
            raise (
                http.client.IncompleteRead(b"") if self.cut_off() else _BadFraming("unreadable parameters")
            ) from None
        self._recorded.on = False

    def _read_status(self) -> tuple[str, int, str]:
        """As the egress's (interim 1xx replies skipped, the final status handed to `seen`), but each interim header
        block is checked as the final one is, and dropped before the next is read: only one block is ever kept."""
        while True:  # a stream of interim replies ends at the deadline, which shuts the socket down
            self._recorded.lines.clear()
            version, status, reason = self._status_line()
            self._version = version
            self._recorded.lines.clear()  # the status line is no field line
            if status >= 200:
                self._seen(status)
                return version, status, reason
            http.client._read_headers(self.fp)  # type: ignore[attr-defined]  # at most 100 lines of 64 KiB
            if self.cut_off():  # a reply cut off in its headers, as for the final block
                self._close_conn()  # type: ignore[attr-defined]
                raise http.client.IncompleteRead(b"")
            if not self.well_formed():
                self._close_conn()  # type: ignore[attr-defined]
                raise _BadFraming("bad interim header block")

    def _status_line(self) -> tuple[str, int, str]:
        """The status line, read here rather than by http.client, as RFC 9112 section 4 has it: HTTP/1.x, a code of
        three digits from 100 (http.client's int() takes 0200, +200 and 2_00 as 200, and refuses 099, 20 or a line too
        long as if the connection had failed). No line at all is no reply; a line ended by the end of the file is a
        reply cut off; any other line that is not a status line is bad framing."""
        line: bytes = self.fp.readline(http.client._MAXLINE + 1)  # type: ignore[attr-defined]
        if not line:
            raise http.client.RemoteDisconnected("Remote end closed connection without response")
        if len(line) > http.client._MAXLINE:  # type: ignore[attr-defined]  # line end included
            self._close_conn()  # type: ignore[attr-defined]
            raise _BadFraming("status line too long")
        if not line.endswith(b"\n"):
            self._close_conn()  # type: ignore[attr-defined]
            raise http.client.IncompleteRead(b"")
        if not STATUS_LINE.fullmatch(line):
            self._close_conn()  # type: ignore[attr-defined]
            raise _BadFraming("bad status line")
        return line[:8].decode("ascii"), int(line[9:12]), line[13:].rstrip(b"\r\n").decode("iso-8859-1")

    def well_formed(self) -> bool:
        """Whether every line of the header block last read is a field line and its framing fields are
        unambiguous (_framed): whatever the status, interim and bodiless replies included. A block cut off at end of
        file (no blank line) is cut_off()'s to report."""
        *fields, last = self._recorded.lines or [b""]
        if last not in (b"\r\n", b"\n", b"") or not all(FIELD_LINE.fullmatch(line) for line in fields):
            return False
        return _framed(fields, self._version)

    def _read_and_discard_trailer(self) -> None:
        for _ in range(MAX_TRAILER_LINES + 1):
            line: bytes = self.fp.readline(http.client._MAXLINE + 1)  # type: ignore[attr-defined]
            if not line:
                raise http.client.IncompleteRead(b"")
            if line in (b"\r\n", b"\n"):
                return
            if not FIELD_LINE.fullmatch(line):
                break
        self._close_conn()  # type: ignore[attr-defined]
        raise _BadFraming("bad trailer")

    def _get_chunk_left(self) -> int | None:
        if self.chunk_left == 0:  # the end of a chunk's data
            if self._safe_read(2) != b"\r\n":  # type: ignore[attr-defined]  # IncompleteRead when cut off
                self._close_conn()  # type: ignore[attr-defined]
                raise _BadFraming("chunk data not followed by CRLF")
            self.chunk_left = None
        left: int | None = super()._get_chunk_left()  # type: ignore[misc]
        return left

    def _read_next_chunk_size(self) -> int:
        line = self.fp.readline(http.client._MAXLINE + 1)  # type: ignore[attr-defined]
        if not line:
            raise http.client.IncompleteRead(b"")
        size = CHUNK_SIZE.fullmatch(line)
        if size is None:
            self._close_conn()  # type: ignore[attr-defined]
            raise _BadFraming("bad chunk size line")
        digits = size.group(1).lstrip(b"0") or b"0"  # the number of digits bounds the value before it is made
        if len(digits) > 8 or int(digits, 16) > MAX_BODY:  # MAX_BODY has 7 hex digits
            self._close_conn()  # type: ignore[attr-defined]
            raise _BodyTooLarge
        return int(digits, 16)


def _reach(proxy: ProxyEndpoint | None, candidates: list[outbound.Candidate], port: int, end: float) -> socket.socket:
    """A TCP connection to the first checked candidate that accepts: directly, or through the egress proxy."""
    return outbound._connect(candidates, end) if proxy is None else _tunnel(proxy, candidates, port, end)


def _tunnel(proxy: ProxyEndpoint, candidates: list[outbound.Candidate], port: int, end: float) -> socket.socket:
    """A tunnel through the egress proxy (RFC 9110 section 9.3.6) to the first checked candidate it connects to.
    CONNECT names the checked address, never the host name: the proxy goes where the fetcher checked, resolving
    nothing itself, and checks the address once more by its own rules. Each candidate gets a connection of its own to
    the proxy, its name resolved anew (a replaced proxy container answers at its new address); a reply that opens no
    tunnel (_tunnelled) is that candidate not accepting, and the next is tried."""
    for candidate in candidates:
        try:
            proxies = outbound.resolve(proxy.host, proxy.port, end, "fetch")
        except outbound.Unavailable:
            raise TimeoutError("the proxy's name was not resolved in time") from None
        except outbound.Refused:
            raise OSError("the proxy's name does not resolve") from None
        sock = outbound._connect(proxies, end)  # no proxy address accepting: nothing else to try
        host = f"[{candidate.ip}]" if candidate.ip.version == 6 else str(candidate.ip)
        authority = f"{host}:{port}".encode("ascii")
        try:
            sock.settimeout(outbound._left(end))
            sock.sendall(b"CONNECT " + authority + b" HTTP/1.1\r\nHost: " + authority + b"\r\n\r\n")
            if _tunnelled(sock, end):
                return sock
        except OSError:
            pass  # a timeout included: the next _connect raises it again once the time is up
        sock.close()
    raise OSError("the proxy reached no checked address")


def _tunnelled(sock: socket.socket, end: float) -> bool:
    """Whether the proxy's reply to CONNECT is 2xx, which opens the tunnel (any Content-Length or Transfer-Encoding in
    it is ignored, RFC 9110 section 9.3.6). The reply is read up to its blank line one byte at a time, so no byte of
    the tunnel is read as the proxy's, and at most MAX_PROXY_REPLY bytes; its status line and field lines must be as
    ADR-047 point 4 has them. A reply that is not, or the proxy closing first, opens nothing."""
    lines: list[bytes] = []
    line = bytearray()
    read = 0
    while not lines or lines[-1] not in (b"\r\n", b"\n"):
        if read == MAX_PROXY_REPLY:
            return False
        sock.settimeout(outbound._left(end))
        byte = sock.recv(1)
        if not byte:
            return False
        read += 1
        line += byte
        if byte == b"\n":
            lines.append(bytes(line))
            line.clear()
    status, fields = lines[0], lines[1:-1]
    if not STATUS_LINE.fullmatch(status) or not all(FIELD_LINE.fullmatch(field) for field in fields):
        return False
    return status[9:10] == b"2"


class _PageHTTP(outbound._PinnedHTTP):
    """The egress's pinned connection, through the egress proxy when there is one."""

    def __init__(
        self, host: str, port: int, candidates: list[outbound.Candidate], end: float, proxy: ProxyEndpoint | None
    ) -> None:
        super().__init__(host, port, candidates, end)
        self._proxy = proxy

    def connect(self) -> None:
        self.sock = self.pinned = _reach(self._proxy, self._candidates, self.port, self._end)


class _PageHTTPS(outbound._PinnedHTTPS):
    """The egress's pinned TLS connection, through the egress proxy when there is one (TLS then runs inside the
    tunnel, its certificate checked against the name as ever), except that a connection closed without TLS's
    close_notify is an error (suppress_ragged_eofs off), not an end of file: where a body ends where the connection
    does, a cut then cannot pass for the whole body."""

    def __init__(
        self,
        host: str,
        port: int,
        candidates: list[outbound.Candidate],
        end: float,
        context: ssl.SSLContext,
        proxy: ProxyEndpoint | None,
    ) -> None:
        super().__init__(host, port, candidates, end, context)
        self._proxy = proxy

    def connect(self) -> None:
        raw = _reach(self._proxy, self._candidates, self.port, self._end)
        try:
            raw.settimeout(outbound._left(self._end))  # the handshake gets only what is left
            self.sock = self.pinned = self._tls.wrap_socket(raw, server_hostname=self.host, suppress_ragged_eofs=False)
        except BaseException:
            raw.close()
            raise


class _Gunzip:
    """gzip undone member after member (RFC 1952 allows several), the output never past MAX_BODY + 1 bytes."""

    def __init__(self) -> None:
        self._member = zlib.decompressobj(zlib.MAX_WBITS | 16)
        self._open = False  # the current member has been given bytes and has not ended
        self._ended = 0  # members that ended
        self.out = bytearray()

    def feed(self, data: bytes) -> None:
        while data:
            self._open = True
            # at least one byte of room: a max_length of 0 would mean no limit at all
            self.out += self._member.decompress(data, MAX_BODY + 1 - len(self.out))
            if len(self.out) > MAX_BODY:
                raise _BodyTooLarge
            if self._member.eof:
                data = self._member.unused_data
                self._member = zlib.decompressobj(zlib.MAX_WBITS | 16)
                self._open = False
                self._ended += 1
            else:
                data = self._member.unconsumed_tail  # empty: output stops early only at the cap, which raised

    def ended(self) -> bool:
        """At least one member came, and the last one ended: no bytes at all are no gzip stream."""
        return self._ended > 0 and not self._open


def _unsafe(url: str) -> bool:
    """ASCII control characters, which urlsplit would silently drop (tabs, line breaks), and backslashes,
    which a browser reads as slashes and urlsplit does not, so the two would read different hosts."""
    return any(ord(c) < 0x20 or ord(c) == 0x7F for c in url) or "\\" in url


def _target(config: AppConfig, url: str) -> tuple[str, str, int, str]:
    """Scheme, host to look up, port and request path; Refused for an address the fetcher does not reach. Every
    error parsing or converting the address (a number too long to convert, a lone surrogate) is a bad_url."""
    if _unsafe(url):
        raise Refused("bad_url")
    try:
        url.encode("utf-8")  # the fragment too, which is never sent but comes back in Page.url
        parts = urlsplit(url)
        port = parts.port
        host = reached_host(url)
        path = quote(parts.path or "/", safe=PATH_SAFE)
        query = cast(re.Match[str], REFERENCE.match(url)).group(4)  # None when absent; "" for a bare "?", kept
        target = path if query is None else f"{path}?{quote(query, safe=PATH_SAFE + '?')}"
    except ValueError:  # UnicodeError included
        raise Refused("bad_url") from None
    if parts.scheme not in DEFAULT_PORT:
        raise Refused("bad_scheme")
    if "@" in parts.netloc:
        raise Refused("credentials")
    if host is None or not parts.hostname:
        raise Refused("bad_url")
    if host.rstrip(".") == "localhost" or host.rstrip(".").endswith(".localhost"):  # never looked up (RFC 6761)
        raise Refused("address_not_allowed")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if isinstance(literal, ipaddress.IPv4Address) and parts.hostname != host:
        raise Refused("obfuscated_address")
    default = DEFAULT_PORT[parts.scheme]
    port = default if port is None else port
    if port != default and not any(site.port == port for site in config.fetch_test_allow):
        raise Refused("port_not_allowed")
    return parts.scheme, host, port, target


def request_uri(config: AppConfig, url: str) -> str:
    """The absolute URI a fetch of `url` asks for: its scheme, the host it reaches (in ASCII; an IPv6 address in
    brackets), the port unless the scheme's own, and the path and query as the request line carries them; no fragment.
    Refused as the fetch is."""
    scheme, host, port, target = _target(config, url)
    named = f"[{host}]" if ":" in host else host
    return f"{scheme}://{named}{'' if port == DEFAULT_PORT[scheme] else f':{port}'}{target}"


def _allowed(config: AppConfig, candidate: outbound.Candidate, scheme: str, port: int) -> bool:
    ip = candidate.ip
    if ip.is_link_local or (candidate.family == socket.AF_INET6 and candidate.sockaddr[3]):  # scope id
        return False
    if any(site.ip == ip and site.port == port for site in config.fetch_test_allow):
        return True
    return port == DEFAULT_PORT[scheme] and outbound.is_public(ip)


def _media_type(response: http.client.HTTPResponse) -> str:
    value = response.headers.get("Content-Type")
    media = "" if value is None else value.partition(";")[0].strip(" \t").lower()
    return media if MEDIA_TYPE.fullmatch(media) else ""


def _framed(fields: Iterable[bytes], version: str) -> bool:
    """One header block's framing fields, from its raw field lines (RFC 9112 section 6): Transfer-Encoding only in an
    HTTP/1.1 reply (in any other it is faulty framing, section 6.1), one field, exactly chunked, never beside
    Content-Length; Content-Length values all digits and agreeing (05 and 5 agree). Anything else (two lengths, a
    coding before chunked) is no reply that can be taken, whatever its status. Values are checked as they come, one
    line at a time, and the first that fails, or the second of the two fields, ends the check: nothing of a block's
    values is kept."""
    chunked = False
    length: bytes | None = None  # the first, without its leading zeros
    for line in fields:
        name, _, value = line.partition(b":")
        name = name.lower()
        if name == b"transfer-encoding":
            if chunked or length is not None or version != "HTTP/1.1" or value.strip(b" \t\r\n").lower() != b"chunked":
                return False
            chunked = True
        elif name == b"content-length":
            if chunked:
                return False
            for item in value.strip(b" \t\r\n").split(b","):
                digits = item.strip(b" \t")
                if not DIGITS.fullmatch(digits) or (length is not None and digits.lstrip(b"0") != length):
                    return False
                length = digits.lstrip(b"0")
    return True


def _length(response: http.client.HTTPResponse) -> None:
    """The body's length from Content-Length, its framing checked already (_framed): http.client reads only the first
    header, and not "5, 5". Past MAX_BODY's digits the number is not made at all (int() refuses strings of more than
    4300 digits). A chunked body, or one with neither field, ends as http.client reads it."""
    value = response.headers.get("Content-Length")
    if value is None or response.headers.get("Transfer-Encoding") is not None:
        return
    digits = value.partition(",")[0].strip(" \t").lstrip("0") or "0"
    response.length = MAX_BODY + 1 if len(digits) > len(str(MAX_BODY)) else int(digits)


def _body(response: http.client.HTTPResponse) -> bytes:
    """The body with its content coding undone; Failed or _BodyTooLarge when it cannot be taken whole."""
    if response.status == 204:  # no body, whatever the headers say
        return b""
    _length(response)
    codings = [
        coding.strip(" \t").lower()
        for value in response.headers.get_all("Content-Encoding") or []
        for coding in value.split(",")
    ]
    codings = [coding for coding in codings if coding not in ("", "identity")]
    if codings not in ([], ["gzip"], ["x-gzip"]):
        raise Failed("unsupported_encoding", response.status)
    if response.length is not None and response.length > MAX_BODY:
        raise _BodyTooLarge
    gunzip = _Gunzip() if codings else None
    plain = bytearray()
    received = 0
    # read1 returns what has arrived rather than waiting for a whole READ_CHUNK, and never more than one byte past
    # the cap: a peer that sends past the cap (as received, or once gunzipped) and holds the connection open ends the
    # fetch now, not at the deadline
    while piece := response.read1(min(READ_CHUNK, MAX_BODY + 1 - received)):
        received += len(piece)
        if received > MAX_BODY:
            raise _BodyTooLarge
        if gunzip is None:
            plain += piece
        else:
            try:
                gunzip.feed(piece)
            except zlib.error:
                raise Failed("bad_encoding", response.status) from None
    if response.length:  # bytes the Content-Length announced that never came
        raise Failed("incomplete_reply", response.status)
    if gunzip is None:
        return bytes(plain)
    if not gunzip.ended():
        raise Failed("incomplete_reply", response.status)
    return bytes(gunzip.out)


def _without_dots(path: str) -> str:
    """RFC 3986 section 5.2.4: remove_dot_segments, which keeps empty segments (urljoin drops them). The input buffer
    is path[i:n], read with a cursor rather than copied at each step, so a long path takes linear time."""
    out: list[str] = []
    i, n = 0, len(path)
    while i < n:
        if path.startswith("../", i, n):  # A
            i += 3
        elif path.startswith(("./", "/./"), i, n):  # A drops "./"; B makes the buffer "/" and the rest
            i += 2
        elif n - i == 2 and path.startswith("/.", i, n):  # B: the buffer becomes "/"
            n = i + 1
        elif path.startswith("/../", i, n):  # C
            i += 3
            if out:
                out.pop()
        elif n - i == 3 and path.startswith("/..", i, n):
            n = i + 1
            if out:
                out.pop()
        elif n - i <= 2 and path[i:n] in (".", ".."):  # D; the length first, so no long slice is ever made
            i = n
        else:  # E: the first segment, its leading "/" included, moves to the output
            cut = path.find("/", i + 1, n)
            cut = n if cut < 0 else cut
            out.append(path[i:cut])
            i = cut
    return "".join(out)


def _resolve(base: str, reference: str) -> str:
    """RFC 3986 section 5.2.2, strictly, and a reference without a fragment inherits the base's (RFC 9110 section
    10.2.2). urljoin would drop empty path segments (images//cover.png) and the fragment."""
    b = cast(re.Match[str], REFERENCE.match(base))  # every string matches: each part may be absent
    r = cast(re.Match[str], REFERENCE.match(reference))
    scheme, authority, path, query, fragment = r.groups()
    if scheme is None:
        scheme = b.group(1)
        if authority is None:
            authority = b.group(2)
            if path == "":  # the base's path as it is, dot segments and all
                path = b.group(3)
                query = b.group(4) if query is None else query
            else:
                if not path.startswith("/"):
                    base_path = b.group(3)
                    path = (
                        "/" if b.group(2) is not None and base_path == "" else base_path[: base_path.rfind("/") + 1]
                    ) + path
                path = _without_dots(path)
        else:
            path = _without_dots(path)
    else:
        path = _without_dots(path)
    if fragment is None:
        fragment = b.group(5)
    return (
        f"{scheme}:"
        + ("" if authority is None else f"//{authority}")
        + path
        + ("" if query is None else f"?{query}")
        + ("" if fragment is None else f"#{fragment}")
    )


def _redirect(url: str, response: http.client.HTTPResponse) -> str:
    """Where a redirect points, made absolute. A Location sent as UTF-8 is read as UTF-8, as a browser does."""
    locations = response.headers.get_all("Location") or []
    if len(locations) != 1:  # one, even if empty: an empty reference is the current address (RFC 3986 section 5.2.2)
        raise Failed("bad_redirect", response.status)
    try:
        location = locations[0].strip(" \t").encode("latin-1").decode("utf-8")
    except UnicodeError:
        raise Failed("bad_redirect", response.status) from None
    if _unsafe(location):  # checked before resolving, which urlsplit-based code would do without tabs and newlines
        raise Refused("bad_url")
    return _resolve(url, location)  # the next hop's _target refuses what is no address it reaches


Sending = Callable[[str, float], contextlib.AbstractContextManager[object]]  # the hop's address, the deadline


def _exchange(
    config: AppConfig,
    url: str,
    end: float,
    accept: str,
    trust: Path | None,
    unwanted: tuple[str, ...],
    sending: Sending | None,
    unwanted_url: Callable[[str], bool] | None,
) -> Page | str:
    """One hop: the page, or where a redirect points."""
    scheme, host, port, path = _target(config, url)
    if unwanted_url is not None and unwanted_url(url):  # before its name is looked up or anything is connected
        raise Failed("unwanted_media")
    try:
        candidates = outbound.resolve(host, port, end, "fetch")
    except outbound.Unavailable:
        raise Failed("timed_out") from None
    except outbound.Refused:
        raise Failed("unresolvable") from None
    if not candidates or not all(_allowed(config, c, scheme, port) for c in candidates):
        raise Refused("address_not_allowed")
    checked = list(dict.fromkeys(candidates))
    conn: _PageHTTP | _PageHTTPS
    if scheme == "https":
        try:
            context = ssl.create_default_context(cafile=None if trust is None else str(trust))
        except (OSError, ValueError):
            raise Failed("connection_failed") from None
        conn = _PageHTTPS(host, port, checked, end, context, config.egress_proxy)
    else:
        conn = _PageHTTP(host, port, checked, end, config.egress_proxy)
    conn.response_class = functools.partial(_PageResponse, seen=conn._saw)  # type: ignore[assignment]
    try:  # connect before the timer starts, so the timer never fires while there is no socket to shut down
        conn.connect()
    except ssl.SSLCertVerificationError:
        conn.close()
        raise Failed("certificate_invalid") from None
    except OSError:  # TimeoutError and other ssl errors included
        conn.close()
        raise Failed("timed_out" if time.monotonic() >= end else "connection_failed") from None
    deadline = outbound._Deadline(conn, end)
    try:
        with deadline:
            if deadline.passed():
                raise TimeoutError("timed out before anything was written")
            headers = {"User-Agent": USER_AGENT, "Accept": accept, "Accept-Encoding": "gzip", "Connection": "close"}
            with sending(url, end) if sending is not None else contextlib.nullcontext():
                conn.request("GET", path, headers=headers)
            with conn.getresponse() as response:
                if cast(outbound._BoundedResponse, response).cut_off():
                    raise Failed("incomplete_reply", response.status)
                # a line that is no field line (no colon, say) would end the headers for http.client's parser: those
                # after it, a Content-Length among them, would be lost unseen
                if not cast(_PageResponse, response).well_formed():
                    raise Failed("bad_framing", response.status)
                redirect = response.status in REDIRECTS
                if not redirect and not 200 <= response.status < 300:
                    raise Failed("http_status", response.status, _retry_after(response))
                if not redirect and unwanted and _media_type(response).startswith(unwanted):
                    raise Failed("unwanted_media", response.status)  # its body is not read
                body = _body(response)  # a redirect's too, then dropped: one cut off or framed wrongly is not followed
                if cast(outbound._BoundedResponse, response).cut_off():  # a chunked body's trailer cut off
                    raise Failed("incomplete_reply", response.status)
                location = _redirect(url, response) if redirect else None
    except Failed as failure:  # a body short because the timer shut the socket down is late, not incomplete
        if deadline.passed():
            raise Failed("timed_out", failure.status) from None
        raise
    except _BodyTooLarge:
        raise Failed("timed_out" if deadline.passed() else "too_large", conn.status) from None
    except (http.client.IncompleteRead, ssl.SSLEOFError):  # a chunk cut off; TLS closed without close_notify
        raise Failed("timed_out" if deadline.passed() else "incomplete_reply", conn.status) from None
    except _BadFraming:
        raise Failed("timed_out" if deadline.passed() else "bad_framing", conn.status) from None
    except (OSError, http.client.HTTPException):
        raise Failed("timed_out" if deadline.passed() else "connection_failed", conn.status) from None
    finally:
        conn.close()
    if deadline.passed():  # a body that ended because the timer shut the socket down
        raise Failed("timed_out", response.status)
    if location is not None:
        return location
    return Page(url, response.status, _media_type(response), cast(_PageResponse, response).charset, body)


def fetch(
    config: AppConfig,
    url: str,
    *,
    accept: str = "*/*",
    timeout: float = 30.0,
    trust: Path | None = None,
    unwanted: tuple[str, ...] = (),
    sending: Sending | None = None,
    unwanted_url: Callable[[str], bool] | None = None,
) -> Page:
    """GETs a public address, following redirects. Raises Refused for an address the fetcher does not reach (the
    first hop's or a redirect's) and Failed when no usable reply came in `timeout` seconds, or when the final reply's
    media type starts with one of `unwanted` ("unwanted_media": its body is not read). `trust` is a PEM file of the
    certificates a test trusts, in place of the system's. `sending`, when given, is entered before each request is
    written, given the address it is for and the deadline, and left once it has been: what it raises on entering
    ends the fetch, as it is, nothing sent. `unwanted_url`, when given, says which addresses are not to be asked for
    (a video site's page): a hop to one ends the fetch as an unwanted media type does, before its name is looked
    up."""
    end = time.monotonic() + timeout
    for _ in range(MAX_REDIRECTS + 1):
        got = _exchange(config, url, end, accept, trust, unwanted, sending, unwanted_url)
        if isinstance(got, Page):
            return got
        url = got
    raise Failed("too_many_redirects")
