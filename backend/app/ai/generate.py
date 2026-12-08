"""One generation for a job (T053; docs/12 section 4, docs/34 section 5, docs/16's ai_generate): routed by its content's
slot, then sent through the egress, or left waiting for the connector.

`step` routes the call (`routing.route`), then reads the content of the resources the call names itself, in the same
transaction and on the same snapshot (REPEATABLE READ: the content is as it was when routed, never a later version of it
under the policy read before; T053 R2-02), and has the request body made of that content only: the prompt function
(made by `Request.prompts`) gets nothing else, no connection, so the body carries no content but that of the resources
the call names and the egress decides on (ADR-031 point 4: the body and its resource_ids come from one source, the
caller's part). The body is copied as soon as it is made, so nothing the prompt function keeps can change what is
handed to the egress. A resource gone, or in the trash (`policy.READ_CALLABLE`), is not read: nothing is generated
(`Skipped`, `resource_not_found`). Then:

- no entry (`Route.entry_id` None): nothing is generated (`Skipped`, with routing's reason): content that no model may
  take, an empty slot (docs/12 section 4: that content is not generated), generation switched off. Nothing is sent or
  recorded.
- a connector entry: the job waits (`Waiting`: the handler blocks it with `waiting_connector`, docs/34 section 5),
  whether the connector is online or not; an entry whose connector was revoked is no entry (routing's
  `connector_revoked`). A connector fetches its requests; the queue that carries them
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

A request about one save (`Request.ingestion_id`, the intent job's: ADR-044 point 3) is made of that save too: its raw
request's text and type hints (`Saved`; not its command, which is for audit and statistics only), read in the same
snapshot as the content, only while the resources the call names are every resource the save made or merged into, and
the save has no item without one: its text may hold the link of an item routing never saw. Those two are checked on the
save's items, with whether it has a text (none, or an empty one, is none), before the call is routed and anything
else of the save is read (`SAVE_HOLDS`): a request they do not hold for is not generated (`Skipped`, `save_changed`)
whatever its route, not waiting for a connector's entry (it would wait for a request the save's text is not for), nor
taken for one no model may take. The text is read in the query that checks them again (`READ_SAVE`), so a save they do
not hold for gives no row.

Each body is made by a prompt function made for it (`Request.prompts`, T053 R4-01, R5-01): content read for the host
never reaches a body made for a remote entry after routing again, and a body made again (at a new price, say) carries
the content read for it alone, not that of an earlier one.
"""

import copy
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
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
# The save a request names (:id), while the resources it names (:ids, at least one: R4-01) are every resource the save
# made or merged into, none of the save's items is without one, and the save has a text (not an empty one, R1-03): no
# row otherwise.
OF_SAVE = """
    FROM ingestions g
    WHERE g.workspace_id = :ws AND g.id = :id AND g.raw_payload->>'input_text' <> ''
      AND cardinality(CAST(:ids AS uuid[])) > 0
      AND NOT EXISTS (SELECT 1 FROM ingestion_items i WHERE i.workspace_id = :ws AND i.ingestion_id = :id
                      AND (i.resource_id IS NULL OR i.resource_id <> ALL(:ids)))
      AND NOT EXISTS (SELECT 1 FROM unnest(CAST(:ids AS uuid[])) AS n(id) WHERE NOT EXISTS (
          SELECT 1 FROM ingestion_items i
          WHERE i.workspace_id = :ws AND i.ingestion_id = :id AND i.resource_id = n.id))"""
# Whether OF_SAVE holds, read before the request is routed and anything of the save is (R1-01, R1-02, R2-01, R2-02).
SAVE_HOLDS = f"SELECT EXISTS (SELECT 1 {OF_SAVE})"
# The save's raw request's text and type hints, in the query that checks OF_SAVE again: nothing of a save the request
# does not cover is read.
READ_SAVE = f"""
    SELECT g.raw_payload->>'input_text' AS input_text, g.raw_payload #>> '{{hints,type_hint}}' AS type_hint,
           g.raw_payload #>> '{{hints,subtype}}' AS subtype
    {OF_SAVE}"""


@dataclass(frozen=True)
class Saved:
    """The save a request is about (`Request.ingestion_id`): its raw request's input text and type hints, as it was
    sent."""

    input_text: str
    type_hint: str | None
    subtype: str | None


@dataclass(frozen=True)
class Content:
    """What `step` read of one resource the call names: its title, the user's note, and the current version's clean
    body (canonical_ast; None while it has none)."""

    id: UUID
    type: str
    title: str
    user_note: str
    body: Mapping[str, Any] | None
    saved: Saved | None = None  # the save the request is about, the same for every resource; None for no save


@dataclass(frozen=True)
class Request:
    """A generation over some of a workspace's resources. `prompts` makes a new prompt function each time it is
    called, one for each body `step` has made: the function makes the request body from the resources' content, in the
    order of `resource_ids`, and the egress adds the model's name. What one prompt function keeps of what it was given
    must not reach another (the caller's part, as the body's coming from the content alone is, ADR-031 point 4).
    `ingestion_id`: the save the request is about, every resource of which it names (see the module's docstring)."""

    purpose: str
    prompt_version: str
    resource_ids: Sequence[UUID]
    prompts: Callable[[], Callable[[Sequence[Content]], Mapping[str, Any]]]
    ingestion_id: UUID | None = None


@dataclass(frozen=True)
class Skipped:
    reason: str  # routing's (Route.reason), resource_not_found or save_changed


@dataclass(frozen=True)
class Waiting:
    entry_id: UUID  # the connector entry the content is routed to


def _contents(conn: Connection, workspace_id: UUID, ids: Sequence[UUID]) -> tuple[Content, ...] | None:
    """The content of the resources, in the order of `ids`; None unless every one of them was read."""
    rows = {row.id: row for row in conn.execute(text(READ_CONTENT), {"ws": workspace_id, "ids": list(ids)})}
    if set(rows) != set(ids):
        return None
    return tuple(Content(i, rows[i].type, rows[i].title, rows[i].user_note, rows[i].canonical_ast) for i in ids)


def _of_save(conn: Connection, workspace_id: UUID, ingestion: UUID, ids: Sequence[UUID]) -> bool:
    """Whether the resources named are every one the save made or merged into, none of its items is without one, and
    it has a text (`OF_SAVE`)."""
    return bool(conn.execute(text(SAVE_HOLDS), {"ws": workspace_id, "id": ingestion, "ids": list(ids)}).scalar_one())


def _saved(conn: Connection, workspace_id: UUID, ingestion: UUID, ids: Sequence[UUID]) -> Saved | None:
    """The save, when the resources named are every one it made or merged into, none of its items is without one, and
    it has a text."""
    args = {"ws": workspace_id, "id": ingestion, "ids": list(ids)}
    row = conn.execute(text(READ_SAVE), args).one_or_none()
    return None if row is None else Saved(row.input_text, row.type_hint, row.subtype)


def step(
    engine: Engine, config: AppConfig, workspace_id: UUID, user_id: UUID, request: Request, *,
    lease: egress.Lease | None, timeout: float = 60.0, fake: Fake | None = None,
) -> outbound.Reply | Skipped | Waiting:  # fmt: skip
    """The generation, routed now (see the module's docstring). `lease`: the job's attempt it is made for, None only
    for a call no job makes. Raises egress.Blocked when the egress refuses the call for a reason routing again does
    not answer, or after TRIES routes; ValueError for a request naming no resource (one about a save: save_changed)."""
    ids = tuple(dict.fromkeys(request.resource_ids))
    if not ids:  # a call with no content is not routed by the egress (R2-03): a generation carries some
        if request.ingestion_id is not None:  # nor is it every resource of a save, which made some (R3-01)
            return Skipped("save_changed")
        raise ValueError("a generation is made over at least one resource")
    snapshot = engine.execution_options(isolation_level="REPEATABLE READ")
    for tried in range(1, TRIES + 1):
        with snapshot.begin() as conn:
            set_context(conn, workspace_id=workspace_id, user_id=user_id)
            if request.ingestion_id is not None and not _of_save(conn, workspace_id, request.ingestion_id, ids):
                return Skipped("save_changed")  # whatever the route: no model, a connector's (R2-01, R2-02)
            try:
                route = routing.route(conn, workspace_id, "generation", ids)
            except policy.ResourceNotFound:
                return Skipped("resource_not_found")
            if route.entry_id is None:
                return Skipped(route.reason or "no_model")
            if route.location == "connector":
                return Waiting(route.entry_id)
            contents = _contents(conn, workspace_id, ids)
            if contents is None:  # gone, or put in the trash, since it was routed
                return Skipped("resource_not_found")
            if request.ingestion_id is not None:
                saved = _saved(conn, workspace_id, request.ingestion_id, ids)
                if saved is None:
                    return Skipped("save_changed")
                contents = tuple(replace(content, saved=saved) for content in contents)
            # made by a prompt function of its own, then copied (a read-only mapping too, R6-03): the egress's own,
            # nothing kept elsewhere changes it
            body = copy.deepcopy(dict(request.prompts()(contents)))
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
    raise AssertionError("unreachable")  # the loop returns or raises on its last try
