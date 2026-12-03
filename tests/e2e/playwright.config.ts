// G4, the real-browser end-to-end gate (ADR-020: built by T061). `npm run test:e2e` runs it; scripts/run_gates.py
// reads the junit report it writes to PLAYWRIGHT_JUNIT_OUTPUT_NAME.
import { defineConfig, devices } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, realpathSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { outputInDesign, writesInDesign } from './no-baseline-writes.ts';
import { MADE } from './remove-accounts.ts';

// The app over HTTPS, as production serves it: the session cookie is Secure, and WebKit keeps one only from HTTPS.
const APP = 'https://127.0.0.1:4173';
const API = 'http://127.0.0.1:8080';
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
// The run's private directory: the passwords of the accounts the API process makes (tests/e2e/backend.py) and a
// throwaway certificate for 127.0.0.1. A directory only this user can open (mkdtemp makes it 0700), outside reports/
// (which CI keeps). The runner (the process that loads this config first) always makes its own and keeps the path in
// its own memory as the proof that it made it (remove-accounts.ts removes only that); its workers, which it forks, load
// the config again and take the runner's from the environment. A worker is known by what it is, not by what the
// environment says alone: the installed Playwright's own worker entry (lib/worker/workerProcessEntry.js, by its real
// path, not its name), forked with a channel to its
// parent, and that parent the runner that named itself. Any other process (a run started from inside a test, a Playwright
// command line started by another program, one whose environment holds another run's names) is a runner of its own.
// A listing (--list) starts no server and makes nothing.
const realPath = (file: string) => {
  try {
    return realpathSync(file);
  } catch {
    return null;
  }
};
const WORKER_ENTRY = realPath(
  path.join(
    path.dirname(createRequire(import.meta.url).resolve('playwright/package.json')),
    'lib/worker/workerProcessEntry.js',
  ),
);
const worker =
  WORKER_ENTRY !== null &&
  realPath(process.argv[1] ?? '') === WORKER_ENTRY &&
  typeof process.send === 'function' &&
  process.env.TV_E2E_RUNNER === String(process.ppid);
const runner = !worker;
if (runner && !process.argv.includes('--list')) {
  const made = mkdtempSync(path.join(tmpdir(), 'techvault-e2e-'));
  (globalThis as Record<symbol, unknown>)[MADE] = made;
  process.env.TV_E2E_RUNNER = String(process.pid);
  execFileSync(
    'openssl',
    [
      'req',
      '-x509',
      '-newkey',
      'rsa:2048',
      '-nodes',
      '-days',
      '1',
      '-subj',
      '/CN=127.0.0.1',
      '-addext',
      'subjectAltName=IP:127.0.0.1',
      '-keyout',
      path.join(made, 'key.pem'),
      '-out',
      path.join(made, 'cert.pem'),
    ],
    { stdio: 'ignore' },
  );
  process.env.TV_E2E_ACCOUNTS = path.join(made, 'accounts.json');
  process.env.TV_E2E_WORKER_PAUSE = path.join(made, 'worker-holds'); // while it holds a hold, the worker takes no job
  mkdirSync(process.env.TV_E2E_WORKER_PAUSE);
  process.env.TV_TLS_CERT = path.join(made, 'cert.pem');
  process.env.TV_TLS_KEY = path.join(made, 'key.pem');
}

export default defineConfig({
  testDir: '.',
  outputDir: RESULTS,
  // A run that may write baselines (--update-snapshots) is refused before any test: design/screenshots is the contract.
  globalSetup: './no-baseline-writes.ts',
  globalTeardown: './remove-accounts.ts',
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
  use: { baseURL: APP, ignoreHTTPSErrors: true, trace: 'on', screenshot: 'on' }, // the certificate above is self-signed
  // docs/40 §1: end-to-end tests run in all three engines. Screenshot comparisons only in Chromium: the baselines are
  // headless Chrome's (docs/39 §6), so a file of them is named screenshots.spec.ts or *.look.spec.ts.
  projects: [
    { name: 'chromium', use: devices['Desktop Chrome'] },
    { name: 'firefox', use: devices['Desktop Firefox'], testIgnore: LOOKS },
    { name: 'webkit', use: devices['Desktop Safari'], testIgnore: LOOKS },
  ],
  webServer: [
    {
      // The real API on a new database (needs TECHVAULT_TEST_DATABASE_URL, as G3 and G6 do); dropped when stopped.
      command: `uv run --frozen python tests/e2e/backend.py 8080 ${APP}`, // the accounts file: TV_E2E_ACCOUNTS
      cwd: '../..',
      url: `${API}/health/live`,
      reuseExistingServer: false,
      timeout: 120_000,
      gracefulShutdown: { signal: 'SIGTERM', timeout: 30_000 }, // the API, the worker and the drop (backend.py)
    },
    {
      // The built app, served as it ships.
      command:
        'npm run build --workspace frontend/apps/web && npm run preview --workspace frontend/apps/web -- --host 127.0.0.1 --port 4173 --strictPort',
      cwd: '../..',
      env: { TV_API_ORIGIN: API }, // the preview sends /api to the API started above, whatever the caller's setting
      url: APP,
      ignoreHTTPSErrors: true,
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
