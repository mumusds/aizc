"""Object storage on this machine's disk (ADR-048; docs/04 section 2; docs/06, the artifacts table).

- Bytes are kept under object_store_path as <workspace>/<first two hex digits of the SHA-256>/<SHA-256>, which is
  also the artifacts row's object_key: one copy per workspace and content. Workspaces never share a copy, so removing
  one workspace's content never touches another's, and no workspace can learn what another holds.
- `put` writes in the caller's transaction. It takes the row first (inserted, or the existing one locked), then the
  file: to a temporary name in the same directory, flushed to disk, renamed into place, the directory flushed, so a
  crash leaves either no file or a whole one, and a garbage collector that removes the file of a deleted row under the
  same row lock cannot remove it from under a `put` that brings the row back. A file already in place is checked
  against its hash and kept; one that does not match is replaced. Directories are 0700, files 0600.
- The same content saved again in a workspace is the same row, made available again if it was deleted or staged; its
  media type and file name stay the first ones. Quarantined content is refused.
- A transaction that rolls back after `put` leaves a file without a row; removing such files is the garbage
  collector's (ADR-048 point 5).
- `read` checks the row (row-level security keeps it to the workspace set on the connection), its state, and the
  bytes against the row's size and hash.
"""

import contextlib
import errno
import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import CursorResult, Executable, text

from app.config import AppConfig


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
    """The stored bytes do not match the row's size and hash."""


@dataclass(frozen=True)
class Stored:
    id: UUID
    sha256: str
    size_bytes: int
    media_type: str


def object_key(workspace_id: UUID, sha256: str) -> str:
    return f"{workspace_id}/{sha256[:2]}/{sha256}"


def _root(config: AppConfig) -> Path:
    if config.object_store_path is None:
        raise StorageUnavailable("no object_store_path")
    return config.object_store_path


def _matches(path: Path, sha256: str, size: int) -> bool:
    """Whether a regular file at `path` holds exactly these bytes; a link is never followed."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except (FileNotFoundError, IsADirectoryError):
        return False
    except OSError as error:
        if error.errno != errno.ELOOP:  # a link in its place is replaced like a file that does not match
            raise
        return False
    with os.fdopen(fd, "rb") as file:
        digest = hashlib.sha256()
        read = 0
        while chunk := file.read(1024 * 1024):
            read += len(chunk)
            if read > size:
                return False
            digest.update(chunk)
    return read == size and digest.hexdigest() == sha256


def _directories(root: Path, key: str) -> None:
    """The workspace's directory and the shard's, 0700 (mkdir's mode passes through the umask). The root itself is
    the deployment's: a missing root fails rather than being made here."""
    workspace, shard, _ = key.split("/")
    for directory in (root / workspace, root / workspace / shard):
        directory.mkdir(mode=0o700, exist_ok=True)
        os.chmod(directory, 0o700)


def _write(root: Path, key: str, data: bytes) -> None:
    path = root / key
    _directories(root, key)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".put-")  # 0600, O_EXCL
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)
        raise
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def put(
    conn: Executes,
    config: AppConfig,
    workspace_id: UUID,
    data: bytes,
    media_type: str,
    original_filename: str | None = None,
) -> Stored:
    """Stores the bytes for the workspace and returns their artifact, available. Raises Quarantined when the same
    content is quarantined there, StorageUnavailable when the store cannot be written."""
    root = _root(config)
    sha256 = hashlib.sha256(data).hexdigest()
    key = object_key(workspace_id, sha256)
    conn.execute(
        text(
            """INSERT INTO artifacts(workspace_id, object_key, media_type, sha256, size_bytes, state, original_filename)
               VALUES (:ws, :key, :media_type, :sha256, :size, 'available', :name)
               ON CONFLICT (workspace_id, object_key) DO NOTHING"""
        ),
        {"ws": workspace_id, "key": key, "media_type": media_type, "sha256": sha256, "size": len(data),
         "name": original_filename},
    )  # fmt: skip
    row = conn.execute(
        text(
            """SELECT id, state, media_type FROM artifacts WHERE workspace_id = :ws AND object_key = :key
               FOR UPDATE"""
        ),
        {"ws": workspace_id, "key": key},
    ).one()
    if row.state == "quarantined":
        raise Quarantined(str(row.id))
    path = root / key
    try:
        if not _matches(path, sha256, len(data)):
            _write(root, key, data)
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
    Corrupt when the stored bytes do not match it, StorageUnavailable when the store cannot be read."""
    root = _root(config)
    row = conn.execute(
        text(
            """SELECT id, object_key, sha256, size_bytes, media_type FROM artifacts
               WHERE workspace_id = :ws AND id = :id AND state = 'available'"""
        ),
        {"ws": workspace_id, "id": artifact_id},
    ).one_or_none()
    if row is None:
        raise NotAvailable(str(artifact_id))
    try:
        fd = os.open(root / row.object_key, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as file:
            data = file.read(row.size_bytes + 1)
    except FileNotFoundError:
        raise Corrupt(str(artifact_id)) from None
    except OSError as error:
        raise StorageUnavailable(type(error).__name__) from None
    if len(data) != row.size_bytes or hashlib.sha256(data).hexdigest() != row.sha256:
        raise Corrupt(str(artifact_id))
    return Stored(row.id, row.sha256, row.size_bytes, row.media_type), data
