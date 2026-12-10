// The appearance (T023, ADR-080): theme, reading size and list density. Kept on the device (localStorage) and in
// force from the page's first moment; once signed in, what the server has wins and is kept here too; a choice takes
// effect at once, here, and is then saved to the server (setPreferences, the whole appearance).
import { useSyncExternalStore } from 'react';

export type Theme = 'system' | 'light' | 'dark';
export type Density = 'comfortable' | 'compact';
/** As the contract has it: reader_font_size any whole number from 14 to 24, though the page offers READING only. */
export interface Appearance {
  theme: Theme;
  reader_font_size: number;
  list_density: Density;
}

export const THEMES: readonly Theme[] = ['system', 'light', 'dark'];
export const READING = [16, 17, 20] as const; // docs/39's type scale: 16 and 20, and the text's 17
export const DENSITIES: readonly Density[] = ['comfortable', 'compact'];
export const DEFAULT: Appearance = { theme: 'system', reader_font_size: 17, list_density: 'comfortable' };
export const KEY = 'tv.appearance';

/** The size the page reads a stored one at: the nearest it offers, the smaller of two as near. */
export function nearest(size: number): (typeof READING)[number] {
  let best: (typeof READING)[number] = READING[0];
  for (const each of READING) if (Math.abs(each - size) < Math.abs(best - size)) best = each;
  return best;
}

/** The fields of `given` that are the contract's (Preferences.appearance), each as it is; the others are left out. */
export function validOf(given: unknown): Partial<Appearance> {
  const found = typeof given === 'object' && given !== null ? (given as Record<string, unknown>) : {};
  const out: Partial<Appearance> = {};
  if (THEMES.includes(found.theme as Theme)) out.theme = found.theme as Theme;
  const size = found.reader_font_size;
  if (typeof size === 'number' && Number.isInteger(size) && size >= 14 && size <= 24) out.reader_font_size = size;
  if (DENSITIES.includes(found.list_density as Density)) out.list_density = found.list_density as Density;
  return out;
}

/** What this device keeps: each field it has right, the default for the rest (nothing kept, or nothing readable). */
export function kept(): Appearance {
  try {
    return { ...DEFAULT, ...validOf(JSON.parse(window.localStorage.getItem(KEY) ?? 'null')) };
  } catch {
    return DEFAULT; // not JSON, or no storage to read: as if nothing were kept
  }
}

/** Puts the appearance in force on <html>: the theme (none: the system's), the reading size, the density. */
export function apply(appearance: Appearance) {
  const root = document.documentElement;
  if (appearance.theme === 'system') delete root.dataset.theme;
  else root.dataset.theme = appearance.theme;
  root.dataset.reading = String(nearest(appearance.reader_font_size));
  if (appearance.list_density === 'compact') root.dataset.density = 'compact';
  else delete root.dataset.density;
}

let current: Appearance = DEFAULT;
let changes = 0; // each change made on this page: a read of the server's begun before one is not taken
const listeners = new Set<() => void>();
const changed = () => listeners.forEach((listener) => listener());

/** What is in force now, re-rendering on a change. */
export function useAppearance(): Appearance {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => current,
  );
}

/** The appearance put in force and kept on this device. */
function settle(next: Appearance) {
  current = next;
  apply(next);
  try {
    window.localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    // storage full or refused: in force on this page all the same
  }
  changed();
}

/**
 * Starts the appearance: what this device keeps, in force at once, and followed when another tab of this browser
 * changes it (a storage event). Returns what stops following.
 */
export function startAppearance(): () => void {
  current = kept();
  apply(current);
  changed();
  const follow = (event: StorageEvent) => {
    if (event.key !== KEY) return;
    current = kept();
    apply(current);
    changed();
  };
  window.addEventListener('storage', follow);
  return () => window.removeEventListener('storage', follow);
}

/** A choice made on this page: in force and kept at once; the whole appearance, to be saved to the server. */
export function choose(change: Partial<Appearance>): Appearance {
  changes += 1;
  settle({ ...current, ...change });
  return current;
}

/** A mark for a read of the server's appearance: `stillAligns(mark)` is false once a choice was made after it. */
export const readMark = () => changes;
export const stillAligns = (mark: number) => mark === changes;

/** The server's appearance, once signed in: each field it has wins, the rest stays as this device has it. */
export function align(fromServer: unknown) {
  const saved = validOf(fromServer);
  if (Object.keys(saved).length > 0) settle({ ...current, ...saved }); // nothing saved there: nothing to write here
}
