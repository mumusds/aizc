"""Object storage (ADR-048): content-addressed files per workspace, rows in the caller's transaction, checked reads.
Runs as the runtime role, so row-level security applies as in production."""

import hashlib
import os
import stat
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

import pytest
from conftest import Account, LiveDatabase
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import OperationalError

from app import storage
from app.config import AppConfig
from app.db import create_db_engine, set_context

Session = Callable[[Account], AbstractContextManager[Connection]]


@pytest.fixture(scope="module")
def engine(live_db: LiveDatabase) -> Iterator[Engine]:
    made = create_db_engine(live_db.app_url, pool_size=4)
    yield made
    made.dispose()


@pytest.fixture
def config(live_config: AppConfig, tmp_path: Path) -> AppConfig:
    root = tmp_path / "objects"
    root.mkdir(mode=0o700)
    return live_config.model_copy(update={"object_store_path": root})


@pytest.fixture
def session(engine: Engine) -> Session:
    @contextmanager
    def open_(account: Account) -> Iterator[Connection]:
        with engine.begin() as conn:
            set_context(conn, workspace_id=account.workspace_id, user_id=account.user_id)
            yield conn

    return open_


def row(session: Session, account: Account, artifact: uuid.UUID) -> tuple[str, str, int, str, object]:
    with session(account) as conn:
        found = conn.execute(
            text("SELECT object_key, sha256, size_bytes, state, deleted_at FROM artifacts WHERE id = :id"),
            {"id": artifact},
        ).one()
    return found.object_key, found.sha256, found.size_bytes, found.state, found.deleted_at


def test_bytes_are_stored_once_per_workspace_under_their_hash_and_read_back(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    account = make_account()
    data = b"<html>original page</html>"
    digest = hashlib.sha256(data).hexdigest()
    with session(account) as conn:
        first = storage.put(conn, config, account.workspace_id, data, "text/html", "page.html")
    with session(account) as conn:
        again = storage.put(conn, config, account.workspace_id, data, "application/octet-stream")
    assert again == first and (first.sha256, first.size_bytes, first.media_type) == (digest, len(data), "text/html")
    key = f"{account.workspace_id}/{digest[:2]}/{digest}"
    assert row(session, account, first.id) == (key, digest, len(data), "available", None)
    assert config.object_store_path is not None
    path = config.object_store_path / key
    assert path.read_bytes() == data
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert {stat.S_IMODE(d.stat().st_mode) for d in (path.parent, path.parent.parent)} == {0o700}
    assert [p.name for p in path.parent.iterdir()] == [digest]  # no temporary file left behind
    with session(account) as conn:
        assert storage.read(conn, config, account.workspace_id, first.id) == (first, data)


def test_workspaces_never_share_a_copy_or_read_each_other_s(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    one, other = make_account(), make_account()
    data = b"same bytes in two workspaces"
    with session(one) as conn:
        mine = storage.put(conn, config, one.workspace_id, data, "text/plain")
    with session(other) as conn:
        theirs = storage.put(conn, config, other.workspace_id, data, "text/plain")
    assert mine.id != theirs.id
    assert config.object_store_path is not None
    assert {p.name for p in config.object_store_path.iterdir()} == {str(one.workspace_id), str(other.workspace_id)}
    with session(other) as conn, pytest.raises(storage.NotAvailable):  # row-level security hides the other row
        storage.read(conn, config, other.workspace_id, mine.id)
    with session(other) as conn, pytest.raises(storage.NotAvailable):  # naming the other workspace does not help
        storage.read(conn, config, one.workspace_id, mine.id)
    with session(other) as conn:  # control: its own copy reads
        assert storage.read(conn, config, other.workspace_id, theirs.id)[1] == data


def test_changed_bytes_on_disk_are_never_read_as_the_artifact_and_a_put_repairs_them(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    account = make_account()
    data = b"immutable original"
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, data, "text/plain")
    assert config.object_store_path is not None
    path = config.object_store_path / storage.object_key(account.workspace_id, stored.sha256)
    for changed in (b"immutable originaL", b"immutable original plus", b""):
        path.write_bytes(changed)
        with session(account) as conn, pytest.raises(storage.Corrupt):
            storage.read(conn, config, account.workspace_id, stored.id)
    with session(account) as conn:  # changed bytes are replaced by the put of the same content
        assert storage.put(conn, config, account.workspace_id, data, "text/plain") == stored
    assert path.read_bytes() == data
    path.unlink()
    with session(account) as conn, pytest.raises(storage.Corrupt):
        storage.read(conn, config, account.workspace_id, stored.id)
    with session(account) as conn:  # and so are missing ones
        assert storage.put(conn, config, account.workspace_id, data, "text/plain") == stored
    with session(account) as conn:
        assert storage.read(conn, config, account.workspace_id, stored.id)[1] == data


def test_a_put_holds_its_row_until_its_transaction_ends(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    """A collector that removes the file of a deleted row under the row's lock waits for a put that is bringing the
    row back, so it never removes the file from under it."""
    account = make_account()
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, b"locked", "text/plain")
    lock = text("SELECT id FROM artifacts WHERE id = :id FOR UPDATE NOWAIT")
    with session(account) as conn:
        storage.put(conn, config, account.workspace_id, b"locked", "text/plain")
        with session(account) as collector, pytest.raises(OperationalError, match="lock"):
            collector.execute(lock, {"id": stored.id})
    with session(account) as collector:  # control: once the put's transaction ends, the row is free
        assert collector.execute(lock, {"id": stored.id}).scalar_one() == stored.id


def test_a_link_planted_at_a_key_is_not_followed(
    config: AppConfig, session: Session, make_account: Callable[..., Account], tmp_path: Path
) -> None:
    account = make_account()
    data = b"page"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.write_bytes(data)
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, data, "text/plain")
    assert config.object_store_path is not None
    path = config.object_store_path / storage.object_key(account.workspace_id, stored.sha256)
    path.unlink()
    path.symlink_to(elsewhere)
    with session(account) as conn, pytest.raises(storage.StorageUnavailable):
        storage.read(conn, config, account.workspace_id, stored.id)
    with session(account) as conn:  # put replaces the link with the file itself, and leaves the target alone
        storage.put(conn, config, account.workspace_id, data, "text/plain")
    assert not path.is_symlink() and path.read_bytes() == data
    assert elsewhere.read_bytes() == data


def test_a_deleted_artifact_saved_again_is_available_and_a_quarantined_one_is_refused(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    account = make_account()
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, b"deleted once", "text/plain")
        conn.execute(
            text("UPDATE artifacts SET state = 'deleted', deleted_at = now() WHERE id = :id"), {"id": stored.id}
        )
    with session(account) as conn, pytest.raises(storage.NotAvailable):
        storage.read(conn, config, account.workspace_id, stored.id)
    with session(account) as conn:
        assert storage.put(conn, config, account.workspace_id, b"deleted once", "text/plain") == stored
    assert row(session, account, stored.id)[3:] == ("available", None)
    with session(account) as conn:
        bad = storage.put(conn, config, account.workspace_id, b"flagged", "text/plain")
        conn.execute(text("UPDATE artifacts SET state = 'quarantined' WHERE id = :id"), {"id": bad.id})
    assert config.object_store_path is not None
    (config.object_store_path / storage.object_key(account.workspace_id, bad.sha256)).unlink()
    with session(account) as conn, pytest.raises(storage.Quarantined):
        storage.put(conn, config, account.workspace_id, b"flagged", "text/plain")
    assert not (config.object_store_path / storage.object_key(account.workspace_id, bad.sha256)).exists()
    with session(account) as conn, pytest.raises(storage.NotAvailable):
        storage.read(conn, config, account.workspace_id, bad.id)


def test_without_a_store_nothing_is_written(
    live_config: AppConfig, session: Session, make_account: Callable[..., Account], tmp_path: Path
) -> None:
    account = make_account()
    assert live_config.object_store_path is None
    with session(account) as conn, pytest.raises(storage.StorageUnavailable):
        storage.put(conn, live_config, account.workspace_id, b"x", "text/plain")
    missing = live_config.model_copy(update={"object_store_path": tmp_path / "not-made"})
    with pytest.raises(storage.StorageUnavailable), session(account) as conn:  # the root is the deployment's
        storage.put(conn, missing, account.workspace_id, b"x", "text/plain")
    assert not (tmp_path / "not-made").exists()
    with session(account) as conn:
        assert conn.execute(text("SELECT count(*) FROM artifacts")).scalar_one() == 0


def test_puts_of_the_same_content_at_the_same_time_make_one_row(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    account = make_account()
    data = os.urandom(64 * 1024)
    ids: list[uuid.UUID] = []
    start = threading.Barrier(8)

    def save() -> None:
        start.wait()
        with session(account) as conn:
            ids.append(storage.put(conn, config, account.workspace_id, data, "application/octet-stream").id)

    threads = [threading.Thread(target=save) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(ids) == 8 and len(set(ids)) == 1
    with session(account) as conn:
        assert conn.execute(text("SELECT count(*) FROM artifacts")).scalar_one() == 1
        assert storage.read(conn, config, account.workspace_id, ids[0])[1] == data
