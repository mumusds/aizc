"""The `techvault` command starts the API and the worker as real processes and stops them cleanly."""

import select
import signal
import socket
import subprocess
import sys
import time

import httpx2 as httpx
import pytest

from app.main import SCHEMA_VERSION

START_TIMEOUT = 15.0


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


def techvault(*args: str) -> subprocess.Popen[str]:
    return subprocess.Popen([sys.executable, "-m", "app.cli", *args], stderr=subprocess.PIPE, text=True)


def wait_for_http(proc: subprocess.Popen[str], url: str) -> httpx.Response:
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            pytest.fail(f"process exited with {proc.returncode} before answering")
        try:
            return httpx.get(url, timeout=1.0, trust_env=False)
        except httpx.TransportError:
            time.sleep(0.1)
    pytest.fail(f"no answer from {url} within {START_TIMEOUT}s")


def read_line(proc: subprocess.Popen[str]) -> str:
    assert proc.stderr is not None
    ready, _, _ = select.select([proc.stderr], [], [], START_TIMEOUT)
    assert ready, f"no output within {START_TIMEOUT}s"
    return proc.stderr.readline()


def test_serve_answers_liveness_and_shuts_down_gracefully() -> None:
    port = free_port()
    proc = techvault("serve", "--port", str(port))
    try:
        response = wait_for_http(proc, f"http://127.0.0.1:{port}/health/live")
    finally:
        proc.send_signal(signal.SIGTERM)
        _, err = proc.communicate(timeout=START_TIMEOUT)
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "schema_version": SCHEMA_VERSION}
    assert "server" not in response.headers
    assert "Application shutdown complete" in err
    # uvicorn finishes the graceful shutdown, then re-raises the signal so the exit status reports it.
    assert proc.returncode == -signal.SIGTERM


@pytest.mark.parametrize("stop_signal", [signal.SIGTERM, signal.SIGINT])
def test_worker_stops_cleanly_on_signal(stop_signal: signal.Signals) -> None:
    proc = techvault("worker")
    try:
        assert "worker started" in read_line(proc)
    finally:
        proc.send_signal(stop_signal)
        _, rest = proc.communicate(timeout=START_TIMEOUT)
    assert proc.returncode == 0
    assert f"worker received {stop_signal.name}" in rest
    assert "worker stopped" in rest
