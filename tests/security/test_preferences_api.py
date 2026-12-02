"""Personal preferences (R054): a browser session only, defaults without a row, partial writes, the language on the
user, validation, other members and workspaces untouched, and the workspace lock ADR-031 point 2 asks of writers."""

import json
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Account, Contract, LiveDatabase, bearer, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.preferences import DEFAULTS
from app.config import AppConfig
from app.main import create_app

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
        body = {"default_ai_policy": {"note": "remote_allowed"}}
        writer = threading.Thread(target=lambda: results.append(put(page, csrf, body).status_code))
        writer.start()
        deadline = time.monotonic() + 10
        while not egress_blocks(live_db, egress.info.backend_pid):
            assert time.monotonic() < deadline, "the write did not wait for the workspace row"
            time.sleep(0.02)
        assert saved_rows(live_db, account) == 0  # nothing of the write is visible while it waits
        egress.rollback()
    writer.join(10)
    assert results == [200]

    assert saved_rows(live_db, account) == 1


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
