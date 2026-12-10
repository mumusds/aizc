"""An uploaded file's text as blocks in the parsing child (T033, ADR-083 point 3; app.content.convert), called here
directly: the bounds and the text it reads."""

from collections.abc import Callable
from typing import Any

import pytest

from app.content import convert
from app.content.canonical import LIMIT, MAX_BLOCKS, Invalid


def test_a_text_file_past_the_blocks_bound_is_refused_before_its_blocks_are_numbered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It stops at the bound, before it numbers what it made (a 25 MiB file of short lines would be millions)."""

    def numbered(blocks: list[dict[str, Any]]) -> None:
        raise AssertionError(f"{len(blocks)} blocks made before the bound was found")

    monkeypatch.setattr(convert, "numbered", numbered)
    with pytest.raises(Invalid) as refused:
        convert.text_file(b"x\n" * (MAX_BLOCKS + 1))
    assert refused.value.code == LIMIT


def test_a_text_file_s_nul_is_left_out() -> None:
    assert [block["text"] for block in convert.text_file(b"a\x00b\n")["blocks"]] == ["ab"]


@pytest.mark.parametrize("entry", [convert.markdown_file, convert.html_file, convert.text_file])
def test_a_file_that_is_not_utf_8_is_unreadable(entry: Callable[[bytes], dict[str, Any]]) -> None:
    with pytest.raises(Invalid) as refused:
        entry(b"caf\xe9")
    assert refused.value.code == convert.UNREADABLE
