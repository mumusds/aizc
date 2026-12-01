"""Workspace AI settings: getAISettings and setAISettings (R018; ADR-028 points 2 and 5).

The settings are one ai_settings row per workspace; without the row a workspace reads the defaults, which start
nothing and send nothing out. Model entries are rows of provider_configs.

setAISettings replaces the settings as a whole: `providers` is the complete list of entries (an entry with an id
replaces that entry, one without is added, a stored entry left out is removed). The write is one transaction,
queued behind other writes of the same workspace by the settings row's lock, and refused as a whole with 422 and
the offending field paths unless:

- a host entry equals one of the instance's host_models in address, adapter, role and model name;
- a connector entry has an empty base_url, the generation role and an active connector of this workspace;
- a remote entry has an http(s) base_url without credentials and no connector;
- an id names a stored entry of this workspace, at most once;
- each routing slot is empty or names a listed entry with the role and location docs/12 section 4 allows.

An entry still referenced (by AI runs or an embedding profile) cannot be removed: 409, disable it instead.
Where a remote address actually leads is checked when something is sent, not here (ADR-028 point 6).
API keys are not stored yet: that needs the server-side encryption key of docs/21, which comes with the provider
adapters (T029). Until then a non-null api_key is refused rather than dropped.
"""

from collections.abc import Mapping
from typing import Annotated, Any
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from app.api import schemas
from app.auth import AuthContext, authenticated_transaction, policy
from app.errors import ApiError

router = APIRouter()

GET_AI_SETTINGS = policy("getAISettings", scopes=("settings:admin",))
SET_AI_SETTINGS = policy("setAISettings", scopes=("settings:admin",))

PATH = "/api/v1/settings/ai"
FOREIGN_KEY_VIOLATION = "23503"
# Routing slot -> the role it needs and the locations it accepts (docs/12 section 4).
SLOTS: dict[str, tuple[str, frozenset[str]]] = {
    "generation_public": ("generation", frozenset({"remote", "host", "connector"})),
    "generation_private": ("generation", frozenset({"host", "connector"})),
    "embedding": ("embedding", frozenset({"host"})),
    "rerank": ("rerank", frozenset({"host"})),
}
# What a workspace without an ai_settings row reads (ADR-028 point 2).
DEFAULTS: Mapping[str, Any] = {
    "enabled": False,
    "remote_content_policy": "disabled",
    "daily_budget": None,
    "output_locale": None,
    **{f"routing_{slot}": None for slot in SLOTS},
}
HostKey = tuple[str, str, str, str]  # base_url, provider_type, role, model_name


def _entries(conn: Connection, ws: UUID) -> list[Any]:
    return list(
        conn.execute(
            text(
                """SELECT id, name, location, role, provider_type, base_url, model_name, connector_id, enabled,
                          secret_ciphertext IS NOT NULL AS api_key_configured
                   FROM provider_configs WHERE workspace_id = :ws ORDER BY created_at, id"""
            ),
            {"ws": ws},
        )
    )


def read_settings(conn: Connection, ws: UUID) -> schemas.AISettings:
    row = conn.execute(
        text(
            """SELECT enabled, remote_content_policy, daily_budget, output_locale, routing_generation_public,
                      routing_generation_private, routing_embedding, routing_rerank
               FROM ai_settings WHERE workspace_id = :ws"""
        ),
        {"ws": ws},
    ).one_or_none()
    s = row._mapping if row is not None else DEFAULTS
    return schemas.AISettings(
        enabled=s["enabled"],
        remote_content_policy=s["remote_content_policy"],
        daily_budget=None if s["daily_budget"] is None else float(s["daily_budget"]),
        embedding_dimension=1024,
        output_locale=s["output_locale"],
        routing=schemas.Routing(**{slot: s[f"routing_{slot}"] for slot in SLOTS}),
        providers=[
            # healthy and last_checked_at come from probing, which T029 adds; never probed reads as null.
            schemas.AIProvider(**e._mapping, healthy=None, last_checked_at=None)
            for e in _entries(conn, ws)
        ],
    )


def _remote_url_ok(url: str) -> bool:
    try:
        parts = urlsplit(url)
        return parts.scheme in ("http", "https") and bool(parts.hostname) and "@" not in parts.netloc
    except ValueError:
        return False


def _entry_problems(item: schemas.AIProviderWrite, hosts: set[HostKey], connectors: set[UUID]) -> list[str]:
    """Sub-paths of one entry that break the location rules; "" stands for the entry as a whole."""
    if item.location == "host":
        known = (item.base_url, item.provider_type, item.role, item.model_name) in hosts
        return ([] if known else [""]) + (["connector_id"] if item.connector_id is not None else [])
    if item.location == "connector":
        return [
            field
            for field, bad in (
                ("base_url", item.base_url != ""),
                ("role", item.role != "generation"),
                ("connector_id", item.connector_id not in connectors),
            )
            if bad
        ]
    return (["base_url"] if not _remote_url_ok(item.base_url) else []) + (
        ["connector_id"] if item.connector_id is not None else []
    )


def _check_entries(
    conn: Connection, ws: UUID, items: list[schemas.AIProviderWrite], stored: set[UUID], hosts: set[HostKey]
) -> list[str]:
    connectors = set(
        conn.execute(
            text("SELECT id FROM model_connectors WHERE workspace_id = :ws AND state = 'active'"), {"ws": ws}
        ).scalars()
    )
    problems: list[str] = []
    seen: set[UUID] = set()
    for i, item in enumerate(items):
        at = f"body.providers.{i}"
        if item.id is not None:
            if item.id not in stored or item.id in seen:
                problems.append(f"{at}.id")
            seen.add(item.id)
        if item.api_key is not None:
            problems.append(f"{at}.api_key")
        problems += [f"{at}.{field}" if field else at for field in _entry_problems(item, hosts, connectors)]
    return problems


def _save_entries(conn: Connection, ws: UUID, items: list[schemas.AIProviderWrite]) -> dict[UUID, Any]:
    """Adds or replaces the listed entries and returns them by id."""
    saved = {}
    for item in items:
        row = conn.execute(
            text(
                """INSERT INTO provider_configs(workspace_id, name, location, role, provider_type, base_url,
                                                model_name, connector_id, enabled)
                   VALUES (:ws, :name, :location, :role, :provider_type, :base_url, :model_name, :connector_id,
                           :enabled)
                   RETURNING id, role, location"""
                if item.id is None
                else """UPDATE provider_configs SET name = :name, location = :location, role = :role,
                          provider_type = :provider_type, base_url = :base_url, model_name = :model_name,
                          connector_id = :connector_id, enabled = :enabled
                        WHERE id = :id AND workspace_id = :ws
                        RETURNING id, role, location"""
            ),
            item.model_dump(exclude={"api_key"}) | {"ws": ws},
        ).one()
        saved[row.id] = row
    return saved


def _routing_problems(routing: schemas.Routing, entries: dict[UUID, Any]) -> list[str]:
    problems = []
    for slot, (role, locations) in SLOTS.items():
        target = getattr(routing, slot)
        entry = entries.get(target) if target is not None else None
        if target is not None and (entry is None or entry.role != role or entry.location not in locations):
            problems.append(f"body.routing.{slot}")
    return problems


def _remove_entries(conn: Connection, ws: UUID, ids: list[UUID]) -> None:
    try:
        conn.execute(
            text("DELETE FROM provider_configs WHERE workspace_id = :ws AND id = ANY(:ids)"), {"ws": ws, "ids": ids}
        )
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) != FOREIGN_KEY_VIOLATION:
            raise
        raise ApiError(409, "provider_in_use", "模型条目已有使用记录，不能删除，可以停用。") from None


@router.get(PATH, operation_id="getAISettings")
def get_ai_settings(
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(GET_AI_SETTINGS), scope="function")],
) -> schemas.AISettings:
    return read_settings(ctx.conn, ctx.principal.workspace_id)


@router.put(PATH, operation_id="setAISettings")
def set_ai_settings(
    body: schemas.AISettingsWrite,
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(SET_AI_SETTINGS), scope="function")],
) -> schemas.AISettings:
    conn, ws = ctx.conn, ctx.principal.workspace_id
    # Creating the row first gives concurrent writers of this workspace one row to queue on.
    conn.execute(text("INSERT INTO ai_settings(workspace_id) VALUES (:ws) ON CONFLICT DO NOTHING"), {"ws": ws})
    conn.execute(text("SELECT 1 FROM ai_settings WHERE workspace_id = :ws FOR UPDATE"), {"ws": ws})
    stored = {e.id for e in _entries(conn, ws)}
    hosts: set[HostKey] = {(m.base_url, m.provider_type, m.role, m.model_name) for m in ctx.config.host_models}
    problems = _check_entries(conn, ws, body.providers, stored, hosts)
    saved: dict[UUID, Any] = {}
    if not problems:
        saved = _save_entries(conn, ws, body.providers)
        problems = _routing_problems(body.routing, saved)
    if problems:
        # Raising rolls the whole transaction back, entries saved above included.
        raise ApiError(422, "invalid_request", "AI 设置不符合要求。", details={"fields": problems})
    conn.execute(
        text(
            """UPDATE ai_settings SET enabled = :enabled, remote_content_policy = :remote_content_policy,
                      daily_budget = :daily_budget, output_locale = :output_locale,
                      routing_generation_public = :generation_public, routing_generation_private = :generation_private,
                      routing_embedding = :embedding, routing_rerank = :rerank, updated_at = now()
               WHERE workspace_id = :ws"""
        ),
        body.model_dump(include={"enabled", "remote_content_policy", "daily_budget", "output_locale"})
        | body.routing.model_dump()
        | {"ws": ws},
    )
    removed = list(stored - saved.keys())
    if removed:  # after the routing update, so the settings row no longer points at them
        _remove_entries(conn, ws, removed)
    return read_settings(conn, ws)
