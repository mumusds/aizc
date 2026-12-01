"""The single egress: every model call goes through `send` (docs/12 section 4; ADR-028 point 6).

Business code never calls a model client, nor `outbound`, itself. Right before each send the egress reads the
entry, the workspace's switches and the resources again and sends nothing unless `policy.refusal` lets the content
go: the workspace's ai_settings.enabled for generation, the entry's own enabled, both switches for a remote entry,
and the effective policy of every resource whose content the request carries, each of them a resource of this
workspace (ADR-028 points 3, 4 and 6; docs/12 section 3). All of these are read by one statement, so the decision
never pairs values that were never in force together. The decision is made when the call is recorded and made
again, in full, once the connection is ready and right before anything is written, so a switch turned off while the
name was looked up or the connection made still stops the request. That last decision locks the switches it rests
on (FOR SHARE, in the order setAISettings locks them: the settings row, then the entry, then the instance switch)
until the request is written: turning one of them off waits for that write, so once it has returned, nothing more
is written on the old decision. A change of a resource's own policy is read the same way but not locked, as its
writers come with later tasks. The last decision gets what is left of the call's time (lock_timeout,
statement_timeout). The call is copied when it is handed over: what was checked, hashed and sent is one body,
whatever the caller does with its own objects meanwhile.

What is sent is bound to the entry, not chosen by the caller: the path is the one of the entry's role on the
OpenAI-compatible interface (docs/12 section 2), so an embedding entry is never asked to generate, and the request's
`model` is the entry's model name, so the model asked is the model approved and recorded. The adapters of T029 and
T053 build provider-specific requests on this same binding.

The last hop (`outbound`) then checks where the request may actually go, against the configuration the egress is
given: a host entry only if it equals, in address, adapter, role and model name, one of the host_models the instance
runs now (so a model the instance dropped gets nothing even while another answers at its address, ADR-030 point 2),
inside host_networks; a remote entry only at public addresses; a connector entry never, as its requests go through
the connector request queue that T052 adds; no redirect followed.

Each call to an entry of the workspace leaves one ai_runs row: `failed` with the reason when it is refused; otherwise
`running` until the reply, then `succeeded` (a 2xx reply), `failed` (another status, even if its reply broke off; or
nothing was written: refused, or the connection could not be made) or `unknown` (the request was being written or
was written, and no usable 2xx reply came back: the model may have run). A row holds codes, the request's hash and
the HTTP status, never the request or the reply.

A run always names the model it used. The entry is locked FOR KEY SHARE before it is read, as setAISettings asks of
whoever records a reference to it: a change of its model identity that holds the entry waits until this row is
committed and then meets it (409), and one committed while this lock waited is what the read after the lock sees.
The transaction commits before the network call, and the last decision's locks end once the request is written, so
no lock is held while a model answers.
"""

import hashlib
import json
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from app.ai import outbound, policy
from app.config import AppConfig
from app.db import set_context

PATHS = {"generation": "/chat/completions", "embedding": "/embeddings", "rerank": "/rerank"}  # appended to base_url

LOCK_ENTRY = "SELECT 1 FROM provider_configs WHERE workspace_id = :ws AND id = :id FOR KEY SHARE"
LOCK_SWITCHES = (  # in the order setAISettings locks them
    "SELECT 1 FROM ai_settings WHERE workspace_id = :ws FOR SHARE",
    "SELECT 1 FROM provider_configs WHERE workspace_id = :ws AND id = :id FOR SHARE",
    "SELECT 1 FROM instance_settings WHERE key = 'allow_remote_providers' FOR SHARE",
)
LOCK_NOT_AVAILABLE, QUERY_CANCELED = "55P03", "57014"
# Everything a decision needs, in one statement and so from one snapshot. Built from constants only.
READ_DECISION = f"""
    SELECT e.location, e.role, e.provider_type, e.base_url, e.model_name, e.enabled,
           COALESCE(s.enabled, false) AS workspace_enabled,  -- no settings row: the defaults of ADR-028 point 2
           COALESCE(s.remote_content_policy, 'disabled') AS remote_content_policy,
           (SELECT value FROM instance_settings WHERE key = 'allow_remote_providers') AS allow_remote,
           (SELECT COALESCE(json_agg(json_build_array(r.id, r.type, r.ai_policy, r.preferences)), '[]')
            FROM ({policy.READ_POLICIES}) r) AS resources
    FROM provider_configs e LEFT JOIN ai_settings s ON s.workspace_id = e.workspace_id
    WHERE e.workspace_id = :ws AND e.id = :id"""  # noqa: S608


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
    payload: Mapping[str, Any]  # the request body for the entry's role; its `model` is the entry's model name


def _request_hash(body: Mapping[str, Any]) -> str:
    canonical = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _target(row: Any) -> outbound.Target:
    return outbound.Target(row.location, row.base_url, row.provider_type, row.role, row.model_name)


def _decision(conn: Connection, call: Call) -> tuple[Any, str | None]:
    """The entry (None if the workspace has no such entry) and why the call may not go (None if it may)."""
    wanted = set(call.resource_ids)
    row = conn.execute(
        text(READ_DECISION), {"ws": call.workspace_id, "id": call.provider_config_id, "ids": list(wanted)}
    ).one_or_none()
    if row is None:
        return None, "entry_not_found"
    try:
        rows = [(UUID(r[0]), r[1], r[2], r[3]) for r in row.resources]
        contents = policy.effective_from_rows(rows, wanted)
    except policy.ResourceNotFound:
        return row, "resource_not_found"
    return row, policy.refusal(
        contents.values(),
        location=row.location,
        role=row.role,
        remote_content_policy=row.remote_content_policy,
        remote_providers_allowed=row.allow_remote is True,  # never set reads as false
        workspace_enabled=row.workspace_enabled,
        entry_enabled=row.enabled,
    )


def _prepare(engine: Engine, call: Call) -> tuple[UUID, outbound.Target, Mapping[str, Any]]:
    """Decides and records the call in one transaction; returns its ai_runs id, where it goes and the body."""
    with engine.begin() as conn:
        set_context(conn, workspace_id=call.workspace_id, user_id=call.user_id)
        conn.execute(text(LOCK_ENTRY), {"ws": call.workspace_id, "id": call.provider_config_id})
        entry, reason = _decision(conn, call)
        if entry is None:
            raise Blocked("entry_not_found")  # ai_runs needs an entry, so nothing is recorded
        body = {**call.payload, "model": entry.model_name}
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
                "hash": _request_hash(body),
                "prompt": call.prompt_version,
                "model": entry.model_name,
                "state": "failed" if reason else "running",
                "result": json.dumps({"error": reason} if reason else {}),
            },
        ).scalar_one()
    if reason is not None:
        raise Blocked(reason)  # after the commit, so the failed row stays
    return run_id, _target(entry), body


def _decided_again(
    engine: Engine, call: Call, target: outbound.Target
) -> Callable[[float], AbstractContextManager[None]]:
    """The last decision, right before anything is written: the same decision, read afresh after locking the switches,
    for the same model; the switches stay locked while the request is written."""

    @contextmanager
    def deciding(end: float) -> Iterator[None]:
        with engine.begin() as conn:
            try:
                left = f"{max(1, int((end - time.monotonic()) * 1000))}ms"
                conn.execute(
                    text(
                        "SELECT set_config('lock_timeout', :left, true), set_config('statement_timeout', :left, true)"
                    ),
                    {"left": left},
                )
                set_context(conn, workspace_id=call.workspace_id, user_id=call.user_id)
                for statement in LOCK_SWITCHES:
                    conn.execute(text(statement), {"ws": call.workspace_id, "id": call.provider_config_id})
                entry, reason = _decision(conn, call)
            except DBAPIError as exc:
                if getattr(exc.orig, "sqlstate", None) not in (LOCK_NOT_AVAILABLE, QUERY_CANCELED):
                    raise
                raise outbound.Refused("timed_out") from None
            if entry is not None and _target(entry) != target:
                reason = "entry_changed"
            if reason is not None:
                raise outbound.Refused(reason)
            yield  # the request is written here, under the locks

    return deciding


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
    call = replace(call, resource_ids=tuple(call.resource_ids), payload=json.loads(json.dumps(call.payload)))
    run_id, target, body = _prepare(engine, call)
    try:
        reply = outbound.post_json(
            config, target, PATHS[target.role], body, timeout=timeout,
            sending=_decided_again(engine, call, target),
        )  # fmt: skip
    except outbound.Refused as exc:
        _finish(engine, call, run_id, "failed", {"error": exc.reason})
        raise Blocked(exc.reason) from None
    except outbound.Unavailable as exc:
        if exc.status is not None and not 200 <= exc.status < 300:  # the model answered no; a redirect included
            _finish(engine, call, run_id, "failed", {"error": "http_status", "status": exc.status})
            raise Blocked("http_status") from None
        _finish(engine, call, run_id, "unknown" if exc.sent else "failed", {"error": exc.reason})
        raise Blocked(exc.reason) from None
    except BaseException:
        _finish(engine, call, run_id, "unknown", {"error": "interrupted"})
        raise
    if not 200 <= reply.status < 300:  # a redirect included: it is never followed
        _finish(engine, call, run_id, "failed", {"error": "http_status", "status": reply.status})
        raise Blocked("http_status")
    _finish(engine, call, run_id, "succeeded", {"status": reply.status})
    return reply
