// The web app's style sheets, read into rules for the style tests (css.test.ts, tokens.test.ts).
import { readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const ROOT = fileURLToPath(new URL('../../../../', import.meta.url));
const SOURCE = path.join(ROOT, 'frontend/apps/web/src');

export interface Declaration {
  property: string;
  value: string;
}
export interface Rule {
  file: string;
  selector: string; // inside an at-rule, the rule's own selector; the at-rule is in `context`
  context: string;
  declarations: Declaration[];
}

/** Every rule of a style sheet, rules inside @media and other blocks included; comments dropped. */
export function rulesOf(css: string, file = ''): Rule[] {
  const text = css.replace(/\/\*[\s\S]*?\*\//g, '');
  const rules: Rule[] = [];
  const contexts: string[] = [];
  let start = 0;
  for (let at = 0; at < text.length; at++) {
    const char = text[at];
    if (char === '{') {
      const head = text.slice(start, at).trim();
      const close = text.indexOf('}', at);
      const nextOpen = text.indexOf('{', at + 1);
      if (head.startsWith('@') || (nextOpen !== -1 && nextOpen < close)) {
        contexts.push(head); // an at-rule (or any block holding rules): its rules follow
        start = at + 1;
        continue;
      }
      rules.push({
        file,
        selector: head,
        context: contexts.join(' '),
        declarations: declarationsOf(text.slice(at + 1, close)),
      });
      at = close;
      start = close + 1;
    } else if (char === '}') {
      contexts.pop();
      start = at + 1;
    }
  }
  return rules;
}

/** `property: value` pairs; the last one may go without its semicolon. */
export function declarationsOf(block: string): Declaration[] {
  return block
    .split(';')
    .map((part) => part.trim())
    .filter(Boolean)
    .map((part) => {
      const colon = part.indexOf(':');
      return { property: part.slice(0, colon).trim().toLowerCase(), value: part.slice(colon + 1).trim() };
    });
}

/** The style sheets under frontend/apps/web/src, by path relative to it. */
export const sheets = readdirSync(SOURCE, { recursive: true, encoding: 'utf8' })
  .filter((file) => file.endsWith('.css'))
  .map((file) => ({ file, css: readFileSync(path.join(SOURCE, file), 'utf8') }));

export const rules: Rule[] = sheets.flatMap(({ file, css }) => rulesOf(css, file));

const tokensCss = readFileSync(path.join(ROOT, 'design/tokens.css'), 'utf8');
/** The names design/tokens.css defines. */
export const tokenNames = new Set([...tokensCss.matchAll(/--([\w-]+):/g)].map((match) => match[1] ?? ''));
