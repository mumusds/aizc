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
// Their items are followed by the page too, whichever page shows, until each ingestion ends or ten minutes pass.
// A receipt not settled (sending, unknown, or not saved with its draft not back in the bar) is never pushed out by
// newer ones: only the settled ones beyond twelve are.
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiFailure } from './api.ts';
import { type Call, useApi, useSession } from './session.tsx';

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
  visit: number; // the home page's visit it was made in
  draft: Draft;
  label: string; // the row's title until the server gives one: the draft's first line that is not blank
  sent: Sent; // sent as it is on every try
  key: string; // the Idempotency-Key, the same on every try
  first: number; // when it was first tried (Date.now())
  phase: Phase;
  unsure: boolean; // a try of it has had an unknown outcome: only a 202 or a payload's refusal settles it now
  back: boolean; // its draft is back in the bar
  session: number; // the session it was made in: retried only in that one
  deadline: number; // when its items stop being followed (Date.now())
  ingestion: string | null; // its ingestion, once saved
  status: IngestionStatus | null; // getIngestion's latest answer, once saved
}

export const RECEIPTS_KEPT = 12; // the saves kept, the latest first; the rows shown are cut to as many (Receipts.tsx)
export const RETRY_FOR_MS = 24 * 60 * 60 * 1000;
export const SAVE_WAIT_MS = 30_000; // a save with no answer by then, its body included, is unknown
export const READ_WAIT_MS = 10_000; // a status read with no answer by then is given up, and asked again
export const CHECK_AGAIN_MS = 5000; // whose session it is, asked again after a check that got no answer
const REFUSED = new Set([400, 413, 422]); // the same payload is refused again: it was not, and will not be, written
const ENDED = new Set(['completed', 'partial', 'failed', 'cancelled']);
// getIngestion: at once, then each second for ten seconds, then every three, for ten minutes at most.
export const POLL_FIRST_MS = 1000;
export const POLL_LATER_MS = 3000;
export const POLL_FOR_MS = 10 * 60 * 1000;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

let numbered = 0; // receipts are numbered across the page's sessions, so kept ones never meet another's number

/** The receipts of this page, for the user and workspace they belong to; a change of either empties it. */
const store = {
  owner: '',
  receipts: [] as Receipt[],
  changed: new Set<() => void>(),
  call: null as Call | null, // the latest, to follow items with whichever page shows
  putBack: null as ((receipt: Receipt) => boolean) | null, // the home page's bar, while it shows
  dropBar: null as (() => void) | null, // empties the home page's bar, while it shows
  visits: 0, // the home page's visits, numbered: a receipt made in this visit shows before the check
  verified: null as number | null, // the session the server last said these receipts belong to
  current: null as (() => number) | null, // the page's session, to tie each status read to the one it was made in
  timers: new Map<number, { timer: ReturnType<typeof setTimeout>; session: number }>(),
  reads: new Map<number, { read: AbortController; session: number }>(),
};

function change(next: Receipt[]) {
  store.receipts = next;
  for (const listener of store.changed) listener();
}
const find = (id: number) => store.receipts.find((r) => r.id === id);
function update(id: number, edit: (r: Receipt) => Partial<Receipt>) {
  change(store.receipts.map((r) => (r.id === id ? { ...r, ...edit(r) } : r)));
}
function stop(id: number) {
  clearTimeout(store.timers.get(id)?.timer);
  store.timers.delete(id);
  store.reads.get(id)?.read.abort();
  store.reads.delete(id);
}
function forget() {
  for (const id of [...store.timers.keys(), ...store.reads.keys()]) stop(id);
  change([]);
}
/** Following stops while no one is signed in (a 401): the same user and workspace signing in again resumes it. */
function resume() {
  const session = store.current?.();
  for (const receipt of store.receipts) {
    const ingestion = receipt.ingestion;
    // a read or a timer of an earlier session: its answer, or its turn, is not this one's
    const reading = store.reads.get(receipt.id) ?? store.timers.get(receipt.id);
    if (reading && reading.session !== session) stop(receipt.id);
    const going = store.timers.has(receipt.id) || store.reads.has(receipt.id);
    const ended = receipt.status !== null && ENDED.has(receipt.status.status);
    if (receipt.phase === 'saved' && ingestion && !going && !ended && Date.now() < receipt.deadline) {
      follow(receipt.id, ingestion, 0);
    }
  }
}
/** Not settled: its outcome or its draft still waits for the user. */
export const unsettled = (r: Receipt) =>
  r.phase === 'sending' || ((r.phase === 'unknown' || r.phase === 'offline' || r.phase === 'refused') && !r.back);

/** Follows a saved receipt's items: at once, then each second for ten seconds, then every three, until it ends. */
function follow(id: number, ingestion: string, wait: number, session = store.current?.() ?? -1) {
  clearTimeout(store.timers.get(id)?.timer); // one timer for a receipt at a time
  const timer = setTimeout(() => {
    store.timers.delete(id);
    const receipt = find(id);
    if (!receipt || Date.now() >= receipt.deadline || !store.call) return;
    // the session it was following in has ended (a 401 anywhere, a sign-out): nothing is asked until the same user is
    // back in the same workspace, when the home page resumes it
    if (store.current?.() !== session) return;
    const read = new AbortController();
    const mine = () => store.reads.get(id)?.read === read; // not cleared, nor stopped for an earlier session
    store.reads.set(id, { read, session });
    const limit = setTimeout(() => read.abort(), Math.min(READ_WAIT_MS, receipt.deadline - Date.now()));
    const again = () => {
      const now = find(id);
      if (!now || Date.now() >= now.deadline) return; // cleared, pushed out, or past its ten minutes
      follow(
        id,
        ingestion,
        Date.now() < now.deadline - POLL_FOR_MS + 10 * POLL_FIRST_MS ? POLL_FIRST_MS : POLL_LATER_MS,
        session,
      );
    };
    store
      .call<IngestionStatus>('GET', `/ingestions/${ingestion}`, undefined, { signal: read.signal })
      .then(
        (status) => {
          if (!mine() || !find(id)) return; // a late answer for a receipt cleared, or of an earlier session
          store.reads.delete(id);
          update(id, () => ({ status }));
          if (!ENDED.has(status.status)) again();
        },
        (failure: unknown) => {
          if (!mine()) return;
          store.reads.delete(id);
          // the session ended: following stops until the same user signs in again (resume); else, ask again
          if (!(failure instanceof ApiFailure && failure.status === 401)) again();
        },
      )
      .finally(() => clearTimeout(limit));
  }, wait);
  store.timers.set(id, { timer, session });
}

/** Drops this page's receipts and stops following them (a page's memory between tests, which share the module). */
export function forgetReceipts() {
  forget();
  store.owner = '';
  store.verified = null;
}

/** A draft that left the page still in the bar, as it was put back: its receipt offers it again. */
export function reopen(id: number) {
  update(id, () => ({ back: false }));
}

/** The home page says how to empty its bar when another account's browser is found. */
export function setDropBar(drop: (() => void) | null) {
  store.dropBar = drop;
}

/** The first line that is not blank, read only as far as it, once over (a draft may be 2 MiB). */
export function firstLine(text: string): string {
  const at = text.search(/\S/);
  if (at < 0) return '';
  const start = Math.max(text.lastIndexOf('\n', at), text.lastIndexOf('\r', at)) + 1;
  const ends = [text.indexOf('\n', at), text.indexOf('\r', at)].filter((i) => i >= 0);
  return text.slice(start, ends.length ? Math.min(...ends) : text.length).trim();
}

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
export function useReceipts(owner: string, putBack: (receipt: Receipt) => boolean): Receipts {
  const call = useApi();
  const { session, current, recheck } = useSession();
  const token = session.state === 'in' ? session.user.csrf_token : ''; // this page's session, as the server knows it
  store.call = call;
  store.current = current;
  if (store.owner !== owner) {
    forget(); // another user or workspace (or none): what was kept is dropped, unsent
    store.owner = owner;
    store.verified = null;
  }
  const [drawn, redraw] = useState(0);
  const [visit] = useState(() => (store.visits += 1));
  // What this page kept from before this visit is shown only once the server says it is still this user's session:
  // another tab may have signed in as someone else, or as the same user again, without this page knowing. What is made
  // in this visit shows at once.
  const [checked, setChecked] = useState(() => store.receipts.length === 0);
  const checkedNow = useRef(checked);
  const receipts = store.receipts;
  const putBackRef = useRef(putBack);
  putBackRef.current = putBack;

  useEffect(() => {
    const listener = () => redraw((n) => n + 1);
    store.changed.add(listener);
    // before the check, only a receipt made in this visit may fill the bar: an earlier one may be another account's
    store.putBack = (receipt) => (checkedNow.current || receipt.visit === visit) && putBackRef.current(receipt);
    let live = true;
    let again: ReturnType<typeof setTimeout> | undefined;
    let asking: AbortController | undefined;
    const show = () => {
      checkedNow.current = true;
      setChecked(true);
      store.verified = current();
      // the latest draft from before that was not saved goes into the bar if it is empty (an unknown one stays in its
      // receipt: Enter would save it again)
      const waiting = store.receipts.find((r) => !r.back && (r.phase === 'offline' || r.phase === 'refused'));
      if (waiting && putBackRef.current(waiting)) update(waiting.id, () => ({ back: true }));
      resume();
    };
    const check = () => {
      const from = current();
      // an answer within CHECK_AGAIN_MS, or the question is given up and asked again
      asking = new AbortController();
      const given = asking;
      const limit = setTimeout(() => given.abort(), CHECK_AGAIN_MS);
      call<{ id?: unknown; workspace_id?: unknown; csrf_token?: unknown }>('GET', '/auth/me', undefined, {
        signal: given.signal,
      })
        .then(
          (me) => {
            if (!live || current() !== from) return;
            if (`${String(me.id)}:${String(me.workspace_id)}` !== owner) {
              forget(); // someone else's browser now: this account's receipts go, unseen
              void recheck(from);
            } else if (me.csrf_token !== token) {
              // the same user, another session: its receipts are retried no more (their drafts can come back) once the
              // page has caught up
              change(store.receipts.map((r) => (r.session === from ? { ...r, session: -1 } : r)));
              void recheck(from);
            } else show();
          },
          (failure: unknown) => {
            // not answered (offline, a server error, no answer in time): asked again, what was kept staying out of sight
            // till then; a 401 ends the session
            if (!live || (failure instanceof ApiFailure && failure.status === 401)) return;
            again = setTimeout(check, given.signal.aborted ? 0 : CHECK_AGAIN_MS);
          },
        )
        .finally(() => clearTimeout(limit));
    };
    if (store.receipts.length === 0) show();
    else check();
    return () => {
      live = false;
      clearTimeout(again);
      asking?.abort();
      store.changed.delete(listener);
      store.putBack = null;
    };
  }, []);

  const send = useCallback(
    (receipt: Receipt) => {
      const { id, sent, key, unsure } = receipt;
      // asked before its receipt changes, not inside the change: filling the bar may change another receipt (the one
      // whose draft the bar held before is offered again). Only while its receipt is still kept: one cleared, or dropped
      // with another account's, puts nothing back.
      const putBackNow = () => {
        const kept = find(id);
        return kept !== undefined && (store.putBack?.(kept) ?? false);
      };
      update(id, () => ({ phase: 'sending' }));
      if (!unsure && typeof navigator !== 'undefined' && navigator.onLine === false) {
        const back = putBackNow();
        update(id, () => ({ phase: 'offline', back })); // not sent: nothing was written
        return;
      }
      const wait = new AbortController();
      const timer = setTimeout(() => wait.abort(), SAVE_WAIT_MS);
      call<unknown>('POST', '/ingestions', sent, {
        headers: { 'Idempotency-Key': key },
        signal: wait.signal,
        status: 202, // createIngestion's one yes: any other is no receipt of a save
      })
        .then(
          (answer) => {
            const ingestion = receiptOf(answer);
            if (ingestion === null) {
              update(id, () => ({ phase: 'unknown', unsure: true }));
              return;
            }
            update(id, () => ({ phase: 'saved', unsure: false, ingestion, deadline: Date.now() + POLL_FOR_MS }));
            // followed now if it is still the session that sent it, or one the server has said these receipts belong
            // to (not once it is cleared); else once it has (resume, after the check)
            const now = store.current?.();
            if (find(id) && (receipt.session === now || store.verified === now)) follow(id, ingestion, 0);
          },
          (failure: unknown) => {
            const status = failure instanceof ApiFailure ? failure.status : -1;
            if (status === 401) {
              // the session ended (a first try was not written); the page goes, the receipt stays in the store
              // (a late one, after the same user signed in again, goes back into the bar if it is empty)
              const back = !unsure && putBackNow();
              update(id, () => ({ phase: unsure ? 'unknown' : 'refused', unsure, back }));
            } else if (unsure ? REFUSED.has(status) : status >= 400 && status < 500) {
              const back = putBackNow();
              update(id, () => ({ phase: 'refused', unsure: false, back }));
            } else {
              update(id, () => ({ phase: 'unknown', unsure: true }));
            }
          },
        )
        .finally(() => clearTimeout(timer));
    },
    [call],
  );

  const save = useCallback(
    (draft: Draft, sent: Sent) => {
      numbered += 1;
      const receipt: Receipt = {
        id: numbered,
        visit,
        draft,
        label: firstLine(draft.text) || '…',
        sent,
        key: newKey(),
        first: Date.now(),
        phase: 'sending',
        unsure: false,
        back: false,
        session: current(),
        deadline: 0,
        ingestion: null,
        status: null,
      };
      // the latest twelve, and every one not settled however far back (its draft or its outcome waits)
      const next = [receipt, ...store.receipts];
      const kept = next.filter((r, i) => i < RECEIPTS_KEPT || unsettled(r));
      for (const gone of next) if (!kept.includes(gone)) stop(gone.id);
      change(kept);
      send(receipt);
    },
    [send, current],
  );

  const retryable = useCallback(
    (receipt: Receipt) =>
      receipt.phase === 'unknown' && receipt.session === current() && Date.now() - receipt.first < RETRY_FOR_MS,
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
  // A retry that runs out redraws its receipt then, whatever else happens on the page; the next one is timed after.
  useEffect(() => {
    const ends = receipts.filter(retryable).map((r) => r.first + RETRY_FOR_MS - Date.now());
    if (ends.length === 0) return;
    const timer = setTimeout(() => redraw((n) => n + 1), Math.max(0, Math.min(...ends)) + 1);
    return () => clearTimeout(timer);
  }, [receipts, retryable, drawn]);

  const retry = useCallback(
    (id: number) => {
      const receipt = find(id);
      if (!receipt || !retryable(receipt)) return;
      const from = current();
      // Only in this same session, as the server knows it: another tab may have signed in as someone else meanwhile,
      // or as the same user again (a new session, its own token).
      call<{ id?: unknown; workspace_id?: unknown; csrf_token?: unknown }>('GET', '/auth/me').then(
        (me) => {
          if (current() !== from || store.owner !== owner) return; // the page has moved on since it asked
          if (`${String(me.id)}:${String(me.workspace_id)}` !== owner) {
            // someone else's browser now: this account's receipts, drafts and bar go at once (shown or kept for another
            // page), and the page catches up
            forget();
            store.dropBar?.();
            void recheck(from);
            return;
          }
          if (me.csrf_token !== token) {
            // the same user, another session: this session's unknown receipts are retried no more, at once (their
            // drafts can be put back), whether or not the page manages to catch up now
            change(store.receipts.map((r) => (r.session === from ? { ...r, session: -1 } : r)));
            void recheck(from);
            return;
          }
          const now = find(id); // as it is now, still in its day
          if (now && retryable(now)) send(now);
        },
        () => {}, // not asked: nothing sent (a 401 ends the session, and the receipt stays in the store)
      );
    },
    [retryable, current, call, owner, token, recheck, send],
  );
  const restore = useCallback(
    (id: number) => {
      const receipt = find(id);
      if (receipt && restorable(receipt) && putBackRef.current(receipt)) update(id, () => ({ back: true }));
    },
    [restorable],
  );
  const clear = useCallback(() => forget(), []);

  return {
    receipts: checked ? receipts : receipts.filter((r) => r.visit === visit),
    save,
    retry,
    retryable,
    restorable,
    restore,
    clear,
  };
}
