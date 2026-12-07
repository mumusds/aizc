"""One generation for a job (T053; docs/12 section 4, docs/34 section 5, docs/16's ai_generate): routed by its content's
slot, then sent through the egress, or left waiting for the connector.

`step` routes the call (`routing.route`), then reads the content of the resources the call names itself, in the same
transaction and on the same snapshot (REPEATABLE READ: the content is as it was when routed, never a later version of it
under the policy read before; T053 R2-02), and has the request body made of that content only: the prompt function
(`Request.prompt`) gets nothing else, no connection, so the body carries no content but that of the resources the call
names and the egress decides on (ADR-031 point 4: the body and its resource_ids come from one source, the caller's
part). The body is copied as soon as it is made, so nothing the prompt function keeps can change what is handed to the
egress. A resource gone, or in the trash (`policy.READ_CALLABLE`), is not read: nothing is generated (`Skipped`,
`resource_not_found`). Then:

- no entry (`Route.entry_id` None): nothing is generated (`Skipped`, with routing's reason): content that no model may
  take, an empty slot (docs/12 section 4: that content is not generated), generation switched off. Nothing is sent or
  recorded.
- a connector entry: the job waits (`Waiting`: the handler blocks it with `waiting_connector`, docs/34 section 5),
  whether the connector is online or not. A connector fetches its requests; the queue that carries them
  (connector_requests) comes with the connector protocol (T052), which also takes up the waiting jobs once their
  connector is back. Nothing is sent anywhere else (D16).
- a host or remote entry: the egress sends it for the job's attempt (`lease`: an attempt that no longer holds its job
  sends nothing, `lease_lost`) and for the place routing found the entry at (`Call.location`: the content was read for
  it), deciding again on what it locks, the slot included. When it refuses because something routing rests on changed in
  between (`REROUTE`: the slot, a switch, the content's policy, the entry switched off, removed, given another role,
  moved elsewhere or made another target, a connector's included), the call is routed again and its content read again,
  at most `TRIES` times in all: content tightened, or a switch turned off, before the send goes where its slot says now,
  or nowhere, never to the entry chosen before; an entry made a connector's waits for it; an entry made remote gets the
  content as it is then, read for it. A request stopped for its attempt only (ADR-036 point 5: a new price, a new day)
  is tried again the same way, reserved anew. A resource gone or put in the trash meanwhile ends it as `Skipped`. Any
  other refusal is raised (egress.Blocked) for the handler to end or retry the job, or to drop it on `lease_lost` (the
  job is no longer the attempt's).

The prompt function may keep what it is given (T053 R4-01): once it has had content read for the host, it makes no body
for a remote entry. When routing again finds a remote entry after that, the attempt ends (`Again`, with the refusal that
routed it again) for the job to be tried again with a new request, its prompt function made anew for that attempt.
"""

import copy
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app.ai import egress, outbound, policy, routing
from app.ai.fake import Fake
from app.config import AppConfig
from app.db import set_context

WAITING_CONNECTOR = "waiting_connector"  # docs/34 section 5; the job's error_code while it is blocked
TRIES = 3
REROUTE = frozenset({
    # (not_a_direct_target cannot come: an entry made a connector's since it was routed is entry_changed by then)
    "not_routed", "entry_not_found", "entry_disabled", "entry_changed", "role_changed", "workspace_ai_disabled",
    "workspace_remote_disabled", "instance_remote_disabled", "policy_disabled", "policy_forbids_remote",
    # stopped by the last decision for this attempt only (ADR-036 point 5): tried again at the new price, or reserved
    # anew in the new day
    "price_changed", "day_changed",
})  # fmt: skip
# The content a prompt may be made of, of the resources the call names and no other; none in the trash.
READ_CONTENT = f"""
    SELECT r.id, r.type, r.title, r.user_note, v.canonical_ast
    FROM resources r LEFT JOIN content_versions v ON v.workspace_id = r.workspace_id AND v.id = r.current_version_id
    WHERE r.workspace_id = :ws AND r.id = ANY(:ids) AND {policy.LIVE}"""  # noqa: S608


@dataclass(frozen=True)
class Content:
    """What `step` read of one resource the call names: its title, the user's note, and the current version's clean
    body (canonical_ast; None while it has none)."""

    id: UUID
    type: str
    title: str
    user_note: str
    body: Mapping[str, Any] | None


@dataclass(frozen=True)
class Request:
    """A generation over some of a workspace's resources. `prompt` makes the request body from their content, in the
    order of `resource_ids`; the egress adds the model's name. A request is made for one attempt of a job: what its
    prompt function keeps is not carried into another (see `Again`)."""

    purpose: str
    prompt_version: str
    resource_ids: Sequence[UUID]
    prompt: Callable[[Sequence[Content]], Mapping[str, Any]]


@dataclass(frozen=True)
class Skipped:
    reason: str  # routing's (Route.reason) or resource_not_found


@dataclass(frozen=True)
class Waiting:
    entry_id: UUID  # the connector entry the content is routed to


@dataclass(frozen=True)
class Again:
    """Routed to a remote entry after the prompt function was given content read for the host: the job is to be tried
    again with a new request (T053 R4-01)."""

    reason: str  # the egress's refusal that had the call routed again


def _contents(conn: Connection, workspace_id: UUID, ids: Sequence[UUID]) -> tuple[Content, ...] | None:
    """The content of the resources, in the order of `ids`; None unless every one of them was read."""
    rows = {row.id: row for row in conn.execute(text(READ_CONTENT), {"ws": workspace_id, "ids": list(ids)})}
    if set(rows) != set(ids):
        return None
    return tuple(Content(i, rows[i].type, rows[i].title, rows[i].user_note, rows[i].canonical_ast) for i in ids)


def step(
    engine: Engine, config: AppConfig, workspace_id: UUID, user_id: UUID, request: Request, *,
    lease: egress.Lease | None, timeout: float = 60.0, fake: Fake | None = None,
) -> outbound.Reply | Skipped | Waiting | Again:  # fmt: skip
    """The generation, routed now (see the module's docstring). `lease`: the job's attempt it is made for, None only
    for a call no job makes. Raises egress.Blocked when the egress refuses the call for a reason routing again does
    not answer, or after TRIES routes; ValueError for a request naming no resource."""
    ids = tuple(dict.fromkeys(request.resource_ids))
    if not ids:  # a call with no content is not routed by the egress (R2-03): a generation carries some
        raise ValueError("a generation is made over at least one resource")
    snapshot = engine.execution_options(isolation_level="REPEATABLE READ")
    handed: str | None = None  # where the content the prompt function was last given was read for
    rerouted = ""  # the refusal that had the call routed again
    for tried in range(1, TRIES + 1):
        with snapshot.begin() as conn:
            set_context(conn, workspace_id=workspace_id, user_id=user_id)
            try:
                route = routing.route(conn, workspace_id, "generation", ids)
            except policy.ResourceNotFound:
                return Skipped("resource_not_found")
            if route.entry_id is None:
                return Skipped(route.reason or "no_model")
            if route.location == "connector":
                return Waiting(route.entry_id)
            if handed is not None and handed != "remote" and route.location == "remote":
                return Again(rerouted)  # what the prompt function kept of the host's content must not go out (R4-01)
            contents = _contents(conn, workspace_id, ids)
            if contents is None:  # gone, or put in the trash, since it was routed
                return Skipped("resource_not_found")
            handed = route.location
            body = dict(copy.deepcopy(request.prompt(contents)))  # the egress's own: nothing kept elsewhere changes it
        call = egress.Call(
            workspace_id, user_id, route.entry_id, ids, request.purpose, request.prompt_version, body,
            role="generation", lease=lease, location=route.location,
        )  # fmt: skip
        try:
            return egress.send(engine, config, call, timeout=timeout, fake=fake)
        except egress.Blocked as refused:
            if refused.reason == "resource_not_found":  # removed, or put in the trash, since it was routed
                return Skipped(refused.reason)
            if refused.reason not in REROUTE or tried == TRIES:
                raise
            rerouted = refused.reason
    raise AssertionError("unreachable")  # the loop returns or raises on its last try
