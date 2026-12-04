import { type InputHTMLAttributes, type ReactNode, useId } from 'react';
import { classes } from './classes.ts';

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, 'aria-describedby' | 'aria-invalid'> & {
  label: ReactNode;
  help?: ReactNode;
  error?: ReactNode;
  mono?: boolean;
};

const shows = (node: ReactNode) => node != null && node !== false && node !== true && node !== '';

/** A labelled input (docs/39 §5): the label names it, the help and the error describe it, and an error marks it invalid. */
export function Field({ label, help, error, mono = false, id, className, ...input }: Props) {
  const ownId = useId();
  const inputId = id ?? ownId;
  const helpId = `${inputId}-help`;
  const errorId = `${inputId}-error`;
  // `error={failed && text(key)}` passes false when all is well: only something to show counts.
  const hasHelp = shows(help);
  const hasError = shows(error);
  const describedBy = classes(hasHelp && helpId, hasError && errorId);
  return (
    <div className="field">
      <label htmlFor={inputId}>{label}</label>
      <input
        {...input}
        id={inputId}
        className={classes('input', mono && 'input--mono', className)}
        aria-describedby={describedBy || undefined}
        aria-invalid={hasError ? true : undefined}
      />
      {hasHelp && (
        <p id={helpId} className="field__help">
          {help}
        </p>
      )}
      {hasError && (
        <p id={errorId} className="field__error">
          {error}
        </p>
      )}
    </div>
  );
}
