"""testAIProvider (ADR-036 point 6): a user's confirmed, cost-capped probe of one model entry, queued as a job.

The request names the entry, the version of it the confirmation showed (`provider_version`), the most the probe and
its retries may spend (`max_cost`, dollars, at most two decimals) and carries an Idempotency-Key. Requests with one key
in one workspace take their turns (a transaction-scoped advisory lock on the two), so a request that waited for
another sees what that one queued (its next statement's snapshot, under READ COMMITTED, which app.db sets). After the
wait, if any, the credential is checked again (401 if it was revoked or ran out meanwhile), then the workspace's probe
job with the key is looked for:
- found, with the same request once normalised (the entry, max_cost in cents, the version): its receipt again, whatever
  the entry is now, so a retried request never authorises a second probe;
- found, with another request: 409 idempotency_conflict.

Only then is the entry checked, and the request refused without queuing anything:
- 404: no entry of this workspace has the id;
- 422 (body.provider_id): the entry is switched off; it generates and its workspace's AI is switched off; it is a
  connector entry (that hop is T052's); it is a host entry the instance no longer runs; it is a remote entry whose
  prices are not known, or (prices stored other than by setAISettings) make one attempt's ceiling no amount, as the
  egress would find it not known. 422 (body.max_cost): max_cost does not cover one attempt's cost ceiling, compared
  exactly;
- 409 provider_changed: the version is no longer the entry's, so the user confirms again. All 422s come first, as in
  setAISettings.

Otherwise an ai_probe job is queued (app.ai.probe) and its receipt returned with 202; getJob shows its state. The
entry's prices are read as the egress reads them; a host entry's attempts cost nothing and are not checked against
max_cost, and a remote entry that does not generate has no ceiling (the egress refuses its calls, so its probe fails).
"""

from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import Connection, text

from app import idempotency, jobs
from app.ai import adapter, probe
from app.ai.egress import _stored_price
from app.api import schemas
from app.api.ai_settings import version
from app.auth import AuthContext, authenticated_transaction, policy, still_signed_in
from app.errors import ApiError

router = APIRouter()

TEST_AI_PROVIDER = policy("testAIProvider", scopes=("settings:admin",))
PATH = "/api/v1/settings/ai/test"
ENTRY_REFUSED = "这个模型条目现在不能测试。"
MAX_COST_SHORT = "max_cost 不够一次测试的费用上限。"

# The entry as getAISettings reads it for its version, its prices as the egress reads them, and its workspace's switch.
ENTRY = text(
    f"""SELECT e.location, e.role, e.provider_type, e.base_url, e.model_name, e.connector_id, e.enabled,
               CASE WHEN e.location = 'connector' THEN '' ELSE e.base_url END AS shown_base_url,
               e.base_url AS stored_base_url,
               NULLIF((e.capabilities->'prices'->'input')::text, 'null') AS input_price_stored,
               NULLIF((e.capabilities->'prices'->'output')::text, 'null') AS output_price_stored,
               e.capabilities->>'key_mac' AS key_digest,
               {_stored_price("input")} AS egress_input_price, {_stored_price("output")} AS egress_output_price,
               COALESCE(s.enabled, false) AS workspace_enabled
        FROM provider_configs e LEFT JOIN ai_settings s ON s.workspace_id = e.workspace_id
        WHERE e.workspace_id = :ws AND e.id = :id"""  # noqa: S608  # the price expressions are the egress's constants
)
EXISTING = text("SELECT id, type, payload FROM jobs WHERE workspace_id = :ws AND dedupe_key = :key")
# Two int4 keys, so never the one-bigint keys of other locks (BOOTSTRAP_LOCK); two pairs that hash alike only wait.
LOCK_SPACE = 0x7072_6F62  # "prob"
SAME_KEY = text("SELECT pg_advisory_xact_lock(:space, hashtext(CAST(:ws AS text) || ':' || :key))")


def same_key(conn: Connection, ws: UUID, dedupe: str) -> None:
    """Waits until no other transaction is handling a probe request with this key in this workspace; held to the end."""
    conn.execute(SAME_KEY, {"space": LOCK_SPACE, "ws": ws, "key": dedupe})


def _normalised(provider_id: UUID, max_cost_cents: int, provider_version: str) -> tuple[str, int, str]:
    return str(provider_id), max_cost_cents, provider_version


def _replayed(conn: Connection, ws: UUID, key: str, asked: tuple[str, int, str]) -> UUID | None:
    """The probe job this key queued, if any, when it was queued for the same request; 409 when for another."""
    job = conn.execute(EXISTING, {"ws": ws, "key": key}).one_or_none()
    if job is None:
        return None
    payload = job.payload if isinstance(job.payload, dict) else {}
    given = (payload.get("provider_config_id"), payload.get("max_cost_cents"), payload.get("provider_version"))
    if job.type != probe.AI_PROBE or given != asked:
        raise ApiError("idempotency_conflict")
    return UUID(str(job.id))


def _entry_refused(entry: Any, ctx: AuthContext) -> bool:
    if not entry.enabled or entry.location == "connector":
        return True
    if entry.role == "generation" and not entry.workspace_enabled:
        return True
    if entry.location == "host":
        hosts = {(m.base_url, m.provider_type, m.role, m.model_name) for m in ctx.config.host_models}
        return (entry.base_url, entry.provider_type, entry.role, entry.model_name) not in hosts
    if entry.egress_input_price is None or entry.egress_output_price is None:
        return True
    return entry.role == "generation" and _ceiling(entry) is None


def _ceiling(entry: Any) -> Decimal | None:
    prices = adapter.Prices(Decimal(entry.egress_input_price), Decimal(entry.egress_output_price))
    return probe.attempt_ceiling(entry.role, prices)


@router.post(PATH, operation_id="testAIProvider", status_code=202)
def test_ai_provider(
    body: schemas.TestProviderRequest,
    key: Annotated[str, Depends(idempotency.key_header(1, idempotency.KEY_COLUMN_LENGTH))],
    ctx: Annotated[AuthContext, Depends(authenticated_transaction(TEST_AI_PROVIDER), scope="function")],
) -> schemas.JobReceipt:
    conn, p = ctx.conn, ctx.principal
    ws, dedupe = p.workspace_id, probe.dedupe_key(key)
    asked = _normalised(body.provider_id, probe.cents(body.max_cost), body.provider_version)
    same_key(conn, ws, dedupe)
    still_signed_in(conn, p)  # it may have waited for a request with the same key: before anything found after it
    job_id = _replayed(conn, ws, dedupe, asked)
    if job_id is None:
        entry = conn.execute(ENTRY, {"ws": ws, "id": body.provider_id}).one_or_none()
        if entry is None:
            raise ApiError("not_found")
        if _entry_refused(entry, ctx):
            raise ApiError("invalid_request", ENTRY_REFUSED, details={"fields": ["body.provider_id"]})
        ceiling = _ceiling(entry) if entry.location == "remote" else None
        if ceiling is not None and ceiling > Decimal(asked[1]).scaleb(-2):
            raise ApiError("invalid_request", MAX_COST_SHORT, details={"fields": ["body.max_cost"]})
        if version(dict(entry._mapping)) != body.provider_version:
            raise ApiError("provider_changed")
        payload = {
            "provider_config_id": asked[0],
            "provider_version": asked[2],
            "max_cost_cents": asked[1],
            "requested_by": str(p.user_id),
        }
        # Every request with this key queues under the lock, so none is queued but the ones _replayed looks for: the
        # insert finds the key free (jobs.DuplicateJob would mean a job queued with it other than by this operation).
        job_id = jobs.enqueue(conn, ws, probe.AI_PROBE, payload, dedupe_key=dedupe, max_attempts=probe.MAX_ATTEMPTS)
    return schemas.JobReceipt(job_id=job_id, status_url=f"/api/v1/jobs/{job_id}")
