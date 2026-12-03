// T037 in a real browser against the real API: search as you type sends one keyword request with the final text once
// the text rests, and shows what was saved (by its title alone, or by the raw input it was saved from alone); what
// live search may not send is never sent; Enter does what the mode label said, by the account's preferences
// (tests/e2e/backend.py seeds each search account's resources and preferences); the text survives a language switch.
import { expect, type Page, test } from '@playwright/test';
import { account, type Name } from './accounts.ts';
import { copy } from './copy.ts';

const zh = copy('zh-CN');
const en = copy('en');
test.use({ locale: 'zh-CN' });
const DEBOUNCE_MS = 250;
const QUIET_MS = 1_000; // well past the debounce: a request that was going to be sent has been by then

/**
 * Signs the account in on the home page and waits for its preferences. From then on `sent` lists every request the
 * page makes, to any address (method and URL), and `searches` the search requests' bodies, in order.
 */
async function home(page: Page, name: Name) {
  const searches: unknown[] = [];
  const sent: string[] = [];
  const { username, password } = account(name);
  await page.goto('/login');
  await page.getByLabel(zh('auth.username')).fill(username);
  await page.getByLabel(zh('auth.password'), { exact: true }).fill(password);
  const preferences = page.waitForResponse(
    (response) => response.url().endsWith('/api/v1/settings/preferences') && response.request().method() === 'GET',
  );
  await page.getByRole('button', { name: zh('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
  expect((await preferences).status()).toBe(200);
  page.on('request', (request) => {
    sent.push(`${request.method()} ${request.url()}`);
    if (new URL(request.url()).pathname === '/api/v1/search') searches.push(request.postDataJSON());
  });
  const field = page.getByRole('textbox', { name: zh('command.label') });
  await expect(field).toBeVisible();
  return { field, searches, sent, label: page.locator('.mode-label'), titles: page.locator('.row__title') };
}

test('search as you type asks once with the final text and finds by title alone or by raw input alone', async ({
  page,
}) => {
  const { field, searches, titles } = await home(page, 'search');
  await expect(page.getByRole('textbox')).toHaveCount(1); // the home page has one main input: the command bar
  const answered = page.waitForResponse((response) => response.url().endsWith('/api/v1/search'));
  await field.pressSequentially('向量数据库', { delay: DEBOUNCE_MS / 5 }); // each key well inside the debounce
  expect((await answered).status()).toBe(200);
  await expect(titles).toHaveText(['向量数据库入门']); // by its title alone
  await page.waitForTimeout(QUIET_MS);
  expect(searches).toEqual([{ query: '向量数据库', mode: 'keyword', scope: 'all' }]);

  const live = page.waitForResponse((response) => response.url().endsWith('/api/v1/search'));
  await field.fill('HNSW');
  await live;
  await expect(titles).toHaveCount(2); // by the raw input alone, in either language
  expect((await titles.allTextContents()).sort()).toEqual(['Weekly notes', '周会备忘'].sort());
  const entered = page.waitForResponse((response) => response.url().endsWith('/api/v1/search'));
  await field.press('Enter');
  expect((await entered).status()).toBe(200);
  await expect(titles).toHaveCount(2);
  await page.waitForTimeout(QUIET_MS);
  const hnsw = { query: 'HNSW', mode: 'keyword', scope: 'all' };
  expect(searches.slice(1)).toEqual([hnsw, hnsw]); // as typed, then once for Enter
});

test('what live search may not send is never sent, and Enter in secret mode sends nothing and keeps the text', async ({
  page,
}) => {
  const { field, sent, label } = await home(page, 'search');
  for (const text of ['root Abc@123', 'name@example.com', 'password: x', '/加密 公司 VPN']) {
    await field.fill(text);
    await expect(label).toHaveText(zh(text.startsWith('password') ? 'command.mode.search' : 'command.mode.secret'));
    await page.waitForTimeout(QUIET_MS);
    if (!text.startsWith('password')) {
      await field.press('Enter');
      await page.waitForTimeout(QUIET_MS);
      await expect(field).toHaveValue(text);
    }
  }
  expect(sent).toEqual([]); // no request of any kind, not only no search
});

test('weak signals only prompted, short text searched: an email is searched once on Enter, never as it is typed', async ({
  page,
}) => {
  const { field, searches, label, titles } = await home(page, 'search_prompt');
  await field.pressSequentially('name@example.com', { delay: 20 });
  await expect(label).toHaveText(zh('command.mode.search'));
  await expect(page.locator('.cmd__hint')).toHaveText(zh('command.hint.weak'));
  await page.waitForTimeout(QUIET_MS);
  expect(searches).toEqual([]);
  await field.press('Enter');
  await expect(page.getByText(zh('search.empty'))).toBeVisible();
  await page.waitForTimeout(QUIET_MS);
  expect(searches).toEqual([{ query: 'name@example.com', mode: 'keyword', scope: 'all' }]);
  await expect(titles).toHaveCount(0);
});

test('weak signals only prompted, short text kept as memos: the label says memo before Enter, and nothing is searched', async ({
  page,
}) => {
  const { field, searches, label } = await home(page, 'search_memo');
  await field.fill('name@example.com');
  await expect(label).toHaveText(zh('command.mode.memo'));
  await field.press('Enter');
  await page.waitForTimeout(QUIET_MS);
  expect(searches).toEqual([]);
  await field.fill('周三前过一遍文案');
  await expect(label).toHaveText(zh('command.mode.memo'));
  await field.press('Tab'); // memo and search take turns
  await expect(label).toHaveText(zh('command.mode.search'));
  await field.press('Tab');
  await expect(label).toHaveText(zh('command.mode.memo'));
});

test('/ and Ctrl+K reach the bar; text not yet submitted stays through a language switch, and English is searched', async ({
  page,
}) => {
  const { field, searches, label, titles } = await home(page, 'search');
  await page.locator('h1').click(); // away from the field
  await page.keyboard.press('/');
  await expect(field).toBeFocused();
  await expect(field).toHaveValue('/');
  await expect(page.getByRole('option')).toHaveCount(15);
  await page.waitForTimeout(QUIET_MS); // reading the menu: / alone is no search
  await expect(page.getByRole('option')).toHaveCount(15);
  expect(searches).toEqual([]);
  await page.locator('h1').click();
  await page.keyboard.press('Control+k');
  await expect(field).toBeFocused();

  await field.fill('vector database');
  await page.getByRole('button', { name: 'English' }).click();
  await expect(label).toHaveText(en('command.mode.search'));
  await expect(page.getByRole('textbox', { name: en('command.label') })).toHaveValue('vector database');
  await expect(titles).toHaveText(['Vector database primer']);
  expect(searches).toEqual([{ query: 'vector database', mode: 'keyword', scope: 'all' }]);
  await page.getByRole('button', { name: '中文' }).click(); // the account's language back as it was
  await expect(label).toHaveText(zh('command.mode.search'));
});

test.describe('on a touch screen', () => {
  test.use({ hasTouch: true });

  test('each dropped file has a remove button a finger can hit, and it removes that file', async ({ page }) => {
    const { label } = await home(page, 'search');
    const dropped = await page.evaluateHandle(() => {
      const data = new DataTransfer();
      for (const name of ['a.txt', 'b.txt']) data.items.add(new File(['x'], name, { type: 'text/plain' }));
      return data;
    });
    await page.locator('.cmd').dispatchEvent('drop', { dataTransfer: dropped });
    await expect(label).toHaveText(zh('command.mode.save'));
    const remove = page.getByRole('button', { name: zh('command.attachment.remove') });
    await expect(remove).toHaveCount(2);
    const boxes = await Promise.all([0, 1].map(async (i) => remove.nth(i).boundingBox()));
    for (const box of boxes) {
      // --s-7, docs/14 §6; rounded, as an engine lays out in fractions of a pixel (Firefox: 47.99998)
      expect(Math.round(box?.width ?? 0)).toBeGreaterThanOrEqual(48);
      expect(Math.round(box?.height ?? 0)).toBeGreaterThanOrEqual(48);
    }
    const [first, second] = boxes;
    expect(first && second && (first.x + first.width <= second.x || first.y + first.height <= second.y)).toBe(true);
    await remove.nth(1).tap();
    await expect(page.locator('.cmd__files .tag')).toHaveText(['a.txt']);
    await remove.nth(0).tap();
    await expect(page.locator('.cmd__files .tag')).toHaveCount(0);
    await expect(label).toHaveText(zh('command.mode.search'));
  });
});
