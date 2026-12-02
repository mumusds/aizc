import { type KeyboardEvent, type ReactNode, useId, useSyncExternalStore } from 'react';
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
          rows={Math.max(1, value.split('\n').length)} // grows with its lines, up to the bar's height limit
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
