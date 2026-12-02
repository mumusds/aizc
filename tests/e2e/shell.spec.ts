// T061, moved from T054 (docs/37 §1): the app shell in Chinese and in English, in a real browser; switching the
// language re-renders the page in place, without a reload.
import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';

const catalog = (name: string) =>
  JSON.parse(readFileSync(new URL(`../../contracts/i18n/${name}.json`, import.meta.url), 'utf8')) as Record<
    string,
    string
  >;
const zh = catalog('zh-CN');
const en = catalog('en');

for (const [browser, first, second, firstLocale, secondLocale] of [
  ['zh-CN', zh, en, 'zh-CN', 'en'],
  ['en-US', en, zh, 'en', 'zh-CN'],
] as const) {
  test.describe(`a browser in ${browser}`, () => {
    test.use({ locale: browser });

    test('opens in its language and switches both ways in place', async ({ page }) => {
      await page.goto('/');
      const heading = page.getByRole('heading', { level: 1 });
      await expect(heading).toHaveText(first['app.full_name'] ?? '');
      await expect(page.locator('html')).toHaveAttribute('lang', firstLocale);
      await expect(page).toHaveTitle(first['app.full_name'] ?? '');
      // Anything a reload would lose: a mark on the window, and the one navigation so far.
      await page.evaluate(() => Object.assign(window, { stayed: true }));
      for (const [catalog, locale] of [
        [second, secondLocale],
        [first, firstLocale],
      ] as const) {
        await page.locator(`button[lang="${locale}"]`).click();
        await expect(heading).toHaveText(catalog['app.full_name'] ?? '');
        await expect(page.getByText(catalog['app.tagline'] ?? '')).toBeVisible();
        await expect(page.locator('html')).toHaveAttribute('lang', locale);
        await expect(page).toHaveTitle(catalog['app.full_name'] ?? '');
        await expect(page.locator(`button[lang="${locale}"]`)).toHaveAttribute('aria-pressed', 'true');
      }
      expect(await page.evaluate(() => (window as { stayed?: boolean }).stayed)).toBe(true);
      expect(await page.evaluate(() => performance.getEntriesByType('navigation').length)).toBe(1);
    });
  });
}
