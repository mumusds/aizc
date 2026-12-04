import type { ReactNode } from 'react';
import { classes } from './classes.ts';

/** Where toasts appear: above the status bar, read out politely as they come. */
export function Toasts({ children }: { children: ReactNode }) {
  return (
    <div className="toasts" role="status">
      {children}
    </div>
  );
}

interface Props {
  tone?: 'plain' | 'warn' | 'danger';
  children: ReactNode;
  action?: { label: ReactNode; onClick: () => void }; // undo, retry (docs/14 §3: undo rather than confirm)
}

/** docs/39 §5 toast: one line of what happened, and at most one thing to do about it. */
export function Toast({ tone = 'plain', children, action }: Props) {
  return (
    <div className={classes('toast', tone !== 'plain' && `toast--${tone}`)}>
      <span>{children}</span>
      {action && (
        <button type="button" className="btn btn--sm" onClick={action.onClick}>
          {action.label}
        </button>
      )}
    </div>
  );
}
