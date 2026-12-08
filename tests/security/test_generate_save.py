"""A generation about one save (T002, ADR-044 point 3) against the live database, with the fake model as a remote
entry: `generate.step` reads the save's raw request in the snapshot it reads the content in, only while the request
names every resource the save made or merged into and none of its items is without one; and the egress gives the call's
run with its reply (`Reply.run`), where the caller records what it made of the reply."""

import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import timedelta
from typing import Any

import pytest
import test_egress
from conftest import LiveDatabase
from sqlalchemy import Engine
from test_egress import routing, settings
from test_egress_settlement import add_entry
from test_ingestions_api import Saver
from test_intent_tags_api import saver

from app import pipeline, worker
from app.ai import generate, outbound
from app.ai.fake import Fake
from app.config import AppConfig

engine, remote_allowed = test_egress.engine, test_egress.remote_allowed  # fixtures
__all__ = ["saver"]  # a fixture too
ASKED = {"messages": [{"role": "user", "content": "x"}], "max_tokens": 64}


@pytest.fixture
def fake(saver: Saver, live_db: LiveDatabase, remote_allowed: None) -> Fake:
    """The fake as the saver's workspace's remote model for public content."""
    settings(live_db, saver.account)
    routing(live_db, saver.account, generation_public=add_entry(live_db, saver.account, "remote", ""))
    return Fake()


def made(saver: Saver, engine: Engine, text: str, **fields: Any) -> tuple[uuid.UUID, list[uuid.UUID]]:
    """A save, its ingest job run: the save and the resources its items made, in their order."""
    receipt = saver.save(text, **fields)
    while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
        pass
    items = saver.status(receipt["ingestion_id"])["items"]
    return uuid.UUID(receipt["ingestion_id"]), [uuid.UUID(i["resource_id"]) for i in items if i["resource_id"]]


def ask(
    engine: Engine, config: AppConfig, saver: Saver, fake: Fake, ids: Sequence[uuid.UUID], save: uuid.UUID | None
) -> tuple[object, list[Sequence[generate.Content]]]:
    """One generation over `ids` about `save`: what step gives, and the contents each body was made of."""
    given: list[Sequence[generate.Content]] = []

    def prompts() -> Callable[[Sequence[generate.Content]], Mapping[str, Any]]:
        def prompt(contents: Sequence[generate.Content]) -> Mapping[str, Any]:
            given.append(contents)
            return ASKED

        return prompt

    request = generate.Request("intent", "intent-v3", ids, prompts, ingestion_id=save)
    ws, user = saver.account.workspace_id, saver.account.user_id
    return generate.step(engine, config, ws, user, request, lease=None, fake=fake), given


def test_a_request_naming_every_resource_of_a_save_is_made_of_it_too(
    saver: Saver, fake: Fake, engine: Engine, live_config: AppConfig
) -> None:
    text = "https://e.org/x https://e.org/y 两篇"
    save, ids = made(saver, engine, text, command="web", hints={"type_hint": "article"})
    got, given = ask(engine, live_config, saver, fake, ids, save)
    assert isinstance(got, outbound.Reply) and got.status == 200
    (contents,) = given
    assert [c.id for c in contents] == ids
    assert {c.saved for c in contents} == {generate.Saved(text, "article", None)}  # no command: audit only
    assert saver.rows("SELECT purpose, provider_config_id IS NOT NULL FROM ai_runs WHERE id = %s", got.run) == [
        ("intent", True)
    ]  # the call's own run


def test_a_request_without_a_save_is_made_of_its_resources_alone(
    saver: Saver, fake: Fake, engine: Engine, live_config: AppConfig
) -> None:
    _, ids = made(saver, engine, "https://e.org/z 一篇")
    got, given = ask(engine, live_config, saver, fake, ids, None)
    assert isinstance(got, outbound.Reply)
    (contents,) = given
    assert [c.saved for c in contents] == [None]


def test_a_request_naming_some_of_a_save_s_resources_is_not_made(
    saver: Saver, fake: Fake, engine: Engine, live_config: AppConfig
) -> None:
    """Its text holds the link of the resource left out, which routing never saw (save_changed)."""
    save, ids = made(saver, engine, "https://e.org/a https://e.org/b 两篇")
    for named in (ids[:1], ids[1:]):
        assert ask(engine, live_config, saver, fake, named, save) == (generate.Skipped("save_changed"), [])
    assert fake.calls == []
    assert isinstance(ask(engine, live_config, saver, fake, ids, save)[0], outbound.Reply)  # every one: made


def test_a_save_with_an_item_not_made_is_not_made_of(
    saver: Saver, fake: Fake, engine: Engine, live_config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An item whose resource the database refuses: the save's text holds a link no resource stands for."""
    real, bad = pipeline._resource, "https://e.org/bad"

    def refused(raw: dict[str, Any], link: str | None, around: str) -> dict[str, Any]:
        out = real(raw, link, around)
        return out | {"subtype": "memo"} if link == bad else out  # no link's resource is a memo: the CHECK refuses

    monkeypatch.setattr(pipeline, "_resource", refused)
    save, ids = made(saver, engine, f"{bad} https://e.org/good 两条")
    assert len(ids) == 1
    assert ask(engine, live_config, saver, fake, ids, save) == (generate.Skipped("save_changed"), [])
    assert fake.calls == []


def test_a_save_without_text_is_not_made_of(saver: Saver, fake: Fake, engine: Engine, live_config: AppConfig) -> None:
    """Generated content may come without input text: there is no save's text to make a request of."""
    content = {"title": "笔记", "markdown": "# 笔记", "producer": "configured-model", "source_resource_ids": []}
    receipt = saver.post({"source_kind": "ai_generated", "client": "web", "generated_content": content})
    assert receipt.status_code == 202, receipt.text
    while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
        pass
    (item,) = saver.status(receipt.json()["ingestion_id"])["items"]
    save, ids = uuid.UUID(receipt.json()["ingestion_id"]), [uuid.UUID(item["resource_id"])]
    with saver.db.admin() as su:  # its policy lets it go out (an article that cites nothing takes the one asked for)
        su.execute("UPDATE resources SET ai_policy = 'remote_allowed' WHERE id = %s", (ids[0],))
    assert ask(engine, live_config, saver, fake, ids, save) == (generate.Skipped("save_changed"), [])
    assert isinstance(ask(engine, live_config, saver, fake, ids, None)[0], outbound.Reply)  # its control: no save
