"""Idempotent creation (docs/07 section 2, docs/06): one Idempotency-Key and one request body create one record.

The key and the hash of the normalised body are stored on the record the request creates (`idempotency_key`,
`payload_hash`), so each operation's own unique constraint is the scope: per workspace for ingestions, reminders and
import sessions, per workspace and owner for vault items. Within that scope:
- the same key with the same body creates once; a repeat gets the id of the record the first request created;
- the same key with another body is 409 idempotency_conflict, and nothing is written;
- one key used by two operations creates a record in each, since each has its own table;
- a deleted record frees its key.

The normalised body is the operation's validated request model in JSON mode (dates and ids as strings), with keys
sorted and no insignificant whitespace, hashed with SHA-256 (as validation/reference.py's IdempotencyStore does): the
same fields in another order are the same body, and so are two spellings the model reads the same (an omitted field
and its default).

Concurrent requests with one key: whichever creates first wins; the other waits on the unique constraint, then finds
the winner's record (the same body replays it, another body is 409). A creation runs under a savepoint, so the loser
leaves nothing behind, however many rows its creation wrote. Finding the winner needs READ COMMITTED, which every
engine sets (app.db); create_once refuses any other isolation.
"""

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from fastapi import Request
from pydantic import BaseModel
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from app.errors import ApiError

KEY_COLUMN_LENGTH = 128  # varchar(128) in every table that stores a key
TRIES = 3


@dataclass(frozen=True)
class Operation:
    """A create operation: its table, whether its keys are per owner, and the unique constraint on its keys."""

    table: str
    constraint: str
    per_owner: bool = False


INGESTION = Operation("ingestions", "ingestions_workspace_id_idempotency_key_key")
REMINDER = Operation("reminders", "reminders_workspace_id_idempotency_key_key")
IMPORT = Operation("import_sessions", "import_sessions_workspace_id_idempotency_key_key")
VAULT_ITEM = Operation("vault_items", "vault_items_workspace_id_owner_user_id_idempotency_key_key", per_owner=True)
OPERATIONS = (INGESTION, REMINDER, IMPORT, VAULT_ITEM)


@dataclass(frozen=True)
class Created:
    id: UUID
    replayed: bool  # an earlier request with this key and body created it


def payload_hash(body: Mapping[str, Any]) -> str:
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def key_header(min_length: int = 1, max_length: int = KEY_COLUMN_LENGTH) -> Callable[[Request], str]:
    """Dependency for the Idempotency-Key header: exactly one line, within the operation's length limits."""
    longest = min(max_length, KEY_COLUMN_LENGTH)

    def key(request: Request) -> str:
        lines = request.headers.getlist("idempotency-key")
        if len(lines) != 1 or not min_length <= len(lines[0]) <= longest:
            raise ApiError("invalid_request", details={"fields": ["header.idempotency-key"]})
        return lines[0]

    return key


def create_once(
    conn: Connection,
    operation: Operation,
    *,
    workspace_id: UUID,
    key: str,
    body: BaseModel,
    create: Callable[[str], UUID],
    owner_id: UUID | None = None,
) -> Created:
    """The record `key` names in the operation's scope, created by `create(payload_hash)` when there is none.

    `create` writes the record (and whatever goes with it) with `idempotency_key` = key and `payload_hash` = its
    argument, and returns the record's id. Raises ApiError idempotency_conflict when the key names another body.
    """
    if operation.per_owner != (owner_id is not None):
        raise ValueError(f"{operation.table}: owner_id is {'required' if operation.per_owner else 'not used'}")
    isolation = conn.execute(text("SHOW transaction_isolation")).scalar_one()
    if isolation != "read committed":
        raise RuntimeError(f"create_once needs READ COMMITTED, not {isolation}: it must see a winner that committed")
    digest = payload_hash(body.model_dump(mode="json"))
    for attempt in range(TRIES + 1):  # each lost race is followed by a look, the last one too
        found = _existing(conn, operation, workspace_id, owner_id, key)
        if found is not None:
            if found.payload_hash != digest:
                raise ApiError("idempotency_conflict")
            return Created(found.id, replayed=True)
        if attempt == TRIES:
            break
        try:
            with conn.begin_nested():  # a lost race rolls back this creation only
                return Created(create(digest), replayed=False)
        except IntegrityError as exc:
            if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) != operation.constraint:
                raise
    raise ApiError("unavailable")  # created and deleted under us every time: let the client retry


def _existing(conn: Connection, operation: Operation, workspace_id: UUID, owner_id: UUID | None, key: str) -> Any:
    owner = " AND owner_user_id = :owner" if operation.per_owner else ""
    return conn.execute(
        text(
            f"SELECT id, payload_hash FROM {operation.table}"  # noqa: S608  # table names are the constants above
            f" WHERE workspace_id = :ws{owner} AND idempotency_key = :key FOR KEY SHARE"
        ),
        {"ws": workspace_id, "owner": owner_id, "key": key},
    ).first()
