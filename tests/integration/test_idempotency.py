"""The idempotency layer, through routes mounted only in these tests (T020; ADR-024: no concrete operation).

The routes create real reminders, import sessions and vault items the way their operations will: the key and the
body's hash go on the created record, inside the request's transaction, under row-level security. createIngestion's
receipt is T001's to accept.
"""

import secrets
import threading
import uuid
from collections.abc import Iterator
from typing import Annotated, Any, Literal, cast

import psycopg
import pytest
from conftest import Account, Contract, LiveDatabase, browser, sign_in, writes
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Connection, text

from app import idempotency
from app.auth import AuthContext, authenticated_transaction, policy
from app.config import AppConfig
from app.db import set_context
from app.main import create_app
from app.security.passwords import hash_password

CREATE_REMINDER = policy("testCreateReminder", scopes=("reminder:write",))
CREATE_IMPORT = policy("testCreateImport", scopes=("import:write",))
CREATE_VAULT_ITEM = policy("testCreateVaultItem", scopes=("vault:write",))


class Reminder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str
    timezone: str = "Asia/Shanghai"


class Import(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_type: Literal["link_list", "folder"] = "link_list"
    root_label: str = ""


class VaultItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ciphertext: str  # hex, as the real VaultItemWrite carries bytes


def idempotency_app(config: AppConfig) -> FastAPI:
    app = create_app(config)

    @app.post("/__test__/reminders")
    def create_reminder(
        body: Reminder,
        key: Annotated[str, Depends(idempotency.key_header())],
        ctx: Annotated[AuthContext, Depends(authenticated_transaction(CREATE_REMINDER), scope="function")],
    ) -> dict[str, Any]:
        p = ctx.principal

        def create(digest: str) -> uuid.UUID:
            new: uuid.UUID = ctx.conn.execute(
                text(
                    """INSERT INTO reminders(workspace_id, user_id, content, remind_at, timezone, parse_method,
                                             idempotency_key, payload_hash)
                       VALUES (:ws, :user, :content, now() + interval '1 day', :tz, 'explicit', :key, :hash)
                       RETURNING id"""
                ),
                {"ws": p.workspace_id, "user": p.user_id, "content": body.content, "tz": body.timezone}
                | {"key": key, "hash": digest},
            ).scalar_one()
            return new

        made = idempotency.create_once(
            ctx.conn, idempotency.REMINDER, workspace_id=p.workspace_id, key=key, body=body.model_dump(), create=create
        )
        return {"id": str(made.id), "replayed": made.replayed}

    @app.post("/__test__/imports")
    def create_import(
        body: Import,
        key: Annotated[str, Depends(idempotency.key_header(min_length=8, max_length=200))],
        ctx: Annotated[AuthContext, Depends(authenticated_transaction(CREATE_IMPORT), scope="function")],
    ) -> dict[str, Any]:
        p = ctx.principal

        def create(digest: str) -> uuid.UUID:
            new: uuid.UUID = ctx.conn.execute(
                text(
                    """INSERT INTO import_sessions(workspace_id, source_type, root_label, created_by,
                                                   idempotency_key, payload_hash)
                       VALUES (:ws, :type, :label, :user, :key, :hash) RETURNING id"""
                ),
                {"ws": p.workspace_id, "type": body.source_type, "label": body.root_label, "user": p.user_id}
                | {"key": key, "hash": digest},
            ).scalar_one()
            return new

        made = idempotency.create_once(
            ctx.conn, idempotency.IMPORT, workspace_id=p.workspace_id, key=key, body=body.model_dump(), create=create
        )
        return {"id": str(made.id), "replayed": made.replayed}

    @app.post("/__test__/vault-items")
    def create_vault_item(
        body: VaultItem,
        key: Annotated[str, Depends(idempotency.key_header(min_length=8, max_length=200))],
        ctx: Annotated[AuthContext, Depends(authenticated_transaction(CREATE_VAULT_ITEM), scope="function")],
    ) -> dict[str, Any]:
        p = ctx.principal

        def create(digest: str) -> uuid.UUID:  # two rows: the secret's resource, then the item
            resource = ctx.conn.execute(
                text(
                    """INSERT INTO resources(workspace_id, type, title, source_kind, ai_policy)
                       VALUES (:ws, 'secret', 'secret', 'manual', 'disabled') RETURNING id"""
                ),
                {"ws": p.workspace_id},
            ).scalar_one()
            new: uuid.UUID = ctx.conn.execute(
                text(
                    """INSERT INTO vault_items(workspace_id, resource_id, owner_user_id, key_version, ciphertext,
                                               nonce, sealed_dek, idempotency_key, payload_hash)
                       VALUES (:ws, :resource, :user, 1, :ciphertext, :nonce, :dek, :key, :hash) RETURNING id"""
                ),
                {"ws": p.workspace_id, "resource": resource, "user": p.user_id}
                | {"ciphertext": bytes.fromhex(body.ciphertext), "nonce": b"n" * 12, "dek": b"d" * 80}
                | {"key": key, "hash": digest},
            ).scalar_one()
            return new

        made = idempotency.create_once(
            ctx.conn,
            idempotency.VAULT_ITEM,
            workspace_id=p.workspace_id,
            owner_id=p.user_id,
            key=key,
            body=body.model_dump(),
            create=create,
        )
        return {"id": str(made.id), "replayed": made.replayed}

    return app


@pytest.fixture
def app(live_config: AppConfig) -> Iterator[FastAPI]:
    built = idempotency_app(live_config)
    yield built
    built.state.engine.dispose()


def signed_in(app: FastAPI, account: Account) -> tuple[TestClient, dict[str, str]]:
    client = browser(app)
    return client, writes(sign_in(client, account))


def post(client: TestClient, headers: dict[str, str], path: str, key: str, body: dict[str, Any]) -> Any:
    return client.post(path, json=body, headers={**headers, "Idempotency-Key": key})


def count(live_db: LiveDatabase, table: str, workspace_id: uuid.UUID) -> int:
    with live_db.admin() as su:
        row = su.execute(f"SELECT count(*) FROM {table} WHERE workspace_id = %s", (workspace_id,)).fetchone()  # noqa: S608
    assert row
    return int(row[0])


def member_of(live_db: LiveDatabase, workspace_id: uuid.UUID) -> Account:
    """A second user of an existing workspace, with a vault key of its own."""
    username, password = f"member-{uuid.uuid4().hex[:8]}", secrets.token_urlsafe(18)
    with live_db.admin() as su:
        user = su.execute(
            "INSERT INTO users(username, password_hash) VALUES (%s, %s) RETURNING id",
            (username, hash_password(password)),
        ).fetchone()
        assert user
        su.execute("INSERT INTO memberships VALUES (%s, %s, 'member')", (workspace_id, user[0]))
    account = Account(user_id=user[0], workspace_id=workspace_id, username=username, password=password)
    vault_key(live_db, account)
    return account


def vault_key(live_db: LiveDatabase, account: Account) -> None:
    with live_db.admin() as su:
        su.execute(
            """INSERT INTO user_keys(workspace_id, owner_user_id, key_version, public_key, wrapped_private_key,
                                     recovery_wrapped_private_key, kdf)
               VALUES (%s, %s, 1, %s, %s, %s, '{"alg": "argon2id", "salt": "s", "opslimit": 3, "memlimit": 1}')""",
            (account.workspace_id, account.user_id, b"p" * 32, b"w", b"r"),
        )


def test_the_same_key_and_body_create_once_and_return_the_same_record(
    app: FastAPI, live_db: LiveDatabase, make_account: Any
) -> None:
    account = make_account()
    client, headers = signed_in(app, account)
    first = post(client, headers, "/__test__/reminders", "k-1", {"content": "call", "timezone": "Asia/Shanghai"})
    again = post(client, headers, "/__test__/reminders", "k-1", {"timezone": "Asia/Shanghai", "content": "call"})
    defaulted = post(client, headers, "/__test__/reminders", "k-1", {"content": "call"})  # the model's default
    assert first.status_code == again.status_code == defaulted.status_code == 200
    assert first.json() == {"id": first.json()["id"], "replayed": False}
    assert again.json() == defaulted.json() == {"id": first.json()["id"], "replayed": True}
    assert count(live_db, "reminders", account.workspace_id) == 1


def test_the_same_key_with_another_body_is_409_and_writes_nothing(
    app: FastAPI, live_db: LiveDatabase, make_account: Any, contract: Contract
) -> None:
    account = make_account()
    client, headers = signed_in(app, account)
    first = post(client, headers, "/__test__/reminders", "k-2", {"content": "call"})
    other = post(client, headers, "/__test__/reminders", "k-2", {"content": "write"})
    assert other.status_code == 409
    body = other.json()
    contract.validator(contract.schema("Error")).validate(body)
    assert (body["error"]["code"], body["error"]["retryable"]) == ("idempotency_conflict", False)
    assert count(live_db, "reminders", account.workspace_id) == 1
    replay = post(client, headers, "/__test__/reminders", "k-2", {"content": "call"})
    assert replay.json() == {"id": first.json()["id"], "replayed": True}


def test_one_key_used_by_two_operations_creates_a_record_in_each(
    app: FastAPI, live_db: LiveDatabase, make_account: Any
) -> None:
    account = make_account()
    client, headers = signed_in(app, account)
    reminder = post(client, headers, "/__test__/reminders", "shared-key", {"content": "call"})
    imported = post(client, headers, "/__test__/imports", "shared-key", {"root_label": "call"})
    assert reminder.json()["replayed"] is False and imported.json()["replayed"] is False
    assert count(live_db, "reminders", account.workspace_id) == 1
    assert count(live_db, "import_sessions", account.workspace_id) == 1


def test_vault_keys_are_per_owner(app: FastAPI, live_db: LiveDatabase, make_account: Any) -> None:
    owner = make_account()
    vault_key(live_db, owner)
    colleague = member_of(live_db, owner.workspace_id)
    mine, my_headers = signed_in(app, owner)
    theirs, their_headers = signed_in(app, colleague)
    a = post(mine, my_headers, "/__test__/vault-items", "vault-key-1", {"ciphertext": "aa" * 17})
    b = post(theirs, their_headers, "/__test__/vault-items", "vault-key-1", {"ciphertext": "bb" * 17})
    assert a.json()["replayed"] is False and b.json()["replayed"] is False and a.json()["id"] != b.json()["id"]
    again = post(mine, my_headers, "/__test__/vault-items", "vault-key-1", {"ciphertext": "aa" * 17})
    assert again.json() == {"id": a.json()["id"], "replayed": True}
    conflict = post(mine, my_headers, "/__test__/vault-items", "vault-key-1", {"ciphertext": "cc" * 17})
    assert conflict.status_code == 409
    assert count(live_db, "vault_items", owner.workspace_id) == 2
    assert count(live_db, "resources", owner.workspace_id) == 2  # a replay or a conflict leaves no extra resource


def test_two_workspaces_use_one_key_independently(app: FastAPI, live_db: LiveDatabase, make_account: Any) -> None:
    ids = []
    for account in (make_account(), make_account()):
        client, headers = signed_in(app, account)
        made = post(client, headers, "/__test__/reminders", "k-3", {"content": "call"})
        assert made.json()["replayed"] is False
        ids.append(made.json()["id"])
    assert ids[0] != ids[1]


def test_a_deleted_record_frees_its_key(app: FastAPI, live_db: LiveDatabase, make_account: Any) -> None:
    account = make_account()
    client, headers = signed_in(app, account)
    first = post(client, headers, "/__test__/reminders", "k-4", {"content": "call"})
    with live_db.admin() as su:
        su.execute("DELETE FROM reminders WHERE id = %s", (first.json()["id"],))
    again = post(client, headers, "/__test__/reminders", "k-4", {"content": "write"})
    assert again.json()["replayed"] is False and again.json()["id"] != first.json()["id"]


@pytest.mark.parametrize(
    ("path", "key"),
    [
        ("/__test__/reminders", ""),
        ("/__test__/reminders", "k" * 129),
        ("/__test__/imports", "short"),
        ("/__test__/imports", "k" * 129),  # the operation allows 200; the column holds 128
    ],
)
def test_a_key_outside_the_limits_is_refused(
    app: FastAPI, live_db: LiveDatabase, make_account: Any, path: str, key: str
) -> None:
    account = make_account()
    client, headers = signed_in(app, account)
    refused = post(client, headers, path, key, {})
    assert refused.status_code == 422
    assert refused.json()["error"]["details"] == {"fields": ["header.idempotency-key"]}


def test_a_key_sent_twice_or_not_at_all_is_refused(app: FastAPI, live_db: LiveDatabase, make_account: Any) -> None:
    account = make_account()
    client, headers = signed_in(app, account)
    twice = client.post(
        "/__test__/reminders",
        json={"content": "call"},
        headers=[*headers.items(), ("Idempotency-Key", "k-5"), ("Idempotency-Key", "k-6")],
    )
    missing = client.post("/__test__/reminders", json={"content": "call"}, headers=headers)
    assert twice.status_code == missing.status_code == 422
    assert count(live_db, "reminders", account.workspace_id) == 0


@pytest.mark.parametrize("same_body", [True, False])
def test_concurrent_requests_with_one_key(
    app: FastAPI, live_db: LiveDatabase, make_account: Any, same_body: bool
) -> None:
    account = make_account()
    results: list[Any] = []
    start = threading.Barrier(2)

    def send(content: str) -> None:
        client, headers = signed_in(app, account)
        start.wait()
        results.append(post(client, headers, "/__test__/reminders", "k-race", {"content": content}))

    contents = ("call", "call") if same_body else ("call", "write")
    senders = [threading.Thread(target=send, args=(content,)) for content in contents]
    for sender in senders:
        sender.start()
    for sender in senders:
        sender.join(20)
    assert count(live_db, "reminders", account.workspace_id) == 1
    statuses = sorted(response.status_code for response in results)
    if same_body:
        assert statuses == [200, 200]
        assert len({response.json()["id"] for response in results}) == 1
    else:
        assert statuses == [200, 409]


def test_each_operations_constraint_is_the_unique_key_in_the_schema(live_db: LiveDatabase) -> None:
    with live_db.admin() as su:
        for operation in idempotency.OPERATIONS:
            row = su.execute(
                """SELECT pg_get_constraintdef(c.oid) FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid
                   WHERE t.relname = %s AND c.conname = %s AND c.contype = 'u'""",
                (operation.table, operation.constraint),
            ).fetchone()
            assert row, operation
            owner = "owner_user_id, " if operation.per_owner else ""
            assert row[0] == f"UNIQUE (workspace_id, {owner}idempotency_key)"


def test_a_replay_keeps_its_record_from_being_deleted_until_it_commits(
    app: FastAPI, live_db: LiveDatabase, make_account: Any
) -> None:
    account = make_account()
    client, headers = signed_in(app, account)
    first = post(client, headers, "/__test__/reminders", "k-7", {"content": "call"})
    with app.state.engine.connect() as conn, conn.begin():
        set_context(conn, workspace_id=account.workspace_id, user_id=account.user_id)
        replay = idempotency.create_once(
            conn,
            idempotency.REMINDER,
            workspace_id=account.workspace_id,
            key="k-7",
            body={"content": "call", "timezone": "Asia/Shanghai"},
            create=lambda digest: pytest.fail("a replay creates nothing"),
        )
        assert (str(replay.id), replay.replayed) == (first.json()["id"], True)
        with live_db.admin() as su, pytest.raises(psycopg.errors.LockNotAvailable):  # it must wait for the replay
            su.execute("SET lock_timeout = '200ms'")
            su.execute("DELETE FROM reminders WHERE id = %s", (replay.id,))


@pytest.mark.parametrize(("operation", "owner"), [(idempotency.VAULT_ITEM, None), (idempotency.REMINDER, uuid.uuid4())])
def test_an_owner_is_given_exactly_for_the_operations_scoped_by_owner(
    operation: idempotency.Operation, owner: uuid.UUID | None
) -> None:
    with pytest.raises(ValueError, match=operation.table):
        idempotency.create_once(
            cast(Connection, None),  # refused before it is used
            operation,
            workspace_id=uuid.uuid4(),
            owner_id=owner,
            key="k",
            body={},
            create=lambda digest: pytest.fail("not created"),
        )
