"""create_once after lost races, with the database replaced: each lost race is followed by a look (T020)."""

import contextlib
import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any, cast

import pytest
from pydantic import BaseModel
from sqlalchemy import Connection
from sqlalchemy.exc import IntegrityError

from app import idempotency
from app.errors import ApiError


class Body(BaseModel):
    content: str


class KeyTaken(Exception):
    diag = SimpleNamespace(constraint_name=idempotency.REMINDER.constraint)


class Database:
    """Answers the isolation check; every lookup finds nothing until `found_after` lookups have been made."""

    def __init__(self, found_after: int | None) -> None:
        self.found_after, self.lookups, self.creations = found_after, 0, 0

    def execute(self, statement: Any, params: Any = None) -> Any:
        return SimpleNamespace(scalar_one=lambda: "read committed")

    @contextlib.contextmanager
    def begin_nested(self) -> Iterator[None]:
        yield

    def existing(self, *_: Any) -> Any:
        self.lookups += 1
        if self.found_after is not None and self.lookups > self.found_after:
            return SimpleNamespace(id=WINNER, payload_hash=idempotency.payload_hash({"content": "call"}))
        return None

    def create(self, digest: str) -> uuid.UUID:
        self.creations += 1
        raise IntegrityError("INSERT", {}, KeyTaken())  # someone else's record took the key meanwhile


WINNER = uuid.uuid4()


def run(db: Database, monkeypatch: pytest.MonkeyPatch) -> idempotency.Created:
    monkeypatch.setattr(idempotency, "_existing", db.existing)
    return idempotency.create_once(
        cast(Connection, db),
        idempotency.REMINDER,
        workspace_id=uuid.uuid4(),
        key="k",
        body=Body(content="call"),
        create=db.create,
    )


def test_the_winner_of_the_last_lost_race_is_found(monkeypatch: pytest.MonkeyPatch) -> None:
    db = Database(found_after=idempotency.TRIES)  # the first winners were deleted; the last one stays
    assert run(db, monkeypatch) == idempotency.Created(WINNER, replayed=True)
    assert (db.creations, db.lookups) == (idempotency.TRIES, idempotency.TRIES + 1)


def test_records_that_keep_vanishing_end_in_a_retryable_503(monkeypatch: pytest.MonkeyPatch) -> None:
    db = Database(found_after=None)
    with pytest.raises(ApiError) as gave_up:
        run(db, monkeypatch)
    assert (gave_up.value.status, gave_up.value.retryable) == (503, True)
    assert db.creations == idempotency.TRIES
