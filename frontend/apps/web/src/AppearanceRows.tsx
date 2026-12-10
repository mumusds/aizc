import { useEffect } from 'react';
import { ApiFailure } from './api.ts';
import {
  align,
  type Appearance,
  choose,
  DENSITIES,
  nearest,
  READING,
  readMark,
  stillAligns,
  THEMES,
  useAppearance,
} from './appearance.ts';
import { useText } from './I18nProvider.tsx';
import { useNotify } from './notices.tsx';
import { useApi, useSession } from './session.tsx';

const SIZE_NAMES = ['small', 'medium', 'large'] as const; // READING's, in its order

let saves: Promise<void> = Promise.resolve(); // the saves to the server, one at a time in the order chosen
let latest = 0; // the latest choice's number: an earlier one not sent yet is not sent at all

/**
 * Saves a choice to the server (setPreferences, the whole appearance): one at a time, so the server ends with the
 * latest; a choice overtaken by a later one before its turn is not sent. The latest not saved is said, and stays in
 * force here; a session gone (401) is the sign-in page's to say.
 */
function useSave(): (appearance: Appearance) => void {
  const call = useApi();
  const notify = useNotify();
  return (appearance) => {
    const mine = (latest += 1);
    saves = saves.then(async () => {
      if (mine !== latest) return;
      try {
        await call('PUT', '/settings/preferences', { appearance });
      } catch (failure) {
        if (mine !== latest) return; // a later choice is still to be saved
        if (!(failure instanceof ApiFailure && failure.status === 401)) notify('settings.appearance.failed', 'warn');
      }
    });
  };
}

/**
 * Once a session starts, the server's appearance (getPreferences) aligned here: what it has wins. Not taken when a
 * choice was made on this page after the read began, nor when the read fails (this device's stays).
 */
export function useAppearanceSync() {
  const call = useApi();
  const { session } = useSession();
  const since = session.state === 'in' ? session.since : null;
  useEffect(() => {
    if (since === null) return;
    let live = true;
    const mark = readMark();
    call<unknown>('GET', '/settings/preferences').then(
      (body) => {
        // Another shape than the contract's (not an object): nothing of it is taken.
        const appearance =
          typeof body === 'object' && body !== null ? (body as { appearance?: unknown }).appearance : null;
        if (live && stillAligns(mark)) align(appearance);
      },
      () => undefined, // unread: this device's appearance stays
    );
    return () => {
      live = false;
    };
  }, [call, since]);
}

/** The preferences' appearance rows (w18-settings): theme, reading size, list density, each a segmented choice. */
export function AppearanceRows() {
  const text = useText();
  const appearance = useAppearance();
  const save = useSave();
  const pick = (change: Partial<Appearance>, now: boolean) => {
    if (!now) save(choose(change));
  };
  const shown = nearest(appearance.reader_font_size);
  return (
    <>
      <div className="setrow">
        <div>{text('settings.appearance.theme')}</div>
        <div className="seg">
          {THEMES.map((theme) => (
            <button
              key={theme}
              type="button"
              aria-pressed={appearance.theme === theme}
              onClick={() => pick({ theme }, appearance.theme === theme)}
            >
              {text(`settings.appearance.theme.${theme}`)}
            </button>
          ))}
        </div>
      </div>
      <div className="setrow">
        <div>{text('settings.appearance.reading')}</div>
        <div className="seg">
          {READING.map((size, n) => (
            <button
              key={size}
              type="button"
              aria-pressed={shown === size}
              onClick={() => pick({ reader_font_size: size }, shown === size)}
            >
              {text(`settings.appearance.reading.${SIZE_NAMES[n] ?? 'medium'}`)}
            </button>
          ))}
        </div>
      </div>
      <div className="setrow">
        <div>{text('settings.appearance.density')}</div>
        <div className="seg">
          {DENSITIES.map((density) => (
            <button
              key={density}
              type="button"
              aria-pressed={appearance.list_density === density}
              onClick={() => pick({ list_density: density }, appearance.list_density === density)}
            >
              {text(`settings.appearance.density.${density}`)}
            </button>
          ))}
        </div>
      </div>
    </>
  );
}
