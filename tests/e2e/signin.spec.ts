// T061: the sign-in page against the real API. Signing in goes to the home page; a failed sign-in says the same
// whether the account exists or not; too many failures are refused. Its look: signin.look.spec.ts.
import { type BrowserContext, expect, type Page, test } from '@playwright/test';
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

/**
 * Holds back the answers to sign-outs: the server has signed the session out (`revoked` settles then), the page has
 * not heard yet, until `release()`. What is sent and released is written into `order`, to check what came first.
 */
async function holdSignOuts(context: BrowserContext, order: string[]) {
  let release = () => {};
  const held = new Promise<void>((done) => (release = done));
  let revoked = () => {};
  const done = new Promise<void>((settle) => (revoked = settle));
  await context.route('**/api/v1/auth/logout', async (route) => {
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    revoked();
    await held;
    await route.fulfill({ response });
  });
  context.on('request', (request) => {
    if (request.url().endsWith('/api/v1/auth/login')) order.push('login sent');
  });
  return {
    revoked: done,
    release: () => {
      order.push('sign-out answered');
      release();
    },
  };
}

/** Signs in on a page that is at the sign-in page, without waiting for the answer. */
async function signInNoWait(page: Page, username: string, password: string) {
  await page.getByLabel(zh('auth.username')).fill(username);
  await page.getByLabel(zh('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: zh('auth.login') }).click();
}

// What a sign-in that did not wait would show within this time; a bounded wait, for a request that must not be sent.
const SETTLE_MS = 500;

test('a sign-in waits for a sign-out still on its way, so that answer cannot clear the new session', async ({
  page,
  context,
}) => {
  const { username, password } = account('signin');
  await page.goto('/login');
  await submit(page, username, password);
  await expect(page).toHaveURL(/\/$/);
  const order: string[] = [];
  const signOuts = await holdSignOuts(context, order);
  await page.goto('/settings');
  await page.getByRole('button', { name: zh('settings.account.sign_out') }).click();
  await signOuts.revoked; // the server has ended the session
  // Another request finds the session gone: the sign-in page comes back, and the user signs in again.
  await page.locator('.language-switcher button[lang="en"]').click();
  await expect(page).toHaveURL(/\/login$/);
  await signInNoWait(page, username, password);
  await page.waitForTimeout(SETTLE_MS);
  signOuts.release();
  await expect(page).toHaveURL(/\/$/);
  expect(order).toEqual(['sign-out answered', 'login sent']);
  // The new session's cookie was set after the old answer cleared the old one: it is still there after a reload.
  const me = page.waitForResponse('**/api/v1/auth/me');
  await page.reload();
  expect((await me).status()).toBe(200);
  await expect(page).toHaveURL(/\/$/);
});

test('a sign-in in another tab also waits for a sign-out still on its way', async ({ page, context }) => {
  const { username, password } = account('signin');
  await page.goto('/login');
  await submit(page, username, password);
  await expect(page).toHaveURL(/\/$/);
  // A second tab of the same browser, open on Settings before the sign-out starts.
  const other = await context.newPage();
  await other.goto('/settings');
  await expect(other.getByRole('heading', { level: 1 })).toHaveText(zh('nav.settings'));
  const order: string[] = [];
  const signOuts = await holdSignOuts(context, order);
  await page.goto('/settings');
  await page.getByRole('button', { name: zh('settings.account.sign_out') }).click();
  await signOuts.revoked;
  // In the second tab a request finds the session gone; the user signs in again there.
  await other.locator('.language-switcher button[lang="en"]').click();
  await expect(other).toHaveURL(/\/login$/);
  await signInNoWait(other, username, password);
  await other.waitForTimeout(SETTLE_MS);
  signOuts.release();
  await expect(other).toHaveURL(/\/$/);
  expect(order).toEqual(['sign-out answered', 'login sent']);
  const me = other.waitForResponse('**/api/v1/auth/me');
  await other.reload();
  expect((await me).status()).toBe(200);
  await expect(other).toHaveURL(/\/$/);
});
