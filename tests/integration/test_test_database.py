"""build_database (tests/conftest.py), which the live tests and the end-to-end API stand on: its database and roles are
dropped however it ends, a failure before the database is handed over included; a name already taken is another's and
stays; and a drop held up, or one the server stops answering, ends within its bound, saying what may be left."""

import os
import socket
import threading
import time
import uuid
from urllib.parse import urlsplit, urlunsplit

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


def test_a_name_already_taken_is_another_s_and_stays(monkeypatch: pytest.MonkeyPatch) -> None:
    taken = uuid.uuid4()
    name = f"tvtest_{taken.hex[:10]}"
    with psycopg.connect(os.environ["TECHVAULT_TEST_DATABASE_URL"], autocommit=True) as su:
        su.execute(f"CREATE DATABASE {name}")  # another run's, as far as build_database can tell
    try:
        monkeypatch.setattr(uuid, "uuid4", lambda: taken)
        with pytest.raises(psycopg.errors.DuplicateDatabase), build_database(drop_within=8):
            pytest.fail("handed over")
        assert _left(name, ())[0] == [name]  # not dropped
    finally:
        with psycopg.connect(os.environ["TECHVAULT_TEST_DATABASE_URL"], autocommit=True) as su:
            su.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


class Mute:
    """A TCP relay to the database that passes everything until a client sends a DROP DATABASE, then nothing more on
    any connection (the server, as the client sees it, stops answering) until `speak` is set."""

    def __init__(self, target: tuple[str, int]) -> None:
        self.target, self.mute, self.speak = target, threading.Event(), threading.Event()
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            upstream = socket.create_connection(self.target)
            threading.Thread(target=self._pipe, args=(client, upstream, True), daemon=True).start()
            threading.Thread(target=self._pipe, args=(upstream, client, False), daemon=True).start()

    def _pipe(self, source: socket.socket, sink: socket.socket, from_client: bool) -> None:
        try:
            while data := source.recv(65536):
                if from_client and b"DROP DATABASE" in data:
                    self.mute.set()
                while self.mute.is_set() and not self.speak.is_set():
                    time.sleep(0.05)
                sink.sendall(data)
        except OSError:
            pass

    def close(self) -> None:
        self.listener.close()


def test_a_drop_the_server_stops_answering_ends_within_its_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    parts = urlsplit(os.environ["TECHVAULT_TEST_DATABASE_URL"])
    relay = Mute((parts.hostname or "127.0.0.1", parts.port or 5432))
    credentials = parts.netloc.rsplit("@", 1)[0] + "@" if "@" in parts.netloc else ""
    monkeypatch.setenv(
        "TECHVAULT_TEST_DATABASE_URL", urlunsplit(parts._replace(netloc=f"{credentials}127.0.0.1:{relay.port}"))
    )
    names: tuple[str, str, str] | None = None
    try:
        with pytest.raises(RuntimeError) as failed, build_database(drop_within=4) as db:
            names = (db.name, db.app_role, db.migrator)
            started = time.monotonic()
        took = time.monotonic() - started
        assert names is not None
        assert relay.mute.is_set()  # the DROP was sent, and nothing came back
        assert 4 <= took < 5, took  # the bound, on this side: no answer is waited for past it
        assert "did not end within 4" in str(failed.value)
        assert all(part in str(failed.value) for part in names)
    finally:
        relay.speak.set()  # the DROP goes through now, and the rest of it
        monkeypatch.undo()  # the server itself again, for what is looked at below
        if names:
            deadline = time.monotonic() + 10
            while _left(names[0], names[1:]) != ([], []) and time.monotonic() < deadline:
                time.sleep(0.1)
            assert _left(names[0], names[1:]) == ([], [])
        relay.close()
