// The screenshot comparison itself (T061, docs/39 §9): each page compared with its baseline in design/screenshots, at
// the viewport design/pages.json gives it, in both themes. The pages' own comparisons come with the tasks that build
// them; this one renders the prototype's sign-in page, which changes with nothing, so a failure here is the setup's
// (fonts, viewport, threshold, paths), not a page's.
import { expect, test } from '@playwright/test';
import { existsSync, readFileSync } from 'node:fs';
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

// The threshold is 2% of the pixels: a block over 1% of the page still passes, one over 3% fails, and on the
// pixels, not on a missing baseline. (The prototype itself differs from its baseline by about 0.2% here.)
for (const [share, passes] of [
  [0.01, true],
  [0.03, false],
] as const) {
  test(`a page with ${share * 100}% of its pixels changed ${passes ? 'passes' : 'fails'}`, async ({ page }) => {
    const [width, height] = auth?.viewport ?? [0, 0];
    await page.setViewportSize({ width, height });
    await page.goto(`${DESIGN}/${auth?.file}?theme=light&lang=zh&fresh=1#${auth?.route}`);
    await expect(page.locator('form')).toBeVisible();
    const side = Math.sqrt(width * height * share);
    await page.evaluate((size) => {
      const block = document.body.appendChild(document.createElement('div'));
      Object.assign(block.style, {
        position: 'fixed',
        top: '0',
        right: '0',
        width: `${size * 1.6}px`,
        height: `${size / 1.6}px`,
        background: 'rgb(255 0 0)',
      });
    }, side);
    const comparison = expect(page).toHaveScreenshot(['light', `${auth?.id}.png`], { timeout: 2_000 });
    if (passes) await comparison;
    else await expect(comparison).rejects.toThrow(/pixels \(ratio [\d.]+ of all image pixels\) are different/);
  });
}

test('a page with no baseline fails, and no baseline is written for it', async ({ page }) => {
  const [width, height] = auth?.viewport ?? [0, 0];
  await page.setViewportSize({ width, height });
  await page.goto(`${DESIGN}/${auth?.file}?theme=light&lang=zh&fresh=1#${auth?.route}`);
  await expect(page.locator('form')).toBeVisible();
  const missing = new URL('../../design/screenshots/light/no-such-page.png', import.meta.url);
  await expect(expect(page).toHaveScreenshot(['light', 'no-such-page.png'], { timeout: 2_000 })).rejects.toThrow(
    /snapshot doesn't exist/,
  );
  expect(existsSync(missing)).toBe(false);
});
