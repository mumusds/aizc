// T039's journey J18 in a real browser against the real API and worker (ADR-081): a tool site's link saved with a #tag
// is a bookmark whose title and description the metadata job reads from its page (tests/e2e/backend.py TOOL_SITES);
// /网址 with Enter opens the links page, the saved links grouped by site; /网址 and a word with Enter finds the site
// there by its title; a site's chip shows its links alone.
import { expect, type Page, test } from '@playwright/test';
import { account } from './accounts.ts';
import { copy } from './copy.ts';

const zh = copy('zh-CN');
test.use({ locale: 'zh-CN' });
const WORKER_MS = 20_000; // the worker takes a job within a cycle; generous for three engines on one machine
// The tool sites (tests/e2e/backend.py TOOL_SITES): their links as saved, their sites, and their pages' titles and
// descriptions.
const REGEX = {
  link: 'https://regex-tester.example.org/',
  site: 'regex-tester.example.org',
  title: '正则表达式在线测试',
  description: '在线编写、测试与调试正则表达式，匹配结果实时高亮。',
};
const JSON_VIEWER = {
  link: 'https://www.json-viewer.example.net/',
  site: 'json-viewer.example.net', // without its www.
  title: 'JSON 查看器',
  description: '格式化、折叠与校验 JSON。',
};

/** Signs the links account in on the home page; the command bar. */
async function home(page: Page) {
  const { username, password } = account('links');
  await page.goto('/login');
  await page.getByLabel(zh('auth.username')).fill(username);
  await page.getByLabel(zh('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: zh('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
  const field = page.getByRole('textbox', { name: zh('command.label') });
  await expect(field).toBeVisible();
  return field;
}

test('J18: a tool site saved with a #tag gets its page’s title and description; /网址 and a word find it, and so does its site’s chip', async ({
  page,
}) => {
  let field = await home(page);
  for (const input of [`#正则 ${REGEX.link}`, JSON_VIEWER.link]) {
    await field.fill(input);
    await field.press('Enter');
    await expect(field).toHaveValue('');
  }
  await expect(page.locator('section.receipts .row .pill')).toHaveText([zh('receipt.done'), zh('receipt.done')], {
    timeout: WORKER_MS,
  });

  // /网址 alone and Enter: the links page, the websites listed by site. The metadata job runs after the save is done:
  // the page is read again until the titles are the pages' own.
  await field.fill('/网址');
  await field.press('Enter');
  await expect(page).toHaveURL(/\/links$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(zh('links.title'));
  const site = (name: string) => page.getByRole('region', { name, exact: true });
  await expect(async () => {
    await page.reload();
    await expect(site(REGEX.site).locator('.row__title')).toHaveText(REGEX.title, { timeout: 1_000 });
    await expect(site(JSON_VIEWER.site).locator('.row__title')).toHaveText(JSON_VIEWER.title, { timeout: 1_000 });
  }).toPass({ timeout: WORKER_MS });
  const groups = page.locator('section.links__site');
  await expect(groups).toHaveCount(2);
  await expect(groups.locator('h2 .mono')).toHaveText([JSON_VIEWER.site, REGEX.site]); // as many each: by name
  const regex = site(REGEX.site).locator('li.row');
  await expect(regex.locator('.row__sub')).toHaveText(REGEX.description);
  await expect(regex.locator('.row__foot .tag')).toHaveText([`正则${zh('tag.by_user')}`]);
  await expect(regex.locator('.row__foot .src')).toHaveText(REGEX.site);
  await expect(regex.locator('.row__meta')).toHaveText(zh('type.website.bookmark'));
  await expect(site(JSON_VIEWER.site).locator('.row__sub')).toHaveText(JSON_VIEWER.description);
  const chips = page.locator('.filters button.chip');
  await expect(chips).toHaveText([`${zh('links.all_domains')} 2`, `${JSON_VIEWER.site} 1`, `${REGEX.site} 1`]);

  // A site's chip: its links alone, in the address too.
  await chips.filter({ hasText: REGEX.site }).click();
  await expect(page).toHaveURL(new RegExp(`/links\\?domain=${REGEX.site.replaceAll('.', '\\.')}$`));
  await expect(groups).toHaveCount(1);
  await expect(site(REGEX.site).locator('.row__title')).toHaveText(REGEX.title);
  await expect(chips.filter({ hasText: REGEX.site })).toHaveAttribute('aria-pressed', 'true');

  // /网址 and a word with Enter: the links page looks for it among the saved links, and finds the site by its title.
  await page.goto('/');
  field = page.getByRole('textbox', { name: zh('command.label') });
  await field.fill('/网址 正则');
  const searched = page.waitForRequest((request) => new URL(request.url()).pathname === '/api/v1/search');
  await field.press('Enter');
  expect((await searched).postDataJSON()).toEqual({ query: '正则', mode: 'keyword', scope: 'urls', limit: 100 });
  await expect(page).toHaveURL(new RegExp(`/links\\?q=${encodeURIComponent('正则')}$`));
  await expect(page.locator('.page__desc')).toHaveText(
    zh('links.found').replace('{query}', '正则').replace('{count}', '1'),
  );
  await expect(groups).toHaveCount(1);
  await expect(site(REGEX.site).locator('.row__title')).toHaveText(REGEX.title);
  await chips.filter({ hasText: REGEX.site }).click(); // and its chip, the word kept
  await expect(page).toHaveURL(new RegExp(`/links\\?q=.+&domain=${REGEX.site.replaceAll('.', '\\.')}$`));
  await expect(site(REGEX.site).locator('.row__title')).toHaveText(REGEX.title);

  // A row opens its reader.
  await site(REGEX.site).locator('a.row__link').click();
  await expect(page).toHaveURL(/\/item\/[0-9a-f-]{36}$/);
});
