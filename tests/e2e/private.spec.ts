// T061: the run's private directory (passwords and certificate, tests/e2e/playwright.config.ts) is the runner's own,
// and only the directory a process made itself, as its memory has it, is removed.
import { expect, test } from '@playwright/test';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import removeAccounts, { removePrivate } from './remove-accounts.ts';

test('the runner this worker was forked from made the private directory', () => {
  const accounts = process.env.TV_E2E_ACCOUNTS ?? '';
  expect(process.env.TV_E2E_RUNNER).toBe(String(process.ppid));
  expect(path.basename(path.dirname(accounts))).toMatch(/^techvault-e2e-/);
  expect(path.dirname(process.env.TV_TLS_CERT ?? '')).toBe(path.dirname(accounts));
  expect(existsSync(process.env.TV_TLS_CERT ?? '')).toBe(true);
});

test('only the directory a process made goes: not one the environment names, whoever it says made it', () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'techvault-e2e-'));
  writeFileSync(path.join(dir, 'kept.txt'), 'kept');
  const names = ['TV_E2E_PRIVATE', 'TV_E2E_PRIVATE_BY', 'TV_E2E_RUNNER', 'TV_E2E_ACCOUNTS'] as const;
  const saved = names.map((name) => [name, process.env[name]] as const);
  try {
    // This worker made nothing: whatever the environment names, the teardown removes nothing.
    Object.assign(process.env, {
      TV_E2E_PRIVATE: dir,
      TV_E2E_PRIVATE_BY: String(process.pid),
      TV_E2E_ACCOUNTS: path.join(dir, 'accounts.json'),
    });
    removeAccounts();
    expect(readFileSync(path.join(dir, 'kept.txt'), 'utf8')).toBe('kept');
    // A process that says it set the run up but kept no path stops, rather than leave the directory behind.
    process.env.TV_E2E_RUNNER = String(process.pid);
    expect(() => removeAccounts()).toThrow(/did not keep its path/);
    expect(readFileSync(path.join(dir, 'kept.txt'), 'utf8')).toBe('kept');
    removePrivate(dir); // as the runner that made it
    expect(existsSync(dir)).toBe(false);
  } finally {
    for (const [name, value] of saved) {
      if (value === undefined) Reflect.deleteProperty(process.env, name);
      else process.env[name] = value;
    }
    rmSync(dir, { recursive: true, force: true });
  }
});

test("a run whose environment holds another run's directory writes nothing into it", () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'given-'));
  writeFileSync(path.join(dir, 'cert.pem'), 'not this run’s');
  try {
    const root = path.resolve(import.meta.dirname, '../..');
    const privates = () =>
      readdirSync(tmpdir())
        .filter((name) => name.startsWith('techvault-e2e-'))
        .sort();
    const before = privates();
    const run = spawnSync(
      process.execPath,
      [path.join(root, 'node_modules/.bin/playwright'), 'test', '--list', '-c', 'tests/e2e/playwright.config.ts'],
      {
        encoding: 'utf8',
        cwd: root,
        env: {
          ...process.env,
          TV_E2E_RUN: path.join(dir, 'run'),
          TV_E2E_ACCOUNTS: path.join(dir, 'accounts.json'),
          TV_TLS_CERT: path.join(dir, 'cert.pem'),
          TV_TLS_KEY: path.join(dir, 'key.pem'),
        },
      },
    );
    expect(run.status, run.stdout + run.stderr).toBe(0);
    expect(privates(), 'a listing starts no server and makes no private directory').toEqual(before);
    expect(readFileSync(path.join(dir, 'cert.pem'), 'utf8')).toBe('not this run’s');
    // Nothing added beside it (the run's own folder aside): no key, no accounts file.
    expect(readdirSync(dir).filter((name) => name !== 'run')).toEqual(['cert.pem']);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test("a run started with this worker's name as its runner's, but no channel to it, makes its own directory", () => {
  // A child run whose parent is this worker, told in its environment that its parent is the runner, and given another
  // run's paths: it is not a worker (no channel), so it makes a directory of its own and writes nothing into the given
  // one. It names a project there is none of, so it stops right after loading its config, before any server or its
  // teardown: the test removes what it made.
  const dir = mkdtempSync(path.join(tmpdir(), 'given-'));
  const root = path.resolve(import.meta.dirname, '../..');
  const privates = () => readdirSync(tmpdir()).filter((name) => name.startsWith('techvault-e2e-'));
  const before = new Set(privates());
  try {
    const run = spawnSync(
      process.execPath,
      [
        path.join(root, 'node_modules/.bin/playwright'),
        'test',
        '-c',
        'tests/e2e/playwright.config.ts',
        '--project',
        'no-such-project',
      ],
      {
        encoding: 'utf8',
        cwd: root,
        env: {
          ...process.env,
          TV_E2E_RUNNER: String(process.pid), // the child's parent: this worker
          TV_E2E_RUN: path.join(dir, 'run'),
          TV_E2E_ACCOUNTS: path.join(dir, 'accounts.json'),
          TV_TLS_CERT: path.join(dir, 'cert.pem'),
          TV_TLS_KEY: path.join(dir, 'key.pem'),
        },
      },
    );
    const made = privates().filter((name) => !before.has(name));
    for (const name of made) rmSync(path.join(tmpdir(), name), { recursive: true, force: true });
    expect(run.stdout + run.stderr).toMatch(/no-such-project/);
    expect(run.stdout + run.stderr).not.toMatch(/already used/); // no server was started
    expect(made, 'it made a private directory of its own').toHaveLength(1);
    expect(readdirSync(dir).filter((name) => name !== 'run')).toEqual([]);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
