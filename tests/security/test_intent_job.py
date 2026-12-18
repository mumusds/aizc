"""The intent job (T002, ADR-044 point 3) against the live database, with the fake model as a remote entry: a save with
text whose every item was made asks the model for suggested tags, sending the prompt and the fields the server settles
and nothing else, and stores what a reply that is the contract's and keeps those fields suggests, as tags from AI with
their confidence, apart from the user's; any other reply is asked once more, then dropped."""

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, cast

import psycopg
import pytest
import test_egress
from conftest import ROOT, LiveDatabase, Stages
from sqlalchemy import Engine, text
from test_ai_settings_api import add_connector
from test_cancel_retry_api import cancel, issue
from test_egress import entry, routing, settings
from test_egress_settlement import add_entry
from test_ingestions_api import Saver
from test_intent_tags_api import ACCEPTANCE, saver, tags_of

from app import jobs, pipeline, worker
from app.ai import adapter, egress, generate, suggest
from app.ai.fake import Fake, Request
from app.config import AppConfig
from app.db import set_context
from app.detect import detect_secret

engine, remote_allowed = test_egress.engine, test_egress.remote_allowed  # fixtures
__all__ = ["saver"]  # a fixture too

FIELDS = {  # what the server settles for ACCEPTANCE saved as SENT, written out by hand: no command (ADR-044 point 3)
    "raw_input": ACCEPTANCE, "explicit_tags": ["ai"], "user_note": "编程笔记",
    "resource_urls": ["https://github.com/xxx/xxx"], "command": None, "type_hint": "project", "subtype": None,
    "output_locale": "zh-CN",
}  # fmt: skip
SENT: dict[str, Any] = {"command": "web", "hints": {"type_hint": "project"}}
SUGGESTED = [  # ACCEPTANCE[4:6] is 编程, [1:3] ai, [9:] the link, to the input's end
    {"value": "编程", "confidence": 0.8, "evidence_start": 4, "evidence_end": 6},
    {"value": "AI", "confidence": 0.9, "evidence_start": 1, "evidence_end": 3},  # the user's own already
    {"value": "GitHub", "confidence": 0.25, "evidence_start": 9, "evidence_end": len(ACCEPTANCE)},
]


def reply(**changed: Any) -> str:
    answer = FIELDS | {"suggested_tags": SUGGESTED, "scope": "single", "needs_confirmation": False} | changed
    return json.dumps(answer, ensure_ascii=False)


class Recording(Fake):
    """The fake, keeping the body of every request it receives."""

    def __init__(self) -> None:
        super().__init__()
        self.bodies: list[Mapping[str, Any]] = []
        self.answers: list[str] = []  # the replies of the next calls, one each, before the one registered
        self.during: Callable[[], None] | None = None  # what else happens while a call is under way

    def receive(
        self, entry: uuid.UUID, purpose: str, role: str, model: str, body: Mapping[str, Any], prices: adapter.Prices
    ) -> Request:
        self.bodies.append(body)
        if self.during is not None:
            self.during()
        if self.answers:
            self.reply_for(purpose, self.answers.pop(0))
        return super().receive(entry, purpose, role, model, body, prices)


@pytest.fixture
def fake(saver: Saver, live_db: LiveDatabase, remote_allowed: None) -> Recording:
    """The fake as the saver's workspace's remote model for public content."""
    settings(live_db, saver.account)
    routing(live_db, saver.account, generation_public=add_entry(live_db, saver.account, "remote", ""))
    return Recording()


@pytest.fixture
def alone(saver: Saver, monkeypatch: pytest.MonkeyPatch) -> None:
    """The worker takes only the saver's workspace's jobs: an intent job another test file's saves left queued (the
    ingest tests run no intent handler) is not asked about with this test's fake."""
    monkeypatch.setattr(worker, "_workspaces", lambda _engine: [uuid.UUID(str(saver.account.workspace_id))])


@pytest.fixture
def work(
    engine: Engine, live_config: AppConfig, fake: Recording, alone: None, stages: Stages
) -> Iterator[Callable[[], None]]:
    """Runs the worker's handlers, the save's stages (the fetch stage's pages the test double's) and the intent job,
    until no job is left to take."""
    handlers = {**stages(engine), pipeline.INTENT: suggest.handler(live_config, engine, fake=fake)}

    def run() -> None:
        while worker.cycle(engine, handlers, timedelta(seconds=30)):
            pass

    yield run


def ingest_only(engine: Engine) -> None:
    """Runs the ingest jobs alone: the intent job a save queues waits."""
    while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
        pass


DISCARDED = "intent reply discarded: not the contract's twice (job {})"  # the warning of a job ended invalid_output


def warned(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == pipeline.log.name]


def kept_as_written(saver: Saver, ingestion_id: str) -> None:
    """ACCEPTANCE's tag and note as the ingest job wrote them, the user's: whatever the intent job came to."""
    (item,) = saver.status(ingestion_id)["items"]
    assert tags_of(saver, item["resource_id"]) == [("ai", "user")]
    assert saver.rows("SELECT user_note FROM resources WHERE id = %s", item["resource_id"]) == [("编程笔记",)]


def intent_jobs(saver: Saver, ingestion_id: str) -> list[tuple[Any, ...]]:
    return saver.rows(
        "SELECT id, state, error_code FROM jobs WHERE ingestion_id = %s AND type = 'intent'", ingestion_id
    )


def test_the_acceptance_input_gets_the_model_s_tags_apart_from_the_user_s(
    saver: Saver, fake: Recording, work: Callable[[], None]
) -> None:
    fake.reply_for("intent", reply())
    receipt = saver.save(ACCEPTANCE, **SENT)
    work()
    (job_id, state, _), = intent_jobs(saver, receipt["ingestion_id"])  # fmt: skip
    assert state == "succeeded"
    given = json.dumps(FIELDS, ensure_ascii=False)
    prompt = (ROOT / "prompts/intent.md").read_text(encoding="utf-8").rstrip("\n")
    schema = (ROOT / "contracts/intent.schema.json").read_text(encoding="utf-8")
    assert fake.bodies == [  # the prompt with the output's schema, and the settled fields: nothing else of the save
        {
            "model": "fake-m",
            "messages": [
                {"role": "system", "content": f"{prompt}\n\n{schema}"},
                {"role": "user", "content": given},
            ],
            "max_tokens": len(given.encode("utf-8")) + 4096,  # its UTF-8 bytes, and the room the job gives, written out
            "response_format": {"type": "json_object"},
        }
    ]
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert item["tags"] == ["ai"]  # the receipt shows the user's only
    assert tags_of(saver, item["resource_id"]) == [("ai", "user"), ("GitHub", "ai"), ("编程", "ai")]
    assert saver.rows(
        """SELECT t.name, rt.confidence::text FROM resource_tags rt JOIN tags t ON t.id = rt.tag_id
           WHERE rt.resource_id = %s AND rt.assignment_source = 'ai' ORDER BY t.normalized_name COLLATE "C\"""",
        item["resource_id"],
    ) == [("GitHub", "0.25"), ("编程", "0.8")]
    assert saver.rows(
        "SELECT purpose, prompt_version, job_id, resource_id, result->'output_valid' FROM ai_runs"
        " WHERE workspace_id = %s",
        saver.account.workspace_id,
    ) == [("intent", "intent-v4", job_id, uuid.UUID(item["resource_id"]), True)]


@pytest.mark.parametrize(
    "answer",
    [
        reply(user_note="编程笔记。"),  # a settled field rewritten
        reply(explicit_tags=["ai", "编程"]),
        reply(output_locale="en"),
        reply(extra=1),  # a field the contract has not
        reply(scope="all"),
        reply(suggested_tags=[{**SUGGESTED[0], "evidence_end": len(ACCEPTANCE) + 1}]),  # past the input
        reply(suggested_tags=[{**SUGGESTED[0], "evidence_end": 4}]),  # empty
        reply(suggested_tags=[{**SUGGESTED[0], "confidence": 1.5}]),
        reply(suggested_tags=[{**SUGGESTED[0], "evidence_start": "4"}]),  # a number as text
        reply(suggested_tags=SUGGESTED * 4),  # more than 10
        reply(suggested_tags=[{**SUGGESTED[0], "value": "编\u0000程"}]),  # a control character: no text column holds it
        reply(suggested_tags=[{**SUGGESTED[0], "value": " "}]),  # a name whose key is empty
        "建议标签：编程",
        f"```json\n{reply()}\n```",  # fenced
    ],
)
def test_a_reply_off_the_contract_is_asked_for_once_more_then_dropped(
    saver: Saver, fake: Recording, work: Callable[[], None], caplog: pytest.LogCaptureFixture, answer: str
) -> None:
    fake.reply_for("intent", answer)
    receipt = saver.save(ACCEPTANCE, **SENT)
    with caplog.at_level(logging.WARNING, logger=pipeline.log.name):
        work()
    ((job, state, code),) = intent_jobs(saver, receipt["ingestion_id"])
    assert (state, code) == ("failed", suggest.INVALID_OUTPUT)
    assert warned(caplog) == [DISCARDED.format(job)]  # once, its id alone
    assert len(fake.bodies) == suggest.TRIES == 2 and fake.bodies[0] == fake.bodies[1]
    kept_as_written(saver, receipt["ingestion_id"])
    assert "编程" not in caplog.text
    assert (
        saver.rows("SELECT result->'output_valid' FROM ai_runs WHERE workspace_id = %s", saver.account.workspace_id)
        == [(False,)] * 2
    )  # each call's own record (docs/12 section 7)


def test_a_reply_off_the_contract_then_one_on_it_has_its_tags_taken(
    saver: Saver, fake: Recording, work: Callable[[], None]
) -> None:
    fake.answers = [reply(user_note="改写过的备注"), reply()]
    receipt = saver.save(ACCEPTANCE, **SENT)
    work()
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("succeeded", None)]
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert tags_of(saver, item["resource_id"]) == [("ai", "user"), ("GitHub", "ai"), ("编程", "ai")]
    assert saver.rows(
        "SELECT result->'output_valid' FROM ai_runs WHERE workspace_id = %s ORDER BY created_at",
        saver.account.workspace_id,
    ) == [(False,), (True,)]  # each call's own (docs/12 section 7)


def test_of_suggested_tags_with_one_key_the_first_is_taken(
    saver: Saver, fake: Recording, work: Callable[[], None]
) -> None:
    """ADR-044 point 3: its name and its confidence; the others are not stored."""
    fake.reply_for("intent", reply(suggested_tags=[
        {"value": "Prog", "confidence": 0.8, "evidence_start": 4, "evidence_end": 6},
        {"value": "prog", "confidence": 0.3, "evidence_start": 4, "evidence_end": 6},
        {"value": "\uff30\uff32\uff2f\uff27", "confidence": 0.5, "evidence_start": 4, "evidence_end": 6},  # NFKC: PROG
    ]))  # fmt: skip
    receipt = saver.save(ACCEPTANCE, **SENT)
    work()
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("succeeded", None)]
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert saver.rows(
        """SELECT t.name, rt.confidence::text FROM resource_tags rt JOIN tags t ON t.id = rt.tag_id
           WHERE rt.resource_id = %s AND rt.assignment_source = 'ai'""",
        item["resource_id"],
    ) == [("Prog", "0.8")]


def test_the_language_is_the_user_s_then_the_workspace_s_then_the_account_s(
    saver: Saver, fake: Recording, work: Callable[[], None], live_db: LiveDatabase
) -> None:
    ws, user = saver.account.workspace_id, saver.account.user_id
    with live_db.admin() as su:
        su.execute("UPDATE users SET locale = 'en' WHERE id = %s", (user,))
    asked: list[str] = []
    for step, change in enumerate([
        None,
        ("UPDATE ai_settings SET output_locale = 'zh-CN' WHERE workspace_id = %s", (ws,)),
        ("INSERT INTO user_settings(workspace_id, user_id, ai_output_locale) VALUES (%s, %s, 'en')", (ws, user)),
    ]):  # fmt: skip
        if change is not None:
            with live_db.admin() as su:
                su.execute(*change)
        saver.save(f"https://e.org/{step} 看看")
        work()
        asked.append(json.loads(fake.bodies[-1]["messages"][1]["content"])["output_locale"])
    assert asked == ["en", "zh-CN", "en"]


def test_content_no_remote_model_may_take_is_sent_nowhere(
    saver: Saver, fake: Recording, work: Callable[[], None], live_db: LiveDatabase
) -> None:
    """A text alone is a note, local_only by default: with no model in the private slot nothing is generated; with a
    connector's there, the job waits for it (T052)."""
    receipt = saver.save("#rust 所有权的笔记")
    work()
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("succeeded", None)]
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert tags_of(saver, item["resource_id"]) == [("rust", "user")]
    lan = entry(live_db, saver.account, "connector", "", connector=add_connector(live_db, saver.account))
    routing(live_db, saver.account, generation_private=lan)
    waiting = saver.save("#rust 生命周期的笔记")
    work()
    assert [row[1:] for row in intent_jobs(saver, waiting["ingestion_id"])] == [("blocked", generate.WAITING_CONNECTOR)]
    assert fake.calls == [] and fake.bodies == []


def test_a_save_with_no_model_to_ask_keeps_the_user_s_tag_and_note(
    saver: Saver, fake: Recording, work: Callable[[], None], live_db: LiveDatabase
) -> None:
    """No model in the slot the content would go to: the job ends with nothing asked, the user's tag and note as the
    ingest job wrote them (the acceptance's "模型不可用", slice 4 R3-03)."""
    routing(live_db, saver.account, generation_public=None)
    receipt = saver.save(ACCEPTANCE, **SENT)
    work()
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("succeeded", None)]
    assert fake.calls == [] and fake.bodies == []
    kept_as_written(saver, receipt["ingestion_id"])


def test_a_save_with_an_item_not_made_gets_no_suggested_tags(
    saver: Saver,
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    stages: Stages,
) -> None:
    """Its text holds a link routing never saw (ADR-044 point 3): an item whose resource the database refuses. No job
    is queued (a request about it is made of no save either: test_generate_save.py)."""
    made, bad = pipeline._resource, "https://e.org/bad"

    def refused(raw: dict[str, Any], link: str | None, around: str) -> dict[str, Any]:
        out = made(raw, link, around)
        return out | {"subtype": "memo"} if link == bad else out  # no link's resource is a memo: the CHECK refuses

    monkeypatch.setattr(pipeline, "_resource", refused)
    receipt = saver.save(f"{bad} https://e.org/good 两条")
    handlers = stages(engine)  # the intent job, if any, waits
    while worker.cycle(engine, handlers, timedelta(seconds=30)):
        pass
    items = saver.status(receipt["ingestion_id"])["items"]
    assert [item["status"] for item in items] == ["failed", "succeeded"]
    assert intent_jobs(saver, receipt["ingestion_id"]) == []


def test_a_model_that_answers_no_has_the_job_tried_again_until_it_fails_the_user_s_tag_and_note_kept(
    saver: Saver, live_db: LiveDatabase, live_config: AppConfig, engine: Engine, remote_allowed: None, alone: None
) -> None:
    settings(live_db, saver.account)
    down = add_entry(live_db, saver.account, "remote", "", model="fake-down")
    routing(live_db, saver.account, generation_public=down)
    receipt = saver.save(ACCEPTANCE, **SENT)
    model = Fake()
    handlers = {**pipeline.HANDLERS, pipeline.INTENT: suggest.handler(live_config, engine, fake=model)}
    while worker.cycle(engine, handlers, timedelta(seconds=30)):
        pass
    ((job, state, code),) = intent_jobs(saver, receipt["ingestion_id"])
    assert (state, code) == ("retry_wait", "http_status")
    assert model.calls == [(down, "intent")]
    ((attempts,),) = saver.rows("SELECT max_attempts - attempt FROM jobs WHERE id = %s", job)
    for tried in range(2, attempts + 2):  # each attempt it has left, its wait passed (slice 4 R2-03): none ends it
        woken = "UPDATE jobs SET next_run_at = now() WHERE id = %s AND state = 'retry_wait' RETURNING id"
        assert len(saver.rows(woken, job)) == 1  # early (R3-02)
        while worker.cycle(engine, handlers, timedelta(seconds=30)):
            pass
        assert model.calls == [(down, "intent")] * tried  # each attempt asks the model again (R4-03)
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("failed", "http_status")]
    assert saver.rows("SELECT attempt = max_attempts FROM jobs WHERE id = %s", job) == [(True,)]
    kept_as_written(saver, receipt["ingestion_id"])


def test_an_intent_job_retried_after_its_save_was_cancelled_asks_nothing_and_stores_nothing(
    saver: Saver, fake: Recording, engine: Engine, work: Callable[[], None]
) -> None:
    """The article's page still to be fetched, the intent job failed: a cancel by a caller who may only save keeps the
    resource and the failed job (ADR-050 point 5); an administrator retries the job. It ends with nothing asked of the
    model and no tag stored; nor does its tags' write-back store any, the save found cancelled under its lock."""
    fake.reply_for("intent", reply())
    receipt = saver.save(LINK + "看看")
    ingest_only(engine)
    claimed = jobs.claim(engine, saver.account.workspace_id, [pipeline.INTENT])
    assert claimed is not None
    jobs.fail(engine, claimed, "handler_error", retryable=False)
    assert cancel(saver, receipt["ingestion_id"], issue(saver, ["ingest:write"])[1]).status_code == 200
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert (item["status"], [row[1] for row in intent_jobs(saver, receipt["ingestion_id"])]) == (
        "cancelled",
        ["failed"],
    )
    with saver.db.admin() as su:
        su.execute("SELECT set_config('app.instance_admin', 'on', false)")
        su.execute("SELECT * FROM admin_job_action(%s, 'retry')", (claimed.id,))
    work()
    assert fake.bodies == []
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("succeeded", None)]
    assert tags_of(saver, item["resource_id"]) == []
    tag = suggest.Suggested(value="阅读", confidence=Decimal("0.9"), evidence_start=0, evidence_end=1)
    with engine.begin() as conn:
        set_context(conn, workspace_id=claimed.workspace_id, user_id=saver.account.user_id)
        made = [uuid.UUID(item["resource_id"])]
        suggest._store(jobs.Writes(conn), claimed.workspace_id, uuid.UUID(receipt["ingestion_id"]), None, made, [tag])
    assert tags_of(saver, item["resource_id"]) == []
    assert saver.status(receipt["ingestion_id"])["status"] == "cancelled"


# The egress's codes for a call that gave no reply to read (ADR-036's outcomes: no answer, an HTTP status, a reply cut
# short, unframed or too large; ADR-044 point 3: its host not found too), written out here, not read from suggest
RETRIED = [
    "bad_reply", "connection_failed", "http_status", "incomplete_reply", "reply_too_large", "timed_out",
    "unframed_reply", "unresolvable",
]  # fmt: skip


@pytest.mark.parametrize("code", RETRIED)
def test_a_model_that_gives_no_reply_to_read_has_the_job_tried_again(
    monkeypatch: pytest.MonkeyPatch, live_config: AppConfig, code: str
) -> None:
    """Its host not found, its reply too large, as well as no answer: tried again, as the job's attempts allow; a
    refusal of another kind (a budget spent) fails it."""

    def refusing(reason: str) -> Callable[..., None]:
        def refused(*_args: Any, **_kwargs: Any) -> None:
            raise egress.Blocked(reason)

        return refused

    payload = {"ingestion_id": str(uuid.uuid4()), "requested_by": str(uuid.uuid4())}
    job = jobs.Claimed(uuid.uuid4(), uuid.uuid4(), pipeline.INTENT, payload, 1, 3, uuid.uuid4(), datetime.now(UTC))
    nowhere = cast(Engine, None)  # step, refusing, is the one that would use it
    monkeypatch.setattr(generate, "step", refusing(code))
    assert suggest._ask(nowhere, live_config, job, [uuid.uuid4()], "zh-CN", None) == worker.Retry(code)
    monkeypatch.setattr(generate, "step", refusing("budget_exhausted"))
    assert suggest._ask(nowhere, live_config, job, [uuid.uuid4()], "zh-CN", None) == worker.Fail("budget_exhausted")
    assert set(RETRIED) == suggest.UNANSWERED  # and nothing else tried again


RECORD = """INSERT INTO ai_runs(workspace_id, job_id, purpose, input_hash, prompt_version, model_version, state, result)
            VALUES (%s, %s, %s, repeat('0', 64), 'intent-v4', 'fake-m', %s, %s::jsonb) RETURNING id"""


@pytest.mark.parametrize(
    ("earlier", "asked"),
    [
        ([("succeeded", '{"output_valid": false}')], 1),  # dropped
        ([("succeeded", '{"output_valid": false}')] * 2, 0),
        ([("succeeded", "{}")], 1),  # read by an attempt whose lease ran out before it checked the reply
        ([("running", "{}")], 1),  # in flight: recorded under its attempt's lease, its reply may land yet
        ([("reserved", "{}")], 1),
        ([("failed", '{"error": "timed_out"}'), ("unknown", '{"error": "interrupted"}')], 2),  # no reply read
        ([("succeeded", '{"output_valid": true}')], 2),  # taken: its job would have ended (a control)
    ],
)
def test_a_job_taken_up_again_asks_only_as_often_as_its_spent_replies_leave(
    saver: Saver, fake: Recording, engine: Engine, work: Callable[[], None], earlier: list[tuple[str, str]], asked: int
) -> None:
    """A lease taken over starts no count anew: an earlier attempt's call whose reply was read, or may yet be, and not
    taken counts, whether or not its check landed (a worker paused past its lease, say), counted before each call; a
    passing one, or another purpose's, does not."""
    fake.reply_for("intent", reply(user_note="改写过的备注"))  # off the contract
    receipt = saver.save(ACCEPTANCE, **SENT)
    ingest_only(engine)
    ((job, _, _),) = intent_jobs(saver, receipt["ingestion_id"])
    ws = saver.account.workspace_id
    for state, result in earlier:
        saver.rows(RECORD, ws, job, "intent", state, result)
    saver.rows(RECORD, ws, job, "summary", "succeeded", '{"output_valid": false}')  # another purpose's
    work()
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("failed", suggest.INVALID_OUTPUT)]
    assert len(fake.bodies) == asked


def test_an_earlier_attempt_s_reply_checked_late_ends_the_asking(
    saver: Saver, fake: Recording, engine: Engine, work: Callable[[], None]
) -> None:
    """Two workers interleaved: the earlier one read its reply, then paused past its lease; the later one, having
    counted it, asks once; the earlier one's check lands meanwhile. No third call, whatever the order."""
    receipt = saver.save(ACCEPTANCE, **SENT)
    ingest_only(engine)
    ((job, _, _),) = intent_jobs(saver, receipt["ingestion_id"])
    ws = saver.account.workspace_id
    ((late,),) = saver.rows(RECORD, ws, job, "intent", "succeeded", "{}")
    fake.reply_for("intent", reply(user_note="改写过的备注"))

    def lands() -> None:  # during the later worker's call: the earlier one's check is written back
        saver.rows("UPDATE ai_runs SET result = '{\"output_valid\": false}' WHERE id = %s RETURNING id", late)

    fake.during = lands
    work()
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("failed", suggest.INVALID_OUTPUT)]
    assert len(fake.bodies) == 1


def test_an_earlier_attempt_s_call_that_ends_with_no_reply_gives_its_try_back(
    saver: Saver, fake: Recording, engine: Engine, work: Callable[[], None]
) -> None:
    """Counted again before each call: an earlier attempt's call in flight when the job was taken over counts, until
    it ends with no reply read (timed out, say): then it is no reply off the contract, and the job asks once more."""
    receipt = saver.save(ACCEPTANCE, **SENT)
    ingest_only(engine)
    ((job, _, _),) = intent_jobs(saver, receipt["ingestion_id"])
    ((flying,),) = saver.rows(RECORD, saver.account.workspace_id, job, "intent", "running", "{}")
    fake.reply_for("intent", reply(user_note="改写过的备注"))

    def ends() -> None:  # during the later worker's first call
        saver.rows("UPDATE ai_runs SET state = 'failed' WHERE id = %s RETURNING id", flying)
        fake.during = None

    fake.during = ends
    work()
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("failed", suggest.INVALID_OUTPUT)]
    assert len(fake.bodies) == 2


@pytest.mark.parametrize(("dropped", "code"), [(2, "invalid_output"), (1, "lease_expired")])
def test_a_job_whose_last_lease_ran_out_after_its_replies_were_dropped_failed_for_them(
    saver: Saver, engine: Engine, alone: None, caplog: pytest.LogCaptureFixture, dropped: int, code: str
) -> None:
    """The second reply's check commits before the job's failure is written back; a worker gone in between leaves
    the job to the reaper, which ends it as its records say (JobType.ends), not lease_expired."""
    receipt = saver.save(ACCEPTANCE, **SENT)
    ingest_only(engine)
    ((job, _, _),) = intent_jobs(saver, receipt["ingestion_id"])
    ws = saver.account.workspace_id
    for _ in range(dropped):
        saver.rows(RECORD, ws, job, "intent", "succeeded", '{"output_valid": false}')
    saver.rows(
        """UPDATE jobs SET state = 'running', attempt = max_attempts, lease_token = gen_random_uuid(),
                           lease_expires_at = now() - interval '1 minute'
           WHERE id = %s RETURNING id""",
        job,
    )
    with caplog.at_level(logging.WARNING, logger=pipeline.log.name):
        jobs.reap(engine, uuid.UUID(str(ws)))
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("failed", code)]
    assert warned(caplog) == ([DISCARDED.format(job)] if code == suggest.INVALID_OUTPUT else [])  # as the worker's


class Late(Exception):
    """A write-back's last check failing (its step's deadline passed): the end it was writing rolls back."""


def test_a_job_s_end_rolled_back_warns_nothing_and_the_end_that_follows_warns_once(
    saver: Saver, engine: Engine, alone: None, caplog: pytest.LogCaptureFixture
) -> None:
    """The invalid_output warning follows the end's commit (JobType.ended's AfterCommit, R4-02)."""
    receipt = saver.save(ACCEPTANCE, **SENT)
    ingest_only(engine)
    ((job, _, _),) = intent_jobs(saver, receipt["ingestion_id"])
    ws = uuid.UUID(str(saver.account.workspace_id))
    for _ in range(suggest.TRIES):
        saver.rows(RECORD, ws, job, "intent", "succeeded", '{"output_valid": false}')
    claimed = jobs.claim(engine, ws, [pipeline.INTENT])
    assert claimed is not None and claimed.id == job

    def late() -> None:
        raise Late

    with caplog.at_level(logging.WARNING, logger=pipeline.log.name):
        with pytest.raises(Late):
            jobs.fail(engine, claimed, suggest.INVALID_OUTPUT, retryable=False, before_commit=late)
        assert warned(caplog) == []
        assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("running", None)]
        saver.rows(
            """UPDATE jobs SET attempt = max_attempts, lease_expires_at = now() - interval '1 minute'
               WHERE id = %s RETURNING id""",
            job,
        )
        jobs.reap(engine, ws)
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("failed", suggest.INVALID_OUTPUT)]
    assert warned(caplog) == [DISCARDED.format(job)]


ENVELOPE = {"choices": [{"message": {"role": "assistant"}}]}


def sent_back(**tag: str) -> bytes:
    """A model's reply whose one suggested tag has the given fields written as JSON text, as they are (`taken` must
    read numbers as written: json.dumps would make them floats first)."""
    fields = {**{key: json.dumps(value) for key, value in SUGGESTED[0].items()}, **tag}
    written = "{" + ", ".join(f'"{key}": {value}' for key, value in fields.items()) + "}"
    answer = reply(suggested_tags=["@"]).replace('"@"', written)
    return json.dumps({"choices": [{"message": {"role": "assistant", "content": answer}}]}).encode()


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ({"confidence": "1.0000000000000001"}, None),  # over 1, though a float would make it 1.0
        ({"confidence": "1"}, (Decimal(1), 4, 6)),  # an integer is a number
        ({"confidence": "0.123456789012345678901234567890"}, (Decimal("0.123456789012345678901234567890"), 4, 6)),
        ({"confidence": "1E-16383"}, (Decimal("1E-16383"), 4, 6)),
        ({"confidence": "1E-16384"}, None),  # no numeric column holds it
        ({"confidence": "true"}, None),
        ({"confidence": "NaN"}, None),  # Python's json reads it; JSON has no such number
        ({"confidence": '"0.8"'}, None),
        ({"evidence_start": "4.0", "evidence_end": "6e0"}, (Decimal("0.8"), 4, 6)),  # integers (JSON Schema 2020-12)
        ({"evidence_start": "0e19", "evidence_end": "2"}, (Decimal("0.8"), 0, 2)),  # zero, however written
        ({"confidence": "1e9999999999999999999"}, None),  # an exponent past what a Decimal holds
        ({"confidence": "[" * 100_000 + "]" * 100_000}, None),  # nested past what can be read
        ({"evidence_start": "4.5"}, None),
        ({"evidence_start": '"4"'}, None),
        ({"evidence_start": "true"}, None),
        ({"evidence_end": "1e999999999"}, None),  # beyond the input, and no int is made of it
    ],
)
def test_a_reply_s_numbers_are_read_as_written(written: dict[str, str], read: tuple[Decimal, int, int] | None) -> None:
    """ADR-044 point 3, contracts/intent.schema.json: a confidence is a number from 0 to 1, a place an integer."""
    found = suggest.taken(sent_back(**written), FIELDS)
    if read is None:
        assert found is None
    else:
        assert found is not None and [(tag.confidence, tag.evidence_start, tag.evidence_end) for tag in found] == [read]
        assert type(found[0].evidence_start) is int and type(found[0].confidence) is Decimal


def test_a_reply_s_own_numbers_beside_the_content_do_not_matter() -> None:
    """The reply is read as the egress reads it (adapter.parse): an integer longer than Python's json reads, in its
    usage, leaves its content as it is."""
    body = json.dumps(json.loads(sent_back()) | {"usage": {"total_tokens": 0}})
    found = suggest.taken(body.replace('"total_tokens": 0', '"total_tokens": 1' + "0" * 5000).encode(), FIELDS)
    assert found is not None and found == suggest.taken(sent_back(), FIELDS)


def test_a_confidence_is_stored_as_the_model_wrote_it(saver: Saver, fake: Recording, work: Callable[[], None]) -> None:
    fake.reply_for("intent", json.loads(sent_back(confidence="0.123456789012345678901234567890"))["choices"][0][
        "message"]["content"])  # fmt: skip
    receipt = saver.save(ACCEPTANCE, **SENT)
    work()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert saver.rows(
        """SELECT t.name, rt.confidence::text FROM resource_tags rt JOIN tags t ON t.id = rt.tag_id
           WHERE rt.resource_id = %s AND rt.assignment_source = 'ai'""",
        item["resource_id"],
    ) == [("编程", "0.123456789012345678901234567890")]


def test_a_passing_reply_whose_write_back_raised_once_is_written_back_again(
    saver: Saver,
    fake: Recording,
    work: Callable[[], None],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The handler keeps its outcome (worker.Handler.keeps_outcome, R5-02): a reply taken after one off the contract,
    whose tags' transaction PostgreSQL refused once (a serialization failure, gone the next moment), is written back
    once more in a transaction of its own, with its run's output_valid; it is not dropped, asked for again or counted
    as spent."""
    fake.answers = [reply(user_note="改写过的备注"), reply()]
    stored, tries = suggest._store, []

    def once(w: jobs.Writes, *args: Any, **kwargs: Any) -> None:
        tries.append(1)
        if len(tries) == 1:
            w.execute(text("DO $$ BEGIN RAISE EXCEPTION 'refused' USING ERRCODE = '40001'; END $$"))
        stored(w, *args, **kwargs)

    monkeypatch.setattr(suggest, "_store", once)
    receipt = saver.save(ACCEPTANCE, **SENT)
    with caplog.at_level(logging.WARNING, logger=pipeline.log.name):
        work()
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("succeeded", None)]
    assert len(tries) == 2 and len(fake.bodies) == 2
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert tags_of(saver, item["resource_id"]) == [("ai", "user"), ("GitHub", "ai"), ("编程", "ai")]
    assert saver.rows(
        "SELECT result->'output_valid' FROM ai_runs WHERE workspace_id = %s ORDER BY created_at",
        saver.account.workspace_id,
    ) == [(False,), (True,)]
    assert warned(caplog) == []


def test_a_dropped_reply_s_record_refused_once_is_made_again_and_the_job_fails_for_its_replies(
    saver: Saver,
    fake: Recording,
    engine: Engine,
    work: Callable[[], None],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The second reply off the contract, on the job's last attempt, has its output_valid=false refused once by the
    database, a serialization failure that aborts its transaction: the same record is made again in a transaction of
    its own (R6-02, closing check 2), so the job fails invalid_output, not handler_error, and warns once, each call
    with its own record."""
    fake.reply_for("intent", reply(user_note="改写过的备注"))
    checked, made = suggest._checked, []

    def refused_once(w: Any, ws: uuid.UUID, run: uuid.UUID | None, valid: bool) -> None:
        made.append(valid)
        if made == [False, False]:  # PostgreSQL's own refusal: its transaction can take no more statements
            w.execute(text("DO $$ BEGIN RAISE EXCEPTION 'refused' USING ERRCODE = '40001'; END $$"))
        checked(w, ws, run, valid)

    monkeypatch.setattr(suggest, "_checked", refused_once)
    receipt = saver.save(ACCEPTANCE, **SENT)
    ingest_only(engine)
    ((job, _, _),) = intent_jobs(saver, receipt["ingestion_id"])
    saver.rows("UPDATE jobs SET max_attempts = 1 WHERE id = %s RETURNING id", job)
    with caplog.at_level(logging.WARNING, logger=pipeline.log.name):
        work()
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("failed", suggest.INVALID_OUTPUT)]
    assert len(fake.bodies) == 2 and made == [False, False, False]
    assert (
        saver.rows("SELECT result->'output_valid' FROM ai_runs WHERE workspace_id = %s", saver.account.workspace_id)
        == [(False,)] * 2
    )
    assert warned(caplog) == [DISCARDED.format(job)]


def test_a_resource_saved_again_takes_the_model_s_new_confidence_unless_locked(
    saver: Saver, fake: Recording, work: Callable[[], None]
) -> None:
    """R6-03: the same link saved again (merged into its resource) asks the model again; a tag the AI gave it before
    takes this reply's confidence, but one a user locked keeps its own."""
    fake.answers = [
        reply(),
        reply(suggested_tags=[{**SUGGESTED[0], "confidence": 0.3}, {**SUGGESTED[2], "confidence": 0.6}]),
    ]
    first = saver.save(ACCEPTANCE, **SENT)
    work()
    (item,) = saver.status(first["ingestion_id"])["items"]
    saver.rows(
        """UPDATE resource_tags SET locked = true
           WHERE resource_id = %s AND assignment_source = 'ai'
             AND tag_id = (SELECT id FROM tags WHERE workspace_id = resource_tags.workspace_id AND name = '编程')
           RETURNING tag_id""",
        item["resource_id"],
    )
    again = saver.save(ACCEPTANCE, **SENT)
    work()
    assert [row[1:] for row in intent_jobs(saver, again["ingestion_id"])] == [("succeeded", None)]
    assert len(fake.bodies) == 2
    assert saver.rows(
        """SELECT t.name, rt.confidence::text, rt.locked FROM resource_tags rt JOIN tags t ON t.id = rt.tag_id
           WHERE rt.resource_id = %s AND rt.assignment_source = 'ai' ORDER BY t.normalized_name COLLATE "C\"""",
        item["resource_id"],
    ) == [("GitHub", "0.6", False), ("编程", "0.8", True)]


TWO = ACCEPTANCE + " https://github.com/yyy/yyy"  # a save that makes two resources


def test_a_save_of_two_links_has_the_model_s_tags_on_each_but_a_key_one_s_user_gave_it(
    saver: Saver, fake: Recording, engine: Engine, work: Callable[[], None]
) -> None:
    """ADR-044 point 3: one call for the save; each suggested tag on every resource it made, with the model's
    confidence, but on a resource whose user tagged it with that key meanwhile the user's alone stands."""
    fake.reply_for("intent", reply(
        raw_input=TWO, resource_urls=["https://github.com/xxx/xxx", "https://github.com/yyy/yyy"],
        suggested_tags=[SUGGESTED[0], {**SUGGESTED[2], "evidence_end": len(TWO)}],
    ))  # fmt: skip
    receipt = saver.save(TWO, **SENT)
    ingest_only(engine)
    first, second = (item["resource_id"] for item in saver.status(receipt["ingestion_id"])["items"])
    ws = saver.account.workspace_id
    ((tag,),) = saver.rows(
        "INSERT INTO tags(workspace_id, name, normalized_name) VALUES (%s, '编程', '编程') RETURNING id", ws
    )
    saver.rows(
        """INSERT INTO resource_tags(workspace_id, resource_id, tag_id, assignment_source)
           VALUES (%s, %s, %s, 'user') RETURNING tag_id""",
        ws, second, tag,
    )  # fmt: skip
    work()
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("succeeded", None)]
    assert len(fake.bodies) == 1
    assert tags_of(saver, first) == [("ai", "user"), ("GitHub", "ai"), ("编程", "ai")]
    assert tags_of(saver, second) == [("ai", "user"), ("GitHub", "ai"), ("编程", "user")]
    assert saver.rows(
        """SELECT rt.resource_id::text, t.name, rt.confidence::text
           FROM resource_tags rt JOIN tags t ON t.id = rt.tag_id
           WHERE rt.workspace_id = %s AND rt.assignment_source = 'ai'
           ORDER BY rt.resource_id = %s, t.normalized_name COLLATE "C\"""",
        ws, second,
    ) == [(first, "GitHub", "0.25"), (first, "编程", "0.8"), (second, "GitHub", "0.25")]  # fmt: skip


def test_a_user_s_tag_of_a_key_the_model_gave_takes_its_place(
    saver: Saver, fake: Recording, work: Callable[[], None]
) -> None:
    """ADR-044 point 3: a resource has no tag from AI of a key its user's tags have, whichever came first."""
    fake.reply_for("intent", reply())
    receipt = saver.save(ACCEPTANCE, **SENT)
    work()
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert tags_of(saver, item["resource_id"]) == [("ai", "user"), ("GitHub", "ai"), ("编程", "ai")]
    saver.save("#编程 https://github.com/xxx/xxx")  # merged into it
    work()
    assert tags_of(saver, item["resource_id"]) == [("ai", "user"), ("GitHub", "ai"), ("编程", "user")]


def test_a_user_s_tag_written_while_the_job_stores_the_model_s_stands_alone(
    saver: Saver,
    fake: Recording,
    engine: Engine,
    live_config: AppConfig,
    live_db: LiveDatabase,
    alone: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two transactions at once: once the model has answered and the job is about to store its tags, a save merging
    into the resource locks its row and writes its user's tag of a key the model gave, a tag the workspace has already
    (pipeline._merge, _tag: a new one would hold the job up on the tag's own row instead), the one key the model gives
    (a key before it would wait on the row for its foreign key, and this one find the user's tag committed); the job's
    write waits for it, then leaves that key out."""
    fake.reply_for("intent", reply(suggested_tags=SUGGESTED[:1]))  # 编程
    receipt = saver.save(ACCEPTANCE, **SENT)
    ingest_only(engine)
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    ws, resource = saver.account.workspace_id, item["resource_id"]
    saver.rows("INSERT INTO tags(workspace_id, name, normalized_name) VALUES (%s, '编程', '编程') RETURNING id", ws)
    storing, merged = threading.Event(), threading.Event()
    store = suggest._store

    def held_back(*args: Any, **kwargs: Any) -> None:  # the job's write-back, begun: the merge comes in now
        storing.set()
        merged.wait(timeout=30)
        store(*args, **kwargs)

    monkeypatch.setattr(suggest, "_store", held_back)
    handlers = {pipeline.INTENT: suggest.handler(live_config, engine, fake=fake)}
    asking = threading.Thread(target=worker.cycle, args=(engine, handlers, timedelta(seconds=30)))
    asking.start()
    assert storing.wait(timeout=30)
    with psycopg.connect(live_db.admin_url) as merging, live_db.admin() as looking:
        merging.execute("SELECT id FROM resources WHERE id = %s FOR UPDATE", (resource,))
        merging.execute(
            """INSERT INTO resource_tags(workspace_id, resource_id, tag_id, assignment_source)
               SELECT %s, %s, id, 'user' FROM tags WHERE workspace_id = %s AND normalized_name = '编程'""",
            (ws, resource, ws),
        )
        merged.set()
        waited = False
        for _ in range(200):  # at most 10 s: the job's write waits on the row, or ends without waiting
            waited = looking.execute(
                """SELECT EXISTS (SELECT 1 FROM pg_stat_activity
                                  WHERE datname = current_database() AND wait_event_type = 'Lock')"""
            ).fetchone() == (True,)
            if waited or not asking.is_alive():
                break
            time.sleep(0.05)
        merging.commit()
    asking.join(timeout=30)
    assert waited and not asking.is_alive()
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("succeeded", None)]
    assert tags_of(saver, resource) == [("ai", "user"), ("编程", "user")]


LINK = "https://e.org/long "
PEM = "-----BEGIN PRIVATE KEY-----\n" + "QUJD" * 16 + "\n-----END PRIVATE KEY-----"


# The inputs below whose one link the fetcher refuses before it sends anything (ADR-047, the test double as it does,
# ADR-050 point 7): the item made, its page not had. Every other input's items each end succeeded, with no warning.
BLOCKED = [("needs_action", ["FETCH_BLOCKED"])]
REFUSED: dict[str, list[tuple[str, list[str]]]] = {
    "看看 https://example.org:70000/doc": BLOCKED,  # a port out of range
    "看看 https://example.123/doc": BLOCKED,  # a host that ends in a number and is no IPv4 address
    "看看 https://example.org:8443/doc": BLOCKED,  # not https's default port
    "看看 https://[fe80::1%25eth0]/doc": BLOCKED,  # an IPv6 zone
    "看看 https://[v1.example]/doc": BLOCKED,  # an IPvFuture
    "看看 https://[2001:db8::1]/doc": BLOCKED,  # a documentation address: not public
}


@pytest.mark.parametrize(
    ("text", "asked"),
    [
        (LINK + "长" * (300 - len(LINK)), True),  # a short input: 300 characters (contracts/enums.json)
        (LINK + "长" * (301 - len(LINK)), False),  # a long one: looked at for private keys only
        (LINK + "\n".join("行" * 5), True),  # 5 lines
        (LINK + "\n".join("行" * 6), False),
        (LINK + "联系 name@example.com", False),  # a weak signal (an email address): the save goes on, no model
        (LINK + "看看", True),
        (LINK + "长" * 300 + "\n" + PEM, False),  # a long text with a private key: saved, never sent
        (LINK + "看看" + "\n" * 300, False),  # short as docs/32 counts it (no blank line), over 300 as written
        ("https://e.org/f?sig=abc 文件", False),  # a signed link (links.SIGNED)
        ("https://e.org/cb#access_token=abc 回调", False),  # a key's field, in the fragment too
        ("https://hooks.slack.com/services/T0/B0/abc 通知", False),  # a bot webhook: its path is its credential
        ("https://hooks.slack.com./services/T0/B0/abc 通知", False),  # the same host with the DNS root's dot
        ("https://open.feishu.cn/document/abc 文档", True),  # a webhook's host, not its path: documentation
        ("https://e.org/f?q=token 搜索", True),  # "token" as a value names no field
        # a URL in another's query: a redirect's target, as written or escaped once
        ("https://r.example/go?u=https://hooks.slack.com/services/T0/B0/abc 看看", False),
        ("https://r.example/go?u=https%3A%2F%2Fhooks.slack.com%2Fservices%2FT0%2FB0%2Fabc 看看", False),
        ("[https://example.com](https://example.net) 看看", True),  # a label that is a URL ends at "]("
        # a Markdown link's label that is a URL: not the link the save reads (its target is), yet sent with the text
        ("[https://hooks.slack.com/services/T0/B0/abc](https://e.org/) 通知", False),
        ("[https://e.org/f?sig=abc](https://e.org/) 文件", False),
        ("[https://e.org/x](https://e.org/y) 看看", True),  # its control
        # Markdown links side by side: each target ends where the save reads it to (R3-02)
        ("[主页](https://example.org)[文档](https://example.net) 看看", True),
        ("[主页](https://example.org)[通知](https://hooks.slack.com/services/T0/B0/abc) 看看", False),
        # a webhook a browser opens, though the save reads no link in it (R3-01)
        ("通知 https:\\\\hooks.slack.com\\services\\T0\\B0\\abc", False),
        ("通知 https:/hooks.slack.com/services/T0/B0/abc", False),
        ("通知 https://discord.com/x/../api/webhooks/1/abc", False),
        ("只收 https: 开头的 https://e.org/x", True),  # a scheme with nothing after it is no URL
        ("看看 https://example.org:70000/doc", False),  # no host a browser reaches (R4-01)
        ("看看 https://example.123/doc", False),
        ("看看 https://example.org:8443/doc", True),  # their control
        ("看看 https://[fe80::1%25eth0]/doc", False),  # in brackets, no IPv6 address a browser takes (R5-01)
        ("看看 https://[v1.example]/doc", False),
        ("看看 https://[2001:db8::1]/doc", True),  # their control
        # HTML markup or a character reference: what a browser or a Markdown renderer reads is not the text as
        # written, so it is not checked whole and not asked about (re-check 1); a signature or not alike
        ('<a href="https://e.org/f?a=1&amp;signature=abc">文件</a>', False),
        ('<a href="https://e.org/f?a=1&amp;page=2">文件</a>', False),
        ('<a href="https://e.org/f?a=1 b&signature=abc">文件</a>', False),  # a tag, no reference
        ("[x](https://e.org/f?a=1&amp;signature=abc) 看看", False),  # a reference, no tag: a renderer reads it
        ("看看 [x](https://example.org/f?a=1&amp;amp;sig=demo)", False),
        ("看看 https://e&#127;x.org/doc", False),  # a numeric one
        ("看看 <!-- 注释 --> https://e.org/x", False),  # a comment
        ('<![CDATA[x> <a title="m"> ]]> https://e.org/x', False),
        ("x<y 时 https://e.org/x", False),  # read as a tag: the rule errs on the side of not asking
        ("<x-card.v2>指南</x-card.v2> https://e.org/x", False),  # a tag whatever its name holds (re-check 2)
        ("版权 &copy 2026 https://e.org/x", False),  # a name HTML5 takes without its semicolon
        ("看看 https://e.org/?lang=zh&region=cn", False),  # &reg in it, as HTML reads it: not asked
        ("<zz:a\u0007b> https://e.org/x", False),  # no autolink with an ASCII control in it (re-check 3)
        ("看看 <https://e.org/a\u00a0?sig=abc>", False),  # an autolink's target checked whole, past its U+00A0
        ("<https://e.org/x> 看看", True),  # their controls: a Markdown autolink is no tag
        ("看看 <https://e.org/a\u00a0b>", True),  # U+00A0 an autolink holds
        ("看看 <https://e.org/r?next=https://e.org/read\u00a0?sig=abc>", False),  # a link nested in it too (re-check 4)
        ("看看 <https://e.org/r?next=https://e.org/read\u00a0?page=2>", True),
        ("看看 <https://e.org/r?u=https://>", True),  # a scheme alone is no URL
        # in the target unescaped once, within its own bounds: unescaped whole, %20 ends the autolink (re-check 5)
        ("看看 <https://e.org/a%20b?next=https%3A%2F%2Fe.org%2Fread%C2%A0%3Fsig%3Dabc>", False),
        ("看看 <https://e.org/a%20b?next=https%3A%2F%2Fe.org%2Fread%C2%A0%3Fpage%3D2>", True),
        ("看看 <https://e.org/x%23\u00a0?sig=abc>", False),  # and as written: unescaped, the field is the fragment's
        ("看看 <https://e.org/manual/%253Fsn%253Dchapter>", True),  # unescaped once, %3F is no query (slice 4 R1-01)
        # an autolink only the text unescaped once holds, past a U+00A0 written as it is (slice 4 R2-02)
        ("看看 %3Chttps://e.org/r?next=https://e.org/read\u00a0?sig=abc%3E", False),
        ("看看 %3Chttps://e.org/r?next=https://e.org/read\u00a0?page=2%3E", True),
        ("[x](https://e.org/f?a=1&b=2) 看看", True),  # an ampersand that starts no reference
        ("a < b 时 https://e.org/x", True),
        ("C 代码 p=&buffer; https://e.org/x", True),  # a name HTML5 has not: text
        ("AT&T https://e.org/x", True),
    ],
)
def test_only_a_short_input_with_no_sensitive_signal_is_asked_about(
    saver: Saver, engine: Engine, text: str, asked: bool, stages: Stages
) -> None:
    """The one input docs/32 checks whole (ADR-044 point 3): the save is made either way."""
    receipt = saver.save(text)
    handlers = stages(engine)  # the intent job, if any, waits
    while worker.cycle(engine, handlers, timedelta(seconds=30)):
        pass
    items = saver.status(receipt["ingestion_id"])["items"]
    assert items and all(item["resource_id"] for item in items)  # each made
    shown = [(item["status"], item["warnings"]) for item in items]
    assert shown == REFUSED.get(text, [("succeeded", [])] * len(items))
    assert len(intent_jobs(saver, receipt["ingestion_id"])) == (1 if asked else 0)


@pytest.mark.parametrize(
    ("link", "credentialed"),
    [
        ("https://e.org/f?sig=abc", True),
        ("https://e.org/f?x=1&X-Amz-Signature=abc", True),
        ("https://e.org/f?api_key=abc", True),
        ("https://e.org/f?%74oken=abc", True),  # the field's name unescaped
        ("https://e.org/cb#access_token=abc", True),
        ("https://u@e.org/x", True),  # user information
        ("https://[e.org/x", True),  # no URL to read: taken as one
        ("https://hooks.slack.com/services/T0/B0/abc", True),
        ("https://HOOKS.Slack.com./services/T0/B0/abc", True),
        ("https://api.telegram.org/bot123:abc/sendMessage", True),
        ("https://oapi.dingtalk.com/robot/send?x=1", True),
        ("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc", True),
        ("https://open.feishu.cn/open-apis/bot/v2/hook/abc", True),
        ("https://open.larksuite.com/open-apis/bot/v2/hook/abc", True),
        ("https://discord.com/api/webhooks/1/abc", True),
        ("https://discordapp.com/api/webhooks/1/abc", True),
        # as a browser opens it (R3-01): slashes or backslashes after the scheme, none too; dot segments, escaped or
        # not, resolved; and as written; a subdomain, a versioned API, any case
        ("https:///hooks.slack.com/services/T0/B0/abc", True),
        ("https:\\\\hooks.slack.com\\services\\T0\\B0\\abc", True),
        ("https:hooks.slack.com/services/T0/B0/abc", True),
        ("https://discord.com/x/../api/webhooks/1/abc", True),
        ("https://discord.com/x/%2E%2e/api/webhooks/1/abc", True),
        ("https://discord.com/api\\webhooks\\1\\abc", True),
        ("https://discord.com/api/webhooks/1/abc/../../..", True),  # as written: resolved, it is /api/
        ("https://discord.com/api/x/../webhooks/abc/..", True),  # a last ".." leaves its directory: /api/webhooks/
        ("https://ptb.discord.com/api/v10/webhooks/1/abc", True),
        ("https://discord.com/API/Webhooks/1/abc", True),
        ("https://?a=1", True),  # no host a browser reaches: taken as one (R4-01 for the rest)
        ("https://example.org:70000/doc", True),  # a port out of range
        ("https://e.org:8a/doc", True),  # a port that is no number
        ("https://example.123/doc", True),  # ends in a number, and is no IPv4 address
        ("https://1.2.3.4.5/doc", True),
        ("https://08.1/doc", True),  # 08 is no octal number
        ("https://[fe80::1%25eth0]/doc", True),  # in brackets: an IPv6 address with a zone (R5-01)
        ("https://[v1.example]/doc", True),  # an IPvFuture
        ("https://xn--zz.example/doc", True),  # an xn-- label that is no punycode
        ("https:///e.org/x", False),  # their controls: a host as a browser reaches it, documentation paths
        ("https://example.org:8443/doc", False),
        ("https://0x7f.1/doc", False),  # an IPv4 address however written
        ("https://[2001:db8::1]:8443/doc", False),  # an IPv6 address
        ("https://bücher.example/doc", False),
        ("https://discord.com/x/./y/../channels/1", False),
        ("https://discord.com/developers/docs/resources/webhook", False),
        ("https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot", False),
        ("https://open.feishu.cn/document/abc", False),
        ("https://discord.com/channels/1/2", False),
        ("https://slack.com/services/T0/B0/abc", False),  # not the webhooks' host
        ("https://e.org/f?q=token&page=2", False),
        ("https://e.org/f#section", False),
        ("git@github.com:o/r.git", False),
    ],
)
def test_a_link_carries_a_credential_by_its_user_information_fields_or_webhook_path(
    link: str, credentialed: bool
) -> None:
    """ADR-044 point 3: none of these is a signal of detect_secret's own, so the link's rule alone decides."""
    assert pipeline._credentialed(link) is credentialed
    assert detect_secret(f"{link} 看看")["strength"] is None
    assert pipeline._askable(f"{link} 看看") is not credentialed


def test_a_save_without_text_is_asked_nothing() -> None:
    """A save of files alone (asset_ids: refused until a later task takes them) has no text for a model."""
    assert not pipeline._askable("")
    assert pipeline._askable("看看")  # its control
