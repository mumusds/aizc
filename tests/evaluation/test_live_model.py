"""G5 (ADR-036 point 12): a real model answers one call with synthetic text through the production adapter, not the
fake, and its run records the model, its usage and its cost; what it came to is kept in reports/runtime/g5/. It runs
only as tests/conftest.py and tests/live_model.py allow, checked again here before the call: with --run-live, no
--showlocals, TECHVAULT_RUN_LIVE_TESTS=1, the model and its money named and the human-signed billing approval valid
on origin's main (scripts/run_gates.py --gates G5)."""

import os
from collections.abc import Callable

import pytest
from conftest import Account, LiveDatabase
from live_model import Env, check, exercise, model_from, record, refusal_for

from app.config import AppConfig


def test_a_real_model_answers_through_the_production_adapter(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account], request: pytest.FixtureRequest
) -> None:
    reason = refusal_for(request.config)  # again, whatever the collection decided
    if reason is not None:
        pytest.fail(reason)
    model = model_from(Env(os.environ))
    seen = exercise(live_db, live_config, make_account(), model)
    record(seen, model)  # kept whatever the check finds, a call that failed included: it was made
    check(seen, model)
