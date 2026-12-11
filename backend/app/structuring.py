"""The structure stage (T007 slice 9, ADR-062; docs/09 section 1, docs/10 section 4, docs/12 section 6): a model's
structure operations on the version an extraction made, kept as a new version when they leave the body whole.

The extract job queues one structure job (queue) in the write-back that makes a page's version current (ADR-058). An
attempt:

1. reads the version and whether it is still its resource's current one: when it is not (a newer one was made
   current) or the resource is gone, nothing is done; but a version made current again by the time the job ends (a
   page captured again, ADR-084 point 4) has another queued after it then, under the resource's lock (_skipped);
2. asks the model (generate.step, purpose `structure`, its content routed as any generation's: no model, generation
   off, or content no model may take, and nothing is asked) with prompts/structure.md and the contract's schema, then
   the version's blocks (`shown`): at most MAX_BLOCKS, in document order, each with its id, type, parent, whether it
   is protected (frozen or holding a frozen block), a heading's level, whether cleaning folded it, and its text up to
   CLIP characters. The body is made of the content generate.step read; one that is not this version any more (its
   hash another) is not applied;
3. takes the reply only when it is the contract's, about this version (structure.parsed); else asks once more, then
   fails the job (invalid_output) with a warning that holds no content, the version as it was;
4. applies its operations (structure.applied), only on blocks it was shown: each refused on its own where the document
   does not allow it. None applied, or none that changed the body: nothing is written. A result not faithful to the
   version fails the job (CONTENT_REVIEW_REQUIRED) and the version made by rules stays current: back to it, the model
   not asked again (its output still marked as passing: the reply was the contract's);
5. ends, under the resource's lock, while the version is still current: the result written as a new version
   (validated, by the parser, of the same original, its source hash the version's content hash, its pipeline the
   version's and this prompt's, the version's cleaning report with what was applied and refused) and made current,
   the resource's revision one more; the call's run marked as passing (ai_runs.result.output_valid) in that transaction.

A model that gives no reply to read is tried again later, as the job's attempts allow; any other refusal fails it; a
connector's entry has the job wait (T052). The calls are counted and marked as the intent job's are (app.ai.suggest).
A structure job ended for good, succeeded or failed, queues the resource's images job in that transaction (app.imaging,
ADR-070), so the two never race for the current version.
"""

import functools
import json
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import InterfaceError, OperationalError

from app import annotating, imaging, jobs, pipeline, worker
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

READ_VERSION = text(
    """SELECT v.canonical_ast, v.content_hash, v.raw_artifact_id, v.parser_version, v.pipeline_version,
              v.cleaning_report, r.current_version_id = v.id AS current
       FROM content_versions v JOIN resources r ON r.workspace_id = v.workspace_id AND r.id = v.resource_id
       WHERE v.workspace_id = :ws AND v.id = :version AND v.resource_id = :resource"""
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
SAME_VERSION = text(
    """SELECT id FROM content_versions
       WHERE workspace_id = :ws AND resource_id = :resource AND source_hash = :source
         AND parser_version = :parser AND pipeline_version = :pipeline"""
)
ADD_SOURCE = text(
    """INSERT INTO version_artifacts(workspace_id, version_id, artifact_id, role)
       VALUES (:ws, :version, :artifact, 'source') ON CONFLICT DO NOTHING"""
)
MAKE_CURRENT = text(
    """UPDATE resources SET current_version_id = :version, revision = revision + 1, updated_at = now()
       WHERE workspace_id = :ws AND id = :id"""
)


def _ends(w: jobs.Writes, ws: UUID, job: UUID, _payload: Mapping[str, Any]) -> jobs.Verdict | None:
    """A structure job whose replies were dropped as often as it may ask failed for them, however its last lease ended
    (as an intent job, pipeline._intent_ends)."""
    dropped = w.execute(pipeline.INTENT_DROPPED, {"ws": ws, "job": job, "purpose": PURPOSE}).scalar_one()
    return jobs.Verdict("failed", INVALID_OUTPUT) if dropped >= TRIES else None


def _ended(w: jobs.Writes, ws: UUID, job: UUID, payload: Mapping[str, Any], end: str) -> jobs.AfterCommit | None:
    """A structure job ended for good queues the resource's images job (ADR-070 point 1; after the version's last one
    when that one runs or ended: imaging.queue); one failed for good with invalid_output says so in a warning with its
    id alone, once committed."""
    imaging.queue(w, ws, UUID(str(payload["resource_id"])), UUID(str(payload["version_id"])))
    if end != "failed":
        return None
    code = w.execute(text("SELECT error_code FROM jobs WHERE workspace_id = :ws AND id = :job"), {"ws": ws, "job": job})
    if code.scalar_one() != INVALID_OUTPUT:
        return None
    return lambda: log.warning("structure reply discarded: not the contract's twice (job %s)", job)


jobs.register(
    jobs.JobType(
        STRUCTURE, {"resource_id": "uuid", "version_id": "uuid", "requested_by": "uuid", "after": "uuid"},
        frozenset({"resource_id", "version_id", "requested_by"}), ends=_ends, ended=_ended,
    )
)  # fmt: skip


def key(version: UUID, after: UUID | None = None) -> str:
    """A structure job's dedupe key: the stage, the version (its input) and the prompt's version (docs/09 section 3);
    one queued again after another (again), that one's id too."""
    first = f"{STRUCTURE}:{version}:{PROMPT_VERSION}"
    return first if after is None else f"{first}:after:{after}"


def queue(
    w: jobs.Writes, ws: UUID, resource: UUID, version: UUID, requested_by: UUID, after: UUID | None = None
) -> None:
    """The structure job of a version an extraction made current, in that write-back (docs/16 section 3), its dedupe
    key `key`'s; one queued again after another (`after`: again) has that one's id in its payload too."""
    payload = {"resource_id": str(resource), "version_id": str(version), "requested_by": str(requested_by)}
    extra = {} if after is None else {"after": str(after)}
    jobs.enqueue(w, ws, STRUCTURE, payload | extra, dedupe_key=key(version, after))


# A version's structure jobs by their keys (key's: the first, and every one queued after another, which begin with
# it): each one's id, state, the job it was queued after, and whether it asked a model, a call of it in ai_runs not
# failed (one failed was refused, not connected, or answered with an error status: no answer came; C5-02). All of
# them, not followed key by key: a row cleared after its retention (docs/16) hides none queued after it (extract
# review R6-03).
OF_VERSION = text(
    """SELECT j.id, j.state, j.payload ->> 'after' AS after, j.created_at,
              EXISTS (SELECT 1 FROM ai_runs a WHERE a.workspace_id = j.workspace_id AND a.job_id = j.id
                      AND a.state <> 'failed') AS asked
       FROM jobs j
       WHERE j.workspace_id = :ws AND j.type = :type AND (j.dedupe_key = :first OR starts_with(j.dedupe_key, :later))"""
)
# A job not ended: yet to read its version (it reads it when it runs), or running (it reads it, or, having read it not
# current, looks again as it ends: _skipped; C5-02).
UNDER_WAY = frozenset({"queued", "retry_wait", "blocked", "running"})


def chain(w: jobs.Writes | Connection, ws: UUID, version: UUID) -> list[Any]:
    """A version's structure jobs (OF_VERSION's rows), the last one queued last: none queued after it (its key names
    none after it), the newest of such when rows cleared after their retention leave more than one. None when it had
    none, or all their rows were cleared."""
    first = key(version)
    rows = w.execute(OF_VERSION, {"ws": ws, "type": STRUCTURE, "first": first, "later": f"{first}:after:"}).all()
    followed = {row.after for row in rows if row.after is not None}
    return sorted(rows, key=lambda row: (str(row.id) not in followed, row.created_at, row.id))


def pending(w: jobs.Writes, ws: UUID, version: UUID) -> bool:
    """Whether any of a version's structure jobs has not ended, the last or an earlier one an administrator's retry
    queued again in place (the images job leaves the version to it: app.imaging; C5-03)."""
    return any(row.state in UNDER_WAY for row in chain(w, ws, version))


def again(
    w: jobs.Writes, ws: UUID, resource: UUID, version: UUID, requested_by: UUID, ending: UUID | None = None
) -> None:
    """A version made current again, nothing made of it yet (a page read again, its content the same: ADR-084 point 4,
    R5-07): none of its structure jobs not ended and none having asked a model (each found the version not current,
    ADR-062 point 2, or no model to ask, or its calls all failed), another is queued after the last; one not ended
    reads the version when it runs, or, having read it not current, comes here as it ends (_skipped, `ending`: no
    longer under way; C5-02); one that asked keeps what came of it. None left: one queued as the first."""
    found = chain(w, ws, version)
    if not any(row.asked or (row.state in UNDER_WAY and row.id != ending) for row in found):
        queue(w, ws, resource, version, requested_by, found[-1].id if found else None)


# Whether a version has one made of it (the structure job's, the images job's: its source the version's content, the
# same parser, its pipeline the version's and a step more): no longer one nothing was made of (ADR-084 point 4).
DERIVED = text(
    """SELECT EXISTS (SELECT 1 FROM content_versions v
                      JOIN content_versions o ON o.workspace_id = v.workspace_id AND o.resource_id = v.resource_id
                      WHERE o.workspace_id = :ws AND o.id = :version AND v.source_hash = o.content_hash
                        AND v.parser_version = o.parser_version
                        AND starts_with(v.pipeline_version, o.pipeline_version || ' '))"""
)


def _skipped(w: jobs.Writes, ws: UUID, job: UUID, payload: Mapping[str, Any]) -> None:
    """A job that read its version not current ends: the version made current again since (again found the job
    running), nothing made of it, has another queued after the last as again() would (none when this one asked in an
    attempt before), under the resource's lock, as again() takes it (ADR-084 point 4, C5-02)."""
    resource, version = UUID(str(payload["resource_id"])), UUID(str(payload["version_id"]))
    if w.execute(LOCK_RESOURCE, {"ws": ws, "id": resource}).scalar_one_or_none() != version:
        return
    if not w.execute(DERIVED, {"ws": ws, "version": version}).scalar_one():  # made current by hand: R1-06
        again(w, ws, resource, version, UUID(str(payload["requested_by"])), job)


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


def _checked(w: jobs.Writes | Connection, ws: UUID, run: UUID | None, valid: bool) -> None:
    """Whether the call's output passed (docs/12 section 7), in its run's result: `output_valid`."""
    if run is not None:
        w.execute(suggest.CHECKED, {"ws": ws, "run": run, "valid": valid})


def _answered(engine: Engine, job: jobs.Claimed, version: UUID) -> bool:
    """Whether another of the version's structure jobs (chain) asked a model: what came of it is kept, not asked
    again (ADR-084 point 4: an earlier one an administrator retried in place, and the one queued after it, both yet to
    run; extract review R2-05)."""
    with engine.begin() as conn:
        set_context(conn, workspace_id=job.workspace_id, user_id=UUID(str(job.payload["requested_by"])))
        return any(row.asked and row.id != job.id for row in chain(conn, job.workspace_id, version))


def _spent(engine: Engine, job: jobs.Claimed) -> int:
    """The job's calls whose reply was read, or may yet be, and not taken (suggest.SPENT)."""
    with engine.begin() as conn:
        set_context(conn, workspace_id=job.workspace_id, user_id=UUID(str(job.payload["requested_by"])))
        return int(
            conn.execute(suggest.SPENT, {"ws": job.workspace_id, "job": job.id, "purpose": PURPOSE}).scalar_one()
        )


def _mark(engine: Engine, job: jobs.Claimed, run: UUID | None, valid: bool) -> None:
    """Whether a reply passed, in its run's record, before the job asks again or ends: made once more when the
    database refused it for a moment (as suggest._dropped); refused again, it raises, as any handler's error."""
    for again in (False, True):
        try:
            with engine.begin() as conn:
                set_context(conn, workspace_id=job.workspace_id, user_id=UUID(str(job.payload["requested_by"])))
                _checked(conn, job.workspace_id, run, valid)
            return
        except (OperationalError, InterfaceError):
            if again:
                raise


def _report(version: Version, run: UUID | None, reply: structure.Reply, made: structure.Applied) -> dict[str, Any]:
    """The new version's cleaning report: the version's, with what the model's operations came to (their reasons and
    evidence are not kept)."""
    applied = [reply.operations[n].model_dump(include={"op", "block_ids", "level", "language"}, exclude_none=True)
               for n in made.applied]  # fmt: skip
    refused = [{"at": n, "code": code} for n, code in made.refused]
    return {**version.report, "structure": {"run": None if run is None else str(run), "prompt_version": PROMPT_VERSION,
                                             "applied": applied, "refused": refused}}  # fmt: skip


def _store(
    w: jobs.Writes, ws: UUID, version: Version, run: UUID | None, document: dict[str, Any], report: dict[str, Any]
) -> None:
    """The result kept as a new version and made current, while the version is still the resource's current one; the
    call's output marked as passing either way (module docstring, point 5)."""
    _checked(w, ws, run, True)
    if w.execute(LOCK_RESOURCE, {"ws": ws, "id": version.resource}).scalar_one_or_none() != version.id:
        return
    params = {"ws": ws, "resource": version.resource, "source": version.content_hash, "parser": version.parser,
              "pipeline": f"{version.pipeline} {PROMPT_VERSION}"}  # fmt: skip
    written = {"artifact": version.artifact, "ast": json.dumps(document), "hash": canonical.document_hash(document),
               "report": json.dumps(report)}  # fmt: skip
    made = w.execute(ADD_VERSION, params | written).scalar_one_or_none()
    current = made if made is not None else w.execute(SAME_VERSION, params).scalar_one()
    if version.artifact is not None:
        w.execute(ADD_SOURCE, {"ws": ws, "version": current, "artifact": version.artifact})
    w.execute(MAKE_CURRENT, {"ws": ws, "id": version.resource, "version": current})
    annotating.relocate(w, ws, version.resource, current)  # the resource's annotations follow it (ADR-078)


def _read(engine: Engine, job: jobs.Claimed) -> Version | None:
    ws = job.workspace_id
    resource, version = UUID(str(job.payload["resource_id"])), UUID(str(job.payload["version_id"]))
    with engine.begin() as conn:
        set_context(conn, workspace_id=ws, user_id=UUID(str(job.payload["requested_by"])))
        row = conn.execute(READ_VERSION, {"ws": ws, "version": version, "resource": resource}).one_or_none()
    if row is None or not row.current:
        return None
    return Version(resource, version, row.canonical_ast, row.content_hash, row.raw_artifact_id, row.parser_version,
                   row.pipeline_version, row.cleaning_report)  # fmt: skip


def run(engine: Engine, config: AppConfig, job: jobs.Claimed, *, fake: Fake | None = None) -> worker.Outcome:
    ws = job.workspace_id
    version = _read(engine, job)
    if version is None:
        return worker.Done(write=functools.partial(_skipped, ws=ws, job=job.id, payload=job.payload))
    if _answered(engine, job, version.id):
        return worker.Done()
    while _spent(engine, job) < TRIES:
        got = _ask(engine, config, job, version, fake)
        if not isinstance(got, Answer):
            return got
        if got.reply is None:
            _mark(engine, job, got.run, False)
            continue
        if not got.shown.same:  # the body was made of another version than this one: nothing of it is applied
            return worker.Done(write=functools.partial(_checked, ws=ws, run=got.run, valid=True))
        try:
            made = structure.applied(version.document, got.reply, offered=got.shown.ids)
        except Invalid as broken:  # REVIEW: back to the version made by rules, the model not asked again
            _mark(engine, job, got.run, True)
            return worker.Fail(broken.code)
        if canonical.document_hash(made.document) == version.content_hash:  # none applied, or none changed anything
            return worker.Done(write=functools.partial(_checked, ws=ws, run=got.run, valid=True))
        report = _report(version, got.run, got.reply, made)
        return worker.Done(write=functools.partial(_store, ws=ws, version=version, run=got.run, document=made.document,
                                                   report=report))  # fmt: skip
    return worker.Fail(INVALID_OUTPUT)


def handler(config: AppConfig, engine: Engine | None = None, *, fake: Fake | None = None) -> worker.Handler:
    """The worker's handler of structure jobs; its own engine, as the worker's, unless given. `fake`: a test's only."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    return worker.Handler(lambda job, lost: run(calls, config, job, fake=fake), keeps_outcome=True)
