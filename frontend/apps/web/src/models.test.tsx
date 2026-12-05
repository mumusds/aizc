import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { afterEach, mock, test } from 'node:test';
import { act } from 'react';
import { createRoot, type Root as ReactRoot } from 'react-dom/client';
import { catalogs } from './i18n.ts';
import type { AISettings, Provider } from './Models.tsx';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';

// Settings → Models (T029, ADR-042 point 3): what the table shows for each entry, and a reading that fails.
const { document } = dom.window;
const original = globalThis.fetch;
const mounted: ReactRoot[] = []; // unmounted after each test: a page left open would still follow the address
afterEach(async () => {
  mock.timers.reset();
  for (const root of mounted.splice(0)) await act(async () => root.unmount());
  globalThis.fetch = original;
  document.body.replaceChildren();
});
const zh = catalogs['zh-CN'];
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const ME = { id: 'u1', workspace_id: 'w1', username: 'lin', csrf_token: 't', locale: 'zh-CN' };

let next = 0;
const entry = (fields: Partial<Provider>): Provider => ({
  id: `00000000-0000-4000-8000-${String((next += 1)).padStart(12, '0')}`,
  name: 'm',
  location: 'remote',
  role: 'generation',
  provider_type: 'openai_compatible',
  base_url: 'https://api.example.com/v1',
  model_name: 'gpt-x',
  enabled: true,
  api_key_configured: true,
  healthy: null,
  last_checked_at: null,
  input_price: 0.15,
  output_price: 0.6,
  version: 'a'.repeat(64),
  retired: false,
  ...fields,
});
const settings = (providers: Provider[]): AISettings => ({ enabled: true, providers, revision: '1' });

/** Answers currentUser, then each other request with the next of `answers`. */
type Answer = (init?: RequestInit) => Response | Promise<Response>;
function server(...answers: Answer[]) {
  const asked: string[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (url.endsWith('/auth/me')) return json(200, ME);
    asked.push(`${init?.method} ${url}`);
    const answer = answers.shift();
    if (!answer) throw new Error(`unexpected ${url}`);
    return answer(init);
  }) as typeof fetch;
  return asked;
}

async function open(path = '/settings/models') {
  dom.window.history.replaceState(null, '', path);
  const container = document.body.appendChild(document.createElement('div'));
  const root = createRoot(container);
  mounted.push(root);
  await act(async () =>
    root.render(
      <Providers locale="zh-CN">
        <Root />
      </Providers>,
    ),
  );
  return container;
}
const rows = (container: Element) =>
  [...container.querySelectorAll('tbody tr')].map((row) =>
    [...row.querySelectorAll('td')].map((cell) => cell.textContent ?? ''),
  );
const notes = (container: Element) => [...container.querySelectorAll('.note')].map((note) => note.textContent);
/** No answer until the request is given up; then it fails as fetch fails then. */
const noAnswer: Answer = (init) =>
  new Promise((_answer, fail) =>
    init?.signal?.addEventListener('abort', () => fail(new DOMException('given up', 'AbortError'))),
  );
/** A yes whose body never ends until the request is given up. */
const hangingBody: Answer = (init) =>
  new Response(
    new ReadableStream({
      start: (stream) =>
        init?.signal?.addEventListener('abort', () => stream.error(new DOMException('given up', 'AbortError'))),
    }),
    { status: 200, headers: { 'content-type': 'application/json' } },
  );
const notices = () => [...document.querySelectorAll('.toast')].map((t) => t.textContent);

test('the models section sits between preferences and access tokens, and reads the settings once', async () => {
  const asked = server(() => json(200, settings([])));
  const container = await open();
  assert.deepEqual(
    [...container.querySelectorAll('.subnav a')].map((a) => [a.textContent, a.getAttribute('aria-current')]),
    [
      [zh['settings.section.prefs'], null],
      [zh['settings.section.models'], 'page'],
      [zh['settings.section.tokens'], null],
    ],
  );
  assert.deepEqual(asked, ['GET /api/v1/settings/ai']);
  assert.deepEqual(rows(container), [[zh['settings.models.empty']]]);
  assert.equal(container.querySelector('.panel__foot')?.textContent, zh['settings.models.host_note']);
});

test('each entry shows its place, role, model, prices and one state, in the order ADR-042 gives', async () => {
  const checked = new Date(Date.now() - 3 * 60_000).toISOString();
  server(() =>
    json(
      200,
      settings([
        entry({ name: '云端', healthy: true, last_checked_at: checked }),
        entry({ name: '坏的', healthy: false, input_price: 2.5, output_price: 10.1234 }),
        entry({ name: '没价', output_price: null }),
        entry({ name: '停用', enabled: false, healthy: true }),
        entry({
          name: '本机',
          location: 'host',
          role: 'embedding',
          model_name: 'bge-m3',
          enabled: true,
          retired: true,
        }),
        entry({ name: '旧的', location: 'host', role: 'rerank', enabled: false, retired: true, healthy: false }),
        entry({ name: '内网', location: 'connector', base_url: '', input_price: null, output_price: null }),
        entry({ name: '替身', provider_type: 'fake', base_url: '' }),
      ]),
    ),
  );
  const container = await open();
  const checkedLine = zh['settings.models.checked'].replace('{time}', '3分钟前');
  const price = (input: string, output: string) =>
    zh['settings.models.price'].replace('{input}', input).replace('{output}', output);
  const remote = zh['settings.models.remote'];
  const generation = zh['settings.models.role.generation'];
  assert.deepEqual(rows(container), [
    ['云端', remote, generation, `gpt-x${price('US$0.15', 'US$0.60')}`, zh['settings.models.ok'] + checkedLine],
    ['坏的', remote, generation, `gpt-x${price('US$2.50', 'US$10.1234')}`, zh['settings.models.down']],
    ['没价', remote, generation, `gpt-x${zh['settings.models.no_price']}`, zh['settings.models.untested']],
    ['停用', remote, generation, `gpt-x${price('US$0.15', 'US$0.60')}`, zh['settings.models.off']],
    ['本机', zh['settings.models.host'], zh['settings.models.role.embedding'], 'bge-m3', zh['settings.models.retired']],
    ['旧的', zh['settings.models.host'], zh['settings.models.role.rerank'], 'gpt-x', zh['settings.models.retired']],
    ['内网', zh['settings.models.connector'], generation, 'gpt-x', zh['settings.models.untested']],
    [
      `替身${zh['settings.models.fake']}`,
      remote,
      generation,
      `gpt-x${price('US$0.15', 'US$0.60')}`,
      zh['settings.models.untested'],
    ],
  ]);
  const tones = [...container.querySelectorAll('tbody .pill')].map((pill) => pill.className);
  assert.deepEqual(tones, [
    'pill pill--ok',
    'pill pill--danger',
    'pill',
    'pill',
    'pill pill--warn',
    'pill pill--warn',
    'pill',
    'pill',
  ]);
  assert.equal(container.querySelector('tbody .tag')?.getAttribute('title'), zh['settings.models.fake_note']);
  // Only a retired entry still switched on holds the saves back, so only it is named above the table.
  assert.deepEqual(notes(container), [zh['settings.models.retired_note'].replace('{name}', '本机')]);
});

test('the table scrolls sideways on a narrow screen, and the keyboard can reach it by the name of the section', async () => {
  server(() => json(200, settings([entry({ model_name: 'm'.repeat(200) })])));
  const container = await open();
  const region = container.querySelector('.table-wrap');
  assert.equal(region?.getAttribute('tabindex'), '0');
  assert.equal(region?.getAttribute('role'), 'region');
  const named = document.getElementById(region?.getAttribute('aria-labelledby') ?? '');
  assert.equal(named?.textContent, zh['settings.section.models']);
});

test('twenty entries, the most a workspace keeps, say so above the table', async () => {
  server(() => json(200, settings(Array.from({ length: 20 }, () => entry({})))));
  const container = await open();
  assert.equal(rows(container).length, 20);
  assert.deepEqual(notes(container), [zh['settings.models.full']]);
});

test('settings that cannot be read leave the section empty and say so', async () => {
  server(() => json(503, { error: { code: 'unavailable' } }));
  const container = await open();
  assert.ok(container.querySelector('table') === null, 'nothing shown as if it were the settings');
  assert.ok(notices().includes(zh['auth.unavailable']));
});

test('a session gone when the settings are read shows the sign-in page', async () => {
  server(() => json(401, { error: { code: 'not_authenticated' } }));
  const container = await open();
  assert.equal(dom.window.location.pathname, '/login');
  assert.equal(container.querySelector('[role="alert"]')?.textContent, zh['auth.session_ended']);
  assert.ok(!notices().includes(zh['auth.unavailable']), 'the sign-in page says it; no second notice');
});

test('a page brought back from the back-forward cache reads the settings again; an older answer coming last is not shown', async () => {
  let first: (answer: Response) => void = () => {};
  const asked = server(
    () => new Promise<Response>((resolve) => (first = resolve)) as unknown as Response,
    () => json(200, settings([entry({ name: '后来的' })])),
  );
  const container = await open();
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: false })));
  assert.deepEqual(asked, ['GET /api/v1/settings/ai'], 'a page shown for the first time is not read twice');
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  assert.deepEqual(asked, ['GET /api/v1/settings/ai', 'GET /api/v1/settings/ai']);
  assert.equal(rows(container)[0]?.[0], '后来的');
  await act(async () => first(json(200, settings([entry({ name: '先前的' })]))));
  assert.deepEqual(
    rows(container).map((row) => row[0]),
    ['后来的'],
  );
});

test('closing the section gives its reading up, and says nothing of it', async () => {
  let givenUp = false;
  server((init) => {
    init?.signal?.addEventListener('abort', () => (givenUp = true));
    return noAnswer(init);
  });
  const container = await open();
  globalThis.fetch = (async () => json(200, { items: [] })) as typeof fetch; // the tokens section's own readings
  await act(async () => (container.querySelectorAll('.subnav a')[2] as HTMLElement).click());
  assert.equal(dom.window.location.pathname, '/settings/tokens');
  assert.ok(givenUp, 'the request was given up');
  assert.ok(!notices().includes(zh['auth.unavailable']));
});

test('a reading whose answer does not come whole in 30 seconds is given up, and says so', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  server(hangingBody);
  const container = await open();
  await act(async () => mock.timers.tick(29_999));
  assert.ok(!notices().includes(zh['auth.unavailable']), 'still waiting');
  await act(async () => mock.timers.tick(1));
  mock.timers.reset();
  await act(async () => {});
  assert.ok(container.querySelector('table') === null);
  assert.ok(notices().includes(zh['auth.unavailable']));
});

test('a page left shows nothing of the settings when it comes back; a new reading that fails leaves nothing shown', async () => {
  server(
    () => json(200, settings([entry({ name: '原来的' })])),
    () => json(503, { error: { code: 'unavailable' } }),
  );
  const container = await open();
  assert.equal(rows(container)[0]?.[0], '原来的');
  await act(async () => {
    dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true }));
    // at once, before pagehide is over: the back-forward cache keeps the page as it is then
    assert.ok(container.querySelector('table') === null, 'not kept in the back-forward cache');
  });
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  assert.ok(container.querySelector('table') === null, 'the reading failed: nothing of the old settings');
  assert.ok(notices().includes(zh['auth.unavailable']));
});

test('a reading another took over from says nothing when it fails, and the newer settings stay', async () => {
  let fail: () => void = () => {};
  server(
    () => new Promise<Response>((_, reject) => (fail = () => reject(new TypeError('offline')))) as unknown as Response,
    () => json(200, settings([entry({ name: '后来的' })])),
  );
  const container = await open();
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await act(async () => fail());
  assert.deepEqual(
    rows(container).map((row) => row[0]),
    ['后来的'],
  );
  assert.ok(!notices().includes(zh['auth.unavailable']));
});

test('an answer that comes while the page is away is not shown, then or when it comes back', async () => {
  let answer: (response: Response) => void = () => {};
  const asked = server(
    () => new Promise<Response>((resolve) => (answer = resolve)),
    () => json(200, settings([entry({ name: '回来以后读到的' })])),
  );
  const container = await open();
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => answer(json(200, settings([entry({ name: '离开之前问的' })]))));
  assert.ok(container.querySelector('table') === null, 'kept in the back-forward cache with nothing shown');
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  assert.equal(asked.length, 2);
  assert.deepEqual(
    rows(container).map((row) => row[0]),
    ['回来以后读到的'],
  );
});

test('a late 401 to a reading sent before the page was left ends no session once a newer reading was answered', async () => {
  let answer: (response: Response) => void = () => {};
  server(
    () => new Promise<Response>((resolve) => (answer = resolve)),
    () => json(200, settings([entry({ name: '回来以后读到的' })])),
  );
  const container = await open();
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await act(async () => answer(json(401, { error: { code: 'not_authenticated' } })));
  assert.equal(dom.window.location.pathname, '/settings/models');
  assert.deepEqual(
    rows(container).map((row) => row[0]),
    ['回来以后读到的'],
  );
  assert.ok(!notices().includes(zh['auth.unavailable']));
});

test('a 401 whose body is still coming when the section closes ends no session from there', async () => {
  server(
    (init) =>
      new Response(
        new ReadableStream({
          start: (stream) =>
            init?.signal?.addEventListener('abort', () => stream.error(new DOMException('given up', 'AbortError'))),
        }),
        { status: 401, headers: { 'content-type': 'application/json' } },
      ),
  );
  const container = await open();
  globalThis.fetch = (async () => json(200, { items: [] })) as typeof fetch; // the tokens section's own readings
  await act(async () => (container.querySelectorAll('.subnav a')[2] as HTMLElement).click());
  await act(async () => {});
  assert.equal(dom.window.location.pathname, '/settings/tokens');
  assert.ok(!notices().includes(zh['auth.unavailable']));
});
