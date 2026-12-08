"""The intent job (T002, ADR-044 point 3) against the live database, with the fake model as a remote entry: a save with
text whose every item was made asks the model for suggested tags, sending the prompt and the fields the server settles
and nothing else, and stores what a reply that is the contract's and keeps those fields suggests, as tags from AI with
their confidence, apart from the user's; any other reply is asked once more, then dropped."""

import json
import logging
import uuid
from collections.abc import Callable, Iterator, Mapping
from datetime import timedelta
from typing import Any

import pytest
import test_egress
from conftest import ROOT, LiveDatabase
from sqlalchemy import Engine
from test_ai_settings_api import add_connector
from test_egress import entry, routing, settings
from test_egress_settlement import add_entry
from test_ingestions_api import Saver
from test_intent_tags_api import ACCEPTANCE, saver, tags_of

from app import pipeline, worker
from app.ai import adapter, generate, suggest
from app.ai.fake import Fake, Request
from app.config import AppConfig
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

    def receive(
        self, entry: uuid.UUID, purpose: str, role: str, model: str, body: Mapping[str, Any], prices: adapter.Prices
    ) -> Request:
        self.bodies.append(body)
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
def work(engine: Engine, live_config: AppConfig, fake: Recording) -> Iterator[Callable[[], None]]:
    """Runs the worker's pipeline and intent handlers until no job is left to take."""
    handlers = {**pipeline.HANDLERS, pipeline.INTENT: suggest.handler(live_config, engine, fake=fake)}

    def run() -> None:
        while worker.cycle(engine, handlers, timedelta(seconds=30)):
            pass

    yield run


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
    assert fake.bodies == [  # the prompt and the settled fields: nothing else of the save or its resource
        {
            "model": "fake-m",
            "messages": [
                {"role": "system", "content": (ROOT / "prompts/intent.md").read_text(encoding="utf-8")},
                {"role": "user", "content": given},
            ],
            "max_tokens": len(given.encode("utf-8")) + suggest.OUTPUT_ROOM,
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
    ) == [("intent", "intent-v3", job_id, uuid.UUID(item["resource_id"]), True)]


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
    with caplog.at_level(logging.WARNING, logger=suggest.log.name):
        work()
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("failed", suggest.INVALID_OUTPUT)]
    assert len(fake.bodies) == suggest.TRIES == 2 and fake.bodies[0] == fake.bodies[1]
    (item,) = saver.status(receipt["ingestion_id"])["items"]
    assert tags_of(saver, item["resource_id"]) == [("ai", "user")]
    assert "intent reply discarded" in caplog.text and "编程" not in caplog.text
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


def test_a_save_with_an_item_not_made_gets_no_suggested_tags(
    saver: Saver, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its text holds a link routing never saw (ADR-044 point 3): an item whose resource the database refuses. No job
    is queued (a request about it is made of no save either: test_generate_save.py)."""
    made, bad = pipeline._resource, "https://e.org/bad"

    def refused(raw: dict[str, Any], link: str | None, around: str) -> dict[str, Any]:
        out = made(raw, link, around)
        return out | {"subtype": "memo"} if link == bad else out  # no link's resource is a memo: the CHECK refuses

    monkeypatch.setattr(pipeline, "_resource", refused)
    receipt = saver.save(f"{bad} https://e.org/good 两条")
    while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
        pass
    items = saver.status(receipt["ingestion_id"])["items"]
    assert [item["status"] for item in items] == ["failed", "succeeded"]
    assert intent_jobs(saver, receipt["ingestion_id"]) == []


def test_a_model_that_answers_no_has_the_job_tried_again(
    saver: Saver, live_db: LiveDatabase, live_config: AppConfig, engine: Engine, remote_allowed: None
) -> None:
    settings(live_db, saver.account)
    down = add_entry(live_db, saver.account, "remote", "", model="fake-down")
    routing(live_db, saver.account, generation_public=down)
    receipt = saver.save(ACCEPTANCE, **SENT)
    handlers = {**pipeline.HANDLERS, pipeline.INTENT: suggest.handler(live_config, engine, fake=Fake())}
    while worker.cycle(engine, handlers, timedelta(seconds=30)):
        pass
    assert [row[1:] for row in intent_jobs(saver, receipt["ingestion_id"])] == [("retry_wait", "http_status")]


LINK = "https://e.org/long "
PEM = "-----BEGIN PRIVATE KEY-----\n" + "QUJD" * 16 + "\n-----END PRIVATE KEY-----"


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
    ],
)
def test_only_a_short_input_with_no_sensitive_signal_is_asked_about(
    saver: Saver, engine: Engine, text: str, asked: bool
) -> None:
    """The one input docs/32 checks whole (ADR-044 point 3): the save is made either way."""
    receipt = saver.save(text)
    while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
        pass
    assert [item["status"] for item in saver.status(receipt["ingestion_id"])["items"]] == ["succeeded"]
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
