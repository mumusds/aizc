// The web app's style sheets, read into rules for the style tests (css.test.ts, tokens.test.ts).
import { readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const ROOT = fileURLToPath(new URL('../../../../', import.meta.url));
const SOURCE = path.join(ROOT, 'frontend/apps/web/src');

export interface Declaration {
  property: string;
  value: string;
  /** Where it ends in its sheet: the source order, which the cascade needs (nested rules are reported inner first). */
  at?: number;
}
export interface Rule {
  file: string;
  selector: string; // a nested rule's selector is resolved against its parent's (& or a descendant)
  context: string; // the at-rules around it, such as "@media (max-width: 760px)"
  declarations: Declaration[];
}

interface Frame {
  selector: string | null; // null: the sheet itself, or an at-rule
  contexts: string[];
  declarations: Declaration[];
}

const declaration = (text: string, at: number): Declaration | null => {
  const colon = text.indexOf(':');
  if (colon < 0) return null;
  return { property: text.slice(0, colon).trim().toLowerCase(), value: text.slice(colon + 1).trim(), at };
};
const nest = (parent: string | null, own: string) =>
  parent === null
    ? own
    : own
        .split(',')
        .map((part) => (part.includes('&') ? part.trim().replaceAll('&', parent) : `${parent} ${part.trim()}`))
        .join(', ');

/**
 * Every rule of a style sheet: rules inside @media and other at-rules, and nested rules, each with its own
 * declarations; the last declaration may go without its semicolon. A brace left open or closed twice is an error,
 * reported with the file and the place, rather than a sheet read in part.
 */
export function rulesOf(css: string, file = ''): Rule[] {
  const text = css.replace(/\/\*[\s\S]*?\*\//g, (comment) => ' '.repeat(comment.length));
  const rules: Rule[] = [];
  const stack: Frame[] = [{ selector: null, contexts: [], declarations: [] }];
  let buffer = '';
  for (let at = 0; at < text.length; at++) {
    const char = text[at] ?? '';
    const frame = stack[stack.length - 1] as Frame;
    if (char === '"' || char === "'") {
      const end = text.indexOf(char, at + 1);
      if (end < 0) throw new Error(`${file}: a string opened at ${at} is never closed`);
      buffer += text.slice(at, end + 1);
      at = end;
    } else if (char === ';') {
      const found = frame.selector === null ? null : declaration(buffer, at);
      if (found) frame.declarations.push(found);
      buffer = '';
    } else if (char === '{') {
      const head = buffer.trim().replace(/\s+/g, ' ');
      const atRule = head.startsWith('@');
      const parent = [...stack].reverse().find((f) => f.selector !== null)?.selector ?? null;
      stack.push({
        selector: atRule ? parent : nest(parent, head), // an at-rule inside a rule applies to that rule's selector
        contexts: atRule ? [...frame.contexts, head] : frame.contexts,
        declarations: [],
      });
      buffer = '';
    } else if (char === '}') {
      if (stack.length === 1) throw new Error(`${file}: a brace at ${at} closes nothing`);
      const found = frame.selector === null ? null : declaration(buffer, at);
      if (found) frame.declarations.push(found);
      buffer = '';
      stack.pop();
      if (frame.selector !== null) {
        rules.push({
          file,
          selector: frame.selector,
          context: frame.contexts.join(' '),
          declarations: frame.declarations,
        });
      }
    } else {
      buffer += char;
    }
  }
  if (stack.length > 1) throw new Error(`${file}: ${stack.length - 1} block(s) never closed`);
  return rules;
}

/** The style sheets under frontend/apps/web/src, by path relative to it. */
export const sheets = readdirSync(SOURCE, { recursive: true, encoding: 'utf8' })
  .filter((file) => file.endsWith('.css'))
  .map((file) => ({ file, css: readFileSync(path.join(SOURCE, file), 'utf8') }));

export const rules: Rule[] = sheets.flatMap(({ file, css }) => rulesOf(css, file));

/** Declarations without their places, to compare with what a test expects. */
export const plain = (declarations: Declaration[] | undefined) =>
  declarations?.map(({ property, value }) => ({ property, value }));

export const TOKENS = 'design/tokens.css';
export const tokensCss = readFileSync(path.join(ROOT, TOKENS), 'utf8');
/** The names design/tokens.css defines. */
export const tokenNames = new Set([...tokensCss.matchAll(/--([\w-]+):/g)].map((match) => match[1] ?? ''));

const declared = (block: string) =>
  Object.fromEntries(
    [...block.matchAll(/--([\w-]+):\s*([^;]+);/g)].map((match) => [match[1] ?? '', match[2]?.trim() ?? '']),
  );
const block = (start: string, end: string) => {
  const from = tokensCss.indexOf(start);
  if (from < 0) throw new Error(`${TOKENS} has no ${start}`);
  return tokensCss.slice(from + start.length, tokensCss.indexOf(end, from + start.length));
};
/** The tokens of each block of design/tokens.css: the light theme with the constants, and the two dark ones. */
export const tokenBlocks = {
  light: declared(block(':root {', '\n}')),
  darkBySystem: declared(block(':root:not([data-theme="light"]) {', '\n  }')),
  darkByChoice: declared(block(':root[data-theme="dark"] {', '\n}')),
};
