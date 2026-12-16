"""The last hop of a model call: where a request may actually go (ADR-028 point 6; docs/12 section 4; docs/17
section 2). Only the egress module calls this; policy has been decided before.

- A host entry is reached only at the address of the instance's host_models entry it equals, and every address the
  name resolves to must lie in host_networks (loopback and the model containers' network). Another private address
  is not enough: embedding and rerank stay on this machine (D15).
- A remote entry's name must resolve to public addresses only: IPv4 that is global and not multicast; IPv6 only
  from the global unicast block 2000::/3, global there and not embedding a non-public IPv4 address (6to4, Teredo).
  Loopback, private, shared, reserved, site-local, link-local (cloud metadata included), unspecified and the
  IPv4-mapped, -compatible and NAT64 forms all fail this.
  The address and port of a recording endpoint in egress_test_allow are let through; that list is empty except in
  development and tests.
- A connector entry is never connected to: its requests go through the connector queue (docs/34).
- Link-local addresses are never connected to, for any entry: the same link-local address can exist on several
  interfaces, and host models belong on loopback or the model containers' network, not on a link. A URL that names
  an IPv6 zone (`%25...`) is refused as a whole.

The name is resolved once, every address is checked, and the connection goes to the checked addresses (each exactly as
resolved, IPv6 scope included) in order until one accepts; no second lookup, so a rebinding name cannot swap the
address. TLS still verifies the certificate against the name. Redirects are not followed and no proxy from the
environment is used. Non-ASCII characters of the path are sent percent-encoded as UTF-8; an address with an ASCII
control character is refused before anything parses it (urlsplit would silently drop tabs and line breaks).

Header names must be tokens and values printable Latin-1 (tab allowed); anything else is refused before connecting,
with a fixed reason that never repeats the value (an API key copied with a trailing newline, say). The headers that
frame the request and name its destination (Host, Content-Length, Transfer-Encoding, Connection, Content-Type) are
the transport's own, made from the checked address and the body, and refused the same way: a Host given otherwise
could send the request, a key with it, to another site behind the verified one (R4-02). A header named twice by one
side, whatever its case, is refused too (R5-02).

`timeout` starts before the lookup. An IP literal needs no lookup. A name is looked up on a small pool of resolver
threads and the caller waits only for
what is left (a late answer is dropped, never connected to); every connection attempt and the TLS handshake take
only what is left; nothing is written once it runs out; after the request is written, a timer shuts the socket down
when it runs out, so a peer that trickles bytes cannot hold the caller longer.
"""

import concurrent.futures
import contextlib
import functools
import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from urllib.parse import quote, urlsplit
from uuid import UUID

from app.config import AppConfig, plain_http_url
from app.links import ascii_host

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network
MAX_REPLY = 8 * 1024 * 1024
READ_CHUNK = 64 * 1024  # a chunked reply is read piece by piece, so memory stays near MAX_REPLY
GLOBAL_UNICAST = ipaddress.IPv6Network("2000::/3")
# Lookups that outlive their caller's deadline keep a thread until the system resolver gives up; a pool bounds how
# many such threads there can be, and a caller whose lookup waits in the queue still gets its answer by its deadline.
# Host models get a pool of their own, so slow names of remote models never hold up the models on this machine; so
# does the fetcher (app.fetch, ADR-047 point 6), so slow names of saved links hold up no model call.
_RESOLVERS = {
    "host": concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="resolve-host"),
    "remote": concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="resolve-remote"),
    "fetch": concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="resolve-fetch"),
}


class Refused(Exception):
    """Nothing was sent. `reason` is a fixed code, safe to record."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Unavailable(Exception):
    """The connection failed or the reply was unusable. `sent` says whether writing the request had begun (if not,
    nothing reached the peer); `status` is the reply's status code once its status line had arrived."""

    def __init__(self, reason: str, *, sent: bool, status: int | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.sent = sent
        self.status = status


@dataclass(frozen=True)
class Target:
    location: str
    base_url: str
    provider_type: str
    role: str
    model_name: str


@dataclass(frozen=True)
class Reply:
    status: int  # 3xx included: a redirect is reported, never followed
    body: bytes
    run: UUID | None = None  # the ai_runs row of the call it answers, as egress.send returns it (ADR-044 point 3)


def is_public(ip: IPAddress) -> bool:
    if not ip.is_global or ip.is_multicast:
        return False
    if isinstance(ip, ipaddress.IPv4Address):
        return True
    # Outside 2000::/3 sit the mapped, compatible and NAT64 forms of IPv4, site-local fec0::/10 and reserved space.
    inner = ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
    return ip in GLOBAL_UNICAST and (inner is None or is_public(inner))


@dataclass(frozen=True)
class Candidate:
    """One answer of the lookup: the address to check, and the socket address to connect to exactly as resolved."""

    ip: IPAddress
    family: int
    sockaddr: tuple[Any, ...]  # an IPv6 one carries its flow info and scope id


def resolve(host: str, port: int, end: float, pool: str = "remote") -> list[Candidate]:
    """The lookup's answers, or Unavailable("timed_out") once `end` (monotonic) passes; nothing is sent either way.
    An IP literal is its own answer, so slow lookups of other names never hold up a call to a literal address."""
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if isinstance(literal, ipaddress.IPv4Address):
            return [Candidate(literal, socket.AF_INET, (str(literal), port))]
        return [Candidate(literal, socket.AF_INET6, (str(literal), port, 0, 0))]
    lookup = _RESOLVERS[pool].submit(socket.getaddrinfo, host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    try:
        infos = lookup.result(timeout=max(0.0, end - time.monotonic()))
    except concurrent.futures.TimeoutError:
        lookup.cancel()
        raise Unavailable("timed_out", sent=False) from None
    except (OSError, UnicodeError):
        raise Refused("unresolvable") from None
    # sockaddr[0] of an IPv6 link-local address may carry a %scope suffix; the scope id stays in sockaddr.
    return [
        Candidate(ipaddress.ip_address(str(info[4][0]).split("%", 1)[0]), info[0], tuple(info[4])) for info in infos
    ]


def _within(ip: IPAddress, networks: Iterable[IPNetwork]) -> bool:
    return any(ip.version == net.version and ip in net for net in networks)


def _address_allowed(config: AppConfig, target: Target, candidate: Candidate, port: int) -> bool:
    ip = candidate.ip
    if ip.is_link_local or (candidate.family == socket.AF_INET6 and candidate.sockaddr[3]):  # scope id
        return False
    if target.location == "host":
        return _within(ip, config.host_networks)
    return is_public(ip) or any(ep.ip == ip and ep.port == port for ep in config.egress_test_allow)


HEADER_NAME = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
TRANSPORT_HEADERS = frozenset({"host", "content-length", "transfer-encoding", "connection", "content-type"})


def _copied(headers: dict[str, str] | None) -> dict[str, str]:
    """One side's headers, copied and checked: a plain dict, each header well formed and named once, whatever its
    case, so two Authorization headers never leave the receiver to pick one (R5-02). Only a plain dict holds each key
    once and gives its items as they are: another mapping (a multi-value header dict) may give a name twice, or join
    two values into one that passes (closing check C-01), so it is refused. Raises Refused("bad_header") otherwise."""
    if headers is None:
        return {}
    if type(headers) is not dict:
        raise Refused("bad_header")
    copied: dict[str, str] = {}
    for name, value in headers.items():
        if not (isinstance(name, str) and isinstance(value, str) and _header_ok(name, value)):
            raise Refused("bad_header")
        if any(name.lower() == seen.lower() for seen in copied):
            raise Refused("bad_header")
        copied[name] = value
    return copied


def _header_ok(name: str, value: str) -> bool:
    return (
        bool(HEADER_NAME.fullmatch(name))
        and name.lower() not in TRANSPORT_HEADERS
        and all(c == "\t" or 0x20 <= ord(c) <= 0x7E or 0xA0 <= ord(c) <= 0xFF for c in value)
    )


def _left(end: float) -> float:
    left = end - time.monotonic()
    if left <= 0:
        raise TimeoutError("timed out before anything was written")
    return left


def _connect(candidates: list[Candidate], end: float) -> socket.socket:
    """A TCP connection to the first checked candidate that accepts within the time left; nothing is sent yet."""
    for candidate in candidates:
        left = _left(end)
        try:  # an address family this system lacks fails here, and the next candidate is tried
            sock = socket.socket(candidate.family, socket.SOCK_STREAM)
        except OSError:
            continue
        sock.settimeout(left)
        try:
            sock.connect(candidate.sockaddr)
        except OSError:
            sock.close()
            continue
        return sock
    raise OSError("no checked address accepted the connection")


class _ReplyTooLarge(http.client.HTTPException):
    """A single chunk announced more than MAX_REPLY bytes: the same outcome as a reply that grows past it."""


class _Lines:
    """The reply's file, noting a line read at end of file. http.client ends the headers there as it would at their
    blank line, and a chunked body's trailer too, so a reply cut off inside either would otherwise look whole. Other
    body reads do not read lines; a chunk cut off inside its size line or data is already an error."""

    def __init__(self, fp: Any) -> None:
        self.fp = fp
        self.ended = False

    def readline(self, *args: Any) -> bytes:
        line: bytes = self.fp.readline(*args)
        self.ended = self.ended or line == b""
        return line

    def __getattr__(self, name: str) -> Any:
        return getattr(self.fp, name)


class _BoundedResponse(http.client.HTTPResponse):
    """Checks a chunk size before the chunk is read. http.client takes int(size, 16) as it comes, and with a negative
    size it reads until the peer closes (CPython 3.12), before any cap on the reply could act: a negative size is a
    protocol error, a size above MAX_REPLY is a reply too large, however the body is split into chunks.
    Each final status line read is handed to `seen`, so a failure while the headers are read still knows the status.
    Interim 1xx responses (100 Continue, 103 Early Hints, ...) are skipped with their headers: the final status is the
    first one of 200 or above (ADR-031 point 4). http.client itself skips only 100. `cut_off()` says whether the
    headers or a chunked body's trailer ended at end of file rather than at their blank line: a reply cut off, whatever
    it announced."""

    def __init__(self, sock: socket.socket, *args: Any, seen: Callable[[int], None], **kwargs: Any) -> None:
        super().__init__(sock, *args, **kwargs)
        self._seen = seen

    def begin(self) -> None:
        self._lines = _Lines(self.fp)
        self.fp = cast(Any, self._lines)
        super().begin()
        # A field value may carry optional whitespace (RFC 9110 section 5.5); http.client compares the raw value, so
        # "chunked " would be read as a body without length, its chunk framing left in. Nothing of the body is read yet.
        if self.status in (204, 304):  # ends with its headers whatever it announces; http.client would read chunks
            self.chunked, self.length = False, 0
            return
        encoding = self.headers.get("transfer-encoding")
        if not self.chunked and encoding is not None and encoding.strip(" \t").lower() == "chunked":
            self.chunked, self.chunk_left, self.length = True, None, None

    def cut_off(self) -> bool:
        """Whether a line was read at end of file: in the headers, or in a chunked body's trailer."""
        return self._lines.ended

    def _read_status(self) -> tuple[str, int, str]:
        while True:  # a stream of interim responses ends at the call's deadline, which shuts the socket down
            version, status, reason = super()._read_status()  # type: ignore[misc]
            if status >= 200:
                self._seen(status)
                return version, status, reason
            http.client._read_headers(self.fp)  # type: ignore[attr-defined]  # bounded in count and line length

    def _read_next_chunk_size(self) -> int:
        size: int = super()._read_next_chunk_size()  # type: ignore[misc]
        if size < 0 or size > MAX_REPLY:
            self._close_conn()  # type: ignore[attr-defined]
            raise _ReplyTooLarge("chunk too large") if size > 0 else http.client.HTTPException("bad chunk size")
        return size


# `pinned` keeps the socket: http.client clears `sock` once a Connection: close response takes the socket over.
class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, candidates: list[Candidate], end: float) -> None:
        super().__init__(host, port)
        self._candidates, self._end = candidates, end
        self.pinned: socket.socket | None = None
        self.status: int | None = None  # of the last status line read
        self.response_class = functools.partial(_BoundedResponse, seen=self._saw)  # type: ignore[assignment]

    def _saw(self, status: int) -> None:
        self.status = status

    def connect(self) -> None:
        self.sock = self.pinned = _connect(self._candidates, self._end)


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, candidates: list[Candidate], end: float, context: ssl.SSLContext) -> None:
        super().__init__(host, port, context=context)
        self._candidates, self._end = candidates, end
        self._tls = context
        self.pinned: socket.socket | None = None
        self.status: int | None = None  # of the last status line read
        self.response_class = functools.partial(_BoundedResponse, seen=self._saw)  # type: ignore[assignment]

    def _saw(self, status: int) -> None:
        self.status = status

    def connect(self) -> None:
        raw = _connect(self._candidates, self._end)
        try:
            raw.settimeout(_left(self._end))  # the handshake gets only what is left
            self.sock = self.pinned = self._tls.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


class _Deadline:
    """Ends the exchange from a timer thread at `end` (monotonic): shutting the socket down unblocks the reading
    thread. The plain socket method also suits a TLS socket, whose own shutdown would clear its state under the
    reading thread. A read that then sees end of file may return a partial body, so the caller checks `passed()`.
    The timer's delay is worked out when it starts, from the absolute deadline, so a pause before that costs nothing."""

    def __init__(self, conn: "_PinnedHTTP | _PinnedHTTPS", end: float) -> None:
        self.conn = conn
        self.end = end
        self.expired = threading.Event()
        self._timer: threading.Timer | None = None

    def passed(self) -> bool:
        return self.expired.is_set() or time.monotonic() >= self.end

    def _cut_off(self) -> None:
        self.expired.set()
        sock = self.conn.pinned
        if sock is not None:
            with contextlib.suppress(OSError):  # already closed: the exchange ended on its own just now
                socket.socket.shutdown(sock, socket.SHUT_RDWR)

    def __enter__(self) -> "_Deadline":
        self._timer = threading.Timer(max(0.0, self.end - time.monotonic()), self._cut_off)
        self._timer.daemon = True
        self._timer.start()
        return self

    def __exit__(self, *_: object) -> None:
        if self._timer is not None:
            self._timer.cancel()


def _read_capped(response: http.client.HTTPResponse) -> bytes:
    """At most MAX_REPLY + 1 bytes, read READ_CHUNK at a time."""
    data = bytearray()
    while len(data) <= MAX_REPLY:
        piece = response.read(min(READ_CHUNK, MAX_REPLY + 1 - len(data)))
        if not piece:
            break
        data += piece
    return bytes(data)


def host_listed(config: AppConfig, target: Target) -> bool:
    """Whether a host target equals, in address, adapter, role and model name, a model the instance runs now."""
    key = (target.base_url, target.provider_type, target.role, target.model_name)
    return key in {(m.base_url, m.provider_type, m.role, m.model_name) for m in config.host_models}


def _url(config: AppConfig, target: Target, path: str) -> tuple[str, str, int, str]:
    """Scheme, host name, port and request path, refusing what the target may not use."""
    if target.location == "host":
        if not host_listed(config, target):
            raise Refused("host_model_not_configured")
    elif target.location != "remote":
        raise Refused("not_a_direct_target")
    # Only an address the settings would take (ADR-036): what getAISettings shows, and what a run and an entry's
    # version record, is then the address the request goes to. A row written another way (a space in its path, say)
    # is not sent to.
    if not plain_http_url(target.base_url):
        raise Refused("bad_url")
    raw = target.base_url + path
    if not path.startswith("/") or any(c in raw for c in "?#\\") or any(ord(c) < 0x20 or ord(c) == 0x7F for c in raw):
        raise Refused("bad_url")
    try:
        parts = urlsplit(target.base_url.rstrip("/") + path)
        port = parts.port if parts.port is not None else (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise Refused("bad_url") from None
    # User info is refused; an @ in the path is an ordinary character. An IPv6 zone is never connected to.
    if parts.scheme not in ("http", "https") or not parts.hostname or port == 0 or "@" in parts.netloc:
        raise Refused("bad_url")
    if "%" in parts.hostname:
        raise Refused("bad_url")
    # The name looked up, verified and sent as Host is the one a browser reaches (UTS #46, non-transitional), not
    # what Python's IDNA 2003 codec would make of a name in another script (R3-01), mapped from the name as written:
    # urlsplit's hostname is lowercased by str.lower, which makes a capital sigma before a hyphen a final one, another
    # name (R4-01). The netloc holds no user info here, so the name is what comes before the port. An IP literal is
    # kept.
    host = parts.hostname if ":" in parts.hostname else ascii_host(parts.netloc.partition(":")[0])
    if not host:
        raise Refused("bad_url")
    # http.client writes the request line as ASCII; existing %-escapes are kept.
    return parts.scheme, host, port, quote(parts.path, safe="/%:@!$&'()*+,;=~")


def post_json(
    config: AppConfig,
    target: Target,
    path: str,
    payload: Mapping[str, Any],
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 60.0,
    end: float | None = None,
    trust: Path | None = None,
    sending: Callable[[float], AbstractContextManager[dict[str, str] | None]] | None = None,
    ready: Callable[[], None] | None = None,
) -> Reply:
    """Posts one JSON body to the target's base_url + path. Raises Refused before connecting when the target or any
    address it resolves to is not allowed, and Unavailable when the exchange fails or the reply cannot be shown complete
    (its headers end at end of file, or it has neither Content-Length nor chunked encoding and is not a 204: ADR-031
    point 4). The exchange ends at `end`, the caller's monotonic deadline, if given, so time spent before this call
    does not extend it; otherwise `timeout` seconds from now. `sending(end)` is entered once the connection is ready,
    before anything is written, and left once the request is written, before the reply is read; whatever it raises on
    entry (Refused, say) ends the call with nothing sent; so does what `ready()` raises, called within it right
    before anything is written, the headers checked. The headers it gives (a model's key) are sent with the
    request in place of any `headers` of the same name, whatever its case. Credentials go only over https: headers
    `sending` gives, and an Authorization header among `headers`, are refused otherwise (`insecure_transport`), the
    latter before connecting. `headers` is copied once, on entry, so what is checked is what is sent. The TLS context
    is made here, for an https call alone, checking the certificate and the host name; `trust` (a PEM file of the
    certificates a test trusts, in place of the system's) is the only thing a caller can set (R3-03). One that cannot
    be loaded ends the call before anything is connected to: Unavailable, connection_failed, nothing sent (R4-03)."""
    end = time.monotonic() + timeout if end is None else end  # a caller's own deadline is kept as it is
    scheme, host, port, request_path = _url(config, target, path)
    headers = _copied(headers)  # before anything reads them
    verified = scheme == "https"
    if not verified and any(name.lower() == "authorization" for name in headers):
        raise Refused("insecure_transport")
    candidates = resolve(host, port, end, "host" if target.location == "host" else "remote")
    if not candidates or not all(_address_allowed(config, target, c, port) for c in candidates):
        raise Refused("address_not_allowed")
    checked = list(dict.fromkeys(candidates))
    conn: _PinnedHTTP | _PinnedHTTPS
    if scheme == "https":
        try:  # nobody else holds it
            context = ssl.create_default_context(cafile=None if trust is None else str(trust))
        except (OSError, ValueError):  # ssl.SSLError is an OSError
            raise Unavailable("connection_failed", sent=False) from None
        conn = _PinnedHTTPS(host, port, checked, end, context)
    else:
        conn = _PinnedHTTP(host, port, checked, end)
    # compact, as the egress counts a request's tools and response format toward its cost ceiling (ADR-036 point 3)
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    try:  # connect before the timer starts, so the timer never fires while there is no socket to shut down
        conn.connect()
    except OSError:  # TimeoutError and ssl errors included; nothing has been written
        conn.close()
        raise Unavailable("timed_out" if time.monotonic() >= end else "connection_failed", sent=False) from None
    deadline = _Deadline(conn, end)
    writing = False
    try:
        with deadline:
            with sending(end) if sending is not None else contextlib.nullcontext() as given:
                credentials = _copied(given)  # checked first, as the caller's headers are (R5-03)
                if credentials and not verified:
                    raise Refused("insecure_transport")
                given_names = {name.lower() for name in credentials}
                kept = {name: value for name, value in headers.items() if name.lower() not in given_names}
                if deadline.passed():  # checked right before anything is written
                    raise TimeoutError("timed out before anything was written")
                if ready is not None:
                    ready()
                writing = True
                conn.request(
                    "POST",
                    request_path,
                    body=body,
                    headers={
                        **kept, **credentials, "Content-Type": "application/json", "Connection": "close"
                    },
                )  # fmt: skip
            # The response owns the socket once a Connection: close reply takes it over; closing it here also ends
            # a reply cut off at MAX_REPLY, so no socket outlives the call (an exception's traceback included).
            with conn.getresponse() as response:
                # A reply with neither Content-Length nor chunked encoding ends where the connection does, so one cut
                # off cannot be told from a complete one (a 204 has a length of 0 by definition).
                framed = response.chunked or response.length is not None
                bounded = cast(_BoundedResponse, response)
                # headers cut off: no body is read, as a body framed by them (chunked, say) would only fail differently
                data = b"" if bounded.cut_off() else _read_capped(response)
                missing = response.length
                cut = bounded.cut_off()
    except _ReplyTooLarge:
        reason = "timed_out" if deadline.passed() else "reply_too_large"
        raise Unavailable(reason, sent=writing, status=conn.status) from None
    except (OSError, http.client.HTTPException):
        reason = "timed_out" if deadline.passed() else "connection_failed"
        raise Unavailable(reason, sent=writing, status=conn.status) from None
    finally:
        conn.close()
    if deadline.passed():  # a reply that arrived after the deadline is not taken
        raise Unavailable("timed_out", sent=True, status=response.status)
    if len(data) > MAX_REPLY:
        raise Unavailable("reply_too_large", sent=True, status=response.status)
    if missing or cut:  # bytes the Content-Length announced that never came; headers or a chunked trailer cut off
        raise Unavailable("incomplete_reply", sent=True, status=response.status)
    if not framed:
        raise Unavailable("unframed_reply", sent=True, status=response.status)
    return Reply(response.status, data)
