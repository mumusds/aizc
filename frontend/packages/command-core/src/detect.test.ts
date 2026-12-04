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
  'https://a:b:c/d': 'a',
  'https://a@b@c.org:1': 'c.org',
  'http://': '',
  'http://:80/x': '',
  'https://x.org#y@z': 'x.org',
};

test('a link’s host is read by hand, as Python’s urlsplit reads it (no punycode)', () => {
  for (const [url, host] of Object.entries(HOSTS)) assert.equal(hostOf(url), host, url);
  assert.equal(hostOf('https://ÉXAMPLE.de/x'), 'Éxample.de'); // ASCII letters alone, as the API
});

test('a long run of space after a keyword, a long private key or many small ones take linear time', () => {
  const pem = (body: string) => `-----BEGIN PRIVATE KEY-----${body}-----END PRIVATE KEY-----`;
  // Each line of this key is its own value: none is looked for.
  const linesOfAKey = Array.from({ length: 200_000 }, (_, i) => String(i).padStart(8, '0')).join('\n');
  const tails = [' '.repeat(200_000), '\n'.repeat(200_000), ` ${pem('A'.repeat(200_000))}`, pem('').repeat(40_000)];
  for (const text of ['password', '账号', 'pwd :', 'admin', 'token=']) {
    for (const tail of [...tails, ` ${pem(linesOfAKey)}`]) {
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
  for (const address of ['192.168.1.1', '10.0.0.1']) {
    const arabicIndic = address.replace(/[0-9]/gu, (d) => String.fromCodePoint(0x660 + Number(d)));
    assert.deepEqual(detectSecret(arabicIndic).kinds, [], address);
  }
  assert.deepEqual(detectSecret('\u0663192.168.1.1').kinds, ['ip']);
});

test('lengths count characters: 120 emoji are short, 121 are not; a label is cut at 200 characters', () => {
  assert.equal(detectMode('😀'.repeat(120)).mode, 'search');
  assert.equal(detectMode('😀'.repeat(121)).mode, 'save');
  const { label } = detectSecret(`${'😀'.repeat(150)} 1.2.3.4 ${'😀'.repeat(100)}`);
  assert.equal(Array.from(label).length, 200);
  assert.ok(label.endsWith('…'));
});

test('short is at most five lines and 300 characters', () => {
  assert.deepEqual(detectSecret('a\nb\nc\nd\n1.2.3.4').kinds, ['ip']);
  assert.equal(detectSecret('a\nb\nc\nd\ne\n1.2.3.4').short, false);
  assert.deepEqual(detectSecret(`${'x'.repeat(292)} 1.2.3.4`).kinds, ['ip']); // 300 characters
  assert.equal(detectSecret(`${'x'.repeat(293)} 1.2.3.4`).short, false);
});

test('lines break where Python’s splitlines breaks them: U+001C to U+001E do, U+001F does not', () => {
  assert.equal(detectSecret('a\x1cb\x1dc\x1ed\x1ce\x1c1.2.3.4').short, false);
  assert.equal(detectMode('a\x1cb').mode, 'save');
  assert.equal(detectMode('a\x1fb').mode, 'search');
});

test('spans that overlap are blanked once: the link’s host stays where it was', () => {
  assert.equal(detectSecret('user: admin https://example.com/x').label, 'example.com');
});

test('what one key pattern found, the next does not see', () => {
  assert.equal(detectSecret('token: sk-abcdefghijklmnop1234').label, 'token');
});

test('a word’s edge is an ASCII one: a key glued to Chinese text is found, one glued to ASCII is not a key', () => {
  assert.deepEqual(detectSecret('我的密钥是sk-abcdefghijklmnop1234').kinds, ['api_key']);
  assert.deepEqual(detectSecret('中 sk-abcdefghijklmnop1234').kinds, ['api_key']);
  assert.deepEqual(detectSecret(`AKIA${'A'.repeat(16)}中`).kinds, ['api_key']);
  assert.deepEqual(detectSecret('mysk-abcdefghijklmnop1234').kinds, []);
  assert.deepEqual(detectSecret(`AKIA${'A'.repeat(16)}x`).kinds, []);
});

test('a Chinese keyword with something after it stops live search', () => {
  for (const [text, word] of [
    ['令牌 x', '令牌'],
    ['密钥：a', '密钥'],
    ['口令 a', '口令'],
    ['用户名 a', '用户名'],
  ]) {
    assert.equal(liveSearchAllowed(text ?? ''), false, text);
    assert.equal(liveSearchAllowed(word ?? ''), true, word);
  }
});

test('a link leaves its host in the label only as a plain host name without sensitive values', () => {
  for (const [text, label] of [
    ['https://Example.COM/x 1.2.3.4', 'example.com'],
    ['https://例子.测试/x 1.2.3.4', ''],
    ['https://[notes]/p 1.2.3.4', ''],
    ['https://account\uff20example.org/p 1.2.3.4', ''],
    ['https://node-192.0.2.1-lab.example/a', ''],
  ]) {
    assert.equal(detectSecret(text ?? '').label, label, text);
  }
});

test('a value found sensitive leaves the label wherever it appears', () => {
  const found = detectSecret('password: Example42 confirm: Example42');
  assert.deepEqual(found.kinds, ['credential']);
  assert.equal(found.label, 'confirm');
});

test('a private key in a long text still counts, with no label', () => {
  const pem = '-----BEGIN PRIVATE KEY-----\nMIIabc\n-----END PRIVATE KEY-----';
  for (const text of [`${'x'.repeat(301)}\n${pem}`, `a\nb\nc\nd\ne\nf\n${pem}`]) {
    assert.deepEqual(detectSecret(text), {
      short: false,
      kinds: ['private_key'],
      strength: 'strong',
      label: '',
      fallback_kind: 'private_key',
    });
    assert.equal(detectMode(text).mode, 'secret');
    assert.equal(liveSearchAllowed(text), false);
  }
});

test('a credential keyword after a bracket stops live search', () => {
  assert.equal(liveSearchAllowed('笔记（password: x'), false);
  assert.equal(liveSearchAllowed('笔记（password'), true);
});

test('only a whole repository address is no email', () => {
  assert.deepEqual(detectSecret('git@example.org: contact').kinds, ['email']);
  assert.equal(detectMode('git@example.org: contact').mode, 'secret');
  assert.deepEqual(detectSecret('git@example.org:owner/repo').kinds, []);
  assert.equal(detectMode('git@example.org:owner/repo').mode, 'save');
});

test('the values the rules captured leave the label', () => {
  for (const [text, label] of [
    ['pwd=Example42 confirm Example42', 'confirm'],
    ['token=Example4242 https://Example4242.org/x', ''],
    ['https://example.org/sk-abcdefghijklmnop1234/private-report.pdf', 'example.org'],
    ['https://node-192.0.2.1:443/x', ''],
    ['postgres://app:S3cret@db.internal/prod 备份 S3cret', '备份'], // a connection string's password
    ['admin Example42 adminbox https://admin.example/p', 'box'], // an admin name found with a password
    ['https://docs.example.org/guide/setup?next=postgres://u:p@db/x', 'docs.example.org'], // one inside a link
    ['postgres://reader:xy@db/report note xy', 'note'], // a short password, standing as a word
    ['postgres://reader:xy@db/ readerxy', ''], // one left standing once its user name is taken out
    ['https://docs.example/?token=Demo1234&lang=en Demo1234', 'docs.example'], // a key's value in a link's query
    ['https://example.org/?token=Demo1234&api_key=Sample5678 note Sample5678', 'example.org note'], // each field
    ['https://example.org/?token=xy&lang=en note xy', 'example.org note'], // a short value in a link's query
    ['token=build#test123 build notes', 'build notes'], // & and # end a value only in a link's query
    ['https://example.org/?token=xy note xy 192.0.2.1', 'example.org note'], // a short value ending the query
    ['https://example.org/token=xy/p note xy 192.0.2.1', 'example.org note xy'], // a path is no query
    ['https://example.org/p#token=xy note xy 192.0.2.1', 'example.org note xy'], // nor is a fragment
    ['postgres://demo:ha!@db note ha!ha!ha!', 'note'], // each short value taken out uncovers the next
    ['https://example.org/?x=1#&token=xy note xy 1.2.3.4', 'example.org note xy'], // a fragment ends the query
    ['https://example.org/?api_key=Demo1234&token=(v1) note copy(v1)done', 'example.org note copy done'], // as typed
    ['[link](https://example.org/?token=Demo1234) copy Demo1234', '[link]( example.org copy'], // and without its )
    ['[link](https://example.org/?token=Demo1234). copy Demo1234', '[link]( example.org copy'], // or ).
    ['see https://example.org/?token=Demo1234, copy Demo1234 1.2.3.4', 'see example.org copy'], // or a comma
    ['https://example.org/?token=(Demo1234) note (Demo1234) 1.2.3.4', 'example.org note'], // brackets of its own
    ['**[link](https://example.org/?token=Demo1234)**. copy Demo1234', '**[link]( example.org copy'], // bold markup
    ['[link](https://example.org/?token=!!!!!!!!). copy !!!!!!!!', '[link]( example.org copy'], // marks only
    ['https://example.org/?token=\u{1F33B}Demo1)x note \u{1F33B}Demo1 1.2.3.4', 'example.org note'], // wide chars
    [`postgres://demo:abc…@db ${'x'.repeat(195)} abcd along`, 'x'.repeat(195)], // the cut's … completing a password
    [`postgres://reader:xy@db/ ${'a'.repeat(196)} xylophone`, `${'a'.repeat(196)} …`], // a cut leaving a short value
    ['postgres://reader:xy@db/report xylophone https://xy.example/', 'xylophone'], // in a host's name, not words
    ['postgres://demo:\u212aeys@db/ https://keys.example/', 'keys.example'], // a host is compared in ASCII case
    ['postgres://\u{1F33B}\u{1F33B}:pw@db/ note \u{1F33B}\u{1F33B}', 'note \u{1F33B}\u{1F33B}'], // a 2-character user
    ['账号 zhangsan 密码 Qw7#pLz2 公司 VPN zhangsan', '公司 VPN'], // a user name
    ['https://u:pw@db.example/x', ''], // a link that is a connection string leaves no host
    ['root Abc@12345 note Abc@12345', 'note'], // the password after an admin name
    ['username zhangsan Abc@1234 again Abc@1234', 'again'], // the password after a user name
    ['https://example.com/u user: zhangsan zhangsan.example', 'example.com'], // a user name beside a link
    ['账号 ab 密码 Qw7#pLz2 table', 'table'], // a name of two letters is not taken out of words
  ]) {
    assert.equal(detectSecret(text ?? '').label, label, text);
  }
});

test('a private key’s lines are no values even when a credential spans the block', () => {
  const lines = Array.from({ length: 5 }, (_, i) => `line${String(i).padStart(4, '0')}`).join('\n');
  const found = detectSecret(
    `password -----BEGIN PRIVATE KEY-----\n${lines}\n-----END PRIVATE KEY----- Abc@1234 line0001 note`,
  );
  assert.deepEqual(found.kinds, ['private_key', 'credential']);
  assert.equal(found.label, 'line0001 note');
});

test('every key name the key rule knows stops live search', () => {
  for (const text of ['access_key: abc', 'secret-key=x', 'ACCESS-KEY：a'])
    assert.equal(liveSearchAllowed(text), false, text);
});

test('an address inside a link’s host is found, and the host left out', () => {
  for (const text of ['https://node-192.0.2.1:443/x', 'https://node-192.0.2.1-lab.example/a']) {
    const { kinds, strength, label } = detectSecret(text);
    assert.deepEqual({ kinds, strength, label }, { kinds: ['ip'], strength: 'weak', label: '' }, text);
    assert.equal(detectMode(text).mode, 'secret');
  }
});

test('a key field with a prefix stops live search from its first character', () => {
  const value = 'service_token=Demo1234';
  assert.deepEqual(detectSecret(value).kinds, ['api_key']);
  assert.equal(liveSearchAllowed('service_token='), true); // no value yet
  for (let end = 'service_token='.length + 1; end <= value.length; end += 1) {
    assert.equal(liveSearchAllowed(value.slice(0, end)), false, value.slice(0, end));
  }
});

test('key fields stop live search where the key rule would find them', () => {
  for (const [text, allowed] of [
    ['https://example.org/?service_token=abc', false],
    ['https://example.org/?service_token', true],
    ['tiktoken usage', true],
    ['token abc', false],
    ['https://github.com/login/oauth', true],
  ] as const) {
    assert.equal(liveSearchAllowed(text), allowed, text);
  }
});

test('every usual admin name stops live search once a password begins', () => {
  const password = 'Ab12cd34';
  for (const name of ['root', 'admin', 'administrator', 'sa', 'ubuntu', 'postgres', 'mysql']) {
    assert.equal(detectSecret(`${name} ${password}`).strength, 'strong', name);
    for (let end = 1; end <= password.length; end += 1) {
      assert.equal(liveSearchAllowed(`${name} ${password.slice(0, end)}`), false, `${name} ${password.slice(0, end)}`);
    }
    assert.equal(liveSearchAllowed(`${name} 怎么备份`), true, name);
  }
});
