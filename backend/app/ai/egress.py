"""The single egress: every model call goes through `send` (docs/12 section 4; ADR-028 point 6).

Business code never calls a model client, nor `outbound`, itself. Right before each send the egress reads the entry,
the workspace's switches and the resources again and sends nothing unless `policy.refusal` lets the content go: the
workspace's ai_settings.enabled for generation, the entry's own enabled, both switches for a remote entry, and the
effective policy of every resource whose content the request carries, each of them a resource of this workspace
(ADR-028 points 3, 4 and 6; docs/12 section 3). All of these are read by one statement, so the decision never pairs
values that were never in force together. The decision is made when the call is recorded and made again, in full,
once the connection is ready and right before anything is written, so a switch turned off while the name was looked
up or the connection made still stops the request. That last decision locks the rows it rests on (FOR SHARE, in the
order setAISettings locks them) and decides on the values those locks return, a missing row counting as off: the
entry always; for generation also the workspace's settings row, the instance switch (remote generation, and any
generation carrying content, whose routing slot depends on it), the workspace row and the call's resources. It keeps
them locked until the request is written, so a change to one of them (a switch turned off, a resource's own policy
tightened, a routing slot changed) waits for that write and, once it has returned, nothing more is written on the old
decision. A generation call carrying content goes only to the entry in its content's routing slot (`_verdict`;
ADR-031 point 1). Members' preferences and memberships are read in the same statement as
the resources; their writers, which come with later tasks, take the workspace row FOR NO KEY UPDATE first and so are
ordered the same way (ADR-031 point 2); both decisions run in READ COMMITTED, so a read after a lock sees what was
committed before the lock came. If the database session holding the locks ends while the request is being written,
the locks go with it and this ordering does not hold. Every wait of the call shares its one deadline: the database
waits get what is left of it (lock_timeout, statement_timeout, set before each). A call whose entry could not be
locked in time leaves no run, as a run must name its entry; once the entry and its workspace are held, a decision is
always recorded: if writing the record times out (the resource's row held, say) or its resource was deleted
meanwhile, it is written again without the resource and with no time limit, waiting at most for a lock on ai_runs
itself. Waiting for a pooled connection is bounded by the engine's own pool_timeout, not by the call: before the run
is recorded it ends the call with no run, at the last decision it is a refusal, and a write-back that fails leaves
the run `running`, unless only the acknowledgement of its commit was lost (ADR-031 points 3 and 4). The call is
copied when it is handed over: what was checked, hashed and sent is one body, whatever the caller does with its own
objects meanwhile; a body that cannot be sent as UTF-8 JSON is refused before anything is decided, with no run.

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

A 2xx reply succeeds only if it carries what its role must give back (`adapter.conforms`, ADR-036 point 9); one
that does not fails as `bad_reply`. Each run is settled when it ends (ADR-036 point 4): a run that wrote nothing, and
any run of a host or connector entry, costs 0; a remote run costs what its reply reports (`usage.cost`), else its token
counts at the prices recorded with the run, else it stays unknown (null), never 0. The token counts a reply gives are
recorded on the run and added to the usage counter of the run's month (UTC, by when it was recorded, as the day's
spending is) for where the entry is (remote, or local). Settling a remote run changes the day's spending, so it first
takes the workspace's settings row FOR NO KEY UPDATE (ADR-036 point 5), whether or not the run wrote anything; like
any write-back, this wait is not part of the call's deadline (ADR-031 point 3). Anything that goes wrong between the
reply and its settlement leaves the run `unknown`, never `running`.

A call to a remote entry has a cost ceiling (`adapter.ceiling`, ADR-036 point 3), worked out at the entry's prices
when the call is recorded and reserved on its run (reserved_cost); when it is not known (a price not known) it is 0
and the run is marked `ceiling_unknown`. A request the ceiling would not bound (`adapter.bounded`: a field or a message
part other than text and what bounds what it writes, more than one candidate, no `max_tokens`) is refused
(`bad_payload`). Recording a call to a remote entry takes the workspace's settings row first (FOR NO KEY UPDATE, before
the entry, as setAISettings), so a workspace's budget checks and reservations come one at a time (ADR-036 point 5);
with no settings row to lock, the call is decided on the defaults, as one that came before the first save. Whether
the entry is remote is read before any lock; a call to an entry that became remote meanwhile starts again, locking
the settings row, so a host or connector call never waits for it. With a daily budget a call is refused when its
ceiling is not known (`price_unknown`), when the day's spending (UTC, each run at its actual cost, else its
reservation) leaves no room for its ceiling or is spent already (`budget_exhausted`), or when a run of the day that
went with no ceiling still costs an unknown amount (`spend_unknown`); the run is recorded at the time of that check,
so it counts on the day it was checked against. The last decision checks again on what its locks return, the
settings row among them: the entry's prices are still those the call reserved at (`price_changed`), the call's
ceiling is known if there is a budget now (`price_unknown`), the budget as it is now still has room for it with its
reservation counted once (the reasons above), and the day it was recorded on has not ended (`day_changed`). A call
stopped by any of these costs 0.

An entry whose provider_type is `fake` is answered by the fake model a test registered (`fake.Fake`, ADR-036 point 10),
after the same decisions, in place of the network: it takes the request under the last decision's locks, where a
request is written, and answers once they are let go, where a reply is read. Without one the entry is refused
(`fake_unavailable`) and recorded, whatever else would refuse it. A remote fake entry's only address is none, as the
settings take it: one with an address (written around the API) is refused by the last hop as bad_url.

An entry's API key (ADR-036 point 1) is decrypted here, in the last decision, under the entry's lock, and nowhere
else: with the locked entry's own workspace, id, location, adapter and address as associated data, so a ciphertext
moved to another entry or left on one whose destination has changed does not open. It goes only to an https address,
as `Authorization: Bearer <key>`: an entry holding a key (a ciphertext or a key_mac, even a JSON null one, as only
the API's delete removes it) at an http address is refused (`insecure_transport`) when the call is recorded, before
anything is connected to, and again at the last hop before decrypting; `outbound` sends credentials over https only.
A key that cannot be had sends nothing (`key_unreadable`):
a ciphertext that does not open (no secret_key, another one, damaged, moved, or longer than any key seals to, which
is never read in full, nor is a key_mac longer than a digest), a key_mac whose ciphertext is gone, or a key that
opens empty, breaks the key rule or is not the one the entry's key_mac was taken of (a ciphertext swapped back to one
from before the key was changed). An address the settings would not take is refused as bad_url before any of this. The
entry is then marked `key_unreadable` (a value that is not a JSON object is replaced, as nothing the program reads is
in it) where the run is settled, so the call takes no more pooled connections (ADR-031 point 3), and only if the
entry still holds what was tried: entering the key again (setAISettings) is not undone. The key is never logged,
recorded or put in an error.

A run always names the model it used (`result.model`). The entry is locked FOR KEY SHARE before it is read, as
setAISettings asks of whoever records a reference to it: a change of its model identity (which locks the entry) or its
removal waits until this row is committed and then goes ahead, as a run does not hold the entry (ADR-036 point 7; a
removed entry's runs keep the model they name, their entry set to null), and one committed while this lock waited is
what the read after the lock sees.
The transaction commits before the network call, and the last decision's locks end once the request is written, so
no lock is held while a model answers.
"""

import hashlib
import hmac
import json
import queue
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, ExitStack, contextmanager
from dataclasses import dataclass, replace
from decimal import Decimal, localcontext
from pathlib import Path
from typing import Any, NoReturn
from uuid import UUID

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.ai import adapter, fingerprint, keys, outbound, policy
from app.ai.fake import PROVIDER_TYPE as FAKE
from app.ai.fake import Fake, address_taken
from app.ai.fake import Request as FakeRequest
from app.config import AppConfig, shown_url
from app.db import RuntimeRoleError, set_context

# The entry and its workspace, the rows an ai_runs row must reference: once both are held, recording a run waits for
# nothing but the key share of its resource.
LOCK_ENTRY = """SELECT 1 FROM provider_configs p JOIN workspaces w ON w.id = p.workspace_id
                WHERE p.workspace_id = :ws AND p.id = :id FOR KEY SHARE"""
# Where the entry is, read with no lock: whether recording the call takes the settings row (ADR-036 point 5).
PEEK_LOCATION = "SELECT location FROM provider_configs WHERE workspace_id = :ws AND id = :id"
# Recorded at :at, the time the day's budget was checked against (TODAY), when it was; else as the row is written.
# A probe's run that ends with a definite result (`ok` or `failed`, :checked) records when, by the database's time
# (`checked_at`): whoever ends the job, the check is dated by it (ADR-036 point 6, write-back). So does SETTLE.
RECORD_RUN = """INSERT INTO ai_runs(workspace_id, resource_id, job_id, provider_config_id, purpose, input_hash,
                                   prompt_version, model_version, state, result, reserved_cost, actual_cost, created_at)
                VALUES (:ws, :resource, :job, :entry, :purpose, :hash, :prompt, :model, :state,
                        CAST(:result AS jsonb) || CASE WHEN CAST(:checked AS boolean)
                            THEN jsonb_build_object('checked_at', statement_timestamp()) ELSE '{}' END,
                        :reserved, :actual, COALESCE(CAST(:at AS timestamptz), statement_timestamp()))
                RETURNING id"""
# A probe's attempt (ADR-036 point 6) takes its job's row after the settings row and before the entry, then checks
# the lease in a statement of its own, so the check uses the time after any wait for the lock (as app.jobs does).
PROBE_JOB = "SELECT 1 FROM jobs WHERE workspace_id = :ws AND id = :job FOR UPDATE"
# The last hop holds the job's row FOR SHARE while the request is written, and settling a run of the job takes it FOR
# NO KEY UPDATE first, as do renewing, ending or cancelling the job and taking over its lease: each is ordered with the
# last hop by this lock, after the settings row (ADR-036 point 6, "写出之前再核对一次").
PROBE_JOB_FOR_SHARE = "SELECT 1 FROM jobs WHERE workspace_id = :ws AND id = :job FOR SHARE"
PROBE_JOB_FOR_SETTLING = "SELECT 1 FROM jobs WHERE workspace_id = :ws AND id = :job FOR NO KEY UPDATE"
PROBE_LEASE = """SELECT state = 'running' AND lease_token = :token AND lease_expires_at > clock_timestamp()
                 FROM jobs WHERE workspace_id = :ws AND id = :job"""
# The same, as the seconds the lease has left (none when it is not this attempt's): the last hop starts writing only
# within them, on its own clock (R4-01).
PROBE_LEASE_LEFT = """SELECT CASE WHEN state = 'running' AND lease_token = :token
                                  THEN EXTRACT(EPOCH FROM lease_expires_at - clock_timestamp()) END
                      FROM jobs WHERE workspace_id = :ws AND id = :job"""
# What the job's runs settled: whether one is `ok` or `failed` (the first failed one's error), what they spent (each
# at its actual cost, else its reservation: a run whose result is not known counts at what it reserved; each at most
# :most, more than a probe may be allowed, so no sum overflows), and whether one is still in flight: not ended, and
# recorded within its own call's time limit (`call_timeout`, this attempt's if it has none) and the grace. Every run of
# the job counts, whatever its date (a clock set back included, R3-01).
PROBE_RUNS = """
    SELECT COALESCE(bool_or(result->>'probe_outcome' = 'ok'), false) AS ok,
           COALESCE(bool_or(result->>'probe_outcome' = 'failed'), false) AS failed,
           (array_agg(result->>'error' ORDER BY created_at, id)
                FILTER (WHERE result->>'probe_outcome' = 'failed'))[1] AS failed_error,
           COALESCE(sum(LEAST(COALESCE(actual_cost, reserved_cost), :most)), 0) AS spent,
           COALESCE(bool_or(state IN ('reserved', 'running') AND created_at > clock_timestamp() - make_interval(
               secs => COALESCE(CASE WHEN jsonb_typeof(result->'call_timeout') = 'number'
                                     THEN (result->>'call_timeout')::float8 END, :timeout) + :grace)), false)
               AS in_flight
    FROM ai_runs WHERE workspace_id = :ws AND job_id = :job"""
# The last decision's locks, in the order setAISettings locks: the settings row, then the entry.
SETTINGS_FOR_SHARE = """SELECT enabled, remote_content_policy, daily_budget,
                               routing_generation_public, routing_generation_private
                        FROM ai_settings WHERE workspace_id = :ws FOR SHARE"""
INSTANCE_FOR_SHARE = "SELECT value FROM instance_settings WHERE key = 'allow_remote_providers' FOR SHARE"
# Generation also holds the workspace row and the call's resources (ADR-031 point 2): a resource's own ai_policy is
# ordered by its row; a writer of members' preferences or of memberships takes the workspace row FOR NO KEY UPDATE
# first, which waits for a request being written (FOR SHARE), while foreign key checks (FOR KEY SHARE) do not.
WORKSPACE_FOR_SHARE = "SELECT 1 FROM workspaces WHERE id = :ws FOR SHARE"
# The last decision's resources: their rows locked first, in id order, then read by a statement of their own
# (READ_CALLABLE: a resource in the trash is not found), whose snapshot comes after the locks. What a writer that held
# one committed is seen then, its save's item ended too (policy.SETTLING reads the items, which no lock here covers).
RESOURCES_FOR_SHARE = "SELECT id FROM resources WHERE workspace_id = :ws AND id = ANY(:ids) ORDER BY id FOR SHARE"
# What changes the day's spending, or checks it, is ordered by the workspace's settings row (ADR-036 point 5): recording
# a remote run (its budget checked and its ceiling reserved), taking it before the entry as setAISettings does, and
# settling one. The last decision holds it FOR SHARE while the request is written, so neither comes in between.
SETTINGS_FOR_SPENDING = "SELECT 1 FROM ai_settings WHERE workspace_id = :ws FOR NO KEY UPDATE"
SETTLE = """UPDATE ai_runs SET state = :state, actual_cost = :cost,
                               result = result || CAST(:result AS jsonb) || CASE WHEN CAST(:checked AS boolean)
                                   THEN jsonb_build_object('checked_at', statement_timestamp()) ELSE '{}' END,
                               input_tokens = :inputs, output_tokens = :outputs
            WHERE id = :id AND workspace_id = :ws"""
# The usage counter for where the entry is, of the month (UTC) the run was recorded in: however long the settlement
# waits, tokens count where the run happened.
COUNT_TOKENS = """INSERT INTO usage_counters(workspace_id, period, metric, value)
                  SELECT workspace_id, date_trunc('month', created_at AT TIME ZONE 'UTC')::date, :metric, :tokens
                  FROM ai_runs WHERE id = :id AND workspace_id = :ws
                  ON CONFLICT (workspace_id, period, metric)
                  DO UPDATE SET value = usage_counters.value + EXCLUDED.value, updated_at = now()"""
LOCK_NOT_AVAILABLE, QUERY_CANCELED, FOREIGN_KEY_VIOLATION = "55P03", "57014", "23503"
# Both decisions lock, then read: each statement must see what was committed before its lock came (ADR-031 point 2),
# whatever the server's or role's default isolation is. The first statement of the transaction.
READ_COMMITTED = "SET TRANSACTION ISOLATION LEVEL READ COMMITTED"


# Everything a decision needs, in one statement and so from one snapshot. Built from constants only.
# An entry's price as stored (ADR-036 point 3), its own digits: null when not known, and when it is not a JSON number
# that is not negative (a row written other than by setAISettings, which accepts no other).
def _stored_price(side: str) -> str:
    stored = f"e.capabilities->'prices'->'{side}'"
    # nested, as PostgreSQL may evaluate either side of an AND first: the cast only ever sees a number
    number = f"CASE WHEN ({stored})::numeric >= 0 THEN {stored} #>> '{{}}' END"
    return f"CASE WHEN jsonb_typeof({stored}) = 'number' THEN {number} END"


READ_DECISION = f"""
    SELECT e.location, e.role, e.provider_type, e.base_url, e.model_name, e.enabled, e.connector_id,
           {_stored_price("input")} AS input_price,
           {_stored_price("output")} AS output_price,
           COALESCE(s.enabled, false) AS workspace_enabled,  -- no settings row: the defaults of ADR-028 point 2
           COALESCE(s.remote_content_policy, 'disabled') AS remote_content_policy,
           s.daily_budget, s.routing_generation_public, s.routing_generation_private,
           (SELECT value FROM instance_settings WHERE key = 'allow_remote_providers') AS allow_remote,
           (e.secret_ciphertext IS NOT NULL OR e.capabilities->'key_mac' IS NOT NULL) AS keyed,
           e.base_url AS stored_base_url, {fingerprint.stored("e.")},  -- what a probe's version is compared with
           (SELECT COALESCE(json_agg(json_build_array(r.id, r.type, r.ai_policy, r.preferences, r.settling)), '[]')
            FROM ({policy.READ_CALLABLE}) r) AS resources
    -- :settings false: the settings row was to be locked and there was none, so a row saved since does not count
    FROM provider_configs e LEFT JOIN ai_settings s ON s.workspace_id = e.workspace_id AND CAST(:settings AS boolean)
    WHERE e.workspace_id = :ws AND e.id = :id"""  # noqa: S608
ENTRY_FOR_SHARE = f"""
    SELECT e.location, e.role, e.provider_type, e.base_url, e.model_name, e.enabled,
           {_stored_price("input")} AS input_price,
           {_stored_price("output")} AS output_price,
           -- a ciphertext longer than any key seals to is not read: it cannot open
           CASE WHEN octet_length(e.secret_ciphertext) <= {keys.SEALED[-1]} THEN e.secret_ciphertext END
               AS secret_ciphertext,
           sha256(e.secret_ciphertext) AS cipher_sha, e.capabilities->'key_mac' IS NOT NULL AS has_mac,
           -- nor a key_mac longer than a digest: it cannot match
           CASE WHEN length(e.capabilities->>'key_mac') <= {keys.MAC_BYTES * 2} THEN e.capabilities->>'key_mac' END
               AS key_mac,
           e.connector_id, e.base_url AS stored_base_url, {fingerprint.stored("e.")}  -- a probe's version, again
    FROM provider_configs e WHERE e.workspace_id = :ws AND e.id = :id FOR SHARE"""  # noqa: S608
# The day's spending (ADR-036 point 5), the day being the one (UTC) the statement runs in, besides the run :run (none
# when a call is recorded): what the rest of the day spent, each run counted at no more than a dollar over the largest
# budget, so the sum stays within numeric while every comparison with a budget comes out as with the whole amounts;
# whether another run of it with no ceiling still costs an unknown amount; whether :run is of this day; and the time.
MOST_BUDGET = Decimal(1_000_000)  # ai_settings.daily_budget's largest (database/001_initial.sql)
TODAY = """
    SELECT COALESCE(sum(LEAST(COALESCE(r.actual_cost, r.reserved_cost), :most))
                    FILTER (WHERE r.id IS DISTINCT FROM CAST(:run AS uuid)), 0) AS spent,
           COALESCE(bool_or(r.result -> 'ceiling_unknown' = 'true'::jsonb AND r.actual_cost IS NULL)
                    FILTER (WHERE r.id IS DISTINCT FROM CAST(:run AS uuid)), false) AS unknown,
           COALESCE(bool_or(r.id = CAST(:run AS uuid)), false) AS today,
           statement_timestamp() AS at
    FROM ai_runs r
    WHERE r.workspace_id = :ws AND r.created_at >= date_trunc('day', statement_timestamp(), 'UTC')
          AND r.created_at < date_trunc('day', statement_timestamp(), 'UTC') + interval '24 hours'"""
# With no budget to check, the last decision needs only to know whether the run :run is of the day (UTC) the statement
# runs in: it does not add up the day under the settings row's lock.
RUN_TODAY = """
    SELECT created_at >= date_trunc('day', statement_timestamp(), 'UTC')
           AND created_at < date_trunc('day', statement_timestamp(), 'UTC') + interval '24 hours' AS today
    FROM ai_runs WHERE id = :run AND workspace_id = :ws"""


class Blocked(Exception):
    """Nothing was sent, or the call did not succeed. `reason` is a fixed code, the one its ai_runs row records; for a
    probe's attempt that recorded a run, `outcome` is the run's `probe_outcome` (ADR-036 point 6), else None."""

    def __init__(self, reason: str, outcome: str | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.outcome = outcome


@dataclass(frozen=True)
class Probe:
    """An attempt of a probe job (ADR-036 point 6): the job, held by `lease_token`; the entry's version the user
    confirmed; and what the user allowed the probe and its retries to cost, in dollars. `timeout`: its call's time
    limit, which with PROBE_GRACE bounds how long a later attempt waits for it. `role`: the entry's role its request
    was made for, read before deciding: the entry the decision finds at the confirmed version must have it (R1-03)."""

    job_id: UUID
    lease_token: UUID
    version: str
    max_cost: Decimal
    timeout: float
    role: str


@dataclass(frozen=True)
class Lease:
    """The job's attempt a call is made for (T053 R1-04): the job, held by `lease_token`. The egress sends only while
    the attempt holds it, as for a probe's attempt (ADR-036 point 6): checked at the first decision (else `lease_lost`
    and nothing recorded) and at the last, which holds the job's row while the request is written and has the writer
    start only within the lease (`ready()`). A probe's attempt names its job in `Call.probe` instead."""

    job_id: UUID
    lease_token: UUID


PROBE_GRACE = 60.0  # seconds past its call's time limit that a run still in flight is waited for (ADR-036 point 6)
PROBE_MOST = Decimal(2)  # more than any probe may be allowed (testAIProvider: at most $1)


@dataclass(frozen=True)
class Call:
    workspace_id: UUID
    user_id: UUID
    provider_config_id: UUID
    resource_ids: Sequence[UUID]  # every resource whose content is in the payload; none for synthetic text
    purpose: str
    prompt_version: str
    payload: Mapping[str, Any]  # the request body for the entry's role; its `model` is the entry's model name
    probe: Probe | None = None  # the probe job this call is an attempt of, if any
    # The role the call was made for (routing chose its entry for it); a call carrying content must name it, and the
    # entry must still have it at both decisions, else `role_changed` (T053 R1-01).
    role: str | None = None
    lease: Lease | None = None  # the job's attempt the call is made for, if a job makes it (not a probe's)
    # Where the entry was when routing chose it (Route.location), for a call routing made: the content was read for that
    # place, so an entry moved elsewhere since (made remote, say) is `entry_changed` at either decision (T053 R3-01).
    location: str | None = None


class ProbeSettled(Blocked):
    """A probe job one of whose runs already has a definite result (ADR-036 point 6): nothing is sent or recorded.
    `reason` is `probe_ok`, or `probe_failed` with `error` the first failed run's."""

    def __init__(self, reason: str, error: str | None = None) -> None:
        super().__init__(reason)
        self.error = error


# A probe's run is `failed` (ADR-036 point 6) when it failed on the entry itself: the model answered 4xx, or its reply
# did not conform, or the egress refused it for the entry's or the workspace's settings. Anything else that ended it,
# a refusal of this attempt only included, is `none`, as is a run whose state is not known, and one whose request the
# egress would not send as it was (`bad_payload`: the caller's, not the entry's).
ENTRY_FAILURES = frozenset({
    "bad_reply", "bad_url", "insecure_transport", "key_unreadable", "address_not_allowed",
    "entry_disabled", "workspace_ai_disabled", "workspace_remote_disabled", "instance_remote_disabled",
    "location_not_allowed", "not_a_direct_target", "host_model_not_configured", "fake_unavailable", "price_unknown",
})  # fmt: skip


def probe_outcome(state: str, result: Mapping[str, Any]) -> str:
    """A probe run's `probe_outcome` once it ended: `ok`, `failed` or `none` (ADR-036 point 6)."""
    if state == "succeeded":
        return "ok"
    if state != "failed":
        return "none"
    if result.get("error") == "http_status":
        status = result.get("status")
        return "failed" if isinstance(status, int) and 400 <= status < 500 else "none"
    return "failed" if result.get("error") in ENTRY_FAILURES else "none"


def _request_hash(body: Mapping[str, Any]) -> str:
    canonical = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _identity(entry: Any) -> dict[str, Any]:
    """The model a run uses, as the run records it (ADR-036 point 7): the address as getAISettings shows it."""
    return {
        "location": entry.location,
        "role": entry.role,
        "provider_type": entry.provider_type,
        "base_url": "" if entry.location == "connector" else shown_url(entry.base_url),
        "model_name": entry.model_name,
        "connector_id": None if entry.connector_id is None else str(entry.connector_id),
    }


def _target(row: Any) -> outbound.Target:
    return outbound.Target(row.location, row.base_url, row.provider_type, row.role, row.model_name)


def _prices(entry: Any) -> adapter.Prices:
    """The entry's prices as stored, exactly (the JSON number's own digits)."""
    return adapter.Prices(
        None if entry.input_price is None else Decimal(entry.input_price),
        None if entry.output_price is None else Decimal(entry.output_price),
    )


@dataclass(frozen=True)
class _Prepared:
    run_id: UUID
    target: outbound.Target
    body: Mapping[str, Any]
    prices: adapter.Prices  # what the run is settled at, and its ceiling was worked out at
    ceiling: Decimal | None  # reserved (reserved_cost); None when not known, and 0 reserved


class _OutOfTime(Exception):
    pass


class _Remote(Exception):
    """The entry turned out remote, and the settings row was not locked: the call is decided again, locking it."""


def _bound(conn: Connection, end: float) -> None:
    """Gives the next statement what is left of the call's time; raises _OutOfTime when nothing is left."""
    left = end - time.monotonic()
    if left <= 0:
        raise _OutOfTime
    conn.execute(
        text("SELECT set_config('lock_timeout', :left, true), set_config('statement_timeout', :left, true)"),
        {"left": f"{max(1, int(left * 1000))}ms"},
    )


def _sqlstate(exc: DBAPIError) -> str | None:
    return getattr(exc.orig, "sqlstate", None)


def _timed_out(exc: DBAPIError) -> bool:
    return _sqlstate(exc) in (LOCK_NOT_AVAILABLE, QUERY_CANCELED)


def _verdict(
    call: Call, entry: Any, enabled: bool, remote_content_policy: str, allow_remote: Any, resources: Iterable[Any],
    slots: Any,
) -> str | None:  # fmt: skip
    """Why the call may not go to the entry, from the values read; None if it may. `slots`: the settings row read
    (routing_generation_public and _private), None when there is none.

    A generation call that carries content must also go to the entry routing gives that content now (docs/12 section 4;
    ADR-031 point 1, the part left to T053): the entry in the slot of its effective policy, the switches applied
    (`policy.slot`), else `not_routed`. The slot is taken again on the values read: after a slot is cleared or pointed
    elsewhere, a switch turned off or a resource tightened, the call goes to the entry routing chose before only if the
    content may still go there and the slot it now belongs to still names that entry. A call with no content (a probe's
    synthetic text) is not routed. The instance switch counts as off when it has no row (ADR-031 point 2: a row not
    locked counts as off): content that may go out then belongs to generation_private, the stricter slot. A first INSERT
    of the switch has no row to wait for, so a request already decided that way is still written to the private slot's
    entry, never out (T053 R1-02, a stated limit)."""
    if call.role is not None and entry.role != call.role:  # the entry was given another role since it was routed
        return "role_changed"
    try:
        contents = policy.effective_from_rows(resources, set(call.resource_ids))
    except policy.ResourceNotFound:
        return "resource_not_found"
    reason = policy.refusal(
        contents.values(),
        location=entry.location,
        role=entry.role,
        remote_content_policy=remote_content_policy,
        remote_providers_allowed=allow_remote is True,  # never set reads as false
        workspace_enabled=enabled,
        entry_enabled=entry.enabled,
    )
    if reason is None and call.location is not None and entry.location != call.location:
        return "entry_changed"  # moved elsewhere since it was routed, to a place its content may go to now (R3-01)
    if reason is None and entry.role == "generation" and contents:
        slot = policy.slot(
            contents.values(), remote_content_policy=remote_content_policy,
            remote_providers_allowed=allow_remote is True,
        )  # fmt: skip
        routed = None if slots is None or slot is None else getattr(slots, f"routing_{slot}")
        if routed != call.provider_config_id:
            return "not_routed"
    return reason


def _decision(conn: Connection, call: Call, *, settings: bool) -> tuple[Any, str | None]:
    """The entry (None if the workspace has no such entry) and why the call may not go (None if it may); with
    `settings` false, on the defaults of ADR-028 point 2, as if the workspace had no settings row."""
    params = {"ws": call.workspace_id, "id": call.provider_config_id, "ids": list(set(call.resource_ids)),
              "settings": settings}  # fmt: skip
    row = conn.execute(text(READ_DECISION), params).one_or_none()
    if row is None:
        return None, "entry_not_found"
    resources = [(UUID(r[0]), r[1], r[2], r[3], r[4]) for r in row.resources]
    verdict = _verdict(call, row, row.workspace_enabled, row.remote_content_policy, row.allow_remote, resources, row)
    return row, verdict


def _over_budget(budget: Decimal, day: Any, ceiling: Decimal) -> str | None:
    """Why a call with this ceiling does not fit the day's budget, `day` the rest of the day (TODAY); None if it fits
    (ADR-036 point 5). The budget being spent already stops even a call whose ceiling is 0."""
    with localcontext(adapter.EXACT):
        if day.spent >= budget or day.spent + ceiling > budget:
            return "budget_exhausted"
    return "spend_unknown" if day.unknown else None


@dataclass(frozen=True)
class _Reservation:
    ceiling: Decimal | None  # None when not known
    reason: str | None  # why the call may not go; None if it may
    at: Any = None  # when the day's budget was checked, if it was: the run is recorded at that time


def _reservation(
    conn: Connection, call: Call, entry: Any, body: Mapping[str, Any], prices: adapter.Prices, end: float
) -> _Reservation:
    """A call to a remote entry, recorded under the settings row's lock: its cost ceiling, and why it may not go
    (ADR-036 points 3 and 5): a request whose ceiling would not bound what it can cost; with a daily budget, a ceiling
    not known, or one the day's budget has no room for. The entry is held and read by now, so a deadline that passes
    while the day is read is a refusal recorded like any other (`timed_out`, ADR-031 point 4)."""
    if not adapter.bounded(entry.role, body):
        return _Reservation(None, "bad_payload")
    ceiling = adapter.ceiling(body, prices)
    if entry.daily_budget is None:
        return _Reservation(ceiling, None)
    if ceiling is None:
        return _Reservation(None, "price_unknown")
    try:
        with conn.begin_nested():  # a statement cut short leaves the transaction, its locks and all, usable
            _bound(conn, end)
            day = conn.execute(text(TODAY), {"ws": call.workspace_id, "run": None, "most": MOST_BUDGET + 1}).one()
    except (_OutOfTime, DBAPIError) as exc:
        if isinstance(exc, DBAPIError) and not _timed_out(exc):
            raise
        return _Reservation(None, "timed_out")
    return _Reservation(ceiling, _over_budget(entry.daily_budget, day, ceiling), day.at)


class _ProbeWaits(Exception):
    """A probe's attempt does not fit what is left, and a run of its job still in flight holds part of it."""


def _probe_runs(conn: Connection, call: Call, probe: Probe, end: float) -> Any:
    """What the probe job's runs settled and spent (PROBE_RUNS); ProbeSettled when one has a definite result."""
    _bound(conn, end)
    params = {"ws": call.workspace_id, "job": probe.job_id, "most": PROBE_MOST, "timeout": probe.timeout}
    runs = conn.execute(text(PROBE_RUNS), params | {"grace": PROBE_GRACE}).one()
    if runs.ok:
        raise ProbeSettled("probe_ok")
    if runs.failed:
        raise ProbeSettled("probe_failed", runs.failed_error)
    return runs


def _probe_reservation(
    conn: Connection, call: Call, probe: Probe, entry: Any, body: Mapping[str, Any], prices: adapter.Prices,
    runs: Any, end: float,
) -> _Reservation:  # fmt: skip
    """A probe's attempt at a remote entry (ADR-036 point 6): its ceiling must be known and fit what the user allowed,
    less what the job's runs spent, and then the day's budget, if there is one. Not fitting while a run of the job is
    still in flight holds part of it is not decided now (_ProbeWaits)."""
    if not adapter.bounded(entry.role, body):
        return _Reservation(None, "bad_payload")
    ceiling = adapter.ceiling(body, prices)
    if ceiling is None:  # prices the version confirmed have one (testAIProvider): never sent uncapped all the same
        return _Reservation(None, "price_unknown")
    with localcontext(adapter.EXACT):
        short = ceiling > probe.max_cost - runs.spent
    if short:
        if runs.in_flight:
            raise _ProbeWaits
        return _Reservation(None, "max_cost_exhausted")
    reservation = _reservation(conn, call, entry, body, prices, end)
    if reservation.reason == "budget_exhausted" and runs.in_flight:
        raise _ProbeWaits
    return reservation


def _prepare(engine: Engine, call: Call, end: float, fake: Fake | None) -> _Prepared:
    """Decides and records the call in one transaction; returns its ai_runs id, where it goes, the body and prices.
    Deciding again (`_Remote`) takes a second transaction on the same connection: a call takes at most three from the
    pool (ADR-031 point 3)."""
    try:
        with engine.connect() as conn:
            try:
                return _decide_and_record(conn, call, end, fake, spending=None)
            except _Remote:
                return _decide_and_record(conn, call, end, fake, spending=True)
    except (_OutOfTime, PoolTimeout):
        raise Blocked("timed_out") from None
    except _ProbeWaits:
        raise Blocked("probe_waits") from None  # nothing recorded: waiting is not an attempt
    except DBAPIError as exc:
        if not _timed_out(exc):
            raise
        raise Blocked("timed_out") from None  # the entry could not be read or referenced in time: no run


def _decide_and_record(
    conn: Connection, call: Call, end: float, fake: Fake | None, *, spending: bool | None
) -> _Prepared:
    """`spending`: whether to lock the settings row (ADR-036 point 5); None to lock it if the entry is remote now."""
    params = {"ws": call.workspace_id, "id": call.provider_config_id}
    with conn.begin():
        conn.execute(text(READ_COMMITTED))
        set_context(conn, workspace_id=call.workspace_id, user_id=call.user_id)
        if spending is None:
            _bound(conn, end)
            spending = conn.execute(text(PEEK_LOCATION), params).scalar_one_or_none() == "remote"
        settings = True  # read with no lock, as before ADR-036 (a host or connector call checks no budget)
        if spending:
            _bound(conn, end)  # before the entry, as setAISettings
            settings = conn.execute(text(SETTINGS_FOR_SPENDING), {"ws": call.workspace_id}).first() is not None
        probe = call.probe
        if probe is not None:  # ADR-036 point 6: the settings row, then the job's, then the lease checked
            job = {"ws": call.workspace_id, "job": probe.job_id, "token": probe.lease_token}
            _bound(conn, end)
            conn.execute(text(PROBE_JOB), job)
            _bound(conn, end)
            if conn.execute(text(PROBE_LEASE), job).scalar_one_or_none() is not True:
                raise Blocked("lease_lost")  # nothing recorded: the job is not this attempt's
        elif call.lease is not None:
            # A job's attempt (T053 R1-04, R2-01): its job's row too, after the settings row and before the entry, then
            # the lease in a statement of its own; the row is held FOR SHARE until the run is recorded, so a cancel in
            # progress (FOR UPDATE) is waited for, within the call's deadline, and then seen, before anything is
            # recorded; and the run's reference to the job waits for nothing more.
            job = {"ws": call.workspace_id, "job": call.lease.job_id, "token": call.lease.lease_token}
            _bound(conn, end)
            conn.execute(text(PROBE_JOB_FOR_SHARE), job)
            _bound(conn, end)
            if conn.execute(text(PROBE_LEASE), job).scalar_one_or_none() is not True:
                raise Blocked("lease_lost")
        # a definite result decides the job before the entry is looked at: its runs outlive it (ON DELETE SET NULL)
        runs = None if probe is None else _probe_runs(conn, call, probe, end)
        _bound(conn, end)
        conn.execute(text(LOCK_ENTRY), params)
        _bound(conn, end)
        entry, reason = _decision(conn, call, settings=settings)
        if entry is None:  # ai_runs needs an entry, so nothing is recorded; a probe's is no longer the one confirmed
            raise Blocked("entry_not_found" if probe is None else "provider_changed")
        remote = entry.location == "remote"
        if remote and not spending:
            raise _Remote  # rolled back: nothing is recorded, and the call is decided again
        unknown_resource = reason == "resource_not_found"
        if entry.provider_type == FAKE and fake is None:
            reason = "fake_unavailable"  # ADR-036 point 10: no test registered the fake, whatever else holds
        taken = address_taken(entry.location, entry.provider_type, entry.base_url)  # else bad_url (4c-3b R2-04)
        if reason is None and entry.keyed and _insecure(entry) and taken:
            # ADR-036 point 1: refused before anything is connected to; an address the settings would not take is
            # refused by the last hop as bad_url, whatever else holds
            reason = "insecure_transport"
        if probe is not None and fingerprint.version(dict(entry._mapping)) != probe.version:
            reason = "provider_changed"  # whatever else holds: the user confirmed another entry (ADR-036 point 6)
        elif probe is not None and reason is None and entry.role != probe.role:
            # the confirmed entry, nothing else refusing it, yet its request made for another role (read while the
            # entry was changed, and changed back since): not sent; the attempt makes its request again (R1-03)
            reason = "role_changed"
        prices = _prices(entry)
        body = {**call.payload, "model": entry.model_name}
        reservation = _Reservation(None, None)
        if remote and reason is None:
            if probe is None:
                reservation = _reservation(conn, call, entry, body, prices, end)
            else:
                reservation = _probe_reservation(conn, call, probe, entry, body, prices, runs, end)
            reason = reservation.reason
        ceiling = reservation.ceiling if reason is None else None
        # every run of a probe says how it ended, `none` until it does, and its own call's time limit
        ended = probe_outcome("failed", {"error": reason}) if probe and reason else "none"
        run = {
            "ws": call.workspace_id,
            # the one resource of the call, if it has one and it is this workspace's
            "resource": call.resource_ids[0] if len(set(call.resource_ids)) == 1 and not unknown_resource else None,
            "job": probe.job_id if probe is not None else call.lease.job_id if call.lease is not None else None,
            "entry": call.provider_config_id,
            "purpose": call.purpose,
            "hash": _request_hash(body),
            "prompt": call.prompt_version,
            "model": entry.model_name,
            "state": "failed" if reason else "running",
            # ADR-036 point 7: the run names the model it used itself, so it stays true whatever later becomes of
            # the entry; ending the run adds to this, never replaces it.
            # A remote call that goes with no ceiling (one not known, and no budget) is marked: a day with such
            # a run, its cost still unknown, stops a budget set later that day (ADR-036 point 5, spend_unknown).
            # A remote run is settled at the prices it was recorded with (ADR-036 point 4), which its ceiling was
            # worked out at and the last decision compares with the entry's.
            "result": json.dumps(
                {"model": _identity(entry)}
                | ({"ceiling_unknown": True} if remote and reason is None and ceiling is None else {})
                | ({"prices": {"input": entry.input_price, "output": entry.output_price}} if remote else {})
                | ({"error": reason} if reason else {})
                | ({"probe_outcome": ended, "call_timeout": probe.timeout} if probe else {})
            ),
            "checked": ended != "none",
            # ADR-036 points 4 and 5: reserved at its ceiling (0 when not known); settled at 0 when it is known to
            # cost nothing: a host or connector entry, or a refusal, which writes nothing (and reserves nothing); a
            # remote call's cost stays unknown (null) until it ends (_finish).
            "reserved": ceiling or Decimal(0),
            "actual": 0 if reason or not remote else None,
            "at": reservation.at,
        }
        try:
            with conn.begin_nested():
                _bound(conn, end)
                run_id: UUID = conn.execute(text(RECORD_RUN), run).scalar_one()
        except (_OutOfTime, DBAPIError) as exc:
            if isinstance(exc, DBAPIError) and not (_timed_out(exc) or _sqlstate(exc) == FOREIGN_KEY_VIOLATION):
                raise
            # The resource's key share did not come in time (its row is being deleted, say), or the resource was
            # deleted once the decision had read it: the entry and the workspace are held, so the foreign key that
            # failed is the resource's. The decision stands and is recorded without the resource; this waits only
            # for a lock on ai_runs itself, which nothing but a migration takes (ADR-031 point 3).
            conn.execute(
                text("SELECT set_config('lock_timeout', '0', true), set_config('statement_timeout', '0', true)")
            )
            run_id = conn.execute(text(RECORD_RUN), run | {"resource": None}).scalar_one()
        if call.lease is not None and conn.execute(text(PROBE_LEASE), job).scalar_one_or_none() is not True:
            # A job's attempt whose lease ran out while the run waited to be recorded (for the entry's lock, or a
            # resource's key share): rolled back, so no run and no reservation stay (T053 R4-02).
            raise Blocked("lease_lost")
    if reason is not None:  # after the commit, so the failed row stays
        raise Blocked(reason, ended if probe else None)
    return _Prepared(run_id, _target(entry), body, prices, ceiling)


def _still_affordable(run: _Prepared, entry: Any, settings: Any, day: Any) -> str | None:
    """Why the last decision stops a call to a remote entry on its prices and the day's budget, as they are now
    (ADR-036 point 5); None if it may go. `day` is the rest of the day (TODAY), with this run's reservation counted
    once, as its ceiling."""
    budget = None if settings is None else settings.daily_budget
    prices = _prices(entry)
    if budget is not None and not prices.known:
        return "price_unknown"
    if prices != run.prices:  # compared as numbers: 1.5 and 1.50 are one price
        return "price_changed"
    if budget is not None:
        if run.ceiling is None:  # known prices whose ceiling is not an amount (adapter.ceiling)
            return "price_unknown"
        over = _over_budget(budget, day, run.ceiling)
        if over is not None:
            return over
    return None if day.today else "day_changed"


def _insecure(entry: Any) -> bool:
    """Whether a key may not go to the entry's address (ADR-036 point 1): an http one, as setAISettings refuses a key
    there (422), or a remote entry's that is not https, such as a remote fake's, which has none (4c-3b R3-01)."""
    address: str = entry.base_url
    scheme = address.split(":", 1)[0].lower()
    return scheme == "http" or (entry.location == "remote" and scheme != "https")


class _ProbeDecided(outbound.Refused):
    """The last hop found a run of the probe's job with a definite result: nothing was sent, and the attempt ends as
    that run says (ADR-036 point 6), its own run recorded as `probe_settled`."""

    def __init__(self, settled: ProbeSettled) -> None:
        super().__init__("probe_settled")
        self.settled = settled


class _KeyUnreadable(outbound.Refused):
    """The entry's key could not be had: nothing was sent. Carries the SHA-256 of the ciphertext tried (None: there
    was none), never the key."""

    def __init__(self, seen: bytes | None) -> None:
        super().__init__("key_unreadable")
        self.seen = seen


def _credentials(master: bytes | None, call: Call, entry: Any) -> dict[str, str]:
    """The locked entry's key as the request's header, or none for an entry that holds no key: neither a ciphertext
    nor a key_mac (ADR-036 point 1). One with a key_mac and no ciphertext lost its key and sends nothing."""
    seen = None if entry.cipher_sha is None else bytes(entry.cipher_sha)
    if seen is None and not entry.has_mac:
        return {}
    if _insecure(entry):  # before decrypting
        raise outbound.Refused("insecure_transport")
    if master is None or entry.secret_ciphertext is None:  # no secret_key; none stored, or too long to open
        raise _KeyUnreadable(seen)
    where = keys.associated_data(
        call.workspace_id, call.provider_config_id, entry.location, entry.provider_type, entry.base_url
    )
    try:
        key = keys.unseal(master, bytes(entry.secret_ciphertext), where)
    except keys.Unreadable:
        raise _KeyUnreadable(seen) from None
    # the same rule as saving, and the key the entry's key_mac (and so its version) was taken of; compared as bytes,
    # as a key_mac written around the API may hold anything
    mac = (entry.key_mac or "").encode("utf-8")
    if not key or not keys.well_formed(key) or not hmac.compare_digest(keys.key_mac(master, key).encode(), mac):
        raise _KeyUnreadable(seen)
    return {"Authorization": f"Bearer {key}"}


MARK_UNREADABLE = """
    UPDATE provider_configs
    SET capabilities = CASE WHEN jsonb_typeof(capabilities) = 'object' THEN capabilities ELSE '{}'::jsonb END
                       || jsonb_build_object('key_unreadable', true)
    WHERE workspace_id = :ws AND id = :id
      AND sha256(secret_ciphertext) IS NOT DISTINCT FROM CAST(:seen AS bytea)
      AND (secret_ciphertext IS NOT NULL OR capabilities->'key_mac' IS NOT NULL)"""


def _mark_unreadable(conn: Connection, call: Call, seen: bytes | None) -> None:
    """Marks the entry key_unreadable (ADR-036 point 1), only while it still holds what was tried (`seen`, the
    SHA-256 of its ciphertext, or None with a key_mac and no ciphertext): a key entered again meanwhile stays
    unmarked."""
    conn.execute(text(MARK_UNREADABLE), {"ws": call.workspace_id, "id": call.provider_config_id, "seen": seen})


def _lease_held(conn: Connection, call: Call, probe: Probe | Lease, end: float) -> float:
    """The attempt's lease, on the database's time now, in a statement of its own: `lease_lost` when gone. Returns
    when it runs out on this process's clock (time.monotonic()), counted from before the statement was sent, so no
    later than it does on the database's."""
    _bound(conn, end)
    held = {"ws": call.workspace_id, "job": probe.job_id, "token": probe.lease_token}
    asked = time.monotonic()
    left = conn.execute(text(PROBE_LEASE_LEFT), held).scalar_one_or_none()
    if left is None or left <= 0:
        raise outbound.Refused("lease_lost")
    return asked + float(left)


def _probe_checks(conn: Connection, call: Call, probe: Probe, end: float) -> tuple[Any, Any]:
    """A probe's own checks, each decided as soon as it can be, before any later lock is waited for (R1-03): its job's
    row taken FOR SHARE, then the lease (`lease_lost`) and a run of the job with a definite result (`_ProbeDecided`);
    the entry taken FOR SHARE, then the lease once more, as its lock may have been waited for (R2-03), then the entry
    (`entry_not_found`) and its version (`provider_changed`). None of them reads the entry's key, address or policy.
    Returns what the job's runs hold (PROBE_RUNS; nothing settles them while the job's row is held) and the entry."""
    _bound(conn, end)
    conn.execute(text(PROBE_JOB_FOR_SHARE), {"ws": call.workspace_id, "job": probe.job_id})
    _lease_held(conn, call, probe, end)
    try:
        runs = _probe_runs(conn, call, probe, end)
    except ProbeSettled as found:
        raise _ProbeDecided(found) from None
    _bound(conn, end)
    entry = conn.execute(text(ENTRY_FOR_SHARE), {"ws": call.workspace_id, "id": call.provider_config_id}).one_or_none()
    _lease_held(conn, call, probe, end)
    if entry is None:
        raise outbound.Refused("entry_not_found")
    if fingerprint.version(dict(entry._mapping)) != probe.version:
        raise outbound.Refused("provider_changed")
    return runs, entry


def _decided_again(
    engine: Engine, call: Call, run: _Prepared, master: bytes | None
) -> tuple[Callable[[float], AbstractContextManager[dict[str, str]]], Callable[[], None]]:
    """The last decision, right before anything is written, for the same model: on the values its locks return,
    which stay locked while the request is written. It gives the headers to send with: the entry's key, if any. With
    it comes `ready()`, which the writer calls under those locks right before anything is written: a probe's lease, or
    a job's (`Call.lease`), run out by then (on this process's clock, from the decision's last look at it) is
    `lease_lost` (R4-01, R5-01).

    A job's attempt (`Call.lease`) holds its job's row the same way (FOR SHARE, after the settings row and before the
    entry) and checks the lease right after it and once more after every other lock (else `lease_lost`; T053 R1-04).

    A probe's attempt also holds its job's row (FOR SHARE, after the settings row) and checks, on the database's time
    and the values the lock returns, each as soon as it can and before anything else: the lease is still this
    attempt's (else `lease_lost`); no other run of the job has a definite result (else not sent, and the attempt ends
    by that run, `_ProbeDecided`); the entry is still the version confirmed (else `provider_changed`, before any other
    refusal, `price_unknown` included); for a remote entry, the job's runs as they stand, this one at its ceiling,
    still fit what the user allowed (else `max_cost_exhausted`); and, after every other lock was had, the lease once
    more. ADR-036 point 6, "写出之前再核对一次"."""
    target = run.target
    generation, remote = target.role == "generation", target.location == "remote"
    params = {"ws": call.workspace_id, "id": call.provider_config_id}
    probe = call.probe
    lease_ends: list[float] = []  # an attempt's: when its lease runs out on this process's clock, as last decided

    def ready() -> None:
        if lease_ends and time.monotonic() >= lease_ends[-1]:
            raise outbound.Refused("lease_lost")

    @contextmanager
    def deciding(end: float) -> Iterator[dict[str, str]]:
        with ExitStack() as held:
            try:
                conn = held.enter_context(engine.begin())  # a pooled connection not given in time is a refusal
                conn.execute(text(READ_COMMITTED))
                set_context(conn, workspace_id=call.workspace_id, user_id=call.user_id)
                settings = allow_remote = None  # a row not locked counts as off
                if generation:
                    _bound(conn, end)
                    settings = conn.execute(text(SETTINGS_FOR_SHARE), params).one_or_none()
                if probe is None:
                    runs = None
                    if call.lease is not None:  # its job's row, then the lease, as a probe's attempt (T053 R1-04)
                        _bound(conn, end)
                        conn.execute(text(PROBE_JOB_FOR_SHARE), {"ws": call.workspace_id, "job": call.lease.job_id})
                        _lease_held(conn, call, call.lease, end)
                    _bound(conn, end)
                    entry = conn.execute(text(ENTRY_FOR_SHARE), params).one_or_none()
                else:
                    runs, entry = _probe_checks(conn, call, probe, end)
                if generation and (remote or call.resource_ids):  # a routed call's slot depends on it too
                    _bound(conn, end)
                    allow_remote = conn.execute(text(INSTANCE_FOR_SHARE)).scalar_one_or_none()
                ids = {"ws": call.workspace_id, "ids": list(set(call.resource_ids))}
                if generation:
                    _bound(conn, end)
                    conn.execute(text(WORKSPACE_FOR_SHARE), params)
                    _bound(conn, end)
                    conn.execute(text(RESOURCES_FOR_SHARE), ids)
                _bound(conn, end)
                resources = conn.execute(text(policy.READ_CALLABLE), ids).all()
                day = None
                if remote:  # under the settings row, so no reservation or settlement comes in between
                    _bound(conn, end)
                    if settings is not None and settings.daily_budget is not None:
                        today = {"ws": call.workspace_id, "run": run.run_id, "most": MOST_BUDGET + 1}
                        day = conn.execute(text(TODAY), today).one()
                    else:
                        day = conn.execute(text(RUN_TODAY), {"ws": call.workspace_id, "run": run.run_id}).one()
                lease_end = None  # an attempt's: when its lease runs out, on this process's clock
                attempt = probe if probe is not None else call.lease
                if attempt is not None:  # and once more after every wait above: time went on meanwhile (R1-01)
                    lease_end = _lease_held(conn, call, attempt, end)
            except (_OutOfTime, PoolTimeout):
                raise outbound.Refused("timed_out") from None
            except DBAPIError as exc:
                if not _timed_out(exc):
                    raise
                raise outbound.Refused("timed_out") from None
            if entry is None:
                reason: str | None = "entry_not_found"
            elif call.role is not None and entry.role != call.role:  # before the rest of the entry (T053 R2-01)
                reason = "role_changed"
            elif _target(entry) != target:
                reason = "entry_changed"
            else:
                enabled, policy_name = (
                    (settings.enabled, settings.remote_content_policy) if settings else (False, "disabled")
                )
                rows = [(r.id, r.type, r.ai_policy, r.preferences, r.settling) for r in resources]
                reason = _verdict(call, entry, enabled, policy_name, allow_remote, rows, settings)
                if reason is None and remote and probe is not None and runs is not None:
                    with localcontext(adapter.EXACT):
                        reason = "max_cost_exhausted" if runs.spent > probe.max_cost else None
                if reason is None and remote:
                    reason = _still_affordable(run, entry, settings, day)
            try:
                if reason is not None:
                    raise outbound.Refused(reason)
                headers = _credentials(master, call, entry)
            except outbound.Refused:
                # a lease run out by the time a refusal is had comes first: the attempt was no longer the job's, so
                # its refusal (a key that cannot be opened, say) says nothing of the entry (R5-02)
                if lease_end is not None and time.monotonic() >= lease_end:
                    raise outbound.Refused("lease_lost") from None
                raise
            if lease_end is not None:
                lease_ends.append(lease_end)
            # The job's row, held until the request is written, keeps any other worker from the job and its lease from
            # being renewed. The lease is looked at here, before the writer's own checks (its deadline, which may have
            # passed too: the lease comes first, C-01), and again by the writer right before it writes (ready()).
            ready()
            yield headers  # the request is written here, under the locks

    return deciding, ready


@dataclass(frozen=True)
class _Settlement:
    cost: Decimal | None  # actual_cost: None when not known
    used: adapter.Usage  # the token counts recorded on the run and counted


def _settlement(run: _Prepared, used: adapter.Usage) -> _Settlement:
    """What a run whose reply was read is settled at (ADR-036 point 4): 0 when its entry is not remote; else the cost
    its reply reports, else its tokens at the prices recorded with the run, else not known."""
    if run.target.location != "remote":
        return _Settlement(Decimal(0), used)
    return _Settlement(used.cost if used.cost is not None else adapter.priced(run.prices, used), used)


def _unread(run: _Prepared, *, written: bool) -> _Settlement:
    """What a run with no usable reply is settled at: 0 when nothing was written or its entry is not remote, else not
    known (ADR-036 point 4)."""
    return _Settlement(None if written and run.target.location == "remote" else Decimal(0), adapter.NOTHING)


def _finish(
    engine: Engine, call: Call, run: _Prepared, state: str, result: Mapping[str, Any], settled: _Settlement,
    unreadable: _KeyUnreadable | None = None,
) -> str | None:  # fmt: skip
    """Records how the run ended and what it is settled at, and counts its tokens; marks the entry whose key could
    not be had (`unreadable`), in the same transaction, after the settings row as every writer of the entry. Returns
    the run's `probe_outcome` when the call is a probe's attempt."""
    remote = run.target.location == "remote"
    used = settled.used
    tokens = (used.input_tokens or 0) + (used.output_tokens or 0)
    if call.probe is not None:
        result = {**result, "probe_outcome": probe_outcome(state, result)}
    with engine.begin() as conn:
        set_context(conn, workspace_id=call.workspace_id, user_id=call.user_id)
        if remote:
            # Every remote settlement, one that wrote nothing too, is ordered with the budget's checks by the settings
            # row (ADR-036 point 5). It waits for it with no time limit: writing the result back is not part of the
            # call's deadline (ADR-031 point 3), so a call refused at its deadline because the row was held ends once
            # the row is let go.
            conn.execute(text(SETTINGS_FOR_SPENDING), {"ws": call.workspace_id})
        # then the job's row, a probe's or a job's attempt's (ADR-036 points 5 and 6; T053 R3-02), as the last hop of
        # another attempt holds it
        job = call.probe.job_id if call.probe is not None else call.lease.job_id if call.lease is not None else None
        if job is not None:
            conn.execute(text(PROBE_JOB_FOR_SETTLING), {"ws": call.workspace_id, "job": job})
        conn.execute(
            text(SETTLE),
            {
                "state": state, "result": json.dumps(result), "cost": settled.cost, "inputs": used.input_tokens,
                "outputs": used.output_tokens, "id": run.run_id, "ws": call.workspace_id,
                "checked": result.get("probe_outcome") in ("ok", "failed"),
            },
        )  # fmt: skip
        if tokens:
            metric = "ai_remote_tokens" if remote else "ai_local_tokens"
            conn.execute(
                text(COUNT_TOKENS), {"ws": call.workspace_id, "id": run.run_id, "metric": metric, "tokens": tokens}
            )
        if unreadable is not None:
            _mark_unreadable(conn, call, unreadable.seen)
    return result.get("probe_outcome")


def _by_deadline(work: Callable[[], Any], end: float, *, written: bool) -> Any:
    """What `work` gives, done in a thread of its own and waited for until the call's deadline and no longer, as
    outbound's timer ends a request being written or a reply being read: work still going on then is left to finish
    on its own, and the call ends `timed_out`, the request `written` or not. So does a result that comes as the
    deadline passes, as outbound takes nothing read after it; a reply's status is kept, as outbound keeps it."""
    done: queue.Queue[tuple[bool, Any]] = queue.Queue(maxsize=1)

    def doing() -> None:
        try:
            done.put((True, work()))
        except BaseException as exc:  # handed to the caller below, which raises it
            done.put((False, exc))

    if time.monotonic() >= end:
        raise outbound.Unavailable("timed_out", sent=written)
    threading.Thread(target=doing, name="fake", daemon=True).start()
    try:
        # what is left from now: starting the thread took time too
        finished, got = done.get(timeout=max(0.0, end - time.monotonic()))
    except queue.Empty:
        raise outbound.Unavailable("timed_out", sent=written) from None
    if time.monotonic() >= end:
        status = got.status if finished and isinstance(got, outbound.Reply) else None
        raise outbound.Unavailable("timed_out", sent=written, status=status)
    if not finished:
        raise got
    return got


def _fake_hop(
    config: AppConfig, fake: Fake | None, call: Call, run: _Prepared, end: float,
    sending: Callable[[float], AbstractContextManager[dict[str, str]]], ready: Callable[[], None],
) -> outbound.Reply:  # fmt: skip
    """The last hop to a fake entry: where it may go and the last decision as for any entry, then the fake answers in
    place of the network (ADR-036 point 10)."""
    target = run.target
    if fake is None:
        raise outbound.Refused("fake_unavailable")
    if target.location == "host":
        if not outbound.host_listed(config, target):
            raise outbound.Refused("host_model_not_configured")
    elif target.location != "remote":
        raise outbound.Refused("not_a_direct_target")
    elif not address_taken(target.location, target.provider_type, target.base_url):
        raise outbound.Refused("bad_url")  # a remote fake's only address is none, as the settings take it (4c-3b)
    with sending(end):  # what a key would be sent with is not given to the fake
        if time.monotonic() >= end:  # checked right before anything is written
            raise outbound.Unavailable("timed_out", sent=False)

        # Where a request is written: under the last decision's locks. The fake's receiving it is waited for until
        # the deadline only, so a fake still at it then does not keep the locks; the request is taken here, before
        # they go, once it was received in time, so a request is taken under them or not at all, and one not taken
        # was not written.
        def receiving() -> FakeRequest:
            ready()  # in the thread that has the fake receive it, right before it does (C-02)
            return fake.receive(
                call.provider_config_id, call.purpose, target.role, target.model_name, run.body, run.prices
            )

        received: FakeRequest = _by_deadline(receiving, end, written=False)
        taken = fake.take(received, end)
    reply: outbound.Reply = _by_deadline(lambda: fake.answer(taken), end, written=True)  # the locks let go
    # the reply is taken as one from the network would be (outbound.post_json): not after the deadline (_by_deadline),
    # nor larger than the last hop takes
    if len(reply.body) > outbound.MAX_REPLY:
        raise outbound.Unavailable("reply_too_large", sent=True, status=reply.status)
    return reply


def _record_refused(engine: Engine, call: Call, run: _Prepared, refusal: outbound.Refused) -> str | None:
    """Records a run its last hop refused, nothing written: failed, settled at 0."""
    unreadable = refusal if isinstance(refusal, _KeyUnreadable) else None
    return _finish(engine, call, run, "failed", {"error": refusal.reason}, _unread(run, written=False), unreadable)


def _refused(engine: Engine, call: Call, run: _Prepared, refusal: outbound.Refused) -> NoReturn:
    """Records a run its last hop refused, nothing written, and ends the call: Blocked, or ProbeSettled when the
    refusal is that a run of the probe's job has a definite result."""
    ended = _record_refused(engine, call, run, refusal)
    if isinstance(refusal, _ProbeDecided):
        raise refusal.settled from None
    raise Blocked(refusal.reason, ended) from None


# Seconds a probe's own checks may take when made for an attempt that ended before its last decision.
CHECKED_AFTER_ALL = 5.0


def _checked_after_all(engine: Engine, call: Call, probe: Probe) -> outbound.Refused | None:
    """A probe's attempt that ended before its last decision, refused or not connected with nothing written (an
    address not allowed, say): the probe's own checks (_probe_checks, in a transaction of their own, within
    CHECKED_AFTER_ALL seconds), made now, come first in how its run is recorded, as they would have had it got that far
    (ADR-036 point 6: another version than the one confirmed is `provider_changed` whichever step saw it; 4c-1 R1-02).
    Only those: the key is not read (ADR-036 point 1 has it opened right before writing, R2-01), nor the address or
    the policy, whose refusal is the attempt's own. None when they pass, or cannot be made in time, what they found
    included once the time is past (the last of them is worked out after its statement, R3-02): the refusal stands.
    Any other error of theirs is raised."""
    end = time.monotonic() + CHECKED_AFTER_ALL
    found = None
    try:
        with engine.begin() as conn:
            conn.execute(text(READ_COMMITTED))
            set_context(conn, workspace_id=call.workspace_id, user_id=call.user_id)
            try:
                _probe_checks(conn, call, probe, end)
            except outbound.Refused as refused:  # in time or not as it is found, not once the connection is let go
                found = refused if time.monotonic() < end else None  # (R4-02)
    except (_OutOfTime, PoolTimeout):
        return None
    except DBAPIError as exc:
        if not _timed_out(exc):
            raise
        return None
    return found


def send(
    engine: Engine, config: AppConfig, call: Call, *, timeout: float = 60.0, fake: Fake | None = None,
    trust: Path | None = None,
) -> outbound.Reply:  # fmt: skip
    """Checks, records and sends one model call; returns a 2xx reply that carries what its role must give back, with
    the id of the call's run (`Reply.run`). Raises Blocked otherwise. `fake`: the fake model a test registered, if any
    (ADR-036 point 10). `trust`: a PEM file of the certificates a test trusts; otherwise the system's."""
    end = time.monotonic() + timeout  # one deadline for every wait of the call
    # One copy of the body and of its resources is checked, hashed and sent. The caller must not change what it hands
    # over until this returns (ADR-031 point 4, with the body and its resource_ids coming from one source, T053). The
    # resources are taken before and after the body is copied as a further check, which finds a change still in place
    # at the second look, not one already undone; a body that cannot be sent as UTF-8 JSON is refused before deciding.
    if call.probe is not None and call.probe.timeout != timeout:
        raise ValueError("a probe's attempt runs within its probe's time limit")  # the grace a later attempt allows
    resource_ids = tuple(call.resource_ids)
    try:
        payload = json.loads(json.dumps(call.payload, allow_nan=False))
        json.dumps(payload, ensure_ascii=False).encode("utf-8")
    except (TypeError, ValueError):  # not JSON, NaN or infinity, a lone surrogate (UnicodeEncodeError)
        raise Blocked("bad_payload") from None
    if tuple(call.resource_ids) != resource_ids:
        raise Blocked("call_changed")
    if resource_ids and call.role is None:
        raise ValueError("a call carrying content names the role it was routed for")
    if call.probe is not None and call.lease is not None:
        raise ValueError("a probe's attempt names its job in probe")
    call = replace(call, resource_ids=resource_ids, payload=payload)
    run = _prepare(engine, call, end, fake)
    target = run.target
    deciding, ready = _decided_again(engine, call, run, config.master_key)
    decided: list[bool] = []  # whether the last decision was entered

    def sending(until: float) -> AbstractContextManager[dict[str, str]]:
        decided.append(True)
        return deciding(until)

    def after_all(ended: Callable[[], object]) -> outbound.Refused | None:
        """For a probe's attempt that ended before its last decision, nothing written: what its own checks find
        (_checked_after_all). Should they raise, the attempt is first recorded as it ended (`ended`): its run is not
        left reserved (R2-02). Not when they found the database role unsafe: nothing more is written with it, and
        that error goes on as it is, for the worker to stop (R3-01); the run is left to the job's lease."""
        if decided or call.probe is None:
            return None
        try:
            return _checked_after_all(engine, call, call.probe)
        except RuntimeRoleError:
            raise
        except BaseException:
            ended()
            raise

    try:
        if target.provider_type == FAKE:
            reply = _fake_hop(config, fake, call, run, end, sending, ready)
        else:
            path = adapter.PATHS[target.role]
            reply = outbound.post_json(
                config, target, path, run.body, end=end, sending=sending, ready=ready, trust=trust
            )
    except outbound.Refused as exc:  # the last hop refused: nothing was written
        refused = exc
        _refused(engine, call, run, after_all(lambda: _record_refused(engine, call, run, refused)) or exc)
    except outbound.Unavailable as exc:
        unread = _unread(run, written=exc.sent)  # no usable reply
        answered = exc.status is not None and not 200 <= exc.status < 300  # the model answered no; a redirect too
        why: dict[str, Any] = {"error": "http_status", "status": exc.status} if answered else {"error": exc.reason}
        how = "unknown" if exc.sent and not answered else "failed"
        if not exc.sent:  # not connected: nothing was written
            found = after_all(lambda: _finish(engine, call, run, how, why, unread))
            if found is not None:
                _refused(engine, call, run, found)
        ended = _finish(engine, call, run, how, why, unread)
        raise Blocked(str(why["error"]), ended) from None
    except RuntimeRoleError:
        # A connection of the last decision found the database role unsafe, before anything was written: nothing more
        # is written with that role, and the error goes on as it is, for the worker to stop on it, not one that
        # recording the run would raise in its place. The run is left as reserved, as a worker gone leaves it (to the
        # job's lease, a probe's).
        raise
    except BaseException:
        _finish(engine, call, run, "unknown", {"error": "interrupted"}, _unread(run, written=True))
        raise
    try:  # everything read from the reply, its settlement included, before anything is written back
        parsed = adapter.parse(reply.body)
        if not 200 <= reply.status < 300:  # a redirect included: it is never followed
            state, result = "failed", {"error": "http_status", "status": reply.status}
        elif not adapter.conforms(target.role, parsed, run.body):  # what its role must give back is missing or wrong
            state, result = "failed", {"error": "bad_reply", "status": reply.status}
        else:
            state, result = "succeeded", {"status": reply.status}
        settled = _settlement(run, adapter.usage(target.role, parsed))
    except BaseException:  # the reply could not be read: no usable reply, so the model may have run
        _finish(engine, call, run, "unknown", {"error": "interrupted"}, _unread(run, written=True))
        raise
    ended = _finish(engine, call, run, state, result, settled)
    if state != "succeeded":
        raise Blocked(str(result["error"]), ended)
    return replace(reply, run=run.run_id)  # its run, where the caller records what it made of the reply
