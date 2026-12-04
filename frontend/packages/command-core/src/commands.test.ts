// docs/31 §2.1 in TypeScript: every case of contracts/vectors/command_match.json, as the API's tests run them too.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { COMMANDS, commandWord, emptyActionOf, exactCommand, keysOf, matchCommands, parseCommand } from './commands.ts';
import { GENERATED, generated } from './generate.ts';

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
  const search = exactCommand('search');
  const repo = exactCommand('ky');
  assert.ok(search && repo);
  assert.equal(emptyActionOf(search), undefined);
  assert.equal(emptyActionOf(repo), 'list_projects');
});

test('the typed registry is the contract file, regenerated (generate.ts) whenever the contract changes', async () => {
  assert.equal(readFileSync(GENERATED, 'utf8'), await generated(), 'run src/generate.ts');
});

test('a word folds by NFKC as Unicode 15.0 has it, the same file the API folds by', () => {
  // A circled j is NFKC "j", the encrypt alias: the same command as /j.
  assert.deepEqual(parseCommand('/\u24d9 会议纪要'), parseCommand('/j 会议纪要'));
  assert.equal(parseCommand('/\u24d9 会议纪要').command, 'encrypt');
  // U+A7F1 is NFKC "s" only from Unicode 17 on: in Unicode 15.0 it is unassigned, so it calls up nothing.
  assert.deepEqual(parseCommand('/\ua7f1 笔记'), { command: null, unknown: true, rest: '/\ua7f1 笔记' });
  // A Kangxi radical folds into the CJK ideograph a Chinese name is written with: 排 and the radical for 行.
  assert.equal(exactCommand('排\u2f8f')?.id, 'top');
});

test('trimming keeps the space inside: a long run of it, then more text', () => {
  const inside = ' '.repeat(100_000);
  assert.deepEqual(parseCommand(`/s a${inside}b `), { command: 'search', unknown: false, rest: `a${inside}b` });
});

test('the command word is being typed while the text is the trigger and a word with no space yet', () => {
  assert.equal(commandWord('/'), '');
  assert.equal(commandWord('/ky'), 'ky');
  assert.equal(commandWord('/开源'), '开源');
  assert.equal(commandWord('/ky '), null, 'a space chooses');
  assert.equal(commandWord('/ky\ufeff'), null, 'any of the one space set');
  assert.equal(commandWord('ky'), null);
  assert.equal(commandWord(' /ky'), null, 'the trigger begins the text');
});

test('a word longer than any key calls up nothing at once, and the whole text stays', () => {
  const long = `/9j/${'Ab0/'.repeat(524_287)}`; // 2 MiB, the most a request may carry, with no space
  const started = performance.now();
  const parsed = parseCommand(long);
  const took = performance.now() - started;
  assert.deepEqual(parsed, { command: null, unknown: true, rest: long });
  assert.ok(took < 50, `${took.toFixed(1)} ms`);
  assert.deepEqual(matchCommands('discovers'), [], 'one character more than the longest key (discover)');
  // A lone low surrogate is a character of its own (a JavaScript string can hold one): nine of them are nine.
  assert.deepEqual(matchCommands('discover\udc00'), []);
  const lone = '\udc00'.repeat(1_048_576);
  assert.deepEqual(parseCommand(`/${lone}`), { command: null, unknown: true, rest: `/${lone}` });
  // Counting a million of them alone takes some 30 ms, more than a frame: the length in units settles it first.
  const from = performance.now();
  assert.deepEqual(matchCommands(lone), []);
  assert.ok(performance.now() - from < 10, 'a long word is too long by its units, before it is counted or folded');
  // Mathematical bold letters fold to ASCII; seven of them are fourteen UTF-16 units but seven characters, no more
  // than the longest key: still matched.
  const bold = String.fromCodePoint(...[...'kaiyuan'].map((letter) => 0x1d41a + letter.charCodeAt(0) - 0x61));
  assert.equal(bold.length, 14);
  assert.equal(exactCommand(bold)?.id, 'open_source');
});
