import { useEffect, useRef, useState } from 'react';
import { parseCommand, trim } from '../../../packages/command-core/src/commands.ts';
import { type AutoMode, detectMode, liveSearchAllowed } from '../../../packages/command-core/src/detect.ts';
import { useText } from './I18nProvider.tsx';
import { LanguageSwitcher } from './LanguageSwitcher.tsx';
import { navigate } from './router.ts';
import { type Hit, useKeywordSearch } from './search.ts';
import { useApi } from './session.tsx';
import { CommandBar } from './ui/CommandBar.tsx';
import { Row, RowList } from './ui/RowList.tsx';
import { MARKED_TYPES, type MarkedType, TypeMark } from './ui/TypeMark.tsx';

interface Preferences {
  auto_encrypt_weak: 'encrypt' | 'prompt';
  short_text_enter: 'search' | 'memo';
}

const SWITCHES: readonly string[] = ['save', 'search', 'memo']; // the modes Tab moves between (docs/31 §1)

/** What Enter would do with the text, and why (docs/31 §3, D06): the detected mode, or the one Tab chose instead. */
function modeOf(value: string, preferences: Preferences, forced: AutoMode | null) {
  const found = detectMode(value, {
    autoEncryptWeak: preferences.auto_encrypt_weak,
    shortTextEnter: preferences.short_text_enter,
  });
  const switchable = found.command === null && SWITCHES.includes(found.mode);
  const mode = trim(value) === '' ? 'search' : switchable && forced ? forced : found.mode;
  return { found, switchable, mode };
}

/** A hit's type mark: its subtype's when it has one with a mark, else its type's (a type with none shows none). */
function markOf(hit: Hit): MarkedType | null {
  const marked = (name: string): name is MarkedType => (MARKED_TYPES as readonly string[]).includes(name);
  const subtype = hit.resource_subtype ? `${hit.resource_type}.${hit.resource_subtype}` : '';
  return marked(subtype) ? subtype : marked(hit.resource_type) ? hit.resource_type : null;
}

/**
 * The home page: the command bar (D04), whose mode label says what Enter will do before it is pressed (D06), with
 * the user's preferences for weak signals and short text. Tab moves between save (or memo) and search. In search
 * mode the text is searched as it is typed, once it rests, unless it holds something sensitive or looks like a
 * credential being typed (D13); Enter searches now. Enter in secret mode sends nothing and keeps the text (the vault
 * is T045's); saving and asking are T001's, T043's and T014's. `/` or Ctrl/⌘+K anywhere on the page goes to the bar.
 */
export function App() {
  const text = useText();
  const call = useApi();
  const [typed, setTyped] = useState('');
  const [forced, setForced] = useState<AutoMode | null>(null); // Tab's choice, while the text stays switchable
  const [preferences, setPreferences] = useState<Preferences | null>(null); // nothing is sent before they are known
  const search = useKeywordSearch();
  const field = useRef<HTMLTextAreaElement>(null);
  const { found, switchable, mode } = modeOf(typed, preferences ?? DEFAULTS, forced);

  useEffect(() => {
    let current = true;
    call<Preferences>('GET', '/settings/preferences').then(
      (saved) => current && setPreferences(saved),
      () => undefined, // the session handles a 401; without them the bar sends nothing
    );
    return () => {
      current = false;
    };
  }, [call]);

  const { later, clear } = search;
  useEffect(() => {
    const query = trim(typed);
    if (preferences && mode === 'search' && found.command === null && query !== '' && liveSearchAllowed(typed)) {
      later(query);
    } else {
      clear();
    }
  }, [typed, preferences, mode, found.command, later, clear]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const input = field.current;
      if (!input || input.closest('[inert]')) return; // a dialog is open: its keys are its own
      const target = event.target instanceof HTMLElement ? event.target : null;
      const typing = target !== null && (/^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName) || target.isContentEditable);
      if (event.key === '/' && !typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
        event.preventDefault();
        input.focus();
        setTyped('/');
      } else if (event.key.toLowerCase() === 'k' && (event.ctrlKey || event.metaKey) && !event.altKey) {
        event.preventDefault();
        input.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);

  const edit = (next: string) => {
    if (!modeOf(next, preferences ?? DEFAULTS, null).switchable) setForced(null);
    setTyped(next);
  };
  const submit = (value: string) => {
    if (!preferences) return;
    const run = modeOf(value, preferences, forced);
    const parsed = parseCommand(value);
    const query = run.found.command === null ? trim(value) : parsed.rest;
    if (run.mode === 'search' && query !== '') search.run(query, run.found.command === 'urls' ? 'urls' : 'all');
  };
  const onTab = () => {
    if (!switchable || trim(typed) === '') return false;
    setForced(mode === 'search' ? (found.mode === 'memo' ? 'memo' : 'save') : 'search');
    return true;
  };
  const hint =
    mode === 'secret' && found.command === null
      ? text('command.hint.secret')
      : found.prompt_encrypt && trim(typed) !== ''
        ? text('command.hint.weak')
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
      />
      {search.found &&
        (search.found.results.length === 0 ? (
          <p>{text('search.empty')}</p>
        ) : (
          <RowList>
            {search.found.results.map((hit) => {
              const mark = markOf(hit);
              return (
                <Row
                  key={hit.resource_id}
                  mark={mark && <TypeMark type={mark} />}
                  title={hit.title}
                  sub={hit.is_encrypted ? text('search.secret_note') : hit.snippet}
                />
              );
            })}
          </RowList>
        ))}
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

const DEFAULTS: Preferences = { auto_encrypt_weak: 'encrypt', short_text_enter: 'search' }; // user_settings' defaults
