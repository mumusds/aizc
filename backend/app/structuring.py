"""The structure stage (T007 slice 9, ADR-062; docs/09 section 1, docs/10 section 4, docs/12 section 6): a model's
structure operations on the version an extraction made, kept as a new version when they leave the body whole.

The extract job queues one structure job (queue) in the write-back that makes a page's version current (ADR-058), a
job of the save that read the page (jobs.ingestion_id): a cancel of that save (ADR-040) cancels it with the save's
other jobs and clears its lease, so the egress sends nothing more for it and its write-back is refused; one that had
failed for good, which a cancel leaves as it was, does nothing once retried (point 1), and none is queued for a
cancelled save (an extraction an administrator retried). A version whose job another save queued keeps that job,
neither locked nor waited for (jobs.enqueue_unless_taken, its key read first with no lock: the extraction holds the
resource, which that save's cancel takes after it set its jobs cancelled). An attempt:

1. reads, before each call, what the job's runs say and its version, and decides in this order (_decided; the reaper
   ends a job whose last lease ran out in the same order): a result not faithful (point 4) fails the job
   (CONTENT_REVIEW_REQUIRED); a version no longer its resource's current one (a newer one was made current), or gone,
   or the job's save cancelled, leaves nothing to do; when the result's key (point 5) already has a version, the model
   is not asked: a validated one is made current (point 5), one that is not (candidate, rejected) fails the job
   (NOT_VALIDATED), the version as it was (as an extraction's, ADR-058 point 3); replies not taken as often as it may
   ask fail it (invalid_output, point 3); else it asks;
2. asks the model (generate.step, purpose `structure`, its content routed as any generation's: no model, generation
   off, or content no model may take, and nothing is asked) with prompts/structure.md and the contract's schema, then
   the version's blocks (`shown`): at most MAX_BLOCKS, in document order, each with its id, type, parent, whether it
   is protected (frozen or holding a frozen block), a heading's level, whether cleaning folded it, and its text up to
   CLIP characters. The body is made of the content generate.step read; when that is not this version any more (its
   hash another), nothing of the reply is applied, whatever it is (whether it passed is recorded), and nothing more
   is asked;
3. takes the reply only when it is the contract's, about this version (structure.parsed); else asks once more, then
   fails the job (invalid_output) with a warning that holds no content, the version as it was;
4. applies its operations (structure.applied), only on blocks it was shown: each refused on its own where the document
   does not allow it. None applied, or none that changed the body: nothing is written. A result not faithful to the
   version fails the job (CONTENT_REVIEW_REQUIRED) and the version made by rules stays current: back to it, the model
   not asked again (its output still marked as passing: the reply was the contract's; and its result as not
   faithful, ai_runs.result.faithful, committed before the failure: whoever ends the job after, the lease lost in
   between, ends it so too, point 1; and written again with the failure, which carries it: worker.Fail.write);
5. ends, under the locks of the job's save (FOR SHARE), of the job's row, of the call's run and of the resource,
   taken in that order (every transition that ends the job takes its save's row first, whatever ends it, with a
   write-back or none, the worker or the reaper: _save_first, jobs.JobType.first; every write-back then the job's row
   and the run's: _noted): a cancel takes its save's row,
   its jobs' and the resources it made, an egress the job's row and the resources it asks about, an intent job's
   write-back its save's row, then its run's and its resources' (a cancel that came first is waited for, and the
   write-back then refused; the next attempt's egress, the lease taken over, is waited for holding nothing of the
   resource; a transaction that holds the save's row is waited for holding nothing of the run's, which removing a
   model entry updates), while the version is still current: the
   result written as a new version (validated, by the parser, of the same original, its source hash the version's
   content hash, its pipeline the version's and this prompt's: the result's key; the version's cleaning report with
   what was applied and refused) and made current, the resource's revision one more, its time the write-back's after
   the lock; the call's run marked as passing
   (ai_runs.result.output_valid) in that transaction. A version the key has by then is read under its row's lock and
   made current only when validated; else the write-back raises (its lease runs out) and the next attempt, or the
   reaper, fails the job (point 1).

A model that gives no reply to read is tried again later, as the job's attempts allow; any other refusal fails it; a
connector's entry has the job wait (T052). A reply not taken is one dropped, or read and never checked (its attempt's
lease lost before it marked it); a call with no reply read, in flight or ended without one, is not counted (TALLY).
A reply is marked only while its attempt holds the job's lease (_mark: checked under the job's row lock after the
mark's own writes, before its commit): an attempt that lost it writes nothing more. Nor does one whose lease the
worker's heartbeat has given up (`lost`; the database may still hold it, ADR-050 point 2): looked at before the mark
begins and under the job's row lock before its commit, and before the model is asked (after the version is read; given
up after that, the egress fences the request by the database's lease alone, as for a probe: landing review R1 F01).
A result not faithful whose mark the database refused twice still fails the job (REVIEW), its failure written back
under the lease with the mark.
A structure job ended for good, succeeded or failed, queues the resource's images job in that transaction, a job of its
save (app.imaging, ADR-070): the save's row is taken before the job's (_save_first), as a cancel takes them, so the
images job's reference to the save never waits for a cancel that waits for the job's row (the T006 slice 9 port's
review round 2, F03). An images job waits for a structure job of its resource under way, so the two never race for
the current version.
"""

import functools
import json
import logging
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, Connection, Engine, Row, bindparam, text
from sqlalchemy.exc import InterfaceError, OperationalError

from app import imaging, jobs, pipeline, worker
from app.ai import adapter, egress, generate, suggest
from app.ai.fake import Fake
from app.config import AppConfig
from app.content import canonical, structure
from app.content.canonical import Invalid
from app.db import set_context

log = logging.getLogger(__name__)

STRUCTURE = PURPOSE = "structure"
PROMPT_FILE = Path(__file__).parent / "prompts" / "structure.md"  # a link to prompts/structure.md in the source tree
SCHEMA_FILE = Path(__file__).parent / "contracts" / "structure_ops.schema.json"  # a link to contracts/ in the tree
PROMPT = PROMPT_FILE.read_text(encoding="utf-8").rstrip("\n") + "\n\n" + SCHEMA_FILE.read_text(encoding="utf-8")
PROMPT_VERSION = "structure-v2"  # prompts/structure.md's own heading
TRIES = 2  # once more when a reply does not conform (docs/12 section 6)
INVALID_OUTPUT = pipeline.INVALID_OUTPUT
MAX_BLOCKS = 200  # the blocks the model is shown, in document order (docs/10 section 4: a bounded summary)
CLIP = 200  # the characters of each block's text it is shown
OUTPUT_ROOM = 8192  # tokens it may write: up to 100 operations with their reasons
NOT_VALIDATED = "version_not_validated"  # the result's key held by a version not validated (as extracting's)
NOTHING_TO_DO, REUSE = "nothing_to_do", "reuse"  # _decided's answers that are not a failure's code
LEASE_LOST = "lease_lost"

# Whether the version is its resource's current one, the job's save not cancelled (R5-F01: a cancel leaves a job that
# failed for good as it was, and an administrator's retry after it has nothing to do), and the status of the version
# the result's key already has (the same resource, input, parser, and pipeline with this prompt: module docstring,
# point 5), if any.
VERSION = """r.current_version_id = v.id AND NOT EXISTS (
           SELECT 1 FROM jobs j JOIN ingestions g ON g.workspace_id = j.workspace_id AND g.id = j.ingestion_id
           WHERE j.workspace_id = :ws AND j.id = :job AND g.state = 'cancelled') AS current, s.status AS same
       FROM content_versions v JOIN resources r ON r.workspace_id = v.workspace_id AND r.id = v.resource_id
       LEFT JOIN content_versions s ON s.workspace_id = v.workspace_id AND s.resource_id = v.resource_id
            AND s.source_hash = v.content_hash AND s.parser_version = v.parser_version
            AND s.pipeline_version = v.pipeline_version || ' ' || :prompt
       WHERE v.workspace_id = :ws AND v.id = :version AND v.resource_id = :resource"""
READ_VERSION = text(
    """SELECT v.canonical_ast, v.content_hash, v.raw_artifact_id, v.parser_version, v.pipeline_version,
              v.cleaning_report, """
    + VERSION
)
VERSION_STATE = text("SELECT " + VERSION)  # as the reaper reads it: no body
# The job's save, its row locked before the job's and the resource's (R4-F02): a cancel takes its save's row, then its
# jobs' and the resources it made, so the write-back waits for a cancel that came first (then refused: the job's lease
# cleared) and never holds the resource while a cancel holds the job. The job's row before the resource's (R5-F03), as
# an egress takes them: an egress's last check holds the job's row while it locks the resources it asks about. Both
# before the call's run (R6-F02), as an intent job's write-back takes its save's row before its run's: _noted. Taken
# first by every transition that ends the job (_save_first), with a write-back or none: its end queues the images job,
# whose reference to the save waits for a cancel holding the save's row (the slice 9 port's review round 2, F03).
LOCK_SAVE = text(
    """SELECT g.id FROM ingestions g JOIN jobs j ON j.workspace_id = g.workspace_id AND j.ingestion_id = g.id
       WHERE j.workspace_id = :ws AND j.id = :job FOR SHARE OF g"""
)
LOCK_RESOURCE = text("SELECT current_version_id FROM resources WHERE workspace_id = :ws AND id = :id FOR UPDATE")
ADD_VERSION = text(
    """INSERT INTO content_versions(workspace_id, resource_id, raw_artifact_id, canonical_ast, content_hash,
                                   source_hash, parser_version, pipeline_version, cleaning_report, status, author_kind)
       VALUES (:ws, :resource, :artifact, CAST(:ast AS jsonb), :hash, :source, :parser, :pipeline,
               CAST(:report AS jsonb), 'validated', 'parser')
       ON CONFLICT (workspace_id, resource_id, source_hash, parser_version, pipeline_version) DO NOTHING
       RETURNING id"""
)
# The version the result's key has, under its row's lock, held to the commit: its status is what the write-back makes
# current (as extracting's LOCK_SAME_VERSION).
LOCK_SAME_VERSION = text(
    """SELECT id, status FROM content_versions
       WHERE workspace_id = :ws AND resource_id = :resource AND source_hash = :source
         AND parser_version = :parser AND pipeline_version = :pipeline FOR SHARE"""
)
ADD_SOURCE = text(
    """INSERT INTO version_artifacts(workspace_id, version_id, artifact_id, role)
       VALUES (:ws, :version, :artifact, 'source') ON CONFLICT DO NOTHING"""
)
MAKE_CURRENT = text(
    """UPDATE resources SET current_version_id = :version, revision = revision + 1, updated_at = statement_timestamp()
       WHERE workspace_id = :ws AND id = :id"""
)  # its time after the lock: never before what another holder of the row wrote (R1-F05)
# A reply that was the contract's whose result was not faithful: its output passed, its result was not taken.
UNFAITHFUL = text(
    """UPDATE ai_runs SET result = COALESCE(result, '{}'::jsonb) || jsonb_build_object('output_valid', :valid,
                                                                                    'faithful', false)
       WHERE workspace_id = :ws AND id = :run"""
).bindparams(bindparam("valid", type_=Boolean))
# What the job's runs say, before each call and as the job ends: `dropped`, its replies read and not taken: marked off
# the contract, or never checked (its attempt's lease lost before it marked them); a call with no reply read, in flight
# or ended without one, is not counted (R2-F01: a lease lost may add one call); `unfaithful`, a reply whose result was
# not faithful (UNFAITHFUL).
TALLY = text(
    """SELECT count(*) FILTER (WHERE (result->>'output_valid') = 'false'
                                 OR (state = 'succeeded' AND (result->>'output_valid') IS NULL)) AS dropped,
              count(*) FILTER (WHERE (result->>'faithful') = 'false') AS unfaithful
       FROM ai_runs WHERE workspace_id = :ws AND job_id = :job AND purpose = :purpose"""
)


def _decided(tally: Row[Any], current: bool, same: str | None) -> str | None:
    """What the job's runs and its version say before a call, in this order, the worker's and the reaper's alike
    (module docstring, point 1): a result not faithful (REVIEW); the version no longer current, or gone
    (NOTHING_TO_DO); the result's key held by a version, validated (REUSE) or not (NOT_VALIDATED); replies not taken as
    often as it may ask (INVALID_OUTPUT). None: ask."""
    if tally.unfaithful:
        return structure.REVIEW
    if not current:
        return NOTHING_TO_DO
    if same is not None:
        return REUSE if same == "validated" else NOT_VALIDATED
    if tally.dropped >= TRIES:
        return INVALID_OUTPUT
    return None


def _ends(w: jobs.Writes, ws: UUID, job: UUID, payload: Mapping[str, Any]) -> jobs.Verdict | None:
    """A structure job whose last lease ran out, or whose attempt failed, ends as its next attempt would decide
    (_decided): failed with the code decided; succeeded with nothing to do; else as it was to end (the next attempt
    makes a validated version of the key current, or asks: none left, its lease ran out)."""
    tally = w.execute(TALLY, {"ws": ws, "job": job, "purpose": PURPOSE}).one()
    params = {"ws": ws, "version": UUID(str(payload["version_id"])), "resource": UUID(str(payload["resource_id"])),
              "prompt": PROMPT_VERSION, "job": job}  # fmt: skip
    state = w.execute(VERSION_STATE, params).one_or_none()
    decided = _decided(tally, state is not None and state.current is True, None if state is None else state.same)
    if decided == NOTHING_TO_DO:
        return jobs.Verdict("succeeded")
    return None if decided in (None, REUSE) else jobs.Verdict("failed", decided)


def _save_first(w: jobs.Writes, ws: UUID, job: UUID) -> None:
    """The job's save's row, locked first by every transition that ends the job (jobs.JobType.first, LOCK_SAVE)."""
    w.execute(LOCK_SAVE, {"ws": ws, "job": job})


def _ended(w: jobs.Writes, ws: UUID, job: UUID, payload: Mapping[str, Any], end: str) -> jobs.AfterCommit | None:
    """A structure job ended for good queues the resource's images job, a job of its own save (ADR-070 point 1); one
    failed for good with invalid_output says so in a warning with its id alone, once committed."""
    row = w.execute(text("SELECT error_code, ingestion_id FROM jobs WHERE workspace_id = :ws AND id = :job"),
                    {"ws": ws, "job": job}).one()  # fmt: skip
    imaging.queue(w, ws, UUID(str(payload["resource_id"])), UUID(str(payload["version_id"])), row.ingestion_id)
    if end != "failed" or row.error_code != INVALID_OUTPUT:
        return None
    return lambda: log.warning("structure reply discarded: not the contract's twice (job %s)", job)


jobs.register(
    jobs.JobType(
        STRUCTURE, {"resource_id": "uuid", "version_id": "uuid", "requested_by": "uuid"},
        frozenset({"resource_id", "version_id", "requested_by"}), ends=_ends, ended=_ended, first=_save_first,
    )
)  # fmt: skip


def queue(w: jobs.Writes, ws: UUID, resource: UUID, version: UUID, requested_by: UUID, ingestion: UUID) -> None:
    """The structure job of a version an extraction made current, in that write-back (docs/16 section 3), a job of the
    save that read the page (cancelled with it, ADR-040); its dedupe key the stage, the version (its input) and the
    prompt's version (docs/09 section 3). A version whose job another save queued (or one for another user) keeps it:
    one job, one call, for one input."""
    payload = {"resource_id": str(resource), "version_id": str(version), "requested_by": str(requested_by)}
    # The key's job another save's: it stays, unread and unlocked (R6-F03), and the extraction goes on.
    jobs.enqueue_unless_taken(w, ws, STRUCTURE, payload, dedupe_key=f"{STRUCTURE}:{version}:{PROMPT_VERSION}",
                              ingestion_id=ingestion)  # fmt: skip


def shown(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The blocks the model is shown (module docstring, point 2)."""
    blocks: list[dict[str, Any]] = []
    stack: list[tuple[str | None, Mapping[str, Any]]] = [(None, block) for block in reversed(document["blocks"])]
    while stack and len(blocks) < MAX_BLOCKS:
        parent, block = stack.pop()
        one = {"id": block["id"], "type": block["type"], "parent": parent,
               "protected": structure.holds_frozen(block), "text": block["text"][:CLIP]}  # fmt: skip
        if block["type"] == "heading":
            one["level"] = block["attrs"]["level"]
        if block["attrs"].get("folded"):
            one["folded"] = True
        blocks.append(one)
        stack.extend((block["id"], child) for child in reversed(block["children"]))
    return blocks


def body(version: UUID, blocks: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The request: the prompt with the schema, then the version's id and the blocks shown, as JSON."""
    given = json.dumps({"source_version_id": str(version), "blocks": list(blocks)}, ensure_ascii=False)
    return {
        "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": given}],
        "max_tokens": OUTPUT_ROOM,
        "response_format": {"type": "json_object"},
    }


def taken(reply: bytes, version: UUID) -> structure.Reply | None:
    """The reply's operations when it is the contract's, about `version` (structure.parsed); None for any other. Read
    as the egress reads a reply (adapter.parse)."""
    try:
        answer = adapter.parse(reply)["choices"][0]["message"]["content"]
        if not isinstance(answer, str):
            return None
        return structure.parsed(adapter.parse(answer.encode("utf-8")), str(version))
    except (KeyError, IndexError, TypeError, ValueError):  # Invalid is a ValueError; UnicodeEncodeError too
        return None


@dataclass(frozen=True)
class Version:
    """The version a job is for, as it read it."""

    resource: UUID
    id: UUID
    document: dict[str, Any]
    content_hash: str
    artifact: UUID | None
    parser: str
    pipeline: str
    report: dict[str, Any]
    same: str | None  # the status of the version the result's key already has; None: it has none


@dataclass(frozen=True)
class Shown:
    """What one body was made of: the ids of the blocks shown, and whether the content read was this version."""

    ids: frozenset[str]
    same: bool


@dataclass(frozen=True)
class Answer:
    run: UUID | None
    reply: structure.Reply | None  # None for a reply that is not the contract's
    shown: Shown


def _ask(
    engine: Engine, config: AppConfig, job: jobs.Claimed, version: Version, fake: Fake | None
) -> worker.Outcome | Answer:
    """One generation: what to end the job with when it gives no reply to read, else what the reply is."""
    ws, user = job.workspace_id, UUID(str(job.payload["requested_by"]))
    made: list[Shown] = []

    def prompts() -> Callable[[Sequence[generate.Content]], Mapping[str, Any]]:
        def prompt(contents: Sequence[generate.Content]) -> Mapping[str, Any]:
            read = contents[0].body
            same = read is not None and canonical.document_hash(read) == version.content_hash
            blocks = shown(read) if read is not None else []
            made.append(Shown(frozenset(block["id"] for block in blocks), same))
            return body(version.id, blocks)

        return prompt

    request = generate.Request(PURPOSE, PROMPT_VERSION, [version.resource], prompts)
    try:
        got = generate.step(engine, config, ws, user, request, lease=egress.Lease(job.id, job.lease_token), fake=fake)
    except egress.Blocked as refused:
        if refused.reason == "lease_lost":
            return worker.Drop(refused.reason)
        return worker.Retry(refused.reason) if refused.reason in suggest.UNANSWERED else worker.Fail(refused.reason)
    if isinstance(got, generate.Waiting):
        return worker.Block(generate.WAITING_CONNECTOR)
    if isinstance(got, generate.Skipped):
        return worker.Done()
    return Answer(got.run, taken(got.body, version.id), made[-1])


def _checked(w: jobs.Writes | Connection, ws: UUID, run: UUID | None, valid: bool, faithful: bool = True) -> None:
    """Whether the call's output passed (docs/12 section 7), in its run's result: `output_valid`; and, `faithful`
    False, that its result was not faithful (UNFAITHFUL)."""
    if run is not None:
        w.execute(suggest.CHECKED if faithful else UNFAITHFUL, {"ws": ws, "run": run, "valid": valid})


def _noted(w: jobs.Writes, ws: UUID, job: UUID, run: UUID | None, valid: bool, faithful: bool = True) -> None:
    """The call's run marked (_checked) in a write-back of the job, its save's row (taken before the write-back:
    _save_first) and then its job's locked first (module docstring, point 5), held to the commit: the job's end takes
    the job's again at once."""
    w.execute(jobs.LOCK, {"ws": ws, "id": job})
    _checked(w, ws, run, valid, faithful)


def _mark(
    engine: Engine, job: jobs.Claimed, run: UUID | None, valid: bool, lost: threading.Event, *, faithful: bool = True
) -> bool:
    """Whether a reply passed (and, `faithful` False, that its result was not faithful), in its run's record, before
    the job asks again or ends, while the attempt holds its lease (R2-F03), as the database and the worker's heartbeat
    both have it (`lost`, landing review R1 F01): False, nothing written, when it is gone (the job its next holder's,
    or the reaper's). Made once more when the database refused it for a moment (as suggest._dropped); refused again,
    it raises (run: a result not faithful still fails the job)."""
    try:
        return _marked(engine, job, run, valid, faithful, lost)
    except (OperationalError, InterfaceError):
        return _marked(engine, job, run, valid, faithful, lost)


def _marked(
    engine: Engine, job: jobs.Claimed, run: UUID | None, valid: bool, faithful: bool, lost: threading.Event
) -> bool:
    """The mark, under the job's row lock (as the job's end and the reaper take it), its lease checked on the
    database's time (jobs.STILL_HELD) after its writes, which may wait for the run's row while the lease runs out
    (R3-F02), before its commit: rolled back when it is gone. A lease the heartbeat has given up (`lost`: the database
    may still hold it) writes nothing either: none begun once it has, and rolled back when it has by the commit (ADR-050
    point 2, landing review R1 F01)."""
    if lost.is_set():
        return False
    held = {"id": job.id, "ws": job.workspace_id, "token": job.lease_token}
    with engine.connect() as conn, conn.begin() as transaction:
        set_context(conn, workspace_id=job.workspace_id, user_id=UUID(str(job.payload["requested_by"])))
        conn.execute(jobs.LOCK, held)
        _checked(conn, job.workspace_id, run, valid, faithful)
        if conn.execute(jobs.STILL_HELD, held).scalar_one_or_none() is None or lost.is_set():
            transaction.rollback()
            return False
    return True


def _report(version: Version, run: UUID | None, reply: structure.Reply, made: structure.Applied) -> dict[str, Any]:
    """The new version's cleaning report: the version's, with what the model's operations came to (their reasons and
    evidence are not kept)."""
    applied = [reply.operations[n].model_dump(include={"op", "block_ids", "level", "language"}, exclude_none=True)
               for n in made.applied]  # fmt: skip
    refused = [{"at": n, "code": code} for n, code in made.refused]
    return {**version.report, "structure": {"run": None if run is None else str(run), "prompt_version": PROMPT_VERSION,
                                             "applied": applied, "refused": refused}}  # fmt: skip


def _validated(w: jobs.Writes, key: dict[str, Any]) -> UUID:
    """The validated version the result's key has, under its row's lock (held to the commit). One that is not validated
    (made so after the attempt looked) raises: the write-back is refused, and the next attempt fails the job
    (NOT_VALIDATED), as an extraction's (ADR-058 point 6), or the reaper (_ends)."""
    row = w.execute(LOCK_SAME_VERSION, key).one()
    if row.status != "validated":
        raise RuntimeError(f"the version of the result's key is {row.status}")
    return UUID(str(row.id))


def _store(
    w: jobs.Writes, ws: UUID, job: UUID, version: Version, run: UUID | None, document: dict[str, Any] | None,
    report: dict[str, Any] | None,
) -> None:  # fmt: skip
    """The result kept as a new version, or (`document` None) the version its key already has, made current while the
    version is still the resource's current one, its job's save, its job's row and its run locked first (_noted); the
    call's output marked as passing either way (module docstring, point 5)."""
    _noted(w, ws, job, run, True)
    if w.execute(LOCK_RESOURCE, {"ws": ws, "id": version.resource}).scalar_one_or_none() != version.id:
        return
    key = {"ws": ws, "resource": version.resource, "source": version.content_hash, "parser": version.parser,
           "pipeline": f"{version.pipeline} {PROMPT_VERSION}"}  # fmt: skip
    made = None
    if document is not None:
        written = {"artifact": version.artifact, "ast": json.dumps(document), "report": json.dumps(report),
                   "hash": canonical.document_hash(document)}  # fmt: skip
        made = w.execute(ADD_VERSION, key | written).scalar_one_or_none()
    current = made if made is not None else _validated(w, key)
    if version.artifact is not None:
        w.execute(ADD_SOURCE, {"ws": ws, "version": current, "artifact": version.artifact})
    w.execute(MAKE_CURRENT, {"ws": ws, "id": version.resource, "version": current})


def _read(engine: Engine, job: jobs.Claimed) -> tuple[Row[Any], Version | None]:
    """What the job's runs say (TALLY), and its version while it is its resource's current one and the job's save is
    not cancelled (None: it is not, or it is gone), in one transaction."""
    ws = job.workspace_id
    resource, version = UUID(str(job.payload["resource_id"])), UUID(str(job.payload["version_id"]))
    with engine.begin() as conn:
        set_context(conn, workspace_id=ws, user_id=UUID(str(job.payload["requested_by"])))
        tally = conn.execute(TALLY, {"ws": ws, "job": job.id, "purpose": PURPOSE}).one()
        row = conn.execute(
            READ_VERSION, {"ws": ws, "version": version, "resource": resource, "prompt": PROMPT_VERSION, "job": job.id}
        ).one_or_none()
    if row is None or not row.current:
        return tally, None
    return tally, Version(resource, version, row.canonical_ast, row.content_hash, row.raw_artifact_id,
                          row.parser_version, row.pipeline_version, row.cleaning_report, row.same)  # fmt: skip


def run(
    engine: Engine, config: AppConfig, job: jobs.Claimed, lost: threading.Event, *, fake: Fake | None = None
) -> worker.Outcome:
    ws = job.workspace_id
    for _ in range(TRIES + 1):  # each pass that does not end the job drops a reply: the last one decides
        tally, version = _read(engine, job)
        decided = _decided(tally, version is not None, None if version is None else version.same)
        if decided == REUSE and version is not None:  # nothing asked: the key's version made current
            return worker.Done(write=functools.partial(_store, ws=ws, job=job.id, version=version, run=None,
                                                       document=None, report=None))  # fmt: skip
        if decided is not None or version is None:
            return worker.Done() if decided in (None, NOTHING_TO_DO) else worker.Fail(decided)
        if lost.is_set():  # seen lost by the time the version was read: the model not asked (again), nothing written
            return worker.Drop(LEASE_LOST)
        got = _ask(engine, config, job, version, fake)
        if not isinstance(got, Answer):
            return got
        if not got.shown.same:  # the body was made of another version than this one: nothing of the reply is applied
            return worker.Done(write=functools.partial(_noted, ws=ws, job=job.id, run=got.run,
                                                       valid=got.reply is not None))  # fmt: skip
        if got.reply is None:
            if not _mark(engine, job, got.run, False, lost):
                return worker.Drop(LEASE_LOST)
            continue
        try:
            made = structure.applied(version.document, got.reply, offered=got.shown.ids)
        except Invalid:  # structure.applied raises REVIEW alone: back to the version made by rules, not asked again
            try:
                if not _mark(engine, job, got.run, True, lost, faithful=False):
                    return worker.Drop(LEASE_LOST)
            except (OperationalError, InterfaceError):  # refused twice: the result is still not faithful (R3-F03),
                pass  # and the failure, written back under the lease, carries the mark
            unfaithful = functools.partial(_noted, ws=ws, job=job.id, run=got.run, valid=True, faithful=False)
            return worker.Fail(structure.REVIEW, write=unfaithful)  # read by _ends as the failure is recorded (R5-F02)
        if canonical.document_hash(made.document) == version.content_hash:  # none applied, or none changed anything
            return worker.Done(write=functools.partial(_noted, ws=ws, job=job.id, run=got.run, valid=True))
        report = _report(version, got.run, got.reply, made)
        return worker.Done(write=functools.partial(_store, ws=ws, job=job.id, version=version, run=got.run,
                                                   document=made.document, report=report))  # fmt: skip
    return worker.Fail(INVALID_OUTPUT)  # replies dropped as often as it may ask, though their runs say otherwise


def handler(config: AppConfig, engine: Engine | None = None, *, fake: Fake | None = None) -> worker.Handler:
    """The worker's handler of structure jobs; its own engine, as the worker's, unless given. `fake`: a test's only."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    return worker.Handler(lambda job, lost: run(calls, config, job, lost, fake=fake), keeps_outcome=True)
