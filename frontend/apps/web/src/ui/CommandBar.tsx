import { type KeyboardEvent, type ReactNode, useId, useLayoutEffect, useRef, useSyncExternalStore } from 'react';
import { useText } from '../I18nProvider.tsx';
import { classes, composing, shows } from './classes.ts';
import { type InputMode, ModeLabel } from './ModeLabel.tsx';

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
  onSubmit: () => void;
  hint?: ReactNode;
  hero?: boolean; // the home page's large bar
}

/**
 * docs/39 §5 command bar: the mode label, the input and the main action, the border and glow in the mode's colour.
 * Enter submits and Shift+Enter starts a new line; while an input method is composing, no key does anything
 * (docs/14 §4). Which mode the text means, and the command menu, are the command bar's own tasks (T037, T038).
 */
export function CommandBar({ mode, value, onChange, onSubmit, hint, hero = false }: Props) {
  const text = useText();
  const hintId = useId();
  const narrow = useSyncExternalStore(onNarrowChange, narrowNow, () => false);
  // The field grows with what is typed, wrapped lines included, as the prototype's does (design/core.js); the bar's
  // max-height (180px) then lets it scroll. Measured again when the text or the field's width changes.
  const field = useRef<HTMLTextAreaElement>(null);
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
  }, [value]);
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (composing(event)) return;
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      onSubmit();
    }
  };
  return (
    <div className={classes('cmd', hero && 'cmd--hero')} data-mode={mode}>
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
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={onKeyDown}
        />
        {shows(hint) && (
          <p id={hintId} className="cmd__hint">
            {hint}
          </p>
        )}
      </div>
      <button type="button" className="cmd__go" onClick={onSubmit}>
        {text(`command.action.${mode}`)}
        <kbd className="kbd">{text('key.enter')}</kbd>
      </button>
    </div>
  );
}
