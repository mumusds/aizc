"""G5's entry (tests/live_model.py, ADR-036 point 12), checked without a real model or any cost: a run that collects
tests/evaluation stops before any test unless it runs all of it with everything that allows a real model, and what it
says names no value given; an approval nobody signed does not count; the G5 test's own steps, pointed at a local https
recording endpoint, take the production adapter (not the fake) over the network, with the key as the Authorization
header; its check fails for a call that did not; what the call came to is kept without the key, a call that failed
once sent included; and nothing the API or the call raises is passed on with the key."""

import base64
import dataclasses
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import live_model
import pytest
from conftest import ROOT, Account, LiveDatabase
from live_model import (
    ENV,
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
from sqlalchemy.exc import DBAPIError
from test_egress_keys import KEY, address, authorizations, models_test, saved, secret
from test_outbound import Recorder, allow, certificate, dns  # noqa: F401  (fixtures, asked for by name)

from app.ai import egress, keys, outbound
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
# Nested past what json can read: the adapter takes it for a bad reply rather than raising.
DEEP = b'{"model": "m-g5-2026-12-01", "x": ' + b"[" * 100_000 + b"]" * 100_000 + b"}"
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
    key = GIVEN[ENV["api_key"]]
    key_kept = [  # the key where it would be saved and shown in the clear (R4-02)
        {ENV["model_name"]: f"m-{key}"},
        {url: f"https://models.example.com/{key}/v1"},
        {url: "https://models.example.com/" + "".join(f"%{byte:02X}" for byte in key.encode()) + "/v1"},
        {ENV["model_name"]: "m-" + key.replace("-", "%2D", 1)},  # one character of it encoded (C-01)
    ]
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
        *[(True, {**full, **kept}, yes, False, ENV["api_key"]) for kept in key_kept],
        (True, full, no, False, "extra_billable_test_api_calls"),
    ]
    for run_live, env, is_approved, showlocals, named in cases:
        reason = refusal(run_live, env, is_approved, showlocals=showlocals)
        assert reason is not None and named in reason, (named, reason)
        given = [value for value in env.values() if value not in ("", "0", "1", "-1")]
        assert not any(value in reason for value in given), reason
    optimized = refusal(True, full, yes, optimized=True)  # python -O: the checks are assertions
    assert repr(live_model.model_from(live_model.Env(full))) == "LiveModel(...)"
    assert optimized is not None and "python -O" in optimized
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
# A signer for the temporary copy: an ed25519 public key whose private half nobody holds (32 zero bytes), so the
# commit that names it cannot be signed by it and the approval is checked as configured, not as unconfigured.
_BLOB = struct.pack(">I", 11) + b"ssh-ed25519" + struct.pack(">I", 32) + bytes(32)
SIGNER = f'agent@example.invalid namespaces="git" ssh-ed25519 {base64.b64encode(_BLOB).decode()}'


def git(root: Path, *args: str) -> None:
    identity = ["-c", "user.name=agent", "-c", "user.email=agent@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run([GIT, "-C", str(root), *identity, *args], check=True, capture_output=True)


# No global or system config (hooks, url rewrites, templates) and local transport only (R4-06).
HERMETIC = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_ALLOW_PROTOCOL": "file"}


def hermetic(patch: pytest.MonkeyPatch) -> None:
    """None of the GIT_ variables of whatever started this run (a hook's GIT_INDEX_FILE or GIT_DIR, say) reaches the
    git run meanwhile, a script's included: it would act on that repository, not the temporary one (R2-03); and git
    reads no config of the user's or the system's and reaches only local repositories (R4-06)."""
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        patch.delenv(name)
    for name, value in HERMETIC.items():
        patch.setenv(name, value)


@contextmanager
def outside_git() -> Iterator[None]:
    """`hermetic`, for a while."""
    with pytest.MonkeyPatch.context() as patch:
        hermetic(patch)
        yield


def approved_unsigned(tmp_path: Path) -> bool:
    """What approved() says of a repository whose main, here and on its origin, sets extra_billable_test_api_calls to
    true in a commit nobody signed."""
    with outside_git():
        return approved(unsigned(tmp_path))


def unsigned(tmp_path: Path) -> Path:
    """A repository whose main, here and on its origin (a bare one beside it), sets extra_billable_test_api_calls to
    true in a commit nobody signed."""
    work, origin = tmp_path / "work", tmp_path / "origin.git"
    (work / "scripts").mkdir(parents=True)
    for script in ("approvals.py", "run_gates.py"):
        shutil.copy(ROOT / "scripts" / script, work / "scripts" / script)
    shutil.copytree(ROOT / ".ai", work / ".ai")
    with (work / ".ai" / "approvers").open("a", encoding="utf-8") as approvers:
        approvers.write(SIGNER + "\n")
    (work / "contracts").mkdir()  # the approval reads the decisions too: without them it fails to parse, not to verify
    shutil.copy(ROOT / "contracts" / "decisions.json", work / "contracts" / "decisions.json")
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
    git(work, "update-ref", "-d", "refs/remotes/origin/main")  # only a fetch brings it back (R4-07)
    return work


def rev(root: Path, ref: str) -> str | None:
    found = subprocess.run([GIT, "-C", str(root), "rev-parse", "--verify", "-q", ref], capture_output=True, text=True)
    return found.stdout.strip() if found.returncode == 0 else None


def test_an_approval_not_signed_does_not_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """extra_billable_test_api_calls set to true in a commit nobody signed, on the branch and on origin's main, is
    not an approval (ADR-018): checked as scripts/run_gates.py checks it before G5, not read off the file; and
    refused for that, not for files it could not read."""
    monkeypatch.delitem(sys.modules, "approvals", raising=False)  # scripts/run_gates.py reuses one already loaded
    try:
        with outside_git():
            work = unsigned(tmp_path)
            assert approved(work) is False
            violations = live_model._script(work, "approvals").check(work).violations
    finally:
        sys.modules.pop("approvals", None)  # this one, loaded from the temporary copy
    unsigned_root = [v for v in violations if "没有由它列出的" in v]  # the commit naming the signers is not signed
    assert unsigned_root and not any("无法解析" in v for v in violations), violations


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


def test_the_temporary_repositories_run_no_hook_of_the_users_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A user config with core.hooksPath (here a post-commit hook that leaves a mark) runs its hooks on a plain
    commit; the test's own repositories, commit and push do not read it (R4-06)."""
    home, hooks, mark = tmp_path / "home", tmp_path / "hooks", tmp_path / "hooked"
    home.mkdir()
    hooks.mkdir()
    (home / ".gitconfig").write_text(f"[core]\n\thooksPath = {hooks}\n", encoding="utf-8")
    (hooks / "post-commit").write_text(f"#!/bin/sh\ntouch '{mark}'\n", encoding="utf-8")
    (hooks / "post-commit").chmod(0o755)
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    git(tmp_path, "init", "-q", "-b", "main", str(tmp_path / "plain"))  # control: the hook does run
    git(tmp_path / "plain", "commit", "-q", "--allow-empty", "-m", "plain")
    assert mark.exists()
    mark.unlink()
    assert approved_unsigned(tmp_path / "case") is False
    assert not mark.exists()


def test_the_approval_is_asked_of_root_whatever_git_variables_say(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Started from another repository's hook, GIT_DIR and GIT_INDEX_FILE naming it, approved(root) fetches root's
    origin into root, not that repository's into it, and leaves the variables as they were (R3-04)."""
    caller = tmp_path / "caller"
    hermetic(monkeypatch)
    work = unsigned(tmp_path / "case")
    git(tmp_path, "init", "-q", "-b", "main", str(caller))
    dot = caller / ".git"
    before = {name: (dot / name).read_bytes() for name in ("config", "HEAD")}
    assert rev(work, "refs/remotes/origin/main") is None
    monkeypatch.setenv("GIT_DIR", str(dot))
    monkeypatch.setenv("GIT_INDEX_FILE", str(dot / "index"))
    assert approved(work) is False
    with outside_git():
        fetched, main = rev(work, "refs/remotes/origin/main"), rev(tmp_path / "case" / "origin.git", "main")
    assert fetched is not None and fetched == main, "root's origin fetched into root"
    assert not (dot / "refs" / "remotes").exists() and not (dot / "FETCH_HEAD").exists(), "nothing fetched there"
    assert {name: (dot / name).read_bytes() for name in before} == before
    assert os.environ["GIT_DIR"] == str(dot) and os.environ["GIT_INDEX_FILE"] == str(dot / "index")


# A stand-in for scripts/run_gates.py with what its three steps say read from answers.json, each step noted in
# asked.json: approved() is checked to put them together as run_gates puts them before G5 (the steps themselves are
# validation/'s to test).
STAND_IN = """
import json
import os
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parents[1]


def _say(step):
    asked = HERE / "asked.json"
    steps = json.loads(asked.read_text()) if asked.exists() else []
    asked.write_text(json.dumps([*steps, step]))
    git = HERE / "git.json"  # the GIT_ and model variables the step sees
    seen = json.loads(git.read_text()) if git.exists() else []
    names = sorted(name for name in os.environ if name.startswith(("GIT_", "TECHVAULT_LIVE_")))
    git.write_text(json.dumps([*seen, names]))
    return json.loads((HERE / "answers.json").read_text())[step]


def main_billing(root):
    return tuple(_say("main_billing"))


def load_approvals(root):
    report = _say("load_approvals")
    return SimpleNamespace(violations=report["violations"], approvals=report["approvals"])


def remote_main(root):
    return _say("remote_main")
"""


YES = {
    "main_billing": [None, "a" * 40],
    "load_approvals": {"violations": [], "approvals": {"extra_billable_test_api_calls": True}},
    "remote_main": "a" * 40,
}


def stand_in(root: Path, answers: dict[str, Any], patch: pytest.MonkeyPatch) -> Path:
    """root as a repository whose own config names its origin, with the stand-in for scripts/run_gates.py answering
    `answers`; git kept to it (`hermetic`). Returns the origin it names."""
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "run_gates.py").write_text(STAND_IN, encoding="utf-8")
    (root / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
    hermetic(patch)
    origin = root.parent / f"{root.name}-origin.git"
    git(root.parent, "init", "-q", "-b", "main", str(root))
    git(root, "remote", "add", "origin", str(origin))
    patch.setitem(sys.modules, "run_gates", ModuleType("run_gates"))  # after the test, as it was: not the stand-in
    return origin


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
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, main: list[str | None], here: bool, remote: str | None,
    asked: list[str], expected: bool,
) -> None:  # fmt: skip
    """origin's main fetched now first, then the branch, then origin's main not moved since: each must say yes."""
    answers = {
        "main_billing": main,
        "load_approvals": {"violations": [], "approvals": {"extra_billable_test_api_calls": here}},
        "remote_main": remote,
    }
    root = tmp_path / "root"
    stand_in(root, answers, monkeypatch)
    assert approved(root) is expected
    assert json.loads((root / "asked.json").read_text(encoding="utf-8")) == asked


def test_the_approval_is_asked_of_the_origin_roots_own_config_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A global config that rewrites root's origin into another (url.<base>.insteadOf) or adds a remote.origin.url
    beside it: no step is asked, not approved. With neither, the steps are asked (R4-01)."""
    root = tmp_path / "root"
    origin = stand_in(root, YES, monkeypatch)
    assert approved(root) is True  # control
    (root / "asked.json").unlink()
    elsewhere = tmp_path / "mirror.git"
    configs = [f'[url "{elsewhere}"]\n\tinsteadOf = {origin}\n', f'[remote "origin"]\n\turl = {elsewhere}\n']
    for number, text in enumerate(configs):
        config = tmp_path / f"global-{number}"
        config.write_text(text, encoding="utf-8")
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
        assert approved(root) is False, text
        assert not (root / "asked.json").exists(), text


def test_no_step_of_the_approval_sees_a_variable_that_points_git_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each of the three steps runs without the variables git lists as pointing it at another repository, and
    without any TECHVAULT_LIVE_ one (the key among them, and one not named in ENV), nor does any git the check runs,
    its first included (R4-04, C-02); others (GIT_TERMINAL_PROMPT) are left alone, and all are back afterwards
    (R3-04)."""
    root = tmp_path / "root"
    stand_in(root, YES, monkeypatch)
    run, model_seen = subprocess.run, list[list[str]]()

    def running(args: Any, *rest: Any, **kwargs: Any) -> Any:
        env = kwargs.get("env")
        model_seen.append([name for name in (os.environ if env is None else env) if name.startswith("TECHVAULT_LIVE_")])
        return run(args, *rest, **kwargs)

    monkeypatch.setattr(subprocess, "run", running)
    spare = {"TECHVAULT_LIVE_SPARE_KEY": "sk-synthetic-spare"}
    pointing = {"GIT_DIR": "/elsewhere/.git", "GIT_INDEX_FILE": "/elsewhere/index", "GIT_WORK_TREE": "/elsewhere",
                "GIT_COMMON_DIR": "/elsewhere/.git", "GIT_CONFIG_PARAMETERS": "'remote.origin.url'='/elsewhere'",
                "GIT_CONFIG_COUNT": "1", "GIT_OBJECT_DIRECTORY": "/elsewhere/objects"}  # fmt: skip
    for name, value in {**pointing, **GIVEN, **spare, "GIT_TERMINAL_PROMPT": "0"}.items():
        monkeypatch.setenv(name, value)
    assert approved(root) is True
    seen = json.loads((root / "git.json").read_text(encoding="utf-8"))
    assert seen == [sorted([*HERMETIC, "GIT_TERMINAL_PROMPT"])] * 3
    assert len(model_seen) >= 4 and model_seen == [[]] * len(model_seen), "no git of the check sees them"
    assert all(os.environ.get(name) == value for name, value in {**pointing, **GIVEN, **spare}.items()), "put back"


def test_no_approval_when_git_cannot_say_what_points_it_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If git cannot list the variables that would point it at another repository, the approval is not asked: not
    approved, whatever the steps would say."""
    root = tmp_path / "root"
    stand_in(root, YES, monkeypatch)
    monkeypatch.setattr(live_model, "GIT", str(tmp_path / "no-git"))
    assert approved(root) is False
    assert not (root / "asked.json").exists()


def test_a_failure_inside_the_real_approval_check_shows_no_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real scripts/approvals.py hands the environment on as an argument (to _check_history): what it raises
    deep inside shows no key in pytest's longest report, the model's variables being out of the environment the steps
    see; a failure of git or of a file is a refusal, not an exception (R4-04)."""
    hermetic(monkeypatch)
    work = unsigned(tmp_path / "case")
    kept = {name: os.environ[name] for name in ("PATH", "HOME", *HERMETIC)}
    for name in list(os.environ):
        monkeypatch.delenv(name)
    for name, value in {ENV["api_key"]: GIVEN[ENV["api_key"]], **kept}.items():  # the key first in it
        monkeypatch.setenv(name, value)
    run = subprocess.run

    def failing(failure: type[Exception]) -> Callable[..., Any]:
        def running(args: Any, *rest: Any, **kwargs: Any) -> Any:
            if "cat-file" in args:  # verifying the commit that names the signers, inside _check_history
                raise failure("cannot read the commit")
            return run(args, *rest, **kwargs)

        return running

    monkeypatch.setattr(subprocess, "run", failing(KeyError))
    with pytest.raises(KeyError) as raised:
        approved(work)
    shown = str(raised.getrepr(style="long", funcargs=True, tbfilter=False))
    assert "_check_history" in shown and GIVEN[ENV["api_key"]] not in shown
    monkeypatch.setattr(subprocess, "run", failing(OSError))
    assert approved(work) is False


def run_pytest(
    args: list[str], env: dict[str, str], cwd: Path = ROOT, python: tuple[str, ...] = ()
) -> subprocess.CompletedProcess[str]:
    """pytest in a process of its own, with none of this environment's switch or model; `python`: the interpreter's
    own options. Its git reaches no remote (GIT_ALLOW_PROTOCOL names none git has): should a check before the
    approval be skipped, asking for it fails here rather than fetching origin."""
    clean = {k: v for k, v in os.environ.items() if k != SWITCH and k not in ENV.values() and k != "PYTEST_ADDOPTS"}
    return subprocess.run(
        [sys.executable, *python, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args],
        cwd=cwd,
        env={**clean, **GIVEN, "GIT_ALLOW_PROTOCOL": "none", **env},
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


def test_a_run_with_assertions_off_stops_before_any_test() -> None:
    """python -O removes assertions, the checks among them: with all else there but the approval, the run ends as a
    usage error before any test, before the approval is asked (R3-05)."""
    stopped(run_pytest(["tests/evaluation", "--run-live"], {SWITCH: "1"}, python=("-O",)), "its checks are assertions")


def test_the_key_check_before_writing_holds_with_assertions_off(tmp_path: Path) -> None:
    """Under python -O, record still refuses evidence that holds the key, and writes nothing (R3-05)."""
    into = tmp_path / "kept"
    script = f"""
import sys
sys.path[:0] = [{str(ROOT / "tests")!r}]
from decimal import Decimal
from pathlib import Path
from pydantic import SecretStr
from live_model import LiveModel, Seen, record
assert False, "assertions are on"
model = LiveModel("https://m.example.com/v1", "m", SecretStr("sk-o-key"), Decimal(1), Decimal(1), Decimal(1))
try:
    record(Seen(None, 200, "sk-o-key", [], 0, [], []), model, into=Path({str(into)!r}))
except AssertionError as refused:
    print("refused:", refused)
"""
    ran = subprocess.run([sys.executable, "-O", "-c", script], capture_output=True, text=True, timeout=120, cwd=ROOT)
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.strip() == "refused: the key would be written" and not into.exists()


EVALUATION_SET = "tests/evaluation/test_evaluation_set.py"


@pytest.mark.parametrize(
    ("args", "env"),
    [
        (["tests/evaluation", "-k", "real_model"], {}),
        (["tests/evaluation"], {"PYTEST_ADDOPTS": "-k real_model"}),  # as the gate runner passes it on
        (["tests/evaluation", "--deselect", f"{EVALUATION_SET}::test_the_signed_evaluation_set_meets_its_targets"], {}),
        (["tests/evaluation", f"--ignore={EVALUATION_SET}"], {}),
        (["tests/evaluation/test_live_model.py"], {}),
        (["tests/evaluation", "-o", "python_files=test_live_model.py"], {}),  # what counts as a test file (R3-01)
        # other tests beside it, and tests/evaluation all filtered out: no G5 at all (R3-02)
        (["tests/evaluation", "tests/unit/test_precondition.py", "-k", "not evaluation_set and not real"], {}),
        (["tests/unit/test_precondition.py"], {}),
    ],
)
def test_a_run_that_leaves_part_of_tests_evaluation_out_stops(args: list[str], env: dict[str, str]) -> None:
    """With everything else that allows a real model there but the approval, a run that would call it without the
    evaluation set's test (ADR-025: G5 does not pass on the adapter's call alone) ends as a usage error before any
    test, before the approval is asked (it would fetch origin's main)."""
    stopped(run_pytest([*args, "--run-live"], {SWITCH: "1", **env}), "runs whole")


def item(path: Path, name: str) -> SimpleNamespace:
    return SimpleNamespace(nodeid=f"{path.name}::{name}", path=path, name=name)


def test_what_is_g5_is_decided_on_the_items_themselves() -> None:
    """The items are compared, not only the files: a second test of a file left out, a test of REQUIRED missing
    (python_files narrowed before collection) or run twice, other tests beside them, or none of them with --run-live,
    is not G5 run whole (R3-01, R3-02). All of them, alone, is; and a run without --run-live that runs none of them
    (G2, G3, G6) is not G5 at all."""
    live, plain = ({"--run-live": flag}.__getitem__ for flag in (True, False))
    required = [(live_model.EVALUATION / name.split("::")[0], name.split("::")[1]) for name in live_model.REQUIRED]
    collected: list[Any] = [item(path, name) for path, name in required]
    collected += [item(path, "test_other") for path, _ in required]
    other: Any = item(ROOT / "tests" / "unit" / "test_precondition.py", "test_other")
    not_g5 = [  # (before any plugin filtered, after)
        (collected, collected[:-1]),  # a second test of a file left out
        (collected[1:], collected[1:]),  # a required one missing: before and after alike
        ([*collected, collected[0]], [*collected, collected[0]]),  # run twice
        (collected, [*collected, other]),  # other tests beside
        (collected, []),  # none of it, with --run-live
        ([], [other]),
    ]
    for before, after in not_g5:
        reason = live_model.filtered(SimpleNamespace(getoption=live), before, after)  # type: ignore[arg-type]
        assert reason is not None and "runs whole" in reason, (before, after)
    assert live_model.filtered(SimpleNamespace(getoption=live), collected, collected) is None  # type: ignore[arg-type]
    assert live_model.filtered(SimpleNamespace(getoption=plain), [], [other]) is None  # type: ignore[arg-type]


def test_a_file_of_tests_evaluation_with_nothing_running_is_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every .py file under tests/evaluation runs, not only those REQUIRED names: one with nothing running (not a test
    file by -o python_files, --ignore'd) is part of it left out, before as after (the evaluation set T099 adds)."""
    evaluation = tmp_path / "evaluation"
    evaluation.mkdir()
    for name in ("test_a.py", "test_b.py", "check_more.py", "__init__.py", "conftest.py"):
        (evaluation / name).write_text("", encoding="utf-8")
    monkeypatch.setattr(live_model, "EVALUATION", evaluation)
    monkeypatch.setattr(live_model, "REQUIRED", ("test_a.py::test_a", "test_b.py::test_b"))
    config: Any = SimpleNamespace(getoption={"--run-live": True}.__getitem__)
    both: list[Any] = [item(evaluation / "test_a.py", "test_a"), item(evaluation / "test_b.py", "test_b")]
    assert live_model.filtered(config, both, both) is not None
    more: list[Any] = [*both, item(evaluation / "check_more.py", "test_more")]
    assert live_model.filtered(config, more, more) is None  # __init__.py and conftest.py hold no tests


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
    assert sent["model"] == "m-g5" and sent["max_tokens"] == 16, "the call's ceiling, as G5 pays for it (R3-07)"
    assert sent["messages"] == [{"role": "user", "content": "Reply with the single word: ok"}], "synthetic text only"
    assert remote_switch(live_db) == before
    kept = record(seen, local(endpoint), into=tmp_path)
    text = kept.read_text(encoding="utf-8")
    assert KEY not in text and "Reply with" not in text
    evidence = json.loads(text)
    assert evidence["model_name"] == "m-g5" and evidence["reply_model"] == "m-g5-2026-12-01"
    assert evidence["given"] == {"status": 200, "reply_model": "m-g5-2026-12-01"}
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


def test_a_key_echoed_back_is_not_shown_where_it_is_refused(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account], endpoint: Recorder,
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:  # fmt: skip
    """A key the reply echoes (as its model) or a run keeps: record and check refuse it, and pytest's longest report
    of the refusal, each frame with its arguments, hidden ones too, does not show it (R3-03)."""
    seen, model = ran(live_config, live_db, make_account(), endpoint, models_test(request)[0]), local(endpoint)
    into = tmp_path / "kept"
    with pytest.raises(AssertionError, match="the key would be written") as refused:
        record(dataclasses.replace(seen, reply_model=KEY), model, into=into)
    assert KEY not in str(refused.getrepr(style="long", funcargs=True, tbfilter=False)) and not into.exists()
    with pytest.raises(AssertionError, match="the key is recorded") as refused:
        check(dataclasses.replace(seen, recorded=[*seen.recorded, {"echoed": KEY}]), model)
    assert KEY not in str(refused.getrepr(style="long", funcargs=True, tbfilter=False))
    assert repr(seen) == "Seen(...)"
    encoded = "".join(f"%{byte:02X}" for byte in KEY.encode())
    with pytest.raises(AssertionError, match="the key would be written"):  # percent-encoded in the reply (C-01)
        record(dataclasses.replace(seen, reply_model=f"m/{encoded}"), model, into=into)
    assert not into.exists()
    lone = record(dataclasses.replace(seen, reply_model="m-\ud800"), model, into=into)  # a lone surrogate
    assert json.loads(lone.read_text(encoding="utf-8"))["reply_model"] == "m-\ud800"
    deep: Any = {"echoed": KEY}  # nested deeper than a recursive walk goes: found all the same (R4-03)
    for _ in range(100_000):
        deep = [deep]
    with pytest.raises(AssertionError, match="the key is recorded"):
        check(dataclasses.replace(seen, recorded=[*seen.recorded, deep]), model)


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
    assert seen.failed == "Blocked: bad_reply"
    assert (seen.status, seen.reply_model) == (200, "m-g5-2026-12-01"), "what the provider said, kept (R3-06)"
    evidence = json.loads(record(seen, model, into=tmp_path).read_text(encoding="utf-8"))
    assert evidence["failed"] == "Blocked: bad_reply"
    assert (evidence["status"], evidence["reply_model"]) == (200, "m-g5-2026-12-01")
    (run,) = evidence["runs"]
    assert (run["state"], run["input_tokens"], run["output_tokens"]) == ("failed", "9", "1"), "settled on its usage"
    assert run["actual_cost"] is not None and Decimal(run["actual_cost"]) > 0
    with pytest.raises(AssertionError, match="the call did not answer"):
        check(seen, model)


def test_a_reply_nested_too_deep_still_leaves_its_evidence(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:  # fmt: skip
    """A reply nested past what json reads: the adapter takes it for a bad reply, and the steps read it as the
    adapter does, without raising: what the call came to is kept, the version unknown (R4-03)."""
    deep = Recorder("127.0.0.1", body=DEEP).tls(*models_test(request)).start()
    try:
        seen = ran(live_config, live_db, make_account(), deep, models_test(request)[0])
        model = local(deep)
    finally:
        deep.close()
    assert (seen.failed, seen.status, seen.reply_model) == ("Blocked: bad_reply", 200, None)
    evidence = json.loads(record(seen, model, into=tmp_path).read_text(encoding="utf-8"))
    assert [run["state"] for run in evidence["runs"]] == ["failed"] and evidence["sent"] == ["openai_compatible"]
    with pytest.raises(AssertionError, match="the call did not answer"):
        check(seen, model)


def test_a_send_refused_before_connecting_was_not_sent(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account], endpoint: Recorder,
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:  # fmt: skip
    """The address not allowed (no test address allowed here): refused before connecting, nothing reaches the peer,
    and the evidence says nothing was sent (R4-05)."""
    models_test(request)
    config = live_config.model_copy(update={"secret_key": secret(), "egress_test_allow": allow()})
    seen = exercise(live_db, config, make_account(), local(endpoint), trust=models_test(request)[0])
    assert endpoint.requests == [] and seen.failed is not None and seen.failed.startswith("Blocked: ")
    evidence = json.loads(record(seen, local(endpoint), into=tmp_path).read_text(encoding="utf-8"))
    assert (evidence["sent"], evidence["status"]) == ([], None)


def test_a_reply_cut_short_keeps_its_status(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:  # fmt: skip
    """The reply shorter than it announced: the request went out and a status came back before the reply failed,
    and the evidence keeps both (outbound.Unavailable's sent and status, R4-05)."""
    short = Recorder("127.0.0.1", body=REPLY, announce=len(REPLY) + 100).tls(*models_test(request)).start()
    try:
        seen = ran(live_config, live_db, make_account(), short, models_test(request)[0])
        model = local(short)
    finally:
        short.close()
    assert len(short.requests) == 1 and seen.failed is not None and seen.failed.startswith("Blocked: ")
    evidence = json.loads(record(seen, model, into=tmp_path).read_text(encoding="utf-8"))
    assert (evidence["sent"], evidence["status"], evidence["reply_model"]) == (["openai_compatible"], 200, None)
    with pytest.raises(AssertionError, match="the call did not answer"):
        check(seen, model)


def test_a_call_ended_by_the_last_decision_was_not_sent(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account], endpoint: Recorder,
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:  # fmt: skip
    """The last decision before anything is written raises (the database lost, say): nothing reaches the endpoint,
    and the evidence says nothing was sent (C-03)."""
    decided_again = egress._decided_again

    def lost(*args: Any, **kwargs: Any) -> Any:
        _, ready = decided_again(*args, **kwargs)

        def deciding(until: float) -> Any:
            raise DBAPIError("SELECT ... FOR UPDATE", None, Exception("connection lost"))

        return deciding, ready

    monkeypatch.setattr(egress, "_decided_again", lost)
    seen = ran(live_config, live_db, make_account(), endpoint, models_test(request)[0])
    assert endpoint.requests == [] and seen.failed is not None
    evidence = json.loads(record(seen, local(endpoint), into=tmp_path).read_text(encoding="utf-8"))
    assert (evidence["sent"], evidence["status"]) == ([], None)


def aliased(reply: Any) -> Any:
    return dataclasses.replace(reply, body=json.dumps({**json.loads(reply.body), "model": "m-g5"}).encode())


# What send gives back in place of the provider's reply, and what the evidence must then say it gave back.
GIVEN_BACK: list[tuple[Callable[[Any], Any], dict[str, Any]]] = [
    (lambda reply: dataclasses.replace(reply, status=502), {"status": 502, "reply_model": "m-g5-2026-12-01"}),
    (lambda reply: dataclasses.replace(reply, body=b'{"choices": []}'), {"status": 200, "reply_model": None}),
    (aliased, {"status": 200, "reply_model": "m-g5"}),  # another version, the alias asked for
    (lambda reply: None, {"status": None, "reply_model": None}),  # nothing
]


@pytest.mark.parametrize(("given_back", "given"), GIVEN_BACK, ids=["status", "no-version", "alias", "nothing"])
def test_what_send_gives_back_must_be_what_the_provider_said(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account], endpoint: Recorder,
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    given_back: Callable[[Any], Any], given: dict[str, Any],
) -> None:  # fmt: skip
    """The provider answered well, but send gives its caller something else (another status, no version, another
    version, nothing): the check fails, and the evidence keeps both, the provider's reply and what send gave back,
    each as it was (C-04)."""
    sending = egress.send  # the one tests/live_model.py calls

    def altered(*args: Any, **kwargs: Any) -> Any:
        return given_back(sending(*args, **kwargs))

    monkeypatch.setattr(live_model, "send", altered)
    seen = ran(live_config, live_db, make_account(), endpoint, models_test(request)[0])
    assert len(endpoint.requests) == 1 and seen.failed is None
    with pytest.raises(AssertionError):
        check(seen, local(endpoint))
    evidence = json.loads(record(seen, local(endpoint), into=tmp_path).read_text(encoding="utf-8"))
    assert (evidence["status"], evidence["reply_model"]) == (200, "m-g5-2026-12-01")
    assert evidence["given"] == given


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
