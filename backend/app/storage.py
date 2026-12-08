"""Object storage on this machine's disk (ADR-048; docs/04 section 2; docs/06, the artifacts table).

- Bytes are kept under object_store_path as <workspace>/<first two hex digits of the SHA-256>/<SHA-256>, which is
  also the artifacts row's object_key: one copy per workspace and content. Workspaces never share a copy, so removing
  one workspace's content never touches another's, and no workspace can learn what another holds.
- Below the root, which is the deployment's, every directory and file is opened relative to its parent's descriptor
  without following links, so a link planted in place of a workspace's or a shard's directory leads nowhere: the
  store is then unavailable for that workspace, and nothing outside it is read, changed or created.
- `put` works in the caller's transaction, inside a savepoint of its own: when it fails, nothing it did stays in
  the transaction, even if the caller goes on and commits. It takes the row first (inserted, or the existing one
  locked), then the file: a temporary file in the shard's directory, 0600, flushed to disk, renamed into place, and
  the shard's, the workspace's and the root's directories flushed, so the file and the entries that lead to it
  survive a crash once `put` returns. A collector that removes the file of a deleted row under the same row lock
  cannot remove it from under a `put` that brings the row back.
- A file already in place is kept only if it is a regular file, 0600, with no other link, holding exactly the bytes;
  anything else there (changed bytes, wider permissions, a hard link shared with another workspace, a link, a FIFO)
  is replaced, never followed or waited on. Directories are made 0700 again if they are not.
- The same content saved again in a workspace is the same row, made available again if it was deleted or staged; its
  media type and file name stay the first ones. Quarantined content is refused.
- A transaction that rolls back after `put` leaves a file without a row; removing such files is the collector's
  (ADR-048 point 5).
- `read` checks the row (row-level security keeps it to the workspace set on the connection, and its key must be
  the one its workspace and hash give), its state, and the bytes against the row's size and hash.
"""

import contextlib
import errno
import hashlib
import os
import secrets
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import CursorResult, Executable, text

from app.config import AppConfig

DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
# O_NONBLOCK: a FIFO in a file's place opens at once instead of waiting for a writer; a regular file ignores it
FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
MISSING = frozenset({errno.ENOENT, errno.ELOOP, errno.ENOTDIR})  # nothing there, or a link where a name should be


class Executes(Protocol):
    """A connection in a transaction, or a job's write-back (jobs.Writes)."""

    def execute(self, statement: Executable, parameters: Any = None) -> CursorResult[Any]: ...


class StorageUnavailable(Exception):
    """No object_store_path is configured, or the store cannot be written or read."""


class Quarantined(Exception):
    """The content is quarantined in this workspace: it is not stored or read again."""


class NotAvailable(Exception):
    """No available artifact with this id in the workspace."""


class Corrupt(Exception):
    """What the store holds for the artifact is not its bytes: changed, missing, or not a regular file."""


@dataclass(frozen=True)
class Stored:
    id: UUID
    sha256: str
    size_bytes: int
    media_type: str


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
            if create:
                with contextlib.suppress(FileExistsError):  # made before, by this put's predecessors
                    os.mkdir(name, 0o700, dir_fd=chain[-1])
            directory = os.open(name, DIRECTORY, dir_fd=chain[-1])
            opened.callback(os.close, directory)
            if create and stat.S_IMODE(os.fstat(directory).st_mode) != 0o700:  # mkdir's mode passes the umask
                os.fchmod(directory, 0o700)
            chain.append(directory)
        yield tuple(chain)


def _holds(shard: int, name: str, sha256: str, size: int) -> bool:
    """Whether the file `name` is a regular file, 0600, with no other link, holding exactly these bytes."""
    try:
        fd = os.open(name, FILE, dir_fd=shard)
    except OSError as error:
        if error.errno in MISSING:
            return False
        raise
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1:
            return False
        if info.st_size != size:
            return False
        digest = hashlib.sha256()
        while chunk := file.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest() == sha256


def _write(shard: int, name: str, data: bytes) -> None:
    """The bytes into place under `name`, whole or not at all; what was there (any kind of file) is replaced."""
    temporary = f".put-{secrets.token_hex(8)}"
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=shard)
    try:
        with os.fdopen(fd, "wb") as file:
            os.fchmod(fd, 0o600)  # whatever the umask
            file.write(data)
            file.flush()
            os.fsync(fd)
        os.replace(temporary, name, src_dir_fd=shard, dst_dir_fd=shard)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):  # renamed already, or never made
            os.unlink(temporary, dir_fd=shard)
        raise


def put(
    conn: Executes,
    config: AppConfig,
    workspace_id: UUID,
    data: bytes,
    media_type: str,
    original_filename: str | None = None,
) -> Stored:
    """Stores the bytes for the workspace and returns their artifact, available. Raises Quarantined when the same
    content is quarantined there, StorageUnavailable when the store cannot be written; either way the transaction
    holds nothing of this call."""
    sha256 = hashlib.sha256(data).hexdigest()
    conn.execute(text("SAVEPOINT storage_put"))
    try:
        stored = _put(conn, config, workspace_id, data, sha256, media_type, original_filename)
    except BaseException:
        conn.execute(text("ROLLBACK TO SAVEPOINT storage_put"))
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
) -> Stored:
    conn.execute(
        text(
            """INSERT INTO artifacts(workspace_id, object_key, media_type, sha256, size_bytes, state, original_filename)
               VALUES (:ws, :key, :media_type, :sha256, :size, 'available', :name)
               ON CONFLICT (workspace_id, object_key) DO NOTHING"""
        ),
        {"ws": workspace_id, "key": object_key(workspace_id, sha256), "media_type": media_type, "sha256": sha256,
         "size": len(data), "name": original_filename},
    )  # fmt: skip
    row = conn.execute(
        text(
            """SELECT id, state, media_type FROM artifacts WHERE workspace_id = :ws AND object_key = :key
               FOR UPDATE"""
        ),
        {"ws": workspace_id, "key": object_key(workspace_id, sha256)},
    ).one()
    if row.state == "quarantined":
        raise Quarantined(str(row.id))
    try:
        with _directories(config, workspace_id, sha256, create=True) as (root, workspace, shard):
            if not _holds(shard, sha256, sha256, len(data)):
                _write(shard, sha256, data)
            for directory in (shard, workspace, root):  # the file's entry, and the entries that lead to it
                os.fsync(directory)
    except OSError as error:
        raise StorageUnavailable(type(error).__name__) from None
    if row.state != "available":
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
            fd = os.open(row.sha256, FILE, dir_fd=shard)
            with os.fdopen(fd, "rb") as file:
                regular = stat.S_ISREG(os.fstat(fd).st_mode)
                data = file.read(row.size_bytes + 1) if regular else b""
    except OSError as error:
        if error.errno in MISSING:
            raise Corrupt(str(artifact_id)) from None
        raise StorageUnavailable(type(error).__name__) from None
    if not regular or len(data) != row.size_bytes or hashlib.sha256(data).hexdigest() != row.sha256:
        raise Corrupt(str(artifact_id))
    return Stored(row.id, row.sha256, row.size_bytes, row.media_type), data
