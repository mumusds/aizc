// The colours the web app's styles put text on, and the borders inputs are found by, worked out from the styles
// (css.testing.ts) and design/tokens.css, for contrast.test.ts.
import { type Declaration, type Rule } from './css.testing.ts';

export type Theme = { dark: boolean; tokens: Record<string, string> };

/** A selector's declarations in one context (an at-rule, or none), in cascade order: a later one wins. */
export interface Entry {
  selector: string;
  context: string;
  declarations: Declaration[];
}

/** Splits at the commas (or spaces) that are not inside parentheses. */
export function splitTop(value: string, separator: ',' | ' '): string[] {
  const parts: string[] = [];
  let depth = 0;
  let start = 0;
  for (let at = 0; at < value.length; at++) {
    const char = value[at];
    if (char === '(') depth++;
    else if (char === ')') depth--;
    else if (depth === 0 && (separator === ',' ? char === ',' : /\s/.test(char ?? ''))) {
      parts.push(value.slice(start, at));
      start = at + 1;
    }
  }
  parts.push(value.slice(start));
  return parts.map((part) => part.trim()).filter(Boolean);
}

/** One entry per selector (a group `a, b` gives two) and context; inside an at-rule, the selector's rules outside it apply first. */
export function cascade(sheet: Rule[]): Entry[] {
  const entries = new Map<string, Entry>();
  for (const rule of sheet) {
    for (const selector of splitTop(rule.selector, ',')) {
      const key = `${rule.context}\n${selector}`;
      let entry = entries.get(key);
      if (!entry) {
        const outside = rule.context ? (entries.get(`\n${selector}`)?.declarations ?? []) : [];
        entry = { selector, context: rule.context, declarations: [...outside] };
        entries.set(key, entry);
      }
      entry.declarations.push(...rule.declarations);
    }
  }
  return [...entries.values()];
}

export const last = (entry: Entry, ...properties: string[]) =>
  entry.declarations.findLast((d) => properties.includes(d.property))?.value;
const locals = (entry: Entry) =>
  Object.fromEntries(
    entry.declarations.filter((d) => d.property.startsWith('--')).map((d) => [d.property.slice(2), d.value]),
  );

/** A colour value worked out for one theme: a hex colour, 'translucent', or 'unknown' when it cannot be. */
export function colourOf(value: string, theme: Theme, local: Record<string, string>, depth = 0): string {
  const text = value.trim();
  if (depth > 12) return 'unknown';
  const variable = /^var\(--([\w-]+)\)$/.exec(text)?.[1];
  if (variable !== undefined) {
    const next = local[variable] ?? theme.tokens[variable];
    return next === undefined ? 'unknown' : colourOf(next, theme, local, depth + 1);
  }
  if (/^#[0-9a-f]{6}$/i.test(text)) return text.toUpperCase();
  if (/^transparent$/i.test(text)) return 'translucent';
  const call = /^([a-z-]+)\((.*)\)$/is.exec(text);
  if (call?.[1] === 'light-dark') {
    const [lightValue, darkValue] = splitTop(call[2] ?? '', ',');
    return colourOf((theme.dark ? darkValue : lightValue) ?? '', theme, local, depth + 1);
  }
  if (call?.[1] === 'color-mix') {
    const [space, ...mixed] = splitTop(call[2] ?? '', ',');
    if (space !== 'in srgb' || mixed.length !== 2) return 'unknown';
    const parts = mixed.map((part) => {
      const [colour, share] = splitTop(part, ' ');
      return { colour: colourOf(colour ?? '', theme, local, depth + 1), share: share ? parseFloat(share) / 100 : NaN };
    }) as [{ colour: string; share: number }, { colour: string; share: number }];
    const [a, b] = parts;
    if (a.colour === 'unknown' || b.colour === 'unknown') return 'unknown';
    if (a.colour === 'translucent' || b.colour === 'translucent') return 'translucent';
    const shareA = Number.isNaN(a.share) ? (Number.isNaN(b.share) ? 0.5 : 1 - b.share) : a.share;
    const channel = (hex: string, at: number) => parseInt(hex.slice(at, at + 2), 16);
    return `#${[1, 3, 5]
      .map((at) => Math.round(channel(a.colour, at) * shareA + channel(b.colour, at) * (1 - shareA)))
      .map((v) => v.toString(16).padStart(2, '0'))
      .join('')}`.toUpperCase();
  }
  return 'unknown';
}

const luminance = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const channel = parseInt(hex.slice(at, at + 2), 16) / 255;
    return channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
export const contrast = (a: string, b: string) => {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (high + 0.05) / (low + 0.05);
};

const SURFACES = ['bg', 'bg-raised', 'bg-sunken', 'bg-hover'].map((name) => `var(--${name})`);
const NOT_A_COLOUR = /^(inherit|currentcolor|unset|initial|revert|none)$/i;
// Shapes that hold no text, and decoration not meant to be read (WCAG 1.4.3 leaves it out): the status dots, and the
// faint 藏 behind the sign-in page's words.
const TEXTLESS = /^(\.dot\b|\.auth__side::after$)/;
/** Controls found by their border alone when empty (WCAG 1.4.11): inputs, and the command bar. */
export const BOUNDED = /^\.(input|cmd)\b(?!__)/;

interface Pair {
  where: string;
  text: string;
  background: string;
  minimum: number;
  entry: Entry;
}

/** The border an entry draws, from `border` and its longhands in order. */
export function borderOf(entry: Entry): { width?: string; style?: string; colour?: string } {
  const border: { width?: string; style?: string; colour?: string } = {};
  for (const { property, value } of entry.declarations) {
    if (property === 'border') {
      Object.assign(border, { width: undefined, style: undefined, colour: undefined });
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
 * The pairs to check: an entry's text colour on its own background; a text colour with no background of its own on
 * every surface and on the background of each entry it modifies (.btn--primary under .btn); a background with no
 * text colour of its own under the text colour of what it modifies, or the page's (an input inherits it); the focus
 * ring, and the border of an input or the command bar, at 3:1 on every surface.
 */
export function pairsOf(sheet: Rule[]): Pair[] {
  const entries = cascade(sheet);
  const page = entries.find((entry) => entry.selector === 'body' && !entry.context);
  const pageText = (page && last(page, 'color')) ?? 'var(--text)';
  const found: Pair[] = [];
  for (const entry of entries) {
    const where = `${entry.selector}${entry.context ? ` in ${entry.context}` : ''}`;
    const colour = last(entry, 'color');
    const text = colour && !NOT_A_COLOUR.test(colour) && !TEXTLESS.test(entry.selector) ? colour : undefined;
    const bases = entries.filter(
      (base) =>
        (base.context === entry.context || !base.context) &&
        new RegExp(`^${base.selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}[-:.[]`).test(entry.selector),
    );
    // A background that lets the page through (transparent, or mixed with it) is not one of its own.
    const backgroundOf = (of: Entry) => {
      const value = last(of, 'background', 'background-color');
      return value && !NOT_A_COLOUR.test(value) && !/\btransparent\b/i.test(value) ? value : undefined;
    };
    const own = backgroundOf(entry);
    const candidates: [string, string, number][] = [];
    if (text && own) candidates.push([text, own, 4.5]);
    // Inside a container that has a background of its own (.auth__side .auth__pitch), text sits on that background;
    // otherwise on any of the page's surfaces.
    const steps = splitTop(entry.selector, ' ').filter((step) => !/^[>+~]$/.test(step));
    const containers = steps
      .slice(0, -1)
      .map((_, at) => steps.slice(0, at + 1).join(' '))
      .flatMap((prefix) =>
        entries.filter((other) => other.selector === prefix && (!other.context || other.context === entry.context)),
      )
      .map(backgroundOf)
      .filter((value): value is string => value !== undefined);
    if (text && !own) {
      for (const bg of [...(containers.length ? containers : SURFACES), ...bases.map(backgroundOf)])
        if (bg) candidates.push([text, bg, 4.5]);
    }
    if (!text && own && !TEXTLESS.test(entry.selector)) {
      const inherited = bases
        .map((base) => last(base, 'color'))
        .filter((v): v is string => !!v && !NOT_A_COLOUR.test(v));
      for (const fg of inherited.length ? inherited : [pageText]) candidates.push([fg, own, 4.5]);
    }
    const outline = last(entry, 'outline', 'outline-color');
    if (outline && !/^(none|0)\b/.test(outline)) {
      const ring = splitTop(outline, ' ').find(
        (part) => !/^(\d*\.?\d+[a-z]*|solid|dashed|dotted|double|auto)$/i.test(part),
      );
      if (ring) for (const surface of SURFACES) candidates.push([ring, surface, 3]);
    }
    const edge = BOUNDED.test(entry.selector) ? borderOf(entry).colour : undefined;
    if (edge) for (const surface of SURFACES) candidates.push([edge, surface, 3]);
    for (const [fg, bg, minimum] of candidates) found.push({ where, text: fg, background: bg, minimum, entry });
  }
  return found;
}

/** The failures of a set of pairs in each theme; a custom property is taken from each entry that defines it. */
export function failures(pairs: Pair[], themes: Record<string, Theme>, sheet: Rule[]): string[] {
  const entries = cascade(sheet);
  const failed: string[] = [];
  for (const { where, text, background, minimum, entry } of pairs) {
    const needed = [...`${text} ${background}`.matchAll(/var\(--([\w-]+)\)/g)]
      .map((m) => m[1] ?? '')
      .filter((name) => !(name in (themes.light?.tokens ?? {})));
    const contexts = needed.length
      ? entries.filter((other) => needed.every((name) => name in locals(other))).map(locals)
      : [locals(entry)];
    if (!contexts.length) failed.push(`${where}: no rule defines ${needed.join(', ')}`);
    for (const [name, theme] of Object.entries(themes)) {
      for (const local of contexts) {
        const [fg, bg] = [colourOf(text, theme, local), colourOf(background, theme, local)];
        const ratio = fg.startsWith('#') && bg.startsWith('#') ? contrast(fg, bg) : 0;
        if (ratio < minimum)
          failed.push(`${name}: ${where}: ${text} (${fg}) on ${background} (${bg}) is ${ratio.toFixed(2)}:1`);
      }
    }
  }
  return failed;
}

/** Inputs and the command bar must draw their border: a width above zero and a visible style, in every state. */
export function unbounded(sheet: Rule[]): string[] {
  const found: string[] = [];
  for (const entry of cascade(sheet).filter(({ selector }) => BOUNDED.test(selector))) {
    const { width, style } = borderOf(entry);
    const base = /^\.(input|cmd)$/.test(entry.selector);
    const shown = (w?: string) => !!w && !/^0(\.0*)?([a-z]+)?$/i.test(w);
    const visible = (s?: string) => !!s && /^(solid|dashed|dotted|double|groove|ridge|inset|outset)$/i.test(s);
    if ((base || width !== undefined) && !shown(width))
      found.push(`${entry.selector}: border width ${width ?? 'not set'}`);
    if ((base || style !== undefined) && !visible(style))
      found.push(`${entry.selector}: border style ${style ?? 'not set'}`);
  }
  return found;
}
