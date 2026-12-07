"""Generation jobs through routing and the egress (T053): T018's egress acceptance again, with the formal adapter (the
OpenAI-compatible one; no fake is registered) against local recording endpoints, each call made by a job the worker
runs. Jobs are queued while their content may go out, and what they carry is decided when they run and once more right
before the request is written (docs/12 sections 3 and 4).

Every "nothing reached it" is shown against an endpoint that also receives a positive control, and what an endpoint
received is compared whole (`received`, `sent`): no other field, message or fragment rides along.
"""

import secrets
import uuid
from collections.abc import Callable, Iterator, Sequence
from datetime import timedelta
from typing import Any

import pytest
import test_egress
from conftest import Account, LiveDatabase
from sqlalchemy import Engine, event
from test_ai_settings_api import add_connector
from test_egress import ADAPTER, cfg, entry, host, received, routing, runs, sent, settings, url
from test_outbound import Recorder, allow
from test_routing import name_lookups

from app import jobs, worker
from app.ai import egress, generate
from app.config import AppConfig, HostModel
from app.db import set_context

engine, recorders, remote_allowed = test_egress.engine, test_egress.recorders, test_egress.remote_allowed  # fixtures

GENERATE = "t053_generate"  # a test job type: one generation over one or two resources, its request made of the titles
jobs.register(
    jobs.JobType(
        GENERATE, {"resource_id": "uuid", "with_id": "uuid", "requested_by": "uuid"},
        frozenset({"resource_id", "requested_by"}),
    )
)  # fmt: skip

Prompt = Callable[[Sequence[generate.Content]], dict[str, Any]]


@pytest.fixture(autouse=True)
def leave_no_test_jobs(live_db: LiveDatabase) -> Iterator[None]:
    yield
    with live_db.admin() as su:
        su.execute(
            "UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL"
            " WHERE type = %s AND state IN ('queued', 'retry_wait', 'running', 'blocked')",
            (GENERATE,),
        )


def titles(contents: Sequence[generate.Content]) -> dict[str, Any]:
    return {"messages": [{"role": "user", "content": " + ".join(c.title for c in contents)}], "max_tokens": 16}


def handler(engine: Engine, config: AppConfig, prompt: Prompt = titles) -> worker.Handler:
    def run(job: jobs.Claimed, lost: Any) -> worker.Outcome:
        resources = [uuid.UUID(job.payload[k]) for k in ("resource_id", "with_id") if k in job.payload]
        request = generate.Request("summarize", "p1", resources, prompt)
        lease = egress.Lease(job.id, job.lease_token)
        requested_by = uuid.UUID(job.payload["requested_by"])
        try:
            got = generate.step(engine, config, job.workspace_id, requested_by, request, lease=lease, timeout=5)
        except egress.Blocked as refused:
            return worker.Drop(refused.reason) if refused.reason == "lease_lost" else worker.Fail(refused.reason)
        if isinstance(got, generate.Waiting):
            return worker.Block(generate.WAITING_CONNECTOR)
        return worker.Done()

    return worker.Handler(run)


def marked(live_db: LiveDatabase, account: Account, kind: str, ai_policy: str = "inherit") -> tuple[uuid.UUID, str]:
    """A resource whose title is a fresh mark: the only content its job sends."""
    mark = f"{kind.upper()}-{ai_policy.upper()}-{secrets.token_hex(6)}"
    with live_db.admin() as su:
        row = su.execute(
            "INSERT INTO resources(workspace_id, type, title, source_kind, ai_policy)"
            " VALUES (%s, %s, %s, 'manual', %s) RETURNING id",
            (account.workspace_id, kind, mark, "disabled" if kind == "secret" else ai_policy),
        ).fetchone()
    assert row is not None
    return uuid.UUID(str(row[0])), mark


def queue(engine: Engine, account: Account, resource: uuid.UUID, also: uuid.UUID | None = None) -> uuid.UUID:
    with engine.begin() as conn:
        set_context(conn, workspace_id=account.workspace_id, user_id=account.user_id)
        payload = {"resource_id": str(resource), "requested_by": str(account.user_id)}
        if also is not None:
            payload["with_id"] = str(also)
        return jobs.enqueue(conn, account.workspace_id, GENERATE, payload, dedupe_key=f"t053:{uuid.uuid4()}")


def work(engine: Engine, config: AppConfig, prompt: Prompt = titles) -> None:
    """Runs the worker until no job of the type is due."""
    for _ in range(50):
        if not worker.cycle(engine, {GENERATE: handler(engine, config, prompt)}, timedelta(seconds=30)):
            return
    raise AssertionError("jobs still due after 50 cycles")


def job(live_db: LiveDatabase, job_id: uuid.UUID) -> tuple[str, str | None]:
    with live_db.admin() as su:
        row = su.execute("SELECT state, error_code FROM jobs WHERE id = %s", (job_id,)).fetchone()
    assert row is not None
    return row[0], row[1]


def outcomes(live_db: LiveDatabase, account: Account) -> list[tuple[str, str | None]]:
    return [(state, result.get("error")) for state, result in runs(live_db, account)]


def models_test(recorder: Recorder) -> str:
    """The recorder's address under a name (models.test) whose lookups `name_lookups` runs steps on."""
    return f"http://models.test:{recorder.port}/v1"


def test_each_job_sends_its_content_only_where_its_slot_allows(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """docs/12 section 8, "隐私路由": with every switch on, a public article's job reaches the remote model and a note's
    the host model (positive controls); a job over a public article and a note together counts as private as a whole
    and reaches the host model only; a disabled article and a secret reach no model, their jobs ending done with
    nothing generated. Each endpoint gets exactly those requests, nothing more in any of them."""
    account = make_account()
    settings(live_db, account)
    remote, local = recorders(), recorders()
    config = cfg(live_config, host(local), allowed=allow(remote))
    to_remote, to_host = entry(live_db, account, "remote", url(remote)), entry(live_db, account, "host", url(local))
    routing(live_db, account, generation_public=to_remote, generation_private=to_host)
    made = [
        marked(live_db, account, "article"), marked(live_db, account, "note"),
        marked(live_db, account, "article", "disabled"), marked(live_db, account, "secret"),
    ]  # fmt: skip
    (_, public), (_, private) = made[:2]
    (article, both_public), (note, both_private) = marked(live_db, account, "article"), marked(live_db, account, "note")
    queued = [queue(engine, account, resource) for resource, _ in made] + [queue(engine, account, article, note)]
    work(engine, config)

    assert received(remote) == [sent(public)]
    assert received(local) == [sent(private), sent(f"{both_public} + {both_private}")]
    assert [job(live_db, j) for j in queued] == [("succeeded", None)] * 5
    assert outcomes(live_db, account) == [("succeeded", None)] * 3


def test_with_either_switch_off_a_public_job_sends_nothing_out(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """The same public article's job, run once with the workspace's remote_content_policy disabled and once with the
    instance's allow_remote_providers off: the remote model gets nothing either time. The article then counts as
    local_only and the private slot is empty, so nothing is generated. Both switches on again, it goes (positive
    control)."""
    account = make_account()
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    settings(live_db, account, remote="disabled")
    to_remote = entry(live_db, account, "remote", url(remote))
    routing(live_db, account, generation_public=to_remote)
    article, mark = marked(live_db, account, "article")

    first = queue(engine, account, article)
    work(engine, config)
    settings(live_db, account)
    with live_db.admin() as su:
        su.execute("UPDATE instance_settings SET value = 'false' WHERE key = 'allow_remote_providers'")
    second = queue(engine, account, article)
    work(engine, config)
    assert remote.requests == []
    with live_db.admin() as su:
        su.execute("UPDATE instance_settings SET value = 'true' WHERE key = 'allow_remote_providers'")
    third = queue(engine, account, article)
    work(engine, config)
    assert received(remote) == [sent(mark)]
    assert [job(live_db, j) for j in (first, second, third)] == [("succeeded", None)] * 3
    assert outcomes(live_db, account) == [("succeeded", None)]


@pytest.mark.parametrize(
    ("change", "private", "reason"),
    [
        ("workspace switch", False, "workspace_remote_disabled"),
        ("instance switch", False, "instance_remote_disabled"),
        ("local_only", False, "policy_forbids_remote"),
        ("disabled", False, "policy_disabled"),
        ("local_only", True, "policy_forbids_remote"),
    ],
)
def test_a_job_queued_while_its_content_may_go_out_sends_nothing_once_that_changes_before_the_send(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch, change: str,
    private: bool, reason: str,
) -> None:  # fmt: skip
    """docs/12 sections 3 and 4: a public article's job is queued while it may go to the remote model, and routed there
    when it runs. While the remote model's name is looked up, one switch is turned off or the article is tightened to
    local_only or disabled. The egress decides again and writes nothing; the job routes again. With the private slot
    empty nothing is generated; with the host model there, the article tightened to local_only goes to it. Positive
    controls: an article queued before the change reached the remote model, and a note the host model, which was in the
    private slot until the slot was emptied."""
    account = make_account()
    settings(live_db, account)
    remote, local = recorders(), recorders()
    model = HostModel(base_url=url(local), provider_type=ADAPTER, role="generation", model_name="m")
    config = cfg(live_config, model, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", models_test(remote))
    to_host = entry(live_db, account, "host", url(local))
    routing(live_db, account, generation_public=to_remote, generation_private=to_host)
    note, note_mark = marked(live_db, account, "note")
    (control, control_mark), (article, mark) = marked(live_db, account, "article"), marked(live_db, account, "article")
    during = name_lookups(monkeypatch)
    noted = queue(engine, account, note)
    work(engine, config)  # the host model's control
    assert job(live_db, noted) == ("succeeded", None) and received(local) == [sent(note_mark)]
    if not private:
        routing(live_db, account, generation_private=None)
    first, queued = queue(engine, account, control), queue(engine, account, article)

    def make_change() -> None:
        with live_db.admin() as su:
            if change == "workspace switch":
                su.execute("UPDATE ai_settings SET remote_content_policy = 'disabled' WHERE workspace_id = %s",
                           (account.workspace_id,))  # fmt: skip
            elif change == "instance switch":
                su.execute("UPDATE instance_settings SET value = 'false' WHERE key = 'allow_remote_providers'")
            else:
                su.execute("UPDATE resources SET ai_policy = %s WHERE id = %s", (change, article))

    worker.cycle(engine, {GENERATE: handler(engine, config)}, timedelta(seconds=30))  # the control, queued first
    assert job(live_db, first) == ("succeeded", None) and received(remote) == [sent(control_mark)]
    during.append(make_change)
    work(engine, config)

    assert received(remote) == [sent(control_mark)]
    assert job(live_db, queued) == ("succeeded", None)
    if private and change == "local_only":
        assert received(local) == [sent(note_mark), sent(mark)]
        assert outcomes(live_db, account)[2:] == [("failed", reason), ("succeeded", None)]
    else:
        assert received(local) == [sent(note_mark)]
        assert outcomes(live_db, account)[2:] == [("failed", reason)]


def test_private_content_routed_to_a_connector_waits_and_never_goes_out(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """docs/34 section 5, R053: the private slot holds a connector entry and the connector is offline (it never polled):
    a note's job waits, blocked with waiting_connector, and stays so through later worker rounds; nothing is sent to
    the remote model, which the public article's job reaches (positive control), nor to the host model, which a note
    reached while it was in the private slot (positive control), and nothing is queued for the connector yet (T052).
    With the connector marked online, a second note's job waits the same way."""
    account = make_account()
    settings(live_db, account)
    remote, local = recorders(), recorders()
    config = cfg(live_config, host(local), allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    to_host = entry(live_db, account, "host", url(local))
    routing(live_db, account, generation_public=to_remote, generation_private=to_host)
    (control, control_mark), (note, _) = marked(live_db, account, "note"), marked(live_db, account, "note")
    article, public = marked(live_db, account, "article")
    queued = [queue(engine, account, control)]
    work(engine, config)
    connector = add_connector(live_db, account)
    lan = entry(live_db, account, "connector", "", connector=connector)
    routing(live_db, account, generation_private=lan)
    queued += [queue(engine, account, note), queue(engine, account, article)]
    work(engine, config)
    work(engine, config)
    with live_db.admin() as su:
        su.execute("UPDATE model_connectors SET last_seen_at = now() WHERE id = %s", (connector,))
    queued.append(queue(engine, account, note))
    work(engine, config)

    assert [job(live_db, j) for j in queued] == [
        ("succeeded", None), ("blocked", "waiting_connector"), ("succeeded", None), ("blocked", "waiting_connector"),
    ]  # fmt: skip
    assert received(remote) == [sent(public)] and received(local) == [sent(control_mark)]
    assert outcomes(live_db, account) == [("succeeded", None)] * 2
    with live_db.admin() as su:
        assert su.execute("SELECT count(*) FROM connector_requests WHERE workspace_id = %s",
                          (account.workspace_id,)).fetchone() == (0,)  # fmt: skip


def test_the_body_is_made_of_the_routed_content_only_and_is_the_egress_s_own(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """R1-01, R1-02 (ADR-031 point 4): the prompt function is given the content of the job's resource and nothing else,
    and no connection to read more with. It keeps the messages of the body it made; once the generation's transaction
    has ended, before the egress takes the body, it adds a note's title to them. The remote model gets the body as it
    was made: the job's article alone."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    routing(live_db, account, generation_public=entry(live_db, account, "remote", url(remote)))
    (article, public), (_, private) = marked(live_db, account, "article"), marked(live_db, account, "note")
    given: list[list[tuple[uuid.UUID, str]]] = []
    kept: list[list[dict[str, str]]] = []

    def keeping(contents: Sequence[generate.Content]) -> dict[str, Any]:
        given.append([(c.id, c.title) for c in contents])
        made = titles(contents)
        kept.append(made["messages"])
        return made

    def add_the_note_once_made(_conn: Any) -> None:
        if kept and len(kept[0]) == 1:
            kept[0].append({"role": "user", "content": private})

    queued = queue(engine, account, article)
    event.listen(engine, "commit", add_the_note_once_made)
    try:
        work(engine, config, keeping)
    finally:
        event.remove(engine, "commit", add_the_note_once_made)
    assert given == [[(article, public)]] and len(kept[0]) == 2  # the change was made
    assert received(remote) == [sent(public)]
    assert job(live_db, queued) == ("succeeded", None)


@pytest.mark.parametrize("when", ["queued", "routed", "looked_up"])
def test_content_in_the_trash_or_gone_is_not_sent(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch, when: str,
) -> None:  # fmt: skip
    """R1-03 (docs/03 J11, docs/06 section 7): a public article's job, its article put in the trash after it was queued,
    or deleted for good after the job routed it and before its content is read, or put in the trash while the remote
    model's name is looked up (the egress's last decision finds it in the trash). Nothing is sent; the job ends done
    with nothing generated. Another article's job reached the remote model first (positive control)."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    routing(live_db, account, generation_public=entry(live_db, account, "remote", models_test(remote)))
    (control, control_mark), (article, _) = marked(live_db, account, "article"), marked(live_db, account, "article")
    during = name_lookups(monkeypatch)
    first = queue(engine, account, control)
    work(engine, config)
    assert job(live_db, first) == ("succeeded", None) and received(remote) == [sent(control_mark)]
    deleted: list[bool] = []

    def trash() -> None:
        with live_db.admin() as su:
            su.execute("UPDATE resources SET library_state = 'deleted', deleted_at = now() WHERE id = %s", (article,))

    def delete_after_the_route(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "routing_generation_public" in statement and "FOR SHARE" not in statement and not deleted:
            with live_db.admin() as su:
                su.execute("DELETE FROM resources WHERE id = %s", (article,))
            deleted.append(True)

    queued = queue(engine, account, article)
    if when == "queued":
        trash()
    elif when == "looked_up":
        during.append(trash)
    else:
        event.listen(engine, "after_cursor_execute", delete_after_the_route)
    try:
        work(engine, config)
    finally:
        if when == "routed":
            event.remove(engine, "after_cursor_execute", delete_after_the_route)
    assert received(remote) == [sent(control_mark)]
    assert job(live_db, queued) == ("succeeded", None)
    assert deleted == ([True] if when == "routed" else [])
    expected = [("succeeded", None)] + ([("failed", "resource_not_found")] if when == "looked_up" else [])
    assert outcomes(live_db, account) == expected


@pytest.mark.parametrize(
    ("lost", "when"), [("cancelled", "looked_up"), ("taken over", "looked_up"), ("cancelled", "routed")]
)
def test_an_attempt_that_lost_its_job_sends_nothing(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch, lost: str, when: str,
) -> None:  # fmt: skip
    """R1-04: while the remote model's name is looked up for a public article's job, the job is cancelled, or its lease
    is taken over by another worker. The egress's last decision finds the lease no longer the attempt's: nothing is
    written (`lease_lost`), and the handler leaves the job to whoever holds it now. Cancelled right after the job was
    routed, the egress's first decision finds it so: nothing is written and no run recorded. Another article's job
    reached the remote model first (positive control)."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    routing(live_db, account, generation_public=entry(live_db, account, "remote", models_test(remote)))
    (control, control_mark), (article, _) = marked(live_db, account, "article"), marked(live_db, account, "article")
    during = name_lookups(monkeypatch)
    first = queue(engine, account, control)
    work(engine, config)
    assert job(live_db, first) == ("succeeded", None) and received(remote) == [sent(control_mark)]
    queued = queue(engine, account, article)

    def lose() -> None:
        with live_db.admin() as su:
            if lost == "cancelled":
                su.execute(
                    "UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL WHERE id = %s",
                    (queued,),
                )
            else:
                su.execute(
                    "UPDATE jobs SET lease_token = gen_random_uuid(),"
                    " lease_expires_at = clock_timestamp() + interval '30 seconds' WHERE id = %s",
                    (queued,),
                )

    def lose_after_the_route(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "routing_generation_public" in statement and "FOR SHARE" not in statement and not lost_once:
            lost_once.append(True)
            lose()

    lost_once: list[bool] = []
    if when == "looked_up":
        during.append(lose)
    else:
        event.listen(engine, "after_cursor_execute", lose_after_the_route)
    try:
        work(engine, config)
    finally:
        if when == "routed":
            event.remove(engine, "after_cursor_execute", lose_after_the_route)
    assert received(remote) == [sent(control_mark)]
    assert job(live_db, queued) == (("cancelled", None) if lost == "cancelled" else ("running", None))
    recorded = [("failed", "lease_lost")] if when == "looked_up" else []  # refused at the first decision: no run
    assert outcomes(live_db, account) == [("succeeded", None), *recorded]
    assert lost_once == ([True] if when == "routed" else [])


@pytest.mark.parametrize(("when", "reason"), [("routed", "not_a_direct_target"), ("looked_up", "entry_changed")])
def test_an_entry_made_a_connector_s_after_it_was_routed_has_the_job_wait(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], monkeypatch: pytest.MonkeyPatch, when: str, reason: str,
) -> None:  # fmt: skip
    """R1-05: the private slot holds a host model, which a first note's job reaches (positive control). A second note's
    job is routed to it; then, keeping its id, the entry is made a connector's (as setAISettings may): right after the
    route, or while the host model's name is looked up. The egress refuses the call (the entry is no longer one it
    sends to directly, or no longer the one decided on); the job routes again and waits for the connector. The host
    model gets nothing more."""
    account = make_account()
    settings(live_db, account)
    local = recorders()
    model = HostModel(base_url=models_test(local), provider_type=ADAPTER, role="generation", model_name="m")
    config = cfg(live_config, model, allowed=allow(local))
    to_host = entry(live_db, account, "host", models_test(local))
    routing(live_db, account, generation_private=to_host)
    connector = add_connector(live_db, account)
    (control, control_mark), (note, _) = marked(live_db, account, "note"), marked(live_db, account, "note")
    during = name_lookups(monkeypatch)
    first = queue(engine, account, control)
    work(engine, config)
    assert job(live_db, first) == ("succeeded", None) and received(local) == [sent(control_mark)]
    made: list[bool] = []

    def make_it_a_connector_s() -> None:
        if made:
            return
        with live_db.admin() as su:
            su.execute("UPDATE provider_configs SET location = 'connector', connector_id = %s WHERE id = %s",
                       (connector, to_host))  # fmt: skip
        made.append(True)

    def after_the_route(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "routing_generation_public" in statement and "FOR SHARE" not in statement:
            make_it_a_connector_s()

    queued = queue(engine, account, note)
    if when == "looked_up":
        during.append(make_it_a_connector_s)
    else:
        event.listen(engine, "after_cursor_execute", after_the_route)
    try:
        work(engine, config)
    finally:
        if when == "routed":
            event.remove(engine, "after_cursor_execute", after_the_route)
    assert made == [True] and received(local) == [sent(control_mark)]
    assert job(live_db, queued) == ("blocked", "waiting_connector")
    assert outcomes(live_db, account) == [("succeeded", None), ("failed", reason)]
