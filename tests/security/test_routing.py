"""Routing (T053; docs/12 section 4; ADR-031 point 1): a call carrying content goes to the entry in its content's
routing slot, and the egress checks that slot again, on what it locks, right before anything is written.

Every refusal is shown against an endpoint that also receives a positive control, so "zero requests" cannot come from
an endpoint nobody could reach.
"""

import json
import socket
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Any

import psycopg
import pytest
import test_egress
from conftest import Account, LiveDatabase
from sqlalchemy import Engine, event
from test_ai_policy import add_resource, prefer
from test_ai_settings_api import AI as AI_SETTINGS
from test_ai_settings_api import NO_ROUTING, add_connector, as_written, put, signed_in
from test_ai_settings_api import settings as settings_body
from test_egress import (
    ADAPTER,
    call,
    cfg,
    entry,
    host,
    refused,
    routing,
    runs,
    set_policy,
    settings,
    switch_off,
    url,
    waiting_on_a_lock,
)
from test_outbound import Recorder, allow

from app.ai import outbound
from app.ai.egress import send
from app.ai.policy import ResourceNotFound
from app.ai.routing import Route, route
from app.config import AppConfig, HostModel
from app.db import set_context
from app.main import create_app

engine, recorders, remote_allowed = test_egress.engine, test_egress.recorders, test_egress.remote_allowed  # fixtures


def routed(engine: Engine, account: Account, role: Any, *resources: uuid.UUID) -> Route:
    with engine.begin() as conn:
        set_context(conn, workspace_id=account.workspace_id, user_id=account.user_id)
        return route(conn, account.workspace_id, role, resources)


def none(reason: str) -> Route:
    return Route(None, None, reason)


def name_lookups(monkeypatch: pytest.MonkeyPatch) -> list[Callable[[], None]]:
    """Resolves models.test to this host; the steps in the returned list run on every lookup of it, which the egress
    makes between its two decisions."""
    during: list[Callable[[], None]] = []
    real = socket.getaddrinfo

    def lookup(name: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        if name != "models.test":
            return real(name, port, *args, **kwargs)
        for step in during:
            step()
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port))]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    return during


def test_each_call_is_routed_to_the_slot_of_its_content_with_the_switches_first(
    engine: Engine, live_db: LiveDatabase, make_account: Callable[..., Account], remote_allowed: None,
) -> None:  # fmt: skip
    """docs/12 section 4: remote_allowed content goes to generation_public, local_only content (alone or with public
    content) to generation_private, disabled content and secrets to no generation model; embedding and rerank go to
    their slots, the host's, and a secret is never embedded. A switch turned off, or explicit_per_resource with a value
    that is only a default, makes public content local_only. An empty slot leaves the content ungenerated; a workspace
    with generation off, or the slot's entry switched off, routes no generation, while embedding goes on. A private slot
    holding a connector entry routes to it, as the connector fetches its requests (docs/34)."""
    account = make_account()
    settings(live_db, account)
    to_remote = entry(live_db, account, "remote", "https://models.example/v1")
    to_host = entry(live_db, account, "host", "http://127.0.0.1:9/v1", model="g")
    embed = entry(live_db, account, "host", "http://127.0.0.1:9/v1", role="embedding", model="e")
    rerank = entry(live_db, account, "host", "http://127.0.0.1:9/v1", role="rerank", model="r")
    routing(live_db, account, generation_public=to_remote, generation_private=to_host, embedding=embed, rerank=rerank)
    article, note = add_resource(live_db, account, "article"), add_resource(live_db, account, "note")
    own = add_resource(live_db, account, "article", "remote_allowed")
    off, secret = add_resource(live_db, account, "article", "disabled"), add_resource(live_db, account, "secret")
    public, private = Route(to_remote, "remote", None), Route(to_host, "host", None)

    assert routed(engine, account, "generation", article) == public
    assert routed(engine, account, "generation", note) == private
    assert routed(engine, account, "generation", article, note) == private
    assert routed(engine, account, "generation", article, off) == none("policy_disabled")
    assert routed(engine, account, "generation", secret) == none("policy_disabled")
    assert routed(engine, account, "embedding", article, note, off) == Route(embed, "host", None)
    assert routed(engine, account, "embedding", secret) == none("secret")
    assert routed(engine, account, "rerank", article) == Route(rerank, "host", None)

    settings(live_db, account, remote="explicit_per_resource")
    assert routed(engine, account, "generation", article) == private  # its remote_allowed is a factory default
    assert routed(engine, account, "generation", own) == public
    settings(live_db, account, remote="disabled")
    assert routed(engine, account, "generation", own) == private
    settings(live_db, account)
    with live_db.admin() as su:
        su.execute("UPDATE instance_settings SET value = 'false' WHERE key = 'allow_remote_providers'")
    assert routed(engine, account, "generation", own) == private
    with live_db.admin() as su:
        su.execute("UPDATE instance_settings SET value = 'true' WHERE key = 'allow_remote_providers'")
    assert routed(engine, account, "generation", own) == public

    lan = entry(live_db, account, "connector", "", connector=add_connector(live_db, account))
    routing(live_db, account, generation_private=lan)
    assert routed(engine, account, "generation", note) == Route(lan, "connector", None)
    routing(live_db, account, generation_private=None)
    assert routed(engine, account, "generation", note) == none("no_model")
    assert routed(engine, account, "generation", article) == public
    switch_off(live_db, to_remote)
    assert routed(engine, account, "generation", article) == none("entry_disabled")
    settings(live_db, account, enabled=False)
    assert routed(engine, account, "generation", article) == none("workspace_ai_disabled")
    assert routed(engine, account, "embedding", article) == Route(embed, "host", None)
    with pytest.raises(ResourceNotFound):
        routed(engine, account, "embedding", article, uuid.uuid4())


def test_a_call_carrying_content_reaches_only_the_entry_its_content_is_routed_to(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """ADR-031 point 1, the part left to T053: before the slots point to them, neither the remote nor the host model
    gets a call carrying content (`not_routed`), while one with no content (a probe's synthetic text) goes. Routed, a
    public article reaches the remote model and a local_only note the host model (positive controls). The host model,
    which could take the article, is not its slot and gets nothing, until the public slot points to it: the last
    decision reads the instance switch for it too, as the slot depends on it. Once the workspace's switch is off, the
    article belongs to the private slot and goes to the host model only."""
    account = make_account()
    settings(live_db, account)
    remote, local = recorders(), recorders()
    config = cfg(live_config, host(local), allowed=allow(remote))
    to_remote, to_host = entry(live_db, account, "remote", url(remote)), entry(live_db, account, "host", url(local))
    article, note = add_resource(live_db, account, "article"), add_resource(live_db, account, "note")

    assert refused(engine, config, call(account, to_remote, article)) == "not_routed"
    assert refused(engine, config, call(account, to_host, note)) == "not_routed"
    assert send(engine, config, call(account, to_remote), timeout=5).status == 200
    assert send(engine, config, call(account, to_host), timeout=5).status == 200
    routing(live_db, account, generation_public=to_remote, generation_private=to_host)
    assert send(engine, config, call(account, to_remote, article, text="ARTICLE"), timeout=5).status == 200
    assert send(engine, config, call(account, to_host, note, text="NOTE"), timeout=5).status == 200
    assert refused(engine, config, call(account, to_host, article)) == "not_routed"
    assert refused(engine, config, call(account, to_remote, note)) == "policy_forbids_remote"
    routing(live_db, account, generation_public=to_host, generation_private=None)
    assert send(engine, config, call(account, to_host, article, text="PUBLIC HERE"), timeout=5).status == 200
    routing(live_db, account, generation_public=to_remote, generation_private=to_host)
    settings(live_db, account, remote="disabled")
    assert refused(engine, config, call(account, to_remote, article)) == "workspace_remote_disabled"
    assert send(engine, config, call(account, to_host, article, text="KEPT HERE"), timeout=5).status == 200

    assert [body for _, body in remote.requests][1:] == [b'{"messages":[{"role":"user","content":"ARTICLE"}],'
                                                         b'"max_tokens":16,"model":"m"}']  # fmt: skip
    assert [b"NOTE" in body for _, body in local.requests] == [False, True, False, False]
    assert b"PUBLIC HERE" in local.requests[2][1] and b"KEPT HERE" in local.requests[3][1]
    assert [(state, result.get("error")) for state, result in runs(live_db, account)] == [
        ("failed", "not_routed"), ("failed", "not_routed"), ("succeeded", None), ("succeeded", None),
        ("succeeded", None), ("succeeded", None), ("failed", "not_routed"), ("failed", "policy_forbids_remote"),
        ("succeeded", None), ("failed", "workspace_remote_disabled"), ("succeeded", None),
    ]  # fmt: skip


@pytest.mark.parametrize("change", ["cleared", "pointed_elsewhere"])
def test_a_slot_changed_while_the_model_s_name_is_looked_up_sends_nothing_to_the_old_entry(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], monkeypatch: pytest.MonkeyPatch, change: str,
) -> None:  # fmt: skip
    """ADR-031 point 1's acceptance for T053: while host model A's name is looked up for a local_only note, the user
    saves the settings (setAISettings) with generation_private cleared, or pointed to host model B, which may take the
    note as well (both switched on, both for generation); the save commits. The last decision decides on the slot it
    locks: A, which got the same call before (positive control), gets nothing, and neither does B. Pointed to B, the
    note routed again reaches B (positive control)."""
    account = make_account()
    settings(live_db, account, remote="disabled")
    endpoint, other = recorders(), recorders()
    model = HostModel(base_url=f"http://models.test:{endpoint.port}/v1", provider_type=ADAPTER, role="generation",
                      model_name="m")  # fmt: skip
    config = cfg(live_config, model, host(other), allowed=allow(endpoint))
    to_host, to_other = entry(live_db, account, "host", model.base_url), entry(live_db, account, "host", url(other))
    routing(live_db, account, generation_private=to_host)
    note = add_resource(live_db, account, "note")
    app = create_app(config)
    page, csrf = signed_in(app, account)
    stored = page.get(AI_SETTINGS).json()["providers"]
    slots = NO_ROUTING | ({"generation_private": str(to_other)} if change == "pointed_elsewhere" else {})
    changed = settings_body([as_written(p) for p in stored], routing=slots, enabled=True)
    during = name_lookups(monkeypatch)
    saved: list[int] = []
    try:
        assert send(engine, config, call(account, to_host, note), timeout=5).status == 200
        during.append(lambda: saved.append(put(page, csrf, changed).status_code))
        assert refused(engine, config, call(account, to_host, note)) == "not_routed"
    finally:
        app.state.engine.dispose()
    assert saved == [200] and len(endpoint.requests) == 1 and other.requests == []
    with live_db.admin() as su:
        slot = su.execute(
            "SELECT routing_generation_private FROM ai_settings WHERE workspace_id = %s", (account.workspace_id,)
        ).fetchone()
    expected = [("succeeded", None), ("failed", "not_routed")]
    if change == "pointed_elsewhere":
        assert slot == (to_other,) and routed(engine, account, "generation", note) == Route(to_other, "host", None)
        during.clear()
        assert send(engine, config, call(account, to_other, note), timeout=5).status == 200
        assert len(other.requests) == 1 and len(endpoint.requests) == 1
        expected.append(("succeeded", None))
    else:
        assert slot == (None,)
    assert [(state, result.get("error")) for state, result in runs(live_db, account)] == expected


def test_content_tightened_while_the_model_s_name_is_looked_up_takes_its_new_slot(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R5-01: only generation_public names the host model; generation_private is empty. A public article reaches the
    host model (positive control). While its name is looked up for the article again, the article is made local_only:
    the last decision takes the article's slot again, generation_private, which names no entry, so the call is refused
    (`not_routed`) and the host model gets nothing more. (Both slots naming one host model, the same change still goes
    there: test_egress's test_a_change_committed_before_the_last_decision_is_decided_on.)"""
    account = make_account()
    settings(live_db, account)
    endpoint = recorders()
    model = HostModel(base_url=f"http://models.test:{endpoint.port}/v1", provider_type=ADAPTER, role="generation",
                      model_name="m")  # fmt: skip
    config = cfg(live_config, model, allowed=allow(endpoint))
    to_host = entry(live_db, account, "host", model.base_url)
    routing(live_db, account, generation_public=to_host, generation_private=None)
    article = add_resource(live_db, account, "article")
    during = name_lookups(monkeypatch)
    assert send(engine, config, call(account, to_host, article), timeout=5).status == 200
    during.append(lambda: set_policy(live_db, article, "local_only"))
    assert refused(engine, config, call(account, to_host, article)) == "not_routed"
    assert len(endpoint.requests) == 1
    assert [(state, result.get("error")) for state, result in runs(live_db, account)] == [
        ("succeeded", None), ("failed", "not_routed"),
    ]  # fmt: skip


@pytest.mark.parametrize("when", ["before_the_call", "while_its_model_s_name_is_looked_up"])
def test_an_entry_given_another_role_after_it_was_routed_gets_nothing(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], monkeypatch: pytest.MonkeyPatch, when: str,
) -> None:  # fmt: skip
    """R1-01, R2-01: a note is routed to the host model in generation_private (positive control: a first call reaches
    it). Then the user saves the settings with the slot cleared and the same entry made the instance's embedding model
    at that address (setAISettings; the entry has only runs, so its identity may change, ADR-036 point 7): before the
    next call, or while its model's name is looked up, between the egress's two decisions. The call was made for
    generation: the egress refuses it as `role_changed`, at either decision (changed before the call, at the first, so
    the model's name is not even looked up; R5-02), and the endpoint, which serves both models, gets nothing more. A
    call carrying content that names no role is not taken at all."""
    account = make_account()
    settings(live_db, account, remote="disabled")
    endpoint = recorders()
    base = f"http://models.test:{endpoint.port}/v1"
    generator = HostModel(base_url=base, provider_type=ADAPTER, role="generation", model_name="g")
    embedder = HostModel(base_url=base, provider_type=ADAPTER, role="embedding", model_name="e")
    config = cfg(live_config, generator, embedder, allowed=allow(endpoint))
    to_host = entry(live_db, account, "host", base, model="g")
    routing(live_db, account, generation_private=to_host)
    note = add_resource(live_db, account, "note")
    during = name_lookups(monkeypatch)
    assert routed(engine, account, "generation", note) == Route(to_host, "host", None)
    assert send(engine, config, call(account, to_host, note), timeout=5).status == 200
    lookups: list[bool] = []
    during.append(lambda: lookups.append(True))  # the name is looked up only once the first decision let the call on
    app = create_app(config)
    saved: list[int] = []
    try:
        page, csrf = signed_in(app, account)
        (stored,) = page.get(AI_SETTINGS).json()["providers"]
        changed = settings_body([as_written(stored, role="embedding", model_name="e")], routing=NO_ROUTING,
                                enabled=True)  # fmt: skip

        def save() -> None:
            saved.append(put(page, csrf, changed).status_code)

        if when == "before_the_call":
            save()
        else:
            during.append(save)
        assert refused(engine, config, call(account, to_host, note)) == "role_changed"
    finally:
        app.state.engine.dispose()
    assert saved == [200] and len(endpoint.requests) == 1
    assert lookups == ([] if when == "before_the_call" else [True])  # refused by the first decision, or by the last
    unnamed = replace(call(account, to_host, note), role=None)
    with pytest.raises(ValueError, match="names the role"):
        send(engine, config, unnamed, timeout=5)
    assert [(state, result.get("error")) for state, result in runs(live_db, account)] == [
        ("succeeded", None), ("failed", "role_changed"),
    ]  # fmt: skip


def test_turning_the_instance_switch_off_waits_for_a_host_request_routed_on_it(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R2-02, ADR-031 points 2 and 3: the public slot holds the host model and the private slot is empty, so an article
    goes to the host model only while the instance lets content leave. The egress has made its last decision on a call
    carrying the article and not yet written the request when the instance switch is turned off. The switch waits on
    the lock the last decision holds until the whole request is written (here after half a second); then the same call
    is refused (`not_routed`: the article is private now and that slot is empty) and the host model gets nothing
    more."""
    account = make_account()
    settings(live_db, account)
    local = recorders()
    config = cfg(live_config, host(local))
    to_host = entry(live_db, account, "host", url(local))
    routing(live_db, account, generation_public=to_host, generation_private=None)
    article = add_resource(live_db, account, "article")
    waited: list[bool] = []
    times: dict[str, float] = {}
    write = outbound._PinnedHTTP.request

    def slow_write(self: Any, *args: Any, **kwargs: Any) -> None:
        time.sleep(0.5)
        write(self, *args, **kwargs)
        times["written"] = time.monotonic()  # the whole request, its body included, is handed to the system

    def switch_off_instance() -> None:
        with live_db.admin() as su:
            su.execute("UPDATE instance_settings SET value = 'false' WHERE key = 'allow_remote_providers'")
        times["switched"] = time.monotonic()

    monkeypatch.setattr(outbound._PinnedHTTP, "request", slow_write)
    with ThreadPoolExecutor(1) as pool:
        switching: list[Any] = []

        def switch_after_the_last_decision(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
            if "FROM resources r" in statement and "provider_configs" not in statement and not switching:
                switching.append(pool.submit(switch_off_instance))  # the last decision's last read
                waited.append(waiting_on_a_lock(live_db, "UPDATE instance_settings"))

        event.listen(engine, "after_cursor_execute", switch_after_the_last_decision)
        try:
            assert send(engine, config, call(account, to_host, article), timeout=5).status == 200
        finally:
            event.remove(engine, "after_cursor_execute", switch_after_the_last_decision)
        switching[0].result(timeout=10)
    assert waited == [True] and len(local.requests) == 1 and times["switched"] > times["written"]
    assert refused(engine, config, call(account, to_host, article)) == "not_routed"
    assert len(local.requests) == 1
    assert [(state, result.get("error")) for state, result in runs(live_db, account)] == [
        ("succeeded", None), ("failed", "not_routed"),
    ]  # fmt: skip


def test_a_route_reads_its_slot_and_the_slot_s_entry_as_of_one_moment(
    engine: Engine, live_db: LiveDatabase, make_account: Callable[..., Account],
) -> None:  # fmt: skip
    """R1-03, R4-02: the rerank slot points to A, switched off. The route reads in one statement; right after it runs,
    one save, in one transaction, points the slot to B and switches A on, and commits. The route answers as of before
    the save (A, switched off), never A as switched on later; routed again, it takes B."""
    account = make_account()
    settings(live_db, account)
    a = entry(live_db, account, "host", "http://127.0.0.1:9/v1", role="rerank", model="a")
    b = entry(live_db, account, "host", "http://127.0.0.1:9/v1", role="rerank", model="b")
    switch_off(live_db, a)
    routing(live_db, account, rerank=a)
    note = add_resource(live_db, account, "note")
    saved: list[bool] = []
    statements: list[str] = []

    def save_after_the_route_s_read(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "routing_rerank" in statement and not saved:
            with live_db.admin() as su, su.transaction():
                su.execute("UPDATE ai_settings SET routing_rerank = %s WHERE workspace_id = %s",
                           (b, account.workspace_id))  # fmt: skip
                su.execute("UPDATE provider_configs SET enabled = true WHERE id = %s", (a,))
            saved.append(True)

    def counted(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        statements.append(statement)

    event.listen(engine, "after_cursor_execute", save_after_the_route_s_read)
    try:
        with engine.begin() as conn:
            set_context(conn, workspace_id=account.workspace_id, user_id=account.user_id)
            event.listen(conn, "before_cursor_execute", counted)
            got = route(conn, account.workspace_id, "rerank", (note,))
            event.remove(conn, "before_cursor_execute", counted)
    finally:
        event.remove(engine, "after_cursor_execute", save_after_the_route_s_read)
    assert got == none("entry_disabled") and saved == [True] and len(statements) == 1
    assert routed(engine, account, "rerank", note) == Route(b, "host", None)


def saved(
    live_db: LiveDatabase, account: Account, resource: uuid.UUID, state: str, hints: dict[str, str] | None = None
) -> uuid.UUID:
    """A save of the resource, its one item in `state`, its request naming a type when `hints` does: its item."""
    with live_db.admin() as su:
        made = su.execute(
            "INSERT INTO ingestions(workspace_id, idempotency_key, payload_hash, raw_payload, created_by)"
            " VALUES (%s, %s, repeat('0', 64), %s, %s) RETURNING id",
            (account.workspace_id, str(uuid.uuid4()), json.dumps({"hints": hints} if hints else {}), account.user_id),
        ).fetchone()
        assert made is not None
        item = su.execute(
            "INSERT INTO ingestion_items(workspace_id, ingestion_id, ordinal, resource_id, state)"
            " VALUES (%s, %s, 0, %s, %s) RETURNING id",
            (account.workspace_id, made[0], resource, state),
        ).fetchone()
    assert item is not None
    return uuid.UUID(str(item[0]))


@pytest.mark.parametrize(
    ("kind", "state", "hints", "slot"),
    [
        ("article", "processing", None, "private"),
        ("article", "needs_action", None, "private"),
        ("article", "succeeded", None, "public"),
        ("article", "failed", None, "public"),
        ("article", "processing", {"type_hint": "article"}, "public"),
        ("project", "processing", None, "public"),
    ],
    ids=["its page being read", "its fetch blocked", "its page read", "its save failed", "named an article",
         "a project"],
)  # fmt: skip
def test_an_article_that_may_still_be_kept_as_a_link_is_routed_as_the_stricter_of_the_two_types(
    engine: Engine, live_db: LiveDatabase, make_account: Callable[..., Account], remote_allowed: None,
    kind: str, state: str, hints: dict[str, str] | None, slot: str,
) -> None:  # fmt: skip
    """ADR-060 point 7 (R1-F01; docs/12 section 3: a policy holds before any model first reads the content): a website's
    default (local_only) is stricter than an article's. An article on inherit with an item of a save still processing,
    or whose fetch was blocked (an administrator's retry takes it back), and no save naming it an article, may still be
    kept as a link: its content goes to the slot of the stricter of the two. Its item ended, or a save naming it an
    article, its type's alone; a project is kept as nothing else. Another resource's items and saves count for none of
    it."""
    account = make_account()
    settings(live_db, account)
    to_remote = entry(live_db, account, "remote", "https://models.example/v1")
    to_host = entry(live_db, account, "host", "http://127.0.0.1:9/v1", model="g")
    routing(live_db, account, generation_public=to_remote, generation_private=to_host)
    prefer(live_db, account.workspace_id, account.user_id, website="local_only")
    public, private = Route(to_remote, "remote", None), Route(to_host, "host", None)
    being_read, named = add_resource(live_db, account, "article"), add_resource(live_db, account, "article")
    saved(live_db, account, being_read, "processing")
    saved(live_db, account, named, "processing", {"type_hint": "article"})
    made = add_resource(live_db, account, kind)
    saved(live_db, account, made, state, hints)
    assert routed(engine, account, "generation", made) == (private if slot == "private" else public)
    assert routed(engine, account, "generation", being_read) == private
    assert routed(engine, account, "generation", named) == public


@pytest.mark.parametrize("location", ["host", "remote"])
@pytest.mark.parametrize("state", ["processing", "needs_action"], ids=["its page being read", "its fetch blocked"])
def test_an_article_that_may_still_be_kept_as_a_link_is_sent_as_the_stricter_of_the_two_types(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch, location: str,
    state: str,
) -> None:  # fmt: skip
    """ADR-060 point 7 (R1-F01, R2-F04): only generation_public names the model, on this host or remote (a recorder
    reached under the egress's test allowance); an article on inherit whose save's item is processing, or whose fetch
    was blocked, may still be kept as a link. Both types' defaults letting it out, its content reaches the model
    (positive control). A website's default made local_only before the call, the egress's first decision takes the
    stricter of an article and a website, and refuses before the model's name is looked up: not routed (its slot,
    generation_private, names no entry), and for a remote model also local_only content. Made so while the name is
    looked up, the last decision refuses it too; the model gets nothing more."""
    account = make_account()
    settings(live_db, account)
    endpoint = recorders()
    address = f"http://models.test:{endpoint.port}/v1"
    model = HostModel(base_url=address, provider_type=ADAPTER, role="generation", model_name="m")
    config = cfg(live_config, *([model] if location == "host" else []), allowed=allow(endpoint))
    to_model = entry(live_db, account, location, address)
    routing(live_db, account, generation_public=to_model, generation_private=None)
    article = add_resource(live_db, account, "article")
    saved(live_db, account, article, state)
    reason = "not_routed" if location == "host" else "policy_forbids_remote"
    looked_up: list[int] = []
    during = name_lookups(monkeypatch)
    during.append(lambda: looked_up.append(1))
    assert send(engine, config, call(account, to_model, article), timeout=5).status == 200
    assert (len(looked_up), len(endpoint.requests)) == (1, 1)
    prefer(live_db, account.workspace_id, account.user_id, website="local_only")
    assert refused(engine, config, call(account, to_model, article)) == reason
    assert len(looked_up) == 1  # refused at the first decision
    prefer(live_db, account.workspace_id, account.user_id)  # no preference: both defaults let it out
    during.append(lambda: prefer(live_db, account.workspace_id, account.user_id, website="local_only"))
    assert refused(engine, config, call(account, to_model, article)) == reason  # at the last
    assert (len(looked_up), len(endpoint.requests)) == (2, 1)


@pytest.mark.parametrize("location", ["host", "remote"])
@pytest.mark.parametrize(
    ("state", "hints"),
    [("succeeded", None), ("processing", {"type_hint": "article"})],
    ids=["its page read", "named an article"],
)
def test_an_article_no_longer_to_be_kept_as_a_link_is_sent_as_its_type(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch, location: str,
    state: str, hints: dict[str, str] | None,
) -> None:  # fmt: skip
    """R4-F03, ADR-060 point 7: a website's default local_only, an article's lets content out; only generation_public
    names the model, on this host or remote. Beside an article whose page is still read in the same workspace (sent as
    the stricter: refused at the first decision, a control), an article whose save's item ended, or whose save named it
    an article, may no longer be kept as a link: both of the egress's decisions take its type's policy, and its content
    reaches the model, a website's default made disabled while the model's name is looked up too."""
    account = make_account()
    settings(live_db, account)
    endpoint = recorders()
    address = f"http://models.test:{endpoint.port}/v1"
    model = HostModel(base_url=address, provider_type=ADAPTER, role="generation", model_name="m")
    config = cfg(live_config, *([model] if location == "host" else []), allowed=allow(endpoint))
    to_model = entry(live_db, account, location, address)
    routing(live_db, account, generation_public=to_model, generation_private=None)
    prefer(live_db, account.workspace_id, account.user_id, website="local_only")
    being_read, article = add_resource(live_db, account, "article"), add_resource(live_db, account, "article")
    saved(live_db, account, being_read, "processing")
    saved(live_db, account, article, state, hints)
    during = name_lookups(monkeypatch)
    reason = "not_routed" if location == "host" else "policy_forbids_remote"
    assert refused(engine, config, call(account, to_model, being_read)) == reason
    assert send(engine, config, call(account, to_model, article), timeout=5).status == 200
    during.append(lambda: prefer(live_db, account.workspace_id, account.user_id, website="disabled"))
    assert send(engine, config, call(account, to_model, article), timeout=5).status == 200
    assert len(endpoint.requests) == 2


def test_an_article_read_while_the_last_decision_waits_for_it_is_sent_as_its_type(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R3-F02, ADR-031 points 1 and 2, ADR-060 point 7: a website's default local_only, an article's remote_allowed;
    generation_private names a model on this host, generation_public none. An article whose save's item is processing
    may still be kept as a link: its content goes to the private slot (positive control). While the model's name is
    looked up (the first decision passed, the run recorded), another transaction locks the article's row (FOR UPDATE,
    as the extraction's write-back does) and ends the item (the page read, an article). The last decision waits for
    that row; once the other commits, it reads the item as committed, not as it was when its statement began: the
    article's own policy, whose slot names no model. Not routed, and the model gets nothing more."""
    account = make_account()
    settings(live_db, account)
    endpoint = recorders()
    address = f"http://models.test:{endpoint.port}/v1"
    during = name_lookups(monkeypatch)
    model = HostModel(base_url=address, provider_type=ADAPTER, role="generation", model_name="m")
    config = cfg(live_config, model, allowed=allow(endpoint))
    to_model = entry(live_db, account, "host", address)
    routing(live_db, account, generation_public=None, generation_private=to_model)
    prefer(live_db, account.workspace_id, account.user_id, website="local_only")
    article = add_resource(live_db, account, "article")
    item = saved(live_db, account, article, "processing")
    assert send(engine, config, call(account, to_model, article), timeout=5).status == 200
    assert len(endpoint.requests) == 1
    with psycopg.connect(live_db.admin_url) as holder, ThreadPoolExecutor(1) as pool:

        def hold() -> None:
            holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (article,))
            holder.execute("UPDATE ingestion_items SET state = 'succeeded' WHERE id = %s", (item,))

        during.append(hold)
        sending = pool.submit(refused, engine, config, call(account, to_model, article))
        assert waiting_on_a_lock(live_db, "FROM resources"), "the last decision did not wait"
        holder.commit()
        assert sending.result(timeout=10) == "not_routed"
    assert len(endpoint.requests) == 1
    assert runs(live_db, account)[-1] == ("failed", {"error": "not_routed"})
