"""G5's entry (ADR-036 point 12): a real model, called through the production adapter, only when everything that
allows it is there. tests/evaluation holds the tests that call one. A run that collects any of them without all of
these stops before any test starts (tests/conftest.py), and each such test checks them again before it calls
(`refusal_for`):

- `--run-live`, which only the G5 command in quality/gates.json passes;
- no `--showlocals`: a failing test's locals could hold the key;
- assertions on (no python -O): the checks below are assertions;
- TECHVAULT_RUN_LIVE_TESTS=1;
- the model and its money, all named: TECHVAULT_LIVE_BASE_URL (an https address with a host and nothing that could
  hold a secret, the key least of all), TECHVAULT_LIVE_MODEL (nor the key), TECHVAULT_LIVE_API_KEY (a key of its own
  with a spending cap, docs/40), TECHVAULT_LIVE_INPUT_PRICE and TECHVAULT_LIVE_OUTPUT_PRICE (US dollars per million
  tokens, what the provider charges), TECHVAULT_LIVE_DAILY_BUDGET (US dollars: the workspace's daily budget, against
  which each call's ceiling is reserved before it is sent, ADR-036 points 3 and 5); each amount above zero, sent as
  it is given and one setAISettings takes (app.api.schemas: Price, Budget);
- the human-signed `extra_billable_test_api_calls`, decided as scripts/run_gates.py decides before it starts G5: valid
  on origin's main fetched now and here (scripts/approvals.py, ADR-018), origin's main not moved since (docs/40
  section 7: a withdrawal on main stops a branch that has not merged it). Asked last: it fetches.

tests/evaluation runs whole or not at all (`filtered`), and with --run-live alone: G5 passes only on the evaluation
set (ADR-025), so a run that leaves part of it out (-k, -m, --deselect, --ignore, -o python_files, a path within it;
the tests in REQUIRED, each once) or adds other tests stops too. No refusal quotes a value given, and the environment
is handed around wrapped (`Env`): a traceback shows a frame's arguments. The approval is asked of this repository
and the origin its own config names alone, whatever GIT_ variables say (a hook's GIT_DIR) or a global or system
config rewrites (url.<base>.insteadOf), and with none of the model's variables in the environment its steps see.

A call is checked to have gone through the production adapter and not the fake (`check`): the app and the egress get
no fake, the entry is an openai_compatible one, the request went over the network (outbound.post_json), never to the
fake's last hop, the reply names the model's version, and the run records the model, its usage and its cost, never
the key. What the call came to is written to reports/runtime/g5/ (`record`), a call that failed once sent included:
the model and the version its reply names, the tokens and the cost, nothing of the key or the text. Neither what the
API raises nor what the call raises is passed on as it is: its message and its frames' arguments could hold the key;
only its type is, with a Blocked's fixed reason. tests/security checks the same on a local https endpoint, without a
real model or any cost (test_live_model_entry.py).
"""

import base64
import importlib.util
import json
import os
import secrets
import shutil
import subprocess
import sys
import uuid
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import unquote, urlsplit

import pytest
from conftest import Account, LiveDatabase, browser, sign_in, writes
from pydantic import SecretStr, TypeAdapter, ValidationError

from app.ai import adapter, egress, outbound
from app.ai.egress import Blocked, Call, send
from app.api.schemas import Budget, Price
from app.config import AppConfig, plain_http_url
from app.db import create_db_engine
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
EVALUATION = ROOT / "tests" / "evaluation"
EVIDENCE = ROOT / "reports" / "runtime" / "g5"
SWITCH = "TECHVAULT_RUN_LIVE_TESTS"
MODEL_VARIABLES = "TECHVAULT_LIVE_"  # the model's, the key among them, and any other of its kind
ENV = {
    "base_url": "TECHVAULT_LIVE_BASE_URL",
    "model_name": "TECHVAULT_LIVE_MODEL",
    "api_key": "TECHVAULT_LIVE_API_KEY",
    "input_price": "TECHVAULT_LIVE_INPUT_PRICE",
    "output_price": "TECHVAULT_LIVE_OUTPUT_PRICE",
    "daily_budget": "TECHVAULT_LIVE_DAILY_BUDGET",
}
# Each amount as setAISettings takes it: a price at most 10000 with four decimals, the budget at most 1000000 with two.
MONEY: dict[str, TypeAdapter[float | None]] = {
    "input_price": TypeAdapter(Price),
    "output_price": TypeAdapter(Price),
    "daily_budget": TypeAdapter(Budget),
}
ALLOW_REMOTE = (
    "INSERT INTO instance_settings(key, value) VALUES ('allow_remote_providers', 'true')"
    " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"
)
NO_ROUTING = dict.fromkeys(("generation_public", "generation_private", "embedding", "rerank"))
# Synthetic text only: nothing of anyone's content goes to the model (AGENTS.md).
PAYLOAD = {"messages": [{"role": "user", "content": "Reply with the single word: ok"}], "max_tokens": 16}
# The tests G5 is, each to run once (R3-01): its file under tests/evaluation and its name. T099 adds the evaluation
# set's own when it replaces the one that stands for it.
REQUIRED = (
    "test_evaluation_set.py::test_the_signed_evaluation_set_meets_its_targets",
    "test_live_model.py::test_a_real_model_answers_through_the_production_adapter",
)
GIT = shutil.which("git") or "git"


@dataclass(frozen=True, repr=False)
class LiveModel:
    """The model named in the environment. Shown as nothing: a traceback prints the arguments of its frames (R4-02)."""

    base_url: str
    model_name: str
    api_key: SecretStr
    input_price: Decimal
    output_price: Decimal
    daily_budget: Decimal

    def __repr__(self) -> str:
        return "LiveModel(...)"


class Env(Mapping[str, str]):
    """The environment, read as it is, shown as nothing: a traceback prints the arguments of the frames it shows (each
    one with --tb=long), and the environment holds the key."""

    def __init__(self, values: Mapping[str, str]) -> None:
        self._values = values

    def __getitem__(self, name: str) -> str:
        return self._values[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __repr__(self) -> str:
        return "Env(...)"


def _script(root: Path, name: str) -> ModuleType:
    """One of root's scripts/, loaded as a module (they are not a package)."""
    spec = importlib.util.spec_from_file_location(name, root / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look themselves up; one loaded from another root is not reused
    spec.loader.exec_module(module)
    return module


def _local_git_variables() -> list[str] | None:
    """The variables that point git at a repository other than the one it runs in (GIT_DIR, GIT_INDEX_FILE,
    GIT_CONFIG_PARAMETERS...), as git itself lists them; None if it cannot be asked."""
    clean = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    try:
        listed = subprocess.run(
            [GIT, "rev-parse", "--local-env-vars"], capture_output=True, text=True, timeout=30, env=clean, check=True
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return listed.stdout.split()


def approved(root: Path = ROOT) -> bool:
    """Whether a real model may be paid for now, decided as scripts/run_gates.py decides before it starts G5: the
    approval valid on origin's main fetched now (main_billing), then here, then origin's main not moved since. Asked
    of root's repository and its origin alone: none of the variables that would point git elsewhere (a hook's
    GIT_DIR) reaches the steps, nor any TECHVAULT_LIVE_ variable any git it runs, and they are as they were
    afterwards (R3-04, R4-04)."""
    with pytest.MonkeyPatch.context() as patch:
        for name in [name for name in os.environ if name.startswith(MODEL_VARIABLES)]:  # before any git (R4-04, C-02):
            patch.delenv(name)  # scripts/approvals.py passes the environment on as an argument
        names = _local_git_variables()
        if names is None:
            return False
        for name in names:
            patch.delenv(name, raising=False)
        try:
            return _origin_as_configured(root) and _approved(root)
        except (OSError, subprocess.SubprocessError, RuntimeError, ValueError):  # git, a file, a signature tool failed
            return False


def _origin_as_configured(root: Path) -> bool:
    """Whether git asks the origin root's own config names: one remote.origin.url there, none added from outside it,
    and no url.<base>.insteadOf (in a global or system config, say) turning it into another (R4-01). The credential
    helpers of those configs still apply: a private origin needs them."""

    def said(*args: str) -> list[str] | None:
        asked = subprocess.run([GIT, "-C", str(root), *args], capture_output=True, text=True, timeout=30)
        return asked.stdout.splitlines() if asked.returncode == 0 else None

    configured = said("config", "--local", "--get-all", "remote.origin.url")
    if configured is None or len(configured) != 1:
        return False
    return said("config", "--get-all", "remote.origin.url") == configured == said("ls-remote", "--get-url", "origin")


def _approved(root: Path) -> bool:
    gates = _script(root, "run_gates")
    blocked, main_sha = gates.main_billing(root)
    if blocked is not None:
        return False
    try:
        report = gates.load_approvals(root)
    except (RuntimeError, ValueError):  # git failed: not known to be approved
        return False
    if report.violations or report.approvals.get("extra_billable_test_api_calls") is not True:
        return False
    return bool(gates.remote_main(root) == main_sha)


def _money(text: str, rule: TypeAdapter[float | None]) -> Decimal | None:
    """An amount above zero that goes to the API as it is given and that the API takes (`rule`, its own validator): a
    JSON number is a float there, so one that a float does not hold exactly (1e-400 would be 0) is not one."""
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount <= 0:
        return None
    sent = float(amount)
    if not (0 < sent < float("inf") and Decimal(repr(sent)) == amount):
        return None
    try:
        rule.validate_python(sent)
    except ValidationError:
        return None
    return amount


def _https(url: str) -> bool:
    """An https address with a host and nothing that could hold a secret (app.config.plain_http_url, which parses it
    without raising)."""
    return plain_http_url(url) and urlsplit(url).scheme == "https"


def refusal(
    run_live: bool,
    env: Mapping[str, str],
    is_approved: Callable[[], bool],
    *,
    showlocals: bool = False,
    optimized: bool = False,
) -> str | None:
    """Why tests/evaluation must not run, or None. The values given are never quoted (the key among them). The
    approval is asked last: it fetches origin's main."""
    if not run_live:
        return "tests/evaluation calls a real model: only as G5, with --run-live (scripts/run_gates.py --gates G5)"
    if showlocals:
        return "tests/evaluation does not run with --showlocals (-l): a failing test's locals could hold the key"
    if optimized:
        return "tests/evaluation does not run with python -O: its checks are assertions, which -O removes"
    if env.get(SWITCH) != "1":
        return f"tests/evaluation calls a real model: {SWITCH}=1 is not set"
    missing = [name for name in ENV.values() if not env.get(name)]
    if missing:
        return f"tests/evaluation needs the model and its money named: {', '.join(missing)} not set"
    if not _https(env[ENV["base_url"]]):
        return f"{ENV['base_url']} is not an https address with a host, without credentials, query or fragment"
    clear = [env[ENV["base_url"]], env[ENV["model_name"]]]  # saved and shown as they are
    if _holds(clear, SecretStr(env[ENV["api_key"]])):  # as it is, percent-decoded or JSON-escaped (C-01)
        return f"{ENV['api_key']} is in {ENV['base_url']} or {ENV['model_name']}, which are kept and shown in the clear"
    unpriced = [ENV[key] for key, rule in MONEY.items() if _money(env[ENV[key]], rule) is None]
    if unpriced:
        return f"{', '.join(unpriced)}: not an amount above zero that setAISettings takes as it is given"
    if not is_approved():
        return "tests/evaluation calls a real model: no valid human-signed extra_billable_test_api_calls (ADR-018)"
    return None


def refusal_for(config: pytest.Config) -> str | None:
    """`refusal` for this run: its options and its environment."""
    showlocals, optimized = bool(config.getoption("showlocals")), sys.flags.optimize > 0
    return refusal(
        config.getoption("--run-live"), Env(os.environ), approved, showlocals=showlocals, optimized=optimized
    )


def evaluating(items: list[pytest.Item]) -> list[pytest.Item]:
    """The items of tests/evaluation, by the path they run from with its links resolved."""
    return [item for item in items if item.path.resolve().is_relative_to(EVALUATION)]


def _test_id(item: pytest.Item) -> str:
    """An item of tests/evaluation as REQUIRED names it: its file there and its test's name, whatever the run's root."""
    name = getattr(item, "originalname", item.name)
    return f"{item.path.resolve().relative_to(EVALUATION).as_posix()}::{name}"


def filtered(config: pytest.Config, collected: list[pytest.Item], items: list[pytest.Item]) -> str | None:
    """Why the run is not G5 run whole, or None: `collected` is tests/evaluation's items before any plugin filtered
    them, `items` the run's after all of them. A run with --run-live runs tests/evaluation alone, and all of it: every
    test in REQUIRED once, every file there with its items, none of them left out (R3-01, R3-02). A run without it that
    runs none of tests/evaluation (G2, G3, G6) is not G5."""
    running = evaluating(items)
    live = bool(config.getoption("--run-live"))
    if not running and not live:
        return None
    counted = Counter(_test_id(item) for item in running)
    files = {path.resolve() for path in EVALUATION.rglob("*.py") if path.name not in ("__init__.py", "conftest.py")}
    whole = {item.nodeid for item in running} == {item.nodeid for item in collected}
    every = all(counted[name] == 1 for name in REQUIRED) and not files - {item.path.resolve() for item in running}
    alone = not live or len(running) == len(items)
    if whole and every and alone:
        return None
    return (
        "tests/evaluation runs whole as G5, and alone with --run-live: part of it was left out or other tests added"
        " (-k, -m, --deselect, --ignore, -o python_files, a path within it or beside it); G5 passes only on the"
        " evaluation set (ADR-025)"
    )


def model_from(env: Mapping[str, str]) -> LiveModel:
    """The model named in `env` (an `Env`), once `refusal` found nothing missing."""
    amounts = {key: _money(env[ENV[key]], rule) for key, rule in MONEY.items()}
    assert all(amount is not None for amount in amounts.values())
    return LiveModel(
        base_url=env[ENV["base_url"]],
        model_name=env[ENV["model_name"]],
        api_key=SecretStr(env[ENV["api_key"]]),
        input_price=amounts["input_price"] or Decimal(0),
        output_price=amounts["output_price"] or Decimal(0),
        daily_budget=amounts["daily_budget"] or Decimal(0),
    )


@dataclass(frozen=True, repr=False)
class Seen:
    """What one call through the egress came to. Shown as nothing: what the reply and the database hold (a key the
    provider echoes) would be printed with any frame that has it as an argument (R3-03)."""

    failed: str | None  # what the call raised instead of answering, if it did: the type, a Blocked's fixed reason
    status: int | None  # the status the provider's reply came with, if one came
    reply_model: str | None  # the model the provider's reply says answered (its version of it), if it says
    sent: list[str]  # the provider_type of each target the production adapter sent to over the network
    fake_hops: int  # last hops taken to the fake
    runs: list[dict[str, Any]]  # the workspace's runs
    recorded: list[Any]  # the workspace's runs and entries, decoded, to look for the key in
    given_status: int | None = None  # what send gave back to its caller, if it gave back a reply: its status
    given_model: str | None = None  # and the model it names

    def __repr__(self) -> str:
        return "Seen(...)"


@contextmanager
def _remote_allowed(live_db: LiveDatabase) -> Iterator[None]:
    """The instance switch allow_remote_providers on for the call, then as it was (other tests share the database)."""
    with live_db.admin() as su:
        was = su.execute("SELECT value::text FROM instance_settings WHERE key = 'allow_remote_providers'").fetchone()
        su.execute(ALLOW_REMOTE)
    try:
        yield
    finally:
        with live_db.admin() as su:
            if was is None:
                su.execute("DELETE FROM instance_settings WHERE key = 'allow_remote_providers'")
            else:
                restore = "UPDATE instance_settings SET value = %s::jsonb WHERE key = 'allow_remote_providers'"
                su.execute(restore, (was[0],))


@dataclass(frozen=True, repr=False)
class _Posted:
    """What one call of the production adapter's network send came to: whether writing the request had begun, the
    status if one arrived, and the reply's body if it came whole."""

    provider_type: str
    written: bool
    status: int | None
    body: bytes | None


@contextmanager
def _watched(posted: list[_Posted], hops: list[None]) -> Iterator[None]:
    """Notes what each network send of the production adapter came to and each last hop to the fake, and lets them
    go on: a reply the egress then refuses is still what the provider said (R3-06); a send refused, or ended by the
    last decision, before anything was written was not one, and a reply cut short still had its status
    (outbound.Unavailable, R4-05, C-03)."""
    post, hop = outbound.post_json, egress._fake_hop

    def posting(config: AppConfig, target: Any, *args: Any, **kwargs: Any) -> Any:
        given, began = kwargs.get("ready"), list[None]()

        def ready() -> None:  # outbound calls it right before anything is written (with the last decision's locks)
            if given is not None:
                given()
            began.append(None)

        try:
            reply = post(config, target, *args, **{**kwargs, "ready": ready})
        except outbound.Unavailable as failure:
            posted.append(_Posted(target.provider_type, failure.sent, failure.status, None))
            raise
        except outbound.Refused:  # refused before connecting: nothing written
            posted.append(_Posted(target.provider_type, False, None, None))
            raise
        except BaseException:  # written if it got past ready(): the last decision raising is not a send (C-03)
            posted.append(_Posted(target.provider_type, bool(began), None, None))
            raise
        posted.append(_Posted(target.provider_type, True, reply.status, reply.body))
        return reply

    def hopping(*args: Any, **kwargs: Any) -> Any:
        hops.append(None)
        return hop(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(outbound, "post_json", posting)  # the module egress sends through
        patch.setattr(egress, "_fake_hop", hopping)
        yield


def exercise(
    live_db: LiveDatabase, config: AppConfig, account: Account, model: LiveModel, *, trust: Path | None = None
) -> Seen:
    """Saves the model as the workspace's one entry through setAISettings, with AI on, remote calls for public content
    and the daily budget, then makes one call to it with synthetic text through the egress, as the production entry
    points do: no fake registered anywhere. `trust`: a test's certificates, for a local endpoint."""
    if config.secret_key is None:  # a master key for this run only: the key is stored encrypted (ADR-036 point 1)
        master = SecretStr(base64.b64encode(secrets.token_bytes(32)).decode())
        config = config.model_copy(update={"secret_key": master})
    with _remote_allowed(live_db):
        saved = _saved(config, account, model)
        return _called(live_db, config, account, saved, trust)


def _saved(config: AppConfig, account: Account, model: LiveModel) -> dict[str, Any]:
    """The model saved as the workspace's one entry through setAISettings; the entry as the API gives it back."""
    __tracebackhide__ = True  # its locals hold the key: a traceback leaves this frame out
    app = create_app(config)  # as the API starts: create_app registers a fake only when a test hands it one
    try:
        page = browser(app)
        csrf = sign_in(page, account)
        entry = {
            "name": "G5",
            "location": "remote",
            "role": "generation",
            "provider_type": "openai_compatible",
            "base_url": model.base_url,
            "model_name": model.model_name,
            "enabled": True,
            "api_key": model.api_key.get_secret_value(),
            "input_price": float(model.input_price),  # exactly the amount (refusal)
            "output_price": float(model.output_price),
        }
        body = {
            "enabled": True,
            "remote_content_policy": "public_only",
            "daily_budget": float(model.daily_budget),
            "embedding_dimension": 1024,
            "output_locale": None,
            "routing": NO_ROUTING,
            "providers": [entry],
        }
        raised: str | None = None
        try:  # what the API raises (the client passes it on) carries the key in its frames' arguments
            answer = page.put("/api/v1/settings/ai", json=body, headers=writes(csrf))
            status = answer.status_code
            providers: list[dict[str, Any]] = answer.json()["providers"] if status == 200 else []
        except Exception as error:  # only its type is passed on, below, outside this block
            raised = type(error).__name__
        del entry, body
        if raised is not None:  # raised here, not in the except block: nothing of the first is chained to it
            raise AssertionError(f"setAISettings raised {raised}")
        assert status == 200, f"setAISettings answered {status}"  # not its body: nothing given is quoted
        assert len(providers) == 1
        return providers[0]
    finally:
        app.state.engine.dispose()


def _called(
    live_db: LiveDatabase, config: AppConfig, account: Account, saved: dict[str, Any], trust: Path | None
) -> Seen:
    """One call to the entry saved, through the egress with no fake; what it came to, a call that raised included:
    once sent it may be paid for, and its runs are read before the test database goes (R2-05)."""
    engine = create_db_engine(config.database_url, pool_size=2)  # the runtime role, as the worker's
    posted: list[_Posted] = []
    hops: list[None] = []
    reply: outbound.Reply | None = None
    failed: str | None = None
    try:
        made = Call(account.workspace_id, account.user_id, uuid.UUID(saved["id"]), (), "summarize", "g5", PAYLOAD)
        with _watched(posted, hops):
            reply = send(engine, config, made, timeout=60, trust=trust)
    except Blocked as blocked:  # its reason is a fixed code
        failed = f"Blocked: {blocked.reason}"
    except Exception as error:  # its message and frames could hold the key: only its type is kept
        failed = type(error).__name__
    finally:
        engine.dispose()
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT state, provider_config_id, model_version, input_tokens, output_tokens, reserved_cost, actual_cost,"
            " result FROM ai_runs WHERE workspace_id = %s ORDER BY created_at, id",
            (account.workspace_id,),
        ).fetchall()
        recorded = su.execute(  # decoded, not as text: a key's quotes and backslashes are escaped there (R2-04)
            "SELECT coalesce((SELECT jsonb_agg(to_jsonb(r)) FROM ai_runs r WHERE workspace_id = %s), '[]'),"
            " coalesce((SELECT jsonb_agg(to_jsonb(p)) FROM provider_configs p WHERE workspace_id = %s), '[]')",
            (account.workspace_id, account.workspace_id),
        ).fetchone()
    keys = ("state", "entry", "model_version", "input_tokens", "output_tokens", "reserved", "actual_cost", "result")
    runs = [dict(zip(keys, row, strict=True)) | {"saved": saved["id"]} for row in rows]
    # What the provider said, if it said anything, and apart from it what send gave back to its caller (C-04).
    last = posted[-1] if posted else None
    status = None if last is None else last.status
    named = None if last is None or last.body is None else _reply_model(last.body)
    given = reply if isinstance(reply, outbound.Reply) else None
    given_model = None if given is None else _reply_model(given.body)
    sent = [each.provider_type for each in posted if each.written]
    return Seen(
        failed, status, named, sent, len(hops), runs, list(recorded or ()),
        None if given is None else given.status, given_model,
    )  # fmt: skip


def _reply_model(body: bytes) -> str | None:
    """The model the reply names, read as the adapter reads a reply (adapter.parse: no exception, a reply nested too
    deep included, R4-03); None if it names none."""
    parsed = adapter.parse(body)
    named = parsed.get("model") if isinstance(parsed, dict) else None
    return named if isinstance(named, str) else None


def _holds(value: Any, secret: SecretStr) -> bool:
    """Whether the key is in any string of `value`, its mappings' keys included: as it is, as JSON writes it out (a
    quote or a backslash escaped) in a string that holds JSON, or in the string percent-decoded once (an address, a
    model name, C-01). Walked without recursion, however deep, and given the key as a SecretStr: no frame of it shows
    the key as an argument (R4-03)."""
    key = secret.get_secret_value()
    forms = (key, json.dumps(key, ensure_ascii=False)[1:-1])
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if any(form in text for text in (item, unquote(item)) for form in forms):
                return True
        elif isinstance(item, Mapping):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list | tuple):
            stack.extend(item)
    return False


def check(seen: Seen, model: LiveModel) -> None:
    """The call went through the production adapter to the model, not the fake, its reply names the model's version,
    and its run records the model, its usage and its cost; the key is nowhere in what is recorded. Nothing here quotes
    the key if it fails."""
    assert seen.failed is None, f"the call did not answer: {seen.failed}"
    assert seen.status == 200, "the provider answered 200"
    named = seen.reply_model
    assert isinstance(named, str) and named.strip(), "the reply names the model's version (docs/18)"
    assert seen.given_status == seen.status, "send gave its caller a reply, with the provider's status (C-04)"
    assert seen.given_model == named, "and with the version the provider named"
    assert seen.sent == ["openai_compatible"], "one request over the network, by the production adapter"
    assert seen.fake_hops == 0, "nothing went to the fake"
    assert len(seen.runs) == 1, "one run"
    (run,) = seen.runs
    assert run["state"] == "succeeded"
    assert str(run["entry"]) == run["saved"]
    assert run["model_version"] == model.model_name
    identity = run["result"]["model"]
    assert identity["provider_type"] == "openai_compatible" and identity["location"] == "remote"
    assert identity["model_name"] == model.model_name
    assert run["input_tokens"] is not None and run["input_tokens"] > 0, "the usage is kept"
    assert run["output_tokens"] is not None and run["output_tokens"] > 0, "the usage is kept"
    assert Decimal(run["reserved"]) <= model.daily_budget, "the call's ceiling was reserved within the day's budget"
    assert run["actual_cost"] is not None, "the cost is kept"
    if _holds(seen.recorded, model.api_key):  # not an assertion: python -O would remove it
        raise AssertionError("the key is recorded")


def record(seen: Seen, model: LiveModel, into: Path = EVIDENCE) -> Path:
    """What a call to a real model came to, kept after the test database is gone (docs/18: the model's version and
    the usage): the model asked for and the version the provider's reply names, what send gave back to its caller,
    what the call raised if it did, each run's state, tokens and cost. Nothing of the key or the text: looked for in
    each value before anything is written (R2-04)."""
    at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    evidence = {
        "at": at,
        "base_url": model.base_url,
        "model_name": model.model_name,
        "reply_model": seen.reply_model,
        "failed": seen.failed,
        "status": seen.status,
        "given": {"status": seen.given_status, "reply_model": seen.given_model},  # what send gave back to its caller
        "sent": seen.sent,
        "fake_hops": seen.fake_hops,
        "runs": [
            {
                key: None if run[key] is None else str(run[key])
                for key in ("state", "model_version", "input_tokens", "output_tokens", "reserved", "actual_cost")
            }
            for run in seen.runs
        ],
        "prices": {"input": str(model.input_price), "output": str(model.output_price)},
        "daily_budget": str(model.daily_budget),
    }
    text = json.dumps(evidence, indent=1)  # ASCII: a reply's lone surrogate is written escaped, not refused by UTF-8
    if _holds(evidence, model.api_key) or _holds(text, model.api_key):  # not an assertion: -O would remove it (R3-05)
        raise AssertionError("the key would be written")
    into.mkdir(parents=True, exist_ok=True)
    path = into / f"{at.replace(':', '')}-{uuid.uuid4().hex[:8]}.json"
    path.write_text(text, encoding="utf-8")
    return path
