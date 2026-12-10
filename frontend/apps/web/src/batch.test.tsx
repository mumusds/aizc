// T003 on the home page (ADR-082 point 2): a save in which more than batch_preview_threshold links may begin is
// previewed first (previewIngestion, with the body the save would send); shown when it has more items, saved at once
// when it has not; Save sends what was previewed, Cancel nothing. What stops a save says why under the bar, the text
// kept: too many links, too long to send, refused, no preview.
import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { afterEach, type TestContext, test } from 'node:test';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { BODY_MAX_BYTES, bytes, linkStarts, PREVIEW_WAIT_MS, type PreviewItem } from './batch.ts';
import { catalogs } from './i18n.ts';
import { forgetReceipts } from './ingest.ts';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';

const { document } = dom.window;
const original = globalThis.fetch;
const zh = catalogs['zh-CN'];
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const PREFERENCES = {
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
const RECEIPT = { ingestion_id: ID, job_id: ID, status: 'accepted', status_url: `/api/v1/ingestions/${ID}` };
const RESOURCE = '55555555-5555-4555-8555-555555555555';
const links = (n: number, from = 0) => Array.from({ length: n }, (_, i) => `https://e.org/${from + i}`);
const fresh = (link: string): PreviewItem => ({
  status: 'new',
  resource_id: null,
  resource_type: 'article',
  resource_subtype: null,
  title: link,
});

let users = 0;
let mounted: (() => Promise<void>) | null = null;
afterEach(async () => {
  await act(async () => forgetReceipts()); // the page's receipts are the module's: none left for the next case
  await mounted?.();
  mounted = null;
  globalThis.fetch = original;
});

const settle = () =>
  act(async () => {
    for (let i = 0; i < 20; i += 1) await Promise.resolve();
  });

type Answer = Response | 'hang';

/** The home page signed in; each preview answered by `previewed` (its n-th), each save with a 202. */
async function home(t: TestContext, previewed: (body: Record<string, unknown>, n: number) => Answer | Promise<Answer>) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: Date.UTC(2026, 11, 9) });
  const previews: Record<string, unknown>[] = [];
  const saves: Record<string, unknown>[] = [];
  users += 1;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const path = url.replace('/api/v1', '');
    const method = init?.method ?? 'GET';
    const given = () =>
      new Promise<never>((_, reject) =>
        init?.signal?.addEventListener('abort', () => reject(new DOMException('given up', 'AbortError'))),
      );
    if (path === '/auth/me') {
      return json(200, { id: `u-${users}`, workspace_id: 'w-1', username: 'lin', csrf_token: 't', locale: 'zh-CN' });
    }
    if (path === '/settings/preferences') return json(200, PREFERENCES);
    if (path === '/ingestions/preview' && method === 'POST') {
      const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
      previews.push(body);
      const answer = await Promise.race([previewed(body, previews.length), given()]);
      return answer === 'hang' ? given() : answer;
    }
    if (path === '/ingestions' && method === 'POST') {
      saves.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
      return json(202, RECEIPT);
    }
    if (path === `/ingestions/${ID}` && method === 'GET') return json(503, { error: { code: 'unavailable' } });
    throw new Error(`unexpected ${method} ${url}`);
  }) as typeof fetch;
  dom.window.history.replaceState(null, '', '/');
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
  // compared with ===, never printed by a failing assert: a jsdom element is too big to inspect
  const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]');
  const press = async (name: string) => {
    const button = [...(dialog()?.querySelectorAll('button') ?? [])].find((b) => b.textContent === name);
    assert.ok(button, `the dialog's ${name}`);
    await act(async () => button.click());
    await settle();
  };
  const hint = () => container.querySelector('.cmd__hint')?.textContent ?? null;
  const wait = async (ms: number) => {
    await act(async () => t.mock.timers.tick(ms));
    await settle();
  };
  return { field, type, enter, dialog, press, hint, wait, previews, saves };
}

const BODY = (text: string) => ({ input_text: text, source_kind: 'manual', client: 'web' });

test('links may begin in as many places as the save makes links, or more: never fewer', () => {
  assert.equal(linkStarts('a https://x.org/1 HTTP://y.org hTtPs://z git@github.com:a/b http:/no git@ nohost'), 4);
  assert.equal(linkStarts('[https://a.org](https://b.org)'), 2); // the save makes one link of the two
  assert.equal(linkStarts('中git@github.com:a/b'), 1); // after a CJK character: the save's \b (Unicode) has no edge
  assert.equal(linkStarts('xgit@github.com:a/b'), 0);
  assert.equal(linkStarts('ftp://x.org'), 0);
});

test('a save in which no more than 20 links may begin is not previewed', async (t) => {
  const page = await home(t, () => assert.fail('no preview'));
  const text = links(20).join('\n');
  await page.type(text);
  await page.enter();
  assert.deepEqual(page.saves, [BODY(text)]);
  assert.equal(page.previews.length, 0);
  assert.equal(page.field.value, '');
});

test('more than 20 places but no more than 20 items: previewed, not shown, saved as previewed', async (t) => {
  // 21 places a link may begin, 20 links: one Markdown link's label is itself a link
  const text = [`[https://e.org/x](https://e.org/y)`, ...links(19)].join('\n');
  const page = await home(t, () => json(200, { items: [...links(20)].map(fresh) }));
  await page.type(text);
  await page.enter();
  assert.deepEqual(page.previews, [BODY(text)]);
  assert.ok(page.dialog() === null, 'no preview open');
  assert.deepEqual(page.saves, [BODY(text)]);
  assert.equal(page.field.value, '');
});

test('more than 20 items: the preview shows how many are new, saved already, repeated, and each; Save sends it', async (t) => {
  const asked = [...links(22), 'https://e.org/0', 'https://github.com/xxx/xxx'];
  const items: PreviewItem[] = [
    ...links(22).map(fresh),
    { ...fresh('https://e.org/0'), status: 'repeated' },
    { status: 'existing', resource_id: RESOURCE, resource_type: 'project', resource_subtype: null, title: 'xxx/xxx' },
  ];
  const text = `看看 ${asked.join(' ')}`;
  const page = await home(t, () => json(200, { items }));
  await page.type(text);
  await page.enter();
  assert.deepEqual(page.previews, [BODY(text)]);
  assert.equal(page.saves.length, 0, 'nothing saved before Save');
  const dialog = page.dialog();
  assert.ok(dialog);
  assert.equal(dialog.querySelector('h2')?.textContent, zh['batch.preview.title']);
  assert.ok(dialog.textContent?.includes(zh['batch.preview.lead'].replace('{count}', '24')));
  const counts = [...dialog.querySelectorAll('.stat')].map((stat) => [
    stat.querySelector('dt')?.textContent,
    stat.querySelector('dd')?.textContent,
  ]);
  assert.deepEqual(counts, [
    [zh['batch.preview.new'], '22'],
    [zh['batch.preview.existing'], '1'],
    [zh['batch.preview.repeated'], '1'],
  ]);
  const rows = [...dialog.querySelectorAll('.row')].map((row) => [
    row.querySelector('.row__title')?.textContent,
    row.querySelector('.pill')?.textContent,
  ]);
  assert.equal(rows.length, 24);
  assert.deepEqual(rows[0], ['https://e.org/0', zh['batch.preview.new']]);
  assert.deepEqual(rows[22], ['https://e.org/0', zh['batch.preview.repeated']]);
  assert.deepEqual(rows[23], ['xxx/xxx', zh['batch.preview.existing']]);
  assert.equal(page.field.value, text, 'the bar keeps the text while the preview is open');
  await page.press(zh['batch.preview.confirm'].replace('{count}', '24'));
  assert.ok(page.dialog() === null, 'no preview open');
  assert.deepEqual(page.saves, [BODY(text)]);
  assert.equal(page.field.value, '');
});

test('Cancel sends nothing and leaves the text in the bar', async (t) => {
  const text = links(21).join(' ');
  const page = await home(t, () => json(200, { items: links(21).map(fresh) }));
  await page.type(text);
  await page.enter();
  await page.press(zh['common.cancel']);
  assert.ok(page.dialog() === null, 'no preview open');
  assert.equal(page.saves.length, 0);
  assert.equal(page.field.value, text);
});

test('too many links: the hint says at most 200, the text stays; another text, and the hint goes', async (t) => {
  const page = await home(t, () =>
    json(422, {
      error: {
        code: 'invalid_request',
        message: 'x',
        retryable: false,
        trace_id: 't',
        details: { fields: ['body.input_text'], limit: 'batch_max_items' },
      },
    }),
  );
  const text = links(201).join(' ');
  await page.type(text);
  await page.enter();
  assert.equal(page.hint(), zh['batch.too_many'].replace('{max}', '200'));
  assert.equal(page.field.value, text);
  assert.equal(page.saves.length, 0);
  await page.type(`${text} `);
  assert.notEqual(page.hint(), zh['batch.too_many'].replace('{max}', '200'));
});

test('a preview refused for anything else, or not answered, says so; the text stays', async (t) => {
  const answers: Answer[] = [
    json(422, { error: { code: 'invalid_request', details: { fields: ['body.input_text'] } } }),
    json(413, { error: { code: 'payload_too_large', details: {} } }),
    json(503, { error: { code: 'unavailable', details: {} } }),
    'hang',
  ];
  const page = await home(t, (_, n) => answers[n - 1] ?? assert.fail('no more previews'));
  const text = links(30).join(' ');
  await page.type(text);
  for (const says of [zh['receipt.error'], zh['receipt.error'], zh['batch.preview.failed']]) {
    await page.enter();
    assert.equal(page.hint(), says);
    assert.equal(page.field.value, text);
  }
  await page.enter(); // no answer: given up once PREVIEW_WAIT_MS have passed
  assert.equal(page.hint(), null);
  await page.wait(PREVIEW_WAIT_MS - 1);
  assert.equal(page.hint(), null);
  await page.wait(1);
  assert.equal(page.hint(), zh['batch.preview.failed']);
  assert.equal(page.saves.length, 0);
  assert.equal(page.previews.length, 4);
});

test('a text too long to send is not sent: the hint says how long it may be', async (t) => {
  const page = await home(t, () => assert.fail('no preview'));
  // the body as sent: the text, and the JSON around it, in UTF-8 bytes
  const room = BODY_MAX_BYTES - new TextEncoder().encode(JSON.stringify(BODY(''))).length;
  const text = `${'字'.repeat(Math.floor(room / 3))}${'a'.repeat(room % 3)}`;
  await page.type(text);
  await page.enter();
  assert.equal(page.saves.length, 1, 'exactly as long as the API takes: sent');
  await page.type(`${text}a`);
  await page.enter();
  assert.equal(page.hint(), zh['batch.too_long'].replace('{limit}', bytes(BODY_MAX_BYTES)));
  assert.equal(bytes(BODY_MAX_BYTES), '2.0 MB');
  assert.equal(page.saves.length, 1);
  assert.equal(page.previews.length, 0);
});

test('an answer for a text the bar no longer holds is dropped', async (t) => {
  let answer: (response: Response) => void = () => {};
  const page = await home(t, () => new Promise<Response>((resolve) => (answer = resolve)));
  const text = links(25).join(' ');
  await page.type(text);
  await page.enter();
  await page.type(`${text} 还有`);
  await act(async () => answer(json(200, { items: links(25).map(fresh) })));
  await settle();
  assert.ok(page.dialog() === null, 'no preview open');
  assert.equal(page.saves.length, 0);
  assert.equal(page.hint(), null);
});
