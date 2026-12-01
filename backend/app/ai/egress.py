"""The single egress: every model call goes through `send` (docs/12 section 4; ADR-028 point 6).

Business code never calls a model client, nor `outbound`, itself. Right before each send the egress reads the
entry, the workspace's switches and the resources again, in one transaction, and sends nothing unless
`policy.refusal` lets the content go: the workspace's ai_settings.enabled for generation, the entry's own enabled,
both switches for a remote entry, and the effective policy of every resource whose content the payload carries, each
of them a resource of this workspace (ADR-028 points 3, 4 and 6; docs/12 section 3).

The last hop (`outbound`) then checks where the request may actually go, against the configuration the egress is
given: a host entry only if it equals, in address, adapter, role and model name, one of the host_models the instance
runs now (so a model the instance dropped gets nothing even while another answers at its address, ADR-030 point 2),
inside host_networks; a remote entry only at public addresses; a connector entry never, as its requests go through
the connector request queue that T052 adds; no redirect followed.

Each call to an entry of the workspace leaves one ai_runs row: `failed` with the reason when it is refused here;
otherwise `running` until the reply, then `succeeded` (a 2xx reply), `failed` (another status, or the last hop
refused before sending anything) or `unknown` (the connection broke or the reply was unusable, after the request may
have reached the model). A row holds codes, the payload's hash and the HTTP status, never the payload or the reply.

The entry is locked FOR KEY SHARE before it is read, as setAISettings asks of whoever records a reference to it: a
change of its model identity in flight waits until this row is committed and then meets it (409), so a run always
names the model it used. The transaction commits before the network call, so no lock is held while a model answers;
a switch turned off after that commit does not stop a request already on its way.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app.ai import outbound, policy
from app.config import AppConfig
from app.db import set_context


class Blocked(Exception):
    """Nothing was sent, or the call did not succeed. `reason` is a fixed code, the one its ai_runs row records."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Call:
    workspace_id: UUID
    user_id: UUID
    provider_config_id: UUID
    resource_ids: Sequence[UUID]  # every resource whose content is in the payload; none for synthetic text
    purpose: str
    prompt_version: str
    path: str  # appended to the entry's base_url
    payload: Mapping[str, Any]


def _payload_hash(payload: Mapping[str, Any]) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _refusal(conn: Connection, call: Call, entry: Any) -> str | None:
    settings = conn.execute(
        text("SELECT enabled, remote_content_policy FROM ai_settings WHERE workspace_id = :ws"),
        {"ws": call.workspace_id},
    ).one_or_none()
    enabled, remote_content_policy = settings or (False, "disabled")  # no row: the defaults of ADR-028 point 2
    try:
        contents = policy.effective_policies(conn, call.workspace_id, call.resource_ids)
    except policy.ResourceNotFound:
        return "resource_not_found"
    return policy.refusal(
        contents.values(),
        location=entry.location,
        role=entry.role,
        remote_content_policy=remote_content_policy,
        remote_providers_allowed=policy.instance_allows_remote(conn),
        workspace_enabled=enabled,
        entry_enabled=entry.enabled,
    )


def _prepare(engine: Engine, call: Call) -> tuple[UUID, outbound.Target]:
    """Decides and records the call in one transaction; returns its ai_runs id and where to send it."""
    with engine.begin() as conn:
        set_context(conn, workspace_id=call.workspace_id, user_id=call.user_id)
        entry = conn.execute(
            text(
                """SELECT location, role, provider_type, base_url, model_name, enabled FROM provider_configs
                   WHERE workspace_id = :ws AND id = :id FOR KEY SHARE"""
            ),
            {"ws": call.workspace_id, "id": call.provider_config_id},
        ).one_or_none()
        if entry is None:
            raise Blocked("entry_not_found")  # ai_runs needs an entry, so nothing is recorded
        reason = _refusal(conn, call, entry)
        run_id: UUID = conn.execute(
            text(
                """INSERT INTO ai_runs(workspace_id, resource_id, provider_config_id, purpose, input_hash,
                                       prompt_version, model_version, state, result)
                   VALUES (:ws, :resource, :entry, :purpose, :hash, :prompt, :model, :state, CAST(:result AS jsonb))
                   RETURNING id"""
            ),
            {
                "ws": call.workspace_id,
                # the one resource of the call, if it has one and it is this workspace's
                "resource": call.resource_ids[0]
                if len(set(call.resource_ids)) == 1 and reason != "resource_not_found"
                else None,
                "entry": call.provider_config_id,
                "purpose": call.purpose,
                "hash": _payload_hash(call.payload),
                "prompt": call.prompt_version,
                "model": entry.model_name,
                "state": "failed" if reason else "running",
                "result": json.dumps({"error": reason} if reason else {}),
            },
        ).scalar_one()
    if reason is not None:
        raise Blocked(reason)  # after the commit, so the failed row stays
    return run_id, outbound.Target(entry.location, entry.base_url, entry.provider_type, entry.role, entry.model_name)


def _finish(engine: Engine, call: Call, run_id: UUID, state: str, result: Mapping[str, Any]) -> None:
    with engine.begin() as conn:
        set_context(conn, workspace_id=call.workspace_id, user_id=call.user_id)
        conn.execute(
            text(
                """UPDATE ai_runs SET state = :state, result = CAST(:result AS jsonb)
                   WHERE id = :id AND workspace_id = :ws"""
            ),
            {"state": state, "result": json.dumps(result), "id": run_id, "ws": call.workspace_id},
        )


def send(engine: Engine, config: AppConfig, call: Call, *, timeout: float = 60.0) -> outbound.Reply:
    """Checks, records and sends one model call; returns a 2xx reply. Raises Blocked otherwise."""
    run_id, target = _prepare(engine, call)
    try:
        reply = outbound.post_json(config, target, call.path, call.payload, timeout=timeout)
    except outbound.Refused as exc:
        _finish(engine, call, run_id, "failed", {"error": exc.reason})
        raise Blocked(exc.reason) from None
    except outbound.Unavailable as exc:
        _finish(engine, call, run_id, "unknown", {"error": exc.reason})
        raise Blocked(exc.reason) from None
    except BaseException:
        _finish(engine, call, run_id, "unknown", {"error": "interrupted"})
        raise
    if not 200 <= reply.status < 300:  # a redirect included: it is never followed
        _finish(engine, call, run_id, "failed", {"error": "http_status", "status": reply.status})
        raise Blocked("http_status")
    _finish(engine, call, run_id, "succeeded", {"status": reply.status})
    return reply
