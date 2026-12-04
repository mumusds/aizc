// T035 in a real browser against the real API and worker (ADR-040): a save whose job failed for good says so on its
// receipt and offers 重试 there, not 放回命令栏; the retry queues the job again (retryJob, 202), and the page follows the
// save until the worker has made it. The worker's double (tests/e2e/backend.py) fails the retry account's saves' jobs
// until this test lets them go.
import { randomUUID } from 'node:crypto';
import { rmSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { expect, test } from '@playwright/test';
import { account } from './accounts.ts';
import { copy } from './copy.ts';

const WORKER_MS = 20_000; // the worker takes a job within a cycle; generous for three engines on one machine
const SAVES = '/api/v1/ingestions';
const JOB = /^\/api\/v1\/jobs\/[^/]+$/;
const RETRY = /^\/api\/v1\/jobs\/[^/]+\/retry$/;

/** A job as getJob gives it (contracts/openapi.yaml), the part this test reads. */
interface Job {
  state: string;
  attempt: number;
}

/**
 * Lets the worker's double run `username`'s saves' jobs as the pipeline does anywhere (tests/e2e/backend.py: a release
 * of a live process); the function returned takes the release back.
 */
function release(username: string): () => void {
  const holds = process.env.TV_E2E_WORKER_PAUSE;
  if (!holds) throw new Error('TV_E2E_WORKER_PAUSE is not set (tests/e2e/playwright.config.ts)');
  const file = path.join(holds, `${process.pid}-${username}.release`);
  writeFileSync(file, '');
  return () => rmSync(file, { force: true });
}

test.use({ locale: 'zh-CN' });

test('a save whose job failed for good is retried from its receipt and followed until it is made', async ({ page }) => {
  const text = copy('zh-CN');
  const { username, password } = account('retry');
  await page.goto('/login');
  await page.getByLabel(text('auth.username')).fill(username);
  await page.getByLabel(text('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: text('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
  // What the page reads of the save's job (getJob) and what its retries (retryJob) are answered, in order.
  const jobReads: Job[] = [];
  const retried: number[] = [];
  page.on('response', async (response) => {
    const at = new URL(response.url()).pathname;
    const method = response.request().method();
    if (method === 'POST' && RETRY.test(at)) retried.push(response.status());
    if (method === 'GET' && JOB.test(at)) {
      const body = (await response.json().catch(() => null)) as Job | null;
      if (body) jobReads.push({ state: body.state, attempt: body.attempt });
    }
  });
  const field = page.getByRole('textbox', { name: text('command.label') });
  const receipts = page.locator('section.receipts');
  const row = receipts.locator('.row');
  const retry = receipts.getByRole('button', { name: text('error.retry') });
  const restore = receipts.getByRole('button', { name: text('receipt.restore') });

  // A link of its own each run: a save of a link already in the workspace would merge into it (T011).
  await field.fill(`https://example.org/t035-${randomUUID()}`);
  const accepted = page.waitForResponse(
    (response) => new URL(response.url()).pathname === SAVES && response.request().method() === 'POST',
  );
  await field.press('Enter');
  const answer = await accepted;
  expect(answer.status()).toBe(202);
  const { job_id: job } = (await answer.json()) as { job_id: string };
  await expect(field).toHaveValue('');

  // Failed for good, its attempts not spent: the receipt says so and offers the retry, not the draft back.
  await expect(row.locator('.pill')).toHaveText(text('state.processing.failed'), { timeout: WORKER_MS });
  await expect(row.locator('.row__sub')).toHaveText(text('receipt.failed'));
  await expect(retry).toBeVisible();
  await expect(restore).toHaveCount(0);
  await expect.poll(() => jobReads).toEqual([{ state: 'failed', attempt: 1 }]);

  const takeBack = release(username);
  try {
    await retry.click();
    await expect.poll(() => retried).toEqual([202]);
    await expect(row.locator('.pill')).toHaveText(text('receipt.done'), { timeout: WORKER_MS });
    await expect(retry).toHaveCount(0);
    await expect(restore).toHaveCount(0);
  } finally {
    takeBack();
  }
  // The same job ran once more and was done: its count goes on from the failure (ADR-040), not from zero.
  const now = await page.request.get(`/api/v1/jobs/${job}`);
  expect(now.status()).toBe(200);
  const done = (await now.json()) as Job;
  expect({ state: done.state, attempt: done.attempt }).toEqual({ state: 'succeeded', attempt: 2 });
  expect(retried).toEqual([202]);
});
