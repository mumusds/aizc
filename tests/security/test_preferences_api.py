"""Personal preferences (R054): a browser session only, defaults without a row, partial writes, the language on the
user, validation, other members and workspaces untouched, and the workspace lock ADR-031 point 2 asks of writers."""

import json
import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any

import httpx2 as httpx
import pytest
from conftest import TEST_ORIGIN, Account, Contract, LiveDatabase, bearer, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from sqlalchemy import event

from app.api.preferences import DEFAULTS
from app.config import AppConfig
from app.main import create_app
from app.security.credentials import SESSION_COOKIE, digest, new_session_secret

PATH = "/api/v1/settings/preferences"
FACTORY = {
    "locale": "zh-CN",
    "timezone": "UTC",
    "auto_encrypt_weak": "encrypt",
    "short_text_enter": "search",
    "live_search_guard": True,
    "ai_output_locale": None,
    "appearance": {},
    "default_ai_policy": {},
}


@pytest.fixture
def app(live_config: AppConfig) -> Iterator[FastAPI]:
    built = create_app(live_config)
    yield built
    built.state.engine.dispose()


def signed_in(app: FastAPI, account: Account) -> tuple[TestClient, str]:
    page = browser(app)
    return page, sign_in(page, account)


def put(page: TestClient, csrf: str, body: Any) -> httpx.Response:
    return page.put(PATH, content=json.dumps(body), headers=writes(csrf) | {"Content-Type": "application/json"})


def test_a_user_who_saved_nothing_reads_the_defaults(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    page, _ = signed_in(app, account)
    response = page.get(PATH)
    assert response.status_code == 200
    assert contract.check("getPreferences", response) == FACTORY
    assert saved_rows(live_db, account) == 0  # nothing was written to read them


def test_the_defaults_are_the_tables_own(live_db: LiveDatabase, make_account: Callable[..., Account]) -> None:
    account = make_account()
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO user_settings(workspace_id, user_id) VALUES (%s, %s)", (account.workspace_id, account.user_id)
        )
        row = su.execute(
            f"SELECT {', '.join(DEFAULTS)} FROM user_settings WHERE user_id = %s",  # noqa: S608
            (account.user_id,),
        ).fetchone()
    assert row is not None
    assert dict(zip(DEFAULTS, row, strict=True)) == DEFAULTS


def test_a_partial_write_changes_only_what_it_gives_and_reads_back_in_another_session(
    app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    account = make_account()
    page, csrf = signed_in(app, account)
    first = put(page, csrf, {"locale": "en", "timezone": "Asia/Shanghai", "appearance": {"theme": "dark"}})
    assert first.status_code == 200, first.text
    expected = FACTORY | {"locale": "en", "timezone": "Asia/Shanghai", "appearance": {"theme": "dark"}}
    assert contract.check("setPreferences", first) == expected
    second = put(page, csrf, {"short_text_enter": "memo", "ai_output_locale": "zh-CN", "live_search_guard": False})
    expected |= {"short_text_enter": "memo", "ai_output_locale": "zh-CN", "live_search_guard": False}
    assert contract.check("setPreferences", second) == expected
    third = put(page, csrf, {"appearance": {"reader_font_size": 18}, "default_ai_policy": {"note": "remote_allowed"}})
    expected |= {"appearance": {"reader_font_size": 18}, "default_ai_policy": {"note": "remote_allowed"}}
    assert contract.check("setPreferences", third) == expected  # appearance is replaced as a whole
    cleared = put(page, csrf, {"default_ai_policy": {}, "ai_output_locale": None})
    expected |= {"default_ai_policy": {}, "ai_output_locale": None}
    assert contract.check("setPreferences", cleared) == expected
    elsewhere, _ = signed_in(app, account)
    assert contract.check("getPreferences", elsewhere.get(PATH)) == expected


def test_the_language_is_the_users_and_the_rest_stays_in_its_workspace(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    owner, colleague = make_account(), make_account()
    with live_db.admin() as su:  # the colleague is also a member of the owner's workspace
        su.execute("INSERT INTO memberships VALUES (%s, %s, 'member')", (owner.workspace_id, colleague.user_id))
    page, csrf = signed_in(app, owner)
    assert put(page, csrf, {"locale": "en", "short_text_enter": "memo"}).status_code == 200
    other, _ = signed_in(app, colleague)  # signs in to its own workspace
    assert contract.check("getPreferences", other.get(PATH)) == FACTORY
    with live_db.admin() as su:
        assert su.execute("SELECT locale FROM users WHERE id = %s", (owner.user_id,)).fetchone() == ("en",)
        rows = su.execute("SELECT workspace_id, user_id FROM user_settings WHERE short_text_enter = 'memo'").fetchall()
    assert [(owner.workspace_id, owner.user_id)] == [row for row in rows if owner.workspace_id in row]


def test_another_members_preferences_in_the_same_workspace_are_not_read_as_mine(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    owner, colleague = make_account(), make_account()
    with live_db.admin() as su:  # the colleague saved preferences in the owner's workspace; the owner saved none
        su.execute("INSERT INTO memberships VALUES (%s, %s, 'member')", (owner.workspace_id, colleague.user_id))
        su.execute(
            "INSERT INTO user_settings(workspace_id, user_id, auto_encrypt_weak, timezone)"
            " VALUES (%s, %s, 'prompt', %s)",
            (owner.workspace_id, colleague.user_id, "Europe/Berlin"),
        )
    page, _ = signed_in(app, owner)
    assert contract.check("getPreferences", page.get(PATH)) == FACTORY


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({}, "body"),
        ({"timezone": "Mars/Olympus"}, "body.timezone"),
        ({"timezone": "../../etc/passwd"}, "body.timezone"),
        ({"timezone": "posix/Europe/Berlin"}, "body.timezone"),
        ({"timezone": "right/UTC"}, "body.timezone"),
        ({"timezone": "localtime"}, "body.timezone"),
        ({"timezone": "posixrules"}, "body.timezone"),
        ({"default_ai_policy": {"note": "public"}}, "body.default_ai_policy.note"),
        ({"appearance": {"reader_font_size": 18.5}}, "body.appearance.reader_font_size"),
        ({"appearance": {"reader_font_size": True}}, "body.appearance.reader_font_size"),
        ({"default_ai_policy": {"secret": "remote_allowed"}}, "body.default_ai_policy"),
        ({"default_ai_policy": {"video": "remote_allowed"}}, "body.default_ai_policy.video.[key]"),
        ({"appearance": {"reader_font_size": "18"}}, "body.appearance.reader_font_size"),
        ({"appearance": {"reader_font_size": 25}}, "body.appearance.reader_font_size"),
        ({"live_search_guard": "no"}, "body.live_search_guard"),
        ({"locale": None}, "body.locale"),
        ({"locale": "fr"}, "body.locale"),
        ({"locale": "en", "extra": 1}, "body.extra"),
    ],
)
def test_a_write_the_contract_refuses_is_422_and_changes_nothing(
    app: FastAPI, make_account: Callable[..., Account], contract: Contract, body: dict[str, Any], field: str
) -> None:
    account = make_account()
    page, csrf = signed_in(app, account)
    response = put(page, csrf, body)
    assert response.status_code == 422, response.text
    assert field in contract.check("setPreferences", response)["error"]["details"]["fields"]
    assert contract.check("getPreferences", page.get(PATH)) == FACTORY


def test_every_policy_value_and_any_whole_number_font_size_is_accepted(
    app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    account = make_account()
    page, csrf = signed_in(app, account)
    policies = {"document": "local_only", "article": "remote_allowed", "note": "disabled"}
    for size in ("18", "18.0", "1.8e1"):  # the same JSON integer however it is written
        raw = f'{{"appearance": {{"reader_font_size": {size}}}, "default_ai_policy": {json.dumps(policies)}}}'
        response = page.put(PATH, content=raw, headers=writes(csrf) | {"Content-Type": "application/json"})
        assert response.status_code == 200, response.text
        body = contract.check("setPreferences", response)
        assert (body["appearance"], body["default_ai_policy"]) == ({"reader_font_size": 18}, policies)
    assert put(page, csrf, {"timezone": "America/Argentina/Buenos_Aires"}).json()["timezone"] == (
        "America/Argentina/Buenos_Aires"
    )


def test_rows_written_around_the_api_read_as_the_egress_counts_them(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    stored = {"article": None, "note": "bogus", "video": "remote_allowed", "secret": "remote_allowed"}
    stored |= {"image": "local_only"}
    appearance = {"theme": "neon", "list_density": "compact", "x": 1}
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO user_settings(workspace_id, user_id, default_ai_policy, appearance) VALUES (%s, %s, %s, %s)",
            (account.workspace_id, account.user_id, Jsonb(stored), Jsonb(appearance)),
        )
    page, csrf = signed_in(app, account)
    shown = contract.check("getPreferences", page.get(PATH))
    counted = {"article": "disabled", "note": "disabled", "secret": "disabled", "image": "local_only"}
    assert shown["default_ai_policy"] == counted
    assert shown["appearance"] == {"list_density": "compact"}
    assert put(page, csrf, {"locale": "en"}).status_code == 200  # such a row does not block other writes either


def test_changing_the_language_and_the_password_at_once_from_two_sessions(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    """The user row before any session row, in both: no deadlock (review T054-02, T054-R2-01)."""
    account = make_account()
    first, first_csrf = signed_in(app, account)
    second, second_csrf = signed_in(app, account)
    with live_db.admin() as su:  # the first session is old enough that authentication updates (and locks) it
        su.execute(
            """UPDATE sessions SET last_seen_at = now() - interval '10 minutes'
               WHERE id = (SELECT id FROM sessions WHERE user_id = %s ORDER BY created_at LIMIT 1)""",
            (account.user_id,),
        )
    at_user_row, go_on = threading.Event(), threading.Event()

    def pause(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if statement.lstrip().startswith("UPDATE users SET locale"):
            at_user_row.set()
            go_on.wait(10)

    results: dict[str, int] = {}
    event.listen(app.state.engine, "before_cursor_execute", pause)
    try:
        language = threading.Thread(
            target=lambda: results.__setitem__("locale", put(first, first_csrf, {"locale": "en"}).status_code)
        )
        language.start()
        assert at_user_row.wait(10)  # it holds its session row and is about to write the user row
        password = threading.Thread(
            target=lambda: results.__setitem__(
                "password",
                second.post(
                    "/api/v1/auth/password",
                    json={"current_password": account.password, "new_password": "n" * 16},
                    headers=writes(second_csrf),
                ).status_code,
            )
        )
        password.start()
        deadline = time.monotonic() + 10
        while "password" not in results and lock_waiters(live_db) < 1:  # done, or waiting for the user row
            assert time.monotonic() < deadline, "the password change neither finished nor waited"
            time.sleep(0.02)
        go_on.set()
        language.join(15)
        password.join(15)
    finally:
        go_on.set()
        event.remove(app.state.engine, "before_cursor_execute", pause)
    assert results == {"locale": 200, "password": 200}


def paused_at(app: FastAPI, prefix: str) -> tuple[threading.Event, threading.Event, Callable[..., None]]:
    """A hook that holds the request whose next statement starts with `prefix` until released."""
    reached, release = threading.Event(), threading.Event()

    def pause(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        if statement.lstrip().startswith(prefix) and not release.is_set():
            reached.set()
            release.wait(10)

    event.listen(app.state.engine, "before_cursor_execute", pause)
    return reached, release, pause


def login(app: FastAPI, account: Account, password: str) -> tuple[TestClient, int]:
    client = browser(app)
    response = client.post(
        "/api/v1/auth/login", json={"username": account.username, "password": password}, headers={"Origin": TEST_ORIGIN}
    )
    return client, response.status_code


def test_a_login_that_checked_the_old_password_loses_its_session_to_a_password_change(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    account = make_account()
    page, csrf = signed_in(app, account)
    reached, release, pause = paused_at(app, "UPDATE users SET last_login_at")  # checked, not yet committed
    results: dict[str, Any] = {}
    try:
        logging_in = threading.Thread(target=lambda: results.update(login=login(app, account, account.password)))
        logging_in.start()
        assert reached.wait(10)
        change = {"current_password": account.password, "new_password": "n" * 16}
        changing = threading.Thread(
            target=lambda: results.__setitem__(
                "change", page.post("/api/v1/auth/password", json=change, headers=writes(csrf)).status_code
            )
        )
        changing.start()
        deadline = time.monotonic() + 10
        while lock_waiters(live_db) < 1:  # the change waits for the user row the login holds
            assert time.monotonic() < deadline, "the password change did not wait for the login"
            time.sleep(0.02)
        release.set()
        logging_in.join(15)
        changing.join(15)
    finally:
        release.set()
        event.remove(app.state.engine, "before_cursor_execute", pause)
    client, status = results["login"]
    assert (status, results["change"]) == (200, 200)
    assert client.get("/api/v1/auth/me").status_code == 401  # its session was revoked with the others


def test_a_login_waiting_on_a_password_change_is_checked_against_the_new_password(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    account = make_account()
    page, csrf = signed_in(app, account)
    reached, release, pause = paused_at(app, "UPDATE users SET password_hash")
    results: dict[str, Any] = {}
    try:
        change = {"current_password": account.password, "new_password": "n" * 16}
        changing = threading.Thread(
            target=lambda: results.__setitem__(
                "change", page.post("/api/v1/auth/password", json=change, headers=writes(csrf)).status_code
            )
        )
        changing.start()
        assert reached.wait(10)
        logging_in = threading.Thread(target=lambda: results.update(login=login(app, account, account.password)))
        logging_in.start()
        deadline = time.monotonic() + 10
        while lock_waiters(live_db) < 1:  # the login waits for the user row before it reads the hash
            assert time.monotonic() < deadline, "the login did not wait for the password change"
            time.sleep(0.02)
        release.set()
        changing.join(15)
        logging_in.join(15)
    finally:
        release.set()
        event.remove(app.state.engine, "before_cursor_execute", pause)
    assert results["change"] == 200
    assert results["login"][1] == 401  # the old password, checked against the hash that committed


@pytest.mark.parametrize("second_gives", ["the old password", "the password the first set"])
def test_of_two_password_changes_at_once_the_second_is_refused_its_session_gone(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, second_gives: str
) -> None:
    account = make_account()
    first, first_csrf = signed_in(app, account)
    second, second_csrf = signed_in(app, account)
    reached, release, pause = paused_at(app, "UPDATE users SET password_hash")
    results: dict[str, int] = {}

    def change(page: TestClient, csrf: str, name: str, current: str, new_password: str) -> None:
        body = {"current_password": current, "new_password": new_password}
        results[name] = page.post("/api/v1/auth/password", json=body, headers=writes(csrf)).status_code

    try:
        one = threading.Thread(target=change, args=(first, first_csrf, "first", account.password, "a" * 16))
        one.start()
        assert reached.wait(10)
        current = account.password if second_gives == "the old password" else "a" * 16
        two = threading.Thread(target=change, args=(second, second_csrf, "second", current, "b" * 16))
        two.start()
        deadline = time.monotonic() + 10
        while lock_waiters(live_db) < 1:  # the second waits for the user row before it reads the hash
            assert time.monotonic() < deadline, "the second change did not wait for the first"
            time.sleep(0.02)
        release.set()
        one.join(15)
        two.join(15)
    finally:
        release.set()
        event.remove(app.state.engine, "before_cursor_execute", pause)
    assert results == {"first": 200, "second": 401}  # the first revoked the second's session before it got here
    assert login(app, account, "a" * 16)[1] == 200  # the first one's password stands
    assert first.get("/api/v1/auth/me").status_code == 200  # and so does its session


def test_a_failed_login_does_not_wait_for_the_user_row(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    """A wrong password is answered like an unknown user: checked without a lock, so it never queues (review R3-02)."""
    account = make_account()
    page, csrf = signed_in(app, account)
    reached, release, pause = paused_at(app, "UPDATE users SET password_hash")  # holds the user row
    results: dict[str, int] = {}
    try:
        change = {"current_password": account.password, "new_password": "n" * 16}
        changing = threading.Thread(
            target=lambda: results.update(
                change=page.post("/api/v1/auth/password", json=change, headers=writes(csrf)).status_code
            )
        )
        changing.start()
        assert reached.wait(10)
        started = time.monotonic()
        refused = login(app, account, "wrong " + account.password)[1]
        answered_in = time.monotonic() - started
        release.set()
        changing.join(15)
    finally:
        release.set()
        event.remove(app.state.engine, "before_cursor_execute", pause)
    assert refused == 401
    assert answered_in < 5  # answered while the row was still held
    assert results == {"change": 200}


def test_revoking_a_device_and_changing_the_password_at_once_from_two_others(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    """Both take the user row before any session row (review R3-03)."""
    account = make_account()
    a, a_csrf = signed_in(app, account)
    b, _ = signed_in(app, account)
    c, c_csrf = signed_in(app, account)
    with live_db.admin() as su:
        ids = [
            row[0]
            for row in su.execute(
                "SELECT id FROM sessions WHERE user_id = %s ORDER BY created_at", (account.user_id,)
            ).fetchall()
        ]
        su.execute("UPDATE sessions SET last_seen_at = now() - interval '10 minutes' WHERE id = %s", (ids[0],))
        # Rewrite B's and C's rows after A's, so a scan of the user's sessions meets A first: the batch revocation
        # then holds A when it waits for B, the order that deadlocked before revokeSession took the user row.
        su.execute("UPDATE sessions SET client = client WHERE id = ANY(%s)", (ids[1:],))
    reached, release, pause = paused_at(app, "UPDATE sessions SET last_seen_at")  # A, after revoking B
    results: dict[str, int] = {}
    try:
        target = f"/api/v1/auth/sessions/{ids[1]}"
        revoking = threading.Thread(
            target=lambda: results.update(revoke=a.delete(target, headers=writes(a_csrf)).status_code)
        )
        revoking.start()
        assert reached.wait(10)
        change = {"current_password": account.password, "new_password": "n" * 16}
        changing = threading.Thread(
            target=lambda: results.update(
                change=c.post("/api/v1/auth/password", json=change, headers=writes(c_csrf)).status_code
            )
        )
        changing.start()
        deadline = time.monotonic() + 10
        while not waits_behind(live_db, "SELECT password_hash FROM users", "UPDATE sessions SET revoked_at"):
            assert time.monotonic() < deadline, "the password change did not wait for the user row the revoke holds"
            time.sleep(0.02)
        release.set()
        revoking.join(15)
        changing.join(15)
    finally:
        release.set()
        event.remove(app.state.engine, "before_cursor_execute", pause)
    assert results == {"revoke": 200, "change": 200}
    assert b.get("/api/v1/auth/me").status_code == 401


def test_two_devices_signing_each_other_out_at_once_leaves_the_first_signed_in(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    account = make_account()
    a, a_csrf = signed_in(app, account)
    b, b_csrf = signed_in(app, account)
    with live_db.admin() as su:
        ids = [
            row[0]
            for row in su.execute(
                "SELECT id FROM sessions WHERE user_id = %s ORDER BY created_at", (account.user_id,)
            ).fetchall()
        ]
    reached, release, pause = paused_at(app, "UPDATE sessions SET revoked_at")  # A holds the user row
    results: dict[str, int] = {}
    try:
        a_out_b = threading.Thread(
            target=lambda: results.update(
                a=a.delete(f"/api/v1/auth/sessions/{ids[1]}", headers=writes(a_csrf)).status_code
            )
        )
        a_out_b.start()
        assert reached.wait(10)
        b_out_a = threading.Thread(
            target=lambda: results.update(
                b=b.delete(f"/api/v1/auth/sessions/{ids[0]}", headers=writes(b_csrf)).status_code
            )
        )
        b_out_a.start()
        deadline = time.monotonic() + 10
        while not waits_behind(live_db, "SELECT 1 FROM users"):
            assert time.monotonic() < deadline, "B did not wait for the user row A holds"
            time.sleep(0.02)
        release.set()
        a_out_b.join(15)
        b_out_a.join(15)
    finally:
        release.set()
        event.remove(app.state.engine, "before_cursor_execute", pause)
    assert results == {"a": 200, "b": 401}  # B was signed out before it got its turn
    assert a.get("/api/v1/auth/me").status_code == 200


def test_a_privacy_write_queued_behind_the_egress_is_refused_once_its_session_is_gone(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    queued, queued_csrf = signed_in(app, account)
    other, other_csrf = signed_in(app, account)
    assert put(queued, queued_csrf, {"default_ai_policy": {"note": "local_only"}}).status_code == 200
    results: list[int] = []
    with live_db.admin() as egress:  # holds the workspace row, as the egress's last decision does
        egress.autocommit = False
        egress.execute("SELECT 1 FROM workspaces WHERE id = %s FOR SHARE", (account.workspace_id,))
        loosen = {"default_ai_policy": {"note": "remote_allowed"}}
        writer = threading.Thread(target=lambda: results.append(put(queued, queued_csrf, loosen).status_code))
        writer.start()
        deadline = time.monotonic() + 10
        while not egress_blocks(live_db, egress.info.backend_pid):
            assert time.monotonic() < deadline, "the write did not queue"
            time.sleep(0.02)
        change = {"current_password": account.password, "new_password": "n" * 16}  # signs the queued device out
        assert other.post("/api/v1/auth/password", json=change, headers=writes(other_csrf)).status_code == 200
        egress.rollback()
    writer.join(10)
    assert results == [401]
    assert contract.check("getPreferences", other.get(PATH))["default_ai_policy"] == {"note": "local_only"}


def test_a_write_of_language_and_policy_waiting_on_a_password_change_is_refused(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    """The session check comes after the last lock the write waits for: here the user row (review C01)."""
    account = make_account()
    changer, changer_csrf = signed_in(app, account)
    writer, writer_csrf = signed_in(app, account)
    assert put(writer, writer_csrf, {"default_ai_policy": {"note": "local_only"}}).status_code == 200
    with live_db.admin() as su:  # the writer's session is due a refresh: taken before the user row, it would deadlock
        su.execute(
            """UPDATE sessions SET last_seen_at = now() - interval '10 minutes'
               WHERE id = (SELECT id FROM sessions WHERE user_id = %s ORDER BY created_at DESC LIMIT 1)""",
            (account.user_id,),
        )
    reached, release, pause = paused_at(app, "UPDATE users SET password_hash")  # the change holds the user row
    results: dict[str, int] = {}
    try:
        change = {"current_password": account.password, "new_password": "n" * 16}
        changing = threading.Thread(
            target=lambda: results.update(
                change=changer.post("/api/v1/auth/password", json=change, headers=writes(changer_csrf)).status_code
            )
        )
        changing.start()
        assert reached.wait(10)
        both = {"locale": "en", "default_ai_policy": {"note": "remote_allowed"}}
        writing = threading.Thread(target=lambda: results.update(write=put(writer, writer_csrf, both).status_code))
        writing.start()
        deadline = time.monotonic() + 10
        while not waits_behind(live_db, "SELECT 1 FROM users"):  # behind the change, the only other session here
            assert time.monotonic() < deadline, "the write did not wait for the user row the change holds"
            time.sleep(0.02)
        release.set()
        changing.join(15)
        writing.join(15)
    finally:
        release.set()
        event.remove(app.state.engine, "before_cursor_execute", pause)
    assert results == {"change": 200, "write": 401}  # the change signed the writer out before its turn
    kept = contract.check("getPreferences", changer.get(PATH))
    assert (kept["locale"], kept["default_ai_policy"]) == ("zh-CN", {"note": "local_only"})


def test_a_password_change_whose_session_ran_out_while_it_waited_is_refused(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    account = make_account()
    first, first_csrf = signed_in(app, account)
    second, second_csrf = signed_in(app, account)
    reached, release, pause = paused_at(app, "INSERT INTO user_settings")  # it wrote the user row: holds it
    results: dict[str, int] = {}
    body = {"locale": "en", "short_text_enter": "memo"}
    try:
        holding = threading.Thread(target=lambda: results.update(locale=put(first, first_csrf, body).status_code))
        holding.start()
        assert reached.wait(10)
        change = {"current_password": account.password, "new_password": "n" * 16}
        changing = threading.Thread(
            target=lambda: results.update(
                change=second.post("/api/v1/auth/password", json=change, headers=writes(second_csrf)).status_code
            )
        )
        changing.start()
        deadline = time.monotonic() + 10
        while not waits_behind(live_db, "SELECT password_hash FROM users"):
            assert time.monotonic() < deadline, "the password change did not wait for the user row"
            time.sleep(0.02)
        with live_db.admin() as su:  # the second device's session runs out while it waits
            su.execute(
                """UPDATE sessions SET expires_at = clock_timestamp() WHERE id =
                   (SELECT id FROM sessions WHERE user_id = %s ORDER BY created_at OFFSET 1 LIMIT 1)""",
                (account.user_id,),
            )
        release.set()
        holding.join(15)
        changing.join(15)
    finally:
        release.set()
        event.remove(app.state.engine, "before_cursor_execute", pause)
    assert results == {"locale": 200, "change": 401}
    assert login(app, account, account.password)[1] == 200  # the password did not change
    assert first.get("/api/v1/auth/me").status_code == 200  # and the other device stays signed in


def test_the_device_list_shows_this_use_of_a_session_idle_for_a_while(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    account = make_account()
    idle, _ = signed_in(app, account)
    signed_in(app, account)  # another device, used just now
    with live_db.admin() as su:
        first = su.execute(
            "SELECT id FROM sessions WHERE user_id = %s ORDER BY created_at LIMIT 1", (account.user_id,)
        ).fetchone()
        assert first
        su.execute("UPDATE sessions SET last_seen_at = now() - interval '1 day' WHERE id = %s", (first[0],))
    listed = idle.get("/api/v1/auth/sessions").json()["items"]
    assert listed[0]["current"] is True  # this use counts, so it comes first
    shown = datetime.fromisoformat(listed[0]["last_seen_at"])
    with live_db.admin() as su:
        recorded = su.execute("SELECT last_seen_at, now() FROM sessions WHERE id = %s", (first[0],)).fetchone()
    assert recorded is not None
    assert recorded[1] - shown < timedelta(minutes=1)  # shown as used now, not a day ago
    assert recorded[1] - recorded[0] < timedelta(minutes=1)  # and recorded so


def test_the_language_follows_the_user_into_another_workspace_and_the_rest_stays(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account, other = make_account(), make_account()
    page, csrf = signed_in(app, account)  # in the account's own workspace
    secret = new_session_secret()
    with live_db.admin() as su:  # the same user, also a member of another workspace, with a session there
        su.execute("INSERT INTO memberships VALUES (%s, %s, 'member')", (other.workspace_id, account.user_id))
        su.execute(
            """INSERT INTO sessions(workspace_id, user_id, secret_hash, expires_at, client)
               VALUES (%s, %s, %s, now() + interval '1 day', 'test')""",
            (other.workspace_id, account.user_id, digest(secret)),
        )
    there = browser(app)
    there.cookies.set(SESSION_COOKIE, secret)
    assert put(page, csrf, {"locale": "en", "auto_encrypt_weak": "prompt"}).status_code == 200
    assert contract.check("getPreferences", there.get(PATH)) == FACTORY | {"locale": "en"}
    assert contract.check("getPreferences", page.get(PATH))["auto_encrypt_weak"] == "prompt"


@pytest.mark.parametrize("zone", ["", "Mars/Olympus", "posix/Europe/Berlin", "x" * 80])
def test_a_stored_zone_that_is_no_iana_name_reads_as_utc_and_does_not_block_writes(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract, zone: str
) -> None:
    account = make_account()
    with live_db.admin() as su:
        su.execute(
            "INSERT INTO user_settings(workspace_id, user_id, timezone) VALUES (%s, %s, %s)",
            (account.workspace_id, account.user_id, zone),
        )
    page, csrf = signed_in(app, account)
    assert contract.check("getPreferences", page.get(PATH))["timezone"] == "UTC"
    written = put(page, csrf, {"default_ai_policy": {"note": "disabled"}})
    assert written.status_code == 200
    assert contract.check("getPreferences", page.get(PATH))["default_ai_policy"] == {"note": "disabled"}


def test_secret_may_be_written_only_as_disabled(app: FastAPI, make_account: Callable[..., Account]) -> None:
    account = make_account()
    page, csrf = signed_in(app, account)
    response = put(page, csrf, {"default_ai_policy": {"secret": "disabled", "document": "remote_allowed"}})
    assert response.status_code == 200
    assert response.json()["default_ai_policy"] == {"secret": "disabled", "document": "remote_allowed"}


def test_only_a_browser_session_with_its_csrf_token_may_read_or_write(
    app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    account = make_account()
    page, csrf = signed_in(app, account)
    token = page.post(
        "/api/v1/tokens",
        json={"name": "cli", "scopes": ["settings:admin"], "expires_at": "2099-01-01T00:00:00Z"},
        headers=writes(csrf),
    ).json()["token"]
    api = TestClient(app, base_url="https://testserver")
    for response in (api.get(PATH, headers=bearer(token)), api.put(PATH, json={"locale": "en"}, headers=bearer(token))):
        assert (response.status_code, contract.check("getPreferences", response)["error"]["code"]) == (
            403,
            "session_required",
        )
    no_csrf = page.put(PATH, json={"locale": "en"}, headers={"Origin": "https://testserver"})
    assert (no_csrf.status_code, no_csrf.json()["error"]["code"]) == (403, "csrf_failed")
    assert browser(app).get(PATH).status_code == 401
    assert contract.check("getPreferences", page.get(PATH))["locale"] == "zh-CN"


def test_a_write_waits_for_a_request_holding_the_workspace_row(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    """ADR-031 point 2: the egress's last decision holds the workspace row FOR SHARE until the request is written."""
    account = make_account()
    page, csrf = signed_in(app, account)
    results: list[int] = []
    with live_db.admin() as egress:
        egress.autocommit = False
        egress.execute("SELECT 1 FROM workspaces WHERE id = %s FOR SHARE", (account.workspace_id,))
        body = {"locale": "en", "default_ai_policy": {"note": "remote_allowed"}}
        writer = threading.Thread(target=lambda: results.append(put(page, csrf, body).status_code))
        writer.start()
        deadline = time.monotonic() + 10
        while not egress_blocks(live_db, egress.info.backend_pid):
            assert time.monotonic() < deadline, "the write did not wait for the workspace row"
            time.sleep(0.02)
        assert written_tables(live_db, egress.info.backend_pid) == set()  # the lock comes before any write
        egress.rollback()
    writer.join(10)
    assert results == [200]

    assert saved_rows(live_db, account) == 1


def test_a_foreign_key_check_on_the_workspace_does_not_hold_a_write_up(
    app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    """FOR NO KEY UPDATE, not FOR UPDATE: an insert into the workspace (its key check holds FOR KEY SHARE) goes on."""
    account = make_account()
    page, csrf = signed_in(app, account)
    results: list[int] = []
    with live_db.admin() as inserting:
        inserting.autocommit = False
        inserting.execute("SELECT 1 FROM workspaces WHERE id = %s FOR KEY SHARE", (account.workspace_id,))
        writer = threading.Thread(target=lambda: results.append(put(page, csrf, {"locale": "en"}).status_code))
        writer.start()
        writer.join(5)
        assert results == [200]  # done while the key share is still held
        inserting.rollback()


def written_tables(live_db: LiveDatabase, holder: int) -> set[str]:
    """Of users and user_settings, those the session waiting behind `holder` has written (row exclusive locks)."""
    with live_db.admin() as su:
        rows = su.execute(
            """SELECT c.relname FROM pg_locks l JOIN pg_class c ON c.oid = l.relation
               WHERE l.pid IN (SELECT pid FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid)))
                 AND l.mode = 'RowExclusiveLock' AND c.relname IN ('users', 'user_settings')""",
            (holder,),
        ).fetchall()
    return {row[0] for row in rows}


def waits_behind(live_db: LiveDatabase, waiting: str, holding: str = "") -> bool:
    """Whether a session running a statement that starts with `waiting` waits for one whose last statement starts
    with `holding` (any, when empty)."""
    with live_db.admin() as su:  # only this test database's sessions of this run's runtime role
        row = su.execute(
            """SELECT count(*) FROM pg_stat_activity w JOIN pg_stat_activity h ON h.pid = ANY(pg_blocking_pids(w.pid))
               WHERE w.datname = current_database() AND h.datname = current_database()
                 AND w.usename = %s AND h.usename = %s AND ltrim(w.query) LIKE %s AND ltrim(h.query) LIKE %s""",
            (live_db.app_role, live_db.app_role, waiting + "%", holding + "%"),
        ).fetchone()
    return bool(row and row[0] > 0)


def lock_waiters(live_db: LiveDatabase) -> int:
    with live_db.admin() as su:
        row = su.execute(
            "SELECT count(*) FROM pg_stat_activity"
            " WHERE datname = current_database() AND usename = %s AND wait_event_type = 'Lock'",
            (live_db.app_role,),
        ).fetchone()
    return int(row[0]) if row else 0


def egress_blocks(live_db: LiveDatabase, holder: int) -> bool:
    with live_db.admin() as su:
        row = su.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE %s = ANY(pg_blocking_pids(pid))", (holder,)
        ).fetchone()
    return row is not None and row[0] > 0


def saved_rows(live_db: LiveDatabase, account: Account) -> int:
    with live_db.admin() as su:
        row = su.execute("SELECT count(*) FROM user_settings WHERE user_id = %s", (account.user_id,)).fetchone()
    assert row is not None
    return int(row[0])
