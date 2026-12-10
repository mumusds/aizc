// T027's highlights in the reader (ADR-079 points 2, 7): the notes read with the item, those on the current version
// painted in the clean text where their quotes are, in their colours, and the colours read clearly in both themes.
import { CONTENT, ID, marks, note, OLD, reader, RESOURCE, unmount } from './annotated.testing.ts';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { afterEach, test } from 'node:test';
import { cascade, failures, last, pairsOf, type Theme } from './contrast.testing.ts';
import { rules, rulesOf, tokenBlocks } from './css.testing.ts';

afterEach(unmount);

test('the notes are read with the item and its text, then its versions; an item without text asks for none', async () => {
  const { asked } = await reader([]);
  assert.deepEqual(
    asked.filter((each) => each.includes('/resources/')),
    [
      `GET /resources/${ID}`,
      `GET /resources/${ID}/content`,
      `GET /resources/${ID}/annotations`,
      `GET /resources/${ID}/versions`, // the side column's versions (versions.test.tsx)
    ],
  );
  await unmount();
  const bare = await reader([], undefined, { ...RESOURCE, current_version_id: null, processing_state: 'queued' });
  assert.deepEqual(
    bare.asked.filter((each) => each.includes('/resources/')),
    [`GET /resources/${ID}`],
  );
});

test('the notes on the current version are painted where their quotes are, in their colours, in pieces across a mark', async () => {
  const { container } = await reader([
    note('n1', 'HNSW 建索', { prefix: '先用 ', color: 'green', note: '图索引' }), // crosses the struck mark's start at 8
    note('n8', '查询', { color: 'green' }), // crosses the inline code's end at 14
    note('n2', 'HNSW', { block_id: 'b_i', color: 'blue' }), // in a list item
    note('n3', 'hnsw', { block_id: 'b_c', color: 'pink' }), // in code, on its raw code
    note('n4', 'b^2', { block_id: 'b_m', color: 'none', note: '公式' }), // no colour, a note: underlined
    note('n5', 'b^2', { block_id: 'b_m', color: 'none' }), // no colour, no note: nothing shows but the mark
    note('n6', '没有的话'), // not in the text: not painted
    note('n7', 'HNSW', { version_id: OLD }, { anchor_state: 'needs_action' }), // on another version
  ]);
  assert.deepEqual(marks(container), [
    ['n1', 'hl hl--green hl--noted', 'HNSW '],
    ['n1', 'hl hl--green hl--noted', '建索'],
    ['n8', 'hl hl--green', '查'],
    ['n8', 'hl hl--green', '询'],
    ['n2', 'hl hl--blue', 'HNSW'],
    ['n3', 'hl hl--pink', 'hnsw'],
    ['n5', 'hl hl--none', 'b^2'], // n4 and n5 cover the same text: the one made last shows
  ]);
  const del = container.querySelector('.prose p del'); // the mark crossed keeps its own text, a piece of n1 in it
  assert.equal(del?.textContent, '建索引');
  assert.equal(del?.querySelector('mark')?.textContent, '建索');
  assert.equal(container.querySelector('.prose p > mark')?.textContent, 'HNSW ');
  assert.equal(container.querySelector('.prose p code mark')?.textContent, '查');
  assert.equal(container.querySelector('.prose p')?.textContent, CONTENT.blocks[1]?.text); // the text unchanged
  assert.equal(container.querySelector('.code code')?.textContent, 'index = hnsw.build()');
});

test('ADR-079 points 2 and 7: the highlights take 34% of their hue under the text and read clearly (AA)', () => {
  const entries = cascade(rulesOf(readFileSync(new URL('./reader.css', import.meta.url), 'utf8'), 'reader.css'));
  const value = (selector: string, property: string) => {
    const entry = entries.find((each) => each.selector === selector && each.context === '');
    return entry && last(entry, property);
  };
  const hues = { '.hl': 'amber', '.hl--green': 'green', '.hl--blue': 'blue', '.hl--pink': 'rose' };
  for (const [selector, hue] of Object.entries(hues))
    assert.equal(value(selector, 'background'), `color-mix(in srgb, var(--hue-${hue}) 34%, transparent)`, selector);
  assert.equal(value('.hl', 'color'), 'inherit');
  assert.equal(value('.hl--none', 'background'), 'none');
  assert.match(value('.hl--none.hl--noted', 'text-decoration') ?? '', /^underline dotted/);
  const THEMES: Record<string, Theme> = {
    light: { dark: false, tokens: tokenBlocks.light },
    dark: { dark: true, tokens: { ...tokenBlocks.light, ...tokenBlocks.darkByChoice } },
  };
  const wanted = Object.keys(hues);
  const pairs = pairsOf(rules).filter((pair) => pair.entry.context === '' && wanted.includes(pair.entry.selector));
  assert.deepEqual([...new Set(pairs.map((pair) => pair.entry.selector))].sort(), [...wanted].sort());
  assert.deepEqual(failures(pairs, THEMES, rules), []);
});
