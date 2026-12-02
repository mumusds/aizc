// T061, docs/39 §2 and §4: the web app uses design/tokens.css itself, not a copy with values of its own (the extension
// ships the same file, extension/test); what it defines is contracts/design-tokens.json; and each colour pair the
// styles put text on, read from the styles themselves, passes AA in both themes.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { type Rule, rules, rulesOf } from './css.testing.ts';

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

const SURFACES = ['bg', 'bg-raised', 'bg-sunken', 'bg-hover'].map((name) => `var(--${name})`);
const THEMES = { light, dark: { ...light, ...darkByChoice } };

interface Pair {
  where: string;
  text: string;
  background: string;
  minimum: number;
  locals: Record<string, string>; // the custom properties in force: --mode on a mode label, --c on a type mark
}

const one = (value: string | undefined) => (value && /^var\(--[\w-]+\)$/.test(value) ? value : undefined);
const localsIn = (value: string) =>
  [...value.matchAll(/var\(--([\w-]+)\)/g)].map((m) => m[1] ?? '').filter((n) => !(n in light));
const own = (rule: Rule) =>
  Object.fromEntries(
    rule.declarations.filter((d) => d.property.startsWith('--')).map((d) => [d.property.slice(2), d.value]),
  );
const get = (rule: Rule, ...properties: string[]) =>
  rule.declarations.findLast((d) => properties.includes(d.property))?.value;

/**
 * The colour pairs a set of rules puts text on: a rule's text colour on its own background; a text colour with no
 * background of its own on every surface it may sit on; a background with no text colour of its own under the text
 * colour of the rule it modifies (.btn:hover under .btn), or under the page's text colour when nothing gives one (an
 * input inherits it); the focus ring, and an input's border, at 3:1 on every surface. A custom property is taken
 * from each rule that defines the ones the pair names (each [data-mode] for the mode label, each .mark--* for a mark).
 */
function pairsOf(sheet: Rule[]): Pair[] {
  const found: Pair[] = [];
  for (const rule of sheet) {
    const where = `${rule.file} ${rule.selector}`;
    const text = one(get(rule, 'color'));
    const background = one(get(rule, 'background-color', 'background'));
    const outline = /var\(--[\w-]+\)/.exec(get(rule, 'outline', 'outline-color') ?? '')?.[0];
    const candidates: [string, string, number][] = [];
    // The rules this one modifies (.btn for .btn:hover and .btn--primary:hover, .btn--primary for the latter too).
    const bases = sheet.filter((base) =>
      rule.selector
        .split(',')
        .some((part) =>
          base.selector.split(',').some((b) => new RegExp(`^${escape(b.trim())}[-:.[]`).test(part.trim())),
        ),
    );
    if (text && background) candidates.push([text, background, 4.5]);
    if (text && !background) {
      // Its own text colour on every surface, and on the background of each rule it modifies.
      const under = bases.map((base) => one(get(base, 'background-color', 'background')));
      for (const bg of [...SURFACES, ...under]) if (bg) candidates.push([text, bg, 4.5]);
    }
    if (!text && background) {
      const inherited = bases.map((base) => one(get(base, 'color'))).filter((value) => value !== undefined);
      // With no rule of its own giving the text a colour, the text is the page's (input { color: inherit }).
      if (!inherited.length && !TEXTLESS.test(rule.selector)) inherited.push(pageText(sheet));
      for (const fg of inherited) candidates.push([fg, background, 4.5]);
    }
    if (outline) for (const surface of SURFACES) candidates.push([outline, surface, 3]);
    const border = /var\(--[\w-]+\)/.exec(get(rule, 'border', 'border-color') ?? '')?.[0];
    if (border && BOUNDED.test(rule.selector)) for (const surface of SURFACES) candidates.push([border, surface, 3]);
    for (const [fg, bg, minimum] of candidates) {
      const needed = [...localsIn(fg), ...localsIn(bg)];
      const contexts = needed.length
        ? sheet.filter((other) => needed.every((name) => name in own(other))).map(own)
        : [own(rule)];
      if (!contexts.length)
        found.push({
          where: `${where} (no rule defines ${needed.join(', ')})`,
          text: fg,
          background: bg,
          minimum: Infinity,
          locals: {},
        });
      for (const locals of contexts) found.push({ where, text: fg, background: bg, minimum, locals });
    }
  }
  return found;
}
// Shapes that hold no text: the status dots.
const TEXTLESS = /^\.dot\b/;
// Controls found by their border alone when empty: the border keeps 3:1 against the page (WCAG 1.4.11).
const BOUNDED = /^\.input\b/;
const pageText = (sheet: Rule[]) =>
  one(get(sheet.find((rule) => rule.selector === 'body') ?? ({ declarations: [] } as unknown as Rule), 'color')) ??
  'var(--text)';
const escape = (selector: string) => selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

function failures(pairs: Pair[]): string[] {
  const failed: string[] = [];
  for (const [theme, values] of Object.entries(THEMES)) {
    const colour = (value: string, locals: Record<string, string>, depth = 0): string => {
      const name = /^var\(--([\w-]+)\)$/.exec(value)?.[1];
      if (!name || depth > 8) return value;
      return colour(locals[name] ?? values[name] ?? '', locals, depth + 1);
    };
    for (const { where, text, background, minimum, locals } of pairs) {
      const [fg, bg] = [colour(text, locals), colour(background, locals)];
      const ratio = /^#[0-9a-f]{6}$/i.test(fg) && /^#[0-9a-f]{6}$/i.test(bg) ? contrast(fg, bg) : 0;
      if (ratio < minimum) failed.push(`${theme}: ${where}: ${text} on ${background} is ${ratio.toFixed(2)}:1`);
    }
  }
  return failed;
}

test('every colour pair the styles put text on passes AA in both themes, and so does the focus ring', () => {
  const pairs = pairsOf(rules);
  assert.ok(pairs.length > 40, `only ${pairs.length} pairs found`);
  assert.deepEqual(failures(pairs), []);
});

// An input or the command bar is found by its border when empty: the border must be drawn, not only coloured.
function unbounded(sheet: Rule[]): string[] {
  const found: string[] = [];
  for (const rule of sheet.filter(({ selector }) => BOUNDED.test(selector))) {
    for (const { property, value } of rule.declarations) {
      if (/^border(-width|-style)?$/.test(property) && /^(none|hidden|0(px)?)\b/.test(value))
        found.push(`${rule.selector} { ${property}: ${value} }`);
    }
    if (/^\.(input|cmd)$/.test(rule.selector)) {
      const border = get(rule, 'border') ?? '';
      if (!/(^|\s)(0?\.\d+|[1-9]\d*(\.\d+)?)px\b/.test(border) || !/\b(solid|dashed|dotted|double)\b/.test(border))
        found.push(`${rule.selector} draws no border: ${border || 'none set'}`);
    }
  }
  return found;
}

test('inputs and the command bar draw a border that can be seen', () => {
  assert.deepEqual(unbounded(rules), []);
  for (const css of [
    '.input { border: 0 solid var(--text-3); }',
    '.input { border: none; }',
    '.input { border: 1px solid var(--text-3); } .input:hover { border-width: 0; }',
    '.input { background: var(--bg-raised); }',
  ]) {
    assert.notDeepEqual(unbounded(rulesOf(css, 'sample.css')), [], css);
  }
});

test('the contrast check reads the pairs from the styles themselves', () => {
  const sample = (css: string) => failures(pairsOf(rulesOf(css, 'sample.css')));
  for (const css of [
    '.btn--primary { background: var(--accent); color: var(--accent); }', // the text vanishes
    '.a { color: var(--bg-hover); }', // on its own surface
    '.btn { color: var(--line); } .btn:hover { background: var(--bg-hover); }',
    '[data-mode="x"] { --m: var(--bg); --ms: var(--bg-raised); } .label { color: var(--m); background: var(--ms); }',
    '.a { outline: 2px solid var(--line); }',
    'body { color: var(--text); } .input { background: var(--text); }', // inherited text on its own colour
    '.input { border: 1px solid var(--line-strong); background: var(--bg-raised); }', // an empty input fades away
    '.btn--primary { background: var(--accent); color: var(--accent-contrast); } .btn--primary:hover { color: var(--accent); }',
    '.a { color: var(--nowhere); }',
  ]) {
    assert.notDeepEqual(sample(css), [], css);
  }
  for (const css of [
    '.btn--primary { background: var(--accent); color: var(--accent-contrast); }',
    '.mark { --c: var(--hue-slate); --cs: var(--hue-slate-soft); color: var(--c); background: var(--cs); }',
    '.a { color: var(--text-2); background: transparent; }',
  ]) {
    assert.deepEqual(sample(css), [], css);
  }
});
