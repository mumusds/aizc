"""The single egress (ADR-028 points 6 and 7; ADR-030 point 2): every call is decided again right before it is sent,
against local recording endpoints, and leaves one ai_runs row that holds codes and a hash, never content.

Every refusal is shown against an endpoint that also receives a positive control, so "zero requests" cannot come
from an endpoint nobody could reach.
"""

import hashlib
import json
import secrets
import socket
import threading
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from conftest import Account, LiveDatabase
from fastapi import FastAPI
from sqlalchemy import Engine, event
from test_ai_policy import add_resource
from test_ai_settings_api import AI, add_connector, as_written, put, signed_in, wait_for_lock_waiters
from test_ai_settings_api import settings as settings_body
from test_outbound import LOOPBACK, Recorder, allow, own_private_address

from app.ai.egress import Blocked, Call, send
from app.config import AppConfig, HostModel
from app.db import create_db_engine
from app.main import create_app

ADAPTER = "ollama"


@pytest.fixture
def engine(live_config: AppConfig) -> Iterator[Engine]:
    engine = create_db_engine(live_config.database_url, pool_size=2)  # the runtime role, as the API and worker
    yield engine
    engine.dispose()


@pytest.fixture
def api(live_config: AppConfig) -> Iterator[FastAPI]:
    app = create_app(live_config)
    yield app
    app.state.engine.dispose()


@pytest.fixture
def recorders() -> Iterator[Callable[..., Recorder]]:
    made: list[Recorder] = []

    def make(address: str = "127.0.0.1", **reply: Any) -> Recorder:
        made.append(Recorder(address, **reply).start())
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


def settings(live_db: LiveDatabase, account: Account, enabled: bool = True, remote: str = "public_only") -> None:
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO ai_settings(workspace_id, enabled, remote_content_policy) VALUES (%s, %s, %s)"
            " ON CONFLICT (workspace_id) DO UPDATE SET enabled = EXCLUDED.enabled,"
            " remote_content_policy = EXCLUDED.remote_content_policy",
            (account.workspace_id, enabled, remote),
        )


def entry(
    live_db: LiveDatabase, account: Account, location: str, base_url: str, *, role: str = "generation",
    model: str = "m", connector: str | None = None,
) -> uuid.UUID:  # fmt: skip
    with live_db.admin() as su:
        row = su.execute(
            "INSERT INTO provider_configs(workspace_id, name, location, role, provider_type, base_url, model_name,"
            " connector_id, enabled) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, true) RETURNING id",
            (account.workspace_id, model, location, role, ADAPTER, base_url, model, connector),
        ).fetchone()
    assert row is not None
    return uuid.UUID(str(row[0]))


def switch_off(live_db: LiveDatabase, entry_id: uuid.UUID) -> None:
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET enabled = false WHERE id = %s", (entry_id,))


def url(recorder: Recorder, ip: str = "127.0.0.1") -> str:
    return f"http://{ip}:{recorder.port}/v1"


def host(recorder: Recorder, model: str = "m", role: str = "generation") -> HostModel:
    return HostModel(base_url=url(recorder), provider_type=ADAPTER, role=role, model_name=model)  # type: ignore[arg-type]


def cfg(live_config: AppConfig, *models: HostModel, allowed: Any = ()) -> AppConfig:
    return live_config.model_copy(
        update={"host_models": models, "host_networks": (LOOPBACK,), "egress_test_allow": allowed}
    )


def call(
    account: Account, entry_id: uuid.UUID, *resources: uuid.UUID, text: str = "synthetic text", **body: Any
) -> Call:
    payload = {"messages": [{"role": "user", "content": text}], **body}
    return Call(account.workspace_id, account.user_id, entry_id, resources, "summarize", "p1", payload)


def refused(engine: Engine, config: AppConfig, made: Call) -> str:
    with pytest.raises(Blocked) as caught:
        send(engine, config, made, timeout=5)
    return caught.value.reason


def runs(live_db: LiveDatabase, account: Account) -> list[tuple[str, dict[str, Any]]]:
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT state, result FROM ai_runs WHERE workspace_id = %s ORDER BY created_at, id", (account.workspace_id,)
        )
        return [(state, result) for state, result in rows]


def bodies(*endpoints: Recorder) -> str:
    return "".join(body.decode() for endpoint in endpoints for _, body in endpoint.requests)


def test_content_reaches_only_the_models_its_policy_allows(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """Point 7, first item: a public article reaches the remote model and a local_only document the host model
    (positive controls); no fragment of local_only or disabled content reaches the remote model, and disabled content
    reaches no generation model. Each refusal leaves a failed run, and no run holds any of the content."""
    account = make_account()
    settings(live_db, account)
    remote, local = recorders(), recorders()
    config = cfg(live_config, host(local), allowed=allow(remote))
    to_remote, to_host = entry(live_db, account, "remote", url(remote)), entry(live_db, account, "host", url(local))
    article, document = add_resource(live_db, account, "article"), add_resource(live_db, account, "document")
    note = add_resource(live_db, account, "note", "disabled")
    mark = {article: f"PUBLIC-{secrets.token_hex(4)}", document: f"LOCAL-{secrets.token_hex(4)}",
            note: f"OFF-{secrets.token_hex(4)}"}  # fmt: skip

    def carrying(entry_id: uuid.UUID, *resources: uuid.UUID) -> Call:
        return call(account, entry_id, *resources, text=" ".join(mark[r] for r in resources))

    assert send(engine, config, carrying(to_remote, article), timeout=5).status == 200
    assert refused(engine, config, carrying(to_remote, article, document)) == "policy_forbids_remote"
    assert refused(engine, config, carrying(to_remote, note)) == "policy_disabled"
    assert refused(engine, config, carrying(to_host, note)) == "policy_disabled"
    assert send(engine, config, carrying(to_host, document), timeout=5).status == 200
    assert len(remote.requests) == len(local.requests) == 1
    assert mark[article] in bodies(remote) and mark[document] in bodies(local)
    assert mark[document] not in bodies(remote) and mark[note] not in bodies(remote, local)
    assert [(state, result.get("error")) for state, result in runs(live_db, account)] == [
        ("succeeded", None), ("failed", "policy_forbids_remote"), ("failed", "policy_disabled"),
        ("failed", "policy_disabled"), ("succeeded", None),
    ]  # fmt: skip
    assert not any(m in json.dumps(runs(live_db, account)) for m in mark.values())
    with live_db.admin() as su:
        stored = su.execute(
            "SELECT resource_id, input_hash FROM ai_runs WHERE workspace_id = %s ORDER BY created_at, id LIMIT 1",
            (account.workspace_id,),
        ).fetchone()
    sent = {**carrying(to_remote, article).payload, "model": "m"}
    canonical = json.dumps(sent, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    assert stored == (article, hashlib.sha256(canonical).hexdigest())


def test_a_queued_call_is_decided_again_when_it_is_sent(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """Point 7, second item: the same queued call reaches the model (positive control), then gets nothing once only
    the workspace's enabled is turned off, only its remote_content_policy, only the instance's
    allow_remote_providers, or only its model entry is switched off. Embedding on this host goes on while generation
    is off (point 3), and an embedding entry is only ever asked to embed, whatever the caller's body says."""
    account = make_account()
    settings(live_db, account)
    remote, local = recorders(), recorders()
    config = cfg(live_config, host(local, "e", "embedding"), allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    embedding = entry(live_db, account, "host", url(local), role="embedding", model="e")
    queued = call(account, to_remote)
    assert send(engine, config, queued, timeout=5).status == 200
    settings(live_db, account, enabled=False)
    assert refused(engine, config, queued) == "workspace_ai_disabled"
    assert send(engine, config, call(account, embedding), timeout=5).status == 200
    assert [path for path, _ in local.requests] == ["/v1/embeddings"]
    settings(live_db, account, remote="disabled")
    assert refused(engine, config, queued) == "workspace_remote_disabled"
    settings(live_db, account)
    with live_db.admin() as su:
        su.execute("UPDATE instance_settings SET value = 'false' WHERE key = 'allow_remote_providers'")
    assert refused(engine, config, queued) == "instance_remote_disabled"
    with live_db.admin() as su:
        su.execute("UPDATE instance_settings SET value = 'true' WHERE key = 'allow_remote_providers'")
    switch_off(live_db, to_remote)
    assert refused(engine, config, queued) == "entry_disabled"
    assert len(remote.requests) == len(local.requests) == 1


def test_a_redirect_is_not_followed_and_the_call_fails(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder],
) -> None:  # fmt: skip
    """Point 7, last item: a listed host model answers with a redirect to a second endpoint, which gets nothing
    although it answers a call of its own (positive control); the redirected call is recorded as failed, also when the
    redirect's body never finishes. A 2xx reply that does not finish in time leaves the run unknown: the model may
    have run."""
    account = make_account()
    settings(live_db, account)
    second = recorders()
    first = recorders(status=302, location=url(second) + "/chat/completions")
    config = cfg(live_config, host(first, "a"), host(second, "b"))
    via_first = entry(live_db, account, "host", url(first), model="a")
    via_second = entry(live_db, account, "host", url(second), model="b")
    assert send(engine, config, call(account, via_second), timeout=5).status == 200
    assert refused(engine, config, call(account, via_first)) == "http_status"
    assert len(first.requests) == len(second.requests) == 1
    assert runs(live_db, account)[-1] == ("failed", {"error": "http_status", "status": 302})
    stuck = recorders(status=302, location=url(second) + "/chat/completions", trickle=True)
    config = cfg(live_config, host(stuck, "t"))
    with pytest.raises(Blocked, match="http_status"):
        send(engine, config, call(account, entry(live_db, account, "host", url(stuck), model="t")), timeout=1)
    assert runs(live_db, account)[-1] == ("failed", {"error": "http_status", "status": 302})
    assert len(second.requests) == 1
    slow = recorders(trickle=True)
    config = cfg(live_config, host(slow, "s"))
    with pytest.raises(Blocked, match="timed_out"):
        send(engine, config, call(account, entry(live_db, account, "host", url(slow), model="s")), timeout=1)
    assert runs(live_db, account)[-1] == ("unknown", {"error": "timed_out"})


def test_a_remote_entry_at_a_private_address_gets_nothing(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """Point 7, last item: a remote entry whose address is on this machine's private network gets nothing, while the
    same endpoint, listed as a recording endpoint, does receive the call (positive control)."""
    ip = own_private_address()
    target = recorders(ip)
    account = make_account()
    settings(live_db, account)
    to_remote = entry(live_db, account, "remote", url(target, ip))
    assert (
        send(engine, cfg(live_config, allowed=allow(target, ip=ip)), call(account, to_remote), timeout=5).status == 200
    )
    assert refused(engine, cfg(live_config), call(account, to_remote)) == "address_not_allowed"
    assert len(target.requests) == 1
    assert runs(live_db, account)[-1] == ("failed", {"error": "address_not_allowed"})


def test_a_model_the_instance_dropped_gets_nothing_while_another_at_its_address_still_answers(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder],
) -> None:  # fmt: skip
    """ADR-030 egress acceptance: models A and B at one host address both answer; once only A leaves the instance's
    configuration, with the workspace's entries untouched, A gets nothing and a failed run, and B still answers. The
    model asked is always the entry's own, even when the caller's body names the dropped one."""
    account = make_account()
    settings(live_db, account)
    local = recorders()
    a, b = (
        entry(live_db, account, "host", url(local), model="a"),
        entry(live_db, account, "host", url(local), model="b"),
    )
    to_a, to_b = call(account, a, text="for a"), call(account, b, text="for b", model="a")
    both = cfg(live_config, host(local, "a"), host(local, "b"))
    assert send(engine, both, to_a, timeout=5).status == 200
    assert send(engine, both, to_b, timeout=5).status == 200
    only_b = cfg(live_config, host(local, "b"))
    assert refused(engine, only_b, to_a) == "host_model_not_configured"
    assert send(engine, only_b, to_b, timeout=5).status == 200
    sent = [(json.loads(body)["model"], json.loads(body)["messages"][0]["content"]) for _, body in local.requests]
    assert sent == [("a", "for a"), ("b", "for b"), ("b", "for b")]  # B's body asked for A: B is what is sent
    assert [state for state, _ in runs(live_db, account)] == ["succeeded", "succeeded", "failed", "succeeded"]


def test_calls_the_egress_cannot_make_are_refused_and_recorded(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """A connector entry (never connected to; its queue comes with T052) and a call carrying a resource of another
    workspace get nothing and a failed run; an entry of another workspace is not found and leaves no run in either
    workspace."""
    account, other = make_account(), make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    to_connector = entry(live_db, account, "connector", "", connector=add_connector(live_db, account))
    foreign = add_resource(live_db, other, "article")
    assert send(engine, config, call(account, to_remote), timeout=5).status == 200
    assert refused(engine, config, call(account, to_connector)) == "not_a_direct_target"
    assert refused(engine, config, call(account, to_remote, foreign)) == "resource_not_found"
    elsewhere = entry(live_db, other, "remote", url(remote))
    assert refused(engine, config, call(account, elsewhere)) == "entry_not_found"
    assert len(remote.requests) == 1
    assert [(state, result.get("error")) for state, result in runs(live_db, account)] == [
        ("succeeded", None), ("failed", "not_a_direct_target"), ("failed", "resource_not_found"),
    ]  # fmt: skip
    assert runs(live_db, other) == []


def test_a_model_change_saved_while_a_call_is_decided_is_waited_for(
    engine: Engine, api: FastAPI, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """setAISettings changes the entry's model and pauses after its reference check, before it commits. A call made
    then waits for the save, is decided again on the entry as saved, and goes to the new model at its new address;
    its run names that model, so the old one is never recorded against an entry that no longer is it (ADR-030)."""
    account = make_account()
    settings(live_db, account)
    old, new = recorders(), recorders()
    config = cfg(live_config, allowed=allow(old, new))
    to_remote = entry(live_db, account, "remote", url(old), model="old")
    page, csrf = signed_in(api, account)
    (stored,) = page.get(AI).json()["providers"]
    moved = as_written(stored, base_url=url(new), model_name="new")
    changed = settings_body([moved], enabled=True, remote_content_policy="public_only")
    reached, release = threading.Event(), threading.Event()

    def pause_after_the_reference_check(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "FROM embedding_profiles" in statement:
            reached.set()
            release.wait(10)

    event.listen(api.state.engine, "after_cursor_execute", pause_after_the_reference_check)
    try:
        with ThreadPoolExecutor(2) as pool:
            saving = pool.submit(put, page, csrf, changed)
            try:
                assert reached.wait(10)
                sent = pool.submit(send, engine, config, call(account, to_remote), timeout=5)
                assert wait_for_lock_waiters(live_db, 1)
            finally:
                release.set()
            assert saving.result(timeout=10).status_code == 200
            assert sent.result(timeout=10).status == 200
    finally:
        event.remove(api.state.engine, "after_cursor_execute", pause_after_the_reference_check)
    assert (len(old.requests), len(new.requests)) == (0, 1)
    assert json.loads(new.requests[0][1])["model"] == "new"
    with live_db.admin() as su:
        model = su.execute("SELECT model_version FROM ai_runs WHERE workspace_id = %s", (account.workspace_id,))
        assert model.fetchall() == [("new",)]


def test_one_decision_reads_one_snapshot(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """The workspace is off and the entry on. Right after the egress has locked the entry, one commit turns the
    workspace on and the entry off: neither state lets the call go, so it must not go out from the old entry and the
    new workspace switch read side by side. The positive control shows the same call does go once both are on."""
    account = make_account()
    settings(live_db, account, enabled=False)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    flipped: list[bool] = []

    def flip_after_the_lock(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "FOR KEY SHARE" in statement and not flipped:
            flipped.append(True)
            with live_db.admin() as su:  # one transaction, committed here
                su.execute("UPDATE ai_settings SET enabled = true WHERE workspace_id = %s", (account.workspace_id,))
                su.execute("UPDATE provider_configs SET enabled = false WHERE id = %s", (to_remote,))

    event.listen(engine, "after_cursor_execute", flip_after_the_lock)
    try:
        assert refused(engine, config, call(account, to_remote)) == "entry_disabled"
    finally:
        event.remove(engine, "after_cursor_execute", flip_after_the_lock)
    assert flipped == [True] and remote.requests == []
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET enabled = true WHERE id = %s", (to_remote,))
    assert send(engine, config, call(account, to_remote), timeout=5).status == 200
    assert [state for state, _ in runs(live_db, account)] == ["failed", "succeeded"]


def test_the_call_is_decided_again_right_before_it_is_written(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """While the remote model's name is looked up, the caller appends to the messages it handed over: what is sent and
    hashed is what was handed over (positive control). While it is looked up again, the instance's remote switch is
    turned off, and another time the entry is made another model: the connection is made, yet nothing is written
    and the run fails."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", f"http://models.test:{remote.port}/v1")
    during: list[Callable[[], None]] = []
    real = socket.getaddrinfo

    def lookup(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        if host != "models.test":
            return real(host, port, *args, **kwargs)
        for step in during:
            step()
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    messages = [{"role": "user", "content": "checked"}]
    handed = Call(account.workspace_id, account.user_id, to_remote, [], "summarize", "p1", {"messages": messages})
    during.append(lambda: messages.append({"role": "user", "content": "added later"}))
    assert send(engine, config, handed, timeout=5).status == 200
    expected = {"messages": [{"role": "user", "content": "checked"}], "model": "m"}
    assert [json.loads(body) for _, body in remote.requests] == [expected]
    canonical = json.dumps(expected, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    with live_db.admin() as su:
        hashes = su.execute("SELECT input_hash FROM ai_runs WHERE workspace_id = %s", (account.workspace_id,))
        assert hashes.fetchall() == [(hashlib.sha256(canonical).hexdigest(),)]

    def instance_off() -> None:
        with live_db.admin() as su:
            su.execute("UPDATE instance_settings SET value = 'false' WHERE key = 'allow_remote_providers'")

    def another_model() -> None:
        with live_db.admin() as su:
            su.execute("UPDATE provider_configs SET model_name = 'other' WHERE id = %s", (to_remote,))

    during[:] = [another_model]
    assert refused(engine, config, call(account, to_remote)) == "entry_changed"
    during[:] = [instance_off]
    assert refused(engine, config, call(account, to_remote)) == "instance_remote_disabled"
    assert len(remote.requests) == 1
    assert [(state, result.get("error")) for state, result in runs(live_db, account)] == [
        ("succeeded", None), ("failed", "entry_changed"), ("failed", "instance_remote_disabled"),
    ]  # fmt: skip
