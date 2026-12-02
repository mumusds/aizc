"""Every error the API can return matches the contract's Error object and reveals nothing internal (T020).

The routes here are mounted only in these tests (ADR-024: T020 is accepted through test routes, not through a
concrete operation). Each raises one kind of failure carrying a sentinel; the sentinel must never reach the client.
"""

from typing import Annotated

import pytest
from conftest import Contract
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import OperationalError

from app.config import AppConfig
from app.db import RuntimeRoleError
from app.errors import CODES, ApiError
from app.main import create_app

SENTINEL = "zc-sentinel-7f3a"  # appears in every internal detail below; must appear in no response

# What docs/07 section 1 promises, written out here rather than read from the table under test.
PROMISED = {
    "unauthenticated": (401, False),
    "insufficient_scope": (403, False),
    "not_found": (404, False),
    "method_not_allowed": (405, False),
    "idempotency_conflict": (409, False),
    "precondition_failed": (412, False),
    "payload_too_large": (413, False),
    "unsupported_media_type": (415, False),
    "invalid_request": (422, False),
    "secret_in_plaintext": (422, False),
    "rate_limited": (429, True),
    "internal_error": (500, True),
    "unavailable": (503, True),
}


class Echo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: Annotated[str, Field(max_length=4)]


def failing_app(config: AppConfig) -> FastAPI:
    app = create_app(config)

    @app.get("/__test__/raise/{code}")
    def raise_code(code: str) -> None:
        raise ApiError(code)

    @app.get("/__test__/crash")
    def crash() -> None:
        raise RuntimeError(f"{SENTINEL} at /srv/app/secret.py, password '{SENTINEL}'")

    @app.get("/__test__/database")
    def database() -> None:
        raise OperationalError(f"SELECT '{SENTINEL}'", {"p": SENTINEL}, ConnectionError(f"host {SENTINEL}:5432"))

    @app.get("/__test__/role")
    def role() -> None:
        raise RuntimeRoleError(f"role {SENTINEL} bypasses row-level security")

    @app.get("/__test__/teapot")
    def teapot() -> None:
        raise HTTPException(418, detail=SENTINEL)

    @app.get("/__test__/busy")
    def busy() -> None:
        raise HTTPException(429, detail=SENTINEL)

    @app.get("/__test__/headers")
    def headers() -> None:
        stale = {"Content-Type": "text/plain", "Content-Length": "3", "Content-Encoding": "gzip"}
        raise HTTPException(503, detail=SENTINEL, headers={**stale, "Retry-After": "7", "X-Debug": SENTINEL})

    @app.post("/__test__/echo")
    def echo(body: Echo) -> None:
        return None

    return app


@pytest.fixture
def client(offline_config: AppConfig) -> TestClient:
    return TestClient(failing_app(offline_config), raise_server_exceptions=False)


def error_of(contract: Contract, response: object) -> dict[str, object]:
    body = response.json()  # type: ignore[attr-defined]
    contract.validator(contract.schema("Error")).validate(body)
    assert SENTINEL not in response.text  # type: ignore[attr-defined]
    assert "Traceback" not in response.text  # type: ignore[attr-defined]
    error: dict[str, object] = body["error"]
    assert isinstance(error["trace_id"], str) and len(error["trace_id"]) == 32
    return error


@pytest.mark.parametrize("code", sorted(CODES))
def test_each_code_has_one_status_and_retryable_flag(client: TestClient, contract: Contract, code: str) -> None:
    response = client.get(f"/__test__/raise/{code}")
    assert response.status_code == CODES[code].status
    error = error_of(contract, response)
    assert (error["code"], error["message"], error["retryable"], error["details"]) == (
        code,
        CODES[code].message,
        CODES[code].retryable,
        {},
    )


@pytest.mark.parametrize("code", sorted(PROMISED))
def test_the_promised_codes_answer_with_their_status(client: TestClient, contract: Contract, code: str) -> None:
    response = client.get(f"/__test__/raise/{code}")
    error = error_of(contract, response)
    assert (response.status_code, error["retryable"]) == PROMISED[code]


def test_a_code_missing_from_the_table_cannot_be_raised() -> None:
    with pytest.raises(KeyError):
        ApiError("no_such_code")


def test_a_call_site_may_give_its_own_message_but_not_its_own_status() -> None:
    error = ApiError("invalid_request", "过期时间必须晚于现在。")
    assert (error.status, error.message, error.retryable) == (422, "过期时间必须晚于现在。", False)
    for name, value in (("status", 200), ("retryable", True), ("code", "not_found")):
        with pytest.raises(AttributeError):
            setattr(error, name, value)
    assert (error.status, error.code, error.retryable) == (422, "invalid_request", False)


def test_the_table_uses_only_the_statuses_docs_07_lists() -> None:
    assert {spec.status for spec in CODES.values()} <= {401, 403, 404, 405, 409, 412, 413, 415, 422, 429, 500, 503}
    assert {code for code, spec in CODES.items() if spec.retryable} == {"rate_limited", "internal_error", "unavailable"}


@pytest.mark.parametrize(
    ("path", "status", "code", "retryable"),
    [
        ("/__test__/crash", 500, "internal_error", True),
        ("/__test__/database", 503, "unavailable", True),
        ("/__test__/role", 503, "unavailable", True),
        ("/__test__/teapot", 418, "http_error", False),  # a framework 4xx is not retryable
        ("/__test__/busy", 429, "http_error", True),  # but a framework 429 is, as rate_limited is
        ("/__test__/nowhere", 404, "not_found", False),
    ],
)
def test_internal_failures_become_errors_that_reveal_nothing(
    client: TestClient, contract: Contract, path: str, status: int, code: str, retryable: bool
) -> None:
    response = client.get(path)
    assert response.status_code == status
    error = error_of(contract, response)
    assert (error["code"], error["retryable"]) == (code, retryable)
    assert error["details"] == {}


@pytest.mark.parametrize("path", ["/__test__/crash", "/__test__/database", "/__test__/role"])
def test_the_log_of_an_internal_failure_carries_the_trace_id_the_client_got(
    client: TestClient, caplog: pytest.LogCaptureFixture, path: str
) -> None:
    with caplog.at_level("WARNING", logger="techvault.api"):
        trace = client.get(path).json()["error"]["trace_id"]
    assert any(trace in record.getMessage() for record in caplog.records)


def test_a_wrong_method_is_405(client: TestClient, contract: Contract) -> None:
    response = client.delete("/__test__/crash")
    assert response.status_code == 405
    assert error_of(contract, response)["code"] == "method_not_allowed"
    assert response.headers["allow"] == "GET"  # the framework's header is kept


def test_only_protocol_headers_of_a_framework_error_are_kept(client: TestClient, contract: Contract) -> None:
    response = client.get("/__test__/headers")
    assert response.status_code == 503
    error = error_of(contract, response)
    assert (error["code"], error["retryable"]) == ("http_error", True)  # a framework 5xx, like ours, is retryable
    assert response.headers["content-type"] == "application/json"
    assert int(response.headers["content-length"]) == len(response.content)
    assert "content-encoding" not in response.headers and "x-debug" not in response.headers
    assert response.headers["retry-after"] == "7"


def test_a_rejected_value_is_named_by_its_field_only(client: TestClient, contract: Contract) -> None:
    response = client.post("/__test__/echo", json={"password": SENTINEL})  # too long: refused, never echoed
    assert response.status_code == 422
    error = error_of(contract, response)
    assert (error["code"], error["details"]) == ("invalid_request", {"fields": ["body.password"]})
