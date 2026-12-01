"""The last hop of a model call: where a request may actually go (ADR-028 point 6; docs/12 section 4; docs/17
section 2). Only the egress module calls this; policy has been decided before.

- A host entry is reached only at the address of the instance's host_models entry it equals, and every address the
  name resolves to must lie in host_networks (loopback and the model containers' network). Another private address
  is not enough: embedding and rerank stay on this machine (D15).
- A remote entry's name must resolve to public addresses only: not loopback, private, shared, link-local (cloud
  metadata included), multicast, reserved or unspecified, also when an IPv6 address embeds such an IPv4 address.
  Addresses in egress_test_allow are let through; that list is empty except for recording endpoints in development
  and tests.
- A connector entry is never connected to: its requests go through the connector queue (docs/34).

The name is resolved once, every address is checked, and the connection goes to a checked address (no second lookup,
so a rebinding name cannot swap the address). TLS still verifies the certificate against the name. Redirects are
not followed and no proxy from the environment is used.
"""

import http.client
import ipaddress
import json
import socket
import ssl
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from app.config import AppConfig

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network
MAX_REPLY = 8 * 1024 * 1024
NAT64 = (ipaddress.IPv6Network("64:ff9b::/96"), ipaddress.IPv6Network("64:ff9b:1::/48"))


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


def _embedded_ipv4(ip: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    if ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    if ip.sixtofour is not None:
        return ip.sixtofour
    if ip.teredo is not None:
        return ip.teredo[1]
    if int(ip) >> 32 == 0 or any(ip in net for net in NAT64):  # IPv4-compatible ::a.b.c.d, or NAT64
        return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return None


def is_public(ip: IPAddress) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        inner = _embedded_ipv4(ip)
        if inner is not None and not is_public(inner):
            return False
    return ip.is_global and not ip.is_multicast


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


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, address: str, timeout: float) -> None:
        super().__init__(host, port, timeout=timeout)
        self._address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, address: str, timeout: float, context: ssl.SSLContext) -> None:
        super().__init__(host, port, timeout=timeout, context=context)
        self._address = address
        self._tls = context

    def connect(self) -> None:
        raw = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._tls.wrap_socket(raw, server_hostname=self.host)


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
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise Refused("bad_url") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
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
    address = str(addresses[0])
    conn: http.client.HTTPConnection = (
        _PinnedHTTPS(host, port, address, timeout, tls or ssl.create_default_context())
        if scheme == "https"
        else _PinnedHTTP(host, port, address, timeout)
    )
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    try:
        conn.request(
            "POST",
            request_path,
            body=body,
            headers={**(headers or {}), "Content-Type": "application/json", "Connection": "close"},
        )
        response = conn.getresponse()
        data = response.read(MAX_REPLY + 1)
    except (OSError, http.client.HTTPException):
        raise Unavailable("connection_failed") from None
    finally:
        conn.close()
    if len(data) > MAX_REPLY:
        raise Unavailable("reply_too_large")
    return Reply(response.status, data)
