"""One generation for a job (T053; docs/12 section 4, docs/34 section 5, docs/16's ai_generate): routed by its content's
slot, then sent through the egress, or left waiting for the connector.

`step` routes the call (`routing.route`) and has its request body made from the same resources, in the same
transaction, so the body carries only the content of the resources the call names (ADR-031 point 4: the body and its
resource_ids come from one source, the caller's part). Then:

- no entry (`Route.entry_id` None): nothing is generated (`Skipped`, with routing's reason): content that no model may
  take, an empty slot (docs/12 section 4: that content is not generated), generation switched off. Nothing is sent or
  recorded. So is a call whose resource is gone (`resource_not_found`).
- a connector entry: the job waits (`Waiting`: the handler blocks it with `waiting_connector`, docs/34 section 5),
  whether the connector is online or not. A connector fetches its requests; the queue that carries them
  (connector_requests) comes with the connector protocol (T052), which also takes up the waiting jobs once their
  connector is back. Nothing is sent anywhere else (D16).
- a host or remote entry: the egress sends it, deciding again on what it locks, the slot included. When it refuses
  because something routing rests on changed in between (`REROUTE`: the slot, a switch, the content's policy, the entry
  switched off or removed), the call is routed again, at most `TRIES` times in all: content tightened, or a switch
  turned off, before the send goes where its slot says now, or nowhere, never to the entry chosen before. Any other
  refusal is raised (egress.Blocked) for the handler to end or retry the job.

The handler must not change the body `step` hands to the egress (ADR-031 point 4): `step` makes it and hands it over.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine

from app.ai import egress, outbound, policy, routing
from app.ai.fake import Fake
from app.config import AppConfig
from app.db import set_context

WAITING_CONNECTOR = "waiting_connector"  # docs/34 section 5; the job's error_code while it is blocked
TRIES = 3
REROUTE = frozenset({
    "not_routed", "entry_not_found", "entry_disabled", "workspace_ai_disabled", "workspace_remote_disabled",
    "instance_remote_disabled", "policy_disabled", "policy_forbids_remote",
})  # fmt: skip


@dataclass(frozen=True)
class Request:
    """A generation over some of a workspace's resources. `body` makes the request body from those resources, as the
    connection it is given reads them; the egress adds the model's name."""

    purpose: str
    prompt_version: str
    resource_ids: Sequence[UUID]
    body: Callable[[Connection], Mapping[str, Any]]


@dataclass(frozen=True)
class Skipped:
    reason: str  # routing's (Route.reason) or resource_not_found


@dataclass(frozen=True)
class Waiting:
    entry_id: UUID  # the connector entry the content is routed to


def step(
    engine: Engine, config: AppConfig, workspace_id: UUID, user_id: UUID, request: Request, *, timeout: float = 60.0,
    fake: Fake | None = None,
) -> outbound.Reply | Skipped | Waiting:  # fmt: skip
    """The generation, routed now (see the module's docstring). Raises egress.Blocked when the egress refuses the
    call for a reason routing again does not answer, or after TRIES routes."""
    ids = tuple(request.resource_ids)
    for tried in range(1, TRIES + 1):
        with engine.begin() as conn:
            set_context(conn, workspace_id=workspace_id, user_id=user_id)
            try:
                route = routing.route(conn, workspace_id, "generation", ids)
            except policy.ResourceNotFound:
                return Skipped("resource_not_found")
            if route.entry_id is None:
                return Skipped(route.reason or "no_model")
            if route.location == "connector":
                return Waiting(route.entry_id)
            body = dict(request.body(conn))
        call = egress.Call(
            workspace_id, user_id, route.entry_id, ids, request.purpose, request.prompt_version, body,
            role="generation",
        )  # fmt: skip
        try:
            return egress.send(engine, config, call, timeout=timeout, fake=fake)
        except egress.Blocked as refused:
            if refused.reason == "resource_not_found":  # removed since it was routed
                return Skipped(refused.reason)
            if refused.reason not in REROUTE or tried == TRIES:
                raise
    raise AssertionError("unreachable")  # the loop returns or raises on its last try
