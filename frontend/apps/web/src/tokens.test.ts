// T061, docs/39 §2 and §4: the web app uses design/tokens.css itself, not a copy with values of its own (the extension
// ships the same file, extension/test), and what it defines is contracts/design-tokens.json. Contrast: contrast.test.ts.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { ROOT, TOKENS, tokenBlocks } from './css.testing.ts';

const read = (file: string) => readFileSync(path.join(ROOT, file), 'utf8');
const json = JSON.parse(read('contracts/design-tokens.json')) as {
  constants: Record<string, string>;
  themes: Record<'light' | 'dark', Record<string, string>>;
  aliases: Record<string, string>;
};

const { light, darkBySystem, darkByChoice } = tokenBlocks;

test('the web app imports design/tokens.css itself', () => {
  const entry = read('frontend/apps/web/src/main.tsx');
  const imports = [...entry.matchAll(/^import '([^']+\.css)';$/gm)].map((match) => match[1] ?? '');
  const resolved = imports.map((specifier) =>
    path.relative(ROOT, path.resolve(ROOT, 'frontend/apps/web/src', specifier)),
  );
  assert.equal(resolved[0], TOKENS, 'the tokens come first, before any component style');
});

test('the tokens are those of contracts/design-tokens.json, in both themes, chosen or by the system', () => {
  for (const [name, value] of Object.entries(json.constants)) assert.equal(light[name], value, name);
  for (const [name, value] of Object.entries(json.themes.light)) assert.equal(light[name], value, name);
  for (const [name, value] of Object.entries(json.themes.dark)) {
    assert.equal(darkByChoice[name], value, name);
    assert.equal(darkBySystem[name], value, name);
  }
  for (const [alias, hue] of Object.entries(json.aliases)) {
    assert.equal(light[alias], `var(--hue-${hue})`, alias);
    assert.equal(light[`${alias}-soft`], `var(--hue-${hue}-soft)`, alias);
  }
});
