// T061: both themes pass AA (WCAG 2): every colour pair the web app's styles put text on, worked out from the
// styles themselves after the cascade; the focus ring; and the border an empty input is found by (1.4.11).
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { colourOf, failures, pairsOf, type Theme, unbounded } from './contrast.testing.ts';
import { rules, rulesOf, tokenBlocks } from './css.testing.ts';

const THEMES: Record<string, Theme> = {
  light: { dark: false, tokens: tokenBlocks.light },
  dark: { dark: true, tokens: { ...tokenBlocks.light, ...tokenBlocks.darkByChoice } },
};
const check = (sheet: typeof rules) => failures(pairsOf(sheet), THEMES, sheet);
const sample = (css: string) => {
  const sheet = rulesOf(css, 'sample.css');
  return [...check(sheet), ...unbounded(sheet)];
};

test('every colour pair the styles put text on passes AA in both themes, and so do the focus ring and input borders', () => {
  const pairs = pairsOf(rules);
  assert.ok(pairs.length > 40, `only ${pairs.length} pairs found`);
  assert.deepEqual(check(rules), []);
  assert.deepEqual(unbounded(rules), []);
});

test('colours are worked out as the browser would: tokens, light-dark() by theme, color-mix() in sRGB', () => {
  const light = THEMES.light as Theme;
  const dark = THEMES.dark as Theme;
  assert.equal(colourOf('var(--text)', light, {}), tokenBlocks.light.text?.toUpperCase());
  assert.equal(
    colourOf('var(--mode)', light, { mode: 'var(--mode-save)' }),
    tokenBlocks.light['hue-cyan']?.toUpperCase(),
  );
  assert.equal(colourOf('light-dark(var(--text), var(--bg))', dark, {}), tokenBlocks.darkByChoice.bg?.toUpperCase());
  assert.equal(colourOf('color-mix(in srgb, #000000 25%, #FFFFFF)', light, {}), '#BFBFBF');
  assert.equal(colourOf('color-mix(in srgb, #000000, #FFFFFF 25%)', light, {}), '#404040');
  assert.equal(colourOf('color-mix(in srgb, var(--text) 50%, transparent)', light, {}), 'translucent');
  assert.equal(colourOf('rgb(0 0 0)', light, {}), 'unknown');
  assert.equal(colourOf('var(--nowhere)', light, {}), 'unknown');
});

test('the check fails what a reader could not read', () => {
  for (const css of [
    '.btn--primary { background: var(--accent); color: var(--accent); }', // the text vanishes
    '.a { color: var(--bg-hover); }', // on its own surface
    '.btn { color: var(--line); } .btn:hover { background: var(--bg-hover); }',
    '[data-mode="x"] { --m: var(--bg); --ms: var(--bg-raised); } .label { color: var(--m); background: var(--ms); }',
    '.a { outline: 2px solid var(--line); }',
    'body { color: var(--text); } .input { border: 1px solid var(--text-3); background: var(--text); }', // inherited text
    '.input { border: 1px solid var(--line-strong); background: var(--bg-raised); }', // an empty input fades away
    // A later rule for the same selector, a group, a modifier: the cascade decides.
    '.btn--primary { background: var(--accent); color: var(--accent-contrast); } .btn--primary { color: var(--accent); }',
    '.btn--primary, .btn--primary:hover { background: var(--accent); color: var(--accent-contrast); } .btn--primary:hover { color: var(--accent); }',
    '.btn--primary { background: var(--accent); color: var(--accent-contrast); } .btn--primary:hover { color: light-dark(var(--accent), var(--accent)); }',
    '.a { color: color-mix(in srgb, var(--text) 30%, transparent); }', // see-through text cannot be judged
    '.a { color: rgb(0 0 0); }', // nor a colour the check cannot work out
    '.a { color: var(--nowhere); }',
    '.side { background: var(--brand); } .side .note { color: color-mix(in srgb, var(--brand-on) 10%, var(--brand)); }',
    // Borders an empty input is found by.
    '.input { border: 0 solid var(--text-3); }',
    '.input { border: none; }',
    '.input { border: 1px solid var(--text-3); } .input:hover { border-width: 0; }',
    ".input { border: 1px solid var(--text-3); } .input[aria-invalid='true'] { border: 1px none var(--danger); }",
    '.input { background: var(--bg-raised); }',
  ]) {
    assert.notDeepEqual(sample(css), [], css);
  }
});

test('the check passes what a reader can read', () => {
  for (const css of [
    '.btn--primary { background: var(--accent); color: var(--accent-contrast); }',
    '.mark { --c: var(--hue-slate); --cs: var(--hue-slate-soft); color: var(--c); background: var(--cs); }',
    '.a { color: var(--text-2); background: transparent; }',
    '.a { color: light-dark(var(--text), var(--text)); }',
    '.a { color: color-mix(in srgb, var(--text) 90%, var(--text-2)); }',
    '.input { border: 1px solid var(--text-3); } .input:hover { border-color: var(--text-2); }',
    '.side { background: var(--brand); color: var(--brand-on); } .side .note { color: color-mix(in srgb, var(--brand-on) 70%, var(--brand)); }',
  ]) {
    assert.deepEqual(sample(css), [], css);
  }
});
