"""Generation jobs through routing and the egress (T053): T018's egress acceptance again, with the formal adapter (the
OpenAI-compatible one; no fake is registered) against local recording endpoints, each call made by a job the worker
runs. Jobs are queued while their content may go out, and what they carry is decided when they run and once more right
before the request is written (docs/12 sections 3 and 4).

Every "nothing reached it" is shown against an endpoint that also receives a positive control, and what an endpoint
received is compared whole (`received`, `sent`): no other field, message or fragment rides along.
"""

import copy
import hashlib
import json
import secrets
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from types import MappingProxyType
from typing import Any

import psycopg
import pytest
import test_egress
from conftest import ROOT, Account, LiveDatabase
from jsonschema import Draft202012Validator, FormatChecker
from sqlalchemy import Engine, event
from test_ai_settings_api import add_connector
from test_egress import (
    ADAPTER,
    cfg,
    entry,
    host,
    received,
    refused,
    routing,
    runs,
    sent,
    settings,
    url,
    waiting_on_a_lock,
)
from test_outbound import Recorder, allow
from test_routing import name_lookups

from app import jobs, worker
from app.ai import egress, generate, outbound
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

Prompt = Callable[[Sequence[generate.Content]], Mapping[str, Any]]
Prompts = Callable[[], Prompt]  # makes a new prompt function each time it is called (generate.Request.prompts)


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


def accumulating(made: list[list[str]]) -> Prompts:
    """Makes prompt functions that each keep the messages of every body they made and add to them, as a caller's own
    might. `made` gets, for each one made, the titles it was given."""

    def prompts() -> Prompt:
        messages: list[dict[str, str]] = []
        given: list[str] = []
        made.append(given)

        def prompt(contents: Sequence[generate.Content]) -> dict[str, Any]:
            given.append(" + ".join(c.title for c in contents))
            messages.append({"role": "user", "content": given[-1]})
            return {"messages": messages, "max_tokens": 16}

        return prompt

    return prompts


def handler(engine: Engine, config: AppConfig, prompts: Prompts = lambda: titles) -> worker.Handler:
    def run(job: jobs.Claimed, lost: Any) -> worker.Outcome:
        resources = [uuid.UUID(job.payload[k]) for k in ("resource_id", "with_id") if k in job.payload]
        request = generate.Request("summarize", "p1", resources, prompts)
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


def work(engine: Engine, config: AppConfig, prompts: Prompts = lambda: titles) -> None:
    """Runs the worker until no job of the type is due."""
    for _ in range(50):
        if not worker.cycle(engine, {GENERATE: handler(engine, config, prompts)}, timedelta(seconds=30)):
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
    With the connector marked online, a second note's job waits the same way. R5-02: once the connector is revoked, the
    same slot names no usable entry: a third note's job ends with nothing generated (`connector_revoked`), sending
    nothing anywhere; the jobs already waiting stay so (T052 takes them up)."""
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
    with live_db.admin() as su:
        su.execute("UPDATE model_connectors SET state = 'revoked', revoked_at = now() WHERE id = %s", (connector,))
    queued.append(queue(engine, account, note))
    work(engine, config)
    request = generate.Request("summarize", "p1", [note], lambda: titles)
    skipped = generate.step(engine, config, account.workspace_id, account.user_id, request, lease=None, timeout=5)

    assert [job(live_db, j) for j in queued] == [
        ("succeeded", None), ("blocked", "waiting_connector"), ("succeeded", None), ("blocked", "waiting_connector"),
        ("succeeded", None),
    ]  # fmt: skip
    assert skipped == generate.Skipped("connector_revoked")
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
    and no connection to read more with. It hands the body over read-only (a MappingProxyType, R6-03) and keeps its
    messages; once the generation's transaction has ended, before the egress takes the body, it adds a note's title to
    them. The remote model gets the body as it was made: the job's article alone."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    routing(live_db, account, generation_public=entry(live_db, account, "remote", url(remote)))
    (article, public), (_, private) = marked(live_db, account, "article"), marked(live_db, account, "note")
    given: list[list[tuple[uuid.UUID, str]]] = []
    kept: list[list[dict[str, str]]] = []

    def keeping(contents: Sequence[generate.Content]) -> Mapping[str, Any]:
        given.append([(c.id, c.title) for c in contents])
        made = titles(contents)
        kept.append(made["messages"])
        return MappingProxyType(made)

    def add_the_note_once_made(_conn: Any) -> None:
        if kept and len(kept[0]) == 1:
            kept[0].append({"role": "user", "content": private})

    queued = queue(engine, account, article)
    event.listen(engine, "commit", add_the_note_once_made)
    try:
        work(engine, config, lambda: keeping)
    finally:
        event.remove(engine, "commit", add_the_note_once_made)
    assert given == [[(article, public)]] and len(kept[0]) == 2  # the change was made
    assert received(remote) == [sent(public)]
    assert job(live_db, queued) == ("succeeded", None)


def versioned(live_db: LiveDatabase, account: Account, kind: str) -> tuple[uuid.UUID, dict[str, Any]]:
    """A resource with a note and two versions of its clean body (canonical ASTs as contracts/content.schema.json has
    them), the later one current; each part carries a fresh mark. Returns the resource and what it holds now (its
    title, note and current body)."""
    resource, title = marked(live_db, account, kind)
    note, old, now = (f"{part}-{secrets.token_hex(6)}" for part in ("NOTE", "OLD", "BODY"))
    with live_db.admin() as su:
        made = [
            su.execute(
                "INSERT INTO content_versions(workspace_id, resource_id, canonical_ast, content_hash, source_hash,"
                " parser_version, pipeline_version, status, author_kind)"
                " VALUES (%s, %s, %s::jsonb, %s, %s, 'p1', 'p1', 'validated', 'parser') RETURNING id",
                (account.workspace_id, resource, json.dumps(ast(mark)), secrets.token_hex(32), secrets.token_hex(32)),
            ).fetchone()
            for mark in (old, now)
        ]
        assert made[1] is not None
        su.execute("UPDATE resources SET user_note = %s, current_version_id = %s WHERE id = %s",
                   (note, made[1][0], resource))  # fmt: skip
    return resource, {"title": title, "note": note, "body": ast(now)}


CANONICAL = json.loads((ROOT / "fixtures" / "canonical_article.json").read_text(encoding="utf-8"))
CONTENT = Draft202012Validator(
    json.loads((ROOT / "contracts" / "content.schema.json").read_text(encoding="utf-8")), format_checker=FormatChecker()
)


def block_hash(block: Mapping[str, Any]) -> str:
    """A block's hash as validation/reference.py's block_hash makes it: of its semantic payload (type, text, attrs)."""
    payload = {k: block[k] for k in ("type", "text", "attrs")}
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def ast(mark: str) -> dict[str, Any]:
    """The fixture's article (fixtures/canonical_article.json), its title and first paragraph's text the mark, the
    paragraph's hash made anew; valid by the contract, each block's hash that of its payload."""
    assert all(block_hash(b) == b["content_hash"] for b in CANONICAL["blocks"])  # the fixture's hashes, made so
    doc: dict[str, Any] = copy.deepcopy(CANONICAL)
    doc["title"] = mark
    doc["blocks"][0]["text"] = mark
    doc["blocks"][0]["content_hash"] = block_hash(doc["blocks"][0])
    CONTENT.validate(doc)
    assert all(block_hash(b) == b["content_hash"] for b in doc["blocks"])
    return doc


def whole(contents: Sequence[generate.Content]) -> dict[str, Any]:
    """A body made of all a prompt function is given of each resource: its title, note and current body."""
    given = [{"title": c.title, "note": c.user_note, "body": c.body} for c in contents]
    return {"messages": [{"role": "user", "content": json.dumps(given, sort_keys=True)}], "max_tokens": 16}


def test_the_prompt_function_gets_each_resource_s_title_note_and_current_body(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """R4-03: a public article and a note each have a note of the user's and two versions of their clean body. Each
    job's prompt function makes its body of all it is given; the remote model gets the article's title, note and
    current body, the host model the note's, and nothing of either one's earlier body."""
    account = make_account()
    settings(live_db, account)
    remote, local = recorders(), recorders()
    config = cfg(live_config, host(local), allowed=allow(remote))
    to_remote, to_host = entry(live_db, account, "remote", url(remote)), entry(live_db, account, "host", url(local))
    routing(live_db, account, generation_public=to_remote, generation_private=to_host)
    (article, public), (note, private) = versioned(live_db, account, "article"), versioned(live_db, account, "note")
    queued = [queue(engine, account, article), queue(engine, account, note)]
    work(engine, config, lambda: whole)
    assert received(remote) == [sent(json.dumps([public], sort_keys=True))]
    assert received(local) == [sent(json.dumps([private], sort_keys=True))]
    assert [job(live_db, j) for j in queued] == [("succeeded", None)] * 2


@pytest.mark.parametrize("when", ["queued", "routed", "looked_up"])
def test_content_in_the_trash_or_gone_is_not_sent(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch, when: str,
) -> None:  # fmt: skip
    """R1-03 (docs/03 J11, docs/06 section 7): a public article's job, its article put in the trash after it was queued
    (routing finds it gone), or deleted for good right after the job routed it (the generation reads its content on
    the route's snapshot, R2-02; the egress's first decision finds it gone), or put in the trash while the remote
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
    expected = [("succeeded", None)] + ([] if when == "queued" else [("failed", "resource_not_found")])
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


@pytest.mark.parametrize("when", ["routed", "looked_up"])
def test_an_entry_made_a_connector_s_after_it_was_routed_has_the_job_wait(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], monkeypatch: pytest.MonkeyPatch, when: str,
) -> None:  # fmt: skip
    """R1-05: the private slot holds a host model, which a first note's job reaches (positive control). A second note's
    job is routed to it; then, keeping its id, the entry is made a connector's (as setAISettings may): right after the
    route, or while the host model's name is looked up. The egress refuses the call (`entry_changed`: the entry is no
    longer where it was routed, R3-01, or no longer the one decided on); the job routes again and waits for the
    connector. The host model gets nothing more."""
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
    assert outcomes(live_db, account) == [("succeeded", None), ("failed", "entry_changed")]


def test_the_content_sent_is_the_one_routed(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """R2-02: a public article's job is routed to the remote model; right after the route is read, the user gives the
    article a private title and makes it local_only, in one save; once the generation has made its body, before the
    egress decides, the user puts the title back and the article back on inherit. The egress, deciding on the article
    as it is then, sends; what it sends is the article as it was routed (read on the route's snapshot), never the
    private title read under the public policy."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    routing(live_db, account, generation_public=entry(live_db, account, "remote", url(remote)))
    article, public = marked(live_db, account, "article")
    private = f"PRIVATE-{secrets.token_hex(6)}"
    changes: list[str] = []

    def make_it_private(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "routing_generation_public" in statement and "FOR SHARE" not in statement and not changes:
            with live_db.admin() as su:
                su.execute(
                    "UPDATE resources SET title = %s, ai_policy = 'local_only' WHERE id = %s", (private, article)
                )
            changes.append("private")

    def put_it_back(_conn: Any) -> None:
        if changes == ["private"]:
            with live_db.admin() as su:
                su.execute("UPDATE resources SET title = %s, ai_policy = 'inherit' WHERE id = %s", (public, article))
            changes.append("back")

    queued = queue(engine, account, article)
    event.listen(engine, "after_cursor_execute", make_it_private)
    event.listen(engine, "commit", put_it_back)
    try:
        work(engine, config)
    finally:
        event.remove(engine, "after_cursor_execute", make_it_private)
        event.remove(engine, "commit", put_it_back)
    assert changes == ["private", "back"]
    assert received(remote) == [sent(public)]
    assert job(live_db, queued) == ("succeeded", None)


def test_a_generation_over_no_resource_is_not_made(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """R2-03: the egress does not route a call with no content, so step takes none: a request naming no resource is a
    ValueError, before anything is read, sent or recorded. The same entry gets a request over an article (positive
    control)."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    routing(live_db, account, generation_public=entry(live_db, account, "remote", url(remote)))
    article, public = marked(live_db, account, "article")
    with pytest.raises(ValueError, match="at least one resource"):
        generate.step(engine, config, account.workspace_id, account.user_id,
                      generate.Request("summarize", "p1", (), lambda: titles), lease=None, timeout=5)  # fmt: skip
    assert remote.requests == [] and runs(live_db, account) == []
    request = generate.Request("summarize", "p1", (article,), lambda: titles)
    got = generate.step(engine, config, account.workspace_id, account.user_id, request, lease=None, timeout=5)
    assert isinstance(got, outbound.Reply) and received(remote) == [sent(public)]


# A job's attempt at the egress (R2-01, R2-04): the call a claimed job makes, sent as step sends it.


def claimed(engine: Engine, account: Account, resource: uuid.UUID) -> jobs.Claimed:
    queue(engine, account, resource)
    got = jobs.claim(engine, account.workspace_id, [GENERATE], lease=timedelta(seconds=30))
    assert got is not None
    return got


def attempt(account: Account, entry_id: uuid.UUID, job: jobs.Claimed, resource: uuid.UUID, title: str) -> egress.Call:
    body = {"messages": [{"role": "user", "content": title}], "max_tokens": 16}
    lease = egress.Lease(job.id, job.lease_token)
    return egress.Call(account.workspace_id, account.user_id, entry_id, (resource,), "summarize", "p1", body,
                       role="generation", lease=lease)  # fmt: skip


@dataclass(frozen=True)
class PublicJob:
    """A workspace whose public slot holds a remote model at models.test, which a first article's job reached
    (`control`, its title), and a second article's job, claimed, whose call is `call`. `during`: steps run on each
    lookup of models.test (name_lookups)."""

    account: Account
    config: AppConfig
    remote: Recorder
    control: str
    job: jobs.Claimed
    call: egress.Call
    mark: str
    during: list[Callable[[], None]]


@pytest.fixture
def public_job(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch,
) -> PublicJob:  # fmt: skip
    account = make_account()
    during = name_lookups(monkeypatch)
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", models_test(remote))
    routing(live_db, account, generation_public=to_remote)
    (control, control_mark), (article, mark) = marked(live_db, account, "article"), marked(live_db, account, "article")
    first = claimed(engine, account, control)
    assert (
        egress.send(engine, config, attempt(account, to_remote, first, control, control_mark), timeout=5).status == 200
    )
    assert received(remote) == [sent(control_mark)]
    job = claimed(engine, account, article)
    call = attempt(account, to_remote, job, article, mark)
    return PublicJob(account, config, remote, control_mark, job, call, mark, during)


@pytest.mark.parametrize("held", ["cancel commits", "past the deadline"])
def test_the_first_decision_waits_for_a_cancel_in_progress_within_the_deadline(
    engine: Engine, live_db: LiveDatabase, public_job: PublicJob, held: str,
) -> None:  # fmt: skip
    """R2-01: another transaction holds the job's row as cancelJob does (FOR UPDATE) when the attempt's call starts. The
    first decision waits for it: once the cancel commits (after half a second), the call is `lease_lost` with nothing
    recorded; held past the call's one-second deadline, the call ends `timed_out` by then, recording nothing, and the
    settings row it took first (the day's budget) is free again at once, while the job's row is still held."""
    it = public_job
    cancel = held == "cancel commits"
    with psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR UPDATE", (it.job.id,))
        if cancel:
            holder.execute("UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL"
                           " WHERE id = %s", (it.job.id,))  # fmt: skip
        let_go = threading.Timer(0.5, holder.commit) if cancel else threading.Timer(3.0, holder.rollback)
        let_go.start()  # past the deadline: 3 s, so a wait the deadline does not bound fails the timing, not hangs
        started = time.monotonic()
        try:
            with pytest.raises(egress.Blocked) as caught:
                egress.send(engine, it.config, it.call, timeout=5 if cancel else 1)
            took = time.monotonic() - started
            with live_db.admin() as su:  # the budget's lock, while the job's row may still be held
                su.execute("SELECT 1 FROM ai_settings WHERE workspace_id = %s FOR NO KEY UPDATE NOWAIT",
                           (it.account.workspace_id,))  # fmt: skip
        finally:
            let_go.cancel()
    if cancel:
        assert caught.value.reason == "lease_lost" and took >= 0.4
    else:
        assert caught.value.reason == "timed_out" and took < 2.5
    assert received(it.remote) == [sent(it.control)]
    assert outcomes(live_db, it.account) == [("succeeded", None)]


def test_the_last_decision_holds_the_job_s_row_while_the_request_is_written(
    engine: Engine, live_db: LiveDatabase, public_job: PublicJob, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R2-04: while the request is written, the job's row is held FOR SHARE: what renews, ends or cancels the job (FOR
    NO KEY UPDATE) cannot take it; a reader that shares it can."""
    it = public_job
    seen: list[tuple[bool, bool]] = []
    write = outbound._PinnedHTTP.request

    def look_then_write(self: Any, *args: Any, **kwargs: Any) -> None:
        with live_db.admin() as su:
            try:
                su.execute("SELECT 1 FROM jobs WHERE id = %s FOR NO KEY UPDATE NOWAIT", (it.job.id,))
                writer = True
            except psycopg.errors.LockNotAvailable:
                writer = False
        with live_db.admin() as su:
            su.execute("SELECT 1 FROM jobs WHERE id = %s FOR SHARE NOWAIT", (it.job.id,))
        seen.append((writer, True))
        write(self, *args, **kwargs)

    monkeypatch.setattr(outbound._PinnedHTTP, "request", look_then_write)
    assert egress.send(engine, it.config, it.call, timeout=5).status == 200
    assert seen == [(False, True)] and received(it.remote) == [sent(it.control), sent(it.mark)]


@pytest.mark.parametrize(("slow", "sent_out"), [(1.5, False), (0.0, True)], ids=["runs out", "holds"])
def test_a_job_s_lease_that_runs_out_before_the_request_is_written_sends_nothing(
    engine: Engine, live_db: LiveDatabase, public_job: PublicJob, monkeypatch: pytest.MonkeyPatch, slow: float,
    sent_out: bool,
) -> None:  # fmt: skip
    """R2-04, R3-04: while the model's name is looked up, the job's lease is left a second to run, its token kept (as
    when its renewals stop). Every check of the last decision passes and it hands its headers over; then the adapter's
    copying them takes `slow` seconds, so only the writer's own look at the lease (`ready()`) is left. Past the lease
    by then: `lease_lost`, nothing written, the run failed. Within it: sent."""
    it = public_job
    copied, seen = outbound._copied, []

    def copy(given: Any) -> Any:
        seen.append(given)
        if len(seen) == 2:  # the headers the last decision gave (the caller's are copied first)
            time.sleep(slow)
        return copied(given)

    def a_second_left() -> None:
        with live_db.admin() as su:
            su.execute("UPDATE jobs SET lease_expires_at = clock_timestamp() + interval '1 second' WHERE id = %s",
                       (it.job.id,))  # fmt: skip

    it.during.append(a_second_left)
    monkeypatch.setattr(outbound, "_copied", copy)
    if sent_out:
        assert egress.send(engine, it.config, it.call, timeout=5).status == 200
        assert received(it.remote) == [sent(it.control), sent(it.mark)]
        assert outcomes(live_db, it.account) == [("succeeded", None)] * 2
    else:
        assert refused(engine, it.config, it.call) == "lease_lost" and len(seen) == 2
        assert received(it.remote) == [sent(it.control)]
        assert outcomes(live_db, it.account) == [("succeeded", None), ("failed", "lease_lost")]


@pytest.mark.parametrize(("lease", "sent_out"), [(1, False), (30, True)], ids=["runs out", "holds"])
def test_a_job_s_lease_that_runs_out_while_its_run_waits_to_be_recorded_records_nothing(
    engine: Engine, live_db: LiveDatabase, public_job: PublicJob, lease: int, sent_out: bool,
) -> None:  # fmt: skip
    """R4-02: the job's lease is left `lease` seconds, its token kept (as when its renewals stop), and another
    transaction holds the article's row FOR UPDATE (as a save merging into it does) for two seconds, so the run waits
    that long for the key share it is recorded with, after the lease was checked. Run out by then: `lease_lost`, rolled
    back, so no run and no reservation stay, and nothing goes out. Left long enough: sent."""
    it = public_job
    with live_db.admin() as su:
        su.execute("UPDATE jobs SET lease_expires_at = clock_timestamp() + make_interval(secs => %s) WHERE id = %s",
                   (lease, it.job.id))  # fmt: skip
    with psycopg.connect(live_db.admin_url) as holder:
        holder.execute("SELECT 1 FROM resources WHERE id = %s FOR UPDATE", (it.call.resource_ids[0],))
        let_go = threading.Timer(2.0, holder.rollback)
        let_go.start()
        started = time.monotonic()
        try:
            if sent_out:
                assert egress.send(engine, it.config, it.call, timeout=5).status == 200
            else:
                assert refused(engine, it.config, it.call) == "lease_lost"
            took = time.monotonic() - started
        finally:
            let_go.cancel()
    assert took >= 1.5  # it waited for the article's row
    if sent_out:
        assert received(it.remote) == [sent(it.control), sent(it.mark)]
        assert outcomes(live_db, it.account) == [("succeeded", None)] * 2
    else:
        assert received(it.remote) == [sent(it.control)]
        assert outcomes(live_db, it.account) == [("succeeded", None)]


def test_a_job_s_run_is_settled_after_the_job_s_row(
    engine: Engine, live_db: LiveDatabase, public_job: PublicJob, monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """R3-02 (ADR-036 point 5: a remote run with a job_id is settled after the settings row and then the job's row,
    FOR NO KEY UPDATE): another transaction holds the job's row FOR SHARE, as another attempt's last decision does,
    when the answered run is to be settled. The settlement waits for it, the run still running; let go, the run is
    settled succeeded."""
    it = public_job
    held: list[psycopg.Connection[Any]] = []
    finish = egress._finish

    def holding_first(*args: Any, **kwargs: Any) -> Any:
        if not held:
            holder = psycopg.connect(live_db.admin_url)
            holder.execute("SELECT 1 FROM jobs WHERE id = %s FOR SHARE", (it.job.id,))
            held.append(holder)
        return finish(*args, **kwargs)

    monkeypatch.setattr(egress, "_finish", holding_first)
    status: list[int] = []
    sender = threading.Thread(target=lambda: status.append(egress.send(engine, it.config, it.call, timeout=5).status))
    sender.start()
    try:
        assert waiting_on_a_lock(live_db, "FROM jobs WHERE workspace_id")
        assert received(it.remote) == [sent(it.control), sent(it.mark)]  # answered; its settlement waits
        assert outcomes(live_db, it.account) == [("succeeded", None), ("running", None)]
    finally:
        for holder in held:
            holder.close()
    sender.join(10)
    assert status == [200] and outcomes(live_db, it.account) == [("succeeded", None)] * 2


@pytest.mark.parametrize(("change", "reason"), [("price", "price_changed"), ("day", "day_changed")])
def test_a_generation_stopped_by_a_new_price_or_a_new_day_is_tried_again(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None, monkeypatch: pytest.MonkeyPatch, change: str,
    reason: str,
) -> None:  # fmt: skip
    """R3-03 (ADR-036 point 5: an ordinary remote call stopped by price_changed is tried again at the new price;
    day_changed, reserved anew in the new day): a public article's job reaches the remote model's lookup; meanwhile
    the entry's prices change, or the run's day passes (the run moved to the day before). The last decision stops it,
    settled at 0; step routes again and the request is written once, under a run of its own. The job succeeds. R5-01:
    each prompt function keeps its messages and adds to them; the body made again is made by a new one, so the one
    request carries the article once."""
    account = make_account()
    settings(live_db, account)
    remote = recorders()
    config = cfg(live_config, allowed=allow(remote))
    to_remote = entry(live_db, account, "remote", models_test(remote))
    routing(live_db, account, generation_public=to_remote)
    article, mark = marked(live_db, account, "article")
    during = name_lookups(monkeypatch)
    changed: list[str] = []

    def once() -> None:
        if changed:
            return
        with live_db.admin() as su:
            if change == "price":
                su.execute("UPDATE provider_configs SET capabilities = capabilities || %s WHERE id = %s",
                           ('{"prices": {"input": 1, "output": 2}}', to_remote))  # fmt: skip
            else:
                su.execute("UPDATE ai_runs SET created_at = created_at - interval '1 day' WHERE workspace_id = %s",
                           (account.workspace_id,))  # fmt: skip
        changed.append(change)

    during.append(once)
    queued = queue(engine, account, article)
    made: list[list[str]] = []
    work(engine, config, accumulating(made))
    assert changed == [change] and made == [[mark], [mark]] and received(remote) == [sent(mark)]
    assert job(live_db, queued) == ("succeeded", None)
    with live_db.admin() as su:
        costs = su.execute(
            "SELECT state, result->>'error', actual_cost, job_id FROM ai_runs WHERE workspace_id = %s"
            " ORDER BY created_at",
            (account.workspace_id,),
        ).fetchall()
    assert [(state, error) for state, error, _, _ in costs] == [("failed", reason), ("succeeded", None)]
    assert costs[0][2] == 0 and [run_job for *_, run_job in costs] == [queued, queued]  # both the job's (R6-04)


def test_an_entry_made_remote_after_its_content_was_read_gets_it_read_again(
    engine: Engine, live_config: AppConfig, live_db: LiveDatabase, make_account: Callable[..., Account],
    recorders: Callable[..., Recorder], remote_allowed: None,
) -> None:  # fmt: skip
    """R3-01, R4-01, R5-04: a local_only note's job reaches the host model in the private slot (positive control). A
    local_only article with a private title is routed to the same entry, and its content read for it. Right then,
    before the egress decides, the user puts a public title on the article and lets it go out (inherit), and the same
    entry is made a remote model and put in the public slot (its id kept). The egress finds the entry no longer where
    it was routed (`entry_changed`): the job routes again and reads the article again. Each prompt function keeps the
    messages of every body it made and adds to them, and the one given the private title is not asked again: the
    remote model gets the public title alone, and the host model nothing more than the control."""
    account = make_account()
    settings(live_db, account)
    remote, local = recorders(), recorders()
    config = cfg(live_config, host(local), allowed=allow(remote))
    moved = entry(live_db, account, "host", url(local))
    routing(live_db, account, generation_private=moved)
    control, control_mark = marked(live_db, account, "note")
    controlled = queue(engine, account, control)
    work(engine, config)
    assert received(local) == [sent(control_mark)]
    article, private = marked(live_db, account, "article", "local_only")
    public = f"PUBLIC-{secrets.token_hex(6)}"
    made: list[list[str]] = []
    keeping = accumulating(made)

    def prompts() -> Prompt:
        prompt = keeping()

        def changing(contents: Sequence[generate.Content]) -> Mapping[str, Any]:
            body = prompt(contents)
            if made == [[private]]:
                with live_db.admin() as su:
                    su.execute("UPDATE resources SET title = %s, ai_policy = 'inherit' WHERE id = %s",
                               (public, article))  # fmt: skip
                    su.execute("UPDATE provider_configs SET location = 'remote', base_url = %s WHERE id = %s",
                               (url(remote), moved))  # fmt: skip
                    su.execute("UPDATE ai_settings SET routing_generation_private = NULL,"
                               " routing_generation_public = %s WHERE workspace_id = %s",
                               (moved, account.workspace_id))  # fmt: skip
            return body

        return changing

    queued = queue(engine, account, article)
    work(engine, config, prompts)
    assert made == [[private], [public]]  # read for the host, then read again for the remote model by a new function
    assert received(remote) == [sent(public)] and received(local) == [sent(control_mark)]
    assert [job(live_db, j) for j in (controlled, queued)] == [("succeeded", None)] * 2
    assert outcomes(live_db, account) == [("succeeded", None), ("failed", "entry_changed"), ("succeeded", None)]
