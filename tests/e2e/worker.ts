// What a test asks of the worker tests/e2e/backend.py runs, through the directory TV_E2E_WORKER_PAUSE names: hold it
// back (T001's save tests), or let a retry account's saves' jobs go (T035's retry test, ADR-040) or a blocked account's
// pages be had (T006's blocked test, ADR-053).
import { randomUUID } from 'node:crypto';
import { existsSync, rmSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { expect } from '@playwright/test';

function holds(): string {
  const found = process.env.TV_E2E_WORKER_PAUSE;
  if (!found) throw new Error('TV_E2E_WORKER_PAUSE is not set (tests/e2e/playwright.config.ts)');
  return found;
}

/**
 * Holds the worker back (tests/e2e/backend.py takes no job while a hold of a live process is there), once it answers
 * this hold between two cycles; the function returned lets go of this hold only (another test's stays).
 */
export async function holdWorker(): Promise<() => void> {
  const hold = path.join(holds(), `${process.pid}-${randomUUID()}.hold`); // the worker drops it if this process dies
  const go = () => rmSync(hold, { force: true });
  writeFileSync(hold, '');
  try {
    await expect.poll(() => existsSync(hold.replace(/\.hold$/, '.held')), { timeout: 5_000 }).toBe(true);
  } catch (error) {
    go();
    throw error;
  }
  return go;
}

/**
 * Lets the worker run `username`'s saves' jobs and fetches as the pipeline does anywhere (tests/e2e/backend.py fails a
 * retry account's saves' jobs, and refuses a blocked account's pages, until a release of a live process is there); the
 * function returned takes the release back.
 */
export function release(username: string): () => void {
  const file = path.join(holds(), `${process.pid}-${username}.release`);
  writeFileSync(file, '');
  return () => rmSync(file, { force: true });
}
