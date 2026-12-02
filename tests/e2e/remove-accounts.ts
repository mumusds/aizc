// After the run: the private directory holding the test accounts' passwords and the throwaway certificate goes
// (tests/e2e/playwright.config.ts), but only from the process that made it: a directory given from outside, or one a
// run inherited from the run that started it, is not this run's to remove.
import { rmSync } from 'node:fs';

export function removePrivate(env: NodeJS.ProcessEnv = process.env, pid: number = process.pid) {
  const made = env.TV_E2E_PRIVATE;
  if (made && env.TV_E2E_PRIVATE_BY === String(pid)) rmSync(made, { recursive: true, force: true });
}

export default function removeAccounts() {
  removePrivate();
}
