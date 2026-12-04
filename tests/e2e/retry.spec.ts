// T035 in a real browser against the real API and worker (ADR-040): a save whose job failed for good says so on its
// receipt and offers 重试 there, not 放回命令栏; the retry queues the job again (retryJob, 202), and the page follows the
// save, read again and again while the job waits, until the worker has made it. The worker's double
// (tests/e2e/backend.py) fails the retry account's saves' jobs until this test lets them go.
import { randomUUID } from 'node:crypto';
import { expect, type Response, test } from '@playwright/test';
import { account } from './accounts.ts';
import { copy } from './copy.ts';
import { holdWorker, release } from './worker.ts';

const WORKER_MS = 20_000; // the worker takes a job within a cycle; generous for three engines on one machine
const SAVES = '/api/v1/ingestions';
const JOB = /^\/api\/v1\/jobs\/[^/]+$/;
const RETRY = /^\/api\/v1\/jobs\/[^/]+\/retry$/;

/** A job as getJob gives it (contracts/openapi.yaml), the part this test reads. */
interface Job {
  state: string;
  attempt: number;
}

/** An ingestion as getIngestion gives it: its status and its items' (contracts/openapi.yaml). */
interface Ingestion {
  status: string;
  items: { status: string }[];
}

const READING = 'reading'; // a read whose answer is still being taken in

/**
 * A read as the page got it: its status and its items' when it is a 200 with a body that is one; else what it was
 * instead (another status, or a body that did not read), so that an assertion on the reads sees it.
 */
async function readOf(response: Response): Promise<Ingestion> {
  if (response.status() !== 200) return { status: `HTTP ${response.status()}`, items: [] };
  try {
    const body = (await response.json()) as Ingestion;
    return { status: body.status, items: body.items.map((item) => ({ status: item.status })) };
  } catch (error) {
    return { status: `unreadable: ${String(error)}`, items: [] };
  }
}

/** A job read as the page got it, the same way (readOf). */
async function jobOf(response: Response): Promise<Job> {
  if (response.status() !== 200) return { state: `HTTP ${response.status()}`, attempt: -1 };
  try {
    const body = (await response.json()) as Job;
    return { state: body.state, attempt: body.attempt };
  } catch (error) {
    return { state: `unreadable: ${String(error)}`, attempt: -1 };
  }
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
  // What the page reads of the save (getIngestion) and of its job (getJob), and what its retries (retryJob) are
  // answered, each in the order the answers came (a slot taken at once, filled once its body is in).
  const reads: Ingestion[] = [];
  const jobReads: Job[] = [];
  const retried: number[] = [];
  page.on('response', async (response) => {
    const at = new URL(response.url()).pathname;
    const method = response.request().method();
    if (method === 'POST' && RETRY.test(at)) retried.push(response.status());
    if (method !== 'GET') return;
    if (JOB.test(at)) {
      const slot = jobReads.push({ state: READING, attempt: -1 }) - 1;
      jobReads[slot] = await jobOf(response);
    } else if (at.startsWith(`${SAVES}/`)) {
      const slot = reads.push({ status: READING, items: [] }) - 1;
      reads[slot] = await readOf(response);
    }
  });
  // Each read of the job the page sent, counted as it goes out (an answer still to come included).
  const jobAsked: string[] = [];
  page.on('request', (request) => {
    const at = new URL(request.url()).pathname;
    if (request.method() === 'GET' && JOB.test(at)) jobAsked.push(at);
  });
  // A read of the save or of its job that got no answer at all (the connection failed before one came).
  const lost: string[] = [];
  page.on('requestfailed', (request) => {
    const at = new URL(request.url()).pathname;
    if (request.method() === 'GET' && (JOB.test(at) || at.startsWith(`${SAVES}/`))) {
      lost.push(`${at}: ${request.failure()?.errorText ?? 'failed'}`);
    }
  });
  const taken = (list: Ingestion[]) => list.every((read) => read.status !== READING);
  const shown = (read: Ingestion) => [read.status, read.items.map((item) => item.status)];
  const field = page.getByRole('textbox', { name: text('command.label') });
  const row = page.locator('section.receipts .row');
  const pill = row.locator('.pill');
  const retry = page.locator('section.receipts').getByRole('button', { name: text('error.retry') });
  const restore = page.locator('section.receipts').getByRole('button', { name: text('receipt.restore') });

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

  // Failed for good, its attempts not spent: the receipt shows so (each mark seen once it says so, not an earlier
  // one) and offers the retry, not the draft back. Every read of the save was a whole answer.
  await expect(pill).toHaveText(text('state.processing.failed'), { timeout: WORKER_MS });
  await expect(pill).toBeVisible();
  await expect(row.locator('.row__sub')).toHaveText(text('receipt.failed'));
  await expect(row.locator('.row__sub')).toBeVisible();
  await expect(retry).toBeVisible();
  await expect(restore).toHaveCount(0);
  await expect.poll(() => taken(reads)).toBe(true);
  expect(
    reads.map((read) => read.status).filter((status) => !['accepted', 'processing', 'failed'].includes(status)),
  ).toEqual([]);
  expect(shown(reads.at(-1) ?? { status: '', items: [] })).toEqual(['failed', ['failed']]);
  await expect.poll(() => jobReads).toEqual([{ state: 'failed', attempt: 1 }]);

  const takeBack = release(username);
  try {
    // Retried with the worker held: the page reads the save again and again, the job queued again and its item with
    // it, and shows the item queued; let go, the worker makes it and the page's own last read says so.
    const before = reads.length;
    const since = () => reads.slice(before);
    const go = await holdWorker();
    try {
      await retry.click();
      await expect.poll(() => retried).toEqual([202]);
      await expect.poll(() => (taken(since()) ? since().length : 0), { timeout: 10_000 }).toBeGreaterThanOrEqual(2);
      const held = since().filter((read) => read.status !== READING); // a read under way now is not one of these
      expect(held.map(shown)).toEqual(held.map(() => ['processing', ['queued']]));
      await expect(pill).toHaveText(text('state.processing.queued'));
      await expect(pill).toBeVisible();
      await expect(retry).toHaveCount(0);
      await expect(restore).toHaveCount(0);
    } finally {
      go();
    }
    await expect.poll(() => reads.at(-1)?.status, { timeout: WORKER_MS }).toBe('completed');
    expect(shown(reads.at(-1) ?? { status: '', items: [] })).toEqual(['completed', ['succeeded']]);
    expect(
      since()
        .map((read) => read.status)
        .filter((status) => !['processing', 'completed'].includes(status)),
    ).toEqual([]);
    await expect(pill).toHaveText(text('receipt.done'), { timeout: WORKER_MS });
    await expect(pill).toBeVisible();
    await expect(retry).toHaveCount(0);
    await expect(restore).toHaveCount(0);
  } finally {
    takeBack();
  }
  // Queued (202): the page followed the save, not its job, and every read it made had its answer.
  expect(jobAsked).toEqual([`/api/v1/jobs/${job}`]);
  expect(jobReads).toEqual([{ state: 'failed', attempt: 1 }]);
  expect(lost).toEqual([]);
  // The same job ran once more and was done: its count goes on from the failure (ADR-040), not from zero.
  const now = await page.request.get(`/api/v1/jobs/${job}`);
  expect(now.status()).toBe(200);
  const done = (await now.json()) as Job;
  expect({ state: done.state, attempt: done.attempt }).toEqual({ state: 'succeeded', attempt: 2 });
  expect(retried).toEqual([202]);
});
