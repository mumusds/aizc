// Highlights and notes (T027, ADR-078, ADR-079): a quote in one block of a content version, with the words around it.
// The page finds where each is in the text it shows, as the server places them (backend/app/annotating.py).
import type { Block } from './Prose.tsx';

export type Color = 'yellow' | 'green' | 'blue' | 'pink' | 'none';
export const COLORS: readonly Color[] = ['yellow', 'green', 'blue', 'pink', 'none'];

/** What a highlight is anchored on, with its note and colour (the contract's AnnotationWrite). */
export interface Anchor {
  version_id: string;
  block_id: string;
  quote: string;
  prefix: string;
  suffix: string;
  note: string;
  color: Color;
}

export interface Annotation {
  id: string;
  resource_id: string;
  anchor: Anchor;
  anchor_state: 'exact' | 'relocated' | 'needs_action';
  revision: number;
}

/** The blocks a highlight can be in (ADR-078 point 2): shown as one run of text. */
const ANCHORED = new Set(['heading', 'paragraph', 'list_item', 'code', 'footnote', 'math']);

/** Each anchored block's text, by id, as the reader shows it: a code block's raw code, any other block's text. */
export function anchoredTexts(blocks: Block[], into = new Map<string, string>()): Map<string, string> {
  for (const block of blocks) {
    if (block.attrs.excluded === true) continue;
    if (ANCHORED.has(block.type)) {
      const raw = block.attrs.raw_code;
      into.set(block.id, block.type === 'code' && typeof raw === 'string' ? raw : block.text);
    }
    anchoredTexts(block.children, into);
  }
  return into;
}

/**
 * Where the quote is in its block's text (ADR-079 point 2): within its words before and after it, else where it first
 * is; null when it is nowhere (or empty).
 */
export function located(text: string, anchor: Anchor): [number, number] | null {
  if (anchor.quote === '') return null;
  const framed = text.indexOf(anchor.prefix + anchor.quote + anchor.suffix);
  const start = framed >= 0 ? framed + anchor.prefix.length : text.indexOf(anchor.quote);
  return start < 0 ? null : [start, start + anchor.quote.length];
}

/** A stretch of a block's text to paint: an annotation's, in its colour. */
export interface Painted {
  id: string;
  start: number;
  end: number;
  color: Color;
  noted: boolean;
}

/** By block id, the stretches to paint of the annotations anchored on `version`, in the order they were made. */
export function painted(blocks: Block[], annotations: Annotation[], version: string): Map<string, Painted[]> {
  const texts = anchoredTexts(blocks);
  const out = new Map<string, Painted[]>();
  for (const { id, anchor } of annotations) {
    const text = texts.get(anchor.block_id);
    if (anchor.version_id !== version || text === undefined) continue;
    const place = located(text, anchor);
    if (place === null) continue;
    const list = out.get(anchor.block_id) ?? [];
    list.push({ id, start: place[0], end: place[1], color: anchor.color, noted: anchor.note !== '' });
    out.set(anchor.block_id, list);
  }
  return out;
}

/** text[from, to) cut where a stretch starts or ends: each piece with the last stretch made that covers it, if any. */
export function pieces(from: number, to: number, paint: readonly Painted[]): [number, number, Painted | null][] {
  const cuts = new Set([from, to]);
  for (const each of paint) {
    if (each.start > from && each.start < to) cuts.add(each.start);
    if (each.end > from && each.end < to) cuts.add(each.end);
  }
  const at = [...cuts].sort((a, b) => a - b);
  return at.slice(1).map((end, n) => {
    const start = at[n] as number;
    const over = paint.filter((each) => each.start <= start && each.end >= end);
    return [start, end, over.at(-1) ?? null];
  });
}
