import { classes } from './classes.ts';

/** docs/39 §5 switch (the prototype's): on or off, said to assistive technology as a switch with its label. */
export function Switch({
  on,
  label,
  disabled = false,
  onChange,
}: {
  on: boolean;
  label: string;
  disabled?: boolean;
  onChange: () => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={label}
      className={classes('switch', on && 'is-on')}
      disabled={disabled}
      onClick={onChange}
    />
  );
}
