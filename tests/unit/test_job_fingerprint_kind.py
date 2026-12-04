"""The queue's fingerprint field kind (ADR-036 point 6): 64 lowercase hex digits, a SHA-256, and nothing else."""

import pytest

from app import jobs

jobs.register(jobs.JobType("test_fingerprint", {"version": "hex64"}, required=frozenset({"version"})))
DIGEST = "0123456789abcdef" * 4


def test_a_fingerprint_is_stored_as_it_is() -> None:
    assert jobs.check_payload("test_fingerprint", {"version": DIGEST}) == {"version": DIGEST}


@pytest.mark.parametrize(
    "value",
    [DIGEST.upper(), DIGEST[:-1], DIGEST + "0", DIGEST + "\n", "g" * 64, DIGEST.encode(), 1, None, [DIGEST]],
    ids=["upper case", "63", "65", "a trailing newline", "not hex", "bytes", "a number", "null", "a list"],
)
def test_anything_else_is_refused(value: object) -> None:
    with pytest.raises(jobs.BadJob):
        jobs.check_payload("test_fingerprint", {"version": value})
