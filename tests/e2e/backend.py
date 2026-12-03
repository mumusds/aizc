"""The real API for the end-to-end tests (G4): a new database built the way the live tests build one
(tests/conftest.py, docs/21: roles, migrations, grants), the accounts the tests sign in with, the API on 127.0.0.1
behind the web app's preview server, and the worker running the pipeline's jobs beside it (T001: the saves' first
jobs). The database is dropped when the process is stopped.

usage: TV_E2E_ACCOUNTS=<accounts file> uv run --frozen python tests/e2e/backend.py <port> <public origin>
Needs TECHVAULT_TEST_DATABASE_URL, as the live tests do.
"""

import json
import os
import secrets
import signal
import sys
import threading
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # tests/, for conftest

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


def work(database_url: str, stop: threading.Event) -> None:
    """The worker for the save tests: the pipeline's jobs, a cycle at a time, as the worker process runs them, until
    the API stops (before its database is dropped)."""
    engine = worker.worker_engine(database_url, jobs.LEASE)
    try:
        while not stop.is_set():
            if not worker.cycle(engine, pipeline.HANDLERS, jobs.LEASE):
                stop.wait(0.2)
    finally:
        engine.dispose()


def main() -> None:
    # The accounts file comes in the environment, not the command line: its path goes through no shell.
    port, origin, accounts_file = int(sys.argv[1]), sys.argv[2], Path(os.environ["TV_E2E_ACCOUNTS"])
    # Playwright stops this process with SIGTERM. uvicorn shuts down, then raises the signal again with the handler it
    # found: this one turns it into SystemExit, so the database below is dropped instead of the process just dying.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with build_database() as db:
        accounts = {f"{engine}:{name}": add_account(db, engine, name) for engine in ENGINES for name in ACCOUNTS}
        # Readable by this user only, and never over another file: the passwords stay in the run's private directory.
        handle = os.open(accounts_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump(accounts, out)
            app = create_app(AppConfig(database_url=db.app_url, public_origin=origin))
            stop = threading.Event()
            thread = threading.Thread(target=work, args=(db.app_url, stop), daemon=True, name="worker")
            thread.start()
            try:
                uvicorn.run(app, host="127.0.0.1", port=port, server_header=False, log_level="warning")
            finally:
                stop.set()
                thread.join(30)
        finally:
            accounts_file.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
