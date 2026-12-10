"""Object storage (ADR-048): content-addressed files per workspace, rows in the caller's transaction, checked reads.
Runs as the runtime role, so row-level security applies as in production."""

import errno
import hashlib
import os
import socket
import stat
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Any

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
    files = [
        (config.object_store_path / storage.object_key(ws, mine.sha256)).stat()
        for ws in (one.workspace_id, other.workspace_id)
    ]
    assert (files[0].st_dev, files[0].st_ino) != (files[1].st_dev, files[1].st_ino)  # two files, not two links
    assert [info.st_nlink for info in files] == [1, 1]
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
    path.write_bytes(b"immutable originaL")  # the same size: only the hash tells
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


def test_a_put_holds_its_row_before_it_touches_the_store_and_until_its_transaction_ends(
    config: AppConfig, session: Session, make_account: Callable[..., Account], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A collector removes the file of a deleted row under the row's lock. A put bringing the row back holds that lock
    from before its first step on disk to its commit, so the collector can never remove the file from under it."""
    account = make_account()
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, b"locked", "text/plain")
        conn.execute(
            text("UPDATE artifacts SET state = 'deleted', deleted_at = now() WHERE id = :id"), {"id": stored.id}
        )
    assert config.object_store_path is not None
    (config.object_store_path / storage.object_key(account.workspace_id, stored.sha256)).unlink()  # collected
    lock = text("SELECT id FROM artifacts WHERE id = :id FOR UPDATE NOWAIT")

    def collector_can_lock() -> bool:
        try:
            with session(account) as collector:
                collector.execute(lock, {"id": stored.id})
        except OperationalError as error:
            assert "lock" in str(error)
            return False
        return True

    seen: list[bool] = []
    real = storage._directories

    @contextmanager
    def directories(*args: Any, **kwargs: Any) -> Iterator[tuple[int, ...]]:
        seen.append(collector_can_lock())  # the put's first step on disk
        with real(*args, **kwargs) as chain:
            yield chain

    monkeypatch.setattr(storage, "_directories", directories)
    with session(account) as conn:
        assert storage.put(conn, config, account.workspace_id, b"locked", "text/plain") == stored
        assert seen == [False]
        assert not collector_can_lock()  # after put returns, until the commit
    assert collector_can_lock()  # control: once the put's transaction ends, the row is free
    with session(account) as conn:
        assert storage.read(conn, config, account.workspace_id, stored.id)[1] == b"locked"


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
    with session(account) as conn, pytest.raises(storage.Corrupt):
        storage.read(conn, config, account.workspace_id, stored.id)
    with session(account) as conn:  # put replaces the link with the file itself, and leaves the target alone
        storage.put(conn, config, account.workspace_id, data, "text/plain")
    assert not path.is_symlink() and path.read_bytes() == data
    assert elsewhere.read_bytes() == data


@pytest.mark.parametrize("level", ["workspace", "shard"])
def test_a_link_in_place_of_a_directory_leads_nowhere(
    level: str, config: AppConfig, session: Session, make_account: Callable[..., Account], tmp_path: Path
) -> None:
    """Nothing outside the store is read, written, created or changed through a directory link."""
    account = make_account()
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, b"inside", "text/plain")
    assert config.object_store_path is not None
    file = config.object_store_path / storage.object_key(account.workspace_id, stored.sha256)
    directory = file.parent if level == "shard" else file.parent.parent
    elsewhere = tmp_path / f"elsewhere-{level}"
    directory.rename(elsewhere)  # what was inside, moved outside the store, with a link to it in its place
    os.chmod(elsewhere, 0o755)  # noqa: S103 - a mode the store must leave alone
    directory.symlink_to(elsewhere)
    before = sorted((p.relative_to(elsewhere), p.stat().st_mode) for p in elsewhere.rglob("*"))
    with session(account) as conn, pytest.raises(storage.Corrupt):  # the bytes are there, behind the link
        storage.read(conn, config, account.workspace_id, stored.id)
    # through the workspace's link goes any content; through a shard's, the content whose hash names that shard
    for data in (b"inside", b"new content") if level == "workspace" else (b"inside",):
        with session(account) as conn, pytest.raises(storage.StorageUnavailable):
            storage.put(conn, config, account.workspace_id, data, "text/plain")
    assert sorted((p.relative_to(elsewhere), p.stat().st_mode) for p in elsewhere.rglob("*")) == before
    assert stat.S_IMODE(elsewhere.stat().st_mode) == 0o755
    directory.unlink()  # control: with a real directory back in place, the put stores it again
    with session(account) as conn:
        assert storage.put(conn, config, account.workspace_id, b"inside", "text/plain") == stored
    with session(account) as conn:
        assert storage.read(conn, config, account.workspace_id, stored.id)[1] == b"inside"


def test_a_key_that_is_not_its_workspace_s_is_never_read(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    """A row whose key names another place (another workspace's copy, a path of its own) is corrupt, even when the
    bytes there are exactly the row's."""
    one, other = make_account(), make_account()
    data = b"the same bytes"
    with session(one) as conn:
        theirs = storage.put(conn, config, one.workspace_id, data, "text/plain")
    with session(other) as conn:
        mine = storage.put(conn, config, other.workspace_id, data, "text/plain")
    with session(other) as conn:
        assert storage.read(conn, config, other.workspace_id, mine.id)[1] == data  # control
    assert config.object_store_path is not None
    for key in (storage.object_key(one.workspace_id, theirs.sha256), str(config.object_store_path / "x"), "../x"):
        with session(other) as conn:
            conn.execute(text("UPDATE artifacts SET object_key = :key WHERE id = :id"), {"key": key, "id": mine.id})
        with session(other) as conn, pytest.raises(storage.Corrupt):
            storage.read(conn, config, other.workspace_id, mine.id)


def test_a_failed_put_leaves_nothing_in_a_transaction_that_goes_on(
    live_config: AppConfig, session: Session, make_account: Callable[..., Account], tmp_path: Path
) -> None:
    account = make_account()
    missing = live_config.model_copy(update={"object_store_path": tmp_path / "not-made"})
    with session(account) as conn:
        with pytest.raises(storage.StorageUnavailable):
            storage.put(conn, missing, account.workspace_id, b"x", "text/plain")
        conn.execute(text("SELECT 1"))  # the caller goes on, and commits
    with session(account) as conn:
        assert conn.execute(text("SELECT count(*) FROM artifacts")).scalar_one() == 0


def test_a_failed_put_leaves_no_savepoint_that_shadows_the_caller_s_own(
    live_config: AppConfig, config: AppConfig, session: Session, make_account: Callable[..., Account], tmp_path: Path
) -> None:
    account = make_account()
    missing = live_config.model_copy(update={"object_store_path": tmp_path / "not-made"})
    with session(account) as conn:
        conn.execute(text("SAVEPOINT storage_put"))  # the caller's, by the same name
        storage.put(conn, config, account.workspace_id, b"to be undone by the caller", "text/plain")
        with pytest.raises(storage.StorageUnavailable):
            storage.put(conn, missing, account.workspace_id, b"x", "text/plain")
        conn.execute(text("ROLLBACK TO SAVEPOINT storage_put"))  # reaches the caller's savepoint, not one left over
        conn.execute(text("RELEASE SAVEPOINT storage_put"))
        assert conn.execute(text("SELECT count(*) FROM artifacts")).scalar_one() == 0
    with session(account) as conn:
        assert conn.execute(text("SELECT count(*) FROM artifacts")).scalar_one() == 0


def test_a_file_in_place_is_kept_only_if_it_is_the_workspace_s_own_0600_regular_file(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    one, other = make_account(), make_account()
    data = b"bytes kept only when the file is right"
    with session(one) as conn:
        first = storage.put(conn, config, one.workspace_id, data, "text/plain")
    assert config.object_store_path is not None
    theirs = config.object_store_path / storage.object_key(one.workspace_id, first.sha256)
    mine = config.object_store_path / storage.object_key(other.workspace_id, first.sha256)
    mine.parent.mkdir(parents=True)
    os.link(theirs, mine)  # the same inode in two workspaces
    for directory in (mine.parent, mine.parent.parent):
        os.chmod(directory, 0o755)  # noqa: S103 - a mode the store must narrow
    with session(other) as conn:
        storage.put(conn, config, other.workspace_id, data, "text/plain")
    assert mine.stat().st_ino != theirs.stat().st_ino and theirs.stat().st_nlink == mine.stat().st_nlink == 1
    assert {stat.S_IMODE(d.stat().st_mode) for d in (mine.parent, mine.parent.parent)} == {0o700}
    os.chmod(mine, 0o644)
    inode = mine.stat().st_ino
    with session(other) as conn:
        storage.put(conn, config, other.workspace_id, data, "text/plain")
    assert stat.S_IMODE(mine.stat().st_mode) == 0o600 and mine.stat().st_ino != inode
    assert theirs.read_bytes() == mine.read_bytes() == data
    mine.unlink()
    umask = os.umask(0o377)  # a umask that would leave the new file 0400
    try:
        with session(other) as conn:
            storage.put(conn, config, other.workspace_id, data, "text/plain")
    finally:
        os.umask(umask)
    assert stat.S_IMODE(mine.stat().st_mode) == 0o600


def test_modes_that_keep_even_the_owner_out_are_repaired(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    account = make_account()
    data = b"bytes behind narrow modes"
    umask = os.umask(0o777)  # the first directories and the file are made with no permission at all
    try:
        with session(account) as conn:
            stored = storage.put(conn, config, account.workspace_id, data, "text/plain")
    finally:
        os.umask(umask)
    assert config.object_store_path is not None
    file = config.object_store_path / storage.object_key(account.workspace_id, stored.sha256)
    directories = (file.parent, file.parent.parent)
    assert [stat.S_IMODE(path.stat().st_mode) for path in (file, *directories)] == [0o600, 0o700, 0o700]
    file.chmod(0o200)
    for directory in directories:
        directory.chmod(0o300)
    with pytest.raises(PermissionError):  # control: the modes do keep this process, the owner, out
        os.listdir(file.parent.parent)
    with session(account) as conn:
        assert storage.put(conn, config, account.workspace_id, data, "text/plain") == stored
    assert [stat.S_IMODE(path.stat().st_mode) for path in (file, *directories)] == [0o600, 0o700, 0o700]
    with session(account) as conn:
        assert storage.read(conn, config, account.workspace_id, stored.id)[1] == data


def test_a_directory_at_a_key_is_corrupt_for_read_and_unavailable_for_put_and_leaks_no_descriptor(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    account = make_account()
    data = b"a directory took my place"
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, data, "text/plain")
    assert config.object_store_path is not None
    path = config.object_store_path / storage.object_key(account.workspace_id, stored.sha256)
    path.unlink()
    path.mkdir(mode=0o700)
    (path / "inside").write_bytes(b"left alone")
    with session(account) as conn:
        before = len(os.listdir("/proc/self/fd"))
        for _ in range(20):
            with pytest.raises(storage.Corrupt):
                storage.read(conn, config, account.workspace_id, stored.id)
            with pytest.raises(storage.StorageUnavailable):
                storage.put(conn, config, account.workspace_id, data, "text/plain")
        assert len(os.listdir("/proc/self/fd")) - before < 20
    assert (path / "inside").read_bytes() == b"left alone"
    assert [p.name for p in path.parent.iterdir()] == [stored.sha256]  # no temporary file left behind


def test_a_row_whose_size_is_not_its_file_s_is_corrupt_without_reading_the_file(
    config: AppConfig, session: Session, make_account: Callable[..., Account], monkeypatch: pytest.MonkeyPatch
) -> None:
    account = make_account()
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, b"small", "text/plain")
    assert config.object_store_path is not None
    inode = (config.object_store_path / storage.object_key(account.workspace_id, stored.sha256)).stat().st_ino
    reads: list[int] = []
    real = os.read

    def read(fd: int, n: int) -> bytes:
        if os.fstat(fd).st_ino == inode:
            reads.append(n)
        return real(fd, n)

    monkeypatch.setattr(os, "read", read)
    for size in (2**63 - 1, 6, 4):  # the largest bigint once made the read itself fail
        with session(account) as conn:
            conn.execute(
                text("UPDATE artifacts SET size_bytes = :size WHERE id = :id"), {"size": size, "id": stored.id}
            )
        with session(account) as conn, pytest.raises(storage.Corrupt):
            storage.read(conn, config, account.workspace_id, stored.id)
    assert reads == []
    with session(account) as conn:  # control: with its own size, the same file is read
        conn.execute(text("UPDATE artifacts SET size_bytes = 5 WHERE id = :id"), {"id": stored.id})
    with session(account) as conn:
        assert storage.read(conn, config, account.workspace_id, stored.id)[1] == b"small"
    assert reads


def test_a_socket_at_a_key_is_corrupt_for_read_and_replaced_by_put(
    config: AppConfig, session: Session, make_account: Callable[..., Account], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A socket cannot even be opened (ENXIO): what is at a key is looked at before anything is opened."""
    account = make_account()
    data = b"a socket took my place"
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, data, "text/plain")
    assert config.object_store_path is not None
    path = config.object_store_path / storage.object_key(account.workspace_id, stored.sha256)
    path.unlink()
    monkeypatch.chdir(path.parent)  # a socket's path is limited to 108 bytes: bound by its name alone
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(path.name)
        assert stat.S_ISSOCK(path.lstat().st_mode)
        with session(account) as conn, pytest.raises(storage.Corrupt):
            storage.read(conn, config, account.workspace_id, stored.id)
        with session(account) as conn:
            assert storage.put(conn, config, account.workspace_id, data, "text/plain") == stored
    assert stat.S_ISREG(path.lstat().st_mode)
    with session(account) as conn:
        assert storage.read(conn, config, account.workspace_id, stored.id)[1] == data


@pytest.mark.parametrize("data", [b"not a pipe", b""])  # empty: a FIFO's size, 0, matches it
def test_a_fifo_at_a_key_is_neither_waited_on_nor_kept(
    data: bytes, config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    account = make_account()
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, data, "text/plain")
    assert config.object_store_path is not None
    path = config.object_store_path / storage.object_key(account.workspace_id, stored.sha256)
    path.unlink()
    os.mkfifo(path, 0o600)
    outcome: list[object] = []

    def attempt() -> None:
        try:
            with session(account) as conn:
                storage.read(conn, config, account.workspace_id, stored.id)
        except storage.Corrupt as error:
            outcome.append(error)
        with session(account) as conn:
            outcome.append(storage.put(conn, config, account.workspace_id, data, "text/plain"))

    worker = threading.Thread(target=attempt, daemon=True)
    worker.start()
    worker.join(30)  # a blocking open of a FIFO without a writer would never return
    assert not worker.is_alive()
    assert len(outcome) == 2 and isinstance(outcome[0], storage.Corrupt) and outcome[1] == stored
    assert stat.S_ISREG(path.lstat().st_mode) and path.read_bytes() == data


@pytest.mark.parametrize("state", ["deleted", "staged"])
def test_a_row_at_its_key_that_is_not_available_is_brought_back_by_a_put(
    state: str, config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    account = make_account()
    data = b"brought back"
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, data, "text/plain")
        conn.execute(
            text("UPDATE artifacts SET state = :state, deleted_at = CASE WHEN :state = 'deleted' THEN now() END "
                 "WHERE id = :id"),
            {"state": state, "id": stored.id},
        )  # fmt: skip
    with session(account) as conn, pytest.raises(storage.NotAvailable):
        storage.read(conn, config, account.workspace_id, stored.id)
    with session(account) as conn:
        assert storage.put(conn, config, account.workspace_id, data, "text/plain") == stored
    assert row(session, account, stored.id)[3:] == ("available", None)
    with session(account) as conn:
        assert storage.read(conn, config, account.workspace_id, stored.id)[1] == data


def test_a_file_in_place_that_cannot_be_read_back_is_replaced(
    config: AppConfig, session: Session, make_account: Callable[..., Account], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Right size and mode, but its blocks fail to read (EIO): the put that has the bytes replaces it."""
    account = make_account()
    data = b"on a bad block"
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, data, "text/plain")
    assert config.object_store_path is not None
    path = config.object_store_path / storage.object_key(account.workspace_id, stored.sha256)
    bad = path.stat().st_ino
    real = os.read

    def read(fd: int, n: int) -> bytes:
        if os.fstat(fd).st_ino == bad:
            raise OSError(errno.EIO, "Input/output error")
        return real(fd, n)

    monkeypatch.setattr(os, "read", read)
    with session(account) as conn, pytest.raises(storage.StorageUnavailable):  # control: the read does fail
        storage.read(conn, config, account.workspace_id, stored.id)
    with session(account) as conn:
        assert storage.put(conn, config, account.workspace_id, data, "text/plain") == stored
    assert path.stat().st_ino != bad
    with session(account) as conn:
        assert storage.read(conn, config, account.workspace_id, stored.id)[1] == data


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


@pytest.mark.parametrize("state", ["quarantined", "available", "deleted", "staged"])
def test_a_row_of_the_content_under_another_key_refuses_the_content_and_makes_no_second_row(
    state: str, config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    """A row restored with a key written another way: quarantined, its quarantine holds; otherwise it is corrupt,
    since the key is fixed by workspace and hash and put does not guess which row is right."""
    account = make_account()
    data = b"restored under an odd key"
    with session(account) as conn:
        odd = storage.put(conn, config, account.workspace_id, data, "text/plain")
        conn.execute(
            text("UPDATE artifacts SET state = :state, object_key = 'restored/elsewhere' WHERE id = :id"),
            {"state": state, "id": odd.id},
        )
    assert config.object_store_path is not None
    file = config.object_store_path / storage.object_key(account.workspace_id, odd.sha256)
    file.unlink()
    with session(account) as conn, pytest.raises(storage.Quarantined if state == "quarantined" else storage.Corrupt):
        storage.put(conn, config, account.workspace_id, data, "text/plain")
    assert not file.exists()
    with session(account) as conn:
        assert conn.execute(text("SELECT id FROM artifacts")).scalars().all() == [odd.id]


def test_a_row_at_the_key_that_contradicts_the_content_is_corrupt(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    account = make_account()
    with session(account) as conn:
        good = storage.put(conn, config, account.workspace_id, b"other content", "text/plain")
    for change in ("sha256 = repeat('0', 64)", "size_bytes = size_bytes + 1"):
        with session(account) as conn:
            conn.execute(text("SAVEPOINT changed"))
            conn.execute(text(f"UPDATE artifacts SET {change} WHERE id = :id"), {"id": good.id})  # noqa: S608
            with pytest.raises(storage.Corrupt):
                storage.put(conn, config, account.workspace_id, b"other content", "text/plain")
            conn.execute(text("ROLLBACK TO SAVEPOINT changed"))
    with session(account) as conn:  # control: unchanged, the row takes the put
        assert storage.put(conn, config, account.workspace_id, b"other content", "text/plain") == good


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


def test_a_first_put_flushes_the_file_and_every_directory_entry_that_leads_to_it(
    config: AppConfig, session: Session, make_account: Callable[..., Account], monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a crash the file must be found: its bytes, its own entry, and the entries of the two directories this
    put made are all flushed before put returns. A power cut cannot be staged here, so the flushes are recorded."""
    account = make_account()
    flushed: list[int] = []
    real = os.fsync

    def fsync(fd: int) -> None:
        real(fd)
        flushed.append(os.fstat(fd).st_ino)

    monkeypatch.setattr(os, "fsync", fsync)
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, b"durable", "text/plain")
    assert config.object_store_path is not None
    file = config.object_store_path / storage.object_key(account.workspace_id, stored.sha256)
    leading = [file, file.parent, file.parent.parent, config.object_store_path]
    assert {path.stat().st_ino for path in leading} <= set(flushed)
    flushed.clear()  # a put that finds the file in place flushes it and the entries again: a crash may have come
    with session(account) as conn:  # between, or the file came another way and is only in the page cache
        storage.put(conn, config, account.workspace_id, b"durable", "text/plain")
    inodes = [path.stat().st_ino for path in leading]
    assert [inode for inode in flushed if inode in inodes] == inodes


def test_a_temporary_file_that_does_not_read_back_as_the_content_never_takes_the_key(
    config: AppConfig, session: Session, make_account: Callable[..., Account], monkeypatch: pytest.MonkeyPatch
) -> None:
    """docs/06 section 4: flushed, then checked against the hash, then renamed. Bytes changed after the write (here
    at the flush; on a real disk, a fault) are caught before the rename, and the caller's commit keeps no row."""
    account = make_account()
    data = b"the bytes that must arrive"
    digest = hashlib.sha256(data).hexdigest()
    real = os.fsync

    def fsync(fd: int) -> None:
        if os.path.basename(os.readlink(f"/proc/self/fd/{fd}")).startswith(".put-"):
            os.pwrite(fd, b"T", 0)  # the same length, other bytes
        real(fd)

    monkeypatch.setattr(os, "fsync", fsync)
    with session(account) as conn:
        with pytest.raises(storage.StorageUnavailable):
            storage.put(conn, config, account.workspace_id, data, "text/plain")
        conn.execute(text("SELECT 1"))  # the caller goes on, and commits
    with session(account) as conn:
        assert conn.execute(text("SELECT count(*) FROM artifacts")).scalar_one() == 0
    assert config.object_store_path is not None
    shard = (config.object_store_path / storage.object_key(account.workspace_id, digest)).parent
    assert list(shard.iterdir()) == []  # neither the key nor a temporary file
    monkeypatch.setattr(os, "fsync", real)  # control: written as it is, the same put stores it
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, data, "text/plain")
    with session(account) as conn:
        assert storage.read(conn, config, account.workspace_id, stored.id)[1] == data


def test_a_put_takes_the_key_when_a_misplaced_row_moves_off_it_meanwhile(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    """A row of other content sits at the key, so the insert does nothing and locks nothing; a repair moves the row
    to its own key and commits before put locks. Put then inserts again instead of finding no row."""
    account = make_account()
    with session(account) as conn:
        other = storage.put(conn, config, account.workspace_id, b"other content", "text/plain")
    data = b"content whose key was taken"
    key = storage.object_key(account.workspace_id, hashlib.sha256(data).hexdigest())
    with session(account) as conn:
        conn.execute(text("UPDATE artifacts SET object_key = :key WHERE id = :id"), {"key": key, "id": other.id})

    class RepairedMeanwhile:
        def __init__(self, conn: Connection) -> None:
            self.conn, self.repaired = conn, False

        def execute(self, statement: Any, parameters: Any = None) -> Any:
            result = self.conn.execute(statement, parameters)
            if not self.repaired and str(statement).lstrip().startswith("INSERT INTO artifacts"):
                self.repaired = True
                with session(account) as repair:
                    repair.execute(
                        text("UPDATE artifacts SET object_key = :key WHERE id = :id"),
                        {"key": storage.object_key(account.workspace_id, other.sha256), "id": other.id},
                    )
            return result

    with session(account) as conn:
        mine = storage.put(RepairedMeanwhile(conn), config, account.workspace_id, data, "text/plain")
    with session(account) as conn:
        assert storage.read(conn, config, account.workspace_id, mine.id)[1] == data
        assert storage.read(conn, config, account.workspace_id, other.id)[1] == b"other content"
        assert conn.execute(text("SELECT count(*) FROM artifacts")).scalar_one() == 2


def test_a_file_found_in_place_that_cannot_be_flushed_stores_nothing(
    config: AppConfig, session: Session, make_account: Callable[..., Account], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file restored or copied into place with the right bytes is not trusted to be on disk until flushed."""
    account = make_account()
    data = b"restored into place"
    digest = hashlib.sha256(data).hexdigest()
    assert config.object_store_path is not None
    file = config.object_store_path / storage.object_key(account.workspace_id, digest)
    file.parent.mkdir(mode=0o700, parents=True)
    file.parent.parent.chmod(0o700)
    file.write_bytes(data)
    file.chmod(0o600)
    real = os.fsync

    def fsync(fd: int) -> None:
        if os.fstat(fd).st_ino == file.stat().st_ino:
            raise OSError(errno.EIO, "flush failed")
        real(fd)

    monkeypatch.setattr(os, "fsync", fsync)
    with session(account) as conn, pytest.raises(storage.StorageUnavailable):
        storage.put(conn, config, account.workspace_id, data, "text/plain")
    with session(account) as conn:
        assert conn.execute(text("SELECT count(*) FROM artifacts")).scalar_one() == 0
    monkeypatch.setattr(os, "fsync", real)  # control: once the flush works, the file in place is the artifact
    with session(account) as conn:
        stored = storage.put(conn, config, account.workspace_id, data, "text/plain")
    with session(account) as conn:
        assert storage.read(conn, config, account.workspace_id, stored.id)[1] == data


def test_read_keeps_to_the_workspace_it_is_given_even_where_row_level_security_does_not_apply(
    config: AppConfig, live_db: LiveDatabase, session: Session, make_account: Callable[..., Account]
) -> None:
    """A second layer: on a connection that bypasses row-level security (a superuser's), read still finds only the
    named workspace's artifacts."""
    one, other = make_account(), make_account()
    with session(one) as conn:
        theirs = storage.put(conn, config, one.workspace_id, b"one's", "text/plain")
    unchecked = create_db_engine(live_db.admin_url, check_runtime_role=False, pool_size=1)
    try:
        with unchecked.begin() as conn:
            with pytest.raises(storage.NotAvailable):
                storage.read(conn, config, other.workspace_id, theirs.id)
            assert storage.read(conn, config, one.workspace_id, theirs.id)[1] == b"one's"  # control
    finally:
        unchecked.dispose()


def kept_as(session: Session, account: Account, artifact: uuid.UUID) -> tuple[str, object, str, str | None]:
    with session(account) as conn:
        found = conn.execute(
            text("SELECT state, deleted_at, media_type, original_filename FROM artifacts WHERE id = :id"),
            {"id": artifact},
        ).one()
    return found.state, found.deleted_at, found.media_type, found.original_filename


def test_an_upload_is_stored_staged_and_is_no_available_original_yet(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    """ADR-083 point 1: an upload's bytes are stored as any content is, under their hash, its row staged until a save
    takes it; nothing reads it as an original meanwhile."""
    account = make_account()
    data = b"%PDF-1.7 an upload"
    with session(account) as conn:
        stored = storage.stage(conn, config, account.workspace_id, data, "application/pdf", "scan.pdf")
    assert (stored.sha256, stored.size_bytes, stored.media_type) == (
        hashlib.sha256(data).hexdigest(),
        len(data),
        "application/pdf",
    )
    assert kept_as(session, account, stored.id) == ("staged", None, "application/pdf", "scan.pdf")
    assert config.object_store_path is not None
    assert (config.object_store_path / storage.object_key(account.workspace_id, stored.sha256)).read_bytes() == data
    with session(account) as conn, pytest.raises(storage.NotAvailable):
        storage.read(conn, config, account.workspace_id, stored.id)


def test_an_upload_of_content_deleted_is_the_same_row_staged_with_this_upload_s_type_and_name(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    account = make_account()
    data = b"# the same bytes"
    with session(account) as conn:
        first = storage.stage(conn, config, account.workspace_id, data, "text/plain", "first.txt")
        conn.execute(
            text("UPDATE artifacts SET state = 'deleted', deleted_at = now() WHERE id = :id"), {"id": first.id}
        )
    with session(account) as conn:
        again = storage.stage(conn, config, account.workspace_id, data, "text/markdown", "second.md")
    assert (again.id, again.media_type) == (first.id, "text/markdown")
    assert kept_as(session, account, first.id) == ("staged", None, "text/markdown", "second.md")


def test_an_upload_of_content_staged_is_the_same_row_with_its_first_upload_s_type_and_name(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    """ADR-083 point 1: an id an upload was given keeps what it was given it for; the same bytes uploaded again under
    another name (another tab, say) get the same id, its first type and name."""
    account = make_account()
    data = b"# the same bytes"
    with session(account) as conn:
        first = storage.stage(conn, config, account.workspace_id, data, "text/markdown", "first.md")
    with session(account) as conn:
        again = storage.stage(conn, config, account.workspace_id, data, "text/plain", "second.txt")
    assert (again.id, again.media_type) == (first.id, "text/markdown")
    assert kept_as(session, account, first.id) == ("staged", None, "text/markdown", "first.md")


def test_an_upload_of_content_already_available_leaves_it_as_it_is(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    """An original a save already holds stays available, with its type and name, however the same bytes come again."""
    account = make_account()
    data = b"<!doctype html><p>kept</p>"
    with session(account) as conn:
        kept = storage.put(conn, config, account.workspace_id, data, "text/html", "page.html")
    with session(account) as conn:
        again = storage.stage(conn, config, account.workspace_id, data, "text/plain", "other.txt")
    assert again == kept
    assert kept_as(session, account, kept.id) == ("available", None, "text/html", "page.html")
    with session(account) as conn:
        assert storage.read(conn, config, account.workspace_id, kept.id)[1] == data


def test_an_upload_of_quarantined_content_is_refused_and_stores_nothing(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    account = make_account()
    data = b"flagged upload"
    with session(account) as conn:
        bad = storage.stage(conn, config, account.workspace_id, data, "text/plain", "bad.txt")
        conn.execute(text("UPDATE artifacts SET state = 'quarantined' WHERE id = :id"), {"id": bad.id})
    assert config.object_store_path is not None
    path = config.object_store_path / storage.object_key(account.workspace_id, bad.sha256)
    path.unlink()
    with session(account) as conn, pytest.raises(storage.Quarantined):
        storage.stage(conn, config, account.workspace_id, data, "text/plain", "again.txt")
    assert not path.exists()
    assert kept_as(session, account, bad.id) == ("quarantined", None, "text/plain", "bad.txt")


def test_content_an_upload_staged_is_made_available_by_a_put_with_the_upload_s_type_and_name(
    config: AppConfig, session: Session, make_account: Callable[..., Account]
) -> None:
    """A save that keeps the same bytes another way (a fetch, say) makes the staged row available; the type and name
    stay the upload's, as for any content saved again."""
    account = make_account()
    data = b"staged, then saved"
    with session(account) as conn:
        staged = storage.stage(conn, config, account.workspace_id, data, "text/markdown", "notes.md")
    with session(account) as conn:
        saved = storage.put(conn, config, account.workspace_id, data, "text/plain")
    assert saved.id == staged.id
    assert kept_as(session, account, staged.id) == ("available", None, "text/markdown", "notes.md")
