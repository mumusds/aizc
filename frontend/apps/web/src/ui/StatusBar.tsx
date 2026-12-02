import type { ReactNode } from 'react';
import { classes } from './classes.ts';

export type Tone = 'ok' | 'warn' | 'danger' | 'info' | 'idle';

export interface Segment {
  id: string;
  label: ReactNode;
  tone?: Tone;
  grow?: boolean; // takes the free space, pushing later segments to the right
}

/**
 * docs/39 §5 status bar: fixed to the bottom of the page, one segment per fact (sync, processing, the three models,
 * the vault). A segment's dot repeats in colour what its words say; the words are always there.
 */
export function StatusBar({ segments }: { segments: readonly Segment[] }) {
  return (
    <footer className="statusbar">
      {segments.map(({ id, label, tone, grow = false }) => (
        <span key={id} className={classes('statusbar__item', grow && 'statusbar__item--grow')}>
          {tone && <i className={classes('dot', tone !== 'idle' && `dot--${tone}`)} aria-hidden="true" />}
          {label}
        </span>
      ))}
    </footer>
  );
}
