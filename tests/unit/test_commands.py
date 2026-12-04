"""The slash commands' rules in the API (docs/31 §2.1): every case of contracts/vectors/command_match.json."""

import json
import time
import unicodedata
from pathlib import Path
from typing import Any

import pytest
from conftest import ROOT

from app import commands
from app.config import AppConfig
from app.main import create_app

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


@pytest.mark.parametrize("space", ["\u0085", "\ufeff"])
def test_what_separates_the_word_from_the_rest_is_one_set_on_both_sides(space: str) -> None:
    """U+0085 is space to Python only and U+FEFF to JavaScript only: both sides read both as space (command-core)."""
    assert commands.parse_command(f"/j{space}memo") == {"command": "encrypt", "unknown": False, "rest": "memo"}
    assert commands.parse_command(f"/s 向量{space}") == {"command": "search", "unknown": False, "rest": "向量"}


def test_the_app_reads_the_registry_as_it_starts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, offline_config: AppConfig
) -> None:
    """A tree without contracts/commands.json stops as the app is made, not at the first listCommands."""
    commands.registry.cache_clear()
    monkeypatch.setattr(commands, "REGISTRY_FILE", tmp_path / "missing.json")
    try:
        with pytest.raises(FileNotFoundError):
            create_app(offline_config)
    finally:
        commands.registry.cache_clear()


def test_the_package_links_the_registry_to_the_contract_file() -> None:
    """In the source tree app/contracts/commands.json is a link to the contract file (a built wheel carries the file
    itself); wherever app is imported from, the registry it reads is the contract's, byte for byte."""
    link = ROOT / "backend/app/contracts/commands.json"
    assert link.is_symlink()
    assert link.resolve() == (ROOT / "contracts/commands.json").resolve()
    assert commands.REGISTRY_FILE.read_bytes() == (ROOT / "contracts/commands.json").read_bytes()


def test_a_word_folds_by_nfkc_as_unicode_15_has_it_written_out_for_both_sides() -> None:
    """command_fold.json is the fold this Python (3.12, Unicode 15.0) computes: rewrite it with write_fold_table()."""
    assert json.loads(commands.FOLD_FILE.read_text(encoding="utf-8")) == commands.fold_table()
    # A circled j is NFKC "j", the encrypt alias: the same command as /j.
    assert commands.parse_command("/\u24d9 会议纪要") == commands.parse_command("/j 会议纪要")
    assert commands.parse_command("/\u24d9 会议纪要")["command"] == "encrypt"
    # U+A7F1 is NFKC "s" only from Unicode 17 on: unassigned in 15.0, it calls up nothing.
    assert commands.parse_command("/\ua7f1 笔记") == {"command": None, "unknown": True, "rest": "/\ua7f1 笔记"}
    # A Kangxi radical folds into the CJK ideograph a Chinese name is written with.
    assert commands.match_commands("排\u2f8f") == ["top"]


def test_a_word_longer_than_any_key_calls_up_nothing_and_the_whole_text_stays() -> None:
    long = "/9j/" + "Ab0/" * 524_287  # 2 MiB, the most a request may carry, with no space
    started = time.perf_counter()
    parsed = commands.parse_command(long)
    took = time.perf_counter() - started
    assert parsed == {"command": None, "unknown": True, "rest": long}
    assert took < 0.05, f"{took * 1000:.1f} ms"  # about 5 ms; folding the word through takes over 100
    assert commands.match_commands("discovers") == []  # one character more than the longest key
    bold = "".join(chr(0x1D41A + ord(letter) - ord("a")) for letter in "kaiyuan")  # mathematical bold letters
    assert commands.match_commands(bold) == ["open_source"]
