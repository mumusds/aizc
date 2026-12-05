import { useEffect, useState } from 'react';

// Shared by the settings sections that list what changes with time (access tokens, models).
const TICK_MS = 15_000; // how often "expired" and "how long ago" are worked out again while the section is open
const WAIT_MS = 30_000; // a request with no whole answer by then, its body included, is given up (as ingest's saves)

/** How long ago, in the interface language, in the largest whole unit (ADR-039: no copy key of its own). */
export function ago(locale: string, at: string, now: number): string {
  const seconds = Math.round((Date.parse(at) - now) / 1000);
  const words = new Intl.RelativeTimeFormat(locale, { numeric: 'auto' });
  if (Math.abs(seconds) < 60) return words.format(seconds, 'second');
  if (Math.abs(seconds) < 3600) return words.format(Math.trunc(seconds / 60), 'minute');
  if (Math.abs(seconds) < 86_400) return words.format(Math.trunc(seconds / 3600), 'hour');
  return words.format(Math.trunc(seconds / 86_400), 'day');
}

/**
 * Asks with a limit: a request with no whole answer within WAIT_MS, its body included, is given up. It then fails as
 * unreachable, or as incomplete when a yes had come (api.ts). `closed`, given, gives it up too (the section closed).
 */
export async function waited<T>(ask: (signal: AbortSignal) => Promise<T>, closed?: AbortSignal): Promise<T> {
  const wait = new AbortController();
  const timer = setTimeout(() => wait.abort(), WAIT_MS);
  try {
    return await ask(closed ? AbortSignal.any([closed, wait.signal]) : wait.signal);
  } finally {
    clearTimeout(timer);
  }
}

/** The time now, worked out again every TICK_MS and as soon as the page is shown again. */
export function useNow(): number {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const tick = () => setNow(Date.now());
    const timer = setInterval(tick, TICK_MS);
    const shown = () => {
      if (document.visibilityState === 'visible') tick();
    };
    document.addEventListener('visibilitychange', shown);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', shown);
    };
  }, []);
  return now;
}
