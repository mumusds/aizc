"""Personal preferences: getPreferences and setPreferences (R054, docs/37; a browser session only, docs/07 9.1).

The interface language is the user's own (users.locale), the same in every workspace; the other preferences belong to
the user in one workspace (user_settings). Without a user_settings row the user reads that table's defaults
(DEFAULTS mirrors them; tests compare the two).

setPreferences writes only the fields the request gives, and each replaces what is stored: appearance and
default_ai_policy as a whole, so an empty default_ai_policy removes every override. Appearance keys that were never
set are not returned; the interface uses its own defaults for them. Rows written around this API are read the way the
egress reads them: a default_ai_policy value that is not a policy, and any value for secret, shows as disabled (as
app.ai.policy counts it), and a key that is no resource type, or an appearance entry the contract does not allow, is
not shown; a time zone that is not an IANA name shows as the default, UTC. default_ai_policy feeds the effective privacy
policy (docs/12), which the egress reads in its last decision, in one statement with the resources: the writer first
takes the workspace row FOR NO KEY UPDATE (ADR-031 point 2), so a change waits for a request being written to finish,
and every request decided after it sees the change.
"""

import json
from typing import Annotated, Any, cast, get_args

from fastapi import APIRouter, Depends
from pydantic import ValidationError
from sqlalchemy import Connection, text

from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy, still_signed_in
from app.errors import not_found

router = APIRouter()

GET_PREFERENCES = policy("getPreferences", access="session")
SET_PREFERENCES = policy("setPreferences", access="session")

PATH = "/api/v1/settings/preferences"
# The column defaults of user_settings (database/001_initial.sql), for a user who has saved nothing yet.
DEFAULTS: dict[str, Any] = {
    "timezone": "UTC",
    "auto_encrypt_weak": "encrypt",
    "short_text_enter": "search",
    "live_search_guard": True,
    "ai_output_locale": None,
    "appearance": {},
    "default_ai_policy": {},
}
SETTINGS = tuple(DEFAULTS)  # the user_settings columns a write may set; also the only names put into SQL below
JSON_COLUMNS = frozenset({"appearance", "default_ai_policy"})
RESOURCE_TYPES = frozenset(get_args(schemas.ResourceType))
POLICIES = frozenset(get_args(schemas.PreferencePolicy))

READ = text(
    """SELECT u.locale, s.timezone, s.auto_encrypt_weak, s.short_text_enter, s.live_search_guard, s.ai_output_locale,
              s.appearance, s.default_ai_policy, s.user_id IS NOT NULL AS saved
       FROM users u LEFT JOIN user_settings s ON s.workspace_id = :ws AND s.user_id = u.id
       WHERE u.id = :user"""
)
LOCK_WORKSPACE = text("SELECT 1 FROM workspaces WHERE id = :ws FOR NO KEY UPDATE")
LOCK_USER = text("SELECT 1 FROM users WHERE id = :user FOR NO KEY UPDATE")
SET_LOCALE = text("UPDATE users SET locale = :locale WHERE id = :user")


def _read(conn: Connection, ws: Any, user: Any) -> schemas.Preferences:
    row = conn.execute(READ, {"ws": ws, "user": user}).one_or_none()
    if row is None:
        raise not_found()
    stored = {name: getattr(row, name) for name in SETTINGS} if row.saved else DEFAULTS
    return schemas.Preferences(
        locale=row.locale,
        timezone=stored["timezone"] if stored["timezone"] in schemas.ZONES else DEFAULTS["timezone"],
        auto_encrypt_weak=stored["auto_encrypt_weak"],
        short_text_enter=stored["short_text_enter"],
        live_search_guard=stored["live_search_guard"],
        ai_output_locale=stored["ai_output_locale"],
        appearance=_stored_appearance(stored["appearance"]),  # only the keys that were set
        default_ai_policy=_stored_policies(stored["default_ai_policy"]),
    )


def _stored_policies(stored: dict[str, Any]) -> dict[schemas.ResourceType, schemas.PreferencePolicy]:
    """The overrides as the egress counts them (app.ai.policy): anything but a policy is disabled, secret always is."""
    shown = {
        kind: value if kind != "secret" and isinstance(value, str) and value in POLICIES else "disabled"
        for kind, value in stored.items()
        if kind in RESOURCE_TYPES
    }
    return cast(dict[schemas.ResourceType, schemas.PreferencePolicy], shown)


def _stored_appearance(stored: dict[str, Any]) -> schemas.Appearance:
    """The stored appearance entries the contract allows; others are not shown, and the interface uses its defaults."""
    kept = {}
    for name, value in stored.items():
        try:
            schemas.Appearance.model_validate({name: value})
        except ValidationError:
            continue
        kept[name] = value
    return schemas.Appearance.model_validate(kept)


@router.get(PATH, operation_id="getPreferences", response_model_exclude_unset=True)
def get_preferences(
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(GET_PREFERENCES), scope="function")],
) -> schemas.Preferences:
    return _read(ctx.conn, ctx.principal.workspace_id, ctx.principal.user_id)


@router.put(PATH, operation_id="setPreferences", response_model_exclude_unset=True)
def set_preferences(
    body: schemas.PreferencesWrite,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(SET_PREFERENCES), scope="function")],
) -> schemas.Preferences:
    conn, p = ctx.conn, ctx.principal
    given = body.model_dump(exclude_unset=True)
    conn.execute(LOCK_WORKSPACE, {"ws": p.workspace_id})
    if "locale" in given:  # the user row too, before the check: a password change may hold it, and revoke us
        conn.execute(LOCK_USER, {"user": p.user_id})
    still_signed_in(conn, p)  # after the last lock this waits for: the session may have been revoked meanwhile
    if "locale" in given:
        conn.execute(SET_LOCALE, {"locale": given["locale"], "user": p.user_id})
    columns = [name for name in SETTINGS if name in given]
    if columns:
        values = {name: json.dumps(given[name]) if name in JSON_COLUMNS else given[name] for name in columns}
        placeholders = ", ".join(f"CAST(:{c} AS jsonb)" if c in JSON_COLUMNS else f":{c}" for c in columns)
        updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in columns)
        conn.execute(
            text(
                f"INSERT INTO user_settings (workspace_id, user_id, {', '.join(columns)})"  # noqa: S608  # names from SETTINGS
                f" VALUES (:ws, :user, {placeholders})"
                f" ON CONFLICT (workspace_id, user_id) DO UPDATE SET {updates}, updated_at = now()"
            ),
            {"ws": p.workspace_id, "user": p.user_id, **values},
        )
    return _read(conn, p.workspace_id, p.user_id)
