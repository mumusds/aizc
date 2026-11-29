"""Login, browser sessions, CSRF and Origin checks, password changes and the device list (R025, docs/17 section 5)."""

import hashlib
import uuid
from collections.abc import Callable
from http.cookies import SimpleCookie

import httpx2 as httpx
import psycopg
import pytest
from conftest import TEST_ORIGIN, Account, Contract, LiveDatabase, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
LOGOUT = "/api/v1/auth/logout"
PASSWORD = "/api/v1/auth/password"
SESSIONS = "/api/v1/auth/sessions"


def login(client: TestClient, username: str, password: str, origin: str | None = TEST_ORIGIN) -> httpx.Response:
    headers = {"Origin": origin} if origin else {}
    return client.post(LOGIN, json={"username": username, "password": password}, headers=headers)


def test_login_sets_a_locked_down_session_cookie_and_stores_only_its_digest(
    client: TestClient, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    response = client.post(
        LOGIN, json={"username": account.username, "password": account.password}, headers={"Origin": TEST_ORIGIN}
    )
    assert response.status_code == 200
    body = contract.check("login", response)
    assert body["id"] == str(account.user_id) and body["workspace_id"] == str(account.workspace_id)
    assert body["csrf_token"] and body["is_admin"] is False and body["vault_configured"] is False

    cookie = SimpleCookie(response.headers["set-cookie"])["tv_session"]
    assert cookie["httponly"] and cookie["secure"] and cookie["samesite"].lower() == "lax"
    assert cookie["path"] == "/" and cookie["max-age"] == str(30 * 24 * 3600)
    with psycopg.connect(live_db.admin_url) as su:
        row = su.execute("SELECT secret_hash, client FROM sessions WHERE user_id = %s", (account.user_id,)).fetchone()
    assert row == (hashlib.sha256(cookie.value.encode()).hexdigest(), "Firefox · Linux")


def test_unknown_user_wrong_password_and_disabled_account_look_the_same(
    client: TestClient, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account, disabled = make_account(), make_account()
    with psycopg.connect(live_db.admin_url) as su:
        su.execute("UPDATE users SET disabled_at = now() WHERE id = %s", (disabled.user_id,))
    answers = [
        login(client, "nobody-" + uuid.uuid4().hex[:6], "whatever-password"),
        login(client, account.username, account.password + "x"),
        login(client, disabled.username, disabled.password),
    ]
    bodies = []
    for response in answers:
        assert response.status_code == 401
        error = contract.check("login", response)["error"]
        bodies.append((error["code"], error["message"]))
        assert "set-cookie" not in response.headers
    assert len(set(bodies)) == 1


def test_repeated_failures_lock_the_account_for_a_while(
    client: TestClient, make_account: Callable[..., Account], contract: Contract
) -> None:
    account, bystander = make_account(), make_account()
    for _ in range(5):
        assert login(client, account.username, "wrong-password").status_code == 401
    blocked = login(client, account.username, account.password)
    assert blocked.status_code == 429
    assert contract.check("login", blocked)["error"]["code"] == "rate_limited"
    assert 0 < int(blocked.headers["retry-after"]) <= 15 * 60
    # Different capitalisation is the same account for the limiter; other accounts are unaffected.
    assert login(client, account.username.upper(), account.password).status_code == 429
    assert login(client, bystander.username, bystander.password).status_code == 200


def test_cross_site_login_is_refused(client: TestClient, make_account: Callable[..., Account]) -> None:
    account = make_account()
    response = login(client, account.username, account.password, origin="https://evil.example")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "origin_mismatch"
    # Programs without a browser send no Origin header and may log in.
    assert login(client, account.username, account.password, origin=None).status_code == 200


def test_writes_with_the_cookie_need_csrf_token_and_our_origin(
    client: TestClient, make_account: Callable[..., Account], contract: Contract
) -> None:
    csrf = sign_in(client, make_account())
    attempts = {
        "csrf_failed": {"Origin": TEST_ORIGIN},
        "origin_mismatch": {"Origin": "https://evil.example", "X-CSRF-Token": csrf},
    }
    for code, headers in attempts.items():
        response = client.post(LOGOUT, headers=headers)
        assert response.status_code == 403
        assert contract.check("logout", response)["error"]["code"] == code
    no_origin = client.post(LOGOUT, headers={"X-CSRF-Token": csrf})
    assert no_origin.status_code == 403 and no_origin.json()["error"]["code"] == "origin_mismatch"
    wrong_token = client.post(LOGOUT, headers=writes(csrf[::-1]))
    assert wrong_token.status_code == 403 and wrong_token.json()["error"]["code"] == "csrf_failed"
    assert client.get(ME).status_code == 200  # none of the refused attempts signed us out


def test_current_user_and_logout(client: TestClient, make_account: Callable[..., Account], contract: Contract) -> None:
    account = make_account()
    anonymous = client.get(ME)
    assert anonymous.status_code == 401
    assert contract.check("currentUser", anonymous)["error"]["code"] == "unauthenticated"
    csrf = sign_in(client, account)
    me = client.get(ME)
    assert me.status_code == 200
    assert contract.check("currentUser", me)["csrf_token"] == csrf
    out = client.post(LOGOUT, headers=writes(csrf))
    assert out.status_code == 200 and contract.check("logout", out) == {"ok": True}
    assert 'tv_session=""' in out.headers["set-cookie"] or "Max-Age=0" in out.headers["set-cookie"]
    assert client.get(ME).status_code == 401


def test_a_revoked_or_expired_session_cookie_is_useless(
    live_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    account = make_account()
    first, second = browser(live_app), browser(live_app)
    sign_in(first, account)
    csrf = sign_in(second, account)
    stolen = first.cookies.get("tv_session")
    assert second.post(LOGOUT, headers=writes(csrf)).status_code == 200
    with psycopg.connect(live_db.admin_url) as su:
        su.execute(
            "UPDATE sessions SET expires_at = now() - interval '1 second' WHERE secret_hash = %s",
            (hashlib.sha256(str(stolen).encode()).hexdigest(),),
        )
    assert first.get(ME).status_code == 401
    assert second.get(ME).status_code == 401


def test_disabling_a_user_or_workspace_ends_existing_sessions(
    live_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    by_user, by_workspace = make_account(), make_account()
    a, b = browser(live_app), browser(live_app)
    sign_in(a, by_user)
    sign_in(b, by_workspace)
    with psycopg.connect(live_db.admin_url) as su:
        su.execute("UPDATE users SET disabled_at = now() WHERE id = %s", (by_user.user_id,))
        su.execute("UPDATE workspaces SET disabled_at = now() WHERE id = %s", (by_workspace.workspace_id,))
    assert a.get(ME).status_code == 401
    assert b.get(ME).status_code == 401


def test_changing_the_password_signs_out_other_devices_only(
    live_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    here, elsewhere = browser(live_app), browser(live_app)
    csrf = sign_in(here, account)
    sign_in(elsewhere, account)
    wrong = here.post(PASSWORD, json={"current_password": "not-it", "new_password": "n" * 16}, headers=writes(csrf))
    assert wrong.status_code == 422
    assert contract.check("changePassword", wrong)["error"]["code"] == "current_password_invalid"
    new_password = "a brand new passphrase"
    changed = here.post(
        PASSWORD, json={"current_password": account.password, "new_password": new_password}, headers=writes(csrf)
    )
    assert changed.status_code == 200 and contract.check("changePassword", changed) == {"ok": True}
    assert here.get(ME).status_code == 200
    assert elsewhere.get(ME).status_code == 401
    assert login(browser(live_app), account.username, account.password).status_code == 401
    assert login(browser(live_app), account.username, new_password).status_code == 200
    with psycopg.connect(live_db.admin_url) as su:
        stored = su.execute("SELECT password_hash FROM users WHERE id = %s", (account.user_id,)).fetchone()
    assert stored and stored[0].startswith("$argon2id$") and new_password not in stored[0]


def test_short_new_passwords_are_rejected_without_echoing_input(
    client: TestClient, make_account: Callable[..., Account], contract: Contract
) -> None:
    account = make_account()
    csrf = sign_in(client, account)
    response = client.post(
        PASSWORD, json={"current_password": account.password, "new_password": "short"}, headers=writes(csrf)
    )
    assert response.status_code == 422
    error = contract.check("changePassword", response)["error"]
    assert error["code"] == "invalid_request" and error["details"] == {"fields": ["body.new_password"]}
    assert account.password not in response.text


def test_device_list_shows_each_session_and_marks_this_one(
    live_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    account = make_account()
    laptop = browser(live_app)
    phone = browser(
        live_app,
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
        "Version/18.5 Mobile/15E148 Safari/604.1",
    )
    csrf = sign_in(laptop, account)
    sign_in(phone, account)
    listed = laptop.get(SESSIONS)
    assert listed.status_code == 200
    items = contract.check("listSessions", listed)["items"]
    assert sorted((i["client"], i["current"]) for i in items) == [("Firefox · Linux", True), ("Safari · iOS", False)]
    assert all(i["created_at"] <= i["last_seen_at"] < i["expires_at"] for i in items)

    other = next(i for i in items if not i["current"])
    revoked = laptop.delete(f"{SESSIONS}/{other['id']}", headers=writes(csrf))
    assert revoked.status_code == 200 and contract.check("revokeSession", revoked) == {"ok": True}
    assert phone.get(ME).status_code == 401
    again = laptop.delete(f"{SESSIONS}/{other['id']}", headers=writes(csrf))
    assert again.status_code == 404 and contract.check("revokeSession", again)["error"]["code"] == "not_found"


def test_sessions_of_another_workspace_cannot_be_seen_or_revoked(
    live_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    alice, mallory = make_account(), make_account()
    alice_browser, mallory_browser = browser(live_app), browser(live_app)
    sign_in(alice_browser, alice)
    alice_session = next(i["id"] for i in alice_browser.get(SESSIONS).json()["items"] if i["current"])
    csrf = sign_in(mallory_browser, mallory)
    assert alice_session not in {i["id"] for i in mallory_browser.get(SESSIONS).json()["items"]}
    response = mallory_browser.delete(f"{SESSIONS}/{alice_session}", headers=writes(csrf))
    assert response.status_code == 404
    assert contract.check("revokeSession", response)["error"]["code"] == "not_found"
    assert alice_browser.get(ME).status_code == 200


def test_vault_flag_comes_from_the_callers_own_key_through_row_level_security(
    live_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    """user_keys is readable only with app.workspace_id and app.user_id set to the owner, so this fails if the
    request transaction does not set its context, or sets someone else's."""
    owner, other = make_account(), make_account()
    with psycopg.connect(live_db.admin_url) as su:
        su.execute(
            """INSERT INTO user_keys(workspace_id, owner_user_id, key_version, public_key, wrapped_private_key,
                                     recovery_wrapped_private_key, kdf)
               VALUES (%s, %s, 1, %s, %s, %s, '{"alg":"argon2id","salt":"c2FsdA","opslimit":3,"memlimit":67108864}')""",
            (owner.workspace_id, owner.user_id, b"k" * 32, b"wrapped", b"recovery"),
        )
    owner_page, other_page = browser(live_app), browser(live_app)
    sign_in(owner_page, owner)
    sign_in(other_page, other)
    assert owner_page.get(ME).json()["vault_configured"] is True
    assert other_page.get(ME).json()["vault_configured"] is False


def test_unknown_users_cost_the_same_password_check(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, make_account: Callable[..., Account]
) -> None:
    from app.security import passwords

    calls: list[str | None] = []
    real = passwords.verify_password

    def counting(stored: str | None, password: str) -> bool:
        calls.append(stored)
        return real(stored, password)

    monkeypatch.setattr("app.api.auth.verify_password", counting)
    assert login(client, "nobody-" + uuid.uuid4().hex[:6], "whatever-password").status_code == 401
    account = make_account()
    assert login(client, account.username, "wrong-password").status_code == 401
    assert len(calls) == 2 and calls[0] is None and calls[1] is not None
