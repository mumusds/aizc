import type { ReactNode } from 'react';

/** The class names that apply, in order: `classes('btn', primary && 'btn--primary')`. */
export const classes = (...names: (string | false | null | undefined)[]): string => names.filter(Boolean).join(' ');

/** Whether a node shows anything: `error={failed && text(key)}` passes false when all is well. */
export const shows = (node: ReactNode): boolean => node != null && node !== false && node !== true && node !== '';

/** Whether a key comes while an input method is composing (isComposing, or keyCode 229 as Safari sends it): no key
 * then does anything (docs/14 §4). */
export const composing = (event: { nativeEvent: KeyboardEvent; keyCode: number }): boolean =>
  event.nativeEvent.isComposing || event.keyCode === 229;
