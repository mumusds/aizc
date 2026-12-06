"""G5's entry (ADR-036 point 12): a real model, called through the production adapter, only when everything that
allows it is there. tests/evaluation holds the tests that call one. A run that collects any of them without all of
these stops before any test starts (tests/conftest.py), and each such test checks them again before it calls
(`allowed`):

- `--run-live`, which only the G5 command in quality/gates.json passes;
- no `--showlocals`: a failing test's locals could hold the key;
- TECHVAULT_RUN_LIVE_TESTS=1;
- the model and its money, all named: TECHVAULT_LIVE_BASE_URL (an https address with a host and nothing that could
  hold a secret), TECHVAULT_LIVE_MODEL, TECHVAULT_LIVE_API_KEY (a key of its own with a spending cap, docs/40),
  TECHVAULT_LIVE_INPUT_PRICE and TECHVAULT_LIVE_OUTPUT_PRICE (US dollars per million tokens, what the provider
  charges), TECHVAULT_LIVE_DAILY_BUDGET (US dollars: the workspace's daily budget, against which each call's
  ceiling is reserved before it is sent, ADR-036 points 3 and 5); each amount above zero and sent as it is given;
- the human-signed `extra_billable_test_api_calls`, decided as scripts/run_gates.py decides before it starts G5: valid
  on origin's main fetched now and here (scripts/approvals.py, ADR-018), origin's main not moved since (docs/40
  section 7: a withdrawal on main stops a branch that has not merged it). Asked last: it fetches.

No refusal quotes a value given. A call is checked to have gone through the production adapter and not the fake
(`check`): the app and the egress get no fake, the entry is an openai_compatible one, the request went over the
network (outbound.post_json), never to the fake's last hop, and the run records the model, its usage and its cost,
never the key. What the call came to is written to reports/runtime/g5/ (`record`): the model and the version its
reply names, the tokens and the cost, nothing of the key or the text. tests/security checks the same on a local https
endpoint, without a real model or any cost (test_live_model_entry.py).
"""

import base64
import importlib.util
import json
import secrets
import sys
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import urlsplit

import pytest
from conftest import Account, LiveDatabase, browser, sign_in, writes
from pydantic import SecretStr

from app.ai import egress, outbound
from app.ai.egress import Call, send
from app.config import AppConfig, plain_http_url
from app.db import create_db_engine
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
EVALUATION = ROOT / "tests" / "evaluation"
EVIDENCE = ROOT / "reports" / "runtime" / "g5"
SWITCH = "TECHVAULT_RUN_LIVE_TESTS"
ENV = {
    "base_url": "TECHVAULT_LIVE_BASE_URL",
    "model_name": "TECHVAULT_LIVE_MODEL",
    "api_key": "TECHVAULT_LIVE_API_KEY",
    "input_price": "TECHVAULT_LIVE_INPUT_PRICE",
    "output_price": "TECHVAULT_LIVE_OUTPUT_PRICE",
    "daily_budget": "TECHVAULT_LIVE_DAILY_BUDGET",
}
MONEY = ("input_price", "output_price", "daily_budget")
ALLOW_REMOTE = (
    "INSERT INTO instance_settings(key, value) VALUES ('allow_remote_providers', 'true')"
    " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"
)
NO_ROUTING = dict.fromkeys(("generation_public", "generation_private", "embedding", "rerank"))
# Synthetic text only: nothing of anyone's content goes to the model (AGENTS.md).
PAYLOAD = {"messages": [{"role": "user", "content": "Reply with the single word: ok"}], "max_tokens": 16}


@dataclass(frozen=True)
class LiveModel:
    base_url: str
    model_name: str
    api_key: SecretStr = field(repr=False)
    input_price: Decimal
    output_price: Decimal
    daily_budget: Decimal


def _script(root: Path, name: str) -> ModuleType:
    """One of root's scripts/, loaded as a module (they are not a package)."""
    spec = importlib.util.spec_from_file_location(name, root / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look themselves up; one loaded from another root is not reused
    spec.loader.exec_module(module)
    return module


def approved(root: Path = ROOT) -> bool:
    """Whether a real model may be paid for now, decided as scripts/run_gates.py decides before it starts G5: the
    approval valid on origin's main fetched now (main_billing), then here, then origin's main not moved since."""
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


def _money(text: str) -> Decimal | None:
    """An amount above zero that goes to the API as it is given: a JSON number is a float there, so one that a float
    does not hold exactly (1e-400 would be 0) is not one."""
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount <= 0:
        return None
    sent = float(amount)
    return amount if 0 < sent < float("inf") and Decimal(repr(sent)) == amount else None


def _https(url: str) -> bool:
    """An https address with a host and nothing that could hold a secret (app.config.plain_http_url, which parses it
    without raising)."""
    return plain_http_url(url) and urlsplit(url).scheme == "https"


def refusal(
    run_live: bool, env: Mapping[str, str], is_approved: Callable[[], bool], *, showlocals: bool = False
) -> str | None:
    """Why tests/evaluation must not run, or None. The values given are never quoted (the key among them). The
    approval is asked last: it fetches origin's main."""
    if not run_live:
        return "tests/evaluation calls a real model: only as G5, with --run-live (scripts/run_gates.py --gates G5)"
    if showlocals:
        return "tests/evaluation does not run with --showlocals (-l): a failing test's locals could hold the key"
    if env.get(SWITCH) != "1":
        return f"tests/evaluation calls a real model: {SWITCH}=1 is not set"
    missing = [name for name in ENV.values() if not env.get(name)]
    if missing:
        return f"tests/evaluation needs the model and its money named: {', '.join(missing)} not set"
    if not _https(env[ENV["base_url"]]):
        return f"{ENV['base_url']} is not an https address with a host, without credentials, query or fragment"
    unpriced = [ENV[key] for key in MONEY if _money(env[ENV[key]]) is None]
    if unpriced:
        return f"{', '.join(unpriced)}: not an amount above zero that a JSON number holds exactly"
    if not is_approved():
        return "tests/evaluation calls a real model: no valid human-signed extra_billable_test_api_calls (ADR-018)"
    return None


def refusal_for(config: pytest.Config, env: Mapping[str, str]) -> str | None:
    return refusal(config.getoption("--run-live"), env, approved, showlocals=bool(config.getoption("showlocals")))


def model_from(env: Mapping[str, str]) -> LiveModel:
    """The model named in `env`, once `refusal` found nothing missing."""
    amounts = {key: _money(env[ENV[key]]) for key in MONEY}
    assert all(amount is not None for amount in amounts.values())
    return LiveModel(
        base_url=env[ENV["base_url"]],
        model_name=env[ENV["model_name"]],
        api_key=SecretStr(env[ENV["api_key"]]),
        input_price=amounts["input_price"] or Decimal(0),
        output_price=amounts["output_price"] or Decimal(0),
        daily_budget=amounts["daily_budget"] or Decimal(0),
    )


@dataclass(frozen=True)
class Seen:
    """What one call through the egress came to."""

    status: int
    reply_model: str | None  # the model the reply says answered (the provider's version of it), if it says
    sent: list[str]  # the provider_type of each target the production adapter sent to over the network
    fake_hops: int  # last hops taken to the fake
    runs: list[dict[str, Any]]  # the workspace's runs
    recorded: str = field(repr=False)  # the workspace's runs and entries as text, to look for the key in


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


@contextmanager
def _watched(sent: list[str], hops: list[None]) -> Iterator[None]:
    """Notes each network send of the production adapter and each last hop to the fake, and lets them go on."""
    post, hop = outbound.post_json, egress._fake_hop

    def posting(config: AppConfig, target: Any, *args: Any, **kwargs: Any) -> Any:
        sent.append(target.provider_type)
        return post(config, target, *args, **kwargs)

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
        answer = page.put("/api/v1/settings/ai", json=body, headers=writes(csrf))
        del entry, body
        status = answer.status_code
        assert status == 200, f"setAISettings answered {status}"  # not its body: nothing given is quoted
        providers: list[dict[str, Any]] = answer.json()["providers"]
        assert len(providers) == 1
        return providers[0]
    finally:
        app.state.engine.dispose()


def _called(
    live_db: LiveDatabase, config: AppConfig, account: Account, saved: dict[str, Any], trust: Path | None
) -> Seen:
    """One call to the entry saved, through the egress with no fake; what it came to."""
    engine = create_db_engine(config.database_url, pool_size=2)  # the runtime role, as the worker's
    sent: list[str] = []
    hops: list[None] = []
    try:
        made = Call(account.workspace_id, account.user_id, uuid.UUID(saved["id"]), (), "summarize", "g5", PAYLOAD)
        with _watched(sent, hops):
            reply = send(engine, config, made, timeout=60, trust=trust)
    finally:
        engine.dispose()
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT state, provider_config_id, model_version, input_tokens, output_tokens, reserved_cost, actual_cost,"
            " result FROM ai_runs WHERE workspace_id = %s ORDER BY created_at, id",
            (account.workspace_id,),
        ).fetchall()
        text = su.execute(
            "SELECT concat_ws(' ', (SELECT string_agg(r::text, ' ') FROM ai_runs r WHERE workspace_id = %s),"
            " (SELECT string_agg(p::text, ' ') FROM provider_configs p WHERE workspace_id = %s))",
            (account.workspace_id, account.workspace_id),
        ).fetchone()
    keys = ("state", "entry", "model_version", "input_tokens", "output_tokens", "reserved", "actual_cost", "result")
    runs = [dict(zip(keys, row, strict=True)) | {"saved": saved["id"]} for row in rows]
    return Seen(reply.status, _reply_model(reply.body), sent, len(hops), runs, text[0] if text and text[0] else "")


def _reply_model(body: bytes) -> str | None:
    try:
        named = json.loads(body).get("model")
    except (ValueError, AttributeError):
        return None
    return named if isinstance(named, str) else None


def check(seen: Seen, model: LiveModel) -> None:
    """The call went through the production adapter to the model, not the fake, and its run records the model, its
    usage and its cost; the key is nowhere in what is recorded. Nothing here quotes the key if it fails."""
    assert seen.status == 200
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
    leaked = model.api_key.get_secret_value() in seen.recorded
    assert not leaked, "the key is recorded"


def record(seen: Seen, model: LiveModel, into: Path = EVIDENCE) -> Path:
    """What a call to a real model came to, kept after the test database is gone (docs/18: the model's version and
    the usage): the model asked for and the version the reply names, each run's state, tokens and cost. Nothing of
    the key or the text."""
    at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    evidence = {
        "at": at,
        "base_url": model.base_url,
        "model_name": model.model_name,
        "reply_model": seen.reply_model,
        "status": seen.status,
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
    text = json.dumps(evidence, ensure_ascii=False, indent=1)
    leaked = model.api_key.get_secret_value() in text
    assert not leaked, "the key would be written"
    into.mkdir(parents=True, exist_ok=True)
    path = into / f"{at.replace(':', '')}-{uuid.uuid4().hex[:8]}.json"
    path.write_text(text, encoding="utf-8")
    return path
