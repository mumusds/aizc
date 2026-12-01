"""SQL parameters and database diagnostics stay out of logs and error responses (S-M7, ADR-028 decision 1).

The sentinel goes through the real engine; PostgreSQL echoes it back in the message for a failed cast, which is the
path hide_parameters alone does not cover. Besides our own handler, Uvicorn re-logs what Starlette re-raises after
the 500 response and SQLAlchemy's pool logs failed resets, so one test runs the production entry point for real.
"""

import json
import logging
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx2 as httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.config import AppConfig
from app.db import create_db_engine
from app.logsafe import install_log_redaction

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
    """R1-02: SQLAlchemy's pool logs failed resets with exc_info; exceptions passed as arguments are summarised too."""
    install_log_redaction()
    secret = sentinel()
    exc = failing_query(live_config.database_url, secret)
    assert secret in str(exc)  # the raw text really carries the value
    with caplog.at_level(logging.DEBUG):
        logging.getLogger("sqlalchemy.pool.impl.QueuePool").error("Exception during reset or similar", exc_info=exc)
        logging.getLogger("uvicorn.error").error("Exception in ASGI application", exc_info=(type(exc), exc, None))
        logging.getLogger("techvault.worker").warning("job failed: %s", exc)
    assert secret not in caplog.text and caplog.text.count("sqlalchemy.exc.DataError sqlstate=22P02") == 3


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
    assert response.status_code == 500 and secret not in response.text
    assert secret not in output, output
    assert "sqlstate=22P02" in output and response.json()["error"]["trace_id"] in output
