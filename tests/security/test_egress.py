"""The single egress (ADR-028 points 6 and 7; ADR-030 point 2): every call is decided again right before it is sent,
against local recording endpoints, and leaves one ai_runs row that holds codes and a hash, never content.

Every refusal is shown against an endpoint that also receives a positive control, so "zero requests" cannot come
from an endpoint nobody could reach.
"""

import hashlib
import json
import secrets
import socket
import struct
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from conftest import Account, LiveDatabase
from fastapi import FastAPI
from sqlalchemy import Engine, create_engine, event
from test_ai_policy import add_member, add_resource, prefer
from test_ai_settings_api import AI, add_connector, as_written, put, signed_in, wait_for_lock_waiters
from test_ai_settings_api import settings as settings_body
from test_outbound import LOOPBACK, Recorder, allow, own_private_address

from app.ai import egress as egress_module
from app.ai import outbound
from app.ai.egress import Blocked, Call, send
from app.config import AppConfig, HostModel
from app.db import create_db_engine, sqlalchemy_url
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


# A reply that carries what every role must give back (ADR-036 point 9): a recording endpoint answers each call with it
# unless a test says otherwise, so a call it receives succeeds whatever its role.
VALID = json.dumps(
    {
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
        "data": [{"index": 0, "embedding": [0.0] * 1024}],
        "results": [{"index": 0, "relevance_score": 1.0}],
    }
).encode()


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


def settings(live_db: LiveDatabase, account: Account, enabled: bool = True, remote: str = "public_only") -> None:
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO ai_settings(workspace_id, enabled, remote_content_policy) VALUES (%s, %s, %s)"
            " ON CONFLICT (workspace_id) DO UPDATE SET enabled = EXCLUDED.enabled,"
            " remote_content_policy = EXCLUDED.remote_content_policy",
            (account.workspace_id, enabled, remote),
        )


def routing(live_db: LiveDatabase, account: Account, **slots: uuid.UUID | None) -> None:
    """Points routing slots (generation_public, generation_private, embedding, rerank) of the settings row."""
    with live_db.admin() as su:
        for slot, entry_id in slots.items():
            assert slot in ("generation_public", "generation_private", "embedding", "rerank")
            su.execute(
                f"UPDATE ai_settings SET routing_{slot} = %s WHERE workspace_id = %s",  # noqa: S608
                (entry_id, account.workspace_id),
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
    payload = {"messages": [{"role": "user", "content": text}], "max_tokens": 16, **body}  # ADR-036 point 3
    role = "generation" if resources else None  # a call carrying content names the role it was routed for (T053)
    return Call(account.workspace_id, account.user_id, entry_id, resources, "summarize", "p1", payload, role=role)


def refused(engine: Engine, config: AppConfig, made: Call) -> str:
    with pytest.raises(Blocked) as caught:
        send(engine, config, made, timeout=5)
    return caught.value.reason


def runs(live_db: LiveDatabase, account: Account) -> list[tuple[str, dict[str, Any]]]:
    """Each run's state and outcome; what it records of the model (ADR-036: its identity, see models(), whether its
    cost ceiling is unknown, and the prices a remote run is settled at) is left out."""
    recorded = ("model", "ceiling_unknown", "prices")
    rows = _runs(live_db, account)
    return [(state, {k: v for k, v in result.items() if k not in recorded}) for state, result in rows]


def models(live_db: LiveDatabase, account: Account) -> list[Any]:
    return [result.get("model") for _, result in _runs(live_db, account)]


def _runs(live_db: LiveDatabase, account: Account) -> list[tuple[str, dict[str, Any]]]:
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT state, result FROM ai_runs WHERE workspace_id = %s ORDER BY created_at, id", (account.workspace_id,)
        )
        return [(state, result) for state, result in rows]


def bodies(*endpoints: Recorder) -> str:
    return "".join(body.decode() for endpoint in endpoints for _, body in endpoint.requests)


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    names = [name for name, _ in pairs]
    assert len(names) == len(set(names)), f"a field appears twice: {names}"  # json.loads would keep only the last
    return dict(pairs)


def received(endpoint: Recorder) -> list[Any]:
    """The bodies an endpoint received, parsed strictly: an object that names a field twice fails the test."""
    return [json.loads(body, object_pairs_hook=_no_duplicates) for _, body in endpoint.requests]


def sent(text: str, model: str = "m") -> dict[str, Any]:
    """The whole body the egress sends for `call(..., text=text)`: nothing else rides along."""
    return {"messages": [{"role": "user", "content": text}], "max_tokens": 16, "model": model}


def set_policy(live_db: LiveDatabase, resource: uuid.UUID, ai_policy: str) -> None:
    """The user's own setting on one resource (updateResource comes with a later task)."""
    with live_db.admin() as su:
        su.execute("UPDATE resources SET ai_policy = %s WHERE id = %s", (ai_policy, resource))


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
    routing(live_db, account, generation_public=to_remote, generation_private=to_host)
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


def test_the_workspace_mode_decides_which_inherited_content_may_go_remote(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """Point 7, third item (ADR-028 point 3). No member set a preference: an inherit article goes remote under
    public_only by its factory default (positive control) and gets nothing once only the mode is switched to
    explicit_per_resource; set to remote_allowed on the article itself, it goes again. An inherit document whose type
    every member set to remote_allowed goes under public_only and gets nothing once only the mode is switched to
    explicit_per_resource: a preference is not a per-resource grant."""
    account = make_account()
    member = add_member(live_db, account)
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    routing(live_db, account, generation_public=to_remote)
    article, document = add_resource(live_db, account, "article"), add_resource(live_db, account, "document")
    mark = {article: f"ARTICLE-{secrets.token_hex(4)}", document: f"DOCUMENT-{secrets.token_hex(4)}"}

    def carrying(resource: uuid.UUID) -> Call:
        return call(account, to_remote, resource, text=mark[resource])

    assert send(engine, config, carrying(article), timeout=5).status == 200
    assert len(remote.requests) == 1
    settings(live_db, account, remote="explicit_per_resource")
    assert refused(engine, config, carrying(article)) == "policy_forbids_remote"
    assert len(remote.requests) == 1
    set_policy(live_db, article, "remote_allowed")
    assert send(engine, config, carrying(article), timeout=5).status == 200
    assert len(remote.requests) == 2

    for user in (account.user_id, member):
        prefer(live_db, account.workspace_id, user, document="remote_allowed")
    settings(live_db, account)
    assert send(engine, config, carrying(document), timeout=5).status == 200
    assert len(remote.requests) == 3
    settings(live_db, account, remote="explicit_per_resource")
    assert refused(engine, config, carrying(document)) == "policy_forbids_remote"
    assert len(remote.requests) == 3
    expected = [sent(mark[article]), sent(mark[article]), sent(mark[document])]
    assert received(remote) == expected
    assert [(state, result.get("error")) for state, result in runs(live_db, account)] == [
        ("succeeded", None), ("failed", "policy_forbids_remote"), ("succeeded", None),
        ("succeeded", None), ("failed", "policy_forbids_remote"),
    ]  # fmt: skip


def test_an_inherited_policy_follows_the_strictest_member_whoever_sends(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """Point 7, fourth item (ADR-028 point 4), roles fixed, owners sending. Under public_only an owner sends an inherit
    article and the remote model gets it (positive control); once only an ordinary member tightens the article type to
    local_only, the owner's next send gets nothing. In a second workspace, the owner relaxes the document type to
    remote_allowed: the owner's inherit document stays local_only and gets nothing while the member has no preference
    row at all, and still nothing once the member's preferences say only that articles may go (the factory default
    counts for the type they leave out); an article there goes (positive control)."""
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))

    def owner_and_member() -> tuple[Account, uuid.UUID, uuid.UUID]:
        account = make_account()
        member = add_member(live_db, account)
        with live_db.admin() as su:
            roles = su.execute("SELECT user_id, role FROM memberships WHERE workspace_id = %s", (account.workspace_id,))
            assert dict(roles.fetchall()) == {account.user_id: "owner", member: "member"}
        settings(live_db, account)
        to_remote = entry(live_db, account, "remote", url(remote))
        routing(live_db, account, generation_public=to_remote)
        return account, member, to_remote

    def by_owner(account: Account, to_remote: uuid.UUID, resource: uuid.UUID) -> Call:
        return call(account, to_remote, resource, text=f"MARK-{resource}")

    first, member, to_remote = owner_and_member()
    article = add_resource(live_db, first, "article")
    assert send(engine, config, by_owner(first, to_remote, article), timeout=5).status == 200
    assert len(remote.requests) == 1
    prefer(live_db, first.workspace_id, member, article="local_only")
    assert refused(engine, config, by_owner(first, to_remote, article)) == "policy_forbids_remote"
    assert len(remote.requests) == 1

    second, other_member, to_remote = owner_and_member()
    document, other_article = add_resource(live_db, second, "document"), add_resource(live_db, second, "article")
    prefer(live_db, second.workspace_id, second.user_id, document="remote_allowed")
    with live_db.admin() as su:
        rows = su.execute("SELECT count(*) FROM user_settings WHERE user_id = %s", (other_member,)).fetchone()
        assert rows == (0,)
    assert refused(engine, config, by_owner(second, to_remote, document)) == "policy_forbids_remote"
    prefer(live_db, second.workspace_id, other_member, article="remote_allowed")
    assert refused(engine, config, by_owner(second, to_remote, document)) == "policy_forbids_remote"
    assert len(remote.requests) == 1
    assert send(engine, config, by_owner(second, to_remote, other_article), timeout=5).status == 200
    assert len(remote.requests) == 2
    expected = [sent(f"MARK-{article}"), sent(f"MARK-{other_article}")]
    assert received(remote) == expected and f"MARK-{document}" not in bodies(remote)
    assert [(state, result.get("error")) for state, result in runs(live_db, first)] == [
        ("succeeded", None), ("failed", "policy_forbids_remote"),
    ]  # fmt: skip
    assert [(state, result.get("error")) for state, result in runs(live_db, second)] == [
        ("failed", "policy_forbids_remote"), ("failed", "policy_forbids_remote"), ("succeeded", None),
    ]  # fmt: skip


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
    recorders: Callable[..., Recorder], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The workspace is off and the entry on. Right after the egress's decision has read the entry, one commit turns
    the workspace on and the entry off. That decision must be the old state's own (workspace off), never the old entry
    and the new workspace switch side by side, which would let the call through to the last hop: the last hop is
    never even reached. A host entry: recording a call to it takes no settings row (ADR-036 point 5), so the commit
    lands between any two reads a decision split in two would make. The positive control shows the same call does go
    once both are on."""
    account = make_account()
    settings(live_db, account, enabled=False)
    local = recorders()
    config = cfg(live_config, host(local))
    to_host = entry(live_db, account, "host", url(local))
    flipped: list[bool] = []
    reached: list[bool] = []
    post_json = outbound.post_json

    def counted(*args: Any, **kwargs: Any) -> Any:
        reached.append(True)
        return post_json(*args, **kwargs)

    monkeypatch.setattr(outbound, "post_json", counted)

    def flip_after_the_lock(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "FROM provider_configs e" in statement and not flipped:
            flipped.append(True)
            # one transaction, committed here (admin() autocommits each statement unless in a transaction): the
            # workspace and the entry are never both on
            with live_db.admin() as su, su.transaction():
                su.execute("UPDATE ai_settings SET enabled = true WHERE workspace_id = %s", (account.workspace_id,))
                su.execute("UPDATE provider_configs SET enabled = false WHERE id = %s", (to_host,))

    event.listen(engine, "after_cursor_execute", flip_after_the_lock)
    try:
        assert refused(engine, config, call(account, to_host)) == "workspace_ai_disabled"
    finally:
        event.remove(engine, "after_cursor_execute", flip_after_the_lock)
    assert flipped == [True] and reached == [] and local.requests == []
    with live_db.admin() as su:
        su.execute("UPDATE provider_configs SET enabled = true WHERE id = %s", (to_host,))
    assert send(engine, config, call(account, to_host), timeout=5).status == 200
    assert [state for state, _ in runs(live_db, account)] == ["failed", "succeeded"]


def test_the_call_is_decided_again_right_before_it_is_written(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """While the remote model's name is looked up, the caller appends to the messages it handed over: what is sent and
    hashed is what was handed over (positive control). While it is looked up again, the instance's remote switch is
    turned off, another time the entry is made another model, and another time the switch is deleted and created
    again (as true) once the last decision found no row to lock: the connection is made, yet nothing is written and
    the run fails."""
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
    body = {"messages": messages, "max_tokens": 16}
    handed = Call(account.workspace_id, account.user_id, to_remote, [], "summarize", "p1", body)
    during.append(lambda: messages.append({"role": "user", "content": "added later"}))
    assert send(engine, config, handed, timeout=5).status == 200
    expected = {"messages": [{"role": "user", "content": "checked"}], "max_tokens": 16, "model": "m"}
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

    def instance_gone() -> None:
        with live_db.admin() as su:
            su.execute("DELETE FROM instance_settings WHERE key = 'allow_remote_providers'")

    recreated: list[bool] = []

    def recreate_after_the_lock(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "allow_remote_providers' FOR SHARE" in statement:  # it found no row to lock
            with live_db.admin() as su:
                su.execute("INSERT INTO instance_settings(key, value) VALUES ('allow_remote_providers', 'true')")
            recreated.append(True)

    with live_db.admin() as su:
        su.execute("UPDATE instance_settings SET value = 'true' WHERE key = 'allow_remote_providers'")
    during[:] = [instance_gone]
    event.listen(engine, "after_cursor_execute", recreate_after_the_lock)
    try:
        assert refused(engine, config, call(account, to_remote)) == "instance_remote_disabled"
    finally:
        event.remove(engine, "after_cursor_execute", recreate_after_the_lock)
    with live_db.admin() as su:
        switch = su.execute("SELECT value FROM instance_settings WHERE key = 'allow_remote_providers'").fetchone()
    assert recreated == [True] and switch == (True,)
    assert len(remote.requests) == 1
    assert [(state, result.get("error")) for state, result in runs(live_db, account)] == [
        ("succeeded", None), ("failed", "entry_changed"), ("failed", "instance_remote_disabled"),
        ("failed", "instance_remote_disabled"),
    ]  # fmt: skip


def test_turning_a_switch_off_waits_for_a_request_being_written(
    engine: Engine, api: FastAPI, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """The egress has made its last decision and not yet written the request when setAISettings turns the workspace
    off. The save waits until the whole request is written (here after half a second), so it never returns while a
    request on the old decision is still to be written; the next call is refused (ADR-031 point 2)."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    page, csrf = signed_in(api, account)
    (stored,) = page.get(AI).json()["providers"]
    off = settings_body([as_written(stored)], enabled=False, remote_content_policy="public_only")
    decisions: list[bool] = []
    waited: list[bool] = []
    times: dict[str, float] = {}
    write = outbound._PinnedHTTP.request

    def slow_write(self: Any, *args: Any, **kwargs: Any) -> None:
        time.sleep(0.5)
        write(self, *args, **kwargs)
        times["written"] = time.monotonic()  # the whole request, its body included, is handed to the system

    def save() -> Any:
        response = put(page, csrf, off)
        times["saved"] = time.monotonic()
        return response

    monkeypatch.setattr(outbound._PinnedHTTP, "request", slow_write)

    with ThreadPoolExecutor(1) as pool:
        saving: list[Any] = []

        def turn_off_after_the_last_decision(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
            if "FROM resources r" in statement and "provider_configs" not in statement:  # the last decision's last read
                decisions.append(True)
                saving.append(pool.submit(save))
                waited.append(wait_for_lock_waiters(live_db, 1))

        event.listen(engine, "after_cursor_execute", turn_off_after_the_last_decision)
        try:
            assert send(engine, config, call(account, to_remote), timeout=5).status == 200
        finally:
            event.remove(engine, "after_cursor_execute", turn_off_after_the_last_decision)
        assert saving[0].result(timeout=10).status_code == 200
    assert decisions == waited == [True] and len(remote.requests) == 1 and times["saved"] > times["written"]
    assert refused(engine, config, call(account, to_remote)) == "workspace_ai_disabled"
    assert len(remote.requests) == 1


def waiting_on_a_lock(live_db: LiveDatabase, fragment: str) -> bool:
    """Polls until a session whose statement contains `fragment` waits on a lock (at most ten seconds)."""
    with live_db.admin() as watcher:
        for _ in range(200):
            row = watcher.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' AND position(%s in query) > 0",
                (fragment,),
            ).fetchone()
            if row is not None and row[0] > 0:
                return True
            time.sleep(0.05)
    return False


@pytest.mark.parametrize("tightened", ["resource", "preference"])
def test_tightening_what_a_request_carries_waits_until_it_is_written(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch, tightened: str,
) -> None:  # fmt: skip
    """ADR-031 point 2. The last decision has passed an inherit article for the remote model, and the request is not
    yet written, when the article is tightened to local_only: on the article itself, or by a member's first
    preference, written the way ADR-031 asks of preference writers (the workspace row first). The tightening commits
    only after the whole request is written (here after half a second), and the next call is refused."""
    account = make_account()
    member = add_member(live_db, account)
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    routing(live_db, account, generation_public=to_remote)
    article = add_resource(live_db, account, "article")
    times: dict[str, float] = {}
    write = outbound._PinnedHTTP.request

    def slow_write(self: Any, *args: Any, **kwargs: Any) -> None:
        time.sleep(0.5)
        write(self, *args, **kwargs)
        times["written"] = time.monotonic()

    def tighten() -> None:
        with psycopg.connect(live_db.admin_url) as writer:  # commits when the block ends
            if tightened == "resource":
                writer.execute("UPDATE resources SET ai_policy = 'local_only' WHERE id = %s", (article,))
            else:
                writer.execute("SELECT 1 FROM workspaces WHERE id = %s FOR NO KEY UPDATE", (account.workspace_id,))
                writer.execute(
                    "INSERT INTO user_settings(workspace_id, user_id, default_ai_policy) VALUES (%s, %s, %s)",
                    (account.workspace_id, member, json.dumps({"article": "local_only"})),
                )
        times["tightened"] = time.monotonic()

    monkeypatch.setattr(outbound._PinnedHTTP, "request", slow_write)
    with ThreadPoolExecutor(1) as pool:
        tightening: list[Any] = []
        waited: list[bool] = []

        def tighten_after_the_last_decision(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
            if "FROM resources r" in statement and "provider_configs" not in statement:  # the last decision's last read
                tightening.append(pool.submit(tighten))
                waited.append(waiting_on_a_lock(live_db, "UPDATE resources" if tightened == "resource" else "NO KEY"))

        event.listen(engine, "after_cursor_execute", tighten_after_the_last_decision)
        try:
            assert send(engine, config, call(account, to_remote, article), timeout=5).status == 200
        finally:
            event.remove(engine, "after_cursor_execute", tighten_after_the_last_decision)
        tightening[0].result(timeout=10)
    assert waited == [True] and times["tightened"] > times["written"]
    assert refused(engine, config, call(account, to_remote, article)) == "policy_forbids_remote"
    assert len(remote.requests) == 1


def test_a_preference_committed_while_the_last_decision_waits_for_the_workspace_row_is_seen(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, request: pytest.FixtureRequest,
) -> None:  # fmt: skip
    """ADR-031 point 2, the other order. A preference writer holds the workspace row (FOR NO KEY UPDATE) and has
    written, not yet committed, a member's first preference that makes an inherit article local_only. The call is
    recorded on the old preferences, then its last decision waits for the workspace row; once the writer commits, the
    decision sees the new preference and nothing is written: the egress runs in READ COMMITTED even on an engine whose
    default is REPEATABLE READ, where a snapshot taken before the wait would still show the old preferences."""
    base = create_db_engine(live_config.database_url, pool_size=2)
    request.addfinalizer(base.dispose)
    engine = base.execution_options(isolation_level="REPEATABLE READ")
    account = make_account()
    member = add_member(live_db, account)
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    routing(live_db, account, generation_public=to_remote)
    article = add_resource(live_db, account, "article")
    assert send(engine, config, call(account, to_remote, article), timeout=5).status == 200  # positive control
    with psycopg.connect(live_db.admin_url) as writer, ThreadPoolExecutor(1) as pool:
        writer.execute("SELECT 1 FROM workspaces WHERE id = %s FOR NO KEY UPDATE", (account.workspace_id,))
        writer.execute(
            "INSERT INTO user_settings(workspace_id, user_id, default_ai_policy) VALUES (%s, %s, %s)",
            (account.workspace_id, member, json.dumps({"article": "local_only"})),
        )
        sending = pool.submit(refused, engine, config, call(account, to_remote, article))
        assert waiting_on_a_lock(live_db, "FROM workspaces WHERE id")
        writer.commit()
        assert sending.result(timeout=10) == "policy_forbids_remote"
    assert len(remote.requests) == 1
    assert runs(live_db, account)[-1] == ("failed", {"error": "policy_forbids_remote"})


@pytest.mark.parametrize("change", ["cleared", "added"])
def test_resources_changed_while_the_call_is_handed_over_are_refused(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch, change: str,
) -> None:  # fmt: skip
    """ADR-031 point 4. While the egress copies the body, another thread of the caller changes the call: it clears the
    resources of a body that carries a local_only document, or adds that document's text and id to a call that had
    none. Either way the call handed over was never one consistent call: nothing is decided, the remote model gets
    nothing and no run is left (a call handed over unchanged afterwards goes)."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    document = add_resource(live_db, account, "document")
    messages = [{"role": "user", "content": "PRIVATE" if change == "cleared" else "public"}]
    resources = [document] if change == "cleared" else []
    handed = Call(account.workspace_id, account.user_id, to_remote, resources, "summarize", "p1",
                  {"messages": messages, "max_tokens": 16})  # fmt: skip
    copies: list[str] = []

    def dumps(value: Any, **kwargs: Any) -> str:
        if not copies and change == "added":  # right before the body is copied
            messages.append({"role": "user", "content": "PRIVATE"})
            resources.append(document)
        copies.append("dumps")
        return json.dumps(value, **kwargs)

    def loads(text: str) -> Any:
        if change == "cleared":  # right after the body is copied
            resources.clear()
        return json.loads(text)

    monkeypatch.setattr(egress_module, "json", SimpleNamespace(dumps=dumps, loads=loads))
    assert refused(engine, config, handed) == "call_changed"
    monkeypatch.undo()
    assert remote.requests == [] and runs(live_db, account) == []
    assert send(engine, config, call(account, to_remote), timeout=5).status == 200  # positive control


@pytest.mark.parametrize(
    "payload",
    [{"text": "\ud800"}, {"temperature": float("nan")}, {"stop": {"a", "b"}}],
    ids=["surrogate", "nan", "set"],
)
def test_a_body_that_cannot_be_sent_as_json_is_refused_before_anything_is_decided(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], payload: dict[str, Any],
) -> None:  # fmt: skip
    """ADR-031 point 4. A body the egress could not send as UTF-8 JSON (a lone surrogate, NaN, a value JSON does not
    have) is refused when it is handed over: no decision, no run, nothing sent (a plain body afterwards goes)."""
    account = make_account()
    settings(live_db, account)
    local = recorders()
    config = cfg(live_config, host(local))
    to_host = entry(live_db, account, "host", url(local))
    bad = Call(account.workspace_id, account.user_id, to_host, (), "summarize", "p1", payload)
    assert refused(engine, config, bad) == "bad_payload"
    assert local.requests == [] and runs(live_db, account) == []
    assert send(engine, config, call(account, to_host), timeout=5).status == 200  # positive control


@pytest.mark.parametrize(
    ("over", "outcome"),
    [(0, ("succeeded", {"status": 200})), (1, ("unknown", {"error": "reply_too_large"}))],
    ids=["at-the-cap", "one-byte-over"],
)
def test_a_2xx_reply_counts_only_within_the_size_cap(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    over: int, outcome: tuple[str, dict[str, Any]],
) -> None:  # fmt: skip
    """ADR-031 point 4. A complete 200 read in time succeeds when it is at most MAX_REPLY bytes; one byte more and the
    reply is not taken: the model ran, so the run is unknown."""
    account = make_account()
    settings(live_db, account)
    size = 8 * 1024 * 1024 + over  # ADR-031 point 4, not the implementation's own constant
    head, tail = (
        b'{"choices": [{"message": {"content": "',
        b'"}}]}',
    )  # a generation reply (ADR-036 point 9) of `size` bytes
    reply = (
        b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % size + head + b"x" * (size - len(head) - len(tail)) + tail
    )
    server = socket.create_server(("127.0.0.1", 0))
    address = f"http://127.0.0.1:{server.getsockname()[1]}/v1"
    with server, ThreadPoolExecutor(1) as pool:
        answering = pool.submit(answer_once, server, reply, reset=False)
        capped = HostModel(base_url=address, provider_type=ADAPTER, role="generation", model_name="z")
        to_host = entry(live_db, account, "host", address, model="z")
        if over:
            assert refused(engine, cfg(live_config, capped), call(account, to_host)) == "reply_too_large"
        else:
            assert len(send(engine, cfg(live_config, capped), call(account, to_host), timeout=5).body) == size
        answering.result(timeout=10)
    assert runs(live_db, account) == [outcome]


def test_a_call_interrupted_before_its_record_is_committed_leaves_nothing(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """ADR-031 point 4. The decision and its record commit together: a call stopped after its run row was inserted
    and before the commit (a process ending there, say) leaves no run and sends nothing."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    document = add_resource(live_db, account, "document")

    def stop_after_the_insert(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "INSERT INTO ai_runs" in statement:
            raise KeyboardInterrupt  # what a process stopped there would leave: an open, uncommitted transaction

    event.listen(engine, "after_cursor_execute", stop_after_the_insert)
    try:
        for made in (call(account, to_remote, document), call(account, to_remote)):  # a refusal and a pass
            with pytest.raises(KeyboardInterrupt):
                send(engine, config, made, timeout=5)
    finally:
        event.remove(engine, "after_cursor_execute", stop_after_the_insert)
    assert remote.requests == [] and runs(live_db, account) == []
    assert send(engine, config, call(account, to_remote), timeout=5).status == 200  # positive control


@pytest.mark.parametrize(("location", "reason"), [("remote", "policy_forbids_remote"), ("host", None)])
def test_a_change_committed_before_the_last_decision_is_decided_on(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
    location: str, reason: str | None,
) -> None:  # fmt: skip
    """ADR-031 point 2. While the model's name is looked up, the article the call carries is tightened from
    remote_allowed to local_only. The last decision decides on the new value: a remote model gets nothing, while a
    host model, which local_only content may reach and which routing gives both slots (T053), gets the request."""
    account = make_account()
    settings(live_db, account)
    endpoint = recorders()
    address = f"http://models.test:{endpoint.port}/v1"
    config = cfg(live_config, HostModel(base_url=address, provider_type=ADAPTER, role="generation", model_name="m"),
                 allowed=allow(endpoint))  # fmt: skip
    target = entry(live_db, account, location, address)
    routing(live_db, account, generation_public=target, generation_private=target if location == "host" else None)
    article = add_resource(live_db, account, "article", "remote_allowed")
    real = socket.getaddrinfo

    def lookup(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        if host != "models.test":
            return real(host, port, *args, **kwargs)
        with live_db.admin() as su:
            su.execute("UPDATE resources SET ai_policy = 'local_only' WHERE id = %s", (article,))
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    if reason:
        assert refused(engine, config, call(account, target, article)) == reason
        assert endpoint.requests == []
        assert send(engine, config, call(account, target), timeout=5).status == 200  # positive control
    else:
        assert send(engine, config, call(account, target, article), timeout=5).status == 200
        assert len(endpoint.requests) == 1


OK = b'{"choices": [{"message": {"content": "ok"}}]}'  # what a generation reply must give back (ADR-036 point 9)
NO_OUTPUT_204 = ("failed", {"error": "bad_reply", "status": 204})  # taken whole, with no output to give
CHUNKED = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n%x\r\n%s\r\n" % (len(OK), OK)


@pytest.mark.parametrize(
    ("reply", "outcome", "body"),
    [
        # the status line, then the connection ends: the headers never reached their blank line
        (b"HTTP/1.1 200 OK\r\n", ("unknown", {"error": "incomplete_reply"}), None),
        # neither a length nor chunked: it ends where the connection does
        (b"HTTP/1.1 200 OK\r\nX-A: b\r\n\r\n{}", ("unknown", {"error": "unframed_reply"}), None),
        (b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n", ("failed", {"error": "bad_reply", "status": 200}), None),
        # a length was announced, but the headers never reached their blank line
        (b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n", ("unknown", {"error": "incomplete_reply"}), None),
        # 204 has no body by definition, so its end is where its headers end, whatever it announces
        (b"HTTP/1.1 204 No Content\r\n\r\n", NO_OUTPUT_204, None),
        (b"HTTP/1.1 204 No Content\r\nTransfer-Encoding: chunked\r\n\r\n", NO_OUTPUT_204, None),
        (b"HTTP/1.1 204 No Content\r\nTransfer-Encoding: chunked \r\n\r\n", NO_OUTPUT_204, None),
        (b"HTTP/1.1 204 No Content\r\nX-A: b\r\n", ("unknown", {"error": "incomplete_reply"}), None),
        # chunked: whole, then cut after the last (zero) chunk, then cut inside a trailer field
        (CHUNKED + b"0\r\n\r\n", ("succeeded", {"status": 200}), OK),
        # optional whitespace around the field value: still chunked, and decoded
        (CHUNKED.replace(b"chunked", b"chunked \t") + b"0\r\n\r\n", ("succeeded", {"status": 200}), OK),
        (CHUNKED + b"0\r\n", ("unknown", {"error": "incomplete_reply"}), None),
        (CHUNKED + b"0\r\nX-T: a", ("unknown", {"error": "incomplete_reply"}), None),
        # chunked announced, then cut before the headers' blank line
        (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n", ("unknown", {"error": "incomplete_reply"}), None),
    ],
    ids=["status-line-only", "no-length", "empty-with-length", "length-then-cut", "204", "204-chunked",
         "204-chunked-with-whitespace", "204-cut", "chunked", "chunked-with-whitespace", "chunked-no-end",
         "chunked-trailer-cut", "chunked-headers-cut"],
)  # fmt: skip
def test_a_2xx_reply_counts_only_when_its_end_is_known(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    reply: bytes, outcome: tuple[str, dict[str, Any]], body: bytes | None,
) -> None:  # fmt: skip
    """ADR-031 point 4. A 200 whose length is neither given nor chunked ends where the connection does, so a cut-off
    reply cannot be told from a whole one: unknown. An empty 200 that says its length is 0 is taken whole, and so is a
    204, which has no body; having no output, each then fails as bad_reply (ADR-036 point 9), while either one cut off
    before the blank line that ends its headers is unknown. A chunked 200 counts only with the blank line that ends it
    after the last chunk (and any trailer)."""
    account = make_account()
    settings(live_db, account)
    server = socket.create_server(("127.0.0.1", 0))
    address = f"http://127.0.0.1:{server.getsockname()[1]}/v1"
    with server, ThreadPoolExecutor(1) as pool:
        answering = pool.submit(answer_once, server, reply, reset=False)
        framed = HostModel(base_url=address, provider_type=ADAPTER, role="generation", model_name="f")
        to_host = entry(live_db, account, "host", address, model="f")
        if outcome[0] == "succeeded":
            assert send(engine, cfg(live_config, framed), call(account, to_host), timeout=5).body == body
        else:
            assert refused(engine, cfg(live_config, framed), call(account, to_host)) == outcome[1]["error"]
        answering.result(timeout=10)
    assert runs(live_db, account) == [outcome]


def test_time_lost_before_the_last_hop_does_not_extend_the_deadline(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """ADR-031 point 3. The call is recorded, then its thread stalls past the call's deadline before the last hop
    starts: the last hop keeps the call's own deadline rather than starting a fresh one, so nothing is written."""
    account = make_account()
    settings(live_db, account)
    local = recorders()
    config = cfg(live_config, host(local))
    to_host = entry(live_db, account, "host", url(local))
    real = outbound.post_json

    def stalled(*args: Any, **kwargs: Any) -> outbound.Reply:
        time.sleep(1.2)  # past the 1 s deadline below
        return real(*args, **kwargs)

    monkeypatch.setattr(outbound, "post_json", stalled)
    assert refused_within(engine, config, call(account, to_host), timeout=1) == "timed_out"
    monkeypatch.undo()
    assert local.requests == []
    assert runs(live_db, account) == [("failed", {"error": "timed_out"})]
    assert send(engine, config, call(account, to_host), timeout=5).status == 200  # positive control


def refused_within(engine: Engine, config: AppConfig, made: Call, *, timeout: float) -> str:
    with pytest.raises(Blocked) as caught:
        send(engine, config, made, timeout=timeout)
    return caught.value.reason


def test_a_decided_refusal_is_recorded_even_when_its_resource_is_deleted_meanwhile(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """ADR-031 point 4. A local_only document goes to a remote model and is deleted after the decision read it, before
    the run is recorded: the refusal is still recorded with its own reason, without the resource, and the remote
    model gets nothing (a synthetic call afterwards reaches it)."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    document = add_resource(live_db, account, "document")
    deleted: list[bool] = []

    def delete_before_the_record(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "INSERT INTO ai_runs" in statement and not deleted:
            with live_db.admin() as su:
                su.execute("DELETE FROM resources WHERE id = %s", (document,))
            deleted.append(True)

    event.listen(engine, "before_cursor_execute", delete_before_the_record)
    try:
        assert refused(engine, config, call(account, to_remote, document)) == "policy_forbids_remote"
    finally:
        event.remove(engine, "before_cursor_execute", delete_before_the_record)
    assert deleted == [True] and remote.requests == []
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT state, result - 'model' - 'ceiling_unknown' - 'prices', resource_id FROM ai_runs"
            " WHERE workspace_id = %s",
            (account.workspace_id,),
        )
        assert rows.fetchall() == [("failed", {"error": "policy_forbids_remote"}, None)]
    assert send(engine, config, call(account, to_remote), timeout=5).status == 200  # positive control


def test_a_connection_the_pool_cannot_give_at_the_last_decision_is_a_refusal(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """ADR-031 points 3 and 4. The run is recorded; then, while the model's name is looked up, the pool's only
    connection is taken and held past the pool's timeout. The last decision gets no connection, so nothing is written
    and the run fails (timed_out) once the connection is back to record it, rather than counting as unknown."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", f"http://models.test:{remote.port}/v1")
    tight = create_engine(sqlalchemy_url(live_config.database_url), pool_size=1, max_overflow=0, pool_timeout=1)
    taken = threading.Event()

    def hold() -> None:
        with tight.connect():
            taken.set()
            time.sleep(1.5)  # past the last decision's wait (1 s), within the write-back's (1 s more)

    holder = threading.Thread(target=hold)
    real = socket.getaddrinfo

    def lookup(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        if host != "models.test":
            return real(host, port, *args, **kwargs)
        holder.start()
        assert taken.wait(5)
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    try:
        assert refused(tight, config, call(account, to_remote)) == "timed_out"
        holder.join(5)
        monkeypatch.undo()
        direct = entry(live_db, account, "remote", url(remote))
        assert send(tight, config, call(account, direct), timeout=5).status == 200  # positive control
    finally:
        tight.dispose()
    assert len(remote.requests) == 1
    assert runs(live_db, account)[0] == ("failed", {"error": "timed_out"})


def test_the_last_decision_keeps_to_the_call_deadline(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """While another transaction holds the workspace's settings row, the last decision cannot lock it: it gives up at
    the call's deadline with nothing written, not whenever the database lets go. Settling the run then waits for the
    same row with no time limit (ADR-036 point 5; writing the result back is not part of the deadline, ADR-031 point
    3), so the call ends, refused and recorded as failed, once the row is let go. Recording the call takes the row
    too, so it is taken once the call is recorded, right before the last hop."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    outcome: list[str] = []

    def calling() -> None:
        with pytest.raises(Blocked) as caught:
            send(engine, config, call(account, to_remote, text="held"), timeout=1)
        outcome.append(caught.value.reason)

    held: list[tuple[psycopg.Connection[Any], threading.Timer]] = []
    post_json = outbound.post_json

    def held_first(*args: Any, **kwargs: Any) -> Any:
        holder = psycopg.connect(live_db.admin_url)
        holder.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR UPDATE", (account.workspace_id,))
        let_go = threading.Timer(6.0, holder.close)  # past the limit below, so a missing bound fails, not hangs
        let_go.start()
        held.append((holder, let_go))
        return post_json(*args, **kwargs)

    monkeypatch.setattr(outbound, "post_json", held_first)
    sender = threading.Thread(target=calling)
    started = time.monotonic()
    sender.start()
    try:
        assert waiting_on_a_lock(live_db, "FOR NO KEY UPDATE")  # the settlement: the last decision has given up
        assert time.monotonic() - started < 3
        assert remote.requests == []
        assert runs(live_db, account)[-1] == ("running", {})
    finally:
        for holder, let_go in held:
            let_go.cancel()
            holder.close()
    sender.join(10)
    monkeypatch.undo()
    assert outcome == ["timed_out"]
    assert remote.requests == []
    assert runs(live_db, account)[-1] == ("failed", {"error": "timed_out"})
    assert send(engine, config, call(account, to_remote), timeout=5).status == 200  # positive control


def test_a_failure_before_anything_is_written_is_a_failed_call(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
) -> None:  # fmt: skip
    """A host model whose port refuses the connection: nothing reached it, so the run fails rather than staying
    unknown, which is kept for a request that may have reached the model."""
    account = make_account()
    settings(live_db, account)
    with socket.socket() as probe:  # a port nothing listens on
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    address = f"http://127.0.0.1:{port}/v1"
    down = HostModel(base_url=address, provider_type=ADAPTER, role="generation", model_name="d")
    to_host = entry(live_db, account, "host", address, model="d")
    assert refused(engine, cfg(live_config, down), call(account, to_host)) == "connection_failed"
    assert runs(live_db, account)[-1] == ("failed", {"error": "connection_failed"})


def answer_once(server: socket.socket, reply: bytes, *, reset: bool) -> None:
    """Reads one request (its headers and the body they announce), sends `reply`, then resets or closes; every wait is
    bounded and an early end of the request fails, so a regression cannot hang the test."""
    server.settimeout(5)
    peer, _ = server.accept()
    with peer:
        peer.settimeout(5)
        received = b""
        while b"\r\n\r\n" not in received:
            piece = peer.recv(65536)
            assert piece, "the request ended before its headers did"
            received += piece
        head, _, body = received.partition(b"\r\n\r\n")
        lines = head.lower().split(b"\r\n")
        length = int(next(line.split(b":")[1] for line in lines if line.startswith(b"content-length")))
        while len(body) < length:
            piece = peer.recv(65536)
            assert piece, "the request ended before its body did"
            body += piece
        peer.sendall(reply)
        time.sleep(0.3)  # what was sent is read before the connection ends
        if reset:
            peer.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))


@pytest.mark.parametrize(
    ("reply", "reset", "outcome"),
    [
        # a 302 cut off in its headers: the status already read stands, so the call is a failed redirect
        (b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:9/x\r\n", True,
         ("failed", {"error": "http_status", "status": 302})),
        # only a 100 Continue before the connection ends: no final status, and the model may have run
        (b"HTTP/1.1 100 Continue\r\n\r\n", False, ("unknown", {"error": "connection_failed"})),
        # the same for 103 Early Hints, which http.client by itself would take as the final status
        (b"HTTP/1.1 103 Early Hints\r\nLink: </a>; rel=preload\r\n\r\n", False,
         ("unknown", {"error": "connection_failed"})),
    ],
)  # fmt: skip
def test_a_reply_cut_off_before_its_final_status_is_complete(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    reply: bytes, reset: bool, outcome: tuple[str, dict[str, Any]],
) -> None:  # fmt: skip
    """A final status line already read is kept when the connection then breaks; an interim 1xx is not a final status
    (ADR-031 point 4)."""
    account = make_account()
    settings(live_db, account)
    server = socket.create_server(("127.0.0.1", 0))
    address = f"http://127.0.0.1:{server.getsockname()[1]}/v1"
    with server, ThreadPoolExecutor(1) as pool:
        answering = pool.submit(answer_once, server, reply, reset=reset)
        cut = HostModel(base_url=address, provider_type=ADAPTER, role="generation", model_name="c")
        to_host = entry(live_db, account, "host", address, model="c")
        with pytest.raises(Blocked):
            send(engine, cfg(live_config, cut), call(account, to_host), timeout=5)
        answering.result(timeout=10)
    assert runs(live_db, account)[-1] == outcome


def test_the_final_status_is_the_one_after_interim_responses(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account]
) -> None:
    """A 200 that follows 103 Early Hints and 100 Continue is the reply, and the run succeeded (ADR-031 point 4)."""
    account = make_account()
    settings(live_db, account)
    server = socket.create_server(("127.0.0.1", 0))
    address = f"http://127.0.0.1:{server.getsockname()[1]}/v1"
    reply = (
        b"HTTP/1.1 103 Early Hints\r\nLink: </a>; rel=preload\r\n\r\n"
        b"HTTP/1.1 100 Continue\r\n\r\n"
        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n%s" % (len(OK), OK)
    )
    with server, ThreadPoolExecutor(1) as pool:
        answering = pool.submit(answer_once, server, reply, reset=False)
        hinted = HostModel(base_url=address, provider_type=ADAPTER, role="generation", model_name="h")
        to_host = entry(live_db, account, "host", address, model="h")
        answer = send(engine, cfg(live_config, hinted), call(account, to_host), timeout=5)
        answering.result(timeout=10)
    assert (answer.status, answer.body) == (200, OK)
    assert runs(live_db, account)[-1] == ("succeeded", {"status": 200})


def test_every_wait_of_a_call_shares_its_deadline(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """With the entry held, the first decision ends at the call's deadline (and no run is recorded, as the entry could
    not be read). With the settings row held until 1.5 s into a 2 s call and the entry held after, the last decision
    waits for both on one budget: the call still ends at about 2 s, not 2 s per wait. With the entry held for the
    first second of a 2 s call to a model that never finishes its reply, the call also ends at about 2 s."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    with psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM provider_configs WHERE id = %s FOR UPDATE", (to_remote,))
        let_go = threading.Timer(3.0, holder.rollback)  # past the limit below, so a missing bound fails, not hangs
        let_go.start()
        started = time.monotonic()
        try:
            with pytest.raises(Blocked, match="timed_out"):
                send(engine, config, call(account, to_remote), timeout=1)
            took = time.monotonic() - started
        finally:
            let_go.cancel()
    assert took < 2.5 and runs(live_db, account) == []
    with psycopg.connect(live_db.admin_url) as first, psycopg.connect(live_db.admin_url) as second:
        first.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR UPDATE", (account.workspace_id,))
        second.execute("SELECT 1 FROM provider_configs WHERE id = %s FOR NO KEY UPDATE", (to_remote,))
        release = threading.Timer(1.5, first.commit)
        release.start()
        started = time.monotonic()
        try:
            with pytest.raises(Blocked, match="timed_out"):
                send(engine, config, call(account, to_remote), timeout=2)
            took = time.monotonic() - started
        finally:
            release.cancel()
    assert took < 2.8 and remote.requests == []
    assert runs(live_db, account)[-1] == ("failed", {"error": "timed_out"})
    slow = recorders(trickle=True)  # a reply that never finishes in time
    to_slow = entry(live_db, account, "remote", url(slow), model="s")
    with psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM provider_configs WHERE id = %s FOR UPDATE", (to_slow,))
        release = threading.Timer(1.0, holder.commit)
        release.start()
        started = time.monotonic()
        try:
            with pytest.raises(Blocked, match="timed_out"):
                send(engine, cfg(live_config, allowed=allow(slow)), call(account, to_slow), timeout=2)
            took = time.monotonic() - started
        finally:
            release.cancel()
    assert took < 2.8  # the second waited for is the network's: what the first decision left, not 2 s more


def test_local_embedding_does_not_wait_for_the_instance_remote_switch(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """The last decision locks only what it rests on: while another transaction holds the instance's remote switch,
    an embedding call to this host still goes through."""
    account = make_account()
    settings(live_db, account)
    local = recorders()
    embedding = entry(live_db, account, "host", url(local), role="embedding", model="e")
    with psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM instance_settings WHERE key = 'allow_remote_providers' FOR UPDATE")
        reply = send(engine, cfg(live_config, host(local, "e", "embedding")), call(account, embedding), timeout=2)
    assert reply.status == 200 and len(local.requests) == 1


def test_a_decided_refusal_is_recorded_even_when_its_resource_is_held(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """A local_only document goes to a remote model while another transaction holds the document's row: the refusal
    is decided, and recorded with its own reason (without the resource, whose key share does not come in time) within
    the call's deadline; the remote model gets nothing."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    to_remote = entry(live_db, account, "remote", url(remote))
    document = add_resource(live_db, account, "document")
    with psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (document,))
        let_go = threading.Timer(3.0, holder.rollback)  # past the limit below, so a missing bound fails, not hangs
        let_go.start()
        started = time.monotonic()
        try:
            with pytest.raises(Blocked, match="policy_forbids_remote"):
                send(engine, cfg(live_config, allowed=allow(remote)), call(account, to_remote, document), timeout=1)
            took = time.monotonic() - started
        finally:
            let_go.cancel()
    assert took < 2.5 and remote.requests == []
    with live_db.admin() as su:
        rows = su.execute(
            "SELECT state, result - 'model' - 'ceiling_unknown' - 'prices', resource_id FROM ai_runs"
            " WHERE workspace_id = %s",
            (account.workspace_id,),
        )
        assert rows.fetchall() == [("failed", {"error": "policy_forbids_remote"}, None)]


def test_a_connection_the_pool_cannot_give_in_time_ends_the_call(
    live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """With every pooled connection taken, the call ends once the pool gives up (its pool_timeout): timed out, nothing
    written, no run."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    to_remote = entry(live_db, account, "remote", url(remote))
    tight = create_engine(sqlalchemy_url(live_config.database_url), pool_size=1, max_overflow=0, pool_timeout=0.5)
    try:
        with tight.connect(), pytest.raises(Blocked, match="timed_out"):  # holding the pool's only connection
            send(tight, cfg(live_config, allowed=allow(remote)), call(account, to_remote), timeout=5)
    finally:
        tight.dispose()
    assert remote.requests == [] and runs(live_db, account) == []


def test_a_held_workspace_row_ends_the_call_in_time(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """The entry is locked together with its workspace, the other row a run must reference: while another transaction
    holds the workspace row, the call ends at its deadline with no run, instead of the run's record waiting on it."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    to_remote = entry(live_db, account, "remote", url(remote))
    with psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM workspaces WHERE id = %s FOR UPDATE", (account.workspace_id,))
        let_go = threading.Timer(3.0, holder.rollback)  # past the limit below, so a missing bound fails, not hangs
        let_go.start()
        started = time.monotonic()
        try:
            with pytest.raises(Blocked, match="timed_out"):
                send(engine, cfg(live_config, allowed=allow(remote)), call(account, to_remote), timeout=1)
            took = time.monotonic() - started
        finally:
            let_go.cancel()
    assert took < 2.5 and remote.requests == [] and runs(live_db, account) == []


def test_a_run_known_to_cost_nothing_is_settled_at_zero_and_a_remote_reply_s_cost_stays_unknown(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """ADR-036 point 4: a host entry's run and a refusal (nothing written) cost 0, so a day of local calls shows no
    unknown cost; a remote reply's cost is unknown (null) until T029 reads it from the reply."""
    account = make_account()
    settings(live_db, account)
    local, remote = recorders(), recorders()
    config = cfg(live_config, host(local), allowed=allow(remote))
    to_host = entry(live_db, account, "host", url(local))
    to_remote = entry(live_db, account, "remote", url(remote))
    assert send(engine, config, call(account, to_host), timeout=5).status == 200
    assert send(engine, config, call(account, to_remote), timeout=5).status == 200
    switch_off(live_db, to_remote)
    assert refused(engine, config, call(account, to_remote)) == "entry_disabled"
    with live_db.admin() as su:
        costs = su.execute(
            "SELECT provider_config_id, state, actual_cost FROM ai_runs WHERE workspace_id = %s"
            " ORDER BY created_at, id",
            (account.workspace_id,),
        ).fetchall()
    assert [(uuid.UUID(str(e)), state, cost) for e, state, cost in costs] == [
        (to_host, "succeeded", 0), (to_remote, "succeeded", None), (to_remote, "failed", 0),
    ]  # fmt: skip
    # ADR-036 point 7: each run names the model it used, as recorded, and ending it kept that
    remote_model = {
        "location": "remote", "role": "generation", "provider_type": ADAPTER, "base_url": url(remote),
        "model_name": "m", "connector_id": None,
    }  # fmt: skip
    assert models(live_db, account) == [
        remote_model | {"location": "host", "base_url": url(local)}, remote_model, remote_model,
    ]  # fmt: skip
    assert [result.get("error") for _, result in runs(live_db, account)] == [None, None, "entry_disabled"]
    # ADR-036 point 3: a remote run that goes with no ceiling (its entry has no prices) is marked; the refusal is
    # not, as it wrote nothing and costs 0
    assert [result.get("ceiling_unknown") for _, result in _runs(live_db, account)] == [None, True, None]


def test_an_address_the_settings_would_not_take_gets_nothing(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """An enabled entry written around the settings API with a space in its path: getAISettings cannot show its
    address, so neither a run nor a version can name it, and it is not sent to (ADR-036, R4-03)."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    spaced = entry(live_db, account, "remote", f"http://127.0.0.1:{remote.port}/v 1")
    assert refused(engine, config, call(account, spaced)) == "bad_url"
    base = f"http://127.0.0.1:{remote.port}/"
    too_long = entry(live_db, account, "remote", base + "v" * (2001 - len(base)))  # the contract holds 2,000 (R5-05)
    assert refused(engine, config, call(account, too_long)) == "bad_url"
    assert remote.requests == []
    longest = entry(live_db, account, "remote", base + "v" * (2000 - len(base)))
    assert send(engine, config, call(account, longest), timeout=5).status == 200 and len(remote.requests) == 1
