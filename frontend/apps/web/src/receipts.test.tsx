// T001 on the home page: Enter in save mode sends createIngestion with an Idempotency-Key and frees the bar at once;
// the receipt says 已存入 only after the server answered 202, then follows the items (getIngestion) until the save
// ends; a save that got no 202 keeps its input as ADR-037 says. The end-to-end tests check the same against the real
// API and worker (tests/e2e/ingest.spec.ts).
import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { afterEach, type TestContext, test } from 'node:test';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { catalogs } from './i18n.ts';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';
import type { IngestionItem, IngestionStatus } from './ingest.ts';

const { document } = dom.window;
const original = globalThis.fetch;
const zh = catalogs['zh-CN'];
const en = catalogs.en;
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const SAVED = {
  locale: 'zh-CN',
  timezone: 'Asia/Shanghai',
  auto_encrypt_weak: 'encrypt',
  short_text_enter: 'search',
  live_search_guard: true,
  ai_output_locale: null,
  appearance: {},
  default_ai_policy: {},
};
const ID = '11111111-1111-4111-8111-111111111111';
const RECEIPT = { ingestion_id: ID, job_id: '22222222-2222-4222-8222-222222222222', status: 'accepted' };
const DAY_MS = 24 * 60 * 60 * 1000;

let mounted: (() => Promise<void>) | null = null;
afterEach(async () => {
  await mounted?.();
  mounted = null;
  globalThis.fetch = original;
  Reflect.deleteProperty(dom.window.navigator, 'onLine'); // back to the browser's own (online)
});

const item = (over: Partial<IngestionItem> = {}): IngestionItem => ({
  id: '33333333-3333-4333-8333-333333333333',
  status: 'queued',
  resource_id: null,
  warnings: [],
  resource_type: 'project',
  resource_subtype: null,
  title: 'https://github.com/xxx/xxx',
  ...over,
});
const status = (state: IngestionStatus['status'], items: IngestionItem[]): IngestionStatus => ({
  id: ID,
  status: state,
  items,
  total: items.length,
});

interface Sent {
  key: string | null;
  body: Record<string, unknown>;
}

/**
 * The home page signed in. Each POST /ingestions is answered by `post` (202 with RECEIPT by default); each GET of the
 * ingestion by the next of `statuses` (the last one again when they run out).
 */
const LIN = { id: 'u-1', workspace_id: 'w-1', username: 'lin', csrf_token: 't' };

async function home(
  t: TestContext,
  {
    locale = 'zh-CN',
    post,
    statuses = [],
    users = [LIN],
  }: {
    locale?: 'zh-CN' | 'en';
    post?: (sent: Sent, n: number) => Promise<Response> | Response;
    statuses?: (IngestionStatus | 'fail')[];
    users?: (typeof LIN)[]; // who is signed in first, then who signs in on each sign-in page after
  } = {},
) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: Date.UTC(2026, 11, 3) });
  const posts: Sent[] = [];
  const gets: string[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const path = url.replace('/api/v1', '');
    const method = init?.method ?? 'GET';
    if (path === '/auth/me') return json(200, { ...users[0], locale });
    if (path === '/auth/login') {
      users.shift();
      return json(200, { ...users[0], locale });
    }
    if (path === '/settings/preferences') return json(200, { ...SAVED, locale });
    if (path === '/ingestions' && method === 'POST') {
      const headers = new Headers(init?.headers);
      const sent = {
        key: headers.get('Idempotency-Key'),
        body: JSON.parse(String(init?.body)) as Record<string, unknown>,
      };
      posts.push(sent);
      return post ? post(sent, posts.length) : json(202, { ...RECEIPT, status_url: `/api/v1/ingestions/${ID}` });
    }
    if (path === `/ingestions/${ID}` && method === 'GET') {
      gets.push(path);
      const next = statuses[Math.min(gets.length, statuses.length) - 1];
      if (next === undefined || next === 'fail') return json(503, { error: { code: 'unavailable' } });
      return json(200, next);
    }
    throw new Error(`unexpected ${method} ${url}`);
  }) as typeof fetch;
  dom.window.history.replaceState(null, '', '/');
  const container = document.body.appendChild(document.createElement('div'));
  const root = createRoot(container);
  await act(async () =>
    root.render(
      <Providers locale={locale}>
        <Root />
      </Providers>,
    ),
  );
  await settle();
  mounted = async () => {
    await act(async () => root.unmount());
    container.remove();
    t.mock.timers.reset();
  };
  const field = container.querySelector('textarea');
  assert.ok(field, 'the command bar is on the home page');
  const type = (value: string) =>
    act(async () => {
      Object.getOwnPropertyDescriptor(dom.window.HTMLTextAreaElement.prototype, 'value')?.set?.call(field, value);
      field.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
    });
  const enter = async () => {
    await act(async () => {
      field.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    });
    await settle();
  };
  const wait = async (ms: number) => {
    await act(async () => t.mock.timers.tick(ms));
    await settle();
  };
  /** The clock moved on, no timer run. */
  const later = (ms: number) => act(async () => t.mock.timers.setTime(Date.now() + ms));
  const section = () => container.querySelector('section.receipts');
  /** Each receipt row as it reads: its mark's name, title, detail and state (or its button). */
  const rows = () =>
    [...(section()?.querySelectorAll('.row') ?? [])].map((row) => ({
      mark: row.querySelector('.mark')?.getAttribute('aria-label') ?? null,
      title: row.querySelector('.row__title')?.textContent ?? '',
      sub: row.querySelector('.row__sub')?.textContent ?? null,
      meta: row.querySelector('.row__meta')?.textContent ?? null,
    }));
  const hint = () => container.querySelector('.cmd__hint')?.textContent ?? null;
  /** Signs in on the sign-in page the page is on (as the next of `users`). */
  const signIn = async () => {
    const [user, secret] = [...container.querySelectorAll('input')];
    assert.ok(user && secret, 'the sign-in page');
    const set = (input: HTMLInputElement, value: string) => {
      Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, 'value')?.set?.call(input, value);
      input.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
    };
    await act(async () => {
      set(user, 'someone');
      set(secret, 'password');
    });
    await act(async () => container.querySelector<HTMLButtonElement>('button[type="submit"]')?.click());
    await settle();
  };
  const bar = () => container.querySelector('textarea');
  const button = (name: string) =>
    [...(section()?.querySelectorAll('button') ?? [])].find((b) => b.textContent === name) ?? null;
  return { container, field, type, enter, wait, later, section, rows, hint, button, signIn, bar, posts, gets };
}

const settle = () =>
  act(async () => {
    for (let i = 0; i < 20; i += 1) await Promise.resolve();
  });

function offline() {
  Object.defineProperty(dom.window.navigator, 'onLine', { configurable: true, get: () => false });
}

test('Enter in save mode sends the text with a key of its own, frees the bar, and says 已存入 only after the 202', async (t) => {
  let answer: (response: Response) => void = () => {};
  const page = await home(t, {
    post: () => new Promise<Response>((resolve) => (answer = resolve)),
    statuses: [status('accepted', [item()]), status('completed', [item({ status: 'succeeded' })])],
  });
  await page.type('ai 编程 https://github.com/xxx/xxx');
  await page.enter();
  assert.equal(page.field.value, '', 'the bar is free at once');
  assert.equal(page.posts.length, 1);
  assert.deepEqual(page.posts[0]?.body, {
    input_text: 'ai 编程 https://github.com/xxx/xxx',
    source_kind: 'manual',
    client: 'web',
  });
  assert.match(page.posts[0]?.key ?? '', /^[0-9a-f]{32}$/);
  assert.deepEqual(page.rows(), [
    { mark: null, title: 'ai 编程 https://github.com/xxx/xxx', sub: null, meta: zh['receipt.sending'] },
  ]);
  assert.ok(!page.container.textContent?.includes(zh['receipt.saved_processing']), 'nothing says saved yet');

  await act(async () => answer(json(202, { ...RECEIPT, status_url: `/api/v1/ingestions/${ID}` })));
  await settle();
  await page.wait(0); // getIngestion at once
  assert.deepEqual(page.rows(), [
    {
      mark: zh['type.project'],
      title: 'https://github.com/xxx/xxx',
      sub: zh['receipt.saved_processing'],
      meta: zh['state.processing.queued'],
    },
  ]);
  await page.wait(1000);
  assert.deepEqual(page.rows()[0]?.meta, zh['receipt.done']);
  assert.equal(page.gets.length, 2);
  await page.wait(60_000);
  assert.equal(page.gets.length, 2, 'a save that ended is not asked about again');
  assert.equal(page.section()?.getAttribute('aria-label'), zh['receipt.title']);
});

test('each item is a row with its type, title and state, a text a snippet, a failed item said so', async (t) => {
  const items = [
    item({ id: 'a', status: 'succeeded', resource_type: 'website', resource_subtype: 'video', title: 'https://v/1' }),
    item({ id: 'b', status: 'processing', resource_type: 'note', resource_subtype: 'snippet', title: '第一行' }),
    item({ id: 'c', status: 'failed', resource_type: 'article', title: 'https://e.org/a', warnings: ['ITEM_FAILED'] }),
    item({ id: 'd', status: 'cancelled', resource_type: 'website', resource_subtype: 'bookmark', title: 'https://e/' }),
  ];
  const page = await home(t, { statuses: [status('partial', items)] });
  await page.type('https://v/1 第一行 https://e.org/a https://e/');
  await page.enter();
  await page.wait(0);
  assert.deepEqual(page.rows(), [
    {
      mark: zh['type.website.video'],
      title: 'https://v/1',
      sub: zh['receipt.saved_processing'],
      meta: zh['receipt.done'],
    },
    {
      mark: zh['type.note.snippet'],
      title: '第一行',
      sub: zh['receipt.saved_snippet'],
      meta: zh['state.processing.processing'],
    },
    {
      mark: zh['type.article'],
      title: 'https://e.org/a',
      sub: zh['receipt.failed'],
      meta: zh['state.processing.failed'],
    },
    { mark: zh['type.website.bookmark'], title: 'https://e/', sub: null, meta: zh['receipt.cancelled'] },
  ]);
  assert.ok(page.container.querySelector('.pill--danger'), 'a failure is told in the danger tone too');
});

test('offline, nothing is sent: the receipt says not saved and the input is back in the bar', async (t) => {
  const page = await home(t);
  offline();
  await page.type('https://e.org/a 断网时');
  await page.enter();
  assert.equal(page.posts.length, 0);
  assert.deepEqual(page.rows(), [
    { mark: null, title: 'https://e.org/a 断网时', sub: zh['receipt.offline'], meta: zh['receipt.not_saved'] },
  ]);
  assert.equal(page.field.value, 'https://e.org/a 断网时');
});

test('a refused save goes back only into an empty bar; with a draft there, its receipt puts it back later', async (t) => {
  let answer: (response: Response) => void = () => {};
  const page = await home(t, { post: () => new Promise<Response>((resolve) => (answer = resolve)) });
  await page.type('第一条\nhttps://e.org/a');
  await page.enter();
  await page.type('/加密 接着写的'); // a draft whose command must stay at the start of the bar
  await act(async () => answer(json(413, { error: { code: 'payload_too_large' } })));
  await settle();
  assert.equal(page.field.value, '/加密 接着写的', 'the draft is left as it is');
  assert.deepEqual(page.rows(), [
    { mark: null, title: '第一条', sub: zh['receipt.error'], meta: zh['receipt.not_saved'] + zh['receipt.restore'] },
  ]);
  assert.equal(page.button(zh['error.retry']), null, 'a refused payload is not sent again as it was');
  const restore = page.button(zh['receipt.restore']);
  assert.ok(restore?.disabled, 'not while the bar holds a draft');
  await page.type('');
  assert.equal(restore.disabled, false);
  await act(async () => restore.click());
  await settle();
  assert.equal(page.field.value, '第一条\nhttps://e.org/a');
  assert.equal(page.button(zh['receipt.restore']), null, 'once back in the bar');
});

test('a first try refused for its session waits in the page for the same user and workspace', async (t) => {
  const WANG = { ...LIN, id: 'u-2', username: 'wang' };
  let refuse = true;
  const page = await home(t, {
    post: () => (refuse ? json(401, { error: { code: 'not_authenticated' } }) : json(202, RECEIPT)),
    users: [LIN, LIN, WANG],
  });
  await page.type('https://e.org/a 会话过期');
  await page.enter();
  assert.equal(page.bar(), null, 'the sign-in page');
  await page.signIn(); // the same user, in the same workspace
  assert.equal(page.bar()?.value, 'https://e.org/a 会话过期', 'back in the empty bar');
  assert.deepEqual(
    page.rows().map((r) => r.sub),
    [zh['receipt.error']],
  );
  assert.equal(page.posts.length, 1, 'nothing sent again by itself');

  const field = page.bar();
  assert.ok(field);
  await act(async () => {
    field.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
  });
  await settle(); // refused again: signed out once more, and someone else signs in
  assert.equal(page.bar(), null);
  refuse = false;
  await page.signIn(); // wang
  assert.equal(page.bar()?.value, '', 'not another user’s input');
  assert.equal(page.section(), null, 'nor its receipts');
  assert.equal(page.posts.length, 2);
});

test('an unknown outcome keeps the input in the receipt and retries it with the same key and body', async (t) => {
  const page = await home(t, {
    post: (_, n) => (n === 1 ? json(500, { error: { code: 'internal_error' } }) : json(202, RECEIPT)),
    statuses: [status('completed', [item({ status: 'succeeded' })])],
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.type('下一条');
  assert.deepEqual(page.rows(), [
    { mark: null, title: 'https://github.com/xxx/xxx', sub: zh['receipt.unknown'], meta: zh['error.retry'] },
  ]);
  assert.equal(page.field.value, '下一条', 'the bar is left to what is being written');
  const retry = page.button(zh['error.retry']);
  assert.ok(retry);
  await act(async () => retry.click());
  await settle();
  await page.wait(0);
  assert.equal(page.posts.length, 2);
  assert.equal(page.posts[1]?.key, page.posts[0]?.key);
  assert.deepEqual(page.posts[1]?.body, page.posts[0]?.body);
  assert.equal(page.rows()[0]?.meta, zh['receipt.done']);
});

test('after an unknown outcome, a retry that cannot be sent stays unknown, and no retry is offered after a day', async (t) => {
  const page = await home(t, { post: () => json(502, { error: { code: 'bad_gateway' } }) });
  await page.type('https://e.org/a');
  await page.enter();
  offline();
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.deepEqual(
    page.rows().map((r) => r.sub),
    [zh['receipt.unknown']],
    'offline now says nothing of the first try',
  );
  assert.equal(page.field.value, '', 'an unknown save is not put back: Enter would save it again with another key');
  await page.later(DAY_MS); // a day on, nothing else run in it
  await page.type('任何一次重绘');
  assert.equal(page.button(zh['error.retry']), null);
  assert.deepEqual(
    page.rows().map((r) => r.sub),
    [zh['receipt.unknown']],
  );
});

test('a request that failed as the browser went offline was not sent: not saved, its input back', async (t) => {
  const page = await home(t, {
    post: () => {
      offline(); // the connection went while it was being sent
      throw new TypeError('Failed to fetch');
    },
  });
  await page.type('https://e.org/a 刚断网');
  await page.enter();
  assert.deepEqual(
    page.rows().map((r) => [r.sub, r.meta]),
    [[zh['receipt.offline'], zh['receipt.not_saved']]],
  );
  assert.equal(page.field.value, 'https://e.org/a 刚断网');
});

test('a first try refused for its rate is not saved; a retry after an unknown outcome refused so stays unknown', async (t) => {
  const page = await home(t, {
    post: (sent) =>
      sent.body.input_text === 'https://e.org/limited'
        ? json(429, { error: { code: 'rate_limited' } })
        : sent.key === page.posts[0]?.key && page.posts.length > 1
          ? json(429, { error: { code: 'rate_limited' } })
          : json(503, { error: { code: 'unavailable' } }),
  });
  await page.type('https://e.org/unknown');
  await page.enter();
  assert.deepEqual(
    page.rows().map((r) => r.sub),
    [zh['receipt.unknown']],
  );
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.equal(page.posts.length, 2);
  assert.deepEqual(
    page.rows().map((r) => r.sub),
    [zh['receipt.unknown']],
    'a 429 now says nothing of the first try',
  );
  await page.type('https://e.org/limited');
  await page.enter();
  assert.deepEqual(
    page.rows().map((r) => [r.sub, r.meta]),
    [
      [zh['receipt.error'], zh['receipt.not_saved']],
      [zh['receipt.unknown'], zh['error.retry']],
    ],
  );
  assert.equal(page.field.value, 'https://e.org/limited', 'refused before anything was written: back in the bar');
});

test('with attachments Enter sends nothing and the bar says why, keeping the text', async (t) => {
  const page = await home(t);
  await page.type('附件说明');
  const file = new dom.window.File(['x'], 'a.png', { type: 'image/png' });
  await act(async () => {
    const event = new dom.window.Event('paste', { bubbles: true, cancelable: true });
    Object.assign(event, { clipboardData: { files: [file], items: [], types: ['Files'], getData: () => '' } });
    page.field.dispatchEvent(event);
  });
  await settle();
  assert.equal(page.hint(), zh['command.hint.files']);
  await page.enter();
  assert.equal(page.posts.length, 0);
  assert.equal(page.field.value, '附件说明');
});

test('a save command sends what follows it with the command and its hints and options from the registry', async (t) => {
  const page = await home(t, { statuses: [status('accepted', [item()])] });
  await page.type('/开源 https://github.com/xxx/xxx');
  await page.enter();
  assert.deepEqual(page.posts[0]?.body, {
    input_text: 'https://github.com/xxx/xxx',
    source_kind: 'manual',
    client: 'web',
    command: 'open_source',
    hints: { type_hint: 'project' },
    options: { discovery_policy: 'save' },
  });
});

test('getIngestion that fails is asked again; Clear empties the receipts and asks no more', async (t) => {
  const page = await home(t, { statuses: ['fail', status('processing', [item({ status: 'processing' })])] });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  assert.equal(page.rows()[0]?.meta, zh['state.processing.queued'], 'saved, the items not read yet');
  await page.wait(1000);
  assert.equal(page.rows()[0]?.meta, zh['state.processing.processing']);
  const clear = page.button(zh['receipt.clear']);
  assert.ok(clear);
  await act(async () => clear.click());
  await settle();
  assert.equal(page.section(), null);
  const asked = page.gets.length;
  await page.wait(60_000);
  assert.equal(page.gets.length, asked);
});

test('in English the receipt is in English', async (t) => {
  const page = await home(t, { locale: 'en', statuses: [status('completed', [item({ status: 'succeeded' })])] });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  assert.deepEqual(page.rows(), [
    {
      mark: en['type.project'],
      title: 'https://github.com/xxx/xxx',
      sub: en['receipt.saved_processing'],
      meta: en['receipt.done'],
    },
  ]);
  assert.equal(page.section()?.querySelector('.section-title span')?.textContent, en['receipt.title']);
});
