"""Routing (docs/12 section 4; decisions D14 to D16): which model entry a call carrying a workspace's content goes to.

`route` reads, in one statement, the workspace's AI settings (its generation switch and the four routing slots), the
instance switch, the effective policies of the resources whose content the call carries and the slots' entries; then
it takes the entry in the call's slot:

- generation: the slot of the content's effective policy with the global switches applied first (`policy.slot`):
  generation_public for content that may go to a remote model now, generation_private for the rest; disabled content
  has none. An empty slot means that content is not generated (docs/12 section 4).
- embedding and rerank: the embedding and rerank slots, whose entries are on this host (D15; setAISettings takes no
  other, and the egress sends no other).

There is no entry to call (`Route.entry_id` None, `reason` says why) when the slot is empty, or when the egress would
refuse the entry for these values (`policy.refusal`: the workspace's generation switched off, the entry switched off,
the content's policy, a secret for embedding). A call whose resources are not all the workspace's, or one of them in the
trash (`policy.READ_CALLABLE`), raises policy.ResourceNotFound. A generation routed to a connector entry
(`Route.location` connector) is not sent by the egress: the connector fetches its requests (docs/34). Until the
connector protocol (T052) carries them, a job so routed waits (`blocked`, `waiting_connector`), whether the connector is
online or not; it is never sent elsewhere (D16). An entry whose connector was revoked is none (`connector_revoked`,
T053 R5-02): a revoked connector's token no longer authenticates (docs/34 section 4), so it would fetch nothing, ever;
as with no connector configured (docs/34 section 5), that content is not generated.

A route is read before the call; the egress decides again on what it locks. For a generation call carrying content that
includes its slot (`egress._verdict`): the slot is taken again on the values locked, so after a slot is cleared or
pointed elsewhere, a switch turned off or a resource tightened, nothing is written to the old entry when the content may
no longer go to it, or when its slot now names another entry or none; while the slot it now belongs to still names the
old entry (both generation slots naming one host model, say), it goes there all the same. Embedding and rerank are
checked again on the entry only (still switched on, still this role, on this host, no secret): a call routed before
their slot was cleared or pointed elsewhere may still go to the host entry routing chose, which may take that content
all the same.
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
           (SELECT COALESCE(json_agg(json_build_array(r.id, r.type, r.ai_policy, r.preferences, r.settling)), '[]')
            FROM ({policy.READ_CALLABLE}) r) AS resources,
           -- the slots' entries, in the same statement: a route never pairs a slot with an entry as it was at
           -- another moment (T053 R1-03)
           -- and a connector entry's connector state (T053 R5-02)
           (SELECT json_object_agg(e.id, json_build_array(e.location, e.role, e.enabled, c.state))
            FROM provider_configs e
            LEFT JOIN model_connectors c ON c.workspace_id = e.workspace_id AND c.id = e.connector_id
            WHERE e.workspace_id = w.id AND e.id IN (s.routing_generation_public, s.routing_generation_private,
                                                     s.routing_embedding, s.routing_rerank)) AS entries
    FROM workspaces w LEFT JOIN ai_settings s ON s.workspace_id = w.id
    WHERE w.id = :ws"""  # noqa: S608


@dataclass(frozen=True)
class Route:
    entry_id: UUID | None  # the entry to call; None when there is none
    location: str | None  # where the entry is: host, remote or connector
    reason: str | None  # why there is none: no_model (the slot is empty), connector_revoked, or the egress's refusal


def _none(reason: str) -> Route:
    return Route(None, None, reason)


def route(conn: Connection, ws: UUID, role: Role, resource_ids: Sequence[UUID]) -> Route:
    """The entry a call of this role carrying these resources' content goes to now. Raises policy.ResourceNotFound
    when a resource is not one of the workspace's, as the egress would refuse the whole call."""
    wanted = set(resource_ids)
    settings = conn.execute(text(READ_SETTINGS), {"ws": ws, "ids": list(wanted)}).one()
    rows = [(UUID(r[0]), r[1], r[2], r[3], r[4]) for r in settings.resources]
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
    location, entry_role, enabled, connector = (settings.entries or {})[str(entry_id)]  # it exists (foreign key)
    refusal = policy.refusal(
        contents, location=location, role=entry_role, remote_content_policy=settings.remote_content_policy,
        remote_providers_allowed=allow_remote, workspace_enabled=settings.enabled, entry_enabled=enabled,
    )  # fmt: skip
    if refusal is not None:
        return _none(refusal)
    if entry_role != role:  # written around the API: setAISettings puts only an entry of the slot's role in it
        return _none("role_mismatch")
    if location == "connector" and connector != "active":
        return _none("connector_revoked")
    return Route(entry_id, location, None)
