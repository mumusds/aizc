// Testing a model entry (testAIProvider, ADR-036 point 6, ADR-042 point 5): what the page sends, and what an answer
// says of the probe asked for.
import { ApiFailure } from './api.ts';
import type { MessageKey } from './i18n.ts';
import type { Provider } from './modelSaves.ts';
import { SessionEnded } from './session.tsx';

/** Why the entry cannot be tested now, by the first that holds (ADR-042 point 5), or null when it can be. */
export function untestable(entry: Provider, ai: boolean): MessageKey | null {
  if (entry.retired) return 'settings.models.probe.retired';
  if (!entry.enabled) return 'settings.models.probe.need_on';
  if (entry.role === 'generation' && !ai) return 'settings.models.probe.need_ai';
  if (entry.location === 'remote' && (entry.input_price === null || entry.output_price === null))
    return 'settings.models.probe.need_price';
  return null;
}

// ADR-036 point 6: at most a dollar, in whole cents. Such a literal reads the same as a double and as a decimal, and
// JSON writes the number back without an exponent.
const AMOUNT = /^\d+(\.\d{1,2})?$/;
const MOST = 1;

/** The amount the field holds, or undefined when it is not one allowed. */
export function amount(entered: string): number | undefined {
  const value = entered.trim();
  return AMOUNT.test(value) && Number(value) <= MOST ? Number(value) : undefined;
}

/** TestProviderRequest: the entry as it was shown (its version), and what the test may spend. */
export interface Probe {
  allow_billable: true;
  max_cost: number;
  provider_id: string;
  provider_version: string;
}
export const probeOf = (entry: Provider, maxCost: number): Probe => ({
  allow_billable: true,
  max_cost: maxCost,
  provider_id: entry.id,
  provider_version: entry.version,
});

/** A new Idempotency-Key for each confirmation: a random UUID (version 4), made where randomUUID is not given too. */
export function newKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40;
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/**
 * What a testAIProvider answer says (ADR-042 point 5); `again`, of a request sent again after no answer said whether
 * it was queued. `queued`: a 202, its receipt come whole or not. The contract's
 * 4xx are sure: `gone` (404, the entry deleted), `refused` (422 body.provider_id: it cannot be tested now), `short` (422
 * body.max_cost), `changed` (409 provider_changed: confirmed again), `not_sent` (403, 429, another 401, 409 or 422: this
 * one was not handled); `ended`, the session ended (401). Anything else (no answer, a 503, another yes, a status the
 * contract does not list) says nothing of whether the probe was queued: `unknown`. Sent again, what would be `not_sent`
 * is `unknown` too (a 422 whose body never came whole, so its field is not known, included): only the one sent again
 * was not handled, and the first may still be on its way.
 */
export type Outcome = 'queued' | 'gone' | 'refused' | 'short' | 'changed' | 'not_sent' | 'ended' | 'unknown';
/**
 * What an answer settles of a test kept (ADR-042 point 5). `key`: whatever was sent with its key: it was queued (202),
 * or it never will be (404: the entry deleted, its id never used again; 422 body.max_cost and 409: judged as any
 * sending of it would be). `sending`: this sending only, the first with its key, whose sure answer (`not_sent`, a 401,
 * a 422 body.provider_id) says nothing of the same request sent again since. null: nothing (no answer that says, or,
 * sent again, a 422 body.provider_id or a 401: the first is queued still if it comes once the entry can be tested).
 */
export function settles(outcome: Outcome, again: boolean): 'key' | 'sending' | null {
  if (outcome === 'queued' || outcome === 'gone' || outcome === 'short' || outcome === 'changed') return 'key';
  return outcome === 'unknown' || again ? null : 'sending';
}
export function outcomeOf(failure: unknown, again = false): Outcome {
  if (failure instanceof SessionEnded) return 'ended';
  if (!(failure instanceof ApiFailure)) return 'unknown';
  if (failure.status === 202) return 'queued';
  if (failure.status === 404) return 'gone';
  if (failure.status === 422 && failure.fields.includes('body.max_cost')) return 'short';
  if (failure.status === 422 && failure.fields.includes('body.provider_id')) return 'refused';
  if (failure.status === 409 && failure.code === 'provider_changed') return 'changed';
  if ([401, 403, 409, 422, 429].includes(failure.status)) return again ? 'unknown' : 'not_sent';
  return 'unknown';
}

// ADR-042 point 5: a queued test's job is read each second for its first ten seconds, then every five.
export const FOLLOW_FIRST_MS = 1000;
export const FOLLOW_FIRST_FOR_MS = 10_000;
export const FOLLOW_LATER_MS = 5000;
// getJob's address: the path as written, the job's UUID in either case.
const STATUS_URL = /^\/api\/v1(\/jobs\/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}))$/;
const ENDED = new Set(['succeeded', 'failed', 'cancelled']);

/**
 * The job a 202's JobReceipt names by its status_url: getJob's path (as api() takes it) and the job's id; null when
 * the receipt names no job of this API.
 */
export function jobOf(receipt: unknown): { path: string; id: string } | null {
  const url = typeof receipt === 'object' && receipt !== null ? (receipt as { status_url?: unknown }).status_url : null;
  const found = typeof url === 'string' ? STATUS_URL.exec(url) : null;
  return found?.[1] && found[2] ? { path: found[1], id: found[2].toLowerCase() } : null;
}

/**
 * A test's job as it ended (getJob), or `lost` when getJob says it cannot be read (403, 404, 422): its row cleared, or
 * the browser's session now another account's (signed in from another tab), whose workspace does not have it.
 */
export type Ending = { state: 'succeeded' | 'failed' | 'cancelled'; error_code: string | null } | 'lost';

/** Waits `ms`; false when `over` aborts first. */
const pause = (ms: number, over: AbortSignal) =>
  new Promise<boolean>((done) => {
    if (over.aborted) return done(false);
    const stop = () => {
      clearTimeout(timer);
      done(false);
    };
    const timer = setTimeout(() => {
      over.removeEventListener('abort', stop);
      done(true);
    }, ms);
    over.addEventListener('abort', stop, { once: true });
  });

/**
 * Reads a test's job (`read`, getJob) until it ends, then gives how; null once `over` aborts (the page left, the
 * section closed, as it is when the session ends). An answer that says nothing sure (none, a 503, a 429, a body not a
 * job, another job than `id`) is read again at the next turn.
 */
export async function followed(
  read: (signal: AbortSignal) => Promise<unknown>,
  id: string,
  over: AbortSignal,
): Promise<Ending | null> {
  const start = Date.now();
  for (;;) {
    if (!(await pause(Date.now() - start < FOLLOW_FIRST_FOR_MS ? FOLLOW_FIRST_MS : FOLLOW_LATER_MS, over))) return null;
    try {
      const job = (await read(over)) as { id?: unknown; state?: unknown; error_code?: unknown } | null;
      const code = job?.error_code;
      const its = typeof job?.id === 'string' && job.id.toLowerCase() === id;
      if (its && typeof job?.state === 'string' && ENDED.has(job.state) && (typeof code === 'string' || code === null))
        return { state: job.state as 'succeeded' | 'failed' | 'cancelled', error_code: code };
    } catch (failure) {
      if (failure instanceof ApiFailure && [403, 404, 422].includes(failure.status)) return 'lost';
    }
  }
}

// The refusals of the egress for the entry's or the workspace's settings, met after the test was queued.
const BLOCKED = new Set([
  'workspace_ai_disabled',
  'entry_disabled',
  'instance_remote_disabled',
  'workspace_remote_disabled',
  'host_model_not_configured',
]);
const OWN = new Map<string, MessageKey>([
  ['max_cost_exhausted', 'settings.models.probe.max_cost_exhausted'],
  ['budget_exhausted', 'settings.models.probe.budget_exhausted'],
  ['spend_unknown', 'settings.models.probe.spend_unknown'],
  ['provider_changed', 'settings.models.probe.provider_changed'],
]);

/** What a test's end says (ADR-042 point 5), or null for nothing: a job cancelled was not tested. */
export function endingSaid(ending: Exclude<Ending, 'lost'>): MessageKey | null {
  if (ending.state === 'cancelled') return null;
  if (ending.state === 'succeeded') return 'settings.models.probe.ok';
  const code = ending.error_code ?? '';
  if (BLOCKED.has(code)) return 'settings.models.probe.blocked';
  return OWN.get(code) ?? 'settings.models.probe.down';
}
