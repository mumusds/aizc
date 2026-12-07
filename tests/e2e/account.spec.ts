// T061: Settings > Preferences > Account against the real API. The sign-in password changes (wrong current password,
// a short or mistyped new one are each refused with the reason), the old password then fails and the new one works;
// the device signs out; the interface language is the user's preference and is kept.
import { expect, type Page, test } from '@playwright/test';
import { copy } from './copy.ts';
import { account } from './accounts.ts';

const zh = copy('zh-CN');
const en = copy('en');
test.use({ locale: 'zh-CN' });
// Each case has its own account (tests/e2e/backend.py): one changes its password, the other its language.

async function signIn(page: Page, password: string, name: 'account' | 'language' = 'account') {
  await page.goto('/login');
  await page.locator('input[name="username"]').fill(account(name).username);
  await page.locator('input[name="password"]').fill(password);
  await page.locator('button[type="submit"]').click();
}

async function openAccount(page: Page) {
  await page.getByRole('link', { name: zh('nav.settings') }).click();
  await expect(page).toHaveURL(/\/settings$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(zh('nav.settings'));
}

const NEW_PASSWORD = 'a new password, long enough';

test('the password changes after each mistake is named, and only the new one signs in', async ({ page }) => {
  const { password } = account('account');
  await signIn(page, password);
  await openAccount(page);
  await page.getByRole('button', { name: zh('settings.account.change_password') }).click();
  const dialog = page.getByRole('dialog', { name: zh('settings.password.title') });
  const [current, fresh, again] = [
    dialog.getByLabel(zh('settings.password.current')),
    dialog.getByLabel(zh('settings.password.new')),
    dialog.getByLabel(zh('settings.password.again')),
  ];
  const change = dialog.getByRole('button', { name: zh('settings.password.submit') });

  await change.click();
  await expect(current).toHaveAccessibleDescription(zh('settings.password.fill_current'));
  await current.fill('not the password');
  await fresh.fill('too short');
  await change.click();
  await expect(fresh).toHaveAccessibleDescription(zh('settings.password.too_short'));
  await fresh.fill(NEW_PASSWORD);
  await again.fill(`${NEW_PASSWORD}!`);
  await change.click();
  await expect(again).toHaveAccessibleDescription(zh('settings.password.mismatch'));
  await again.fill(NEW_PASSWORD);
  await change.click();
  await expect(current).toHaveAccessibleDescription(zh('settings.password.wrong_current'));
  await current.fill(password);
  await change.click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole('status')).toContainText(zh('settings.password.changed'));

  // This device stays signed in: the server still knows it after a reload (currentUser answers for this account).
  const me = page.waitForResponse((response) => response.url().endsWith('/api/v1/auth/me'));
  await page.reload();
  expect((await me).status()).toBe(200);
  await expect(page).toHaveURL(/\/settings$/);
  await expect(page.getByText(account('account').username)).toBeVisible();
  // Signing out ends it, and from then on only the new password works.
  await page.getByRole('button', { name: zh('settings.account.sign_out') }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto('/settings');
  await expect(page).toHaveURL(/\/login$/);
  await signIn(page, password);
  await expect(page.getByRole('alert')).toHaveText(zh('auth.failed'));
  await signIn(page, NEW_PASSWORD);
  await expect(page).toHaveURL(/\/$/);
});

test('the interface language is the user’s, kept by the server, and Escape leaves the dialog unchanged', async ({
  page,
}) => {
  await signIn(page, account('language').password, 'language');
  await openAccount(page);
  // The switch shows the language at once and saves it in the background (setPreferences): reload only once the
  // server has answered the save, or the reload cancels it and the server still has the old language.
  const saved = page.waitForResponse(
    (response) => response.url().endsWith('/api/v1/settings/preferences') && response.request().method() === 'PUT',
  );
  await page.locator('.language-switcher button[lang="en"]').click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(en('nav.settings'));
  expect((await saved).status()).toBe(200);
  await page.reload();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(en('nav.settings'));
  await page.getByRole('button', { name: en('settings.account.change_password') }).click();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('button', { name: en('settings.account.change_password') })).toBeFocused();
});
