// T027's toolbar (ADR-079 points 4, 5): a selection within one anchored block of the clean text brings it, under that
// block; a colour or a note makes a highlight of the selection; a note waiting to be placed again is placed there.
import {
  failure,
  ID,
  json,
  marks,
  none,
  note,
  OLD,
  reader,
  settle,
  unmount,
  VERSION,
  zh,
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
  document.getSelection()?.removeAllRanges();
  await unmount();
});

/** The text node and the offset in it of the element's text at `offset` (its text nodes in order, marks and all). */
const at = (element: Element | null, offset: number): [Node, number] => {
  const walker = document.createTreeWalker(element as Element, 0x4);
  let left = offset;
  for (let node = walker.nextNode(); node !== null; node = walker.nextNode()) {
    const length = (node as Text).data.length;
    if (left <= length) return [node, left];
    left -= length;
  }
  throw new Error(`no offset ${offset} in ${element?.outerHTML.slice(0, 100)}`);
};
/** Selects the elements' text from `from` in `start` to `to` in `end`, and tells the page. */
async function select(start: Element | null, from: number, end: Element | null = start, to = from) {
  await act(async () => {
    const range = document.createRange();
    range.setStart(...at(start, from));
    range.setEnd(...at(end, to));
    const selection = document.getSelection() as Selection;
    selection.removeAllRanges();
    selection.addRange(range);
    document.dispatchEvent(new dom.window.Event('selectionchange'));
  });
}
async function unselect() {
  await act(async () => {
    document.getSelection()?.removeAllRanges();
    document.dispatchEvent(new dom.window.Event('selectionchange'));
  });
}
async function press(key: string) {
  await act(async () => {
    document.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key, bubbles: true }));
  });
}
const toolbar = () => document.querySelector('[role="toolbar"]');
/** Asserts the toolbar is shown, and is the one this selector finds. */
const under = (container: HTMLElement, selector: string, what: string) => {
  const shown = toolbar();
  assert.ok(shown !== null && shown === container.querySelector(selector), what);
};
const named = (label: string) => toolbar()?.querySelector(`[aria-label="${label}"]`);
const withColour = (colour: 'yellow' | 'green' | 'blue' | 'pink') =>
  zh['reader.highlight.with'].replace('{color}', zh[`reader.color.${colour}`]);
const button = (within: Element | null | undefined, label: string) =>
  [...(within?.querySelectorAll('button') ?? [])].find((each) => each.textContent === label);
const dialog = () => document.querySelector('[role="dialog"]');
/** How many notices say this. */
const said = (key: 'reader.annotation.failed' | 'reader.annotation.changed') =>
  [...document.querySelectorAll('.toasts > *')].filter((each) => each.textContent === zh[key]).length;
const paragraph = (container: HTMLElement) => container.querySelector('p[data-block="b_p"]');
const SUFFIX = ' 建索引，再查询。'; // after “HNSW” in the paragraph: all of it (under 32 characters)
type Sent = [string, string, unknown, string | null];

test('a selection within one anchored block brings the toolbar under that block; across blocks, in a table, none', async () => {
  const { container } = await reader([]);
  assert.deepEqual(
    [...container.querySelectorAll('[data-block]')].map((each) => [each.tagName, each.getAttribute('data-block')]),
    [
      ['H2', 'b_h'],
      ['P', 'b_p'],
      ['SPAN', 'b_i'],
      ['CODE', 'b_c'],
      ['PRE', 'b_m'],
      ['P', 'b_f'],
    ],
  );
  await select(paragraph(container), 3, paragraph(container), 7);
  under(container, 'p[data-block="b_p"] + .under > [role="toolbar"]', 'under it');
  assert.equal(toolbar()?.getAttribute('aria-label'), zh['reader.highlight.toolbar']);
  assert.deepEqual(
    [...(toolbar()?.querySelectorAll('button') ?? [])].map(
      (each) => each.getAttribute('aria-label') ?? each.textContent,
    ),
    [withColour('yellow'), withColour('green'), withColour('blue'), withColour('pink'), zh['reader.annotation.add']],
  );
  await press('Escape');
  none(toolbar(), 'Esc puts it away');
  await select(
    container.querySelector('span[data-block="b_i"]'),
    1,
    container.querySelector('code[data-block="b_c"]'),
    3,
  );
  none(toolbar(), 'across two blocks');
  await select(paragraph(container), 3, container.querySelector('span[data-block="b_i"]'), 2);
  none(toolbar(), 'across two blocks');
  await select(container.querySelector('td'), 0, container.querySelector('td'), 2);
  none(toolbar(), 'in a table');
  await select(paragraph(container), 2, paragraph(container), 3);
  none(toolbar(), 'all white space');
  await select(
    container.querySelector('code[data-block="b_c"]'),
    6,
    container.querySelector('code[data-block="b_c"]'),
    10,
  );
  under(container, '.code + .under > [role="toolbar"]', 'under the code box');
  await select(
    container.querySelector('span[data-block="b_i"]'),
    0,
    container.querySelector('span[data-block="b_i"]'),
    2,
  );
  under(container, 'span[data-block="b_i"] + .under > [role="toolbar"]', 'in the item');
  await unselect();
  none(toolbar(), 'gone with the selection');
});

test('the toolbar stays while it has the focus (a keyboard user tabbed to it), and goes when the text is put away', async () => {
  const { container, click } = await reader([]);
  await select(paragraph(container), 3, paragraph(container), 7);
  await act(async () => (named(withColour('green')) as HTMLElement).focus());
  await unselect();
  assert.ok(toolbar(), 'kept while focused');
  await act(async () => (document.activeElement as HTMLElement).blur());
  await select(paragraph(container), 3, paragraph(container), 7);
  await click(button(container.querySelector('.seg'), zh['reader.view.summary']));
  none(toolbar(), 'no text shown, no toolbar');
  await click(button(container.querySelector('.seg'), zh['reader.view.clean']));
  none(toolbar(), 'nor when the text is back, until a new selection');
});

test('a colour highlights the selection on the current version with the words around it; the toolbar goes', async () => {
  const sent: Sent[] = [];
  const { container, click } = await reader([], (method, body, headers, at) => {
    sent.push([method, at, JSON.parse(body ?? '{}'), headers.get('If-Match')]);
    return json(201, note(`n${8 + sent.length}`, 'HNSW', JSON.parse(body ?? '{}')));
  });
  await select(paragraph(container), 3, paragraph(container), 7);
  await click(named(withColour('green')));
  assert.deepEqual(sent, [
    [
      'POST',
      `/resources/${ID}/annotations`,
      {
        version_id: VERSION,
        block_id: 'b_p',
        quote: 'HNSW',
        prefix: '先用 ',
        suffix: SUFFIX,
        note: '',
        color: 'green',
      },
      null,
    ],
  ]);
  assert.deepEqual(marks(container), [['n9', 'hl hl--green', 'HNSW']]);
  assert.equal(container.querySelector('.aside .mini__quote')?.textContent, 'HNSW');
  none(toolbar(), 'put away');
  assert.equal(document.getSelection()?.rangeCount, 0, 'the selection with it');
  // A keyboard user, the focus on the button pressed: put away all the same.
  await select(paragraph(container), 0, paragraph(container), 2);
  await act(async () => (named(withColour('yellow')) as HTMLElement).focus());
  await click(document.activeElement);
  assert.equal(sent.length, 2);
  none(toolbar(), 'put away with the focus in it');
});

test('a highlight made after another selection was made leaves that one and its toolbar; placed, the same', async () => {
  const answers: ((response: Response) => void)[] = [];
  const page = await reader(
    [{ ...note('n7', '旧的原文', { version_id: OLD }), anchor_state: 'needs_action' }],
    () => new Promise<Response>((resolve) => answers.push(resolve)), // answered when the test says
  );
  const heading = page.container.querySelector('h2[data-block="b_h"]');
  const footnote = page.container.querySelector('p[data-block="b_f"]');
  await select(paragraph(page.container), 3, paragraph(page.container), 7);
  await page.click(named(withColour('green')));
  await select(heading, 0, heading, 2); // while the first is under way
  await act(async () => answers.shift()?.(json(201, note('n9', 'HNSW'))));
  await settle();
  assert.deepEqual(marks(page.container)[0], ['n9', 'hl hl--yellow', 'HNSW']);
  under(page.container, 'h2[data-block="b_h"] + .under > [role="toolbar"]', 'the new selection keeps its toolbar');
  assert.equal(document.getSelection()?.toString(), '第一');

  await page.click(button(page.container.querySelector('.aside__waiting'), zh['reader.annotation.place']));
  await page.click(button(toolbar(), zh['reader.annotation.place_here']));
  await select(footnote, 0, footnote, 2); // while the placing is under way
  await act(async () => answers.shift()?.(json(200, note('n7', '第一', { block_id: 'b_h' }, { revision: 2 }))));
  await settle();
  none(page.container.querySelector('.aside__waiting'), 'placed');
  under(page.container, '.prose__footnote + .under > [role="toolbar"]', 'the footnote keeps its toolbar');
  assert.equal(document.getSelection()?.toString(), '脚注');
});

test('a highlight refused says so and keeps the toolbar; one that no longer fits (409, 422) reads the item again', async () => {
  let status = 500;
  const page = await reader([], () => failure(status, 'refused'));
  for (const [n, each] of [500, 409, 422].entries()) {
    status = each;
    page.relist([note(`n${each}`, '先用')]); // what is read again
    await select(paragraph(page.container), 3, paragraph(page.container), 7);
    const before = page.asked.length;
    await page.click(named(withColour('yellow')));
    const again = [`GET /resources/${ID}`, `GET /resources/${ID}/content`, `GET /resources/${ID}/annotations`];
    assert.deepEqual(page.asked.slice(before), [`POST /resources/${ID}/annotations`, ...(each === 500 ? [] : again)]);
    assert.equal(said('reader.annotation.failed'), n + 1, String(each));
    if (each === 500) assert.ok(toolbar(), 'kept: the selection is still there');
    else assert.deepEqual(marks(page.container), [[`n${each}`, 'hl hl--yellow', '先用']], 'the item as it is now');
  }
});

test('“Add note” asks for the note, not empty, in a colour; a failure keeps what was written', async () => {
  const sent: unknown[] = [];
  let status = 500;
  const page = await reader([], (_method, body) => {
    sent.push(JSON.parse(body ?? '{}'));
    return status === 201 ? json(201, note('n9', 'HNSW', JSON.parse(body ?? '{}'))) : failure(status, 'refused');
  });
  await select(paragraph(page.container), 3, paragraph(page.container), 7);
  await page.click(button(toolbar(), zh['reader.annotation.add']));
  none(toolbar(), 'not under the dialog');
  await select(paragraph(page.container), 0, paragraph(page.container), 2); // a selection kept behind it (Firefox)
  none(toolbar(), 'not under the dialog, whatever is selected');
  assert.equal(dialog()?.querySelector('h2')?.textContent, zh['reader.annotation.add_title']);
  assert.equal(dialog()?.querySelector('q')?.textContent, 'HNSW');
  assert.ok((dialog()?.querySelector('input[value="yellow"]') as HTMLInputElement).checked);
  await page.click(dialog()?.querySelector('button[type="submit"]'));
  assert.equal(dialog()?.querySelector('.field__error')?.textContent, zh['reader.annotation.required']);
  assert.deepEqual(sent, [], 'nothing sent without a note');
  const area = dialog()?.querySelector('textarea') as HTMLTextAreaElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(dom.window.HTMLTextAreaElement.prototype, 'value')?.set?.call(area, '  图索引 ');
    area.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
  });
  await page.click(dialog()?.querySelector('input[value="pink"]'));
  await page.click(dialog()?.querySelector('button[type="submit"]'));
  assert.equal(dialog()?.querySelector('[role="alert"]')?.textContent, zh['reader.annotation.failed']);
  assert.equal(said('reader.annotation.failed'), 0, 'said in the dialog, not again');
  assert.equal((dialog()?.querySelector('textarea') as HTMLTextAreaElement).value, '  图索引 ', 'kept');
  status = 201;
  await page.click(dialog()?.querySelector('button[type="submit"]'));
  const made = { version_id: VERSION, block_id: 'b_p', quote: 'HNSW', prefix: '先用 ', suffix: SUFFIX };
  assert.deepEqual(sent, [
    { ...made, note: '图索引', color: 'pink' },
    { ...made, note: '图索引', color: 'pink' },
  ]);
  none(dialog(), 'closed once made');
  assert.deepEqual(marks(page.container), [['n9', 'hl hl--pink hl--noted', 'HNSW']]);
  assert.equal(page.container.querySelector('.aside .mini small')?.textContent, '图索引');
});

test('a drag over a highlight selects its text and opens nothing; a click opens it', async () => {
  const { container, click } = await reader([note('n1', 'HNSW')]);
  const mark = container.querySelector('mark[data-annotation="n1"]');
  await select(mark, 1, mark, 3);
  await click(mark);
  none(dialog(), 'a drag');
  assert.ok(toolbar(), 'the selection has its toolbar');
  await unselect();
  await click(mark);
  assert.equal(dialog()?.querySelector('h2')?.textContent, zh['reader.annotation.edit_title']);
});

test('the notes waiting to be placed again are listed apart; Place again, then a selection, puts one there', async () => {
  const sent: Sent[] = [];
  const answer = (body: string | undefined) => json(200, note('n7', 'HNSW', JSON.parse(body ?? '{}'), { revision: 5 }));
  const waiting = note('n7', '旧的原文', { version_id: OLD, note: '旧批注', color: 'blue' }, { revision: 4 });
  const page = await reader(
    [note('n1', '查询'), { ...waiting, anchor_state: 'needs_action' }],
    (method, body, headers, at) => {
      sent.push([method, at, JSON.parse(body ?? '{}'), headers.get('If-Match')]);
      return answer(body);
    },
  );
  const aside = page.container.querySelector('.aside') as Element;
  assert.equal(aside.querySelector('.aside__sub')?.textContent, zh['reader.annotation.needs_action']);
  const hint = () => aside.querySelector('.aside__sub + .aside__hint')?.textContent;
  assert.equal(hint(), zh['reader.annotation.needs_action_help']);
  const rows = [...aside.querySelectorAll('.mini')].filter((row) => row.closest('.aside__versions') === null);
  assert.deepEqual(
    rows.map((row) => [row.querySelector('q')?.textContent, row.querySelector('small')?.textContent ?? null]),
    [
      ['查询', null],
      ['旧的原文', '旧批注'],
    ],
  );
  const place = button(rows[1], zh['reader.annotation.place']) as HTMLButtonElement;
  assert.ok(rows[1]?.querySelector(`[aria-label="${zh['reader.annotation.delete']}"]`), 'it can be deleted');
  await page.click(place);
  assert.equal(place.getAttribute('aria-pressed'), 'true');
  assert.equal(hint(), zh['reader.annotation.place_help']);
  await press('Escape');
  assert.equal(place.getAttribute('aria-pressed'), 'false', 'Esc stops it');
  assert.equal(hint(), zh['reader.annotation.needs_action_help']);
  await select(paragraph(page.container), 3, paragraph(page.container), 7);
  none(button(toolbar(), zh['reader.annotation.place_here']) ?? null, 'nothing to place');
  await page.click(place);
  await page.click(place);
  assert.equal(place.getAttribute('aria-pressed'), 'false', 'pressed again, it stops');
  await page.click(place);
  await select(paragraph(page.container), 3, paragraph(page.container), 7);
  await page.click(button(toolbar(), zh['reader.annotation.place_here']));
  assert.deepEqual(sent, [
    [
      'PATCH',
      '/annotations/n7',
      {
        version_id: VERSION,
        block_id: 'b_p',
        quote: 'HNSW',
        prefix: '先用 ',
        suffix: SUFFIX,
        note: '旧批注',
        color: 'blue',
      },
      '"4"',
    ],
  ]);
  none(aside.querySelector('.aside__sub'), 'none waiting');
  assert.deepEqual(
    [...aside.querySelectorAll('.mini q')].map((each) => each.textContent), // the versions have no quotes
    ['查询', 'HNSW'],
  );
  assert.deepEqual(marks(page.container)[0], ['n7', 'hl hl--blue hl--noted', 'HNSW']);
  none(toolbar(), 'put away');
  await select(paragraph(page.container), 0, paragraph(page.container), 2);
  assert.ok(toolbar(), 'a new selection');
  none(button(toolbar(), zh['reader.annotation.place_here']) ?? null, 'nothing waits to be placed');
});

test('a placing refused for its revision reads the notes again; one that no longer fits, the item; any other, says so', async () => {
  let status = 412;
  const waiting = note('n7', '旧的原文', { version_id: OLD }, { anchor_state: 'needs_action' });
  const page = await reader([waiting], () => failure(status, 'refused'));
  const notes = [`GET /resources/${ID}/annotations`];
  const item = [`GET /resources/${ID}`, `GET /resources/${ID}/content`, ...notes];
  for (const [each, again, changed, failed] of [
    [412, notes, 1, 0],
    [409, item, 1, 1],
    [422, item, 1, 2],
    [500, [], 1, 3],
  ] as const) {
    status = each;
    await page.click(button(page.container.querySelector('.aside'), zh['reader.annotation.place']));
    await select(paragraph(page.container), 3, paragraph(page.container), 7);
    const before = page.asked.length;
    await page.click(button(toolbar(), zh['reader.annotation.place_here']));
    assert.deepEqual(page.asked.slice(before), ['PATCH /annotations/n7', ...again], String(each));
    assert.deepEqual(
      [said('reader.annotation.changed'), said('reader.annotation.failed')],
      [changed, failed],
      String(each),
    );
    await press('Escape');
  }
});

test('ADR-079 point 4: the toolbar lies over the text after its block, which does not move', () => {
  const entries = cascade(rulesOf(readFileSync(new URL('./reader.css', import.meta.url), 'utf8'), 'reader.css'));
  const value = (selector: string, property: string) => {
    const entry = entries.find((each) => each.selector === selector && each.context === '');
    return entry && last(entry, property);
  };
  assert.deepEqual([value('.under', 'position'), value('.under', 'height')], ['relative', '0']);
  assert.deepEqual([value('.toolbar', 'position'), value('.toolbar', 'left')], ['absolute', '0']);
  assert.equal(value('.toolbar', 'background'), 'var(--bg-raised)');
});
