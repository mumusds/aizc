"""The API serves only operations defined in contracts/openapi.json, and its responses match the contract schemas."""

import re

import pytest
from conftest import OPENAPI, ROOT, Contract
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.config import AppConfig
from app.main import SCHEMA_VERSION, create_app

HTTP_METHODS = {"get", "put", "post", "patch", "delete"}


def test_liveness_response_matches_the_health_schema(offline_config: AppConfig, contract: Contract) -> None:
    response = TestClient(create_app(offline_config)).get("/health/live")
    assert response.status_code == 200
    body = response.json()
    contract.validator(contract.schema("Health")).validate(body)
    assert body == {"status": "ok", "schema_version": SCHEMA_VERSION}


def test_every_served_operation_is_in_the_contract(offline_config: AppConfig) -> None:
    app = create_app(offline_config)
    assert all(isinstance(route, APIRoute) for route in app.routes), "only contract operations may be routed"
    served = {
        (method.lower(), route.path, route.operation_id)
        for route in app.routes
        if isinstance(route, APIRoute)
        for method in route.methods or ()
    }
    contract = {
        (method, path, operation["operationId"])
        for path, item in OPENAPI["paths"].items()
        for method, operation in item.items()
        if method in HTTP_METHODS
    }
    assert served, "the app serves no operations"
    assert served <= contract, served - contract


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_framework_generated_pages_are_not_served(offline_config: AppConfig, contract: Contract, path: str) -> None:
    response = TestClient(create_app(offline_config)).get(path)
    assert response.status_code == 404
    contract.validator(contract.schema("Error")).validate(response.json())


def test_expected_schema_version_matches_the_ddl() -> None:
    ddl = (ROOT / "database/001_initial.sql").read_text(encoding="utf-8")
    versions = re.findall(r"INSERT INTO schema_metadata\(version\) VALUES \('([^']+)'\)", ddl)
    assert versions == [SCHEMA_VERSION]
