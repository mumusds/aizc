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
