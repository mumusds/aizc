// docs/39 §4 and T061: the web app's styles write no colour, font size, spacing, radius or duration of their own; they
// use the tokens of design/tokens.css, and every token they name exists. Keyboard focus shows and motion stops when the
// system asks (docs/39 §8).
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('../../../../', import.meta.url));
const SOURCE = path.join(ROOT, 'frontend/apps/web/src');
const sheets = readdirSync(SOURCE, { recursive: true, encoding: 'utf8' })
  .filter((file) => file.endsWith('.css'))
  .map((file) => ({ file, css: readFileSync(path.join(SOURCE, file), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '') }));
const tokens = new Set(
  [...readFileSync(path.join(ROOT, 'design/tokens.css'), 'utf8').matchAll(/--([\w-]+):/g)].map((m) => m[1]),
);

const declarationsOf = (css: string) =>
  [...css.matchAll(/([\w-]+)\s*:\s*([^;{}]+);/g)].map((m) => ({ property: m[1] ?? '', value: (m[2] ?? '').trim() }));
const withoutTokens = (value: string) => value.replace(/var\(--[\w-]+\)/g, ' ');
// Widths, offsets and mix percentages are not colours: what is left is the words.
const wordsOf = (value: string) =>
  withoutTokens(value)
    .replace(/-?(\d*\.)?\d+[a-z%]*/gi, ' ')
    .match(/[a-z][\w-]*/gi) ?? [];

const COLOURED =
  /^(color|background(-color)?|border(-(top|right|bottom|left))?(-color)?|outline(-color)?|box-shadow|fill|stroke|caret-color|accent-color|text-decoration-color)$/;
// What may stand in a coloured property besides tokens: no colour of its own, only keywords, widths and mixes of tokens.
const COLOURLESS = new Set([
  'transparent',
  'currentcolor',
  'inherit',
  'none',
  'solid',
  'dashed',
  'dotted',
  'inset',
  'color-mix',
  'light-dark',
  'in',
  'srgb',
]);
const SCALED =
  /^(font(-size)?|padding(-(top|right|bottom|left|inline|block))?|margin(-(top|right|bottom|left|inline|block))?|gap|row-gap|column-gap|border(-(top|bottom)-(left|right))?-radius)$/;
const TIMED = /^(transition|animation)(-duration|-delay)?$/;

test('colours come only from the tokens', () => {
  for (const { file, css } of sheets) {
    assert.doesNotMatch(css, /#[0-9a-f]{3,8}\b/i, `${file} writes a colour in hex`);
    for (const { property, value } of declarationsOf(css)) {
      if (!COLOURED.test(property) && !property.startsWith('--')) continue; // a custom property may carry a colour
      assert.doesNotMatch(value, /\b(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/i, `${file}: ${property}: ${value}`);
      for (const word of wordsOf(value))
        assert.ok(COLOURLESS.has(word.toLowerCase()), `${file}: ${property}: ${value} names the colour ${word}`);
    }
  }
});

test('font sizes, spacing, radii and durations come only from the tokens', () => {
  for (const { file, css } of sheets) {
    for (const { property, value } of declarationsOf(css)) {
      const own = withoutTokens(value);
      if (SCALED.test(property)) {
        // 0, auto and percentages are not sizes of their own; a font shorthand keeps its family and weight.
        assert.doesNotMatch(
          own,
          /(^|[\s(-])(0?\.\d+|[1-9]\d*(\.\d+)?)(px|rem|em|pt|vh|vw)\b/,
          `${file}: ${property}: ${value}`,
        );
      }
      if (TIMED.test(property)) assert.doesNotMatch(own, /\d(ms|s)\b/, `${file}: ${property}: ${value}`);
    }
  }
});

test('every token a style names exists in design/tokens.css or is defined by the styles themselves', () => {
  const local = new Set(sheets.flatMap(({ css }) => [...css.matchAll(/(?<![\w-])--([\w-]+)\s*:/g)].map((m) => m[1])));
  for (const { file, css } of sheets) {
    for (const [, name] of css.matchAll(/var\(--([\w-]+)/g)) {
      assert.ok(tokens.has(name) || local.has(name), `${file} names --${name}, which no one defines`);
    }
  }
});

test('keyboard focus is visible everywhere, and motion stops when the system asks for less', () => {
  const ui = sheets.find(({ file }) => file === path.join('ui', 'ui.css'))?.css ?? '';
  assert.match(ui, /:focus-visible\s*\{\s*outline:\s*2px solid var\(--focus\);/);
  assert.match(
    ui,
    /@media \(prefers-reduced-motion: reduce\)\s*\{\s*\*,\s*\*::before,\s*\*::after\s*\{\s*transition: none !important;\s*animation: none !important;/,
  );
  for (const { file, css } of sheets) {
    assert.doesNotMatch(css, /outline(-style|-width)?:\s*(none|0)\b/, `${file} hides the focus outline`);
  }
});
