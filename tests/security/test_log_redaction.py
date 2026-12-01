"""SQL parameters and database diagnostics stay out of logs and error responses (S-M7, ADR-028 decision 1).

The sentinel goes through the real engine; PostgreSQL echoes it back in the message for a failed cast, which is the
path hide_parameters alone does not cover. Besides our own handler, Uvicorn re-logs what Starlette re-raises after
the 500 response and SQLAlchemy's pool logs failed resets, so one test runs the production entry point for real.
"""

import asyncio
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx2 as httpx
import pytest
from conftest import LiveDatabase
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError

from app import logsafe
from app.config import AppConfig
from app.db import create_db_engine
from app.logsafe import exception_summary, install_log_redaction
from app.main import create_app

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = """
import os, sys
from sqlalchemy import text
import app.main as main_module
from app import cli

original = main_module.create_app

def create_app():
    app = original()

    @app.get("/__test/echo")
    def echo():
        with app.state.engine.connect() as conn:
            conn.execute(text("SELECT CAST(:value AS uuid)"), {"value": os.environ["ZC_TEST_SENTINEL"]})

    return app

main_module.create_app = create_app
sys.exit(cli.main(["serve", "--host", "127.0.0.1", "--port", sys.argv[1]]))
"""


def sentinel() -> str:
    return "zc-sentinel-" + uuid.uuid4().hex


def failing_query(engine_url: str, value: str) -> DBAPIError:
    engine = create_db_engine(engine_url)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT CAST(:value AS uuid)"), {"value": value})
    except DBAPIError as exc:
        return exc
    finally:
        engine.dispose()
    raise AssertionError("the cast should have failed")


def test_a_database_error_that_echoes_the_value_is_logged_without_it(
    live_app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    secret = sentinel()
    engine = live_app.state.engine

    @live_app.get("/__test/echo")
    def echo() -> None:
        with engine.connect() as conn:
            conn.execute(text("SELECT CAST(:value AS uuid)"), {"value": secret})

    client = TestClient(live_app, raise_server_exceptions=False)
    with caplog.at_level(logging.DEBUG):
        response = client.get("/__test/echo")
    error = response.json()["error"]
    assert response.status_code == 500 and error["code"] == "internal_error"
    assert secret not in response.text
    assert secret not in caplog.text
    # Still useful for diagnosis: the type, the SQLSTATE, the trace id and the call site that issued the query.
    assert "DataError" in caplog.text and "sqlstate=22P02" in caplog.text and error["trace_id"] in caplog.text
    assert "test_log_redaction.py:" in caplog.text and " echo" in caplog.text


def test_the_engine_never_formats_sql_parameters_into_messages(live_config: AppConfig) -> None:
    secret = sentinel()
    engine = create_db_engine(live_config.database_url)
    try:
        with engine.connect() as conn, pytest.raises(DBAPIError) as raised:
            conn.execute(text("SELECT CAST(:value AS text), 1 / 0"), {"value": secret})
        assert "division by zero" in str(raised.value) and secret not in str(raised.value)
    finally:
        engine.dispose()


def test_library_loggers_get_the_summary_too(live_config: AppConfig, caplog: pytest.LogCaptureFixture) -> None:
    """R1-02, R2-02: a record that carries an exception gets a fixed message; exceptions passed as arguments are
    summarised. asyncio's default handler puts the exception's repr into the message text itself."""
    install_log_redaction()
    secret = sentinel()
    exc = failing_query(live_config.database_url, secret)
    assert secret in str(exc)  # the raw text really carries the value
    loop = asyncio.new_event_loop()
    try:
        future = loop.create_future()
        future.set_exception(exc)
        with caplog.at_level(logging.DEBUG):
            logging.getLogger("uvicorn.error").error("Exception in ASGI application", exc_info=(type(exc), exc, None))
            logging.getLogger("techvault.worker").warning("job failed: %s", exc)
            logging.getLogger("techvault.worker").warning(exc)  # the exception as the message itself (R4-02)
            logging.getLogger("techvault.worker").warning("job failed: %(problem)s", {"problem": exc})  # mapping args
            loop.default_exception_handler(
                {"message": "Future exception was never retrieved", "exception": exc, "future": future}
            )
        future.exception()  # retrieved: no second report when the loop goes away
    finally:
        loop.close()
    assert secret not in caplog.text and caplog.text.count("sqlalchemy.exc.DataError sqlstate=22P02") == 5


def test_a_real_pool_reset_failure_is_logged_without_the_value(
    live_config: AppConfig, caplog: pytest.LogCaptureFixture
) -> None:
    """R2-04: SQLAlchemy itself handles a failed reset (logs it and drops the connection); the log has no sentinel."""
    install_log_redaction()
    secret = sentinel()
    engine = create_db_engine(live_config.database_url)

    @event.listens_for(engine, "reset")
    def failing_reset(dbapi_connection: Any, record: Any, state: Any) -> None:
        dbapi_connection.cursor().execute("SELECT CAST(%s AS uuid)", (secret,))

    try:
        with caplog.at_level(logging.DEBUG, logger="sqlalchemy.pool"), engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        pool_errors = [r for r in caplog.records if r.name.startswith("sqlalchemy.pool") and r.levelno >= logging.ERROR]
        assert pool_errors and "sqlstate=22P02" in caplog.text
        assert secret not in caplog.text
    finally:
        engine.dispose()


def test_our_frames_survive_a_wheel_install(monkeypatch: pytest.MonkeyPatch) -> None:
    """R2-03: from a wheel the app package sits under site-packages like the libraries; its frames are still kept."""
    app_parent = str(Path(logsafe.__file__).resolve().parent.parent)
    monkeypatch.setattr(logsafe, "_LIBRARY_PATHS", (*logsafe._LIBRARY_PATHS, app_parent))
    with pytest.raises(TypeError) as raised:
        create_db_engine("postgresql://u@127.0.0.1:1/db", check_runtime_role=False, pool_size="x")  # type: ignore[arg-type]
    summary = exception_summary(raised.value)
    assert "db.py:" in summary and "create_db_engine" in summary


def test_exception_groups_keep_each_members_diagnosis(live_config: AppConfig) -> None:
    """Slice 1 R3-02: concurrent failures arrive as an ExceptionGroup; each member keeps its type, SQLSTATE and call
    site, and no member's text appears."""
    secret = sentinel()
    exc = failing_query(live_config.database_url, secret)
    summary = exception_summary(ExceptionGroup("two jobs failed", [exc, ValueError(secret)]))
    assert "sqlalchemy.exc.DataError sqlstate=22P02" in summary and "failing_query" in summary
    assert "builtins.ValueError" in summary and secret not in summary


class CountedMembers(tuple[BaseException, ...]):
    """Counts member reads across all groups of one walk; fails once the walk's budget is exceeded (R5-03, R6-03)."""

    reads = 0

    def __iter__(self):  # type: ignore[no-untyped-def]
        for member in super().__iter__():
            CountedMembers.reads += 1
            assert CountedMembers.reads <= logsafe._MAX_VISITS, "the walk read past its budget"
            yield member


class WideGroup(ExceptionGroup):
    @property
    def exceptions(self) -> CountedMembers:  # type: ignore[override]
        return CountedMembers(super().exceptions)


def test_the_group_walk_never_reads_past_its_budget() -> None:
    nested = WideGroup("root", [WideGroup(f"g{g}", [ValueError(f"{g}-{i}") for i in range(80)]) for g in range(11)])
    for group in (WideGroup("wide", [ValueError(str(i)) for i in range(5_000)]), nested):
        CountedMembers.reads = 0
        assert exception_summary(group).endswith("…(truncated)")
        # The root's cause and context are read first and count against the same budget.
        assert CountedMembers.reads <= logsafe._MAX_VISITS - 2


class SerializationFailure(Exception):
    sqlstate = "40001"


def test_repeated_members_do_not_crowd_out_the_direct_cause() -> None:
    """Slice 1 R7-02: the cause explaining a batch failure keeps its SQLSTATE however many duplicates there are."""
    member = ValueError("x")
    group = WideGroup("batch", [member] * 200)
    group.__cause__ = SerializationFailure()
    CountedMembers.reads = 0
    summary = exception_summary(group)
    assert "sqlstate=40001" in summary and summary.count("builtins.ValueError") == 1
    assert CountedMembers.reads <= logsafe._MAX_VISITS


def test_the_group_walk_stays_bounded_however_wide_the_group() -> None:
    """Slice 1 R4-03: a very wide group, or one member repeated many times, costs a bounded amount of work."""
    member = ValueError("x")
    for group in (
        ExceptionGroup("dupes", [member] * 200_000),
        ExceptionGroup("wide", [ValueError(str(i)) for i in range(5_000)]),
    ):
        start = time.monotonic()
        summary = exception_summary(group)
        assert time.monotonic() - start < 1.0
        if group.message == "dupes":
            assert summary.count("builtins.ValueError") == 1  # the same member is described once
        else:
            assert summary.endswith("…(truncated)") and summary.count("builtins.ValueError") <= 12


def test_the_503_handlers_return_and_log_no_database_text(
    live_db: LiveDatabase, live_config: AppConfig, caplog: pytest.LogCaptureFixture
) -> None:
    """Slice 1 R4-04: a missing database (OperationalError, named by a sentinel) and the migration role, which owns the
    tables and is refused (RuntimeRoleError, its message names the role), both answer the fixed 503; neither name
    reaches the response or the log."""
    secret = sentinel()
    missing_db = urlunsplit(urlsplit(live_config.database_url)._replace(path="/" + secret))
    for url, marker in ((missing_db, secret), (live_db.migrator_url, live_db.migrator)):
        app = create_app(AppConfig(database_url=url, public_origin=live_config.public_origin))
        with TestClient(app, raise_server_exceptions=False) as client, caplog.at_level(logging.DEBUG):
            response = client.post(
                "/api/v1/auth/login",
                json={"username": "someone", "password": "x" * 12},
                headers={"Origin": live_config.public_origin},
            )
        assert response.status_code == 503 and response.json()["error"]["code"] == "unavailable"
        assert marker not in response.text and marker not in caplog.text
    assert "OperationalError" in caplog.text and "RuntimeRoleError" in caplog.text


THREAD_SCRIPT = """
import sys, threading
from app.logsafe import install_process_hooks

install_process_hooks()

def worker_job():
    raise RuntimeError(sys.argv[1])

thread = threading.Thread(target=worker_job, name="job-runner")
thread.start()
thread.join()
"""


def test_an_uncaught_thread_exception_prints_only_the_summary(tmp_path: Path) -> None:
    """Slice 1 R3-03: threading.excepthook prints the summary, not the exception text."""
    secret = sentinel()
    script = tmp_path / "thread.py"
    script.write_text(THREAD_SCRIPT, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(ROOT / "backend")}
    run = subprocess.run([sys.executable, str(script), secret], env=env, capture_output=True, text=True, timeout=60)
    assert "builtins.RuntimeError" in run.stderr and "worker_job" in run.stderr and "job-runner" in run.stderr
    assert secret not in run.stderr + run.stdout


def test_a_failed_migration_prints_no_echoed_value(live_db: LiveDatabase, tmp_path: Path) -> None:
    """R2-01: an uncaught error in `techvault migrate` goes through the summarising excepthook, not Python's own."""
    secret = sentinel()
    url = urlunsplit(urlsplit(live_db.migrator_url)._replace(path="/" + secret))  # no superuser credentials on disk
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"database_url": url}))
    env = {**os.environ, "TECHVAULT_CONFIG_FILE": str(config), "PYTHONPATH": str(ROOT / "backend")}
    command = "import sys; from app.cli import main; sys.exit(main(['migrate']))"
    try:
        run = subprocess.run([sys.executable, "-c", command], env=env, capture_output=True, text=True, timeout=120)
    finally:
        config.unlink()
    output = run.stdout + run.stderr
    assert run.returncode != 0 and "OperationalError" in output, output
    assert secret not in output, output


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_the_production_server_logs_no_echoed_value(live_config: AppConfig, tmp_path: Path) -> None:
    """R1-01: through `techvault serve` (Uvicorn, production logging), the whole process output has no sentinel."""
    secret = sentinel()
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"database_url": live_config.database_url, "public_origin": "https://testserver"}))
    launcher = tmp_path / "launch.py"
    launcher.write_text(LAUNCHER, encoding="utf-8")
    port = free_port()
    env = {
        **os.environ,
        "TECHVAULT_CONFIG_FILE": str(config),
        "ZC_TEST_SENTINEL": secret,
        "PYTHONPATH": str(ROOT / "backend"),
    }
    server = subprocess.Popen(
        [sys.executable, str(launcher), str(port)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    try:
        deadline = time.monotonic() + 60
        while True:
            try:
                response = httpx.get(f"http://127.0.0.1:{port}/__test/echo", timeout=10)
                break
            except httpx.TransportError:
                if time.monotonic() > deadline or server.poll() is not None:
                    raise
                time.sleep(0.2)
    finally:
        server.terminate()
        output, _ = server.communicate(timeout=30)
        config.unlink()
    assert response.status_code == 500 and secret not in response.text
    assert secret not in output, output
    assert "sqlstate=22P02" in output and response.json()["error"]["trace_id"] in output


def test_the_app_factory_leaves_process_hooks_alone(live_config: AppConfig) -> None:
    """Slice 1 R6-01: only the `techvault` entry point replaces the process hooks; creating the app (as tests do)
    leaves a test runner's own thread and unraisable hooks in place, so background failures still fail the run."""
    before = (sys.excepthook, threading.excepthook, sys.unraisablehook)
    create_app(live_config)
    hooks = (sys.excepthook, threading.excepthook, sys.unraisablehook)
    assert hooks == before and all(getattr(hook, "__module__", "") != "app.logsafe" for hook in hooks)


MIGRATE_WITH_FAILING_RESET = """
import sys
from sqlalchemy import event
from sqlalchemy.pool import Pool
from app import cli

@event.listens_for(Pool, "reset")
def failing_reset(dbapi_connection, record, state):
    dbapi_connection.cursor().execute("SELECT CAST(%s AS uuid)", (sys.argv[1],))

sys.exit(cli.main(["migrate"]))
"""


def test_the_migrate_command_redacts_what_the_pool_logs(live_db: LiveDatabase, tmp_path: Path) -> None:
    """Slice 1 R7-03: in `techvault migrate` the pool logs and handles a failed reset itself (no uncaught exception
    reaches sys.excepthook), so only the CLI's log redaction keeps the echoed value out of the output."""
    secret = sentinel()
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"database_url": live_db.migrator_url}))
    script = tmp_path / "migrate.py"
    script.write_text(MIGRATE_WITH_FAILING_RESET, encoding="utf-8")
    env = {**os.environ, "TECHVAULT_CONFIG_FILE": str(config), "PYTHONPATH": str(ROOT / "backend")}
    try:
        run = subprocess.run(
            [sys.executable, str(script), secret], env=env, capture_output=True, text=True, timeout=120
        )
    finally:
        config.unlink()
    output = run.stdout + run.stderr
    assert run.returncode == 0, output  # the pool handled the failed reset itself; the migration still succeeded
    assert any("sqlalchemy.pool" in line and "sqlstate=22P02" in line for line in output.splitlines()), output
    assert secret not in output, output


UNRAISABLE_SCRIPT = """
import gc, sys
from app.logsafe import install_process_hooks

install_process_hooks()

def request_transaction():
    try:
        yield
    finally:
        raise RuntimeError(sys.argv[1])  # a rollback that fails while the generator is being collected

transaction = request_transaction()
next(transaction)
del transaction
gc.collect()
"""


def test_an_unraisable_exception_prints_only_the_summary(tmp_path: Path) -> None:
    """Slice 1 R5-01: exceptions during finalisation go through sys.unraisablehook, which prints the summary only."""
    secret = sentinel()
    script = tmp_path / "unraisable.py"
    script.write_text(UNRAISABLE_SCRIPT, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(ROOT / "backend")}
    run = subprocess.run([sys.executable, str(script), secret], env=env, capture_output=True, text=True, timeout=60)
    assert "builtins.RuntimeError" in run.stderr and "request_transaction" in run.stderr, run.stderr
    assert secret not in run.stderr + run.stdout
