// T027 in a real browser against the real API and worker (ADR-078, ADR-079 acceptance): an article saved by its link has
// two versions, the one its rules made and the one its structure made (the model, the fake of tests/e2e/backend.py,
// merges its first two paragraphs). Highlights made on the current one are still where they were once the older one is
// made current again, where its text says so for sure; one whose words appear twice there with nothing to tell them
// apart waits to be placed again, its own version still to be seen, and is placed again by a selection.
import { randomUUID } from 'node:crypto';
import { expect, type Page, test } from '@playwright/test';
import { account } from './accounts.ts';
import { copy } from './copy.ts';

const zh = copy('zh-CN');
test.use({ locale: 'zh-CN' });
const WORKER_MS = 30_000; // fetch, extract, structure: three jobs, a cycle each at least, three engines on one machine
// The article's page (tests/e2e/backend.py, MARKED_PAGE): its paragraphs.
const OPENING = '开头的一句。';
const REPEATED = '重复的句子在这里。';
const ONCE = '只出现一次的句子，写在最后。';

async function signIn(page: Page) {
  const { username, password } = account('annotations');
  await page.goto('/login');
  await page.getByLabel(zh('auth.username')).fill(username);
  await page.getByLabel(zh('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: zh('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
}

/** Saves a link as the command bar does, in the page's session; waits for its two versions. Its id. */
async function save(page: Page): Promise<string> {
  const api = page.context().request;
  const me = await api.get('/api/v1/auth/me');
  expect(me.status()).toBe(200);
  const { csrf_token: csrf } = (await me.json()) as { csrf_token: string };
  const saved = await api.post('/api/v1/ingestions', {
    headers: { Origin: new URL(page.url()).origin, 'X-CSRF-Token': csrf, 'Idempotency-Key': randomUUID() },
    data: { input_text: `https://e2e.invalid/annotations/${randomUUID()}`, source_kind: 'manual', client: 'web' },
  });
  expect(saved.status()).toBe(202);
  const { ingestion_id: ingestion } = (await saved.json()) as { ingestion_id: string };
  let id = '';
  await expect
    .poll(
      async () => {
        const read = (await (await api.get(`/api/v1/ingestions/${ingestion}`)).json()) as {
          items: { resource_id: string | null }[];
        };
        id = read.items[0]?.resource_id ?? '';
        if (id === '') return 0;
        const listed = await api.get(`/api/v1/resources/${id}/versions`);
        return listed.status() === 200 ? ((await listed.json()) as { items: unknown[] }).items.length : 0;
      },
      { timeout: WORKER_MS },
    )
    .toBe(2);
  return id;
}

/** The text paragraph whose text is this (the nth such, from 0). */
const paragraph = (page: Page, text: string, nth = 0) =>
  page
    .locator('.prose p[data-block]')
    .filter({ hasText: new RegExp(`^${text}$`) })
    .nth(nth);

/** Selects `quote` in the nth paragraph whose text is `within`, as a drag over it would (the page's own selection). */
async function select(page: Page, within: string, quote: string, nth = 0) {
  await paragraph(page, within, nth).evaluate((block, quote) => {
    const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
    const nodes: Text[] = [];
    for (let node = walker.nextNode(); node; node = walker.nextNode()) nodes.push(node as Text);
    const whole = nodes.map((node) => node.data).join('');
    const at = (offset: number): [Text, number] => {
      let left = offset;
      for (const node of nodes) {
        if (left <= node.data.length) return [node, left];
        left -= node.data.length;
      }
      throw new Error(`no offset ${offset}`);
    };
    const start = whole.indexOf(quote);
    if (start < 0) throw new Error(`no ${quote} in ${whole}`);
    document.getSelection()?.setBaseAndExtent(...at(start), ...at(start + quote.length));
  }, quote);
}

/** The highlights in the text: each one's paragraph, its text and its class. */
const marks = (page: Page) =>
  page
    .locator('.prose mark')
    .evaluateAll((all) =>
      all.map((mark) => [mark.closest('[data-block]')?.textContent, mark.textContent, mark.className]),
    );

test('highlights stay where the text says they are as versions change; one it cannot tell waits to be placed', async ({
  page,
}) => {
  test.setTimeout(120_000);
  await signIn(page);
  const id = await save(page);
  await page.goto(`/item/${id}`);
  // The current version is the structured one: the first two paragraphs are one.
  await expect(paragraph(page, OPENING + REPEATED)).toBeVisible();
  const versions = page.locator('.aside__versions .mini');
  await expect(versions).toHaveCount(2);
  await expect(versions.nth(0)).toContainText(zh('reader.version.current'));

  // A highlight in a colour, and one with a note.
  await select(page, OPENING + REPEATED, REPEATED);
  const toolbar = page.getByRole('toolbar', { name: zh('reader.highlight.toolbar') });
  await toolbar
    .getByRole('button', { name: zh('reader.highlight.with').replace('{color}', zh('reader.color.green')) })
    .click();
  await select(page, ONCE, '只出现一次');
  await toolbar.getByRole('button', { name: zh('reader.annotation.add') }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel(zh('reader.annotation.note')).fill('记一笔');
  await dialog.getByRole('button', { name: zh('common.save') }).click();
  await expect(dialog).toBeHidden();
  expect(await marks(page)).toEqual([
    [OPENING + REPEATED, REPEATED, 'hl hl--green'],
    [ONCE, '只出现一次', 'hl hl--yellow hl--noted'],
  ]);

  // The rules' version, read only, made current again.
  await versions
    .nth(1)
    .getByRole('button', { name: zh('reader.version.view') })
    .click();
  const notice = page.locator('.version-bar');
  await expect(notice).toBeVisible();
  await expect(paragraph(page, REPEATED, 1)).toBeVisible(); // its own paragraphs: the sentence twice
  expect(await marks(page)).toEqual([]); // the notes are on the other version
  await notice.getByRole('button', { name: zh('reader.version.restore') }).click();
  await expect(page.locator('.toasts')).toContainText(zh('reader.version.restored'));
  await expect(notice).toBeHidden();

  // Said once in it: still there. Said twice, with nothing to tell which: waiting, on the version it was made on.
  await expect(page.locator('.prose mark')).toHaveCount(1);
  expect(await marks(page)).toEqual([[ONCE, '只出现一次', 'hl hl--yellow hl--noted']]);
  const waiting = page.locator('.aside__waiting');
  await expect(waiting.getByRole('heading', { name: zh('reader.annotation.needs_action') })).toBeVisible();
  await expect(waiting.locator('.mini q')).toHaveText([REPEATED]);

  // Its own version, read only, the highlight there.
  await waiting.getByRole('button', { name: zh('reader.annotation.view_version') }).click();
  await expect(notice).toBeVisible();
  expect(await marks(page)).toEqual([[OPENING + REPEATED, REPEATED, 'hl hl--green']]);
  await notice.getByRole('button', { name: zh('reader.version.back') }).click();
  await expect(notice).toBeHidden();

  // Placed again on the second time the sentence is said.
  await waiting.getByRole('button', { name: zh('reader.annotation.place') }).click();
  await select(page, REPEATED, REPEATED, 1);
  await toolbar.getByRole('button', { name: zh('reader.annotation.place_here') }).click();
  await expect(waiting).toBeHidden();
  await page.reload();
  await expect(page.locator('.prose mark')).toHaveCount(2);
  expect(await marks(page)).toEqual([
    [REPEATED, REPEATED, 'hl hl--green'],
    [ONCE, '只出现一次', 'hl hl--yellow hl--noted'],
  ]);
  const second = await paragraph(page, REPEATED, 1).locator('mark').count();
  expect(second).toBe(1); // the second paragraph of the two, not the first
});
