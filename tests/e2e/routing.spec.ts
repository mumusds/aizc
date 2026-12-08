// T053's "路由表在设置页可见" in a real browser against the real API: the model settings page shows the routing table,
// what content each generation slot is for and which model it names; a slot offers only the models that may take its
// content (a cloud model takes no private content, docs/12 section 4); a model chosen is saved by the server, said, and
// shown again once the page is read anew. tests/e2e/backend.py gives the account AI on, remote calls for public content
// and the remote fake entry (MODELED), with no slot set.
import { expect, type Page, test } from '@playwright/test';
import { account } from './accounts.ts';
import { copy } from './copy.ts';

const zh = copy('zh-CN');
test.use({ locale: 'zh-CN' });
const CLOUD = '替身云'; // the remote fake entry (tests/e2e/backend.py, FAKE_REMOTE)
const SETTINGS = '/api/v1/settings/ai';
const option = (where: string, name: string) =>
  zh('settings.models.option').replace('{where}', zh(where)).replace('{name}', name);
type Settings = { routing: Record<string, string | null>; providers: { id: string; name: string }[] };

/** The settings the page reads next (GET), as the server answered. */
const nextRead = (page: Page) =>
  page
    .waitForResponse((answer) => answer.request().method() === 'GET' && new URL(answer.url()).pathname === SETTINGS)
    .then(async (answer) => {
      expect(answer.status()).toBe(200);
      return (await answer.json()) as Settings;
    });

/** The slot (by its name's copy key) is shown with its name, offers `options`, in this order, and has `chosen` chosen. */
async function shows(page: Page, slot: string, options: string[], chosen: string) {
  const field = page.getByLabel(zh(slot), { exact: true });
  await expect(field).toBeVisible();
  const id = await field.getAttribute('id');
  expect(id).toBeTruthy();
  await expect(page.locator(`label[for="${id}"]`)).toBeVisible(); // its name is seen, not only there for getByLabel
  await expect(page.locator(`label[for="${id}"]`)).toHaveText(zh(slot));
  await expect(field.locator('option')).toHaveText(options);
  await expect(field.locator('option:checked')).toHaveText(chosen);
}

test('the routing table shows which model each kind of content goes to; a model chosen is saved and shown again', async ({
  page,
}) => {
  const { username, password } = account('routing');
  await page.goto('/login');
  await page.getByLabel(zh('auth.username')).fill(username);
  await page.getByLabel(zh('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: zh('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
  const first = nextRead(page);
  await page.goto('/settings/models');
  const read = await first;
  expect(read.routing).toMatchObject({ generation_public: null, generation_private: null });
  const cloud = read.providers.find((each) => each.name === CLOUD);
  expect(cloud).toBeDefined();

  await expect(page.getByRole('heading', { name: zh('settings.models.routing') })).toBeVisible();
  const none = zh('settings.models.none');
  const remote = option('settings.models.remote', CLOUD);
  await shows(page, 'settings.models.public', [none, remote], none);
  await shows(page, 'settings.models.private', [none], none); // a cloud model takes no private content

  const saved = page.waitForResponse(
    (answer) => answer.request().method() === 'PUT' && new URL(answer.url()).pathname === SETTINGS,
  );
  await page.getByLabel(zh('settings.models.public'), { exact: true }).selectOption({ label: remote });
  const answer = await saved;
  expect(answer.status()).toBe(200);
  expect(((await answer.json()) as Settings).routing.generation_public).toBe(cloud?.id);
  await expect(page.getByRole('status').getByText(zh('settings.models.routed'), { exact: true })).toBeVisible();

  const again = nextRead(page);
  await page.reload();
  expect((await again).routing).toMatchObject({ generation_public: cloud?.id, generation_private: null });
  await shows(page, 'settings.models.public', [none, remote], remote);
  await shows(page, 'settings.models.private', [none], none);
});
