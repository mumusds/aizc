"""AI probes (testAIProvider, ADR-036 point 6): what a probe job holds and what each of its attempts sends.

A probe is an `ai_probe` job, at most MAX_ATTEMPTS attempts. Its payload holds references only (T019): the entry, the
version the user confirmed (the entry's fingerprint, app.ai.fingerprint.version), the total the user allowed for the
probe and its retries in whole cents (0 to 100, from the validated two-decimal amount), and who asked. Its dedupe key
is the request's Idempotency-Key within the workspace, so a retried request finds the job its first try queued.

Each attempt sends a synthetic request that holds no resource content, through every check of the egress: a user
message `ping` with `max_tokens` 1 for a generation entry, the input `ping` for an embedding entry, and `ping` as
the query and the one document for a rerank entry. The worker that runs it is T029's next slice.
"""

from decimal import Decimal
from typing import Any

from app import jobs
from app.ai import adapter

AI_PROBE = "ai_probe"
MAX_ATTEMPTS = 3
JOB = jobs.JobType(
    AI_PROBE,
    {"provider_config_id": "uuid", "provider_version": "hex64", "max_cost_cents": "int", "requested_by": "uuid"},
    required=frozenset({"provider_config_id", "provider_version", "max_cost_cents", "requested_by"}),
)
jobs.register(JOB)


def dedupe_key(idempotency_key: str) -> str:
    """The job's dedupe key: the request's Idempotency-Key, within the workspace and this job type."""
    return f"{AI_PROBE}:{idempotency_key}"


def request(role: str) -> dict[str, Any]:
    """What an attempt sends to an entry of this role, before the egress adds the model name."""
    if role == "generation":
        return {"messages": [{"role": "user", "content": "ping"}], "max_tokens": 1}
    if role == "embedding":
        return {"input": "ping"}
    return {"query": "ping", "documents": ["ping"]}


def attempt_ceiling(role: str, prices: adapter.Prices) -> Decimal | None:
    """The most one attempt can cost at these prices (ADR-036 point 3), or None when it is not known. Only a
    generation has a ceiling: a remote entry only generates, and the egress refuses any other remote call."""
    return adapter.ceiling(request(role), prices) if role == "generation" else None


def cents(amount: float) -> int:
    """A validated amount of at most two decimals (ADR-030 point 1) in whole cents, exactly."""
    whole = Decimal(repr(amount)).scaleb(2)
    if whole != whole.to_integral_value():
        raise ValueError("at most two decimal places")
    return int(whole)
