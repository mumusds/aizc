// G4, the real-browser end-to-end gate (ADR-020: built by T061). `npm run test:e2e` runs it; scripts/run_gates.py
// reads the junit report it writes to PLAYWRIGHT_JUNIT_OUTPUT_NAME.
import { defineConfig, devices } from '@playwright/test';
import { tmpdir } from 'node:os';
import path from 'node:path';

const APP = 'http://127.0.0.1:4173';
const API = 'http://127.0.0.1:8080';
const DESIGN = 'http://127.0.0.1:4174';
// Where the API process writes the accounts it made (tests/e2e/backend.py); outside reports/, which CI keeps.
process.env.TV_E2E_ACCOUNTS ??= path.join(tmpdir(), `techvault-e2e-${process.pid}.json`);

export default defineConfig({
  testDir: '.',
  outputDir: '../../reports/runtime/e2e-results',
  forbidOnly: true,
  retries: 0,
  workers: 1,
  reporter: [
    ['list'],
    ['junit', { outputFile: process.env.PLAYWRIGHT_JUNIT_OUTPUT_NAME ?? '../../reports/runtime/e2e-junit.xml' }],
  ],
  // The baselines are design/screenshots/<theme>/<page>.png (docs/39 §6): a comparison names them by theme and page.
  // A run never writes there; a missing baseline fails the test.
  snapshotPathTemplate: '../../design/screenshots/{arg}{ext}',
  updateSnapshots: 'none',
  expect: {
    // docs/39 §9: at most 2% of the pixels may differ (font rendering falls within it).
    toHaveScreenshot: { maxDiffPixelRatio: 0.02, animations: 'disabled', caret: 'hide' },
  },
  use: { ...devices['Desktop Chrome'], baseURL: APP, trace: 'retain-on-failure' },
  projects: [{ name: 'chromium' }],
  webServer: [
    {
      // The real API on a new database (needs TECHVAULT_TEST_DATABASE_URL, as G3 and G6 do); dropped when stopped.
      command: `uv run --frozen python tests/e2e/backend.py 8080 ${APP} ${process.env.TV_E2E_ACCOUNTS}`,
      cwd: '../..',
      url: `${API}/health/live`,
      reuseExistingServer: false,
      timeout: 120_000,
      gracefulShutdown: { signal: 'SIGTERM', timeout: 15_000 },
    },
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
