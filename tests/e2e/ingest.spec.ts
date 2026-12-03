// T001 in a real browser against the real API and worker (tests/e2e/backend.py runs the pipeline's jobs): Enter in
// save mode frees the bar at once and the receipt says 已存入 only after the 202; each item's row shows its type (by
// contracts/vectors/url_kind.json), title and state, and follows the job to the end; a link, text with a link and a
// long text, in Chinese and in English; offline nothing is sent and the input stays; after a refresh the command bar's
// search finds what was saved; and the row says what the prototype's says for the same save (ADR-038).
import { randomUUID } from 'node:crypto';
import { existsSync, rmSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { expect, type Page, type Request, test } from '@playwright/test';
import { account, type Name } from './accounts.ts';
import { copy } from './copy.ts';
import { DESIGN } from './playwright.config.ts';

type Locale = 'zh-CN' | 'en';
const WORKER_MS = 20_000; // the worker takes a job within a cycle; generous for three engines on one machine
const QUIET_MS = 6_500; // longer than any of the page's own timers (a status read's 3 s, the session check's 5 s)
const SAVES = '/api/v1/ingestions';

/** What createIngestion answered: its status and the ingestion it names. */
interface Answer {
  status: number;
  ingestion: string;
}

/** Signs the account in on the home page; `posts` lists the createIngestion requests the page sends, in order, and
 * `answers` what each was answered. */
async function home(page: Page, name: Name, locale: Locale) {
  const text = copy(locale);
  const posts: { key: string | undefined; body: unknown }[] = [];
  const answers: Answer[] = [];
  const { username, password } = account(name);
  await page.goto('/login');
  await page.getByLabel(text('auth.username')).fill(username);
  await page.getByLabel(text('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: text('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
  page.on('request', (request) => {
    if (new URL(request.url()).pathname !== SAVES || request.method() !== 'POST') return;
    posts.push({ key: request.headers()['idempotency-key'], body: request.postDataJSON() });
  });
  page.on('response', async (response) => {
    if (new URL(response.url()).pathname !== SAVES || response.request().method() !== 'POST') return;
    const body = (await response.json().catch(() => ({}))) as { ingestion_id?: string };
    answers.push({ status: response.status(), ingestion: body.ingestion_id ?? '' });
  });
  const field = page.getByRole('textbox', { name: text('command.label') });
  await expect(field).toBeVisible();
  const receipts = page.locator('section.receipts');
  /**
   * The rows as they read: the mark's name and character, the title, the detail and the state; each part there is
   * seen on the page first (a part a style hides still has its text and its name).
   */
  const rows = async () => {
    for (const row of await receipts.locator('.row').all()) {
      for (const part of ['.mark', '.row__title', '.row__sub', '.pill']) {
        const found = row.locator(part);
        if ((await found.count()) > 0) await expect(found.first()).toBeVisible();
      }
    }
    return receipts.locator('.row').evaluateAll((all) =>
      all.map((row) => ({
        type: row.querySelector('.mark')?.getAttribute('aria-label') ?? null,
        glyph: row.querySelector('.mark')?.textContent ?? null,
        title: row.querySelector('.row__title')?.textContent ?? '',
        sub: row.querySelector('.row__sub')?.textContent ?? null,
        state: row.querySelector('.pill')?.textContent ?? null,
      })),
    );
  };
  return { text, field, posts, answers, receipts, rows };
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

/**
 * Holds the worker back (tests/e2e/backend.py takes no job while a hold is there), once it answers this hold between
 * two cycles; the function returned lets go of this hold only (another test's stays).
 */
async function holdWorker(): Promise<() => void> {
  const holds = process.env.TV_E2E_WORKER_PAUSE;
  if (!holds) throw new Error('TV_E2E_WORKER_PAUSE is not set (tests/e2e/playwright.config.ts)');
  const hold = path.join(holds, `${randomUUID()}.hold`);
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

/** An ingestion as getIngestion gives it: its status and its items' (contracts/openapi.yaml). */
interface Ingestion {
  status: string;
  items: { status: string }[];
}

/** The ingestion as the server has it now, read with the page's session. */
async function ingestion(page: Page, id: string) {
  const response = await page.request.get(`${SAVES}/${id}`);
  expect(response.status()).toBe(200);
  return (await response.json()) as Ingestion;
}

for (const [locale, name] of [
  ['zh-CN', 'ingest'],
  ['en', 'ingest_en'],
] as const) {
  test.describe(`saving in ${locale}`, () => {
    test.use({ locale });

    test(`a link, text with a link and a long text become rows with their types, followed until the worker is done (${locale})`, async ({
      page,
    }) => {
      const { text, field, posts, answers, receipts, rows } = await home(page, name, locale);
      const words = locale === 'en' ? 'ai coding' : 'ai 编程';
      // The worker held: the row shows the item queued, as getIngestion has it before the worker takes the job; let go,
      // the page follows it to done.
      // What the page itself reads of each ingestion (getIngestion), in order.
      const reads = new Map<string, Ingestion[]>();
      page.on('response', async (response) => {
        const at = new URL(response.url()).pathname;
        if (response.request().method() !== 'GET' || !at.startsWith(`${SAVES}/`)) return;
        const body = (await response.json().catch(() => null)) as Ingestion | null;
        if (body) reads.set(at, [...(reads.get(at) ?? []), body]);
      });
      let id = '';
      const readsOf = () => reads.get(`${SAVES}/${id}`) ?? [];
      const go = await holdWorker();
      try {
        await field.fill(`${words} https://github.com/xxx/xxx`);
        const accepted = page.waitForResponse(
          (response) => new URL(response.url()).pathname === SAVES && response.request().method() === 'POST',
        );
        await field.press('Enter');
        id = ((await (await accepted).json()) as { ingestion_id: string }).ingestion_id;
        await expect(field).toHaveValue('');
        // held: the page reads it again and again, queued each time, and the row says so
        await expect.poll(() => readsOf().length, { timeout: 10_000 }).toBeGreaterThanOrEqual(2);
        expect(readsOf().map((read) => [read.status, read.items.map((item) => item.status)])).toEqual(
          readsOf().map(() => ['accepted', ['queued']]),
        );
        expect((await rows())[0]).toEqual({
          type: text('type.project'),
          glyph: text('mark.project'),
          title: 'https://github.com/xxx/xxx',
          sub: text('receipt.saved_processing'),
          state: text('state.processing.queued'),
        });
      } finally {
        go();
      }
      // let go: the page's own next reads follow the job to its end, and the row says done
      await expect.poll(() => readsOf().at(-1)?.status, { timeout: WORKER_MS }).toBe('completed');
      expect(
        readsOf()
          .at(-1)
          ?.items.map((item) => item.status),
      ).toEqual(['succeeded']);
      await expect(receipts.locator('.row').first().locator('.pill')).toHaveText(text('receipt.done'));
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
      expect((await rows()).slice(0, 2)).toEqual([
        {
          type: text('type.website.video'),
          glyph: text('mark.website.video'),
          title: 'https://www.youtube.com/watch?v=abc',
          sub: text('receipt.saved_processing'),
          state: text('receipt.done'),
        },
        {
          type: text('type.website.bookmark'),
          glyph: text('mark.website.bookmark'),
          title: 'https://e.org/',
          sub: text('receipt.saved_processing'),
          state: text('receipt.done'),
        },
      ]);

      const first = locale === 'en' ? 'Notes on vector indexes' : '向量索引的笔记';
      const run = randomUUID().replaceAll('-', '').slice(0, 12);
      const last = `ivf${run}`; // this run's own, at the very end: the whole text is what is saved
      const long = `${first}\n${'HNSW 与 IVF 的取舍，'.repeat(20)}\n${last}`;
      await save(page, long, locale);
      expect((await rows())[0]).toEqual({
        type: text('type.note.snippet'),
        glyph: text('mark.note.snippet'),
        title: first,
        sub: text('receipt.saved_snippet'),
        state: text('receipt.done'),
      });
      expect(posts).toHaveLength(3);
      expect(posts[2]?.body).toEqual({ input_text: long, source_kind: 'manual', client: 'web' });
      expect(new Set(posts.map((p) => p.key)).size).toBe(3); // a key of its own for each save
      // what the rows say is what the server has: each save written (202) and its job done by the worker
      expect(answers.map((a) => a.status)).toEqual([202, 202, 202]);
      for (const answer of answers) {
        const now = await ingestion(page, answer.ingestion);
        expect(now.status).toBe('completed');
        expect(now.items.every((item) => item.status === 'succeeded')).toBe(true);
      }
      // and the long text's last word finds it: the server has all of it
      await field.fill(last);
      await expect(page.locator('.mode-label')).toHaveText(text('command.mode.search'));
      await field.press('Enter');
      await expect(page.locator('[role="listbox"] .row__title')).toHaveText([first]);
    });

    test(`what was saved is still there after a refresh, and the command bar's search finds it (${locale})`, async ({
      page,
    }) => {
      const { text } = await home(page, name, locale);
      // this run's own: an earlier run's save (same account, same database) cannot answer for it
      const run = randomUUID().replaceAll('-', '').slice(0, 12);
      const word = `${locale === 'en' ? 'kraken' : '海怪'}${run}`; // only in the words beside the link
      const link = `https://example.org/sea/${run}`;
      await save(page, `${word} ${link}`, locale);
      await page.reload();
      const { field } = await current(page, locale);
      await field.fill(word); // short text: searched, as the account's preferences have it
      await expect(page.locator('.mode-label')).toHaveText(text('command.mode.search'));
      await field.press('Enter');
      await expect(page.locator('[role="listbox"] .row__title')).toHaveText([link]); // found by what was typed, alone
    });

    test(`已存入 only after the server answered, and offline nothing is sent and the input stays (${locale})`, async ({
      page,
      context,
    }) => {
      const { text, field, posts, receipts, rows } = await home(page, name, locale);
      // The server writes the save at once; its answer is held back from the page until the test lets it go.
      let release: () => void = () => {};
      const held = new Promise<void>((resolve) => (release = resolve));
      let written: (status: number) => void = () => {};
      const answered = new Promise<number>((resolve) => (written = resolve));
      await page.route(`**${SAVES}`, async (route) => {
        const response = await route.fetch();
        written(response.status());
        await held;
        await route.fulfill({ response });
      });
      await field.fill('https://e.org/slow');
      await field.press('Enter');
      await expect(field).toHaveValue('');
      expect(await answered).toBe(202); // written: only the page does not know yet
      expect((await rows())[0]).toEqual({
        type: null,
        glyph: null,
        title: 'https://e.org/slow',
        sub: null,
        state: text('receipt.sending'),
      });
      release();
      await expect(receipts.locator('.row').first().locator('.row__sub')).toHaveText(text('receipt.saved_processing'));
      await expect(receipts.locator('.row').first().locator('.pill')).toHaveText(text('receipt.done'), {
        timeout: WORKER_MS,
      });
      await page.unroute(`**${SAVES}`);

      // Offline: the page sends nothing at all, to any address, from the Enter until well after it is back online.
      const run = randomUUID().replaceAll('-', '').slice(0, 12);
      const draft = `https://e.org/offline-${run} 断网`;
      const sent: string[] = [];
      const record = (request: Request) => sent.push(`${request.method()} ${request.url()}`);
      const before = posts.length;
      const notSaved = {
        type: null,
        glyph: null,
        title: draft,
        sub: text('receipt.offline'),
        state: text('receipt.not_saved'),
      };
      context.on('request', record); // from before the draft is typed: typing it sends nothing either
      await context.setOffline(true);
      await field.fill(draft);
      await field.press('Enter');
      expect((await rows())[0]).toEqual(notSaved);
      await expect(field).toHaveValue(draft);
      await context.setOffline(false);
      await new Promise((resolve) => setTimeout(resolve, QUIET_MS)); // the page's own timers have run
      context.off('request', record);
      expect(sent).toEqual([]);
      expect(posts).toHaveLength(before);
      await expect(field).toHaveValue(draft);
      expect((await rows())[0]).toEqual(notSaved);
    });

    test(`on a phone-wide screen a receipt still shows its state (${locale})`, async ({ page }) => {
      await page.setViewportSize({ width: 390, height: 844 });
      const { text, receipts } = await home(page, name, locale);
      await save(page, 'https://example.net/narrow', locale);
      const state = receipts.locator('.row').first().locator('.pill');
      await expect(state).toHaveText(text('receipt.done'));
      await expect(state).toBeVisible();
      await expect(state).toBeInViewport({ ratio: 1 }); // all of it on the screen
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
