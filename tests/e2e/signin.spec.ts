// T061: the sign-in page against the real API. Signing in goes to the home page; a failed sign-in says the same
// whether the account exists or not; too many failures are refused. Its look: signin.look.spec.ts.
import { expect, type Page, test } from '@playwright/test';
import { copy } from './copy.ts';
import { account } from './accounts.ts';

const zh = copy('zh-CN');
test.use({ locale: 'zh-CN' });

/** Signs in and waits for the API's answer, so what is checked next is about this attempt, not an earlier one. */
async function submit(page: Page, username: string, password: string) {
  await page.getByLabel(zh('auth.username')).fill(username);
  await page.getByLabel(zh('auth.password'), { exact: true }).fill(password);
  await Promise.all([
    page.waitForResponse((response) => response.url().endsWith('/api/v1/auth/login')),
    page.getByRole('button', { name: zh('auth.login') }).click(),
  ]);
}

test('signed out, any address shows the sign-in page at /login', async ({ page }) => {
  await page.goto('/settings');
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(zh('auth.login'));
});

test('a wrong password and an unknown account get the same answer, and nothing else is said', async ({ page }) => {
  const { username } = account('signin');
  const answers: string[] = [];
  for (const name of [username, `nobody-${Date.now()}`]) {
    await page.goto('/login'); // each from a page with nothing said yet
    await expect(page.getByRole('alert')).toHaveText('');
    await submit(page, name, 'not the password');
    await expect(page.getByRole('alert')).toHaveText(zh('auth.failed'));
    await expect(page).toHaveURL(/\/login$/);
    answers.push((await page.getByRole('alert').textContent()) ?? '');
  }
  expect(answers[0]).toBe(answers[1]);
});

test('empty fields are asked for before anything is sent', async ({ page }) => {
  let sent = 0;
  page.on('request', (request) => request.url().includes('/auth/login') && sent++);
  await page.goto('/login');
  await page.getByRole('button', { name: zh('auth.login') }).click();
  await expect(page.getByRole('alert')).toHaveText(zh('auth.fill'));
  expect(sent).toBe(0);
});

test('signing in goes to the home page, and the session lasts across a reload', async ({ page }) => {
  const { username, password } = account('signin');
  await page.goto('/login');
  await submit(page, username, password);
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(zh('app.full_name'));
  await page.reload();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(zh('app.full_name'));
});

test('too many failures for one account are refused, with the reason', async ({ page }) => {
  const { username } = account('throttled');
  await page.goto('/login');
  const alert = page.getByRole('alert');
  for (let attempt = 0; attempt < 5; attempt++) {
    await submit(page, username, `wrong ${attempt}`);
    await expect(alert).toHaveText(zh('auth.failed'));
  }
  await submit(page, username, 'wrong again');
  await expect(alert).toHaveText(zh('auth.too_many'));
});

test('a sign-in waits for a sign-out still on its way, so that answer cannot clear the new session', async ({
  page,
}) => {
  const { username, password } = account('signin');
  await page.goto('/login');
  await submit(page, username, password);
  await expect(page).toHaveURL(/\/$/);
  // The sign-out reaches the server, which ends the session; its answer (which clears the cookie) is held back.
  let release = () => {};
  const held = new Promise<void>((done) => (release = done));
  await page.route('**/api/v1/auth/logout', async (route) => {
    const response = await route.fetch();
    await held;
    await route.fulfill({ response });
  });
  await page.goto('/settings');
  await page.getByRole('button', { name: zh('settings.account.sign_out') }).click();
  // Another request finds the session gone: the sign-in page comes back, and the user signs in again.
  await page.locator('.language-switcher button[lang="en"]').click();
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel(zh('auth.username')).fill(username);
  await page.getByLabel(zh('auth.password'), { exact: true }).fill(password);
  const answered = page.waitForResponse('**/api/v1/auth/login', { timeout: 1500 }).then(
    () => true,
    () => false,
  );
  await page.getByRole('button', { name: zh('auth.login') }).click();
  expect(await answered, 'the sign-in waits for the sign-out').toBe(false);
  release();
  await expect(page).toHaveURL(/\/$/);
  // The new session's cookie was set after the old answer cleared the old one: it is still there after a reload.
  const me = page.waitForResponse('**/api/v1/auth/me');
  await page.reload();
  expect((await me).status()).toBe(200);
  await expect(page).toHaveURL(/\/$/);
});
