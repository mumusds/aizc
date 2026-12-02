// The screenshot comparison itself (T061, docs/39 §9): each page compared with its baseline in design/screenshots, at
// the viewport design/pages.json gives it, in both themes. The pages' own comparisons come with the tasks that build
// them; this one renders the prototype's sign-in page, which changes with nothing, so a failure here is the setup's
// (fonts, viewport, threshold, paths), not a page's.
import { expect, type FullConfig, test } from '@playwright/test';
import noBaselineWrites, { DESIGN_DIR, outputInDesign } from './no-baseline-writes.ts';
import { existsSync, readFileSync, rmSync, symlinkSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import path from 'node:path';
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

// The threshold, exactly: the light baseline itself shown at 1:1, with pixels painted over it on the brand panel,
// where every painted pixel differs. 2% of 1440×900 is 25,920 pixels: that many pass, one more fails.
for (const [painted, passes] of [
  [0, true],
  [25_920, true],
  [25_921, false],
] as const) {
  test(`the baseline with ${painted} pixels painted over ${passes ? 'passes' : 'fails'}`, async ({ page }) => {
    const [width, height] = auth?.viewport ?? [0, 0];
    await page.setViewportSize({ width, height });
    await page.goto(`${DESIGN}/index.html`);
    await page.evaluate(
      async ({ src, painted }) => {
        document.documentElement.innerHTML = '<body style="margin:0;overflow:hidden"></body>';
        const image = document.body.appendChild(document.createElement('img'));
        image.style.display = 'block';
        image.src = src;
        await image.decode();
        const paint = (left: number, top: number, w: number, h: number) => {
          const block = document.body.appendChild(document.createElement('div'));
          Object.assign(block.style, {
            position: 'fixed',
            left: `${left}px`,
            top: `${top}px`,
            width: `${w}px`,
            height: `${h}px`,
            background: 'rgb(255 0 0)',
          });
        };
        if (painted >= 25_920) paint(40, 120, 160, 162); // 25,920 pixels
        if (painted > 25_920) paint(40, 300, 1, 1);
      },
      { src: `${DESIGN}/screenshots/light/${auth?.id}.png`, painted },
    );
    const comparison = expect(page).toHaveScreenshot(['light', `${auth?.id}.png`], { timeout: 2_000 });
    if (passes) await comparison;
    else await expect(comparison).rejects.toThrow(/25921 pixels \(ratio [\d.]+ of all image pixels\) are different/);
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

test('a run that may write baselines is refused before any test', () => {
  for (const mode of ['all', 'changed', 'missing'] as const) {
    expect(() => noBaselineWrites({ updateSnapshots: mode } as FullConfig)).toThrow(/design\/screenshots/);
  }
  expect(() => noBaselineWrites({ updateSnapshots: 'none' } as FullConfig)).not.toThrow();
});

test('the run refuses baseline writes, runs in the three engines, and keeps a trace and a screenshot of every case', () => {
  const { config, project } = test.info();
  // docs/40 §1: Chromium, Firefox and WebKit; the screenshot comparisons only in Chromium.
  expect(config.projects.map((p) => [p.name, p.use.defaultBrowserType])).toEqual([
    ['chromium', 'chromium'],
    ['firefox', 'firefox'],
    ['webkit', 'webkit'],
  ]);
  for (const other of config.projects.slice(1)) expect(String(other.testIgnore)).toMatch(/screenshots/);
  const setup = [config.globalSetup ?? []].flat();
  expect(setup.some((file) => file.endsWith('no-baseline-writes.ts'))).toBe(true);
  expect(project.use.trace).toBe('on');
  expect(project.use.screenshot).toBe('on');
});

test('an output directory that is design/, inside it or holds it is refused as the config loads', () => {
  const root = path.dirname(DESIGN_DIR);
  for (const argv of [
    ['--output=' + path.join(DESIGN_DIR, 'screenshots')],
    ['--output', DESIGN_DIR],
    ['--output', root],
    ['--output=' + path.join(DESIGN_DIR, 'screenshots', 'light')],
  ]) {
    expect(outputInDesign(['node', 'playwright', 'test', ...argv]), argv.join(' ')).toMatch(/overlaps/);
  }
  expect(outputInDesign(['node', 'playwright', 'test', '--output', path.join(root, 'reports/runtime/x')])).toBeNull();
  expect(outputInDesign(['node', 'playwright', 'test'])).toBeNull();
});

test('the prototypes are served from design/ only: a link inside it that leads out is refused', async ({ request }) => {
  expect((await request.get(`${DESIGN}/index.html`)).status()).toBe(200);
  expect((await request.get(`${DESIGN}/..%2F..%2Fpackage.json`)).status()).not.toBe(200);
  const link = path.join(DESIGN_DIR, 'e2e-link-out.json');
  symlinkSync(path.join(path.dirname(DESIGN_DIR), 'package.json'), link);
  try {
    expect((await request.get(`${DESIGN}/e2e-link-out.json`)).status()).toBe(403);
  } finally {
    rmSync(link);
  }
});

test('a run given an output directory inside design/ stops as the config loads, and design/ stays as it was', () => {
  const before = readFileSync(path.join(DESIGN_DIR, 'screenshots/light/w19-auth.png'));
  const run = spawnSync(
    process.execPath,
    [
      path.resolve('node_modules/.bin/playwright'),
      'test',
      '--list',
      '-c',
      'tests/e2e/playwright.config.ts',
      '--output',
      path.join(DESIGN_DIR, 'screenshots'),
    ],
    { encoding: 'utf8', cwd: path.dirname(DESIGN_DIR), env: { ...process.env, TV_E2E_RUN: '' } },
  );
  expect(run.status).not.toBe(0);
  expect(run.stdout + run.stderr).toMatch(/overlaps/);
  expect(readFileSync(path.join(DESIGN_DIR, 'screenshots/light/w19-auth.png')).equals(before)).toBe(true);
});
