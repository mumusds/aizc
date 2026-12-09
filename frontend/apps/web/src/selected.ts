// What the reader's selection is, for a new highlight (T027, ADR-079 point 4): within one anchored block (the element
// the reader marks with data-block, its text the block's as annotations.ts reads it), not all white space, with up to
// CONTEXT characters of the block before and after it, as the server keeps them (backend/app/annotating.py).

export const CONTEXT = 32; // characters (code points), as the server counts them

/** A selection that can be highlighted: its block, its quote and the words around it. */
export interface Selected {
  block_id: string;
  quote: string;
  prefix: string;
  suffix: string;
}

const TEXT = 3; // Node.TEXT_NODE
const SHOWN = 0x1 | 0x4; // NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT

/**
 * The characters of `root`'s text before the point (node, offset): its text nodes by their length, a <br> as one line
 * break (the reader draws a block's line breaks so).
 */
export function offsetIn(root: Element, node: Node, offset: number): number {
  const point = root.ownerDocument.createRange();
  point.setStart(node, offset);
  const walker = root.ownerDocument.createTreeWalker(root, SHOWN);
  let count = 0;
  for (let at = walker.nextNode(); at !== null; at = walker.nextNode()) {
    if (at === node && at.nodeType === TEXT) return count + offset;
    if (point.comparePoint(at, 0) > 0) break; // it starts after the point
    if (at.nodeType === TEXT) count += (at as Text).data.length;
    else if (at.nodeName === 'BR') count += 1;
  }
  return count;
}

/** The words before and after text[start, end): up to CONTEXT characters each. */
export function around(text: string, start: number, end: number): [string, string] {
  return [[...text.slice(0, start)].slice(-CONTEXT).join(''), [...text.slice(end)].slice(0, CONTEXT).join('')];
}

/** The selection, if it is within one anchored block of `texts` (by id) and not all white space. */
export function selected(selection: Selection | null, texts: ReadonlyMap<string, string>): Selected | null {
  if (selection === null || selection.rangeCount === 0 || selection.isCollapsed) return null;
  const range = selection.getRangeAt(0);
  const blockOf = (node: Node) =>
    (node.nodeType === TEXT ? node.parentElement : (node as Element))?.closest('[data-block]');
  const block = blockOf(range.startContainer);
  if (!block || block !== blockOf(range.endContainer)) return null;
  const id = block.getAttribute('data-block') ?? '';
  const text = texts.get(id);
  if (text === undefined) return null;
  const start = offsetIn(block, range.startContainer, range.startOffset);
  const end = offsetIn(block, range.endContainer, range.endOffset);
  const quote = text.slice(start, end);
  if (quote.trim() === '') return null;
  const [prefix, suffix] = around(text, start, end);
  return { block_id: id, quote, prefix, suffix };
}
