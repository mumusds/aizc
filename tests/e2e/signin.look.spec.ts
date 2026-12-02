// T061: the sign-in page matches the w19-auth baselines (docs/39 §9: at most 2% of the pixels differ). Screenshot
// comparisons run in Chromium only: the baselines are headless Chrome's (tests/e2e/playwright.config.ts).
import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';

const zh = JSON.parse(readFileSync(new URL('../../contracts/i18n/zh-CN.json', import.meta.url), 'utf8')) as Record<
  string,
  string
>;
test.use({ locale: 'zh-CN' });

for (const theme of ['light', 'dark'] as const) {
  test(`the sign-in page matches the ${theme} baseline (w19-auth)`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ colorScheme: theme });
    await page.goto('/login');
    await page.getByLabel(zh['auth.username'] ?? '').fill('lin'); // as the prototype's page shows it
    await page.getByLabel(zh['auth.username'] ?? '').blur();
    await expect(page).toHaveScreenshot([theme, 'w19-auth.png']);
  });
}
