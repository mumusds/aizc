"""The real API for the end-to-end tests (G4): a new database built the way the live tests build one
(tests/conftest.py, docs/21: roles, migrations, grants), the accounts the tests sign in with, and the API on
127.0.0.1 behind the web app's preview server. The database is dropped when the process is stopped.

usage: TV_E2E_ACCOUNTS=<accounts file> uv run --frozen python tests/e2e/backend.py <port> <public origin>
Needs TECHVAULT_TEST_DATABASE_URL, as the live tests do.
"""

import json
import os
import secrets
import signal
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # tests/, for conftest

import uvicorn
from conftest import LiveDatabase, build_database

from app.config import AppConfig
from app.main import create_app
from app.security.passwords import hash_password

# One per test file that changes what an account is, for each engine the tests run in (tests/e2e/playwright.config.ts).
ACCOUNTS = ("signin", "shell", "account", "language", "throttled", "commands")
ENGINES = ("chromium", "firefox", "webkit")


def add_account(db: LiveDatabase, name: str) -> dict[str, str]:
    username, password = f"e2e-{name}-{uuid.uuid4().hex[:6]}", secrets.token_urlsafe(18)
    with db.admin() as su:
        workspace = su.execute("INSERT INTO workspaces(name) VALUES (%s) RETURNING id", (username,)).fetchone()
        user = su.execute(
            "INSERT INTO users(username, password_hash) VALUES (%s, %s) RETURNING id",
            (username, hash_password(password)),
        ).fetchone()
        assert workspace and user
        su.execute("INSERT INTO memberships VALUES (%s, %s, 'owner')", (workspace[0], user[0]))
    return {"username": username, "password": password}


def main() -> None:
    # The accounts file comes in the environment, not the command line: its path goes through no shell.
    port, origin, accounts_file = int(sys.argv[1]), sys.argv[2], Path(os.environ["TV_E2E_ACCOUNTS"])
    # Playwright stops this process with SIGTERM. uvicorn shuts down, then raises the signal again with the handler it
    # found: this one turns it into SystemExit, so the database below is dropped instead of the process just dying.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with build_database() as db:
        accounts = {f"{engine}:{name}": add_account(db, f"{engine}-{name}") for engine in ENGINES for name in ACCOUNTS}
        # Readable by this user only, and never over another file: the passwords stay in the run's private directory.
        handle = os.open(accounts_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump(accounts, out)
            app = create_app(AppConfig(database_url=db.app_url, public_origin=origin))
            uvicorn.run(app, host="127.0.0.1", port=port, server_header=False, log_level="warning")
        finally:
            accounts_file.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
