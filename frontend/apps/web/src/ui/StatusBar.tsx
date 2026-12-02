import type { ReactNode } from 'react';
import { classes } from './classes.ts';

export type Tone = 'ok' | 'warn' | 'danger' | 'info' | 'idle';

export interface Segment {
  id: string;
  label: ReactNode;
  tone?: Tone;
  grow?: boolean; // takes the free space, pushing later segments to the right
  secondary?: boolean; // folds away on narrow screens, where only the first facts fit
}

/**
 * docs/39 §5 status bar: fixed to the bottom of the page, one segment per fact (sync, processing, the three models,
 * the vault). A segment's dot repeats in colour what its words say; the words are always there. On narrow screens the
 * secondary segments fold away and whatever still does not fit is cut, never pushed past the edge of the page.
 */
export function StatusBar({ segments }: { segments: readonly Segment[] }) {
  return (
    <footer className="statusbar">
      {segments.map(({ id, label, tone, grow = false, secondary = false }) => (
        <span
          key={id}
          className={classes(
            'statusbar__item',
            grow && 'statusbar__item--grow',
            secondary && 'statusbar__item--secondary',
          )}
        >
          {tone && <i className={classes('dot', tone !== 'idle' && `dot--${tone}`)} aria-hidden="true" />}
          {label}
        </span>
      ))}
    </footer>
  );
}
