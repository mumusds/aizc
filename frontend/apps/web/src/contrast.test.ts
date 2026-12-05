// T061: both themes pass AA (WCAG 2): every colour pair the web app's styles put text on, worked out from the
// styles themselves after the cascade; the focus ring; and the border an empty input is found by (1.4.11).
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readFileSync } from 'node:fs';
import { colourOf, contrast, failures, pairsOf, type Rgba, type Theme, unbounded } from './contrast.testing.ts';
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

const hex = (colour: Rgba | null) =>
  colour &&
  `#${[colour.r, colour.g, colour.b].map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')}/${colour.a.toFixed(2)}`.toUpperCase();

test('colours are worked out as the browser would: tokens, light-dark() by theme, color-mix() in sRGB with its opacity', () => {
  const light = THEMES.light as Theme;
  const dark = THEMES.dark as Theme;
  assert.equal(hex(colourOf('var(--text)', light, {})), `${tokenBlocks.light.text}/1.00`.toUpperCase());
  assert.equal(
    hex(colourOf('var(--mode)', light, { mode: 'var(--mode-save)' })),
    `${tokenBlocks.light['hue-cyan']}/1.00`.toUpperCase(),
  );
  assert.equal(
    hex(colourOf('light-dark(var(--text), var(--bg))', dark, {})),
    `${tokenBlocks.darkByChoice.bg}/1.00`.toUpperCase(),
  );
  assert.equal(hex(colourOf('color-mix(in srgb, #000000 25%, #ffffff)', light, {})), '#BFBFBF/1.00');
  assert.equal(hex(colourOf('color-mix(in srgb, #000000, #ffffff 25%)', light, {})), '#404040/1.00');
  assert.equal(hex(colourOf('color-mix(in srgb, #ffffff 30%, transparent)', light, {})), '#FFFFFF/0.30');
  assert.equal(hex(colourOf('color-mix(in srgb, #ffffff 1%, #ffffff 1%)', light, {})), '#FFFFFF/0.02'); // weights under 100%
  assert.equal(hex(colourOf('light-dark(var(--text), transparent)', dark, {})), '#000000/0.00');
  assert.equal(colourOf('rgb(0 0 0)', light, {}), null);
  assert.equal(colourOf('var(--nowhere)', light, {}), null);
});

test('the check fails what a reader could not read', () => {
  for (const css of [
    '.btn--primary { background: var(--accent); color: var(--accent); }', // the text vanishes
    '.a { color: var(--bg-hover); }', // on its own surface
    '.btn { color: var(--line); } .btn:hover { background: var(--bg-hover); }',
    '[data-mode="x"] { --m: var(--bg); --ms: var(--bg-raised); } .label { color: var(--m); background: var(--ms); }',
    '.a { outline: 2px solid var(--line); }',
    '.toast { background: var(--text); color: var(--bg); } .toast .btn:focus-visible { outline: 2px solid var(--text); }', // ring on the toast
    'body { color: var(--text); } .input { border: 1px solid var(--text-3); background: var(--text); }', // inherited text
    '.input { border: 1px solid var(--line-strong); background: var(--bg-raised); }', // an empty input fades away
    // A later rule for the same selector, a group, a modifier: the cascade decides.
    '.btn--primary { background: var(--accent); color: var(--accent-contrast); } .btn--primary { color: var(--accent); }',
    '.btn--primary, .btn--primary:hover { background: var(--accent); color: var(--accent-contrast); } .btn--primary:hover { color: var(--accent); }',
    '.btn--primary { background: var(--accent); color: var(--accent-contrast); } .btn--primary:hover { color: light-dark(var(--accent), var(--accent)); }',
    '.a { color: color-mix(in srgb, var(--text) 30%, transparent); }', // see-through text cannot be judged
    '.btn--primary { color: color-mix(in srgb, var(--accent-contrast) 1%, var(--accent-contrast) 1%); background: var(--accent); }',
    '.btn--primary { background: var(--accent); color: var(--accent-contrast); } .btn.btn--primary { color: var(--accent); }',
    '.field__help { color: var(--text); background: light-dark(var(--text), transparent); }', // 1:1 in the light theme
    ".input { border: 1px solid var(--text-3); } .input[aria-invalid='true'] { border: var(--danger); }", // style reset to none
    '.field { background: transparent; } .field > label { color: var(--brand-on); background: transparent; }', // page shows through
    '.input { border: 1px solid var(--text-3); background: currentColor; }', // text on itself
    '.input { border: 1px solid var(--text-3); } .field .input { border: none; }', // reached through its container
    '.btn--primary, .btn--primary:hover { background: var(--accent); color: var(--accent-contrast); } .btn--primary:hover { filter: brightness(10.8); }',
    '.side { background: var(--brand); color: var(--brand-on); } .side + .note { color: var(--brand-on); }', // a sibling holds nothing
    '.field { color: var(--bg); background: var(--text); } .field > label { background: currentColor; }', // inherited, on itself
    '.ghost { color: var(--text-3); background: transparent; filter: brightness(1.08); }', // brighter text, page unchanged
    '.x { color: var(--accent-contrast); background: var(--hue-blue); filter: brightness(1.4); }', // its background brightens too
    '.btn { color: var(--text); } .btn--primary { color: var(--bg); background: var(--text); } .btn--primary:hover { background: var(--bg); }', // the winning colour
    '.btn:hover { background: var(--bg-hover); } .btn--primary { background: var(--accent); color: var(--accent-contrast); } .btn--primary:hover { filter: brightness(1.08); }', // the more specific hover wins, though earlier
    '.side { background: var(--brand); color: var(--brand-on); } .side ~ .note { color: var(--brand-on); }',
    '.a { color: rgb(0 0 0); }', // nor a colour the check cannot work out
    '.a { color: var(--nowhere); }',
    '.side { background: var(--brand); color: var(--brand-on); } .side .note { color: color-mix(in srgb, var(--brand-on) 10%, var(--brand)); }',
    '.btn { color: var(--text); background: var(--bg-raised); } .toast { color: var(--text); background: var(--text); } .toast .btn { color: inherit; background: transparent; }',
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

test('in an @media rule the cascade still decides: what is written outside it applies in its order, before or after', () => {
  const failing = (css: string) =>
    check(rulesOf(css, 'sample.css')).filter((failure) => failure.includes('.panel .label'));
  // Each .panel passes on its own; only the label, on what really is under it in the query, can fail.
  const query = (inside: string) => `@media (max-width: 760px) { ${inside} }`;
  const cases: [string, number][] = [
    // overridden in the query: the page shows through, and the label's --bg text is on --bg
    [
      `.panel { background: var(--text); color: var(--bg); } ${query('.panel { background: transparent; } .panel .label { color: var(--bg); }')}`,
      2,
    ],
    // written after the query: the later --text background wins there too, under the label's --text
    [
      `${query('.panel { background: var(--bg); } .panel .label { color: var(--text); }')} .panel { background: var(--text); color: var(--bg); }`,
      2,
    ],
    // written before: the query's --bg background wins, and --text on it reads
    [
      `.panel { background: var(--text); color: var(--bg); } ${query('.panel { background: var(--bg); color: var(--text); } .panel .label { color: var(--text); }')}`,
      0,
    ],
  ];
  for (const [css, count] of cases) {
    assert.equal(new Set(failing(css).map((f) => f.split(':')[0])).size, count, css); // one per theme
  }
});

test('specificity follows CSS: :where() adds nothing', () => {
  const css =
    '.btn:hover { color: var(--text); background: var(--bg); } .btn:where(:focus) { color: var(--bg); background: var(--text); } .btn:hover:where(:focus) { background: var(--text); }';
  assert.notDeepEqual(sample(css), [], 'the :hover text wins over the later :where(:focus) one, onto --text');
  assert.notDeepEqual(
    sample(css.replaceAll(':where(:focus)', ':where(:not(:disabled))')),
    [],
    'nested parentheses too',
  );
  const quoted =
    '.btn:where([aria-label*="("]):hover { color: var(--bg); background: var(--bg); } .btn { color: var(--text); }';
  assert.equal(sample(quoted).length, 2, 'a parenthesis in a quoted value is text: :hover still counts, --bg on --bg');
  const escaped =
    '.btn:where([data-x=a\\(b]):hover { color: var(--bg); background: var(--bg); } .btn { color: var(--text); }';
  assert.equal(sample(escaped).length, 2, 'an escaped one too');
});

test('a rule nested in another keeps its place: the later declaration wins, whichever is inside', () => {
  const narrow = (css: string) => check(rulesOf(css, 'sample.css')).filter((f) => f.includes('in @media'));
  const later = '.btn { background: var(--bg); color: var(--text); @media (max-width: 760px) { color: var(--bg); } }';
  const earlier = '.btn { background: var(--bg); @media (max-width: 760px) { color: var(--bg); } color: var(--text); }';
  assert.equal(narrow(later).length, 2, 'the query, written after, gives --bg on --bg in both themes');
  assert.deepEqual(narrow(earlier), [], 'the outer --text, written after the query, wins there');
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
    ".input { border: 1px solid var(--text-3); } .input[aria-invalid='true'] { border-color: var(--danger); }",
    '.tag { background: var(--bg-sunken); } .tag--on { color: var(--accent); background: transparent; }',
    '.toast { background: var(--text); color: var(--bg); } .toast .btn { color: inherit; } .toast .btn:focus-visible { outline: 2px solid currentColor; }',
    '.toast { color: var(--bg); background: var(--text); } .toast .wrap { color: inherit; background: transparent; } .toast .wrap .label { color: inherit; background: transparent; }',
    '.a { background: var(--text); color: var(--bg); } .a .b { background: var(--bg); color: var(--text); } .a .b .c { color: var(--text-2); }', // the nearest container
    '.btn { color: var(--text); background: var(--bg-raised); } .toast { color: var(--bg); background: var(--text); } .toast .btn { color: inherit; background: transparent; }',
    '.btn--primary, .btn--primary:hover { background: var(--accent); color: var(--accent-contrast); } .btn--primary:hover { filter: brightness(1.08); }',
  ]) {
    assert.deepEqual(sample(css), [], css);
  }
});

test('a switch, on or off, stands 3:1 from its thumb and from the panel it sits on, in both themes (1.4.11)', () => {
  const ui = readFileSync(new URL('./ui/ui.css', import.meta.url), 'utf8');
  const background = (selector: string) => {
    const block =
      new RegExp(`(?:^|\\n)${selector.replace(/[.:]/g, (c) => `\\${c}`)} \\{([^}]*)\\}`).exec(ui)?.[1] ?? '';
    return /background: ([^;]+);/.exec(block)?.[1] ?? '';
  };
  const [off, thumb, on] = ['.switch', '.switch::after', '.switch.is-on'].map(background);
  assert.ok(off && thumb && on, `${off}, ${thumb}, ${on}`);
  const failing: string[] = [];
  for (const [name, theme] of Object.entries(THEMES)) {
    const colour = (value: string) => colourOf(value, theme, {}) as Rgba;
    for (const [state, track] of [
      ['off', off],
      ['on', on],
    ] as const) {
      for (const [against, value] of [
        ['thumb', thumb],
        ['panel', 'var(--bg-raised)'],
      ] as const) {
        const ratio = contrast(colour(track), colour(value));
        if (ratio < 3) failing.push(`${name}: ${state} ${track} on ${against} ${value} is ${ratio.toFixed(2)}:1`);
      }
    }
  }
  assert.deepEqual(failing, []);
});

test('under forced colours a switch is drawn by lines, its track and its thumb, so where the thumb sits still shows', () => {
  const forced = rules.filter(
    ({ file, context }) => file.endsWith('ui.css') && context === '@media (forced-colors: active)',
  );
  const lined = (selector: string) =>
    forced.some(
      ({ selector: group, declarations }) =>
        group.split(',').some((each) => each.trim() === selector) &&
        declarations.some(({ property, value }) => property === 'border' && /^1px solid$/.test(value.trim())),
    );
  assert.ok(lined('.switch'), 'the track');
  assert.ok(lined('.switch::after'), 'the thumb');
});
