"""If-Match: a write that names a revision other than the current one is 412 and changes nothing (T020).

The replace route is mounted only in these tests (ADR-024: accepted through test routes; the real updateResource
412 belongs to T009). It follows the pattern real replace and delete operations use: read the revision under the
row lock it updates with, check If-Match, raise the revision in the same transaction.
"""

import threading
import time
import uuid
from collections.abc import Iterator
from typing import Annotated, Any

import pytest
from conftest import Account, Contract, LiveDatabase, browser, sign_in, writes
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from app import precondition
from app.auth import AuthContext, authenticated_transaction, policy
from app.config import AppConfig
from app.errors import not_found
from app.main import create_app

REPLACE = policy("testReplaceReminder", scopes=("reminder:write",))


class Content(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str


def precondition_app(config: AppConfig) -> FastAPI:
    app = create_app(config)

    @app.put("/__test__/reminders/{reminder_id}")
    def replace(
        reminder_id: uuid.UUID,
        body: Content,
        if_match: Annotated[str, Depends(precondition.if_match)],
        ctx: Annotated[AuthContext, Depends(authenticated_transaction(REPLACE), scope="function")],
    ) -> dict[str, int]:
        where = {"ws": ctx.principal.workspace_id, "id": reminder_id}
        current = ctx.conn.execute(
            text("SELECT revision FROM reminders WHERE workspace_id = :ws AND id = :id FOR NO KEY UPDATE"), where
        ).scalar_one_or_none()
        if current is None:
            raise not_found()
        precondition.require(if_match, current)
        revision: int = ctx.conn.execute(
            text(
                """UPDATE reminders SET content = :content, revision = revision + 1, updated_at = now()
                   WHERE workspace_id = :ws AND id = :id RETURNING revision"""
            ),
            {**where, "content": body.content},
        ).scalar_one()
        return {"revision": revision}

    return app


@pytest.fixture
def app(live_config: AppConfig) -> Iterator[FastAPI]:
    built = precondition_app(live_config)
    yield built
    built.state.engine.dispose()


def signed_in(app: FastAPI, account: Account) -> tuple[TestClient, dict[str, str]]:
    client = browser(app)
    return client, writes(sign_in(client, account))


def reminder(live_db: LiveDatabase, account: Account) -> uuid.UUID:
    with live_db.admin() as su:
        row = su.execute(
            """INSERT INTO reminders(workspace_id, user_id, content, remind_at, timezone, parse_method)
               VALUES (%s, %s, 'first', now() + interval '1 day', 'Asia/Shanghai', 'explicit') RETURNING id""",
            (account.workspace_id, account.user_id),
        ).fetchone()
    assert row
    return row[0]  # type: ignore[no-any-return]


def stored(live_db: LiveDatabase, reminder_id: uuid.UUID) -> tuple[str, int]:
    with live_db.admin() as su:
        row = su.execute("SELECT content, revision FROM reminders WHERE id = %s", (reminder_id,)).fetchone()
    assert row
    return row[0], row[1]


def test_a_write_naming_the_current_revision_passes_and_raises_it(
    app: FastAPI, live_db: LiveDatabase, make_account: Any
) -> None:
    account = make_account()
    reminder_id = reminder(live_db, account)
    client, headers = signed_in(app, account)
    response = client.put(
        f"/__test__/reminders/{reminder_id}", json={"content": "second"}, headers={**headers, "If-Match": '"1"'}
    )
    assert (response.status_code, response.json()) == (200, {"revision": 2})
    assert stored(live_db, reminder_id) == ("second", 2)


@pytest.mark.parametrize("if_match", ['"1"', "1", '"3"', "*", 'W/"2"', '"2", "1"'])
def test_a_write_naming_another_revision_is_412_and_changes_nothing(
    app: FastAPI, live_db: LiveDatabase, make_account: Any, contract: Contract, if_match: str
) -> None:
    account = make_account()
    reminder_id = reminder(live_db, account)
    client, headers = signed_in(app, account)
    path = f"/__test__/reminders/{reminder_id}"
    first = client.put(path, json={"content": "second"}, headers={**headers, "If-Match": "1"})
    assert first.status_code == 200  # the revision is 2 now
    stale = client.put(path, json={"content": "lost"}, headers={**headers, "If-Match": if_match})
    assert stale.status_code == 412
    body = stale.json()
    contract.validator(contract.schema("Error")).validate(body)
    assert (body["error"]["code"], body["error"]["retryable"], body["error"]["details"]) == (
        "precondition_failed",
        False,
        {},
    )
    assert stored(live_db, reminder_id) == ("second", 2)


@pytest.mark.parametrize("lines", [['"1"', '"1"'], ['"1"', '"2"'], ["1", "1"]])
def test_if_match_sent_twice_is_a_list_and_never_matches(
    app: FastAPI, live_db: LiveDatabase, make_account: Any, lines: list[str]
) -> None:
    account = make_account()
    reminder_id = reminder(live_db, account)
    client, headers = signed_in(app, account)
    response = client.put(
        f"/__test__/reminders/{reminder_id}",
        json={"content": "second"},
        headers=[*headers.items(), *(("If-Match", line) for line in lines)],
    )
    assert (response.status_code, response.json()["error"]["code"]) == (412, "precondition_failed")
    assert stored(live_db, reminder_id) == ("first", 1)


def test_of_two_writes_naming_the_same_revision_exactly_one_passes(
    app: FastAPI, live_db: LiveDatabase, make_account: Any
) -> None:
    account = make_account()
    reminder_id = reminder(live_db, account)
    results: dict[str, int] = {}

    def write(content: str) -> None:
        client, headers = signed_in(app, account)
        response = client.put(
            f"/__test__/reminders/{reminder_id}", json={"content": content}, headers={**headers, "If-Match": '"1"'}
        )
        results[content] = response.status_code

    with live_db.admin() as holder:  # both writes queue behind this lock, having read nothing yet
        holder.autocommit = False
        holder.execute("SELECT 1 FROM reminders WHERE id = %s FOR UPDATE", (reminder_id,))
        writers = [threading.Thread(target=write, args=(content,)) for content in ("a", "b")]
        for writer in writers:
            writer.start()
        deadline = time.monotonic() + 10
        with live_db.admin() as su:
            while su.execute(  # the second queues behind the first's tuple lock, so count every waiter
                "SELECT count(*) FROM pg_stat_activity"
                " WHERE datname = current_database() AND cardinality(pg_blocking_pids(pid)) > 0"
            ).fetchone() != (2,):
                assert time.monotonic() < deadline, "the two writes did not both wait for the row"
                time.sleep(0.02)
        holder.rollback()
    for writer in writers:
        writer.join(10)
    assert sorted(results.values()) == [200, 412]
    winner = next(content for content, status in results.items() if status == 200)
    assert stored(live_db, reminder_id) == (winner, 2)


def test_without_if_match_the_write_is_refused_and_another_workspace_sees_404(
    app: FastAPI, live_db: LiveDatabase, make_account: Any
) -> None:
    owner, stranger = make_account(), make_account()
    reminder_id = reminder(live_db, owner)
    client, headers = signed_in(app, owner)
    missing = client.put(f"/__test__/reminders/{reminder_id}", json={"content": "x"}, headers=headers)
    empty = client.put(f"/__test__/reminders/{reminder_id}", json={"content": "x"}, headers={**headers, "If-Match": ""})
    for refused in (missing, empty):
        assert refused.status_code == 422
        assert refused.json()["error"]["details"] == {"fields": ["header.if-match"]}
    other, other_headers = signed_in(app, stranger)
    elsewhere = other.put(
        f"/__test__/reminders/{reminder_id}", json={"content": "x"}, headers={**other_headers, "If-Match": "1"}
    )
    assert (elsewhere.status_code, elsewhere.json()["error"]["code"]) == (404, "not_found")
    assert stored(live_db, reminder_id) == ("first", 1)
