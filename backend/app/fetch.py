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
  A redirect (301, 302, 303, 307, 308) is followed at most MAX_REDIRECTS times, each hop checked as the first was.
- Only a 2xx reply is taken. Its body is read up to MAX_BODY bytes as received, and again once gzip is undone; past
  either the fetch fails, so a cut body is never taken as whole. A body short of its Content-Length, headers cut off
  at end of file, and a gzip stream that does not end fail too. A body with neither Content-Length nor chunked
  encoding ends where the connection does (HTTP/1.1 allows it), unless the deadline cut it.
- One deadline covers the lookups, connections and reads of every hop.

Refused means nothing was sent to the address it names; Failed means the exchange did not give a usable reply. Both
carry a fixed reason code, safe to record, that the fetching job maps to error codes and remedies.
"""

import functools
import http.client
import ipaddress
import re
import socket
import ssl
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from urllib.parse import quote, urljoin, urlsplit

from app.ai import outbound
from app.config import AppConfig
from app.links import reached_host

MAX_BODY = 10 * 1024 * 1024  # a page once decoded, or an image (docs/09 section 5)
MAX_REDIRECTS = 5
READ_CHUNK = 64 * 1024
DEFAULT_PORT = {"http": 80, "https": 443}
REDIRECTS = frozenset({301, 302, 303, 307, 308})
USER_AGENT = "techvault-fetch/1"
PATH_SAFE = "/%:@!$&'()*+,;=~"  # existing escapes are kept; anything else a URI does not hold is escaped as UTF-8
# RFC 9112 section 7.1: hex digits (16 at most, so the number stays small), extensions, CRLF; nothing else
CHUNK_SIZE = re.compile(rb"([0-9A-Fa-f]{1,16})[ \t]*(?:;[^\r\n]*)?\r\n")
MEDIA_TYPE = re.compile(r"[!#$%&'*+\-.^_`|~0-9a-z]+/[!#$%&'*+\-.^_`|~0-9a-z]+")  # token/token, lowercased


class Refused(Exception):
    """An address the fetcher does not reach; nothing was sent to it. `reason` is a fixed code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Failed(Exception):
    """The fetch did not give a usable reply. `status` is that of the last reply whose status line came, if any."""

    def __init__(self, reason: str, status: int | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status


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
    """A chunk's size line or its end is not what RFC 9112 section 7.1 allows."""


class _PageResponse(outbound._BoundedResponse):
    """The egress's bounded reply with chunked framing read strictly: http.client takes whatever int(size, 16) takes
    (0x5, +5, 5_0) and tosses the two bytes after a chunk's data unread. A size line must be hex digits, then any
    extensions, then CRLF; a chunk's data must be followed by CRLF; a size past MAX_BODY is too large."""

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
        if int(size.group(1), 16) > MAX_BODY:
            self._close_conn()  # type: ignore[attr-defined]
            raise _BodyTooLarge
        return int(size.group(1), 16)


class _PageHTTPS(outbound._PinnedHTTPS):
    """The egress's pinned TLS connection, except that a connection closed without TLS's close_notify is an error
    (suppress_ragged_eofs off), not an end of file: where a body ends where the connection does, a cut then cannot
    pass for the whole body."""

    def connect(self) -> None:
        raw = outbound._connect(self._candidates, self._end)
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
    """ASCII control characters, which urlsplit and urljoin would silently drop (tabs, line breaks), and backslashes,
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
        query = quote(parts.query, safe=PATH_SAFE + "?")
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
    return parts.scheme, host, port, path + (f"?{query}" if parts.query else "")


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


def _framing(response: http.client.HTTPResponse) -> None:
    """Where the body ends, from the framing headers read whole (RFC 9112 section 6): Transfer-Encoding exactly
    chunked, with no Content-Length beside it; or Content-Length values that all agree; or neither, and the body ends
    where the connection does. Anything else (two lengths, a coding before chunked) is no body that can be taken."""
    encodings = [
        coding.strip(" \t").lower()
        for value in response.headers.get_all("Transfer-Encoding") or []
        for coding in value.split(",")
    ]
    lengths = [
        length.strip(" \t") for value in response.headers.get_all("Content-Length") or [] for length in value.split(",")
    ]
    if encodings:
        if encodings != ["chunked"] or lengths:
            raise Failed("bad_framing", response.status)
        return  # http.client and _BoundedResponse read it as chunked
    if lengths:
        if not all(re.fullmatch(r"[0-9]+", length) for length in lengths):
            raise Failed("bad_framing", response.status)
        values = {length.lstrip("0") or "0" for length in lengths}  # 05 and 5 agree
        if len(values) != 1:
            raise Failed("bad_framing", response.status)
        digits = values.pop()
        # http.client reads only the first header, and not "5, 5"; past MAX_BODY's digits the number is not made at
        # all (int() refuses strings of more than 4300 digits)
        response.length = MAX_BODY + 1 if len(digits) > len(str(MAX_BODY)) else int(digits)


def _body(response: http.client.HTTPResponse) -> bytes:
    """The body with its content coding undone; Failed or _BodyTooLarge when it cannot be taken whole."""
    if response.status == 204:  # no body, whatever the headers say
        return b""
    _framing(response)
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


def _redirect(url: str, response: http.client.HTTPResponse) -> str:
    """Where a redirect points, made absolute. A Location sent as UTF-8 is read as UTF-8, as a browser does."""
    locations = response.headers.get_all("Location") or []
    if len(locations) != 1 or not locations[0].strip(" \t"):
        raise Failed("bad_redirect", response.status)
    try:
        location = locations[0].strip(" \t").encode("latin-1").decode("utf-8")
    except UnicodeError:
        raise Failed("bad_redirect", response.status) from None
    if _unsafe(location):  # checked before urljoin, which would drop tabs and line breaks
        raise Refused("bad_url")
    try:
        return urljoin(url, location)
    except ValueError:  # an unbalanced bracket in the host, say
        raise Refused("bad_url") from None


def _exchange(config: AppConfig, url: str, end: float, accept: str, trust: Path | None) -> Page | str:
    """One hop: the page, or where a redirect points."""
    scheme, host, port, path = _target(config, url)
    try:
        candidates = outbound.resolve(host, port, end, "fetch")
    except outbound.Unavailable:
        raise Failed("timed_out") from None
    except outbound.Refused:
        raise Failed("unresolvable") from None
    if not candidates or not all(_allowed(config, c, scheme, port) for c in candidates):
        raise Refused("address_not_allowed")
    checked = list(dict.fromkeys(candidates))
    conn: outbound._PinnedHTTP | outbound._PinnedHTTPS
    if scheme == "https":
        try:
            context = ssl.create_default_context(cafile=None if trust is None else str(trust))
        except (OSError, ValueError):
            raise Failed("connection_failed") from None
        conn = _PageHTTPS(host, port, checked, end, context)
    else:
        conn = outbound._PinnedHTTP(host, port, checked, end)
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
            conn.request("GET", path, headers=headers)
            with conn.getresponse() as response:
                if cast(outbound._BoundedResponse, response).cut_off():
                    raise Failed("incomplete_reply", response.status)
                # a header line the parser could not read (no colon, say) ends the headers there: those after it,
                # a Content-Length among them, would be lost unseen
                if response.headers.defects or response.headers.get_payload():
                    raise Failed("bad_framing", response.status)
                if response.status in REDIRECTS:
                    return _redirect(url, response)
                if not 200 <= response.status < 300:
                    raise Failed("http_status", response.status)
                body = _body(response)
                if cast(outbound._BoundedResponse, response).cut_off():  # a chunked body's trailer cut off
                    raise Failed("incomplete_reply", response.status)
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
    return Page(url, response.status, _media_type(response), response.headers.get_content_charset(), body)


def fetch(
    config: AppConfig, url: str, *, accept: str = "*/*", timeout: float = 30.0, trust: Path | None = None
) -> Page:
    """GETs a public address, following redirects. Raises Refused for an address the fetcher does not reach (the
    first hop's or a redirect's) and Failed when no usable reply came in `timeout` seconds. `trust` is a PEM file of
    the certificates a test trusts, in place of the system's."""
    end = time.monotonic() + timeout
    for _ in range(MAX_REDIRECTS + 1):
        got = _exchange(config, url, end, accept, trust)
        if isinstance(got, Page):
            return got
        url = got
    raise Failed("too_many_redirects")
