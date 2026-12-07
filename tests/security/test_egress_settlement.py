"""T029 slice 1 through the egress, on the real database (ADR-036 points 4, 9 and 10): the fake model answers only
when a test registered it and only after every decision, the last one included; a 2xx reply succeeds only if it
carries what its role must give back; and each run is settled: 0 when nothing was written or the entry is not remote,
else what the reply reports, else its tokens at the prices recorded with the run, else unknown, never 0. Token counts
go on the run and into the month's usage counter for where the entry is.
"""

import json
import math
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import replace
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from conftest import Account, Contract, LiveDatabase
from sqlalchemy import Engine, event
from sqlalchemy.exc import OperationalError
from test_ai_policy import add_resource
from test_ai_settings_api import AI, FAKE_REMOTE, add_profile, as_read, put, refused, signed_in
from test_ai_settings_api import settings as settings_body
from test_egress import VALID, _runs, cfg, runs, settings, url, waiting_on_a_lock
from test_outbound import Recorder, allow

from app.ai import adapter, egress, outbound
from app.ai.egress import Blocked, Call, send
from app.ai.fake import Fake, vector
from app.config import AppConfig, HostModel
from app.db import RuntimeRoleError, create_db_engine
from app.main import create_app

PRICES = {"input": 1.25, "output": 2.5}  # dollars per million tokens
NOWHERE = "http://127.0.0.1:9/v1"  # a host fake's listed address: nothing connects to it


@pytest.fixture
def engine(live_config: AppConfig) -> Iterator[Engine]:
    engine = create_db_engine(live_config.database_url, pool_size=2)  # the runtime role, as the API and worker
    yield engine
    engine.dispose()


@pytest.fixture
def recorders() -> Iterator[Callable[..., Recorder]]:
    made: list[Recorder] = []

    def make(address: str = "127.0.0.1", **reply: Any) -> Recorder:
        made.append(Recorder(address, **({"body": VALID} | reply)).start())
        return made[-1]

    yield make
    for recorder in made:
        recorder.close()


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


def add_entry(
    live_db: LiveDatabase, account: Account, location: str, base_url: str, *, adapter: str = "fake",
    role: str = "generation", model: str = "fake-m", prices: dict[str, Any] | str | None = None,
) -> uuid.UUID:  # fmt: skip
    """`prices` as a dict, or as JSON text written as it is (numbers in their own digits)."""
    if isinstance(prices, str):
        capabilities = '{"prices": ' + prices + "}"
    else:
        capabilities = json.dumps({"prices": prices} if prices is not None else {})
    with live_db.admin() as su:
        row = su.execute(
            "INSERT INTO provider_configs(workspace_id, name, location, role, provider_type, base_url, model_name,"
            " capabilities, enabled) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, true) RETURNING id",
            (account.workspace_id, model, location, role, adapter, base_url, model, capabilities),
        ).fetchone()
    assert row is not None
    return uuid.UUID(str(row[0]))


def made(account: Account, entry: uuid.UUID, purpose: str = "summarize", **payload: Any) -> Call:
    # 6 bytes of text in UTF-8; a remote generation says the most tokens it may write (ADR-036 point 3): room for the
    # fake's fixed replies (at most 38 bytes, a token each)
    body = payload or {"messages": [{"role": "user", "content": "héllo"}], "max_tokens": 64}
    return Call(account.workspace_id, account.user_id, entry, (), purpose, "p1", body)


def settled(live_db: LiveDatabase, account: Account) -> tuple[str, Decimal | None, int | None, int | None]:
    """The last run's state, actual cost and token counts."""
    with live_db.admin() as su:
        row = su.execute(
            "SELECT state, actual_cost, input_tokens, output_tokens FROM ai_runs WHERE workspace_id = %s"
            " ORDER BY created_at DESC, id DESC LIMIT 1",
            (account.workspace_id,),
        ).fetchone()
    assert row is not None
    return row[0], row[1], row[2], row[3]


def recorded_prices(live_db: LiveDatabase, account: Account) -> Any:
    """The prices the last run was recorded with, as its row holds them."""
    return _runs(live_db, account)[-1][1].get("prices", "none recorded")


def counters(live_db: LiveDatabase, account: Account) -> dict[str, Decimal]:
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT metric, value FROM usage_counters WHERE workspace_id = %s"
            " AND period = date_trunc('month', statement_timestamp() AT TIME ZONE 'UTC')::date",
            (account.workspace_id,),
        ).fetchall()
    return {metric: value for metric, value in rows}


def answered(reply: Any) -> Any:
    """A reply's body, its fractions read as Decimal: a reported cost as the digits the fake wrote."""
    return json.loads(reply.body, parse_float=Decimal)


def blocked(engine: Engine, config: AppConfig, call: Call, fake: Fake | None = None) -> str:
    with pytest.raises(Blocked) as caught:
        send(engine, config, call, timeout=5, fake=fake)
    return caught.value.reason


def test_a_fake_entry_is_answered_only_when_a_test_registered_the_fake(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "")
    assert blocked(engine, live_config, made(account, entry)) == "fake_unavailable"
    assert runs(live_db, account) == [("failed", {"error": "fake_unavailable"})]
    # ADR-036 point 10: whatever else would refuse it (a fake entry kept, switched off, where a route still points)
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET enabled = false WHERE id = %s", (entry,))
    assert blocked(engine, live_config, made(account, entry)) == "fake_unavailable"
    settings(live_db, account, enabled=False)
    assert blocked(engine, live_config, made(account, entry)) == "fake_unavailable"
    assert blocked(engine, live_config, made(account, entry), Fake()) == "workspace_ai_disabled"  # registered
    settings(live_db, account)
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET enabled = true WHERE id = %s", (entry,))
    # a resource of another workspace: refused as the fake's all the same, and the run does not name that resource
    elsewhere = add_resource(live_db, make_account(), "article")
    assert (
        blocked(engine, live_config, replace(made(account, entry), resource_ids=(elsewhere,), role="generation"))
        == "fake_unavailable"
    )
    with live_db.admin() as su:
        named = su.execute(
            "SELECT resource_id FROM ai_runs WHERE workspace_id = %s ORDER BY created_at DESC, id DESC LIMIT 1",
            (account.workspace_id,),
        ).fetchone()
    assert named == (None,)
    fake = Fake()
    reply = send(engine, live_config, made(account, entry), fake=fake)
    assert answered(reply)["choices"][0]["message"]["content"] == json.dumps({"fake": True, "purpose": "summarize"})
    assert fake.calls == [(entry, "summarize")]
    assert runs(live_db, account)[-1] == ("succeeded", {"status": 200})


def test_a_remote_fake_entry_with_an_address_is_refused_by_the_last_hop(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """4c-3b: a remote fake entry's only address is none, as the settings take it (ADR-036 point 10); one written
    around the API with an address, whatever it is, is refused by the last hop as bad_url, a keyed one at an http
    address too (not insecure_transport: no address of its is taken, R2-04), and the fake takes nothing."""
    account = make_account()
    settings(live_db, account)
    fake = Fake()
    for model, address, key_mac in (
        ("fake-a", NOWHERE, None), ("fake-b", "https://llm.example.com/v1", None), ("fake-c", NOWHERE, "mac-of-a-key"),
    ):  # fmt: skip
        entry = add_entry(live_db, account, "remote", address, model=model)
        if key_mac is not None:
            with live_db.admin() as su:
                su.execute(
                    "UPDATE provider_configs SET capabilities = capabilities || jsonb_build_object('key_mac', %s::text)"
                    " WHERE id = %s",
                    (key_mac, entry),
                )
        assert blocked(engine, live_config, made(account, entry), fake) == "bad_url"
    assert fake.calls == []
    assert runs(live_db, account) == [("failed", {"error": "bad_url"})] * 3


def test_the_fake_is_reached_only_through_every_decision_the_last_one_included(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """The fake gets nothing the egress would not send to a real model: the workspace switched off, the entry off,
    a host fake the instance does not list, or a last decision that cannot lock the settings row in time."""
    fake = Fake()
    account = make_account()
    entry = add_entry(live_db, account, "remote", "")
    settings(live_db, account, enabled=False)
    assert blocked(engine, live_config, made(account, entry), fake) == "workspace_ai_disabled"
    settings(live_db, account)
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET enabled = false WHERE id = %s", (entry,))
    assert blocked(engine, live_config, made(account, entry), fake) == "entry_disabled"
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET enabled = true WHERE id = %s", (entry,))
    with psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR UPDATE", (account.workspace_id,))
        let_go = threading.Timer(3.0, holder.rollback)  # past the call's second: a call that does not wait fails
        let_go.start()
        try:
            with pytest.raises(Blocked, match="timed_out"):
                send(engine, live_config, made(account, entry), timeout=1, fake=fake)
        finally:
            let_go.cancel()
    on_host = add_entry(live_db, account, "host", NOWHERE, model="fake-h")
    assert blocked(engine, live_config, made(account, on_host), fake) == "host_model_not_configured"
    assert fake.calls == []
    listed = live_config.model_copy(
        update={
            "host_models": (HostModel(base_url=NOWHERE, provider_type="fake", role="generation", model_name="fake-h"),)
        }
    )
    send(engine, listed, made(account, on_host), fake=fake)
    send(engine, live_config, made(account, entry), fake=fake)  # positive control: the same remote entry, let go
    assert fake.calls == [(on_host, "summarize"), (entry, "summarize")]


class Probing(Fake):
    """A fake that, as it takes each request and as it answers it, tries to lock the workspace's settings row as a
    change of it does, and notes whether it could."""

    def __init__(self, live_db: LiveDatabase, workspace: uuid.UUID) -> None:
        super().__init__()
        self.live_db, self.workspace = live_db, workspace
        self.settings_free: list[tuple[str, bool]] = []
        self.taken_in: list[threading.Thread] = []

    def _probe(self, phase: str) -> None:
        with psycopg.connect(self.live_db.admin_url) as other:
            try:
                other.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR UPDATE NOWAIT", (self.workspace,))
                self.settings_free.append((phase, True))
            except psycopg.errors.LockNotAvailable:
                self.settings_free.append((phase, False))

    def receive(self, *args: Any) -> Any:
        self._probe("receive")
        return super().receive(*args)

    def take(self, request: Any, end: float) -> Any:
        self._probe("take")
        self.taken_in.append(threading.current_thread())
        return super().take(request, end)

    def answer(self, request: Any) -> Any:
        self._probe("answer")
        return super().answer(request)


def test_the_fake_takes_the_request_under_the_last_decisions_locks_and_answers_after_them(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """As a real request is written while the last decision's locks are held, so the fake receives it then, and the
    egress takes it then, in the calling thread: switching the workspace off meanwhile waits until it has the request.
    As a real reply is read once they are let go, so the fake answers then: however long it takes, nothing waits for
    it."""
    account = make_account()
    settings(live_db, account)
    fake = Probing(live_db, account.workspace_id)
    entry = add_entry(live_db, account, "remote", "")
    send(engine, live_config, made(account, entry), fake=fake)
    assert fake.settings_free == [("receive", False), ("take", False), ("answer", True)]
    assert fake.taken_in == [threading.current_thread()]
    with psycopg.connect(live_db.admin_url) as other:  # positive control: once the call is over, the row is free
        other.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR UPDATE NOWAIT", (account.workspace_id,))


class Slow(Fake):
    """A fake that takes `delay` seconds to answer."""

    def __init__(self, delay: float) -> None:
        super().__init__()
        self.delay = delay

    def answer(self, request: Any) -> Any:
        time.sleep(self.delay)
        return super().answer(request)


class Stuck(Fake):
    """A fake that does not answer until the test lets it."""

    def __init__(self) -> None:
        super().__init__()
        self.let_go = threading.Event()

    def answer(self, request: Any) -> Any:
        self.let_go.wait(30)
        return super().answer(request)


def test_a_fake_that_does_not_answer_ends_the_call_at_its_deadline(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """As outbound's timer ends a reply being read, the call stops waiting for the fake at its deadline: the request
    was taken, so the run is unknown, and the call does not wait for the fake to finish."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    stuck = Stuck()
    started = time.monotonic()
    try:
        with pytest.raises(Blocked, match="timed_out"):
            send(engine, live_config, made(account, entry), timeout=1, fake=stuck)
        assert time.monotonic() - started < 3
    finally:
        stuck.let_go.set()
    assert settled(live_db, account) == ("unknown", None, None, None)
    assert runs(live_db, account)[-1] == ("unknown", {"error": "timed_out"})


class BlockedTaker(Fake):
    """A fake that, receiving a request, waits until the test lets it go."""

    def __init__(self) -> None:
        super().__init__()
        self.let_go, self.returned = threading.Event(), threading.Event()

    def receive(self, *args: Any) -> Any:
        try:
            self.let_go.wait(10)
            return super().receive(*args)
        finally:
            self.returned.set()


def test_a_fake_still_receiving_the_request_at_the_deadline_lets_the_locks_go_and_takes_nothing(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """As outbound's timer ends a request still being written at the deadline, the call ends then (timed_out) and the
    last decision's locks go with it: the workspace's settings can be changed while the fake is still receiving the
    request. The request is taken only in time, under the locks, so it never is: once the fake gets to it the call is
    over and nothing is taken. Nothing was written, so the run failed and costs 0 (ADR-036 point 4)."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    blocked_taker = BlockedTaker()
    started = time.monotonic()
    try:
        with pytest.raises(Blocked, match="timed_out"):
            send(engine, live_config, made(account, entry), timeout=1, fake=blocked_taker)
        assert time.monotonic() - started < 3
        assert not blocked_taker.returned.is_set()  # still receiving it
        with psycopg.connect(live_db.admin_url) as other:  # the locks were let go: NOWAIT gets the row
            other.execute(
                "SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR UPDATE NOWAIT", (account.workspace_id,)
            )
    finally:
        blocked_taker.let_go.set()
    assert blocked_taker.returned.wait(5)
    time.sleep(0.2)  # what the fake's thread does once it has received the request
    assert blocked_taker.calls == []
    assert runs(live_db, account)[-1] == ("failed", {"error": "timed_out"})
    assert settled(live_db, account) == ("failed", Decimal(0), None, None)


def test_a_fake_whose_own_lock_is_held_past_the_deadline_takes_nothing(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """Taking the request waits for the fake's own lock (another call to it, or a test registering a reply, holds it)
    until the deadline only: the call ends then (timed_out), the last decision's locks go with it, and once the fake's
    lock is let go nothing is taken. Nothing was written, so the run failed and costs 0."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    fake = Fake()
    held, let_go = threading.Event(), threading.Event()

    def holding() -> None:
        with fake._lock:
            held.set()
            let_go.wait(10)

    holder = threading.Thread(target=holding)
    holder.start()
    assert held.wait(5)
    started = time.monotonic()
    try:
        with pytest.raises(Blocked, match="timed_out"):
            send(engine, live_config, made(account, entry), timeout=1, fake=fake)
        assert time.monotonic() - started < 3
        with psycopg.connect(live_db.admin_url) as other:  # the locks were let go while the fake's is still held
            other.execute(
                "SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR UPDATE NOWAIT", (account.workspace_id,)
            )
    finally:
        let_go.set()
        holder.join(5)
    assert fake.calls == []
    assert runs(live_db, account)[-1] == ("failed", {"error": "timed_out"})
    assert settled(live_db, account) == ("failed", Decimal(0), None, None)
    send(engine, live_config, made(account, entry), fake=fake)  # positive control: the lock free
    assert fake.calls == [(entry, "summarize")]


@pytest.mark.parametrize(
    ("model", "state", "outcome"),
    [
        ("fake-m", "unknown", {"error": "timed_out"}),
        ("fake-down", "failed", {"error": "http_status", "status": 503}),  # its status kept, as outbound keeps it
    ],
)
def test_a_fake_result_that_comes_as_the_deadline_passes_is_not_taken(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, monkeypatch: pytest.MonkeyPatch, model: str, state: str, outcome: dict[str, Any],
) -> None:  # fmt: skip
    """Starting the thread that waits for the fake's answer takes the rest of the call's time (it is slowed down
    here): the answer is ready at once, but only after the deadline, so its body is not taken; the run is unknown,
    unless the reply's status says the model answered no. The fake hop starts two threads, the one receiving the
    request, then the one answering it; only the second is slowed."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", model=model, prices=PRICES)
    fake = Fake()
    fake.reply_for("summarize", "late")
    deadline: list[float] = []
    started: list[str] = []
    start = threading.Thread.start

    def slow_start(thread: threading.Thread) -> None:
        start(thread)
        started.append(thread.name)
        if len(started) == 2:  # the thread of the answer
            time.sleep(max(0.0, deadline[0] - time.monotonic()) + 0.2)

    monkeypatch.setattr(threading.Thread, "start", slow_start)
    deadline.append(time.monotonic() + 1)
    with pytest.raises(Blocked, match=str(outcome["error"])):
        send(engine, live_config, made(account, entry), timeout=1, fake=fake)
    monkeypatch.undo()
    assert started == ["fake", "fake"]
    assert fake.calls == [(entry, "summarize")]
    assert runs(live_db, account)[-1] == (state, outcome)
    if model == "fake-m":
        send(engine, live_config, made(account, entry), fake=fake)  # positive control: the same call, in time


def test_a_fake_reply_is_taken_as_one_from_the_network(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    """ADR-031 point 4, as for a model on the network: a reply that comes after the call's deadline, or one larger than
    the last hop takes, is not taken; the request was written, so the run is unknown."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    with pytest.raises(Blocked, match="timed_out"):
        send(engine, live_config, made(account, entry), timeout=1, fake=Slow(1.5))
    assert runs(live_db, account)[-1] == ("unknown", {"error": "timed_out"})
    send(engine, live_config, made(account, entry), timeout=3, fake=Slow(0.5))  # positive control: in time
    assert runs(live_db, account)[-1] == ("succeeded", {"status": 200})
    # replies as long as the request allows: as many tokens as the reply has bytes
    long = made(account, entry, messages=[{"role": "user", "content": "héllo"}], max_tokens=outbound.MAX_REPLY)
    large = Fake()
    large.reply_for("summarize", "x" * outbound.MAX_REPLY)
    assert blocked(engine, live_config, long, large) == "reply_too_large"
    assert settled(live_db, account) == ("unknown", None, None, None)
    fits = Fake()
    fits.reply_for("summarize", "x" * (outbound.MAX_REPLY - 1024))  # positive control: the reply's JSON fits
    assert send(engine, live_config, long, fake=fits).status == 200


def test_the_fake_answers_each_role_by_its_fixed_rules(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    fake = Fake()
    account = make_account()
    settings(live_db, account)
    priced = add_entry(live_db, account, "remote", "", prices=PRICES)
    fake.reply_for("intent", '{"tags": ["rust"]}')
    reply = answered(send(engine, live_config, made(account, priced, "intent"), fake=fake))
    assert reply["choices"][0]["message"]["content"] == '{"tags": ["rust"]}'
    # tokens: the request's text in UTF-8 bytes (héllo is 6), the reply's for output; the cost at the entry's prices
    assert reply["usage"] == {"prompt_tokens": 6, "completion_tokens": 18, "cost": Decimal("0.0000525")}
    # a reply longer than max_tokens is cut to whole characters within it (one at least, none for 0), and counts no
    # more: at 0 it costs its input only (6 tokens at $1.25 a million), as its ceiling allows (R1-04)
    fake.reply_for("short", "aé€b")  # 1, 2, 3 and 1 bytes
    for most, content, outputs in ((4, "aé", 3), (1, "a", 1), (0, "", 0)):
        body = {"messages": [{"role": "user", "content": "héllo"}], "max_tokens": most}
        cut = answered(send(engine, live_config, made(account, priced, "short", **body), fake=fake))
        assert (cut["choices"][0]["message"]["content"], cut["usage"]["completion_tokens"]) == (content, outputs)
    assert cut["usage"]["cost"] == Decimal("0.0000075")
    fake.reply_for("wide", "€b")
    body = {"messages": [{"role": "user", "content": "héllo"}], "max_tokens": 1}
    wide = answered(send(engine, live_config, made(account, priced, "wide", **body), fake=fake))
    assert (wide["choices"][0]["message"]["content"], wide["usage"]["completion_tokens"]) == ("€", 1)
    unpriced = add_entry(live_db, account, "remote", "", model="fake-u")
    assert "cost" not in answered(send(engine, live_config, made(account, unpriced), fake=fake))["usage"]
    # embedding and rerank run on the host only (docs/12 section 4): host fakes the instance lists
    listed = live_config.model_copy(
        update={
            "host_models": tuple(
                HostModel(base_url=NOWHERE, provider_type="fake", role=role, model_name=name)  # type: ignore[arg-type]
                for role, name in (("embedding", "fake-e"), ("rerank", "fake-r"), ("generation", "fake-g"))
            )
        }
    )
    embedder = add_entry(live_db, account, "host", NOWHERE, role="embedding", model="fake-e")
    data = answered(send(engine, listed, made(account, embedder, input=["a", "b"]), fake=fake))["data"]
    assert settled(live_db, account) == ("succeeded", Decimal(0), 2, 0)  # an embedding has no output tokens
    assert [[float(v) for v in item["embedding"]] for item in data] == [vector("a"), vector("b")]
    assert vector("a") != vector("b")
    assert len(vector("a")) == 1024 and math.isclose(math.fsum(v * v for v in vector("a")), 1.0)
    ranker = add_entry(live_db, account, "host", NOWHERE, role="rerank", model="fake-r")
    ranked = answered(send(engine, listed, made(account, ranker, query="q", documents=["x", "y"]), fake=fake))
    assert ranked["results"] == [{"index": 0, "relevance_score": 1.0}, {"index": 1, "relevance_score": 0.5}]
    assert ranked["usage"] == {"prompt_tokens": 3, "completion_tokens": 0}
    # the text of a message's parts counts, whatever else it has; a remote entry takes no part but text (ADR-036
    # point 3), so this goes to a host fake
    parts = [{"type": "text", "text": "你好"}, {"type": "image_url", "image_url": {"url": "x"}}]  # 6 bytes of text
    on_host = add_entry(live_db, account, "host", NOWHERE, model="fake-g")
    in_parts = answered(
        send(engine, listed, made(account, on_host, messages=[{"role": "user", "content": parts}]), fake=fake)
    )
    assert in_parts["usage"]["prompt_tokens"] == 6


def test_the_fake_model_names_make_their_exceptions(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None,
) -> None:  # fmt: skip
    fake = Fake()
    account = make_account()
    settings(live_db, account)

    def entry(model: str) -> uuid.UUID:
        return add_entry(live_db, account, "remote", "", model=model, prices=PRICES)

    down = entry("fake-down")
    assert blocked(engine, live_config, made(account, down), fake) == "http_status"
    assert runs(live_db, account)[-1] == ("failed", {"error": "http_status", "status": 503})
    flaky = entry("fake-flaky")
    assert blocked(engine, live_config, made(account, flaky), fake) == "http_status"
    assert send(engine, live_config, made(account, flaky), fake=fake).status == 200
    lost = entry("fake-lost")
    assert blocked(engine, live_config, made(account, lost), fake) == "connection_failed"
    assert settled(live_db, account) == ("unknown", None, None, None)  # it may have run: its cost is not known
    stated = entry("fake-cost-0.75")
    send(engine, live_config, made(account, stated), fake=fake)
    assert settled(live_db, account) == ("succeeded", Decimal("0.75"), 6, 38)  # what it said, not its tokens' price
    unstated = entry("fake-cost-unknown")
    send(engine, live_config, made(account, unstated), fake=fake)
    assert settled(live_db, account) == ("succeeded", None, None, None)
    # any digits, as written: a fraction ending in zeros, a whole number of many digits
    for model, cost in (("fake-cost-1.0000000000000", "1"), ("fake-cost-12345678901234567890", "12345678901234567890")):
        send(engine, live_config, made(account, entry(model)), fake=fake)
        assert settled(live_db, account) == ("succeeded", Decimal(cost), 6, 38)
    assert [e for e, _ in fake.calls][:6] == [down, flaky, flaky, lost, stated, unstated]
    assert len(fake.calls) == 8


ROLE_REPLIES = [
    ("generation", {"choices": [{"message": {"content": None}}]}),
    ("generation", {"choices": [{"message": {"content": 5}}]}),
    # NaN is not JSON (json.dumps writes it anyway): the reply as a whole is not one
    ("generation", {"choices": [{"message": {"content": "ok"}}], "usage": {"cost": float("nan")}}),
    ("generation", {"choices": []}),
    ("generation", {"message": {"content": "ok"}}),
    ("embedding", {"data": [{"embedding": [0.5] * 1023}]}),
    ("embedding", {"data": [{"embedding": [0.5] * 1023 + ["0.5"]}]}),
    # pgvector's vector(1024) holds single-precision floats: one that would round to infinity is not a float it holds
    ("embedding", {"data": [{"embedding": [0] * 1023 + [2**128 - 2**103]}]}),
    ("embedding", {"data": [{"embedding": [0] * 1023 + [-1e40]}]}),
    ("rerank", {"results": []}),
    ("rerank", {"results": [{"index": 0}]}),
    ("rerank", {"results": [{"index": -1, "relevance_score": 0.5}]}),
    ("rerank", {"results": [{"index": 1, "relevance_score": 0.5}]}),  # one document was sent: index 1 names none
    # not UTF-8, though its content is: an encoded surrogate, which json.loads would let through, makes it not JSON
    ("generation", b'{"choices": [{"message": {"content": "ok"}}], "id": "\xed\xa0\x80"}'),
    ("generation", {"choices": [{"message": {"content": "\ud800"}}]}),  # a lone surrogate JSON escapes: not text
]


@pytest.mark.parametrize(("role", "reply"), ROLE_REPLIES)
def test_a_2xx_reply_without_what_its_role_must_give_back_fails(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], role: str, reply: dict[str, Any] | bytes,
) -> None:  # fmt: skip
    account = make_account()
    settings(live_db, account)
    bad, good = recorders(body=reply if isinstance(reply, bytes) else json.dumps(reply).encode()), recorders()
    config = cfg(
        live_config,
        HostModel(base_url=url(bad), provider_type="ollama", role=role, model_name="bad"),  # type: ignore[arg-type]
        HostModel(base_url=url(good), provider_type="ollama", role=role, model_name="good"),  # type: ignore[arg-type]
    )
    payload: dict[str, dict[str, Any]] = {
        "generation": {"messages": [{"role": "user", "content": "t"}]},
        "embedding": {"input": "t"},
    }
    body = payload.get(role, {"query": "q", "documents": ["d"]})
    to_bad = add_entry(live_db, account, "host", url(bad), adapter="ollama", role=role, model="bad")
    to_good = add_entry(live_db, account, "host", url(good), adapter="ollama", role=role, model="good")
    assert blocked(engine, config, made(account, to_bad, **body)) == "bad_reply"
    assert runs(live_db, account)[-1] == ("failed", {"error": "bad_reply", "status": 200})
    assert send(engine, config, made(account, to_good, **body)).status == 200  # positive control
    assert len(bad.requests) == 1


@pytest.mark.parametrize(
    ("role", "reply"),
    [
        ("generation", b'{"choices": [{"message": {"content": "ok"}}]}'),
        ("generation", '{"choices": [{"message": {"content": "é 知藏 ✓ 𝄞"}}]}'.encode()),  # UTF-8 of 2, 3 and 4 bytes
        ("rerank", b'{"results": [{"index": 0.0, "relevance_score": 1}, {"index": 1e0, "relevance_score": 0.5}]}'),
        ("embedding", b'{"data": [{"embedding": [' + b", ".join([b"1"] * 1024) + b"]}]}"),
        # the largest single-precision float and what rounds to it, in size
        (
            "embedding",
            b'{"data": [{"embedding": ['
            + b", ".join([b"0"] * 1022 + [b"-340282356779733661637539395458142568447", b"3.4028234663852886e38"])
            + b"]}]}",
        ),
    ],
)
def test_a_2xx_reply_with_what_its_role_must_give_back_succeeds_whatever_digits_its_numbers_have(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], role: str, reply: bytes,
) -> None:  # fmt: skip
    """A whole number written with a fraction or an exponent (0.0, 1e0) is still a whole number; a number written
    without one is still a number. Each role's request goes to its own path (docs/12 section 2)."""
    account = make_account()
    settings(live_db, account)
    model = recorders(body=reply)
    config = cfg(live_config, HostModel(base_url=url(model), provider_type="ollama", role=role, model_name="m"))  # type: ignore[arg-type]
    bodies: dict[str, dict[str, Any]] = {
        "generation": {},  # made()'s own messages
        "embedding": {"input": "t"},
        "rerank": {"query": "q", "documents": ["a", "b"]},
    }
    paths = {"generation": "/v1/chat/completions", "embedding": "/v1/embeddings", "rerank": "/v1/rerank"}
    to_model = add_entry(live_db, account, "host", url(model), adapter="ollama", role=role, model="m")
    assert send(engine, config, made(account, to_model, **bodies[role])).status == 200
    assert runs(live_db, account)[-1] == ("succeeded", {"status": 200})
    assert [path for path, _ in model.requests] == [paths[role]]


def usage_reply(**usage: Any) -> bytes:
    """A valid generation reply whose usage object is written as given (numbers in their own digits)."""
    fields = ", ".join(f'"{name}": {value}' for name, value in usage.items())
    return b'{"choices": [{"message": {"content": "ok"}}], "usage": {' + fields.encode() + b"}}"


@pytest.mark.parametrize(
    ("reply", "prices", "cost", "tokens"),
    [
        (usage_reply(cost="0.000123456789012345678"), PRICES, Decimal("0.000123456789012345678"), (None, None)),
        (usage_reply(prompt_tokens=1000, completion_tokens=500), PRICES, Decimal("0.0025"), (1000, 500)),
        (usage_reply(prompt_tokens=1000, completion_tokens=500), None, None, (1000, 500)),
        (usage_reply(prompt_tokens=1000), PRICES, None, (1000, None)),  # a generation's output tokens are needed
        (b'{"choices": [{"message": {"content": "ok"}}]}', PRICES, None, (None, None)),
        (usage_reply(cost="-1", prompt_tokens=10, completion_tokens=0), None, None, (10, 0)),
        (usage_reply(cost="true", prompt_tokens="true", completion_tokens=2), PRICES, None, (None, 2)),
        # whole numbers written with a fraction or an exponent are counted
        (usage_reply(prompt_tokens="4.0", completion_tokens="1e0"), PRICES, Decimal("0.0000075"), (4, 1)),
        (usage_reply(prompt_tokens="4.5", completion_tokens=1), PRICES, None, (None, 1)),  # not a whole number
        # a reported cost is taken to its last digit whenever the database's numeric holds it, ending zeros or not
        # (more of them than the numeric has places are dropped, as they do not change the number), however small or
        # large a double would make it (what the API shows is rounded there, not here)
        (usage_reply(cost="0.25" + "0" * 16400, prompt_tokens=1, completion_tokens=1), PRICES, Decimal("0.25"), (1, 1)),
        (usage_reply(cost="0e-20000", prompt_tokens=10, completion_tokens=0), PRICES, Decimal(0), (10, 0)),
        (usage_reply(cost="0." + "1" * 41), None, Decimal("0." + "1" * 41), (None, None)),
        (usage_reply(cost="1e-50", prompt_tokens=10, completion_tokens=0), PRICES, Decimal("1e-50"), (10, 0)),
        (usage_reply(cost="0.1" + "0" * 16381 + "1"), None, Decimal("0.1" + "0" * 16381 + "1"), (None, None)),
        (usage_reply(cost="2e-324"), None, Decimal("2e-324"), (None, None)),  # a double would make it 0
        (usage_reply(cost="1.8e308"), None, Decimal("1.8e308"), (None, None)),  # a double would make it infinite
        (usage_reply(cost="1e131071"), None, Decimal("1e131071"), (None, None)),
        # a number the numeric (a cost) or a bigint (a count) cannot hold, or no Decimal can: not reported, and the
        # reply still succeeds
        (
            usage_reply(cost="0.1" + "0" * 16400 + "1", prompt_tokens=10, completion_tokens=0),
            PRICES,
            Decimal("0.0000125"),
            (10, 0),
        ),
        (usage_reply(cost="1e131072", prompt_tokens=10, completion_tokens=0), PRICES, Decimal("0.0000125"), (10, 0)),
        (usage_reply(prompt_tokens=2**63, completion_tokens=1), PRICES, None, (None, 1)),
        (usage_reply(prompt_tokens="9" * 5000, completion_tokens=1), PRICES, None, (None, 1)),
        (
            usage_reply(cost="1e9999999999999999999", prompt_tokens=10, completion_tokens=0),
            PRICES,
            Decimal("0.0000125"),
            (10, 0),
        ),
        # tokens at the prices, with no rounding however many digits they take
        (
            usage_reply(prompt_tokens=2**63 - 1, completion_tokens=2**63 - 1),
            '{"input": 1.0000000000000000000001, "output": 0}',
            Decimal("9223372036854.7758070009223372036854775807"),
            (2**63 - 1, 2**63 - 1),
        ),
    ],
)
def test_a_remote_run_is_settled_by_what_its_reply_reports(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, reply: bytes, prices: dict[str, Any] | str | None,
    cost: Decimal | None, tokens: tuple[int | None, int | None],
) -> None:  # fmt: skip
    """Its reported cost, else its tokens at the prices recorded with the run (exactly), else unknown. The run's row
    keeps the prices it was recorded with, as the entry wrote them."""
    account = make_account()
    settings(live_db, account)
    model = recorders(body=reply)
    entry = add_entry(live_db, account, "remote", url(model), adapter="ollama", model="m", prices=prices)
    send(engine, cfg(live_config, allowed=allow(model)), made(account, entry))
    assert settled(live_db, account) == ("succeeded", cost, *tokens)
    written = {"input": None, "output": None} if prices is None else {"input": "1.25", "output": "2.5"}
    if isinstance(prices, str):
        written = {"input": "1.0000000000000000000001", "output": "0"}
    assert recorded_prices(live_db, account) == written
    counted = sum(t for t in tokens if t)
    assert counters(live_db, account) == ({"ai_remote_tokens": counted} if counted else {})


@pytest.mark.parametrize(
    "stored",
    ['{"input": true, "output": 2.5}', '{"input": -1, "output": 2.5}', '{"input": "1.25", "output": 2.5}', '"none"'],
)
def test_a_price_stored_as_anything_but_a_number_not_below_0_is_not_known(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, stored: str,
) -> None:  # fmt: skip
    """setAISettings writes only numbers from 0 (ADR-036 point 3); a row written otherwise still records and settles
    its run: such a price is not known, so tokens are not priced and the cost stays unknown."""
    account = make_account()
    settings(live_db, account)
    model = recorders(body=usage_reply(prompt_tokens=1000, completion_tokens=500))
    entry = add_entry(live_db, account, "remote", url(model), adapter="ollama", model="m", prices=stored)
    send(engine, cfg(live_config, allowed=allow(model)), made(account, entry))
    assert settled(live_db, account) == ("succeeded", None, 1000, 500)
    written = {"input": None, "output": None} if stored == '"none"' else {"input": None, "output": "2.5"}
    assert recorded_prices(live_db, account) == written


def test_a_reply_that_fails_is_still_settled_and_counted(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """A 2xx without its role's output, and a refusal status, still cost what they report; whether a call
    succeeded and what it cost are judged apart."""
    account = make_account()
    settings(live_db, account)
    without = recorders(body=b'{"usage": {"cost": 0.5, "prompt_tokens": 4, "completion_tokens": 1}}')
    refusing = recorders(status=429, body=b'{"usage": {"cost": 0.25}}')
    config = cfg(live_config, allowed=(*allow(without), *allow(refusing)))
    first = add_entry(live_db, account, "remote", url(without), adapter="ollama", model="a")
    assert blocked(engine, config, made(account, first)) == "bad_reply"
    assert settled(live_db, account) == ("failed", Decimal("0.5"), 4, 1)
    second = add_entry(live_db, account, "remote", url(refusing), adapter="ollama", model="b")
    assert blocked(engine, config, made(account, second)) == "http_status"
    assert settled(live_db, account) == ("failed", Decimal("0.25"), None, None)
    assert counters(live_db, account) == {"ai_remote_tokens": 5}


def test_a_host_run_costs_nothing_and_counts_its_tokens_as_local(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder],
) -> None:  # fmt: skip
    account = make_account()
    settings(live_db, account)
    model = recorders(body=usage_reply(cost=9, prompt_tokens=7, completion_tokens=3))
    embedder = recorders(body=VALID[:-1] + b', "usage": {"prompt_tokens": 5}}')  # no completion_tokens
    config = cfg(
        live_config,
        HostModel(base_url=url(model), provider_type="ollama", role="generation", model_name="m"),
        HostModel(base_url=url(embedder), provider_type="ollama", role="embedding", model_name="e"),
    )
    entry = add_entry(live_db, account, "host", url(model), adapter="ollama", model="m", prices=PRICES)
    send(engine, config, made(account, entry))
    assert settled(live_db, account) == ("succeeded", Decimal(0), 7, 3)
    to_embedder = add_entry(live_db, account, "host", url(embedder), adapter="ollama", role="embedding", model="e")
    send(engine, config, made(account, to_embedder, input="t"))
    assert settled(live_db, account) == ("succeeded", Decimal(0), 5, 0)  # an embedding has no output tokens
    assert counters(live_db, account) == {"ai_local_tokens": 15}


@pytest.mark.parametrize(
    ("usage", "tokens"),
    [
        (b', "usage": {"prompt_tokens": 5, "completion_tokens": null}', (5, 0)),
        (b', "usage": {"prompt_tokens": 5, "completion_tokens": "1"}', (5, 0)),
        (b', "usage": {"cost": 0.5}', (None, 0)),
        (b', "usage": null', (None, 0)),
        (b"", (None, 0)),
        (b', "usage": {"prompt_tokens": "5", "completion_tokens": 2}', (None, 2)),  # a count it gives is kept
    ],
)
def test_an_embedding_wrote_no_output_tokens_unless_it_counts_some(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], usage: bytes, tokens: tuple[int | None, int],
) -> None:  # fmt: skip
    """ADR-036 point 3: an embedding has no output tokens, so a reply of one that gives no count of them (none, not a
    count, no usage at all) wrote 0, whether or not its input tokens can be read."""
    account = make_account()
    settings(live_db, account)
    embedder = recorders(body=VALID[:-1] + usage + b"}")
    config = cfg(
        live_config, HostModel(base_url=url(embedder), provider_type="ollama", role="embedding", model_name="e")
    )
    entry = add_entry(live_db, account, "host", url(embedder), adapter="ollama", role="embedding", model="e")
    send(engine, config, made(account, entry, input="t"))
    assert settled(live_db, account) == ("succeeded", Decimal(0), *tokens)


def held_before_settling(
    monkeypatch: pytest.MonkeyPatch, live_db: LiveDatabase, workspace: uuid.UUID
) -> list[psycopg.Connection[Any]]:
    """Takes the workspace's settings row FOR SHARE, as a last decision does, right before the first run is settled,
    in a connection the test closes to let it go: recording a run takes the row too, so it cannot be held before."""
    held: list[psycopg.Connection[Any]] = []
    finish = egress._finish

    def holding_first(*args: Any) -> None:
        if not held:
            holder = psycopg.connect(live_db.admin_url)
            holder.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR SHARE", (workspace,))
            held.append(holder)
        finish(*args)

    monkeypatch.setattr(egress, "_finish", holding_first)
    return held


def test_settling_a_remote_run_waits_for_the_settings_row_and_counts_in_the_runs_month(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The settlement takes the workspace's settings row FOR NO KEY UPDATE, the lock the budget's checks are ordered
    by: while another transaction holds it FOR SHARE (as a last decision does), the run stays running. Its tokens
    count in the month the run was recorded in, however long that wait: here the run is moved to the last hour of the
    month before while its settlement waits."""
    fake = Fake()
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", model="fake-cost-0.5")
    outcome: list[int] = []
    held = held_before_settling(monkeypatch, live_db, account.workspace_id)
    sender = threading.Thread(
        target=lambda: outcome.append(send(engine, live_config, made(account, entry), fake=fake).status)
    )
    sender.start()
    try:
        assert waiting_on_a_lock(live_db, "FOR NO KEY UPDATE")
        assert fake.calls == [(entry, "summarize")]  # the request was answered; its settlement waits
        assert settled(live_db, account) == ("running", None, None, None)
        with live_db.admin() as su:
            su.execute(
                "UPDATE ai_runs SET created_at = (date_trunc('month', now() AT TIME ZONE 'UTC') - interval '1 hour')"
                " AT TIME ZONE 'UTC' WHERE workspace_id = %s",
                (account.workspace_id,),
            )
    finally:
        held[0].close()
    sender.join(10)
    assert outcome == [200]
    assert settled(live_db, account) == ("succeeded", Decimal("0.5"), 6, 38)
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT period = (date_trunc('month', now() AT TIME ZONE 'UTC') - interval '1 month')::date, metric, value"
            " FROM usage_counters WHERE workspace_id = %s",
            (account.workspace_id,),
        ).fetchall()
    assert rows == [(True, "ai_remote_tokens", 44)]  # the month before, not this one


@pytest.mark.parametrize("failure", ["address_not_allowed", "connection_failed"])
def test_settling_a_remote_run_that_wrote_nothing_waits_for_the_settings_row_too(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, failure: str, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """ADR-036 point 5 orders every remote settlement by the settings row, one that only takes the run to 0 too: a
    request the last hop refused, and one whose connection could not be made, wait while the row is held."""
    account = make_account()
    settings(live_db, account)
    model = recorders()
    allowed = allow(model) if failure == "connection_failed" else ()  # else a loopback address no remote may reach
    if failure == "connection_failed":
        model.close()  # nothing listens at its port any more
    entry = add_entry(live_db, account, "remote", url(model), adapter="ollama", model="m", prices=PRICES)
    outcome: list[str] = []

    def calling() -> None:
        with pytest.raises(Blocked) as caught:
            send(engine, cfg(live_config, allowed=allowed), made(account, entry), timeout=5)
        outcome.append(caught.value.reason)

    held = held_before_settling(monkeypatch, live_db, account.workspace_id)
    sender = threading.Thread(target=calling)
    sender.start()
    try:
        assert waiting_on_a_lock(live_db, "FOR NO KEY UPDATE")
        assert settled(live_db, account) == ("running", None, None, None)
    finally:
        held[0].close()
    sender.join(10)
    assert outcome == [failure]
    assert settled(live_db, account) == ("failed", Decimal(0), None, None)
    assert model.requests == []


@pytest.mark.parametrize("failing", ["parse", "conforms", "usage", "priced"])
def test_a_reply_that_cannot_be_read_leaves_the_run_unknown_not_running(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    remote_allowed: None, monkeypatch: pytest.MonkeyPatch, failing: str,
) -> None:  # fmt: skip
    """Whatever goes wrong between the reply and writing its settlement (reading it, judging it, reading its usage,
    pricing its tokens), the run is settled as one with no usable reply: the model may have run, so its cost is not
    known. The reply reports no cost, so its tokens are priced."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", model="fake-cost-unknown", prices=PRICES)

    def unreadable(*args: Any) -> Any:
        raise RuntimeError("the reply could not be read")

    monkeypatch.setattr(adapter, failing, unreadable)
    with pytest.raises(RuntimeError):
        send(engine, live_config, made(account, entry), fake=Fake())
    assert settled(live_db, account) == ("unknown", None, None, None)
    assert runs(live_db, account)[-1] == ("unknown", {"error": "interrupted"})


def test_with_all_twenty_entries_used_one_is_removed_or_changed_and_a_new_model_is_added_and_called(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    contract: Contract, remote_allowed: None,
) -> None:  # fmt: skip
    """ADR-036 point 7 (its acceptance for the 20 entries): each run names the model it used itself (`result.model`),
    so with every one of a workspace's 20 entries used by a run, one is removed and a new model added in its place
    through setAISettings, and the new one answers; the removed entry's run stays, its entry set to null, naming the
    model, and today's spend is the same. One only runs refer to may become another model; one an embedding profile
    refers to is still 409, removed or changed."""
    fake = Fake()
    app = create_app(live_config, fake=fake)  # the fake registered with the app and the egress alike
    try:
        account = make_account()
        page, csrf = signed_in(app, account)
        on: dict[str, Any] = {"enabled": True, "remote_content_policy": "public_only"}
        twenty = [FAKE_REMOTE | {"name": f"m{i}", "model_name": f"fake-m{i}"} for i in range(20)]
        saved = contract.check("setAISettings", put(page, csrf, settings_body(twenty, **on)))["providers"]
        for entry in saved:
            send(engine, live_config, made(account, uuid.UUID(entry["id"])), fake=fake)
        assert len(fake.calls) == 20
        spent = contract.check("getAISettings", page.get(AI))["daily_spent"]
        new = FAKE_REMOTE | {"name": "new", "model_name": "fake-new"}
        full = put(page, csrf, settings_body([*map(as_read, saved), new], **on))
        assert refused(full, contract) == ["body.providers"]  # 21 entries: no room for another
        gone, kept = saved[0], saved[1:]
        swapped = contract.check("setAISettings", put(page, csrf, settings_body([*map(as_read, kept), new], **on)))
        (added,) = (e for e in swapped["providers"] if e["name"] == "new")
        assert [e["id"] for e in swapped["providers"]] == [e["id"] for e in kept] + [added["id"]]
        assert contract.check("getAISettings", page.get(AI))["daily_spent"] == spent
        send(engine, live_config, made(account, uuid.UUID(added["id"])), fake=fake)
        assert fake.calls[-1] == (uuid.UUID(added["id"]), "summarize")
        with live_db.admin() as su:
            used = su.execute(
                "SELECT result->'model'->>'model_name' FROM ai_runs"
                " WHERE workspace_id = %s AND provider_config_id = %s",
                (account.workspace_id, uuid.UUID(added["id"])),
            ).fetchall()
        assert used == [("fake-new",)]  # 4c-3c R1-01
        # Another model for an entry only runs refer to.
        changed = [as_read(kept[0], model_name="fake-other"), *map(as_read, swapped["providers"][1:])]
        assert put(page, csrf, settings_body(changed, **on)).status_code == 200
        now = {e["id"]: e["model_name"] for e in contract.check("getAISettings", page.get(AI))["providers"]}
        assert now[kept[0]["id"]] == "fake-other" != kept[0]["model_name"]  # the entry is changed, its runs are not
        with live_db.admin() as su:
            named = dict(
                su.execute(
                    "SELECT result->'model'->>'model_name', provider_config_id FROM ai_runs WHERE workspace_id = %s"
                    " AND result->'model'->>'model_name' = ANY(%s)",
                    (account.workspace_id, [gone["model_name"], kept[0]["model_name"]]),
                ).fetchall()
            )
            model = su.execute(
                "SELECT result->'model' FROM ai_runs WHERE workspace_id = %s AND provider_config_id IS NULL",
                (account.workspace_id,),
            ).fetchall()
        assert named == {gone["model_name"]: None, kept[0]["model_name"]: uuid.UUID(kept[0]["id"])}
        identity = ("location", "role", "provider_type", "base_url", "model_name", "connector_id")
        assert model == [({key: gone[key] for key in identity},)]
        # An embedding profile still holds its entry.
        held = kept[1]
        add_profile(live_db, account, held["id"])
        current = contract.check("getAISettings", page.get(AI))["providers"]
        rest = [as_read(e) for e in current if e["id"] != held["id"]]
        assert refused(put(page, csrf, settings_body(rest, **on)), contract, status=409) == []
        other = [as_read(e, model_name="fake-x") if e["id"] == held["id"] else as_read(e) for e in current]
        assert refused(put(page, csrf, settings_body(other, **on)), contract, status=409) == []
        assert contract.check("getAISettings", page.get(AI))["providers"] == current
    finally:
        app.state.engine.dispose()


def unsafe_last_decision(
    monkeypatch: pytest.MonkeyPatch, engine: Engine, found: BaseException, *, recording_fails: bool
) -> list[str]:
    """The last decision's connection, a new one (the pool emptied once the run was reserved), is refused by a connect
    hook with `found`, as app.db's hook refuses a role that could bypass row-level security (RuntimeRoleError): that
    one connection only, made by the thread deciding. Recording a run raises the database's error when
    `recording_fails`. Returns the states the egress was asked to record runs as."""
    armed: list[int] = []  # the thread whose next new connection is refused

    def refuse(dbapi_connection: Any, record: Any) -> None:
        if armed and armed[0] == threading.get_ident():
            armed.clear()
            dbapi_connection.close()  # as app.db's hook does: SQLAlchemy does not close it
            raise found

    event.listen(engine, "connect", refuse)
    deciding_again, finishing, recorded = egress._decided_again, egress._finish, []

    def at_the_decision(*args: Any) -> Any:
        deciding, ready = deciding_again(*args)

        def emptied_first(end: float) -> Any:
            engine.pool.dispose()  # so the decision's connection is a new one
            armed.append(threading.get_ident())
            return deciding(end)

        return emptied_first, ready

    def finish(*args: Any, **kwargs: Any) -> Any:
        recorded.append(args[3])
        if recording_fails:
            raise OperationalError("COMMIT", None, Exception("the connection closed"))
        return finishing(*args, **kwargs)

    monkeypatch.setattr(egress, "_decided_again", at_the_decision)
    monkeypatch.setattr(egress, "_finish", finish)
    return recorded


@pytest.mark.parametrize("unsafe", [True, False], ids=["role unsafe", "another error"])
def test_a_role_found_unsafe_by_the_last_decision_goes_on_as_it_is_and_nothing_more_is_written(
    unsafe: bool, engine: Engine, live_config: AppConfig, live_db: LiveDatabase,
    make_account: Callable[..., Account], remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The last decision's new connection finds the database role unsafe, before anything is written, and recording
    the run would raise the database's error. Nothing more is written with that role: the run is left as reserved,
    and the same error goes on, for the worker to stop on it, not the one recording would raise in its place (4b-2
    closing check's follow-up). Control: another error there is recorded as before, the run unknown, interrupted."""
    account = make_account()
    settings(live_db, account)
    entry = add_entry(live_db, account, "remote", "", prices=PRICES)
    found = RuntimeRoleError("found by a new connection") if unsafe else RuntimeError("the connection broke")
    recorded, fake = unsafe_last_decision(monkeypatch, engine, found, recording_fails=unsafe), Fake()
    with pytest.raises(type(found)) as raised:
        send(engine, live_config, made(account, entry), fake=fake)
    assert raised.value is found and fake.calls == []
    if unsafe:
        assert recorded == [] and settled(live_db, account) == ("running", None, None, None)
    else:
        assert recorded == ["unknown"] and runs(live_db, account)[-1] == ("unknown", {"error": "interrupted"})
