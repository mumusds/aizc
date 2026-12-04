import type { ButtonHTMLAttributes } from 'react';
import { classes } from './classes.ts';

export type ButtonVariant = 'default' | 'primary' | 'ghost' | 'danger';

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  small?: boolean;
  block?: boolean;
};

/** docs/39 §5 button. A plain button unless told otherwise, so it never submits a form by accident. */
export function Button({
  variant = 'default',
  small = false,
  block = false,
  type = 'button',
  className,
  ...rest
}: Props) {
  const variantClass = variant === 'default' ? false : `btn--${variant}`;
  return (
    <button
      type={type}
      className={classes('btn', variantClass, small && 'btn--sm', block && 'btn--block', className)}
      {...rest}
    />
  );
}
