"""The API serves only operations defined in contracts/openapi.json, and its responses match the contract schemas."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from app.main import SCHEMA_VERSION, create_app

ROOT = Path(__file__).resolve().parents[2]
OPENAPI = json.loads((ROOT / "contracts/openapi.json").read_text(encoding="utf-8"))
HTTP_METHODS = {"get", "put", "post", "patch", "delete"}


def contract_validator(schema_name: str) -> Draft202012Validator:
    resource = Resource.from_contents(OPENAPI, default_specification=DRAFT202012)
    registry: Registry[Any] = Registry().with_resource("urn:techvault:openapi", resource)
    return Draft202012Validator({"$ref": f"urn:techvault:openapi#/components/schemas/{schema_name}"}, registry=registry)


def test_liveness_response_matches_the_health_schema() -> None:
    response = TestClient(create_app()).get("/health/live")
    assert response.status_code == 200
    body = response.json()
    contract_validator("Health").validate(body)
    assert body == {"status": "ok", "schema_version": SCHEMA_VERSION}


def test_every_served_operation_is_in_the_contract() -> None:
    app = create_app()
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
def test_framework_generated_pages_are_not_served(path: str) -> None:
    assert TestClient(create_app()).get(path).status_code == 404


def test_expected_schema_version_matches_the_ddl() -> None:
    ddl = (ROOT / "database/001_initial.sql").read_text(encoding="utf-8")
    versions = re.findall(r"INSERT INTO schema_metadata\(version\) VALUES \('([^']+)'\)", ddl)
    assert versions == [SCHEMA_VERSION]
