// The command bar's saves (T001, docs/31 §5, ADR-037). Enter in save mode sends createIngestion with an Idempotency-Key
// of its own and the bar is free at once: each save is a receipt under it, its items followed by getIngestion until
// the ingestion ends. A save keeps the bar's draft as it was (its text, a save command included, and Tab's choice)
// apart from what it sent, and until it has a 202 with a receipt:
// - not saved: not sent (the browser was offline before sending), or refused (a first try's 4xx; a retry's 400, 413 or
//   422, which the same payload always gets). The draft goes back into the bar when the bar is empty (no text, no
//   attachments); else the receipt keeps it, to be put back once the bar is (receipt.restore): before or after another
//   draft, it would change what Enter does with that draft.
// - unknown: anything else once sent (a server error, a connection lost, no answer within SAVE_WAIT_MS, an answer that
//   is no receipt). The receipt keeps the draft and retries what was sent with the same key, which replays the first
//   receipt if that try was written: only while the browser is still signed in as the same user in the same workspace
//   (asked of the server before each retry), in the session that sent it, and within a day of the first try. After
//   that the draft can be put back, for the user to decide.
// - a 401 ends the session (refused on a first try, unknown on a retry).
// The receipts live in this page's memory, for the user and workspace they were made in, not in the home page: they
// are there again after going to another page and back, and after the same user signs in to the same workspace
// again (their drafts to be put back, never retried: another session); another user or workspace drops them, unsent.
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiFailure } from './api.ts';
import { useApi, useSession } from './session.tsx';

/** The contract's IngestionItem (getIngestion), every field. */
export interface IngestionItem {
  id: string;
  status: 'queued' | 'processing' | 'succeeded' | 'duplicate' | 'needs_action' | 'failed' | 'cancelled';
  resource_id: string | null;
  warnings: string[];
  resource_type: 'project' | 'article' | 'website' | 'document' | 'note' | 'image' | 'secret' | null;
  resource_subtype: 'memo' | 'snippet' | 'bookmark' | 'video' | null;
  title: string | null;
}

/** The contract's IngestionStatus. */
export interface IngestionStatus {
  id: string;
  status: 'accepted' | 'processing' | 'completed' | 'partial' | 'failed' | 'cancelled';
  items: IngestionItem[];
  total: number;
}

/** What a save sends: the contract's IngestionRequest, as the command bar fills it. */
export interface Sent {
  input_text: string;
  source_kind: 'manual';
  client: 'web';
  command?: string;
  hints?: Record<string, unknown>;
  options?: Record<string, unknown>;
}

/** What the bar held when Enter saved it: its text as typed (a command included) and the mode Tab chose, if any. */
export interface Draft {
  text: string;
  forced: 'save' | 'search' | 'memo' | null;
}

export type Phase = 'sending' | 'saved' | 'offline' | 'refused' | 'unknown';

export interface Receipt {
  id: number; // the page's own number for it
  draft: Draft;
  sent: Sent; // sent as it is on every try
  key: string; // the Idempotency-Key, the same on every try
  first: number; // when it was first tried (Date.now())
  phase: Phase;
  unsure: boolean; // a try of it has had an unknown outcome: only a 202 or a payload's refusal settles it now
  back: boolean; // its draft is back in the bar
  session: number; // the session it was made in: retried only in that one
  deadline: number; // when its items stop being followed (Date.now())
  foreign: boolean; // the browser is signed in as someone else now: never retried
  ingestion: string | null; // its ingestion, once saved
  status: IngestionStatus | null; // getIngestion's latest answer, once saved
}

export const RECEIPTS_KEPT = 12; // the saves kept, the latest first; the rows shown are cut to as many (Receipts.tsx)
export const RETRY_FOR_MS = 24 * 60 * 60 * 1000;
export const SAVE_WAIT_MS = 30_000; // a save with no answer by then, its body included, is unknown
const REFUSED = new Set([400, 413, 422]); // the same payload is refused again: it was not, and will not be, written
const ENDED = new Set(['completed', 'partial', 'failed', 'cancelled']);
// getIngestion: at once, then each second for ten seconds, then every three, for ten minutes at most.
export const POLL_FIRST_MS = 1000;
export const POLL_LATER_MS = 3000;
export const POLL_FOR_MS = 10 * 60 * 1000;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

let numbered = 0; // receipts are numbered across the page's sessions, so kept ones never meet another's number
/** The receipts of this page, for the user and workspace they belong to; a change of either empties it. */
const store = { owner: '', receipts: [] as Receipt[], changed: new Set<() => void>() };
function change(next: Receipt[]) {
  store.receipts = next;
  for (const listener of store.changed) listener();
}

export const firstLine = (text: string) =>
  text
    .split(/\r\n|[\n\r]/)
    .find((line) => line.trim() !== '')
    ?.trim() ?? '';

/** A new Idempotency-Key: 32 hex digits, random, within the contract's length. */
function newKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

/** The contract's IngestionReceipt, or null for anything else (an answer that says nothing of a save). */
function receiptOf(answer: unknown): string | null {
  const given = typeof answer === 'object' && answer !== null ? (answer as Record<string, unknown>) : {};
  const id = given.ingestion_id;
  return typeof id === 'string' &&
    UUID.test(id) &&
    typeof given.job_id === 'string' &&
    UUID.test(given.job_id) &&
    given.status === 'accepted' &&
    typeof given.status_url === 'string'
    ? id
    : null;
}

export interface Receipts {
  receipts: Receipt[];
  save: (draft: Draft, sent: Sent) => void;
  retry: (id: number) => void;
  retryable: (receipt: Receipt) => boolean;
  restorable: (receipt: Receipt) => boolean;
  restore: (id: number) => void;
  clear: () => void;
}

/**
 * The receipts of this page, for `owner` (the user's id and workspace). `putBack` puts a draft into the bar when the
 * bar is empty (no text, no attachments), and says whether it did.
 */
export function useReceipts(owner: string, putBack: (draft: Draft) => boolean): Receipts {
  const call = useApi();
  const { current } = useSession();
  if (store.owner !== owner) {
    store.owner = owner; // another user or workspace (or none): what was kept is dropped, unsent
    store.receipts = [];
  }
  const [, redraw] = useState(0);
  const receipts = store.receipts;
  const live = useRef(true); // the page is still here: polling is stopped when it goes, and resumed when it is back
  const timers = useRef(new Map<number, ReturnType<typeof setTimeout>>());
  const reads = useRef(new Map<number, AbortController>());
  const putBackRef = useRef(putBack);
  putBackRef.current = putBack;

  const update = useCallback((id: number, change_: (r: Receipt) => Partial<Receipt>) => {
    change(store.receipts.map((r) => (r.id === id ? { ...r, ...change_(r) } : r)));
  }, []);
  const shown = (id: number) => store.receipts.some((r) => r.id === id);

  const stop = useCallback((id: number) => {
    clearTimeout(timers.current.get(id));
    timers.current.delete(id);
    reads.current.get(id)?.abort();
    reads.current.delete(id);
  }, []);

  const follow = useCallback(
    (id: number, ingestion: string, wait: number) => {
      const going = () => {
        const receipt = store.receipts.find((r) => r.id === id);
        return live.current && receipt !== undefined && Date.now() < receipt.deadline;
      };
      const again = () => {
        const receipt = store.receipts.find((r) => r.id === id);
        if (!receipt || !going()) return;
        const early = Date.now() < receipt.deadline - POLL_FOR_MS + 10 * POLL_FIRST_MS;
        follow(id, ingestion, early ? POLL_FIRST_MS : POLL_LATER_MS);
      };
      const timer = setTimeout(() => {
        timers.current.delete(id);
        if (!going()) return;
        const read = new AbortController();
        reads.current.set(id, read);
        call<IngestionStatus>('GET', `/ingestions/${ingestion}`, undefined, { signal: read.signal }).then(
          (status) => {
            reads.current.delete(id); // a late answer for a receipt cleared meanwhile changes nothing: it is gone
            update(id, () => ({ status }));
            if (!ENDED.has(status.status)) again();
          },
          () => {
            reads.current.delete(id);
            if (!read.signal.aborted) again(); // no answer this time: the receipt shows what it last knew
          },
        );
      }, wait);
      timers.current.set(id, timer);
    },
    [call, update],
  );

  useEffect(() => {
    live.current = true;
    const listener = () => redraw((n) => n + 1);
    store.changed.add(listener);
    // Back on the page: the saves still being processed are followed again; the latest draft that was not saved and
    // is not back goes into the bar if it is empty (an unknown one stays in its receipt: Enter would save it again).
    for (const receipt of store.receipts) {
      const ingestion = receipt.status?.id ?? receipt.ingestion;
      if (receipt.phase === 'saved' && ingestion && !ENDED.has(receipt.status?.status ?? 'accepted'))
        follow(receipt.id, ingestion, 0);
    }
    const waiting = store.receipts.find((r) => !r.back && (r.phase === 'offline' || r.phase === 'refused'));
    if (waiting && putBackRef.current(waiting.draft)) update(waiting.id, () => ({ back: true }));
    const pending = timers.current;
    const inFlight = reads.current;
    return () => {
      live.current = false;
      store.changed.delete(listener);
      for (const timer of pending.values()) clearTimeout(timer);
      for (const read of inFlight.values()) read.abort();
      pending.clear();
      inFlight.clear();
    };
  }, [follow, update]);

  const send = useCallback(
    (receipt: Receipt) => {
      const { id, draft, sent, key, unsure } = receipt;
      update(id, () => ({ phase: 'sending' }));
      if (!unsure && typeof navigator !== 'undefined' && navigator.onLine === false) {
        update(id, () => ({ phase: 'offline', back: putBackRef.current(draft) })); // not sent: nothing was written
        return;
      }
      const wait = new AbortController();
      const timer = setTimeout(() => wait.abort(), SAVE_WAIT_MS);
      call<unknown>('POST', '/ingestions', sent, { headers: { 'Idempotency-Key': key }, signal: wait.signal })
        .then(
          (answer) => {
            const ingestion = receiptOf(answer);
            if (ingestion === null) {
              update(id, () => ({ phase: 'unknown', unsure: true }));
              return;
            }
            update(id, () => ({ phase: 'saved', unsure: false, ingestion, deadline: Date.now() + POLL_FOR_MS }));
            if (shown(id)) follow(id, ingestion, 0); // not once it is cleared or evicted
          },
          (failure: unknown) => {
            const status = failure instanceof ApiFailure ? failure.status : -1;
            if (status === 401) {
              // the session ended (a first try was not written); the page goes, the receipt stays in the store
              update(id, () => ({ phase: unsure ? 'unknown' : 'refused', unsure }));
            } else if (unsure ? REFUSED.has(status) : status >= 400 && status < 500) {
              update(id, () => ({ phase: 'refused', unsure: false, back: live.current && putBackRef.current(draft) }));
            } else {
              update(id, () => ({ phase: 'unknown', unsure: true }));
            }
          },
        )
        .finally(() => clearTimeout(timer));
    },
    [call, update, follow],
  );

  const save = useCallback(
    (draft: Draft, sent: Sent) => {
      numbered += 1;
      const receipt: Receipt = {
        id: numbered,
        draft,
        sent,
        key: newKey(),
        first: Date.now(),
        phase: 'sending',
        unsure: false,
        back: false,
        session: current(),
        deadline: 0,
        ingestion: null,
        foreign: false,
        status: null,
      };
      const next = [receipt, ...store.receipts];
      for (const gone of next.slice(RECEIPTS_KEPT)) stop(gone.id);
      change(next.slice(0, RECEIPTS_KEPT));
      send(receipt);
    },
    [send, stop, current],
  );

  const retryable = useCallback(
    (receipt: Receipt) =>
      receipt.phase === 'unknown' &&
      receipt.session === current() &&
      !receipt.foreign &&
      Date.now() - receipt.first < RETRY_FOR_MS,
    [current],
  );
  const restorable = useCallback(
    (receipt: Receipt) =>
      !receipt.back &&
      (receipt.phase === 'offline' ||
        receipt.phase === 'refused' ||
        (receipt.phase === 'unknown' && !retryable(receipt))),
    [retryable],
  );
  // A retry that runs out redraws its receipt then, whatever else happens on the page.
  useEffect(() => {
    const ends = receipts.filter(retryable).map((r) => r.first + RETRY_FOR_MS - Date.now());
    if (ends.length === 0) return;
    const timer = setTimeout(() => redraw((n) => n + 1), Math.max(0, Math.min(...ends)) + 1);
    return () => clearTimeout(timer);
  }, [receipts, retryable]);

  const retry = useCallback(
    (id: number) => {
      const receipt = store.receipts.find((r) => r.id === id);
      if (!receipt || !retryable(receipt)) return;
      // Only as the same user in the same workspace: another tab may have signed in as someone else meanwhile.
      call<{ id?: unknown; workspace_id?: unknown }>('GET', '/auth/me').then(
        (me) => {
          if (`${String(me.id)}:${String(me.workspace_id)}` === owner) send(receipt);
          else update(id, () => ({ foreign: true }));
        },
        () => {}, // not asked: nothing sent (a 401 ends the session, and the receipt stays in the store)
      );
    },
    [retryable, call, owner, send, update],
  );
  const restore = useCallback(
    (id: number) => {
      const receipt = store.receipts.find((r) => r.id === id);
      if (receipt && restorable(receipt) && putBackRef.current(receipt.draft)) update(id, () => ({ back: true }));
    },
    [restorable, update],
  );
  const clear = useCallback(() => {
    for (const receipt of store.receipts) stop(receipt.id);
    change([]);
  }, [stop]);

  return { receipts, save, retry, retryable, restorable, restore, clear };
}
