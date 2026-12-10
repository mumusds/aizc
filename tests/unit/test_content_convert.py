"""An uploaded file's text as blocks in the parsing child (T033, ADR-083 point 3; app.content.convert), called here
directly: the bounds and the text it reads."""

import io
import zipfile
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


def archive(entries: dict[str, bytes], method: int = zipfile.ZIP_STORED) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", method) as made:
        for name, data in entries.items():
            made.writestr(name, data)
    return out.getvalue()


def refused(data: bytes) -> bool:
    try:
        convert.zip_checked(data)
    except Invalid as wrong:
        assert wrong.code == convert.UNREADABLE
        return True
    return False


def test_a_zip_s_entries_are_counted_up_to_the_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(convert, "ZIP_ENTRIES_MAX", 3)
    assert not refused(archive({f"{n}.xml": b"" for n in range(3)}))
    assert refused(archive({f"{n}.xml": b"" for n in range(4)}))


def test_a_zip_s_entries_inflate_to_the_bound_in_all(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(convert, "ZIP_TOTAL_MAX", 10)
    assert not refused(archive({"a": b"12345", "b": b"67890"}))
    assert refused(archive({"a": b"12345", "b": b"678901"}))


def test_an_entry_inflates_to_the_ratio_and_no_more() -> None:
    """Its size against its compressed size, as the central directory gives both: an entry stored as it is (1 to 1)
    is under it; 100 KiB of zeros deflate far past it."""
    assert not refused(archive({"word/document.xml": b"<w:document/>" * 100}))
    assert refused(archive({"zeros.bin": bytes(100 * 1024)}, zipfile.ZIP_DEFLATED))


@pytest.mark.parametrize(
    "name", ["../a.xml", "word/../../a.xml", "/a.xml", "\\a.xml", "word\\..\\a.xml", "C:/a.xml", "c:a"]
)
def test_an_entry_named_outside_the_file_is_refused(name: str) -> None:
    assert refused(archive({name: b"<x/>"}))


@pytest.mark.parametrize("name", ["word/document.xml", "word/..x.xml", "a..b/c.xml"])
def test_an_entry_named_inside_it_is_taken(name: str) -> None:
    assert not refused(archive({name: b"<x/>"}))


def test_what_is_not_a_zip_is_unreadable() -> None:
    assert refused(b"PK\x03\x04 not a zip")


@pytest.mark.parametrize(
    ("lines", "joined"),
    [
        (["中文第一行", "第二行"], "中文第一行第二行"),  # CJK meets CJK directly
        (["English line", "goes on"], "English line goes on"),
        (["中文", "English"], "中文 English"),
        (["English", "中文"], "English 中文"),
        (["句子，", "接着"], "句子，接着"),  # full-width punctuation is CJK too
        (["かな", "カナ", "한글"], "かなカナ한글"),
        (["  padded  ", "", "   ", "end"], "padded end"),
    ],
)
def test_a_paragraph_s_lines_meet_directly_between_cjk_and_with_a_space_otherwise(
    lines: list[str], joined: str
) -> None:
    assert convert.joined(lines) == joined


def test_a_page_s_paragraphs_are_split_at_blank_lines() -> None:
    page = "one\r\ntwo\n\nthree\n \t \nfour\rfive\n\n\n"
    assert convert.paragraphs(page) == ["one two", "three", "four five"]
