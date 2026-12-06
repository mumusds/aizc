"""G5's entry (tests/live_model.py, ADR-036 point 12), checked without a real model or any cost: a run that collects
tests/evaluation stops before any test unless it runs all of it with everything that allows a real model, and what it
says names no value given; an approval nobody signed does not count; the G5 test's own steps, pointed at a local https
recording endpoint, take the production adapter (not the fake) over the network, with the key as the Authorization
header; its check fails for a call that did not; what the call came to is kept without the key, a call that failed
once sent included; and nothing the API or the call raises is passed on with the key."""

import dataclasses
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import live_model
import pytest
from conftest import ROOT, Account, LiveDatabase
from live_model import (
    ENV,
    PAYLOAD,
    SWITCH,
    LiveModel,
    Seen,
    _remote_allowed,
    approved,
    check,
    exercise,
    record,
    refusal,
)
from pydantic import SecretStr
from test_egress_keys import KEY, address, authorizations, models_test, saved, secret
from test_outbound import Recorder, allow, certificate, dns  # noqa: F401  (fixtures, asked for by name)

from app.ai import keys, outbound
from app.config import AppConfig

# A reply with usage and the model's version, as a provider gives it: the run is settled at the entry's prices.
REPLY = json.dumps(
    {
        "model": "m-g5-2026-12-01",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
        "usage": {"prompt_tokens": 9, "completion_tokens": 1},
    }
).encode()
# A reply with usage but no choices: the provider took the call (it may charge for it), the adapter cannot use it.
UNUSABLE = json.dumps({"model": "m-g5-2026-12-01", "usage": {"prompt_tokens": 9, "completion_tokens": 1}}).encode()
# The model and its money, named, as setAISettings takes them: values nothing else prints (a run's time, say), to look
# for in what is said.
GIVEN = {
    ENV["base_url"]: "https://models.example.com/v1",
    ENV["model_name"]: "m-g5",
    ENV["api_key"]: "sk-synthetic-g5-key",
    ENV["input_price"]: "0.1513",
    ENV["output_price"]: "0.6029",
    ENV["daily_budget"]: "8093.71",
}
# A key the contract allows (visible ASCII) that JSON escapes: found as it is, not only as written out.
ESCAPED_KEY = 'sk-g5"quoted\\slashed'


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
    bad_amounts += ["0.150013", "10000.0001"]  # more than four decimals; more than 10000
    bad_budgets = ["1e-400", "0.050031", "0.123", "1000000.01"]  # more than two decimals, more than 1000000
    cases: list[tuple[bool, dict[str, str], Callable[[], bool], bool, str]] = [
        (False, full, yes, False, "--run-live"),
        (True, full, yes, True, "--showlocals"),
        (True, {**full, SWITCH: ""}, yes, False, SWITCH),
        (True, {**full, SWITCH: "true"}, yes, False, SWITCH),
        *[(True, {k: v for k, v in full.items() if k != name}, yes, False, name) for name in ENV.values()],
        *[(True, {**full, url: bad}, yes, False, url) for bad in bad_urls],
        *[(True, {**full, price: bad}, yes, False, price) for bad in bad_amounts],
        (True, {**full, ENV["output_price"]: "0"}, yes, False, ENV["output_price"]),
        *[(True, {**full, budget: bad}, yes, False, budget) for bad in bad_budgets],
        (True, full, no, False, "extra_billable_test_api_calls"),
    ]
    for run_live, env, is_approved, showlocals, named in cases:
        reason = refusal(run_live, env, is_approved, showlocals=showlocals)
        assert reason is not None and named in reason, (named, reason)
        given = [value for value in env.values() if value not in ("", "0", "1", "-1")]
        assert not any(value in reason for value in given), reason
    assert refusal(True, full, yes) is None
    assert refusal(True, {**full, price: "10000", ENV["output_price"]: "0.0001", budget: "1000000"}, yes) is None
    assert refusal(True, {**full, budget: "0.01"}, yes) is None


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


def test_a_traceback_through_the_refusal_shows_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """The refusal reads this run's environment wrapped: whatever it raises, pytest's longest report of it, each frame
    with its arguments, shows none of the environment, the key first in it."""
    for name in list(os.environ):
        monkeypatch.delenv(name)
    for name, value in {ENV["api_key"]: GIVEN[ENV["api_key"]], SWITCH: "1", **GIVEN}.items():
        monkeypatch.setenv(name, value)

    def unanswered(root: Path = ROOT) -> bool:
        raise RuntimeError("origin could not be asked")

    monkeypatch.setattr(live_model, "approved", unanswered)
    options = {"--run-live": True, "showlocals": False}
    config = SimpleNamespace(getoption=options.__getitem__)
    with pytest.raises(RuntimeError) as raised:
        live_model.refusal_for(config)  # type: ignore[arg-type]
    shown = str(raised.getrepr(style="long", funcargs=True, tbfilter=False))
    assert "Env(...)" in shown and GIVEN[ENV["api_key"]] not in shown


GIT = shutil.which("git") or "git"


def git(root: Path, *args: str) -> None:
    identity = ["-c", "user.name=agent", "-c", "user.email=agent@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run([GIT, "-C", str(root), *identity, *args], check=True, capture_output=True)


@contextmanager
def outside_git() -> Iterator[None]:
    """None of the GIT_ variables of whatever started this run (a hook's GIT_INDEX_FILE or GIT_DIR, say) reaches the
    git run meanwhile, a script's included: it would act on that repository, not the temporary one (R2-03)."""
    with pytest.MonkeyPatch.context() as patch:
        for name in [name for name in os.environ if name.startswith("GIT_")]:
            patch.delenv(name)
        yield


def approved_unsigned(tmp_path: Path) -> bool:
    """What approved() says of a repository whose main, here and on its origin, sets extra_billable_test_api_calls to
    true in a commit nobody signed."""
    with outside_git():
        return _approved_unsigned(tmp_path)


def _approved_unsigned(tmp_path: Path) -> bool:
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
    return approved(work)


def test_an_approval_not_signed_does_not_count(tmp_path: Path) -> None:
    """extra_billable_test_api_calls set to true in a commit nobody signed, on the branch and on origin's main, is
    not an approval (ADR-018): checked as scripts/run_gates.py checks it before G5, not read off the file."""
    assert approved_unsigned(tmp_path) is False


def test_the_temporary_repository_leaves_the_callers_git_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run from a git hook, with GIT_DIR and GIT_INDEX_FILE naming the caller's repository and its index, the test's
    own repository, commit, push and approval check leave that repository as it was (R2-03)."""
    caller = tmp_path / "caller"
    with outside_git():
        git(tmp_path, "init", "-q", "-b", "main", str(caller))
        (caller / "staged.txt").write_text("staged, not committed\n", encoding="utf-8")
        git(caller, "add", "staged.txt")
    dot = caller / ".git"
    before = {name: (dot / name).read_bytes() for name in ("index", "config", "HEAD")}
    monkeypatch.setenv("GIT_DIR", str(dot))
    monkeypatch.setenv("GIT_INDEX_FILE", str(dot / "index"))
    assert approved_unsigned(tmp_path / "case") is False
    assert {name: (dot / name).read_bytes() for name in before} == before
    assert not (dot / "refs" / "heads" / "main").exists(), "nothing committed there"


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


EVALUATION_SET = "tests/evaluation/test_evaluation_set.py"


@pytest.mark.parametrize(
    ("args", "env"),
    [
        (["tests/evaluation", "-k", "real_model"], {}),
        (["tests/evaluation"], {"PYTEST_ADDOPTS": "-k real_model"}),  # as the gate runner passes it on
        (["tests/evaluation", "--deselect", f"{EVALUATION_SET}::test_the_signed_evaluation_set_meets_its_targets"], {}),
        (["tests/evaluation", f"--ignore={EVALUATION_SET}"], {}),
        (["tests/evaluation/test_live_model.py"], {}),
    ],
)
def test_a_run_that_leaves_part_of_tests_evaluation_out_stops(args: list[str], env: dict[str, str]) -> None:
    """With everything else that allows a real model there but the approval, a run that would call it without the
    evaluation set's test (ADR-025: G5 does not pass on the adapter's call alone) ends as a usage error before any
    test, before the approval is asked (it would fetch origin's main)."""
    stopped(run_pytest([*args, "--run-live"], {SWITCH: "1", **env}), "runs whole")


def test_one_item_left_out_of_a_file_still_collected_is_seen() -> None:
    """The items are compared, not only the files: a test file with one of its items left out (a parametrized case,
    a second test) is part of tests/evaluation left out; all of it, and none of it, are not."""
    config = SimpleNamespace(getini={"python_files": ["test_*.py", "*_test.py"]}.__getitem__)
    files = sorted(path for path in live_model.EVALUATION.glob("test_*.py"))
    collected = [SimpleNamespace(nodeid=f"{path.name}::{case}", path=path) for path in files for case in ("a", "b")]
    leave_one_out = [item for item in collected if item.nodeid != collected[0].nodeid]
    assert live_model.filtered(config, collected, leave_one_out) is not None  # type: ignore[arg-type]
    assert live_model.filtered(config, collected, list(collected)) is None  # type: ignore[arg-type]
    assert live_model.filtered(config, collected, []) is None  # type: ignore[arg-type]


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
    assert [len(rows) for rows in seen.recorded] == [1, 1], "looked for the key in: the run and the entry, decoded"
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
        dataclasses.replace(seen, recorded=[*seen.recorded, {"echoed": f"Bearer {KEY}"}]),
        dataclasses.replace(seen, recorded=[*seen.recorded, [{f"Bearer {KEY}": None}]]),
        dataclasses.replace(seen, reply_model=None),  # the reply names no version
        dataclasses.replace(seen, reply_model=""),
        dataclasses.replace(seen, reply_model=" "),
        dataclasses.replace(seen, failed="Blocked: provider_error", status=None),
    ]
    for each in wrong:
        with pytest.raises(AssertionError) as failed:
            check(each, model)
        assert KEY not in str(failed.value)
    check(seen, model)  # control


def test_a_key_json_escapes_is_found_as_it_is(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account], endpoint: Recorder,
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:  # fmt: skip
    """A key with a quote and a backslash, echoed by the reply or kept by a run, is found as it is, not only once
    escaped: the check fails and nothing is written (R2-04)."""
    seen = ran(live_config, live_db, make_account(), endpoint, models_test(request)[0])
    model = dataclasses.replace(local(endpoint), api_key=SecretStr(ESCAPED_KEY))
    for kept in ({"echoed": ESCAPED_KEY}, {"logged": json.dumps({"key": ESCAPED_KEY})}):
        with pytest.raises(AssertionError, match="the key is recorded") as failed:
            check(dataclasses.replace(seen, recorded=[*seen.recorded, kept]), model)
        assert ESCAPED_KEY not in str(failed.value)
    into = tmp_path / "kept"
    echoing = [dataclasses.replace(seen, reply_model=ESCAPED_KEY), dataclasses.replace(seen, failed=f"x {ESCAPED_KEY}")]
    for echoed in echoing:
        with pytest.raises(AssertionError, match="the key would be written") as failed:
            record(echoed, model, into=into)
        assert ESCAPED_KEY not in str(failed.value) and not into.exists()
    record(seen, model, into=into)  # control: nothing of the key, written
    assert len(list(into.iterdir())) == 1


def test_a_call_that_fails_once_sent_still_leaves_its_evidence(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:  # fmt: skip
    """The provider took the call (with usage) but its reply is no use: the egress records the run and raises; the
    steps still give what it came to, kept in the evidence, and the check fails on it (R2-05)."""
    trust = models_test(request)[0]
    unusable = Recorder("127.0.0.1", body=UNUSABLE).tls(*models_test(request)).start()
    try:
        seen = ran(live_config, live_db, make_account(), unusable, trust)
        model = local(unusable)
    finally:
        unusable.close()
    assert len(unusable.requests) == 1, "sent"
    assert seen.failed is not None and seen.failed.startswith("Blocked: ") and seen.status is None
    (run,) = seen.runs
    assert run["state"] in ("failed", "unknown")
    evidence = json.loads(record(seen, model, into=tmp_path).read_text(encoding="utf-8"))
    assert evidence["failed"] == seen.failed and [kept["state"] for kept in evidence["runs"]] == [run["state"]]
    with pytest.raises(AssertionError, match="the call did not answer"):
        check(seen, model)


def test_what_the_call_raises_is_kept_as_its_type_alone(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account], endpoint: Recorder,
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:  # fmt: skip
    """Whatever the call raises, its message (here holding the key) goes nowhere: the steps keep its type, the check
    fails on it, the evidence holds it (R2-02, R2-05)."""

    def posting(*_: Any, **__: Any) -> Any:
        raise RuntimeError(f"Authorization: Bearer {KEY}")

    monkeypatch.setattr(outbound, "post_json", posting)
    seen = ran(live_config, live_db, make_account(), endpoint, models_test(request)[0])
    assert seen.failed == "RuntimeError" and endpoint.requests == []
    with pytest.raises(AssertionError, match="the call did not answer: RuntimeError") as failed:
        check(seen, local(endpoint))
    text = record(seen, local(endpoint), into=tmp_path).read_text(encoding="utf-8")
    assert KEY not in str(failed.value) and KEY not in text and json.loads(text)["failed"] == "RuntimeError"


def test_what_the_api_raises_on_saving_is_passed_on_without_the_key(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account], endpoint: Recorder,
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """An exception setAISettings raises while it holds the key (here sealing it) reaches the test as its type alone:
    pytest's longest report of it, each frame with its arguments, hidden ones too, quotes no key; met as it is, the
    same exception's report does (R2-02)."""

    def sealing(master: bytes, api_key: str, associated: bytes) -> bytes:
        raise RuntimeError("could not seal")

    monkeypatch.setattr(keys, "seal", sealing)
    account = make_account()
    with pytest.raises(AssertionError, match="setAISettings raised RuntimeError") as failed:
        ran(live_config, live_db, account, endpoint, models_test(request)[0])
    assert failed.value.__cause__ is None and failed.value.__context__ is None
    shown = str(failed.getrepr(style="long", funcargs=True, tbfilter=False))
    assert KEY not in shown and endpoint.requests == []
    entry = {"name": "G5", "location": "remote", "role": "generation", "provider_type": "openai_compatible",
             "base_url": address(endpoint), "model_name": "m-g5", "enabled": True, "api_key": KEY}  # fmt: skip
    with _remote_allowed(live_db), pytest.raises(RuntimeError) as met:  # control: the scenario does show it
        saved(live_config, account, entry)
    assert KEY in str(met.getrepr(style="long", funcargs=True, tbfilter=False))
