// T061, docs/39 §2 and §4: the web app uses design/tokens.css itself, not a copy with values of its own (the extension
// ships the same file, extension/test); what it defines is contracts/design-tokens.json; and each colour pair the
// components put text on passes AA in both themes.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('../../../../', import.meta.url));
const read = (file: string) => readFileSync(path.join(ROOT, file), 'utf8');
const TOKENS = 'design/tokens.css';
const css = read(TOKENS);
const json = JSON.parse(read('contracts/design-tokens.json')) as {
  constants: Record<string, string>;
  themes: Record<'light' | 'dark', Record<string, string>>;
  aliases: Record<string, string>;
};

const declarations = (block: string) =>
  Object.fromEntries([...block.matchAll(/--([\w-]+):\s*([^;]+);/g)].map((match) => [match[1], match[2]?.trim()]));
const block = (start: string, end: string) => {
  const from = css.indexOf(start);
  assert.ok(from >= 0, `${TOKENS} has no ${start}`);
  return css.slice(from + start.length, css.indexOf(end, from + start.length));
};
const light = declarations(block(':root {', '\n}'));
const darkBySystem = declarations(block(':root:not([data-theme="light"]) {', '\n  }'));
const darkByChoice = declarations(block(':root[data-theme="dark"] {', '\n}'));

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

// WCAG 2 relative luminance and contrast ratio.
const luminance = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const channel = parseInt(hex.slice(at, at + 2), 16) / 255;
    return channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a: string, b: string) => {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (high + 0.05) / (low + 0.05);
};

// [text, background, minimum]: every pair ui.css and shell.css put text on (AA: 4.5 for text, 3 for the focus ring),
// and each mode, type and state colour on its own soft background (mode label, type mark, status).
const PAIRS: [string, string, number][] = [
  ['text', 'bg', 4.5],
  ['text-2', 'bg', 4.5],
  ['text', 'bg-raised', 4.5],
  ['text', 'bg-hover', 4.5],
  ['text', 'bg-sunken', 4.5],
  ['text-2', 'bg-sunken', 4.5], // status bar, tag, language switcher
  ['accent-contrast', 'accent', 4.5], // primary button
  ['accent', 'bg', 4.5], // chosen tag
  ['danger', 'bg', 4.5], // a field's error
  ['danger', 'bg-raised', 4.5], // danger button
  ['focus', 'bg', 3],
  ['focus', 'bg-raised', 3],
  ...Object.keys(json.aliases).map((alias): [string, string, number] => [alias, `${alias}-soft`, 4.5]),
];

test('every pair the components put text on passes AA in both themes', () => {
  for (const [theme, values] of [
    ['light', light],
    ['dark', { ...light, ...darkByChoice }],
  ] as const) {
    const colour = (name: string): string => {
      const value = values[name] ?? '';
      const alias = /^var\(--([\w-]+)\)$/.exec(value);
      return alias ? colour(alias[1] ?? '') : value;
    };
    for (const [text, background, minimum] of PAIRS) {
      const ratio = contrast(colour(text), colour(background));
      assert.ok(ratio >= minimum, `${theme}: ${text} on ${background} is ${ratio.toFixed(2)}:1`);
    }
  }
});
