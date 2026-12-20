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
// status reads are numbered as they begin: one begun after another ended reads the server as new as it, or newer
let begun = 0;

type Kind = 'save' | 'job';
/**
 * A read of its save the receipt owes, by when (Date.now()), for one reason (ADR-086 point 1). `held`: owed when a 404
 * of its job held the receipt in this session and the hold was let go, so each recheck begun again keeps it till it is
 * made (ADR-085 point 4); a mark of the obligation, not of the reads asked later (ADR-086 point 2).
 */
interface Ask {
  due: number;
  held: boolean;
}
/** A read of its job the receipt owes, by when; `inHour`, asked again after one not answered: made only in its hour. */
interface JobAsk {
  due: number;
  inHour: boolean;
}
/**
 * How one receipt is followed (ADR-059 point 2, ADR-040, ADR-053, ADR-085, ADR-086): the reads it owes, each for its
 * reason and by when: its save's (getIngestion) as its following asks (`step`) or only for a title (`title`), and its
 * job's (getJob); the next read is the earliest of them (nextRead), at most one timer for it, and one read under
 * way. A read asked for while another is under way is made once that one ends, and one asked for while a 404 of its
 * save or of its job waits for the session to be checked, once the check says it is read on: none is dropped for
 * another (only `stop` drops them, and a session's end: what was to be read in it is not the next one's). Each timer,
 * read and check acts only while it is still its follower's own: a follower stopped, or replaced in a later session,
 * leaves them doing nothing.
 */
interface Follower {
  session: number; // the session it follows in: its reads, its timer and its check are that session's
  // Its save's read as its following asks: its steps, a save's answer, a refresh's, a retry's, a recheck's, a job
  // read's, a 404's read made again, the home page showing again. Made in its hour (but a read made again).
  step: Ask | null;
  // Its save's read asked only for a title to settle (settleTitles): owed only while a title it shows still waits
  // (dropped once another read settles it), and it stands in for no other read (ADR-086 point 1).
  title: Ask | null;
  job: JobAsk | null; // its job's read, if it owes one
  timer: ReturnType<typeof setTimeout> | null; // for the earliest read it is to make
  // the read under way; `forTitle`: a save's made only for a title, which stands in for no other read (ADR-086 point 4)
  read: { kind: Kind; abort: AbortController; forTitle: boolean } | null;
  // A 404 a read of its save or of its job met (`kind`), the browser's session not checked yet: nothing of it is read
  // till the check says it is read on (ADR-085), and it has no other check meanwhile (no read is under way, none is
  // made). `out` while the check is asked (store.confirm); else it waits for the home page to show (resume). A save's
  // has the read that met it made again then (`redo`): its first read, held till it is made, made past its hour too
  // (an hour more from then for one past it); a job's is let go, and its job read as the home page reads one.
  check: { kind: Kind; out: boolean; redo: boolean } | null;
  // Retried, its 404 not checked when the home page showed again (resume): its save's next read, after its job's, is
  // the read made again; made when its turn comes, past its hour too, and followed an hour from then. Only that read
  // takes it (readSave: the recheck's, which ends it), not one made meanwhile for a title or a refresh.
  fresh: boolean;
}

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
  followers: new Map<number, Follower>(), // each receipt's following, while it has one
  // each resource's user tags on the receipts, as the latest-begun status read that gave them has them (share); kept
  // until the receipts go (forget), even for a resource no receipt shows now: a read begun before may still answer
  tags: new Map<string, { begun: number; tags: string[] }>(),
  // each resource's title, type and subtype on the receipts, kept as its tags are: a save that ended shows its page's
  // title, and a link's type once the page is kept as one, when a later read of the resource gives them (ADR-059 point
  // 2, ADR-060 point 4); `ended` is the number last begun when the read that gave them ended, `pending` the one last
  // begun when two reads that overlapped gave it two of them, till a read begun after it settles
  titles: new Map<string, Seen & { begun: number; ended: number; pending: number | null }>(),
  // receipts whose save the server no longer has for this session (404, the session checked): not read for a title
  unreadable: new Set<number>(),
};

function change(next: Receipt[]) {
  store.receipts = next;
  for (const listener of store.changed) listener();
}
const find = (id: number) => store.receipts.find((r) => r.id === id);
/** A resource as a status read gave it on the receipts' rows (share). */
interface Seen {
  title: string;
  type: IngestionItem['resource_type'];
  subtype: IngestionItem['resource_subtype'];
}
const same = (a: Seen, b: Seen) => a.title === b.title && a.type === b.type && a.subtype === b.subtype;
function update(id: number, edit: (r: Receipt) => Partial<Receipt>) {
  change(
    store.receipts.map((r) => {
      if (r.id !== id) return r;
      const edited = edit(r);
      return { ...r, ...edited };
    }),
  );
}
/** Stops following a receipt: its timer, its read and its 404's check dropped, and what it was to read. */
function stop(id: number) {
  const f = store.followers.get(id);
  if (!f) return;
  clearTimeout(f.timer ?? undefined);
  f.read?.abort.abort();
  store.followers.delete(id);
}
/**
 * Into the browser's back-forward cache (ADR-053 point 6): every receipt's timer stopped and its read under way given
 * up (asked again as one not answered, nothing read meanwhile: store.held); what each owes is kept, its 404 not checked
 * included, and the home page's check, once answered, resumes them (resume).
 */
function pause() {
  for (const f of store.followers.values()) {
    clearTimeout(f.timer ?? undefined);
    f.timer = null;
    f.read?.abort.abort();
  }
}
function forget() {
  for (const id of [...store.followers.keys()]) stop(id);
  store.tags.clear();
  store.titles.clear();
  store.unreadable.clear();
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
    const { id, ingestion } = receipt;
    // what it was to do in an earlier session is not this one's: its timer and its read dropped (its 404 kept, not
    // checked, and the read made again after a retry)
    if (store.followers.has(id)) follower(id, session);
    const f = store.followers.get(id);
    // its save gone for the session (404, the session checked): read no more, its job neither (a retry's recheck)
    if (store.unreadable.has(id)) continue;
    const held = f?.check ?? null;
    // a 404's session check still out: what comes next is the check's to say (a retry's read of its job included)
    if (held?.out) continue;
    const saveHeld = held?.kind === 'save';
    if (f && saveHeld && receipt.phase === 'saved' && ingestion && !receipt.recheck) {
      // its save's 404 whose session was not checked (off the home page, or the session ended meanwhile): checked now
      // (the home page's own check), the read that met it is made again, held till it is (readSave: an hour more from
      // then for one past its hour, not from now)
      f.check = { kind: 'save', out: false, redo: true };
      want(id, session, 'save', Date.now());
      continue;
    }
    // after a retry: the read made again is its save's after its job's (below), kept as its job is read
    const redo = saveHeld || (f?.fresh ?? false);
    // not held otherwise: retried, its recheck (below) stops what it was to read and reads its job, then its save,
    // afresh (nothing else of it was held: a 404 is met only by a saved one's read). A job's 404 not checked is let go
    // (ADR-085 point 4): what it held in this session is made now, and its job read as below.
    if (f && held) {
      f.check = null;
      if (!saveHeld) markHeld(f);
      if (!saveHeld && !receipt.recheck) {
        // a failed save's job not known (ADR-040): asked too, whatever comes of the read held (its job's first)
        if (receipt.phase === 'saved' && receipt.status?.status === 'failed' && !jobRead(receipt))
          want(id, session, 'job', Date.now());
        pump(id);
      }
    }
    if (receipt.phase !== 'saved' || !ingestion) continue;
    if (receipt.recheck) {
      // after a retry, what was read of it before may be old by now: its job, then its save, read afresh first. A read
      // of its save its job's 404 held in this session (kept so each time the home page shows again till it is made),
      // or one a refresh's answer still owes (a later visit of the home page included), is still made (ADR-085 point
      // 4): after the job's read, and before it if that one fails
      // (ADR-086 point 2: the reads owed when a hold was let go are marked so, each for its own reason: markHeld; one
      // asked only for a title, kept while the title waits)
      const owes = receipt.refreshing.some((x) => x.after !== null);
      const keep = (ask: Ask | null | undefined) => (ask?.held ? ask : null);
      const step = owes ? { due: Date.now(), held: false } : keep(f?.step);
      const title = keep(f?.title); // owed only while the title waits (pump)
      stop(id);
      if (redo) follower(id, session).fresh = true;
      update(id, () => ({ recheck: 'job', deadline: Math.max(receipt.deadline, Date.now() + POLL_FOR_MS) }));
      if (step || title) Object.assign(follower(id, session), { step, title });
      want(id, session, 'job', Date.now());
      continue;
    }
    const ended = receipt.status !== null && ENDED.has(receipt.status.status);
    // in progress, or failed while its job runs again (or what was read of it is older than its job's end)
    const failedButQueued = receipt.status?.status === 'failed' && AGAIN.has(receipt.jobState?.state ?? '');
    // a refresh answered: a read begun after the answer is owed (ADR-053: the item has no remedy till it is read; the
    // read asked for then may not have been made before the session ended, or its hour did, or the answer came after)
    const owed = receipt.refreshing.some((x) => x.after !== null);
    const goingOn = !ended || failedButQueued || stale(receipt) || owed;
    const unread = receipt.status?.status === 'failed' && receipt.jobState === null; // its job not known yet
    if (!goingOn && !unread) continue;
    const now = store.followers.get(id);
    // a read under way makes the next; one made only for a title stands in for none (ADR-086 point 4: it may not be
    // made, and one that fails is asked again only for the title)
    const going = now?.read && !now.read.forTitle ? now.read : null;
    if (goingOn) {
      // an hour from now, its reads timed from now (ADR-053 point 6): a read of its save under way goes on, and the
      // next one is timed so; else it is read at once (one asked for later comes now). A read of its job under way
      // asks for its save after it if it is queued again; but a refresh's owed read is asked (ADR-085 point 4)
      update(id, () => ({ deadline: Date.now() + POLL_FOR_MS }));
      if (going === null || (going.kind === 'job' && owed)) want(id, session, 'save', Date.now());
      continue;
    }
    // an hour more from now for one past it, a read of this session under way or to come included (it goes on then);
    // its job, if read now and queued again, is followed
    if (Date.now() >= receipt.deadline) update(id, () => ({ deadline: Date.now() + POLL_FOR_MS }));
    if (now && (going !== null || now.step !== null || now.job !== null)) continue;
    want(id, session, 'job', Date.now());
  }
  // what each owes timed again (back from the back-forward cache, every timer was stopped: pause)
  for (const id of [...store.followers.keys()]) pump(id);
  settleTitles(session);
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
 * The receipt's follower in `session`. One of an earlier session is replaced: its timer and its read stopped, what it
 * was to read dropped (not this session's to read: the home page resumes it), its 404 kept as not checked, and its
 * read made again after a retry.
 */
function follower(id: number, session: number): Follower {
  const f = store.followers.get(id);
  if (f?.session === session) return f;
  if (f) {
    clearTimeout(f.timer ?? undefined);
    f.read?.abort.abort();
  }
  const next: Follower = {
    session,
    step: null,
    title: null,
    job: null,
    timer: null,
    read: null,
    check: f?.check ? { kind: f.check.kind, out: false, redo: false } : null,
    fresh: f?.fresh ?? false,
  };
  store.followers.set(id, next);
  return next;
}

/**
 * How long till a receipt's next read, by how far into its hour it is (ADR-053): each second for ten seconds, every
 * three for ten minutes, then every thirty. A read asked again of its job starts at every three (`first`).
 */
function pollWait(receipt: Receipt, first = POLL_FIRST_MS): number {
  const since = Date.now() - (receipt.deadline - POLL_FOR_MS);
  return since < 10 * POLL_FIRST_MS ? first : since < POLL_FAST_FOR_MS ? POLL_LATER_MS : POLL_SLOW_MS;
}

/**
 * Asks for a read of the receipt's save or its job by `due`, for its reason (`forTitle`: a save's only for a title); one
 * owed already for the same reason stays if it is due sooner, keeping its mark. Nothing is asked in a session that has
 * ended (the home page resumes it then), nor of a save gone for the session.
 */
function want(id: number, session: number, kind: Kind, due: number, inHour = false, forTitle = false) {
  if (!find(id) || store.unreadable.has(id) || store.current?.() !== session) return;
  const f = follower(id, session);
  if (kind === 'job') {
    if (!f.job || due < f.job.due) f.job = { due, inHour };
  } else {
    const was = forTitle ? f.title : f.step;
    const ask = !was || due < was.due ? { due, held: was?.held ?? false } : was;
    if (forTitle) f.title = ask;
    else f.step = ask;
  }
  pump(id);
}

/** A title the receipt shows still waits (settleTitles): its read asked only for the title is still owed. */
const titleOwed = (f: Follower, r: Receipt | undefined) => f.title !== null && r !== undefined && titleWaits(r);
/** When its save's next read is due: the earliest it owes, a read asked only for a title once settled not counted. */
const saveDue = (f: Follower, r: Receipt | undefined) =>
  Math.min(f.step?.due ?? Infinity, titleOwed(f, r) ? (f.title?.due ?? Infinity) : Infinity);

/**
 * The receipt's next read and by when, from what it owes (ADR-086 point 3): none while a read is under way (the next
 * is made once it ends) or a 404 of it is not checked (but its save's read made again); its job's first when both are
 * due; else the earliest.
 */
function nextRead(f: Follower, r: Receipt | undefined, now: number): { kind: Kind; due: number } | null {
  if (f.read || (f.check && !f.check.redo)) return null;
  const job = f.check ? Infinity : (f.job?.due ?? Infinity); // the read made again before its job's
  if (job <= now) return { kind: 'job', due: job };
  const save = saveDue(f, r);
  const due = Math.min(job, save);
  if (due === Infinity) return null;
  return { kind: save <= job ? 'save' : 'job', due };
}

/**
 * Makes the receipt's next read (nextRead) when it may, else sets its one timer for it. A read asked only for a title
 * settled since is not counted (ADR-086 point 1: settleTitles drops it). A job's read due now is made at once, a
 * save's on the timer.
 */
function pump(id: number, fired = false): void {
  const f = store.followers.get(id);
  if (!f) return;
  clearTimeout(f.timer ?? undefined);
  f.timer = null;
  // in the browser's back-forward cache, or back from it and its session not checked since: nothing is read nor timed,
  // what it owes kept; the check, once answered, resumes it (ADR-053 point 6, R8-02)
  if (store.held) return;
  const now = Date.now();
  const next = nextRead(f, find(id), now);
  if (!next) return;
  if (next.kind === 'job' && next.due <= now) return readJob(id, f);
  if (fired && next.due <= now) return readSave(id, f);
  const { due } = next;
  const timer = setTimeout(
    () => {
      if (store.followers.get(id) === f && f.timer === timer) pump(id, true);
    },
    Math.max(0, due - now),
  );
  f.timer = timer;
}

/**
 * Reads a saved receipt's items (getIngestion) until it ends: at once, then each second for ten seconds, every three
 * for ten minutes, then every thirty, the times counted from when its hour began (again). The read that met a 404, made
 * again once the home page has checked the session (resume), and a retried one's read made again (`fresh`), are made
 * past its hour too; one past its hour by then is followed an hour more from then, a retried one an hour from then.
 *
 * Why a read is made decides what it does: the read that met a 404 made again (`redo`: a 404 held every other read
 * till it is made); the recheck's read of its save, after its job's (`ends`: it ends the recheck, and is the retried
 * one's read made again if `fresh`); else a read that follows it in its hour, whoever asked (its own steps, a title to
 * settle, a refresh's answer), which takes none of those marks.
 */
function readSave(id: number, f: Follower): void {
  // the one read made for all it owed of its save, its steps and a title (ADR-086 point 1)
  const forTitle = f.step === null; // asked only for a title: asked again only for it, if it fails
  f.step = null;
  f.title = null;
  const receipt = find(id);
  const ingestion = receipt?.ingestion;
  if (!receipt || !ingestion || !store.call) return pump(id);
  const redo = f.check?.redo ?? false;
  const ends = receipt.recheck === 'save';
  const fresh = ends && f.fresh;
  if (Date.now() >= receipt.deadline && !redo && !fresh) {
    settleTitles(f.session); // past its hour: a title it was to settle is read through another save
    return pump(id);
  }
  // the session it was following in has ended (a 401 anywhere, a sign-out): nothing is asked until the same user is
  // back in the same workspace, when the home page resumes it
  if (store.current?.() !== f.session) {
    f.job = null;
    return;
  }
  let { deadline } = receipt;
  if (redo) {
    f.check = null; // its 404's read made again: held no more
    if (Date.now() >= deadline) deadline = Date.now() + POLL_FOR_MS;
  }
  if (fresh) {
    f.fresh = false;
    deadline = Math.max(deadline, Date.now() + POLL_FOR_MS);
  }
  if (deadline !== receipt.deadline) update(id, () => ({ deadline }));
  const { session } = f;
  const read = { kind: 'save' as const, abort: new AbortController(), forTitle };
  f.read = read;
  const mine = () => store.followers.get(id) === f && f.read === read; // not stopped, nor of an earlier session
  const limit = setTimeout(() => read.abort.abort(), Math.min(READ_WAIT_MS, deadline - Date.now()));
  const number = (begun += 1);
  store
    .call<IngestionStatus>('GET', `/ingestions/${ingestion}`, undefined, { signal: read.abort.signal })
    .then(
      (status) => {
        if (!mine() || !find(id)) return; // a late answer for a receipt cleared, or of an earlier session
        f.read = null;
        // in progress again: what was read of its job before is no longer so (read again if it ends failed)
        update(id, (r) => {
          const recheck = ends && r.recheck === 'save' ? null : r.recheck;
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
        // read so and past the latest twelve, it goes if it waits no more (letGo; a title it was to settle is read
        // through another save); no other receipt goes here
        if (letGo(id)) {
          settleTitles(session);
          return;
        }
        if (!ENDED.has(status.status)) again(id, session);
        // whether its job can be retried, unless it was just read as failed for good, or as no longer there
        else if (status.status === 'failed' && !jobRead(find(id))) want(id, session, 'job', Date.now());
        pump(id);
        settleTitles(session);
      },
      (failure: unknown) => {
        if (!mine()) return;
        f.read = null;
        if (failure instanceof ApiFailure && failure.status === 404) {
          checkGone(id, f, 'save');
          return;
        }
        // the session ended (401): following stops until the same user signs in again (resume); a read asked only for a
        // title is asked again only for it (not made once the title is settled)
        if (!(failure instanceof ApiFailure && failure.status === 401)) again(id, session, forTitle);
        pump(id);
      },
    )
    .finally(() => clearTimeout(limit));
}

/**
 * The save's next read in its hour, by how long it has been followed (`forTitle`: asked only for a title, as the read
 * before it); a title it was to settle looked at again.
 */
function again(id: number, session: number, forTitle = false) {
  const now = find(id);
  if (!now) return; // cleared, or pushed out
  if (Date.now() < now.deadline) want(id, session, 'save', Date.now() + pollWait(now), false, forTitle);
  // past its hour, or its next read due past it (a title waits only for a read due in its hour): a title it was to
  // settle is read through another save
  settleTitles(session);
}

/**
 * A read of its save or of its job (`kind`) met a 404: no such save, or job, for the browser's session. The browser is
 * another account's now (signed in in another tab), or the record is gone (a job's row is cleared after its retention,
 * docs/16). Till the session is checked nothing of the receipt is read (ADR-085): a read asked for meanwhile (a refresh
 * answered while it was read included) is kept, made only if the check says it is read on.
 */
function checkGone(id: number, f: Follower, kind: Kind) {
  const { session } = f;
  const check = { kind, out: store.confirm !== null, redo: false };
  f.check = check;
  pump(id); // its timer stopped
  if (!store.confirm) {
    // the home page does not show: checked once it shows (resume); meanwhile a title it was to settle is read through
    // another save
    settleTitles(session);
    return;
  }
  // Another account's, this account's receipts go; this one's, its save is gone for it (read no more) or its job is;
  // no answer, it is read on. Till the answer the check counts as a read under way: a title it was to settle waits.
  // Only while the check is still its follower's own: not stopped, replaced, nor voided by a retry's answer (retried).
  const mine = () => store.followers.get(id) === f && f.check === check;
  store.confirm(
    () => {
      if (!mine()) return;
      if (kind === 'job') {
        // its job's row cleared: the job gone, what was held of its save made now, its job's dropped (jobGone)
        jobGone(id, session);
        return;
      }
      // its record is gone: read no more (anything asked dropped, its pages' fetches asked again too: their outcome
      // cannot be read, their links can be kept); a title it was to settle is read through another save
      stop(id);
      store.unreadable.add(id);
      update(id, () => ({ refreshing: [] }));
      settleTitles(session);
    },
    (unanswered) => {
      if (!mine()) return;
      if (!unanswered) {
        // the session ended (401), or the page moved on: as off the home page, checked once it shows again (resume);
        // meanwhile a title it was to settle is read through another save
        check.out = false;
        settleTitles(session);
        return;
      }
      f.check = null;
      if (kind === 'job') {
        // a read asked for meanwhile, at once (held: markHeld); its job asked again in three seconds, in its hour
        markHeld(f);
        askJobAgain(id, session);
        pump(id);
        settleTitles(session);
        return;
      }
      // a read asked for meanwhile, at once; else read again in its hour (one asked only for a title stands in for
      // none: ADR-086 point 1)
      if (f.step === null) again(id, session);
      pump(id);
    },
  );
}

/**
 * A job's read not answered (or its 404's check): asked again in three seconds, every thirty past ten minutes as its
 * save's reads (R6-02), in its receipt's hour.
 */
function askJobAgain(id: number, session: number) {
  const kept = find(id);
  if (!kept) return;
  const wait = pollWait(kept, POLL_LATER_MS);
  if (Date.now() + wait < kept.deadline) want(id, session, 'job', Date.now() + wait, true);
}

/**
 * A retry's answer says what its job is now (queued, to be read again, or gone): newer than a 404 of its job being
 * checked, which says nothing from now on (ADR-085 point 3). Only a check out: a 404 that waits for the home page (met
 * off it, or its check did not count) holds the receipt till then, what the answer asks kept for it. Whether there
 * was one.
 */
function voidJobCheck(id: number): boolean {
  const f = store.followers.get(id);
  if (f?.check?.kind !== 'job' || !f.check.out) return false;
  f.check = null;
  markHeld(f);
  return true;
}

/**
 * A 404 of its job holds the receipt no more (the home page showing again, its check not answered, voided by a retry's
 * answer, or the job gone): the reads it owes of its save, held till now, are marked so, each for its own reason; a
 * recheck begun from its job's read later keeps them till they are made (ADR-085 point 4, ADR-086 point 2).
 */
function markHeld(f: Follower) {
  if (f.step) f.step = { ...f.step, held: true };
  if (f.title) f.title = { ...f.title, held: true };
}

/**
 * A resource's user tags, and its title, type and subtype, as the latest-begun status read gave them, on its rows in
 * every receipt of the page (ADR-044 point 2: a row shows its resource's tags as they are now; ADR-059 point 2: its
 * title, the page's once read; ADR-060 point 4: its type, a link's once the page is kept as one). A save that ended is
 * read no more, so a later save merged into its resource, or a read since of one still under way, tells it; a read
 * begun before the one that gave a resource's tags, title or type, answered after it, takes them back on no row, its
 * own included. A row the server gave no tags (null), or no title, is left so.
 *
 * Two reads that overlapped (one begun before the other ended) may have read the server in either order: when they
 * gave a resource two titles, or two types or subtypes, the one begun later shows, and it is pending (settleTitles)
 * till a read begun after both ended gives it.
 */
function share(status: IngestionStatus, number: number) {
  for (const item of status.items) {
    if (item.resource_id === null) continue;
    const known = store.tags.get(item.resource_id);
    if (item.tags !== null && (!known || known.begun < number)) {
      store.tags.set(item.resource_id, { begun: number, tags: item.tags });
    }
    const titled = store.titles.get(item.resource_id);
    if (item.title !== null) {
      const seen = { title: item.title, type: item.resource_type, subtype: item.resource_subtype };
      // a read begun after the two ended settles it; two more that overlapped and differ leave it pending again
      let pending = titled && titled.pending !== null && number <= titled.pending ? titled.pending : null;
      if (titled && !same(titled, seen) && number <= titled.ended) pending = begun;
      store.titles.set(
        item.resource_id,
        !titled || titled.begun < number ? { ...seen, begun: number, ended: begun, pending } : { ...titled, pending },
      );
    }
  }
  let changed = false;
  const next = store.receipts.map((r) => {
    if (r.status === null) return r;
    let mine = false;
    const items = r.status.items.map((item) => {
      if (item.resource_id === null) return item;
      const known = item.tags === null ? undefined : store.tags.get(item.resource_id)?.tags;
      const tags =
        known === undefined || (known.length === item.tags?.length && known.every((t, i) => t === item.tags?.[i]))
          ? item.tags
          : known;
      const seen = item.title === null ? undefined : store.titles.get(item.resource_id);
      const shown = seen ?? { title: item.title, type: item.resource_type, subtype: item.resource_subtype };
      const { title, type, subtype } = shown;
      if (
        tags === item.tags &&
        title === item.title &&
        type === item.resource_type &&
        subtype === item.resource_subtype
      )
        return item;
      mine = true;
      return { ...item, tags, title, resource_type: type, resource_subtype: subtype };
    });
    if (!mine) return r;
    changed = true;
    return { ...r, status: { ...r.status, items } };
  });
  if (changed) change(next);
}

/**
 * A resource's pending title (share) is read once more through the latest receipt that shows it, in its hour, unless
 * one that shows it is read now or due to be in its hour (that read settles it, or ends and comes back here): after a
 * read (answered or not), when the following resumes (a 401 stopped it), once a receipt is pushed out (its read
 * stopped with it), past a receipt's hour, and once a receipt's save is gone for the session (404; read no more; while
 * the session is checked it counts as read now, or, the home page not showing, is not read till it shows). One whose own
 * next read is due past its hour is not read sooner. It is given up only with none left in its hour; till then, with
 * none to read now, it waits (looked at again when one's hour ends, or the following resumes).
 */
function settleTitles(session = store.current?.() ?? -1) {
  for (const [resource, titled] of store.titles) {
    if (titled.pending === null) continue;
    const showing = store.receipts.filter(
      (r) =>
        !store.unreadable.has(r.id) &&
        r.status?.items.some((item) => item.resource_id === resource && item.title !== null),
    );
    // its save read now, or due to be in its hour (a read of its job settles no title)
    const due = (r: Receipt) => {
      const f = store.followers.get(r.id);
      if (!f) return false;
      if (f.check && !f.check.redo) return f.check.out; // its 404 being checked: as read now
      return f.read?.kind === 'save' || saveDue(f, r) < r.deadline;
    };
    if (showing.some(due)) continue;
    const inHour = showing.filter((r) => r.ingestion !== null && Date.now() < r.deadline);
    // one waiting for its own next read, due past its hour (after one that failed, a backoff), is not read sooner; nor
    // one whose 404 waits for the session to be checked; nor one rechecked after a retry (its job read first, its own
    // read of its save after it settles the title then); nor one this session may not read yet: only its own, or one
    // the server has said these receipts belong to (ADR-085 point 3: an earlier session's waits for the home page)
    const next = inHour.find((r) => {
      const f = store.followers.get(r.id);
      const readable = r.session === session || store.verified === session;
      return readable && r.recheck === null && (!f || (f.step === null && f.title === null && f.check === null));
    });
    if (next) want(next.id, session, 'save', Date.now(), false, true);
    else if (inHour.length === 0) store.titles.set(resource, { ...titled, pending: null });
  }
  // a read asked only for a title that has settled since, or that was given up just now, is owed no more: dropped
  // before the title can be pending again (ADR-086 point 1; a timer set for it finds nothing due when it runs). Every
  // change that settles a title, gives one up or changes a receipt's rows (a status read's answer) comes here before
  // anything else runs; till then what reads next counts only a title still owed (titleOwed)
  for (const [id, f] of store.followers) if (f.title && !titleOwed(f, find(id))) f.title = null;
}

/** A row of the receipt shows a resource whose title is still to settle (settleTitles). */
const titleWaits = (r: Receipt) =>
  r.status?.items.some(
    (item) =>
      item.resource_id !== null &&
      item.title !== null &&
      (store.titles.get(item.resource_id)?.pending ?? null) !== null,
  ) ?? false;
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
 * A receipt to recheck after a retry has its save read after it whatever the job says (ADR-040). Not answered, it is
 * asked again in three seconds, in its hour (else when the home page shows again).
 */
function readJob(id: number, f: Follower): void {
  const asked = f.job;
  f.job = null;
  const job = find(id)?.job;
  if (!job || !store.call) return pump(id);
  // the session it was asked in has ended: nothing is asked until the same user is back (resume)
  if (store.current?.() !== f.session) {
    f.step = null;
    f.title = null;
    return;
  }
  // asked again, its hour over by its turn (a page held asleep meanwhile reads nothing): when the home page shows
  if (asked?.inHour && Date.now() >= (find(id)?.deadline ?? 0)) return pump(id);
  const { session } = f;
  const read = { kind: 'job' as const, abort: new AbortController(), forTitle: false };
  f.read = read;
  const mine = () => store.followers.get(id) === f && f.read === read; // not stopped, nor of an earlier session
  const limit = setTimeout(() => read.abort.abort(), READ_WAIT_MS);
  store
    .call<{ state?: unknown; attempt?: unknown }>('GET', `/jobs/${job}`, undefined, { signal: read.abort.signal })
    .then(
      (answer) => {
        if (!mine() || !find(id)) return;
        f.read = null;
        if (typeof answer.state !== 'string' || typeof answer.attempt !== 'number') return pump(id);
        const jobState = { state: answer.state, attempt: answer.attempt };
        update(id, (r) => ({ jobState, recheck: r.recheck ? 'save' : null }));
        const now = find(id);
        // queued again elsewhere, or done since the save was read: the save is read again
        if (now?.ingestion && (now.recheck || AGAIN.has(jobState.state) || stale(now)))
          want(id, session, 'save', Date.now() + (now.recheck ? 0 : POLL_LATER_MS));
        pump(id);
        settleTitles(session);
      },
      (failure: unknown) => {
        if (!mine()) return;
        f.read = null;
        // a 401 ends the session: read again once the same user is back (resume); a 404 of a session that has ended
        // says nothing of this one (its job is read afresh when the home page shows)
        if (failure instanceof ApiFailure && failure.status === 401) return pump(id);
        if (failure instanceof ApiFailure && failure.status === 404 && store.current?.() !== session) return pump(id);
        if (failure instanceof ApiFailure && failure.status === 404) {
          // No such job for the browser's session: its row was cleared (only saving again is left), or the browser is
          // another account's now (signed in in another tab). Nothing of the receipt is read till the session is
          // checked (ADR-085); off the home page, till it shows.
          checkGone(id, f, 'job');
          return;
        }
        askJobAgain(id, session);
        pump(id);
      },
    )
    .finally(() => clearTimeout(limit));
}

/**
 * Its job is no longer there for this session (a 404 the session was checked for, or its retry's 404): a 404 of its job
 * being checked says nothing more (one that waits for the home page still holds the receipt till then), its follower
 * gives up a read of its job under way and drops one asked for; nothing else asks for its job (readSave: jobRead), and
 * a recheck goes on to its save's read, what was held made now; a title it was to settle is looked at again (the check
 * counted as a read under way). A recheck the home page begins again later still reads it afresh first (resume).
 */
function jobGone(id: number, session: number) {
  const kept = find(id);
  if (!kept) return;
  update(id, (r) => ({ jobState: { state: GONE, attempt: 0 }, recheck: r.recheck ? 'save' : null }));
  const f = store.followers.get(id);
  if (f) {
    if (f.check?.kind === 'job' && f.check.out) {
      f.check = null;
      markHeld(f);
    }
    if (f.read?.kind === 'job') {
      f.read.abort.abort();
      f.read = null;
    }
    f.job = null;
  }
  if (kept.recheck) want(id, session, 'save', Date.now());
  else pump(id); // its next read, its job's dropped
  settleTitles(session);
}

/** The receipts the page keeps, the rows not shown included (the list shows twelve rows): what the tests read. */
export const keptReceipts = (): readonly Receipt[] => store.receipts;
/** Whether a receipt's save is read no more for the session (its 404 checked): what the tests read. */
export const readNoMore = (id: number): boolean => store.unreadable.has(id);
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
      pause();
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
            if (now !== undefined && (receipt.session === now || store.verified === now))
              want(id, now, 'save', Date.now());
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
      settleTitles();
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
          // and the receipt stays in the store. Unanswered only while the page's session is still the one that asked
          // (another request's 401 may have ended it meanwhile).
          return not(!(failure instanceof ApiFailure && failure.status === 401) && current() === from);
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
      const { job } = receipt;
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
        // newer than a 404 of its job being checked: that check is void, what it held let go, a title it was to settle
        // looked at again (ADR-085 point 3)
        const voided = voidJobCheck(id);
        const session = store.current?.() ?? -1;
        if (session !== from && store.verified !== session) {
          // a session not checked (signed out since, or another): what the check held let go, nothing asked in it; a
          // title waits for the home page to show in the same user's session (resume)
          if (voided) pump(id);
          return;
        }
        want(id, session, queued ? 'save' : 'job', Date.now());
        if (voided) settleTitles(session);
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
                  update(id, () => ({ retrying: false })); // its row cleared
                  // in a session not checked (signed out since, or another), nothing is asked: the session it was asked
                  // in reads nothing (want), and the home page reads on in the same user's session (resume)
                  const session = store.current?.() ?? -1;
                  jobGone(id, session === from || store.verified === session ? session : from);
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
  // not refused by the server before, not asked and still unread since, its save not gone for the session (its
  // outcome could not be read).
  const refreshable = useCallback(
    (receipt: Receipt, item: IngestionItem) =>
      receipt.phase === 'saved' &&
      !store.unreadable.has(receipt.id) &&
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
        if (session !== from && store.verified === session) want(id, session, 'save', Date.now());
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
        want(id, session, 'save', Date.now());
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
                  if (store.current?.() === from && find(id)) want(id, from, 'save', Date.now());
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
