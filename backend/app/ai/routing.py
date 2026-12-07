"""Routing (docs/12 section 4; decisions D14 to D16): which model entry a call carrying a workspace's content goes to.

`route` reads the workspace's AI settings (its generation switch and the four routing slots), the instance switch and
the effective policies of the resources whose content the call carries, then the entry in the slot:

- generation: the slot of the content's effective policy with the global switches applied first (`policy.slot`):
  generation_public for content that may go to a remote model now, generation_private for the rest; disabled content
  has none. An empty slot means that content is not generated (docs/12 section 4).
- embedding and rerank: the embedding and rerank slots, whose entries are on this host (D15; setAISettings takes no
  other, and the egress sends no other).

There is no entry to call (`Route.entry_id` None, `reason` says why) when the slot is empty, or when the egress would
refuse the entry for these values (`policy.refusal`: the workspace's generation switched off, the entry switched off,
the content's policy, a secret for embedding). A generation routed to a connector entry (`Route.location` connector)
is not sent by the egress: the connector fetches its requests (docs/34). Until the connector protocol (T052) carries
them, a job so routed waits (`blocked`, `waiting_connector`), whether the connector is online or not; it is never
sent elsewhere (D16).

A route is read before the call; the egress decides again on what it locks, its slot included (`egress._verdict`), so
a slot cleared, a switch turned off or a resource tightened after the route was read sends nothing to the old entry.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import Connection, text

from app.ai import policy

Role = Literal["generation", "embedding", "rerank"]

READ_SETTINGS = f"""
    SELECT COALESCE(s.enabled, false) AS enabled,  -- no settings row: the defaults of ADR-028 point 2
           COALESCE(s.remote_content_policy, 'disabled') AS remote_content_policy,
           s.routing_generation_public, s.routing_generation_private, s.routing_embedding, s.routing_rerank,
           (SELECT value FROM instance_settings WHERE key = 'allow_remote_providers') AS allow_remote,
           (SELECT COALESCE(json_agg(json_build_array(r.id, r.type, r.ai_policy, r.preferences)), '[]')
            FROM ({policy.READ_POLICIES}) r) AS resources
    FROM workspaces w LEFT JOIN ai_settings s ON s.workspace_id = w.id
    WHERE w.id = :ws"""  # noqa: S608
READ_ENTRY = """
    SELECT e.location, e.role, e.enabled FROM provider_configs e WHERE e.workspace_id = :ws AND e.id = :id"""


@dataclass(frozen=True)
class Route:
    entry_id: UUID | None  # the entry to call; None when there is none
    location: str | None  # where the entry is: host, remote or connector
    reason: str | None  # why there is no entry: no_model (the slot is empty), or the egress's refusal code


def _none(reason: str) -> Route:
    return Route(None, None, reason)


def route(conn: Connection, ws: UUID, role: Role, resource_ids: Sequence[UUID]) -> Route:
    """The entry a call of this role carrying these resources' content goes to now. Raises policy.ResourceNotFound
    when a resource is not one of the workspace's, as the egress would refuse the whole call."""
    wanted = set(resource_ids)
    settings = conn.execute(text(READ_SETTINGS), {"ws": ws, "ids": list(wanted)}).one()
    rows = [(UUID(r[0]), r[1], r[2], r[3]) for r in settings.resources]
    contents = policy.effective_from_rows(rows, wanted).values()
    allow_remote = settings.allow_remote is True  # never set reads as false
    if role == "generation":
        slot = policy.slot(
            contents, remote_content_policy=settings.remote_content_policy, remote_providers_allowed=allow_remote
        )
        if slot is None:
            return _none("policy_disabled")
        entry_id = getattr(settings, f"routing_{slot}")
    else:
        entry_id = getattr(settings, f"routing_{role}")
    if entry_id is None:
        return _none("no_model")
    entry = conn.execute(text(READ_ENTRY), {"ws": ws, "id": entry_id}).one_or_none()
    if entry is None:  # deleted since the settings were read
        return _none("no_model")
    refusal = policy.refusal(
        contents, location=entry.location, role=entry.role, remote_content_policy=settings.remote_content_policy,
        remote_providers_allowed=allow_remote, workspace_enabled=settings.enabled, entry_enabled=entry.enabled,
    )  # fmt: skip
    if refusal is not None:
        return _none(refusal)
    if entry.role != role:  # written around the API: setAISettings puts only an entry of the slot's role in it
        return _none("role_mismatch")
    return Route(entry_id, entry.location, None)
