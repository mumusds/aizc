import { useText } from '../I18nProvider.tsx';

export type InputMode = 'save' | 'search' | 'ask' | 'memo' | 'secret' | 'remind' | 'import' | 'browse';

/**
 * The command bar's mode label (docs/39 §1, docs/14 §9): the mode in words, in the mode's colour, and a live region,
 * so a change of mode is read out.
 */
export function ModeLabel({ mode }: { mode: InputMode }) {
  const text = useText();
  return (
    <span className="mode-label" data-mode={mode} aria-live="polite">
      {text(`command.mode.${mode}`)}
    </span>
  );
}
