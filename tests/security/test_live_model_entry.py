"""G5's entry (tests/live_model.py, ADR-036 point 12), checked without a real model or any cost: a run that collects
tests/evaluation stops before any test unless everything that allows a real model is there, and what it says names
no value given; an unsigned approval does not count; and the G5 test's own steps, pointed at a local https recording
endpoint, take the production adapter (not the fake) over the network, with the key as the Authorization header, and
its check fails for a call that did not."""

import dataclasses
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from conftest import ROOT, Account, LiveDatabase
from live_model import ENV, PAYLOAD, SWITCH, LiveModel, Seen, approved, check, exercise, refusal
from pydantic import SecretStr
from test_egress_keys import KEY, address, authorizations, models_test, secret
from test_outbound import Recorder, allow, certificate, dns  # noqa: F401  (fixtures, asked for by name)

from app.config import AppConfig

# A reply with usage, as a provider gives it: the run is settled at the entry's prices.
REPLY = json.dumps(
    {
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
        "usage": {"prompt_tokens": 9, "completion_tokens": 1},
    }
).encode()
GIVEN = {  # the model and its money, named
    ENV["base_url"]: "https://models.example.com/v1",
    ENV["model_name"]: "m-g5",
    ENV["api_key"]: "sk-synthetic-g5-key",
    ENV["input_price"]: "0.15",
    ENV["output_price"]: "0.6",
    ENV["daily_budget"]: "0.05",
}


@pytest.fixture
def endpoint(request: pytest.FixtureRequest) -> Iterator[Recorder]:
    """A recording https endpoint for models.test, at 127.0.0.1, answering with usage."""
    recorder = Recorder("127.0.0.1", body=REPLY).tls(*models_test(request)).start()
    yield recorder
    recorder.close()


def test_refusal_says_what_is_missing_and_never_quotes_a_value() -> None:
    """Each thing that allows a real model, missing, is a refusal; all of them there, none. No refusal quotes a value
    given (the key least of all)."""
    yes, no = (lambda: True), (lambda: False)
    full = {SWITCH: "1", **GIVEN}
    cases: list[tuple[bool, dict[str, str], Callable[[], bool], str]] = [
        (False, full, yes, "--run-live"),
        (True, {**full, SWITCH: ""}, yes, SWITCH),
        (True, {**full, SWITCH: "true"}, yes, SWITCH),
        (True, full, no, "extra_billable_test_api_calls"),
        *[(True, {k: v for k, v in full.items() if k != name}, yes, name) for name in ENV.values()],
        (True, {**full, ENV["base_url"]: "http://models.example.com/v1"}, yes, "https"),
        (True, {**full, ENV["input_price"]: "free"}, yes, ENV["input_price"]),
        (True, {**full, ENV["output_price"]: "0"}, yes, ENV["output_price"]),
        (True, {**full, ENV["daily_budget"]: "-1"}, yes, ENV["daily_budget"]),
        (True, {**full, ENV["daily_budget"]: "NaN"}, yes, ENV["daily_budget"]),
    ]
    for run_live, env, is_approved, named in cases:
        reason = refusal(run_live, env, is_approved)
        assert reason is not None and named in reason, (named, reason)
        assert not any(value in reason for value in GIVEN.values()), reason
    assert refusal(True, full, yes) is None


def test_an_approval_not_signed_does_not_count(tmp_path: Path) -> None:
    """extra_billable_test_api_calls set to true in a commit nobody signed is not an approval (ADR-018): checked as
    scripts/approvals.py checks it, not read off the file."""
    (tmp_path / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "approvals.py", tmp_path / "scripts" / "approvals.py")
    shutil.copytree(ROOT / ".ai", tmp_path / ".ai")
    approvals = json.loads((tmp_path / ".ai" / "approvals.json").read_text(encoding="utf-8"))
    (tmp_path / ".ai" / "approvals.json").write_text(
        json.dumps({**approvals, "extra_billable_test_api_calls": True}), encoding="utf-8"
    )
    git = ["git", "-C", str(tmp_path), "-c", "user.name=agent", "-c", "user.email=agent@example.invalid"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "approve billing"], check=True)
    assert approved(tmp_path) is False


@pytest.mark.parametrize(
    ("args", "env", "named"),
    [([], {}, "--run-live"), (["--run-live"], {}, SWITCH), (["--run-live"], {SWITCH: "0"}, SWITCH)],
)
def test_a_run_that_collects_tests_evaluation_stops_before_any_test(
    args: list[str], env: dict[str, str], named: str
) -> None:
    """pytest tests/evaluation, without what allows a real model, ends as a usage error (exit 4) before any test
    starts, saying what is missing; the model's values given are never printed."""
    clean = {k: v for k, v in os.environ.items() if k != SWITCH and k not in ENV.values()}
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/evaluation", "-q", "-p", "no:cacheprovider", *args],
        cwd=ROOT,
        env={**clean, **GIVEN, **env},
        capture_output=True,
        text=True,
        timeout=120,
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode == pytest.ExitCode.USAGE_ERROR, output
    assert named in output and "passed" not in output and "failed" not in output, output
    assert not any(value in output for value in GIVEN.values()), output


def local(endpoint: Recorder) -> LiveModel:
    return LiveModel(
        base_url=address(endpoint),
        model_name="m-g5",
        api_key=SecretStr(KEY),
        input_price=Decimal("1"),
        output_price=Decimal("2"),
        daily_budget=Decimal("0.01"),
    )


def ran(live_config: AppConfig, live_db: LiveDatabase, account: Account, endpoint: Recorder, trust: Path) -> Seen:
    config = live_config.model_copy(update={"secret_key": secret(), "egress_test_allow": allow(endpoint)})
    return exercise(live_db, config, account, local(endpoint), trust=trust)


def remote_switch(live_db: LiveDatabase) -> Any:
    with live_db.admin() as su:
        row = su.execute("SELECT value FROM instance_settings WHERE key = 'allow_remote_providers'").fetchone()
    return None if row is None else row[0]


def test_the_g5_steps_take_the_production_adapter_over_the_network(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account], endpoint: Recorder,
    request: pytest.FixtureRequest,
) -> None:  # fmt: skip
    """Pointed at a local https endpoint, the G5 test's steps save the entry through setAISettings and call it through
    the egress: one request, by the production adapter, with the key as the Authorization header, the entry's model
    and the synthetic text only; the check passes. The instance switch they turn on is put back as it was."""
    before = remote_switch(live_db)
    seen = ran(live_config, live_db, make_account(), endpoint, models_test(request)[0])
    check(seen, local(endpoint))
    assert [path for path, _ in endpoint.requests] == ["/v1/chat/completions"]
    assert authorizations(endpoint) == [[f"Bearer {KEY}"]]
    sent = json.loads(endpoint.requests[0][1])
    assert sent["model"] == "m-g5" and sent["messages"] == PAYLOAD["messages"]
    assert remote_switch(live_db) == before


def test_the_g5_check_fails_for_a_call_that_did_not_go_through_the_production_adapter(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account], endpoint: Recorder,
    request: pytest.FixtureRequest,
) -> None:  # fmt: skip
    """The check is not empty: what a call through the fake, or one that kept no usage, cost or model, or recorded
    the key, would leave fails it."""
    seen = ran(live_config, live_db, make_account(), endpoint, models_test(request)[0])
    model = local(endpoint)
    (run,) = seen.runs
    fake = {**run["result"], "model": {**run["result"]["model"], "provider_type": "fake"}}
    wrong = [
        dataclasses.replace(seen, sent=[]),  # nothing over the network
        dataclasses.replace(seen, sent=["fake"]),
        dataclasses.replace(seen, fake_hops=1),
        dataclasses.replace(seen, runs=[{**run, "result": fake}]),
        dataclasses.replace(seen, runs=[{**run, "model_version": "fake-m"}]),
        dataclasses.replace(seen, runs=[{**run, "input_tokens": None}]),
        dataclasses.replace(seen, runs=[{**run, "output_tokens": 0}]),
        dataclasses.replace(seen, runs=[{**run, "actual_cost": None}]),
        dataclasses.replace(seen, runs=[{**run, "actual_cost": Decimal("0.02")}]),  # over the day's budget
        dataclasses.replace(seen, runs=[{**run, "state": "unknown"}]),
        dataclasses.replace(seen, runs=[run, run]),
        dataclasses.replace(seen, recorded=seen.recorded + KEY),
    ]
    for each in wrong:
        with pytest.raises(AssertionError):
            check(each, model)
    check(seen, model)  # control
