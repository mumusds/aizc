// What a selection in the reader is (T027, ADR-079 point 4): its block, its quote, and up to 32 characters around it,
// counted as the server counts them (code points), its line breaks drawn as <br>.
import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { around, CONTEXT, offsetIn, selected } from './selected.ts';

const { document } = dom.window;

/** Markup in a fresh container; the selection set from (start node, offset) to (end node, offset). */
function page(html: string) {
  const root = document.body.appendChild(document.createElement('div'));
  root.innerHTML = html;
  const select = (start: Node, from: number, end: Node, to: number) => {
    const range = document.createRange();
    range.setStart(start, from);
    range.setEnd(end, to);
    const selection = document.getSelection() as Selection;
    selection.removeAllRanges();
    selection.addRange(range);
    return selection;
  };
  return { root, select, done: () => root.remove() };
}
const textOf = (element: Element | null | undefined, n = 0) => element?.childNodes[n] as Node;

test('a point is counted in its block: text before it, a <br> as a line break, marks and highlights as their text', () => {
  const { root, done } = page('<p data-block="b_p">ab<br>c<del>de<mark>f</mark></del>g</p>');
  const p = root.querySelector('p') as Element;
  assert.equal(offsetIn(p, textOf(p, 0), 1), 1); // a|b
  assert.equal(offsetIn(p, textOf(p, 2), 0), 3); // ab\n|c
  assert.equal(offsetIn(p, textOf(root.querySelector('mark')), 1), 7); // ab\ncde f|
  assert.equal(offsetIn(p, p, 3), 4); // before <del>: ab\nc|
  assert.equal(offsetIn(p, textOf(p, 4), 1), 8); // ...g|
  done();
});

test('the words around a quote are up to 32 characters each, counted in code points', () => {
  assert.equal(CONTEXT, 32);
  const emoji = '😀'.repeat(40);
  assert.deepEqual(around(`${emoji}目标${emoji}`, 80, 82), ['😀'.repeat(32), '😀'.repeat(32)]);
  assert.deepEqual(around('前文目标后文', 2, 4), ['前文', '后文']);
  assert.deepEqual(around('目标', 0, 2), ['', '']);
});

test('a selection within one anchored block gives its block, quote and words around it; others give none', () => {
  const { root, select, done } = page(
    '<p data-block="b_p">先用 HNSW<br>建索引</p><p data-block="b_q">别的块</p><table><tr><td>表格</td></tr></table>' +
      '<ul><li><span data-block="b_i">项</span><p data-block="b_n">嵌套</p></li></ul>',
  );
  const texts = new Map([
    ['b_p', '先用 HNSW\n建索引'],
    ['b_q', '别的块'],
    ['b_i', '项'],
    ['b_n', '嵌套'],
  ]);
  const [p, q] = [...root.querySelectorAll('p')];
  assert.deepEqual(selected(select(textOf(p, 0), 3, textOf(p, 2), 1), texts), {
    block_id: 'b_p',
    quote: 'HNSW\n建',
    prefix: '先用 ',
    suffix: '索引',
  });
  assert.equal(selected(select(textOf(p, 0), 3, textOf(q, 0), 1), texts), null); // across two blocks
  assert.equal(selected(select(textOf(p, 0), 2, textOf(p, 0), 3), texts), null); // all white space
  assert.equal(selected(select(textOf(p, 0), 3, textOf(p, 0), 3), texts), null); // collapsed
  const cell = textOf(root.querySelector('td'));
  assert.equal(selected(select(cell, 0, cell, 2), texts), null); // in a table: no block
  const [item, nested] = [textOf(root.querySelector('span')), textOf(root.querySelectorAll('p')[2])];
  assert.equal(selected(select(item, 0, nested, 1), texts), null); // from a list item into the block within it
  assert.equal(selected(select(nested, 0, nested, 2), texts)?.block_id, 'b_n');
  assert.equal(selected(select(textOf(q, 0), 0, textOf(q, 0), 2), new Map()), null); // a block not anchored
  assert.equal(selected(null, texts), null);
  document.getSelection()?.removeAllRanges();
  assert.equal(selected(document.getSelection(), texts), null); // nothing selected
  done();
});
