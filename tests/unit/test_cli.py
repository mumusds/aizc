"""The `techvault` command starts the API and the worker as real processes and stops them cleanly."""

import fcntl
import json
import os
import select
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx2 as httpx
import pytest

from app.main import SCHEMA_VERSION
from app.worker import CONNECT_TIMEOUT

START_TIMEOUT = 15.0
CODE_PATHS = {"PYTHONPATH", "PYTHONHOME", "PYTHONSAFEPATH", "PYTHONNOUSERSITE", "PYTHONUSERBASE", "PYTHONPLATLIBDIR"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


def techvault(*args: str, config: Path | None = None) -> subprocess.Popen[str]:
    env = {k: v for k, v in os.environ.items() if k != "TECHVAULT_CONFIG_FILE"}
    if config is not None:
        env["TECHVAULT_CONFIG_FILE"] = str(config)
    return subprocess.Popen([sys.executable, "-m", "app.cli", *args], stderr=subprocess.PIPE, text=True, env=env)


def write_config(tmp_path: Path, **values: str) -> Path:
    path = tmp_path / "app_config.json"
    path.write_text(json.dumps(values), encoding="utf-8")
    return path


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


def test_serve_answers_liveness_and_shuts_down_gracefully(tmp_path: Path) -> None:
    port = free_port()
    # Liveness does not touch the database, so an unreachable one is fine here.
    config = write_config(
        tmp_path, database_url="postgresql://nobody:nothing@127.0.0.1:9/none", public_origin="https://localhost"
    )
    proc = techvault("serve", "--port", str(port), config=config)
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


def unreachable_database(tmp_path: Path) -> Path:
    """A worker waits out an unreachable database, so the stop tests need no PostgreSQL."""
    return write_config(
        tmp_path, database_url="postgresql://nobody:nothing@127.0.0.1:9/none", public_origin="https://localhost"
    )


@pytest.mark.parametrize("stop_signal", [signal.SIGTERM, signal.SIGINT])
def test_worker_stops_cleanly_on_signal(stop_signal: signal.Signals, tmp_path: Path) -> None:
    proc = techvault("worker", config=unreachable_database(tmp_path))
    try:
        # every handler cli.py wires: the probes (T029), the page read (ADR-058), the fetch (ADR-050), the save, the
        # suggested tags, the Markdown (ADR-066), the structure (ADR-062), the images (ADR-070)
        handlers = "ai_probe, extract, fetch, images, ingest, intent, markdown, structure"
        assert f"worker started; handlers: {handlers}" in read_line(proc)
    finally:
        proc.send_signal(stop_signal)
        _, rest = proc.communicate(timeout=START_TIMEOUT)
    assert proc.returncode == 0
    assert f"worker received {stop_signal.name}" in rest
    assert "worker stopped" in rest


# The worker command run in a process of its own, the worker loop and each job module's attempt replaced (each one,
# so that whichever is wired in is what answers): the handlers it would run with, the markdown one called once. The
# worker's engines are recorded as they are made (worker_engine: the database's address and the lease they are for),
# so the engine an attempt is given is known by identity; no address is printed.
WIRED = """
import json, sys, threading
from app import cli, extracting, fetching, jobs, markdowning, structuring, worker
from app.config import load_app_config

called, wired, made, real_engine = [], {}, [], worker.worker_engine


def worker_engine(database_url, lease):
    engine = real_engine(database_url, lease)
    made.append((database_url, lease, engine))
    return engine


def whose(engine):
    url = load_app_config().database_url
    ours = any(one is engine and given == url and lease == jobs.LEASE for given, lease, one in made)
    return "the worker's engine" if ours else f"another {type(engine).__name__}"


def attempt(module):
    def run(engine, *rest, **options):
        given = ["lost" if one is lost else repr(one) for one in rest]
        called.append([module.__name__, whose(engine), *given])
        return module.__name__

    return run


for module in (extracting, fetching, markdowning, structuring):
    module.run = attempt(module)
worker.worker_engine = worker_engine
worker.run = lambda handlers, database_url: wired.update(handlers) or 0
lost = threading.Event()
status = cli.main(["worker"])
handler = wired[markdowning.MARKDOWN]
came = handler.run("the job", lost)
print(json.dumps([status, came, called, handler.keeps_outcome]))
"""


def test_the_worker_hands_a_markdown_job_to_the_markdown_stage(tmp_path: Path) -> None:
    """R6-F04: ADR-066 points 1 and 2: the worker process (cli.py) runs a markdown job with markdowning's handler:
    its attempt (markdowning.run, given the worker's own engine, the job and its lease's event), not another stage's
    (the page read's would take the Markdown's payload for a page's), and the outcome kept as its own. R7-F02: the
    engine is the one worker.worker_engine made for the configured database and the job lease (its connect timeout,
    its transactions bounded by the lease), known by identity, not merely an Engine."""
    env = {k: v for k, v in os.environ.items() if k != "TECHVAULT_CONFIG_FILE"}
    env["TECHVAULT_CONFIG_FILE"] = str(unreachable_database(tmp_path))
    done = subprocess.run(
        [sys.executable, "-c", WIRED], capture_output=True, text=True, env=env, timeout=START_TIMEOUT, check=False
    )
    assert (done.returncode, json.loads(done.stdout.splitlines()[-1] if done.stdout else "null")) == (
        0,
        [0, "app.markdowning", [["app.markdowning", "the worker's engine", "'the job'", "lost"]], False],
    )


def test_a_stop_signal_that_arrives_inside_a_log_write_still_stops_the_worker(tmp_path: Path) -> None:
    """The worker's first log line is stuck in a full stderr pipe when SIGTERM arrives. A Python signal handler runs
    inside that write, and one that logs fails there with a reentrant write and never stops the worker (the timing
    behind a G2 failure under load); a signal taken with sigwait waits until the write is done."""
    read_end, write_end = os.pipe()
    size = fcntl.fcntl(write_end, fcntl.F_SETPIPE_SZ, 4096)  # the kernel may round up to its page size
    assert os.write(write_end, b"x" * size) == size  # full: the worker's first write blocks
    # Of the PYTHON* settings only those that choose which code runs: stderr stays buffered (unbuffered writes skip
    # the layer where the old handler failed), and nothing but the worker writes to it (import timing, warnings or
    # verbose output would block on the full pipe).
    env = {
        k: v
        for k, v in os.environ.items()
        if k != "TECHVAULT_CONFIG_FILE" and (not k.startswith("PYTHON") or k in CODE_PATHS)
    }
    env["TECHVAULT_CONFIG_FILE"] = str(unreachable_database(tmp_path))
    proc = subprocess.Popen([sys.executable, "-m", "app.cli", "worker"], stderr=write_end, env=env)
    os.close(write_end)
    out, deadline = b"", time.monotonic() + START_TIMEOUT
    try:
        wchan = Path(f"/proc/{proc.pid}/wchan")
        while not wchan.read_text().endswith("pipe_write") and time.monotonic() < deadline:  # anon_pipe_write too
            time.sleep(0.01)
        assert wchan.read_text().endswith("pipe_write")
        proc.send_signal(signal.SIGTERM)
        time.sleep(0.2)  # time for a handler to run inside the blocked write
        while time.monotonic() < deadline:  # drain until the worker exits and closes its end
            if select.select([read_end], [], [], 0.1)[0]:
                chunk = os.read(read_end, 65536)
                if not chunk:
                    break
                out += chunk
        assert proc.wait(timeout=1) == 0
    finally:
        os.close(read_end)
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert b"worker received SIGTERM" in out and b"worker stopped" in out


def test_a_database_that_never_answers_does_not_keep_the_worker_from_stopping(tmp_path: Path) -> None:
    """The port accepts connections (the kernel completes the handshake) and never says a word."""
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen(8)
        port = silent.getsockname()[1]
        config = write_config(
            tmp_path,
            database_url=f"postgresql://nobody:nothing@127.0.0.1:{port}/none",
            public_origin="https://localhost",
        )
        proc = techvault("worker", config=config)
        try:
            assert "worker started" in read_line(proc)
            time.sleep(0.5)  # connecting by now
        finally:
            proc.send_signal(signal.SIGTERM)
            _, rest = proc.communicate(timeout=CONNECT_TIMEOUT + 10)
    assert proc.returncode == 0
    assert "worker stopped" in rest


def test_the_production_template_runs_the_worker_under_an_init() -> None:
    """The worker refuses to be PID 1, where its watchdog could not kill it (T019)."""
    template = Path("ops/compose.production.template.yaml").read_text(encoding="utf-8")
    worker = template[template.index("\n  worker:\n") :].split("\n  embed:\n")[0]  # the worker service block
    assert "\n    init: true" in worker


@pytest.mark.parametrize("command", ["serve", "migrate", "worker"])
def test_commands_refuse_to_start_without_configuration(command: str) -> None:
    proc = techvault(command, "--port", str(free_port())) if command == "serve" else techvault(command)
    _, err = proc.communicate(timeout=START_TIMEOUT)
    assert proc.returncode != 0
    assert "TECHVAULT_CONFIG_FILE is not set" in err


def test_configuration_errors_name_the_field_but_never_print_its_value(tmp_path: Path) -> None:
    """S-M7: the configuration holds the database password; a rejected value is named, not echoed."""
    secret = "zc-sentinel-" + "b" * 32
    config = write_config(tmp_path, database_url="postgresql://nobody:nothing@127.0.0.1:9/none", public_origin=secret)
    proc = techvault("serve", "--port", str(free_port()), config=config)
    _, err = proc.communicate(timeout=START_TIMEOUT)
    assert proc.returncode != 0
    assert "public_origin" in err and secret not in err


def test_a_malformed_database_url_never_prints_its_password(tmp_path: Path) -> None:
    """S-M7 (slice 1 R3-01): a URL parse error repeats the whole netloc; only the field and error type are shown."""
    secret = "zc-sentinel-" + "c" * 32
    config = write_config(
        tmp_path, database_url=f"postgresql://nobody:{secret}@127.0.0.1\uff1a5432/db", public_origin="https://localhost"
    )
    proc = techvault("migrate", config=config)
    _, err = proc.communicate(timeout=START_TIMEOUT)
    assert proc.returncode != 0
    assert "database_url" in err and secret not in err


def test_serve_rejects_unknown_configuration_keys(tmp_path: Path) -> None:
    config = write_config(
        tmp_path,
        database_url="postgresql://nobody:nothing@127.0.0.1:9/none",
        public_origin="https://localhost",
        pubilc_origin="https://typo.example",
    )
    proc = techvault("serve", "--port", str(free_port()), config=config)
    _, err = proc.communicate(timeout=START_TIMEOUT)
    assert proc.returncode != 0
    # Rejected with a fixed label: a key is free text, and a misplaced connection string must not come back (S-M7).
    assert "unknown key: extra_forbidden" in err and "pubilc_origin" not in err


def test_configuration_read_errors_and_unknown_keys_never_echo_their_text(tmp_path: Path) -> None:
    """S-M7 (slice 1 R4-01): a connection string pasted as a key or as the file path is not printed back."""
    secret = "postgresql://nobody:zc-sentinel-" + "d" * 32 + "@db/none"
    config = write_config(
        tmp_path,
        database_url="postgresql://nobody:nothing@127.0.0.1:9/none",
        public_origin="https://localhost",
        **{secret: "x"},
    )
    proc = techvault("migrate", config=config)
    _, err = proc.communicate(timeout=START_TIMEOUT)
    assert proc.returncode != 0 and "unknown key" in err and "zc-sentinel" not in err
    proc = techvault("migrate", config=tmp_path / secret.replace("/", "_"))
    _, err = proc.communicate(timeout=START_TIMEOUT)
    assert proc.returncode != 0 and "FileNotFoundError" in err and "zc-sentinel" not in err
