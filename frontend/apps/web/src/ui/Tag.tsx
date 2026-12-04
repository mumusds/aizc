import type { ReactNode } from 'react';
import { useText } from '../I18nProvider.tsx';
import { classes } from './classes.ts';

/**
 * docs/39 §5 tag: a solid border when the user added it, a dashed one when AI did (docs/14 §3); `on` when chosen.
 * The border is not the only sign: hovering shows who added it, and a screen reader reads it after the tag.
 */
export function Tag({ by, on = false, children }: { by: 'user' | 'ai'; on?: boolean; children: ReactNode }) {
  const text = useText();
  const origin = text(by === 'ai' ? 'tag.by_ai' : 'tag.by_user');
  return (
    <span className={classes('tag', by === 'ai' && 'tag--ai', on && 'tag--on')} title={origin}>
      {children}
      <span className="sr-only">{origin}</span>
    </span>
  );
}
