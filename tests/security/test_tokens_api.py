"""Access tokens: stored as digests, limited by scope, revoked at once, kept to their workspace (R025, J11)."""

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx2 as httpx
import psycopg
from conftest import Account, Contract, LiveDatabase, bearer, browser, sign_in, writes
from fastapi import FastAPI
from fastapi.testclient import TestClient

TOKENS = "/api/v1/tokens"
ME = "/api/v1/auth/me"


def later(days: int = 30) -> str:
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


def create(client: TestClient, csrf: str, scopes: list[str], name: str = "cli") -> httpx.Response:
    return client.post(TOKENS, json={"name": name, "scopes": scopes, "expires_at": later()}, headers=writes(csrf))


def issue(client: TestClient, csrf: str, scopes: list[str]) -> tuple[str, str]:
    response = create(client, csrf, scopes)
    assert response.status_code == 201, response.text
    body = response.json()
    return body["token"], body["info"]["id"]


def test_token_plaintext_is_shown_once_and_only_its_digest_is_stored(
    client: TestClient, make_account: Callable[..., Account], live_db: LiveDatabase, contract: Contract
) -> None:
    account = make_account()
    csrf = sign_in(client, account)
    response = create(client, csrf, ["resource:read", "search:read"])
    assert response.status_code == 201
    body = contract.check("createToken", response)
    token, info = body["token"], body["info"]
    assert info["scopes"] == ["resource:read", "search:read"] and info["revoked"] is False
    with psycopg.connect(live_db.admin_url) as su:
        row = su.execute("SELECT * FROM api_tokens WHERE id = %s", (info["id"],)).fetchone()
    assert row is not None and hashlib.sha256(token.encode()).hexdigest() in row
    assert all(token not in str(value) for value in row)
    listed = client.get(TOKENS)
    assert listed.status_code == 200
    items = contract.check("listTokens", listed)["items"]
    assert [i["id"] for i in items] == [info["id"]] and token not in listed.text


def test_a_token_works_without_cookie_or_csrf_but_only_within_its_scopes(
    live_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    account = make_account()
    page = browser(live_app)
    reader, _ = issue(page, sign_in(page, account), ["resource:read"])
    cli = browser(live_app)  # no cookies
    me = cli.get(ME, headers=bearer(reader))
    assert me.status_code == 200
    assert contract.check("currentUser", me)["id"] == str(account.user_id)
    refused = cli.get(TOKENS, headers=bearer(reader))
    assert refused.status_code == 403
    error = contract.check("listTokens", refused)["error"]
    assert error["code"] == "insufficient_scope" and error["details"] == {"required_scopes": ["settings:admin"]}
    admin, _ = issue(page, sign_in(page, account), ["settings:admin"])
    assert (
        cli.post(
            TOKENS, json={"name": "x", "scopes": ["usage:read"], "expires_at": later()}, headers=bearer(admin)
        ).status_code
        == 403
    )
    allowed = cli.post(
        TOKENS, json={"name": "x", "scopes": ["settings:admin"], "expires_at": later()}, headers=bearer(admin)
    )
    assert allowed.status_code == 201  # no CSRF header needed for bearer requests


def test_tokens_cannot_use_browser_only_operations(
    live_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    account = make_account()
    page = browser(live_app)
    token, _ = issue(page, sign_in(page, account), sorted(["settings:admin", "resource:read"]))
    cli = browser(live_app)
    for operation, response in (
        ("listSessions", cli.get("/api/v1/auth/sessions", headers=bearer(token))),
        (
            "changePassword",
            cli.post(
                "/api/v1/auth/password",
                json={"current_password": account.password, "new_password": "p" * 20},
                headers=bearer(token),
            ),
        ),
    ):
        assert response.status_code == 403
        assert contract.check(operation, response)["error"]["code"] == "session_required"


def test_revoking_a_token_takes_effect_on_the_next_request(
    live_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    account = make_account()
    page = browser(live_app)
    csrf = sign_in(page, account)
    token, token_id = issue(page, csrf, ["resource:read"])
    cli = browser(live_app)
    assert cli.get(ME, headers=bearer(token)).status_code == 200
    revoked = page.delete(f"{TOKENS}/{token_id}", headers=writes(csrf))
    assert revoked.status_code == 200 and contract.check("revokeToken", revoked) == {"ok": True}
    after = cli.get(ME, headers=bearer(token))
    assert after.status_code == 401
    assert contract.check("currentUser", after)["error"]["code"] == "unauthenticated"
    assert page.delete(f"{TOKENS}/{token_id}", headers=writes(csrf)).status_code == 200  # revoking twice is fine
    assert [i["revoked"] for i in page.get(TOKENS).json()["items"]] == [True]


def test_logout_with_a_token_revokes_that_token(live_app: FastAPI, make_account: Callable[..., Account]) -> None:
    account = make_account()
    page = browser(live_app)
    token, _ = issue(page, sign_in(page, account), ["resource:read"])
    cli = browser(live_app)
    assert cli.post("/api/v1/auth/logout", headers=bearer(token)).status_code == 200
    assert cli.get(ME, headers=bearer(token)).status_code == 401
    assert page.get(ME).status_code == 200  # the browser session is a different credential


def test_expired_malformed_and_unknown_tokens_are_refused(
    live_app: FastAPI, make_account: Callable[..., Account], live_db: LiveDatabase
) -> None:
    account = make_account()
    page = browser(live_app)
    token, token_id = issue(page, sign_in(page, account), ["resource:read"])
    with psycopg.connect(live_db.admin_url) as su:
        su.execute("UPDATE api_tokens SET expires_at = now() - interval '1 second' WHERE id = %s", (token_id,))
    cli = browser(live_app)
    for headers in (
        bearer(token),
        bearer("tvp_" + "A" * 43),
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Bearer"},
    ):
        response = cli.get(ME, headers=headers)
        assert response.status_code == 401, headers


def test_token_requests_are_validated_against_the_contract(
    client: TestClient, make_account: Callable[..., Account], contract: Contract
) -> None:
    csrf = sign_in(client, make_account())
    bad_bodies = [
        {"name": "x", "scopes": ["instance:admin"], "expires_at": later()},
        {"name": "x", "scopes": [], "expires_at": later()},
        {"name": "x", "scopes": ["resource:read", "resource:read"], "expires_at": later()},
        {"name": "", "scopes": ["resource:read"], "expires_at": later()},
        {"name": "x", "scopes": ["resource:read"], "expires_at": "2099-01-01T00:00:00"},  # no time zone
        {"name": "x", "scopes": ["resource:read"], "expires_at": later(), "token": "chosen-by-caller"},
    ]
    for body in bad_bodies:
        response = client.post(TOKENS, json=body, headers=writes(csrf))
        assert response.status_code == 422, body
        assert contract.check("createToken", response)["error"]["code"] == "invalid_request"
    past = {
        "name": "x",
        "scopes": ["resource:read"],
        "expires_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
    }
    response = client.post(TOKENS, json=past, headers=writes(csrf))
    assert response.status_code == 422 and contract.check("createToken", response)["error"]["details"] == {
        "fields": ["body.expires_at"]
    }


def test_tokens_of_another_workspace_cannot_be_listed_revoked_or_used_there(
    live_app: FastAPI, make_account: Callable[..., Account], contract: Contract
) -> None:
    alice, mallory = make_account(), make_account()
    alice_page, mallory_page = browser(live_app), browser(live_app)
    alice_token, alice_token_id = issue(alice_page, sign_in(alice_page, alice), ["resource:read"])
    csrf = sign_in(mallory_page, mallory)
    assert mallory_page.get(TOKENS).json() == {"items": []}
    refused = mallory_page.delete(f"{TOKENS}/{alice_token_id}", headers=writes(csrf))
    assert refused.status_code == 404
    assert contract.check("revokeToken", refused)["error"]["code"] == "not_found"
    me = browser(live_app).get(ME, headers=bearer(alice_token))
    assert me.status_code == 200 and me.json()["workspace_id"] == str(alice.workspace_id)
