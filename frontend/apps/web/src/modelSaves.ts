// How Settings → Models saves (ADR-042 point 7): every change is one whole setAISettings, built from the settings last
// read, with If-Match naming the revision read. A save whose outcome is not known is kept here, in the page's memory,
// with the user and the workspace it was sent for, until a reading of the settings settles it.
import { ApiFailure } from './api.ts';
import type { MessageKey } from './i18n.ts';
import type { Fact, Outcome } from './probes.ts';

export type Where = 'remote' | 'host' | 'connector';
export type Role = 'generation' | 'embedding' | 'rerank';
export type Slot = 'generation_public' | 'generation_private' | 'embedding' | 'rerank';
const SLOTS: readonly Slot[] = ['generation_public', 'generation_private', 'embedding', 'rerank'];

/** AIProvider (contracts/openapi.yaml), as getAISettings gives it; the fields this page uses. */
export interface Provider {
  id: string;
  name: string;
  location: Where;
  role: Role;
  provider_type: string;
  base_url: string;
  model_name: string;
  connector_id: string | null;
  enabled: boolean;
  api_key_configured: boolean;
  healthy: boolean | null;
  last_checked_at: string | null;
  input_price: number | null;
  output_price: number | null;
  version: string;
  retired: boolean;
}

/** A model the instance runs (AISettings.host_models): a host entry is one of these, all four fields the same. */
export interface HostModel {
  base_url: string;
  provider_type: string;
  role: Role;
  model_name: string;
}

/** AISettings (contracts/openapi.yaml): the fields this page uses. */
export interface AISettings {
  enabled: boolean;
  remote_content_policy: string;
  daily_budget: number | null;
  daily_spent: number;
  daily_spent_unknown: boolean;
  daily_spent_unbounded: boolean;
  embedding_dimension: number;
  output_locale: string | null;
  routing: Record<Slot, string | null>;
  providers: Provider[];
  host_models: HostModel[];
  revision: string;
}

/**
 * AIProviderWrite: an entry as it was read, its key left out so the stored one is kept; a new entry has no `id` yet.
 * `api_key`, only on an entry added or edited with a key, or with the stored one deleted (an empty string).
 */
export type ProviderWrite = Pick<
  Provider,
  | 'name'
  | 'location'
  | 'role'
  | 'provider_type'
  | 'base_url'
  | 'model_name'
  | 'connector_id'
  | 'enabled'
  | 'input_price'
  | 'output_price'
> & { id?: string; api_key?: string };

/** AISettingsWrite: the read-only fields (revision, spend, host models, each entry's state) are not sent. */
export interface Write {
  enabled: boolean;
  remote_content_policy: string;
  daily_budget: number | null;
  embedding_dimension: number;
  output_locale: string | null;
  routing: Record<Slot, string | null>;
  providers: ProviderWrite[];
}

export function written(read: AISettings): Write {
  return {
    enabled: read.enabled,
    remote_content_policy: read.remote_content_policy,
    daily_budget: read.daily_budget,
    embedding_dimension: read.embedding_dimension,
    output_locale: read.output_locale,
    routing: Object.fromEntries(SLOTS.map((slot) => [slot, read.routing[slot] ?? null])) as Record<Slot, string | null>,
    providers: read.providers.map((each) => ({
      id: each.id,
      name: each.name,
      location: each.location,
      role: each.role,
      provider_type: each.provider_type,
      base_url: each.base_url,
      model_name: each.model_name,
      connector_id: each.connector_id,
      enabled: each.enabled,
      input_price: each.input_price,
      output_price: each.output_price,
    })),
  };
}

/** A notice to give once the save is made: its key and the values of its placeholders. */
export type Done = [MessageKey, Record<string, string>?];

/**
 * A save sent whose outcome is not known: what was sent, against which revision, and in whose name. `again` is false
 * once a resend was refused for the instance's missing key: a reading still naming the revision then ends it unsent.
 * `refused`, once a resend was refused for its CSRF token: that token, when the next try may start (`at`, by the
 * clock), and the wait after that one. An opening of the section for a session with that very token (the section
 * opened again for it, or mounted again) waits out what is left, rather than sending again at once; the mark goes when
 * that try starts.
 */
export interface Unsure {
  user: string;
  workspace: string;
  body: Write;
  revision: string;
  done: Done[];
  again: boolean;
  refused?: { token: string; at: number; wait: number };
}
let unsure: Unsure | null = null;
export const pendingSave = () => unsure;
export const keepSave = (save: Unsure | null) => {
  unsure = save;
};
/**
 * Drops the save and the tests kept unless they are this user's in this workspace: they are theirs only (ADR-042
 * points 5 and 7). A test's answer that comes later, for whoever was signed in before, is not kept.
 */
export const keepOnlyFor = (user: string, workspace: string) => {
  if (unsure && (unsure.user !== user || unsure.workspace !== workspace)) unsure = null;
  owner = { user, workspace };
  probes = probes.filter((probe) => probe.user === user && probe.workspace === workspace);
};

/**
 * A test request sent (ADR-042 point 5): in whose name, the entry and its version, the key and the amount. While its
 * outcome is not known and the entry keeps that version, testing the entry again sends it again as it was, with its key.
 */
export interface SentProbe {
  user: string;
  workspace: string;
  entry: string;
  version: string;
  key: string;
  maxCost: number;
}
/** A sending of it: on its way or answered with nothing sure (`maybe`), queued (its receipt), or not handled (`no`). */
type Queued = { fact: 'queued'; receipt: unknown };
type Sending = { fact: 'maybe' | 'no' } | Queued;
/**
 * The request with what each of its sendings came to, and the latest answer that said none of them is queued
 * (`never`): its outcome, and the last sending made before it came (`upTo`). It says nothing of a sending made after: an
 * entry changed back to the version sent (a 409 before) takes the request then. A 404 is the exception: the entry is
 * deleted and its id never used again, so it holds for every sending, made since too (`upTo` Infinity), and no later
 * answer replaces it. One per entry: a request of another key replaces it, and the answers of the one replaced change
 * nothing.
 */
interface Probe extends SentProbe {
  never: { outcome: Outcome; upTo: number } | null;
  sendings: Map<number, Sending>;
}
/** What the sendings of a request say once one is answered: queued (its receipt), never, `maybe`, or neither (null). */
export type Known = { queued: unknown } | { never: Outcome } | 'maybe' | null;
let probes: Probe[] = [];
let sendings = 0; // the sendings of tests, numbered across the page's sessions
let owner: { user: string; workspace: string } | null = null; // whose session the page has, as keepOnlyFor last said
const mine = (probe: Probe, user: string, workspace: string, entry: string) =>
  probe.user === user && probe.workspace === workspace && probe.entry === entry;
/** Whether an answer that came after the sending numbered `number` was made said it is not queued. */
const covered = (probe: Probe, number: number) => probe.never !== null && number <= probe.never.upTo;
/** Not known, so kept: none of its sendings was queued (a 202), and one may have been, as no answer said otherwise. */
const unknown = (probe: Probe) =>
  ![...probe.sendings.values()].some((one) => one.fact === 'queued') &&
  [...probe.sendings].some(([number, one]) => one.fact === 'maybe' && !covered(probe, number));
/** The test kept for this entry, if its version is still the one sent; one of another version is dropped. */
export const keptProbe = (user: string, workspace: string, entry: Pick<Provider, 'id' | 'version'>) => {
  const found = probes.find((probe) => mine(probe, user, workspace, entry.id));
  if (found && found.version !== entry.version) probes = probes.filter((probe) => probe !== found);
  return found && found.version === entry.version && unknown(found) ? ({ ...found } as SentProbe) : null;
};
/**
 * Records a sending of a test as it goes, its outcome not known until an answer says; gives its number. Nothing is
 * recorded in the name of anyone but whose session the page has.
 */
export const sendProbe = (sent: SentProbe) => {
  const sending = ++sendings;
  if (owner && (owner.user !== sent.user || owner.workspace !== sent.workspace)) return sending;
  let probe = probes.find((each) => mine(each, sent.user, sent.workspace, sent.entry) && each.key === sent.key);
  if (!probe) {
    probe = { ...sent, never: null, sendings: new Map() };
    probes = [...probes.filter((each) => !mine(each, sent.user, sent.workspace, sent.entry)), probe];
  }
  probe.sendings.set(sending, { fact: 'maybe' });
  return sending;
};
/**
 * Records what an answer (`fact`, of `outcome`) said of a sending, and gives what the request's sendings say then: one
 * was queued (a receipt that came whole, if any did: `receipt` is given only then), an answer said none made before
 * this one will be (its outcome), another may have been queued (`maybe`), or none of these (null; also for a request no
 * longer recorded).
 */
export const answerProbe = (key: string, sending: number, outcome: Outcome, fact: Fact, receipt?: unknown): Known => {
  const probe = probes.find((each) => each.key === key && each.sendings.has(sending));
  if (!probe) return null;
  if (fact === 'never' && probe.never?.upTo !== Infinity)
    probe.never = { outcome, upTo: outcome === 'gone' ? Infinity : sendings };
  probe.sendings.set(sending, fact === 'queued' ? { fact, receipt } : { fact: fact === 'maybe' ? 'maybe' : 'no' });
  const queued = [...probe.sendings.values()].filter((each): each is Queued => each.fact === 'queued');
  if (queued.length > 0) return { queued: queued.find((each) => each.receipt !== undefined)?.receipt };
  if (probe.never !== null && covered(probe, sending)) return { never: probe.never.outcome };
  const others = [...probe.sendings].filter(([number]) => number !== sending && !covered(probe, number));
  return others.some(([, each]) => each.fact === 'maybe') ? 'maybe' : null;
};
/** Forgets every test kept, and whose session it was (the page's memory starting over, as in a test). */
export const forgetProbes = () => {
  probes = [];
  owner = null;
};

/**
 * The page's session (its `since`) that a kept save's check found is no longer the browser's: another tab signed in
 * as someone else. Until the page takes the browser's session (a new `since`), the section reads nothing in it.
 */
let outdated: number | null = null;
export const outdatedSession = () => outdated;
export const markOutdated = (since: number | null) => {
  outdated = since;
};

// The answers that say for sure the save was not made (setAISettings' own statuses), and the 503 that comes before
// anything is read or written. Anything else (no answer, a body that never came whole, any other 5xx, a status the
// contract does not list) leaves it unknown.
const REFUSED = new Set([401, 403, 409, 412, 422, 429]);
export const refused = (failure: unknown): failure is ApiFailure =>
  failure instanceof ApiFailure &&
  (REFUSED.has(failure.status) || (failure.status === 503 && failure.code === 'encryption_unavailable'));

/** The notice for a save the server refused for sure, other than 412 (which reads the settings again). */
export function refusal(failure: ApiFailure): MessageKey {
  if (failure.status === 409 && failure.code === 'provider_in_use') return 'settings.models.in_use';
  if (failure.status === 503) return 'settings.models.key_unavailable';
  return 'settings.not_saved';
}
