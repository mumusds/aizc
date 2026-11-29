// 用 Node 运行：node design/command-core.test.mjs
// 把 contracts/vectors 里与命令栏有关的向量逐条跑过 design/command-core.js。任何一条不符即以非零码退出。
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..');
const load = (p) => JSON.parse(readFileSync(join(root, p), 'utf8'));
const ZC = createRequire(import.meta.url)('./command-core.js');
const core = ZC.create(load('contracts/commands.json'), load('contracts/enums.json').limits);
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

let total = 0;
const failed = [];
const check = (group, name, got, want) => {
  total++;
  if (!same(got, want)) failed.push({ group, name, got, want });
};

const cm = load('contracts/vectors/command_match.json');
for (const c of cm.match) check('command_match', c.token, core.matchCommands(c.token), c.expect);
for (const c of cm.parse) {
  const g = core.parseCommand(c.input);
  check('command_parse', c.input, [g.command, g.unknown, g.rest], [c.command, c.unknown, c.rest]);
}

for (const c of load('contracts/vectors/mode_detect.json').cases) {
  const g = core.detectMode(c.input, { hasFiles: !!c.has_files, autoEncryptWeak: c.auto_encrypt_weak || 'encrypt', shortTextEnter: c.short_text_enter || 'search' });
  check('mode_detect', c.input, [g.mode, g.command, g.prompt_encrypt], [c.mode, c.command ?? null, c.prompt_encrypt ?? false]);
}

const sd = load('contracts/vectors/secret_detect.json');
for (const c of sd.detect) {
  const g = core.detectSecret(c.input);
  check('secret_detect', c.input, [g.strength, [...g.kinds].sort(), g.label, g.fallback_kind], [c.strength, [...c.kinds].sort(), c.label, c.fallback_kind]);
}
for (const c of sd.live_search) check('live_search', c.input, core.liveSearchAllowed(c.input, c.command ?? null), c.allowed);

const rp = load('contracts/vectors/reminder_parse.json');
for (const c of rp.cases) {
  const g = core.parseReminder(c.input, rp.now);
  if (c.remind_at === null) check('reminder_parse', c.input, g, null);
  else check('reminder_parse', c.input, g && [g.remind_at, g.content, g.in_past], [c.remind_at, c.content, c.in_past]);
}

const ids = core.commands.map((c) => c.id);
check('registry', 'fifteen commands', ids.length, 15);

if (failed.length) {
  for (const f of failed) console.error(`FAIL [${f.group}] ${JSON.stringify(f.name)}\n  got  ${JSON.stringify(f.got)}\n  want ${JSON.stringify(f.want)}`);
  console.error(`${failed.length} of ${total} failed`);
  process.exit(1);
}
console.log(`${total} passed`);
