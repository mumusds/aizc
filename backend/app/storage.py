"""Object storage on this machine's disk (ADR-048; docs/04 section 2; docs/06, the artifacts table).

- Bytes are kept under object_store_path as <workspace>/<first two hex digits of the SHA-256>/<SHA-256>, which is
  also the artifacts row's object_key: one copy per workspace and content. Workspaces never share a copy, so removing
  one workspace's content never touches another's, and no workspace can learn what another holds.
- Below the root, which is the deployment's, every directory and file is opened relative to its parent's descriptor
  without following links, so a link planted in place of a workspace's or a shard's directory leads nowhere: the
  store is then unavailable for that workspace, and nothing outside it is read, changed or created. A directory with
  any other mode, wider or narrower, is made 0700 by the next `put` (as its owner, without reading it first).
- `put` works in the caller's transaction, inside a savepoint of its own: when it fails, nothing it did stays in
  the transaction, even if the caller goes on and commits. It takes the row first (inserted, or the existing one
  locked), then the file: a temporary file in the shard's directory, 0600, flushed to disk, read back and checked
  against the hash, renamed into place (docs/06 section 4; or the file already in place, flushed again), and the
  shard's, the workspace's and the root's directories flushed, so the file and the entries that lead to it survive a
  crash once `put` returns. A collector that removes the file of a deleted row under the same row lock cannot remove
  it from under a `put` that brings the row back.
- What is at a key is looked at through a handle that opens nothing (O_PATH), and only a regular file is then opened,
  through that handle: a link, a FIFO, a socket or a device there is never followed, waited on or opened. A file
  already in place is kept only if it is a regular file, 0600, with no other link, holding exactly the bytes; anything
  else there (changed bytes, another mode, a hard link shared with another workspace, a link, a FIFO, a socket) is
  replaced. A directory there is not: the store is unavailable for that content.
- The same content saved again in a workspace is the same row, made available again if it was deleted or staged; its
  media type and file name stay the first ones. An upload (`stage`, ADR-083 point 1) is the same row too: a new one
  is staged; a staged or deleted one is staged with this upload's media type and file name; an available one stays
  as it is. Content is refused when any row of the workspace with its hash is
  quarantined, whatever that row's key. A key is fixed by the workspace and the hash, so a row of the content under
  another key (a restore gone wrong), or a row at the key whose hash or size is not the content's, is corrupt: put
  does not guess which row is right, and makes no second one.
- A transaction that rolls back after `put` leaves a file without a row; removing such files is the collector's
  (ADR-048 point 5).
- `read` checks the row (row-level security keeps it to the workspace set on the connection, and its key must be
  the one its workspace and hash give), its state, and the bytes against the row's size and hash. `opened` checks the
  same, reading the file a piece at a time, and gives the file open at its start, for a caller that sends it on in
  pieces (getAsset, ADR-051): what it sends is what was checked, as the store never rewrites a file in place.
"""

import contextlib
import errno
import hashlib
import os
import secrets
import stat
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import CursorResult, Executable, text

from app.config import AppConfig

DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
HANDLE = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC  # needs no permission on the directory itself
ENTRY = os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC  # whatever is there, a link included, is looked at, not opened
CHUNK = 1024 * 1024


class Executes(Protocol):
    """A connection in a transaction, or a job's write-back (jobs.Writes)."""

    def execute(self, statement: Executable, parameters: Any = None) -> CursorResult[Any]: ...


class StorageUnavailable(Exception):
    """No object_store_path is configured, or the store cannot be written or read."""


class Quarantined(Exception):
    """The content is quarantined in this workspace: it is not stored or read again."""


class OtherKind(Exception):
    """The content is kept staged or available as a kind of file the caller does not take (its first upload's, a
    fetch's): nothing of the call is written, the store neither written nor mended."""


class NotAvailable(Exception):
    """No available artifact with this id in the workspace."""


class Corrupt(Exception):
    """What the store holds for the artifact is not its bytes (changed, missing, not a regular file), or its row
    contradicts itself (a key its workspace and hash do not give, a hash or size that is not the content's)."""


@dataclass(frozen=True)
class Stored:
    id: UUID
    sha256: str
    size_bytes: int
    media_type: str


@dataclass(frozen=True)
class Opened:
    """An artifact whose file was found to hold its bytes, and that file, open for reading at its start. Whoever has
    it closes `fd`."""

    artifact: Stored
    original_filename: str | None
    fd: int


def object_key(workspace_id: UUID, sha256: str) -> str:
    return f"{workspace_id}/{sha256[:2]}/{sha256}"


@contextlib.contextmanager
def _directories(config: AppConfig, workspace_id: UUID, sha256: str, *, create: bool) -> Iterator[tuple[int, ...]]:
    """Descriptors of the root, the workspace's directory and the shard's. The root is opened as configured (it may
    be a mount); below it nothing is followed. With `create`, a missing directory is made, and one that is not 0700
    is made so. Raises StorageUnavailable for the root, OSError below it."""
    if config.object_store_path is None:
        raise StorageUnavailable("no object_store_path")
    with contextlib.ExitStack() as opened:
        try:
            root = os.open(config.object_store_path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        except OSError as error:
            raise StorageUnavailable(type(error).__name__) from None
        opened.callback(os.close, root)
        chain = [root]
        for name in (str(workspace_id), sha256[:2]):
            directory = _subdirectory(chain[-1], name, create=create)
            opened.callback(os.close, directory)
            chain.append(directory)
        yield tuple(chain)


def _subdirectory(parent: int, name: str, *, create: bool) -> int:
    """The directory `name` in `parent`, opened for reading, never through a link. With `create` it is made if
    missing and made 0700 if it is not: mkdir's mode passes the umask, and a mode without read or search permission
    would keep even its owner out. The mode is changed through a handle that needs no permission on the directory,
    and the directory then opened through that same handle, so what is opened is what was checked."""
    if create:
        with contextlib.suppress(FileExistsError):  # made before, by this put's predecessors
            os.mkdir(name, 0o700, dir_fd=parent)
    handle = os.open(name, HANDLE, dir_fd=parent)
    try:
        if create and stat.S_IMODE(os.fstat(handle).st_mode) != 0o700:
            os.chmod(f"/proc/self/fd/{handle}", 0o700)  # fchmod takes no O_PATH descriptor; this is the same inode
        return os.open(".", DIRECTORY, dir_fd=handle)
    finally:
        os.close(handle)


def _regular(shard: int, name: str) -> int | None:
    """The file `name`, opened for reading, if it is a regular file; None for anything else there (a link, a
    directory, a FIFO, a socket, a device), which is never opened. OSError when there is nothing (ENOENT) or the file
    cannot be read (EACCES)."""
    handle = os.open(name, ENTRY, dir_fd=shard)
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            return None
        return os.open(f"/proc/self/fd/{handle}", os.O_RDONLY | os.O_CLOEXEC)  # the inode looked at, not the name
    finally:
        os.close(handle)


def _contents(fd: int, size: int) -> bytes:
    """At most size + 1 bytes of the open file, read in bounded pieces."""
    pieces: list[bytes] = []
    left = size + 1
    while left > 0 and (piece := os.read(fd, min(CHUNK, left))):
        pieces.append(piece)
        left -= len(piece)
    return b"".join(pieces)


def _holds(shard: int, name: str, sha256: str, size: int) -> bool:
    """Whether the file `name` is a regular file, 0600, with no other link, holding exactly these bytes. When it is,
    it is flushed: bytes that came another way (a restore, a copy) may be only in the page cache."""
    try:
        fd = _regular(shard, name)
    except OSError as error:
        if error.errno in (errno.ENOENT, errno.EACCES):  # a file not even its owner may read is replaced
            return False
        raise
    if fd is None:
        return False
    try:
        info = os.fstat(fd)
        if stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1:
            return False
        try:
            held = info.st_size == size and hashlib.sha256(_contents(fd, size)).hexdigest() == sha256
        except OSError as error:
            if error.errno != errno.EIO:
                raise
            held = False  # bytes that cannot be read back are no copy to keep: replaced, not retried forever
        if not held:
            return False
        os.fsync(fd)  # failing, the put fails: what is kept must be on disk
        return True
    finally:
        os.close(fd)


def _write(shard: int, name: str, data: bytes, sha256: str) -> None:
    """The bytes into place under `name`, whole or not at all; what was there (any kind of file) is replaced. The
    temporary file is flushed, then read back and checked against the hash before it is renamed (docs/06 section 4):
    bytes that are not the content never take the key's place."""
    temporary = f".put-{secrets.token_hex(8)}"
    fd = os.open(temporary, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=shard)
    try:
        os.fchmod(fd, 0o600)  # whatever the umask
        left = memoryview(data)
        while left:
            left = left[os.write(fd, left) :]
        os.fsync(fd)
        os.lseek(fd, 0, os.SEEK_SET)
        if hashlib.sha256(_contents(fd, len(data))).hexdigest() != sha256:
            raise OSError(errno.EIO, "the bytes written are not the content")
        os.replace(temporary, name, src_dir_fd=shard, dst_dir_fd=shard)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):  # renamed already, or never made
            os.unlink(temporary, dir_fd=shard)
        raise
    finally:
        os.close(fd)


def put(
    conn: Executes,
    config: AppConfig,
    workspace_id: UUID,
    data: bytes,
    media_type: str,
    original_filename: str | None = None,
) -> Stored:
    """Stores the bytes for the workspace and returns their artifact, available. Raises Quarantined when the same
    content is quarantined there, Corrupt when the row at its key contradicts it, StorageUnavailable when the store
    cannot be written; in each case the transaction holds nothing of this call, not even its savepoint."""
    return _saved(conn, config, workspace_id, data, media_type, original_filename, "available")


# The rows an upload of some bytes takes: the row at their key, and any other of the same content (a key written
# another way). FOR NO KEY UPDATE: two uploads of them still take turns, and what an upload writes (state, type,
# name) is no key; a row naming the file (a resource made its original, as activateContentVersion makes it, after
# the session's row the upload waits for) takes it KEY SHARE for its foreign key, and goes on (extract review R4-03).
SAME = text(
    """SELECT id, object_key, sha256, size_bytes, state, media_type FROM artifacts
       WHERE workspace_id = :ws AND (object_key = :key OR sha256 = :sha256) ORDER BY id FOR NO KEY UPDATE"""
)


# Uploads of the same bytes in a workspace take turns from before they take any row: a transaction-scoped advisory
# lock on the two (two int4 keys in a space of their own, as app.api.ai_probe's). SAME finds only rows committed: a
# second upload of new bytes, the first's row not yet committed, would take the session's row next, and a third,
# once the first committed, the file's, then each wait for the other's (extract review R5-02).
UPLOAD_SPACE = 0x7570_6C64  # "upld"
SAME_BYTES = text("SELECT pg_advisory_xact_lock(:space, hashtext(CAST(:ws AS text) || ':' || :sha256))")


def lock_same(conn: Executes, workspace_id: UUID, data: bytes) -> None:
    """The rows `stage` (or `put`) of these bytes takes, locked now, before the caller takes another: a request takes a
    file's row before its session's, which comes last (auth.still_signed_in), so while it waits for the file it holds
    nothing a request waiting for that session needs (extract review R3-01: an upload of a page whose extract write-back
    holds the file, a refresh of its article in the same session holding the article and waiting for the session's row
    the upload held, and the write-back waiting for the article, waited on each other in a circle). Uploads of these
    bytes take their turns first (SAME_BYTES), so one that takes the rows has none waiting on it that holds a row."""
    sha256 = hashlib.sha256(data).hexdigest()
    conn.execute(SAME_BYTES, {"space": UPLOAD_SPACE, "ws": workspace_id, "sha256": sha256})
    conn.execute(SAME, {"ws": workspace_id, "key": object_key(workspace_id, sha256), "sha256": sha256})


def stage(
    conn: Executes,
    config: AppConfig,
    workspace_id: UUID,
    data: bytes,
    media_type: str,
    original_filename: str | None,
    kinds: Collection[str] | None = None,
) -> Stored:
    """Stores an upload's bytes for the workspace, as `put` does, and returns their artifact: staged when it is new,
    or was deleted (then with this media type and file name); as it is when it is staged or available, its first
    upload's type and name kept (an id an upload was given keeps what it was given it for). Raises as `put` does, and
    OtherKind when it is staged or available as a type not among `kinds`, found under its row's lock before the store
    is written or mended (ADR-084 point 1, R1-08)."""
    return _saved(conn, config, workspace_id, data, media_type, original_filename, "staged", kinds)


def _saved(
    conn: Executes,
    config: AppConfig,
    workspace_id: UUID,
    data: bytes,
    media_type: str,
    original_filename: str | None,
    state: str,
    kinds: Collection[str] | None = None,
) -> Stored:
    sha256 = hashlib.sha256(data).hexdigest()
    conn.execute(text("SAVEPOINT storage_put"))
    try:
        stored = _put(conn, config, workspace_id, data, sha256, media_type, original_filename, state, kinds)
    except BaseException:
        conn.execute(text("ROLLBACK TO SAVEPOINT storage_put"))  # which keeps the savepoint: a caller's of the same
        conn.execute(text("RELEASE SAVEPOINT storage_put"))  # name, made earlier, would be shadowed by it
        raise
    conn.execute(text("RELEASE SAVEPOINT storage_put"))
    return stored


def _put(
    conn: Executes,
    config: AppConfig,
    workspace_id: UUID,
    data: bytes,
    sha256: str,
    media_type: str,
    original_filename: str | None,
    state: str,
    kinds: Collection[str] | None,
) -> Stored:
    key = object_key(workspace_id, sha256)
    for _ in range(3):  # a conflicting row may move off the key (a repair, committed) before it is locked
        conn.execute(
            text(
                """INSERT INTO artifacts(workspace_id, object_key, media_type, sha256, size_bytes, state,
                                         original_filename)
                   VALUES (:ws, :key, :media_type, :sha256, :size, :state, :name)
                   ON CONFLICT (workspace_id, object_key) DO NOTHING"""
            ),
            {"ws": workspace_id, "key": key, "media_type": media_type, "sha256": sha256, "size": len(data),
             "name": original_filename, "state": state},
        )  # fmt: skip
        rows = conn.execute(SAME, {"ws": workspace_id, "key": key, "sha256": sha256}).all()
        if rows:
            break
    else:
        raise StorageUnavailable("the row at the key kept moving")
    for other in rows:
        if other.state == "quarantined" and other.sha256 == sha256:
            raise Quarantined(str(other.id))
    for other in rows:  # another key for the same content, or the key's row for other content
        if other.object_key != key or other.sha256 != sha256 or other.size_bytes != len(data):
            raise Corrupt(str(other.id))
    row = rows[0]  # the only one: the key's
    if kinds is not None and row.state != "deleted" and row.media_type not in kinds:
        raise OtherKind(row.media_type)  # before the store is written or mended (R1-08)
    try:
        with _directories(config, workspace_id, sha256, create=True) as (root, workspace, shard):
            if not _holds(shard, sha256, sha256, len(data)):
                _write(shard, sha256, data, sha256)
            for directory in (shard, workspace, root):  # the file's entry, and the entries that lead to it
                os.fsync(directory)
    except OSError as error:
        raise StorageUnavailable(type(error).__name__) from None
    if state == "staged" and row.state == "deleted":  # uploaded again: its type and name, this one's
        conn.execute(
            text(
                """UPDATE artifacts SET state = 'staged', deleted_at = NULL, media_type = :media_type,
                                         original_filename = :name
                   WHERE workspace_id = :ws AND id = :id"""
            ),
            {"ws": workspace_id, "id": row.id, "media_type": media_type, "name": original_filename},
        )
        return Stored(row.id, sha256, len(data), media_type)
    if state == "available" and row.state != "available":
        conn.execute(
            text("UPDATE artifacts SET state = 'available', deleted_at = NULL WHERE workspace_id = :ws AND id = :id"),
            {"ws": workspace_id, "id": row.id},
        )
    return Stored(row.id, sha256, len(data), row.media_type)


def read(conn: Executes, config: AppConfig, workspace_id: UUID, artifact_id: UUID) -> tuple[Stored, bytes]:
    """The artifact and its bytes. Raises NotAvailable when the workspace has no available artifact with this id,
    Corrupt when the store does not hold its bytes (or the row's key is not the one its workspace and hash give),
    StorageUnavailable when the store cannot be read."""
    row = conn.execute(
        text(
            """SELECT id, object_key, sha256, size_bytes, media_type FROM artifacts
               WHERE workspace_id = :ws AND id = :id AND state = 'available'"""
        ),
        {"ws": workspace_id, "id": artifact_id},
    ).one_or_none()
    if row is None:
        raise NotAvailable(str(artifact_id))
    if row.object_key != object_key(workspace_id, row.sha256):  # a key written another way points elsewhere
        raise Corrupt(str(artifact_id))
    try:
        with _directories(config, workspace_id, row.sha256, create=False) as (*_, shard):
            fd = _regular(shard, row.sha256)
            if fd is None:
                raise Corrupt(str(artifact_id))
            try:  # a size the row does not give is not read at all
                sized = os.fstat(fd).st_size == row.size_bytes
                data = _contents(fd, row.size_bytes) if sized else b""
            finally:
                os.close(fd)
    except OSError as error:
        if error.errno in (errno.ENOENT, errno.ELOOP, errno.ENOTDIR):  # nothing there, or a link for a directory
            raise Corrupt(str(artifact_id)) from None
        raise StorageUnavailable(type(error).__name__) from None
    if not sized or len(data) != row.size_bytes or hashlib.sha256(data).hexdigest() != row.sha256:
        raise Corrupt(str(artifact_id))
    return Stored(row.id, row.sha256, row.size_bytes, row.media_type), data


def _digest(fd: int, size: int) -> str | None:
    """The SHA-256 of the open file's bytes, read a piece at a time, when there are exactly `size` of them; None
    otherwise (at most one byte past `size` is read)."""
    digest, read = hashlib.sha256(), 0
    while read <= size and (piece := os.read(fd, min(CHUNK, size + 1 - read))):
        digest.update(piece)
        read += len(piece)
    return digest.hexdigest() if read == size else None


def opened(conn: Executes, config: AppConfig, workspace_id: UUID, artifact_id: UUID) -> Opened:
    """The artifact, and its file open at its start once the whole of it has been read and found to be the
    artifact's bytes (its size and hash). Raises as `read` does; nothing is left open then."""
    row = conn.execute(
        text(
            """SELECT id, object_key, sha256, size_bytes, media_type, original_filename FROM artifacts
               WHERE workspace_id = :ws AND id = :id AND state = 'available'"""
        ),
        {"ws": workspace_id, "id": artifact_id},
    ).one_or_none()
    if row is None:
        raise NotAvailable(str(artifact_id))
    if row.object_key != object_key(workspace_id, row.sha256):
        raise Corrupt(str(artifact_id))
    fd: int | None = None
    try:
        with _directories(config, workspace_id, row.sha256, create=False) as (*_, shard):
            fd = _regular(shard, row.sha256)
        if fd is None:
            raise Corrupt(str(artifact_id))
        if os.fstat(fd).st_size != row.size_bytes or _digest(fd, row.size_bytes) != row.sha256:
            raise Corrupt(str(artifact_id))
        os.lseek(fd, 0, os.SEEK_SET)
    except BaseException as error:
        if fd is not None:
            os.close(fd)
        if not isinstance(error, OSError):
            raise
        if error.errno in (errno.ENOENT, errno.ELOOP, errno.ENOTDIR):  # nothing there, or a link for a directory
            raise Corrupt(str(artifact_id)) from None
        raise StorageUnavailable(type(error).__name__) from None
    stored = Stored(row.id, row.sha256, row.size_bytes, row.media_type)
    return Opened(stored, row.original_filename, fd)
