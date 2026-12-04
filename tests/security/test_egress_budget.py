"""T029 slice 2: a remote call's cost ceiling, its reservation and the day's budget (ADR-036 points 3 and 5).

The ceiling is checked by its own arithmetic here: the bytes the request sends (the body with the entry's model, as
JSON in UTF-8), 16 tokens for each message and 1,024 for the call, at the input price; the most tokens it may write at
the output price; exactly, in dollars per million tokens.
"""

import json
import threading
import uuid
from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from conftest import Account, LiveDatabase
from sqlalchemy import Engine
from test_egress import cfg, runs, settings, waiting_on_a_lock
from test_egress_settlement import NOWHERE, PRICES, add_entry, settled

from app.ai import egress
from app.ai.egress import Blocked, Call, send
from app.ai.fake import Fake
from app.config import AppConfig, HostModel
from app.db import create_db_engine

ASK = {"messages": [{"role": "user", "content": "héllo"}], "max_tokens": 100}
CENT_A_10K = {"input": 0, "output": 1}  # $1 per million output tokens: 10,000 of them cost $0.01; input is free
TEXT_PART = {"type": "text", "text": "t"}
TEN_K = {"messages": [{"role": "user", "content": "x"}], "max_tokens": 10_000}  # a ceiling of $0.01 at CENT_A_10K


@pytest.fixture
def engine(live_config: AppConfig) -> Iterator[Engine]:
    engine = create_db_engine(live_config.database_url, pool_size=2)  # the runtime role, as the API and worker
    yield engine
    engine.dispose()


@pytest.fixture
def remote_allowed(live_db: LiveDatabase) -> Iterator[None]:
    """The instance switch allow_remote_providers, on for one test."""
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO instance_settings(key, value) VALUES ('allow_remote_providers', 'true')"
            " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"
        )
    yield
    with live_db.admin() as su:
        su.execute("DELETE FROM instance_settings WHERE key = 'allow_remote_providers'")


def ask(account: Account, entry: uuid.UUID, body: dict[str, Any]) -> Call:
    return Call(account.workspace_id, account.user_id, entry, (), "summarize", "p1", body)


def ceiling(body: dict[str, Any], prices: dict[str, Any], *, messages: int, outputs: int) -> Decimal:
    sent = len(json.dumps(body | {"model": "fake-m"}, ensure_ascii=False).encode("utf-8"))
    inputs = sent + 16 * messages + 1024
    return (inputs * Decimal(str(prices["input"])) + outputs * Decimal(str(prices["output"]))).scaleb(-6)


def budget(live_db: LiveDatabase, account: Account, amount: str | None) -> None:
    with live_db.admin() as su:
        su.execute("UPDATE ai_settings SET daily_budget = %s WHERE workspace_id = %s", (amount, account.workspace_id))


def spent(
    live_db: LiveDatabase, account: Account, entry: uuid.UUID, actual: str | None, *, reserved: str = "0",
    no_ceiling: bool = False, days_ago: int = 0,
) -> None:  # fmt: skip
    """A run of the workspace recorded `days_ago` days ago, at this actual cost (None: not known) and reservation."""
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO ai_runs(workspace_id, provider_config_id, purpose, input_hash, prompt_version, model_version,"
            " state, result, reserved_cost, actual_cost, created_at) VALUES (%s, %s, 'summarize', repeat('0', 64),"
            " 'p1', 'm', %s, %s, %s, %s, now() - make_interval(days => %s))",
            (
                account.workspace_id, entry, "running" if actual is None else "succeeded",
                json.dumps({"ceiling_unknown": True} if no_ceiling else {}), reserved, actual, days_ago,
            ),
        )  # fmt: skip


def last_run(live_db: LiveDatabase, account: Account) -> tuple[Decimal, Decimal | None, dict[str, Any]]:
    """The last run's reserved_cost, actual_cost and result."""
    with live_db.admin() as su:
        row = su.execute(
            "SELECT reserved_cost, actual_cost, result FROM ai_runs WHERE workspace_id = %s"
            " ORDER BY created_at DESC, id DESC LIMIT 1",
            (account.workspace_id,),
        ).fetchone()
    assert row is not None
    return row[0], row[1], row[2]


@pytest.mark.parametrize(
    ("body", "messages", "outputs"),
    [
        (ASK, 1, 100),
        (  # two messages; the larger of max_tokens and max_completion_tokens; tools are sent, so counted
            {
                "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": [TEXT_PART]}],
                "max_tokens": 100, "max_completion_tokens": 300,
                "tools": [{"type": "function", "function": {"name": "f"}}],
            },
            2, 300,
        ),
    ],
)  # fmt: skip
def test_a_remote_call_reserves_its_ceiling_at_the_entry_s_prices(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, body: dict[str, Any], messages: int, outputs: int,
) -> None:  # fmt: skip
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    send(engine, live_config, ask(account, entry, body), fake=Fake())
    reserved, _, result = last_run(live_db, account)
    assert reserved == ceiling(body, PRICES, messages=messages, outputs=outputs)
    assert "ceiling_unknown" not in result


def test_a_remote_call_with_a_price_not_known_and_no_budget_reserves_nothing_and_is_marked(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices={"input": 1, "output": None})
    send(engine, live_config, ask(account, entry, ASK), fake=Fake())
    reserved, _, result = last_run(live_db, account)
    assert reserved == Decimal(0)
    assert result["ceiling_unknown"] is True


@pytest.mark.parametrize(
    "change",
    [
        {"max_tokens": None},
        {"max_tokens": "100"},
        {"max_tokens": True},
        {"max_tokens": -1},
        {"max_tokens": 1.5},
        {"max_tokens": 2**63},
        {"n": 2},
        {"n": True},
        {"best_of": 2},
        {"max_completion_tokens": "300"},
        {
            "messages": [
                {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "https://x.test/a.png"}}]}
            ]
        },
        {"messages": [{"role": "user", "content": [{"text": "a part with no type"}]}]},
    ],
)
def test_a_remote_request_its_ceiling_would_not_bound_is_refused(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, change: dict[str, Any],
) -> None:  # fmt: skip
    """ADR-036 point 3: one candidate only, the most tokens it may write given, and nothing a ceiling counted in
    bytes cannot bound (an image costs tokens its URL's bytes do not)."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    fake = Fake()
    body = {k: v for k, v in (ASK | change).items() if v is not None}
    with pytest.raises(Blocked, match="bad_payload"):
        send(engine, live_config, ask(account, entry, body), fake=fake)
    assert fake.calls == []
    assert runs(live_db, account)[-1] == ("failed", {"error": "bad_payload"})
    assert last_run(live_db, account)[:2] == (Decimal(0), Decimal(0))
    # positive controls: one candidate said outright, text parts, a smaller max_completion_tokens
    fine = ASK | {"n": 1, "best_of": 1, "max_completion_tokens": 5}
    send(
        engine,
        live_config,
        ask(account, entry, fine | {"messages": [{"role": "user", "content": [TEXT_PART]}]}),
        fake=fake,
    )
    assert fake.calls == [(entry, "summarize")]


def test_a_host_call_needs_no_ceiling_and_is_not_held_to_the_budget(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
) -> None:  # fmt: skip
    """ADR-036 point 5: only remote entries are checked; with the budget spent, a host call still goes, and it needs
    no max_tokens, as it costs nothing."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "0")
    config = cfg(live_config, HostModel(base_url=NOWHERE, provider_type="fake", role="generation", model_name="fake-m"))
    entry = add_entry(live_db, account, "host", NOWHERE)
    send(engine, config, ask(account, entry, {"messages": ASK["messages"]}), fake=Fake())
    assert last_run(live_db, account)[:2] == (Decimal(0), Decimal(0))


@pytest.mark.parametrize(
    ("amount", "earlier", "prices", "reason"),
    [
        ("0", [], {"input": 0, "output": 0}, "budget_exhausted"),  # spent already, even for a call that costs 0
        ("1.00", [{"actual": "0.99"}], CENT_A_10K, None),  # the ceiling fits to the cent
        ("1.00", [{"actual": "0.991"}], CENT_A_10K, "budget_exhausted"),
        ("1.00", [{"actual": "1.00"}], {"input": 0, "output": 0}, "budget_exhausted"),
        ("1.00", [{"actual": None, "reserved": "0.995"}], CENT_A_10K, "budget_exhausted"),  # a reservation counts
        ("1.00", [{"actual": "5", "days_ago": 1}], CENT_A_10K, None),  # yesterday's spending does not
        ("1.00", [{"actual": None, "no_ceiling": True}], CENT_A_10K, "spend_unknown"),
        ("1.00", [{"actual": None, "no_ceiling": True, "days_ago": 1}], CENT_A_10K, None),
        ("1.00", [{"actual": "0.5", "no_ceiling": True}], CENT_A_10K, None),  # its cost is known now
        ("1.00", [{"actual": "1e131071"}], CENT_A_10K, "budget_exhausted"),  # however large: no overflow
        ("1.00", [{"actual": "9e131071"}, {"actual": "9e131071"}], CENT_A_10K, "budget_exhausted"),
        ("1.00", [], {"input": 0, "output": None}, "price_unknown"),
        # a price stored other than by setAISettings that makes a ceiling numeric cannot hold: not known
        ("1.00", [], '{"input": 1e-16383, "output": 1}', "price_unknown"),
    ],
)
def test_a_remote_call_is_reserved_only_within_the_day_s_budget(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, amount: str, earlier: list[dict[str, Any]], prices: dict[str, Any] | str,
    reason: str | None,
) -> None:  # fmt: skip
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, amount)
    entry = add_entry(live_db, account, "remote", "", prices=prices)
    for run in earlier:
        spent(live_db, account, entry, **run)
    fake = Fake()
    if reason is None:
        send(engine, live_config, ask(account, entry, TEN_K), fake=fake)
        assert last_run(live_db, account)[0] == Decimal("0.01")
        assert fake.calls == [(entry, "summarize")]
        return
    with pytest.raises(Blocked, match=reason):
        send(engine, live_config, ask(account, entry, TEN_K), fake=fake)
    assert fake.calls == []
    assert runs(live_db, account)[-1] == ("failed", {"error": reason})
    assert last_run(live_db, account)[:2] == (Decimal(0), Decimal(0))  # neither reserved nor spent


def _reprice(prices: str) -> Callable[[LiveDatabase, Account, uuid.UUID], None]:
    def change(live_db: LiveDatabase, account: Account, entry: uuid.UUID) -> None:
        with live_db.admin() as su:
            su.execute(
                "UPDATE provider_configs SET capabilities = %s WHERE id = %s", ('{"prices": ' + prices + "}", entry)
            )

    return change


def _rebudget(amount: str | None) -> Callable[[LiveDatabase, Account, uuid.UUID], None]:
    return lambda live_db, account, entry: budget(live_db, account, amount)


def _unknown_spending(live_db: LiveDatabase, account: Account, entry: uuid.UUID) -> None:
    spent(live_db, account, entry, None, no_ceiling=True)


def _budget_over_unknown_spending(live_db: LiveDatabase, account: Account, entry: uuid.UUID) -> None:
    """ADR-036's acceptance: after a call whose price and cost are not known, a budget set while another call (its
    price known, its ceiling reserved) resolves its address stops that one."""
    _unknown_spending(live_db, account, entry)
    budget(live_db, account, "1.00")


def _yesterday(live_db: LiveDatabase, account: Account, entry: uuid.UUID) -> None:
    with live_db.admin() as su:
        su.execute(
            "UPDATE ai_runs SET created_at = created_at - interval '1 day' WHERE id ="
            " (SELECT id FROM ai_runs WHERE workspace_id = %s ORDER BY created_at DESC LIMIT 1)",
            (account.workspace_id,),
        )


@pytest.mark.parametrize(
    ("amount", "change", "reason"),
    [
        (None, _reprice('{"input": 0, "output": 2}'), "price_changed"),
        (None, _reprice('{"input": 0.000, "output": 1.0}'), None),  # the same prices in other digits
        (None, _reprice('{"input": 0, "output": null}'), "price_changed"),
        ("1.00", _reprice('{"input": 0, "output": null}'), "price_unknown"),
        (None, _rebudget("0.00"), "budget_exhausted"),  # a budget set meanwhile, with no room
        ("1.00", _rebudget("0.01"), None),  # room for this call exactly: its reservation counts once
        ("1.00", _unknown_spending, "spend_unknown"),
        (None, _budget_over_unknown_spending, "spend_unknown"),
        (None, _yesterday, "day_changed"),
    ],
)
def test_the_last_decision_checks_the_prices_and_the_budget_again(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, monkeypatch: pytest.MonkeyPatch, amount: str | None,
    change: Callable[[LiveDatabase, Account, uuid.UUID], None], reason: str | None,
) -> None:  # fmt: skip
    """What changes once the call is recorded and before its request is written (here, right before the last hop)
    is what the last decision sees; a call it stops costs 0, its reservation kept on record."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, amount)
    entry = add_entry(live_db, account, "remote", "", prices=CENT_A_10K)
    hop = egress._fake_hop

    def changed_first(*args: Any) -> Any:
        change(live_db, account, entry)
        return hop(*args)

    monkeypatch.setattr(egress, "_fake_hop", changed_first)
    fake = Fake()
    if reason is None:
        send(engine, live_config, ask(account, entry, TEN_K), fake=fake)
        assert fake.calls == [(entry, "summarize")]
        return
    with pytest.raises(Blocked, match=reason):
        send(engine, live_config, ask(account, entry, TEN_K), fake=fake)
    assert fake.calls == []
    assert _reserved_run(live_db, account) == ("failed", reason, Decimal("0.01"), Decimal(0))


def _reserved_run(live_db: LiveDatabase, account: Account) -> tuple[str, str, Decimal, Decimal | None]:
    """The state, error, reservation and actual cost of the one run with a reservation (the call's own; what a test
    adds meanwhile reserves nothing)."""
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT state, result->>'error', reserved_cost, actual_cost FROM ai_runs"
            " WHERE workspace_id = %s AND reserved_cost > 0",
            (account.workspace_id,),
        ).fetchall()
    assert len(rows) == 1
    return rows[0][0], rows[0][1], rows[0][2], rows[0][3]


def test_recording_a_call_waits_for_the_settings_row(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """Reservations of a workspace come one at a time (ADR-036 point 5): recording a call takes the settings row FOR
    NO KEY UPDATE, so while a last decision holds it FOR SHARE the call waits, and at its deadline ends with no run
    (it never got to its entry)."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    outcome: list[str] = []

    def calling() -> None:
        try:
            send(engine, live_config, ask(account, entry, ASK), timeout=2, fake=Fake())
            outcome.append("sent")
        except Blocked as exc:
            outcome.append(exc.reason)

    with psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR SHARE", (account.workspace_id,))
        sender = threading.Thread(target=calling)
        sender.start()
        assert waiting_on_a_lock(live_db, "FOR NO KEY UPDATE")
        sender.join(10)
    assert outcome == ["timed_out"]
    assert runs(live_db, account) == []
    send(engine, live_config, ask(account, entry, ASK), fake=Fake())  # positive control: the row let go
    assert settled(live_db, account)[0] == "succeeded"
