"""A mixed input's #tags and note (ADR-044 point 1): every case of contracts/vectors/intent_split.json (which
validation/reference.py's parse_intent passes too), and in linear time."""

import json
import time
from collections.abc import Callable
from typing import Any

import pytest
from conftest import ROOT

from app import intent

CASES: list[dict[str, Any]] = json.loads((ROOT / "contracts/vectors/intent_split.json").read_text("utf-8"))["cases"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: repr(case["input"]))
def test_the_input_splits_as_the_vector_says(case: dict[str, Any]) -> None:
    said = intent.split(case["input"])
    assert (list(said.tags), said.note) == (case["explicit_tags"], case["user_note"])
    assert list(intent.urls(case["input"])) == case["resource_urls"]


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


def _took(text: str) -> float:
    started = time.perf_counter()
    intent.split(text)
    intent.urls(text)
    return time.perf_counter() - started


@pytest.mark.parametrize(
    "written",
    [
        lambda n: "#" + "a" * (4 * n),  # one run far longer than a tag
        lambda n: "#a " * (7 * n // 5),  # many tags written again
        lambda n: "a#" * (2 * n),  # many a "#" that starts none
        lambda n: " ".join(f"https://e.org/{i}#{i}" for i in range(n // 5)),  # many links, each with a fragment
    ],
)
def test_a_long_text_splits_in_linear_time(written: Callable[[int], str]) -> None:
    """Four times the text takes less than eight times as long (in quadratic time it would be sixteen): a ratio on
    one machine, whatever its speed, where a fixed number of seconds failed on a slower CI runner. The longer text is
    as long as before (500 000 times the unit); each is timed more than once, the fastest run counted."""
    short, long = written(125_000), written(500_000)
    assert min(_took(long) for _ in range(2)) < 8 * min(_took(short) for _ in range(3))


def test_no_key_is_made_of_a_run_longer_than_a_tag(monkeypatch: pytest.MonkeyPatch) -> None:
    """NFKC can make a run many times longer (U+FDFA is 18 characters): a run too long for a tag is left as it is."""
    keyed: list[str] = []
    made = intent.key

    def key(name: str) -> str:
        keyed.append(name)
        return made(name)

    monkeypatch.setattr(intent, "key", key)
    long = "\ufdfa" * (intent.TAG_MAX + 1)
    said = intent.split(f"#{long} #ok")
    assert (said.tags, said.note, keyed) == (("ok",), f"#{long}", ["ok"])
