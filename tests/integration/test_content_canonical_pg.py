"""A Canonical AST through PostgreSQL's jsonb (T007 slice 1, ADR-054 point 4; review R2-01): written as the content
versions are (`CAST(:ast AS jsonb)` of `json.dumps`) and read back, it is checked alike and has the same hashes, its
numbers in whatever notation jsonb gives them back."""

import copy
import json
import math
from collections.abc import Iterator
from typing import Any

import pytest
from conftest import ROOT, LiveDatabase
from sqlalchemy import Engine, text

from app.content import canonical, fidelity
from app.db import create_db_engine

FIXTURE: dict[str, Any] = json.loads((ROOT / "fixtures/canonical_article.json").read_text("utf-8"))
NUMBERS: dict[str, Any] = {
    "big": 1e20,
    "huge": 1e300,
    "largest": 1.7976931348623157e308,
    "whole": 100.0,
    "minus_zero": -0.0,
    "small": 1.5e-07,
    "tenth": 0.1,
    "long": 12345678901234567890123,
}


@pytest.fixture(scope="module")
def engine(live_db: LiveDatabase) -> Iterator[Engine]:
    made = create_db_engine(live_db.app_url, pool_size=1)
    yield made
    made.dispose()


def test_a_version_read_back_from_jsonb_is_checked_and_hashed_alike(engine: Engine) -> None:
    doc = copy.deepcopy(FIXTURE)
    numbers = {"id": "b_numbers", "type": "table", "text": "n", "attrs": {"numbers": NUMBERS, "cells": [[1.0, -0.0]]},
               "children": [], "origin": {"locator": "table"}}  # fmt: skip
    numbers["content_hash"] = canonical.block_hash(numbers)
    doc["blocks"].append(numbers)
    canonical.checked(doc)
    with engine.connect() as conn:
        back = conn.execute(text("SELECT CAST(:ast AS jsonb)"), {"ast": json.dumps(doc)}).scalar_one()
    read = back["blocks"][-1]["attrs"]["numbers"]
    # jsonb gives these back in another notation: integers, and a zero with no sign
    assert all(isinstance(read[key], int) for key in ("big", "huge", "largest"))
    assert math.copysign(1.0, read["minus_zero"]) == 1.0
    canonical.checked(back)
    assert canonical.document_hash(back) == canonical.document_hash(doc)
    assert [canonical.block_hash(b) for b in back["blocks"]] == [b["content_hash"] for b in doc["blocks"]]
    assert fidelity.frozen(back["blocks"]) == fidelity.frozen(doc["blocks"])
    assert fidelity.preserved(doc["blocks"], back["blocks"])
