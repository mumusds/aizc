import { type InputHTMLAttributes, type ReactNode, useId } from 'react';
import { classes } from './classes.ts';

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, 'aria-describedby' | 'aria-invalid'> & {
  label: ReactNode;
  help?: ReactNode;
  error?: ReactNode;
  mono?: boolean;
};

/** A labelled input (docs/39 §5): the label names it, the help and the error describe it, and an error marks it invalid. */
export function Field({ label, help, error, mono = false, id, className, ...input }: Props) {
  const ownId = useId();
  const inputId = id ?? ownId;
  const helpId = `${inputId}-help`;
  const errorId = `${inputId}-error`;
  const describedBy = classes(help != null && helpId, error != null && errorId);
  return (
    <div className="field">
      <label htmlFor={inputId}>{label}</label>
      <input
        {...input}
        id={inputId}
        className={classes('input', mono && 'input--mono', className)}
        aria-describedby={describedBy || undefined}
        aria-invalid={error != null ? true : undefined}
      />
      {help != null && (
        <p id={helpId} className="field__help">
          {help}
        </p>
      )}
      {error != null && (
        <p id={errorId} className="field__error">
          {error}
        </p>
      )}
    </div>
  );
}
