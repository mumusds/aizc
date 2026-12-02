"""If-Match names a revision as an entity tag or bare; nothing else matches (T020)."""

import pytest

from app import precondition
from app.errors import ApiError


@pytest.mark.parametrize(
    ("value", "revision"), [('"3"', 3), ("3", 3), (' "12" ', 12), ('\t"5"\t', 5), ("9223372036854775807", 2**63 - 1)]
)
def test_a_revision_named_as_an_entity_tag_or_bare(value: str, revision: int) -> None:
    assert precondition.named_revision(value) == revision
    precondition.require(value, revision)


@pytest.mark.parametrize(
    "value",
    ["*", 'W/"3"', '"3", "4"', '"3', '3"', '""', "", '"03"', "0", "-3", "3.0", "three", "\u00a03", '"3"\u2003', "\n3"],
)
def test_anything_else_names_no_revision_and_never_matches(value: str) -> None:
    assert precondition.named_revision(value) is None
    with pytest.raises(ApiError) as refused:
        precondition.require(value, 3)
    assert (refused.value.status, refused.value.code) == (412, "precondition_failed")


def test_another_revision_is_412() -> None:
    with pytest.raises(ApiError) as refused:
        precondition.require('"2"', 3)
    assert refused.value.status == 412
