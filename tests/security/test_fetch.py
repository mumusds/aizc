"""The public web fetcher (ADR-047; docs/17 section 2; docs/09 section 5), against local sites the test controls.

Each site answers with the raw bytes the test wrote, so lengths, chunks, encodings and cut-offs are exactly what a
test names. Every refusal is shown against a site that would have answered, with a positive control that it does
answer once allowed, so "zero requests" cannot come from a site nobody could reach.
"""

import gzip
import io
import ipaddress
import shutil
import socket
import socketserver
import ssl
import subprocess
import threading
import time
import tracemalloc
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from app import fetch, links
from app.ai import outbound
from app.config import AppConfig, RecordingEndpoint
from app.fetch import Failed, Refused

OPENSSL = shutil.which("openssl") or ""
OTHER_LOOPBACK = "127.0.0.2"
MiB = 1024 * 1024
Route = bytes | Callable[[io.BufferedIOBase], None]


def reply(status: int = 200, body: bytes = b"", *headers: tuple[str, str], length: bool = True) -> bytes:
    """A raw HTTP/1.1 reply; Content-Length is the body's unless `length` is False."""
    lines = [f"HTTP/1.1 {status} X", *(f"{name}: {value}" for name, value in headers), "Connection: close"]
    if length:
        lines.append(f"Content-Length: {len(body)}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + body


class Site:
    """A local site: each path answers with its route (raw bytes, or a function writing to the connection); any
    other path gets a 404. Requests are recorded as (method, path, headers)."""

    def __init__(self, address: str, port: int, tls: tuple[Path, Path] | None) -> None:
        self.address = address
        self.routes: dict[str, Route] = {}
        self.requests: list[tuple[str, str, dict[str, str]]] = []
        self.hung_up = 0  # replies the fetcher stopped reading before they were written whole
        self.close_notify = False  # over TLS: end each reply with close_notify, not only by closing the connection
        site = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                first = self.rfile.readline(65537)
                if not first:  # a connection the fetcher made and wrote nothing on (its caller stopped it): no request
                    return
                method, path, _ = first.decode("latin-1").split(" ", 2)
                headers: dict[str, str] = {}
                while (line := self.rfile.readline(65537)) not in (b"\r\n", b""):
                    name, _, value = line.decode("latin-1").partition(":")
                    headers[name.strip().lower()] = value.strip()
                site.requests.append((method, path, headers))
                self.rfile.read(int(headers.get("content-length", "0")))  # a model call's body, read before replying
                route = site.routes.get(path, reply(404))
                try:
                    route(self.wfile) if callable(route) else self.wfile.write(route)
                    if site.close_notify:
                        self.request.unwrap()
                except OSError:  # the fetcher hung up: what it does when a reply is too large or too slow
                    site.hung_up += 1

        socketserver.ThreadingTCPServer.allow_reuse_address = True
        self.server = socketserver.ThreadingTCPServer((address, port), Handler)
        self.server.daemon_threads = True
        if tls:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(*tls)
            self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.port: int = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self, path: str = "/", host: str | None = None, scheme: str = "http") -> str:
        return f"{scheme}://{host or self.address}:{self.port}{path}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def sites() -> Iterator[Callable[..., Site]]:
    made: list[Site] = []

    def make(address: str = "127.0.0.1", port: int = 0, tls: tuple[Path, Path] | None = None) -> Site:
        made.append(Site(address, port, tls))
        return made[-1]

    yield make
    for site in made:
        site.close()


@pytest.fixture
def dns(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[list[str]]]:
    """Names to answers: each lookup of a name takes the next answer, the last one repeats."""
    table: dict[str, list[list[str]]] = {}
    real = socket.getaddrinfo

    def lookup(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        if host not in table:
            return real(host, port, *args, **kwargs)
        answers = table[host]
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, port)) for ip in answer]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    return table


def lookups(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Every name lookup from now on, recorded; each answers nothing."""
    seen: list[Any] = []

    def lookup(*args: Any, **kwargs: Any) -> list[Any]:
        seen.append(args)
        return []

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    return seen


@pytest.fixture(scope="session")
def certificate(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """A throwaway self-signed certificate for pages.test."""
    assert OPENSSL, "openssl is needed to make a test certificate"
    where = tmp_path_factory.mktemp("tls")
    cert, key = where / "cert.pem", where / "key.pem"
    subprocess.run(
        [OPENSSL, "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
         "-keyout", str(key), "-out", str(cert), "-days", "1", "-subj", "/CN=pages.test",
         "-addext", "subjectAltName=DNS:pages.test"],
        check=True, capture_output=True,
    )  # fmt: skip
    return cert, key


def allow(config: AppConfig, *sites: Site, ip: str | None = None) -> AppConfig:
    """fetch_test_allow listing exactly these sites (at `ip` in place of their own address, if given)."""
    listed = tuple(RecordingEndpoint(ip=ip or site.address, port=site.port) for site in sites)  # type: ignore[arg-type]
    return config.model_copy(update={"fetch_test_allow": listed})


def test_a_page_comes_back_with_its_type_charset_and_body_from_a_plain_get(
    offline_config: AppConfig, sites: Callable[..., Site]
) -> None:
    site = sites()
    site.routes["/a?b=1"] = reply(200, "页".encode(), ("Content-Type", 'Text/HTML; charset="UTF-8"'))
    page = fetch.fetch(allow(offline_config, site), site.url("/a?b=1#part"))
    assert (page.status, page.media_type, page.charset, page.body) == (200, "text/html", "utf-8", "页".encode())
    assert page.url == site.url("/a?b=1#part")
    [(method, path, headers)] = site.requests
    assert (method, path) == ("GET", "/a?b=1")  # the fragment is not sent
    assert (headers["user-agent"], headers["accept-encoding"], headers["connection"]) == (
        "techvault-fetch/1",  # ADR-047 point 3, written out: not the module's own constant
        "gzip",
        "close",
    )
    assert not {"cookie", "authorization", "proxy-authorization"} & set(headers)


def test_a_path_and_query_are_sent_percent_encoded_and_existing_escapes_kept(
    offline_config: AppConfig, sites: Callable[..., Site]
) -> None:
    site = sites()
    site.routes["/%E6%96%87%20x/a%2Fb?q=%E5%AD%97&r=%41"] = reply(200, b"ok")
    assert fetch.fetch(allow(offline_config, site), site.url("/文 x/a%2Fb?q=字&r=%41")).body == b"ok"


def test_gzip_is_undone_member_after_member(offline_config: AppConfig, sites: Callable[..., Site]) -> None:
    site = sites()
    site.routes["/"] = reply(200, gzip.compress(b"one ") + gzip.compress(b"two"), ("Content-Encoding", "gzip"))
    assert fetch.fetch(allow(offline_config, site), site.url()).body == b"one two"


def test_redirects_are_followed_five_times_and_no_more(offline_config: AppConfig, sites: Callable[..., Site]) -> None:
    site = sites()
    for hop in range(1, 7):  # /1 -> /2 -> ... -> /6 -> /7; only /6 answers on the second run
        site.routes[f"/{hop}"] = reply(302 if hop < 6 else 200, b"", ("Location", f"/{hop + 1}"))
    page = fetch.fetch(allow(offline_config, site), site.url("/1"))
    assert (page.status, page.url) == (200, site.url("/6"))
    site.routes["/6"] = reply(308, b"", ("Location", "/7"))
    site.requests.clear()
    with pytest.raises(Failed, match="too_many_redirects"):
        fetch.fetch(allow(offline_config, site), site.url("/1"))
    assert [path for _, path, _ in site.requests] == ["/1", "/2", "/3", "/4", "/5", "/6"]


def test_each_redirect_is_checked_as_the_first_hop_was(offline_config: AppConfig, sites: Callable[..., Site]) -> None:
    first = sites()
    second = sites(OTHER_LOOPBACK, first.port)  # same port: only the address keeps it out
    second.routes["/"] = reply(200, b"second")
    first.routes["/"] = reply(301, b"", ("Location", second.url()))
    with pytest.raises(Refused, match="address_not_allowed"):  # the second site is loopback and not listed
        fetch.fetch(allow(offline_config, first), first.url())
    assert (len(first.requests), len(second.requests)) == (1, 0)
    for location in ("http://user:pw@127.0.0.1/", "file:///etc/hostname", "http://0x7f.1/", "http://127.0.0.1:22/"):
        first.routes["/"] = reply(302, b"", ("Location", location))
        with pytest.raises(Refused):
            fetch.fetch(allow(offline_config, first), first.url())
    # Control: listed, the second site does receive the redirected request.
    first.routes["/"] = reply(307, b"", ("Location", second.url()))
    assert fetch.fetch(allow(offline_config, first, second), first.url()).body == b"second"
    assert len(second.requests) == 1


@pytest.mark.parametrize(
    ("location", "reason"),
    [
        ("/a\tb", "bad_url"),  # urljoin would drop the tab and ask for /ab
        ("/a\\b", "bad_url"),
        ("/\t/../ab", "bad_url"),  # the tab's segment would go with the dot segment, leaving /ab
        ("/\\/../ab", "bad_url"),
        ("http://[::1/ab", "bad_url"),  # an unbalanced bracket: urljoin itself fails
        ("http://localhost:{p}/ab", "address_not_allowed"),
        ("//LocalHost.:{p}/ab", "address_not_allowed"),
    ],
)
def test_a_location_is_checked_before_it_is_joined(
    location: str, reason: str, offline_config: AppConfig, sites: Callable[..., Site], monkeypatch: pytest.MonkeyPatch
) -> None:
    site = sites()
    site.routes["/"] = reply(302, b"", ("Location", location.format(p=site.port)))
    site.routes["/ab"] = reply(200, b"would be reached")
    looked_up = lookups(monkeypatch)
    with pytest.raises(Refused, match=rf"^{reason}$"):
        fetch.fetch(allow(offline_config, site), site.url())
    assert [path for _, path, _ in site.requests] == ["/"] and looked_up == []
    site.routes["/"] = reply(302, b"", ("Location", "/ab"))  # control: the same site reached by a plain redirect
    assert fetch.fetch(allow(offline_config, site), site.url()).body == b"would be reached"


CHUNKED = ("Transfer-Encoding", "chunked")


@pytest.mark.parametrize(
    ("body", "headers", "reason"),
    [
        (b"", (("Content-Length", "0"), ("Content-Length", "5")), "bad_framing"),
        (b"", (CHUNKED, ("Content-Length", "5")), "bad_framing"),
        (b"", (("Transfer-Encoding", "gzip, chunked"),), "bad_framing"),
        (b"short", (("Content-Length", "10"),), "incomplete_reply"),  # cut off
        (b"2\r\nok\r\n0\r\nBroken trailer\r\n\r\n", (CHUNKED,), "bad_framing"),
        (b"5\r\nhe", (CHUNKED,), "incomplete_reply"),
    ],
)
def test_a_redirect_that_cannot_be_read_whole_is_not_followed(
    body: bytes,
    headers: tuple[tuple[str, str], ...],
    reason: str,
    offline_config: AppConfig,
    sites: Callable[..., Site],
) -> None:
    site = sites()
    site.routes["/"] = reply(302, body, ("Location", "/next"), *headers, length=False)
    site.routes["/next"] = reply(200, b"next")
    config = allow(offline_config, site)
    with pytest.raises(Failed, match=rf"^{reason}$"):
        fetch.fetch(config, site.url())
    assert [path for _, path, _ in site.requests] == ["/"]
    site.routes["/"] = reply(302, b"2\r\nok\r\n0\r\n\r\n", ("Location", "/next"), CHUNKED, length=False)
    assert fetch.fetch(config, site.url()).body == b"next"  # control: a redirect read whole is followed


@pytest.mark.parametrize("code", [b"0302", b"30", b"3o2"])  # int() reads the first as 302; http.client refuses the rest
def test_a_redirect_with_a_status_code_that_is_not_three_digits_is_not_followed(
    code: bytes, offline_config: AppConfig, sites: Callable[..., Site]
) -> None:
    site = sites()
    site.routes["/"] = b"HTTP/1.1 " + code + b" X\r\nLocation: /next\r\nContent-Length: 0\r\n\r\n"
    site.routes["/next"] = reply(200, b"next")
    config = allow(offline_config, site)
    with pytest.raises(Failed, match=r"^bad_framing$"):
        fetch.fetch(config, site.url())
    assert [path for _, path, _ in site.requests] == ["/"]
    site.routes["/"] = b"HTTP/1.1 302\r\nLocation: /next\r\nContent-Length: 0\r\n\r\n"  # control: no reason phrase
    assert fetch.fetch(config, site.url()).body == b"next"


@pytest.mark.parametrize("media_type", ["text/html", "multipart/related"])
@pytest.mark.parametrize("parameter", ["title*" + "9" * 5000 + "*=x", "charset*=%00''x"])
def test_parameters_that_cannot_be_read_fail_with_a_reason_code(
    media_type: str, parameter: str, offline_config: AppConfig, sites: Callable[..., Site]
) -> None:
    """The email parser raises ValueError for an RFC 2231 continuation number int() refuses (for a multipart type while
    http.client reads the headers: it looks for the boundary), and for a NUL in a charset's name when the charset is
    asked for. An interim reply's Content-Type is never read as MIME: it does not count."""
    site = sites()
    config = allow(offline_config, site)
    unreadable = f"{media_type}; {parameter}"
    site.routes["/"] = reply(200, b"<p>ok</p>", ("Content-Type", unreadable))
    with pytest.raises(Failed, match=r"^bad_framing$"):
        fetch.fetch(config, site.url())
    site.routes["/"] = b"HTTP/1.1 200 X\r\nContent-Type: " + unreadable.encode() + b"\r\n"  # and cut off
    with pytest.raises(Failed, match=r"^incomplete_reply$"):
        fetch.fetch(config, site.url())
    readable = f"{media_type}; charset=utf-8; title*0*=x"
    interim = b"HTTP/1.1 103 X\r\nContent-Type: " + unreadable.encode() + b"\r\n\r\n"
    site.routes["/"] = interim + reply(200, b"<p>ok</p>", ("Content-Type", readable))
    page = fetch.fetch(config, site.url())  # control: readable parameters, after an interim reply's unreadable ones
    assert (page.media_type, page.charset, page.body) == (media_type, "utf-8", b"<p>ok</p>")


def test_a_status_line_of_64_kib_is_taken(offline_config: AppConfig, sites: Callable[..., Site]) -> None:
    """http.client's limit, line end included: 65536 bytes are a status line, 65537 are not (in the failing cases)."""
    site = sites()
    line = b"HTTP/1.1 200 " + b"x" * (65536 - 15) + b"\r\n"
    assert len(line) == 65536
    site.routes["/"] = line + b"Content-Length: 2\r\n\r\nok"
    assert fetch.fetch(allow(offline_config, site), site.url()).body == b"ok"


def test_framing_fields_are_checked_without_keeping_a_block_s_values() -> None:
    """A header block may hold 100 lines of 64 KiB: its framing values are checked as they come, not kept."""
    agreeing = [b"Content-Length: " + b"00," * 21000 + b"00\r\n"] * 100  # two million values, all zero
    tracemalloc.start()
    try:
        assert fetch._framed(agreeing, "HTTP/1.1")
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 16 * MiB  # the values of one line at a time; keeping them all took about 90 MiB


@pytest.mark.parametrize(
    "conflict",
    [
        [b"Transfer-Encoding: chunked\r\n", b"Content-Length: 5\r\n"],
        [b"Content-Length: 5\r\n", b"Transfer-Encoding: chunked\r\n"],
    ],
)
def test_the_second_framing_field_ends_the_check(conflict: list[bytes]) -> None:
    """Once both fields are seen the block is refused: the lines after them are not read."""
    read_on: list[bytes] = []

    def fields() -> Iterator[bytes]:
        yield b"Content-Type: text/html\r\n"
        yield from conflict
        read_on.append(b"Content-Length: " + b"5," * 30000 + b"5\r\n")
        yield read_on[-1]

    assert not fetch._framed(fields(), "HTTP/1.1")
    assert read_on == []
    assert fetch._framed(iter(conflict[:1]), "HTTP/1.1")  # control: either field alone is taken


def test_an_explicit_empty_query_is_sent_as_it_is(offline_config: AppConfig, sites: Callable[..., Site]) -> None:
    site = sites()
    site.routes["/page"] = reply(200, b"no query")
    site.routes["/page?"] = reply(200, b"empty query")
    site.routes["/moved"] = reply(302, b"", ("Location", "/page?"))
    config = allow(offline_config, site)
    assert fetch.fetch(config, site.url("/page")).body == b"no query"
    assert fetch.fetch(config, site.url("/page?")).body == b"empty query"
    page = fetch.fetch(config, site.url("/moved"))
    assert (page.body, page.url) == (b"empty query", site.url("/page?"))


def test_a_query_only_redirect_keeps_the_path_as_it_was_asked_for(
    offline_config: AppConfig, sites: Callable[..., Site]
) -> None:
    """RFC 3986 section 5.2.2: an empty reference path takes the base's as it is; only merged paths lose dots."""
    site = sites()
    site.routes["/a/../b"] = reply(302, b"", ("Location", "?q=2"))
    site.routes["/a/../b?q=2"] = reply(200, b"same path")
    assert fetch.fetch(allow(offline_config, site), site.url("/a/../b")).body == b"same path"
    assert [path for _, path, _ in site.requests] == ["/a/../b", "/a/../b?q=2"]


@pytest.mark.parametrize(
    ("base", "reference", "target"),
    [
        ("http://a/x/../y?q", "?r", "http://a/x/../y?r"),
        ("http://a/x/../y?q", "#f", "http://a/x/../y?q#f"),
        ("http://a/x/../y?q#e", "", "http://a/x/../y?q#e"),
        ("http://a/x/../y", "z/../w", "http://a/w"),  # merged, then the whole path loses its dots
        ("http://a/x", "//b/c/../d", "http://b/d"),
    ],
)
def test_only_merged_or_given_paths_lose_their_dot_segments(base: str, reference: str, target: str) -> None:
    assert fetch._resolve(base, reference) == target


def test_a_redirect_resolves_as_rfc_3986_says_and_keeps_the_fragment(
    offline_config: AppConfig, sites: Callable[..., Site]
) -> None:
    """urljoin would ask for /a/images/cover.png and drop #install."""
    site = sites()
    site.routes["/a/b"] = reply(302, b"", ("Location", "images//cover.png"))
    site.routes["/a/images//cover.png"] = reply(200, b"cover")
    page = fetch.fetch(allow(offline_config, site), site.url("/a/b#install"))
    assert (page.body, page.url) == (b"cover", site.url("/a/images//cover.png#install"))
    site.routes["/a/b"] = reply(302, b"", ("Location", "/a/images//cover.png#other"))  # its own fragment wins
    assert fetch.fetch(allow(offline_config, site), site.url("/a/b#install")).url.endswith("#other")


BASE = "http://a/b/c/d;p?q"
RFC_3986_EXAMPLES = [  # section 5.4.1 and 5.4.2, each resolved against BASE
    ("g:h", "g:h"), ("g", "http://a/b/c/g"), ("./g", "http://a/b/c/g"), ("g/", "http://a/b/c/g/"), ("/g", "http://a/g"),
    ("//g", "http://g"), ("?y", "http://a/b/c/d;p?y"), ("g?y", "http://a/b/c/g?y"), ("#s", "http://a/b/c/d;p?q#s"),
    ("g#s", "http://a/b/c/g#s"), ("g?y#s", "http://a/b/c/g?y#s"), (";x", "http://a/b/c/;x"), ("g;x", "http://a/b/c/g;x"),
    ("g;x?y#s", "http://a/b/c/g;x?y#s"), ("", "http://a/b/c/d;p?q"), (".", "http://a/b/c/"), ("./", "http://a/b/c/"),
    ("..", "http://a/b/"), ("../", "http://a/b/"), ("../g", "http://a/b/g"), ("../..", "http://a/"),
    ("../../", "http://a/"), ("../../g", "http://a/g"), ("../../../g", "http://a/g"), ("../../../../g", "http://a/g"),
    ("/./g", "http://a/g"), ("/../g", "http://a/g"), ("g.", "http://a/b/c/g."), (".g", "http://a/b/c/.g"),
    ("g..", "http://a/b/c/g.."), ("..g", "http://a/b/c/..g"), ("./../g", "http://a/b/g"), ("./g/.", "http://a/b/c/g/"),
    ("g/./h", "http://a/b/c/g/h"), ("g/../h", "http://a/b/c/h"), ("g;x=1/./y", "http://a/b/c/g;x=1/y"),
    ("g;x=1/../y", "http://a/b/c/y"), ("g?y/./x", "http://a/b/c/g?y/./x"), ("g?y/../x", "http://a/b/c/g?y/../x"),
    ("g#s/./x", "http://a/b/c/g#s/./x"), ("g#s/../x", "http://a/b/c/g#s/../x"), ("http:g", "http:g"),
]  # fmt: skip


@pytest.mark.parametrize(("reference", "target"), RFC_3986_EXAMPLES)
def test_references_resolve_as_in_rfc_3986(reference: str, target: str) -> None:
    assert fetch._resolve(BASE, reference) == target


def test_a_location_sent_as_utf8_is_read_as_utf8(offline_config: AppConfig, sites: Callable[..., Site]) -> None:
    site = sites()
    site.routes["/"] = reply(302, b"", ("Location", "/页".encode().decode("latin-1")))
    site.routes["/%E9%A1%B5"] = reply(200, b"ok")
    assert fetch.fetch(allow(offline_config, site), site.url()).body == b"ok"


@pytest.mark.parametrize(
    ("written", "reason"),
    [
        ("ftp://{a}:{p}/", "bad_scheme"),
        ("http://user:pw@{a}:{p}/", "credentials"),
        ("http://{a}:{p}/\tx", "bad_url"),
        ("http://{a}:{p}/a\\b", "bad_url"),  # a browser reads a backslash as a slash, urlsplit does not
        ("http://0x7f.1:{p}/", "obfuscated_address"),
        ("http://2130706433:{p}/", "obfuscated_address"),
        ("http://127.1:{p}/", "obfuscated_address"),
        ("http://0177.0.0.1:{p}/", "obfuscated_address"),
        ("http://127.0.0.1.:{p}/", "obfuscated_address"),
        ("http://\uff11\uff12\uff17.0.0.1:{p}/", "obfuscated_address"),  # full-width digits
        ("http://example.123:{p}/", "bad_url"),
        ("http://[fe80::1%25lo]:{p}/", "bad_url"),
        ("http://{a}:8080/", "port_not_allowed"),
        ("http://" + "1" * 5000 + ":{p}/", "bad_url"),  # longer than any name: idna refuses past 1024 characters
        ("http://{a}:{p}/\ud800", "bad_url"),  # a lone surrogate, which has no UTF-8
        ("http://{a}:{p}/?q=\udfff", "bad_url"),
        ("http://{a}:{p}/#\udcff", "bad_url"),  # never sent, but it would come back in Page.url
        ("http://localhost:{p}/", "address_not_allowed"),  # refused by name, never looked up (docs/17)
        ("http://LocalHost.:{p}/", "address_not_allowed"),
        ("http://pages.localhost:{p}/", "address_not_allowed"),
    ],
)
def test_addresses_the_fetcher_does_not_reach_are_refused_before_anything_is_sent(
    written: str, reason: str, offline_config: AppConfig, sites: Callable[..., Site], monkeypatch: pytest.MonkeyPatch
) -> None:
    site = sites()
    site.routes["/"] = reply(200, b"ok")
    config = allow(offline_config, site)
    looked_up = lookups(monkeypatch)
    with pytest.raises(Refused, match=rf"^{reason}$"):
        fetch.fetch(config, written.format(a=site.address, p=site.port))
    assert site.requests == [] and looked_up == []
    assert fetch.fetch(config, site.url()).body == b"ok"  # control: the plain address reaches the site


def test_loopback_and_private_addresses_get_nothing_unless_listed(
    offline_config: AppConfig, sites: Callable[..., Site], dns: dict[str, list[list[str]]]
) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))  # picks the outgoing interface; UDP connect sends nothing
        private = probe.getsockname()[0]
    assert ipaddress.ip_address(private).is_private
    site = sites()
    reachable = sites(private, site.port)  # the same port at the private address: listening there, not on all
    site.routes["/"] = reachable.routes["/"] = reply(200, b"ok")
    elsewhere = allow(offline_config, site, ip="192.0.2.1")  # the port is listed, at another address
    dns["pages.test"] = [[private]]
    for url in (f"http://pages.test:{site.port}/", f"http://127.0.0.1:{site.port}/"):
        with pytest.raises(Refused, match="address_not_allowed"):
            fetch.fetch(elsewhere, url)
    dns["pages.test"] = [["127.0.0.1", private]]  # one address that is not allowed is enough to refuse
    with pytest.raises(Refused, match="address_not_allowed"):
        fetch.fetch(allow(offline_config, site, ip="127.0.0.1"), f"http://pages.test:{site.port}/")
    assert site.requests == [] and reachable.requests == []
    dns["pages.test"] = [[private]]  # control: listed at the private address, the site does answer
    assert fetch.fetch(allow(offline_config, site, ip=private), f"http://pages.test:{site.port}/").body == b"ok"


def test_a_link_local_address_is_refused_even_when_listed(
    offline_config: AppConfig,
    sites: Callable[..., Site],
    dns: dict[str, list[list[str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Link-local addresses (169.254.0.0/16, cloud metadata among them) are never reached, even when listed."""
    site = sites()
    site.routes["/"] = reply(200, b"ok")
    dns["pages.test"] = [["169.254.169.254"]]
    tried: list[Any] = []

    class Recording(socket.socket):
        def connect(self, address: Any) -> None:
            tried.append(address)
            raise ConnectionRefusedError

    monkeypatch.setattr(socket, "socket", Recording)
    with pytest.raises(Refused, match=r"^address_not_allowed$"):
        fetch.fetch(allow(offline_config, site, ip="169.254.169.254"), f"http://pages.test:{site.port}/")
    assert tried == []
    dns["pages.test"] = [["192.0.2.1"]]  # control: a listed address that is not link-local is connected to
    with pytest.raises(Failed, match=r"^connection_failed$"):
        fetch.fetch(allow(offline_config, site, ip="192.0.2.1"), f"http://pages.test:{site.port}/")
    assert tried == [("192.0.2.1", site.port)]


def test_the_fetcher_and_the_model_egress_each_reach_only_their_own_test_sites(
    offline_config: AppConfig, sites: Callable[..., Site]
) -> None:
    pages = sites()
    models = sites(OTHER_LOOPBACK, pages.port)  # the same port: only the address tells the two lists apart
    pages.routes["/"] = reply(200, b"page")
    models.routes["/"] = reply(200, b"page")
    pages.routes["/v1/chat/completions"] = models.routes["/v1/chat/completions"] = reply(200, b"{}")
    config = allow(offline_config, pages).model_copy(
        update={"egress_test_allow": allow(offline_config, models).fetch_test_allow}
    )

    def call(site: Site) -> outbound.Reply:
        model = outbound.Target("remote", site.url("/v1"), "ollama", "generation", "m")
        return outbound.post_json(config, model, "/chat/completions", {"model": "m"}, timeout=5)

    with pytest.raises(Refused, match=r"^address_not_allowed$"):
        fetch.fetch(config, models.url())
    with pytest.raises(outbound.Refused, match=r"^address_not_allowed$"):
        call(pages)
    assert (pages.requests, models.requests) == ([], [])
    assert fetch.fetch(config, pages.url()).body == b"page"  # controls: each reaches its own
    assert call(models).status == 200
    assert [(m, p) for m, p, _ in pages.requests + models.requests] == [("GET", "/"), ("POST", "/v1/chat/completions")]


def test_the_connection_goes_to_the_address_that_was_checked(
    offline_config: AppConfig, sites: Callable[..., Site], dns: dict[str, list[list[str]]]
) -> None:
    site = sites()
    outside = sites(OTHER_LOOPBACK, site.port)
    site.routes["/"] = outside.routes["/"] = reply(200, b"ok")
    dns["pages.test"] = [["127.0.0.1"], [OTHER_LOOPBACK]]  # rebinds after the first lookup
    fetch.fetch(allow(offline_config, site), f"http://pages.test:{site.port}/")
    assert (len(site.requests), len(outside.requests)) == (1, 0)


def test_a_redirect_to_the_same_name_looks_it_up_again(
    offline_config: AppConfig,
    sites: Callable[..., Site],
    dns: dict[str, list[list[str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each hop is checked as the first was: the addresses checked for one hop are not reused for the next, so a name
    that rebinds between hops to an address outside the list is refused, and nothing is sent to either address."""
    site = sites()
    outside = sites(OTHER_LOOPBACK, site.port)
    site.routes["/"] = reply(302, b"", ("Location", "/next"))
    site.routes["/next"] = outside.routes["/next"] = reply(200, b"next")
    dns["pages.test"] = [["127.0.0.1"], [OTHER_LOOPBACK]]  # rebinds after the first lookup
    looked_up: list[Any] = []
    resolve = socket.getaddrinfo

    def lookup(host: Any, *args: Any, **kwargs: Any) -> Any:
        looked_up.append(host)
        return resolve(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    config = allow(offline_config, site)
    with pytest.raises(Refused, match=r"^address_not_allowed$"):
        fetch.fetch(config, f"http://pages.test:{site.port}/")
    assert looked_up == ["pages.test", "pages.test"]
    assert ([path for _, path, _ in site.requests], outside.requests) == (["/"], [])
    dns["pages.test"] = [["127.0.0.1"]]  # control: a name that stays put is followed to the second path
    assert fetch.fetch(config, f"http://pages.test:{site.port}/").body == b"next"


def test_a_public_name_reaches_the_connection_only_on_its_default_port(
    offline_config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With fetch_test_allow empty, as in production, a name resolving to a public address goes on to the connection,
    to exactly that address (nothing leaves this machine: the connection is refused)."""
    public = ("93.184.215.14", 443)
    assert offline_config.fetch_test_allow == ()
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", public)])
    tried: list[Any] = []

    class Recording(socket.socket):
        def connect(self, address: Any) -> None:
            tried.append(address)
            raise ConnectionRefusedError

    monkeypatch.setattr(socket, "socket", Recording)
    with pytest.raises(Failed, match="connection_failed"):
        fetch.fetch(offline_config, "https://pages.example.com/a")
    assert tried == [public]
    with pytest.raises(Refused, match="port_not_allowed"):
        fetch.fetch(offline_config, "https://pages.example.com:8443/a")
    assert tried == [public]


@pytest.mark.parametrize(
    ("route", "reason"),
    [
        (reply(200, b"", ("Content-Length", str(10 * MiB + 1)), length=False), "too_large"),
        (reply(200, b"x" * (10 * MiB + 1), length=False), "too_large"),  # no length: read to the cap, no further
        (reply(200, gzip.compress(b"\0" * (10 * MiB + 1)), ("Content-Encoding", "gzip")), "too_large"),
        (reply(200, b"%x\r\n" % (10 * MiB + 1), ("Transfer-Encoding", "chunked"), length=False), "too_large"),
        (reply(200, b"short", ("Content-Length", "100"), length=False), "incomplete_reply"),
        (reply(200, gzip.compress(b"x" * 1000)[:-8], ("Content-Encoding", "gzip")), "incomplete_reply"),
        (b"HTTP/1.1 200 X\r\nContent-Length: 2\r\n", "incomplete_reply"),  # headers cut off
        (b"HTTP/1.1 302 X\r\nLocation: /elsewhere\r\n", "incomplete_reply"),  # a redirect's headers cut off
        (b"HTTP/1.1 404 X\r\nContent-Length: 2\r\n", "incomplete_reply"),  # cut off before its status counts
        (reply(200, b"2\r\nok\r\n0\r\n", ("Transfer-Encoding", "chunked"), length=False), "incomplete_reply"),
        (reply(200, b"not gzip", ("Content-Encoding", "gzip")), "bad_encoding"),
        (reply(200, b"x", ("Content-Encoding", "br")), "unsupported_encoding"),
        (reply(200, b"x", ("Content-Encoding", "gzip, gzip")), "unsupported_encoding"),
        (reply(404, b"gone"), "http_status"),
        (reply(302, b""), "bad_redirect"),
        (reply(200, b"ok", ("Content-Length", "2"), ("Content-Length", "100"), length=False), "bad_framing"),
        (reply(200, b"ok", ("Content-Length", "2, 3"), length=False), "bad_framing"),
        (reply(200, b"ok", ("Content-Length", "+2"), length=False), "bad_framing"),
        (reply(200, b"2\r\nok\r\n0\r\n\r\n", ("Transfer-Encoding", "gzip, chunked"), length=False), "bad_framing"),
        (reply(200, b"2\r\nok\r\n0\r\n\r\n", ("Transfer-Encoding", "chunked")), "bad_framing"),  # and a length
        (reply(200, b"", ("Content-Encoding", "gzip")), "incomplete_reply"),  # not one gzip member
        (reply(200, b"a\r\nhello", ("Transfer-Encoding", "chunked"), length=False), "incomplete_reply"),  # mid-chunk
        (reply(200, b"5\r\nhelloXX0\r\n\r\n", ("Transfer-Encoding", "chunked"), length=False), "bad_framing"),
        (reply(200, b"0x5\r\nhello\r\n0\r\n\r\n", ("Transfer-Encoding", "chunked"), length=False), "bad_framing"),
        (reply(200, b"+5\r\nhello\r\n0\r\n\r\n", ("Transfer-Encoding", "chunked"), length=False), "bad_framing"),
        (
            reply(200, b"5_0\r\n" + b"x" * 80 + b"\r\n0\r\n\r\n", ("Transfer-Encoding", "chunked"), length=False),
            "bad_framing",
        ),
        (b"HTTP/1.1 200 X\r\nBroken line\r\nContent-Length: 100\r\n\r\nshort", "bad_framing"),  # hides the length
        (b"HTTP/1.1 200 X\r\nX: 1\r\n\r\r\nContent-Length: 100\r\n\r\nshort", "bad_framing"),  # a lone CR does too
        (b"HTTP/1.1 200 X\r\nX: 1\r\n folded\r\nContent-Length: 2\r\n\r\nok", "bad_framing"),  # obs-fold
        (b"HTTP/1.0 200 X\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nok\r\n0\r\n\r\n", "bad_framing"),  # 1.0 has no TE
        (b"HTTP/1.2 200 X\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nok\r\n0\r\n\r\n", "bad_framing"),  # nor 1.2
        (b"HTTP/1.0 204 X\r\nTransfer-Encoding: chunked\r\n\r\n", "bad_framing"),  # even without a body
        (b"HTTP/1.0 103 X\r\ntransfer-encoding: chunked\r\n\r\n" + reply(200, b"ok"), "bad_framing"),  # interim
        (b"HTTP/1.1 204 X\r\nTransfer-Encoding: chunked\r\nContent-Length: 0\r\n\r\n", "bad_framing"),  # both
        (b"HTTP/1.1 204 X\r\nContent-Length: 1\r\nContent-Length: 2\r\n\r\n", "bad_framing"),  # two lengths
        (b"HTTP/1.1 103 X\r\nTransfer-Encoding: gzip\r\n\r\n" + reply(200, b"ok"), "bad_framing"),  # not chunked
        (b"HTTP/1.1 103 X\r\nContent-Length: x\r\n\r\n" + reply(200, b"ok"), "bad_framing"),  # no number
        (b"HTTP/1.1 103 X\r\nLink: </s.css>\r\n", "incomplete_reply"),  # an interim block cut off
        (b"HTTP/1.1 0200 X\r\nContent-Length: 2\r\n\r\nok", "bad_framing"),  # int() would read 200
        (b"HTTP/1.1 +200 X\r\nContent-Length: 2\r\n\r\nok", "bad_framing"),
        (b"HTTP/1.1 0103 X\r\n\r\n" + reply(200, b"ok"), "bad_framing"),  # an interim status line too
        (
            b"HTTP/1.1 200 X\r\nTransfer-Encoding: chunked\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nok\r\n0\r\n\r\n",
            "bad_framing",
        ),  # chunked twice, in two fields
        (b"HTTP/1.1 20 X\r\nContent-Length: 2\r\n\r\nok", "bad_framing"),  # http.client's BadStatusLine
        (b"HTTP/1.1 abc X\r\nContent-Length: 2\r\n\r\nok", "bad_framing"),
        (b"ICY 200 OK\r\nContent-Length: 2\r\n\r\nok", "bad_framing"),  # no HTTP version
        (b"HTTP/1.1 10 X\r\n\r\n" + reply(200, b"ok"), "bad_framing"),  # an interim one
        (b"HTTP/1.1 200 X", "incomplete_reply"),  # a status line cut off
        (b"HTTP/1.1 2", "incomplete_reply"),  # cut off inside the code
        (b"", "connection_failed"),  # no reply at all
        (b"HTTP/1.1 099 X\r\nContent-Length: 2\r\n\r\nok", "bad_framing"),  # three digits, under 100
        (b"HTTP/2.0 200 X\r\nContent-Length: 2\r\n\r\nok", "bad_framing"),  # no HTTP/1.x version
        (b"HTTP/1.1 200 " + b"x" * 70000 + b"\r\nContent-Length: 2\r\n\r\nok", "bad_framing"),  # past 64 KiB
        (b"x" * 70000, "bad_framing"),  # past 64 KiB, and no line end before the connection closes
        (
            b"HTTP/1.1 200 " + b"x" * (65537 - 15) + b"\r\n" + b"Content-Length: 2\r\n\r\nok",
            "bad_framing",
        ),  # 65537 bytes
        (
            b"HTTP/1.1 103 X\r\nContent-Length: 0\r\nTransfer-Encoding: chunked\r\n\r\n" + reply(200, b"ok"),
            "bad_framing",
        ),
        (reply(200, b"5 \r\nhello\r\n0\r\n\r\n", CHUNKED, length=False), "bad_framing"),  # whitespace, no extension
        (reply(200, b"5;\r\nhello\r\n0\r\n\r\n", ("Transfer-Encoding", "chunked"), length=False), "bad_framing"),
        (reply(200, b'5;a="open\r\nhello\r\n0\r\n\r\n', ("Transfer-Encoding", "chunked"), length=False), "bad_framing"),
        (
            reply(200, b"2\r\nok\r\n0\r\nBroken trailer\r\n\r\n", ("Transfer-Encoding", "chunked"), length=False),
            "bad_framing",
        ),
        (
            reply(
                200, b"2\r\nok\r\n0\r\n" + b"X: 1\r\n" * 101 + b"\r\n", ("Transfer-Encoding", "chunked"), length=False
            ),
            "bad_framing",
        ),
        (reply(200, b"2\r\nok\r\n0\r\nX: 1\r\n", ("Transfer-Encoding", "chunked"), length=False), "incomplete_reply"),
        (reply(200, b"", ("Content-Length", "9" * 5000), length=False), "too_large"),  # past int()'s 4300 digits
    ],
)
def test_a_reply_that_cannot_be_taken_whole_fails(
    route: bytes, reason: str, offline_config: AppConfig, sites: Callable[..., Site]
) -> None:
    site = sites()
    site.routes["/"] = route
    with pytest.raises(Failed, match=rf"^{reason}$"):
        fetch.fetch(allow(offline_config, site), site.url())


def test_a_body_of_exactly_the_cap_is_taken(offline_config: AppConfig, sites: Callable[..., Site]) -> None:
    site = sites()
    site.routes["/plain"] = reply(200, b"x" * (10 * MiB), length=False)
    site.routes["/gzip"] = reply(200, gzip.compress(b"\0" * (10 * MiB)), ("Content-Encoding", "gzip"))
    site.routes["/chunked"] = reply(
        200, b"%x\r\n%s\r\n0\r\n\r\n" % (10 * MiB, b"y" * (10 * MiB)), ("Transfer-Encoding", "chunked"), length=False
    )
    config = allow(offline_config, site)
    assert [len(fetch.fetch(config, site.url(path)).body) for path in ("/plain", "/gzip", "/chunked")] == [10 * MiB] * 3


def test_agreeing_lengths_and_an_empty_gzip_member_are_taken(
    offline_config: AppConfig, sites: Callable[..., Site]
) -> None:
    site = sites()
    site.routes["/twice"] = reply(200, b"ok", ("Content-Length", "2"), ("Content-Length", "2"), length=False)
    site.routes["/list"] = reply(200, b"ok", ("Content-Length", "2, 2"), length=False)
    site.routes["/empty"] = reply(200, gzip.compress(b""), ("Content-Encoding", "x-gzip"))
    site.routes["/none"] = reply(204, b"", ("Content-Length", "7"), length=False)
    site.routes["/zeros"] = reply(
        200, b"ok", ("Content-Length", "0" * 5000 + "2"), ("Content-Length", "02"), length=False
    )
    site.routes["/quoted"] = reply(
        200, b'5 ; a = "x \\" y" ; b\r\nhello\r\n0\r\nX-Sum: 1\r\n\r\n', ("Transfer-Encoding", "chunked"), length=False
    )
    site.routes["/zeros-chunk"] = reply(
        200, b"0" * 16 + b"1\r\nx\r\n0\r\n\r\n", ("Transfer-Encoding", "chunked"), length=False
    )
    parts = b"--b\r\nContent-Type: text/html\r\n\r\n<p>1</p>\r\n--b--\r\n"
    site.routes["/multipart"] = reply(200, parts, ("Content-Type", 'multipart/related; boundary="b"'))
    site.routes["/message"] = reply(200, b"Subject: s\r\n\r\nbody", ("Content-Type", "message/rfc822"))
    site.routes["/http10"] = b"HTTP/1.0 200 X\r\nContent-Length: 2\r\n\r\nok"
    site.routes["/ext"] = reply(
        200, b"5;name=value\r\nhello\r\n0\r\n\r\n", ("Transfer-Encoding", "chunked"), length=False
    )
    config = allow(offline_config, site)

    def taken(path: str) -> bytes | str:
        try:
            return fetch.fetch(config, site.url(path)).body
        except Failed as failure:
            return failure.reason

    assert {path: taken(path) for path in site.routes} == {
        "/twice": b"ok", "/list": b"ok", "/empty": b"", "/none": b"", "/zeros": b"ok", "/quoted": b"hello",
        "/zeros-chunk": b"x", "/multipart": parts, "/message": b"Subject: s\r\n\r\nbody", "/http10": b"ok",
        "/ext": b"hello",
    }  # fmt: skip


@pytest.mark.parametrize(
    "route",
    [
        reply(200, b"x" * (10 * MiB + 1), length=False),
        reply(200, gzip.compress(b"\0" * (10 * MiB + 1)), ("Content-Encoding", "gzip"), length=False),  # ~10 KiB
    ],
)
def test_a_body_past_the_cap_ends_the_fetch_at_once_while_the_peer_holds_on(
    route: bytes, offline_config: AppConfig, sites: Callable[..., Site]
) -> None:
    held = threading.Event()

    def past_the_cap(out: io.BufferedIOBase) -> None:
        out.write(route)
        out.flush()
        held.wait(30)  # the connection stays open; only the fetcher can end the exchange

    site = sites()
    site.routes["/"] = past_the_cap
    try:
        with pytest.raises(Failed, match=r"^too_large$"):
            fetch.fetch(allow(offline_config, site), site.url(), timeout=20)
    finally:
        held.set()


def test_one_deadline_covers_every_hop(offline_config: AppConfig, sites: Callable[..., Site]) -> None:
    """Each hop takes well under the budget; together they take more, and the fetch ends at the one deadline."""

    def slow(route: bytes) -> Route:
        def answer(out: io.BufferedIOBase) -> None:
            time.sleep(0.8)
            out.write(route)

        return answer

    site = sites()
    for hop in (1, 2, 3):
        site.routes[f"/{hop}"] = slow(reply(302, b"", ("Location", f"/{hop + 1}")))
    site.routes["/4"] = slow(reply(200, b"late"))
    with pytest.raises(Failed, match=r"^timed_out$"):
        fetch.fetch(allow(offline_config, site), site.url("/1"), timeout=2.0)
    assert "/4" not in [path for _, path, _ in site.requests]
    assert fetch.fetch(allow(offline_config, site), site.url("/1"), timeout=10).body == b"late"  # control


def test_interim_replies_are_skipped_and_the_status_kept(offline_config: AppConfig, sites: Callable[..., Site]) -> None:
    site = sites()
    site.routes["/"] = b"HTTP/1.1 103 Early Hints\r\nLink: </s.css>\r\n\r\n" + reply(203, b"ok")
    page = fetch.fetch(allow(offline_config, site), site.url())
    assert (page.status, page.body, page.media_type, page.charset) == (203, b"ok", "", None)
    site.routes["/"] = reply(503, b"busy")
    with pytest.raises(Failed) as failed:
        fetch.fetch(allow(offline_config, site), site.url())
    assert (failed.value.reason, failed.value.status) == ("http_status", 503)


def test_interim_replies_are_checked_and_dropped_one_by_one(
    offline_config: AppConfig, sites: Callable[..., Site], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Interim replies may come one after another until the deadline: only the block being read is kept."""
    block = b"HTTP/1.1 103 Early Hints\r\n" + b"Link: </s.css>; rel=preload\r\n" * 50 + b"\r\n"
    site = sites()
    site.routes["/"] = block * 200 + reply(200, b"ok")
    site.routes["/bad"] = b"HTTP/1.1 103 Early Hints\r\nBroken line\r\n\r\n" + reply(200, b"ok")
    held: list[int] = []
    readline = fetch._Recorded.readline

    def recorded(self: fetch._Recorded, *args: Any) -> bytes:
        line = readline(self, *args)
        held.append(len(self.lines))
        return line

    monkeypatch.setattr(fetch._Recorded, "readline", recorded)
    config = allow(offline_config, site)
    assert fetch.fetch(config, site.url()).body == b"ok"
    assert len(held) > 200 * 52 and max(held) <= 52  # every line of 200 blocks read, never more than one block kept
    with pytest.raises(Failed, match=r"^bad_framing$"):
        fetch.fetch(config, site.url("/bad"))


def test_an_empty_location_is_the_current_address(offline_config: AppConfig, sites: Callable[..., Site]) -> None:
    """RFC 3986 section 5.2.2: an empty reference resolves to the base, its query kept and its fragment carried."""
    site = sites()
    served: list[int] = []

    def once_moved(out: io.BufferedIOBase) -> None:
        served.append(1)
        out.write(reply(302, b"", ("Location", "")) if len(served) == 1 else reply(200, b"here"))

    site.routes["/p?q=1"] = once_moved
    site.routes["/loop"] = reply(302, b"", ("Location", ""))
    config = allow(offline_config, site)
    page = fetch.fetch(config, site.url("/p?q=1#part"))
    assert (page.body, page.url) == (b"here", site.url("/p?q=1#part"))
    assert [path for _, path, _ in site.requests] == ["/p?q=1", "/p?q=1"]
    with pytest.raises(Failed, match=r"^too_many_redirects$"):
        fetch.fetch(config, site.url("/loop"))
    site.routes["/two"] = reply(302, b"", ("Location", ""), ("Location", "/p?q=1"))
    with pytest.raises(Failed, match=r"^bad_redirect$"):  # missing or more than one is still no redirect
        fetch.fetch(config, site.url("/two"))


def test_dot_segments_are_removed_in_linear_time() -> None:
    """A relative Location merges into the current path (each up to 64 KiB): removing dot segments must not copy the
    rest of the path at each step. Timed at a quarter and at full size on the same machine, as below."""

    def cost(n: int) -> float:
        paths = ["/" + "./" * n, "/" + "a/" * n, "/a" + "/../a" * (n // 3)]
        best = float("inf")
        for _ in range(3):
            started = time.perf_counter()
            for path in paths:
                for _ in range(3):
                    links.without_dots(path)
            best = min(best, time.perf_counter() - started)
        return best

    assert links.without_dots("/" + "a/./b/../" * 3 + "c") == "/a/a/a/c"  # the cursor keeps the result
    assert cost(32000) < 8 * cost(8000)


def test_a_chunk_size_line_is_matched_in_linear_time() -> None:
    """The deadline shuts the socket down but cannot stop a match in progress, so a size line of up to 64 KiB must
    not take seconds. Timed at a quarter and at full size on the same machine: linear is about 4x, quadratic 16x."""

    def cost(n: int) -> float:
        lines = [
            b"0" * n + b"x\r\n",  # leading zeros, then no valid end
            b"5;a" + b" " * n + b"x\r\n",
            b"5" + b";a" * (n // 2) + b" \r\n",  # whitespace before CRLF is not RFC 9112's
            b'5;a="' + b"\\\\" * (n // 2) + b"\r\n",  # an unclosed quoted string
        ]
        best = float("inf")
        for _ in range(3):
            started = time.perf_counter()
            for line in lines:
                for _ in range(5):
                    assert fetch.CHUNK_SIZE.fullmatch(line) is None
            best = min(best, time.perf_counter() - started)
        return best

    assert cost(4000) < 8 * cost(1000)


def test_one_deadline_covers_a_reply_that_trickles(offline_config: AppConfig, sites: Callable[..., Site]) -> None:
    def trickle(out: io.BufferedIOBase) -> None:
        out.write(reply(200, b"", ("Content-Length", "100"), length=False))
        for _ in range(100):  # one byte every 0.3 s: each read is quick, the whole reply takes 30 s
            out.flush()
            time.sleep(0.3)
            out.write(b" ")

    site = sites()
    site.routes["/"] = trickle
    started = time.monotonic()
    with pytest.raises(Failed, match=r"^timed_out$"):
        fetch.fetch(allow(offline_config, site), site.url(), timeout=1.0)
    assert time.monotonic() - started < 15  # ended at its deadline, long before the reply would have


def test_over_tls_a_body_without_length_is_whole_only_if_it_ends_with_close_notify(
    offline_config: AppConfig,
    sites: Callable[..., Site],
    dns: dict[str, list[list[str]]],
    certificate: tuple[Path, Path],
) -> None:
    """A body framed only by the end of the connection: a TCP close without TLS's close_notify may be a cut."""
    site = sites(tls=certificate)
    site.routes["/"] = reply(200, b"whole?", length=False)
    config = allow(offline_config, site)
    dns["pages.test"] = [["127.0.0.1"]]
    url = site.url(host="pages.test", scheme="https")
    with pytest.raises(Failed, match=r"^incomplete_reply$"):
        fetch.fetch(config, url, trust=certificate[0])
    site.close_notify = True  # control: the same body, ended properly
    assert fetch.fetch(config, url, trust=certificate[0]).body == b"whole?"


def test_tls_checks_the_certificate_against_the_name(
    offline_config: AppConfig,
    sites: Callable[..., Site],
    dns: dict[str, list[list[str]]],
    certificate: tuple[Path, Path],
) -> None:
    site = sites(tls=certificate)
    site.routes["/"] = reply(200, b"secure")
    config = allow(offline_config, site)
    dns["pages.test"] = dns["other.test"] = [["127.0.0.1"]]
    assert fetch.fetch(config, site.url(host="pages.test", scheme="https"), trust=certificate[0]).body == b"secure"
    with pytest.raises(Failed, match="certificate_invalid"):  # another name for the same site
        fetch.fetch(config, site.url(host="other.test", scheme="https"), trust=certificate[0])
    with pytest.raises(Failed, match="certificate_invalid"):  # a certificate the system does not trust
        fetch.fetch(config, site.url(host="pages.test", scheme="https"))
    assert len(site.requests) == 1
