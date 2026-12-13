"""Which models the content of a resource may reach (docs/12 sections 3 and 4; ADR-028 points 3 and 4).

The effective policy of a resource, strongest first: a secret is always disabled; then the resource's own ai_policy;
for `inherit`, the strictest per-type preference among all members of the workspace, where a member without a
preference for the type counts with the factory default (contracts/enums.json default_ai_policy_by_type).

An article that may still be kept as a link (SETTLING; ADR-060 point 7) inherits the strictest of an article's and a
website's: its type is settled only when its page is read, and a policy holds before any model first reads the content
(docs/12 section 3). Its items are not locked with it: what ends that (its item ending, a save naming it an article)
only leaves it as strict as its type alone, and keeping it as a link, which may make it a website, takes the resource's
row FOR UPDATE and writes the stricter policy on it (app.extracting).

Whether content may go to a target is decided by `refusal`, which the egress asks before every send (ADR-028
point 6, first item), in the order of docs/12 section 3:

- a switched-off model entry receives nothing, whatever its role;
- generation: none while the workspace's `enabled` is false (embedding and rerank on this host go on); remote needs
  the instance's allow_remote_providers and the workspace's remote_content_policy first, since the global switches
  come before any resource setting; then nothing disabled goes to any generation model, local_only goes to host or
  connector only, and remote takes only remote_allowed content. Under explicit_per_resource that value must be the
  resource's own; one that comes from a preference or a factory default counts as local_only.
- embedding and rerank: on this host only (D15), never for a secret; disabled content is still embedded so that it
  can be found.

Which routing slot a generation call's content belongs to (docs/12 section 4) is `slot`: generation_public for content
whose effective policy, with the global switches applied first (docs/12 section 3), is remote_allowed; that is, content
`refusal` would let go to a remote model now. Anything else not disabled is generation_private: local_only content,
and remote_allowed content that may not leave now (a switch off, or explicit_per_resource and the value not the
resource's own), which counts as local_only. Disabled content has no slot: it goes to no generation model.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast
from uuid import UUID

from sqlalchemy import Connection, text

# The members' preferences held as read until the transaction ends. Their writer (setPreferences) takes the workspace
# row FOR NO KEY UPDATE first, and the egress's last decision takes it FOR SHARE (ADR-031 point 2). A writer that fixes
# a resource's ai_policy from what it inherits now (pipeline._merge, app.extracting's _pinned) takes it FOR SHARE too,
# before the resource's row as the egress does, and reads the preferences after it: none changes them before it
# commits, and one that changed them before is read as committed.
HOLD_PREFERENCES = text("SELECT 1 FROM workspaces WHERE id = :ws FOR SHARE")
# A save of the resource `r` named it an article (/网页, hints.type_hint), one merged later too (ADR-060 point 3).
NAMED_ARTICLE = """EXISTS (SELECT 1 FROM ingestion_items n
                           JOIN ingestions g ON g.workspace_id = n.workspace_id AND g.id = n.ingestion_id
                           WHERE n.workspace_id = r.workspace_id AND n.resource_id = r.id
                             AND g.raw_payload #>> '{hints,type_hint}' = 'article')"""
# Whether the page of the resource `r` is still read: an item of it still processing, or one whose fetch was blocked
# (an administrator's retry takes it back: pipeline.REOPEN_ITEM).
BEING_READ = """EXISTS (SELECT 1 FROM ingestion_items i
                        WHERE i.workspace_id = r.workspace_id AND i.resource_id = r.id
                          AND i.state IN ('processing', 'needs_action'))"""
# Whether the resource `r` is an article that may still be kept as a link (ADR-060 points 2, 3 and 7): its page still
# read, and no save naming it an article.
SETTLING = f"""CASE WHEN r.type = 'article'
                    THEN {BEING_READ}
                         AND NOT {NAMED_ARTICLE}
                    ELSE false END"""
# One statement, so the resources and the members' preferences come from one snapshot: two statements could pair a
# resource still on inherit with a preference loosened after the resource itself was tightened.
READ_POLICIES = f"""
    SELECT r.id, r.type, r.ai_policy,
           (SELECT json_agg(s.default_ai_policy) FROM memberships m
            LEFT JOIN user_settings s ON s.workspace_id = m.workspace_id AND s.user_id = m.user_id
            WHERE m.workspace_id = :ws) AS preferences,
           {SETTLING} AS settling
    FROM resources r WHERE r.workspace_id = :ws AND r.id = ANY(:ids)"""  # noqa: S608

# A model call carries no content of a resource in the trash: docs/03 J11,
# "移至回收站后搜索、相关推荐和问答均不可返回资源"; docs/06 section 7, "删除立即从检索/推荐排除". Routing and the
# egress read a call's resources with READ_CALLABLE, so a resource in the trash is not found there (`ResourceNotFound`,
# `resource_not_found`) and its content goes nowhere; saving its link again brings it back. READ_POLICIES alone still
# finds it (a save merging into it reads its policy).
LIVE = "r.deleted_at IS NULL AND r.library_state <> 'deleted'"
READ_CALLABLE = f"{READ_POLICIES} AND {LIVE}"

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


class ResourceNotFound(LookupError):
    """A resource of the call is not one of the workspace's; the whole call is refused."""


@dataclass(frozen=True)
class Effective:
    policy: Policy
    explicit: bool  # the resource's own ai_policy says so, not a preference or a factory default
    secret: bool


def _strictest(values: Iterable[Policy]) -> Policy:
    return max(values, key=STRICTNESS.__getitem__)


def _preference(prefs: Any, resource_type: str) -> Policy:
    """A member's default for the type: the factory default without a preference row or without the type; any value
    other than the three policies (the API never writes one; JSON null, arrays and objects included) is disabled."""
    if prefs is None or resource_type not in prefs:
        return FACTORY_DEFAULTS[resource_type]
    value = prefs[resource_type]
    return cast(Policy, value) if isinstance(value, str) and value in STRICTNESS else "disabled"


def effective_policies(conn: Connection, ws: UUID, resource_ids: Sequence[UUID]) -> dict[UUID, Effective]:
    """Effective policies of the resources whose content a call carries. Raises ResourceNotFound when any of them is
    not a resource of the workspace, rather than leaving it out of the decision; the error does not say which, nor
    whether it exists elsewhere. No ids means no resource content (a synthetic probe, say)."""
    wanted = set(resource_ids)
    rows = conn.execute(text(READ_POLICIES), {"ws": ws, "ids": list(wanted)}).all()
    return effective_from_rows([(r.id, r.type, r.ai_policy, r.preferences, r.settling) for r in rows], wanted)


def effective_from_rows(rows: Iterable[tuple[UUID, str, str, Any, bool]], wanted: set[UUID]) -> dict[UUID, Effective]:
    """The effective policies from READ_POLICIES rows (id, type, ai_policy, preferences, settling), for a caller that
    reads them as part of a larger statement. Raises ResourceNotFound unless the rows are exactly the wanted
    resources."""
    rows = list(rows)
    if {resource_id for resource_id, *_ in rows} != wanted:
        raise ResourceNotFound
    out = {}
    for resource_id, resource_type, ai_policy, preferences, settling in rows:
        if resource_type == "secret":
            out[resource_id] = Effective("disabled", explicit=True, secret=True)
        elif ai_policy != "inherit":
            out[resource_id] = Effective(cast(Policy, ai_policy), explicit=True, secret=False)
        else:
            members = preferences or [None]  # json_agg gives one null per member without a preference row
            types = (resource_type, "website") if settling else (resource_type,)  # SETTLING
            inherited = _strictest([_preference(prefs, kind) for prefs in members for kind in types])
            out[resource_id] = Effective(inherited, explicit=False, secret=False)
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
    workspace_enabled: bool,
    entry_enabled: bool,
) -> str | None:
    """Why content with these effective policies may not go to a model of this location and role; None if it may.
    workspace_enabled is the workspace's ai_settings.enabled, entry_enabled the target entry's own enabled."""
    contents = list(contents)
    if role != "generation":
        if not entry_enabled:
            return "entry_disabled"
        if location != "host":
            return "location_not_allowed"
        return "secret" if any(c.secret for c in contents) else None
    if not workspace_enabled:
        return "workspace_ai_disabled"
    if not entry_enabled:
        return "entry_disabled"
    if location not in ("remote", "host", "connector"):
        return "location_not_allowed"
    if location == "remote":
        if not remote_providers_allowed:
            return "instance_remote_disabled"
        if remote_content_policy not in ("public_only", "explicit_per_resource"):
            return "workspace_remote_disabled"
    if any(c.policy == "disabled" for c in contents):
        return "policy_disabled"
    if location == "remote":
        explicit_only = remote_content_policy == "explicit_per_resource"
        if any(c.policy != "remote_allowed" or (explicit_only and not c.explicit) for c in contents):
            return "policy_forbids_remote"
    return None


Slot = Literal["generation_public", "generation_private"]


def slot(contents: Iterable[Effective], *, remote_content_policy: str, remote_providers_allowed: bool) -> Slot | None:
    """The routing slot of a generation call carrying content with these effective policies, None if any of it is
    disabled (see the module's docstring)."""
    contents = list(contents)
    if any(c.policy == "disabled" for c in contents):
        return None
    may_leave = refusal(
        contents, location="remote", role="generation", remote_content_policy=remote_content_policy,
        remote_providers_allowed=remote_providers_allowed, workspace_enabled=True, entry_enabled=True,
    ) is None  # fmt: skip
    return "generation_public" if may_leave else "generation_private"
