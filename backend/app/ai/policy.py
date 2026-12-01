"""Which models the content of a resource may reach (docs/12 sections 3 and 4; ADR-028 points 3 and 4).

The effective policy of a resource, strongest first: a secret is always disabled; then the resource's own ai_policy;
for `inherit`, the strictest per-type preference among all members of the workspace, where a member without a
preference for the type counts with the factory default (contracts/enums.json default_ai_policy_by_type).

Whether content may go to a target is decided by `refusal`, which the egress asks before every send:

- remote: the instance's allow_remote_providers and the workspace's remote_content_policy must allow it, and every
  resource in the call must be remote_allowed. Under explicit_per_resource that value must be the resource's own;
  one that comes from a preference or a factory default counts as local_only.
- generation: nothing disabled goes to any generation model; local_only goes to host or connector only.
- embedding and rerank: on this host only (D15), never for a secret; disabled content is still embedded so that it
  can be found.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import Connection, text

Policy = Literal["remote_allowed", "local_only", "disabled"]
STRICTNESS: Mapping[str, int] = {"remote_allowed": 0, "local_only": 1, "disabled": 2}
# contracts/enums.json default_ai_policy_by_type; tests/contract compares the two.
FACTORY_DEFAULTS: Mapping[str, Policy] = {
    "project": "remote_allowed",
    "article": "remote_allowed",
    "website": "remote_allowed",
    "document": "local_only",
    "note": "local_only",
    "image": "local_only",
    "secret": "disabled",
}


@dataclass(frozen=True)
class Effective:
    policy: Policy
    explicit: bool  # the resource's own ai_policy says so, not a preference or a factory default
    secret: bool


def _strictest(values: Iterable[Policy]) -> Policy:
    return max(values, key=STRICTNESS.__getitem__)


def _preference(prefs: Any, resource_type: str) -> Policy:
    """A member's default for the type. An unknown value (the API never writes one) counts as disabled."""
    value = prefs.get(resource_type) if isinstance(prefs, dict) else None
    if value is None:
        return FACTORY_DEFAULTS[resource_type]
    return value if value in STRICTNESS else "disabled"


def effective_policies(conn: Connection, ws: UUID, resource_ids: Sequence[UUID]) -> dict[UUID, Effective]:
    """Effective policies of the workspace's resources among `resource_ids`; ids of other workspaces are absent."""
    resources = conn.execute(
        text("SELECT id, type, ai_policy FROM resources WHERE workspace_id = :ws AND id = ANY(:ids)"),
        {"ws": ws, "ids": list(resource_ids)},
    ).all()
    members = (
        conn.execute(
            text(
                """SELECT s.default_ai_policy FROM memberships m
               LEFT JOIN user_settings s ON s.workspace_id = m.workspace_id AND s.user_id = m.user_id
               WHERE m.workspace_id = :ws"""
            ),
            {"ws": ws},
        )
        .scalars()
        .all()
    )
    out = {}
    for r in resources:
        if r.type == "secret":
            out[r.id] = Effective("disabled", explicit=True, secret=True)
        elif r.ai_policy != "inherit":
            out[r.id] = Effective(r.ai_policy, explicit=True, secret=False)
        else:
            inherited = _strictest([_preference(prefs, r.type) for prefs in members] or [FACTORY_DEFAULTS[r.type]])
            out[r.id] = Effective(inherited, explicit=False, secret=False)
    return out


def instance_allows_remote(conn: Connection) -> bool:
    """The instance switch allow_remote_providers; never set reads as false, so nothing leaves by default."""
    value = conn.execute(
        text("SELECT value FROM instance_settings WHERE key = 'allow_remote_providers'")
    ).scalar_one_or_none()
    return value is True


def refusal(
    contents: Iterable[Effective],
    *,
    location: str,
    role: str,
    remote_content_policy: str,
    remote_providers_allowed: bool,
) -> str | None:
    """Why content with these effective policies may not go to a model of this location and role; None if it may."""
    contents = list(contents)
    if role != "generation":
        if location != "host":
            return "location_not_allowed"
        return "secret" if any(c.secret for c in contents) else None
    if any(c.policy == "disabled" for c in contents):
        return "policy_disabled"
    if location not in ("remote", "host", "connector"):
        return "location_not_allowed"
    if location == "remote":
        if not remote_providers_allowed:
            return "instance_remote_disabled"
        if remote_content_policy not in ("public_only", "explicit_per_resource"):
            return "workspace_remote_disabled"
        explicit_only = remote_content_policy == "explicit_per_resource"
        if any(c.policy != "remote_allowed" or (explicit_only and not c.explicit) for c in contents):
            return "policy_forbids_remote"
    return None
