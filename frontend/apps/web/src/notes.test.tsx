// T027's notes in the reader's side column (ADR-079 points 1, 3): the side column, the list of the notes on the current
// version, going to their highlights, their change and their removal under If-Match, and the layout.
import {
  failure,
  ID,
  json,
  note,
  OLD,
  reader,
  RESOURCE,
  unmount,
  VERSION,
  zh,
  none,
  type Answer,
} from './annotated.testing.ts';
import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { afterEach, test } from 'node:test';
import { act } from 'react';
import { cascade, last } from './contrast.testing.ts';
import { rulesOf } from './css.testing.ts';

const { document } = dom.window;
afterEach(async () => {
  await unmount();
  Reflect.deleteProperty(dom.window.HTMLElement.prototype, 'scrollIntoView');
});

/** Each row of the side column's notes: its quote, its note (null: none shown), and its two buttons' names. */
const rows = (container: HTMLElement) =>
  [...container.querySelectorAll('.aside .mini')]
    .filter((row) => row.closest('.aside__waiting') === null) // those waiting to be placed again: toolbar.test.tsx
    .filter((row) => row.closest('.aside__versions') === null) // the versions: versions.test.tsx
    .map((row) => [
      row.querySelector('.mini__quote')?.textContent,
      row.querySelector('small')?.textContent ?? null,
      row.querySelector('.btn')?.textContent,
      row.querySelector('.tag__x')?.getAttribute('aria-label'),
    ]);
const row = (quote: string, text: string | null = null) => [
  quote,
  text,
  zh['reader.annotation.edit'],
  zh['reader.annotation.delete'],
];
const dialog = () => document.querySelector('[role="dialog"]');

test('an item with text has the side column with its notes; one without text has none', async () => {
  const { container, asked } = await reader([]);
  const main = container.querySelector('main.reader.reader--aside');
  assert.deepEqual(
    [...(main?.children ?? [])].map((each) => `${each.tagName.toLowerCase()}.${each.className}`),
    ['nav.toc', 'article.', 'aside.aside'],
  );
  assert.equal(container.querySelector('.aside h3')?.textContent, zh['reader.annotations']);
  assert.equal(container.querySelector('.aside .aside__hint')?.textContent, zh['reader.annotations.empty']);
  assert.ok(asked.includes(`GET /resources/${ID}/annotations`));
  await unmount();
  const bare = await reader([], undefined, { ...RESOURCE, current_version_id: null, processing_state: 'queued' });
  none(bare.container.querySelector('.aside'), 'no side column without text');
  assert.ok(!bare.container.querySelector('main.reader')?.classList.contains('reader--aside'));
  assert.ok(!bare.asked.includes(`GET /resources/${ID}/annotations`)); // no version, no notes asked for
});

test('the side column lists the notes on the current version in the order made, each going to its highlight', async () => {
  const { container, click } = await reader([
    note('n1', 'HNSW', { note: '图索引', color: 'green' }),
    note('n6', '没有的话'),
    note('n7', 'HNSW', { version_id: OLD }, { anchor_state: 'needs_action' }), // waits for its user: listed elsewhere
  ]);
  assert.deepEqual(rows(container), [row('HNSW', '图索引'), row('没有的话')]);
  none(container.querySelector('.aside > section > .aside__hint'), 'no hint while there are notes');
  const dots = [...container.querySelectorAll('.aside > section > .mini .swatch-dot')].map((dot) => dot.className);
  assert.deepEqual(dots, ['swatch-dot hl hl--green', 'swatch-dot hl hl--yellow']);
  const [first, second] = [...container.querySelectorAll<HTMLButtonElement>('.aside .mini__quote')];
  assert.ok(second?.disabled, 'a note not found in the text has nowhere to go');
  const went: Element[] = [];
  Object.defineProperty(dom.window.HTMLElement.prototype, 'scrollIntoView', {
    configurable: true,
    value(this: Element) {
      went.push(this);
    },
  });
  await click(first);
  assert.equal(went.length, 1);
  assert.ok(went[0] === container.querySelector('mark[data-annotation="n1"]'), 'went to its highlight');
  // In the summary there is no highlight to go to.
  await click([...container.querySelectorAll('.seg button')].find((b) => b.textContent === zh['reader.view.summary']));
  assert.ok(
    container.querySelector<HTMLButtonElement>('.aside .mini__quote')?.disabled,
    'nowhere to go in the summary',
  );
  assert.equal(rows(container).length, 2, 'still listed');
});

test('a note is changed from its row or its highlight: its note and colour, under If-Match, the anchor as it was', async () => {
  const sent: [string, unknown, string | null][] = [];
  const { container, click } = await reader(
    [note('n1', 'HNSW', { prefix: '先用 ', note: '旧的' }, { revision: 3 })],
    (method, body, headers) => {
      sent.push([method, body && JSON.parse(body), headers.get('If-Match')]);
      const changed = JSON.parse(body ?? '{}');
      return json(200, note('n1', 'HNSW', changed, { revision: 4 }));
    },
  );
  await click(container.querySelector('mark[data-annotation="n1"]'));
  assert.equal(dialog()?.querySelector('h2')?.textContent, zh['reader.annotation.edit_title']);
  const area = dialog()?.querySelector('textarea') as HTMLTextAreaElement;
  assert.equal(area.value, '旧的');
  assert.ok((dialog()?.querySelector('input[value="yellow"]') as HTMLInputElement).checked);
  assert.equal(dialog()?.querySelector('q')?.textContent, 'HNSW'); // the quote, in the marks of the page's language
  await act(async () => {
    const set = Object.getOwnPropertyDescriptor(dom.window.HTMLTextAreaElement.prototype, 'value')?.set;
    set?.call(area, '新的');
    area.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
  });
  await click(dialog()?.querySelector('input[value="blue"]'));
  await click(dialog()?.querySelector('button[type="submit"]'));
  assert.deepEqual(sent, [
    [
      'PATCH',
      { version_id: VERSION, block_id: 'b_p', quote: 'HNSW', prefix: '先用 ', suffix: '', note: '新的', color: 'blue' },
      '"3"',
    ],
  ]);
  none(dialog(), 'the dialog closes once saved');
  assert.deepEqual(rows(container), [row('HNSW', '新的')]);
  assert.equal(container.querySelector('mark[data-annotation="n1"]')?.className, 'hl hl--blue hl--noted');
  // From its row, the change is the note it now is.
  await click(container.querySelector('.aside .mini .btn'));
  assert.equal((dialog()?.querySelector('textarea') as HTMLTextAreaElement).value, '新的');
});

test('a change refused for its revision reads the notes again and says so; another failure keeps the dialog open', async () => {
  let answer = () => failure(500, 'internal');
  const page = await reader([note('n1', 'HNSW', { note: '旧的' })], () => answer());
  await page.click(page.container.querySelector('.aside .mini .btn'));
  await page.click(dialog()?.querySelector('button[type="submit"]'));
  assert.ok(dialog(), 'kept open after a failure');
  assert.equal(dialog()?.querySelector('[role="alert"]')?.textContent, zh['reader.annotation.failed']);
  const cancel = [...(dialog()?.querySelectorAll('button') ?? [])].find((b) => b.textContent === zh['common.cancel']);
  await page.click(cancel);
  none(dialog(), 'Cancel closes it');
  await page.click(page.container.querySelector('.aside .mini .btn'));
  assert.equal(dialog()?.querySelector('[role="alert"]')?.textContent, '', 'opened again, no failure said');
  answer = () => failure(412, 'precondition_failed');
  page.relist([note('n1', 'HNSW', { note: '别处改的' }, { revision: 2 })]);
  const before = page.asked.length;
  await page.click(dialog()?.querySelector('button[type="submit"]'));
  none(dialog(), 'closed: the note it showed is old');
  assert.deepEqual(page.asked.slice(before), [`PATCH /annotations/n1`, `GET /resources/${ID}/annotations`]);
  assert.match(document.body.textContent ?? '', new RegExp(zh['reader.annotation.changed']));
  assert.deepEqual(rows(page.container), [row('HNSW', '别处改的')]);
});

test('a note is deleted under If-Match; one gone meanwhile (404) reads the notes again, another failure says so and keeps it', async () => {
  let answer: Answer = (method, _body, headers) => {
    assert.deepEqual([method, headers.get('If-Match')], ['DELETE', '"5"']);
    return json(200, { ok: true });
  };
  const page = await reader([note('n1', 'HNSW', {}, { revision: 5 }), note('n2', '查询')], (...args) =>
    answer(...args),
  );
  const remove = () =>
    page.click(page.container.querySelector(`.aside .mini [aria-label="${zh['reader.annotation.delete']}"]`));
  await remove();
  assert.deepEqual(rows(page.container), [row('查询')]);
  none(page.container.querySelector('mark[data-annotation="n1"]'), 'its highlight goes too');
  answer = () => failure(500, 'internal');
  await remove();
  assert.equal(rows(page.container).length, 1, 'kept');
  assert.match(document.body.textContent ?? '', new RegExp(zh['reader.annotation.failed']));
  answer = () => failure(404, 'not_found');
  page.relist([]);
  await remove();
  assert.deepEqual(rows(page.container), []);
  assert.match(document.body.textContent ?? '', new RegExp(zh['reader.annotation.changed']));
});

test('ADR-079 point 1: three columns with the side one; below 1100px one, the side column not kept in view', () => {
  const entries = cascade(rulesOf(readFileSync(new URL('./reader.css', import.meta.url), 'utf8'), 'reader.css'));
  const value = (selector: string, property: string, context = '') => {
    const entry = entries.find((each) => each.selector === selector && each.context === context);
    return entry && last(entry, property);
  };
  assert.equal(value('.reader--aside', 'grid-template-columns'), '200px minmax(0, var(--reader-max)) 280px');
  const narrow = '@media (max-width: 1100px)';
  assert.equal(value('.reader', 'grid-template-columns', narrow), 'minmax(0, var(--reader-max))');
  // Of the two equally specific rules, the narrow one is written later: one column, side column or not.
  const placed = (selector: string, context = '') =>
    entries
      .find((each) => each.selector === selector && each.context === context)
      ?.declarations.findLast((d) => d.property === 'grid-template-columns')?.order ?? NaN;
  assert.ok(placed('.reader', narrow) > placed('.reader--aside'), 'the narrow page is one column, side column or not');
  assert.equal(value('.aside', 'position'), 'sticky');
  assert.equal(value('.aside', 'position', narrow), 'static');
});
