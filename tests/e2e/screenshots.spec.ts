// The screenshot comparison itself (T061, docs/39 §9): each page compared with its baseline in design/screenshots, at
// the viewport design/pages.json gives it, in both themes. The pages' own comparisons come with the tasks that build
// them; this one renders the prototype's sign-in page, which changes with nothing, so a failure here is the setup's
// (fonts, viewport, threshold, paths), not a page's.
import { expect, type FullConfig, test } from '@playwright/test';
import noBaselineWrites, { DESIGN_DIR, outputInDesign, writesInDesign } from './no-baseline-writes.ts';
import {
  existsSync,
  lstatSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { spawn, spawnSync } from 'node:child_process';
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

test('the prototype server serves its root only: a link inside it that leads out is refused', async ({ request }) => {
  expect((await request.get(`${DESIGN}/index.html`)).status()).toBe(200);
  expect((await request.get(`${DESIGN}/..%2F..%2Fpackage.json`)).status()).not.toBe(200);
  // The same server over a throwaway root of its own: a file in it, and links out to a file and to a directory.
  const work = mkdtempSync(path.join(tmpdir(), 'serve-design-'));
  const [root, outside] = [path.join(work, 'root'), path.join(work, 'outside')];
  mkdirSync(root);
  mkdirSync(outside);
  writeFileSync(path.join(root, 'in.html'), 'in');
  writeFileSync(path.join(outside, 'secret.txt'), 'out');
  symlinkSync(path.join(outside, 'secret.txt'), path.join(root, 'file-link.txt'));
  symlinkSync(outside, path.join(root, 'dir-link'));
  // A free port of its own, read from what it prints once listening: never a server left over from another run.
  const server = spawn(process.execPath, ['tests/e2e/serve-design.mjs', '0', root], {
    stdio: ['ignore', 'pipe', 'inherit'],
  });
  try {
    const port = await new Promise<string>((resolve, reject) => {
      server.stdout.on('data', (chunk: Buffer) => {
        const found = /listening on (\d+)/.exec(String(chunk));
        if (found?.[1]) resolve(found[1]);
      });
      server.on('exit', (code) => reject(new Error(`the server stopped (${code}) before listening`)));
    });
    const at = `http://127.0.0.1:${port}`;
    expect((await request.get(`${at}/in.html`)).status()).toBe(200);
    expect((await request.get(`${at}/file-link.txt`)).status()).toBe(403);
    expect((await request.get(`${at}/dir-link/secret.txt`)).status()).toBe(403);
  } finally {
    server.kill();
    rmSync(work, { recursive: true, force: true });
  }
});

test('a junit file or results directory in design/ is refused, links followed', () => {
  const work = mkdtempSync(path.join(tmpdir(), 'design-guard-'));
  try {
    const design = path.join(work, 'design');
    mkdirSync(path.join(design, 'screenshots', 'light'), { recursive: true });
    writeFileSync(path.join(design, 'screenshots', 'light', 'page.png'), 'baseline');
    symlinkSync(design, path.join(work, 'looks-elsewhere'));
    expect(writesInDesign([path.join(design, 'screenshots', 'light', 'page.png')], design)).toMatch(/overlaps/);
    expect(writesInDesign([path.join(work, 'looks-elsewhere', 'screenshots')], design)).toMatch(/overlaps/);
    expect(writesInDesign([path.join(work, 'looks-elsewhere', 'new', 'junit.xml')], design)).toMatch(/overlaps/);
    expect(outputInDesign(['--output', path.join(work, 'looks-elsewhere', 'screenshots')], design)).toMatch(/overlaps/);
    // A link whose target is not there yet: writing through it would create the target inside design/.
    mkdirSync(path.join(work, 'reports'));
    symlinkSync(path.join(design, 'screenshots', 'light', 'not-yet.xml'), path.join(work, 'reports', 'dangling.xml'));
    expect(writesInDesign([path.join(work, 'reports', 'dangling.xml')], design)).toMatch(/overlaps/);
    expect(outputInDesign(['--output', '/'], design)).toMatch(/overlaps/); // the root holds design/ too
    // A name that starts with two dots is a name, not the way up: inside design/ it is inside.
    expect(writesInDesign([path.join(design, '..junit.xml')], design)).toMatch(/overlaps/);
    const holder = path.join(work, 'holder');
    mkdirSync(path.join(holder, '..work', 'design'), { recursive: true });
    expect(outputInDesign(['--output', holder], path.join(holder, '..work', 'design'))).toMatch(/overlaps/);
    // A dangling link with a relative target, reached through a directory that is itself a link: the target is read
    // from where the link really is.
    mkdirSync(path.join(work, 'real', 'deep'), { recursive: true });
    symlinkSync(path.join(work, 'real', 'deep'), path.join(work, 'alias'));
    symlinkSync(
      path.join('..', '..', 'design', 'screenshots', 'light', 'later.xml'),
      path.join(work, 'real', 'deep', 'rel.xml'),
    );
    // `link/..` given on the command line is folded first, as Playwright folds it before emptying the folder:
    // work/linkout/../design/screenshots is design/screenshots, though following linkout first would lead elsewhere.
    const elsewhere = path.join(work, 'elsewhere', 'dir');
    mkdirSync(elsewhere, { recursive: true });
    symlinkSync(elsewhere, path.join(work, 'linkout'));
    const typed = [work, 'linkout', '..', 'design', 'screenshots'].join(path.sep); // not folded here
    expect(outputInDesign(['--output', typed], design)).toMatch(/overlaps/);
    // From work/real/deep, ../../design is work/design (read from work/alias it would seem to be outside work).
    expect(writesInDesign([path.join(work, 'alias', 'rel.xml')], design)).toMatch(/overlaps/);
    // A link through a directory link and back up: current/.. is design/screenshots/.., that is design/ itself, not
    // work/outer, which folding the text first would give.
    mkdirSync(path.join(work, 'outer'));
    symlinkSync(path.join(design, 'screenshots'), path.join(work, 'outer', 'current'));
    symlinkSync(['current', '..', 'junit.xml'].join(path.sep), path.join(work, 'outer', 'report.xml')); // not folded
    expect(writesInDesign([path.join(work, 'outer', 'report.xml')], design)).toMatch(/overlaps/);
    expect(
      writesInDesign([path.join(work, 'reports', 'junit.xml'), path.join(work, 'reports', 'results')], design),
    ).toBeNull();
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

// A child run of this config, as a person would start it, with what it is given; it must stop as its config loads.
// What it is pointed at does not exist, so a broken guard could not damage a baseline: the test checks nothing appears.
function childRun(args: string[], env: Record<string, string> = {}) {
  const inherited = Object.fromEntries(
    Object.entries(process.env).filter(([name]) => name !== 'TV_E2E_RUN' && name !== 'PLAYWRIGHT_JUNIT_OUTPUT_NAME'),
  );
  return spawnSync(
    process.execPath,
    [path.resolve('node_modules/.bin/playwright'), 'test', '--list', '-c', 'tests/e2e/playwright.config.ts', ...args],
    {
      encoding: 'utf8',
      cwd: path.dirname(DESIGN_DIR),
      env: { ...inherited, ...env },
    },
  );
}

test('a run given an output directory inside design/ stops as the config loads', () => {
  const probe = path.join(DESIGN_DIR, 'screenshots', 'e2e-output-probe');
  const run = childRun(['--output', probe]);
  expect(run.status).not.toBe(0);
  expect(run.stdout + run.stderr).toMatch(/overlaps/);
  expect(existsSync(probe)).toBe(false);
});

test('a relative junit path is where the run starts from: the report is written there and nowhere else', () => {
  // The run's folder is new and this test's own; the wrong place the report could land, the same path read from the
  // config's folder, then has a name no one else uses: only what this run made there is removed.
  const root = path.dirname(DESIGN_DIR);
  mkdirSync(path.join(root, 'reports', 'runtime'), { recursive: true }); // ignored by git: absent in a fresh checkout
  const run = mkdtempSync(path.join(root, 'reports', 'runtime', 'e2e-relative-'));
  const relative = path.relative(root, path.join(run, 'report', 'junit.xml'));
  const wrong = path.resolve(root, 'tests', 'e2e', relative);
  const wrongRun = path.resolve(root, 'tests', 'e2e', path.relative(root, run));
  expect(existsSync(wrongRun)).toBe(false);
  try {
    const child = childRun([], { TV_E2E_RUN: run, PLAYWRIGHT_JUNIT_OUTPUT_NAME: relative });
    expect(child.status, child.stdout + child.stderr).toBe(0);
    expect(existsSync(path.join(run, 'report', 'junit.xml'))).toBe(true);
    expect(existsSync(wrong)).toBe(false);
  } finally {
    rmSync(run, { recursive: true, force: true });
    rmSync(wrongRun, { recursive: true, force: true }); // named after this run's folder: nothing else's
  }
});

test('a run whose junit would land in design/ stops as the config loads, and writes nothing there', () => {
  // A name no one has used, checked free first; the run's own folder outside design/, so only the junit is in question;
  // given relative to where the run starts, as a person would type it.
  const name = `e2e-junit-probe-${process.pid}-${Date.now()}.xml`;
  const probe = path.join(DESIGN_DIR, 'screenshots', 'light', name);
  expect(() => lstatSync(probe)).toThrow();
  const run = mkdtempSync(path.join(tmpdir(), 'e2e-run-'));
  try {
    const child = childRun([], {
      TV_E2E_RUN: run,
      PLAYWRIGHT_JUNIT_OUTPUT_NAME: path.relative(path.dirname(DESIGN_DIR), probe),
    });
    const written = existsSync(probe);
    if (written) rmSync(probe); // free before the run and named for it: whatever is there now, this run wrote
    expect(written).toBe(false);
    expect(child.status).not.toBe(0);
    expect(child.stdout + child.stderr).toContain(probe);
  } finally {
    rmSync(run, { recursive: true, force: true });
  }
});
