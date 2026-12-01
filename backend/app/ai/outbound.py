"""The last hop of a model call: where a request may actually go (ADR-028 point 6; docs/12 section 4; docs/17
section 2). Only the egress module calls this; policy has been decided before.

- A host entry is reached only at the address of the instance's host_models entry it equals, and every address the
  name resolves to must lie in host_networks (loopback and the model containers' network). Another private address
  is not enough: embedding and rerank stay on this machine (D15).
- A remote entry's name must resolve to public addresses only: IPv4 that is global and not multicast; IPv6 only
  from the global unicast block 2000::/3, global there and not embedding a non-public IPv4 address (6to4, Teredo).
  Loopback, private, shared, reserved, site-local, link-local (cloud metadata included), unspecified and the
  IPv4-mapped, -compatible and NAT64 forms all fail this.
  Addresses in egress_test_allow are let through; that list is empty except for recording endpoints in development
  and tests.
- A connector entry is never connected to: its requests go through the connector queue (docs/34).

The name is resolved once, every address is checked, and the connection goes to the checked addresses in order until
one accepts (no second lookup, so a rebinding name cannot swap the address); the request is written only after that.
TLS still verifies the certificate against the name. Redirects are not followed and no proxy from the environment is
used. `timeout` bounds the whole exchange: when it runs out the socket is shut down, so a peer that trickles bytes
cannot hold the caller longer.
"""

import contextlib
import http.client
import ipaddress
import json
import socket
import ssl
import threading
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from app.config import AppConfig

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network
MAX_REPLY = 8 * 1024 * 1024
GLOBAL_UNICAST = ipaddress.IPv6Network("2000::/3")


class Refused(Exception):
    """Nothing was sent. `reason` is a fixed code, safe to record."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Unavailable(Exception):
    """The connection failed or the reply was unusable; the request may have been sent."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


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


def is_public(ip: IPAddress) -> bool:
    if not ip.is_global or ip.is_multicast:
        return False
    if isinstance(ip, ipaddress.IPv4Address):
        return True
    # Outside 2000::/3 sit the mapped, compatible and NAT64 forms of IPv4, site-local fec0::/10 and reserved space.
    inner = ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
    return ip in GLOBAL_UNICAST and (inner is None or is_public(inner))


def resolve(host: str, port: int) -> list[IPAddress]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError):
        raise Refused("unresolvable") from None
    # sockaddr[0] of an IPv6 link-local address may carry a %scope suffix.
    return [ipaddress.ip_address(str(info[4][0]).split("%", 1)[0]) for info in infos]


def _within(ip: IPAddress, networks: Iterable[IPNetwork]) -> bool:
    return any(ip.version == net.version and ip in net for net in networks)


def _address_allowed(config: AppConfig, target: Target, ip: IPAddress) -> bool:
    if target.location == "host":
        return _within(ip, config.host_networks)
    return is_public(ip) or _within(ip, config.egress_test_allow)


def _connect(addresses: list[str], port: int, timeout: float | None) -> socket.socket:
    """A TCP connection to the first checked address that accepts; nothing has been sent yet."""
    for address in addresses:
        try:
            return socket.create_connection((address, port), timeout)
        except OSError:
            continue
    raise OSError("no checked address accepted the connection")


# `pinned` keeps the socket: http.client clears `sock` once a Connection: close response takes the socket over.
class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, addresses: list[str], timeout: float) -> None:
        super().__init__(host, port, timeout=timeout)
        self._addresses = addresses
        self.pinned: socket.socket | None = None

    def connect(self) -> None:
        self.sock = self.pinned = _connect(self._addresses, self.port, self.timeout)


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, addresses: list[str], timeout: float, context: ssl.SSLContext) -> None:
        super().__init__(host, port, timeout=timeout, context=context)
        self._addresses = addresses
        self._tls = context
        self.pinned: socket.socket | None = None

    def connect(self) -> None:
        raw = _connect(self._addresses, self.port, self.timeout)
        self.sock = self.pinned = self._tls.wrap_socket(raw, server_hostname=self.host)


class _Deadline:
    """Ends the exchange from a timer thread when `seconds` run out: shutting the socket down unblocks the reading
    thread. The plain socket method also suits a TLS socket, whose own shutdown would clear its state under the
    reading thread. A read that then sees end of file may return a partial body, so the caller checks `expired`."""

    def __init__(self, conn: "_PinnedHTTP | _PinnedHTTPS", seconds: float) -> None:
        self.conn = conn
        self.expired = threading.Event()
        self._timer = threading.Timer(seconds, self._cut_off)
        self._timer.daemon = True

    def _cut_off(self) -> None:
        self.expired.set()
        sock = self.conn.pinned
        if sock is not None:
            with contextlib.suppress(OSError):  # already closed: the exchange ended on its own just now
                socket.socket.shutdown(sock, socket.SHUT_RDWR)

    def __enter__(self) -> "_Deadline":
        self._timer.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._timer.cancel()


def _url(config: AppConfig, target: Target, path: str) -> tuple[str, str, int, str]:
    """Scheme, host name, port and request path, refusing what the target may not use."""
    if target.location == "host":
        key = (target.base_url, target.provider_type, target.role, target.model_name)
        if key not in {(m.base_url, m.provider_type, m.role, m.model_name) for m in config.host_models}:
            raise Refused("host_model_not_configured")
    elif target.location != "remote":
        raise Refused("not_a_direct_target")
    if not path.startswith("/") or any(c in target.base_url + path for c in "@?#\\"):
        raise Refused("bad_url")
    try:
        parts = urlsplit(target.base_url.rstrip("/") + path)
        port = parts.port if parts.port is not None else (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise Refused("bad_url") from None
    if parts.scheme not in ("http", "https") or not parts.hostname or port == 0:
        raise Refused("bad_url")
    return parts.scheme, parts.hostname, port, parts.path


def post_json(
    config: AppConfig,
    target: Target,
    path: str,
    payload: Mapping[str, Any],
    *,
    headers: Mapping[str, str] | None = None,
    timeout: float = 60.0,
    tls: ssl.SSLContext | None = None,
) -> Reply:
    """Posts one JSON body to the target's base_url + path. Raises Refused before connecting when the target or any
    address it resolves to is not allowed, and Unavailable when the exchange fails."""
    scheme, host, port, request_path = _url(config, target, path)
    addresses = resolve(host, port)
    if not addresses or not all(_address_allowed(config, target, ip) for ip in addresses):
        raise Refused("address_not_allowed")
    checked = list(dict.fromkeys(str(ip) for ip in addresses))
    conn: _PinnedHTTP | _PinnedHTTPS = (
        _PinnedHTTPS(host, port, checked, timeout, tls or ssl.create_default_context())
        if scheme == "https"
        else _PinnedHTTP(host, port, checked, timeout)
    )
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    deadline = _Deadline(conn, timeout)
    try:
        with deadline:
            conn.request(
                "POST",
                request_path,
                body=body,
                headers={**(headers or {}), "Content-Type": "application/json", "Connection": "close"},
            )
            response = conn.getresponse()
            data = response.read(MAX_REPLY + 1)
    except (OSError, http.client.HTTPException):
        raise Unavailable("timed_out" if deadline.expired.is_set() else "connection_failed") from None
    finally:
        conn.close()
    if deadline.expired.is_set():
        raise Unavailable("timed_out")
    if len(data) > MAX_REPLY:
        raise Unavailable("reply_too_large")
    if response.length:  # bytes the Content-Length announced that never came
        raise Unavailable("incomplete_reply")
    return Reply(response.status, data)
