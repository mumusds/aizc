"""build_database (tests/conftest.py), which the live tests and the end-to-end API stand on: its database and roles are
dropped however it ends, a failure before the database is handed over included, and a drop held up ends within its
bound, saying what may be left."""

import os
import time
from urllib.parse import urlsplit

import psycopg
import pytest
from conftest import build_database

from app import migrate


def _left(name: str, roles: tuple[str, ...]) -> tuple[list[str], list[str]]:
    """Which of the database and the roles are still there."""
    with psycopg.connect(os.environ["TECHVAULT_TEST_DATABASE_URL"], autocommit=True) as su:
        databases = [row[0] for row in su.execute("SELECT datname FROM pg_database WHERE datname = %s", (name,))]
        found = su.execute("SELECT rolname FROM pg_roles WHERE rolname = ANY(%s) ORDER BY rolname", (list(roles),))
        return databases, [row[0] for row in found]


def test_a_failure_before_the_database_is_handed_over_still_drops_it(monkeypatch: pytest.MonkeyPatch) -> None:
    given: list[str] = []

    def failing(url: str) -> None:
        given.append(url)
        raise RuntimeError("a migration failed")

    monkeypatch.setattr(migrate, "upgrade", failing)
    with pytest.raises(RuntimeError, match="a migration failed"), build_database(drop_within=8):
        pytest.fail("handed over")
    name = urlsplit(given[0]).path.lstrip("/")
    suffix = name.removeprefix("tvtest_")
    assert name != suffix  # it was made, roles and all, before the migration failed
    assert _left(name, (f"tvapp_{suffix}", f"tvmig_{suffix}")) == ([], [])


def test_a_drop_held_up_ends_within_its_bound_and_says_what_may_be_left() -> None:
    blocker = psycopg.connect(os.environ["TECHVAULT_TEST_DATABASE_URL"])  # its transaction stays open
    names: tuple[str, str, str] | None = None
    try:
        with pytest.raises(RuntimeError) as failed, build_database(drop_within=8) as db:
            names = (db.name, db.app_role, db.migrator)
            blocker.execute(f"COMMENT ON ROLE {db.app_role} IS 'held'")  # the role is locked till the rollback
            started = time.monotonic()
        took = time.monotonic() - started
        assert names is not None
        assert took < 8, took  # a quarter of it for each statement, not a wait without end
        assert all(part in str(failed.value) for part in names)
        assert _left(names[0], names[1:]) == ([], sorted(names[1:]))  # the database went; the roles are what is left
    finally:
        blocker.rollback()
        blocker.close()
        if names:
            with psycopg.connect(os.environ["TECHVAULT_TEST_DATABASE_URL"], autocommit=True) as su:
                for role in names[1:]:
                    su.execute(f"DROP ROLE IF EXISTS {role}")
