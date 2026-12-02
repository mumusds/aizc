// docs/31 §2.1 in TypeScript: every case of contracts/vectors/command_match.json, as the API's tests run them too.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { COMMANDS, exactCommand, keysOf, matchCommands, parseCommand } from './commands.ts';

interface Vectors {
  match: { token: string; expect: string[] }[];
  parse: { input: string; command: string | null; unknown: boolean; rest: string }[];
}
const vectors = JSON.parse(
  readFileSync(new URL('../../../../contracts/vectors/command_match.json', import.meta.url), 'utf8'),
) as Vectors;

test('a command word calls up the commands of each vector, in order', () => {
  assert.ok(vectors.match.length > 0);
  for (const { token, expect } of vectors.match) {
    assert.deepEqual(
      matchCommands(token).map(({ id }) => id),
      expect,
      `/${token}`,
    );
  }
});

test('submitted input parses as each vector says', () => {
  assert.ok(vectors.parse.length > 0);
  for (const { input, command, unknown, rest } of vectors.parse) {
    assert.deepEqual(parseCommand(input), { command, unknown, rest }, input);
  }
});

test('the registry is the contract file, and each key belongs to one command and is normalised', () => {
  const contract = JSON.parse(
    readFileSync(new URL('../../../../contracts/commands.json', import.meta.url), 'utf8'),
  ) as { commands: unknown[] };
  assert.deepEqual(COMMANDS, contract.commands);
  const keys = COMMANDS.flatMap(keysOf);
  assert.equal(new Set(keys).size, keys.length, 'a key two commands share');
  for (const key of keys) assert.equal(key, key.normalize('NFKC').toLowerCase(), key);
});

test('a full-width or upper-case word is normalised; a word that is a whole key is that command', () => {
  assert.deepEqual(
    matchCommands('ＫＹ').map(({ id }) => id),
    ['open_source'],
  );
  assert.equal(exactCommand('Repo')?.id, 'open_source');
  assert.equal(exactCommand('排行')?.id, 'top');
  assert.equal(exactCommand('pa'), undefined, 'a prefix is not exact');
});

test("each command's id, direction and mode are values the API contract allows", () => {
  const openapi = JSON.parse(readFileSync(new URL('../../../../contracts/openapi.json', import.meta.url), 'utf8')) as {
    components: { schemas: { Command: { properties: Record<string, { enum?: string[] }> } } };
  };
  const allowed = (field: string) => openapi.components.schemas.Command.properties[field]?.enum ?? [];
  assert.deepEqual(
    COMMANDS.map(({ id }) => id),
    allowed('id'),
  );
  for (const { id, direction, mode } of COMMANDS) {
    assert.ok(allowed('direction').includes(direction), `${id}: ${direction}`);
    assert.ok(allowed('mode').includes(mode), `${id}: ${mode}`);
  }
});

test('what follows the command word is trimmed at both ends', () => {
  assert.deepEqual(parseCommand('/s  向量数据库 \n'), { command: 'search', unknown: false, rest: '向量数据库' });
});

test('what separates the word from the rest is one set on both sides: U+0085 and U+FEFF are space', () => {
  for (const space of ['\u0085', '\ufeff']) {
    assert.deepEqual(parseCommand(`/j${space}memo`), { command: 'encrypt', unknown: false, rest: 'memo' });
    assert.deepEqual(parseCommand(`/s 向量${space}`), { command: 'search', unknown: false, rest: '向量' });
  }
});

test('a command with nothing to open has no empty action; one that opens a view says which', () => {
  assert.equal(exactCommand('search')?.empty_action, undefined);
  assert.equal(exactCommand('ky')?.empty_action, 'list_projects');
});
