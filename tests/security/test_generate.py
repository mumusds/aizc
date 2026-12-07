"""Generation jobs through routing and the egress (T053): T018's egress acceptance again, with the formal adapter (the
OpenAI-compatible one; no fake is registered) against local recording endpoints, each call made by a job the worker
runs. Jobs are queued while their content may go out, and what they carry is decided when they run and once more right
before the request is written (docs/12 sections 3 and 4).

Every "nothing reached it" is shown against an endpoint that also receives a positive control.
"""

import secrets
import socket
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any

import pytest
import test_egress
from conftest import Account, LiveDatabase
from sqlalchemy import Connection, Engine, text
from test_ai_settings_api import add_connector
from test_egress import ADAPTER, bodies, cfg, entry, host, routing, runs, settings, url
from test_outbound import Recorder, allow

from app import jobs, worker
from app.ai import egress, generate
from app.config import AppConfig, HostModel
from app.db import set_context

engine, recorders, remote_allowed = test_egress.engine, test_egress.recorders, test_egress.remote_allowed  # fixtures

GENERATE = "t053_generate"  # a test job type: one generation over one resource, its request made of the title
jobs.register(
    jobs.JobType(GENERATE, {"resource_id": "uuid", "requested_by": "uuid"}, frozenset({"resource_id", "requested_by"}))
)


@pytest.fixture(autouse=True)
def leave_no_test_jobs(live_db: LiveDatabase) -> Iterator[None]:
    yield
    with live_db.admin() as su:
        su.execute(
            "UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL"
            " WHERE type = %s AND state IN ('queued', 'retry_wait', 'running', 'blocked')",
            (GENERATE,),
        )


def _title(conn: Connection, resource: uuid.UUID) -> dict[str, Any]:
    title = conn.execute(text("SELECT title FROM resources WHERE id = :id"), {"id": resource}).scalar_one()
    return {"messages": [{"role": "user", "content": title}], "max_tokens": 16}


def handler(engine: Engine, config: AppConfig) -> worker.Handler:
    def run(job: jobs.Claimed, lost: Any) -> worker.Outcome:
        resource = uuid.UUID(job.payload["resource_id"])
        request = generate.Request("summarize", "p1", (resource,), lambda conn: _title(conn, resource))
        try:
            got = generate.step(
                engine, config, job.workspace_id, uuid.UUID(job.payload["requested_by"]), request, timeout=5
            )
        except egress.Blocked as refused:
            return worker.Fail(refused.reason)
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


def queue(engine: Engine, account: Account, resource: uuid.UUID) -> uuid.UUID:
    with engine.begin() as conn:
        set_context(conn, workspace_id=account.workspace_id, user_id=account.user_id)
        payload = {"resource_id": str(resource), "requested_by": str(account.user_id)}
        return jobs.enqueue(conn, account.workspace_id, GENERATE, payload, dedupe_key=f"t053:{uuid.uuid4()}")


def work(engine: Engine, config: AppConfig) -> None:
    """Runs the worker until no job of the type is due."""
    for _ in range(50):
        if not worker.cycle(engine, {GENERATE: handler(engine, config)}, timedelta(seconds=30)):
            return
    raise AssertionError("jobs still due after 50 cycles")


def job(live_db: LiveDatabase, job_id: uuid.UUID) -> tuple[str, str | None]:
    with live_db.admin() as su:
        row = su.execute("SELECT state, error_code FROM jobs WHERE id = %s", (job_id,)).fetchone()
    assert row is not None
    return row[0], row[1]


def test_each_job_sends_its_content_only_where_its_slot_allows(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """docs/12 section 8, "隐私路由": with every switch on, a public article's job reaches the remote model and a note's
    the host model (positive controls); no fragment of the note, a disabled article or a secret reaches the remote
    model, and the disabled article and the secret reach no model. Their jobs end done, with nothing generated."""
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
    (_, public), (_, private), (_, off), (_, secret) = made
    queued = [queue(engine, account, resource) for resource, _ in made]
    work(engine, config)

    assert len(remote.requests) == len(local.requests) == 1
    assert public in bodies(remote) and private in bodies(local)
    assert not any(m in bodies(remote) for m in (private, off, secret))
    assert not any(m in bodies(local) for m in (public, off, secret))
    assert [job(live_db, j) for j in queued] == [("succeeded", None)] * 4
    assert [(state, result.get("error")) for state, result in runs(live_db, account)] == [("succeeded", None)] * 2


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
    assert len(remote.requests) == 1 and mark in bodies(remote)
    assert [job(live_db, j) for j in (first, second, third)] == [("succeeded", None)] * 3
    assert [(state, result.get("error")) for state, result in runs(live_db, account)] == [("succeeded", None)]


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
    empty nothing is generated; with a host model there, the article tightened to local_only goes to it. An article
    queued before the change reached the remote model (positive control)."""
    account = make_account()
    settings(live_db, account)
    remote, local = recorders(), recorders()
    model = HostModel(base_url=url(local), provider_type=ADAPTER, role="generation", model_name="m")
    config = cfg(live_config, model, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", f"http://models.test:{remote.port}/v1")
    to_host = entry(live_db, account, "host", url(local))
    routing(live_db, account, generation_public=to_remote, generation_private=to_host if private else None)
    (control, control_mark), (article, mark) = marked(live_db, account, "article"), marked(live_db, account, "article")
    first, queued = queue(engine, account, control), queue(engine, account, article)
    during: list[Callable[[], None]] = []
    real = socket.getaddrinfo

    def lookup(name: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
        if name != "models.test":
            return real(name, port, *args, **kwargs)
        for step in during:
            step()
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port))]

    def make_change() -> None:
        with live_db.admin() as su:
            if change == "workspace switch":
                su.execute("UPDATE ai_settings SET remote_content_policy = 'disabled' WHERE workspace_id = %s",
                           (account.workspace_id,))  # fmt: skip
            elif change == "instance switch":
                su.execute("UPDATE instance_settings SET value = 'false' WHERE key = 'allow_remote_providers'")
            else:
                su.execute("UPDATE resources SET ai_policy = %s WHERE id = %s", (change, article))

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    worker.cycle(engine, {GENERATE: handler(engine, config)}, timedelta(seconds=30))  # the control, queued first
    assert job(live_db, first) == ("succeeded", None) and control_mark in bodies(remote)
    during.append(make_change)
    work(engine, config)

    assert len(remote.requests) == 1 and mark not in bodies(remote)
    assert job(live_db, queued) == ("succeeded", None)
    sent_here = [(state, result.get("error")) for state, result in runs(live_db, account)][1:]
    if private and change == "local_only":
        assert sent_here == [("failed", reason), ("succeeded", None)] and mark in bodies(local)
    else:
        assert sent_here == [("failed", reason)] and local.requests == []


def test_private_content_routed_to_a_connector_waits_and_never_goes_out(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """docs/34 section 5, R053: the private slot holds a connector entry and the connector is offline (it never polled):
    a note's job waits, blocked with waiting_connector, and stays so through later worker rounds; nothing is sent to
    the remote model, which the public article's job reaches (positive control), nor to the host model, and nothing is
    queued for the connector yet (T052). With the connector marked online, a second note's job waits the same way."""
    account = make_account()
    settings(live_db, account)
    remote, local = recorders(), recorders()
    config = cfg(live_config, host(local), allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", url(remote))
    entry(live_db, account, "host", url(local))
    connector = add_connector(live_db, account)
    lan = entry(live_db, account, "connector", "", connector=connector)
    routing(live_db, account, generation_public=to_remote, generation_private=lan)
    (article, public), (note, private) = marked(live_db, account, "article"), marked(live_db, account, "note")
    queued = [queue(engine, account, note), queue(engine, account, article)]
    work(engine, config)
    work(engine, config)
    with live_db.admin() as su:
        su.execute("UPDATE model_connectors SET last_seen_at = now() WHERE id = %s", (connector,))
    queued.append(queue(engine, account, note))
    work(engine, config)

    assert [job(live_db, j) for j in queued] == [
        ("blocked", "waiting_connector"), ("succeeded", None), ("blocked", "waiting_connector"),
    ]  # fmt: skip
    assert len(remote.requests) == 1 and public in bodies(remote) and private not in bodies(remote)
    assert local.requests == []
    assert [(state, result.get("error")) for state, result in runs(live_db, account)] == [("succeeded", None)]
    with live_db.admin() as su:
        assert su.execute("SELECT count(*) FROM connector_requests WHERE workspace_id = %s",
                          (account.workspace_id,)).fetchone() == (0,)  # fmt: skip
