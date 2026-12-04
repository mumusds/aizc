// After the run: the private directory holding the test accounts' passwords and the throwaway certificate goes
// (tests/e2e/playwright.config.ts). Only the one this process made: its path is kept in this process's memory when it
// is made, so nothing from the environment (another run's paths, a caller's directory) can name what is removed.
import { rmSync } from 'node:fs';

export const MADE = Symbol.for('techvault.e2e.private');

export function removePrivate(made: unknown = (globalThis as Record<symbol, unknown>)[MADE]) {
  if (typeof made === 'string' && made) rmSync(made, { recursive: true, force: true });
}

export default function removeAccounts() {
  const made = (globalThis as Record<symbol, unknown>)[MADE];
  // The runner that set this run up names itself in TV_E2E_RUNNER: it made a directory, so it must know which one.
  if (process.env.TV_E2E_RUNNER === String(process.pid) && typeof made !== 'string') {
    throw new Error('this run made a private directory but did not keep its path: it would be left behind');
  }
  removePrivate(made);
}
