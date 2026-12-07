// The colours the web app's styles put text on, and the borders inputs are found by, worked out from the styles
// (css.testing.ts) and design/tokens.css, for contrast.test.ts.
import { type Declaration, type Rule } from './css.testing.ts';

export type Theme = { dark: boolean; tokens: Record<string, string> };

/** A declaration with its place in the sheets, for the cascade: of two equally specific ones, the later wins. */
export type Placed = Declaration & { order: number };

/** A selector's declarations in one context (an at-rule, or none), in cascade order: a later one wins. */
export interface Entry {
  selector: string;
  context: string;
  declarations: Placed[];
}

/** Splits at the commas (or spaces) that are not inside parentheses or brackets. */
export function splitTop(value: string, separator: ',' | ' '): string[] {
  const parts: string[] = [];
  let depth = 0;
  let start = 0;
  for (let at = 0; at < value.length; at++) {
    const char = value[at] ?? '';
    if (char === '(' || char === '[') depth++;
    else if (char === ')' || char === ']') depth--;
    else if (depth === 0 && (separator === ',' ? char === ',' : /\s/.test(char))) {
      parts.push(value.slice(start, at));
      start = at + 1;
    }
  }
  parts.push(value.slice(start));
  return parts.map((part) => part.trim()).filter(Boolean);
}

/**
 * One entry per selector (a group `a, b` gives two) and context. An entry inside an at-rule also holds the selector's
 * declarations outside it, wherever they are written: in the cascade they apply in their order, before or after.
 */
export function cascade(sheet: Rule[]): Entry[] {
  const own = new Map<string, Entry>();
  // Source order across the sheets: the sheet's place, then the declaration's place in it (a rule nested in another is
  // reported before the one around it closes, but its declarations keep their place in the text).
  const files = [...new Set(sheet.map((rule) => rule.file))];
  let read = 0;
  for (const rule of sheet) {
    for (const selector of splitTop(rule.selector, ',')) {
      const key = `${rule.context}\n${selector}`;
      const entry = own.get(key) ?? { selector, context: rule.context, declarations: [] };
      own.set(key, entry);
      entry.declarations.push(
        ...rule.declarations.map((d) => ({
          ...d,
          order: files.indexOf(rule.file) * 1e9 + (d.at ?? (read += 1)),
        })),
      );
    }
  }
  for (const entry of own.values()) entry.declarations.sort((a, b) => a.order - b.order);
  return [...own.values()].map((entry) =>
    entry.context
      ? {
          ...entry,
          declarations: [...(own.get(`\n${entry.selector}`)?.declarations ?? []), ...entry.declarations].sort(
            (a, b) => a.order - b.order,
          ),
        }
      : entry,
  );
}

export const last = (entry: Entry, ...properties: string[]) =>
  entry.declarations.findLast((d) => properties.includes(d.property))?.value;
const locals = (entry: Entry) =>
  Object.fromEntries(
    entry.declarations.filter((d) => d.property.startsWith('--')).map((d) => [d.property.slice(2), d.value]),
  );

/** A colour with its opacity, channels 0–255 and alpha 0–1. */
export interface Rgba {
  r: number;
  g: number;
  b: number;
  a: number;
}

/**
 * A colour value worked out for one theme as the browser would: tokens and custom properties, `transparent`,
 * `light-dark()` by the theme, and `color-mix()` in sRGB with its weights and the opacity they leave (CSS Color 5).
 * null when it cannot be worked out.
 */
export function colourOf(value: string, theme: Theme, local: Record<string, string>, depth = 0): Rgba | null {
  const text = value.trim();
  if (depth > 12) return null;
  const variable = /^var\(--([\w-]+)\)$/.exec(text)?.[1];
  if (variable !== undefined) {
    const next = local[variable] ?? theme.tokens[variable];
    return next === undefined ? null : colourOf(next, theme, local, depth + 1);
  }
  const hex = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(text);
  if (hex) return { r: parseInt(hex[1] ?? '', 16), g: parseInt(hex[2] ?? '', 16), b: parseInt(hex[3] ?? '', 16), a: 1 };
  if (/^transparent$/i.test(text)) return { r: 0, g: 0, b: 0, a: 0 };
  const call = /^([a-z-]+)\((.*)\)$/is.exec(text);
  if (call?.[1] === 'light-dark') {
    const [lightValue, darkValue] = splitTop(call[2] ?? '', ',');
    return colourOf((theme.dark ? darkValue : lightValue) ?? '', theme, local, depth + 1);
  }
  if (call?.[1] === 'color-mix') {
    const [space, ...mixed] = splitTop(call[2] ?? '', ',');
    if (space !== 'in srgb' || mixed.length !== 2) return null;
    const [one, two] = mixed.map((part) => {
      const [colour, share] = splitTop(part, ' ');
      return { colour: colourOf(colour ?? '', theme, local, depth + 1), share: share ? parseFloat(share) / 100 : NaN };
    }) as [{ colour: Rgba | null; share: number }, { colour: Rgba | null; share: number }];
    const [c1, c2] = [one.colour, two.colour];
    if (!c1 || !c2) return null;
    let [p1, p2] = [one.share, two.share];
    if (Number.isNaN(p1) && Number.isNaN(p2)) [p1, p2] = [0.5, 0.5];
    else if (Number.isNaN(p1)) p1 = 1 - p2;
    else if (Number.isNaN(p2)) p2 = 1 - p1;
    const sum = p1 + p2;
    if (!(sum > 0)) return null;
    const [w1, w2] = [p1 / sum, p2 / sum];
    const alpha = c1.a * w1 + c2.a * w2;
    const channel = (key: 'r' | 'g' | 'b') => (alpha === 0 ? 0 : (c1[key] * c1.a * w1 + c2[key] * c2.a * w2) / alpha);
    return { r: channel('r'), g: channel('g'), b: channel('b'), a: alpha * Math.min(sum, 1) };
  }
  return null;
}

/** `top` drawn over `under` (source-over; either may be see-through). */
const over = (top: Rgba, under: Rgba): Rgba => {
  const a = top.a + under.a * (1 - top.a);
  const channel = (key: 'r' | 'g' | 'b') => (a === 0 ? 0 : (top[key] * top.a + under[key] * under.a * (1 - top.a)) / a);
  return { r: channel('r'), g: channel('g'), b: channel('b'), a };
};
const luminance = ({ r, g, b }: Rgba) => {
  const linear = (value: number) => {
    const c = value / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
};
export const contrast = (a: Rgba, b: Rgba) => {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (high + 0.05) / (low + 0.05);
};
const shown = ({ r, g, b, a }: Rgba) =>
  `#${[r, g, b].map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')}${a < 1 ? `/${a.toFixed(2)}` : ''}`;

const SURFACES = ['bg', 'bg-raised', 'bg-sunken', 'bg-hover'].map((name) => `var(--${name})`);
const NOT_A_COLOUR = /^(inherit|currentcolor|unset|initial|revert|none)$/i;
// Shapes that hold no text: the status dots, the shade behind a dialog (the dialog on it has its own background), the
// large character behind the sign-in page's side (decoration), and a switch (its track and thumb are checked at 3:1
// against each other and the panel instead, in contrast.test.ts).
const TEXTLESS = /^(\.dot\b|\.shade$|\.auth__side::after$|\.switch(?![\w-]))/;
/** Controls found by their border alone when empty (WCAG 1.4.11): inputs and the command bar, however the selector
 * reaches them (.input, .field .input, .cmd:focus-within). */
export const bounded = (selector: string) => {
  const compound = compoundOf(selector);
  return compound.has('.input') || compound.has('.cmd');
};

/** How bright a filter draws its element: the product of its brightness() factors (none is 1). */
export const brightness = (value: string | undefined) =>
  [...(value ?? '').matchAll(/brightness\(\s*([\d.]+)(%?)\s*\)/g)].reduce(
    (product, [, amount, percent]) => (product * Number(amount)) / (percent ? 100 : 1),
    1,
  );
const brighter = (colour: Rgba, factor: number): Rgba => ({
  r: Math.min(255, colour.r * factor),
  g: Math.min(255, colour.g * factor),
  b: Math.min(255, colour.b * factor),
  a: colour.a,
});

/** The simple selectors of a selector's last compound, with the block of each BEM modifier (.btn for .btn--primary). */
function compoundOf(selector: string): Set<string> {
  const steps = splitTop(selector, ' ').filter((step) => !/^[>+~]$/.test(step));
  const lastStep = steps[steps.length - 1] ?? '';
  const simples = lastStep.match(/(\.[\w-]+|#[\w-]+|\[[^\]]*\]|::?[\w-]+(\([^)]*\))?|^[a-z][\w-]*)/gi) ?? [];
  const blocks = simples.filter((s) => /^\.[\w-]+--/.test(s)).map((s) => s.slice(0, s.indexOf('--')));
  return new Set([...simples, ...blocks]);
}

/** CSS specificity as one number: ids, then classes, attributes and pseudo-classes, then types and pseudo-elements. */
function specificity(selector: string): number {
  // :where(), with all inside its parentheses however nested, adds nothing; :is(), :not() and :has() count as one
  // class, as their one-class arguments here do.
  let opened = '';
  for (let at = 0; at < selector.length; at++) {
    if (selector.startsWith(':where(', at)) {
      // Only the selector's own parentheses count: one inside a quoted attribute value, or escaped, is text.
      let depth = 0;
      let quote = '';
      for (at += ':where'.length; at < selector.length; at++) {
        const char = selector[at];
        if (char === '\\') at++;
        else if (quote) quote = char === quote ? '' : quote;
        else if (char === '"' || char === "'") quote = char;
        else if (char === '(') depth++;
        else if (char === ')' && --depth === 0) break;
      }
    } else opened += selector[at];
  }
  const elements = opened.match(/::[\w-]+/g)?.length ?? 0;
  const plain = opened.replace(/::[\w-]+/g, '');
  const ids = plain.match(/#[\w-]+/g)?.length ?? 0;
  const classes = plain.match(/\.[\w-]+|\[[^\]]*\]|:[\w-]+(\([^)]*\))?/g)?.length ?? 0;
  const types = plain.match(/(^|[\s>+~])[a-z][\w-]*/gi)?.length ?? 0;
  return ids * 1_000_000 + classes * 1_000 + types + elements;
}

export interface Pair {
  where: string;
  text: string;
  /** The element's own background; undefined when it has none (what is under it shows). */
  background: string | undefined;
  /** The backgrounds of its containers, nearest first: where its background lets them through, they show, down to the
   * first solid one; if none is, the page's surfaces. */
  chain: string[];
  minimum: number;
  /** The brightness() its element is drawn with (the primary button under the pointer): both colours change. */
  factor: number;
  entry: Entry;
}

/** The border an entry draws, from `border` (which resets what it leaves out) and its longhands, in order. */
export function borderOf(entry: Entry): { width?: string; style?: string; colour?: string } {
  const border: { width?: string; style?: string; colour?: string } = {};
  for (const { property, value } of entry.declarations) {
    if (property === 'border') {
      Object.assign(border, { width: 'medium', style: 'none', colour: 'currentcolor' });
      for (const part of splitTop(value, ' ')) {
        if (/^(none|hidden|solid|dashed|dotted|double|groove|ridge|inset|outset)$/i.test(part)) border.style = part;
        else if (/^(\d*\.?\d+[a-z]*|thin|medium|thick)$/i.test(part)) border.width = part;
        else border.colour = part;
      }
    } else if (property === 'border-width') border.width = value;
    else if (property === 'border-style') border.style = value;
    else if (property === 'border-color') border.colour = value;
  }
  return border;
}

/**
 * The pairs to check. Each entry is matched with the entries that apply to the same element under fewer conditions
 * (.btn and .btn--primary for .btn.btn--primary:hover) and with the containers its selector names (.auth__side for
 * .auth__side .auth__pitch). Its text colour, or theirs, or the page's, goes on its background, or theirs, or each
 * surface of the page; a see-through background is laid over what shows through it. The focus ring, and the border of
 * an input or the command bar, need 3:1 on every surface.
 */
export function pairsOf(sheet: Rule[]): Pair[] {
  const entries = cascade(sheet);
  const page = entries.find((entry) => entry.selector === 'body' && !entry.context);
  const pageText = (page && last(page, 'color')) ?? 'var(--text)';
  // The entry for a selector as seen from a context: its own there (which carries the rules outside), else outside.
  const seen = (selector: string, context: string) =>
    entries.find((e) => e.selector === selector && e.context === context) ??
    entries.find((e) => e.selector === selector && !e.context);
  // The entries that apply to the same element under fewer conditions (.btn and .btn--primary for
  // .btn.btn--primary:hover), each once, as seen from the context.
  // A rule applies to the same element under fewer conditions when its last compound is part of this one's and it
  // asks nothing of the ancestors, or asks the same (.toast .btn for .toast .btn:focus-visible).
  const ancestry = (selector: string) => splitTop(selector, ' ').slice(0, -1).join(' ');
  const basesOf = (entry: Entry) => {
    const mine = compoundOf(entry.selector);
    const above = ancestry(entry.selector);
    const selectors = new Set(
      entries
        .filter((b) => b.selector !== entry.selector && (ancestry(b.selector) === '' || ancestry(b.selector) === above))
        .filter((b) => [...compoundOf(b.selector)].every((simple) => mine.has(simple)))
        .map((b) => b.selector),
    );
    return [...selectors].map((selector) => seen(selector, entry.context)).filter((e): e is Entry => !!e);
  };
  // What wins for some properties on the element: the most specific declaration, the later of equals (the cascade).
  const winner = (onElement: Entry[], ...properties: string[]) =>
    onElement
      .flatMap((e) =>
        e.declarations
          .filter((d) => properties.includes(d.property))
          .map((d) => ({ d, rank: specificity(e.selector) })),
      )
      .sort((x, y) => x.rank - y.rank || x.d.order - y.d.order)
      .at(-1)?.d.value;
  const found: Pair[] = [];
  for (const entry of entries) {
    if (
      !entry.declarations.some((d) =>
        /^(color|background(-color)?|filter|outline(-color)?|border(-color)?)$/.test(d.property),
      )
    )
      continue; // nothing here changes a colour: what it modifies is checked on its own
    const where = `${entry.selector}${entry.context ? ` in ${entry.context}` : ''}`;
    const onElement = [entry, ...basesOf(entry)];
    // Its containers, nearest first: each compound of the selector followed by a descendant or child combinator (in
    // `A + B C`, B holds C; A is B's sibling and holds nothing here).
    const tokens = splitTop(entry.selector, ' ');
    const containers = tokens
      .map((token, at) => ({ token, at }))
      .filter(
        ({ token, at }) => !/^[>+~]$/.test(token) && at < tokens.length - 1 && !/^[+~]$/.test(tokens[at + 1] ?? ''),
      )
      .map(({ at }) => seen(tokens.slice(0, at + 1).join(' '), entry.context))
      .filter((e): e is Entry => !!e)
      .reverse();
    const usable = (value: string | undefined) => (value && !NOT_A_COLOUR.test(value) ? value : undefined);
    const containerText = containers
      .map((c) => usable(winner([c, ...basesOf(c)], 'color')))
      .find((value) => value !== undefined);
    const wonText = winner(onElement, 'color');
    // The element's text colour: what wins on it; `inherit` (or none at all) takes its container's, or the page's.
    const textOf = usable(wonText) ?? containerText ?? pageText;
    const asText = (value: string | undefined) => (value && /^currentcolor$/i.test(value) ? textOf : value);
    const background = usable(asText(winner(onElement, 'background', 'background-color')));
    const chain = containers
      .map((c) => usable(winner([c, ...basesOf(c)], 'background', 'background-color')))
      .filter((value): value is string => value !== undefined);
    const candidates: [string, string | undefined, string[], number][] = [];
    if (!TEXTLESS.test(entry.selector)) candidates.push([textOf, background, chain, 4.5]);
    // The focus ring is drawn around the element, on what is under it: its containers' background, or the page's.
    const outline = winner(onElement, 'outline', 'outline-color');
    if (outline && !/^(none|0)\b/.test(outline)) {
      const ring = asText(
        splitTop(outline, ' ').find((p) => !/^(\d*\.?\d+[a-z]*|solid|dashed|dotted|double|auto)$/i.test(p)),
      );
      if (ring) candidates.push([ring, undefined, chain, 3]);
    }
    const edge = bounded(entry.selector) ? asText(borderOf(entry).colour) : undefined;
    if (edge && !NOT_A_COLOUR.test(edge)) for (const surface of SURFACES) candidates.push([edge, surface, [], 3]);
    const factor = brightness(winner(onElement, 'filter'));
    for (const [fg, bg, through, minimum] of candidates)
      found.push({ where, text: fg, background: bg, chain: through, minimum, factor, entry });
  }
  return found;
}

/** The failures of a set of pairs in each theme; a custom property is taken from each entry that defines it. */
export function failures(pairs: Pair[], themes: Record<string, Theme>, sheet: Rule[]): string[] {
  const entries = cascade(sheet);
  const failed: string[] = [];
  for (const { where, text, background, chain, minimum, factor, entry } of pairs) {
    const needed = [...`${text} ${background ?? ''} ${chain.join(' ')}`.matchAll(/var\(--([\w-]+)\)/g)]
      .map((m) => m[1] ?? '')
      .filter((name) => !(name in (themes.light?.tokens ?? {})));
    const contexts = needed.length
      ? entries.filter((other) => needed.every((name) => name in locals(other))).map(locals)
      : [locals(entry)];
    if (!contexts.length) failed.push(`${where}: no rule defines ${needed.join(', ')}`);
    for (const [name, theme] of Object.entries(themes)) {
      for (const local of contexts) {
        const fg = colourOf(text, theme, local);
        const bg = background === undefined ? { r: 0, g: 0, b: 0, a: 0 } : colourOf(background, theme, local);
        const layers = chain.map((value) => colourOf(value, theme, local));
        if (!fg || !bg || layers.includes(null)) {
          failed.push(`${name}: ${where}: cannot work out ${!fg ? text : !bg ? background : chain.join(', ')}`);
          continue;
        }
        if (fg.a < 0.999) {
          failed.push(`${name}: ${where}: see-through text ${text} (${shown(fg)}) cannot be judged`);
          continue;
        }
        // brightness() changes what the element itself paints, its text and its own background, not what shows
        // through; then its background is laid over its containers', nearest first, down to the first solid one,
        // and over each surface of the page if none is.
        let ground = brighter(bg, factor);
        for (const layer of layers as Rgba[]) {
          if (ground.a >= 0.999) break;
          ground = over(ground, layer);
        }
        const grounds =
          ground.a >= 0.999
            ? [ground]
            : SURFACES.map((surface) => colourOf(surface, theme, local)).map((g) => (g ? over(ground, g) : null));
        for (const solid of grounds) {
          const ratio = solid ? contrast(brighter(fg, factor), solid) : 0;
          if (ratio < minimum)
            failed.push(
              `${name}: ${where}: ${text} (${shown(fg)}) on ${background ?? 'what shows through'} (${solid ? shown(solid) : '?'}) is ${ratio.toFixed(2)}:1`,
            );
        }
      }
    }
  }
  return failed;
}

/** Inputs and the command bar must draw their border: a width above zero and a visible style, in every state. */
export function unbounded(sheet: Rule[]): string[] {
  const found: string[] = [];
  for (const entry of cascade(sheet).filter(({ selector }) => bounded(selector))) {
    const { width, style } = borderOf(entry);
    const base = /^\.(input|cmd)$/.test(entry.selector);
    const drawn = (w?: string) => !!w && !/^0(\.0*)?([a-z]+)?$/i.test(w);
    const visible = (s?: string) => !!s && /^(solid|dashed|dotted|double|groove|ridge|inset|outset)$/i.test(s);
    if ((base || width !== undefined) && !drawn(width))
      found.push(`${entry.selector}: border width ${width ?? 'not set'}`);
    if ((base || style !== undefined) && !visible(style))
      found.push(`${entry.selector}: border style ${style ?? 'not set'}`);
  }
  return found;
}
