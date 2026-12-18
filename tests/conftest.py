"""Shared test support.

Live tests (integration, security) build a database the way docs/21 deploys one: a fresh database, roles from
database/roles.example.sql, the schema applied by `app.migrate` as the migration role, then the file's grants.
They need TECHVAULT_TEST_DATABASE_URL, a superuser connection to PostgreSQL 17 with vector and pg_trgm available.
Without it they fail rather than skip: quality/gates.json counts a skipped isolation test as not passed.
"""

import ipaddress
import json
import os
import random
import re
import secrets
import threading
import uuid
from collections.abc import Callable, Generator, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote_plus, urlsplit, urlunsplit

import httpx2 as httpx
import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from sqlalchemy import Engine

from app import extracting, fetch, fetching, migrate, pipeline, worker
from app.ai import outbound
from app.config import AppConfig
from app.main import create_app
from app.security.passwords import hash_password

ROOT = Path(__file__).resolve().parents[1]
OPENAPI: dict[str, Any] = json.loads((ROOT / "contracts/openapi.json").read_text(encoding="utf-8"))
HTTP_METHODS = {"get", "put", "post", "patch", "delete"}
ROLES_SQL = ROOT / "database/roles.example.sql"
GRANTS_MARKER = "-- 以下授权在 001_initial.sql 执行之后运行。"
TEST_ORIGIN = "https://testserver"
BOOTSTRAP_SECRET = "bootstrap-" + "s" * 40  # synthetic; only ever used against throwaway databases


class Contract:
    """Validates bodies against contracts/openapi.json."""

    def __init__(self) -> None:
        resource = Resource.from_contents(OPENAPI, default_specification=DRAFT202012)
        self.registry: Registry[Any] = Registry().with_resource("urn:techvault:openapi", resource)
        self.operations = {
            op["operationId"]: (method, path, op)
            for path, item in OPENAPI["paths"].items()
            for method, op in item.items()
            if method in HTTP_METHODS
        }

    def validator(self, schema: dict[str, Any]) -> Draft202012Validator:
        return Draft202012Validator(schema, registry=self.registry)

    def schema(self, name: str) -> dict[str, Any]:
        return {"$ref": f"urn:techvault:openapi#/components/schemas/{name}"}

    def check(self, operation_id: str, response: httpx.Response) -> Any:
        """The status is declared for the operation (or falls under default) and the body matches its schema."""
        _, _, op = self.operations[operation_id]
        declared = op["responses"].get(str(response.status_code)) or op["responses"]["default"]
        ref = declared["content"]["application/json"]["schema"]["$ref"]
        body = response.json()
        self.validator({"$ref": "urn:techvault:openapi" + ref}).validate(body)
        return body

    def media(self, operation_id: str, response: httpx.Response) -> str:
        """The status is declared for the operation (or falls under default), and the reply's media type is one it
        declares for that status, or falls in a range it declares (type/*, */*); the type, without parameters."""
        _, _, op = self.operations[operation_id]
        declared = op["responses"].get(str(response.status_code)) or op["responses"]["default"]
        sent = response.headers["content-type"].split(";")[0].strip().lower()
        assert any(media in (sent, f"{sent.split('/')[0]}/*", "*/*") for media in declared["content"]), sent
        return sent


@pytest.fixture(scope="session")
def contract() -> Contract:
    return Contract()


@pytest.fixture
def offline_config() -> AppConfig:
    """For tests that never reach the database: nothing listens on port 9, and engines connect lazily."""
    return AppConfig(database_url="postgresql://nobody:nothing@127.0.0.1:9/none", public_origin=TEST_ORIGIN)


# ---------------------------------------------------------------- live database


@dataclass(frozen=True)
class LiveDatabase:
    name: str
    admin_url: str = field(repr=False)  # superuser, connected to this database; with its password, never shown
    migrator: str
    migrator_url: str = field(repr=False)
    app_role: str
    app_url: str = field(repr=False)

    def admin(self) -> psycopg.Connection[Any]:
        return psycopg.connect(self.admin_url, autocommit=True)


def _url(base: str, *, dbname: str, user: str | None = None, password: str | None = None) -> str:
    """The base URL with another database and, optionally, another role. Credentials and the database name can also
    come as query parameters (`?user=...&password=...`); those are dropped too, so a derived role URL never carries
    the superuser's password (it ends up in temporary config files). Other options such as sslmode are kept."""
    parts = urlsplit(base)
    netloc = parts.netloc
    dropped = {"dbname"}
    if user is not None:
        host = netloc.rsplit("@", 1)[-1]
        netloc = f"{quote(user)}:{quote(password or '')}@{host}"
        dropped |= {"user", "password"}
    # Raw pairs are kept as they are: re-encoding would turn %20 into +, which libpq reads as a literal plus.
    kept = [pair for pair in parts.query.split("&") if pair and unquote_plus(pair.split("=", 1)[0]) not in dropped]
    return urlunsplit(parts._replace(netloc=netloc, path="/" + dbname, query="&".join(kept)))


def roles_sql(*, database: str, migrator: str, app: str, migrator_password: str, app_password: str) -> tuple[str, str]:
    """database/roles.example.sql with names and passwords filled in, split at the post-migration grants."""
    sql = ROLES_SQL.read_text(encoding="utf-8")
    before, marker, after = sql.partition(GRANTS_MARKER)
    assert marker, f"{ROLES_SQL} lost its grants marker"
    replacements = {
        ":'migrator_password'": f"'{migrator_password}'",
        ":'app_password'": f"'{app_password}'",
        "techvault_migrator": migrator,
        "techvault_app": app,
    }
    out = []
    for part in (before, after):
        for old, new in replacements.items():
            part = part.replace(old, new)
        out.append(re.sub(r"\bDATABASE techvault\b", f"DATABASE {database}", part))
    return out[0], out[1]


def _only(key: str, given: dict[str, Any]) -> dict[str, Any]:
    return {key: given[key]} if key in given else {}


@contextmanager
def build_database(drop_within: float | None = None) -> Iterator[LiveDatabase]:
    """A new database and its two roles, dropped at the end however it ends, a stop while one is being made included.
    Their names carry a whole random UUID (128 bits), so no other run has them; only the server saying a name is taken
    makes it another's, and nothing of that is dropped. `drop_within`: the drop ends within that many seconds, or fails
    (the end-to-end API, which Playwright gives a grace to stop in): connecting and each statement get a quarter, and a
    server that stops answering cannot keep it past the end. A drop that fails says what may be left."""
    base = os.environ.get("TECHVAULT_TEST_DATABASE_URL")
    if not base:
        pytest.fail("TECHVAULT_TEST_DATABASE_URL is not set; live tests need PostgreSQL 17 (see database/README.md)")
    suffix = uuid.uuid4().hex  # 32 characters: the longest name, tvtest_ and these, is 39 of PostgreSQL's 63
    name, migrator, app = f"tvtest_{suffix}", f"tvmig_{suffix}", f"tvapp_{suffix}"
    migrator_password, app_password = secrets.token_hex(16), secrets.token_hex(16)
    before, after = roles_sql(
        database=name, migrator=migrator, app=app, migrator_password=migrator_password, app_password=app_password
    )
    bounds: dict[str, Any] = (
        {}
        if drop_within is None
        else {
            "connect_timeout": max(2, int(drop_within / 4)),  # libpq's least
            "options": f"-c statement_timeout={int(drop_within * 1000 / 4)}",
        }
    )
    ours = {"database": True, "roles": True}  # by their names; till the server says one is taken
    try:
        try:
            with psycopg.connect(base, autocommit=True, **_only("connect_timeout", bounds)) as su:
                # held by this session till it ends: the drop takes it first, so it cannot run before a CREATE the
                # server is still at (a stop that cut this client off) and find nothing yet
                su.execute("SELECT pg_advisory_lock(hashtext(%s))", (name,))
                su.execute(f"CREATE DATABASE {name}")
        except psycopg.errors.DuplicateDatabase:
            ours["database"] = ours["roles"] = False
            raise
        db = LiveDatabase(
            name=name,
            admin_url=_url(base, dbname=name),
            migrator=migrator,
            migrator_url=_url(base, dbname=name, user=migrator, password=migrator_password),
            app_role=app,
            app_url=_url(base, dbname=name, user=app, password=app_password),
        )
        with db.admin() as su:
            try:
                su.execute(before)  # roles, database owner, connect and schema usage
            except psycopg.errors.DuplicateObject:
                ours["roles"] = False
                raise
            su.execute("CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm;")
        migrate.upgrade(db.migrator_url)
        with db.admin() as su:
            su.execute(after)  # the runtime role's table grants and revokes
        yield db
    finally:
        left = f"database {name}, roles {app} and {migrator}"

        def drop() -> None:
            with psycopg.connect(base, autocommit=True, **bounds) as su:
                su.execute("SELECT pg_advisory_lock(hashtext(%s))", (name,))  # the making is over
                if ours["database"]:
                    su.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
                if ours["roles"]:
                    su.execute(f"DROP ROLE IF EXISTS {app}")
                    su.execute(f"DROP ROLE IF EXISTS {migrator}")

        if ours["database"] or ours["roles"]:
            failed: list[BaseException] = []
            if drop_within is None:
                try:
                    drop()
                except psycopg.Error as error:
                    failed.append(error)
            else:
                # on a thread of its own, so the wait has an end on this side too
                def dropping() -> None:
                    try:
                        drop()
                    except BaseException as error:  # handed to the thread that waits, which raises it
                        failed.append(error)

                thread = threading.Thread(target=dropping, daemon=True, name=f"drop {name}")
                thread.start()
                thread.join(drop_within)
                if thread.is_alive():
                    raise RuntimeError(f"the drop did not end within {drop_within} s: {left} may be left")
            if failed:
                raise RuntimeError(f"the drop failed: {left} may be left") from failed[0]


@pytest.fixture(scope="session")
def live_db() -> Iterator[LiveDatabase]:
    with build_database() as db:
        yield db


SECURITY = Path(__file__).parent / "security"  # the security tests (G6)
# The workspaces a worker cycle walks in a security test: those this test made or queued a job in, whatever their jobs'
# states, and those with a job a cycle could act on: reaping takes back `running` jobs whose lease has passed
# (jobs.REAP, jobs.EXPIRED_FOR_GOOD), claiming takes `queued` and `retry_wait` ones (jobs.CLAIM).
WALKED = """
SELECT id FROM workspaces WHERE created_at >= %(since)s
UNION SELECT workspace_id FROM jobs WHERE created_at >= %(since)s OR state IN ('queued', 'retry_wait', 'running')
"""


@pytest.fixture(autouse=True)
def busy_workspaces(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """In the security tests, a worker cycle leaves out the workspaces earlier tests left with nothing to reap or claim.

    worker.cycle reaps and claims in every workspace in turn, and the session's database gains one with each account
    the tests make: by the middle of G6 a cycle took over a second (61 cases of test_intent_job took 250 s with 1500
    empty workspaces added, 15 s without), so each suite that runs the worker paid for every one before it. A
    workspace an earlier test made, with no job in those states, is one where both steps do nothing. The test's own
    workspaces (made, or given a job, since it began) are walked whatever their jobs' states, so what a cycle must not
    take there (a cancelled or a blocked job) still goes through the real claim. Read as the superuser (row security
    hides other workspaces' jobs from the app's role), shuffled as worker._workspaces shuffles them. A test that sets
    worker._workspaces itself (`alone`) still has its own. The worker's own tests (tests/integration) walk every
    workspace as the product does.
    """
    if SECURITY not in request.node.path.parents or "live_db" not in request.fixturenames:
        return  # not a security test, or no database: walked as the product does
    live_db: LiveDatabase = request.getfixturevalue("live_db")
    with live_db.admin() as su:
        since = su.execute("SELECT clock_timestamp()").fetchone()
    assert since is not None

    def busy(_engine: Engine) -> list[uuid.UUID]:
        with live_db.admin() as su:
            found = [row[0] for row in su.execute(WALKED, {"since": since[0]})]
        random.shuffle(found)  # fairness, as worker._workspaces
        return found

    monkeypatch.setattr(worker, "_workspaces", busy)


@dataclass(frozen=True)
class Account:
    user_id: uuid.UUID
    workspace_id: uuid.UUID
    username: str
    password: str


@pytest.fixture(scope="session")
def make_account(live_db: LiveDatabase) -> Callable[..., Account]:
    """Creates a synthetic user with its own workspace, as invite registration will (T055)."""

    def make(*, admin: bool = False) -> Account:
        username, password = f"user-{uuid.uuid4().hex[:8]}", secrets.token_urlsafe(18)
        with live_db.admin() as su:
            ws = su.execute("INSERT INTO workspaces(name) VALUES (%s) RETURNING id", (username,)).fetchone()
            user = su.execute(
                "INSERT INTO users(username, password_hash, is_admin) VALUES (%s, %s, %s) RETURNING id",
                (username, hash_password(password), admin),
            ).fetchone()
            assert ws and user
            su.execute("INSERT INTO memberships VALUES (%s, %s, 'owner')", (ws[0], user[0]))
        return Account(user_id=user[0], workspace_id=ws[0], username=username, password=password)

    return make


@pytest.fixture(scope="session")
def live_config(live_db: LiveDatabase) -> AppConfig:
    return AppConfig(database_url=live_db.app_url, public_origin=TEST_ORIGIN, bootstrap_secret=BOOTSTRAP_SECRET)


PAGE_TITLE = "page"  # the page's title, which becomes its article's (ADR-059)
# Body enough for an article (ADR-060: one with less is kept as a link).
PAGE_BODY = " ".join(["page"] * 120)
PAGE = f"<!doctype html><html><head><title>{PAGE_TITLE}</title></head><body><p>{PAGE_BODY}</p></body></html>".encode()


def page_double(config: AppConfig, url: str, **_how: Any) -> fetch.Page:
    """The tests' stand-in for the web (ADR-050 point 7): an address the fetcher refuses before it sends anything is
    refused as it refuses it (fetch.Refused): its form (fetch._target), and an IP address it does not reach
    (fetch._allowed: one written as an address is its own answer, outbound.resolve looking nothing up). A host name is
    taken as a public site's and looked up nowhere. Any other link's page is this one, and nothing is sent. The fetch
    itself is tested against local servers (tests/security/test_fetch*.py)."""
    scheme, host, port, _ = fetch._target(config, url)
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass  # a name
    else:
        answers = outbound.resolve(host, port, 0.0, "fetch")
        if not all(fetch._allowed(config, answer, scheme, port) for answer in answers):
            raise fetch.Refused("address_not_allowed")
    return fetch.Page(url=url, status=200, media_type="text/html", charset="utf-8", body=PAGE)


Stages = Callable[[Engine], Mapping[str, worker.Handler]]  # the handlers a test's worker cycles run, given its engine


@pytest.fixture
def stages(live_config: AppConfig, tmp_path: Path) -> Stages:
    """The save's stages as the worker runs them (cli.py): pipeline.HANDLERS, the fetch stage, its pages from
    page_double and its originals kept under the test's own directory, and the extract stage (ADR-058)."""
    root = tmp_path / "objects"
    root.mkdir(mode=0o700)
    config = live_config.model_copy(update={"object_store_path": root})
    return lambda engine: {
        **pipeline.HANDLERS,
        pipeline.FETCH: fetching.handler(config, engine, fake=page_double),
        extracting.EXTRACT: extracting.handler(config, engine),
    }


# ---------------------------------------------------------------- API clients against the live database


@pytest.fixture
def live_app(live_config: AppConfig) -> Iterator[FastAPI]:
    app = create_app(live_config)
    yield app
    app.state.engine.dispose()


@pytest.fixture
def client(live_app: FastAPI) -> TestClient:
    return browser(live_app)


def browser(
    app: FastAPI, user_agent: str = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
) -> TestClient:
    """A client with its own cookie jar, on the configured https origin so Secure cookies are kept."""
    return TestClient(app, base_url=TEST_ORIGIN, headers={"User-Agent": user_agent})


def sign_in(client: TestClient, account: Account) -> str:
    """Logs in like the web page does and returns the CSRF token for later writes."""
    response = client.post(
        "/api/v1/auth/login",
        json={"username": account.username, "password": account.password},
        headers={"Origin": TEST_ORIGIN},
    )
    assert response.status_code == 200, response.text
    csrf: str = response.json()["csrf_token"]
    return csrf


def writes(csrf: str) -> dict[str, str]:
    """Headers a browser page sends with a cookie-authenticated write."""
    return {"Origin": TEST_ORIGIN, "X-CSRF-Token": csrf}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------- G5: real models (tests/live_model.py)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-live",
        action="store_true",
        default=False,
        help="run tests/evaluation (G5) against a real model, which costs money: only as scripts/run_gates.py runs G5",
    )


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> Generator[None, None, None]:
    """tests/evaluation calls a real model (G5, ADR-036 point 12): a run that would run any of it, or has --run-live,
    stops here, before any test starts, unless it runs all of it and, with --run-live, nothing else
    (live_model.filtered: G5 passes only on the evaluation set, ADR-025), with everything that allows a real model
    (live_model.refusal). The outermost of the hook's wrappers, it sees the items before any plugin filters them (-k,
    -m, --deselect, --lf) and after all of them."""
    import live_model  # here, not at the top: it imports this module

    collected = live_model.evaluating(items)
    yield
    reason = live_model.filtered(config, collected, items)
    if reason is None and live_model.evaluating(items):
        reason = live_model.refusal_for(config)
    if reason is not None:
        raise pytest.UsageError(reason)
