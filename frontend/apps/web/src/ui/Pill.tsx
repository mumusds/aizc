import type { ReactNode } from 'react';
import { classes } from './classes.ts';

export type PillTone = 'plain' | 'ok' | 'warn' | 'danger' | 'info';

/** docs/39 §5 state pill: a short state in its tone's colour; `busy` adds a turning mark (still when motion is off). */
export function Pill({
  tone = 'plain',
  busy = false,
  children,
}: {
  tone?: PillTone;
  busy?: boolean;
  children: ReactNode;
}) {
  return (
    <span className={classes('pill', tone !== 'plain' && `pill--${tone}`)}>
      {busy && <i className="spin" aria-hidden="true" />}
      {children}
    </span>
  );
}
