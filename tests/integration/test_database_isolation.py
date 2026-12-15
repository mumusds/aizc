"""Every case of validation/test_database_live.py, rerun on the database the application actually gets.

The spec suite builds its database by executing database/001_initial.sql as a superuser and granting a test role
everything. Here the same cases run against the schema applied by `app.migrate` as the migration role, with the
runtime role's grants and revokes taken from database/roles.example.sql (T025). Only the `db` fixture differs.
"""

from collections.abc import Iterator
from typing import Any

import pytest
from conftest import LiveDatabase

from validation.test_database_live import *  # noqa: F403  (the spec cases are collected from this module)


@pytest.fixture(scope="module")
def db(live_db: LiveDatabase) -> Iterator[dict[str, Any]]:
    """The spec cases' database, the session's; the jobs they leave in the workspaces made meanwhile are taken away
    after them: 'fetch' jobs with payloads of their own, which no handler reads, that a later module's worker (it takes
    due jobs in every workspace) would run (#117, CI run 49429176801)."""
    conn = live_db.admin()
    before = [row[0] for row in conn.execute("SELECT id FROM workspaces")]
    ids = {}
    for key in ("a", "b"):
        ws = conn.execute("INSERT INTO workspaces(name) VALUES (%s) RETURNING id", (f"ws-{key}",)).fetchone()
        u1 = conn.execute(
            "INSERT INTO users(username,password_hash) VALUES (%s,'x') RETURNING id", (f"{key}1-{live_db.name}",)
        ).fetchone()
        u2 = conn.execute(
            "INSERT INTO users(username,password_hash) VALUES (%s,'x') RETURNING id", (f"{key}2-{live_db.name}",)
        ).fetchone()
        assert ws and u1 and u2
        conn.execute("INSERT INTO memberships VALUES (%s,%s,'owner'),(%s,%s,'member')", (ws[0], u1[0], ws[0], u2[0]))
        ids[key] = {"ws": ws[0], "u1": u1[0], "u2": u2[0]}
    yield {"conn": conn, "role": live_db.app_role, "ids": ids, "uri": live_db.admin_url}
    conn.execute("DELETE FROM jobs WHERE workspace_id <> ALL(CAST(%s AS uuid[]))", (before,))
    conn.close()
