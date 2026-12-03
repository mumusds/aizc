// docs/31 §3 and §4 in TypeScript: every case of contracts/vectors/secret_detect.json and mode_detect.json, as the
// API's tests run them too (tests/unit/test_detect.py).
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import enums from '../../../../contracts/enums.json' with { type: 'json' };
import type { CommandId } from './commands.ts';
import { AUTO_MODES, detectMode, detectSecret, hostOf, liveSearchAllowed, SECRET_KINDS } from './detect.ts';

const read = (name: string): unknown =>
  JSON.parse(readFileSync(new URL(`../../../../contracts/vectors/${name}`, import.meta.url), 'utf8'));
const modes = read('mode_detect.json') as {
  cases: {
    input: string;
    mode: string;
    command?: string;
    prompt_encrypt?: boolean;
    has_files?: boolean;
    auto_encrypt_weak?: 'encrypt' | 'prompt';
    short_text_enter?: 'search' | 'memo';
  }[];
};
const secrets = read('secret_detect.json') as {
  detect: { input: string; strength: string | null; kinds: string[]; label: string; fallback_kind: string | null }[];
  live_search: { input: string; command?: CommandId; allowed: boolean }[];
};

test('the mode is each vector’s', () => {
  assert.equal(modes.cases.length, 28);
  for (const c of modes.cases) {
    const got = detectMode(c.input, {
      hasFiles: c.has_files ?? false,
      autoEncryptWeak: c.auto_encrypt_weak ?? 'encrypt',
      shortTextEnter: c.short_text_enter ?? 'search',
    });
    assert.deepEqual(
      got,
      { mode: c.mode, command: c.command ?? null, prompt_encrypt: c.prompt_encrypt ?? false },
      JSON.stringify(c.input),
    );
  }
});

test('what is sensitive, how strongly, the kinds in the order found, the label and the fallback are each vector’s', () => {
  assert.equal(secrets.detect.length, 46);
  for (const c of secrets.detect) {
    const { strength, kinds, label, fallback_kind } = detectSecret(c.input);
    assert.deepEqual(
      { strength, kinds, label, fallback_kind },
      { strength: c.strength, kinds: c.kinds, label: c.label, fallback_kind: c.fallback_kind },
      JSON.stringify(c.input),
    );
  }
});

test('live search is allowed as each vector says', () => {
  assert.equal(secrets.live_search.length, 12);
  for (const c of secrets.live_search) {
    assert.equal(liveSearchAllowed(c.input, c.command ?? null), c.allowed, JSON.stringify(c.input));
  }
});

test('the kinds and the modes found are the contract’s enums', () => {
  assert.deepEqual([...SECRET_KINDS].sort(), [...enums.secret_kinds].sort());
  assert.deepEqual([...AUTO_MODES].sort(), [...enums.auto_modes].sort());
});

test('U+0085, U+FEFF and U+3000 are space on both sides', () => {
  for (const space of ['\u0085', '\ufeff', '\u3000']) {
    assert.equal(detectSecret(`root${space}Abc@123`).strength, 'strong', JSON.stringify(space));
    assert.equal(detectMode(`什么是向量数据库？${space}`).mode, 'ask', JSON.stringify(space));
  }
});

// The same hosts as tests/unit/test_detect.py, which checks each against Python's urlsplit.
const HOSTS: Record<string, string> = {
  'https://User:pw@Example.COM:8443/a?b#c': 'example.com',
  'https://[2001:db8::1]:443/x': '2001:db8::1',
  'https://[fe80::1%eTH0]/x': 'fe80::1%eTH0',
  'https://例子.测试/路径': '例子.测试',
  'https://ÉXAMPLE.de': 'éxample.de',
  'https://a:b:c/d': 'a',
  'https://a@b@c.org:1': 'c.org',
  'http://': '',
  'http://:80/x': '',
  'https://x.org#y@z': 'x.org',
};

test('a link’s host is read by hand, as Python’s urlsplit reads it (no punycode)', () => {
  for (const [url, host] of Object.entries(HOSTS)) assert.equal(hostOf(url), host, url);
  assert.equal(detectSecret('https://例子.测试/x 1.2.3.4').label, '例子.测试');
});

test('a long run of space after a keyword, a long private key or many small ones take linear time', () => {
  const pem = (size: number) => `-----BEGIN PRIVATE KEY-----${'A'.repeat(size)}-----END PRIVATE KEY-----`;
  for (const text of ['password', '账号', 'pwd :', 'admin', 'token=']) {
    for (const tail of [' '.repeat(200_000), '\n'.repeat(200_000), ` ${pem(200_000)}`, pem(0).repeat(40_000)]) {
      const started = performance.now();
      liveSearchAllowed(text + tail);
      detectMode(text + tail);
      assert.ok(performance.now() - started < 5000, JSON.stringify(text)); // quadratic would take minutes
    }
  }
});

test('only ASCII letters match in either case: long s, dotless i and the Kelvin sign are no keyword’s letters', () => {
  const cases: [string, string[]][] = [
    ['pa\u017fsword Abc@123', []],
    ['adm\u0131n Abc@123', []],
    ['toKen: abcdefgh12', []],
    ['PASSWORD Abc@123', ['credential']],
    ['ADMIN Abc@123', ['credential']],
    ['ToKeN: abcdefgh12', ['api_key']],
  ];
  for (const [text, kinds] of cases) assert.deepEqual(detectSecret(text).kinds, kinds, JSON.stringify(text));
});

test('an IP address’s digits are ASCII', () => {
  const arabicIndic = '192.168.1.1'.replace(/[0-9]/gu, (d) => String.fromCodePoint(0x660 + Number(d)));
  assert.deepEqual(detectSecret(arabicIndic).kinds, []);
  assert.deepEqual(detectSecret('\u0663192.168.1.1').kinds, ['ip']);
});

test('lengths count characters: 120 emoji are short, 121 are not; a label is cut at 200 characters', () => {
  assert.equal(detectMode('😀'.repeat(120)).mode, 'search');
  assert.equal(detectMode('😀'.repeat(121)).mode, 'save');
  const { label } = detectSecret(`${'😀'.repeat(150)} 1.2.3.4 ${'😀'.repeat(100)}`);
  assert.equal(Array.from(label).length, 200);
  assert.ok(label.endsWith('…'));
});
