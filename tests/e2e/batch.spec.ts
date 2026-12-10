// T003's batch of links in a real browser against the real API and worker (J04, ADR-082): 100 links, some already
// saved, some written twice, some whose pages are not to be had. The preview counts them before anything is saved;
// confirmed, the receipt is one row with its counts, every item's row under it when opened; the batch retry fetches
// again only the pages not had, one answered before the next is asked, and nothing saved before is made again. The
// worker's double (tests/e2e/backend.py) refuses the batch account's pages on pageless.example.org until this test
// lets them go.
import { randomUUID } from 'node:crypto';
import { expect, type Page, type Response, test } from '@playwright/test';
import { account } from './accounts.ts';
import { copy } from './copy.ts';
import { release } from './worker.ts';

const WORKER_MS = 20_000; // the worker takes a job within a cycle; generous for three engines on one machine
const BATCH_MS = 180_000; // a hundred pages fetched and read, a job a workspace each cycle
const SAVES = '/api/v1/ingestions';
const PREVIEW = '/api/v1/ingestions/preview';
const REFRESH = /^\/api\/v1\/resources\/[^/]+\/refresh$/;

const text = copy('zh-CN');
const say = (key: string, count: number) => text(key).replace('{count}', String(count));

test.use({ locale: 'zh-CN' });

interface Item {
  status: string;
  resource_id: string | null;
}

/** Signs in as the batch account. */
async function signedIn(page: Page): Promise<string> {
  const { username, password } = account('batch');
  await page.goto('/login');
  await page.getByLabel(text('auth.username')).fill(username);
  await page.getByLabel(text('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: text('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
  return username;
}

/** The items of a save as the API has them now (getIngestion, with the page's session). */
async function itemsOf(page: Page, statusUrl: string): Promise<Item[]> {
  const read = await page.request.get(statusUrl);
  expect(read.status()).toBe(200);
  return ((await read.json()) as { items: Item[] }).items;
}

test('a hundred links: previewed and counted, saved as one row, only the pages not had fetched again', async ({
  page,
}) => {
  test.setTimeout(BATCH_MS + 60_000);
  const username = await signedIn(page);
  const field = page.getByRole('textbox', { name: text('command.label') });
  const receipts = page.locator('section.receipts');
  const row = receipts.locator('.row');
  const tally = receipts.locator('.batch__tally span');
  const run = randomUUID(); // links of this run's own: a link already in the workspace would merge into it
  const link = (name: string) => `https://example.org/j04-${run}/${name}`;
  const saved = Array.from({ length: 5 }, (_, i) => link(`saved-${i + 1}`));
  const pageless = Array.from({ length: 3 }, (_, i) => `https://pageless.example.org/j04-${run}/${i + 1}`);
  const fresh = Array.from({ length: 87 }, (_, i) => link(`new-${i + 1}`));
  const links = [...saved, ...pageless, ...fresh, ...fresh.slice(0, 5)]; // the last five written twice
  expect(links).toHaveLength(100);

  // Five of them saved first (no preview: no more than 20), and made.
  const posted = (response: Response) =>
    new URL(response.url()).pathname === SAVES && response.request().method() === 'POST';
  let accepted = page.waitForResponse(posted);
  await field.fill(saved.join('\n'));
  await field.press('Enter');
  const first = await accepted;
  expect(first.status()).toBe(202);
  const firstUrl = ((await first.json()) as { status_url: string }).status_url;
  const made = async () => (await itemsOf(page, firstUrl)).filter((item) => item.resource_id !== null).length;
  await expect.poll(made, { timeout: WORKER_MS }).toBe(5); // its job done: their resources are there to merge into
  const before = await itemsOf(page, firstUrl);

  // All hundred: previewed first, 90 new (the pageless ones too), 5 saved already, 5 repeated; nothing saved yet.
  const previewed = page.waitForResponse((response) => new URL(response.url()).pathname === PREVIEW);
  await field.fill(links.join('\n'));
  await field.press('Enter');
  const preview = await previewed;
  expect(preview.status()).toBe(200);
  const said = ((await preview.json()) as { items: Item[] }).items;
  expect(said.map((item) => item.status)).toEqual([
    ...saved.map(() => 'existing'),
    ...[...pageless, ...fresh].map(() => 'new'),
    ...fresh.slice(0, 5).map(() => 'repeated'),
  ]);
  expect(said.slice(0, 5).map((item) => item.resource_id)).toEqual(before.map((item) => item.resource_id));
  const dialog = page.getByRole('dialog', { name: text('batch.preview.title') });
  await expect(dialog.locator('.batch__counts dd')).toHaveText(['90', '5', '5']);
  await expect(dialog).toContainText(say('batch.preview.lead', 100));
  await expect(row).toHaveCount(5);

  // Confirmed: one row for the hundred, the first save's five after it; counted as the worker ends each item.
  accepted = page.waitForResponse(posted);
  await dialog.getByRole('button', { name: say('batch.preview.confirm', 100) }).click();
  const batch = await accepted;
  expect(batch.status()).toBe(202);
  await expect(dialog).toHaveCount(0);
  await expect(field).toHaveValue('');
  await expect(tally).toHaveText(
    [say('batch.count.saved', 87), say('batch.count.existing', 10), say('batch.count.needs_action', 3)],
    { timeout: BATCH_MS },
  );
  await expect(row).toHaveCount(6);
  await expect(row.first().locator('.row__title')).toHaveText(say('batch.summary', 100));

  // Opened: every item's row under it, the three without their pages said so; closed again.
  await receipts.getByRole('button', { name: say('batch.expand', 100) }).click();
  await expect(row).toHaveCount(106);
  await expect(receipts.locator('.row__sub', { hasText: text('receipt.fetch_blocked') })).toHaveCount(3);
  await receipts.getByRole('button', { name: text('batch.collapse') }).click();
  await expect(row).toHaveCount(6);

  // The pages let go, the three fetched again from the batch's row, each once the one before was answered.
  const asked: string[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST' && REFRESH.test(new URL(request.url()).pathname)) asked.push('asked');
  });
  page.on('response', (response) => {
    if (response.request().method() === 'POST' && REFRESH.test(new URL(response.url()).pathname)) {
      asked.push(`answered ${response.status()}`);
    }
  });
  const takeBack = release(username);
  try {
    await receipts.getByRole('button', { name: say('batch.retry_blocked', 3) }).click();
    const one = ['asked', 'answered 202'];
    await expect.poll(() => asked, { timeout: WORKER_MS }).toEqual([...one, ...one, ...one]);
    await expect(tally).toHaveText([say('batch.count.saved', 90), say('batch.count.existing', 10)], {
      timeout: BATCH_MS,
    });
  } finally {
    takeBack();
  }

  // Nothing made again: the five saved before merged into their resources, the five written twice into the first.
  const after = await itemsOf(page, ((await batch.json()) as { status_url: string }).status_url);
  expect(after).toHaveLength(100);
  expect(after.slice(0, 5).map((item) => [item.status, item.resource_id])).toEqual(
    before.map((item) => ['duplicate', item.resource_id]),
  );
  expect(after.slice(95).map((item) => [item.status, item.resource_id])).toEqual(
    after.slice(8, 13).map((item) => ['duplicate', item.resource_id]),
  );
  expect(new Set(after.map((item) => item.resource_id)).size).toBe(95); // the five saved before, and 90 made
  expect(asked.filter((e) => e === 'asked')).toHaveLength(3);
});
