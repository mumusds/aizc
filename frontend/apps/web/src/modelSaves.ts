// How Settings → Models saves (ADR-042 point 7): every change is one whole setAISettings, built from the settings last
// read, with If-Match naming the revision read. A save whose outcome is not known is kept here, in the page's memory,
// with the user and the workspace it was sent for, until a reading of the settings settles it.
import { ApiFailure } from './api.ts';
import type { MessageKey } from './i18n.ts';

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
 * A test sent whose outcome is not known (ADR-042 point 5): its key, amount and the entry's version, in whose name, and
 * the number of its latest sending. Kept from its sending until an answer settles it (probes.ts settles); while the
 * entry keeps that version, testing it again sends the same request again, with its key. One per entry: the latest.
 */
export interface UnsureProbe {
  user: string;
  workspace: string;
  entry: string;
  version: string;
  key: string;
  maxCost: number;
  sending: number;
}
let probes: UnsureProbe[] = [];
let sendings = 0; // the sendings of tests, numbered across the page's sessions
let owner: { user: string; workspace: string } | null = null; // whose session the page has, as keepOnlyFor last said
let queued = new Set<string>(); // the keys of tests a 202 answered: their request was queued
const mine = (probe: UnsureProbe, user: string, workspace: string, entry: string) =>
  probe.user === user && probe.workspace === workspace && probe.entry === entry;
/** The test kept for this entry, if its version is still the one sent; one of another version is dropped. */
export const keptProbe = (user: string, workspace: string, entry: Pick<Provider, 'id' | 'version'>) => {
  const found = probes.find((probe) => mine(probe, user, workspace, entry.id));
  if (found && found.version !== entry.version) probes = probes.filter((probe) => probe !== found);
  return found && found.version === entry.version ? found : null;
};
/** Whether an earlier sending of the test sent with `key` may have been queued: it is kept, or a 202 answered it. */
export const mayBeQueued = (key: string) => queued.has(key) || probes.some((probe) => probe.key === key);
/** Keeps a test as it is sent; gives the number of this sending. */
export const keepProbe = (probe: Omit<UnsureProbe, 'sending'>) => {
  const sending = ++sendings;
  if (owner && (owner.user !== probe.user || owner.workspace !== probe.workspace)) return sending;
  probes = [...probes.filter((each) => !mine(each, probe.user, probe.workspace, probe.entry)), { ...probe, sending }];
  return sending;
};
/** Drops the test sent with `key`; given `sending`, only if no later sending of it was made since. */
export const dropProbe = (key: string, sending?: number) => {
  probes = probes.filter((probe) => probe.key !== key || (sending !== undefined && probe.sending !== sending));
};
/** Drops the test sent with `key`: a 202 answered it, so its request was queued. */
export const queuedProbe = (key: string) => {
  queued.add(key);
  dropProbe(key);
};
/** Forgets every test kept, and whose session it was (the page's memory starting over, as in a test). */
export const forgetProbes = () => {
  probes = [];
  owner = null;
  queued = new Set();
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
