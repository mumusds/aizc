"""The first administrator comes only from the one-time bootstrap secret, exactly once (J01, docs/17 section 5)."""

import threading
from collections.abc import Iterator

import httpx2 as httpx
import psycopg
import pytest
from conftest import BOOTSTRAP_SECRET, TEST_ORIGIN, Contract, LiveDatabase, browser, build_database
from fastapi import FastAPI

from app.config import AppConfig
from app.main import create_app

BOOTSTRAP = "/api/v1/auth/bootstrap"
ADMIN = {"username": "admin", "password": "a long synthetic passphrase"}


@pytest.fixture
def empty_db() -> Iterator[LiveDatabase]:
    with build_database() as db:
        yield db


@pytest.fixture
def app(empty_db: LiveDatabase) -> Iterator[FastAPI]:
    application = create_app(
        AppConfig(database_url=empty_db.app_url, public_origin=TEST_ORIGIN, bootstrap_secret=BOOTSTRAP_SECRET)
    )
    yield application
    application.state.engine.dispose()


def bootstrap(app: FastAPI, secret: str = BOOTSTRAP_SECRET) -> httpx.Response:
    return browser(app).post(BOOTSTRAP, json={**ADMIN, "bootstrap_secret": secret}, headers={"Origin": TEST_ORIGIN})


def user_count(db: LiveDatabase) -> int:
    with psycopg.connect(db.admin_url) as su:
        row = su.execute("SELECT count(*) FROM users").fetchone()
    assert row is not None
    return int(row[0])


def test_first_administrator_is_created_once_and_signed_in(
    app: FastAPI, empty_db: LiveDatabase, contract: Contract
) -> None:
    page = browser(app)
    created = page.post(
        BOOTSTRAP, json={**ADMIN, "bootstrap_secret": BOOTSTRAP_SECRET}, headers={"Origin": TEST_ORIGIN}
    )
    assert created.status_code == 201
    user = contract.check("bootstrap", created)
    assert user["username"] == "admin" and user["is_admin"] is True
    assert page.get("/api/v1/auth/me").json()["id"] == user["id"]
    with psycopg.connect(empty_db.admin_url) as su:
        role = su.execute(
            "SELECT role FROM memberships WHERE user_id = %s AND workspace_id = %s", (user["id"], user["workspace_id"])
        ).fetchone()
    assert role == ("owner",)

    again = bootstrap(app)
    assert again.status_code == 409
    assert contract.check("bootstrap", again)["error"]["code"] == "already_initialized"
    assert user_count(empty_db) == 1


def test_wrong_secrets_are_refused_then_rate_limited(app: FastAPI, empty_db: LiveDatabase, contract: Contract) -> None:
    for _ in range(10):
        refused = bootstrap(app, "x" * 40)
        assert refused.status_code == 403
        assert contract.check("bootstrap", refused)["error"]["code"] == "bootstrap_forbidden"
    limited = bootstrap(app)  # even the right secret, once the address is blocked
    assert limited.status_code == 429
    assert contract.check("bootstrap", limited)["error"]["code"] == "rate_limited"
    assert user_count(empty_db) == 0


def test_without_a_configured_secret_bootstrap_is_closed(empty_db: LiveDatabase) -> None:
    closed = create_app(AppConfig(database_url=empty_db.app_url, public_origin=TEST_ORIGIN))
    try:
        response = bootstrap(closed)
        assert response.status_code == 403 and response.json()["error"]["code"] == "bootstrap_forbidden"
    finally:
        closed.state.engine.dispose()
    assert user_count(empty_db) == 0


def test_concurrent_bootstraps_create_exactly_one_administrator(app: FastAPI, empty_db: LiveDatabase) -> None:
    start = threading.Barrier(3)
    statuses: list[int] = []

    def attempt() -> None:
        start.wait()
        statuses.append(bootstrap(app).status_code)

    threads = [threading.Thread(target=attempt) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert sorted(statuses) == [201, 409, 409]
    assert user_count(empty_db) == 1
