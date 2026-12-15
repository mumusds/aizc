"""The intent job (T002, ADR-044 point 3; docs/12 section 6, prompts/intent.md): a model's suggested tags for a save.

The ingest job queues it (pipeline.INTENT) once every item of a save whose text is a short input, as written too, with
no sensitive signal and no link carrying a credential (pipeline._askable) was made or merged. It names every resource
the save made or merged into in one generation (`generate.step` routes it: a private one makes the whole call private),
and the body is made of what step read: the save's raw request (`generate.Saved`), from which the fields the server
settles are worked out as the ingest job did (app.intent: the #tags, the note, the links' URLs; the type hints sent; no
command, which is for audit and statistics only), and the language the saver reads model output in (their preference,
the workspace's setting, their interface's). The model writes them back unchanged and adds suggested tags (each with its
confidence and where in the input it found it) and the note's scope.

A reply is taken only when it is the contract's (intent.schema.json, `Intent`), with the server's fields exactly as
given, every suggested tag's evidence within the input and its name one a tag can have (`storable`); else the model is
asked once more, then nothing is taken (no lenient reading): the job fails, `invalid_output`, with a warning that holds
no content. Each call's run records whether its output passed (`ai_runs.result.output_valid`, docs/12 section 7): one
that did, in the transaction that stores its tags. What is taken is stored on each of the save's resources as tags from
AI (`assignment_source='ai'`, with the confidence), none the resource has from its user (same key); of suggestions with
one key, the first. The evidence is only checked: there is no column for it.

No model (none routed, AI off, the content may go nowhere), a resource gone, a save changed since or cancelled (a job
an administrator retried after the cancel, ADR-050 point 5): nothing is generated, and the user's tags and note stay as
the ingest job wrote them. A connector's entry has the job wait (T052).
A model that gives no reply to read (not reached, timed out, an answer not 2xx or missing what a generation gives) has
the job tried again later, as its attempts allow; any other refusal (a budget, a policy) fails it.
"""

import functools
import json
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError
from sqlalchemy import Boolean, Connection, Engine, bindparam, text
from sqlalchemy.exc import InterfaceError, OperationalError

from app import intent, jobs, pipeline, worker
from app.ai import adapter, egress, generate
from app.ai.fake import Fake
from app.config import AppConfig
from app.db import set_context
from app.pipeline import tag_key

PURPOSE = "intent"
PROMPT_FILE = Path(__file__).parent.parent / "prompts" / "intent.md"  # a link to prompts/intent.md in the source tree
# the prompt, then the output's schema it names (the contract's, as the model is to write it: a file path tells it
# nothing)
SCHEMA_FILE = Path(__file__).parent.parent / "contracts" / "intent.schema.json"  # a link to contracts/ in the tree
PROMPT = PROMPT_FILE.read_text(encoding="utf-8").rstrip("\n") + "\n\n" + SCHEMA_FILE.read_text(encoding="utf-8")
PROMPT_VERSION = "intent-v4"  # prompts/intent.md's own heading
TRIES = pipeline.INTENT_TRIES  # once more when a reply does not conform (docs/12 section 6)
INVALID_OUTPUT = pipeline.INVALID_OUTPUT  # its code, which the reaper gives too (pipeline._intent_ends)
OUTPUT_ROOM = 4096  # tokens the model may write beyond what it writes back: its suggested tags, scope, spacing
# the egress's codes for a model that gave no reply to read (egress.send, outbound.Unavailable; its host not found,
# outbound.Refused): tried again later, as the job's attempts allow
UNANSWERED = frozenset(
    {
        "http_status", "bad_reply", "connection_failed", "timed_out", "incomplete_reply", "unframed_reply",
        "reply_too_large", "unresolvable",
    }
)  # fmt: skip
NUMERIC_SCALE = 16383  # the most digits after the point PostgreSQL's numeric holds (resource_tags.confidence)
SETTLED = (
    "raw_input", "explicit_tags", "user_note", "resource_urls", "command", "type_hint", "subtype", "output_locale",
)  # fmt: skip

# This job's calls whose reply was read, or may yet be, and not taken: one dropped, one read and never checked (its
# attempt's lease ran out), one in flight (recorded, under a lease then held, before it was sent). Counted before each
# call: a lease taken over asks no more often than one attempt would, whenever the earlier attempt's records land.
SPENT = text(
    """SELECT count(*) FROM ai_runs
       WHERE workspace_id = :ws AND job_id = :job AND purpose = :purpose
         AND state IN ('reserved', 'running', 'succeeded') AND (result->>'output_valid') IS DISTINCT FROM 'true'"""
)
CHECKED = text(
    """UPDATE ai_runs SET result = COALESCE(result, '{}'::jsonb) || jsonb_build_object('output_valid', :valid)
       WHERE workspace_id = :ws AND id = :run"""
).bindparams(bindparam("valid", type_=Boolean))
READ_SAVE = text(
    """SELECT ARRAY(SELECT DISTINCT i.resource_id FROM ingestion_items i
                    WHERE i.workspace_id = :ws AND i.ingestion_id = :id AND i.resource_id IS NOT NULL) AS made,
              (SELECT COALESCE(us.ai_output_locale, s.output_locale, u.locale) FROM users u
               LEFT JOIN user_settings us ON us.workspace_id = :ws AND us.user_id = u.id
               LEFT JOIN ai_settings s ON s.workspace_id = :ws
               WHERE u.id = :user) AS locale,
              (SELECT g.state FROM ingestions g WHERE g.workspace_id = :ws AND g.id = :id) AS saved"""
)


def _whole(value: object) -> object:
    """A JSON integer as an int (`taken` reads every number as an exact Decimal): draft 2020-12 counts a number with no
    fractional part as one, 4.0 and 0e19 as well as 4. One too large to be a place in any input is left as it is, and
    refused (an int of 1e999999999 would not fit)."""
    if not isinstance(value, Decimal) or not value.is_finite():
        return value
    if value.is_zero():
        return 0
    if value.adjusted() >= 19:
        return value
    return int(value) if value == value.to_integral_value() else value


class Suggested(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    value: Annotated[str, Field(min_length=1, max_length=80)]
    confidence: Annotated[Decimal, Field(ge=0, le=1)]  # exact: 1.0000000000000001 is over 1
    evidence_start: Annotated[int, BeforeValidator(_whole), Field(ge=0)]
    evidence_end: Annotated[int, BeforeValidator(_whole), Field(ge=0)]


class Intent(BaseModel):
    """contracts/intent.schema.json, as strict: no other field, no value of another type."""

    model_config = ConfigDict(extra="forbid", strict=True)
    raw_input: str
    explicit_tags: Annotated[list[Annotated[str, Field(min_length=1, max_length=80)]], Field(max_length=20)]
    suggested_tags: Annotated[list[Suggested], Field(max_length=10)]
    user_note: str
    resource_urls: Annotated[list[str], Field(max_length=200)]
    scope: Literal["single", "batch", "ambiguous"]
    needs_confirmation: bool
    command: Literal[
        "open_source", "web", "document", "memo", "remind", "later", "encrypt", "import", "search", "ask", "urls",
        "top", "recent", "discover", "review",
    ] | None  # fmt: skip
    type_hint: Literal["project", "article", "website", "document", "note", "image"] | None
    subtype: Literal["memo", "snippet", "bookmark", "video"] | None
    output_locale: Literal["zh-CN", "en"]


def settled(saved: generate.Saved, locale: str) -> dict[str, Any]:
    """The fields the server settles for a save (ADR-044 point 1), which the model writes back unchanged."""
    said = intent.split(saved.input_text)
    return {
        "raw_input": saved.input_text, "explicit_tags": list(said.tags), "user_note": said.note,
        "resource_urls": list(intent.urls(saved.input_text)), "command": None, "type_hint": saved.type_hint,
        "subtype": saved.subtype, "output_locale": locale,
    }  # fmt: skip


def body(fields: Mapping[str, Any]) -> dict[str, Any]:
    """The request: the prompt, then the save's settled fields as JSON. It may write as many tokens as they have UTF-8
    bytes (a byte-level tokenizer makes no more tokens than bytes) and OUTPUT_ROOM more: room to write them back and
    add the rest."""
    given = json.dumps(fields, ensure_ascii=False)
    return {
        "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": given}],
        "max_tokens": len(given.encode("utf-8")) + OUTPUT_ROOM,
        "response_format": {"type": "json_object"},
    }


def taken(reply: bytes, fields: Mapping[str, Any]) -> list[Suggested] | None:
    """The suggested tags of a reply that is the contract's and keeps the settled fields; None for any other. The reply
    and its content are read as the egress reads a reply (adapter.parse): every number as written, an exact Decimal,
    never rounded to a float on the way; one no Decimal holds, JSON that is not, or nested past what can be read, is
    no answer the contract's."""
    try:
        answer = adapter.parse(reply)["choices"][0]["message"]["content"]
        if not isinstance(answer, str):
            return None
        found = Intent.model_validate(adapter.parse(answer.encode("utf-8")))
    except (ValueError, KeyError, IndexError, TypeError, ValidationError):  # UnicodeEncodeError: a lone surrogate
        return None
    if any(getattr(found, field) != fields[field] for field in SETTLED):
        return None
    size = len(found.raw_input)
    if any(not 0 <= tag.evidence_start < tag.evidence_end <= size for tag in found.suggested_tags):
        return None
    if any(not storable(tag.value) or not held(tag.confidence) for tag in found.suggested_tags):
        return None
    return found.suggested_tags


def storable(name: str) -> bool:
    """Whether a tag's name can be stored (ADR-044 point 3): no control character or surrogate (text the database does
    not hold), and a key that is not empty."""
    return bool(tag_key(name)) and not any(unicodedata.category(c) in ("Cc", "Cs") for c in name)


def held(confidence: Decimal) -> bool:
    """Whether the column holds the confidence as written: numeric keeps at most NUMERIC_SCALE digits after the
    point, so 1E-16384 (or 0E-20000) is not a value it can store."""
    exponent = confidence.as_tuple().exponent
    return isinstance(exponent, int) and exponent >= -NUMERIC_SCALE


@dataclass(frozen=True)
class Answer:
    run: UUID | None  # the call's ai_runs row (egress.send's)
    suggested: list[Suggested] | None  # None for a reply that is not the contract's


def _checked(w: jobs.Writes | Connection, ws: UUID, run: UUID | None, valid: bool) -> None:
    """Whether the call's output passed (docs/12 section 7), in its run's result: `output_valid`."""
    if run is not None:
        w.execute(CHECKED, {"ws": ws, "run": run, "valid": valid})


LOCK_SAVE = text("SELECT state FROM ingestions WHERE workspace_id = :ws AND id = :id FOR UPDATE")


def _store(
    w: jobs.Writes,
    ws: UUID,
    ingestion: UUID,
    run: UUID | None,
    resources: Sequence[UUID],
    suggested: Sequence[Suggested],
) -> None:
    """The call's output passed; each suggested tag on each resource, from AI, unless the resource has it from its
    user, with this reply's confidence (one the AI gave it before takes the new one, unless locked: R6-03); in key
    order. The save's row is locked first, as cancelIngestion and the fetch job take it before the save's jobs and
    resources (ADR-050), so a cancel that trashes them never waits on this in a circle; then the resources, in id
    order, as a save merging into one locks it before it writes its user's tags (pipeline._merge, pipeline._tag): a
    user's tag and the AI's of one key never both stand. A save found cancelled under its lock has nothing stored."""
    saved = w.execute(LOCK_SAVE, {"ws": ws, "id": ingestion}).scalar_one_or_none()
    _checked(w, ws, run, True)
    if saved == "cancelled":
        return
    w.execute(
        text("SELECT id FROM resources WHERE workspace_id = :ws AND id = ANY(:ids) ORDER BY id FOR UPDATE"),
        {"ws": ws, "ids": sorted(set(resources))},
    )
    first: dict[str, Suggested] = {}
    for tag in suggested:
        if key := tag_key(tag.value):
            first.setdefault(key, tag)
    for key in sorted(first):
        w.execute(
            text(
                """INSERT INTO tags(workspace_id, name, normalized_name) VALUES (:ws, :name, :key)
                   ON CONFLICT (workspace_id, normalized_name) DO NOTHING"""
            ),
            {"ws": ws, "name": first[key].value, "key": key},
        )
        for resource in sorted(set(resources)):
            w.execute(
                text(
                    """INSERT INTO resource_tags(workspace_id, resource_id, tag_id, assignment_source, confidence)
                       SELECT :ws, :resource, t.id, 'ai', :confidence FROM tags t
                       WHERE t.workspace_id = :ws AND t.normalized_name = :key
                         AND NOT EXISTS (SELECT 1 FROM resource_tags u
                                         WHERE u.workspace_id = :ws AND u.resource_id = :resource
                                           AND u.tag_id = t.id AND u.assignment_source = 'user')
                       ON CONFLICT (workspace_id, resource_id, tag_id, assignment_source) DO UPDATE
                       SET confidence = EXCLUDED.confidence WHERE NOT resource_tags.locked"""
                ),
                {"ws": ws, "resource": resource, "key": key, "confidence": first[key].confidence},
            )


def _ask(
    engine: Engine, config: AppConfig, job: jobs.Claimed, resources: Sequence[UUID], locale: str, fake: Fake | None
) -> worker.Outcome | Answer:
    """One generation: what to end the job with when it gives no reply to read, else what the reply is."""
    ws, user = job.workspace_id, UUID(str(job.payload["requested_by"]))
    sent: list[dict[str, Any]] = []  # the settled fields of each body made: the last one is the one sent

    def prompts() -> Callable[[Sequence[generate.Content]], Mapping[str, Any]]:
        def prompt(contents: Sequence[generate.Content]) -> Mapping[str, Any]:
            saved = contents[0].saved
            if saved is None:  # step reads the save for a request naming one
                raise AssertionError("a request about a save is made of it")
            sent.append(settled(saved, locale))
            return body(sent[-1])

        return prompt

    ingestion = UUID(str(job.payload["ingestion_id"]))
    request = generate.Request(PURPOSE, PROMPT_VERSION, resources, prompts, ingestion_id=ingestion)
    try:
        got = generate.step(engine, config, ws, user, request, lease=egress.Lease(job.id, job.lease_token), fake=fake)
    except egress.Blocked as refused:
        if refused.reason == "lease_lost":
            return worker.Drop(refused.reason)
        return worker.Retry(refused.reason) if refused.reason in UNANSWERED else worker.Fail(refused.reason)
    if isinstance(got, generate.Waiting):
        return worker.Block(generate.WAITING_CONNECTOR)
    if isinstance(got, generate.Skipped):
        return worker.Done()
    return Answer(got.run, taken(got.body, sent[-1]))  # a 2xx reply: the egress raises for any other


def _spent(engine: Engine, job: jobs.Claimed) -> int:
    with engine.begin() as conn:
        set_context(conn, workspace_id=job.workspace_id, user_id=UUID(str(job.payload["requested_by"])))
        return int(conn.execute(SPENT, {"ws": job.workspace_id, "job": job.id, "purpose": PURPOSE}).scalar_one())


def run(engine: Engine, config: AppConfig, job: jobs.Claimed, *, fake: Fake | None = None) -> worker.Outcome:
    ws, ingestion = job.workspace_id, UUID(str(job.payload["ingestion_id"]))
    with engine.begin() as conn:
        set_context(conn, workspace_id=ws, user_id=UUID(str(job.payload["requested_by"])))
        row = conn.execute(READ_SAVE, {"ws": ws, "id": ingestion, "user": job.payload["requested_by"]}).one()
    resources = sorted(row.made)
    if not resources or row.saved == "cancelled":  # a job an administrator retried after the cancel asks nothing
        return worker.Done()
    while _spent(engine, job) < TRIES:  # none left: the job's replies were not taken as often as it may ask
        got = _ask(engine, config, job, resources, row.locale, fake)
        if not isinstance(got, Answer):
            return got
        if got.suggested is not None:
            store = functools.partial(
                _store, ws=ws, ingestion=ingestion, run=got.run, resources=resources, suggested=got.suggested
            )
            return worker.Done(write=store)
        _dropped(engine, job, got.run)
    return worker.Fail(INVALID_OUTPUT)  # its warning is the job's end's (pipeline._intent_ended), the reaper's too


def _dropped(engine: Engine, job: jobs.Claimed, run: UUID | None) -> None:
    """A reply off the contract says so in its run's record before the job asks again or ends: the same UPDATE made
    once more when the database refused it for a moment, so the job's records count it when it ends (R6-02); refused
    again, it raises, as any handler's error."""
    for again in (False, True):
        try:
            with engine.begin() as conn:
                set_context(conn, workspace_id=job.workspace_id, user_id=UUID(str(job.payload["requested_by"])))
                _checked(conn, job.workspace_id, run, False)
            return
        except (OperationalError, InterfaceError):
            if again:
                raise


def handler(config: AppConfig, engine: Engine | None = None, *, fake: Fake | None = None) -> worker.Handler:
    """The worker's handler of intent jobs; its own engine, as the worker's, unless given. `fake`: a test's only. It
    keeps its outcome: a passing reply whose tags' write-back raised is written back once more, not dropped while its
    run counts as spent (R5-02)."""
    calls = engine if engine is not None else worker.worker_engine(config.database_url, jobs.LEASE)
    return worker.Handler(lambda job, lost: run(calls, config, job, fake=fake), keeps_outcome=True)
