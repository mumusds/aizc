// docs/39 §4 and T061: the web app's styles write no colour, font size, spacing, radius or duration of their own; they
// use the tokens of design/tokens.css, and every token they name exists. Keyboard focus shows and motion stops when the
// system asks (docs/39 §8).
import assert from 'node:assert/strict';
import path from 'node:path';
import { test } from 'node:test';
import { isDeepStrictEqual } from 'node:util';
import { brightness, cascade, last } from './contrast.testing.ts';
import { plain, type Rule, rules, rulesOf, tokenNames } from './css.testing.ts';

const withoutTokens = (value: string) => value.replace(/var\(--[\w-]+\)/g, ' ');
// Widths, offsets and mix percentages are not colours: what is left is the words.
const wordsOf = (value: string) =>
  withoutTokens(value)
    .replace(/-?(\d*\.)?\d+[a-z%]*/gi, ' ')
    .match(/[a-z][\w-]*/gi) ?? [];

const COLOURED =
  /^(color|background(-color)?|border(-(top|right|bottom|left|block|inline)(-(start|end))?)?(-color)?|outline(-color)?|box-shadow|text-shadow|fill|stroke|caret-color|accent-color|text-decoration(-color)?|column-rule(-color)?)$/;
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
  'underline', // text-decoration's line, not a colour
]);
// Letter spacing is not on the list: it is tracking in em (the wordmark's 0.08em), which the 4–64px scale cannot give.
const SCALED =
  /^((padding|margin|inset)(-[a-z-]+)?|(row-|column-)?gap|font(-size)?|border(-[a-z-]+)?-radius|text-indent)$/;
const TIMED = /^(transition|animation)(-[a-z-]+)?$/;
// Any number with a unit (px, rem, dvh, cqi …): only tokens, 0, auto and percentages are allowed here.
const OWN_LENGTH = /(^|[\s(,/-])(\d*\.)?\d+(e[+-]?\d+)?[a-z]+\b/i;
const OWN_TIME = /(^|[\s(,])(\d*\.)?\d+m?s\b/i;

function problems(sheet: Rule[]): string[] {
  const found: string[] = [];
  for (const { file, selector, declarations } of sheet) {
    for (const { property, value } of declarations) {
      const where = `${file} ${selector} { ${property}: ${value} }`;
      const custom = property.startsWith('--'); // a custom property may carry any of these: it is checked for all
      if (COLOURED.test(property) || custom) {
        if (/#[0-9a-f]{3,8}\b/i.test(value)) found.push(`hex colour: ${where}`);
        if (/\b(rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/i.test(value)) found.push(`colour function: ${where}`);
        for (const word of wordsOf(value))
          if (!COLOURLESS.has(word.toLowerCase())) found.push(`colour name ${word}: ${where}`);
      }
      if ((SCALED.test(property) || custom) && OWN_LENGTH.test(withoutTokens(value))) found.push(`length: ${where}`);
      if ((TIMED.test(property) || custom) && OWN_TIME.test(withoutTokens(value))) found.push(`duration: ${where}`);
    }
  }
  return found;
}

test('colours, font sizes, spacing, radii and durations come only from the tokens', () => {
  assert.deepEqual(problems(rules), []);
});

test('the check sees through custom properties, logical properties and a last declaration without its semicolon', () => {
  const sample = (css: string) => problems(rulesOf(css, 'sample.css'));
  for (const css of [
    '.a { --local-gap: 13px; gap: var(--local-gap); }',
    '.a { padding-inline-start: 13px; }',
    '.a { margin-block: 2px 0 }',
    '.a { padding: 13px }',
    '@media (max-width: 760px) { .a { font-size: 11px } }',
    '.a { border-start-start-radius: 7px; }',
    '.a { --tint: rgb(0 0 0 / 0.5); }',
    '.a { color: black; }',
    '.a { border-left: 3px solid #1f3a6e; }',
    '.a { transition: opacity 120ms; }',
    '.a { --pause: 0.2s; }',
    '.field { padding: 2dvh; }',
    '.field { margin: 1cqi 0; }',
  ]) {
    assert.notDeepEqual(sample(css), [], css);
  }
  // Nested rules are read too, each with its own declarations, and an at-rule inside a rule applies to it.
  assert.notDeepEqual(sample('.card { color: var(--text); &:hover { padding: 13px } }'), []);
  assert.notDeepEqual(sample('.card { padding: 13px; &:hover { color: var(--text) } }'), []);
  assert.notDeepEqual(sample('.card { @media (max-width: 760px) { margin: 3px } }'), []);
  assert.deepEqual(
    rulesOf('.card { color: var(--text); .title, &:hover { gap: var(--s-2) } }').map((r) => r.selector),
    ['.card .title, .card:hover', '.card'],
  );
  for (const css of [
    '.a { color: var(--text-3); gap: var(--s-2) }',
    '.a { padding: 0 var(--s-3); gap: var(--s-2); font: var(--fs-md) / var(--lh-ui) var(--font-sans) }',
    '.a { border: 1px solid var(--line); border-radius: 50%; margin: 0 auto; }',
    '.a { --mode: var(--mode-save); box-shadow: 0 0 0 3px color-mix(in srgb, var(--mode) 24%, transparent); }',
    '.a { transition: border-color var(--dur-fast) var(--ease); }',
  ]) {
    assert.deepEqual(sample(css), [], css);
  }
});

test('a brace left open or closed twice stops the check, with the file, instead of a sheet read in part', () => {
  assert.throws(() => rulesOf('.field { color: var(--text);', 'open.css'), /open\.css: 1 block\(s\) never closed/);
  assert.throws(() => rulesOf('.a { gap: 0 } }', 'twice.css'), /twice\.css: a brace at \d+ closes nothing/);
  assert.throws(() => rulesOf(".a { content: '}", 'quote.css'), /quote\.css: a string opened/);
});

test('every token a style names exists in design/tokens.css or is defined by the styles themselves', () => {
  const local = new Set(
    rules.flatMap(({ declarations }) => declarations.map(({ property }) => property).filter((p) => p.startsWith('--'))),
  );
  for (const { file, selector, declarations } of rules) {
    for (const { value } of declarations) {
      for (const [, name] of value.matchAll(/var\(--([\w-]+)/g)) {
        assert.ok(tokenNames.has(name ?? '') || local.has(`--${name}`), `${file} ${selector} names --${name}`);
      }
    }
  }
});

test('keyboard focus is visible everywhere, and motion stops when the system asks for less', () => {
  const ui = rules.filter(({ file }) => file === path.join('ui', 'ui.css'));
  const focus = ui.find(({ selector, context }) => selector === ':focus-visible' && context === '');
  assert.deepEqual(plain(focus?.declarations), [
    { property: 'outline', value: '2px solid var(--focus)' },
    { property: 'outline-offset', value: '2px' },
  ]);
  const calm = ui.find(({ context }) => context === '@media (prefers-reduced-motion: reduce)');
  assert.ok(calm);
  assert.match(calm.selector.replace(/\s+/g, ' '), /^\*, \*::before, \*::after$/);
  assert.deepEqual(plain(calm.declarations), [
    { property: 'transition', value: 'none !important' },
    { property: 'animation', value: 'none !important' },
  ]);
  // One field may drop its own ring: the command bar's, whose whole bar shows the focus in the mode's colour, and
  // draws the common ring where forced colours take the glow and the border colour away.
  const shownByBar =
    rules.some(
      ({ selector, context, declarations }) =>
        selector === '.cmd:focus-within' &&
        context === '' &&
        declarations.some(({ property, value }) => property === 'border-color' && value === 'var(--mode)') &&
        declarations.some(({ property, value }) => property === 'box-shadow' && value.includes('var(--mode)')),
    ) &&
    rules.some(
      ({ selector, context, declarations }) =>
        selector === '.cmd:focus-within' &&
        context === '@media (forced-colors: active)' &&
        isDeepStrictEqual(plain(declarations), plain(focus?.declarations)),
    );
  for (const { file, selector, declarations } of rules) {
    for (const { property, value } of declarations) {
      if (/^outline(-style|-width)?$/.test(property) && /^(none|0)\b/.test(value)) {
        assert.ok(
          selector === '.cmd__input:focus-visible' && shownByBar,
          `${file} ${selector} hides the focus outline`,
        );
      }
    }
  }
});

test('a button answers the pointer: the plain one changes its background, the primary one brightens (as in the prototype)', () => {
  const entries = cascade(rules).filter(({ context }) => context === '');
  const of = (selector: string) => entries.find((entry) => entry.selector === selector);
  const background = (selector: string) => {
    const entry = of(selector);
    return entry && last(entry, 'background', 'background-color');
  };
  assert.ok(of('.btn:hover'), '.btn has no hover state');
  assert.notEqual(background('.btn:hover'), background('.btn'), '.btn looks the same under the pointer');
  const filter = (selector: string) => {
    const entry = of(selector);
    return entry && last(entry, 'filter');
  };
  // The prototype's own factor: brighter, and only so much (the contrast check reads the colours with it applied).
  assert.equal(brightness(filter('.btn--primary:hover')), 1.08, 'the primary button brightens as the prototype does');
  assert.equal(brightness(filter('.btn--primary')), 1);
  assert.equal(brightness('brightness(1)'), 1); // no change is no answer
  assert.equal(brightness('brightness(108%) contrast(1.1)'), 1.08);
});

test('a name that is one long word breaks inside the box that shows it: the notes, the notices, a dialog title', () => {
  const breaks = (selector: string) =>
    rules.some(
      ({ selector: group, context, declarations }) =>
        context === '' &&
        group.split(',').some((each) => each.trim() === selector) &&
        declarations.some(({ property, value }) => property === 'overflow-wrap' && value === 'anywhere'),
    );
  assert.ok(breaks('.note'), 'the notes above the models table');
  assert.ok(breaks('.toast > span'), "a notice's text");
  assert.ok(breaks('.dialog__title'), "a dialog's title (the test dialog names the entry)");
  assert.ok(breaks('.row__foot .tag__name'), "a receipt's tag, whole (ADR-044): not cut short with an ellipsis");
  assert.ok(
    rules.some(
      ({ selector, context, declarations }) =>
        context === '' &&
        selector === '.row__foot .tag' &&
        declarations.some(({ property, value }) => property === 'white-space' && value === 'normal'),
    ),
    "a receipt's tag may take more than one line",
  );
  assert.ok(
    rules.some(
      ({ selector, context, declarations }) =>
        context === '' &&
        selector === '.row__foot .tag__name' &&
        declarations.some(({ property, value }) => property === 'white-space' && value === 'break-spaces'),
    ),
    "a receipt's tag keeps its spaces, at a line's end too: 'A B' and 'A  B' are two tags (pipeline.tag_key)",
  );
  // Each is a flex item (of the toast, of the dialog's head): it may shrink below its longest word only with no
  // minimum width.
  for (const item of ['.toast > span', '.dialog__title'])
    assert.ok(
      rules.some(
        ({ selector, context, declarations }) =>
          context === '' &&
          selector === item &&
          declarations.some(({ property, value }) => property === 'min-width' && value === '0'),
      ),
      item,
    );
});
