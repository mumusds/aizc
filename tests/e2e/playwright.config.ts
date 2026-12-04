// G4, the real-browser end-to-end gate (ADR-020: built by T061). `npm run test:e2e` runs it; scripts/run_gates.py
// reads the junit report it writes to PLAYWRIGHT_JUNIT_OUTPUT_NAME.
import { defineConfig, devices } from '@playwright/test';
import path from 'node:path';
import { outputInDesign, writesInDesign } from './no-baseline-writes.ts';

const APP = 'http://127.0.0.1:4173';
const DESIGN = 'http://127.0.0.1:4174';
const refused = outputInDesign(process.argv);
if (refused) throw new Error(refused);
// Each run keeps its own junit, traces, screenshots and diffs in a directory of its own: the gate runner's
// (scripts/run_gates.py), or a new one under reports/runtime for a run started by hand. Playwright empties outputDir
// when a run starts, so a shared one would lose the last run's evidence. Workers load this file again and inherit the
// variable, so all of them use the same directory.
// Paths that come from outside are made absolute here, from where the run was started, and the same values are what
// the guard checks, the reporter writes and Playwright empties.
const GIVEN_JUNIT = process.env.PLAYWRIGHT_JUNIT_OUTPUT_NAME && path.resolve(process.env.PLAYWRIGHT_JUNIT_OUTPUT_NAME);
process.env.TV_E2E_RUN ||= GIVEN_JUNIT
  ? path.dirname(GIVEN_JUNIT)
  : path.resolve(import.meta.dirname, '../../reports/runtime', `e2e-${new Date().toISOString().replace(/[-:.]/g, '')}`);
const RUN = path.resolve(process.env.TV_E2E_RUN);
const JUNIT = GIVEN_JUNIT || path.join(RUN, 'junit.xml');
const RESULTS = path.join(RUN, 'e2e-results');
const writes = writesInDesign([JUNIT, RESULTS]); // PLAYWRIGHT_JUNIT_OUTPUT_NAME comes from outside: it is checked too
if (writes) throw new Error(writes);
const LOOKS = /(screenshots|\.look)\.spec\.ts$/;

export default defineConfig({
  testDir: '.',
  outputDir: RESULTS,
  // A run that may write baselines (--update-snapshots) is refused before any test: design/screenshots is the contract.
  globalSetup: './no-baseline-writes.ts',
  forbidOnly: true,
  retries: 0,
  workers: 1,
  reporter: [['list'], ['junit', { outputFile: JUNIT }]],
  // The baselines are design/screenshots/<theme>/<page>.png (docs/39 §6): a comparison names them by theme and page.
  // A run never writes there; a missing baseline fails the test.
  snapshotPathTemplate: '../../design/screenshots/{arg}{ext}',
  updateSnapshots: 'none',
  expect: {
    // docs/39 §9: at most 2% of the pixels may differ (font rendering falls within it).
    toHaveScreenshot: { maxDiffPixelRatio: 0.02, animations: 'disabled', caret: 'hide' },
  },
  // Every case keeps its trace and a screenshot of where it ended, passed or failed (docs/18 §6: UI runs come with them).
  use: { baseURL: APP, trace: 'on', screenshot: 'on' },
  // docs/40 §1: end-to-end tests run in all three engines. Screenshot comparisons only in Chromium: the baselines are
  // headless Chrome's (docs/39 §6), so a file of them is named screenshots.spec.ts or *.look.spec.ts.
  projects: [
    { name: 'chromium', use: devices['Desktop Chrome'] },
    { name: 'firefox', use: devices['Desktop Firefox'], testIgnore: LOOKS },
    { name: 'webkit', use: devices['Desktop Safari'], testIgnore: LOOKS },
  ],
  webServer: [
    {
      // The built app, served as it ships.
      command:
        'npm run build --workspace frontend/apps/web && npm run preview --workspace frontend/apps/web -- --host 127.0.0.1 --port 4173 --strictPort',
      cwd: '../..',
      url: APP,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: 'node tests/e2e/serve-design.mjs 4174',
      cwd: '../..',
      url: `${DESIGN}/index.html`,
      reuseExistingServer: false,
    },
  ],
});

export { DESIGN };
