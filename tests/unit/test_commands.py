"""The slash commands' rules in the API (docs/31 §2.1): every case of contracts/vectors/command_match.json."""

import json
import unicodedata
from typing import Any

import pytest
from conftest import ROOT

from app import commands

VECTORS: dict[str, Any] = json.loads((ROOT / "contracts/vectors/command_match.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", VECTORS["match"], ids=lambda case: repr(case["token"]))
def test_a_command_word_calls_up_the_commands_of_the_vector(case: dict[str, Any]) -> None:
    assert commands.match_commands(case["token"]) == case["expect"]


@pytest.mark.parametrize("case", VECTORS["parse"], ids=lambda case: repr(case["input"]))
def test_submitted_input_parses_as_the_vector_says(case: dict[str, Any]) -> None:
    expected = {"command": case["command"], "unknown": case["unknown"], "rest": case["rest"]}
    assert commands.parse_command(case["input"]) == expected


def test_the_registry_is_the_contract_file_and_each_key_belongs_to_one_command() -> None:
    registry = commands.registry()
    assert registry == json.loads((ROOT / "contracts/commands.json").read_text(encoding="utf-8"))
    every_key = [key for command in registry["commands"] for key in commands.keys(command)]
    assert len(every_key) == len(set(every_key)), "a key that two commands share"
    # The keys are what a normalised command word is compared with: they are normalised already.
    assert all(key == unicodedata.normalize("NFKC", key).lower() for key in every_key)


def test_a_full_width_or_upper_case_word_is_normalised_before_matching() -> None:
    assert commands.match_commands("\uff2b\uff39") == ["open_source"]  # full-width K and Y, NFKC
    assert commands.match_commands("Repo") == ["open_source"]


def test_what_follows_the_command_word_is_trimmed_at_both_ends() -> None:
    assert commands.parse_command("/s  向量数据库 \n") == {"command": "search", "unknown": False, "rest": "向量数据库"}
