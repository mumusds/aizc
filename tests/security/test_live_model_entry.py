"""G5's entry (tests/live_model.py, ADR-036 point 12), checked without a real model or any cost: a run that collects
tests/evaluation stops before any test unless everything that allows a real model is there, and what it says names
no value given; an approval nobody signed does not count; the G5 test's own steps, pointed at a local https recording
endpoint, take the production adapter (not the fake) over the network, with the key as the Authorization header; its
check fails for a call that did not; and what the call came to is kept without the key."""

import dataclasses
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import ROOT, Account, LiveDatabase
from live_model import (
    ENV,
    PAYLOAD,
    SWITCH,
    LiveModel,
    Seen,
    approved,
    check,
    exercise,
    record,
    refusal,
)
from pydantic import SecretStr
from test_egress_keys import KEY, address, authorizations, models_test, secret
from test_outbound import Recorder, allow, certificate, dns  # noqa: F401  (fixtures, asked for by name)

from app.config import AppConfig

# A reply with usage and the model's version, as a provider gives it: the run is settled at the entry's prices.
REPLY = json.dumps(
    {
        "model": "m-g5-2026-12-01",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
        "usage": {"prompt_tokens": 9, "completion_tokens": 1},
    }
).encode()
# The model and its money, named: values nothing else prints (a run's time, say), to look for in what is said.
GIVEN = {
    ENV["base_url"]: "https://models.example.com/v1",
    ENV["model_name"]: "m-g5",
    ENV["api_key"]: "sk-synthetic-g5-key",
    ENV["input_price"]: "0.150013",
    ENV["output_price"]: "0.600029",
    ENV["daily_budget"]: "0.050031",
}


@pytest.fixture
def endpoint(request: pytest.FixtureRequest) -> Iterator[Recorder]:
    """A recording https endpoint for models.test, at 127.0.0.1, answering with usage."""
    recorder = Recorder("127.0.0.1", body=REPLY).tls(*models_test(request)).start()
    yield recorder
    recorder.close()


def test_refusal_says_what_is_missing_and_never_quotes_a_value() -> None:
    """Each thing that allows a real model, missing or wrong, is a refusal naming it; all of them there, none. No
    refusal quotes a value given (the key least of all), a malformed address included."""
    yes, no = (lambda: True), (lambda: False)
    full = {SWITCH: "1", **GIVEN}
    url, price, budget = ENV["base_url"], ENV["input_price"], ENV["daily_budget"]
    bad_urls = ["https://", "https://[bad/v1", "https://user:pw@models.example.com/v1", "https://m.example.com/v1?k=1",
                "http://models.example.com/v1", "https://models.example.com/v1#f"]  # fmt: skip
    bad_amounts = ["free", "0", "-1", "NaN", "Infinity", "1e-400", "1e400", "0.1000000000000000000001"]
    cases: list[tuple[bool, dict[str, str], Callable[[], bool], bool, str]] = [
        (False, full, yes, False, "--run-live"),
        (True, full, yes, True, "--showlocals"),
        (True, {**full, SWITCH: ""}, yes, False, SWITCH),
        (True, {**full, SWITCH: "true"}, yes, False, SWITCH),
        *[(True, {k: v for k, v in full.items() if k != name}, yes, False, name) for name in ENV.values()],
        *[(True, {**full, url: bad}, yes, False, url) for bad in bad_urls],
        *[(True, {**full, price: bad}, yes, False, price) for bad in bad_amounts],
        (True, {**full, ENV["output_price"]: "0"}, yes, False, ENV["output_price"]),
        (True, {**full, budget: "1e-400"}, yes, False, budget),
        (True, full, no, False, "extra_billable_test_api_calls"),
    ]
    for run_live, env, is_approved, showlocals, named in cases:
        reason = refusal(run_live, env, is_approved, showlocals=showlocals)
        assert reason is not None and named in reason, (named, reason)
        given = [value for value in env.values() if value not in ("", "0", "1", "-1")]
        assert not any(value in reason for value in given), reason
    assert refusal(True, full, yes) is None


def test_the_approval_is_asked_last() -> None:
    """Asking for the approval fetches origin's main: nothing missing before it is asked about it."""
    asked: list[None] = []

    def is_approved() -> bool:
        asked.append(None)
        return True

    refusal(True, {SWITCH: "1"}, is_approved)
    refusal(True, {SWITCH: "1", **GIVEN}, is_approved, showlocals=True)
    assert asked == []
    assert refusal(True, {SWITCH: "1", **GIVEN}, is_approved) is None and asked == [
        None
    ]  # asked when all else is there


GIT = shutil.which("git") or "git"


def git(root: Path, *args: str) -> None:
    identity = ["-c", "user.name=agent", "-c", "user.email=agent@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run([GIT, "-C", str(root), *identity, *args], check=True, capture_output=True)


def test_an_approval_not_signed_does_not_count(tmp_path: Path) -> None:
    """extra_billable_test_api_calls set to true in a commit nobody signed, on the branch and on origin's main, is
    not an approval (ADR-018): checked as scripts/run_gates.py checks it before G5, not read off the file."""
    work, origin = tmp_path / "work", tmp_path / "origin.git"
    (work / "scripts").mkdir(parents=True)
    for script in ("approvals.py", "run_gates.py"):
        shutil.copy(ROOT / "scripts" / script, work / "scripts" / script)
    shutil.copytree(ROOT / ".ai", work / ".ai")
    approvals = json.loads((work / ".ai" / "approvals.json").read_text(encoding="utf-8"))
    (work / ".ai" / "approvals.json").write_text(
        json.dumps({**approvals, "extra_billable_test_api_calls": True}), encoding="utf-8"
    )
    git(work, "init", "-q", "-b", "main")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "approve billing")
    subprocess.run([GIT, "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    git(work, "remote", "add", "origin", str(origin))
    git(work, "push", "-q", "origin", "main")
    assert approved(work) is False


# A stand-in for scripts/run_gates.py with what its three steps say read from answers.json, each step noted in
# asked.json: approved() is checked to put them together as run_gates puts them before G5 (the steps themselves are
# validation/'s to test).
STAND_IN = """
import json
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parents[1]


def _say(step):
    asked = HERE / "asked.json"
    steps = json.loads(asked.read_text()) if asked.exists() else []
    asked.write_text(json.dumps([*steps, step]))
    return json.loads((HERE / "answers.json").read_text())[step]


def main_billing(root):
    return tuple(_say("main_billing"))


def load_approvals(root):
    report = _say("load_approvals")
    return SimpleNamespace(violations=report["violations"], approvals=report["approvals"])


def remote_main(root):
    return _say("remote_main")
"""


@pytest.mark.parametrize(
    ("main", "here", "remote", "asked", "expected"),
    [
        # origin's main fetched now says no (withdrawn there): not approved, whatever the branch says
        (["withdrawn on main", None], True, "a" * 40, ["main_billing"], False),
        # main says yes, the branch does not
        ([None, "a" * 40], False, "a" * 40, ["main_billing", "load_approvals"], False),
        # both say yes, but origin's main moved since it was checked (or could not be asked)
        ([None, "a" * 40], True, "b" * 40, ["main_billing", "load_approvals", "remote_main"], False),
        ([None, "a" * 40], True, None, ["main_billing", "load_approvals", "remote_main"], False),
        # all three
        ([None, "a" * 40], True, "a" * 40, ["main_billing", "load_approvals", "remote_main"], True),
    ],
)
def test_the_approval_is_decided_as_the_gate_runner_decides_it(
    tmp_path: Path, main: list[str | None], here: bool, remote: str | None, asked: list[str], expected: bool
) -> None:
    """origin's main fetched now first, then the branch, then origin's main not moved since: each must say yes."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "run_gates.py").write_text(STAND_IN, encoding="utf-8")
    answers = {
        "main_billing": main,
        "load_approvals": {"violations": [], "approvals": {"extra_billable_test_api_calls": here}},
        "remote_main": remote,
    }
    (tmp_path / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
    try:
        assert approved(tmp_path) is expected
    finally:
        sys.modules.pop("run_gates", None)  # the stand-in is not the real one for anything after
    assert json.loads((tmp_path / "asked.json").read_text(encoding="utf-8")) == asked


def run_pytest(args: list[str], env: dict[str, str], cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    """pytest in a process of its own, with none of this environment's switch or model."""
    clean = {k: v for k, v in os.environ.items() if k != SWITCH and k not in ENV.values() and k != "PYTEST_ADDOPTS"}
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args],
        cwd=cwd,
        env={**clean, **GIVEN, **env},
        capture_output=True,
        text=True,
        timeout=120,
    )


def stopped(proc: subprocess.CompletedProcess[str], named: str) -> None:
    """Ended as a usage error before any test, saying `named`, quoting no value given."""
    output = proc.stdout + proc.stderr
    assert proc.returncode == pytest.ExitCode.USAGE_ERROR, output
    assert named in output and "passed" not in output and "failed" not in output, output
    assert not any(value in output for value in GIVEN.values()), output


@pytest.mark.parametrize(
    ("args", "env", "named"),
    [
        ([], {}, "--run-live"),
        (["--run-live"], {}, SWITCH),
        (["--run-live"], {SWITCH: "0"}, SWITCH),
        (["--run-live", "-l"], {SWITCH: "1"}, "--showlocals"),
        (["--run-live"], {SWITCH: "1", ENV["base_url"]: "https://[bad/v1"}, ENV["base_url"]),
    ],
)
def test_a_run_that_collects_tests_evaluation_stops_before_any_test(
    args: list[str], env: dict[str, str], named: str
) -> None:
    """pytest tests/evaluation, without what allows a real model, ends as a usage error (exit 4) before any test
    starts, saying what is missing; the model's values given are never printed."""
    stopped(run_pytest(["tests/evaluation", *args], env), named)


def test_tests_evaluation_collected_through_a_link_stops_too(tmp_path: Path) -> None:
    """The same tests collected by a path that runs through a symbolic link are still tests/evaluation's."""
    (tmp_path / "tests").symlink_to(ROOT / "tests", target_is_directory=True)
    stopped(run_pytest([str(tmp_path / "tests" / "evaluation")], {}, cwd=tmp_path), "--run-live")


def test_the_g5_test_checks_again_before_it_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever the collection decided (a path it did not take for tests/evaluation's), the G5 test refuses before it
    makes a call: here without --run-live, with the model and its money all named."""
    spec = importlib.util.spec_from_file_location("g5_test", ROOT / "tests" / "evaluation" / "test_live_model.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    called: list[None] = []

    def untouched(*_: Any, **__: Any) -> Any:
        called.append(None)
        raise AssertionError("reached")

    monkeypatch.setattr(module, "exercise", untouched)
    for name, value in {SWITCH: "1", **GIVEN}.items():
        monkeypatch.setenv(name, value)
    options = {"--run-live": False, "showlocals": False}
    request = SimpleNamespace(config=SimpleNamespace(getoption=options.__getitem__))
    with pytest.raises(pytest.fail.Exception) as failed:
        module.test_a_real_model_answers_through_the_production_adapter(None, None, untouched, request)
    assert "--run-live" in str(failed.value) and called == []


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
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:  # fmt: skip
    """Pointed at a local https endpoint, the G5 test's steps save the entry through setAISettings and call it through
    the egress: one request, by the production adapter, with the key as the Authorization header, the entry's model
    and the synthetic text only; the check passes. What it came to is kept: the model, the version the reply names,
    the tokens and the cost, without the key. The instance switch they turn on is put back as it was."""
    before = remote_switch(live_db)
    seen = ran(live_config, live_db, make_account(), endpoint, models_test(request)[0])
    check(seen, local(endpoint))
    assert [path for path, _ in endpoint.requests] == ["/v1/chat/completions"]
    assert authorizations(endpoint) == [[f"Bearer {KEY}"]]
    sent = json.loads(endpoint.requests[0][1])
    assert sent["model"] == "m-g5" and sent["messages"] == PAYLOAD["messages"]
    assert remote_switch(live_db) == before
    kept = record(seen, local(endpoint), into=tmp_path)
    text = kept.read_text(encoding="utf-8")
    assert KEY not in text and "Reply with" not in text
    evidence = json.loads(text)
    assert evidence["model_name"] == "m-g5" and evidence["reply_model"] == "m-g5-2026-12-01"
    (run,) = evidence["runs"]
    assert run["state"] == "succeeded" and run["model_version"] == "m-g5"
    assert (run["input_tokens"], run["output_tokens"]) == ("9", "1") and Decimal(run["actual_cost"]) > 0


def test_the_g5_check_fails_for_a_call_that_did_not_go_through_the_production_adapter(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account], endpoint: Recorder,
    request: pytest.FixtureRequest,
) -> None:  # fmt: skip
    """The check is not empty: what a call through the fake, or one that kept no usage, cost or model, or recorded
    the key, would leave fails it, and the failure does not quote the key."""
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
        dataclasses.replace(seen, runs=[{**run, "reserved": Decimal("0.02")}]),  # reserved past the day's budget
        dataclasses.replace(seen, runs=[{**run, "state": "unknown"}]),
        dataclasses.replace(seen, runs=[run, run]),
        dataclasses.replace(seen, recorded=seen.recorded + KEY),
    ]
    for each in wrong:
        with pytest.raises(AssertionError) as failed:
            check(each, model)
        assert KEY not in str(failed.value)
    check(seen, model)  # control
