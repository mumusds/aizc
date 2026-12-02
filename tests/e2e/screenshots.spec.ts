// The screenshot comparison itself (T061, docs/39 §9): each page compared with its baseline in design/screenshots, at
// the viewport design/pages.json gives it, in both themes. The pages' own comparisons come with the tasks that build
// them; this one renders the prototype's sign-in page, which changes with nothing, so a failure here is the setup's
// (fonts, viewport, threshold, paths), not a page's.
import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { DESIGN } from './playwright.config.ts';

interface Page {
  id: string;
  file: string;
  route: string;
  viewport: [number, number];
}
const pages = (
  JSON.parse(readFileSync(new URL('../../design/pages.json', import.meta.url), 'utf8')) as { pages: Page[] }
).pages;
const auth = pages.find((page) => page.id === 'w19-auth');

for (const theme of ['light', 'dark'] as const) {
  test(`the prototype's sign-in page matches its ${theme} baseline`, async ({ page }) => {
    expect(auth).toBeDefined();
    const [width, height] = auth?.viewport ?? [0, 0];
    await page.setViewportSize({ width, height });
    await page.goto(`${DESIGN}/${auth?.file}?theme=${theme}&lang=zh&fresh=1#${auth?.route}`);
    await expect(page.locator('form')).toBeVisible();
    await expect(page).toHaveScreenshot([theme, `${auth?.id}.png`]);
  });
}

test('a page that differs from its baseline fails the comparison', async ({ page }) => {
  const [width, height] = auth?.viewport ?? [0, 0];
  await page.setViewportSize({ width, height });
  await page.goto(`${DESIGN}/${auth?.file}?theme=dark&lang=zh&fresh=1#${auth?.route}`);
  await expect(page.locator('form')).toBeVisible();
  // The dark page against the light baseline: far more than 2% of the pixels differ, and the comparison says so (not
  // a missing baseline, which also fails).
  await expect(expect(page).toHaveScreenshot(['light', `${auth?.id}.png`], { timeout: 2_000 })).rejects.toThrow(
    /pixels \(ratio [\d.]+ of all image pixels\) are different/,
  );
});
