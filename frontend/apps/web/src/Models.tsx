import { useEffect, useId, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { ApiFailure } from './api.ts';
import { useLocale, useText } from './I18nProvider.tsx';
import type { MessageKey } from './i18n.ts';
import {
  type AISettings,
  type Done,
  type HostModel,
  answerProbe,
  keepOnlyFor,
  keepSave,
  keptProbe,
  markOutdated,
  outdatedSession,
  pendingSave,
  type Provider,
  type ProviderWrite,
  refusal,
  refused,
  type Role,
  sendProbe,
  type Slot,
  type Unsure,
  type Where,
  type Write,
  written,
} from './modelSaves.ts';
import { BudgetDialog } from './BudgetDialog.tsx';
import { HostDialog, type Remote, RemoteDialog } from './ModelDialogs.tsx';
import { ProbeDialog } from './ProbeDialog.tsx';
import { endingSaid, factOf, followed, jobOf, newKey, type Outcome, outcomeOf, probeOf, untestable } from './probes.ts';
import { useNotify } from './notices.tsx';
import { SessionEnded, type User, useApi, useSession } from './session.tsx';
import { ago, useNow, waited } from './timing.ts';
import { Button } from './ui/Button.tsx';
import { Pill, type PillTone } from './ui/Pill.tsx';
import { Switch } from './ui/Switch.tsx';

export type { AISettings, Provider } from './modelSaves.ts';

const WHERE: Record<Where, MessageKey> = {
  remote: 'settings.models.remote',
  host: 'settings.models.host',
  connector: 'settings.models.connector',
};
const ROLE: Record<Role, MessageKey> = {
  generation: 'settings.models.role.generation',
  embedding: 'settings.models.role.embedding',
  rerank: 'settings.models.role.rerank',
};
const MOST = 20; // AISettingsWrite.providers' maxItems
// ADR-042 point 6: the two generation slots set here, each with the places its entries may be in. The embedding and
// rerank slots are not set on this page: they are sent back as read.
const ROUTES: readonly { slot: Slot; name: MessageKey; note: MessageKey; places: readonly Where[] }[] = [
  {
    slot: 'generation_public',
    name: 'settings.models.public',
    note: 'settings.models.public_note',
    places: ['remote', 'host', 'connector'],
  },
  {
    slot: 'generation_private',
    name: 'settings.models.private',
    note: 'settings.models.private_note',
    places: ['host', 'connector'],
  },
];
const RETRY_MS = 3000; // a save not known to be made: the settings are read again after this, then twice as long, …
const RETRY_MOST_MS = 30_000; // … up to this
/** The UTC day of a time: the server counts the day's spend by it (ADR-036 point 5). */
const utcDay = (time: number) => new Date(time).toISOString().slice(0, 10);

/** ADR-042 point 3: one pill, by the first that holds of retired, switched off, then the last probe. */
function status(provider: Provider): [MessageKey, PillTone] {
  if (provider.retired) return ['settings.models.retired', 'warn'];
  if (!provider.enabled) return ['settings.models.off', 'plain'];
  if (provider.healthy === true) return ['settings.models.ok', 'ok'];
  if (provider.healthy === false) return ['settings.models.down', 'danger'];
  return ['settings.models.untested', 'plain'];
}

/**
 * Settings → Models (w18-settings, T029, ADR-042): the workspace's model entries as getAISettings gives them, with each
 * one's place, role, model, prices (cloud entries) and state, each switched on and off, and deleted, here. An entry the
 * server stopped running but that is still switched on is named above the table: while it is, the server refuses every
 * save of these settings, so the page holds them back and offers to switch all such entries off in one save; switching
 * off or deleting any of them switches them all off in the same save. Below the table, the routing: AI generation on
 * or off, which entry each of the two generation slots names, and the daily budget for cloud models with today's
 * spend.
 *
 * Every change is one whole setAISettings (ADR-042 point 7). A save whose outcome is not known shows only a note
 * until the settings are read again: a newer revision is shown, with a word to check the change; the same revision
 * means the save may still be on its way, so the same request is sent again with the same If-Match. That save is
 * kept in the page's memory with the user and workspace it was for: signed in again as them, it is settled the same
 * way; as anyone else, or in another workspace, it is dropped unsent and unmentioned.
 */
export function Models() {
  const text = useText();
  const { locale } = useLocale();
  const call = useApi();
  const notify = useNotify();
  const now = useNow();
  const { session, turn, recheck, current: epoch } = useSession();
  const me = session.state === 'in' ? { user: session.user.id, workspace: session.user.workspace_id } : null;
  const since = session.state === 'in' ? session.since : null;
  const token = session.state === 'in' ? session.user.csrf_token : null; // the one this page's writes carry
  const [settings, setSettings] = useState<AISettings | null>(null);
  const [doubt, setDoubt] = useState(false); // a save's outcome is not known: only the note shows
  const [busy, setBusy] = useState(false); // a save is on its way: the controls wait
  const [budgeting, setBudgeting] = useState(false); // the daily budget dialog is open
  // The dialog adding a cloud model or editing one (`entry`), or adding a model the instance runs, if one is open.
  const [form, setForm] = useState<{ kind: 'remote'; entry: Provider | null } | { kind: 'host' } | null>(null);
  // The cloud model being tested: as its dialog shows it, why it was opened again (it changed, or a request of it is
  // kept), and that request. Each showing of the dialog is numbered (`at`): shown anew for the entry as it is now, it
  // starts over.
  const [probing, setProbing] = useState<{
    entry: Provider;
    said: MessageKey | null;
    at: number;
    kept: { maxCost: number; key: string } | null;
  } | null>(null);
  const probes = useRef(0); // the number of the last one shown
  // A dialog waiting for the settings to be read again (409): done by the next reading that ends, whichever asked for it.
  const awaited = useRef<((answer: AISettings | null) => void) | null>(null);
  const reads = useRef(0); // the readings on their way
  // A test's answer wants the settings read again (`asked` then): a reading asked after that does it.
  const wanted = useRef<number | null>(null);
  const testing = useRef(new Set<string>()); // the entries whose test without a dialog is on its way
  const opener = useRef<HTMLElement | null>(null); // the button that opened a dialog
  const openedOn = useRef<string | null>(null); // the revision of the settings it was opened on
  const table = useRef<HTMLDivElement>(null); // the entries' table: where focus goes when the opener is gone
  const section = useRef<HTMLDivElement>(null); // the section as shown, to find an opener drawn anew
  const [unsaved, setUnsaved] = useState(0); // a dialog closed without a save: focus is given back as after one
  const regain = useRef<HTMLElement | null>(null); // where focus was when the save on its way was sent
  // The UTC day the settings shown were asked for on (Date.now when the request went): the server counts the day's
  // spend in its answer by it.
  const [shownOn, setShownOn] = useState<string | null>(null);
  const shownDay = useRef<string | null>(null); // the same, for an answer that comes between two showings
  // The latest reading, while it is on its way; `drop` makes its answer and failure change nothing.
  const reading = useRef<{ number: number; on: string; drop: () => void } | null>(null);
  const refreshing = useRef<typeof reading.current>(null); // the reading asked for a new day's spend, the same
  const refreshFailed = useRef(false); // a reading of a new day failed: said once, then tried again quietly
  const sending = useRef(false); // the same, at once (a second click in the same turn)
  const inflight = useRef<Unsure | null>(null); // the save on its way, kept as not known if the page is left
  const page = useRef(0); // the page's showing: left and brought back is another, and earlier answers are not its
  const heading = useId();
  const routes = useId();
  const asked = useRef(0); // the latest reading asked for: an earlier one answered later is old
  const opened = useRef(new AbortController()); // this opening of the section; aborted when it closes
  const away = useRef(false); // the page has been left: what comes now is not shown
  const left = useRef(new AbortController()); // this showing of the page; aborted when it is left
  const asking = useRef(false); // the page is asking who is signed in, to take that session
  const retry = useRef<{ timer?: ReturnType<typeof setTimeout>; wait: number }>({ wait: RETRY_MS });

  const show = (answer: AISettings, on: string) => {
    if (away.current) return;
    setSettings(answer);
    setShownOn(on);
    shownDay.current = on;
  };
  // A reading ended (null: it failed, and said so): a dialog waiting for one is done by it.
  const landed = (answer: AISettings | null) => {
    const then = awaited.current;
    awaited.current = null;
    then?.(answer);
  };
  /**
   * Reads the settings; `then`, given, decides what a reading means instead of showing it. `still`, given, says whether
   * the reading is still wanted when it ends: one that is not ends as one dropped does, giving nothing to a test or a
   * dialog waiting for a reading (those are read for again: catchUp).
   */
  const read = (then?: (answer: AISettings, on: string) => void, failed?: () => void, still?: () => boolean) => {
    const mine = ++asked.current;
    reads.current += 1;
    const after = () => wanted.current !== null && mine > wanted.current; // asked after a test wanted one
    const on = utcDay(Date.now());
    let dropped = false;
    reading.current = { number: mine, on, drop: () => (dropped = true) };
    const closed = opened.current.signal;
    const stale = () => mine !== asked.current || closed.aborted || away.current; // taken over, closed or left
    const over = () => {
      if (reading.current?.number === mine) reading.current = null;
    };
    const used = () => !stale() && !dropped && (still?.() ?? true);
    waited((signal) => call<AISettings>('GET', '/settings/ai', undefined, { signal, stale, status: 200 }), closed).then(
      (answer) => {
        over();
        reads.current -= 1;
        if (used()) {
          if (after()) wanted.current = null;
          (then ?? show)(answer, on);
          landed(answer);
        }
        catchUp();
      },
      (failure: unknown) => {
        over();
        // The sign-in page answers a session that ended; anything else is the server not reached or not able. A
        // reading another has taken over from, or one of a section closed or a page left, says nothing; nor does one
        // dropped or no longer wanted (a 401 to it still ends the session: it is not stale to useApi).
        reads.current -= 1;
        if (used() && !(failure instanceof SessionEnded)) {
          if (after()) wanted.current = null; // said: not asked again and again
          if (failed) failed();
          else notify('auth.unavailable', 'warn');
          landed(null);
        }
        catchUp();
      },
    );
  };
  /** One setAISettings, sent in `showing`: an answer that comes after the page was left is not its. */
  const put = (body: Write, revision: string, showing: number) =>
    waited(
      (signal) =>
        call<AISettings>('PUT', '/settings/ai', body, {
          signal,
          headers: { 'If-Match': `"${revision}"` },
          status: 200, // any other yes is outside the contract: not known
          // A 401 then ends no session: the save is judged when the page is back, by who is signed in then.
          stale: () => showing !== page.current,
        }),
      opened.current.signal,
    );
  const settled = (answer: AISettings, on: string, notices: Done[] = []) => {
    keepSave(null);
    setDoubt(false);
    retry.current.wait = RETRY_MS;
    show(answer, on);
    for (const [key, values] of notices) notify(key, 'plain', values);
    catchUp();
  };
  // A yes whose body never came whole: the save was made, but what it made is not known until it is read.
  const madeUnseen = (notices: Done[]) => {
    keepSave(null);
    setDoubt(false);
    retry.current.wait = RETRY_MS;
    setSettings(null); // the settings read before are not the ones kept now
    read();
    for (const [key, values] of notices) notify(key, 'plain', values);
  };
  const closed = () => opened.current.signal.aborted || away.current; // settled when the section is open again
  /**
   * The reading a test's answer wanted, or one for a dialog waiting on a 409 that none on its way will end (the reading
   * it asked for was taken over by one dropped or no longer wanted when it ended), once nothing else on its way gives it
   * or would be taken over by it: no save on its way or not known (its own reading, or its answer, shows the settings;
   * a reading now would take over the one that judges it), no reading on its way (a 412's, with its word; the next is
   * asked when it ends).
   */
  const catchUp = () => {
    if (wanted.current === null && awaited.current === null) return;
    if (sending.current || pendingSave() !== null || reads.current > 0) return;
    if (!closed() && epoch() === since) read();
  };
  const later = () => {
    if (closed()) return;
    retry.current.timer = setTimeout(settle, retry.current.wait);
    retry.current.wait = Math.min(retry.current.wait * 2, RETRY_MOST_MS);
  };
  /**
   * Signed in as someone else since a save was kept: the page takes that session, and Root opens the section again for
   * it. Until the server says who that is, nothing is shown, and it is asked again as a reading is: one asking at a
   * time, given up when the page is left or the section closed (it holds the sign-ins back while it asks).
   */
  const takeOver = (first = true) => {
    if (asking.current) return; // the one asking goes on when it has its answer
    asking.current = true;
    const from = epoch();
    const leaving = left.current.signal;
    void recheck(from, AbortSignal.any([leaving, opened.current.signal])).then(() => {
      asking.current = false;
      if (closed() || epoch() !== from) return; // taken, or the section closed or the page left
      // Given up as the page was left, and it is back: asked again now.
      if (leaving.aborted) takeOver(first);
      else {
        if (first) notify('auth.unavailable', 'warn');
        retry.current.timer = setTimeout(() => takeOver(false), retry.current.wait);
        retry.current.wait = Math.min(retry.current.wait * 2, RETRY_MOST_MS);
      }
    });
  };
  /**
   * Who is signed in, then the settings, in one turn of the sign-ins and sign-outs (no tab signs in or out between): a
   * save kept for one user and workspace is judged only by their settings (ADR-042 point 7). Signed in as someone else
   * since (another tab), the save is dropped, unsent and unmentioned, and the page takes that session. A change of
   * account after the turn, before a resend arrives, is refused by the server: the resend carries this session's CSRF
   * token (backend/app/auth.py checks it before anything else). Where the browser has no Web Locks, the turn holds back
   * only this page's sign-ins: so who is signed in is asked again after the settings, and the reading counts only if
   * it is the same session (its CSRF token is its secret's HMAC), no tab having signed in or out meanwhile.
   */
  const readAs = (kept: Unsure, then: (current: AISettings, on: string) => void) => {
    const mine = ++asked.current;
    let on = ''; // the UTC day the settings were asked for on
    const closed = opened.current.signal;
    const leaving = left.current.signal;
    const stale = () => mine !== asked.current || closed.aborted || away.current;
    turn(async (limit) => {
      // Given up when the page is left: the turn then holds the sign-ins back no longer.
      const signal = AbortSignal.any([limit, closed, leaving]);
      const who = () => call<User>('GET', '/auth/me', undefined, { signal, stale, status: 200 });
      const theirs = (user: User) => user.id === kept.user && user.workspace_id === kept.workspace;
      const before = await who();
      if (!theirs(before)) return 'other' as const;
      on = utcDay(Date.now());
      const current = await call<AISettings>('GET', '/settings/ai', undefined, { signal, stale, status: 200 });
      const after = await who();
      // Someone else by then: dropped as well. The same user and workspace in another session: read again.
      if (!theirs(after)) return 'other' as const;
      return after.csrf_token === before.csrf_token ? current : ('moved' as const);
    }).then(
      (current) => {
        if (stale()) return;
        // Another session came in while the settings were read: they are read again, and judged then.
        if (current === 'moved') later();
        else if (current === 'other') {
          keepSave(null);
          setDoubt(false);
          setSettings(null);
          markOutdated(since); // remembered past this opening: the section reads nothing in this session
          retry.current.wait = RETRY_MS;
          takeOver();
        } else then(current, on);
      },
      (failure: unknown) => {
        if (!stale() && !(failure instanceof SessionEnded)) later(); // read again later, saying nothing
      },
    );
  };
  /** Reads the settings to learn what became of the save kept unsettled, and acts on it (ADR-042 point 7). */
  const settle = () => {
    const found = pendingSave();
    if (!found || closed()) return;
    // A try starts: the wait after a refusal for the token, if there was one, is over.
    const { refused: over, ...kept } = found;
    if (over) keepSave(kept);
    readAs(kept, (current, on) => {
      if (current.revision !== kept.revision) {
        // Something was saved since: maybe this, maybe another's. Shown, with a word to look; never replayed.
        settled(current, on);
        notify('settings.models.check_change', 'warn');
        return;
      }
      if (!kept.again) {
        // A resend was refused for the instance's missing key, and nothing was saved since: it is not sent again.
        settled(current, on);
        notify('settings.models.key_unavailable', 'warn');
        return;
      }
      // Still the revision it named: it may yet arrive. Sent again as it was, its If-Match lets one of the two in.
      // An answer that comes after the page was left is not acted on: the save is judged again when it is back.
      // A session taken meanwhile (its CSRF token already the one sent) is not this page's: the save stays kept, for
      // the opening of that session to keep or drop.
      if (epoch() !== since) return;
      const showing = page.current;
      const sent = utcDay(Date.now());
      put(kept.body, kept.revision, showing).then(
        (answer) => {
          if (showing === page.current) settled(answer, sent, kept.done);
        },
        (failure: unknown) => {
          if (showing !== page.current) return;
          // No answer, or none of the operation's: still not known. 412: saved since, so the reading shows it, with a
          // word to look. 503 (the missing key): refused before the revision was looked at, so it says nothing of the
          // first; read again, and judged by that. 409 or 422: the first is judged by the same settings, so it is not
          // saved either. 403 or 429: this one was not handled. 401: kept for whoever signs in again.
          if (failure instanceof ApiFailure && failure.status === 200) madeUnseen(kept.done);
          else if (!refused(failure)) later();
          else if (failure.status === 412) settle();
          else if (failure.status === 503) {
            keepSave({ ...kept, again: false });
            settle();
          } else if (failure.status === 409 || failure.status === 422) {
            settled(current, on);
            notify(refusal(failure), 'warn');
          } else if (failure.code === 'csrf_failed' && token !== null) {
            // Refused for this page's token: who is signed in is asked (useApi), and the section opened again for
            // that session. Given this very token again, that opening waits out what is left of this wait.
            const wait = retry.current.wait;
            later();
            keepSave({ ...kept, refused: { token, at: Date.now() + wait, wait: retry.current.wait } });
          } else if (!(failure instanceof SessionEnded)) later();
        },
      );
    });
  };
  /**
   * One whole save: `change` turns the settings as read into what to send; `done`, the notices once it is made; `from`,
   * where focus goes back to when it ends (where it is now, unless said).
   */
  const save = (change: (body: Write) => Write, done: Done[] = [], from: Element | null = document.activeElement) => {
    // A session just taken (its CSRF token is the one requests carry now) before this page of the last one is
    // replaced: what it shows is not that session's to send.
    if (settings === null || me === null || sending.current || epoch() !== since) return;
    const body = change(written(settings));
    const late = settings.providers.find(
      (each) => each.retired && body.providers.some((p) => p.id === each.id && p.enabled),
    );
    if (late) {
      notify('settings.models.retired_first', 'warn', { name: late.name }); // the server would refuse it
      return;
    }
    sending.current = true;
    setBusy(true);
    regain.current = from instanceof HTMLElement ? from : null;
    asked.current += 1; // a reading on its way was asked before this save: its answer would not show it
    const unsure: Unsure = { ...me, body, revision: settings.revision, done, again: true };
    inflight.current = unsure;
    // An answer that comes after the page was left is not acted on: the save was kept as not known then (`hidden`).
    const showing = page.current;
    const sent = utcDay(Date.now());
    put(body, unsure.revision, showing)
      .then(
        (answer) => {
          if (showing !== page.current) return;
          inflight.current = null;
          settled(answer, sent, done);
        },
        (failure: unknown) => {
          if (showing !== page.current) return;
          inflight.current = null;
          if (failure instanceof SessionEnded) return;
          if (failure instanceof ApiFailure && failure.status === 200) madeUnseen(done);
          else if (refused(failure) && failure.status === 412) {
            // Not replayed: the newer settings may not want it. The ones read are known to be old, so nothing more is
            // saved from them; the word comes with the newer ones.
            setSettings(null);
            read(
              (answer, on) => {
                show(answer, on);
                notify('settings.models.changed_elsewhere', 'warn');
              },
              () => {
                notify('settings.not_saved', 'warn');
                notify('auth.unavailable', 'warn');
              },
            );
          } else if (refused(failure)) notify(refusal(failure), 'warn');
          else {
            keepSave(unsure);
            setDoubt(true);
            settle();
          }
        },
      )
      .finally(() => {
        if (showing !== page.current) return; // the page was left: `hidden` let the controls go
        sending.current = false;
        setBusy(false);
        catchUp();
      });
  };

  useEffect(() => {
    const opening = new AbortController();
    opened.current = opening;
    away.current = false;
    // A save kept for another user or another workspace is dropped: not sent, not mentioned.
    if (me) keepOnlyFor(me.user, me.workspace);
    const start = () => {
      const kept = pendingSave();
      if (since !== null && outdatedSession() === since) takeOver();
      else if (kept?.refused && kept.refused.token === token) {
        // A resend refused for this very token: tried again when its wait is over, not at once. The mark stays until
        // that try starts, so an opening again before then (a remount, the section left and back) waits as well. A
        // clock set back waits no longer than the wait after that try; the time so set is kept, so an opening again
        // waits only for what is left of it.
        const now = Date.now();
        const remaining = Math.min(Math.max(kept.refused.at - now, 0), kept.refused.wait);
        keepSave({ ...kept, refused: { ...kept.refused, at: now + remaining } });
        retry.current.wait = kept.refused.wait;
        retry.current.timer = setTimeout(settle, remaining);
        setDoubt(true);
      } else if (kept) {
        setDoubt(true);
        settle();
      } else read();
    };
    // A page left (maybe kept in the back-forward cache) shows nothing of these settings when it comes back, and no
    // answer to a request sent before: the account or the workspace may have changed by then. Brought back, it reads
    // them again and shows only what that reading gives.
    const hidden = () => {
      away.current = true;
      left.current.abort();
      asked.current += 1;
      page.current += 1;
      clearTimeout(retry.current.timer);
      // A save still on its way is not known now: when the page is back, it is judged as any other.
      if (inflight.current) keepSave(inflight.current);
      inflight.current = null;
      sending.current = false;
      flushSync(() => {
        setSettings(null); // now: a page kept in the back-forward cache is kept as it is
        setBusy(false);
        setBudgeting(false); // the budget being changed is not shown either, nor opened again when the page is back
        setForm(null); // nor an entry being added or edited
        setProbing(null); // nor one being tested
        awaited.current = null;
        wanted.current = null; // brought back, the settings are read anew
      });
    };
    // A save kept from before is settled with the page's session, as at the start: if another tab has signed in since,
    // the resend carries this session's CSRF token and is refused (403 csrf_failed); the page then asks who is signed
    // in, and Root opens the section again for that session, which drops the save unless it is the same user and
    // workspace.
    const back = (event: PageTransitionEvent) => {
      if (!event.persisted) return;
      away.current = false;
      left.current = new AbortController();
      start();
    };
    start();
    window.addEventListener('pagehide', hidden);
    window.addEventListener('pageshow', back);
    return () => {
      opening.abort();
      clearTimeout(retry.current.timer);
      // Closed with a save on its way (the section left, or opened again for a new session): it is not known now, and
      // the next opening judges it; its answer, coming later, is not acted on.
      page.current += 1;
      if (inflight.current) keepSave(inflight.current);
      inflight.current = null;
      window.removeEventListener('pagehide', hidden);
      window.removeEventListener('pageshow', back);
    };
    // Opened once per session: Root keys the settings page by it, so another session is another opening. What the
    // effect calls reads only refs and functions that do not change, and `me` and `since` are the session's.
  }, []);

  // The controls wait while a save is on its way, and a browser moves focus off a control it disables (a dialog also
  // closes onto a button that waits, or one gone): once the save ends, or the dialog is closed, focus goes back, unless
  // it was put elsewhere. While no settings show (a 412's reading, a save not known), it waits for them. An opener drawn
  // anew is found by what it opens; one gone (the last model the instance runs added, its entry deleted) or waiting
  // still (the 20th entry added) cannot take it: the table does.
  useEffect(() => {
    if (busy || settings === null || doubt) return;
    const from = regain.current;
    regain.current = null;
    if (from === null || (document.activeElement !== null && document.activeElement !== document.body)) return;
    const opens = from.dataset.opens;
    const again = from.isConnected
      ? from
      : [...(section.current?.querySelectorAll<HTMLElement>('[data-opens]') ?? [])].find(
          (each) => opens !== undefined && each.dataset.opens === opens,
        );
    if (again && !again.matches(':disabled')) again.focus();
    else table.current?.focus();
  }, [busy, unsaved, settings, doubt]);

  // The day's spend shown is that of the UTC day the settings shown were asked for on. On any other day, the budget
  // row says nothing of it until settings asked for on this one are shown: they are read, unless a reading of this day
  // is on its way already. A save's answer is awaited first (one sent this day is this day's), and one not known shows
  // no settings. The day is the time's now, not `now`'s, which only says when to look again (every 15 seconds): a
  // reading asked just after midnight is of this day before `now` gets there, and settings asked for before the
  // device's clock was set back across midnight are of another day than this.
  const at = Date.now(); // one reading of the clock for the day and for the next midnight shown
  const today = utcDay(at);
  const current = shownOn === today;
  useEffect(() => {
    if (current) {
      refreshFailed.current = false;
      // The clock set back to the day shown: the reading asked for another day's spend, still on its way, is dropped,
      // or a new day would wait for it (asked for while the clock ran ahead, it may hold the day before's spend). Any
      // other reading is wanted for what it reads, whatever the day.
      const going = refreshing.current;
      if (going !== null && going === reading.current && going.number === asked.current && going.on !== today) {
        going.drop();
        reading.current = null;
        // A test's dialog waiting on a 409 is done by the next reading that ends, but not by one dropped: the settings
        // are read again for it (it took over the 409's own reading, if that was still on its way).
        if (awaited.current !== null) read();
      }
      return;
    }
    if (settings === null || busy || doubt) return;
    const going = reading.current;
    if (going !== null && going.number === asked.current && going.on === today) return;
    // When the answer comes, the settings shown may be of the day it is by then (the clock was set back to their day
    // meanwhile, and the page has not looked yet): the reading then ends as one dropped does, saying nothing.
    const needed = () => shownDay.current !== utcDay(Date.now());
    read(
      undefined,
      () => {
        if (!refreshFailed.current) notify('auth.unavailable', 'warn');
        refreshFailed.current = true; // tried again, quietly, when the time is worked out next
      },
      needed,
    );
    refreshing.current = reading.current;
    // `now` is here for that next try; `read` and `notify` read only refs and state setters.
  }, [current, settings, busy, doubt, today, now]);

  // Prices in US dollars as the interface language writes them, with as many decimals as were entered (up to four).
  const dollars = new Intl.NumberFormat(locale, {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  });
  const prices = (provider: Provider) =>
    provider.input_price === null || provider.output_price === null
      ? text('settings.models.no_price')
      : text('settings.models.price', {
          input: dollars.format(provider.input_price),
          output: dollars.format(provider.output_price),
        });

  if (doubt) {
    // Not known whether the save was made: the settings shown before may no longer be the ones kept, so none are shown.
    return (
      <div className="stack">
        <section className="panel">
          <h2 className="panel__head">{text('settings.section.models')}</h2>
          <div className="panel__body">
            <p className="note note--warn">{text('settings.models.save_unknown')}</p>
          </div>
        </section>
      </div>
    );
  }
  if (settings === null) return null;
  const providers = settings.providers;
  const late = providers.filter((each) => each.enabled && each.retired);
  const retired = new Set(providers.filter((each) => each.retired).map((each) => each.id));
  // Retired entries are switched off together or not at all: one at a time, each would hold back the save of the rest.
  const allOff = (body: Write): Write => ({
    ...body,
    providers: body.providers.map((each) =>
      each.id !== undefined && retired.has(each.id) ? { ...each, enabled: false } : each,
    ),
  });
  const toggle = (provider: Provider) => {
    if (provider.retired && !provider.enabled) notify('settings.models.retired_on', 'warn');
    else if (provider.retired) save(allOff, [['settings.models.retired_off']]);
    else
      save((body) => ({
        ...body,
        providers: body.providers.map((each) => (each.id === provider.id ? { ...each, enabled: !each.enabled } : each)),
      }));
  };
  // Deleted with no question asked (the prototype's way); the slots naming it are cleared in the same save.
  const remove = (provider: Provider) => {
    const others = provider.retired && late.some((each) => each.id !== provider.id);
    const done: Done[] = [['settings.models.deleted']];
    if (others) done.push(['settings.models.retired_off']);
    save((body) => {
      const after = provider.retired ? allOff(body) : body;
      return {
        ...after,
        providers: after.providers.filter((each) => each.id !== provider.id),
        routing: Object.fromEntries(
          Object.entries(after.routing).map(([slot, id]) => [slot, id === provider.id ? null : id]),
        ) as Write['routing'],
      };
    }, done);
  };
  // A slot offers the generation entries that are switched on and not retired, in the places it allows. The entry it
  // names now stays an option whatever its state, so the slot shows as it is (ADR-042 point 6).
  const choices = (slot: Slot, places: readonly Where[]) =>
    providers.filter(
      (each) =>
        each.id === settings.routing[slot] ||
        (each.role === 'generation' && each.enabled && !each.retired && places.includes(each.location)),
    );
  const route = (slot: Slot, id: string | null) =>
    save((body) => ({ ...body, routing: { ...body.routing, [slot]: id } }), [['settings.models.routed']]);
  // ADR-042 point 6, the daily budget: amounts in US dollars with two decimals, as the interface language writes them;
  // the day is UTC's (ADR-036 point 5), so cloud calls resume at the next UTC midnight, said in local time.
  const money = new Intl.NumberFormat(locale, {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const budget = settings.daily_budget;
  // Held back before a dialog opens, as the prototype's stop(): what is entered there could not be saved.
  const opens = (button: HTMLElement, open: () => void) => {
    const first = late[0];
    if (first) notify('settings.models.retired_first', 'warn', { name: first.name });
    else {
      opener.current = button;
      openedOn.current = settings.revision;
      open();
    }
  };
  // What a dialog saves is judged by the settings it was opened on (ADR-042 point 8: confirmed after the settings were
  // read anew, it goes the way of a 412). Read anew since (a new day's reading), it is not saved: the settings shown are
  // the newer ones, and the word says so; `stale` says the same of what the reading changed outside the settings' own
  // revision (the instance's models). Otherwise it is one whole save.
  const fromDialog = (change: (body: Write) => Write, stale = false) => {
    if (stale || settings.revision !== openedOn.current) notify('settings.models.changed_elsewhere', 'warn');
    else save(change, [], opener.current);
  };
  // A dialog closed, saved or not: focus goes back to its opener (above).
  const closes = (close: () => void) => () => {
    regain.current = opener.current;
    setUnsaved((count) => count + 1);
    close();
  };
  // ADR-042 point 4. The instance's models no entry has yet: a host entry is one of them when all four fields are the
  // same and it is not retired (a retired one is by its stored address no model the instance runs, though the address
  // shown, its user part left out, may read as one).
  const same = (one: HostModel, other: HostModel) =>
    one.base_url === other.base_url &&
    one.provider_type === other.provider_type &&
    one.role === other.role &&
    one.model_name === other.model_name;
  const free = settings.host_models.filter(
    (model) => !providers.some((each) => each.location === 'host' && !each.retired && same(each, model)),
  );
  const full = providers.length >= MOST;
  const add = (entry: ProviderWrite, stale = false) =>
    fromDialog((body) => ({ ...body, providers: [...body.providers, entry] }), stale);
  const addRemote = (remote: Remote) =>
    add({
      ...remote,
      location: 'remote',
      role: 'generation',
      provider_type: 'openai_compatible',
      connector_id: null,
      enabled: true,
    });
  // The instance's models come from its configuration, not the settings: a reading may drop the one chosen though the
  // settings' revision is the same. It is then no model to add.
  const addHost = (model: HostModel, name: string) =>
    add(
      { ...model, name, location: 'host', connector_id: null, enabled: true, input_price: null, output_price: null },
      !free.some((each) => same(each, model)),
    );
  /**
   * One testAIProvider (ADR-042 point 5), given up when the section closes, the page is left or `over` (the dialog that
   * sent it closed). Its answer then says nothing (null), nor does it end the session: what became of the test shows
   * when the settings are read again. A session just taken before this page of the last one is replaced sends nothing:
   * the entry shown is not that session's to test (as for saves).
   */
  const ask = (entry: Provider, maxCost: number, key: string, over?: AbortSignal): Promise<Outcome | null> => {
    if (epoch() !== since) return Promise.resolve(null);
    // Recorded as it is sent, in whose name, and so not known until an answer says (the test of the entry, pressed
    // again meanwhile, sends it again as it was): a later request of the entry replaces it, and this one's answers then
    // change nothing. Each answer is recorded whatever became of the page meanwhile (a request given up as the dialog
    // closed or the page was left may have been queued all the same), and judged with what the request's other
    // sendings came to by then, as the answers of two sendings may come in any order.
    const sending = me && sendProbe({ ...me, entry: entry.id, version: entry.version, key, maxCost });
    // A receipt is recorded only if it came whole: one that did not cannot be followed.
    const answered = (outcome: Outcome, receipt?: unknown) =>
      sending ? answerProbe(key, sending, outcome, factOf(outcome), jobOf(receipt) ? receipt : undefined) : null;
    const showing = page.current;
    const gone = () => showing !== page.current || closed() || epoch() !== since || over?.aborted === true;
    return waited(
      (signal) =>
        call<unknown>('POST', '/settings/ai/test', probeOf(entry, maxCost), {
          signal,
          headers: { 'Idempotency-Key': key },
          status: 202, // any other yes is outside the contract: not known
          stale: gone,
        }),
      AbortSignal.any([opened.current.signal, left.current.signal, ...(over ? [over] : [])]),
    )
      .then(
        (receipt) => {
          const known = answered('queued', receipt);
          // Its job is followed, by this receipt or, if it did not come whole, by another sending's that did.
          const own = jobOf(receipt) !== null || known === null || known === 'maybe' || !('queued' in known);
          if (!gone()) follow(entry, own ? receipt : known.queued);
          return 'queued' as const;
        },
        (failure: unknown): Outcome => {
          const alone = outcomeOf(failure); // what it says of this sending
          const known = answered(alone);
          if (known !== null && known !== 'maybe' && 'queued' in known) {
            // A sending of it was queued (this one, its receipt not come whole, or another), and so was the request:
            // whatever this answer says, its job is followed.
            if (!gone()) follow(entry, known.queued);
            return 'queued';
          }
          // It says none of the request's sendings is queued, or no other is known: as it says. (A session it ended
          // leaves the page: the outcome is not acted on, as `gone`.)
          if (factOf(alone) === 'never' || known === null) return alone;
          if (known === 'maybe') return outcomeOf(failure, true); // another may be queued: a refusal says nothing of it
          return known.never; // an answer that came after it was sent said none will be
        },
      )
      .then((outcome) => (gone() ? null : outcome));
  };
  /**
   * A queued test is followed (ADR-042 point 5): its job is read until it ends, its end is said, and the settings are
   * read again. Leaving the page or closing the section stops it; the status shows the outcome once they are read. A
   * job that can no longer be read stops it too, and the settings are not read for it: the browser's session may be
   * another account's now (signed in from another tab), and they would be that account's.
   */
  const follow = (entry: Provider, receipt: unknown) => {
    const job = jobOf(receipt);
    if (job === null) return; // the receipt did not come whole: the status shows the outcome once read
    const showing = page.current;
    const gone = () => showing !== page.current || closed() || epoch() !== since;
    void followed(
      (signal) =>
        waited(
          (limit) => call<unknown>('GET', job.path, undefined, { signal: limit, stale: gone, status: 200 }),
          signal,
        ),
      job.id,
      AbortSignal.any([opened.current.signal, left.current.signal]),
    ).then((ending) => {
      if (ending === null || ending === 'lost' || gone()) return;
      const said = endingSaid(ending);
      if (said !== null) notify(said, said === 'settings.models.probe.ok' ? 'plain' : 'danger', { name: entry.name });
      reread();
    });
  };
  // The settings read again for a test's answer: now, or once what is on its way has ended (catchUp).
  const reread = () => {
    wanted.current = asked.current;
    catchUp();
  };
  // The test dialog closed: a reading it waited for no longer opens it again.
  const endProbe = closes(() => {
    awaited.current = null;
    setProbing(null);
  });
  /**
   * A cloud model changed since its dialog was shown (409): the settings are read again, the dialog waiting, sending
   * nothing. The next reading that ends (this one, or one that took over from it) decides: the dialog shows the entry
   * as it is now, to be confirmed anew (with a new key), unless that cannot be tested or the reading failed: it then
   * goes, saying the model changed (a failed day's reading may have said nothing this time). No save is on its way
   * while the dialog is open.
   */
  const changed = (entry: Provider) => {
    awaited.current = (answer) => {
      const now = answer?.providers.find((each) => each.id === entry.id);
      if (answer !== null && now?.location === 'remote' && untestable(now, answer.enabled) === null)
        setProbing({ entry: now, said: 'settings.models.probe.changed', at: ++probes.current, kept: null });
      else {
        endProbe();
        notify('settings.models.probe.changed', 'danger');
      }
    };
    read();
  };
  // A test's answer, but a cloud model's dialog keeps those it acts on itself (too small an amount, no answer).
  const tested = (entry: Provider, outcome: Outcome) => {
    if (outcome === 'queued') notify('settings.models.probe.testing', 'plain', { name: entry.name });
    else if (outcome === 'gone' || outcome === 'refused') {
      reread();
      notify('settings.models.probe.refused', 'danger');
    } else if (outcome === 'changed' || outcome === 'short') {
      // A model the instance runs has no dialog: the settings are read again, and it is tested when pressed again. It
      // costs nothing, so too small an amount (judged before the version) says it is a cloud model now: once read, its
      // Test opens the dialog, to be confirmed at its prices.
      reread();
      notify('settings.models.probe.changed', 'danger');
    } else if (outcome === 'not_sent') notify('settings.models.probe.not_sent', 'danger');
    else if (outcome === 'unknown') notify('settings.models.probe.lost', 'danger');
  };
  // A cloud model is tested once its dialog is confirmed; a model the instance runs costs nothing, so it is asked for at
  // once, with nothing to spend (ADR-036 point 6), and pressed again while that is on its way, nothing more is sent.
  // A test kept, its outcome not known, for the entry as it is (the same version): its dialog opens with its amount
  // locked, or (a model the instance runs) it is sent again at once; either way with its key (ADR-042 point 5).
  const test = (button: HTMLElement, entry: Provider) => {
    const kept = me && keptProbe(me.user, me.workspace, entry);
    if (entry.location === 'remote') {
      opener.current = button;
      setProbing({ entry, said: kept ? 'settings.models.probe.unknown' : null, at: ++probes.current, kept });
      return;
    }
    if (testing.current.has(entry.id)) return;
    testing.current.add(entry.id);
    void ask(entry, kept?.maxCost ?? 0, kept?.key ?? newKey()).then((outcome) => {
      testing.current.delete(entry.id);
      if (outcome !== null) tested(entry, outcome);
    });
  };
  const edit = (entry: Provider, remote: Remote) =>
    fromDialog((body) => ({
      ...body,
      providers: body.providers.map((each) => (each.id === entry.id ? { ...each, ...remote } : each)),
    }));
  const midnight = new Date(at);
  midnight.setUTCHours(24, 0, 0, 0);
  const resume = new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(
    midnight,
  );
  return (
    <div className="stack" ref={section}>
      <section className="panel">
        <div className="panel__bar">
          <h2 id={heading}>{text('settings.section.models')}</h2>
          <span className="inline">
            <Button
              small
              disabled={busy || full}
              title={full ? text('settings.models.full') : undefined}
              data-opens="remote"
              onClick={(event) => opens(event.currentTarget, () => setForm({ kind: 'remote', entry: null }))}
            >
              {text('settings.models.add_remote')}
            </Button>
            {free.length > 0 && (
              <Button
                small
                disabled={busy || full}
                title={full ? text('settings.models.full') : undefined}
                data-opens="host"
                onClick={(event) => opens(event.currentTarget, () => setForm({ kind: 'host' }))}
              >
                {text('settings.models.add_host')}
              </Button>
            )}
          </span>
        </div>
        {(late.length > 0 || full) && (
          <div className="panel__body stack">
            {late.map((each) => (
              <p key={each.id} className="note note--warn">
                {text('settings.models.retired_note', { name: each.name })}
              </p>
            ))}
            {late.length > 0 && (
              <div className="inline">
                <Button small disabled={busy} onClick={() => save(allOff, [['settings.models.retired_off']])}>
                  {text('settings.models.retired_off_all')}
                </Button>
              </div>
            )}
            {full && <p className="note">{text('settings.models.full')}</p>}
          </div>
        )}
        {/* A narrow screen scrolls the table sideways: the keyboard reaches it and scrolls it with the arrow keys. */}
        <div ref={table} className="table-wrap" tabIndex={0} role="region" aria-labelledby={heading}>
          <table className="table">
            <thead>
              <tr>
                <th>{text('settings.models.name')}</th>
                <th>{text('settings.models.where')}</th>
                <th>{text('settings.models.role')}</th>
                <th>{text('settings.models.model')}</th>
                <th>{text('settings.models.status')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {providers.length === 0 && (
                <tr>
                  <td colSpan={6} className="muted">
                    {text('settings.models.empty')}
                  </td>
                </tr>
              )}
              {providers.map((each) => {
                const [state, tone] = status(each);
                const why = untestable(each, settings.enabled);
                return (
                  <tr key={each.id}>
                    <td>
                      <span className="inline">
                        {each.name}
                        {each.provider_type === 'fake' && (
                          <span className="tag" title={text('settings.models.fake_note')}>
                            {text('settings.models.fake')}
                          </span>
                        )}
                      </span>
                    </td>
                    <td>{text(WHERE[each.location])}</td>
                    <td>{text(ROLE[each.role])}</td>
                    <td>
                      <span className="scope">{each.model_name}</span>
                      {each.location === 'remote' && <small>{prices(each)}</small>}
                    </td>
                    <td>
                      <Pill tone={tone}>{text(state)}</Pill>
                      {each.last_checked_at !== null && (
                        <small>
                          {text('settings.models.checked', { time: ago(locale, each.last_checked_at, now) })}
                        </small>
                      )}
                    </td>
                    <td>
                      <span className="inline">
                        <Switch on={each.enabled} label={each.name} disabled={busy} onChange={() => toggle(each)} />
                        {each.location !== 'connector' && (
                          <Button
                            small
                            disabled={busy || why !== null}
                            title={why === null ? undefined : text(why)}
                            data-opens={`test ${each.id}`}
                            onClick={(event) => test(event.currentTarget, each)}
                          >
                            {text('settings.models.test')}
                          </Button>
                        )}
                        {each.location === 'remote' && (
                          <Button
                            small
                            variant="ghost"
                            disabled={busy}
                            data-opens={`edit ${each.id}`}
                            onClick={(event) =>
                              opens(event.currentTarget, () => setForm({ kind: 'remote', entry: each }))
                            }
                          >
                            {text('settings.models.edit')}
                          </Button>
                        )}
                        {each.location !== 'connector' && (
                          <Button small variant="ghost" disabled={busy} onClick={() => remove(each)}>
                            {text('settings.models.delete')}
                          </Button>
                        )}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="panel__foot">{text('settings.models.host_note')}</p>
      </section>
      <section className="panel">
        <h2 className="panel__head">{text('settings.models.routing')}</h2>
        <div className="panel__body">
          <div className="setrow">
            <div>
              {text('settings.models.ai')}
              <small>{text('settings.models.ai_note')}</small>
            </div>
            <Switch
              on={settings.enabled}
              label={text('settings.models.ai')}
              disabled={busy}
              onChange={() => save((body) => ({ ...body, enabled: !body.enabled }))}
            />
          </div>
          {ROUTES.map(({ slot, name, note, places }) => (
            <div className="setrow" key={slot}>
              <div>
                <label htmlFor={`${routes}${slot}`}>{text(name)}</label>
                <small id={`${routes}${slot}-note`}>{text(note)}</small>
              </div>
              <select
                id={`${routes}${slot}`}
                className="input setrow__choice"
                aria-describedby={`${routes}${slot}-note`}
                value={settings.routing[slot] ?? ''}
                disabled={busy}
                onChange={(event) => route(slot, event.target.value || null)}
              >
                <option value="">{text('settings.models.none')}</option>
                {choices(slot, places).map((each) => (
                  <option key={each.id} value={each.id}>
                    {text('settings.models.option', { where: text(WHERE[each.location]), name: each.name })}
                  </option>
                ))}
              </select>
            </div>
          ))}
          <div className="setrow">
            <div>{text('settings.models.secret')}</div>
            <span className="muted">{text('settings.models.secret_none')}</span>
          </div>
          <div className="setrow setrow--button">
            <div>
              {text('settings.models.budget')}
              {current && (
                <>
                  <small>
                    {text('settings.models.spent', {
                      spent: money.format(settings.daily_spent),
                      budget: budget === null ? text('settings.models.unset') : money.format(budget),
                    })}
                  </small>
                  {settings.daily_spent_unknown && <small>{text('settings.models.spent_unknown')}</small>}
                  {settings.daily_spent_unbounded && (
                    <small>
                      {text(budget === null ? 'settings.models.unbounded_hint' : 'settings.models.unbounded', {
                        time: resume,
                      })}
                    </small>
                  )}
                  {budget !== null && settings.daily_spent >= budget && (
                    <small>{text('settings.models.used_up', { time: resume })}</small>
                  )}
                </>
              )}
            </div>
            <Button
              small
              disabled={busy}
              data-opens="budget"
              onClick={(event) => opens(event.currentTarget, () => setBudgeting(true))}
            >
              {text('settings.models.change')}
            </Button>
          </div>
        </div>
      </section>
      {budgeting && (
        <BudgetDialog
          budget={budget}
          onClose={closes(() => setBudgeting(false))}
          onSave={(next) => fromDialog((body) => ({ ...body, daily_budget: next }))}
        />
      )}
      {form?.kind === 'remote' && (
        <RemoteDialog
          entry={form.entry}
          onClose={closes(() => setForm(null))}
          onSave={(remote) => (form.entry ? edit(form.entry, remote) : addRemote(remote))}
        />
      )}
      {form?.kind === 'host' && <HostDialog left={free} onClose={closes(() => setForm(null))} onSave={addHost} />}
      {probing !== null && (
        <ProbeDialog
          key={probing.at}
          entry={probing.entry}
          prices={prices(probing.entry)}
          said={probing.said}
          kept={probing.kept}
          ask={(maxCost, key, over) => ask(probing.entry, maxCost, key, over)}
          onEnd={(outcome) => {
            if (outcome === 'changed') return changed(probing.entry);
            endProbe();
            tested(probing.entry, outcome);
          }}
          onClose={endProbe}
        />
      )}
    </div>
  );
}
