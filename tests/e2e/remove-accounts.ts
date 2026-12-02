// After the run: the private directory holding the test accounts' passwords and the throwaway certificate goes
// (tests/e2e/playwright.config.ts).
import { rmSync } from 'node:fs';
import path from 'node:path';

export default function removeAccounts() {
  const file = process.env.TV_E2E_ACCOUNTS;
  if (file && path.basename(path.dirname(file)).startsWith('techvault-e2e-')) {
    rmSync(path.dirname(file), { recursive: true, force: true });
  }
}
