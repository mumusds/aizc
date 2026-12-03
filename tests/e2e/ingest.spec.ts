// T001 in a real browser against the real API and worker (tests/e2e/backend.py runs the pipeline's jobs): Enter in
// save mode frees the bar at once and the receipt says 已存入 only after the 202; each item's row shows its type (by
// contracts/vectors/url_kind.json), title and state, and follows the job to the end; a link, text with a link and a
// long text, in Chinese and in English; offline nothing is sent and the input stays; after a refresh the command bar's
// search finds what was saved; and the row says what the prototype's says for the same save (ADR-038).
import { expect, type Page, test } from '@playwright/test';
import { account, type Name } from './accounts.ts';
import { copy } from './copy.ts';
import { DESIGN } from './playwright.config.ts';

type Locale = 'zh-CN' | 'en';
const WORKER_MS = 20_000; // the worker takes a job within a cycle; generous for three engines on one machine

/** Signs the account in on the home page; `posts` lists the createIngestion requests the page sends, in order. */
async function home(page: Page, name: Name, locale: Locale) {
  const text = copy(locale);
  const posts: { key: string | undefined; body: unknown }[] = [];
  const { username, password } = account(name);
  await page.goto('/login');
  await page.getByLabel(text('auth.username')).fill(username);
  await page.getByLabel(text('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: text('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
  page.on('request', (request) => {
    if (new URL(request.url()).pathname !== '/api/v1/ingestions' || request.method() !== 'POST') return;
    posts.push({ key: request.headers()['idempotency-key'], body: request.postDataJSON() });
  });
  const field = page.getByRole('textbox', { name: text('command.label') });
  await expect(field).toBeVisible();
  const receipts = page.locator('section.receipts');
  /** The rows as they read: the mark's name and character, the title, the detail and the state. */
  const rows = () =>
    receipts.locator('.row').evaluateAll((all) =>
      all.map((row) => ({
        type: row.querySelector('.mark')?.getAttribute('aria-label') ?? null,
        glyph: row.querySelector('.mark')?.textContent ?? null,
        title: row.querySelector('.row__title')?.textContent ?? '',
        sub: row.querySelector('.row__sub')?.textContent ?? null,
        state: row.querySelector('.pill')?.textContent ?? null,
      })),
    );
  return { text, field, posts, receipts, rows };
}

/** Saves `input` and waits until the first row of the receipts (the latest save's) says done. */
async function save(page: Page, input: string, locale: Locale) {
  const { text, field, receipts } = await current(page, locale);
  await field.fill(input);
  await field.press('Enter');
  await expect(field).toHaveValue('');
  await expect(receipts.locator('.row').first().locator('.pill')).toHaveText(text('receipt.done'), {
    timeout: WORKER_MS,
  });
}

async function current(page: Page, locale: Locale) {
  const text = copy(locale);
  return {
    text,
    field: page.getByRole('textbox', { name: text('command.label') }),
    receipts: page.locator('section.receipts'),
  };
}

for (const [locale, name] of [
  ['zh-CN', 'ingest'],
  ['en', 'ingest_en'],
] as const) {
  test.describe(`saving in ${locale}`, () => {
    test.use({ locale });

    test(`a link, text with a link and a long text become rows with their types, done by the worker (${locale})`, async ({
      page,
    }) => {
      const { text, posts, rows } = await home(page, name, locale);
      const words = locale === 'en' ? 'ai coding' : 'ai 编程';
      await save(page, `${words} https://github.com/xxx/xxx`, locale);
      expect(posts[0]?.body).toEqual({
        input_text: `${words} https://github.com/xxx/xxx`,
        source_kind: 'manual',
        client: 'web',
      });
      expect(posts[0]?.key).toMatch(/^[0-9a-f]{32}$/);
      expect((await rows())[0]).toEqual({
        type: text('type.project'),
        glyph: text('mark.project'),
        title: 'https://github.com/xxx/xxx',
        sub: text('receipt.saved_processing'),
        state: text('receipt.done'),
      });

      await save(page, 'https://www.youtube.com/watch?v=abc https://e.org/', locale);
      await expect(page.locator('section.receipts .row .pill')).toHaveText(Array(3).fill(text('receipt.done')), {
        timeout: WORKER_MS,
      });
      expect((await rows()).slice(0, 2).map((r) => [r.type, r.title])).toEqual([
        [text('type.website.video'), 'https://www.youtube.com/watch?v=abc'],
        [text('type.website.bookmark'), 'https://e.org/'],
      ]);

      const first = locale === 'en' ? 'Notes on vector indexes' : '向量索引的笔记';
      const long = `${first}\n${'HNSW 与 IVF 的取舍，'.repeat(20)}`;
      await save(page, long, locale);
      expect((await rows())[0]).toEqual({
        type: text('type.note.snippet'),
        glyph: text('mark.note.snippet'),
        title: first,
        sub: text('receipt.saved_snippet'),
        state: text('receipt.done'),
      });
      expect(posts).toHaveLength(3);
      expect(new Set(posts.map((p) => p.key)).size).toBe(3); // a key of its own for each save
    });

    test(`what was saved is still there after a refresh, and the command bar's search finds it (${locale})`, async ({
      page,
    }) => {
      const { text } = await home(page, name, locale);
      const word = locale === 'en' ? 'kraken' : '海怪';
      await save(page, `${word} https://example.org/sea/monster`, locale);
      await page.reload();
      const { field } = await current(page, locale);
      await field.fill(word); // short text: searched, as the account's preferences have it
      await expect(page.locator('.mode-label')).toHaveText(text('command.mode.search'));
      await field.press('Enter');
      await expect(page.locator('[role="listbox"] .row__title')).toContainText(['https://example.org/sea/monster']);
    });

    test(`已存入 only after the server answered, and offline nothing is sent and the input stays (${locale})`, async ({
      page,
      context,
    }) => {
      const { text, field, posts, receipts, rows } = await home(page, name, locale);
      let release: () => void = () => {};
      const held = new Promise<void>((resolve) => (release = resolve));
      await page.route('**/api/v1/ingestions', async (route) => {
        await held; // the server's answer waits here
        await route.continue();
      });
      await field.fill('https://e.org/slow');
      await field.press('Enter');
      await expect(field).toHaveValue('');
      await expect(receipts.locator('.row').first().locator('.pill')).toHaveText(text('receipt.sending'));
      await expect(receipts).not.toContainText(text('receipt.saved_processing'));
      release();
      await expect(receipts.locator('.row').first().locator('.pill')).toHaveText(text('receipt.done'), {
        timeout: WORKER_MS,
      });
      await page.unroute('**/api/v1/ingestions');

      await context.setOffline(true);
      const before = posts.length;
      await field.fill('https://e.org/offline 断网');
      await field.press('Enter');
      expect((await rows())[0]).toEqual({
        type: null,
        glyph: null,
        title: 'https://e.org/offline 断网',
        sub: text('receipt.offline'),
        state: text('receipt.not_saved'),
      });
      await expect(field).toHaveValue('https://e.org/offline 断网');
      expect(posts).toHaveLength(before);
      await context.setOffline(false);
    });

    test(`on a phone-wide screen a receipt still shows its state (${locale})`, async ({ page }) => {
      await page.setViewportSize({ width: 390, height: 844 });
      const { text, receipts } = await home(page, name, locale);
      await save(page, 'https://example.net/narrow', locale);
      const state = receipts.locator('.row').first().locator('.pill');
      await expect(state).toHaveText(text('receipt.done'));
      await expect(state).toBeInViewport();
      const box = await state.boundingBox();
      expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(390); // no wider than the screen
    });

    test(`the row says what the prototype's says for the same save (ADR-038, ${locale})`, async ({ page }) => {
      const link = 'https://example.com/post/1';
      const lang = locale === 'en' ? 'en' : 'zh';
      await page.goto(`${DESIGN}/web/index.html?theme=light&lang=${lang}&fresh=1#/home`);
      const protoField = page.locator('textarea.cmd__input').first();
      await protoField.fill(link);
      await protoField.press('Enter');
      const protoRow = page.locator('.row', { has: page.locator('.row__title', { hasText: link }) }).first();
      await expect(protoRow).toBeVisible();
      const prototype = await protoRow.evaluate((row) => ({
        type: row.querySelector('.mark')?.getAttribute('title') ?? null,
        glyph: row.querySelector('.mark')?.textContent ?? null,
        title: row.querySelector('.row__title')?.textContent ?? '',
        sub: row.querySelector('.row__sub')?.textContent ?? null,
        state: row.querySelector('.pill')?.textContent ?? null,
      }));

      const { rows } = await home(page, name, locale);
      await save(page, link, locale);
      expect((await rows())[0]).toEqual(prototype);
    });
  });
}
