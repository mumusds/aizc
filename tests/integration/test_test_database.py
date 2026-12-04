"""build_database (tests/conftest.py), which the live tests and the end-to-end API stand on: its database and roles are
dropped however it ends, a failure before the database is handed over or a stop while it is made included; a name the
server says is taken is another's and stays; and a drop held up, or one the server stops answering, ends within its
bound, saying what may be left."""

import os
import socket
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any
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
    name = f"tvtest_{taken.hex}"
    with psycopg.connect(os.environ["TECHVAULT_TEST_DATABASE_URL"], autocommit=True) as su:
        su.execute(f"CREATE DATABASE {name}")  # another run's: the server will say the name is taken
    try:
        monkeypatch.setattr(uuid, "uuid4", lambda: taken)
        with pytest.raises(psycopg.errors.DuplicateDatabase), build_database(drop_within=8):
            pytest.fail("handed over")
        assert _left(name, ())[0] == [name]  # not dropped
    finally:
        with psycopg.connect(os.environ["TECHVAULT_TEST_DATABASE_URL"], autocommit=True) as su:
            su.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


class AnswerLost:
    """The connection that makes the database: the server carries out its CREATE DATABASE, whose answer is lost to a
    stop (SystemExit); what goes before it goes as sent."""

    def __init__(self, real: psycopg.Connection[Any], asked: list[str]) -> None:
        self.real, self.asked = real, asked

    def __enter__(self) -> "AnswerLost":
        return self

    def __exit__(self, *_: object) -> None:
        self.real.close()

    def execute(self, query: str, params: Any = None) -> Any:
        if not query.startswith("CREATE DATABASE"):
            return self.real.execute(query, params)
        self.asked.append(query)
        self.real.execute(query)
        raise SystemExit(0)


def test_a_stop_while_the_database_is_made_drops_it(monkeypatch: pytest.MonkeyPatch) -> None:
    real = psycopg.connect
    asked: list[str] = []

    def first_answer_lost(*args: Any, **kwargs: Any) -> Any:
        connection = real(*args, **kwargs)
        return connection if asked else AnswerLost(connection, asked)

    monkeypatch.setattr(psycopg, "connect", first_answer_lost)
    with pytest.raises(SystemExit), build_database(drop_within=8):
        pytest.fail("handed over")
    monkeypatch.undo()
    name = asked[0].removeprefix("CREATE DATABASE ")
    suffix = name.removeprefix("tvtest_")
    assert len(suffix) == 32  # a whole UUID: no other run's name
    assert _left(name, (f"tvapp_{suffix}", f"tvmig_{suffix}")) == ([], [])  # made, with no answer, and dropped


class Relay:
    """A TCP relay to the database (TLS or not: it reads nothing) that can stop passing bytes on every connection. It
    passes them again once `speak` is set, or by itself `limit` seconds after it stopped, whatever the code under test
    does: a test of a wait's end does not wait without end when that code does."""

    def __init__(self, target: tuple[str, int], limit: float) -> None:
        self.target, self.limit, self.speak = target, limit, threading.Event()
        self.quiet_since: float | None = None
        self.opened: list[
            socket.socket
        ] = []  # every socket it opens, closed with it (the gates turn warnings into errors)
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def stop_passing(self) -> None:
        self.quiet_since = time.monotonic()

    def _quiet(self) -> bool:
        since = self.quiet_since
        return since is not None and not self.speak.is_set() and time.monotonic() - since < self.limit

    def _accept(self) -> None:
        while True:
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            upstream = socket.create_connection(self.target)
            self.opened += [client, upstream]
            for source, sink in ((client, upstream), (upstream, client)):
                threading.Thread(target=self._pipe, args=(source, sink), daemon=True).start()

    def _pipe(self, source: socket.socket, sink: socket.socket) -> None:
        try:
            while data := source.recv(65536):
                while self._quiet():
                    time.sleep(0.05)
                sink.sendall(data)
        except OSError:
            pass

    def close(self) -> None:
        self.listener.close()
        for each in self.opened:
            each.close()


def test_a_drop_the_server_stops_answering_ends_within_its_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    base = os.environ["TECHVAULT_TEST_DATABASE_URL"]
    parts = urlsplit(base)
    relay = Relay((parts.hostname or "127.0.0.1", parts.port or 5432), limit=15)  # well past the bound below
    credentials = parts.netloc.rsplit("@", 1)[0] + "@" if "@" in parts.netloc else ""
    monkeypatch.setenv(
        "TECHVAULT_TEST_DATABASE_URL", urlunsplit(parts._replace(netloc=f"{credentials}127.0.0.1:{relay.port}"))
    )
    blocker = psycopg.connect(base)  # straight to the server; its transaction stays open
    watcher = psycopg.connect(base, autocommit=True)
    names: tuple[str, str, str] | None = None
    muted: list[float] = []

    def mute_once_it_waits(name: str) -> None:
        """The drop's DROP DATABASE waits for the blocker's lock: it has reached the server. The relay stops passing
        anything, then the lock goes, so the server answers into the relay and no further."""
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not muted:
            waits = watcher.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' AND query LIKE %s",
                (f"DROP DATABASE IF EXISTS {name}%",),
            ).fetchone()
            if waits and waits[0]:
                relay.stop_passing()
                muted.append(time.monotonic())
            else:
                time.sleep(0.02)
        blocker.rollback()

    helper: threading.Thread | None = None
    try:
        with pytest.raises(RuntimeError) as failed, build_database(drop_within=8) as db:
            names = (db.name, db.app_role, db.migrator)
            blocker.execute(f"COMMENT ON DATABASE {db.name} IS 'held'")  # the drop's DROP DATABASE waits for this
            helper = threading.Thread(target=mute_once_it_waits, args=(db.name,), daemon=True)
            helper.start()
            started = time.monotonic()
        took = time.monotonic() - started
        assert names is not None
        assert muted  # the DROP reached the server, and its answer did not come back
        assert 8 <= took < 9.5, took  # the bound, on this side: no answer is waited for past it
        assert "did not end within 8" in str(failed.value)
        assert all(part in str(failed.value) for part in names)
    finally:
        relay.speak.set()  # the answer goes through now, and the rest of the drop after it
        if helper:
            helper.join(10)
        blocker.close()
        watcher.close()
        monkeypatch.undo()  # the server itself again, for what is looked at below
        if names:
            deadline = time.monotonic() + 10
            while _left(names[0], names[1:]) != ([], []) and time.monotonic() < deadline:
                time.sleep(0.1)
            assert _left(names[0], names[1:]) == ([], [])
        relay.close()


def _waiting(watcher: psycopg.Connection[Any], query: str) -> bool:
    """Whether a statement like `query` waits for a lock at the server now."""
    found = watcher.execute(
        "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' AND query LIKE %s", (query,)
    ).fetchone()
    return bool(found and found[0])


class SentNotAnswered:
    """The connection that makes the database: what build_database sends goes as sent, but CREATE DATABASE is only
    sent, and a stop comes before any answer; its session stays (the server still at it) till the test ends it."""

    def __init__(self, real: psycopg.Connection[Any], asked: list[str]) -> None:
        self.real, self.asked = real, asked

    def __enter__(self) -> "SentNotAnswered":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def execute(self, query: str, params: Any = None) -> Any:
        if query.startswith("CREATE DATABASE"):
            self.asked.append(query)
            self.real.pgconn.send_query(query.encode())
            raise SystemExit(0)
        return self.real.execute(query, params)


def test_a_stop_while_the_server_is_still_making_the_database_drops_it_once_made(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = os.environ["TECHVAULT_TEST_DATABASE_URL"]
    real = psycopg.connect
    blocker = real(base)  # holds template1, which CREATE DATABASE copies: the CREATE waits for it at the server
    blocker.execute("COMMENT ON DATABASE template1 IS 'default template for new databases'")
    watcher = real(base, autocommit=True)
    making: list[SentNotAnswered] = []
    asked: list[str] = []
    seen: list[str] = []  # what the helper saw, in order; anything else is what went wrong
    pids: dict[str, int] = {}  # the server sessions of the making and of the drop, as build_database opened them

    def first_sent_not_answered(*args: Any, **kwargs: Any) -> Any:
        connection = real(*args, **kwargs)
        if making:
            pids.setdefault("drop", connection.info.backend_pid)  # the next one build_database opens: its drop
            return connection
        pids["maker"] = connection.info.backend_pid
        making.append(SentNotAnswered(connection, asked))
        return making[0]

    def until(what: str, check: Callable[[], bool]) -> bool:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if check():
                seen.append(what)
                return True
            time.sleep(0.02)
        seen.append(f"no {what}")
        return False

    def one(query: str, *params: Any) -> Any:
        row = watcher.execute(query, params).fetchone()
        return row[0] if row else None

    def let_it_finish() -> None:
        """This CREATE waits for template1 at the server and the drop waits for this CREATE's session: then, and only
        then, template1 goes, the database is made, and its session ends, and with it the making."""
        try:
            if until("a maker", lambda: bool(making and asked)):
                maker = pids["maker"]
                until(
                    "the CREATE waiting",
                    lambda: one("SELECT wait_event_type FROM pg_stat_activity WHERE pid = %s", maker) == "Lock",
                )
                until(
                    "the drop waiting for it",  # this drop's own session, on the advisory lock, blocked by the maker
                    lambda: (
                        "drop" in pids
                        and bool(
                            one(
                                "SELECT wait_event = 'advisory' AND %s = ANY(pg_blocking_pids(pid))"
                                " FROM pg_stat_activity WHERE pid = %s",
                                maker,
                                pids["drop"],
                            )
                        )
                    ),
                )
            blocker.rollback()
            if asked:
                name = asked[0].removeprefix("CREATE DATABASE ")
                until(
                    "the database made", lambda: bool(one("SELECT count(*) FROM pg_database WHERE datname = %s", name))
                )
        finally:
            if making:
                making[0].real.close()

    monkeypatch.setattr(psycopg, "connect", first_sent_not_answered)
    helper = threading.Thread(target=let_it_finish, daemon=True)
    helper.start()
    left: tuple[list[str], list[str]] | None = None
    try:
        with pytest.raises(SystemExit), build_database(drop_within=12):
            pytest.fail("handed over")
        helper.join(15)
        name = asked[0].removeprefix("CREATE DATABASE ")
        suffix = name.removeprefix("tvtest_")
        left = _left(name, (f"tvapp_{suffix}", f"tvmig_{suffix}"))
    finally:
        helper.join(15)
        monkeypatch.undo()
        blocker.close()
        watcher.close()
        # whatever this test's run left, gone, the fixture's result taken first: the making's session is ended first
        # (a CREATE it is still at ends with it), then what it made is dropped
        with real(base, autocommit=True) as su:
            if "maker" in pids:
                su.execute("SELECT pg_terminate_backend(%s)", (pids["maker"],))
                deadline = time.monotonic() + 10
                while su.execute("SELECT 1 FROM pg_stat_activity WHERE pid = %s", (pids["maker"],)).fetchone():
                    assert time.monotonic() < deadline, f"the making's session {pids['maker']} did not end"
                    time.sleep(0.05)
            for query in asked:
                su.execute(f"DROP DATABASE IF EXISTS {query.removeprefix('CREATE DATABASE ')} WITH (FORCE)")
    assert seen == ["a maker", "the CREATE waiting", "the drop waiting for it", "the database made"], seen
    assert left == ([], [])  # the drop waited for the making, then dropped what it made


def test_a_first_connection_that_never_completes_fails_within_the_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    parts = urlsplit(os.environ["TECHVAULT_TEST_DATABASE_URL"])
    relay = Relay((parts.hostname or "127.0.0.1", parts.port or 5432), limit=30)
    relay.stop_passing()  # it takes the connection and passes nothing: the handshake never completes
    credentials = parts.netloc.rsplit("@", 1)[0] + "@" if "@" in parts.netloc else ""
    monkeypatch.setenv(
        "TECHVAULT_TEST_DATABASE_URL", urlunsplit(parts._replace(netloc=f"{credentials}127.0.0.1:{relay.port}"))
    )
    try:
        started = time.monotonic()
        with pytest.raises((psycopg.OperationalError, RuntimeError)), build_database(drop_within=8):
            pytest.fail("handed over")
        took = time.monotonic() - started
        assert took < 6, took  # a quarter of the bound to connect, then the drop's own try: not the server's pace
    finally:
        relay.speak.set()
        relay.close()
