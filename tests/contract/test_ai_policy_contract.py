"""The backend's copy of the factory ai_policy defaults equals contracts/enums.json (D06: one source of truth)."""

import json

from conftest import ROOT

from app.ai.policy import FACTORY_DEFAULTS, STRICTNESS


def test_factory_defaults_match_the_contract() -> None:
    enums = json.loads((ROOT / "contracts/enums.json").read_text(encoding="utf-8"))
    assert dict(FACTORY_DEFAULTS) == enums["default_ai_policy_by_type"]
    assert set(STRICTNESS) == set(enums["ai_policies"]) - {"inherit"}
