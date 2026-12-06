"""G5 (ADR-036 point 12): a real model answers one call with synthetic text through the production adapter, not the
fake, and its run records the model, its usage and its cost. It runs only as tests/conftest.py and tests/live_model.py
allow: with --run-live, TECHVAULT_RUN_LIVE_TESTS=1, the human-signed billing approval and the model and its money
named (scripts/run_gates.py --gates G5). The evaluation set itself (docs/19) is the human's, for T099 (ADR-025)."""

import os
from collections.abc import Callable

from conftest import Account, LiveDatabase
from live_model import check, exercise, model_from

from app.config import AppConfig


def test_a_real_model_answers_through_the_production_adapter(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account]
) -> None:
    model = model_from(os.environ)
    check(exercise(live_db, live_config, make_account(), model), model)
