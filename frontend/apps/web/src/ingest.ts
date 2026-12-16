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
// Their items are followed by the page too, whichever page shows, until each ingestion ends or an hour passes (a fetch's
// retries wait up to an hour, ADR-053).
// A receipt not settled (sending, unknown, or not saved with its draft not back in the bar) is never pushed out by
// newer ones: only the settled ones beyond twelve are.
// A save that ended with items it did not make has one remedy at a time (ADR-040): its job's retry (retryJob) when the
// job failed for good with attempts left, within a day and in the same account and workspace; else its draft put back
// into the bar, to be changed and saved anew (an item failed for its own data, the attempts spent, or the day over).
// After a retry, whatever its answer, the save is read and followed again; one still in progress when its hour is over
// is read and followed again when the home page shows again.
// An item whose page was not to be had (FETCH_BLOCKED: its link saved, ADR-050) has remedies of its own (ADR-053): its
// page fetched again (refreshResource), in the session that saved it, until the server says there is nothing more to
// fetch; or its link kept as it is, on this receipt only (nothing is sent). A save whose only items not made are such
// does not wait for the user, and its draft is not offered back (Receipts.tsx: only failed items wait, and the remedy
// is on the first of them): its links are saved.
import { useCallback, useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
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
  tags: string[] | null; // its resource's user tags; null before it has one, and for a token (ADR-044)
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
  job: string | null; // its job (the 202's job_id), once saved
  jobState: JobState | null; // getJob's latest answer, read once the save ended failed
  retrying: boolean; // its job's retry asked, not answered yet
  // After a retry, read before any remedy (ADR-040): 'job', its job and then its save (the retry refused or not
  // answered); 'save', its save (queued again). A save read begun at 'save' ends it.
  recheck: 'job' | 'save' | null;
  // Of its items whose page was not to be had (ADR-053): those asked to be fetched again, each until a status read
  // begun after the answer lands (`after`: the reads begun by the answer; null till it comes), and while the click
  // waits for its session check (`asking`: the click's number; a read that finds the item no longer blocked spends
  // it); those the server said have nothing more to fetch (409, 404); those the user kept as their link.
  refreshing: { item: string; after: number | null; asking?: number }[];
  refused: string[];
  linkOnly: string[];
}

/** What getJob says of a save's job that the receipt needs. */
export interface JobState {
  state: string;
  attempt: number;
}

export const RECEIPTS_KEPT = 12; // the saves kept, the latest first; the rows shown are cut to as many (Receipts.tsx)
export const RETRY_FOR_MS = 24 * 60 * 60 * 1000;
export const SAVE_WAIT_MS = 30_000; // a save with no answer by then, its body included, is unknown
export const READ_WAIT_MS = 10_000; // a status read with no answer by then is given up, and asked again
export const CHECK_AGAIN_MS = 5000; // whose session it is, asked again after a check that got no answer
const REFUSED = new Set([400, 413, 422]); // the same payload is refused again: it was not, and will not be, written
const ENDED = new Set(['completed', 'partial', 'failed', 'cancelled']);
// getIngestion: at once, then each second for ten seconds, every three for ten minutes, then every thirty, for an hour
// at most (ADR-053).
export const POLL_FIRST_MS = 1000;
export const POLL_LATER_MS = 3000;
export const POLL_SLOW_MS = 30_000;
export const POLL_FAST_FOR_MS = 10 * 60 * 1000;
export const POLL_FOR_MS = 60 * 60 * 1000;
export const ATTEMPTS_MAX = 12; // a job's attempts in all, its user's retries included (ADR-040)
const AGAIN = new Set(['queued', 'retry_wait', 'running']); // a job queued again (by a retry from elsewhere)
// getJob's 404, not a job state: the job's row was cleared after its retention (docs/16); only saving again is left
const GONE = 'gone';
const OWN_FAILURE = 'ITEM_FAILED'; // an item that failed for its own data, not for its job's failure (ADR-040)
const FETCH_BLOCKED = 'FETCH_BLOCKED'; // an article whose page was not to be had: its link saved (ADR-050)
/** An item whose page was not to be had: made, its link saved, its page wanted (ADR-053). */
export const blocked = (item: IngestionItem) => item.status === 'needs_action' && item.warnings.includes(FETCH_BLOCKED);
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

let numbered = 0; // receipts are numbered across the page's sessions, so kept ones never meet another's number
let clicks = 0; // the clicks of "retry" on a blocked item (ADR-053), numbered: a spent one sends nothing
let begun = 0; // status reads are numbered as they begin: a later one's answer is as new as an earlier one's, or newer

/** The receipts of this page, for the user and workspace they belong to; a change of either empties it. */
const store = {
  owner: '',
  receipts: [] as Receipt[],
  changed: new Set<() => void>(),
  call: null as Call | null, // the latest, to follow items with whichever page shows
  putBack: null as ((receipt: Receipt) => boolean) | null, // the home page's bar, while it shows
  dropBar: null as (() => void) | null, // empties the home page's bar, while it shows
  // runs `go` once the server says the browser is still this session's (inThisSession), while the home page shows
  confirm: null as ((go: () => void, not: (unanswered: boolean) => void) => void) | null,
  visits: 0, // the home page's visits, numbered: a receipt made in this visit shows before the check
  verified: null as number | null, // the session the server last said these receipts belong to
  // in the browser's back-forward cache, or back from it and its session not checked since (ADR-053 point 6): nothing
  // is read, a late answer included (R8-02); the check, once answered, resumes what is followed
  held: false,
  current: null as (() => number) | null, // the page's session, to tie each status read to the one it was made in
  timers: new Map<number, { timer: ReturnType<typeof setTimeout>; session: number }>(),
  reads: new Map<number, { read: AbortController; session: number }>(),
  // each resource's user tags on the receipts, as the latest-begun status read that gave them has them (share); kept
  // until the receipts go (forget), even for a resource no receipt shows now: a read begun before may still answer
  tags: new Map<string, { begun: number; tags: string[] }>(),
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
  store.tags.clear();
  change([]);
}
/**
 * When the home page shows: following stops while no one is signed in (a 401), and the same user and workspace signing
 * in again resumes it; a save still in progress, or one with an item fetched again and not read since, is followed an
 * hour from now, read at once and each second at first (ADR-053 point 6), and a failed save's job is read if it is not
 * known (ADR-040).
 */
function resume() {
  const session = store.current?.() ?? -1;
  for (const receipt of store.receipts) {
    const ingestion = receipt.ingestion;
    // a read or a timer of an earlier session: its answer, or its turn, is not this one's
    const reading = store.reads.get(receipt.id) ?? store.timers.get(receipt.id);
    if (reading && reading.session !== session) stop(receipt.id);
    if (receipt.phase !== 'saved' || !ingestion) continue;
    if (receipt.recheck) {
      // after a retry, what was read of it before may be old by now: its job, then its save, read afresh first
      stop(receipt.id);
      update(receipt.id, () => ({ recheck: 'job', deadline: Math.max(receipt.deadline, Date.now() + POLL_FOR_MS) }));
      readJob(receipt.id, session);
      continue;
    }
    const ended = receipt.status !== null && ENDED.has(receipt.status.status);
    // in progress, or failed while its job runs again (or what was read of it is older than its job's end)
    const failedButQueued = receipt.status?.status === 'failed' && AGAIN.has(receipt.jobState?.state ?? '');
    // an item fetched again (ADR-053) whose save was not read since the answer (the session ended, or its hour did):
    // what was read of it is from before, and the item has no remedy till it is read
    const refetched = receipt.refreshing.some((x) => x.after !== null);
    const goingOn = !ended || failedButQueued || stale(receipt) || refetched;
    const unread = receipt.status?.status === 'failed' && receipt.jobState === null; // its job not known yet
    if (goingOn) {
      // an hour from now, its reads timed from now: a read of this session on its way goes on, and the next one is
      // timed so; else it is read at once (follow replaces a timer still to come)
      update(receipt.id, () => ({ deadline: Date.now() + POLL_FOR_MS }));
      if (!store.reads.has(receipt.id)) follow(receipt.id, ingestion, 0);
    } else if (unread) {
      // an hour more from now for one past it, a read or a timer of this session still to come included (it goes on
      // then); its job, if read now and queued again, is followed
      if (Date.now() >= receipt.deadline) update(receipt.id, () => ({ deadline: Date.now() + POLL_FOR_MS }));
      if (!store.timers.has(receipt.id) && !store.reads.has(receipt.id)) readJob(receipt.id, session);
    }
  }
}
/**
 * Not settled: its outcome or its draft still waits for the user; so does a saved one still in progress (it may yet
 * fail), or one that did not make all its items, its draft not back in the bar (ADR-040). A partial one whose items not
 * made are all pages not to be had (none failed) waits no more: their links are saved; but one with an item asked to
 * be fetched again and not read since does, its outcome to come (ADR-053 point 5).
 */
export const unsettled = (r: Receipt) =>
  r.phase === 'sending' ||
  ((r.phase === 'unknown' || r.phase === 'offline' || r.phase === 'refused') && !r.back) ||
  (r.phase === 'saved' && r.refreshing.length > 0) ||
  (r.phase === 'saved' &&
    !r.back &&
    (r.status === null ||
      !ENDED.has(r.status.status) ||
      r.status.status === 'failed' ||
      (r.status.status === 'partial' && r.status.items.some((item) => item.status === 'failed'))));

/**
 * A receipt past the latest twelve that waits no more goes (ADR-053 point 5): settled, and its draft not in the bar
 * (leaving the home page, its receipt offers it again: reopen; the bar is not kept across pages). Whether it went.
 */
function letGo(id: number): boolean {
  const at = store.receipts.findIndex((r) => r.id === id);
  const receipt = store.receipts[at];
  if (!receipt || at < RECEIPTS_KEPT || unsettled(receipt) || receipt.back) return false;
  stop(id);
  change(store.receipts.filter((r) => r.id !== id));
  return true;
}
/**
 * A failed save read before its job ran again and ended: the job says it is done (not failed, not queued again), yet an
 * item its failure marked (no ITEM_FAILED of its own) is still shown failed. It is read again.
 */
const stale = (r: Receipt) =>
  r.status?.status === 'failed' &&
  r.jobState !== null &&
  r.jobState.state !== 'failed' &&
  r.jobState.state !== GONE &&
  !AGAIN.has(r.jobState.state) &&
  r.status.items.some((item) => item.status === 'failed' && !item.warnings.includes(OWN_FAILURE));

/**
 * Follows a saved receipt's items until it ends: at once, then each second for ten seconds, every three for ten
 * minutes, then every thirty, the times counted from when its hour began.
 */
/**
 * How long till a receipt's next read, by how far into its hour it is (ADR-053): each second for ten seconds, every
 * three for ten minutes, then every thirty. A read asked again of its job starts at every three (`first`).
 */
function pollWait(receipt: Receipt, first = POLL_FIRST_MS): number {
  const since = Date.now() - (receipt.deadline - POLL_FOR_MS);
  return since < 10 * POLL_FIRST_MS ? first : since < POLL_FAST_FOR_MS ? POLL_LATER_MS : POLL_SLOW_MS;
}

function follow(id: number, ingestion: string, wait: number, session = store.current?.() ?? -1) {
  if (store.held) return; // the home page's check resumes it (R8-02)
  clearTimeout(store.timers.get(id)?.timer); // one timer for a receipt at a time
  const timer = setTimeout(() => {
    store.timers.delete(id);
    const receipt = find(id);
    if (!receipt || Date.now() >= receipt.deadline || !store.call) return;
    const stage = receipt.recheck; // a read begun once its job was read after a retry ends the recheck
    // the session it was following in has ended (a 401 anywhere, a sign-out): nothing is asked until the same user is
    // back in the same workspace, when the home page resumes it
    if (store.current?.() !== session) return;
    const read = new AbortController();
    const mine = () => store.reads.get(id)?.read === read; // not cleared, nor stopped for an earlier session
    store.reads.set(id, { read, session });
    const limit = setTimeout(() => read.abort(), Math.min(READ_WAIT_MS, receipt.deadline - Date.now()));
    const number = (begun += 1);
    const again = () => {
      const now = find(id);
      if (!now || Date.now() >= now.deadline) return; // cleared, pushed out, or past its hour
      follow(id, ingestion, pollWait(now), session);
    };
    store
      .call<IngestionStatus>('GET', `/ingestions/${ingestion}`, undefined, { signal: read.signal })
      .then(
        (status) => {
          if (!mine() || !find(id)) return; // a late answer for a receipt cleared, or of an earlier session
          store.reads.delete(id);
          // in progress again: what was read of its job before is no longer so (read again if it ends failed)
          update(id, (r) => {
            const recheck = stage === 'save' && r.recheck === 'save' ? null : r.recheck;
            // an item asked to be fetched again is shown as this read has it, once the read began after the answer; one
            // whose click still waits for its session check, as soon as it is no longer blocked (fetched again
            // elsewhere): the click is spent, and if it is blocked again the user decides again (R7-02)
            const refreshing = r.refreshing.filter(
              (x) =>
                (x.after === null || number <= x.after) &&
                !(x.asking !== undefined && !status.items.some((one) => one.id === x.item && blocked(one))),
            );
            return ENDED.has(status.status)
              ? { status, recheck, refreshing }
              : { status, recheck, refreshing, jobState: null };
          });
          share(status, number);
          // read so and past the latest twelve, it goes if it waits no more (letGo); no other receipt goes here
          if (letGo(id)) return;
          if (!ENDED.has(status.status)) again();
          // whether its job can be retried, unless it was just read as failed for good, or as no longer there
          else if (status.status === 'failed' && !jobRead(find(id))) readJob(id, session);
        },
        (failure: unknown) => {
          if (!mine()) return;
          store.reads.delete(id);
          // the session ended: following stops until the same user signs in again (resume)
          if (failure instanceof ApiFailure && failure.status === 401) return;
          if (failure instanceof ApiFailure && failure.status === 404) {
            // No such save for the browser's session: the browser is another account's now (signed in in another
            // tab), or its record is gone. The session is checked: another account's, this account's receipts go;
            // this one's, following stops; no answer, it is read again in its hour.
            store.confirm?.(
              () => {},
              (unanswered) => {
                if (unanswered) again();
              },
            );
            return;
          }
          again();
        },
      )
      .finally(() => clearTimeout(limit));
  }, wait);
  store.timers.set(id, { timer, session });
}

/**
 * A resource's user tags as the latest-begun status read gave them, on its rows in every receipt of the page (ADR-044
 * point 2: a row shows its resource's tags as they are now). A save that ended is read no more, so a later save merged
 * into its resource, or one read since, tells it; a read begun before the one that gave a resource's tags, answered
 * after it, takes them back on no row, its own included. A row the server gave no tags (null) is left so.
 */
function share(status: IngestionStatus, number: number) {
  for (const item of status.items) {
    if (item.resource_id === null || item.tags === null) continue;
    const known = store.tags.get(item.resource_id);
    if (!known || known.begun < number) store.tags.set(item.resource_id, { begun: number, tags: item.tags });
  }
  let changed = false;
  const next = store.receipts.map((r) => {
    if (r.status === null) return r;
    let mine = false;
    const items = r.status.items.map((item) => {
      const tags = item.resource_id === null || item.tags === null ? undefined : store.tags.get(item.resource_id)?.tags;
      if (tags === undefined || (tags.length === item.tags?.length && tags.every((t, i) => t === item.tags?.[i]))) {
        return item;
      }
      mine = true;
      return { ...item, tags };
    });
    if (!mine) return r;
    changed = true;
    return { ...r, status: { ...r.status, items } };
  });
  if (changed) change(next);
}

/** Of a failed save, an item its job's failure marked (not one that failed for its own data). */
const markedByJob = (r: Receipt | undefined) =>
  r?.status?.items.some((item) => item.status === 'failed' && !item.warnings.includes(OWN_FAILURE)) ?? false;
/**
 * What was read of a failed save's job still holds: it is no longer there, or it failed for good and the save's items
 * say so (every failed item failed for its own data says the job ran again since, and ended).
 */
const jobRead = (r: Receipt | undefined) =>
  r?.jobState?.state === GONE || (r?.jobState?.state === 'failed' && markedByJob(r));

/**
 * A failed save's job (getJob): retried while it failed with attempts left; one queued again elsewhere is followed.
 * A receipt to recheck after a retry has its save read after it whatever the job says (ADR-040).
 */
function readJob(id: number, session: number) {
  const job = find(id)?.job;
  if (!job || !store.call || store.held || store.current?.() !== session) return; // held: resumed after the check
  const read = new AbortController();
  const mine = () => store.reads.get(id)?.read === read;
  store.reads.set(id, { read, session });
  const limit = setTimeout(() => read.abort(), READ_WAIT_MS);
  store
    .call<{ state?: unknown; attempt?: unknown }>('GET', `/jobs/${job}`, undefined, { signal: read.signal })
    .then(
      (answer) => {
        if (!mine() || !find(id)) return;
        store.reads.delete(id);
        if (typeof answer.state !== 'string' || typeof answer.attempt !== 'number') return;
        const jobState = { state: answer.state, attempt: answer.attempt };
        update(id, (r) => ({ jobState, recheck: r.recheck ? 'save' : null }));
        const now = find(id);
        // queued again elsewhere, or done since the save was read: the save is read again
        if (now?.ingestion && (now.recheck || AGAIN.has(jobState.state) || stale(now)))
          follow(id, now.ingestion, now.recheck ? 0 : POLL_LATER_MS, session);
      },
      (failure: unknown) => {
        if (!mine()) return;
        store.reads.delete(id);
        // asked again while the receipt is followed (else when the home page shows again); a 401 ends the session
        const now = find(id);
        if (failure instanceof ApiFailure && failure.status === 401) return;
        const askAgain = () => {
          const kept = find(id);
          if (!kept) return;
          const wait = pollWait(kept, POLL_LATER_MS); // every thirty past ten minutes, as its save's reads (R6-02)
          if (Date.now() + wait >= kept.deadline) return;
          const timer = setTimeout(() => {
            store.timers.delete(id);
            const still = find(id);
            // not past its hour (a page held asleep meanwhile reads nothing): else when the home page shows
            if (still && Date.now() < still.deadline) readJob(id, session);
          }, wait);
          store.timers.set(id, { timer, session });
        };
        if (failure instanceof ApiFailure && failure.status === 404) {
          // No such job for the browser's session: its row was cleared (only saving again is left), or the browser is
          // another account's now (signed in in another tab). Taken as cleared only once the server says the browser
          // is still this session's; another account's, the page catches up and this account's receipts go; no
          // answer, the job is read again in its hour.
          store.confirm?.(
            () => {
              const kept = find(id);
              if (!kept) return;
              update(id, (r) => ({ jobState: { state: GONE, attempt: 0 }, recheck: r.recheck ? 'save' : null }));
              if (kept.recheck && kept.ingestion) follow(id, kept.ingestion, 0);
            },
            (unanswered) => {
              if (unanswered) askAgain();
            },
          );
          return;
        }
        if (now) askAgain();
      },
    )
    .finally(() => clearTimeout(limit));
}

/** How many receipts the page keeps, shown or not (its memory, for tests). */
export const receiptsKept = () => store.receipts.length;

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
function receiptOf(answer: unknown): { ingestion: string; job: string } | null {
  const given = typeof answer === 'object' && answer !== null ? (answer as Record<string, unknown>) : {};
  const id = given.ingestion_id;
  return typeof id === 'string' &&
    UUID.test(id) &&
    typeof given.job_id === 'string' &&
    UUID.test(given.job_id) &&
    given.status === 'accepted' &&
    typeof given.status_url === 'string'
    ? { ingestion: id, job: given.job_id }
    : null;
}

export interface Receipts {
  receipts: Receipt[];
  /** Back from the browser's back-forward cache (or in it), whose session it is not answered yet: Enter waits. */
  held: boolean;
  save: (draft: Draft, sent: Sent) => void;
  retry: (id: number) => void;
  retryable: (receipt: Receipt) => boolean;
  retryJob: (id: number) => void;
  jobRetryable: (receipt: Receipt) => boolean;
  refresh: (id: number, item: string) => void;
  refreshable: (receipt: Receipt, item: IngestionItem) => boolean;
  keepLink: (id: number, item: string) => void;
  linkKeepable: (receipt: Receipt, item: IngestionItem) => boolean;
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
  const { session, current, recheck, turn } = useSession();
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
  // in the browser's back-forward cache, or back from it and not checked yet: nothing of this account shows (R7-01)
  // (a page back from the cache whose check was not answered before the home page went is checked anew, R8-03)
  const [away, setAway] = useState(() => store.held);
  const awayNow = useRef(store.held);
  const receipts = store.receipts;
  const putBackRef = useRef(putBack);
  putBackRef.current = putBack;

  useEffect(() => {
    const listener = () => redraw((n) => n + 1);
    store.changed.add(listener);
    // before the check, only a receipt made in this visit may fill the bar: an earlier one may be another account's
    store.putBack = (receipt) =>
      !awayNow.current && (checkedNow.current || receipt.visit === visit) && putBackRef.current(receipt);
    let live = true;
    let again: ReturnType<typeof setTimeout> | undefined;
    let asking: AbortController | undefined;
    const show = () => {
      checkedNow.current = true;
      setChecked(true);
      awayNow.current = false;
      store.held = false;
      setAway(false);
      store.verified = current();
      // the latest draft from before that was not saved goes into the bar if it is empty (an unknown one stays in its
      // receipt: Enter would save it again)
      const waiting = store.receipts.find((r) => !r.back && (r.phase === 'offline' || r.phase === 'refused'));
      if (waiting && putBackRef.current(waiting)) update(waiting.id, () => ({ back: true }));
      resume();
    };
    // the page's checks, counted as the page goes into the back-forward cache: one asked before it went is given up
    // (its answer of before), and not asked again till the page is back (R8-01)
    let round = 0;
    const check = () => {
      const mine = round;
      const from = current();
      asking = new AbortController();
      const given = asking;
      // in a turn of the sign-ins and sign-outs (session.tsx), so none comes between the answer and what is done on it;
      // an answer within CHECK_AGAIN_MS of the turn, or the question is given up and asked again
      void turn(async (signal) => {
        const limit = setTimeout(() => given.abort(), CHECK_AGAIN_MS);
        const giveUp = () => given.abort();
        signal.addEventListener('abort', giveUp);
        let me: { id?: unknown; workspace_id?: unknown; csrf_token?: unknown };
        try {
          // given up as the page went into the cache: a 401 whose body was still coming ends no session (C-02)
          me = await call<typeof me>('GET', '/auth/me', undefined, {
            signal: given.signal,
            stale: () => !live || mine !== round,
          });
        } catch (failure) {
          // not answered (offline, a server error, no answer in time): asked again, what was kept staying out of sight
          // till then; a 401 ends the session
          if (live && mine === round && !(failure instanceof ApiFailure && failure.status === 401))
            again = setTimeout(check, given.signal.aborted ? 0 : CHECK_AGAIN_MS);
          return;
        } finally {
          clearTimeout(limit);
          signal.removeEventListener('abort', giveUp);
        }
        if (!live || current() !== from) return;
        const someoneElse = `${String(me.id)}:${String(me.workspace_id)}` !== owner;
        if (!someoneElse && me.csrf_token === token) {
          show();
          return;
        }
        // the page catching up with the session found: given up as the document goes into the cache, whichever page of
        // the app shows then (a 401 whose body is still coming ends no session, RC1-01, RC3-01), by a listener of its
        // own, added only for that ask and taken off as it ends (RC4-01); not as the home page goes, the session the
        // whole app's (RC2-01). If that ask is not answered either (the session not taken), checked again (C-03)
        const catching = new AbortController();
        const intoCache = (event: PageTransitionEvent) => {
          if (event.persisted) catching.abort();
        };
        window.addEventListener('pagehide', intoCache);
        const caught = catching.signal;
        const caughtUp = () => {
          window.removeEventListener('pagehide', intoCache);
          if (live && mine === round && current() === from) again = setTimeout(check, CHECK_AGAIN_MS);
        };
        if (someoneElse) {
          forget(); // someone else's browser now: this account's receipts go, unseen
        } else {
          // the same user, another session: its receipts are retried no more (their drafts can come back) once the
          // page has caught up
          change(store.receipts.map((r) => (r.session === from ? { ...r, session: -1 } : r)));
        }
        void recheck(from, caught).then(caughtUp);
      });
    };
    if (store.receipts.length === 0 && !store.held) show();
    else check();
    // Back from the browser's back-forward cache (the page kept as it was, its timers stopped meanwhile, not shown again
    // by the router): its session checked again and what it kept resumed, as on another visit (ADR-053 point 6); with
    // no receipts too, Enter waiting till then (R8-03).
    const restored = (event: PageTransitionEvent) => {
      if (!event.persisted || !live) return;
      clearTimeout(again);
      check();
    };
    // Into the cache: the page may come back under another account (signed in elsewhere meanwhile), so what it shows
    // of this one goes out of sight at once, before the page is kept, and its reads stop; back, it shows again once
    // its session is checked (restored). The bar empties as when the page goes (App).
    const hidden = (event: PageTransitionEvent) => {
      if (!event.persisted || !live) return;
      round += 1; // a check on its way is of before: given up, and asked again when the page is back (R8-01)
      asking?.abort();
      clearTimeout(again);
      awayNow.current = true;
      store.held = true;
      for (const receipt of store.receipts) stop(receipt.id);
      flushSync(() => setAway(true));
    };
    window.addEventListener('pageshow', restored);
    window.addEventListener('pagehide', hidden);
    return () => {
      live = false;
      clearTimeout(again);
      asking?.abort();
      window.removeEventListener('pageshow', restored);
      window.removeEventListener('pagehide', hidden);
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
            const saved = receiptOf(answer);
            if (saved === null) {
              update(id, () => ({ phase: 'unknown', unsure: true }));
              return;
            }
            const { ingestion, job } = saved;
            update(id, () => ({ phase: 'saved', unsure: false, ingestion, job, deadline: Date.now() + POLL_FOR_MS }));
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
        job: null,
        jobState: null,
        retrying: false,
        recheck: null,
        refreshing: [],
        refused: [],
        linkOnly: [],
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
  // A failed save's job, retried within a day while it failed for good with attempts left (ADR-040), and, as a save's
  // own retry (ADR-037), only in the session that saved it: the page's owner is the account and workspace that did.
  const jobRetryable = useCallback(
    (receipt: Receipt) =>
      receipt.phase === 'saved' &&
      receipt.status?.status === 'failed' &&
      receipt.jobState?.state === 'failed' &&
      receipt.jobState.attempt < ATTEMPTS_MAX &&
      markedByJob(receipt) &&
      !receipt.retrying &&
      !receipt.recheck &&
      receipt.session === current() &&
      Date.now() - receipt.first < RETRY_FOR_MS,
    [current],
  );
  // A save that ended with items it did not make and no retry for it: an item failed for its own data (partial, or
  // failed with its job done), or its job failed with its attempts spent, its day over or in an earlier session, or the
  // job is no longer there (ADR-040).
  const undone = useCallback(
    (receipt: Receipt) => {
      if (receipt.phase !== 'saved' || receipt.retrying || receipt.recheck) return false;
      if (receipt.status?.status === 'partial') return true;
      if (receipt.status?.status !== 'failed') return false;
      // failed for their own data alone (ITEM_FAILED): no run of its job makes them, whatever the job says (ADR-040)
      if (!markedByJob(receipt)) return true;
      if (receipt.jobState === null) return false;
      const { state } = receipt.jobState;
      if (state === 'failed') return !jobRetryable(receipt);
      return state === GONE || (!AGAIN.has(state) && !stale(receipt));
    },
    [jobRetryable],
  );
  const restorable = useCallback(
    (receipt: Receipt) =>
      !receipt.back &&
      (receipt.phase === 'offline' ||
        receipt.phase === 'refused' ||
        (receipt.phase === 'unknown' && !retryable(receipt)) ||
        undone(receipt)),
    [retryable, undone],
  );
  // A retry that runs out redraws its receipt then, whatever else happens on the page; the next one is timed after.
  useEffect(() => {
    const ends = receipts
      .filter((r) => retryable(r) || jobRetryable(r))
      .map((r) => r.first + RETRY_FOR_MS - Date.now());
    if (ends.length === 0) return;
    const timer = setTimeout(() => redraw((n) => n + 1), Math.max(0, Math.min(...ends)) + 1);
    return () => clearTimeout(timer);
  }, [receipts, retryable, jobRetryable, drawn]);

  /**
   * Runs `go` only in this same session, as the server knows it: another tab may have signed in as someone else
   * meanwhile, or as the same user again (a new session, its own token). Else `not` runs, as it does when the server
   * gives no answer within CHECK_AGAIN_MS.
   */
  const inThisSession = useCallback(
    (go: () => void, not: (unanswered: boolean) => void) => {
      const from = current();
      // in a turn of the sign-ins and sign-outs (session.tsx): no other tab signs in or out between the answer and `go`
      void turn(async (signal) => {
        const given = new AbortController();
        const limit = setTimeout(() => given.abort(), CHECK_AGAIN_MS);
        const giveUp = () => given.abort();
        signal.addEventListener('abort', giveUp);
        let me: { id?: unknown; workspace_id?: unknown; csrf_token?: unknown };
        try {
          me = await call<typeof me>('GET', '/auth/me', undefined, { signal: given.signal });
        } catch (failure) {
          // not answered (offline, a server error, no answer in time), or a 401 that ends the session: nothing sent,
          // and the receipt stays in the store
          return not(!(failure instanceof ApiFailure && failure.status === 401));
        } finally {
          clearTimeout(limit);
          signal.removeEventListener('abort', giveUp);
        }
        if (current() !== from || store.owner !== owner) return not(false); // the page has moved on since it asked
        if (`${String(me.id)}:${String(me.workspace_id)}` !== owner) {
          // someone else's browser now: this account's receipts, drafts and bar go at once (shown or kept for another
          // page), and the page catches up
          forget();
          store.dropBar?.();
          void recheck(from);
          return not(false);
        }
        if (me.csrf_token !== token) {
          // the same user, another session: this session's unknown receipts are retried no more, at once (their
          // drafts can be put back), whether or not the page manages to catch up now
          change(store.receipts.map((r) => (r.session === from ? { ...r, session: -1 } : r)));
          void recheck(from);
          return not(false);
        }
        go();
      });
    },
    [current, call, owner, token, recheck, turn],
  );
  useEffect(() => {
    store.confirm = inThisSession;
    return () => {
      if (store.confirm === inThisSession) store.confirm = null;
    };
  }, [inThisSession]);
  const retry = useCallback(
    (id: number) => {
      const receipt = find(id);
      if (!receipt || !retryable(receipt)) return;
      inThisSession(
        () => {
          const now = find(id); // as it is now, still in its day
          if (now && retryable(now)) send(now);
        },
        () => {},
      );
    },
    [retryable, inThisSession, send],
  );
  const retryJob = useCallback(
    (id: number) => {
      const receipt = find(id);
      if (!receipt || !jobRetryable(receipt) || !receipt.job || !receipt.ingestion) return;
      const { job, ingestion } = receipt;
      const from = current();
      update(id, () => ({ retrying: true }));
      // Queued (202): the save is followed again, an hour (ADR-040, ADR-053). A 409, a server error or no answer in time:
      // the job is read again, then the save (readJob), as a retry whose answer was lost may have queued it and a 409
      // may say another page did. No remedy either way until the save is read after that (recheck). Either in the
      // session that asked, or one the server has since said these receipts belong to (the same user signed in again);
      // else once the same user is back (resume).
      const again = (queued: boolean) => {
        if (!find(id)) return;
        update(id, () => ({
          retrying: false,
          recheck: queued ? 'save' : 'job',
          jobState: null,
          deadline: Date.now() + POLL_FOR_MS,
        }));
        const session = store.current?.() ?? -1;
        if (session !== from && store.verified !== session) return;
        if (queued) follow(id, ingestion, 0, session);
        else readJob(id, session);
      };
      inThisSession(
        () => {
          const now = find(id);
          if (!now || !now.retrying) return;
          if (Date.now() - now.first >= RETRY_FOR_MS) {
            update(id, () => ({ retrying: false })); // its day ran out while the session was checked
            return;
          }
          const wait = new AbortController();
          const timer = setTimeout(() => wait.abort(), SAVE_WAIT_MS);
          call<unknown>('POST', `/jobs/${job}/retry`, undefined, { signal: wait.signal, status: 202 })
            .then(
              () => again(true),
              (failure: unknown) => {
                const status = failure instanceof ApiFailure ? failure.status : -1;
                // queued (202, the answer retryJob has), though its body did not come whole; any other status,
                // a 200 included, is not that answer: the job is read
                if (status === 202) again(true);
                else if (status === 401 || status === 403) {
                  // not done: the session ended, or the browser's is another; the job is read when the same user is
                  // back. A 403 has the session checked whatever its body said (csrf_failed, or none that came whole);
                  // useApi's own check for csrf_failed comes first, and this one then asks nothing (recheck).
                  update(id, () => ({ retrying: false }));
                  if (status === 403) void recheck(from);
                } else if (status === 404) {
                  update(id, () => ({ retrying: false, jobState: { state: GONE, attempt: 0 } })); // its row cleared
                } else again(false);
              },
            )
            .finally(() => clearTimeout(timer));
        },
        () => update(id, () => ({ retrying: false })),
      );
    },
    [jobRetryable, inThisSession, call, current, recheck],
  );
  // An item whose page was not to be had, fetched again (ADR-053): in the session that saved it, not kept as its link,
  // not refused by the server before, not asked and still unread since.
  const refreshable = useCallback(
    (receipt: Receipt, item: IngestionItem) =>
      receipt.phase === 'saved' &&
      blocked(item) &&
      item.resource_id !== null &&
      !receipt.linkOnly.includes(item.id) &&
      !receipt.refused.includes(item.id) &&
      !receipt.refreshing.some((x) => x.item === item.id) &&
      receipt.session === current(),
    [current],
  );
  const linkKeepable = useCallback(
    (receipt: Receipt, item: IngestionItem) =>
      receipt.phase === 'saved' &&
      blocked(item) &&
      !receipt.linkOnly.includes(item.id) &&
      !receipt.refreshing.some((x) => x.item === item.id),
    [],
  );
  const refresh = useCallback(
    (id: number, item: string) => {
      const receipt = find(id);
      const asked = receipt?.status?.items.find((x) => x.id === item);
      if (!receipt?.ingestion || !asked?.resource_id || !refreshable(receipt, asked)) return;
      const { ingestion } = receipt;
      const resource = asked.resource_id;
      const from = current();
      const click = (clicks += 1);
      update(id, (r) => ({ refreshing: [...r.refreshing, { item, after: null, asking: click }] }));
      // not asked (the session check not answered, or another session): waiting no more, past the twelve it goes
      const dropped = () => {
        update(id, (r) => ({ refreshing: r.refreshing.filter((x) => !(x.item === item && x.asking === click)) }));
        letGo(id);
      };
      // Not done, the session ended or the browser's another: the save is read once the same user is back, the item
      // without its remedies till then, followed an hour from now (ADR-053 point 2); at once if the answer comes once
      // the same user is back and checked (resume has been), else when the home page resumes it.
      const unread = () => {
        if (!find(id)) return;
        update(id, (r) => ({
          refreshing: r.refreshing.map((x) => (x.item === item ? { item, after: begun } : x)),
          deadline: Date.now() + POLL_FOR_MS,
        }));
        const session = store.current?.() ?? -1;
        if (session !== from && store.verified === session) follow(id, ingestion, 0, session);
      };
      // Answered (queued, refused, or not answered in time): the save is read again and followed an hour from now,
      // the item without its retry till a read begun after this lands; one the server refused has none on this
      // receipt from now on. Either in the session that asked, or one the server has since said these receipts
      // belong to; else once the same user is back (resume).
      const answered = (refused: boolean) => {
        if (!find(id)) return;
        update(id, (r) => ({
          refreshing: r.refreshing.map((x) => (x.item === item ? { item, after: begun } : x)),
          refused: refused && !r.refused.includes(item) ? [...r.refused, item] : r.refused,
          deadline: Date.now() + POLL_FOR_MS,
        }));
        const session = store.current?.() ?? -1;
        if (session !== from && store.verified !== session) return;
        follow(id, ingestion, 0, session);
      };
      inThisSession(() => {
        const now = find(id);
        // this click still waiting: not spent by a read that found the item fetched again meanwhile (R7-02)
        if (!now?.refreshing.some((x) => x.item === item && x.asking === click)) return;
        // read meanwhile as no longer blocked (fetched again elsewhere, say): nothing to ask, its save followed on
        const still = now.status?.items.find((x) => x.id === item);
        if (!still || !blocked(still) || still.resource_id !== resource) {
          dropped();
          return;
        }
        update(id, (r) => ({ refreshing: r.refreshing.map((x) => (x.asking === click ? { item, after: null } : x)) }));
        const wait = new AbortController();
        const timer = setTimeout(() => wait.abort(), SAVE_WAIT_MS);
        call<unknown>(
          'POST',
          `/resources/${resource}/refresh`,
          { target: 'content' },
          { signal: wait.signal, status: 202 },
        )
          .then(
            () => answered(false),
            (failure: unknown) => {
              const status = failure instanceof ApiFailure ? failure.status : -1;
              // queued (202, though its body did not come whole); nothing to fetch again (409), or no such resource
              // for the browser's session (404); the session ended, or the browser's is another (as retryJob);
              // anything else, no answer included: the save is read again and the item can be asked again
              if (status === 202) answered(false);
              else if (status === 409 || status === 404) answered(true);
              else if (status === 401) unread();
              else if (status === 403) {
                // a 403 has the session checked (as for a retry): one refused for its token, by useApi already (the
                // turn after that check). The item waits till then (a read on its way does not give its remedies
                // back): then as a 401, and a page still in this session after it (no answer) reads the save now
                const token = failure instanceof ApiFailure && failure.code === 'csrf_failed';
                void (token ? turn(async () => undefined) : recheck(from)).then(() => {
                  unread();
                  if (store.current?.() === from && find(id)) follow(id, ingestion, 0, from);
                });
              } else answered(false);
            },
          )
          .finally(() => clearTimeout(timer));
      }, dropped);
    },
    [refreshable, inThisSession, call, current, recheck, turn],
  );
  // The item's link kept as it is: on this receipt only, nothing sent (no operation makes an article a bookmark).
  const keepLink = useCallback(
    (id: number, item: string) => {
      const receipt = find(id);
      const kept = receipt?.status?.items.find((x) => x.id === item);
      if (!receipt || !kept || !linkKeepable(receipt, kept)) return;
      update(id, (r) => ({ linkOnly: [...r.linkOnly, item] }));
    },
    [linkKeepable],
  );
  const restore = useCallback(
    (id: number) => {
      const receipt = find(id);
      if (!receipt || !restorable(receipt)) return;
      const put = () => {
        // still kept (another account's receipts are gone, unshown), into the bar of the home page showing now (none
        // once the page was left while the server was asked: the draft stays in its receipt)
        const now = find(id);
        if (now && restorable(now) && (store.putBack?.(now) ?? false)) update(id, () => ({ back: true }));
      };
      // A saved one only once the server says the browser is still this session's (ADR-040: another account's drafts
      // are dropped; the same user's new session, once the page has caught up with it); one not saved at once, offline
      // too (ADR-037).
      if (receipt.phase === 'saved') inThisSession(put, () => {});
      else put();
    },
    [restorable, inThisSession],
  );
  const clear = useCallback(() => forget(), []);

  return {
    receipts: away ? [] : checked ? receipts : receipts.filter((r) => r.visit === visit),
    held: away,
    save,
    retry,
    retryable,
    retryJob,
    jobRetryable,
    refresh,
    refreshable,
    keepLink,
    linkKeepable,
    restorable,
    restore,
    clear,
  };
}
