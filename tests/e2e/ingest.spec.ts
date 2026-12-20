// T001 in a real browser against the real API and worker (tests/e2e/backend.py runs the pipeline's jobs): Enter in
// save mode frees the bar at once and the receipt says 已存入 only after the 202; each item's row shows its type (by
// contracts/vectors/url_kind.json), title and state, and follows the job to the end; a link, text with a link and a
// long text, in Chinese and in English; offline nothing is sent and the input stays; after a refresh the command bar's
// search finds what was saved; and the row says what the prototype's says for the same save (ADR-038), its title the
// link until the page is read and then the page's (docs/31 section 5, ADR-059).
import { randomUUID } from 'node:crypto';
import { expect, type Page, type Request, test } from '@playwright/test';
import { account, type Name } from './accounts.ts';
import { copy } from './copy.ts';
import { DESIGN } from './playwright.config.ts';
import { holdWorker } from './worker.ts';

type Locale = 'zh-CN' | 'en';
const WORKER_MS = 20_000; // the worker takes a job within a cycle; generous for three engines on one machine
const QUIET_MS = 6_500; // longer than any of the page's own timers (a status read's 3 s, the session check's 5 s)
const SAVES = '/api/v1/ingestions';
// The title of the page every article link is in these tests (tests/conftest.py PAGE, the worker's stand-in for the
// web): not its link, so the row's title changes once the page is read (ADR-059).
const PAGE_TITLE = 'page';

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
  // What the page itself reads of each ingestion (getIngestion), in order.
  const reads = new Map<string, Ingestion[]>();
  page.on('response', async (response) => {
    const at = new URL(response.url()).pathname;
    if (response.request().method() !== 'GET' || !at.startsWith(`${SAVES}/`)) return;
    const body = (await response.json().catch(() => null)) as Ingestion | null;
    if (body) reads.set(at, [...(reads.get(at) ?? []), body]);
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
  /**
   * Saves `input` with the worker held: the page reads the ingestion again and again, each item queued each time, and
   * the rows are `items` queued, then the rows `before` as they were; let go, the page's own last read has each item
   * succeeded, and the rows say so. Gives the rows as they are then.
   */
  const held = async (input: string, items: Omit<Row, 'state'>[], before: Row[]): Promise<Row[]> => {
    let id = '';
    const readsOf = () => reads.get(`${SAVES}/${id}`) ?? [];
    const queued = items.map(() => 'queued');
    const go = await holdWorker();
    try {
      await field.fill(input);
      const accepted = page.waitForResponse(
        (response) => new URL(response.url()).pathname === SAVES && response.request().method() === 'POST',
      );
      await field.press('Enter');
      id = ((await (await accepted).json()) as { ingestion_id: string }).ingestion_id;
      await expect(field).toHaveValue('');
      await expect.poll(() => readsOf().length, { timeout: 10_000 }).toBeGreaterThanOrEqual(2);
      expect(readsOf().map((read) => [read.status, read.items.map((item) => item.status)])).toEqual(
        readsOf().map(() => ['accepted', queued]),
      );
      await expect // shown as read (the page draws what it read), the rows before it as they were
        .poll(rows)
        .toEqual([...items.map((item) => ({ ...item, state: text('state.processing.queued') })), ...before]);
    } finally {
      go();
    }
    await expect.poll(() => readsOf().at(-1)?.status, { timeout: WORKER_MS }).toBe('completed');
    expect(
      readsOf()
        .at(-1)
        ?.items.map((item) => item.status),
    ).toEqual(items.map(() => 'succeeded'));
    const done = [...items.map((item) => ({ ...item, state: text('receipt.done') })), ...before];
    await expect.poll(rows, { timeout: WORKER_MS }).toEqual(done);
    return done;
  };
  return { text, field, posts, answers, receipts, rows, held };
}

/** A receipt row as it reads (`rows()`). */
interface Row {
  type: string | null;
  glyph: string | null;
  title: string;
  sub: string | null;
  state: string | null;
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

/** An ingestion as getIngestion gives it: its status and its items' (contracts/openapi.yaml). */
interface Ingestion {
  status: string;
  items: { status: string }[];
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
      const { text, field, posts, answers, held } = await home(page, name, locale);
      const words = locale === 'en' ? 'ai coding' : 'ai 编程';
      const saved = text('receipt.saved_processing');
      // Each save with the worker held: the rows show the items queued, as getIngestion has them before the worker
      // takes the job; let go, the page follows them to done (held()).
      let shown = await held(
        `${words} https://github.com/xxx/xxx`,
        [{ type: text('type.project'), glyph: text('mark.project'), title: 'https://github.com/xxx/xxx', sub: saved }],
        [],
      );
      expect(posts[0]?.body).toEqual({
        input_text: `${words} https://github.com/xxx/xxx`,
        source_kind: 'manual',
        client: 'web',
      });
      expect(posts[0]?.key).toMatch(/^[0-9a-f]{32}$/);

      shown = await held(
        'https://www.youtube.com/watch?v=abc https://e.org/',
        [
          {
            type: text('type.website.video'),
            glyph: text('mark.website.video'),
            title: 'https://www.youtube.com/watch?v=abc',
            sub: saved,
          },
          {
            type: text('type.website.bookmark'),
            glyph: text('mark.website.bookmark'),
            title: 'https://e.org/',
            sub: saved,
          },
        ],
        shown,
      );

      const first = locale === 'en' ? 'Notes on vector indexes' : '向量索引的笔记';
      const run = randomUUID().replaceAll('-', '').slice(0, 12);
      const last = `ivf${run}`; // this run's own, at the very end: the whole text is what is saved
      const long = `${first}\n${'HNSW 与 IVF 的取舍，'.repeat(20)}\n${last}`;
      shown = await held(
        long,
        [
          {
            type: text('type.note.snippet'),
            glyph: text('mark.note.snippet'),
            title: first,
            sub: text('receipt.saved_snippet'),
          },
        ],
        shown,
      );
      expect(shown).toHaveLength(4); // one row, then two more, then one more: none lost, none twice
      expect(posts).toHaveLength(3);
      expect(posts[2]?.body).toEqual({ input_text: long, source_kind: 'manual', client: 'web' });
      expect(new Set(posts.map((p) => p.key)).size).toBe(3); // a key of its own for each save
      expect(answers.map((a) => a.status)).toEqual([202, 202, 202]);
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
      // found by what was typed, alone; titled by its page, read before the save ended (ADR-059); this save's, as its
      // snippet (the words it was saved from) says: every stand-in page has the one title
      await expect(page.locator('[role="listbox"] .row__title')).toHaveText([PAGE_TITLE]);
      await expect(page.locator('[role="listbox"] .row__sub')).toContainText([`${word} ${link}`]);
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
      // Whatever of these the page shows at any moment from the Enter on, a toast or a status line included: each
      // change of the page is looked at before it is painted.
      // And what it had shown when the save's answer reached it: taken as the page's own fetch hands the answer over,
      // before any code of the page has it.
      await page.evaluate(
        ([said, saves]) => {
          const page = window as unknown as { seen: string[]; atAnswer: string[] | null };
          const seen: string[] = [];
          page.seen = seen;
          page.atAnswer = null;
          const look = () => {
            const now = document.body.innerText;
            for (const words of said) if (now.includes(words) && !seen.includes(words)) seen.push(words);
          };
          new MutationObserver(look).observe(document.body, {
            subtree: true,
            childList: true,
            characterData: true,
            attributes: true,
          });
          look();
          const sent = window.fetch.bind(window);
          window.fetch = async (input, init) => {
            const answer = await sent(input, init);
            const to = new URL(input instanceof Request ? input.url : String(input), location.href).pathname;
            if (to === saves && (init?.method ?? 'GET') === 'POST') {
              look();
              page.atAnswer = [...seen];
            }
            return answer;
          };
        },
        [[text('receipt.saved'), text('receipt.saved_processing'), text('receipt.saved_snippet')], SAVES] as const,
      );
      const seen = () => page.evaluate(() => (window as unknown as { seen: string[] }).seen);
      await field.press('Enter');
      await expect(field).toHaveValue('');
      expect(await answered).toBe(202); // written: only the page does not know yet
      expect(await seen()).toEqual([]); // nothing said saved, not even for a moment
      expect((await rows())[0]).toEqual({
        type: null,
        glyph: null,
        title: 'https://e.org/slow',
        sub: null,
        state: text('receipt.sending'),
      });
      release();
      await expect(receipts.locator('.row').first().locator('.row__sub')).toHaveText(text('receipt.saved_processing'));
      expect(await page.evaluate(() => (window as unknown as { atAnswer: string[] | null }).atAnswer)).toEqual([]); // up to the answer
      expect(await seen()).toContain(text('receipt.saved_processing')); // and the record does see it, once it is so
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

    test(`the row says what the prototype's says for the same save, then the page's title (ADR-038, ADR-059, ${locale})`, async ({
      page,
    }) => {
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

      const { field, rows } = await home(page, name, locale);
      const { state, ...shown } = prototype;
      const head = (row: Row | undefined) =>
        row && { type: row.type, glyph: row.glyph, title: row.title, sub: row.sub };
      // Before the page is read (the worker held): the mark, the title (the link) and the detail as the prototype's.
      const go = await holdWorker();
      try {
        await field.fill(link);
        await field.press('Enter');
        await expect(field).toHaveValue('');
        await expect.poll(async () => head((await rows())[0])).toEqual(shown);
      } finally {
        go();
      }
      // Both done: the state as the prototype's; the title the page's, where the prototype, with no backend to read
      // the page, keeps the link (docs/31 section 5: the link first, then the title).
      await expect
        .poll(async () => (await rows())[0], { timeout: WORKER_MS })
        .toEqual({
          ...shown,
          title: PAGE_TITLE,
          state,
        });
    });
  });
}

test.describe('tags on the receipt', () => {
  test.use({ locale: 'zh-CN' });

  test("the #tags written in a save show on its row once stored, as the user's; saved again, on both rows (ADR-044)", async ({
    page,
  }) => {
    const { text, field, posts, receipts } = await home(page, 'tags', 'zh-CN'); // an account no save has used
    const link = 'https://github.com/xxx/xxx';
    const input = `#ai 编程笔记 ${link}`; // T002's acceptance
    const chip = (name: string) => text('receipt.tag').replace('{name}', name) + text('tag.by_user');
    const rows = receipts.locator('.row');
    await field.fill(input);
    await field.press('Enter');
    await expect(field).toHaveValue('');
    await expect(rows.first().locator('.pill')).toHaveText(text('receipt.done'), { timeout: WORKER_MS }); // made
    await expect(rows.first().locator('.row__title')).toHaveText(link);
    const tag = rows.first().locator('.row__foot .tag');
    await expect(tag).toHaveText([chip('ai')]);
    await expect(tag.locator('.tag__name')).toBeVisible();
    await expect(tag).toHaveAttribute('title', text('tag.by_user'));
    await expect(tag).not.toHaveClass(/tag--ai/);
    expect(posts.at(-1)?.body).toEqual({ input_text: input, source_kind: 'manual', client: 'web' }); // as typed
    await field.fill(`#rust ${link}`); // the same link again: merged into the resource the first save made
    await field.press('Enter');
    await expect(rows).toHaveCount(2);
    await expect(rows.first().locator('.pill')).toHaveText(text('receipt.merged'), { timeout: WORKER_MS });
    for (const row of [rows.nth(0), rows.nth(1)]) {
      await expect(row.locator('.row__foot .tag')).toHaveText([chip('ai'), chip('rust')]); // the resource's, now
    }
  });
});
