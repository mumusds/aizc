import type { ReactNode } from 'react';
import { classes } from './classes.ts';

/** docs/39 §5 tag: a solid border when the user added it, a dashed one when AI did (docs/14 §3); `on` when chosen. */
export function Tag({ by, on = false, children }: { by: 'user' | 'ai'; on?: boolean; children: ReactNode }) {
  return <span className={classes('tag', by === 'ai' && 'tag--ai', on && 'tag--on')}>{children}</span>;
}
