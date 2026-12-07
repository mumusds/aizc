"""G5 passes only on the evaluation set the human provides and signs, with its automatic metrics and the human's own
look at the actual output (ADR-025; docs/19, docs/18 section 5, docs/36 section 7). The release ADR of T099 names
that set and how it is run; until then there is none here, so G5 fails on this rather than passing on the production
adapter's one call (test_live_model.py) alone."""

import pytest


def test_the_signed_evaluation_set_meets_its_targets() -> None:
    pytest.fail("no human-signed evaluation set yet (ADR-025, T099): G5 does not pass on the adapter's check alone")
