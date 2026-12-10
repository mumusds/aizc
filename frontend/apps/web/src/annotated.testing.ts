// The reader of an item with notes (T027, ADR-079), for the tests of its highlights and its side column: the item, its
// current text, the notes listed, and the writes to them answered as a test says.
import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { act, createElement } from 'react';
import { createRoot } from 'react-dom/client';
import type { Annotation } from './annotations.ts';
import { catalogs } from './i18n.ts';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';

const { document } = dom.window;
const original = globalThis.fetch;
export const zh = catalogs['zh-CN'];
export const ID = '0b9a3d3e-6a51-4c8e-9d43-3f1c2a7e5b10';
export const VERSION = '1c2d3e4f-5a6b-4c7d-8e9f-0a1b2c3d4e5f';
export const OLD = '4a5b6c7d-8e9f-4a0b-9c1d-2e3f4a5b6c7d';
export const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
export const failure = (status: number, code: string) => json(status, { error: { code, message: code } });

export const RESOURCE = {
  id: ID,
  type: 'article',
  subtype: null,
  title: '向量检索入门',
  original_url: null,
  processing_state: 'ready',
  summary: null,
  current_version_id: VERSION,
  is_encrypted: false,
  revision: 3,
};
const block = (id: string, type: string, text = '', attrs: Record<string, unknown> = {}, children: unknown[] = []) => ({
  id,
  type,
  text,
  attrs,
  children,
  origin: { locator: '/' },
  content_hash: '0'.repeat(64),
});
export const CONTENT = {
  schema_version: '1.0',
  title: '向量检索入门',
  language: 'zh',
  source: { kind: 'manual', url: null, captured_at: '2026-12-09T00:00:00Z' },
  blocks: [
    block('b_h', 'heading', '第一节', { level: 1 }),
    block('b_p', 'paragraph', '先用 HNSW 建索引，再查询。', {
      marks: [
        { type: 'del', start: 8, end: 11 },
        { type: 'code', start: 12, end: 14 },
      ],
    }),
    block('b_l', 'list', '', {}, [block('b_i', 'list_item', '列表里的 HNSW')]),
    block('b_c', 'code', 'x', { raw_code: 'index = hnsw.build()', language: 'python' }),
    block('b_m', 'math', 'a^2+b^2', { notation: 'tex' }),
    block('b_t', 'table', '', { cells: [[{ text: '表格里的 HNSW' }]] }),
    block('b_f', 'footnote', '脚注里的话'),
  ],
};
/** The item's versions (listContentVersions): the current one, then an older one. */
export const VERSIONS = [
  {
    id: VERSION,
    created_at: '2026-12-09T08:00:00Z',
    parser_version: 'readability-0.6',
    content_hash: '1'.repeat(64),
    is_current: true,
  },
  {
    id: OLD,
    created_at: '2026-12-01T08:30:00Z',
    parser_version: 'readability-0.5',
    content_hash: '2'.repeat(64),
    is_current: false,
  },
];
/** The older version's text. */
export const OLD_CONTENT = {
  ...CONTENT,
  blocks: [block('b_h', 'heading', '旧的一节', { level: 1 }), block('b_q', 'paragraph', '旧的原文还在这里。')],
};
/** A note on the current version's paragraph, unless `more` says otherwise. */
export const note = (
  id: string,
  quote: string,
  more: Partial<Annotation['anchor']> = {},
  rest: Partial<Annotation> = {},
) => ({
  id,
  resource_id: ID,
  anchor: { version_id: VERSION, block_id: 'b_p', quote, prefix: '', suffix: '', note: '', color: 'yellow', ...more },
  anchor_state: 'exact',
  revision: 1,
  ...rest,
});

let mounted: (() => Promise<void>) | null = null;
/** For afterEach: the page taken down, fetch as it was. */
export async function unmount() {
  await mounted?.();
  mounted = null;
  globalThis.fetch = original;
}

export async function settle() {
  for (let i = 0; i < 5; i++) await act(async () => new Promise((done) => setTimeout(done, 0)));
}

/**
 * The answer to a write: a new note (POST /resources/<id>/annotations), a change (/annotations/<id>), or a version made
 * current (POST /resources/<id>/versions/<version>/activate).
 */
export type Answer = (
  method: string,
  body: string | undefined,
  headers: Headers,
  at: string,
) => Response | Promise<Response>;

/**
 * The reader of the item with these notes; the writes answered by `write` (none: 500); a read answered by `read` when
 * it answers (else: the item, its text, VERSIONS, OLD_CONTENT).
 */
export async function reader(
  notes: unknown[],
  write?: Answer,
  resource: object = RESOURCE,
  read?: (at: string) => Response | undefined,
) {
  const asked: string[] = [];
  let listed = notes;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const at = url.replace('/api/v1', '');
    const method = init?.method ?? 'GET';
    asked.push(`${method} ${at}`);
    if (at === '/auth/me') return json(200, { username: 'lin', csrf_token: 't', locale: 'zh-CN' });
    if (at === '/settings/preferences') return json(200, {});
    const answered = method === 'GET' ? read?.(at) : undefined;
    if (answered) return answered;
    if (at === `/resources/${ID}`) return json(200, resource);
    if (at === `/resources/${ID}/content`) return json(200, CONTENT);
    if (at === `/resources/${ID}/content?version_id=${OLD}`) return json(200, OLD_CONTENT);
    if (at === `/resources/${ID}/versions`) return json(200, { items: VERSIONS });
    const versionWrite = at.startsWith(`/resources/${ID}/versions/`);
    if (method !== 'GET' && (at === `/resources/${ID}/annotations` || at.startsWith('/annotations/') || versionWrite)) {
      const body = typeof init?.body === 'string' ? init.body : undefined;
      return write?.(method, body, new Headers(init?.headers), at) ?? failure(500, 'internal');
    }
    if (at === `/resources/${ID}/annotations`) return json(200, { items: listed });
    throw new Error(`unexpected ${url}`);
  }) as typeof fetch;
  dom.window.history.replaceState(null, '', `/item/${ID}`);
  const container = document.body.appendChild(document.createElement('div'));
  const root = createRoot(container);
  await act(async () => root.render(createElement(Providers, { locale: 'zh-CN', children: createElement(Root) })));
  await settle();
  mounted = async () => {
    await act(async () => root.unmount());
    container.remove();
  };
  const click = async (element: Element | null | undefined) => {
    await act(async () => {
      assert.ok(element, 'nothing to click');
      (element as HTMLElement).click();
    });
    await settle();
  };
  return { container, asked, click, relist: (next: unknown[]) => (listed = next) };
}

/** Asserts nothing is found, printing the start of its markup (never the whole document). */
export const none = (found: Element | null, what: string) =>
  assert.ok(found === null, `${what}: ${found?.outerHTML.slice(0, 200) ?? ''}`);
/** The highlights painted in the text, in document order: whose, how, over what. */
export const marks = (container: HTMLElement) =>
  [...container.querySelectorAll('.prose mark')].map((mark) => [
    mark.getAttribute('data-annotation'),
    mark.className,
    mark.textContent,
  ]);
