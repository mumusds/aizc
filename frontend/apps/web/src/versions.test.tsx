// T027's versions (ADR-079 point 6): the side column lists them; View shows an old one, read only, with its notes;
// "Make current" activates it under the item's revision, then everything is read again.
import {
  failure,
  ID,
  json,
  marks,
  none,
  note,
  OLD,
  OLD_CONTENT,
  reader,
  RESOURCE,
  unmount,
  VERSIONS,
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

/** When a version was made, as the page writes it in Chinese: its date and time. */
const when = (at: string) =>
  new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(at));
const section = (container: HTMLElement) => container.querySelector('.aside > .aside__versions');
/** Each listed version: its time (written, and as data), its parser, and its mark or button. */
const listed = (container: HTMLElement) =>
  [...(section(container)?.querySelectorAll('.mini') ?? [])].map((row) => [
    row.querySelector('time')?.textContent,
    row.querySelector('time')?.getAttribute('datetime'),
    row.querySelector('small')?.textContent,
    row.querySelector('.pill, .btn')?.textContent,
  ]);
const button = (within: Element | null | undefined, label: string) =>
  [...(within?.querySelectorAll('button') ?? [])].find((each) => each.textContent === label);
const view = (container: HTMLElement) => button(section(container), zh['reader.version.view']);
const bar = (container: HTMLElement) => container.querySelector('.version-bar');
const said = (key: keyof typeof zh) =>
  [...document.querySelectorAll('.toasts > *')].filter((each) => each.textContent === zh[key]).length;
const heading = (container: HTMLElement) => container.querySelector('.prose h2')?.textContent;
const OLD_AT = VERSIONS[1]?.created_at as string;
const waiting = note(
  'n7',
  '旧的原文',
  { version_id: OLD, block_id: 'b_q', note: '旧批注' },
  { anchor_state: 'needs_action' },
);

test('the versions are listed in the order given, each with its date and time and parser; the current one marked', async () => {
  const { container, asked } = await reader([], undefined, RESOURCE, (at) =>
    at === `/resources/${ID}/versions` ? json(200, { items: [...VERSIONS].reverse() }) : undefined,
  );
  assert.equal(asked.filter((each) => each === `GET /resources/${ID}/versions`).length, 1);
  assert.equal(section(container)?.querySelector('h3')?.textContent, zh['reader.versions']);
  assert.ok(container.querySelector('.aside > section + .aside__versions'), 'after the notes');
  const [current, old] = VERSIONS;
  assert.deepEqual(listed(container), [
    [when(OLD_AT), OLD_AT, old?.parser_version, zh['reader.version.view']],
    [when(current?.created_at as string), current?.created_at, current?.parser_version, zh['reader.version.current']],
  ]);
  assert.match(when(OLD_AT), /\d{1,2}:\d{2}/, 'a time of day as well as the date');
  assert.equal(view(container)?.getAttribute('aria-pressed'), 'false');

  await unmount();
  const failed = await reader([], undefined, RESOURCE, (at) =>
    at === `/resources/${ID}/versions` ? failure(500, 'internal') : undefined,
  );
  assert.equal(section(failed.container)?.querySelector('h3')?.textContent, zh['reader.versions']);
  assert.deepEqual(listed(failed.container), [], 'a list not read: the heading only');
});

test('View shows an old version read only: its text and the notes on it, a notice with its time, no toolbar', async () => {
  const { container, asked, click } = await reader([note('n1', 'HNSW'), waiting]);
  assert.deepEqual(marks(container), [['n1', 'hl hl--yellow', 'HNSW']]);
  none(bar(container), 'none on the current version');
  const before = asked.length;
  await click(view(container));
  assert.deepEqual(asked.slice(before), [`GET /resources/${ID}/content?version_id=${OLD}`]);
  assert.equal(heading(container), '旧的一节');
  assert.equal(container.querySelector('.toc a[href^="#h-"]')?.textContent, '旧的一节', 'its contents');
  assert.deepEqual(marks(container), [['n7', 'hl hl--yellow hl--noted', '旧的原文']]);
  assert.equal(
    bar(container)?.querySelector('span')?.textContent,
    zh['reader.version.old'].replace('{time}', when(OLD_AT)),
  );
  assert.deepEqual(
    [...(bar(container)?.querySelectorAll('button') ?? [])].map((each) => each.textContent),
    [zh['reader.version.restore'], zh['reader.version.back']],
  );
  assert.equal(view(container)?.getAttribute('aria-pressed'), 'true');
  // The notes listed are still the current version's: nothing of theirs in this text to go to.
  assert.equal(container.querySelector<HTMLButtonElement>('.aside .mini__quote')?.textContent, 'HNSW');
  assert.equal(container.querySelector<HTMLButtonElement>('.aside .mini__quote')?.disabled, true);
  // No toolbar over an old version's text.
  await act(async () => {
    const text = container.querySelector('.prose h2')?.firstChild as Node;
    const range = document.createRange();
    range.setStart(text, 0);
    range.setEnd(text, 2);
    document.getSelection()?.removeAllRanges();
    document.getSelection()?.addRange(range);
    document.dispatchEvent(new dom.window.Event('selectionchange'));
  });
  none(document.querySelector('[role="toolbar"]'), 'no toolbar');

  await click(button(bar(container), zh['reader.version.back']));
  none(bar(container), 'back on the current version');
  assert.equal(heading(container), '第一节');
  assert.deepEqual(marks(container), [['n1', 'hl hl--yellow', 'HNSW']]);
  assert.equal(view(container)?.getAttribute('aria-pressed'), 'false');
  assert.equal(asked.length, before + 1, 'the current version as it was, not read again');
});

test('an old version shows no image retry: the retry fetches the current version', async () => {
  const attrs = { image_state: 'missing', artifact_id: null, alt: '流程图', src: 'https://example.com/a.png' };
  const image = { id: 'b_img', type: 'image', text: '', attrs, children: [], origin: { locator: '/' } };
  const old = { ...OLD_CONTENT, blocks: [{ ...image, content_hash: '0'.repeat(64) }] };
  const { container, click } = await reader([], undefined, RESOURCE, (at) =>
    at === `/resources/${ID}/content?version_id=${OLD}` ? json(200, old) : undefined,
  );
  await click(view(container));
  assert.equal(container.querySelectorAll('.prose .figure__missing').length, 1, 'the image is said to be missing');
  none(container.querySelector('.prose .figure__missing button'), 'with no retry');
});

test('a waiting note opens the version it was on, read again with the list when the list was not read', async () => {
  let lists = 0;
  const { container, asked, click } = await reader([note('n1', 'HNSW'), waiting], undefined, RESOURCE, (at) =>
    at === `/resources/${ID}/versions` && (lists += 1) === 1 ? failure(500, 'internal') : undefined,
  );
  assert.deepEqual(listed(container), []);
  const row = container.querySelector('.aside__waiting .mini');
  const before = asked.length;
  await click(button(row, zh['reader.annotation.view_version']));
  assert.deepEqual(asked.slice(before).sort(), [
    `GET /resources/${ID}/content?version_id=${OLD}`,
    `GET /resources/${ID}/versions`,
  ]);
  assert.deepEqual(marks(container), [['n7', 'hl hl--yellow hl--noted', '旧的原文']]);
  assert.equal(
    bar(container)?.querySelector('span')?.textContent,
    zh['reader.version.old'].replace('{time}', when(OLD_AT)),
  );
  assert.equal(listed(container).length, 2, 'the list read with it');
  // Listed now: the next one is not read again.
  await click(button(bar(container), zh['reader.version.back']));
  const then = asked.length;
  await click(button(row, zh['reader.annotation.view_version']));
  assert.deepEqual(asked.slice(then), [`GET /resources/${ID}/content?version_id=${OLD}`]);
});

test('an old version not read says so, and the current one stays', async () => {
  const page = await reader([note('n1', 'HNSW')], undefined, RESOURCE, (at) =>
    at === `/resources/${ID}/content?version_id=${OLD}` ? failure(500, 'internal') : undefined,
  );
  await page.click(view(page.container));
  assert.equal(said('reader.failed'), 1);
  none(bar(page.container), 'still the current version');
  assert.equal(heading(page.container), '第一节');
  assert.deepEqual(marks(page.container), [['n1', 'hl hl--yellow', 'HNSW']]);
  assert.equal(view(page.container)?.getAttribute('aria-pressed'), 'false');
});

test('a note on a version the list does not have: no time to say, so it is not shown', async () => {
  const elsewhere = 'a0000000-0000-4000-8000-000000000000';
  const lost = note('n8', '旧的原文', { version_id: elsewhere, block_id: 'b_q' }, { anchor_state: 'needs_action' });
  const page = await reader([lost], undefined, RESOURCE, (at) =>
    at === `/resources/${ID}/content?version_id=${elsewhere}` ? json(200, OLD_CONTENT) : undefined,
  );
  await page.click(button(page.container.querySelector('.aside__waiting'), zh['reader.annotation.view_version']));
  assert.ok(page.asked.includes(`GET /resources/${ID}/content?version_id=${elsewhere}`));
  assert.equal(said('reader.failed'), 1);
  none(bar(page.container), 'still the current version');
  assert.equal(heading(page.container), '第一节');
});

test('Make current activates the version under the item’s revision, then reads the item, its notes and versions', async () => {
  let resource: object = RESOURCE;
  const sent: [string, string, string | null][] = [];
  const { container, asked, click } = await reader(
    [],
    (method, _body, headers, at) => {
      sent.push([method, at, headers.get('If-Match')]);
      resource = { ...RESOURCE, current_version_id: OLD, revision: 4 };
      return json(200, resource);
    },
    RESOURCE,
    (at) => (at === `/resources/${ID}` ? json(200, resource) : undefined),
  );
  await click(view(container));
  const before = asked.length;
  await click(button(bar(container), zh['reader.version.restore']));
  assert.deepEqual(sent, [['POST', `/resources/${ID}/versions/${OLD}/activate`, '"3"']]);
  assert.deepEqual(asked.slice(before), [
    `POST /resources/${ID}/versions/${OLD}/activate`,
    `GET /resources/${ID}`,
    `GET /resources/${ID}/content`,
    `GET /resources/${ID}/annotations`,
    `GET /resources/${ID}/versions`,
  ]);
  none(bar(container), 'the version made current is shown as the current one');
  assert.equal(said('reader.version.restored'), 1);
});

test('a version made current elsewhere first (412) reads again and keeps the old one shown; any other failure says so', async () => {
  let revision = 3;
  let status = 412;
  const sent: (string | null)[] = [];
  const { container, asked, click } = await reader(
    [],
    (_method, _body, headers) => {
      sent.push(headers.get('If-Match'));
      revision = 5; // changed elsewhere
      return failure(status, 'refused');
    },
    RESOURCE,
    (at) => (at === `/resources/${ID}` ? json(200, { ...RESOURCE, revision }) : undefined),
  );
  await click(view(container));
  let before = asked.length;
  await click(button(bar(container), zh['reader.version.restore']));
  assert.deepEqual(asked.slice(before), [
    `POST /resources/${ID}/versions/${OLD}/activate`,
    `GET /resources/${ID}`,
    `GET /resources/${ID}/content`,
    `GET /resources/${ID}/annotations`,
  ]);
  assert.equal(said('reader.version.changed'), 1);
  assert.equal(heading(container), '旧的一节', 'the old version still shown');
  assert.ok(bar(container), 'and can be made current again');

  status = 500;
  before = asked.length;
  await click(button(bar(container), zh['reader.version.restore']));
  assert.deepEqual(sent, ['"3"', '"5"'], 'the second time under the revision read again');
  assert.deepEqual(asked.slice(before), [`POST /resources/${ID}/versions/${OLD}/activate`]);
  assert.equal(said('reader.version.failed'), 1);
  assert.equal(said('reader.version.changed'), 1);
  assert.ok(bar(container), 'still shown');
});

test('a version made current elsewhere, read again after a 412, is shown as the current one', async () => {
  let resource: object = RESOURCE;
  let lists = 0;
  const { container, asked, click } = await reader(
    [],
    () => {
      resource = { ...RESOURCE, current_version_id: OLD, revision: 4 }; // the other tab was first
      return failure(412, 'precondition_failed');
    },
    RESOURCE,
    (at) => {
      if (at === `/resources/${ID}`) return json(200, resource);
      if (at === `/resources/${ID}/versions` && (lists += 1) > 1) return failure(503, 'unavailable');
      return undefined;
    },
  );
  await click(view(container));
  assert.equal(listed(container).length, 2);
  const before = asked.length;
  await click(button(bar(container), zh['reader.version.restore']));
  assert.equal(said('reader.version.changed'), 1);
  none(bar(container), 'not old any more');
  assert.ok(asked.slice(before).includes(`GET /resources/${ID}/versions`), 'its versions read again');
  assert.deepEqual(listed(container), [], 'not read this time: the heading only, not the list as it was');
});

test('the notice of an old version is the prototype’s banner, in the warning tone', () => {
  const entries = cascade(rulesOf(readFileSync(new URL('./reader.css', import.meta.url), 'utf8'), 'reader.css'));
  const value = (selector: string, property: string) => {
    const entry = entries.find((each) => each.selector === selector && each.context === '');
    return entry && last(entry, property);
  };
  assert.deepEqual(
    ['display', 'align-items', 'gap', 'background', 'color', 'font-size'].map((each) => value('.version-bar', each)),
    ['flex', 'center', 'var(--s-3)', 'var(--warn-soft)', 'var(--text)', 'var(--fs-sm)'],
  );
  assert.equal(value('.version-bar > span', 'flex'), '1', 'its buttons at the end');
});
