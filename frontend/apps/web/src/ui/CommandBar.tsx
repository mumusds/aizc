import {
  type KeyboardEvent,
  type ReactNode,
  type RefObject,
  useId,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from 'react';
import {
  type Command,
  commandWord,
  keysOf,
  matchCommands,
  normalise,
  TRIGGER,
} from '../../../../packages/command-core/src/commands.ts';
import { useLocale, useText } from '../I18nProvider.tsx';
import { classes, composing, shows } from './classes.ts';
import { CommandMenu, nameOf, optionId } from './CommandMenu.tsx';
import { type InputMode, ModeLabel } from './ModeLabel.tsx';
import { afterMainRelease } from './press.ts';

// The prototype's narrow layout (design/app.css): at 760px and below the bar gives the short hint.
const NARROW = '(max-width: 760px)';
const narrowNow = () => typeof window.matchMedia === 'function' && window.matchMedia(NARROW).matches;
const onNarrowChange = (changed: () => void) => {
  if (typeof window.matchMedia !== 'function') return () => undefined;
  const query = window.matchMedia(NARROW);
  query.addEventListener('change', changed);
  return () => query.removeEventListener('change', changed);
};

interface Props {
  mode: InputMode;
  value: string;
  onChange: (value: string) => void;
  onSubmit: (text: string) => void; // what to run: the text, or `/name` when Enter runs a command chosen exactly
  hint?: ReactNode;
  hero?: boolean; // the home page's large bar
  onTab?: () => boolean; // Tab with the menu closed: true if the page took it (it moves between modes, docs/31 §1)
  fieldRef?: RefObject<HTMLTextAreaElement | null>; // the field, for a page that focuses it
  menuAsked?: number; // a change asks the menu to open again (the page's / shortcut), even after Escape or a blur
  files?: readonly File[]; // attachments waiting to be submitted, shown under the field
  onFiles?: (added: File[]) => void; // files pasted or dropped onto the bar
  onRemoveFile?: (index: number) => void;
  // The page's own list under the bar (search results): with the menu closed, Up and Down move in it and the first
  // Escape closes it (docs/31 §7); true when the page took the key.
  onListKey?: (key: 'ArrowUp' | 'ArrowDown' | 'Escape') => boolean;
  list?: { id: string; active: string | undefined } | undefined; // that list's id, and its active row's
}

/**
 * docs/39 §5 command bar: the mode label, the input and the main action, the border and glow in the mode's colour.
 * Enter submits and Shift+Enter starts a new line; while an input method is composing, no key does anything
 * (docs/14 §4). The page says which mode the text means (the home page detects it, T037) and what Tab does.
 *
 * The command menu (docs/31 §2.1, T038) is open while the text is `/` and a word with no space yet. Up and Down move;
 * Enter, Tab and Space choose the active command, writing `/name ` for its content, except that Enter on a word that is
 * exactly one of the command's keys runs it with nothing after it. With no command for the word, Enter submits the
 * text as it is. Escape closes the menu and keeps the text; Escape again clears it. Leaving the field closes it too.
 */
export function CommandBar({
  mode,
  value,
  onChange,
  onSubmit,
  hint,
  hero = false,
  onTab,
  fieldRef,
  menuAsked = 0,
  files = [],
  onFiles,
  onRemoveFile,
  onListKey,
  list,
}: Props) {
  const text = useText();
  const { locale } = useLocale();
  const hintId = useId();
  const menuId = useId();
  const filesId = useId();
  const word = commandWord(value);
  const commands = useMemo(() => (word === null ? [] : matchCommands(word)), [word]);
  // Closed by Escape, or by leaving the field, until the text changes.
  const [closedFor, setClosedFor] = useState<string | null>(null);
  const open = word !== null && closedFor !== value;
  useEffect(() => {
    if (menuAsked === 0) return;
    setClosedFor(null);
    setCursor({ text: '', index: 0 });
  }, [menuAsked]);
  // The active option, moved on this text: any change of the text starts again at the first command.
  const [cursor, setCursor] = useState<{ text: string; index: number }>({ text: '', index: 0 });
  const active = cursor.text === value ? Math.min(cursor.index, Math.max(commands.length - 1, 0)) : 0;
  // Between compositionstart and compositionend an input method is composing: a press on the menu chooses nothing
  // then, as no key does (docs/14 §4).
  const composingNow = useRef(false);
  // A press on the main button begun while composing submits nothing, even if composing ends before the release.
  const pressBegunComposing = useRef(false);
  /** The bar changes the text: the menu opens again (if the text is a command word) at its first command. */
  const edit = (next: string) => {
    setClosedFor(null);
    setCursor({ text: '', index: 0 });
    onChange(next);
  };
  const choose = (command: Command, run: boolean) => {
    const chosen = `${TRIGGER}${nameOf(command, locale)}`;
    if (run) onSubmit(chosen);
    else edit(`${chosen} `);
  };
  // The active option stays in sight as Up and Down move it through a list taller than its box.
  useLayoutEffect(() => {
    if (!open) return;
    const option = document.getElementById(optionId(menuId, active));
    if (option && typeof option.scrollIntoView === 'function') option.scrollIntoView({ block: 'nearest' });
  }, [open, menuId, active]);
  const narrow = useSyncExternalStore(onNarrowChange, narrowNow, () => false);
  // The field grows with what is typed, wrapped lines included, as the prototype's does (design/core.js); the bar's
  // max-height (180px) then lets it scroll. Measured again when the text or the field's width changes.
  const ownField = useRef<HTMLTextAreaElement>(null);
  const field = fieldRef ?? ownField;
  useLayoutEffect(() => {
    const element = field.current;
    if (!element) return;
    // Measured and written on the element itself (rows is the field's own attribute, not React's), every time.
    const measure = () => {
      element.rows = 1;
      const lines = Math.max(value.split('\n').length, 1);
      // What fits in one row stays one row: the field's min-height can be taller than a line, and that room is not text.
      if (element.scrollHeight <= element.clientHeight) {
        element.rows = lines;
        return;
      }
      const style = getComputedStyle(element);
      const line = parseFloat(style.lineHeight) || 20;
      const inner = element.scrollHeight - (parseFloat(style.paddingTop) || 0) - (parseFloat(style.paddingBottom) || 0);
      element.rows = Math.max(lines, Math.ceil(inner / line));
    };
    measure();
    if (typeof ResizeObserver !== 'function') return;
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [value, field]);
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    // Composing: the key says so, or it comes between compositionstart and compositionend without saying so.
    if (composing(event) || composingNow.current) return;
    // A key held down repeats: Escape's and Enter's repeats do nothing, so one press is one step (Escape closes the
    // menu and keeps the text; Enter chooses a command, or submits, once).
    if ((event.key === 'Escape' || (event.key === 'Enter' && !event.shiftKey)) && event.repeat) {
      event.preventDefault();
      return;
    }
    if (open && word !== null) {
      if ((event.key === 'ArrowDown' || event.key === 'ArrowUp') && commands.length > 0) {
        event.preventDefault();
        const step = event.key === 'ArrowDown' ? 1 : commands.length - 1;
        setCursor({ text: value, index: (active + step) % commands.length });
        return;
      }
      const command = commands[active];
      const chooses = (event.key === 'Enter' && !event.shiftKey) || event.key === 'Tab' || event.key === ' ';
      if (chooses && command) {
        event.preventDefault();
        choose(command, event.key === 'Enter' && keysOf(command).includes(normalise(word)));
        return;
      }
      if (event.key === 'Escape') {
        event.preventDefault();
        setClosedFor(value);
        return;
      }
    } else if (
      (event.key === 'ArrowUp' || event.key === 'ArrowDown' || event.key === 'Escape') &&
      onListKey?.(event.key)
    ) {
      event.preventDefault();
      return;
    } else if (event.key === 'Escape' && value !== '') {
      event.preventDefault();
      edit('');
      return;
    }
    // Tab moves between modes only with the menu closed (design/core.js); with it open and nothing to choose, Tab is
    // the browser's.
    const plainTab = event.key === 'Tab' && !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey;
    if (plainTab && !open && onTab?.()) {
      event.preventDefault();
      return;
    }
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      if (open) setClosedFor(value); // no command matched: the text is submitted as it is, and the menu closes
      onSubmit(value);
    }
  };
  return (
    <div
      className={classes('cmd', hero && 'cmd--hero')}
      data-mode={mode}
      // Files and images dropped onto the bar wait under the field (docs/31 §1); sending them is the save's (T001).
      onDragOver={(event) => {
        if (onFiles && event.dataTransfer.types.includes('Files')) event.preventDefault();
      }}
      onDrop={(event) => {
        if (!onFiles || event.dataTransfer.files.length === 0) return;
        event.preventDefault();
        onFiles(Array.from(event.dataTransfer.files));
      }}
    >
      <ModeLabel mode={mode} />
      <div className="cmd__field">
        <textarea
          className="cmd__input"
          ref={field}
          value={value}
          aria-label={text('command.label')}
          aria-describedby={shows(hint) ? hintId : undefined}
          placeholder={text(narrow ? 'command.placeholder.short' : 'command.placeholder')}
          spellCheck={false}
          onChange={(event) => edit(event.target.value)}
          onKeyDown={onKeyDown}
          onPaste={(event) => {
            const pasted = event.clipboardData.files;
            if (!onFiles || pasted.length === 0) return; // text pastes as text
            event.preventDefault();
            onFiles(Array.from(pasted));
          }}
          onBlur={() => setClosedFor(value)}
          onCompositionStart={() => {
            composingNow.current = true;
          }}
          onCompositionEnd={() => {
            composingNow.current = false;
          }}
          aria-autocomplete="list"
          aria-controls={open ? menuId : list?.id}
          aria-activedescendant={open ? (commands.length > 0 ? optionId(menuId, active) : undefined) : list?.active}
        />
        {files.length > 0 && (
          <div className="cmd__files">
            {files.map((file, index) => (
              // Two files may share a name: the place is part of the key.
              <span className="tag" key={`${index}:${file.name}`}>
                <span id={`${filesId}-${index}`} className="tag__name" title={file.name}>
                  {file.name}
                </span>
                <button
                  type="button"
                  className="tag__x"
                  aria-label={text('command.attachment.remove')}
                  aria-describedby={`${filesId}-${index}`} // which file: its name
                  onClick={() => onRemoveFile?.(index)}
                >
                  <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M6 6l12 12M18 6L6 18" />
                  </svg>
                </button>
              </span>
            ))}
          </div>
        )}
        {shows(hint) && (
          <p id={hintId} className="cmd__hint">
            {hint}
          </p>
        )}
      </div>
      <button
        type="button"
        className="cmd__go"
        onMouseDown={(event) => {
          if (event.button !== 0) return;
          pressBegunComposing.current = composingNow.current;
          // The note goes once the main button is released (press.ts), just after the click that release makes.
          afterMainRelease(() => {
            pressBegunComposing.current = false;
          });
        }}
        onClick={() => {
          // Nothing is submitted while an input method composes, nor by a press that began while it did.
          if (!composingNow.current && !pressBegunComposing.current) onSubmit(value);
        }}
        // Enter held on the button repeats its activation: the repeats do nothing, so one press submits once.
        onKeyDown={(event) => {
          if (event.key === 'Enter' && event.repeat) event.preventDefault();
        }}
      >
        {text(`command.action.${mode}`)}
        <kbd className="kbd">{text('key.enter')}</kbd>
      </button>
      {open && word !== null && (
        <CommandMenu
          id={menuId}
          word={word}
          commands={commands}
          active={active}
          onPick={(command) => {
            if (!composingNow.current) choose(command, false);
          }}
        />
      )}
    </div>
  );
}
