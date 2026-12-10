// T023 in a real browser against the real API (ADR-080's acceptance): dark, large and compact chosen in the settings
// are in force at once and after a reload; another browser context (another device) signed in to the same account
// takes them from the server; the reading size and the density show in the reader and the search's rows. The sign-in
// page, the home page, the reader and the settings send no request anywhere but the app's own origin, and none for a
// font (only the system's fonts are used, design/tokens.css).
import { randomUUID } from 'node:crypto';
import { type BrowserContext, expect, type Page, type Request, test } from '@playwright/test';
import { account } from './accounts.ts';
import { copy } from './copy.ts';

const zh = copy('zh-CN');
test.use({ locale: 'zh-CN' });
const WORKER_MS = 20_000; // the worker takes a job within a cycle; generous for three engines on one machine
const FONT_FILE = /\.(woff2?|ttf|otf|eot)(\?|$)/i;

/** Every request the context's pages send, from now on. */
function record(context: BrowserContext) {
  const sent: Request[] = [];
  context.on('request', (request) => sent.push(request));
  return sent;
}

/** None went anywhere but the app's origin, and none was for a font. */
function onlyOwn(sent: Request[], origin: string) {
  expect(sent.length).toBeGreaterThan(0);
  const elsewhere = sent.map((request) => request.url()).filter((url) => new URL(url).origin !== origin);
  expect(elsewhere).toEqual([]);
  const fonts = sent.filter((request) => request.resourceType() === 'font' || FONT_FILE.test(request.url()));
  expect(fonts.map((request) => request.url())).toEqual([]);
}

async function signIn(page: Page) {
  const { username, password } = account('appearance');
  await page.goto('/login');
  await page.getByLabel(zh('auth.username')).fill(username);
  await page.getByLabel(zh('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: zh('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
}

/** What <html> says: the theme, the reading size and the density (null: not set). */
const html = (page: Page) =>
  page.evaluate(() => {
    const { theme, reading, density } = document.documentElement.dataset;
    return { theme: theme ?? null, reading: reading ?? null, density: density ?? null };
  });
const CHOSEN = { theme: 'dark', reading: '20', density: 'compact' };
const NOTHING = { theme: null, reading: '17', density: null };

/** Saves an article as a program does (generated Markdown, ADR-039) and waits for its content: a word and its id. */
async function article(page: Page) {
  const word = `e2e${randomUUID().slice(0, 8)}`;
  const api = page.context().request;
  const { csrf_token: csrf } = (await (await api.get('/api/v1/auth/me')).json()) as { csrf_token: string };
  const markdown = [`# 外观 ${word}`, `这一段用来看阅读字号：${word}。`.repeat(8), '## 第二节', '再写一段。'].join(
    '\n\n',
  );
  const saved = await api.post('/api/v1/ingestions', {
    headers: { Origin: new URL(page.url()).origin, 'X-CSRF-Token': csrf, 'Idempotency-Key': randomUUID() },
    data: {
      source_kind: 'ai_generated',
      client: 'web',
      generated_content: { title: `外观 ${word}`, markdown, producer: 'e2e' },
    },
  });
  expect(saved.status()).toBe(202);
  const { ingestion_id: ingestion } = (await saved.json()) as { ingestion_id: string };
  let id = '';
  await expect
    .poll(
      async () => {
        const read = (await (await api.get(`/api/v1/ingestions/${ingestion}`)).json()) as {
          status: string;
          items: { resource_id: string | null }[];
        };
        id = read.items[0]?.resource_id ?? '';
        return read.status;
      },
      { timeout: WORKER_MS },
    )
    .toBe('completed');
  await expect
    .poll(
      async () =>
        ((await (await api.get(`/api/v1/resources/${id}`)).json()) as { processing_state: string }).processing_state,
      { timeout: WORKER_MS },
    )
    .toBe('ready');
  return { word, id };
}

/** Chooses an option of the appearance rows, and waits for it to be saved. */
async function choose(page: Page, key: string) {
  const saved = page.waitForResponse(
    (response) => response.url().endsWith('/api/v1/settings/preferences') && response.request().method() === 'PUT',
  );
  await page.getByRole('button', { name: zh(key), exact: true }).click();
  expect((await saved).status()).toBe(200);
}
const pressed = (page: Page, key: string) =>
  expect(page.getByRole('button', { name: zh(key), exact: true })).toHaveAttribute('aria-pressed', 'true');

test('dark, large and compact are kept after a reload and on another device; nothing is asked of anyone else', async ({
  page,
  browser,
  baseURL,
}) => {
  if (baseURL === undefined) throw new Error('tests/e2e/playwright.config.ts sets baseURL');
  const origin = new URL(baseURL).origin;
  const sent = record(page.context());
  await page.goto('/login');
  expect(await html(page)).toEqual(NOTHING);
  await signIn(page);
  const { word, id } = await article(page);

  await page.goto('/settings');
  await pressed(page, 'settings.appearance.theme.system');
  await choose(page, 'settings.appearance.theme.dark');
  expect(await html(page)).toEqual({ ...NOTHING, theme: 'dark' });
  await choose(page, 'settings.appearance.reading.large');
  await choose(page, 'settings.appearance.density.compact');
  expect(await html(page)).toEqual(CHOSEN);

  await page.reload();
  expect(await html(page)).toEqual(CHOSEN);
  await pressed(page, 'settings.appearance.theme.dark');
  await pressed(page, 'settings.appearance.reading.large');
  await pressed(page, 'settings.appearance.density.compact');

  // The reader at 20 pixels, its line height still 1.85 of it; the search's rows compact, 8 pixels above and below.
  await page.goto(`/item/${id}`);
  const text = page.locator('.prose p').first();
  await expect(text).toContainText(word);
  const read = await text.evaluate((element) => {
    const style = getComputedStyle(element);
    return { size: style.fontSize, lineHeight: parseFloat(style.lineHeight) };
  });
  expect(read.size).toBe('20px');
  expect(read.lineHeight).toBeCloseTo(20 * 1.85, 0);
  await page.goto('/');
  const field = page.getByRole('textbox', { name: zh('command.label') });
  await field.fill(word); // searched as it is typed
  const row = page.getByRole('option').filter({ hasText: word });
  await expect(row).toHaveCount(1);
  expect(await row.evaluate((element) => getComputedStyle(element).paddingTop)).toBe('8px');
  onlyOwn(sent, origin);

  // Another device: nothing kept there, so the sign-in page has the defaults; once signed in, the server's.
  const other = await browser.newContext({ locale: 'zh-CN', baseURL, ignoreHTTPSErrors: true });
  try {
    const elsewhere = record(other);
    const second = await other.newPage();
    await second.goto('/login');
    expect(await html(second)).toEqual(NOTHING);
    await signIn(second);
    await expect.poll(() => html(second)).toEqual(CHOSEN);
    await second.goto('/settings');
    await pressed(second, 'settings.appearance.reading.large');
    onlyOwn(elsewhere, origin);
  } finally {
    await other.close();
  }
});
