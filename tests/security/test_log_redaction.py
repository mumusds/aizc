"""SQL parameters and database diagnostics stay out of logs and error responses (S-M7, ADR-028 decision 1).

The sentinel goes through the real engine and the real exception handler; PostgreSQL echoes it back in the message
for a failed cast, which is the path hide_parameters alone does not cover.
"""

import logging
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.config import AppConfig
from app.db import create_db_engine


def sentinel() -> str:
    return "zc-sentinel-" + uuid.uuid4().hex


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
    # Still useful for diagnosis: the type, the SQLSTATE and the trace id are logged.
    assert "DataError" in caplog.text and "sqlstate=22P02" in caplog.text and error["trace_id"] in caplog.text


def test_the_engine_never_formats_sql_parameters_into_messages(live_config: AppConfig) -> None:
    secret = sentinel()
    engine = create_db_engine(live_config.database_url)
    try:
        with engine.connect() as conn, pytest.raises(DBAPIError) as raised:
            conn.execute(text("SELECT CAST(:value AS text), 1 / 0"), {"value": secret})
        assert "division by zero" in str(raised.value) and secret not in str(raised.value)
    finally:
        engine.dispose()
