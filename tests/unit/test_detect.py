"""What typed text is (docs/31 §3 and §4): every case of contracts/vectors/secret_detect.json and mode_detect.json, as
command-core's tests run them too."""

import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from conftest import ROOT

from app import detect

MODE: list[dict[str, Any]] = json.loads((ROOT / "contracts/vectors/mode_detect.json").read_text("utf-8"))["cases"]
SECRET: dict[str, Any] = json.loads((ROOT / "contracts/vectors/secret_detect.json").read_text("utf-8"))


@pytest.mark.parametrize("case", MODE, ids=lambda case: repr(case["input"])[:60])
def test_the_mode_is_the_vector_s(case: dict[str, Any]) -> None:
    got = detect.detect_mode(
        case["input"],
        has_files=case.get("has_files", False),
        auto_encrypt_weak=case.get("auto_encrypt_weak", "encrypt"),
        short_text_enter=case.get("short_text_enter", "search"),
    )
    assert got == {
        "mode": case["mode"],
        "command": case.get("command"),
        "prompt_encrypt": case.get("prompt_encrypt", False),
    }


@pytest.mark.parametrize("case", SECRET["detect"], ids=lambda case: repr(case["input"])[:60])
def test_the_secret_is_the_vector_s(case: dict[str, Any]) -> None:
    got = detect.detect_secret(case["input"])
    assert got["strength"] == case["strength"]
    assert got["kinds"] == case["kinds"]  # in the order found
    assert got["label"] == case["label"]
    assert got["fallback_kind"] == case["fallback_kind"]


@pytest.mark.parametrize("case", SECRET["detect"], ids=lambda case: repr(case["input"])[:60])
def test_a_label_never_holds_what_was_found_sensitive(case: dict[str, Any]) -> None:
    """The label is kept in clear and searched: no sensitive part of any vector may be in it."""
    label = detect.detect_secret(case["input"])["label"]
    for part in ("Abc@123", "Xy#98765", "abcd1234", "123456", "S3cret", "pw123456", "1.2.3.4", "192.168.1.10",
                 "8.8.8.8", "name@example.com", "zhangsan", "sk-abc", "ghp_", "AKIA", "PRIVATE KEY"):  # fmt: skip
        assert part not in label


@pytest.mark.parametrize("case", SECRET["live_search"], ids=lambda case: repr(case["input"])[:60])
def test_live_search_is_allowed_as_the_vector_says(case: dict[str, Any]) -> None:
    assert detect.live_search_allowed(case["input"], case.get("command")) is case["allowed"]


@pytest.mark.parametrize("space", ["\u0085", "﻿", "　"])
def test_space_is_the_one_set_on_both_sides(space: str) -> None:
    """U+0085 is space to Python only, U+FEFF to JavaScript only: both sides read both as space (command-core)."""
    assert detect.detect_secret(f"root{space}Abc@123")["strength"] == "strong"
    assert detect.detect_mode(f"什么是向量数据库\uff1f{space}")["mode"] == "ask"


HOSTS = {
    "https://User:pw@Example.COM:8443/a?b#c": "example.com",
    "https://[2001:db8::1]:443/x": "2001:db8::1",
    "https://[fe80::1%eTH0]/x": "fe80::1%eTH0",
    "https://例子.测试/路径": "例子.测试",
    "https://ÉXAMPLE.de": "éxample.de",
    "https://a:b:c/d": "a",
    "https://a@b@c.org:1": "c.org",
    "http://": "",
    "http://:80/x": "",
    "https://x.org#y@z": "x.org",
}


@pytest.mark.parametrize(("url", "host"), HOSTS.items())
def test_a_link_s_host_is_read_by_hand_as_urlsplit_reads_it(url: str, host: str) -> None:
    """command-core reads the same hosts (a browser's URL would give punycode, and refuse some)."""
    assert detect.host_of(url) == host
    assert (urlsplit(url).hostname or "") == host


@pytest.mark.parametrize("text", ["password", "账号", "pwd :", "admin", "token="])
def test_a_long_run_of_space_is_crossed_once(text: str) -> None:
    """A credential's keyword followed by a long run of space, a long private key or many small ones: linear time."""
    for tail in (" " * 200_000, "\n" * 200_000, " " + _pem(200_000), _pem(0) * 40_000):
        started = time.perf_counter()
        detect.live_search_allowed(text + tail)
        detect.detect_mode(text + tail)
        assert time.perf_counter() - started < 5.0  # quadratic would take minutes


def _pem(size: int) -> str:
    return "-----BEGIN PRIVATE KEY-----" + "A" * size + "-----END PRIVATE KEY-----"


@pytest.mark.parametrize(
    ("text", "kinds"),
    [
        ("pa\u017fsword Abc@123", []),  # U+017F, long s
        ("adm\u0131n Abc@123", []),  # U+0131, dotless i
        ("to\u212aen: abcdefgh12", []),  # U+212A, Kelvin sign
        ("PASSWORD Abc@123", ["credential"]),
        ("ADMIN Abc@123", ["credential"]),
        ("ToKeN: abcdefgh12", ["api_key"]),
    ],
)
def test_only_ascii_letters_match_in_either_case(text: str, kinds: list[str]) -> None:
    """Long s, dotless i and the Kelvin sign are no keyword's letters, as in command-core (a case-insensitive flag
    reads them apart)."""
    assert detect.detect_secret(text)["kinds"] == kinds


def test_an_ip_address_s_digits_are_ascii() -> None:
    for address in ("192.168.1.1", "10.0.0.1"):
        arabic_indic = "".join(chr(0x660 + int(c)) if c.isdigit() else c for c in address)
        assert detect.detect_secret(arabic_indic)["kinds"] == [], address
    assert detect.detect_secret("\u0663" + "192.168.1.1")["kinds"] == ["ip"]


def test_lengths_count_characters() -> None:
    """120 emoji are short, 121 are not; a label is cut at 200 characters (command-core counts the same)."""
    assert detect.detect_mode("😀" * 120)["mode"] == "search"
    assert detect.detect_mode("😀" * 121)["mode"] == "save"
    label = detect.detect_secret(f"{'😀' * 150} 1.2.3.4 {'😀' * 100}")["label"]
    assert len(label) == 200
    assert label.endswith("…")


def test_a_link_s_host_stays_as_written_in_the_label() -> None:
    assert detect.detect_secret("https://例子.测试/x 1.2.3.4")["label"] == "例子.测试"


def test_the_package_links_the_limits_to_the_contract_file() -> None:
    """In the source tree app/contracts/enums.json is a link to the contract file (a built wheel carries the file)."""
    linked = Path(detect.__file__).with_name("contracts") / "enums.json"
    assert linked.is_symlink()
    assert linked.read_bytes() == (ROOT / "contracts/enums.json").read_bytes()
    assert json.loads(linked.read_text("utf-8"))["limits"] == detect.LIMITS


def test_short_is_at_most_five_lines_and_300_characters() -> None:
    """secret_short_max_lines and secret_short_max_chars: at the limit the text is looked at, past it not."""
    assert detect.detect_secret("a\nb\nc\nd\n1.2.3.4")["kinds"] == ["ip"]
    assert detect.detect_secret("a\nb\nc\nd\ne\n1.2.3.4")["short"] is False
    assert detect.detect_secret("x" * 292 + " 1.2.3.4")["kinds"] == ["ip"]  # 300 characters
    assert detect.detect_secret("x" * 293 + " 1.2.3.4")["short"] is False


def test_lines_break_where_python_s_splitlines_breaks_them() -> None:
    """U+001C to U+001E break lines (as \\n does); U+001F is space but breaks none: command-core splits alike."""
    assert detect.detect_secret("a\x1cb\x1dc\x1ed\x1ce\x1c1.2.3.4")["short"] is False
    assert detect.detect_mode("a\x1cb")["mode"] == "save"
    assert detect.detect_mode("a\x1fb")["mode"] == "search"


def test_spans_that_overlap_are_blanked_once() -> None:
    """A user name found twice (with a link, and as a credential's part) leaves the link's host where it was."""
    assert detect.detect_secret("user: admin https://example.com/x")["label"] == "example.com"


def test_what_one_key_pattern_found_the_next_does_not_see() -> None:
    """The sk- key is taken out before "token:" is looked for, so "token" stays in the label."""
    assert detect.detect_secret("token: sk-abcdefghijklmnop1234")["label"] == "token"


def test_a_word_s_edge_is_unicode_as_the_reference_s_backslash_b() -> None:
    """A key glued to a Chinese character is inside a word, as Python's \\b reads it; a space makes it a word."""
    assert detect.detect_secret("中sk-abcdefghijklmnop1234")["kinds"] == []
    assert detect.detect_secret("中 sk-abcdefghijklmnop1234")["kinds"] == ["api_key"]
    assert detect.detect_secret("AKIA" + "A" * 16 + "中")["kinds"] == []


@pytest.mark.parametrize(
    ("text", "word"), [("令牌 x", "令牌"), ("密钥：a", "密钥"), ("口令 a", "口令"), ("用户名 a", "用户名")]
)
def test_a_chinese_keyword_with_something_after_it_stops_live_search(text: str, word: str) -> None:
    assert detect.live_search_allowed(text) is False
    assert detect.live_search_allowed(word) is True
