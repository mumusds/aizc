"""The fetcher through the egress proxy (ADR-049), against a local CONNECT proxy the test controls.

The proxy records each CONNECT as it came and answers with the bytes the test wrote: a reply and nothing more (then
it records whatever the fetcher still sends, so a tunnel opened by mistake shows as the request sent into it), or a
reply followed by a relay to the address CONNECT named (loopback only: nothing leaves this machine). Refusals are shown
against a proxy and a site that would have answered, with a positive control, so "no tunnel" cannot come from a proxy
nobody could reach.
"""

import contextlib
import io
import ipaddress
import json
import socket
import socketserver
import struct
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import test_fetch
from pydantic import ValidationError
from test_fetch import Site, allow, reply

from app import fetch
from app.ai import outbound
from app.config import CONFIG_ENV, AppConfig, ProxyEndpoint, RecordingEndpoint, load_app_config
from app.fetch import Failed, Refused

sites, dns, certificate = test_fetch.sites, test_fetch.dns, test_fetch.certificate  # fixtures
OPENED = b"HTTP/1.1 200 Connection established\r\n\r\n"


@dataclass(frozen=True)
class Relay:
    """Write `head`, then carry bytes both ways between the fetcher and the address CONNECT named."""

    head: bytes = OPENED


@dataclass(frozen=True)
class Reset:
    """Write `head`, then reset the connection (RST, not an orderly end)."""

    head: bytes


Answer = bytes | Relay | Reset | Callable[[io.BufferedIOBase], None]


def _pipe(read: Callable[[int], bytes], sock: socket.socket) -> None:
    with contextlib.suppress(OSError):
        while data := read(65536):
            sock.sendall(data)
    with contextlib.suppress(OSError):
        sock.shutdown(socket.SHUT_WR)


class Proxy:
    """A local CONNECT proxy. Each connection takes the next of `answers` (the last one repeats) and is recorded in
    `heads`: the request line, fields and blank line as they came. After an answer written as bytes the
    proxy ends its side and records in `after` what the fetcher sent until it closed."""

    def __init__(self, address: str = "127.0.0.1", port: int = 0) -> None:
        self.heads: list[bytes] = []
        self.answers: list[Answer] = [Relay()]
        self.after: list[bytes] = []
        self.ended = threading.Condition()
        proxy = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                head = b""
                while True:  # kept as it came, its blank line included (none when the fetcher closed first)
                    line = self.rfile.readline(65537)
                    head += line
                    if line in (b"\r\n", b"\n", b""):
                        break
                proxy.heads.append(head)
                answer = proxy.answers.pop(0) if len(proxy.answers) > 1 else proxy.answers[0]
                if isinstance(answer, Relay):
                    self._relay(head, answer.head)
                elif isinstance(answer, Reset):
                    self.wfile.write(answer.head)
                    self.wfile.flush()
                    self.request.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                    self.request.close()  # linger 0: the close sends RST
                elif isinstance(answer, bytes):
                    sent = b""
                    with contextlib.suppress(OSError):
                        self.wfile.write(answer)
                        self.request.shutdown(socket.SHUT_WR)  # the reply ends here; the fetcher decides on it
                        self.request.settimeout(10)
                        while data := self.rfile.read1(65536):
                            sent += data
                    with proxy.ended:
                        proxy.after.append(sent)
                        proxy.ended.notify_all()
                else:
                    with contextlib.suppress(OSError):
                        answer(self.wfile)

            def _relay(self, head: bytes, opened: bytes) -> None:
                authority = head.split(b" ")[1].decode("ascii")
                host, _, port = authority.rpartition(":")
                if not ipaddress.ip_address(host.strip("[]")).is_loopback:  # this proxy reaches only the test's sites
                    self.wfile.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                    return
                with socket.create_connection((host.strip("[]"), int(port)), timeout=10) as upstream:
                    self.wfile.write(opened)
                    self.wfile.flush()
                    out = threading.Thread(target=_pipe, args=(self.rfile.read1, upstream))
                    out.start()
                    _pipe(upstream.recv, self.request)
                    out.join(timeout=10)

        socketserver.ThreadingTCPServer.allow_reuse_address = True
        self.server = socketserver.ThreadingTCPServer((address, port), Handler)
        self.server.daemon_threads = True
        self.port: int = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def sent_after(self, count: int) -> list[bytes]:
        """`after` once `count` answers written as bytes have ended."""
        with self.ended:
            assert self.ended.wait_for(lambda: len(self.after) >= count, timeout=10)
        return self.after

    def endpoint(self, host: str = "127.0.0.1") -> ProxyEndpoint:
        return ProxyEndpoint(host=host, port=self.port)

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def proxy() -> Iterator[Proxy]:
    made = Proxy()
    yield made
    made.close()


@pytest.fixture
def dialled(monkeypatch: pytest.MonkeyPatch) -> list[tuple[object, ...]]:
    """Every connection the fetcher opens, recorded as it is opened (to the proxy, with a proxy set)."""
    made: list[tuple[object, ...]] = []
    real = outbound._connect

    def record(candidates: list[outbound.Candidate], end: float) -> socket.socket:
        sock = real(candidates, end)
        made.append(sock.getpeername())
        return sock

    monkeypatch.setattr(outbound, "_connect", record)
    return made


def through(config: AppConfig, proxy: Proxy) -> AppConfig:
    return config.model_copy(update={"egress_proxy": proxy.endpoint()})


def loaded(path: Path, monkeypatch: pytest.MonkeyPatch, base: AppConfig, **keys: Any) -> AppConfig:
    """The configuration a deployment would get from an app_config.json holding `base`'s two required keys and
    `keys`, loaded the way it loads it (load_app_config)."""
    path.write_text(
        json.dumps({"database_url": base.database_url, "public_origin": base.public_origin, **keys}), encoding="utf-8"
    )
    monkeypatch.setenv(CONFIG_ENV, str(path))
    return load_app_config()


def connect(ip: str, port: int) -> bytes:
    authority = f"{ip}:{port}".encode()
    return b"CONNECT " + authority + b" HTTP/1.1\r\nHost: " + authority + b"\r\n\r\n"


def test_a_fetch_goes_through_the_proxy_to_the_checked_address(
    offline_config: AppConfig,
    sites: Callable[..., Site],
    dns: dict[str, list[list[str]]],
    proxy: Proxy,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    site = sites()
    site.routes["/a?b=1"] = reply(200, b"through")
    dns["pages.test"] = [["127.0.0.1"], [test_fetch.OTHER_LOOPBACK]]  # a second lookup would answer elsewhere
    looked_up: list[Any] = []
    answer = socket.getaddrinfo

    def counted(host: Any, *args: Any, **kwargs: Any) -> Any:
        looked_up.append(host)
        return answer(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", counted)
    config = loaded(  # as a deployment writes it (ADR-049 point 1)
        tmp_path / "app_config.json",
        monkeypatch,
        offline_config,
        egress_proxy={"host": "127.0.0.1", "port": proxy.port},
        fetch_test_allow=[{"ip": "127.0.0.1", "port": site.port}],
    )
    page = fetch.fetch(config, f"http://pages.test:{site.port}/a?b=1")
    assert page.body == b"through"
    assert proxy.heads == [connect("127.0.0.1", site.port)]  # the checked address, never the name
    assert looked_up.count("pages.test") == 1  # resolved once: the tunnel goes to the address that was checked
    assert [(path, headers["host"]) for _, path, headers in site.requests] == [("/a?b=1", f"pages.test:{site.port}")]


def test_without_a_proxy_the_fetcher_connects_directly(
    offline_config: AppConfig,
    sites: Callable[..., Site],
    dns: dict[str, list[list[str]]],
    certificate: tuple[Path, Path],
    proxy: Proxy,
    dialled: list[tuple[object, ...]],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Only app_config.json's egress_proxy sends the fetcher through a proxy: loaded as a deployment loads it, from a
    file without the key, the deployment template's variable and the usual proxy variables, all naming a proxy that
    would answer, are not read, for http or https."""
    for name in ("TECHVAULT_EGRESS_PROXY", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.setenv(name, f"http://127.0.0.1:{proxy.port}")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    plain, secure = sites(), sites(tls=certificate)
    plain.routes["/"] = reply(200, b"direct")
    secure.routes["/"] = reply(200, b"direct and secure")
    dns["pages.test"] = [["127.0.0.1"]]
    allowed = [{"ip": "127.0.0.1", "port": site.port} for site in (plain, secure)]
    config = loaded(tmp_path / "app_config.json", monkeypatch, offline_config, fetch_test_allow=allowed)
    assert config.egress_proxy is None
    assert fetch.fetch(config, plain.url()).body == b"direct"
    page = fetch.fetch(config, secure.url(host="pages.test", scheme="https"), trust=certificate[0])
    assert page.body == b"direct and secure"
    assert dialled == [("127.0.0.1", plain.port), ("127.0.0.1", secure.port)]  # each connection goes to its site
    assert proxy.heads == []


def test_tls_runs_inside_the_tunnel_and_checks_the_name(
    offline_config: AppConfig,
    sites: Callable[..., Site],
    dns: dict[str, list[list[str]]],
    certificate: tuple[Path, Path],
    proxy: Proxy,
) -> None:
    site = sites(tls=certificate)
    site.routes["/"] = reply(200, b"secure")
    config = through(allow(offline_config, site), proxy)
    dns["pages.test"] = dns["other.test"] = [["127.0.0.1"]]
    assert fetch.fetch(config, site.url(host="pages.test", scheme="https"), trust=certificate[0]).body == b"secure"
    with pytest.raises(Failed, match=r"^certificate_invalid$"):  # another name for the same site
        fetch.fetch(config, site.url(host="other.test", scheme="https"), trust=certificate[0])
    assert proxy.heads == [connect("127.0.0.1", site.port)] * 2
    assert len(site.requests) == 1


def test_each_hop_of_a_redirect_is_checked_and_tunnelled_on_its_own(
    offline_config: AppConfig,
    sites: Callable[..., Site],
    dns: dict[str, list[list[str]]],
    proxy: Proxy,
    dialled: list[tuple[object, ...]],
) -> None:
    first = sites()
    third = sites(test_fetch.OTHER_LOOPBACK, first.port)  # a listed port, at an address not listed for it
    second = sites(test_fetch.OTHER_LOOPBACK)  # made after third: its port cannot be first's
    first.routes["/"] = reply(302, b"", ("Location", f"http://next.test:{second.port}/b"))
    second.routes["/b"] = reply(200, b"second")
    dns["pages.test"] = [["127.0.0.1"]]
    dns["next.test"] = [[test_fetch.OTHER_LOOPBACK]]
    listed = (RecordingEndpoint(ip="127.0.0.1", port=first.port), RecordingEndpoint(ip="127.0.0.2", port=second.port))  # type: ignore[arg-type]
    config = through(offline_config.model_copy(update={"fetch_test_allow": listed}), proxy)
    assert fetch.fetch(config, f"http://pages.test:{first.port}/").body == b"second"
    assert proxy.heads == [connect("127.0.0.1", first.port), connect(test_fetch.OTHER_LOOPBACK, second.port)]
    assert dialled == [("127.0.0.1", proxy.port)] * 2
    third.routes["/b"] = reply(200, b"third")
    first.routes["/"] = reply(302, b"", ("Location", f"http://{test_fetch.OTHER_LOOPBACK}:{first.port}/b"))
    with pytest.raises(Refused, match=r"^address_not_allowed$"):
        fetch.fetch(config, f"http://pages.test:{first.port}/")
    assert dialled == [("127.0.0.1", proxy.port)] * 3  # the refused hop never reaches the proxy
    assert proxy.heads[2:] == [connect("127.0.0.1", first.port)]
    assert third.requests == []


def test_an_address_the_fetcher_refuses_never_reaches_the_proxy(
    offline_config: AppConfig,
    sites: Callable[..., Site],
    dns: dict[str, list[list[str]]],
    proxy: Proxy,
    dialled: list[tuple[object, ...]],
) -> None:
    site = sites()
    site.routes["/"] = reply(200, b"ok")
    dns["pages.test"] = [["127.0.0.1"]]
    elsewhere = through(allow(offline_config, site, ip="192.0.2.1"), proxy)  # the port listed, at another address
    with pytest.raises(Refused, match=r"^address_not_allowed$"):
        fetch.fetch(elsewhere, f"http://pages.test:{site.port}/")
    with pytest.raises(Refused, match=r"^bad_scheme$"):
        fetch.fetch(through(allow(offline_config, site), proxy), f"ftp://pages.test:{site.port}/")
    assert dialled == []
    assert proxy.heads == []
    assert fetch.fetch(through(allow(offline_config, site), proxy), f"http://pages.test:{site.port}/").body == b"ok"
    assert dialled == [("127.0.0.1", proxy.port)]


@pytest.mark.parametrize(
    "answer",
    [
        b"HTTP/1.1 403 Forbidden\r\n\r\n",  # the proxy's own address rules said no
        b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n",
        b"HTTP/1.1 301 Moved Permanently\r\nLocation: http://elsewhere/\r\n\r\n",
        b"HTTP/1.1 100 Continue\r\n\r\n" + OPENED,  # an interim reply is no tunnel
        b"HTTP/1.1 0200 OK\r\n\r\n",
        b"HTTP/2.0 200 OK\r\n\r\n",
        b"HTTP/1.1 200 OK\r\nBroken line\r\n\r\n",
        b"HTTP/1.1 200 OK\r\nX: 1\r\n folded\r\n\r\n",
        b"HTTP/1.1 200 OK\r\n",  # cut off before its blank line
        b"",  # closed without a word
        b"HTTP/1.1 200 " + b"x" * 70000 + b"\r\n\r\n",
        b"HTTP/1.1 200 OK\r\n" + b"X: 1234567890\r\n" * 4400 + b"\r\n",  # field lines past 64 KiB
        b"HTTP/1.1 200 OK\r\nX: " + b"a" * (65537 - 24) + b"\r\n\r\n",  # 65537 bytes, blank line included
    ],
)
def test_a_reply_that_opens_no_tunnel_is_a_failed_connection(
    answer: bytes, offline_config: AppConfig, sites: Callable[..., Site], proxy: Proxy
) -> None:
    site = sites()
    site.routes["/"] = reply(200, b"ok")
    config = through(allow(offline_config, site), proxy)
    proxy.answers = [answer]
    with pytest.raises(Failed, match=r"^connection_failed$"):
        fetch.fetch(config, site.url())
    assert proxy.sent_after(1) == [b""]  # no request went into a tunnel that was never opened
    assert site.requests == []
    assert proxy.heads == [connect("127.0.0.1", site.port)]
    proxy.answers = [Relay()]  # control: the same proxy, opening the tunnel
    assert fetch.fetch(config, site.url()).body == b"ok"


@pytest.mark.parametrize(
    "opened",
    [
        b"HTTP/1.1 204 No Content\r\n\r\n",  # any 2xx opens the tunnel
        b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\nTransfer-Encoding: chunked\r\n\r\n",  # ignored (RFC 9110 9.3.6)
        b"HTTP/1.0 200\n\n",  # bare line feeds, no reason phrase
        b"HTTP/1.1 200 OK\r\n" + b"X: 1234567890\r\n" * 4000 + b"\r\n",  # many field lines
        b"HTTP/1.1 200 OK\r\nX: " + b"a" * (65536 - 24) + b"\r\n\r\n",  # exactly 64 KiB, blank line included
    ],
)
def test_any_2xx_reply_opens_the_tunnel(
    opened: bytes, offline_config: AppConfig, sites: Callable[..., Site], proxy: Proxy
) -> None:
    site = sites()
    site.routes["/"] = reply(200, b"ok")
    proxy.answers = [Relay(opened)]
    assert fetch.fetch(through(allow(offline_config, site), proxy), site.url()).body == b"ok"


def test_the_tunnel_s_first_bytes_are_not_read_as_the_proxy_s(
    offline_config: AppConfig, sites: Callable[..., Site], proxy: Proxy
) -> None:
    """A site that answers before it is asked: its reply follows the proxy's in the same write, and must stay unread
    until the fetcher reads its reply."""
    site = sites()

    def eager(out: io.BufferedIOBase) -> None:
        out.write(OPENED + reply(200, b"early"))
        out.flush()
        time.sleep(1)  # the fetcher's request comes in meanwhile, unread

    proxy.answers = [eager]
    assert fetch.fetch(through(allow(offline_config, site), proxy), site.url()).body == b"early"


def test_an_ipv6_address_is_named_in_brackets(
    offline_config: AppConfig, sites: Callable[..., Site], proxy: Proxy, monkeypatch: pytest.MonkeyPatch
) -> None:
    site = sites()
    answer = [(socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("2001:db8::7", site.port, 0, 0))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: answer)
    config = through(allow(offline_config, site, ip="2001:db8::7"), proxy)
    proxy.answers = [b"HTTP/1.1 502 Bad Gateway\r\n\r\n"]  # the test proxy does not reach 2001:db8::/32
    with pytest.raises(Failed, match=r"^connection_failed$"):
        fetch.fetch(config, f"http://pages.test:{site.port}/")
    assert proxy.heads == [connect("[2001:db8::7]", site.port)]


def test_a_candidate_the_proxy_does_not_reach_gives_way_to_the_next(
    offline_config: AppConfig, sites: Callable[..., Site], dns: dict[str, list[list[str]]], proxy: Proxy
) -> None:
    site = sites(test_fetch.OTHER_LOOPBACK)  # the first address gets the proxy's 502, never a connection
    site.routes["/"] = reply(200, b"second")
    dns["pages.test"] = [["127.0.0.1", test_fetch.OTHER_LOOPBACK]]
    listed = tuple(RecordingEndpoint(ip=ip, port=site.port) for ip in ("127.0.0.1", "127.0.0.2"))  # type: ignore[arg-type]
    config = through(offline_config.model_copy(update={"fetch_test_allow": listed}), proxy)
    proxy.answers = [b"HTTP/1.1 502 Bad Gateway\r\n\r\n", Relay()]
    assert fetch.fetch(config, f"http://pages.test:{site.port}/").body == b"second"
    assert proxy.heads == [connect("127.0.0.1", site.port), connect(test_fetch.OTHER_LOOPBACK, site.port)]
    assert len(site.requests) == 1


def test_a_proxy_that_resets_the_connection_mid_reply_gives_way_to_the_next_address(
    offline_config: AppConfig, sites: Callable[..., Site], dns: dict[str, list[list[str]]], proxy: Proxy
) -> None:
    site = sites(test_fetch.OTHER_LOOPBACK)  # the first address's tunnel is reset, never connected
    site.routes["/"] = reply(200, b"second")
    dns["pages.test"] = [["127.0.0.1", test_fetch.OTHER_LOOPBACK]]
    listed = tuple(RecordingEndpoint(ip=ip, port=site.port) for ip in ("127.0.0.1", "127.0.0.2"))  # type: ignore[arg-type]
    config = through(offline_config.model_copy(update={"fetch_test_allow": listed}), proxy)
    proxy.answers = [Reset(b"HTTP/1.1 200 Conn"), Relay()]  # reset before the reply's blank line
    assert fetch.fetch(config, f"http://pages.test:{site.port}/").body == b"second"
    assert proxy.heads == [connect("127.0.0.1", site.port), connect(test_fetch.OTHER_LOOPBACK, site.port)]
    assert len(site.requests) == 1


def test_the_proxy_s_name_is_resolved_for_each_address_tried(
    offline_config: AppConfig, sites: Callable[..., Site], dns: dict[str, list[list[str]]]
) -> None:
    with contextlib.ExitStack() as made:  # each proxy closed, even when a later listener cannot be made
        first = Proxy()
        made.callback(first.close)
        second = Proxy(test_fetch.OTHER_LOOPBACK, first.port)
        made.callback(second.close)
        site = sites(test_fetch.OTHER_LOOPBACK)  # made after both proxies: its port cannot be theirs
        site.routes["/"] = reply(200, b"second")  # the first address gets the proxy's 502, never a connection
        first.answers = [b"HTTP/1.1 502 Bad Gateway\r\n\r\n"]
        dns["egress.test"] = [["127.0.0.1"], [test_fetch.OTHER_LOOPBACK]]  # the proxy moved between the two tries
        dns["pages.test"] = [["127.0.0.1", test_fetch.OTHER_LOOPBACK]]
        listed = tuple(RecordingEndpoint(ip=ip, port=site.port) for ip in ("127.0.0.1", "127.0.0.2"))  # type: ignore[arg-type]
        config = offline_config.model_copy(
            update={"fetch_test_allow": listed, "egress_proxy": ProxyEndpoint(host="egress.test", port=first.port)}
        )
        assert fetch.fetch(config, f"http://pages.test:{site.port}/").body == b"second"
        assert first.heads == [connect("127.0.0.1", site.port)]
        assert second.heads == [connect(test_fetch.OTHER_LOOPBACK, site.port)]


def test_a_proxy_whose_name_does_not_resolve_is_a_failed_connection(
    offline_config: AppConfig, sites: Callable[..., Site], monkeypatch: pytest.MonkeyPatch
) -> None:
    site = sites()
    site.routes["/"] = reply(200, b"ok")

    def lookup(host: object, *args: object, **kwargs: object) -> list[object]:
        assert host == "egress.test"  # the site is named by its address: only the proxy's name is looked up
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    config = allow(offline_config, site).model_copy(
        update={"egress_proxy": ProxyEndpoint(host="egress.test", port=3128)}
    )
    with pytest.raises(Failed, match=r"^connection_failed$"):
        fetch.fetch(config, site.url())
    assert site.requests == []


def test_a_proxy_whose_name_takes_too_long_to_resolve_ends_at_the_deadline(
    offline_config: AppConfig, sites: Callable[..., Site], monkeypatch: pytest.MonkeyPatch
) -> None:
    site = sites()
    site.routes["/"] = reply(200, b"ok")
    released, answered = threading.Event(), threading.Event()

    def lookup(host: object, port: object, *args: object, **kwargs: object) -> list[object]:
        if host == "pages.test":  # the site's name answers at once
            return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port))]
        released.wait(10)  # the proxy's is held until the test is done with it
        answered.set()
        raise socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution")

    deadlines: list[tuple[str, float, str]] = []
    resolve = outbound.resolve

    def recorded(host: str, port: int, end: float, pool: str = "remote") -> list[outbound.Candidate]:
        deadlines.append((host, end, pool))
        return resolve(host, port, end, pool)

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setattr(outbound, "resolve", recorded)
    config = allow(offline_config, site).model_copy(
        update={"egress_proxy": ProxyEndpoint(host="egress.test", port=3128)}
    )
    try:
        with pytest.raises(Failed, match=r"^timed_out$"):
            fetch.fetch(config, f"http://pages.test:{site.port}/", timeout=0.5)
        assert not answered.is_set()  # the fetch ended at its deadline, not when the lookup gave up
    finally:
        released.set()
    assert [(host, pool) for host, _, pool in deadlines] == [("pages.test", "fetch"), ("egress.test", "fetch")]
    assert deadlines[0][1] == deadlines[1][1]  # the proxy's lookup has the fetch's own deadline, not one of its own
    assert site.requests == []


def test_a_proxy_that_cannot_be_reached_is_a_failed_connection(
    offline_config: AppConfig, sites: Callable[..., Site]
) -> None:
    site = sites()
    site.routes["/"] = reply(200, b"ok")
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        closed = unused.getsockname()[1]  # bound, not listening: connections are refused
        config = allow(offline_config, site).model_copy(
            update={"egress_proxy": ProxyEndpoint(host="127.0.0.1", port=closed)}
        )
        with pytest.raises(Failed, match=r"^connection_failed$"):
            fetch.fetch(config, site.url())
    assert site.requests == []


def test_one_deadline_covers_the_proxy_s_reply(
    offline_config: AppConfig, sites: Callable[..., Site], proxy: Proxy
) -> None:
    def trickle(out: io.BufferedIOBase) -> None:
        for byte in OPENED:  # one byte every 0.3 s: each read is quick, the whole reply takes 12 s
            out.write(bytes([byte]))
            out.flush()
            time.sleep(0.3)

    site = sites()
    site.routes["/"] = reply(200, b"ok")
    proxy.answers = [trickle]
    started = time.monotonic()
    with pytest.raises(Failed, match=r"^timed_out$"):
        fetch.fetch(through(allow(offline_config, site), proxy), site.url(), timeout=1.0)
    assert time.monotonic() - started < 8  # ended at its deadline, long before the reply would have
    assert site.requests == []


@pytest.mark.parametrize(
    "host", ["egress", "egress.internal", "egress.internal.", "egress_proxy", "10.0.0.5", "fd00::5"]
)
def test_the_proxy_is_named_by_a_host_name_or_an_address(host: str) -> None:
    assert ProxyEndpoint(host=host, port=3128).host == host


@pytest.mark.parametrize(
    "host",
    [
        "", "http://egress", "egress:3128", "[fd00::5]", "eg ress", "-egress", "egress-", "a" * 64, "égress",
        ".", "egress..internal", "egress.internal..",
        "fd00::5%bad scope", "fd00::5%内网", "fe80::1%eth0",  # ipaddress takes any text after % as a zone
    ],
)  # fmt: skip
def test_a_proxy_host_that_is_no_name_or_address_is_refused(host: str) -> None:
    with pytest.raises(ValidationError):
        ProxyEndpoint(host=host, port=3128)


@pytest.mark.parametrize("port", [1, 3128, 65535])
def test_the_proxy_s_port_is_a_tcp_port(port: int) -> None:
    assert ProxyEndpoint(host="egress", port=port).port == port


# 0 is no port a proxy listens on; getaddrinfo takes 65536 + n as port n (68664 would reach 3128), and connect()
# refuses the rest with OverflowError, which is no OSError the fetcher maps to a reason
@pytest.mark.parametrize("port", [0, -1, 65536, 68664, 2**31])
def test_a_proxy_port_outside_tcp_s_range_is_refused(port: int) -> None:
    with pytest.raises(ValidationError):
        ProxyEndpoint(host="egress", port=port)
