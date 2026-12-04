"""T029 slice 2: a remote call's cost ceiling, its reservation and the day's budget (ADR-036 points 3 and 5).

The ceiling is checked by its own arithmetic here: the bytes (UTF-8) of the text the request sends, counted by hand
for each case (each message's content and name, a named tool choice's name and the stop sequences as text, not as
JSON escapes them; its tools and response format as compact JSON, written out by hand), 16 tokens for each message and
1,024 for the call, at the input price; the most tokens it may write at the output price; exactly, in dollars per
million tokens.
"""

import json
import socket
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from conftest import Account, LiveDatabase
from psycopg import sql
from sqlalchemy import Engine, event, text
from test_egress import ADAPTER, VALID, cfg, runs, settings, url, waiting_on_a_lock
from test_egress_settlement import NOWHERE, PRICES, add_entry, settled
from test_outbound import Recorder, allow

from app.ai import adapter, egress
from app.ai.egress import Blocked, Call, send
from app.ai.fake import Fake
from app.config import AppConfig, HostModel
from app.db import create_db_engine

ASK = {"messages": [{"role": "user", "content": "héllo"}], "max_tokens": 100}
CENT_A_10K = {"input": 0, "output": 1}  # $1 per million output tokens: 10,000 of them cost $0.01; input is free
TEXT_PART = {"type": "text", "text": "t"}
TEN_K = {"messages": [{"role": "user", "content": "x"}], "max_tokens": 10_000}  # a ceiling of $0.01 at CENT_A_10K
FUNCTION = {"type": "function", "function": {"name": "f"}}
FUNCTIONS = len('[{"type":"function","function":{"name":"f"}}]')  # [FUNCTION] as compact JSON, in bytes
DROP = object()  # a field left out of the request


def nested(depth: int) -> dict[str, Any]:
    """{"p": {"p": ... {}}}, `depth` deep: `depth` bytes of text (each key), nested deeper than Python's recursion
    limit allows a recursive walk, not deeper than JSON copies it."""
    value: dict[str, Any] = {}
    for _ in range(depth):
        value = {"p": value}
    return value


DEEP = 3000


@pytest.fixture
def recorders() -> Iterator[Callable[..., Recorder]]:
    """Endpoints that record each request and answer as a model would (test_egress's)."""
    made: list[Recorder] = []

    def make(address: str = "127.0.0.1", **reply: Any) -> Recorder:
        made.append(Recorder(address, **({"body": VALID} | reply)).start())
        return made[-1]

    yield make
    for recorder in made:
        recorder.close()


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


def ceiling(prices: dict[str, Any], *, sent: int, messages: int, outputs: int) -> Decimal:
    inputs = sent + 16 * messages + 1024
    return (inputs * Decimal(str(prices["input"])) + outputs * Decimal(str(prices["output"]))).scaleb(-6)


def calling(
    engine: Engine, config: AppConfig, made: Call, fake: Fake, outcome: list[str], timeout: float
) -> threading.Thread:
    """A thread that sends `made` and records how it ended: "sent", or the reason it was refused."""

    def run() -> None:
        try:
            send(engine, config, made, timeout=timeout, fake=fake)
            outcome.append("sent")
        except Blocked as exc:
            outcome.append(exc.reason)

    return threading.Thread(target=run)


def budget(live_db: LiveDatabase, account: Account, amount: str | None) -> None:
    with live_db.admin() as su:
        su.execute("UPDATE ai_settings SET daily_budget = %s WHERE workspace_id = %s", (amount, account.workspace_id))


def spent(
    live_db: LiveDatabase, account: Account, entry: uuid.UUID, actual: str | None, *, reserved: str = "0",
    no_ceiling: bool = False, days_ago: int = 0, at: str = "",
) -> None:  # fmt: skip
    """A run of the workspace recorded `days_ago` days ago, at this actual cost (None: not known) and reservation; or
    `at` "midnight" (today's, UTC) or "before_midnight" (a microsecond before it)."""
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO ai_runs(workspace_id, provider_config_id, purpose, input_hash, prompt_version, model_version,"
            " state, result, reserved_cost, actual_cost, created_at) VALUES (%s, %s, 'summarize', repeat('0', 64),"
            " 'p1', 'm', %s, %s, %s, %s, CASE %s WHEN 'midnight' THEN date_trunc('day', now(), 'UTC')"
            " WHEN 'before_midnight' THEN date_trunc('day', now(), 'UTC') - interval '1 microsecond'"
            " ELSE now() - make_interval(days => %s) END)",
            (
                account.workspace_id, entry, "running" if actual is None else "succeeded",
                json.dumps({"ceiling_unknown": True} if no_ceiling else {}), reserved, actual, at, days_ago,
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
    ("body", "sent", "messages", "outputs"),
    [
        (ASK, 6, 1, 100),  # héllo: é is two bytes
        (  # two messages; max_tokens, whatever smaller max_completion_tokens; a tool's text is given, so counted
            {
                "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": [TEXT_PART]}],
                "max_tokens": 100, "max_completion_tokens": 50, "tools": [FUNCTION], "tool_choice": "auto",
            },
            1 + 1 + FUNCTIONS, 2, 100,
        ),
        (  # a newline and quotes count as the text has them, not as JSON escapes them; a name; a response format
            {
                "messages": [{"role": "user", "content": 'a\n"b"', "name": "ann"}], "max_tokens": 7,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "n", "schema": {"type": "object", "maxProperties": 3, "strict": False}},
                },
            },
            # 5 + 3, and the response format as compact JSON
            5 + 3 + len('{"type":"json_schema","json_schema":{"name":"n","schema":{"type":"object","maxProperties":3,'
                        '"strict":false}}}'),
            1, 7,
        ),
        (  # the function a tool choice names is given again: its name counts once more
            {
                "messages": [{"role": "developer", "content": "d"}], "max_tokens": 3, "tools": [FUNCTION],
                "tool_choice": {"type": "function", "function": {"name": "f"}},
            },
            1 + FUNCTIONS + 1, 1, 3,
        ),
        (  # stop sequences are text the request sends (ADR-036 point 3), counted as given
            {"messages": [{"role": "user", "content": "x"}], "max_tokens": 3, "stop": ["ab", "é"]},
            1 + 2 + 2, 1, 3,
        ),
        ({"messages": [{"role": "user", "content": "x"}], "max_tokens": 3, "stop": "ab"}, 1 + 2, 1, 3),
        (  # a schema nested deep: counted to its last brace, the run recorded
            {
                "messages": [{"role": "user", "content": "x"}], "max_tokens": 3,
                "tools": [{"type": "function", "function": {"name": "f", "parameters": nested(DEEP)}}],
            },
            1 + len('[{"type":"function","function":{"name":"f","parameters":') + len('{"p":') * DEEP + len("{}")
            + len("}") * DEEP + len("}}]"),
            1, 3,
        ),
    ],
)  # fmt: skip
def test_a_remote_call_reserves_its_ceiling_at_the_entry_s_prices(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, body: dict[str, Any], sent: int, messages: int, outputs: int,
) -> None:  # fmt: skip
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    send(engine, live_config, ask(account, entry, body), fake=Fake())
    reserved, _, result = last_run(live_db, account)
    assert reserved == ceiling(PRICES, sent=sent, messages=messages, outputs=outputs)
    assert "ceiling_unknown" not in result


@pytest.mark.parametrize(("newlines", "reason"), [(8960, None), (8961, "budget_exhausted")])
def test_a_ceiling_counts_the_text_a_request_gives_not_its_json(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, newlines: int, reason: str | None,
) -> None:  # fmt: skip
    """ADR-036 point 3: 8,960 newlines are 8,960 bytes of text (JSON writes each as two characters); with 16 for the
    message and 1,024 for the call that is 10,000 tokens at most, $0.01 at $1 a million: the budget exactly."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "0.01")
    entry = add_entry(live_db, account, "remote", "", prices={"input": 1, "output": 0})
    fake = Fake()
    body = {"messages": [{"role": "user", "content": "\n" * newlines}], "max_tokens": 1}
    if reason is None:
        send(engine, live_config, ask(account, entry, body), fake=fake)
        assert last_run(live_db, account)[0] == Decimal("0.01")
        assert fake.calls == [(entry, "summarize")]
        return
    with pytest.raises(Blocked, match=reason):
        send(engine, live_config, ask(account, entry, body), fake=fake)
    assert fake.calls == []


@pytest.mark.parametrize(
    "value",
    [
        {}, [], [{}, {}], "x", 0, -2.5, None, nested(40),
        {"a": [1, 2.5, True, False, None, 'é\n"q"\u2028'], "ключ": {"b": [], "c": {}}, "": "\u0000"},
    ],
)  # fmt: skip
def test_a_structure_counts_as_the_bytes_of_its_compact_json(value: Any) -> None:
    assert adapter._json_bytes(value) == len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


EMPTY_EXAMPLES = len('[{"type":"function","function":{"name":"f","parameters":{"examples":[]}}}]')


@pytest.mark.parametrize(("examples", "reason"), [(1000, None), (1001, "budget_exhausted")])
def test_a_schema_s_brackets_and_commas_count_toward_the_ceiling(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, examples: int, reason: str | None,
) -> None:  # fmt: skip
    """ADR-036 point 3, for a tool's schema: a template gives it to the model as JSON text, so an empty object added
    to it ({} and a comma, 3 bytes) counts, though it has no key or string. Input at $1 a million and a budget of
    $0.01: 10,000 tokens, 1,040 of them the margins, so 8,960 bytes; with 1,000 empty objects the request is exactly
    that, with one more it is over."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "0.01")
    entry = add_entry(live_db, account, "remote", "", prices={"input": 1, "output": 0})
    schema = EMPTY_EXAMPLES + 3 * 1000 - 1  # 1,000 empty objects: 2 bytes each, 999 commas between them
    tools = [{"type": "function", "function": {"name": "f", "parameters": {"examples": [{}] * examples}}}]
    body = {"messages": [{"role": "user", "content": "x" * (8960 - schema)}], "max_tokens": 1, "tools": tools}
    fake = Fake()
    if reason is None:
        send(engine, live_config, ask(account, entry, body), fake=fake)
        assert last_run(live_db, account)[0] == Decimal("0.01")
        assert fake.calls == [(entry, "summarize")]
        return
    with pytest.raises(Blocked, match=reason):
        send(engine, live_config, ask(account, entry, body), fake=fake)
    assert fake.calls == []


@pytest.mark.parametrize(("examples", "written"), [(2000, True), (2001, False)])
def test_what_is_written_is_the_json_the_ceiling_counted(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, recorders: Callable[..., Recorder], examples: int, written: bool,
) -> None:  # fmt: skip
    """ADR-036 point 3, through the adapter that writes to a model: the request is written as the compact JSON the
    ceiling counts (no space after a comma or a colon), so a request counted at exactly the budget is exactly what is
    written. Input at $1 a million and a budget of $0.01: 8,960 bytes; 2,000 empty objects in a tool's examples, with
    the message padded to that, fit; 2,001 do not, and nothing is written."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "0.01")
    model = recorders()
    config = cfg(live_config, allowed=allow(model))
    entry = add_entry(
        live_db, account, "remote", url(model), adapter=ADAPTER, model="m", prices={"input": 1, "output": 0}
    )
    schema = EMPTY_EXAMPLES + 3 * 2000 - 1
    tools = [{"type": "function", "function": {"name": "f", "parameters": {"examples": [{}] * examples}}}]
    body = {"messages": [{"role": "user", "content": "x" * (8960 - schema)}], "max_tokens": 1, "tools": tools}
    if not written:
        with pytest.raises(Blocked, match="budget_exhausted"):
            send(engine, config, ask(account, entry, body), timeout=5)
        assert model.requests == []
        return
    send(engine, config, ask(account, entry, body), timeout=5)
    [(_, sent)] = model.requests
    assert b'"tools":[{"type":"function","function":{"name":"f","parameters":{"examples":[{},{},' in sent
    assert b", " not in sent and b": " not in sent
    assert sent == json.dumps(body | {"model": "m"}, ensure_ascii=False, separators=(",", ":")).encode()
    assert last_run(live_db, account)[0] == Decimal("0.01")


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
        {"max_tokens": DROP},
        {"max_tokens": None},
        {"max_tokens": "100"},
        {"max_tokens": True},
        {"max_tokens": -1},
        {"max_tokens": 1.5},
        {"max_tokens": 2**63},
        {"n": 2},
        {"n": True},
        {"n": None},  # written, as null: not left out
        {"best_of": 2},
        {"best_of": None},
        {"max_completion_tokens": "300"},
        {"max_completion_tokens": None},
        {"max_completion_tokens": 101},  # more than max_tokens (100), the bound of the whole request
        {
            "messages": [
                {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "https://x.test/a.png"}}]}
            ]
        },
        {"messages": [{"role": "user", "content": [{"text": "a part with no type"}]}]},
        {"messages": [{"role": "user", "content": [TEXT_PART | {"cache_control": {"type": "ephemeral"}}]}]},
        {"messages": [{"role": "user", "content": "x", "audio": {"id": "audio_1"}}]},  # an earlier reply's audio
        {"messages": [{"role": "user", "content": None}]},
        {"messages": [{"role": "user", "content": "x", "name": 7}]},
        {"messages": [{"content": "x"}]},  # no role
        {"messages": [{"role": "narrator", "content": "x"}]},  # a role a template may write out as text
        {"messages": [{"role": "tool", "content": "x"}]},
        {"messages": [{"role": ["user"], "content": "x"}]},
        {"messages": "x"},
        {"messages": DROP},
        {"web_search_options": {}},  # a search the server runs, priced by the search
        {"service_tier": "priority"},  # a dearer tier than the prices
        {"modalities": ["text", "audio"]},
        {"tools": [{"type": "web_search"}]},
        {"tools": FUNCTION},
        {"tools": [FUNCTION | {"cache_control": {"type": "ephemeral"}}]},  # on the tool
        {"tools": [{"type": "function", "function": {"name": "f", "cache_control": {"type": "ephemeral"}}}]},
        {"tools": [{"type": "function", "function": {"description": "a function with no name"}}]},
        {"tools": [{"type": "function"}]},
        {"tools": [{"type": "web_search", "function": {"name": "f"}}]},
        {"tools": [{"type": "function", "function": {"name": "f", "description": {}}}]},  # not text
        {"tools": [{"type": "function", "function": {"name": "f", "strict": "false"}}]},
        {"tools": [{"type": "function", "function": {"name": "f", "parameters": "an object, as text"}}]},
        {"response_format": "json"},
        {"response_format": {"type": "text", "cache_control": {"type": "ephemeral"}}},
        {"response_format": {"type": "grammar"}},
        {"response_format": {"type": ["json_object"]}},  # not a name: refused, not an error
        {"response_format": {"type": {"json_object": True}}},
        {"response_format": {"type": "json_schema"}},
        {"response_format": {"type": "json_schema", "json_schema": {"name": "n", "cache_control": {}}}},
        {"response_format": {"type": "text", "json_schema": {"name": "n"}}},
        {"response_format": {"type": "json_schema", "json_schema": {"name": "n", "strict": "false"}}},
        {"response_format": {"type": "json_schema", "json_schema": {"name": "n", "description": 7}}},
        {"response_format": {"type": "json_schema", "json_schema": {"name": "n", "schema": []}}},
        {"tool_choice": "web_search"},
        {"tool_choice": {"type": "web_search"}},
        {"tool_choice": {"type": "function", "function": {"name": "f", "strict": True}}},
        {"user": "someone@example.com"},  # no one's identity goes with a request (docs/12 section 4)
        {"temperature": {"note": "text that is not a number"}},  # would ride to the server, counted nowhere
        {"temperature": "0.2"},
        {"top_p": True},
        {"presence_penalty": [0]},
        {"frequency_penalty": None},
        {"seed": 1.5},
        {"seed": "7"},
        {"seed": False},
        {"stop": 7},
        {"stop": ["\n", 7]},
        {"stop": {"text": "x"}},
        {"stop": None},
    ],
)
def test_a_remote_request_its_ceiling_would_not_bound_is_refused(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, change: dict[str, Any],
) -> None:  # fmt: skip
    """ADR-036 point 3: one candidate only, the most tokens it may write given, and nothing a ceiling counted in
    bytes of text cannot bound (an image costs tokens its URL's bytes do not; a search costs by the search)."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    fake = Fake()
    body = {k: v for k, v in (ASK | change).items() if v is not DROP}
    with pytest.raises(Blocked, match="bad_payload"):
        send(engine, live_config, ask(account, entry, body), fake=fake)
    assert fake.calls == []
    assert runs(live_db, account)[-1] == ("failed", {"error": "bad_payload"})
    assert last_run(live_db, account)[:2] == (Decimal(0), Decimal(0))
    # positive control: every field a request may hold, each part of a tool and of a response format, one candidate
    # said outright, a named message of text parts, max_completion_tokens as large as max_tokens
    fine = ASK | {
        "messages": [{"role": "user", "content": [TEXT_PART], "name": "ann"}],
        "n": 1, "best_of": 1, "max_completion_tokens": 100, "temperature": 0.2, "top_p": 1, "stop": ["\n"],
        "seed": -7, "presence_penalty": 0, "frequency_penalty": -0.5,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "n", "description": "d", "schema": {"type": "object"}, "strict": True},
        },
        "tools": [{
            "type": "function",
            "function": {"name": "f", "description": "d", "parameters": {"type": "object"}, "strict": True},
        }],
        "tool_choice": {"type": "function", "function": {"name": "f"}},
    }  # fmt: skip
    send(engine, live_config, ask(account, entry, fine), fake=fake)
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
        ("1.00", [{"actual": "5", "at": "before_midnight"}], CENT_A_10K, None),  # the UTC day, not the last 24 hours
        ("1.00", [{"actual": "0.991", "at": "midnight"}], CENT_A_10K, "budget_exhausted"),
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
    remote_allowed: None, monkeypatch: pytest.MonkeyPatch, amount: str, earlier: list[dict[str, Any]],
    prices: dict[str, Any] | str, reason: str | None,
) -> None:  # fmt: skip
    """The day is the UTC one whatever the session's time zone (here 14 hours ahead of UTC, so its day and the UTC
    day never match)."""
    monkeypatch.setenv("PGTZ", "Pacific/Kiritimati")  # libpq sends it as the session's TimeZone
    with engine.connect() as conn:
        assert conn.execute(text("SHOW TimeZone")).scalar_one() == "Pacific/Kiritimati"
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
        (None, _yesterday, "day_changed"),
        ("1.00", _yesterday, "day_changed"),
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


def _by_entry(live_db: LiveDatabase, account: Account) -> list[tuple[Any, ...]]:
    """Each run's entry, state, error, reservation and actual cost, in the order recorded."""
    with live_db.admin() as su:
        return su.execute(
            "SELECT provider_config_id, state, result->>'error', reserved_cost, actual_cost FROM ai_runs"
            " WHERE workspace_id = %s ORDER BY created_at",
            (account.workspace_id,),
        ).fetchall()


@pytest.mark.parametrize(("dear", "reason"), [("fake-cost-0.015", "budget_exhausted"), ("fake-cost-0.01", None)])
def test_a_run_settled_above_its_reservation_meanwhile_counts_at_the_last_decision(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, monkeypatch: pytest.MonkeyPatch, dear: str, reason: str | None,
) -> None:  # fmt: skip
    """ADR-036 point 5: the last decision checks the day as it is then. The budget is $0.02. A call (ceiling $0.01)
    is recorded and reserves; before it goes, another call (ceiling $0.01: room exactly) is recorded, sent and settled
    at what its fake reports, which may be more than its ceiling (ADR-036 point 3). At $0.015 the day besides the
    first call is $0.015, with its $0.01 over the budget: the first is refused, nothing sent, its reservation kept on
    record and settled at 0. At $0.01 (positive control) it goes."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "0.02")
    first = add_entry(live_db, account, "remote", "", prices=CENT_A_10K)
    other = add_entry(live_db, account, "remote", "", model=dear, prices=CENT_A_10K)
    fake = Fake()
    hop = egress._fake_hop

    def the_other_settled_first(*args: Any) -> Any:
        if args[2].provider_config_id == first:
            send(engine, live_config, ask(account, other, TEN_K), fake=fake)
        return hop(*args)

    monkeypatch.setattr(egress, "_fake_hop", the_other_settled_first)
    cost = Decimal(dear.removeprefix("fake-cost-"))
    settled_other = (other, "succeeded", None, Decimal("0.01"), cost)
    if reason is None:
        send(engine, live_config, ask(account, first, TEN_K), fake=fake)
        assert fake.calls == [(other, "summarize"), (first, "summarize")]
        assert _by_entry(live_db, account)[1] == settled_other
        return
    with pytest.raises(Blocked, match=reason):
        send(engine, live_config, ask(account, first, TEN_K), fake=fake)
    assert fake.calls == [(other, "summarize")]
    assert _by_entry(live_db, account) == [(first, "failed", reason, Decimal("0.01"), Decimal(0)), settled_other]


def _set_budget_after_a_call_of_unknown_cost(
    engine: Engine, config: AppConfig, live_db: LiveDatabase, account: Account
) -> Callable[[], None]:
    unknown = add_entry(live_db, account, "remote", "", model="fake-cost-unknown")
    send(engine, config, ask(account, unknown, ASK), fake=Fake())
    return lambda: budget(live_db, account, "1.00")


@pytest.mark.parametrize(
    ("prices", "before", "during", "reason"),
    [
        (CENT_A_10K, "1.00", "budget 0", "budget_exhausted"),
        (None, None, "budget 1.00", "price_unknown"),  # recorded with no budget, its ceiling not known
        (CENT_A_10K, None, "reprice", "price_changed"),
        (CENT_A_10K, None, "after unknown", "spend_unknown"),
        (CENT_A_10K, None, "budget 1.00", None),  # positive control: a budget with room
    ],
)  # fmt: skip
def test_what_changes_while_the_address_is_looked_up_stops_the_request_before_it_is_written(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, monkeypatch: pytest.MonkeyPatch, recorders: Callable[..., Recorder],
    prices: dict[str, Any] | None, before: str | None, during: str, reason: str | None,
) -> None:  # fmt: skip
    """ADR-036's acceptance, through the adapter that writes to a model, not the fake: the call is recorded (and
    reserves), then while the remote entry's name is looked up the budget is lowered to 0, or set (prices not known),
    or the entry repriced, or a budget set after an earlier call of unknown cost. The endpoint records no request and
    the reservation is settled at 0. The positive control sets a budget with room: the endpoint gets the request."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, before)
    model = recorders()
    config = cfg(live_config, allowed=allow(model))
    to_model = add_entry(
        live_db, account, "remote", f"http://models.test:{model.port}/v1", adapter=ADAPTER, model="m", prices=prices
    )
    changes: dict[str, Callable[[], None]] = {
        "budget 0": lambda: budget(live_db, account, "0"),
        "budget 1.00": lambda: budget(live_db, account, "1.00"),
        "reprice": lambda: _reprice('{"input": 0, "output": 2}')(live_db, account, to_model),
    }
    if during == "after unknown":
        changes[during] = _set_budget_after_a_call_of_unknown_cost(engine, live_config, live_db, account)
    looked_up: list[str] = []
    real = socket.getaddrinfo

    def lookup(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        if host != "models.test":
            return real(host, port, *args, **kwargs)
        if not looked_up:
            changes[during]()
        looked_up.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    made = ask(account, to_model, TEN_K)
    if reason is None:
        send(engine, config, made, timeout=5)
        assert looked_up != [] and len(model.requests) == 1
        return
    with pytest.raises(Blocked, match=reason):
        send(engine, config, made, timeout=5)
    assert looked_up != [] and model.requests == []
    reserved = Decimal("0.01") if prices is not None else Decimal(0)
    assert _by_entry(live_db, account)[-1] == (to_model, "failed", reason, reserved, Decimal(0))


def test_a_call_whose_reply_was_lost_keeps_its_reservation_in_the_day(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """ADR-036 points 4 and 5: a request written whose reply is lost (`fake-lost`) is settled as not known, as it may
    have been charged; its reservation stays in the day's spending. With a budget of $0.01 and a ceiling of $0.01 it
    leaves no room: the next call, to another entry, is refused, reserving and settled at 0, and not sent."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "0.01")
    lost = add_entry(live_db, account, "remote", "", model="fake-lost", prices=CENT_A_10K)
    other = add_entry(live_db, account, "remote", "", prices=CENT_A_10K)
    fake = Fake()
    with pytest.raises(Blocked, match="connection_failed"):
        send(engine, live_config, ask(account, lost, TEN_K), fake=fake)
    assert _by_entry(live_db, account) == [(lost, "unknown", "connection_failed", Decimal("0.01"), None)]
    with pytest.raises(Blocked, match="budget_exhausted"):
        send(engine, live_config, ask(account, other, TEN_K), fake=fake)
    assert fake.calls == [(lost, "summarize")]
    assert _by_entry(live_db, account)[1] == (other, "failed", "budget_exhausted", Decimal(0), Decimal(0))


def test_a_call_settled_below_its_reservation_leaves_the_rest_of_the_budget(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """ADR-036 point 5: the day counts a settled run at its actual cost, not its reservation. With a budget of $0.02,
    a call reserving $0.02 is settled at $0.005; the next, its ceiling $0.015, fits exactly and goes."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "0.02")
    cheap = add_entry(live_db, account, "remote", "", model="fake-cost-0.005", prices=CENT_A_10K)
    other = add_entry(live_db, account, "remote", "", prices=CENT_A_10K)
    fake = Fake()
    send(engine, live_config, ask(account, cheap, TEN_K | {"max_tokens": 20_000}), fake=fake)
    send(engine, live_config, ask(account, other, TEN_K | {"max_tokens": 15_000}), fake=fake)
    assert fake.calls == [(cheap, "summarize"), (other, "summarize")]
    rows = _by_entry(live_db, account)
    assert rows[0] == (cheap, "succeeded", None, Decimal("0.02"), Decimal("0.005"))
    assert rows[1][:4] == (other, "succeeded", None, Decimal("0.015"))


def test_with_the_day_over_a_lowered_budget_a_host_embedding_still_goes(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """ADR-036's acceptance: once the day's spending is over a budget lowered beneath it, remote calls stop, and a
    host embedding still goes: its vector comes back, and it reserves and is settled at 0."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "1.00")
    remote = add_entry(live_db, account, "remote", "", model="fake-cost-0.05", prices=CENT_A_10K)
    fake = Fake()
    send(engine, live_config, ask(account, remote, TEN_K), fake=fake)
    budget(live_db, account, "0.01")  # beneath the $0.05 spent
    with pytest.raises(Blocked, match="budget_exhausted"):
        send(engine, live_config, ask(account, remote, TEN_K), fake=fake)
    config = cfg(live_config, HostModel(base_url=NOWHERE, provider_type="fake", role="embedding", model_name="fake-e"))
    embedder = add_entry(live_db, account, "host", NOWHERE, role="embedding", model="fake-e")
    reply = send(engine, config, ask(account, embedder, {"input": ["a"]}), fake=fake)
    assert [len(item["embedding"]) for item in json.loads(reply.body)["data"]] == [1024]
    assert fake.calls == [(remote, "summarize"), (embedder, "summarize")]
    assert _by_entry(live_db, account)[-1] == (embedder, "succeeded", None, Decimal(0), Decimal(0))


@pytest.mark.parametrize("then", ["made host", "deleted"])
def test_what_an_entry_spent_today_stays_in_the_day_whatever_becomes_of_it(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, then: str,
) -> None:  # fmt: skip
    """ADR-036 point 5: the day's spending is every run of the workspace that day, whatever its entry is now. An entry
    that spent the whole budget and is then made host, or deleted (its runs stay, their entry null), still leaves no
    room for a call to another entry."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "0.01")
    spender = add_entry(live_db, account, "remote", "", model="fake-cost-0.01", prices=CENT_A_10K)
    other = add_entry(live_db, account, "remote", "", prices=CENT_A_10K)
    fake = Fake()
    send(engine, live_config, ask(account, spender, TEN_K), fake=fake)
    with live_db.admin() as su:
        if then == "made host":
            su.execute(  # a host entry has no prices (ADR-036 point 3)
                "UPDATE provider_configs SET location = 'host',"
                """ capabilities = capabilities || '{"prices": {"input": null, "output": null}}' WHERE id = %s""",
                (spender,),
            )
        else:
            su.execute("DELETE FROM provider_configs WHERE id = %s", (spender,))
    with pytest.raises(Blocked, match="budget_exhausted"):
        send(engine, live_config, ask(account, other, TEN_K), fake=fake)
    assert fake.calls == [(spender, "summarize")]
    first, refused = _by_entry(live_db, account)
    assert first == (spender if then == "made host" else None, "succeeded", None, Decimal("0.01"), Decimal("0.01"))
    assert refused == (other, "failed", "budget_exhausted", Decimal(0), Decimal(0))


@pytest.fixture
def clock(live_db: LiveDatabase, engine: Engine) -> Iterator[None]:
    """A clock the egress's SQL can read in place of PostgreSQL's: schema `clock` holds now() and statement_timestamp(),
    the real ones plus the interval in clock.shift (none: 0). Only a session whose search_path puts `clock` before
    pg_catalog calls them."""
    with engine.connect() as conn:
        runtime = conn.execute(text("SELECT current_user")).scalar_one()
    with live_db.admin() as su:
        su.execute("DROP SCHEMA IF EXISTS clock CASCADE")
        su.execute("CREATE SCHEMA clock")
        su.execute("CREATE TABLE clock.shift (by interval NOT NULL)")
        for name in ("now", "statement_timestamp"):
            su.execute(
                sql.SQL(
                    "CREATE FUNCTION clock.{name}() RETURNS timestamptz LANGUAGE sql STABLE"
                    " AS $$ SELECT pg_catalog.{name}() + COALESCE((SELECT max(by) FROM clock.shift), interval '0') $$"
                ).format(name=sql.Identifier(name))
            )
        su.execute(sql.SQL("GRANT USAGE ON SCHEMA clock TO {}").format(sql.Identifier(runtime)))
        su.execute(sql.SQL("GRANT SELECT ON clock.shift TO {}").format(sql.Identifier(runtime)))
    yield
    with live_db.admin() as su:
        su.execute("DROP SCHEMA clock CASCADE")


def test_a_call_that_waits_past_midnight_is_checked_against_the_new_day(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account], remote_allowed: None,
    clock: None,
) -> None:  # fmt: skip
    """ADR-036 point 5: "today" is the day of the statement that reads it (statement_timestamp()), not of the
    transaction's start, so a call that waits past UTC midnight for the settings row is checked against the new day
    and recorded in it. While the call waits, the clock is set so that midnight falls between its transaction's start
    and that moment. The day before has spent the whole budget; the new day nothing: the call goes, recorded after
    midnight."""
    shifted = create_db_engine(
        live_config.database_url, pool_size=2, connect_args={"options": "-c search_path=clock,pg_catalog,public"}
    )
    try:
        account = make_account()
        settings(live_db, account)
        budget(live_db, account, "1.00")
        entry = add_entry(live_db, account, "remote", "", prices=CENT_A_10K)
        fake = Fake()
        outcome: list[str] = []
        caller = calling(shifted, live_config, ask(account, entry, TEN_K), fake, outcome, timeout=15)
        with psycopg.connect(live_db.admin_url) as holder:
            holder.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR SHARE", (account.workspace_id,))
            caller.start()
            with live_db.admin() as su:
                for _ in range(200):  # at most ten seconds, for the call to wait on the row `holder` holds
                    blocked = su.execute(
                        "SELECT a.xact_start, clock_timestamp() FROM pg_stat_activity a"
                        " WHERE a.wait_event_type = 'Lock' AND position('FOR NO KEY UPDATE' in a.query) > 0"
                        " AND %s = ANY(pg_blocking_pids(a.pid))",
                        (holder.info.backend_pid,),
                    ).fetchall()
                    if blocked:
                        break
                    time.sleep(0.05)
                assert len(blocked) == 1  # the call, its transaction begun, waiting for the settings row
                began, now = (moment.astimezone(UTC) for moment in blocked[0])  # in UTC: no daylight saving
                halfway = began + (now - began) / 2  # midnight on the shifted clock
                midnight = datetime.combine(halfway.date() + timedelta(days=1), datetime.min.time(), UTC)
                shift = midnight - halfway
                assert began + shift < midnight < now + shift
                su.execute("INSERT INTO clock.shift(by) VALUES (%s)", (shift,))
                su.execute(  # the day before, a minute before midnight: the whole budget
                    "INSERT INTO ai_runs(workspace_id, provider_config_id, purpose, input_hash, prompt_version,"
                    " model_version, state, result, reserved_cost, actual_cost, created_at) VALUES (%s, %s,"
                    " 'summarize', repeat('0', 64), 'p1', 'm', 'succeeded', '{}', 0, 1.00, %s)",
                    (account.workspace_id, entry, midnight - timedelta(minutes=1)),
                )
        # `holder` ends and lets the row go: the call's next statements read the shifted clock, past midnight
        caller.join(15)
        assert outcome == ["sent"]
        assert fake.calls == [(entry, "summarize")]
        with live_db.admin() as su:
            row = su.execute(
                "SELECT reserved_cost, created_at FROM ai_runs WHERE workspace_id = %s AND reserved_cost > 0",
                (account.workspace_id,),
            ).fetchone()
        assert row is not None and row[0] == Decimal("0.01") and row[1] >= midnight  # recorded in the new day
    finally:
        shifted.dispose()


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


def test_after_a_call_of_unknown_cost_a_budget_set_as_the_next_one_goes_stops_it(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """ADR-036's acceptance, in its order: a call whose price and cost are not known is made first (with no budget,
    so it goes); then another, its price known, is recorded and reserves its ceiling; a budget set before it goes stops
    it (`spend_unknown`): nothing is sent, its reservation is settled at 0. The unknown run is the earlier one, so a
    last decision that looked only at runs recorded after its own would let the call go."""
    account = make_account()
    settings(live_db, account)
    unknown = add_entry(live_db, account, "remote", "", model="fake-cost-unknown")  # no prices
    known = add_entry(live_db, account, "remote", "", prices=CENT_A_10K)
    first = Fake()
    send(engine, live_config, ask(account, unknown, ASK), fake=first)
    assert first.calls == [(unknown, "summarize")]
    reserved, actual, result = last_run(live_db, account)
    assert (reserved, actual, result["ceiling_unknown"]) == (Decimal(0), None, True)
    hop = egress._fake_hop

    def budgeted_first(*args: Any) -> Any:
        budget(live_db, account, "1.00")
        return hop(*args)

    monkeypatch.setattr(egress, "_fake_hop", budgeted_first)
    fake = Fake()
    with pytest.raises(Blocked, match="spend_unknown"):
        send(engine, live_config, ask(account, known, TEN_K), fake=fake)
    assert fake.calls == []
    assert _reserved_run(live_db, account) == ("failed", "spend_unknown", Decimal("0.01"), Decimal(0))


def test_two_entries_of_a_workspace_reserve_from_one_budget_one_at_a_time(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """ADR-036 point 5: the day's budget is the workspace's, whichever entry spends it, and reservations come one at a
    time. The budget is $0.01 and each call's ceiling $0.01, the calls to two remote entries. The second starts once
    the first has read the day and before the first's reservation commits: it waits on the settings row, then finds
    that reservation (the first, held before its last hop till the second is decided, is not settled) and is refused.
    One reservation, one call to the fake."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "0.01")
    one = add_entry(live_db, account, "remote", "", prices=CENT_A_10K)
    other = add_entry(live_db, account, "remote", "", model="fake-other", prices=CENT_A_10K)
    fake = Fake()
    outcome: list[str] = []
    rival = calling(engine, live_config, ask(account, other, TEN_K), fake, outcome, timeout=10)
    started: list[bool] = []

    def raced(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "sum(LEAST" in statement and not started:  # the first call has read the day, under the settings row
            started.append(True)
            rival.start()
            assert waiting_on_a_lock(live_db, "FOR NO KEY UPDATE")

    hop = egress._fake_hop

    def held(*args: Any) -> Any:
        if args[2].provider_config_id == one:
            rival.join(15)  # the first's reservation stays unsettled till the second is decided
        return hop(*args)

    monkeypatch.setattr(egress, "_fake_hop", held)
    event.listen(engine, "after_cursor_execute", raced)
    try:
        send(engine, live_config, ask(account, one, TEN_K), timeout=20, fake=fake)
    finally:
        event.remove(engine, "after_cursor_execute", raced)
    assert started == [True] and not rival.is_alive()
    assert outcome == ["budget_exhausted"]
    assert fake.calls == [(one, "summarize")]
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT provider_config_id, state, result->>'error', reserved_cost FROM ai_runs WHERE workspace_id = %s"
            " ORDER BY created_at",
            (account.workspace_id,),
        ).fetchall()
    assert rows == [(one, "succeeded", None, Decimal("0.01")), (other, "failed", "budget_exhausted", Decimal(0))]


def test_a_call_whose_ceiling_is_not_an_amount_is_stopped_by_a_budget_set_before_it_goes(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """Prices known, but a ceiling numeric cannot hold (a price stored other than by setAISettings): with no budget
    the call reserves nothing and is marked; a budget set before it goes stops it as one whose ceiling is not known,
    as it would have been stopped had the budget been there when it was recorded."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices='{"input": 1e-16383, "output": 1}')
    hop = egress._fake_hop

    def budgeted_first(*args: Any) -> Any:
        budget(live_db, account, "1.00")
        return hop(*args)

    monkeypatch.setattr(egress, "_fake_hop", budgeted_first)
    fake = Fake()
    with pytest.raises(Blocked, match="price_unknown"):
        send(engine, live_config, ask(account, entry, TEN_K), fake=fake)
    assert fake.calls == []
    reserved, actual, result = last_run(live_db, account)
    assert (reserved, actual) == (Decimal(0), Decimal(0))
    assert (result["error"], result["ceiling_unknown"]) == ("price_unknown", True)


def test_a_call_that_found_no_settings_row_to_lock_is_decided_on_the_defaults(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """A workspace with an entry and no settings row yet: a call that found no row to lock comes before the first
    save, so a save committed while it waits for its entry is not what it is decided on (it could not be held to that
    save's budget one call at a time). It is refused as the defaults have it; the next call is decided on the save."""
    account = make_account()
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    fake, outcome = Fake(), list[str]()
    with psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM provider_configs WHERE id = %s FOR UPDATE", (entry,))
        sender = calling(engine, live_config, ask(account, entry, ASK), fake, outcome, timeout=10)
        sender.start()
        assert waiting_on_a_lock(live_db, "FOR KEY SHARE")
        settings(live_db, account)  # the first save, committed while the call waits for its entry
        budget(live_db, account, "1.00")
        holder.rollback()
        sender.join(15)
    assert outcome == ["workspace_ai_disabled"]
    assert fake.calls == []
    send(engine, live_config, ask(account, entry, ASK), fake=fake)  # positive control: decided on the save
    assert fake.calls == [(entry, "summarize")]


def test_a_call_is_recorded_at_the_time_its_budget_is_checked(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """ADR-036 point 5: the day a call is checked against is the one its statement runs in, and the run counts on it.
    A call that waited for the settings row is recorded at the time of the check that read the day (TODAY), not when
    its transaction began, nor when the row is written a moment later: one that waits, or is written, across midnight
    counts on the day it was checked against."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "1.00")
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    checked: list[Any] = []
    over_budget = egress._over_budget

    def read_then_wait(budget: Decimal, day: Any, ceiling: Decimal) -> str | None:
        checked.append(day.at)
        time.sleep(0.3)  # the row is written later than the day was read
        return over_budget(budget, day, ceiling)

    monkeypatch.setattr(egress, "_over_budget", read_then_wait)
    fake, outcome = Fake(), list[str]()
    with psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR SHARE", (account.workspace_id,))
        sender = calling(engine, live_config, ask(account, entry, ASK), fake, outcome, timeout=10)
        sender.start()
        assert waiting_on_a_lock(live_db, "FOR NO KEY UPDATE")
        time.sleep(1)
        row = holder.execute("SELECT clock_timestamp()").fetchone()
        assert row is not None
        holder.rollback()
        sender.join(15)
    assert outcome == ["sent"]
    assert checked[0] >= row[0]  # the check came once the row was let go, after the transaction began
    with live_db.admin() as su:
        recorded = su.execute("SELECT created_at FROM ai_runs WHERE workspace_id = %s", (account.workspace_id,))
        assert [r[0] for r in recorded.fetchall()] == [checked[0]]


def test_a_deadline_that_passes_once_the_entry_is_read_is_a_recorded_refusal(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """ADR-031 point 4 leaves no run only when the entry was not held and read in time: once it was, a deadline that
    passes while the day's budget is read is a refusal like any other, recorded (`timed_out`), costing 0."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "1.00")
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    worked_out = adapter.ceiling

    def slowly(body: Any, prices: Any) -> Decimal | None:
        time.sleep(1.2)  # past the call's deadline, the entry read and held
        return worked_out(body, prices)

    monkeypatch.setattr(adapter, "ceiling", slowly)
    fake = Fake()
    with pytest.raises(Blocked, match="timed_out"):
        send(engine, live_config, ask(account, entry, ASK), timeout=1, fake=fake)
    assert fake.calls == []
    assert runs(live_db, account) == [("failed", {"error": "timed_out"})]
    assert last_run(live_db, account)[:2] == (Decimal(0), Decimal(0))


def test_a_host_call_does_not_wait_for_the_settings_row(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
) -> None:  # fmt: skip
    """Only a remote call checks the budget, so only it takes the settings row to record: while another call's last
    decision holds the row (FOR SHARE, as a request is written), a host call is recorded and answered in time."""
    account = make_account()
    settings(live_db, account)
    config = cfg(live_config, HostModel(base_url=NOWHERE, provider_type="fake", role="generation", model_name="fake-m"))
    entry = add_entry(live_db, account, "host", NOWHERE)
    with psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR SHARE", (account.workspace_id,))
        send(engine, config, ask(account, entry, {"messages": ASK["messages"]}), timeout=2, fake=Fake())
        holder.rollback()
    assert settled(live_db, account)[0] == "succeeded"


def test_a_call_to_an_entry_that_became_remote_meanwhile_waits_for_the_settings_row(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """The entry is read as host before any lock, so the call does not take the settings row and waits for its entry;
    the entry is made remote meanwhile. The call is then decided again, taking the settings row first: it waits while
    another call holds it, and goes, reserving its ceiling, once it is let go. Deciding again takes no connection of
    its own: the call takes three in all (recording, the last decision, the settlement; ADR-031 point 3)."""
    account = make_account()
    settings(live_db, account)
    config = cfg(live_config, HostModel(base_url=NOWHERE, provider_type="fake", role="generation", model_name="fake-m"))
    entry = add_entry(live_db, account, "host", NOWHERE)
    fake, outcome = Fake(), list[str]()
    taken: list[object] = []
    event.listen(engine, "checkout", lambda *_: taken.append(None))
    with psycopg.connect(live_db.admin_url) as shared, psycopg.connect(live_db.admin_url) as holder:
        shared.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR SHARE", (account.workspace_id,))
        holder.execute("SELECT 1 FROM provider_configs WHERE id = %s FOR UPDATE", (entry,))
        sender = calling(engine, config, ask(account, entry, ASK), fake, outcome, timeout=10)
        sender.start()
        assert waiting_on_a_lock(live_db, "FOR KEY SHARE")
        holder.execute(
            "UPDATE provider_configs SET location = 'remote', base_url = '', capabilities = %s WHERE id = %s",
            (json.dumps({"prices": PRICES}), entry),
        )
        holder.commit()
        assert waiting_on_a_lock(live_db, "FOR NO KEY UPDATE")
        assert fake.calls == []
        shared.rollback()
        sender.join(15)
    assert outcome == ["sent"]
    assert fake.calls == [(entry, "summarize")]
    assert len(taken) == 3
    assert last_run(live_db, account)[0] == ceiling(PRICES, sent=6, messages=1, outputs=100)


def test_with_no_budget_the_last_decision_does_not_add_up_the_day(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """The day's spending is added up only to check a budget: with none, a remote call's last decision (which holds
    the settings row) checks only that its run is of the day, so it does not grow with the day's runs."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    statements: list[str] = []

    def seen(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", seen)
    send(engine, live_config, ask(account, entry, ASK), fake=Fake())
    assert [s for s in statements if "sum(LEAST" in s] == []
    assert len([s for s in statements if "AS today" in s]) == 1  # its day is still checked
    budget(live_db, account, "1.00")
    statements.clear()
    send(engine, live_config, ask(account, entry, ASK), fake=Fake())
    assert len([s for s in statements if "sum(LEAST" in s]) == 2  # positive control: recording and the last decision


def test_a_statement_cut_short_reading_the_day_leaves_the_refusal_recorded(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """The day's spending is read once the entry is held and read; another session holds ai_runs past the call's
    deadline, so PostgreSQL cancels that read (lock_timeout). The transaction goes on from before it (a savepoint) and
    records the refusal (`timed_out`, ADR-031 point 4), waiting for ai_runs as a write-back does; nothing is sent."""
    account = make_account()
    settings(live_db, account)
    budget(live_db, account, "1.00")
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    fake, outcome = Fake(), list[str]()
    with psycopg.connect(live_db.admin_url) as holder:
        holder.execute("LOCK TABLE ai_runs IN ACCESS EXCLUSIVE MODE")
        sender = calling(engine, live_config, ask(account, entry, ASK), fake, outcome, timeout=1)
        sender.start()
        assert waiting_on_a_lock(live_db, "INSERT INTO ai_runs")  # the read gave up; the refusal waits to be written
        holder.rollback()
        sender.join(15)
    assert outcome == ["timed_out"]
    assert fake.calls == []
    assert runs(live_db, account) == [("failed", {"error": "timed_out"})]
    assert last_run(live_db, account)[:2] == (Decimal(0), Decimal(0))
