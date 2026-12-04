"""The last hop of a model call (ADR-028 point 6, acceptance in point 7): host models only at their configured address
and inside host_networks, remote entries only at public addresses, one lookup per call, no redirects followed.

Every refusal is shown against a local recording endpoint that would have received the request, and each such
endpoint also gets a positive control, so "zero requests" cannot come from an endpoint nobody could reach.
"""

import http.client
import ipaddress
import shutil
import socket
import socketserver
import ssl
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler
from ipaddress import IPv4Network, IPv6Network
from pathlib import Path
from typing import Any

import pytest

from app.ai import outbound
from app.ai.outbound import Refused, Reply, Target, Unavailable
from app.config import AppConfig, HostModel, RecordingEndpoint

OPENSSL = shutil.which("openssl") or ""
PAYLOAD = {"model": "m", "messages": [{"role": "user", "content": "synthetic public text"}]}
LOOPBACK = IPv4Network("127.0.0.1/32")
OTHER_LOOPBACK = "127.0.0.2"  # loopback, yet outside a host_networks of 127.0.0.1/32


class Recorder:
    """A local HTTP(S) endpoint that records the requests it receives and answers with a fixed status and body; its
    Content-Length is the body's, unless `announce` says otherwise."""

    def __init__(
        self,
        address: str,
        port: int = 0,
        *,
        status: int = 200,
        location: str = "",
        trickle: bool = False,
        announce: int | None = None,
        body: bytes = b"{}",
        chunks: int = 0,
        chunk: int = 1,
    ) -> None:
        self.requests: list[tuple[str, bytes]] = []
        self.seen_headers: list[list[tuple[str, str]]] = []  # each request's headers, as received, repeats kept
        recorder = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1" if chunks else "HTTP/1.0"

            def do_POST(self) -> None:
                recorder.seen_headers.append(list(self.headers.items()))
                recorder.requests.append((self.path, self.rfile.read(int(self.headers["Content-Length"]))))
                if chunks:  # a chunked reply of `chunks` one-byte chunks
                    self.send_response(status)
                    self.send_header("Transfer-Encoding", "chunked")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    piece = f"{chunk:x}\r\n".encode() + b"x" * chunk + b"\r\n"
                    self.wfile.write(piece * chunks + b"0\r\n\r\n")
                    return
                self.send_response(status)
                if location:
                    self.send_header("Location", location)
                length = len(body) if announce is None else announce
                self.send_header("Content-Length", "1000" if trickle else str(length))
                self.end_headers()
                if not trickle:
                    self.wfile.write(body)
                    return
                for _ in range(30):  # one byte every 0.2 s: each read is quick, the whole reply is not
                    time.sleep(0.2)
                    self.wfile.write(b" ")
                    self.wfile.flush()

            def log_message(self, *_: Any) -> None:
                pass

        socketserver.ThreadingTCPServer.allow_reuse_address = True
        self.server = socketserver.ThreadingTCPServer((address, port), Handler)
        self.server.daemon_threads = True
        self.port: int = self.server.server_address[1]

    def tls(self, cert: Path, key: Path) -> "Recorder":
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        return self

    def start(self) -> "Recorder":
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def recorders() -> Iterator[Callable[..., Recorder]]:
    made: list[Recorder] = []

    def make(
        address: str = "127.0.0.1", port: int = 0, *, tls: tuple[Path, Path] | None = None, **reply: Any
    ) -> Recorder:
        recorder = Recorder(address, port, **reply)
        made.append((recorder.tls(*tls) if tls else recorder).start())
        return recorder

    yield make
    for recorder in made:
        recorder.close()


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


@pytest.fixture(scope="session")
def certificate(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """A throwaway self-signed certificate for models.test."""
    assert OPENSSL, "openssl is needed to make a test certificate"
    where = tmp_path_factory.mktemp("tls")
    cert, key = where / "cert.pem", where / "key.pem"
    subprocess.run(
        [OPENSSL, "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
         "-keyout", str(key), "-out", str(cert), "-days", "1", "-subj", "/CN=models.test",
         "-addext", "subjectAltName=DNS:models.test"],
        check=True, capture_output=True,
    )  # fmt: skip
    return cert, key


def own_private_address() -> str:
    """This machine's address on its private network: listening there is a private endpoint the test controls."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))  # picks the outgoing interface; UDP connect sends nothing
        address: str = probe.getsockname()[0]
    ip = ipaddress.ip_address(address)
    assert ip.is_private and not ip.is_loopback, address
    return address


def config(offline_config: AppConfig, **changes: Any) -> AppConfig:
    return offline_config.model_copy(update={"host_networks": (LOOPBACK,)} | changes)


def allow(*endpoints: Recorder, ip: str = "127.0.0.1") -> tuple[RecordingEndpoint, ...]:
    """egress_test_allow listing exactly these recording endpoints."""
    return tuple(RecordingEndpoint(ip=ip, port=endpoint.port) for endpoint in endpoints)  # type: ignore[arg-type]


def host_model(base_url: str, model_name: str = "g") -> HostModel:
    return HostModel(base_url=base_url, provider_type="ollama", role="generation", model_name=model_name)


def target(base_url: str, location: str = "host", model_name: str = "g") -> Target:
    return Target(location, base_url, "ollama", "generation", model_name)


def post(cfg: AppConfig, to: Target, **kwargs: Any) -> Reply:
    return outbound.post_json(cfg, to, "/chat/completions", PAYLOAD, timeout=5, **kwargs)


def test_a_host_model_receives_the_request_at_its_configured_address(
    offline_config: AppConfig, recorders: Callable[..., Recorder]
) -> None:
    local = recorders()
    url = f"http://127.0.0.1:{local.port}/v1"
    reply = post(config(offline_config, host_models=(host_model(url),)), target(url))
    assert reply.status == 200
    assert [path for path, _ in local.requests] == ["/v1/chat/completions"]
    assert b"synthetic public text" in local.requests[0][1]


@pytest.mark.parametrize("model_name", ["g", "other"])
def test_a_host_entry_the_instance_does_not_run_gets_nothing(
    model_name: str, offline_config: AppConfig, recorders: Callable[..., Recorder]
) -> None:
    local = recorders()
    url = f"http://127.0.0.1:{local.port}/v1"
    configured = host_model(f"http://127.0.0.1:{local.port + 1}/v1") if model_name == "g" else host_model(url)
    with pytest.raises(Refused, match="host_model_not_configured"):
        post(config(offline_config, host_models=(configured,)), target(url, model_name=model_name))
    assert local.requests == []


def test_a_redirect_from_a_host_model_is_not_followed(
    offline_config: AppConfig, recorders: Callable[..., Recorder]
) -> None:
    second = recorders()
    first = recorders(status=307, location=f"http://127.0.0.1:{second.port}/v1/chat/completions")
    url = f"http://127.0.0.1:{first.port}/v1"
    assert post(config(offline_config, host_models=(host_model(url),)), target(url)).status == 307
    assert (len(first.requests), len(second.requests)) == (1, 0)


def test_a_host_name_reaches_only_addresses_inside_host_networks(
    offline_config: AppConfig, recorders: Callable[..., Recorder], dns: dict[str, list[list[str]]]
) -> None:
    local = recorders()
    outside = recorders(OTHER_LOOPBACK, local.port)
    url = f"http://models.internal:{local.port}/v1"
    cfg = config(offline_config, host_models=(host_model(url),))
    dns["models.internal"] = [["127.0.0.1"]]
    post(cfg, target(url))
    dns["models.internal"] = [[OTHER_LOOPBACK]]
    with pytest.raises(Refused, match="address_not_allowed"):
        post(cfg, target(url))
    dns["models.internal"] = [["127.0.0.1", OTHER_LOOPBACK]]  # one address outside is enough to refuse
    with pytest.raises(Refused, match="address_not_allowed"):
        post(cfg, target(url))
    assert (len(local.requests), len(outside.requests)) == (1, 0)
    # Control: the outside endpoint does receive once its address is inside host_networks.
    dns["models.internal"] = [[OTHER_LOOPBACK]]
    post(cfg.model_copy(update={"host_networks": (IPv4Network(f"{OTHER_LOOPBACK}/32"),)}), target(url))
    assert len(outside.requests) == 1


def test_the_connection_goes_to_the_address_that_was_checked(
    offline_config: AppConfig, recorders: Callable[..., Recorder], dns: dict[str, list[list[str]]]
) -> None:
    local = recorders()
    outside = recorders(OTHER_LOOPBACK, local.port)
    url = f"http://models.internal:{local.port}/v1"
    dns["models.internal"] = [["127.0.0.1"], [OTHER_LOOPBACK]]  # rebinds after the first lookup
    post(config(offline_config, host_models=(host_model(url),)), target(url))
    assert (len(local.requests), len(outside.requests)) == (1, 0)


def test_a_remote_entry_at_a_private_or_loopback_address_gets_nothing(
    offline_config: AppConfig, recorders: Callable[..., Recorder], dns: dict[str, list[list[str]]]
) -> None:
    private = own_private_address()
    endpoint = recorders("0.0.0.0")  # noqa: S104 - reachable at loopback and at the private address
    dns["llm.example.test"] = [[private]]
    for url in (f"http://llm.example.test:{endpoint.port}/v1", f"http://127.0.0.1:{endpoint.port}/v1"):
        with pytest.raises(Refused, match="address_not_allowed"):
            post(config(offline_config), target(url, "remote"))
    assert endpoint.requests == []
    # Control: listed in egress_test_allow, the same endpoint receives the request.
    allowed = config(offline_config, egress_test_allow=allow(endpoint, ip=private))
    post(allowed, target(f"http://llm.example.test:{endpoint.port}/v1", "remote"))
    assert len(endpoint.requests) == 1


def test_tls_checks_the_certificate_against_the_name_while_connecting_to_the_checked_address(
    offline_config: AppConfig,
    recorders: Callable[..., Recorder],
    dns: dict[str, list[list[str]]],
    certificate: tuple[Path, Path],
) -> None:
    cert, _ = certificate
    endpoint = recorders(tls=certificate)
    outside = recorders(OTHER_LOOPBACK, endpoint.port, tls=certificate)  # same name and certificate, not allowed
    cfg = config(offline_config, egress_test_allow=allow(endpoint))
    trusting = ssl.create_default_context(cafile=str(cert))
    dns["models.test"] = [["127.0.0.1"], [OTHER_LOOPBACK]]  # rebinds after the first lookup
    assert post(cfg, target(f"https://models.test:{endpoint.port}/v1", "remote"), tls=trusting).status == 200
    dns["elsewhere.test"] = [["127.0.0.1"]]  # same address, a name the certificate does not cover
    with pytest.raises(Unavailable):
        post(cfg, target(f"https://elsewhere.test:{endpoint.port}/v1", "remote"), tls=trusting)
    assert (len(endpoint.requests), len(outside.requests)) == (1, 0)


@pytest.mark.parametrize(
    ("base_url", "path"),
    [
        ("http://user@127.0.0.1:{port}/v1", "/chat/completions"),
        ("http://127.0.0.1:{port}/v1?key=x", "/chat/completions"),
        ("http://user:pw@127.0.0.1:{port}/v1", "/chat/completions"),
        ("http://[fe80::1%25eth0]:{port}/v1", "/chat/completions"),  # an IPv6 zone (R3-02)
        ("http://[::1%251]:{port}/v1", "/chat/completions"),
        ("ftp://127.0.0.1:{port}/v1", "/chat/completions"),
        ("http://127.0.0.1:{port}/v1", "chat/completions"),
        ("http://127.0.0.1:0/v1", "/chat/completions"),
    ],
)
def test_addresses_that_are_not_plain_urls_are_refused(
    base_url: str, path: str, offline_config: AppConfig, recorders: Callable[..., Recorder]
) -> None:
    endpoint = recorders()
    cfg = config(offline_config, egress_test_allow=allow(endpoint))
    with pytest.raises(Refused, match="bad_url"):
        outbound.post_json(cfg, target(base_url.format(port=endpoint.port), "remote"), path, PAYLOAD, timeout=5)
    assert endpoint.requests == []


def test_a_connector_entry_is_never_connected_to(offline_config: AppConfig, recorders: Callable[..., Recorder]) -> None:
    endpoint = recorders()
    url = f"http://127.0.0.1:{endpoint.port}/v1"
    cfg = config(offline_config, egress_test_allow=allow(endpoint))
    with pytest.raises(Refused, match="not_a_direct_target"):
        post(cfg, target(url, "connector"))
    assert endpoint.requests == []
    post(cfg, target(url, "remote"))  # control: the same address, as a remote entry, is reachable
    assert len(endpoint.requests) == 1


def test_the_next_checked_address_is_tried_when_one_does_not_accept(
    offline_config: AppConfig, recorders: Callable[..., Recorder], dns: dict[str, list[list[str]]]
) -> None:
    local = recorders()
    url = f"http://models.internal:{local.port}/v1"
    dns["models.internal"] = [[OTHER_LOOPBACK, "127.0.0.1"]]  # nothing listens on the first
    cfg = config(offline_config, host_models=(host_model(url),), host_networks=(IPv4Network("127.0.0.0/8"),))
    assert post(cfg, target(url)).status == 200
    assert len(local.requests) == 1


def test_a_reply_shorter_than_announced_is_not_a_reply(
    offline_config: AppConfig, recorders: Callable[..., Recorder]
) -> None:
    short = recorders(announce=10)  # sends two of the ten bytes, then closes
    url = f"http://127.0.0.1:{short.port}/v1"
    with pytest.raises(Unavailable, match="incomplete_reply"):
        post(config(offline_config, host_models=(host_model(url),)), target(url))


def test_the_timeout_bounds_the_whole_exchange(offline_config: AppConfig, recorders: Callable[..., Recorder]) -> None:
    slow = recorders(trickle=True)
    url = f"http://127.0.0.1:{slow.port}/v1"
    started = time.monotonic()
    with pytest.raises(Unavailable, match="timed_out"):
        outbound.post_json(
            config(offline_config, host_models=(host_model(url),)), target(url), "/x", PAYLOAD, timeout=1
        )
    assert time.monotonic() - started < 3
    assert len(slow.requests) == 1


@pytest.mark.parametrize(
    ("address", "public"),
    [
        *[
            (a, False)
            for a in (
                "10.0.0.1", "172.16.0.1", "192.168.1.1", "127.0.0.1", "0.0.0.0", "100.100.100.200",  # noqa: S104
                "169.254.169.254", "224.0.1.1", "198.18.0.1", "192.0.2.1", "::", "::1", "fe80::1",
                "fd00:ec2::254", "ff02::1", "2001:db8::1", "::ffff:10.0.0.1", "::ffff:127.0.0.1",
                "::a00:1", "2002:a00:1::", "64:ff9b::a00:1", "64:ff9b::a9fe:a9fe", "fec0::1", "4000::1",
                "5f00::1", "::ffff:8.8.8.8", "64:ff9b::808:808", "2002:808:808::", "240.0.0.1",
            )
        ],
        *[(a, True) for a in ("8.8.8.8", "1.1.1.1", "2606:4700::1111", "2620:4f:8000::1")],
    ],
)  # fmt: skip
def test_which_addresses_count_as_public(address: str, public: bool) -> None:
    assert outbound.is_public(ipaddress.ip_address(address)) is public


def test_a_listed_recording_endpoint_lets_through_only_its_own_port(
    offline_config: AppConfig, recorders: Callable[..., Recorder]
) -> None:
    """R2-01: the test exception is the endpoint's address and port, not every service on that address."""
    listed, other = recorders(), recorders()
    cfg = config(offline_config, egress_test_allow=allow(listed))
    with pytest.raises(Refused, match="address_not_allowed"):
        post(cfg, target(f"http://127.0.0.1:{other.port}/v1", "remote"))
    post(cfg, target(f"http://127.0.0.1:{listed.port}/v1", "remote"))
    assert (len(listed.requests), len(other.requests)) == (1, 0)


def test_time_spent_connecting_is_not_given_again_to_the_next_address(
    offline_config: AppConfig,
    recorders: Callable[..., Recorder],
    dns: dict[str, list[list[str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R2-02: one deadline from before the lookup; once a slow first address has used it up, the second address,
    reachable, receives nothing. Control: with time left, the second address gets the request."""
    local = recorders()
    url = f"http://models.internal:{local.port}/v1"
    dns["models.internal"] = [[OTHER_LOOPBACK, "127.0.0.1"]]
    cfg = config(offline_config, host_models=(host_model(url),), host_networks=(IPv4Network("127.0.0.0/8"),))
    stall: list[float | None] = [None]  # None: the whole time the socket is given

    class SlowFirst(socket.socket):
        def connect(self, address: Any) -> None:
            if address[0] == OTHER_LOOPBACK:
                time.sleep(stall[0] if stall[0] is not None else (self.gettimeout() or 0))
                raise TimeoutError("timed out")
            super().connect(address)

    monkeypatch.setattr(socket, "socket", SlowFirst)
    with pytest.raises(Unavailable, match="timed_out"):
        outbound.post_json(cfg, target(url), "/chat/completions", PAYLOAD, timeout=1)
    assert local.requests == []
    stall[0] = 0.2
    assert outbound.post_json(cfg, target(url), "/chat/completions", PAYLOAD, timeout=5).status == 200
    assert len(local.requests) == 1


LINK_LOCAL = [
    (socket.AF_INET6, ("fe80::1", 8080, 0, 0)),
    (socket.AF_INET6, ("fe80::1", 8080, 0, 2)),
    (socket.AF_INET, ("169.254.10.10", 8080)),
]


@pytest.mark.parametrize("location", ["host", "remote"])
@pytest.mark.parametrize(("family", "sockaddr"), LINK_LOCAL)
def test_link_local_answers_are_never_connected_to(
    family: int, sockaddr: tuple[Any, ...], location: str, offline_config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2-03, R3-01, R4-03: the same link-local address can exist on several interfaces, so none is connected to,
    one answer at a time, with or without a scope id, IPv4 or IPv6: not for a host entry whose host_networks covers
    it, not for a recording endpoint listed by that address and port."""
    answers = [(family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", sockaddr)]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: answers)
    tried: list[Any] = []

    class Recording(socket.socket):
        def connect(self, address: Any) -> None:
            tried.append(address)
            raise ConnectionRefusedError

    monkeypatch.setattr(socket, "socket", Recording)
    url = "http://models.internal:8080/v1"
    endpoint = RecordingEndpoint(ip=sockaddr[0], port=8080)
    cfg = config(
        offline_config,
        host_models=(host_model(url),),
        host_networks=(IPv6Network("fe80::/10"), IPv4Network("169.254.0.0/16")),
        egress_test_allow=(endpoint,),
    )
    with pytest.raises(Refused, match="address_not_allowed"):
        post(cfg, target(url, location))
    assert tried == []


def test_an_address_family_the_system_lacks_moves_on_to_the_next_candidate(
    offline_config: AppConfig, recorders: Callable[..., Recorder], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R3-03: a candidate whose socket cannot even be created (no IPv6 here, say) does not end the call."""
    local = recorders()
    answers = [
        (socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("::1", local.port, 0, 0)),
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", local.port)),
    ]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: answers)
    real = socket.socket

    class NoIPv6(real):  # type: ignore[misc,valid-type]
        def __init__(self, family: int = -1, *args: Any, **kwargs: Any) -> None:
            if family == socket.AF_INET6:
                raise OSError(97, "Address family not supported by protocol")
            super().__init__(family, *args, **kwargs)

    monkeypatch.setattr(socket, "socket", NoIPv6)
    url = f"http://models.internal:{local.port}/v1"
    networks = (IPv4Network("127.0.0.0/8"), IPv6Network("::1/128"))
    cfg = config(offline_config, host_models=(host_model(url),), host_networks=networks)
    assert post(cfg, target(url)).status == 200
    assert len(local.requests) == 1


def test_an_at_sign_in_the_path_is_an_ordinary_character(
    offline_config: AppConfig, recorders: Callable[..., Recorder]
) -> None:
    """R3-04: only user info in the authority is refused; @ in the path reaches the endpoint as written."""
    endpoint = recorders()
    cfg = config(offline_config, egress_test_allow=allow(endpoint))
    post(cfg, target(f"http://127.0.0.1:{endpoint.port}/@team/v1", "remote"))
    assert [path for path, _ in endpoint.requests] == ["/@team/v1/chat/completions"]


def test_a_path_with_non_ascii_characters_is_sent_percent_encoded(
    offline_config: AppConfig, recorders: Callable[..., Recorder]
) -> None:
    """R2-04: http.client writes the request line as ASCII; the path goes out as UTF-8 percent-encoding, and a path
    already encoded is left as it is."""
    endpoint = recorders()
    cfg = config(offline_config, egress_test_allow=allow(endpoint))
    for base in (f"http://127.0.0.1:{endpoint.port}/模型", f"http://127.0.0.1:{endpoint.port}/%E6%A8%A1%E5%9E%8B"):
        post(cfg, target(base, "remote"))
    assert [path for path, _ in endpoint.requests] == ["/%E6%A8%A1%E5%9E%8B/chat/completions"] * 2


@pytest.mark.parametrize(
    ("base_url", "path"),
    [
        ("http://127.0.0.1:{port}/v\n1", "/chat/completions"),
        ("http://127.0.\t0.1:{port}/v1", "/chat/completions"),
        ("http://127.0.0.1:{port}/v1", "/chat\r/completions"),
        ("http://127.0.0.1:{port}/v1\x7f", "/chat/completions"),
    ],
)
def test_control_characters_are_refused_before_anything_parses_the_address(
    base_url: str,
    path: str,
    offline_config: AppConfig,
    recorders: Callable[..., Recorder],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R4-01: urlsplit would drop tabs and line breaks and leave an address that passes; the raw text is checked."""
    endpoint = recorders()
    lookups: list[Any] = []

    def lookup(*args: Any, **kwargs: Any) -> list[Any]:
        lookups.append(args)
        return []

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    cfg = config(offline_config, egress_test_allow=allow(endpoint))
    with pytest.raises(Refused, match="bad_url"):
        outbound.post_json(cfg, target(base_url.format(port=endpoint.port), "remote"), path, PAYLOAD, timeout=5)
    assert (lookups, endpoint.requests) == ([], [])


def test_a_slow_lookup_ends_the_call_at_its_deadline_and_its_late_answer_is_dropped(
    offline_config: AppConfig, recorders: Callable[..., Recorder], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R4-02: the lookup is bounded by the same deadline; the answer that comes after it connects to nothing."""
    endpoint = recorders()
    answered = threading.Event()

    def slow(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        time.sleep(1.5)
        answered.set()
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", slow)
    cfg = config(offline_config, egress_test_allow=allow(endpoint))
    started = time.monotonic()
    with pytest.raises(Unavailable, match="timed_out"):
        outbound.post_json(cfg, target(f"http://slow.test:{endpoint.port}/v1", "remote"), "/x", PAYLOAD, timeout=0.3)
    assert time.monotonic() - started < 1.0
    assert answered.wait(5) and endpoint.requests == []


def test_a_literal_address_does_not_wait_for_lookups_that_fill_the_resolver_pool(
    offline_config: AppConfig, recorders: Callable[..., Recorder], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R5-01: slow lookups of other names hold every resolver thread; a call to a literal loopback address still gets
    through in time. Control: while they hold it, a call that needs a lookup times out."""
    endpoint = recorders()
    release = threading.Event()

    def stuck(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        release.wait(10)
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", stuck)
    cfg = config(offline_config, egress_test_allow=allow(endpoint))
    try:
        for i in range(outbound._RESOLVERS["remote"]._max_workers):
            with pytest.raises(Unavailable, match="timed_out"):
                outbound.post_json(cfg, target(f"http://slow{i}.test:1/v1", "remote"), "/x", PAYLOAD, timeout=0.05)
        with pytest.raises(Unavailable, match="timed_out"):  # control: the pool is full
            post_to = target(f"http://named.test:{endpoint.port}/v1", "remote")
            outbound.post_json(cfg, post_to, "/x", PAYLOAD, timeout=0.3)
        started = time.monotonic()
        literal = target(f"http://127.0.0.1:{endpoint.port}/v1", "remote")
        assert outbound.post_json(cfg, literal, "/x", PAYLOAD, timeout=1).status == 200
        assert time.monotonic() - started < 1 and len(endpoint.requests) == 1
    finally:
        release.set()


@pytest.mark.parametrize(
    "headers",
    [{"Authorization": "Bearer s3cret-value\n"}, {"Authorization": "Bearer s3cret-value\r"}, {"Bad Name": "s3cret"}],
)
def test_a_malformed_header_is_refused_without_repeating_its_value(
    headers: dict[str, str], offline_config: AppConfig, recorders: Callable[..., Recorder]
) -> None:
    """R5-02: http.client would raise with the whole header value in its message; the header is checked first and the
    refusal carries a fixed reason only. Control: a well-formed header goes through."""
    endpoint = recorders()
    cfg = config(offline_config, egress_test_allow=allow(endpoint))
    to = target(f"http://127.0.0.1:{endpoint.port}/v1", "remote")
    with pytest.raises(Refused, match="bad_header") as refused:
        outbound.post_json(cfg, to, "/x", PAYLOAD, headers=headers, timeout=5)
    assert "s3cret" not in str(refused.value) and "s3cret" not in repr(refused.value.args)
    assert endpoint.requests == []
    assert outbound.post_json(cfg, to, "/x", PAYLOAD, headers={"X-Request-Id": "ok"}, timeout=5).status == 200


def test_slow_names_of_remote_models_do_not_hold_up_a_host_model_name(
    offline_config: AppConfig, recorders: Callable[..., Recorder], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R6-01: only remote names are slow; they fill the remote resolver pool (control: a remote name that would
    answer at once now waits in the queue and times out), and a host model reached by name still answers in time."""
    local = recorders()
    release = threading.Event()

    def lookup(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        if str(host).startswith("stuck"):
            release.wait(10)
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    url = f"http://models.internal:{local.port}/v1"
    cfg = config(offline_config, host_models=(host_model(url),), egress_test_allow=allow(local))
    try:
        for i in range(outbound._RESOLVERS["remote"]._max_workers):
            with pytest.raises(Unavailable, match="timed_out"):
                outbound.post_json(cfg, target(f"http://stuck{i}.test:1/v1", "remote"), "/x", PAYLOAD, timeout=0.05)
        with pytest.raises(Unavailable, match="timed_out"):  # control: the remote pool is full
            fast = target(f"http://fast.test:{local.port}/v1", "remote")
            outbound.post_json(cfg, fast, "/x", PAYLOAD, timeout=0.3)
        assert local.requests == []
        started = time.monotonic()
        assert outbound.post_json(cfg, target(url), "/x", PAYLOAD, timeout=1).status == 200
        assert time.monotonic() - started < 1 and len(local.requests) == 1
    finally:
        release.set()


def test_a_reply_cut_off_as_too_large_leaves_no_open_socket_behind(
    offline_config: AppConfig, recorders: Callable[..., Recorder], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R6-02: the peer keeps sending; the reply is cut off at MAX_REPLY and the response that owned the socket is
    closed, even while the caller keeps the exception (whose traceback holds the call's locals)."""
    endpoint = recorders(trickle=True)
    monkeypatch.setattr(outbound, "MAX_REPLY", 1)
    cfg = config(offline_config, egress_test_allow=allow(endpoint))
    with pytest.raises(Unavailable, match="reply_too_large") as caught:
        post(cfg, target(f"http://127.0.0.1:{endpoint.port}/v1", "remote"))
    responses = []
    tb = caught.value.__traceback__
    while tb is not None:
        responses += [v for v in tb.tb_frame.f_locals.values() if isinstance(v, http.client.HTTPResponse)]
        tb = tb.tb_next
    assert responses and all(response.isclosed() for response in responses)


@pytest.mark.parametrize(
    ("family", "sockaddr"),
    [(socket.AF_INET, ("8.8.8.8", 443)), (socket.AF_INET6, ("2001:4860:4860::8888", 443, 0, 0))],
)
def test_a_public_address_reaches_the_connection_with_the_default_configuration(
    family: int, sockaddr: tuple[Any, ...], offline_config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R6-03: with egress_test_allow left empty, as in production, a remote name that resolves to a public address
    goes on to the connection, to exactly that address (nothing leaves this machine: the connection is refused)."""
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [(family, socket.SOCK_STREAM, 6, "", sockaddr)])
    tried: list[Any] = []

    class Recording(socket.socket):
        def connect(self, address: Any) -> None:
            tried.append(address)
            raise ConnectionRefusedError

    monkeypatch.setattr(socket, "socket", Recording)
    assert config(offline_config).egress_test_allow == ()
    with pytest.raises(Unavailable, match="connection_failed"):
        post(config(offline_config), target("https://llm.example.com/v1", "remote"))
    assert tried == [sockaddr]


def paused_clock(monkeypatch: pytest.MonkeyPatch, after: str) -> None:
    """outbound's monotonic clock jumps 100 s once `after` (a function of outbound) returns: the calling thread was
    suspended right there. The timer threads keep the real clock."""
    offset = [0.0]

    class Clock:
        @staticmethod
        def monotonic() -> float:
            return time.monotonic() + offset[0]

    real = getattr(outbound, after)

    def then_pause(*args: Any, **kwargs: Any) -> Any:
        result = real(*args, **kwargs)
        offset[0] = 100.0
        return result

    monkeypatch.setattr(outbound, "time", Clock)
    monkeypatch.setattr(outbound, after, then_pause)


def test_a_pause_between_connecting_and_writing_past_the_deadline_sends_nothing(
    offline_config: AppConfig, recorders: Callable[..., Recorder], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R7-01: the deadline is absolute; a thread suspended after connecting finds it passed and writes nothing. The
    timer is kept from cutting the socket, so the check right before writing is what is shown."""
    endpoint = recorders()
    cfg = config(offline_config, egress_test_allow=allow(endpoint))
    paused_clock(monkeypatch, "_connect")
    monkeypatch.setattr(outbound._Deadline, "_cut_off", lambda self: None)
    with pytest.raises(Unavailable, match="timed_out"):
        post(cfg, target(f"http://127.0.0.1:{endpoint.port}/v1", "remote"))
    assert endpoint.requests == []


def test_a_reply_read_after_the_deadline_is_not_taken(
    offline_config: AppConfig, recorders: Callable[..., Recorder], monkeypatch: pytest.MonkeyPatch
) -> None:
    """R7-01: the clock is checked again before a reply is accepted."""
    endpoint = recorders()
    cfg = config(offline_config, egress_test_allow=allow(endpoint))
    paused_clock(monkeypatch, "_read_capped")
    with pytest.raises(Unavailable, match="timed_out"):
        post(cfg, target(f"http://127.0.0.1:{endpoint.port}/v1", "remote"))
    assert len(endpoint.requests) == 1


@pytest.mark.parametrize(
    ("chunks", "chunk", "outcome"),
    [(1000, 1, "ok"), (1, 1000, "ok"), (1001, 1, "reply_too_large"), (1, 1001, "reply_too_large")],
)
def test_a_chunked_reply_is_read_in_bounded_pieces(
    chunks: int,
    chunk: int,
    outcome: str,
    offline_config: AppConfig,
    recorders: Callable[..., Recorder],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R7-02: a reply of many small chunks is read READ_CHUNK at a time, never in one call that gathers it all; up to
    MAX_REPLY it is returned whole, one byte more is refused."""
    endpoint = recorders(chunks=chunks, chunk=chunk)
    monkeypatch.setattr(outbound, "MAX_REPLY", 1000)
    monkeypatch.setattr(outbound, "READ_CHUNK", 64)
    sizes: list[Any] = []
    real_read = http.client.HTTPResponse.read

    def counted(self: http.client.HTTPResponse, amt: int | None = None) -> bytes:
        sizes.append(amt)
        return real_read(self, amt)

    monkeypatch.setattr(http.client.HTTPResponse, "read", counted)
    cfg = config(offline_config, egress_test_allow=allow(endpoint))
    to = target(f"http://127.0.0.1:{endpoint.port}/v1", "remote")
    if outcome == "ok":
        assert post(cfg, to).body == b"x" * 1000
    else:
        with pytest.raises(Unavailable, match=outcome):
            post(cfg, to)
    assert sizes and all(size is not None and size <= 64 for size in sizes)


@pytest.mark.parametrize(
    ("size", "reason"),
    [
        (b"-1", "connection_failed"),
        (b"-ffff", "connection_failed"),
        (b"3e9", "reply_too_large"),  # MAX_REPLY + 1
        (b"7fffffffffffffff", "reply_too_large"),
    ],
)
def test_a_bad_chunk_size_ends_the_call_at_once_without_reading_on(
    size: bytes, reason: str, offline_config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R8-01: http.client (CPython 3.12) takes a negative chunk size and then reads until the peer closes; the size is
    refused before the chunk is read. The peer sends a burst after a negative size, and only the header after a
    size above MAX_REPLY (R8-C02), then keeps the connection open: reading on would last until the deadline."""
    monkeypatch.setattr(outbound, "MAX_REPLY", 1000)
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    done = threading.Event()

    def serve() -> None:
        peer, _ = listener.accept()
        with peer:
            peer.recv(65536)
            burst = b"x" * 100_000 if size.startswith(b"-") else b""
            peer.sendall(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n" + size + b"\r\n" + burst)
            done.wait(10)

    threading.Thread(target=serve, daemon=True).start()
    endpoint = RecordingEndpoint(ip="127.0.0.1", port=port)  # type: ignore[arg-type]
    cfg = config(offline_config, egress_test_allow=(endpoint,))
    started = time.monotonic()
    try:
        with pytest.raises(Unavailable, match=reason):
            post(cfg, target(f"http://127.0.0.1:{port}/v1", "remote"))
        assert time.monotonic() - started < 2
    finally:
        done.set()
        listener.close()


def test_the_default_host_networks_are_loopback_only(
    offline_config: AppConfig,
    recorders: Callable[..., Recorder],
    dns: dict[str, list[list[str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R8-02: with host_networks left out, as a deployment may leave it, a host name reaches IPv4 and IPv6 loopback
    only; the same registered name resolving to this machine's private address is refused before connecting."""
    endpoint = recorders("0.0.0.0")  # noqa: S104 - reachable at loopback and at the private address
    url = f"http://models.internal:{endpoint.port}/v1"
    cfg = offline_config.model_copy(update={"host_models": (host_model(url),)})
    assert cfg.host_networks == (IPv4Network("127.0.0.0/8"), IPv6Network("::1/128"))
    dns["models.internal"] = [[own_private_address()], ["127.0.0.1"]]
    with pytest.raises(Refused, match="address_not_allowed"):
        post(cfg, target(url))
    assert endpoint.requests == []
    post(cfg, target(url))
    assert len(endpoint.requests) == 1
    six = [(socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("::1", endpoint.port, 0, 0))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: six)
    tried: list[Any] = []

    class Recording(socket.socket):
        def connect(self, address: Any) -> None:
            tried.append(address)
            raise ConnectionRefusedError

    monkeypatch.setattr(socket, "socket", Recording)
    with pytest.raises(Unavailable, match="connection_failed"):
        post(cfg, target(url))
    assert tried == [six[0][4]]
