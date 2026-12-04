// T061: the run's private directory (passwords and certificate, tests/e2e/playwright.config.ts) is the runner's own,
// and only the directory a process made itself, as its memory has it, is removed.
import { expect, test } from '@playwright/test';
import { fork, spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import removeAccounts, { removePrivate } from './remove-accounts.ts';

/** This run's environment for a child run, less this run's report: the child's goes in its own run folder. */
const withoutReport = () =>
  Object.fromEntries(Object.entries(process.env).filter(([name]) => name !== 'PLAYWRIGHT_JUNIT_OUTPUT_NAME'));

/** The private directories made in `temp`. */
const privateIn = (temp: string) => readdirSync(temp).filter((name) => name.startsWith('techvault-e2e-'));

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
    // The child's temporary directory is this test's own: what it makes there is all it made, and no other run's.
    const temp = path.join(dir, 'tmp');
    mkdirSync(temp);
    const run = spawnSync(
      process.execPath,
      [path.join(root, 'node_modules/.bin/playwright'), 'test', '--list', '-c', 'tests/e2e/playwright.config.ts'],
      {
        encoding: 'utf8',
        cwd: root,
        env: {
          ...withoutReport(),
          TMPDIR: temp,
          TV_E2E_RUN: path.join(dir, 'run'),
          TV_E2E_ACCOUNTS: path.join(dir, 'accounts.json'),
          TV_TLS_CERT: path.join(dir, 'cert.pem'),
          TV_TLS_KEY: path.join(dir, 'key.pem'),
        },
      },
    );
    expect(run.status, run.stdout + run.stderr).toBe(0);
    expect(privateIn(temp), 'a listing starts no server and makes no private directory').toEqual([]);
    expect(readFileSync(path.join(dir, 'cert.pem'), 'utf8')).toBe('not this run’s');
    // Nothing added beside it (the run's own folder aside): no key, no accounts file.
    expect(readdirSync(dir).filter((name) => name !== 'run' && name !== 'tmp')).toEqual(['cert.pem']);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

/**
 * Starts a Playwright command line whose environment names its parent (this worker) as the runner and holds another
 * run's paths, with a temporary directory of its own; `withChannel` forks it with a channel, as a program that starts
 * Playwright that way would. It names a project there is none of, so it stops right after loading its config, before
 * any server or teardown. Returns what it printed and the private directories it made.
 */
async function posingRun(how: 'spawn' | 'fork' | 'fork as a worker entry', given: string) {
  const root = path.resolve(import.meta.dirname, '../..');
  const temp = path.join(given, 'tmp');
  mkdirSync(temp);
  const env = {
    ...withoutReport(),
    TMPDIR: temp,
    TV_E2E_RUNNER: String(process.pid), // the child's parent: this worker
    TV_E2E_RUN: path.join(given, 'run'),
    TV_E2E_ACCOUNTS: path.join(given, 'accounts.json'),
    TV_TLS_CERT: path.join(given, 'cert.pem'),
    TV_TLS_KEY: path.join(given, 'key.pem'),
  };
  const cli = path.join(root, 'node_modules/@playwright/test/cli.js');
  const args = ['test', '-c', 'tests/e2e/playwright.config.ts', '--project', 'no-such-project'];
  // The third way: a script outside Playwright named as its worker entry, which starts the command line in turn.
  const entry = path.join(given, 'workerProcessEntry.js');
  writeFileSync(
    entry,
    // argv[1] stays this script, as it is in a worker; the command line reads its arguments from argv[2] on
    `process.argv = [process.argv[0], __filename, ...${JSON.stringify(args)}];\nrequire(${JSON.stringify(cli)});\n`,
  );
  const child =
    how === 'spawn'
      ? spawn(process.execPath, [cli, ...args], { cwd: root, env })
      : fork(how === 'fork' ? cli : entry, how === 'fork' ? args : [], { cwd: root, env, silent: true });
  let printed = '';
  child.stdout?.on('data', (chunk: Buffer) => (printed += chunk.toString()));
  child.stderr?.on('data', (chunk: Buffer) => (printed += chunk.toString()));
  await new Promise((done) => child.on('exit', done));
  return { printed, made: privateIn(temp) };
}

for (const how of ['spawn', 'fork', 'fork as a worker entry'] as const) {
  test(`a Playwright run started by ${how}, posing as a worker, is a runner of its own`, async () => {
    const given = mkdtempSync(path.join(tmpdir(), 'given-'));
    try {
      const { printed, made } = await posingRun(how, given);
      expect(printed).toMatch(/no-such-project/);
      expect(printed).not.toMatch(/already used/); // no server was started
      expect(made, 'it made a private directory of its own').toHaveLength(1);
      expect(readdirSync(given).filter((name) => !['run', 'tmp', 'workerProcessEntry.js'].includes(name))).toEqual([]);
    } finally {
      rmSync(given, { recursive: true, force: true }); // its temporary directory, and what the child made in it
    }
  });
}
