"""A save of generated content is checked before anything is written (ADR-039, R015, T015): it is always one article,
so whatever would split it, keep only its address, give it another type or bring assets is refused by its own field,
and its title and Markdown go through the plaintext-secret rule input_text goes through (docs/32 section 5).

Every example of contracts/examples.json that carries generated_content is taken or refused here as it says, with the
fields the API's 422 would name (app.errors joins a validation error's location the same way)."""

import base64
import json
from typing import Any

import pytest
from conftest import ROOT
from pydantic import ValidationError

from app.api import schemas
from app.api.ingestions import _check
from app.errors import ApiError
from app.pipeline import kind_of, title_of

ARTICLE = {"title": "内存设计笔记", "markdown": "# 内存设计\n\n正文。"}
# a key block long enough that the text is no short input by its raw size (12 lines, about 750 characters): only once
# the block is taken out is the rest short, so the rule has to count what is left (ADR-039, docs/32 section 5)
BODY = base64.b64encode(bytes(range(256)) * 2).decode()
PEM = "\n".join(
    ["-----BEGIN PRIVATE KEY-----", *(BODY[i : i + 64] for i in range(0, len(BODY), 64)), "-----END PRIVATE KEY-----"]
)
EXAMPLES = [
    example
    for example in json.loads((ROOT / "contracts/examples.json").read_text(encoding="utf-8"))
    if example["schema"] == "IngestionRequest" and "generated_content" in example["value"]
]
# what each refused example's 422 names: the conflicting or wrong field, and that one only (ADR-039)
REFUSED = {
    "generated_wrong_source": ["body"],  # the request as a whole: generated content comes as ai_generated
    "generated_with_link_extract": ["body.options.link_extract"],
    "generated_as_a_note": ["body.hints.type_hint"],
    "generated_with_a_subtype": ["body.hints.subtype"],
    "generated_with_assets": ["body.asset_ids"],
    "generated_with_nul_in_markdown": ["body.generated_content.markdown"],
    "generated_with_nul_in_title": ["body.generated_content.title"],
    "generated_with_nul_in_producer": ["body.generated_content.producer"],
    "generated_as_a_link_only": ["body.options.fetch_content"],
    "generated_archived_as_a_link": ["body.options.archive_policy"],
}
TAKEN = {"generated_article", "generated_article_with_every_allowed_field"}


def outcome(value: dict[str, Any]) -> tuple[str, list[str]] | None:
    """None when the request is taken (as one item without a link); else its error code and the fields it names."""
    try:
        body = schemas.IngestionRequest.model_validate(value)
    except ValidationError as exc:
        return "invalid_request", sorted({".".join(("body", *map(str, err["loc"]))) for err in exc.errors()})
    try:
        items = _check(body)
    except ApiError as exc:
        return exc.code, list(exc.details.get("fields", []))
    assert items == []  # no link item: the one item is the article
    return None


def generated(**fields: Any) -> dict[str, Any]:
    content = {**ARTICLE, **fields.pop("generated_content", {})}
    return {"source_kind": "ai_generated", "generated_content": content, **fields}


def test_every_generated_example_is_known_here() -> None:
    assert {example["name"] for example in EXAMPLES} == set(REFUSED) | TAKEN


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda example: example["name"])
def test_each_generated_example_is_taken_or_refused_by_its_own_field(example: dict[str, Any]) -> None:
    found = outcome(example["value"])
    if example["valid"]:
        assert found is None, example["name"]
    else:
        assert found == ("invalid_request", REFUSED[example["name"]]), example["name"]


@pytest.mark.parametrize(
    ("body", "fields"),
    [
        (generated(options={"link_extract": "github"}), ["body.options.link_extract"]),
        (generated(hints={"type_hint": "website"}), ["body.hints.type_hint"]),
        (generated(hints={"type_hint": "article", "subtype": "memo"}), ["body.hints.subtype"]),
        (
            generated(hints={"subtype": "memo"}, options={"link_extract": "any"}),
            ["body.hints.subtype", "body.options.link_extract"],
        ),
        # a type that is itself wrong is named alone: the schema refuses it before any rule across two fields
        (generated(hints={"type_hint": "secret", "subtype": "memo"}), ["body.hints.type_hint"]),
        (
            generated(hints={"type_hint": "note", "subtype": "memo"}, options={"link_extract": "any"}),
            ["body.hints.subtype", "body.hints.type_hint", "body.options.link_extract"],
        ),
        (
            generated(asset_ids=["0f8fad5b-d9cb-469f-a165-70867728950e"], options={"fetch_content": False}),
            ["body.asset_ids", "body.options.fetch_content"],
        ),
    ],
)
def test_whatever_would_make_it_more_or_less_than_one_article_is_refused_by_each_field(
    body: dict[str, Any], fields: list[str]
) -> None:
    assert outcome(body) == ("invalid_request", fields)


@pytest.mark.parametrize(
    "body",
    [
        generated(),
        generated(asset_ids=[], hints={"type_hint": "article", "tags": ["记忆"], "note": "备注"}),
        generated(options={"link_extract": "none", "fetch_content": True, "archive_policy": "clean_and_raw"}),
        generated(options={"ai_policy": "remote_allowed", "read_later": True, "discovery_policy": "none"}),
        # links in the text are not items of their own: the text is kept as it came
        generated(input_text="整理自 https://a.example/x 与 https://github.com/acme/tool"),
    ],
)
def test_defaults_written_out_and_the_other_fields_are_taken(body: dict[str, Any]) -> None:
    assert outcome(body) is None


@pytest.mark.parametrize("hints", [{"subtype": "memo"}, {"type_hint": "article", "subtype": "video"}])
def test_a_subtype_without_its_type_is_refused_by_the_subtype(hints: dict[str, Any]) -> None:
    assert outcome({"source_kind": "manual", "input_text": "x", "hints": hints}) == (
        "invalid_request",
        ["body.hints.subtype"],
    )


@pytest.mark.parametrize(
    "body",
    [
        generated(generated_content={"markdown": PEM}),  # a key block alone is short once the block is taken out
        generated(generated_content={"markdown": f"笔记\n{PEM}\n结束"}),
        generated(generated_content={"title": "root Abc@123"}),
        generated(generated_content={"title": "库", "markdown": "postgres://admin:S3cr3tPass@db.internal:5432/app"}),
        generated(input_text="root Abc@123"),  # input_text is checked as before
        # a secret is named before anything else the request gets wrong (docs/32 section 5)
        generated(generated_content={"markdown": PEM}, options={"link_extract": "any"}),
        generated(generated_content={"markdown": PEM}, hints={"type_hint": "article", "subtype": "memo"}),
        {"source_kind": "manual", "input_text": "root Abc@123", "hints": {"subtype": "memo"}},
    ],
)
def test_a_short_title_or_markdown_with_a_strong_secret_is_refused_as_such(body: dict[str, Any]) -> None:
    assert len(PEM.splitlines()) > 5 and len(PEM) > 300  # no short input by its raw size
    assert outcome(body) == ("secret_in_plaintext", [])


@pytest.mark.parametrize("field", ["producer", "title"])
def test_a_body_that_does_not_parse_is_refused_by_its_field_before_the_secret_is_looked_for(field: str) -> None:
    """The order the route keeps: parse, then the secret, then the rest (as for input_text since T001)."""
    body = generated(generated_content={"markdown": PEM, field: "a\u0000b"})
    assert outcome(body) == ("invalid_request", [f"body.generated_content.{field}"])
    body["generated_content"][field] = "ab"  # that field fixed: the secret is named
    assert outcome(body) == ("secret_in_plaintext", [])


def test_a_long_markdown_is_not_held_back_by_the_rule_for_short_input() -> None:
    """Text outside the key block past 5 lines (or 300 characters): not short input, so saved (ADR-039)."""
    assert outcome(generated(generated_content={"markdown": "部署记录\n" * 6 + PEM})) is None
    assert outcome(generated(generated_content={"markdown": "x" * 301 + "\nroot Abc@123"})) is None


def test_its_item_is_an_article_titled_by_the_generated_title_whatever_the_text() -> None:
    raw = generated(input_text="第一行\nhttps://a.example/x", hints={"type_hint": "article"})
    assert kind_of(raw, None) == ("article", None)
    assert title_of(raw, raw["input_text"], None) == ARTICLE["title"]
    assert kind_of({"hints": {}}, None) == ("note", "snippet")  # text that is not generated stays a snippet
    assert title_of({"hints": {}}, "第一行\n第二行", None) == "第一行"
