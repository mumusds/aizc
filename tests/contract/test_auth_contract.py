"""The auth and token operations follow contracts/openapi.json: access rules, scopes and body schemas (R025)."""

import json
from typing import Any, get_args

import pytest
from conftest import OPENAPI, ROOT, Contract
from fastapi.routing import APIRoute
from pydantic import BaseModel, ValidationError

from app.api import schemas
from app.auth import POLICIES, TOKEN_SCOPES
from app.config import AppConfig
from app.main import create_app
from app.migrations.versions import v0001_initial

REQUIREMENTS = {r["id"]: r for r in json.loads((ROOT / "contracts/requirements.json").read_text(encoding="utf-8"))}
SERVED = (
    "R025",
    "R018",
    "R054",
    "R038",
    "R001",
    "R037",
    "R015",
    "R035",
    "R019",
    "R029",
    "R006",
    "R027",
    "R039",
)  # requirements whose operations are implemented so far
# Operations served before the rest of their requirement: the process's liveness came with the scaffold (T000), R036's
# readiness comes with its own task. (R027's annotations came with T027's first slice, ADR-078, ahead of its versions;
# R037's searchKnowledge came with T037, its createIngestion with T001; R006's getAsset with T006's fifth slice,
# ADR-051, ahead of its getContent, ADR-069; R004's getResource with the reader's first slice, T008, ADR-073, ahead of
# its listResources, which came with T039, ADR-081.)
SERVED_AHEAD: dict[str, str] = {"liveness": "R036"}
# Operations served for part of what they take before their requirement's task, which serves the rest: refreshResource's
# content target, for an article whose fetch was blocked, came with T006's sixth slice (ADR-052); its other targets, and
# R017's metadata refresh, come with T017. R017 has no other operation, so it is served whole by operation, not by task.
# R004's getResource and listResources are both served (T008, T039), its GitHub numbers not yet (stars and
# metadata_fetched_at come from samples T004 takes): R004 is served whole by operation, not by task (ADR-081 point 4).
# uploadAsset came with T033's uploads (ADR-083 point 1), for purpose upload, and T005 added capture (ADR-084 point 1,
# the server's side of T028's captures); with it, every operation of R003 is served, and previewIngestion and
# createIngestion take asset_ids (ADR-083 point 2), but a file's text is not yet made into its document (the convert
# job, point 3) nor dropped onto the command bar: R003 is served in part, by previewIngestion (T003's preview of a batch
# of links, ADR-082).
SERVED_IN_PART: dict[str, str] = {
    "refreshResource": "R017",
    "getResource": "R004",
    "uploadAsset": "R033",
    "previewIngestion": "R003",
}
MODELS: dict[str, type[BaseModel]] = {
    name: getattr(schemas, name)
    for name in (
        "BootstrapRequest",
        "LoginRequest",
        "PasswordChange",
        "TokenRequest",
        "User",
        "OK",
        "Session",
        "SessionList",
        "TokenInfo",
        "TokenCreated",
        "Tokens",
        "AISettings",
        "AISettingsWrite",
        "AIProvider",
        "AIProviderWrite",
        "Preferences",
        "PreferencesWrite",
        "SearchFilters",
        "SearchRequest",
        "Hints",
        "IngestionOptions",
        "GeneratedContent",
        "IngestionReceipt",
        "IngestionItem",
        "IngestionPreview",
        "IngestionPreviewItem",
        "IngestionStatus",
        "SearchHit",
        "Citation",
        "SearchAnswer",
        "SearchResponse",
        "Job",
        "JobReceipt",
        "RefreshRequest",
        "TestProviderRequest",
        "AnnotationWrite",
        "Annotation",
        "Annotations",
        "VersionInfo",
        "Versions",
        "Asset",
    )
}
CONSTRAINTS = ("format", "minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems", "uniqueItems", "const")


def shape(schema: dict[str, Any], defs: dict[str, Any]) -> Any:
    """What a schema accepts, without titles, descriptions and the way each generator spells nullability."""
    if "$ref" in schema:
        return shape(defs[schema["$ref"].rsplit("/", 1)[-1]], defs)
    if "anyOf" in schema:
        variants = [shape(s, defs) for s in schema["anyOf"]]
        merged: dict[str, Any] = {}
        for v in variants:
            for key, value in v.items():
                merged[key] = merged.get(key, frozenset()) | value if key == "type" else value
        return merged
    out: dict[str, Any] = {}
    types = schema.get("type")
    if types is not None and "const" not in schema:
        out["type"] = frozenset([types] if isinstance(types, str) else types)
    out.update({key: schema[key] for key in CONSTRAINTS if key in schema})
    if "enum" in schema:
        out["enum"] = frozenset(schema["enum"])
    if "items" in schema:
        out["items"] = shape(schema["items"], defs)
    if "propertyNames" in schema:  # a map's keys are strings; what counts is which
        out["propertyNames"] = frozenset(schema["propertyNames"].get("enum", ()))
    if isinstance(schema.get("additionalProperties"), dict):  # a map's values
        out["values"] = shape(schema["additionalProperties"], defs)
    if "properties" in schema:
        out["properties"] = {name: shape(s, defs) for name, s in schema["properties"].items()}
        out["required"] = frozenset(schema.get("required", ()))
        out["additionalProperties"] = schema.get("additionalProperties", True)
    return out


@pytest.mark.parametrize("name", sorted(MODELS))
def test_body_models_accept_exactly_what_the_contract_schema_accepts(name: str) -> None:
    components = OPENAPI["components"]["schemas"]
    expected = shape(components[name], components)
    generated = MODELS[name].model_json_schema()
    assert shape(generated, generated.get("$defs", {})) == expected


def served_operations(config: AppConfig) -> dict[str, APIRoute]:
    return {r.operation_id: r for r in create_app(config).routes if isinstance(r, APIRoute) and r.operation_id}


@pytest.mark.parametrize("requirement", SERVED)
def test_every_operation_of_a_served_requirement_is_served(requirement: str, offline_config: AppConfig) -> None:
    assert set(REQUIREMENTS[requirement]["operation_ids"]) <= set(served_operations(offline_config))


def test_access_rules_and_scopes_match_the_contract(offline_config: AppConfig, contract: Contract) -> None:
    checked = 0
    for operation_id in served_operations(offline_config):
        if operation_id == "liveness":
            continue
        _, _, op = contract.operations[operation_id]
        security = op.get("security", OPENAPI["security"])
        expected = "public" if security == [] else "session" if security == [{"SessionCookie": []}] else "any"
        rule = POLICIES[operation_id]
        assert rule.access == expected, operation_id
        assert list(rule.scopes) == op["x-required-scopes"], operation_id
        checked += 1
    # an operation two served requirements share (createIngestion: R001 and R037) is served, and counted, once;
    # liveness, public and outside the access rules, is not counted
    whole = {o for r in SERVED for o in REQUIREMENTS[r]["operation_ids"]}
    assert checked == len((whole | set(SERVED_AHEAD) | set(SERVED_IN_PART)) - {"liveness"})


def test_an_operation_served_ahead_belongs_to_a_requirement_not_yet_served(offline_config: AppConfig) -> None:
    """What is served beyond the served requirements is exactly SERVED_AHEAD and SERVED_IN_PART, checked whatever the
    lists hold (R5-05); each such operation belongs to a requirement not yet served, which moves to SERVED, and the
    operation leaves its list, once the rest of it is served (SERVED_AHEAD: its other operations)."""
    served = set(served_operations(offline_config))
    whole = {o for r in SERVED for o in REQUIREMENTS[r]["operation_ids"]}
    assert served - whole == set(SERVED_AHEAD) | set(SERVED_IN_PART)
    for operation_id, requirement in SERVED_AHEAD.items():
        assert operation_id in REQUIREMENTS[requirement]["operation_ids"]
        assert requirement not in SERVED
        assert not set(REQUIREMENTS[requirement]["operation_ids"]) <= served
    for operation_id, requirement in SERVED_IN_PART.items():  # its requirement's task serves the rest of what it takes
        assert operation_id in REQUIREMENTS[requirement]["operation_ids"]
        assert requirement not in SERVED


def test_token_scopes_are_the_contract_scopes_without_instance_admin() -> None:
    enums = json.loads((ROOT / "contracts/enums.json").read_text(encoding="utf-8"))
    assert set(enums["scopes"]) - {"instance:admin"} == TOKEN_SCOPES
    assert set(get_args(schemas.Scope)) == TOKEN_SCOPES


def test_first_migration_is_the_reviewed_script_unchanged() -> None:
    script = (ROOT / "database/001_initial.sql").read_text(encoding="utf-8")
    assert v0001_initial.SCRIPT.read_text(encoding="utf-8") == script
    body = v0001_initial.script_body()
    assert "\nBEGIN;" not in body and "\nCOMMIT;" not in body
    assert script.index(body.strip()) > 0


EXAMPLES = json.loads((ROOT / "contracts/examples.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("example", [e for e in EXAMPLES if e["schema"] in MODELS], ids=lambda example: example["name"])
def test_each_contract_example_is_taken_or_refused_as_it_says(example: dict[str, Any]) -> None:
    """contracts/examples.json's examples of the served bodies, conditions included (SearchAnswer's if/then/else)."""
    model = MODELS[example["schema"]]
    try:
        model.model_validate(example["value"])
    except ValidationError:
        assert not example["valid"], example["name"]
    else:
        assert example["valid"], example["name"]
