"""The real API for the end-to-end tests (G4): a new database built the way the live tests build one
(tests/conftest.py, docs/21: roles, migrations, grants), the accounts the tests sign in with, the API on 127.0.0.1
behind the web app's preview server, and the worker running the pipeline's jobs beside it (T001: the saves' first
jobs). The database is dropped when the process is stopped.

usage: TV_E2E_ACCOUNTS=<accounts file> uv run --frozen python tests/e2e/backend.py <port> <public origin>
Needs TECHVAULT_TEST_DATABASE_URL, as the live tests do. A test can hold the worker back to see a save's job queued
first: while the directory TV_E2E_WORKER_PAUSE names holds a file <id>.hold, the worker takes no job, and it answers
each with <id>.held, made between cycles, so the test knows no cycle is under way. Each test lets go of its own hold
only; the worker goes on once none is left.

The API answers only once the worker has done a first cycle, and a worker that fails stops the API: a save would get its
202 with no worker to do its job. Stopping fits in Playwright's grace (tests/e2e/playwright.config.ts): the API, then
the worker (its cycle ends), then the database, dropped WITH (FORCE) so that a worker still in a transaction cannot
keep it, its connection and statements bounded; a drop that does not end in time says what it left, and the exit is
not 0.
"""

import json
import os
import secrets
import signal
import sys
import threading
import traceback
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # tests/, for conftest

import psycopg
import uvicorn
from conftest import LiveDatabase, build_database

from app import jobs, pipeline, worker
from app.config import AppConfig
from app.main import create_app
from app.security.passwords import hash_password

# One per test file that changes what an account is, for each engine the tests run in (tests/e2e/playwright.config.ts).
ACCOUNTS = (
    "signin", "shell", "account", "language", "throttled", "commands", "search", "search_prompt", "search_memo",
    "ingest", "ingest_en",
)  # fmt: skip
LOCALES = {"ingest_en": "en"}  # an account whose interface is in English from the start (the save tests)
# What the search tests find (T037, tests/e2e/search.spec.ts): one resource by its title alone and one by the raw
# input it was saved from alone, in each language, and the preferences each search account has (weak signals, short
# text).
SEARCH_SEEDS = (
    ("向量数据库入门", None),
    ("周会备忘", "下次试试 pgvector 的 HNSW 索引"),
    ("Vector database primer", None),
    ("Weekly notes", "try the HNSW index of pgvector next time"),
)
SEARCH_PREFERENCES = {
    "search": ("encrypt", "search"),
    "search_prompt": ("prompt", "search"),
    "search_memo": ("prompt", "memo"),
}
ENGINES = ("chromium", "firefox", "webkit")
READY_S = 60  # the worker's first cycle, within Playwright's start timeout (120 s)
API_STOP_S = 5  # requests still open when the API stops
WORKER_STOP_S = 10  # the worker's cycle
DROP_S = 12  # the drop; with the two above, within Playwright's grace (30 s)
BOUND = f"-c statement_timeout={DROP_S * 1000 // 4}"


def add_account(db: LiveDatabase, engine: str, name: str) -> dict[str, str]:
    username, password = f"e2e-{engine}-{name}-{uuid.uuid4().hex[:6]}", secrets.token_urlsafe(18)
    with db.admin() as su:
        workspace = su.execute("INSERT INTO workspaces(name) VALUES (%s) RETURNING id", (username,)).fetchone()
        user = su.execute(
            "INSERT INTO users(username, password_hash) VALUES (%s, %s) RETURNING id",
            (username, hash_password(password)),
        ).fetchone()
        assert workspace and user
        su.execute("INSERT INTO memberships VALUES (%s, %s, 'owner')", (workspace[0], user[0]))
        if name in LOCALES:
            su.execute("UPDATE users SET locale = %s WHERE id = %s", (LOCALES[name], user[0]))
        if name in SEARCH_PREFERENCES:
            su.execute(
                "INSERT INTO user_settings(workspace_id, user_id, auto_encrypt_weak, short_text_enter)"
                " VALUES (%s, %s, %s, %s)",
                (workspace[0], user[0], *SEARCH_PREFERENCES[name]),
            )
            for title, raw_input in SEARCH_SEEDS:
                resource = su.execute(
                    "INSERT INTO resources(workspace_id, type, subtype, title, source_kind)"
                    " VALUES (%s, 'note', 'memo', %s, 'manual') RETURNING id",
                    (workspace[0], title),
                ).fetchone()
                assert resource
                if raw_input:
                    su.execute(
                        "INSERT INTO resource_sources(workspace_id, resource_id, capture_method, raw_input)"
                        " VALUES (%s, %s, 'command_bar', %s)",
                        (workspace[0], resource[0], raw_input),
                    )
    return {"username": username, "password": password}


def work(database_url: str, stop: threading.Event, ready: threading.Event, failed: list[BaseException]) -> None:
    """The worker for the save tests: the pipeline's jobs, a cycle at a time, as the worker process runs them, until
    the API stops (before its database is dropped). `ready` once a first cycle is done; a failure goes into `failed`
    and stops the process (SIGTERM: the API shuts down, the database is dropped, the exit is not 0)."""
    holds = Path(os.environ["TV_E2E_WORKER_PAUSE"]) if os.environ.get("TV_E2E_WORKER_PAUSE") else None
    try:
        engine = worker.worker_engine(database_url, jobs.LEASE)
        try:
            while not stop.is_set():
                asked = sorted(holds.glob("*.hold")) if holds else []
                if ready.is_set() and asked:
                    for hold in asked:
                        hold.with_suffix(".held").touch()
                    stop.wait(0.1)
                    continue
                for answered in holds.glob("*.held") if holds else ():
                    answered.unlink(missing_ok=True)
                ran = worker.cycle(engine, pipeline.HANDLERS, jobs.LEASE)
                ready.set()
                if not ran:
                    stop.wait(0.2)
        finally:
            engine.dispose()
    except BaseException as error:
        if stop.is_set():
            return  # stopping: its database may be going under it
        failed.append(error)
        traceback.print_exc()
        os.kill(os.getpid(), signal.SIGTERM)


def bound_drop(db: LiveDatabase | None) -> None:
    """Bounds the drop that follows (build_database's, on a new connection), however the process stops: connecting and
    each statement get a share of DROP_S, through libpq's environment, and past DROP_S the process says what may be left
    and exits, not 0, before Playwright kills it. Once only."""
    if os.environ.get("PGOPTIONS", "").endswith(BOUND):
        return
    os.environ["PGCONNECT_TIMEOUT"] = str(DROP_S // 4)
    os.environ["PGOPTIONS"] = f"{os.environ.get('PGOPTIONS', '')} {BOUND}".strip()

    def give_up() -> None:
        print(f"the drop took over {DROP_S} s: {left(db)} may be left", file=sys.stderr, flush=True)
        os._exit(1)

    timer = threading.Timer(DROP_S, give_up)
    timer.daemon = True
    timer.start()


def left(db: LiveDatabase | None) -> str:
    if db is None:
        return "the database being made (tvtest_…) and its roles (tvapp_…, tvmig_…)"
    return f"database {db.name}, roles {db.app_role} and {db.migrator}"


def main() -> None:
    # The accounts file comes in the environment, not the command line: its path goes through no shell.
    port, origin, accounts_file = int(sys.argv[1]), sys.argv[2], Path(os.environ["TV_E2E_ACCOUNTS"])
    # Playwright stops this process with SIGTERM, and so does a failing worker. uvicorn shuts down, then raises the
    # signal again with the handler it found: this one turns it into SystemExit, so the database below is dropped
    # instead of the process just dying; not 0 when the worker failed.
    failed: list[BaseException] = []
    made: list[LiveDatabase] = []

    def stopping(*_: object) -> None:
        if not made:  # still being made: its drop comes at once; once made, run() bounds it on its way out
            bound_drop(None)
        sys.exit(1 if failed else 0)

    signal.signal(signal.SIGTERM, stopping)
    try:
        run(port, origin, accounts_file, failed, made)
    except psycopg.Error:
        print(f"the drop failed: {left(made[0] if made else None)} may be left", file=sys.stderr)
        raise


def run(port: int, origin: str, accounts_file: Path, failed: list[BaseException], made: list[LiveDatabase]) -> None:
    with build_database() as db:
        made.append(db)
        try:
            serve(db, port, origin, accounts_file, failed)
        finally:
            bound_drop(db)  # however it ends: stopped, failed while starting, or a failing worker


def serve(db: LiveDatabase, port: int, origin: str, accounts_file: Path, failed: list[BaseException]) -> None:
    accounts = {f"{engine}:{name}": add_account(db, engine, name) for engine in ENGINES for name in ACCOUNTS}
    # Readable by this user only, and never over another file: the passwords stay in the run's private directory.
    handle = os.open(accounts_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(accounts, out)
        app = create_app(AppConfig(database_url=db.app_url, public_origin=origin))
        stop, ready = threading.Event(), threading.Event()
        thread = threading.Thread(target=work, args=(db.app_url, stop, ready, failed), daemon=True, name="worker")
        thread.start()
        try:
            if not ready.wait(READY_S):
                raise RuntimeError(f"the worker did no first cycle in {READY_S} s")
            uvicorn.run(
                app,
                host="127.0.0.1",
                port=port,
                server_header=False,
                log_level="warning",
                timeout_graceful_shutdown=API_STOP_S,
            )
        finally:
            stop.set()
            thread.join(WORKER_STOP_S)
            # still in a cycle: its connection goes with the database (WITH (FORCE)), the thread with the process
            if thread.is_alive():
                print(f"the worker did not stop in {WORKER_STOP_S} s", file=sys.stderr)
    finally:
        accounts_file.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
