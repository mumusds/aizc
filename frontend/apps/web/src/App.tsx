import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { COMMANDS, commandWord, parseCommand, trim } from '../../../packages/command-core/src/commands.ts';
import {
  type AutoMode,
  detectMode,
  detectSecret,
  liveSearchAllowed,
} from '../../../packages/command-core/src/detect.ts';
import {
  BATCH_MAX,
  BODY_MAX_BYTES,
  bytes,
  linkStarts,
  overBody,
  PREVIEW_OVER,
  PREVIEW_WAIT_MS,
  type PreviewItem,
  preview,
} from './batch.ts';
import { BatchPreview, type Unsupported } from './BatchPreview.tsx';
import { useText } from './I18nProvider.tsx';
import { backFiles, backText, type Draft, reopen, type Sent, setDropBar, useReceipts } from './ingest.ts';
import { LanguageSwitcher } from './LanguageSwitcher.tsx';
import { LINKS } from './Links.tsx';
import { ReceiptList } from './Receipts.tsx';
import { itemPath, navigate } from './router.ts';
import { type Scope, useKeywordSearch } from './search.ts';
import { useApi, useSession } from './session.tsx';
import { CommandBar } from './ui/CommandBar.tsx';
import { Row, RowList } from './ui/RowList.tsx';
import { markFor, TypeMark } from './ui/TypeMark.tsx';
import { FILES_MAX, FILES_MAX_BYTES, type Over, overFiles, tooBig, upload } from './uploads.ts';

interface Preferences {
  auto_encrypt_weak: 'encrypt' | 'prompt';
  short_text_enter: 'search' | 'memo';
}

const SWITCHES: readonly string[] = ['save', 'search', 'memo']; // the modes Tab moves between (docs/31 §1)
export const SEARCH_QUERY_MAX = 4000; // SearchRequest.query's maxLength (contracts/openapi.yaml), in characters
// How long the bar waits for the preferences before it takes the defaults (a request that never ends sends nothing).
const PREFERENCES_WAIT_MS = 5000;
/** More characters (code points, as the API counts) than a search may send: the bar says so and sends nothing. */
const tooLong = (query: string) => query.length > SEARCH_QUERY_MAX && Array.from(query).length > SEARCH_QUERY_MAX;
const ID_SIZED = '00000000-0000-0000-0000-000000000000'; // as long as an asset's id: what each file adds to the body

/** What Enter would do with the text, and why (docs/31 §3, D06): the detected mode, or the one Tab chose instead. */
function modeOf(value: string, preferences: Preferences, forced: AutoMode | null, hasFiles = false) {
  const found = detectMode(value, {
    hasFiles,
    autoEncryptWeak: preferences.auto_encrypt_weak,
    shortTextEnter: preferences.short_text_enter,
  });
  const switchable = found.command === null && SWITCHES.includes(found.mode);
  // Tab moves between search and the detected mode (save, or memo): a choice it could not make for this text (made
  // before the preferences came, say, which then detect it otherwise) is not taken.
  const chosen = forced === 'search' || forced === (found.mode === 'memo' ? 'memo' : 'save') ? forced : null;
  const mode = trim(value) === '' && !hasFiles ? 'search' : switchable && chosen ? chosen : found.mode;
  return { found, switchable, mode };
}

/** A save's draft: the bar's text as typed, Tab's choice and its files (ADR-037). */
function draftOf(value: string, chosen: AutoMode | null, held: File[]): Draft {
  return {
    text: value,
    forced: chosen === 'save' || chosen === 'search' || chosen === 'memo' ? chosen : null,
    files: held,
  };
}

/**
 * What Enter in save mode sends (T001): the text as written, or what follows a save command (/开源 …) with the
 * command's own hints and options from the registry (contracts/commands.json); no text with files alone (T033); null
 * when there is nothing to save.
 */
function saveOf(value: string, command: string | null, withFiles = false): Sent | null {
  const entry = command === null ? undefined : COMMANDS.find((c) => c.id === command);
  const input = entry ? parseCommand(value).rest : value;
  if (trim(input) === '' && !withFiles) return null;
  return {
    ...(trim(input) !== '' && { input_text: input }),
    source_kind: 'manual',
    client: 'web',
    ...(entry && { command: entry.id }),
    ...(entry && 'hints' in entry && { hints: { ...entry.hints } }),
    ...(entry && 'options' in entry && { options: { ...entry.options } }),
  };
}

/** What the text asks to search: the text itself, or what follows /搜 or /网址 (urls in the links' own scope). */
function searchOf(value: string, command: string | null): { query: string; scope: Scope } {
  const query = command === null ? trim(value) : parseCommand(value).rest;
  return { query, scope: command === 'urls' ? 'urls' : 'all' };
}

/**
 * The home page: the command bar (D04), whose mode label says what Enter will do before it is pressed (D06), with
 * the user's preferences for weak signals and short text. Tab moves between save (or memo) and search. In search
 * mode the text is searched as it is typed, once it rests, unless it holds something sensitive or looks like a
 * credential being typed (D13); Enter searches now. Enter in save mode saves (T001): the bar is free at once and the
 * save is a receipt under it; its files are uploaded first, the bar holding them till then (T033). Enter in
 * secret mode sends nothing and keeps the text (the vault is T045's); memos and asking are T043's and T014's. `/` or
 * Ctrl/⌘+K anywhere on the page goes to the bar.
 */
export function App() {
  const text = useText();
  const call = useApi();
  // The signed-in user in their workspace: the receipts are kept for them (the bar's text is not kept across pages).
  const { session, current: sessionNow } = useSession();
  const user = session.state === 'in' ? session.user : null;
  const owner =
    typeof user?.id === 'string' && typeof user.workspace_id === 'string' ? `${user.id}:${user.workspace_id}` : '';
  const [typed, setTyped] = useState('');
  // pasted or dropped: uploaded when Enter saves them (T033)
  const [files, setFiles] = useState<File[]>([]);
  // Tab's choice, while the text stays switchable
  const [forced, setForced] = useState<AutoMode | null>(null);
  const [preferences, setPreferences] = useState<Preferences | null>(null); // nothing is sent before they are read
  const [menuAsked, setMenuAsked] = useState(0); // / asks the bar to open its command menu, again if need be
  const [waiting, setWaiting] = useState<{ value: string; mode: string } | null>(null); // Enter before preferences
  // A save that may make more than PREVIEW_OVER items (ADR-082 point 2): its preview asked (the request, given up when
  // another Enter asks again or the page goes), then shown when it has more; what the bar held and would send then.
  const asking = useRef<AbortController | null>(null);
  // A save with files: they are uploaded first, one at a time, while the bar holds what Enter saved (ADR-083 point 5);
  // a change to the bar, another Enter or the page going gives the rest up. Which file of how many is on its way.
  // the files going up: what the bar held, the session they went up in, and how their draft is kept if it ends (R8-01)
  const uploading = useRef<{
    value: string;
    files: File[];
    chosen: AutoMode | null; // Tab's choice the draft keeps
    switched: boolean; // Tab chose another mode while they went up, back again too: the draft, if refused, not kept
    controller: AbortController;
    session: number;
    keep: () => void;
  } | null>(null);
  // the files whose upload was refused for its CSRF token while the bar still holds them: the browser's session is
  // another now (useApi has it checked); if the page's is too once the home page goes, their draft is kept as when the
  // session ended while they went up (closing check C-01, re-check RC-02); text, files and Tab's choice alike
  // (re-check RC2-01)
  const refused = useRef<typeof uploading.current>(null);
  const [progress, setProgress] = useState<{ n: number; total: number } | null>(null);
  const [previewed, setPreviewed] = useState<{
    value: string;
    files: File[];
    chosen: AutoMode | null;
    sent: Sent;
    items: PreviewItem[];
    unsupported: Unsupported[];
    itemFiles: File[];
  } | null>(null);
  // What the hint says of the bar's last Enter that sent nothing (too many items, too long, refused, no preview; too
  // many files, too much together, an upload not answered): until the text or the files change.
  const [notice, setNotice] = useState<{
    value: string;
    files: File[];
    says: 'too_many' | 'too_long' | 'refused' | 'failed' | 'upload_failed' | `files_${Over}`;
  } | null>(null);
  useEffect(
    () => () => {
      asking.current?.abort();
      const going = uploading.current;
      uploading.current = null;
      going?.controller.abort();
      // The session ended while files went up (a 401 to any request, a sign-out, here or in another tab), or is
      // another after their upload was refused (RC-02): the home page goes, and the draft waits in the page's receipts
      // as when the upload itself got the 401 (ADR-083 point 5, R8-01).
      const ended = going ?? refused.current;
      refused.current = null;
      if (ended && sessionNow() !== ended.session) ended.keep();
    },
    [sessionNow],
  );
  const composingNow = useRef(false); // an input method composing anywhere on the page: its keys are its own
  const [composing, setComposing] = useState(false); // the same, for live search: text being composed is not sent
  const search = useKeywordSearch();
  // A draft that was not saved comes back into the bar only when the bar is empty, no text and no attachments
  // (ADR-037): before or after another draft it would change what Enter does with it. It comes back as it was typed,
  // with Tab's choice.
  const barNow = useRef({ typed, files });
  barNow.current = { typed, files };
  // Uploads for what the bar no longer holds are given up (another Enter on what it holds now starts them again).
  useEffect(() => {
    const was = refused.current; // a refused upload's draft is the bar's no more
    if (was && (was.value !== typed || was.files !== files || was.chosen !== forced)) refused.current = null;
    const going = uploading.current;
    if (going && going.chosen !== forced) going.switched = true; // the draft is not the bar's, even if Tab comes back
    if (going === null || (going.value === typed && going.files === files)) return;
    going.controller.abort();
    uploading.current = null;
    setProgress(null);
  }, [typed, files, forced]);
  // Another account's browser now (found by a retry): the bar and what the page keeps of it go with its receipts.
  useEffect(() => {
    setDropBar(() => {
      barNow.current = { typed: '', files: [] };
      setTyped('');
      setForced(null);
      setFiles([]);
    });
    return () => setDropBar(null);
  }, []);
  // The receipt whose draft was put back into the bar. Its receipt offers the draft again (nothing of it is lost) once
  // the draft leaves the bar any way but saved anew as it was: the page goes (the bar is not kept across pages), another
  // draft takes the emptied bar, or something else is saved from it.
  const fromReceipt = useRef<{ id: number; text: string; files: File[] } | null>(null);
  const receipts = useReceipts(owner, (receipt) => {
    // a space or a line break is a draft
    if (barNow.current.typed !== '' || barNow.current.files.length > 0) return false;
    const back = backText(receipt); // the draft, or only its failed links once some of its items were made (ADR-082)
    const backWith = backFiles(receipt); // its files with the draft as it was typed
    barNow.current = { typed: back, files: backWith };
    if (fromReceipt.current !== null) reopen(fromReceipt.current.id);
    fromReceipt.current = { id: receipt.id, text: back, files: backWith };
    setTyped(back);
    setFiles(backWith);
    setForced(receipt.draft.forced);
    return true;
  });
  useEffect(
    () => () => {
      if (fromReceipt.current !== null) reopen(fromReceipt.current.id);
    },
    [],
  );
  const field = useRef<HTMLTextAreaElement>(null);
  const listId = useId();
  // The result Up and Down are on, in the answer it belongs to (a new answer starts again from none), and the answer
  // or failure Escape closed (the next answer shows again, even to the same text).
  const [active, setActive] = useState<{ answer: object; index: number } | null>(null);
  const [dismissed, setDismissed] = useState<object | null>(null);
  const { found, switchable, mode } = modeOf(typed, preferences ?? DEFAULTS, forced, files.length > 0);

  useEffect(() => {
    let current = true; // until the page goes, or the preferences are settled one way or the other
    const settle = (chosen: Preferences) => {
      if (!current) return;
      current = false;
      setPreferences(chosen);
    };
    // Unread (the server failed, the network, or no answer in time): the defaults, the most careful settings there
    // are (weak signals encrypted, short text searched); an answer that comes later is not taken. The label says what
    // Enter then does, and Enter does it. A 401 ends the session (useApi).
    const timer = setTimeout(() => settle(DEFAULTS), PREFERENCES_WAIT_MS);
    call<unknown>('GET', '/settings/preferences').then(
      (body) => settle(preferencesOf(body)),
      () => settle(DEFAULTS),
    );
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [call]);

  const { later, clear } = search;
  useEffect(() => {
    const query = trim(typed);
    // A command word being typed (the menu open, / alone included) is no search yet: Enter decides what it is.
    // Text an input method is still composing (pinyin before its characters are chosen) is not sent either: the
    // search waits for the composed text and rests from there.
    const sendable = query !== '' && commandWord(typed) === null && !tooLong(query) && liveSearchAllowed(typed);
    if (preferences && mode === 'search' && found.command === null && sendable && !composing) {
      later(query);
    } else {
      clear();
    }
  }, [typed, preferences, mode, found.command, composing, later, clear]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const input = field.current;
      if (!input || input.closest('[inert]')) return; // a dialog is open: its keys are its own
      if (event.isComposing || event.keyCode === 229 || composingNow.current) return; // docs/14 §4
      const target = event.target instanceof HTMLElement ? event.target : null;
      const typing = target !== null && (/^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName) || target.isContentEditable);
      if (event.key === '/' && !typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
        event.preventDefault();
        input.focus();
        setTyped('/');
        setMenuAsked((asked) => asked + 1);
      } else if (event.key.toLowerCase() === 'k' && (event.ctrlKey || event.metaKey) && !event.altKey) {
        event.preventDefault();
        input.focus();
      }
    };
    const started = () => {
      composingNow.current = true;
      setComposing(true);
    };
    const ended = () => {
      composingNow.current = false;
      setComposing(false);
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('compositionstart', started);
    document.addEventListener('compositionend', ended);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('compositionstart', started);
      document.removeEventListener('compositionend', ended);
    };
  }, []);

  // Tab's choice holds while the text stays switchable. Once there is no text (however it went, files or none), it
  // starts over: an empty bar shows search, files alone show save.
  // (Only when it empties: a draft put back with its choice as the page comes up keeps it.)
  const empty = trim(typed) === '';
  const wasEmpty = useRef(empty);
  useEffect(() => {
    if (empty && !wasEmpty.current) setForced(null);
    wasEmpty.current = empty;
  }, [empty]);
  const edit = (next: string) => {
    if (!modeOf(next, preferences ?? DEFAULTS, null, files.length > 0).switchable) setForced(null);
    setTyped(next);
  };
  /**
   * Saves what the bar holds (T001), unless it holds a strong secret, which is never sent in plain text whatever
   * command asks (docs/32 §4.3), or passes a limit: a body over what the API takes, files over theirs (ADR-083 point
   * 5). Each keeps the bar as it is, its hint saying why. Files are uploaded first. A save that may make more than
   * PREVIEW_OVER items is previewed first (ADR-082).
   */
  const saveNow = (value: string, command: string | null, chosen: AutoMode | null) => {
    const held = files;
    const sent = saveOf(value, command, held.length > 0);
    if (!sent || detectSecret(sent.input_text ?? '').strength === 'strong') return;
    const over = overFiles(held);
    if (over !== null) {
      setNotice({ value, files: held, says: `files_${over}` }); // nothing sent, the bar as it is
      return;
    }
    // the API would refuse it (docs/09 §5): not sent, the bar as it is; counted with an id for each file
    if (overBody({ ...sent, ...(held.length > 0 && { asset_ids: held.map(() => ID_SIZED) }) })) {
      setNotice({ value, files: held, says: 'too_long' });
      return;
    }
    if (held.length > 0) {
      uploadThen(value, chosen, sent, held);
      return;
    }
    // ADR-082 point 2: every link the save makes begins where one may, so a save of more items is always previewed
    if (linkStarts(sent.input_text ?? '') > PREVIEW_OVER) {
      ask(value, chosen, sent, held);
      return;
    }
    send(value, chosen, sent, held);
  };
  /**
   * Uploads the files one at a time (ADR-083 point 5), then, the bar still holding them: saves at once when the server
   * took each and the save makes no more than PREVIEW_OVER items, else previews it, those not taken listed. An upload
   * with no answer that says ends it, the bar as it is, its hint saying so. Enter again on what is on its way already
   * changes nothing.
   */
  const uploadThen = (value: string, chosen: AutoMode | null, sent: Sent, held: File[]) => {
    const now = uploading.current;
    if (now && now.value === value && now.files === held) return;
    now?.controller.abort();
    asking.current?.abort();
    asking.current = null;
    const keep = () => receipts.keep(draftOf(value, chosen, held), sent);
    const going = {
      value,
      files: held,
      chosen,
      switched: false,
      controller: new AbortController(),
      session: sessionNow(),
      keep,
    };
    uploading.current = going;
    refused.current = null;
    setNotice(null);
    void (async () => {
      const stored: string[] = [];
      const itemFiles: File[] = []; // the file each id came from: an item each, the same bytes too (R4-02)
      const unsupported: Unsupported[] = [];
      const sending = held.filter((file) => !tooBig(file)); // one over 25 MiB is refused alone, not sent (R2-06)
      for (const file of held) {
        if (tooBig(file)) {
          unsupported.push({ name: file.name, why: 'size' });
          continue;
        }
        setProgress({ n: sending.indexOf(file) + 1, total: sending.length });
        const answer = await upload(call, file, going.controller.signal);
        if (uploading.current !== going) return; // given up: the bar changed, Enter again, or the page went
        if (answer.kind === 'signed_out') {
          // the session ended (the page goes to the sign-in page): the draft waits in the page's receipts, as a save
          // refused for its session does, for the same user and workspace to sign in again (ADR-037, R7-01)
          uploading.current = null;
          keep();
          return;
        }
        if (answer.kind === 'failed' || answer.kind === 'refused') {
          uploading.current = null;
          // kept while the bar holds its draft: not once Tab chose another mode while it went up (RC3-01)
          if (answer.kind === 'refused' && !going.switched) refused.current = going;
          setProgress(null);
          setNotice({ value, files: held, says: 'upload_failed' });
          return;
        }
        if (answer.kind === 'unsupported') unsupported.push({ name: file.name, why: answer.why });
        else {
          stored.push(answer.id); // the same bytes twice are one file, named twice: two items, the second merged
          itemFiles.push(file);
        }
      }
      uploading.current = null;
      setProgress(null);
      const saved: Sent = { ...sent, ...(stored.length > 0 && { asset_ids: stored }) };
      if (unsupported.length === 0 && linkStarts(sent.input_text ?? '') + stored.length <= PREVIEW_OVER) {
        send(value, chosen, saved, held, itemFiles);
      } else {
        ask(value, chosen, saved, held, unsupported, itemFiles);
      }
    })();
  };
  /**
   * Previews a save (previewIngestion), and, when the bar still holds what was previewed: shows the preview if it has
   * more than PREVIEW_OVER items or files the server did not take, else saves at once; or says why nothing was sent.
   * With nothing left to save (no text, no file taken) there is nothing to ask: the files not taken are shown.
   */
  const ask = (
    value: string,
    chosen: AutoMode | null,
    sent: Sent,
    held: File[] = [],
    unsupported: Unsupported[] = [],
    itemFiles: File[] = [],
  ) => {
    asking.current?.abort();
    asking.current = null;
    setNotice(null);
    if (sent.input_text === undefined && sent.asset_ids === undefined) {
      setPreviewed({ value, files: held, chosen, sent, items: [], unsupported, itemFiles });
      return;
    }
    const controller = new AbortController();
    asking.current = controller;
    const timer = setTimeout(() => controller.abort(), PREVIEW_WAIT_MS);
    void preview(sent, controller.signal).then((answer) => {
      clearTimeout(timer);
      if (asking.current !== controller) return; // asked again since, or the page went
      asking.current = null;
      if (barNow.current.typed !== value || barNow.current.files !== held) return; // the answer is for another bar
      if (answer.kind !== 'items') setNotice({ value, files: held, says: answer.kind });
      else if (answer.items.length > PREVIEW_OVER || unsupported.length > 0) {
        setPreviewed({ value, files: held, chosen, sent, items: answer.items, unsupported, itemFiles });
      } else send(value, chosen, sent, held, itemFiles);
    });
  };
  const send = (value: string, chosen: AutoMode | null, sent: Sent, held: File[] = [], itemFiles: File[] = []) => {
    const draft: Draft = { ...draftOf(value, chosen, held), itemFiles };
    barNow.current = { typed: '', files: [] }; // first: a draft that is not saved comes back after this (ADR-037)
    const from = fromReceipt.current;
    if (from !== null && (from.text !== value || from.files !== held)) reopen(from.id);
    fromReceipt.current = null;
    setTyped('');
    setFiles([]);
    setForced(null);
    receipts.save(draft, sent);
  };
  const submit = (value: string) => {
    // ADR-077: a result chosen with the arrow keys is opened by Enter (docs/14 §4), as a command chosen in the menu is;
    // a secret is the vault's to open (T044), and Enter does what it did. Results are shown in search mode only (Tab
    // to another closes them), so Enter opens a result only while the label says search.
    const chosen = activeIndex < 0 ? undefined : shown?.results[activeIndex];
    if (chosen && !chosen.is_encrypted) {
      navigate(itemPath(chosen.resource_id));
      return;
    }
    // ADR-081 point 5: /网址 and Enter open the links page, which looks there for what follows it (the prototype's
    // submit). A command's mode is its own, whatever the preferences say: this need not wait for them.
    const links = modeOf(value, preferences ?? DEFAULTS, forced, files.length > 0);
    if (links.found.command === 'urls' && links.mode === 'search') {
      const { query } = searchOf(value, 'urls');
      if (!tooLong(query)) navigate(query === '' ? LINKS : `${LINKS}?q=${encodeURIComponent(query)}`);
      return;
    }
    if (!preferences) {
      // A save whatever the preferences say (a link, a save command, long text, files) is saved now: the bar is free
      // at once (its files once uploaded) and nothing is lost to what is typed next. Anything else is done once the
      // preferences come, if it is still what Enter does then (a change of attachments drops what waits).
      const always = PREFERENCE_CHOICES.every(
        (choice) => modeOf(value, choice, forced, files.length > 0).mode === 'save',
      );
      if (always) {
        saveNow(value, modeOf(value, DEFAULTS, forced, files.length > 0).found.command, forced);
        return;
      }
      setWaiting({ value, mode });
      return;
    }
    const run = modeOf(value, preferences, forced, files.length > 0);
    if (run.mode === 'save') {
      saveNow(value, run.found.command, forced);
      return;
    }
    const asked = searchOf(value, run.found.command);
    if (run.mode === 'search' && asked.query !== '' && !tooLong(asked.query)) search.run(asked.query, asked.scope);
  };
  // Enter pressed before the preferences came searches, or saves, once they have, when the text is still the same and
  // Enter does it both by what the label said then and by the preferences now; anything else, and it is dropped.
  const { run: searchNow } = search;
  const saveLater = useRef(saveNow);
  saveLater.current = saveNow;
  useEffect(() => {
    if (!preferences || !waiting || composing) return; // text being composed: decided on what it becomes
    setWaiting(null);
    if (waiting.value !== typed || waiting.mode !== mode) return;
    if (mode === 'save') {
      saveLater.current(typed, found.command, forced);
      return;
    }
    const asked = searchOf(typed, found.command);
    if (mode === 'search' && asked.query !== '' && !tooLong(asked.query)) searchNow(asked.query, asked.scope);
  }, [preferences, waiting, composing, typed, mode, found.command, forced, searchNow]);
  // Results show under the text they answer: while other text waits for its own, the earlier ones do not; Escape
  // closes this answer (or failure).
  const current = searchOf(typed, found.command);
  const answers = (asked: { query: string; scope: Scope } | null): asked is { query: string; scope: Scope } =>
    asked !== null && asked.query === current.query && asked.scope === current.scope && asked !== dismissed;
  const shown = answers(search.found) ? search.found : null;
  const failed = answers(search.failed) ? search.failed : null;
  const results = shown?.results ?? null;
  const activeIndex = shown && active?.answer === shown ? active.index : -1;
  const optionOf = (index: number) => `${listId}-${index}`;
  // The result Up and Down stand on is scrolled into sight, the focus staying in the field (as the menu's options).
  useLayoutEffect(() => {
    if (activeIndex < 0) return;
    const row = document.getElementById(`${listId}-${activeIndex}`);
    if (row && typeof row.scrollIntoView === 'function') row.scrollIntoView({ block: 'nearest' });
  }, [listId, activeIndex, shown]);
  const onListKey = (pressed: 'ArrowUp' | 'ArrowDown' | 'Escape') => {
    const open = shown ?? failed;
    if (!open) return false;
    if (pressed === 'Escape') {
      setDismissed(open);
      return true;
    }
    if (!shown || shown.results.length === 0) return false;
    const count = shown.results.length;
    const index =
      activeIndex < 0
        ? pressed === 'ArrowDown'
          ? 0
          : count - 1
        : (activeIndex + (pressed === 'ArrowDown' ? 1 : count - 1)) % count;
    setActive({ answer: shown, index });
    return true;
  };
  const onTab = () => {
    if (!switchable || trim(typed) === '') return false;
    const next = mode === 'search' ? (found.mode === 'memo' ? 'memo' : 'save') : 'search';
    setForced(next === found.mode ? null : next); // back to what was detected: no choice left standing
    return true;
  };
  const noticeText = (says: NonNullable<typeof notice>['says']) => {
    switch (says) {
      case 'too_many':
        return text('batch.too_many', { max: BATCH_MAX });
      case 'too_long':
        return text('batch.too_long', { limit: bytes(BODY_MAX_BYTES) });
      case 'refused':
        return text('receipt.error');
      case 'failed':
        return text('batch.preview.failed');
      case 'upload_failed':
        return text('command.upload.failed');
      case 'files_too_many':
        return text('command.upload.too_many', { max: FILES_MAX });
      case 'files_too_much':
        return text('command.upload.too_much', { limit: bytes(FILES_MAX_BYTES) });
    }
  };
  const noticed = notice === null || notice.value !== typed || notice.files !== files ? null : noticeText(notice.says);
  const hint =
    noticed !== null
      ? noticed
      : progress !== null
        ? text('command.upload.progress', progress)
        : (mode === 'secret' && found.command === null) ||
            (mode === 'save' && detectSecret(saveOf(typed, found.command)?.input_text ?? '').strength === 'strong')
          ? text('command.hint.secret')
          : found.prompt_encrypt && trim(typed) !== ''
            ? text('command.hint.weak')
            : mode === 'search' && tooLong(current.query)
              ? text('search.too_long', { limit: SEARCH_QUERY_MAX })
              : null;

  return (
    <main className="shell">
      <h1 className="shell-title">{text('app.full_name')}</h1>
      <p className="shell-tagline">{text('app.tagline')}</p>
      <CommandBar
        hero
        mode={mode}
        value={typed}
        onChange={edit}
        onSubmit={submit}
        onTab={onTab}
        hint={hint}
        fieldRef={field}
        menuAsked={menuAsked}
        files={files}
        onFiles={(added) => {
          setForced(null); // attachments change what the text is for: the mode is detected anew
          setWaiting(null); // and an Enter waiting for the preferences was for what the bar held then
          setFiles((held) => [...held, ...added]); // more than FILES_MAX: Enter says so (ADR-083 point 5)
        }}
        onRemoveFile={(index) => {
          setWaiting(null);
          setFiles((held) => held.filter((_, i) => i !== index));
        }}
        onListKey={onListKey}
        list={
          results && results.length > 0
            ? { id: listId, active: activeIndex < 0 ? undefined : optionOf(activeIndex) }
            : undefined
        }
      />
      {previewed && (
        <BatchPreview
          items={previewed.items}
          unsupported={previewed.unsupported}
          onCancel={() => setPreviewed(null)}
          onSave={() => {
            setPreviewed(null);
            const { value, files: held, chosen, sent, itemFiles } = previewed;
            if (barNow.current.typed === value && barNow.current.files === held) {
              send(value, chosen, sent, held, itemFiles);
            }
          }}
        />
      )}
      {failed && (
        <p role="alert">
          {text('auth.unavailable')}{' '}
          <button type="button" className="linkish" onClick={() => search.run(current.query, current.scope)}>
            {text('error.retry')}
          </button>
        </p>
      )}
      {results &&
        (results.length === 0 ? (
          <p>{text('search.empty')}</p>
        ) : (
          <RowList id={listId} label={text('command.mode.search')}>
            {results.map((hit, index) => {
              const mark = markFor(hit.resource_type, hit.resource_subtype);
              return (
                <Row
                  key={hit.resource_id}
                  id={optionOf(index)}
                  selected={index === activeIndex}
                  mark={mark && <TypeMark type={mark} />}
                  title={hit.title}
                  sub={hit.is_encrypted ? text('search.secret_note') : hit.snippet}
                  href={hit.is_encrypted ? undefined : itemPath(hit.resource_id)}
                />
              );
            })}
          </RowList>
        ))}
      <ReceiptList api={receipts} barEmpty={typed === '' && files.length === 0} />
      <LanguageSwitcher />
      <p>
        <a
          href="/settings"
          className="nav-link"
          onClick={(event) => {
            event.preventDefault();
            navigate('/settings');
          }}
        >
          {text('nav.settings')}
        </a>
      </p>
    </main>
  );
}

// Every combination of the two preferences the mode depends on.
const PREFERENCE_CHOICES: Preferences[] = (['encrypt', 'prompt'] as const).flatMap((weak) =>
  (['search', 'memo'] as const).map((short) => ({ auto_encrypt_weak: weak, short_text_enter: short })),
);

const DEFAULTS: Preferences = { auto_encrypt_weak: 'encrypt', short_text_enter: 'search' }; // user_settings' defaults
// Preferences' fields, all required and no others allowed (contracts/openapi.yaml; home.test.tsx holds this list to
// the contract).
export const PREFERENCES_REQUIRED = [
  'locale',
  'timezone',
  'auto_encrypt_weak',
  'short_text_enter',
  'live_search_guard',
  'ai_output_locale',
  'appearance',
  'default_ai_policy',
] as const;

/** The two preferences the bar reads, from the answer as it came. The answer must be the contract's Preferences, every
 * field it requires there, and the two the bar reads one of their values; anything else (a body that is no object, a
 * field missing, null or out of its values) leaves the defaults, as preferences that cannot be read do. */
function preferencesOf(body: unknown): Preferences {
  const given = typeof body === 'object' && body !== null ? (body as Record<string, unknown>) : {};
  // Exactly Preferences' fields: every one it requires, and none it does not declare (additionalProperties: false).
  const fields = Object.keys(given);
  const whole = fields.length === PREFERENCES_REQUIRED.length && PREFERENCES_REQUIRED.every((f) => fields.includes(f));
  if (!whole) return DEFAULTS;
  const weak = given.auto_encrypt_weak;
  const short = given.short_text_enter;
  return (weak === 'encrypt' || weak === 'prompt') && (short === 'search' || short === 'memo')
    ? { auto_encrypt_weak: weak, short_text_enter: short }
    : DEFAULTS;
}
