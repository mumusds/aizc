// Where the reader paints a highlight (T027, ADR-078 point 2, ADR-079 point 2): the anchored blocks and their text as
// the server reads them, the quote found within its words around it else where it first is, and the pieces of a text
// cut at each highlight's edges.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { type Annotation, anchoredTexts, located, painted, pieces } from './annotations.ts';
import type { Block } from './Prose.tsx';

const block = (id: string, type: string, text = '', attrs: Record<string, unknown> = {}, children: Block[] = []) => ({
  id,
  type,
  text,
  attrs,
  children,
});
const anchor = (quote: string, prefix = '', suffix = '') => ({
  version_id: 'v1',
  block_id: 'b_p',
  quote,
  prefix,
  suffix,
  note: '',
  color: 'yellow' as const,
});

test('the anchored blocks and their text: code by its raw code, nested ones too, none excluded or within one', () => {
  const texts = anchoredTexts([
    block('b_h', 'heading', '标题'),
    block('b_l', 'list', '', {}, [block('b_i', 'list_item', '项', {}, [block('b_n', 'paragraph', '嵌套')])]),
    block('b_c', 'code', '块文字', { raw_code: 'x  =  1' }),
    block('b_t', 'table', 'a\tb'),
    block('b_img', 'image', '图'),
    block('b_m', 'math', 'e=mc^2'),
    block('b_f', 'footnote', '脚注'),
    block('b_x', 'paragraph', '排除的', { excluded: true }),
    block('b_xl', 'list', '', { excluded: true }, [block('b_xi', 'list_item', '排除的项')]),
    block('b_q', 'quote', '', {}, [block('b_qp', 'paragraph', '引用')]),
  ]);
  assert.deepEqual(
    [...texts],
    [
      ['b_h', '标题'],
      ['b_i', '项'],
      ['b_n', '嵌套'],
      ['b_c', 'x  =  1'],
      ['b_m', 'e=mc^2'],
      ['b_f', '脚注'],
      ['b_qp', '引用'],
    ],
  );
});

test('a quote is found within its words around it, else where it first is, else nowhere', () => {
  const text = '先用 HNSW 建索引，再用 HNSW 查询';
  assert.deepEqual(located(text, anchor('HNSW', '再用 ', ' 查询')), [15, 19]); // framed: the second
  assert.deepEqual(located(text, anchor('HNSW', '别的 ', '')), [3, 7]); // words that are not there: the first
  assert.equal(located(text, anchor('没有')), null);
  assert.equal(located(text, anchor('')), null); // an empty quote is nowhere
});

test('the highlights painted are those on the version shown, found in an anchored block, in the order made', () => {
  const blocks = [block('b_p', 'paragraph', '一段 HNSW 文字'), block('b_t', 'table', 'HNSW')];
  const note = (id: string, version: string, block_id: string, quote: string, extra = {}): Annotation => ({
    id,
    resource_id: 'r',
    anchor: { ...anchor(quote), version_id: version, block_id, ...extra },
    anchor_state: 'exact',
    revision: 1,
  });
  const shown = painted(
    blocks,
    [
      note('a', 'v1', 'b_p', 'HNSW', { color: 'green', note: '注' }),
      note('b', 'v2', 'b_p', 'HNSW'), // another version
      note('c', 'v1', 'b_t', 'HNSW'), // a table is not anchored
      note('d', 'v1', 'b_none', 'HNSW'), // no such block
      note('e', 'v1', 'b_p', '没有'), // not in the text
      note('f', 'v1', 'b_p', '文字'),
    ],
    'v1',
  );
  assert.deepEqual(
    [...shown],
    [
      [
        'b_p',
        [
          { id: 'a', start: 3, end: 7, color: 'green', noted: true },
          { id: 'f', start: 8, end: 10, color: 'yellow', noted: false },
        ],
      ],
    ],
  );
});

test('a text is cut at each highlight edge within it; where two overlap, the one made last shows', () => {
  const a = { id: 'a', start: 2, end: 6, color: 'yellow' as const, noted: false };
  const b = { id: 'b', start: 4, end: 9, color: 'blue' as const, noted: false };
  assert.deepEqual(
    pieces(0, 10, [a, b]).map(([start, end, over]) => [start, end, over?.id ?? null]),
    [
      [0, 2, null],
      [2, 4, 'a'],
      [4, 6, 'b'],
      [6, 9, 'b'],
      [9, 10, null],
    ],
  );
  // Within a mark's own stretch (3 to 5): only the edges inside it cut.
  assert.deepEqual(
    pieces(3, 5, [a, b]).map(([start, end, over]) => [start, end, over?.id ?? null]),
    [
      [3, 4, 'a'],
      [4, 5, 'b'],
    ],
  );
  assert.deepEqual(pieces(5, 5, [a]), []);
});
