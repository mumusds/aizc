// The accounts tests/e2e/backend.py made for this run: one per test file that changes what an account is, for each
// engine, so the three engines' runs of a file do not change each other's accounts.
import { test } from '@playwright/test';
import { readFileSync } from 'node:fs';

export interface Account {
  username: string;
  password: string;
}

export type Name =
  | 'signin'
  | 'shell'
  | 'account'
  | 'language'
  | 'throttled'
  | 'commands'
  | 'search'
  | 'search_prompt'
  | 'search_memo'
  | 'ingest'
  | 'ingest_en'
  | 'tags'
  | 'retry'
  | 'blocked'
  | 'reader'
  | 'tokens'
  | 'devices'
  | 'models'
  | 'model_saves'
  | 'routing'
  | 'unsaved'
  | 'unsaved_other'
  | 'unsaved_again'
  | 'unsaved_moved'
  | 'annotations'
  | 'appearance'
  | 'links'
  | 'batch'
  | 'uploads';

export function account(name: Name): Account {
  const file = process.env.TV_E2E_ACCOUNTS;
  if (!file) throw new Error('TV_E2E_ACCOUNTS is not set: run the tests with tests/e2e/playwright.config.ts');
  const accounts = JSON.parse(readFileSync(file, 'utf8')) as Record<string, Account>;
  const found = accounts[`${test.info().project.name}:${name}`];
  if (!found) throw new Error(`no ${name} account in ${file}`);
  return found;
}
