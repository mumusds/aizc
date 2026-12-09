// T006's receipt remedies in a real browser against the real API and worker (ADR-053): an article whose page was not
// to be had says so on its receipt and offers 只留链接 and 重试 there. 只留链接 sends nothing and shows the item saved
// and done; 重试 asks for its page again (refreshResource, 202), and the page follows the save until the worker has
// fetched it. The worker's double (tests/e2e/backend.py) refuses the blocked account's pages until this test lets
// them go.
import { randomUUID } from 'node:crypto';
import { expect, type Page, test } from '@playwright/test';
import { account } from './accounts.ts';
import { copy } from './copy.ts';
import { release } from './worker.ts';

const WORKER_MS = 20_000; // the worker takes a job within a cycle; generous for three engines on one machine
const SAVES = '/api/v1/ingestions';
const REFRESH = /^\/api\/v1\/resources\/[^/]+\/refresh$/;

const text = copy('zh-CN');

test.use({ locale: 'zh-CN' });

/** Signs in as the blocked account; what each refreshResource sent was answered, in order. */
async function signedIn(page: Page): Promise<{ username: string; refreshed: number[] }> {
  const { username, password } = account('blocked');
  await page.goto('/login');
  await page.getByLabel(text('auth.username')).fill(username);
  await page.getByLabel(text('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: text('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
  const refreshed: number[] = [];
  page.on('response', (response) => {
    if (response.request().method() === 'POST' && REFRESH.test(new URL(response.url()).pathname)) {
      refreshed.push(response.status());
    }
  });
  return { username, refreshed };
}

/** Saves an article link of its own (a link already in the workspace would merge into it, T011): its 202. */
async function save(page: Page, name: string): Promise<void> {
  const field = page.getByRole('textbox', { name: text('command.label') });
  await field.fill(`https://example.org/${name}-${randomUUID()}`);
  const accepted = page.waitForResponse(
    (response) => new URL(response.url()).pathname === SAVES && response.request().method() === 'POST',
  );
  await field.press('Enter');
  expect((await accepted).status()).toBe(202);
  await expect(field).toHaveValue('');
}

test('an article whose page was not to be had is kept as its link, or fetched again until it is had', async ({
  page,
}) => {
  const { username, refreshed } = await signedIn(page);
  const receipts = page.locator('section.receipts');
  const row = receipts.locator('.row');
  const keep = receipts.getByRole('button', { name: text('error.fetch.keep_link') });
  const again = receipts.getByRole('button', { name: text('error.retry') });

  // Its page refused: the item says its link is saved and its page cannot be read for now, needs action, and offers
  // both remedies, not the draft back.
  await save(page, 't006-kept');
  await expect(row.locator('.row__sub')).toHaveText(text('receipt.fetch_blocked'), { timeout: WORKER_MS });
  await expect(row.locator('.pill')).toHaveText(text('state.processing.needs_action'));
  await expect(keep).toBeVisible();
  await expect(again).toBeVisible();
  await expect(receipts.getByRole('button', { name: text('receipt.restore') })).toHaveCount(0);

  // Kept as its link: nothing sent, the item saved and done.
  await keep.click();
  await expect(row.locator('.row__sub')).toHaveText(text('receipt.saved'));
  await expect(row.locator('.pill')).toHaveText(text('receipt.done'));
  await expect(keep).toHaveCount(0);
  await expect(again).toHaveCount(0);
  expect(refreshed).toEqual([]);

  // Another, its page refused too, then let go: fetched again from the receipt, and followed until it is had.
  await save(page, 't006-again');
  const first = row.first(); // the newest receipt comes first
  await expect(first.locator('.row__sub')).toHaveText(text('receipt.fetch_blocked'), { timeout: WORKER_MS });
  const takeBack = release(username);
  try {
    await again.click();
    await expect.poll(() => refreshed).toEqual([202]);
    await expect(first.locator('.pill')).toHaveText(text('receipt.done'), { timeout: WORKER_MS });
    await expect(first.locator('.row__sub')).not.toHaveText(text('receipt.fetch_blocked'));
    await expect(again).toHaveCount(0);
    await expect(keep).toHaveCount(0);
  } finally {
    takeBack();
  }
  // The first is still kept as its link, the second had: one refresh, answered 202.
  await expect(row.nth(1).locator('.pill')).toHaveText(text('receipt.done'));
  expect(refreshed).toEqual([202]);
});
