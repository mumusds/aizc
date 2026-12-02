// T061: the run's private directory (passwords and certificate, tests/e2e/playwright.config.ts) is removed only by the
// process that made it, and a directory given from outside is left as it was.
import { expect, test } from '@playwright/test';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { removePrivate } from './remove-accounts.ts';

test('this run made its private directory in its main process: a worker inherits it and does not own it', () => {
  const made = process.env.TV_E2E_PRIVATE ?? '';
  expect(path.basename(made)).toMatch(/^techvault-e2e-/);
  // Made by the runner, the process this worker was forked from: it removes the directory when the run ends.
  expect(process.env.TV_E2E_PRIVATE_BY).toBe(String(process.ppid));
  expect(process.env.TV_E2E_ACCOUNTS).toBe(path.join(made, 'accounts.json'));
  expect(existsSync(path.join(made, 'cert.pem'))).toBe(true);
});

test('the private directory goes only from the process that made it', () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'techvault-e2e-'));
  writeFileSync(path.join(dir, 'kept.txt'), 'kept');
  try {
    removePrivate({ TV_E2E_PRIVATE: dir }, 4242); // given from outside: no maker noted
    removePrivate({ TV_E2E_PRIVATE: dir, TV_E2E_PRIVATE_BY: '4243' }, 4242); // another process made it
    expect(readFileSync(path.join(dir, 'kept.txt'), 'utf8')).toBe('kept');
    removePrivate({ TV_E2E_PRIVATE: dir, TV_E2E_PRIVATE_BY: '4242' }, 4242);
    expect(existsSync(dir)).toBe(false);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('a run given a directory from outside writes nothing into it', () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'given-'));
  writeFileSync(path.join(dir, 'cert.pem'), 'the caller’s own');
  try {
    const inherited = Object.fromEntries(
      Object.entries(process.env).filter(([name]) => !name.startsWith('TV_E2E_') && !name.startsWith('TV_TLS_')),
    );
    const root = path.resolve(import.meta.dirname, '../..');
    const run = spawnSync(
      process.execPath,
      [path.join(root, 'node_modules/.bin/playwright'), 'test', '--list', '-c', 'tests/e2e/playwright.config.ts'],
      { encoding: 'utf8', cwd: root, env: { ...inherited, TV_E2E_PRIVATE: dir, TV_E2E_RUN: path.join(dir, 'run') } },
    );
    expect(run.status, run.stdout + run.stderr).toBe(0);
    expect(readFileSync(path.join(dir, 'cert.pem'), 'utf8')).toBe('the caller’s own');
    // Nothing added beside the caller's file (the run's own folder aside): no key, no accounts file.
    expect(readdirSync(dir).filter((name) => name !== 'run')).toEqual(['cert.pem']);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
