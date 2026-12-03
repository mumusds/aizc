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
    lines_of_a_key = "\n".join(f"{i:08d}" for i in range(200_000))  # each line its own value: none is looked for
    for tail in (" " * 200_000, "\n" * 200_000, " " + _pem(200_000), _pem(0) * 40_000, " " + _pem(lines_of_a_key)):
        started = time.perf_counter()
        detect.live_search_allowed(text + tail)
        detect.detect_mode(text + tail)
        assert time.perf_counter() - started < 5.0  # quadratic would take minutes


def _pem(body: int | str) -> str:
    return "-----BEGIN PRIVATE KEY-----" + ("A" * body if isinstance(body, int) else body) + "-----END PRIVATE KEY-----"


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


def test_a_host_is_lower_cased_in_ascii_only() -> None:
    """urlsplit lower-cases every letter by the runtime's Unicode; both sides lower-case ASCII alone, alike."""
    assert detect.host_of("https://ÉXAMPLE.de/x") == "Éxample.de"


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("https://Example.COM/x 1.2.3.4", "example.com"),
        ("https://例子.测试/x 1.2.3.4", ""),  # not a plain ASCII host name
        ("https://[notes]/p 1.2.3.4", ""),  # brackets, which urlsplit refuses unless they hold an IPv6 address
        ("https://account\uff20example.org/p 1.2.3.4", ""),  # a full-width @, which urlsplit refuses too
        ("https://node-192.0.2.1-lab.example/a", ""),  # an address found sensitive inside the host name
    ],
)
def test_a_link_leaves_its_host_in_the_label_only_as_a_plain_host_name_without_sensitive_values(
    text: str, label: str
) -> None:
    assert detect.detect_secret(text)["label"] == label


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


def test_a_word_s_edge_is_an_ascii_one() -> None:
    """A key glued to Chinese text is found (the reference's Unicode \\b misses it); one glued to ASCII is not a key."""
    assert detect.detect_secret("我的密钥是sk-abcdefghijklmnop1234")["kinds"] == ["api_key"]
    assert detect.detect_secret("中 sk-abcdefghijklmnop1234")["kinds"] == ["api_key"]
    assert detect.detect_secret("AKIA" + "A" * 16 + "中")["kinds"] == ["api_key"]
    assert detect.detect_secret("mysk-abcdefghijklmnop1234")["kinds"] == []
    assert detect.detect_secret("AKIA" + "A" * 16 + "x")["kinds"] == []


@pytest.mark.parametrize(
    ("text", "word"), [("令牌 x", "令牌"), ("密钥：a", "密钥"), ("口令 a", "口令"), ("用户名 a", "用户名")]
)
def test_a_chinese_keyword_with_something_after_it_stops_live_search(text: str, word: str) -> None:
    assert detect.live_search_allowed(text) is False
    assert detect.live_search_allowed(word) is True


def test_a_value_found_sensitive_leaves_the_label_wherever_it_appears() -> None:
    """docs/32 §4.4's hard rule: a password typed twice does not stay in clear the second time."""
    found = detect.detect_secret("password: Example42 confirm: Example42")
    assert found["kinds"] == ["credential"] and found["label"] == "confirm"


def test_a_private_key_in_a_long_text_still_counts_with_no_label() -> None:
    """docs/32 §4.3: a long text is not looked at, except for a private-key block; what else it holds is unknown."""
    pem = "-----BEGIN PRIVATE KEY-----\nMIIabc\n-----END PRIVATE KEY-----"
    for text in ("x" * 301 + "\n" + pem, "a\nb\nc\nd\ne\nf\n" + pem):
        assert detect.detect_secret(text) == {
            "short": False,
            "kinds": ["private_key"],
            "strength": "strong",
            "label": "",
            "fallback_kind": "private_key",
        }
        assert detect.detect_mode(text)["mode"] == "secret"
        assert detect.live_search_allowed(text) is False


def test_a_credential_keyword_after_a_bracket_stops_live_search() -> None:
    """The pre-trigger takes the credential rules' edge, so typing （password: x is stopped before the value is out."""
    assert detect.live_search_allowed("笔记（password: x") is False
    assert detect.live_search_allowed("笔记（password") is True


def test_only_a_whole_repository_address_is_no_email() -> None:
    assert detect.detect_secret("git@example.org: contact")["kinds"] == ["email"]
    assert detect.detect_mode("git@example.org: contact")["mode"] == "secret"
    assert detect.detect_secret("git@example.org:owner/repo")["kinds"] == []
    assert detect.detect_mode("git@example.org:owner/repo")["mode"] == "save"


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("pwd=Example42 confirm Example42", "confirm"),  # the password as the rule captured it, with no space before
        ("token=Example4242 https://Example4242.org/x", ""),  # a key's value inside a host name
        ("https://example.org/sk-abcdefghijklmnop1234/private-report.pdf", "example.org"),  # a key does not cut a link
        ("postgres://app:S3cret@db.internal/prod 备份 S3cret", "备份"),  # a connection string's password
        ("admin Example42 adminbox https://admin.example/p", "box"),  # an admin name found with a password
        ("https://docs.example.org/guide/setup?next=postgres://u:p@db/x", "docs.example.org"),  # one inside a link
        ("postgres://reader:xy@db/report note xy", "note"),  # a short password, standing as a word
        ("postgres://reader:xy@db/ readerxy", ""),  # one left standing once its user name is taken out
        ("https://docs.example/?token=Demo1234&lang=en Demo1234", "docs.example"),  # a key's value in a link's query
        ("https://example.org/?token=Demo1234&api_key=Sample5678 note Sample5678", "example.org note"),  # each field
        ("https://example.org/?token=xy&lang=en note xy", "example.org note"),  # a short value in a link's query
        ("token=build#test123 build notes", "build notes"),  # & and # end a value only in a link's query
        ("https://example.org/?token=xy note xy 192.0.2.1", "example.org note"),  # a short value ending the query
        ("https://example.org/token=xy/p note xy 192.0.2.1", "example.org note xy"),  # a path is no query
        ("https://example.org/p#token=xy note xy 192.0.2.1", "example.org note xy"),  # nor is a fragment
        ("postgres://demo:ha!@db note ha!ha!ha!", "note"),  # each short value taken out uncovers the next
        ("https://example.org/?x=1#&token=xy note xy 1.2.3.4", "example.org note xy"),  # a fragment ends the query
        (
            "https://example.org/?api_key=Demo1234&token=(v1) note copy(v1)done",
            "example.org note copy done",
        ),  # as typed
        ("[link](https://example.org/?token=Demo1234) copy Demo1234", "[link]( example.org copy"),  # and without its )
        ("[link](https://example.org/?token=Demo1234). copy Demo1234", "[link]( example.org copy"),  # or ).
        ("see https://example.org/?token=Demo1234, copy Demo1234 1.2.3.4", "see example.org copy"),  # or a comma
        ("https://example.org/?token=(Demo1234) note (Demo1234) 1.2.3.4", "example.org note"),  # brackets of its own
        ("**[link](https://example.org/?token=Demo1234)**. copy Demo1234", "**[link]( example.org copy"),  # bold markup
        ("[link](https://example.org/?token=!!!!!!!!). copy !!!!!!!!", "[link]( example.org copy"),  # marks only
        ("https://example.org/?token=\U0001f33bDemo1)x note \U0001f33bDemo1 1.2.3.4", "example.org note"),  # wide chars
        ("postgres://demo:abc…@db " + "x" * 195 + " abcd along", "x" * 195),  # the cut's … completing a password
        ("postgres://reader:xy@db/ " + "a" * 196 + " xylophone", "a" * 196 + " …"),  # a cut that leaves a short value
        ("postgres://reader:xy@db/report xylophone https://xy.example/", "xylophone"),  # in a host's name, not words
        ("postgres://demo:\u212aeys@db/ https://keys.example/", "keys.example"),  # a host is compared in ASCII case
        (
            "postgres://\U0001f33b\U0001f33b:pw@db/ note \U0001f33b\U0001f33b",
            "note \U0001f33b\U0001f33b",
        ),  # a 2-character user
        ("账号 zhangsan 密码 Qw7#pLz2 公司 VPN zhangsan", "公司 VPN"),  # a user name
        ("https://u:pw@db.example/x", ""),  # a link that is a connection string leaves no host
        ("root Abc@12345 note Abc@12345", "note"),  # the password after an admin name
        ("username zhangsan Abc@1234 again Abc@1234", "again"),  # the password after a user name
        ("https://example.com/u user: zhangsan zhangsan.example", "example.com"),  # a user name beside a link
        ("账号 ab 密码 Qw7#pLz2 table", "table"),  # a name of two letters is not taken out of words
    ],
)
def test_the_values_the_rules_captured_leave_the_label(text: str, label: str) -> None:
    assert detect.detect_secret(text)["label"] == label


def test_a_private_key_s_lines_are_no_values_even_when_a_credential_spans_the_block() -> None:
    """The password rule may reach over a blanked private key; the key's lines stay out of the values."""
    pem = "-----BEGIN PRIVATE KEY-----\n" + "\n".join(f"line{i:04d}" for i in range(5)) + "\n-----END PRIVATE KEY-----"
    found = detect.detect_secret(f"password {pem} Abc@1234 line0001 note")
    assert found["kinds"] == ["private_key", "credential"] and found["label"] == "line0001 note"


@pytest.mark.parametrize("text", ["access_key: abc", "secret-key=x", "ACCESS-KEY：a"])
def test_every_key_name_the_key_rule_knows_stops_live_search(text: str) -> None:
    assert detect.live_search_allowed(text) is False


def test_an_address_inside_a_link_s_host_is_found_and_the_host_left_out() -> None:
    for text in ("https://node-192.0.2.1:443/x", "https://node-192.0.2.1-lab.example/a"):
        found = detect.detect_secret(text)
        assert (found["kinds"], found["strength"], found["label"]) == (["ip"], "weak", ""), text
        assert detect.detect_mode(text)["mode"] == "secret"


def test_a_key_field_with_a_prefix_stops_live_search_from_its_first_character() -> None:
    """service_token= is a key's name to the key rule; live search stops as soon as a value begins."""
    value = "service_token=Demo1234"
    assert detect.detect_secret(value)["kinds"] == ["api_key"]
    assert detect.live_search_allowed("service_token=") is True  # no value yet
    for end in range(len("service_token=") + 1, len(value) + 1):
        assert detect.live_search_allowed(value[:end]) is False, value[:end]


@pytest.mark.parametrize(
    ("text", "allowed"),
    [
        ("https://example.org/?service_token=abc", False),  # a key field inside a link, as the key rule reads links
        ("https://example.org/?service_token", True),
        ("tiktoken usage", True),  # a key's name inside a word needs the mark the key rule needs
        ("token abc", False),  # a key's name standing alone needs none
        ("https://github.com/login/oauth", True),
    ],
)
def test_key_fields_stop_live_search_where_the_key_rule_would_find_them(text: str, allowed: bool) -> None:
    assert detect.live_search_allowed(text) is allowed


@pytest.mark.parametrize("name", ["root", "admin", "administrator", "sa", "ubuntu", "postgres", "mysql"])
def test_every_usual_admin_name_stops_live_search_once_a_password_begins(name: str) -> None:
    """The pre-trigger knows the admin names the credential rule knows: from a password's first character on."""
    password = "Ab12cd34"
    assert detect.detect_secret(f"{name} {password}")["strength"] == "strong"
    for end in range(1, len(password) + 1):
        assert detect.live_search_allowed(f"{name} {password[:end]}") is False, password[:end]
    assert detect.live_search_allowed(f"{name} 怎么备份") is True
