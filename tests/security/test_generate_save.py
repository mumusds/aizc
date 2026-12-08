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
from sqlalchemy import Engine, event, text
from test_ai_settings_api import add_connector
from test_egress import entry, routing, settings
from test_egress_settlement import add_entry
from test_ingestions_api import Saver
from test_intent_tags_api import saver

from app import pipeline, worker
from app.ai import generate, outbound
from app.ai.fake import Fake
from app.config import AppConfig
from app.db import set_context

engine, remote_allowed = test_egress.engine, test_egress.remote_allowed  # fixtures
__all__ = ["saver"]  # a fixture too
ASKED = {"messages": [{"role": "user", "content": "x"}], "max_tokens": 64}
BOOL = 16  # PostgreSQL's boolean type (pg_type.oid)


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


def read(engine: Engine, saver: Saver, save: uuid.UUID, ids: Sequence[uuid.UUID]) -> list[Any]:
    """What the query that reads a save's text gives for a request naming `ids` (R1-01: no row unless it is for it)."""
    with engine.begin() as conn:
        set_context(conn, workspace_id=saver.account.workspace_id, user_id=saver.account.user_id)
        args = {"ws": saver.account.workspace_id, "id": save, "ids": list(ids)}
        return [tuple(row) for row in conn.execute(text(generate.READ_SAVE), args)]


def save_queries(engine: Engine) -> tuple[list[tuple[str, list[tuple[str, int]]]], Callable[[], None]]:
    """Each query of a save run on the engine (one reading `ingestions g`): which one, and its columns' names and type
    codes; with what stops the recording."""
    seen: list[tuple[str, list[tuple[str, int]]]] = []

    def record(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if "FROM ingestions g" in statement:  # as the driver got it: its parameters in its own style
            which = "SAVE_HOLDS" if statement.startswith("SELECT EXISTS (SELECT 1") else statement
            seen.append((which, [(column.name, column.type_code) for column in cursor.description or ()]))

    event.listen(engine, "after_cursor_execute", record)
    return seen, lambda: event.remove(engine, "after_cursor_execute", record)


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
    for named in (ids[:1], ids[1:], [*ids, uuid.uuid4()]):
        assert read(engine, saver, save, named) == []  # nothing of its text is read
    assert fake.calls == []
    assert read(engine, saver, save, ids) == [("https://e.org/a https://e.org/b 两篇", None, None)]
    assert isinstance(ask(engine, live_config, saver, fake, ids, save)[0], outbound.Reply)  # every one: made


def test_a_request_about_a_save_naming_no_resource_is_not_made(
    saver: Saver, fake: Fake, engine: Engine, live_config: AppConfig
) -> None:
    """R3-01: none is not every resource the save made; without a save, a request naming none is the caller's error."""
    save, _ = made(saver, engine, "https://e.org/n 一篇")
    assert ask(engine, live_config, saver, fake, [], save) == (generate.Skipped("save_changed"), [])
    assert fake.calls == []
    with pytest.raises(ValueError, match="at least one resource"):
        ask(engine, live_config, saver, fake, [], None)


def holds(engine: Engine, saver: Saver, save: uuid.UUID, ids: Sequence[uuid.UUID]) -> bool:
    """What the check read before routing gives for a request naming `ids` about `save`."""
    with engine.begin() as conn:
        set_context(conn, workspace_id=saver.account.workspace_id, user_id=saver.account.user_id)
        args = {"ws": saver.account.workspace_id, "id": save, "ids": list(ids)}
        return bool(conn.execute(text(generate.SAVE_HOLDS), args).scalar_one())


def test_a_save_with_no_item_is_read_for_no_request(saver: Saver, engine: Engine) -> None:
    """R4-01: the queries hold the checks themselves, a request naming none included. A save with no item (its items
    taken away before its job ran) is every resource it made of none: still, neither query takes it."""
    save = uuid.UUID(saver.save("https://e.org/q 一篇")["ingestion_id"])
    with saver.db.admin() as su:
        su.execute("DELETE FROM ingestion_items WHERE ingestion_id = %s", (save,))
    assert (holds(engine, saver, save, []), read(engine, saver, save, [])) == (False, [])


def test_two_saves_of_one_resource_are_each_read_for_their_own_request(
    saver: Saver, fake: Fake, engine: Engine, live_config: AppConfig
) -> None:
    """R4-02: the same link saved twice, the second merged into the resource the first made: a request about each save
    is made of that save's text and hints, not the other's; another save of the workspace, of another resource, is
    neither's."""
    made(saver, engine, "https://e.org/another 别的")
    first, ids = made(saver, engine, "https://e.org/twice 第一次", hints={"type_hint": "article"})
    second, again = made(saver, engine, "https://e.org/twice 第二次", hints={"type_hint": "website"})
    assert again == ids  # merged
    with saver.db.admin() as su:  # merged across types (article, then website), its policy was made local_only
        su.execute("UPDATE resources SET ai_policy = 'remote_allowed' WHERE id = %s", (ids[0],))
    for save, words, hint in ((first, "第一次", "article"), (second, "第二次", "website")):
        got, given = ask(engine, live_config, saver, fake, ids, save)
        assert isinstance(got, outbound.Reply)
        assert [c.saved for c in given[0]] == [generate.Saved(f"https://e.org/twice {words}", hint, None)]


def test_a_request_naming_some_of_a_save_s_resources_waits_for_no_connector(
    saver: Saver, live_db: LiveDatabase, fake: Fake, engine: Engine, live_config: AppConfig
) -> None:
    """R1-02: the slot holds a connector's entry. Every resource of the save: the call waits for it; some of them: the
    save's text is not for it, nothing waits (save_changed), so the job is not blocked for good."""
    lan = entry(live_db, saver.account, "connector", "", connector=add_connector(live_db, saver.account))
    routing(live_db, saver.account, generation_public=lan)
    save, ids = made(saver, engine, "https://e.org/c https://e.org/d 两篇")
    seen, stop = save_queries(engine)
    try:
        assert ask(engine, live_config, saver, fake, ids, save) == (generate.Waiting(lan), [])
    finally:
        stop()
    assert seen == [("SAVE_HOLDS", [("exists", BOOL)])]  # nothing of the save's text before it waits (R3-02)
    for named in (ids[:1], ids[1:]):
        assert ask(engine, live_config, saver, fake, named, save) == (generate.Skipped("save_changed"), [])
    assert fake.calls == []


def test_a_request_naming_some_of_a_save_s_resources_is_not_taken_for_one_without_a_model(
    saver: Saver, live_db: LiveDatabase, fake: Fake, engine: Engine, live_config: AppConfig
) -> None:
    """R2-02: the slot is empty. Some of the save's resources: save_changed, not the empty slot's reason; every one of
    them: the slot's reason (its control)."""
    routing(live_db, saver.account, generation_public=None)
    save, ids = made(saver, engine, "https://e.org/e https://e.org/f 两篇")
    for named in (ids[:1], ids[1:]):
        assert ask(engine, live_config, saver, fake, named, save) == (generate.Skipped("save_changed"), [])
    got, given = ask(engine, live_config, saver, fake, ids, save)
    assert isinstance(got, generate.Skipped) and got.reason != "save_changed" and given == []
    assert fake.calls == []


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
    assert read(engine, saver, save, ids) == []
    assert fake.calls == []


@pytest.mark.parametrize("written", [{}, {"input_text": ""}], ids=["none", "empty"])
def test_a_save_without_text_is_not_made_of(
    saver: Saver, live_db: LiveDatabase, fake: Fake, engine: Engine, live_config: AppConfig, written: dict[str, str]
) -> None:
    """Generated content may come without input text, or with an empty one (R1-03): there is no save's text to make a
    request of, and none to wait for a connector with either (R2-01)."""
    content = {"title": "笔记", "markdown": "# 笔记", "producer": "configured-model", "source_resource_ids": []}
    receipt = saver.post({"source_kind": "ai_generated", "client": "web", "generated_content": content, **written})
    assert receipt.status_code == 202, receipt.text
    while worker.cycle(engine, pipeline.HANDLERS, timedelta(seconds=30)):
        pass
    (item,) = saver.status(receipt.json()["ingestion_id"])["items"]
    save, ids = uuid.UUID(receipt.json()["ingestion_id"]), [uuid.UUID(item["resource_id"])]
    with saver.db.admin() as su:  # its policy lets it go out (an article that cites nothing takes the one asked for)
        su.execute("UPDATE resources SET ai_policy = 'remote_allowed' WHERE id = %s", (ids[0],))
    assert ask(engine, live_config, saver, fake, ids, save) == (generate.Skipped("save_changed"), [])
    assert fake.calls == []
    assert isinstance(ask(engine, live_config, saver, fake, ids, None)[0], outbound.Reply)  # its control: no save
    lan = entry(live_db, saver.account, "connector", "", connector=add_connector(live_db, saver.account))
    routing(live_db, saver.account, generation_public=lan)
    assert ask(engine, live_config, saver, fake, ids, save) == (generate.Skipped("save_changed"), [])
    assert ask(engine, live_config, saver, fake, ids, None) == (generate.Waiting(lan), [])  # its control
