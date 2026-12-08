"""A mixed input's #tags and note (ADR-044 point 1): every case of contracts/vectors/intent_split.json (which
validation/reference.py's parse_intent passes too), and in linear time."""

import json
import time
from typing import Any

import pytest
from conftest import ROOT

from app import intent

CASES: list[dict[str, Any]] = json.loads((ROOT / "contracts/vectors/intent_split.json").read_text("utf-8"))["cases"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: repr(case["input"]))
def test_the_input_splits_as_the_vector_says(case: dict[str, Any]) -> None:
    said = intent.split(case["input"])
    assert (list(said.tags), said.note) == (case["explicit_tags"], case["user_note"])


@pytest.mark.parametrize(
    ("text", "tags", "note"),
    [
        ("#aihttps://e.org/x 笔记", ["ai"], "笔记"),  # a tag ends where a link starts
        ("看 https://e.org/x#tag 与 #ok", ["ok"], "看  与"),  # a link's fragment is no tag
        ("(https://e.org/x)#ok 读", ["ok"], "() 读"),  # the parenthesis the link is in closes it, then a tag
        ("前 #a\r\n后", ["a"], "前 \r\n后"),
        ("#a\r\n正文", ["a"], "正文"),  # one line break, a Windows one too, goes with the run that starts the text
        ("#a\n\n正文", ["a"], "\n正文"),
    ],
)
def test_tags_are_found_outside_links_and_the_rest_is_kept(text: str, tags: list[str], note: str) -> None:
    said = intent.split(text)
    assert (list(said.tags), said.note) == (tags, note)


def test_the_tags_of_a_save_are_its_text_s_then_its_request_s_each_once() -> None:
    assert intent.tags_of("#Rust 看 #ai https://e.org/a #AI", ["ai", "向量", "  ", "RUST"]) == ["Rust", "ai", "向量"]
    assert intent.tags_of(None, ["向量"]) == ["向量"]  # no text: the request's only
    assert intent.tags_of("没有标签", []) == []


@pytest.mark.parametrize(
    "text",
    [
        "#" + "a" * 2_000_000,  # one run far longer than a tag
        "#a " * 700_000,  # many tags written again
        "a#" * 1_000_000,  # many a "#" that starts none
        " ".join(f"https://e.org/{i}#{i}" for i in range(100_000)),  # many links, each with a fragment
    ],
)
def test_a_long_text_splits_in_linear_time(text: str) -> None:
    started = time.perf_counter()
    intent.split(text)
    assert time.perf_counter() - started < 3.0
