// T008's reader (ADR-074) at /item/<id>: the item's title, type, source and summary from getResource, its current version
// from getContent drawn through a fixed set of components (never HTML of its own), the contents, the three views, and
// what it says when there is nothing to show. docs/14 §5's measures come from the tokens.
import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { afterEach, test } from 'node:test';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { cascade, failures, last, pairsOf, type Theme } from './contrast.testing.ts';
import { rules, rulesOf, tokenBlocks, tokensCss } from './css.testing.ts';
import { catalogs } from './i18n.ts';
import { FOLLOW_FIRST_MS } from './probes.ts';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';

const { document } = dom.window;
const original = globalThis.fetch;
const zh = catalogs['zh-CN'];
const ID = '0b9a3d3e-6a51-4c8e-9d43-3f1c2a7e5b10';
const VERSION = '1c2d3e4f-5a6b-4c7d-8e9f-0a1b2c3d4e5f';
const ARTIFACT = '2d3e4f5a-6b7c-4d8e-9f0a-1b2c3d4e5f60';
const JOB = '3e4f5a6b-7c8d-4e9f-8a1b-2c3d4e5f6a70';
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

const RESOURCE = {
  id: ID,
  type: 'article',
  subtype: null,
  title: '向量检索入门',
  original_url: 'https://example.com/posts/vector',
  processing_state: 'ready',
  summary: '讲向量检索的基本做法。',
  current_version_id: VERSION,
  is_encrypted: false,
};
let n = 0;
const block = (type: string, text = '', attrs: Record<string, unknown> = {}, children: unknown[] = []) => ({
  id: `b_${(n += 1)}`,
  type,
  text,
  attrs,
  children,
  origin: { locator: '/' },
  content_hash: '0'.repeat(64),
});
const BLOCKS = [
  block('heading', '第一节', { level: 1 }),
  block('paragraph', '用 pgvector 与 链接 与 坏链接 与 删去 x2 <img src=x onerror=alert(1)>', {
    marks: [
      { type: 'code', start: 2, end: 10 },
      { type: 'link', start: 13, end: 15, href: 'https://example.com/a' },
      { type: 'link', start: 18, end: 21, href: 'javascript:alert(1)' },
      { type: 'del', start: 24, end: 26 },
      { type: 'sup', start: 28, end: 29 },
    ],
  }),
  block('heading', '细节', { level: 3 }),
  block('heading', '更细', { level: 4 }),
  block('heading', '藏起来的', { level: 2, excluded: true }),
  block('list', '', { ordered: true, start: 3 }, [
    block('list_item', '三'),
    block('list_item', '四'),
    block('list_item', '删掉的一项', { excluded: true }),
  ]),
  block('quote', '', {}, [block('paragraph', '引用的话')]),
  block('code', 'x', { raw_code: 'def f():\n    return 1', language: 'python' }),
  block('code', 'y', { raw_code: 'plain' }),
  block('table', '', {
    caption: '对比',
    cells: [
      [
        { text: '名', header: true, colspan: 2 },
        { text: '值', header: true },
      ],
      [{ text: 'a', header: false, rowspan: 2 }, { text: 'b' }, { text: 'c' }],
      [{ text: 'd' }, { text: 'e' }],
    ],
  }),
  block('image', '', { image_state: 'archived', artifact_id: ARTIFACT, alt: '架构图', caption: '图一' }),
  block('image', '', {
    image_state: 'missing',
    artifact_id: null,
    alt: '流程图',
    src: 'https://tracker.example/p.png',
  }),
  block('image', '', { image_state: 'excluded', artifact_id: null, alt: '广告', src: 'https://ads.example/a.png' }),
  block('paragraph', '折起来的', { folded: true }),
  block('paragraph', '排除的', { excluded: true }),
  block('divider'),
  block('math', 'a^2+b^2', { notation: 'tex' }),
  block('table', '', { cells: [[{ text: '单格' }]] }),
  // A mark crossing another's end is left out, its text kept (as in the Markdown export, ADR-072); line breaks kept.
  block('paragraph', 'abcdef\n第二行', {
    marks: [
      { type: 'del', start: 0, end: 3 },
      { type: 'sup', start: 2, end: 5 },
    ],
  }),
];
const CONTENT = {
  schema_version: '1.0',
  title: '向量检索入门',
  language: 'zh',
  source: { kind: 'manual', url: null, captured_at: '2026-12-09T00:00:00Z' },
  blocks: BLOCKS,
};

let mounted: (() => Promise<void>) | null = null;
afterEach(async () => {
  await mounted?.();
  mounted = null;
  globalThis.fetch = original;
  Reflect.deleteProperty(dom.window.navigator, 'clipboard');
  Reflect.deleteProperty(dom.window, 'matchMedia');
});

interface Answers {
  resource?: () => Response;
  content?: () => Response;
  refresh?: () => Response;
  job?: () => Response;
}

async function settle() {
  for (let i = 0; i < 5; i++) await act(async () => new Promise((done) => setTimeout(done, 0)));
}

/** The reader at `path`, signed in; getResource and getContent answered as given. */
async function reader(path = `/item/${ID}`, answers: Answers = {}) {
  const asked: string[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const at = url.replace('/api/v1', '');
    asked.push(`${init?.method ?? 'GET'} ${at}${init?.body ? ` ${String(init.body)}` : ''}`);
    if (at === '/auth/me') return json(200, { username: 'lin', csrf_token: 't', locale: 'zh-CN' });
    if (at === '/settings/preferences') return json(200, {});
    if (at === `/resources/${ID}`) return answers.resource?.() ?? json(200, RESOURCE);
    if (at === `/resources/${ID}/content`) return answers.content?.() ?? json(200, CONTENT);
    if (at === `/resources/${ID}/annotations`) return json(200, { items: [] }); // the notes' own tests: highlights.test.tsx, notes.test.tsx
    if (at === `/resources/${ID}/versions`) return json(200, { items: [] }); // the versions' own tests: versions.test.tsx
    if (at === `/resources/${ID}/refresh` && answers.refresh) return answers.refresh();
    if (at === `/jobs/${JOB}` && answers.job) return answers.job();
    throw new Error(`unexpected ${url}`);
  }) as typeof fetch;
  dom.window.history.replaceState(null, '', path);
  const container = document.body.appendChild(document.createElement('div'));
  const root = createRoot(container);
  await act(async () =>
    root.render(
      <Providers locale="zh-CN">
        <Root />
      </Providers>,
    ),
  );
  await settle();
  mounted = async () => {
    await act(async () => root.unmount());
    container.remove();
  };
  const click = (element: Element | null | undefined) =>
    act(async () => {
      assert.ok(element, 'nothing to click');
      (element as HTMLElement).click();
    });
  return { container, asked, click };
}

const prose = (container: HTMLElement) => container.querySelector('.prose') as HTMLElement;
/**
 * Asserts nothing is found. Not assert.equal(found, null): when that fails it prints the element, and with it the whole
 * jsdom document, which takes gigabytes; this prints the start of its markup.
 */
const none = (found: Element | null, what: string) =>
  assert.ok(found === null, `${what}: ${found?.outerHTML.slice(0, 200) ?? ''}`);

test('the item comes with its title, type, source and the model summary, its text drawn block by block', async () => {
  const { container, asked } = await reader();
  assert.deepEqual(
    asked.filter((each) => each.includes('/resources/')),
    [
      `GET /resources/${ID}`,
      `GET /resources/${ID}/content`,
      `GET /resources/${ID}/annotations`,
      `GET /resources/${ID}/versions`,
    ],
  );
  assert.equal(container.querySelector('h1.article__title')?.textContent, '向量检索入门');
  const meta = container.querySelector('.article__meta') as HTMLElement;
  assert.match(meta.textContent ?? '', new RegExp(zh['type.article']));
  const source = meta.querySelector('a.src') as HTMLAnchorElement;
  assert.equal(source.textContent, 'example.com');
  assert.deepEqual([source.href, source.target, source.rel], [RESOURCE.original_url, '_blank', 'noopener noreferrer']);
  assert.match(container.querySelector('.article__summary')?.textContent ?? '', /讲向量检索的基本做法/);

  const text = prose(container);
  assert.equal(text.querySelector('h2')?.id, `h-${BLOCKS[0]?.id}`);
  const paragraph = text.querySelector('p') as HTMLElement;
  assert.equal(paragraph.querySelector('code')?.textContent, 'pgvector');
  const links = [...paragraph.querySelectorAll('a')];
  assert.deepEqual(
    links.map((a) => [a.textContent, a.href, a.target, a.rel]),
    [['链接', 'https://example.com/a', '_blank', 'noopener noreferrer']],
  ); // a javascript: link is its text alone
  assert.match(paragraph.textContent ?? '', /坏链接/);
  assert.equal(paragraph.querySelector('del')?.textContent, '删去');
  assert.equal(paragraph.querySelector('sup')?.textContent, '2');
  assert.match(paragraph.textContent ?? '', /<img src=x onerror=alert\(1\)>/); // text, never markup
  assert.equal(text.querySelectorAll('img').length, 1);

  assert.deepEqual(
    [...text.querySelectorAll('h2, h3, h4, h5')].map((h) => [h.tagName, h.textContent]),
    [
      ['H2', '第一节'],
      ['H4', '细节'],
      ['H5', '更细'],
    ],
  ); // the title is the page's h1: a level-1 heading is an h2; the excluded one is not there
  const list = text.querySelector('ol') as HTMLOListElement;
  assert.deepEqual([list.start, [...list.children].map((li) => li.textContent)], [3, ['三', '四']]);
  assert.equal(text.querySelector('blockquote')?.textContent, '引用的话');
  const codes = [...text.querySelectorAll('.code')];
  assert.deepEqual(
    codes.map((code) => [code.querySelector('.code__head .mono')?.textContent, code.querySelector('pre')?.textContent]),
    [
      ['python', 'def f():\n    return 1'],
      [zh['reader.code.unknown'], 'plain'],
    ],
  );
  const [table, plain] = [...text.querySelectorAll('.table-wrap')] as HTMLElement[];
  assert.ok(table && plain);
  assert.equal(plain.getAttribute('aria-label'), zh['reader.table']); // a table with no caption is named a table
  assert.deepEqual(
    [table.getAttribute('role'), table.getAttribute('aria-label'), table.tabIndex],
    ['region', '对比', 0],
  );
  assert.deepEqual(
    [...table.querySelectorAll('tr')].map((tr) =>
      [...tr.children].map((cell) => [cell.tagName, cell.textContent, (cell as HTMLTableCellElement).colSpan]),
    ),
    [
      [
        ['TH', '名', 2],
        ['TH', '值', 1],
      ],
      [
        ['TD', 'a', 1],
        ['TD', 'b', 1],
        ['TD', 'c', 1],
      ],
      [
        ['TD', 'd', 1],
        ['TD', 'e', 1],
      ],
    ],
  );
  assert.equal((table.querySelector('td') as HTMLTableCellElement).rowSpan, 2);
  const crossed = [...text.querySelectorAll('p')].find((p) => p.textContent?.startsWith('abc')) as HTMLElement;
  assert.deepEqual(
    [crossed.textContent, crossed.querySelector('del')?.textContent, crossed.querySelector('sup')?.outerHTML ?? null],
    ['abcdef第二行', 'abc', null],
  );
  assert.equal(crossed.querySelectorAll('br').length, 1);
  const image = text.querySelector('figure img') as HTMLImageElement;
  assert.deepEqual([image.getAttribute('src'), image.alt], [`/api/v1/assets/${ARTIFACT}`, '架构图']);
  assert.equal(text.querySelector('figcaption')?.textContent, '图一');
  const missing = text.querySelector('.figure__missing') as HTMLElement;
  assert.match(missing.textContent ?? '', new RegExp(`${zh['reader.image_missing']}.*流程图`));
  assert.doesNotMatch(text.innerHTML, /tracker\.example|ads\.example|广告/); // never loaded from elsewhere, nor shown
  const folded = text.querySelector('details.folded') as HTMLDetailsElement;
  assert.deepEqual([folded.open, folded.querySelector('summary')?.textContent], [false, zh['reader.folded']]);
  assert.match(folded.textContent ?? '', /折起来的/);
  assert.doesNotMatch(text.textContent ?? '', /排除的|藏起来的/);
  assert.equal(text.querySelectorAll('hr').length, 1);
  assert.equal(text.querySelector('pre.math')?.textContent, 'a^2+b^2');
});

test("a link around a cell's code holds it: the code keeps its indent, inside the link (ADR-083, RC-01)", async () => {
  // as the page extraction writes such cells (tests/unit/test_content_tables_math.py): the marks nest, outer first,
  // and of marks over the same text the code is innermost
  const link = (end: number) => ({ type: 'link', start: 0, end, href: 'https://e.org/a' });
  const cells = [
    [{ text: 'h', header: true }],
    [{ text: '    xnote', marks: [link(9), { type: 'code', start: 0, end: 5 }] }],
    [{ text: '    x', marks: [link(5), { type: 'code', start: 0, end: 5 }] }],
  ];
  const content = { ...CONTENT, blocks: [block('table', '', { cells })] };
  const { container } = await reader(`/item/${ID}`, { content: () => json(200, content) });
  assert.deepEqual(
    [...prose(container).querySelectorAll('td')].map((td) => {
      const a = td.querySelector('a');
      return [td.textContent, a?.href, a?.textContent, a?.querySelector('code')?.textContent];
    }),
    [
      ['    xnote', 'https://e.org/a', '    xnote', '    x'],
      ['    x', 'https://e.org/a', '    x', '    x'],
    ],
  );
});

test('the contents list the headings of levels 1 to 3 and take the reader to each', async () => {
  const { container, click } = await reader();
  const toc = container.querySelector('nav.toc') as HTMLElement;
  assert.equal(toc.getAttribute('aria-label'), zh['reader.contents']);
  const entries = [...toc.querySelectorAll('a[href^="#h-"]')];
  assert.deepEqual(
    entries.map((a) => [a.textContent, a.classList.contains('l3')]),
    [
      ['第一节', false],
      ['细节', true],
    ],
  );
  const target = container.querySelector(`#h-${BLOCKS[2]?.id}`) as HTMLElement;
  const scrolled: unknown[] = [];
  target.scrollIntoView = (options?: boolean | ScrollIntoViewOptions) => void scrolled.push(options);
  await click(entries[1]);
  // Where motion is to be reduced (docs/14 §9), the reader jumps instead.
  Object.defineProperty(dom.window, 'matchMedia', {
    value: (query: string) => ({ matches: query === '(prefers-reduced-motion: reduce)' }),
    configurable: true,
  });
  await click(entries[1]);
  assert.deepEqual(scrolled, [
    { behavior: 'smooth', block: 'start' },
    { behavior: 'auto', block: 'start' },
  ]);
  await settle(); // jsdom follows a fragment link a task later
  assert.equal(dom.window.location.href, `https://testserver/item/${ID}`); // the address stays the item's, no #h-…
});

test('a code block is copied as written', async () => {
  const copied: string[] = [];
  Object.defineProperty(dom.window.navigator, 'clipboard', {
    value: { writeText: async (value: string) => void copied.push(value) },
    configurable: true,
  });
  const { container, click } = await reader();
  const button = container.querySelector('.code .code__head button') as HTMLButtonElement;
  assert.equal(button.textContent, zh['reader.copy']);
  await click(button);
  assert.deepEqual(copied, ['def f():\n    return 1']);
  assert.equal(button.textContent, zh['reader.copied']);
  // Where the clipboard is refused, the button stays as it was; the code is there to be selected by hand.
  Object.defineProperty(dom.window.navigator, 'clipboard', {
    value: { writeText: async () => Promise.reject(new Error('refused')) },
    configurable: true,
  });
  const other = container.querySelectorAll('.code .code__head button')[1] as HTMLButtonElement;
  await click(other);
  assert.equal(other.textContent, zh['reader.copy']);
});

test('the original view opens the source elsewhere, the summary view shows the summary, each said when missing', async () => {
  const { container, click } = await reader();
  const views = [...container.querySelectorAll('.seg button')];
  assert.deepEqual(
    views.map((b) => [b.textContent, b.getAttribute('aria-pressed')]),
    [
      [zh['reader.view.clean'], 'true'],
      [zh['reader.view.original'], 'false'],
      [zh['reader.view.summary'], 'false'],
    ],
  );
  await click(views[1]);
  const open = prose(container).querySelector('a') as HTMLAnchorElement;
  assert.deepEqual(
    [open.textContent, open.href, open.target, open.rel],
    [zh['reader.original.open'], RESOURCE.original_url, '_blank', 'noopener noreferrer'],
  );
  assert.equal(container.querySelectorAll('nav.toc a[href^="#h-"]').length, 0); // the contents are the text's
  await click(views[2]);
  assert.equal(prose(container).textContent, RESOURCE.summary);
  none(container.querySelector('.article__summary'), 'no summary box above the summary');
  await mounted?.();
  const bare = { ...RESOURCE, original_url: null, summary: null };
  const other = await reader(`/item/${ID}`, { resource: () => json(200, bare) });
  const [, original, summary] = [...other.container.querySelectorAll('.seg button')];
  await other.click(original);
  assert.equal(prose(other.container).textContent, zh['reader.original.none']);
  await other.click(summary);
  assert.equal(prose(other.container).textContent, zh['reader.summary.none']);
  none(other.container.querySelector('.article__meta a.src'), 'no source link');
});

test("an uploaded document's original view downloads its file; one with an address and a file offers both", async () => {
  const asset = '2d3e4f5a-6b7c-4d8e-9f0a-1b2c3d4e5f60';
  const links = (container: HTMLElement) =>
    [...prose(container).querySelectorAll('a')].map((a) => [
      a.textContent,
      a.getAttribute('href'),
      a.hasAttribute('download'),
      a.getAttribute('target'),
    ]);
  const document_ = { ...RESOURCE, type: 'document', original_url: null, original_asset_id: asset };
  const uploaded = await reader(`/item/${ID}`, { resource: () => json(200, document_) });
  await uploaded.click([...uploaded.container.querySelectorAll('.seg button')][1] as HTMLElement);
  assert.deepEqual(links(uploaded.container), [
    [zh['reader.download_original'], `/api/v1/assets/${asset}`, true, null],
  ]);
  await mounted?.();
  const fetched = await reader(`/item/${ID}`, { resource: () => json(200, { ...RESOURCE, original_asset_id: asset }) });
  await fetched.click([...fetched.container.querySelectorAll('.seg button')][1] as HTMLElement);
  assert.deepEqual(links(fetched.container), [
    [zh['reader.original.open'], RESOURCE.original_url, false, '_blank'],
    [zh['reader.download_original'], `/api/v1/assets/${asset}`, true, null],
  ]);
});

test('an item with no version yet says it is being organized, or has no text; its content is not asked for', async () => {
  for (const [state, type, said] of [
    ['processing', 'article', zh['reader.processing']],
    ['queued', 'article', zh['reader.processing']],
    ['ready', 'project', zh['reader.no_text']],
  ] as const) {
    const resource = { ...RESOURCE, type, processing_state: state, current_version_id: null };
    const { container, asked } = await reader(`/item/${ID}`, { resource: () => json(200, resource) });
    assert.equal(prose(container).textContent, said);
    assert.ok(!asked.includes(`GET /resources/${ID}/content`));
    assert.equal(container.querySelector('.seg') === null, type === 'project'); // three views for text only
    assert.equal(container.querySelector('.article__summary') !== null, true); // the model's summary above the text
    await mounted?.();
    mounted = null;
  }
  // A note is the user's own words: no model summary above them, as in the prototype.
  const note = { ...RESOURCE, type: 'note', subtype: 'memo', original_url: null };
  const memo = await reader(`/item/${ID}`, { resource: () => json(200, note) });
  none(memo.container.querySelector('.article__summary'), 'no summary box above a note');
  none(memo.container.querySelector('.seg'), 'no views for a note');
  assert.match(memo.container.querySelector('.article__meta')?.textContent ?? '', new RegExp(zh['type.note.memo']));
  assert.ok(prose(memo.container).querySelector('h2')); // its text is drawn as any other's
  await mounted?.();
  mounted = null;
  const secret = { ...RESOURCE, type: 'secret', is_encrypted: true, summary: null };
  const { asked } = await reader(`/item/${ID}`, { resource: () => json(200, secret) });
  assert.ok(!asked.includes(`GET /resources/${ID}/content`)); // a secret's text is the vault's
});

test('an item not found says so; one that could not be read can be asked for again', async () => {
  const gone = await reader(`/item/${ID}`, { resource: () => json(404, { error: { code: 'not_found' } }) });
  assert.match(gone.container.textContent ?? '', new RegExp(zh['reader.missing']));
  none(gone.container.querySelector('button'), 'no retry for an item not found');
  await mounted?.();
  mounted = null;
  let tries = 0;
  const flaky = await reader(`/item/${ID}`, {
    content: () => ((tries += 1) === 1 ? json(503, { error: { code: 'unavailable' } }) : json(200, CONTENT)),
  });
  assert.match(flaky.container.textContent ?? '', new RegExp(zh['reader.failed']));
  await flaky.click(flaky.container.querySelector('main button'));
  await settle();
  assert.equal(flaky.container.querySelector('h1.article__title')?.textContent, '向量检索入门');
});

test('an item address is a UUID; its letters in either case name the same item', async () => {
  const { container, asked } = await reader(`/item/${ID.toUpperCase()}`);
  assert.ok(asked.includes(`GET /resources/${ID}`));
  assert.ok(container.querySelector('.reader'));
  await mounted?.();
  mounted = null;
  const home = await reader('/item/not-an-id');
  none(home.container.querySelector('.reader'), 'no reader for an address not an item');
  assert.ok(!home.asked.some((each) => each.includes('/resources/')));
});

test('docs/14 §5: the text column is at most 720px, the text 17px with a line height of 1.85, the headings serif', () => {
  const entries = cascade(rulesOf(readFileSync(new URL('./reader.css', import.meta.url), 'utf8'), 'reader.css'));
  const value = (selector: string, property: string, context = '') => {
    const entry = entries.find((each) => each.selector === selector && each.context === context);
    return entry && last(entry, property);
  };
  const token = (name: string) => new RegExp(`--${name}:\\s*([^;]+);`).exec(tokensCss)?.[1];
  assert.equal(value('.prose', 'font-size'), 'var(--fs-read)');
  assert.equal(token('fs-read'), '17px');
  assert.equal(value('.prose', 'line-height'), 'var(--lh-read)');
  assert.equal(token('lh-read'), '1.85');
  assert.match(value('.reader', 'grid-template-columns') ?? '', /minmax\(0, var\(--reader-max\)\)$/);
  assert.equal(token('reader-max'), '720px');
  for (const selector of ['.article__title', '.prose h2', '.prose h3', '.prose h4', '.prose h5', '.prose h6'])
    assert.equal(value(selector, 'font-family'), 'var(--font-serif)', selector);
});

test('code, tables and images stay within a phone-wide page: code and tables scroll across in their own boxes', () => {
  const entries = cascade(rulesOf(readFileSync(new URL('./reader.css', import.meta.url), 'utf8'), 'reader.css'));
  const value = (selector: string, property: string, context = '') => {
    const entry = entries.find((each) => each.selector === selector && each.context === context);
    return entry && last(entry, property);
  };
  for (const selector of ['.code pre', '.prose pre.math']) {
    assert.equal(value(selector, 'overflow-x'), 'auto', selector);
    assert.equal(value(selector, 'white-space'), 'pre', selector); // not wrapped (docs/36 §5)
  }
  assert.equal(value('.prose .table-wrap', 'overflow-x'), 'auto');
  assert.equal(value('.figure img', 'max-width'), '100%');
  assert.equal(value('.prose', 'overflow-wrap'), 'break-word'); // a long word or address breaks rather than widen
  assert.equal(value('.article__title', 'overflow-wrap'), 'break-word');
  // The column may shrink below its content (minmax(0, …)), and on a narrow page it is alone.
  assert.equal(value('.reader', 'grid-template-columns', '@media (max-width: 1100px)'), 'minmax(0, var(--reader-max))');
});

test('code and selected text read clearly in both themes (AA)', () => {
  const THEMES: Record<string, Theme> = {
    light: { dark: false, tokens: tokenBlocks.light },
    dark: { dark: true, tokens: { ...tokenBlocks.light, ...tokenBlocks.darkByChoice } },
  };
  const wanted = ['.prose code', '.prose ::selection', '.code', '.code__head', '.prose th', '.prose blockquote'];
  const pairs = pairsOf(rules).filter((pair) => pair.entry.context === '' && wanted.includes(pair.entry.selector));
  assert.deepEqual([...new Set(pairs.map((pair) => pair.entry.selector))].sort(), [...wanted].sort());
  assert.deepEqual(failures(pairs, THEMES, rules), []);
});

// ADR-075: the images not fetched, fetched again on request (refreshResource, ADR-071), and an archived image opened large.
const flush = async () => {
  for (let turn = 0; turn < 5; turn += 1) await act(async () => {});
};
const missing = () =>
  block('image', '', { image_state: 'missing', artifact_id: null, alt: '流程图', src: 'https://example.com/a.png' });
const unaddressed = () => block('image', '', { image_state: 'missing', artifact_id: null, alt: '流程图' });
const archived = () => block('image', '', { image_state: 'archived', artifact_id: ARTIFACT, alt: '流程图' });
const page = (...blocks: unknown[]) => json(200, { ...CONTENT, blocks });
const receipt = () => json(202, { job_id: JOB, status_url: `/api/v1/jobs/${JOB}` });
const job = (state: string) => json(200, { id: JOB, type: 'images', state, attempt: 1, error_code: null });
const REFRESH = `POST /resources/${ID}/refresh {"target":"content"}`;
const CONTENT_READ = `GET /resources/${ID}/content`;
const JOB_READ = `GET /jobs/${JOB}`;
// After a retry the item is read again: the images job makes a new version, and the notes on it name it (ADR-079).
const READ_AGAIN = [`GET /resources/${ID}`, CONTENT_READ, `GET /resources/${ID}/annotations`];

test('an image not fetched is fetched again on request: its job followed to the end, then the text read again', async (t) => {
  let reads = 0;
  const states = ['running', 'succeeded'];
  const { container, asked, click } = await reader(`/item/${ID}`, {
    content: () => ((reads += 1) === 1 ? page(missing(), missing()) : page(archived(), unaddressed())),
    refresh: receipt,
    job: () => job(states.shift() ?? 'succeeded'),
  });
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const buttons = () => [...container.querySelectorAll<HTMLButtonElement>('.figure__missing button')];
  none(container.querySelector('.figure__missing [role="status"]'), 'nothing said before a retry');
  assert.deepEqual(
    buttons().map((b) => [b.textContent, b.disabled]),
    [
      [zh['error.retry'], false],
      [zh['error.retry'], false],
    ],
  );
  const before = asked.length;
  await click(buttons()[1]);
  await flush();
  assert.deepEqual(asked.slice(before), [REFRESH]); // one retry for the item: every image not fetched
  assert.deepEqual(
    buttons().map((b) => [b.textContent, b.disabled]),
    [
      [zh['reader.image_retrying'], true],
      [zh['reader.image_retrying'], true],
    ],
  );
  await act(async () => t.mock.timers.tick(FOLLOW_FIRST_MS));
  await flush();
  assert.deepEqual(asked.slice(before), [REFRESH, JOB_READ]); // still running
  assert.equal(buttons().length, 2);
  await act(async () => t.mock.timers.tick(FOLLOW_FIRST_MS));
  await flush();
  assert.deepEqual(asked.slice(before), [REFRESH, JOB_READ, JOB_READ, ...READ_AGAIN]);
  const text = prose(container);
  assert.equal(text.querySelector('figure img')?.getAttribute('src'), `/api/v1/assets/${ARTIFACT}`);
  // The one left has no address now: it cannot be fetched again, and is said to be missing, with no button.
  assert.deepEqual([text.querySelectorAll('.figure__missing').length, buttons().length], [1, 0]);
  none(text.querySelector('[role="status"]'), 'nothing said of a retry');
});

test('a retry that leaves images missing says so, and can be asked again; a 409 reads the text again at once', async (t) => {
  const answers = [
    () => receipt(),
    () => json(409, { error: { code: 'invalid_state' } }),
    () => json(503, {}),
    () => json(200, { job_id: JOB, status_url: `/api/v1/jobs/${JOB}` }), // not the operation's 202: not known sent
  ];
  const { container, asked, click } = await reader(`/item/${ID}`, {
    content: () => page(missing()),
    refresh: () => (answers.shift() as () => Response)(),
    job: () => job('failed'),
  });
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const button = () => container.querySelector<HTMLButtonElement>('.figure__missing button');
  const said = () => container.querySelector('.figure__missing [role="status"]')?.textContent ?? null;
  let before = asked.length;
  await click(button());
  await act(async () => t.mock.timers.tick(FOLLOW_FIRST_MS));
  await flush();
  assert.deepEqual(asked.slice(before), [REFRESH, JOB_READ, ...READ_AGAIN]); // the job failed: the text as it is now
  assert.deepEqual(
    [said(), button()?.disabled, button()?.textContent],
    [zh['reader.image_still_missing'], false, zh['error.retry']],
  );
  // One under way already (another tab's), or none left: nothing to follow, the text read again.
  before = asked.length;
  await click(button());
  await flush();
  assert.deepEqual(asked.slice(before), [REFRESH, ...READ_AGAIN]);
  assert.equal(said(), zh['reader.image_still_missing']);
  // Not sent, or not known sent: said the same, nothing followed, the text not read.
  for (const answered of ['503', '200']) {
    before = asked.length;
    await click(button());
    await act(async () => t.mock.timers.tick(FOLLOW_FIRST_MS));
    await flush();
    assert.deepEqual(asked.slice(before), [REFRESH]);
    assert.deepEqual([said(), button()?.disabled], [zh['reader.image_still_missing'], false], answered);
  }
});

test("a document's image not fetched has no retry: a document's images are never fetched (ADR-083 point 3)", async () => {
  const document_ = { ...RESOURCE, type: 'document', original_url: null };
  const { container, asked } = await reader(`/item/${ID}`, {
    resource: () => json(200, document_),
    content: () => page(missing(), missing()),
  });
  const figures = [...prose(container).querySelectorAll('.figure__missing')];
  assert.deepEqual(
    figures.map((figure) => figure.querySelector('span')?.textContent),
    [zh['reader.image_missing'], zh['reader.image_missing']],
  );
  assert.equal(container.querySelectorAll('.figure__missing button').length, 0);
  assert.ok(!asked.includes(REFRESH));
});

test('leaving the page stops following the retry; an image with no address has no retry', async (t) => {
  const { container, asked, click } = await reader(`/item/${ID}`, {
    content: () => page(missing(), unaddressed()),
    refresh: receipt,
    job: () => job('running'),
  });
  t.mock.timers.enable({ apis: ['setTimeout'] });
  assert.equal(container.querySelectorAll('.figure__missing button').length, 1);
  await click(container.querySelector('.figure__missing button'));
  await act(async () => t.mock.timers.tick(FOLLOW_FIRST_MS));
  await flush();
  const before = asked.length;
  await mounted?.();
  mounted = null;
  await act(async () => t.mock.timers.tick(10 * FOLLOW_FIRST_MS));
  await flush();
  assert.deepEqual(asked.slice(before), []);
});

test('an archived image opens large in a dialog named by its text, and closes back to it', async () => {
  const image = (attrs: Record<string, unknown>) => block('image', '', { ...archived().attrs, ...attrs });
  const { container, click } = await reader(`/item/${ID}`, {
    content: () => page(image({ caption: '图一' }), image({ alt: '', caption: '图二' }), image({ alt: '' })),
  });
  const opens = [...container.querySelectorAll<HTMLButtonElement>('.figure__open')];
  // Named by its alt, else its caption, else as an image.
  assert.deepEqual(
    opens.map((open) => open.getAttribute('aria-label')),
    ['流程图', '图二', zh['reader.image']].map((name) => zh['reader.image_open'].replace('{name}', name)),
  );
  const named = opens[0] as HTMLButtonElement;
  named.focus(); // as a keyboard user reaches it (jsdom's click() moves no focus)
  await click(named);
  const dialog = document.querySelector('[role="dialog"]') as HTMLElement;
  assert.ok(dialog, 'a dialog opens');
  assert.equal(dialog.querySelector('.dialog__title')?.textContent, '流程图');
  const large = dialog.querySelector('img.figure__large') as HTMLImageElement;
  assert.deepEqual([large.getAttribute('src'), large.alt], [`/api/v1/assets/${ARTIFACT}`, '流程图']);
  assert.equal(dialog.querySelector('.figure__caption')?.textContent, '图一');
  await act(async () => {
    dialog.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  });
  none(document.querySelector('[role="dialog"]'), 'the dialog closed');
  assert.ok(document.activeElement === named, 'focus goes back to the image'); // (not equal(): it prints the DOM)
});

test('an image opened large stays within its dialog; the image that opens it, within the column', () => {
  const entries = cascade(rulesOf(readFileSync(new URL('./reader.css', import.meta.url), 'utf8'), 'reader.css'));
  const value = (selector: string, property: string) => {
    const entry = entries.find((each) => each.selector === selector && each.context === '');
    return entry && last(entry, property);
  };
  assert.deepEqual(
    ['.figure__open', '.figure__large'].map((selector) => value(selector, 'max-width')),
    ['100%', '100%'],
  );
  assert.equal(value('.figure__large', 'height'), 'auto');
});

// ADR-076: the contents follow the reading; j and k scroll, o opens the original (docs/14 §4, §5).
/** Sets `name` on `target` for a test; the returned function puts back what was there. */
function stub(target: object, name: string, value: unknown): () => void {
  const before = Object.getOwnPropertyDescriptor(target, name);
  Object.defineProperty(target, name, { value, configurable: true, writable: true });
  return () => (before ? Object.defineProperty(target, name, before) : Reflect.deleteProperty(target, name));
}
const restores: (() => void)[] = [];
afterEach(() => {
  for (const restore of restores.splice(0).reverse()) restore();
});

test('the contents follow the reading: the last heading past the upper third of the window, the last at the end', async () => {
  const { container } = await reader();
  const [first, second] = [BLOCKS[0], BLOCKS[2]].map(
    (each) => container.querySelector(`#h-${each?.id}`) as HTMLElement,
  );
  assert.ok(first && second);
  const tops = { first: 0, second: 0 };
  first.getBoundingClientRect = () => ({ top: tops.first }) as DOMRect;
  second.getBoundingClientRect = () => ({ top: tops.second }) as DOMRect;
  const third = dom.window.innerHeight / 3;
  const on = () =>
    [...container.querySelectorAll('nav.toc a[href^="#h-"]')].map((a) => [
      a.textContent,
      a.getAttribute('aria-current'),
      a.classList.contains('is-on'),
    ]);
  const scroll = async (first: number, second: number, event = 'scroll') => {
    Object.assign(tops, { first, second });
    await act(async () => {
      dom.window.dispatchEvent(new dom.window.Event(event));
    });
  };
  await scroll(third + 1, third + 500);
  assert.deepEqual(on(), [
    ['第一节', null, false],
    ['细节', null, false],
  ]); // none read yet
  await scroll(third, third + 500);
  assert.deepEqual(on(), [
    ['第一节', 'location', true],
    ['细节', null, false],
  ]);
  await scroll(-400, third - 1, 'resize');
  assert.deepEqual(on(), [
    ['第一节', null, false],
    ['细节', 'location', true],
  ]);
  // At the end of a page scrolled down, the last heading, though it never reaches the third.
  restores.push(stub(dom.window, 'scrollY', 1000));
  restores.push(stub(document.documentElement, 'scrollHeight', dom.window.innerHeight + 1000));
  await scroll(-400, third + 100);
  assert.deepEqual(on()[1], ['细节', 'location', true]);
  restores.push(stub(document.documentElement, 'scrollHeight', dom.window.innerHeight + 3000));
  await scroll(-400, third + 100);
  assert.deepEqual(on()[0], ['第一节', 'location', true]);
  // Marked as the prototype marks it, from the tokens.
  const marked = cascade(rulesOf(readFileSync(new URL('./reader.css', import.meta.url), 'utf8'), 'reader.css')).find(
    (entry) => entry.selector === '.toc a.is-on' && entry.context === '',
  );
  assert.ok(marked);
  assert.deepEqual(
    ['border-left-color', 'color', 'font-weight'].map((property) => last(marked, property)),
    ['var(--accent)', 'var(--text)', '600'],
  );
});

test('j and k scroll by four tenths of the window, o opens the original; not in a field, with a modifier, while composing or in a dialog', async () => {
  const scrolled: unknown[] = [];
  const opened: unknown[][] = [];
  restores.push(stub(dom.window, 'scrollBy', (options: unknown) => void scrolled.push(options)));
  restores.push(stub(dom.window, 'open', (...args: unknown[]) => void opened.push(args)));
  const { container, click } = await reader(`/item/${ID}`, { content: () => page(archived()) });
  const press = (key: string, init: KeyboardEventInit = {}, target: EventTarget = document.body) =>
    act(async () => {
      target.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init }));
    });
  const step = Math.round(dom.window.innerHeight * 0.4);
  await press('j');
  await press('k');
  await press('o');
  assert.deepEqual(scrolled, [
    { top: step, behavior: 'smooth' },
    { top: -step, behavior: 'smooth' },
  ]);
  assert.deepEqual(opened, [[RESOURCE.original_url, '_blank', 'noopener,noreferrer']]);
  restores.push(stub(dom.window, 'matchMedia', () => ({ matches: true })));
  await press('j');
  assert.deepEqual(scrolled.at(-1), { top: step, behavior: 'auto' }); // motion reduced (docs/14 §9)
  scrolled.length = 0;
  opened.length = 0;
  const field = container.appendChild(document.createElement('input'));
  const area = container.appendChild(document.createElement('textarea'));
  const editable = container.appendChild(document.createElement('div'));
  editable.setAttribute('contenteditable', 'true');
  const inside = editable.appendChild(document.createElement('span'));
  for (const [key, init, target] of [
    ['j', { ctrlKey: true }, document.body],
    ['k', { metaKey: true }, document.body],
    ['o', { altKey: true }, document.body],
    ['j', { isComposing: true }, document.body],
    ['j', { keyCode: 229 }, document.body],
    ['J', {}, document.body],
    ['j', {}, field],
    ['o', {}, field],
    ['j', {}, area],
    ['k', {}, inside],
  ] as const)
    await press(key, init, target);
  // Taken by another handler first (one nearer the target, which stopped its default).
  const taken = (event: Event) => event.preventDefault();
  document.body.addEventListener('keydown', taken);
  await press('j');
  document.body.removeEventListener('keydown', taken);
  await click(container.querySelector('.figure__open'));
  await press('j', {}, document.querySelector('[role="dialog"]') as HTMLElement);
  await press('o');
  assert.deepEqual([scrolled, opened], [[], []]);
});

test('o does nothing for an item with no source; the keys stop with the page', async () => {
  const scrolled: unknown[] = [];
  const opened: unknown[][] = [];
  restores.push(stub(dom.window, 'scrollBy', (options: unknown) => void scrolled.push(options)));
  restores.push(stub(dom.window, 'open', (...args: unknown[]) => void opened.push(args)));
  await reader(`/item/${ID}`, { resource: () => json(200, { ...RESOURCE, original_url: null }) });
  const press = (key: string) =>
    act(async () => {
      document.body.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
    });
  await press('o');
  assert.deepEqual(opened, []);
  await mounted?.();
  mounted = null;
  await press('j');
  await press('o');
  assert.deepEqual([scrolled, opened], [[], []]);
});
