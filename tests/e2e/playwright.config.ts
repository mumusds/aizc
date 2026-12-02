// G4, the real-browser end-to-end gate (ADR-020: built by T061). `npm run test:e2e` runs it; scripts/run_gates.py
// reads the junit report it writes to PLAYWRIGHT_JUNIT_OUTPUT_NAME.
import { defineConfig, devices } from '@playwright/test';
import path from 'node:path';

const APP = 'http://127.0.0.1:4173';
const DESIGN = 'http://127.0.0.1:4174';
// Each gate run keeps its own traces, screenshots and diffs beside its junit (scripts/run_gates.py gives every run a
// directory of its own); Playwright empties outputDir when a run starts.
const JUNIT = process.env.PLAYWRIGHT_JUNIT_OUTPUT_NAME;
const RESULTS = JUNIT ? path.join(path.dirname(JUNIT), 'e2e-results') : '../../reports/runtime/e2e-results';

export default defineConfig({
  testDir: '.',
  outputDir: RESULTS,
  // A run that may write baselines (--update-snapshots) is refused before any test: design/screenshots is the contract.
  globalSetup: './no-baseline-writes.ts',
  forbidOnly: true,
  retries: 0,
  workers: 1,
  reporter: [['list'], ['junit', { outputFile: JUNIT ?? '../../reports/runtime/e2e-junit.xml' }]],
  // The baselines are design/screenshots/<theme>/<page>.png (docs/39 §6): a comparison names them by theme and page.
  // A run never writes there; a missing baseline fails the test.
  snapshotPathTemplate: '../../design/screenshots/{arg}{ext}',
  updateSnapshots: 'none',
  expect: {
    // docs/39 §9: at most 2% of the pixels may differ (font rendering falls within it).
    toHaveScreenshot: { maxDiffPixelRatio: 0.02, animations: 'disabled', caret: 'hide' },
  },
  // Every case keeps its trace and a screenshot of where it ended, passed or failed (docs/18 §6: UI runs come with them).
  use: { ...devices['Desktop Chrome'], baseURL: APP, trace: 'on', screenshot: 'on' },
  projects: [{ name: 'chromium' }],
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
