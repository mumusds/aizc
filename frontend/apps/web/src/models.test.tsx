import { appearanceRead, dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { afterEach, mock, test } from 'node:test';
import { act, StrictMode } from 'react';
import { createRoot, type Root as ReactRoot } from 'react-dom/client';
import { catalogs } from './i18n.ts';
import {
  answerProbe,
  forgetProbes,
  type HostModel,
  keepOnlyFor,
  keepSave,
  keptProbe,
  markOutdated,
  pendingSave,
  sendProbe,
  type Write,
} from './modelSaves.ts';
import type { AISettings, Provider } from './Models.tsx';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';

// Settings → Models (T029, ADR-042 points 3 and 7): what the table shows for each entry, a reading that fails, and the
// saves the switches make.
const { document } = dom.window;
const original = globalThis.fetch;
const mounted: ReactRoot[] = []; // unmounted after each test: a page left open would still follow the address
afterEach(async () => {
  mock.timers.reset();
  keepSave(null); // a save left not known by a test is not the next one's
  markOutdated(null); // nor a session it found outdated (each test's sessions are numbered from 1 again)
  whoami = ME;
  for (const root of mounted.splice(0)) await act(async () => root.unmount());
  forgetProbes(); // nor a test it kept (after the pages close: a request they give up is kept as they do)
  globalThis.fetch = original;
  document.body.replaceChildren();
});
const zh = catalogs['zh-CN'];
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const ME = { id: 'u1', workspace_id: 'w1', username: 'lin', csrf_token: 't', locale: 'zh-CN' };
let whoami = ME; // who currentUser says is signed in: another tab may sign in as someone else

let next = 0;
/**
 * An entry as setAISettings keeps it (backend/app/api/ai_settings.py): only a remote one has prices; a connector one
 * has no address, and names a connector of the workspace.
 */
const entry = (fields: Partial<Provider>): Provider => {
  const location = fields.location ?? 'remote';
  const remote = location === 'remote';
  return {
    id: `00000000-0000-4000-8000-${String((next += 1)).padStart(12, '0')}`,
    name: 'm',
    location,
    role: 'generation',
    provider_type: 'openai_compatible',
    base_url: remote ? 'https://api.example.com/v1' : location === 'host' ? 'http://127.0.0.1:8081/v1' : '',
    model_name: 'gpt-x',
    connector_id: location === 'connector' ? '00000000-0000-4000-8000-0000000000cc' : null,
    enabled: true,
    api_key_configured: remote,
    healthy: null,
    last_checked_at: null,
    input_price: remote ? 0.15 : null,
    output_price: remote ? 0.6 : null,
    version: 'a'.repeat(64),
    retired: false,
    ...fields,
  };
};
/** AISettings as getAISettings gives them, read-only fields included. */
type Read = AISettings & {
  daily_spent: number;
  daily_spent_unknown: boolean;
  daily_spent_unbounded: boolean;
  host_models: unknown[];
};
const ROUTING = { generation_public: null, generation_private: null, embedding: null, rerank: null };
/** The instance's host models are those of the host entries not retired (ai_settings.py read_settings). */
const settings = (providers: Provider[], fields: Partial<Read> = {}): Read => ({
  enabled: true,
  remote_content_policy: 'public_only',
  daily_budget: null,
  daily_spent: 0,
  daily_spent_unknown: false,
  daily_spent_unbounded: false,
  embedding_dimension: 1024,
  output_locale: null,
  routing: ROUTING,
  host_models: providers
    .filter((each) => each.location === 'host' && !each.retired)
    .map(({ base_url, provider_type, role, model_name }) => ({ base_url, provider_type, role, model_name })),
  providers,
  revision: '1',
  ...fields,
});

/** Answers currentUser and the appearance's read (nothing saved), then each other request with the next of `answers`. */
type Answer = (init?: RequestInit) => Response | Promise<Response>;
function server(...answers: Answer[]) {
  const asked: string[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (url.endsWith('/auth/me')) return json(200, whoami);
    if (appearanceRead(url, init)) return json(200, {});
    asked.push(`${init?.method} ${url}`);
    const answer = answers.shift();
    if (!answer) throw new Error(`unexpected ${url}`);
    return answer(init);
  }) as typeof fetch;
  return asked;
}

/** Renders the app at `path`; `strict`, inside StrictMode as main.tsx does (effects mounted twice). */
async function open(path = '/settings/models', strict = false) {
  dom.window.history.replaceState(null, '', path);
  const container = document.body.appendChild(document.createElement('div'));
  const root = createRoot(container);
  mounted.push(root);
  const app = (
    <Providers locale="zh-CN">
      <Root />
    </Providers>
  );
  await act(async () => root.render(strict ? <StrictMode>{app}</StrictMode> : app));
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
/** The entries' switches, in the table's order. */
const switches = (container: Element) => [...container.querySelectorAll<HTMLButtonElement>('table [role="switch"]')];
const click = (element: HTMLElement | undefined) => act(async () => element?.click());
const GET = 'GET /api/v1/settings/ai';
const PUT = 'PUT /api/v1/settings/ai';

type Body = Record<string, unknown> & { providers: Record<string, unknown>[] };
const READ_ONLY = new Set(['revision', 'daily_spent', 'daily_spent_unknown', 'daily_spent_unbounded', 'host_models']);
const ENTRY_READ_ONLY = new Set(['api_key_configured', 'healthy', 'last_checked_at', 'version', 'retired']);
const without = (fields: object, keys: Set<string>) =>
  Object.fromEntries(Object.entries(fields).filter(([key]) => !keys.has(key)));
/** ADR-042 point 7: the settings read, sent back whole, but for the read-only fields. */
const sent = (read: Read): Body => ({
  ...without(read, READ_ONLY),
  providers: read.providers.map((each) => without(each, ENTRY_READ_ONLY)),
});
/** A setAISettings request as it was sent: its If-Match and its body. */
const saved = (init: RequestInit | undefined) => ({
  ifMatch: (init?.headers as Record<string, string> | undefined)?.['If-Match'],
  body: JSON.parse(String(init?.body)) as Body,
});
/** Answers with `response`, keeping the request in `sends`. */
const keep =
  (sends: (RequestInit | undefined)[], response: () => Response): Answer =>
  (init) => {
    sends.push(init);
    return response();
  };
const flush = async () => {
  for (let turn = 0; turn < 5; turn += 1) await act(async () => {});
};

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
  const del = zh['settings.models.delete']; // every entry but the connector's can be deleted
  const hosts = zh['settings.models.test'] + del; // and tested
  const edits = zh['settings.models.test'] + zh['settings.models.edit'] + del; // only a remote entry can be edited
  const generation = zh['settings.models.role.generation'];
  assert.deepEqual(rows(container), [
    ['云端', remote, generation, `gpt-x${price('US$0.15', 'US$0.60')}`, zh['settings.models.ok'] + checkedLine, edits],
    ['坏的', remote, generation, `gpt-x${price('US$2.50', 'US$10.1234')}`, zh['settings.models.down'], edits],
    ['没价', remote, generation, `gpt-x${zh['settings.models.no_price']}`, zh['settings.models.untested'], edits],
    ['停用', remote, generation, `gpt-x${price('US$0.15', 'US$0.60')}`, zh['settings.models.off'], edits],
    [
      '本机',
      zh['settings.models.host'],
      zh['settings.models.role.embedding'],
      'bge-m3',
      zh['settings.models.retired'],
      hosts,
    ],
    [
      '旧的',
      zh['settings.models.host'],
      zh['settings.models.role.rerank'],
      'gpt-x',
      zh['settings.models.retired'],
      hosts,
    ],
    ['内网', zh['settings.models.connector'], generation, 'gpt-x', zh['settings.models.untested'], ''],
    [
      `替身${zh['settings.models.fake']}`,
      remote,
      generation,
      `gpt-x${price('US$0.15', 'US$0.60')}`,
      zh['settings.models.untested'],
      edits,
    ],
  ]);
  // Every entry has a switch, named by the entry and showing whether it is on.
  assert.deepEqual(
    switches(container).map((each) => [each.getAttribute('aria-label'), each.getAttribute('aria-checked')]),
    [
      ['云端', 'true'],
      ['坏的', 'true'],
      ['没价', 'true'],
      ['停用', 'false'],
      ['本机', 'true'],
      ['旧的', 'false'],
      ['内网', 'true'],
      ['替身', 'true'],
    ],
  );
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

// Saves (ADR-042 point 7): each switch is one whole setAISettings, from the settings last read.

test('a switch is one whole save of the settings read, with their revision; the answer is shown, its revision sent next', async () => {
  const a = entry({ name: '甲', healthy: true });
  // The host entry is one of the instance's host models, as the server reads it: no prices, no key.
  const host = { base_url: 'http://tei:80', provider_type: 'tei', role: 'embedding', model_name: 'bge-m3' } as const;
  const b = entry({ name: '乙', location: 'host', ...host });
  const read = settings([a, b], {
    routing: { ...ROUTING, generation_public: a.id, embedding: b.id },
    daily_budget: 5,
    daily_spent: 1.25,
    revision: '7',
  });
  assert.deepEqual(read.host_models, [host]);
  assert.deepEqual([b.input_price, b.output_price, b.api_key_configured], [null, null, false]);
  const sends: (RequestInit | undefined)[] = [];
  const asked = server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, providers: [{ ...a, enabled: false }, b], revision: '8' })),
    keep(sends, () => json(200, { ...read, revision: '9' })),
  );
  const container = await open();
  await click(switches(container)[0]);
  const off = sent(read);
  off.providers[0] = { ...off.providers[0], enabled: false };
  assert.deepEqual(saved(sends[0]), { ifMatch: '"7"', body: off });
  assert.equal(switches(container)[0]?.getAttribute('aria-checked'), 'false', 'the answer is shown');
  assert.equal(rows(container)[0]?.[4], zh['settings.models.off']);
  await click(switches(container)[0]);
  assert.equal(saved(sends[1]).ifMatch, '"8"', 'the revision the answer gave');
  assert.equal(saved(sends[1]).body.providers[0]?.enabled, true);
  assert.deepEqual(asked, [GET, PUT, PUT]);
  assert.deepEqual(notices(), []);
});

test('while a save is on its way the switches wait, and a second click sends nothing', async () => {
  let answer: (response: Response) => void = () => {};
  const read = settings([entry({ name: '甲' }), entry({ name: '乙' })]);
  const asked = server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  const container = await open();
  await act(async () => {
    switches(container)[0]?.click();
    switches(container)[1]?.click(); // the same turn: before the switches are drawn as waiting
  });
  assert.ok(switches(container).every((each) => each.disabled));
  assert.deepEqual(asked, [GET, PUT]);
  await act(async () => answer(json(200, { ...read, revision: '2' })));
  assert.ok(switches(container).every((each) => !each.disabled));
});

test('a retired entry still on holds other saves back, by name; a retired entry switched off cannot be switched on', async () => {
  const asked = server(() =>
    json(
      200,
      settings([
        entry({ name: '别的' }),
        entry({ name: '撤下的', location: 'host', role: 'embedding', retired: true }),
        entry({ name: '旧的', location: 'host', role: 'rerank', retired: true, enabled: false }),
      ]),
    ),
  );
  const container = await open();
  await click(switches(container)[0]);
  await click(switches(container)[2]);
  assert.deepEqual(asked, [GET], 'nothing sent');
  assert.deepEqual(notices(), [
    zh['settings.models.retired_first'].replace('{name}', '撤下的'),
    zh['settings.models.retired_on'],
  ]);
});

test('switching off a retired entry switches every retired entry off in the same save; slots naming them stay', async () => {
  const other = entry({ name: '别的' });
  const one = entry({ name: '一', location: 'host', role: 'embedding', retired: true });
  const two = entry({ name: '二', location: 'host', role: 'rerank', retired: true });
  const old = entry({ name: '旧', location: 'host', role: 'embedding', retired: true, enabled: false });
  const read = settings([other, one, two, old], { routing: { ...ROUTING, embedding: one.id, rerank: two.id } });
  const sends: (RequestInit | undefined)[] = [];
  const after = [other, { ...one, enabled: false }, { ...two, enabled: false }, old];
  server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, providers: after, revision: '2' })),
  );
  const container = await open();
  await click(switches(container)[2]);
  const expected = sent(read);
  expected.providers = expected.providers.map((each, at) => (at === 0 ? each : { ...each, enabled: false }));
  assert.deepEqual(saved(sends[0]).body, expected);
  assert.deepEqual(notices(), [zh['settings.models.retired_off']]);
  assert.deepEqual(notes(container), [], 'none left on');
});

test('a save refused because the settings were saved elsewhere reads them again and says so; it is not sent again', async () => {
  let reading: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([entry({ name: '甲' })])),
    () => json(412, { error: { code: 'precondition_failed' } }),
    () => new Promise<Response>((resolve) => (reading = resolve)),
  );
  const container = await open();
  await click(switches(container)[0]);
  assert.ok(
    container.querySelector('table') === null,
    'the settings read are known to be old: nothing is saved from them',
  );
  assert.deepEqual(notices(), [], 'nothing said to have been read yet');
  await act(async () =>
    reading(json(200, settings([entry({ name: '别处改过的', enabled: false })], { revision: '5' }))),
  );
  assert.deepEqual(asked, [GET, PUT, GET]);
  assert.equal(rows(container)[0]?.[0], '别处改过的');
  assert.deepEqual(notices(), [zh['settings.models.changed_elsewhere']]);
});

for (const [status, code, key] of [
  [422, 'body.providers', 'settings.not_saved'],
  [409, 'provider_in_use', 'settings.models.in_use'],
  [409, 'conflict', 'settings.not_saved'],
  [403, 'forbidden', 'settings.not_saved'],
  [429, 'rate_limited', 'settings.not_saved'],
  [503, 'encryption_unavailable', 'settings.models.key_unavailable'],
] as const) {
  test(`a save refused with ${status} ${code} says why and keeps the settings read; it is not sent again`, async () => {
    const asked = server(
      () => json(200, settings([entry({ name: '甲' })])),
      () => json(status, { error: { code } }),
    );
    const container = await open();
    await click(switches(container)[0]);
    assert.deepEqual(asked, [GET, PUT]);
    assert.equal(switches(container)[0]?.getAttribute('aria-checked'), 'true');
    assert.deepEqual(notices(), [zh[key]]);
    assert.ok(pendingSave() === null);
  });
}

test('a yes whose body never came is a save made: the settings are read again to show it', async () => {
  const one = entry({ name: '一', location: 'host', role: 'embedding', retired: true });
  const asked = server(
    () => json(200, settings([one])),
    hangingBody,
    () => json(200, settings([{ ...one, enabled: false }], { revision: '2' })),
  );
  mock.timers.enable({ apis: ['setTimeout'] });
  const container = await open();
  await click(switches(container)[0]);
  await act(async () => mock.timers.tick(30_000));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET]);
  assert.equal(switches(container)[0]?.getAttribute('aria-checked'), 'false');
  assert.deepEqual(notices(), [zh['settings.models.retired_off']]);
  assert.ok(pendingSave() === null);
});

test('a resend answered yes whose body never came is the save made too: read again to show it', async () => {
  const one = entry({ name: '一', location: 'host', role: 'embedding', retired: true });
  const asked = server(
    () => json(200, settings([one])),
    () => json(502, {}),
    () => json(200, settings([one])),
    hangingBody,
    () => json(200, settings([{ ...one, enabled: false }], { revision: '2' })),
  );
  mock.timers.enable({ apis: ['setTimeout'] });
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  await act(async () => mock.timers.tick(30_000));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT, GET]);
  assert.equal(switches(container)[0]?.getAttribute('aria-checked'), 'false');
  assert.deepEqual(notices(), [zh['settings.models.retired_off']]);
  assert.ok(pendingSave() === null);
});

// Not known whether a save was made (ADR-042 point 7): the section shows only a note until the settings are read.

test('a save with no answer shows only a note; read at a newer revision, the settings are shown with a word to check', async () => {
  let reading: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([entry({ name: '甲' })])),
    () => json(502, {}),
    () => new Promise<Response>((resolve) => (reading = resolve)),
  );
  const container = await open();
  await click(switches(container)[0]);
  assert.ok(container.querySelector('table') === null, 'the settings shown before are not shown');
  assert.deepEqual(notes(container), [zh['settings.models.save_unknown']]);
  await act(async () => reading(json(200, settings([entry({ name: '甲', enabled: false })], { revision: '2' }))));
  assert.deepEqual(asked, [GET, PUT, GET], 'never sent again');
  assert.equal(switches(container)[0]?.getAttribute('aria-checked'), 'false');
  assert.deepEqual(notices(), [zh['settings.models.check_change']]);
  assert.ok(pendingSave() === null);
});

test('read at the revision it named, the save is sent again as it was; the yes to that is the save', async () => {
  const one = entry({ name: '一', location: 'host', role: 'embedding', retired: true });
  const read = settings([one], { revision: '4' });
  const sends: (RequestInit | undefined)[] = [];
  const asked = server(
    () => json(200, read),
    keep(sends, () => {
      throw new TypeError('offline');
    }),
    () => json(200, read),
    keep(sends, () => json(200, settings([{ ...one, enabled: false }], { revision: '5' }))),
  );
  const container = await open();
  await click(switches(container)[0]);
  assert.deepEqual(asked, [GET, PUT, GET, PUT]);
  assert.equal(saved(sends[0]).ifMatch, '"4"');
  assert.deepEqual(saved(sends[1]), saved(sends[0]), 'the same body, the same If-Match');
  assert.equal(switches(container)[0]?.getAttribute('aria-checked'), 'false');
  assert.deepEqual(notices(), [zh['settings.models.retired_off']], 'the notice of the save, once it is made');
  assert.ok(pendingSave() === null);
});

for (const [status, code, key, shown] of [
  [412, 'precondition_failed', 'settings.models.check_change', '又读到的'],
  [409, 'provider_in_use', 'settings.models.in_use', '读到的'],
  [422, 'body.providers', 'settings.not_saved', '读到的'],
  [503, 'encryption_unavailable', 'settings.models.key_unavailable', '又读到的'],
] as const) {
  test(`sent again and refused with ${status} ${code}: the settings read are shown and it is not sent a third time`, async () => {
    const at = (name: string, revision: string) => json(200, settings([entry({ name })], { revision }));
    const asked = server(
      () => at('甲', '1'),
      () => json(502, {}),
      () => at('读到的', '1'),
      () => json(status, { error: { code } }),
      () => at('又读到的', status === 412 ? '2' : '1'), // 412 and 503 read again; 409 and 422 show what was read
    );
    const container = await open();
    await click(switches(container)[0]);
    assert.deepEqual(asked, status === 412 || status === 503 ? [GET, PUT, GET, PUT, GET] : [GET, PUT, GET, PUT]);
    assert.equal(rows(container)[0]?.[0], shown);
    assert.deepEqual(notices(), [zh[key]]);
    assert.ok(pendingSave() === null);
  });
}

test('sent again and refused for the missing key, then read at a newer revision: shown with a word to check', async () => {
  const asked = server(
    () => json(200, settings([entry({})])),
    () => json(502, {}),
    () => json(200, settings([entry({})])),
    () => json(503, { error: { code: 'encryption_unavailable' } }),
    () => json(200, settings([entry({ name: '新的' })], { revision: '2' })),
  );
  const container = await open();
  await click(switches(container)[0]);
  assert.deepEqual(asked, [GET, PUT, GET, PUT, GET]);
  assert.equal(rows(container)[0]?.[0], '新的');
  assert.deepEqual(notices(), [zh['settings.models.check_change']]);
});

test('while not known, a reading that fails says nothing and is tried after 3 s, then twice as long, up to 30 s', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  const down = () => json(503, { error: { code: 'unavailable' } });
  const asked = server(
    () => json(200, settings([entry({})])),
    () => json(502, {}),
    ...Array.from({ length: 7 }, () => down),
  );
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET], 'read at once');
  for (const wait of [3000, 6000, 12_000, 24_000, 30_000, 30_000]) {
    const before = asked.length;
    await act(async () => mock.timers.tick(wait - 1));
    await flush();
    assert.equal(asked.length, before, `not before ${wait} ms`);
    await act(async () => mock.timers.tick(1));
    await flush();
    assert.equal(asked.length, before + 1, `read again after ${wait} ms`);
  }
  assert.deepEqual(notes(container), [zh['settings.models.save_unknown']]);
  assert.deepEqual(notices(), []);
});

for (const [status, code] of [
  [403, 'forbidden'],
  [429, 'rate_limited'],
] as const) {
  test(`sent again and refused with ${status}: still not known, read again later, then settled`, async () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    const read = settings([entry({})], { revision: '3' });
    const asked = server(
      () => json(200, read),
      () => json(502, {}),
      () => json(200, read),
      () => json(status, { error: { code } }),
      () => json(200, read),
      () => json(200, settings([entry({ enabled: false })], { revision: '4' })),
    );
    const container = await open();
    await click(switches(container)[0]);
    await flush();
    assert.deepEqual(asked, [GET, PUT, GET, PUT]);
    assert.deepEqual(notes(container), [zh['settings.models.save_unknown']]);
    await act(async () => mock.timers.tick(3000));
    await flush();
    assert.deepEqual(asked, [GET, PUT, GET, PUT, GET, PUT]);
    assert.equal(switches(container)[0]?.getAttribute('aria-checked'), 'false');
    assert.deepEqual(notices(), []);
  });
}

test('a resend whose 401 ends the session keeps the save; signed in again as the same user and workspace, it is settled', async () => {
  const one = entry({ name: '一', location: 'host', role: 'embedding', retired: true });
  const read = settings([one], { revision: '3' });
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(502, {})),
    () => json(200, read),
    () => json(401, { error: { code: 'not_authenticated' } }),
  );
  const first = await open();
  await click(switches(first)[0]);
  assert.equal(dom.window.location.pathname, '/login');
  assert.equal(pendingSave()?.revision, '3', 'kept');
  // Signed in again: a new page whose session is the same user in the same workspace.
  for (const root of mounted.splice(0)) await act(async () => root.unmount());
  document.body.replaceChildren();
  const asked = server(
    () => json(200, read),
    keep(sends, () => json(200, settings([{ ...one, enabled: false }], { revision: '4' }))),
  );
  const again = await open();
  assert.deepEqual(asked, [GET, PUT]);
  assert.deepEqual(saved(sends[1]), saved(sends[0]), 'the same request');
  assert.equal(switches(again)[0]?.getAttribute('aria-checked'), 'false');
  assert.deepEqual(notices(), [zh['settings.models.retired_off']]);
});

for (const [user, workspace] of [
  ['u2', 'w1'],
  ['u1', 'w2'],
] as const) {
  test(`a save kept for user ${user} in workspace ${workspace} is dropped for u1 in w1: not sent, not mentioned`, async () => {
    const body = sent(settings([entry({ name: '别人的' })])) as unknown as Write;
    keepSave({ user, workspace, body, revision: '1', done: [['settings.models.retired_off']], again: true });
    const asked = server(() => json(200, settings([entry({ name: '甲' })])));
    const answers = globalThis.fetch;
    let asking = 0; // who is signed in: only as the page starts, the save being dropped before it is judged
    globalThis.fetch = (async (url: string, init?: RequestInit) => {
      if (url.endsWith('/auth/me')) asking += 1;
      return answers(url, init);
    }) as typeof fetch;
    const container = await open();
    await flush();
    assert.deepEqual([asking, asked], [1, [GET]]);
    assert.equal(rows(container)[0]?.[0], '甲');
    assert.deepEqual(notices(), []);
    assert.ok(pendingSave() === null);
  });
}

test('a section closed while its save is on its way keeps the save as not known, and settles it when opened again', async () => {
  const read = settings([entry({ name: '甲' })], { revision: '2' });
  server(() => json(200, read), noAnswer);
  const container = await open();
  await click(switches(container)[0]);
  const tokens = (async () => json(200, { items: [] })) as typeof fetch; // the tokens section's own readings
  globalThis.fetch = tokens;
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[2]);
  await flush();
  assert.equal(pendingSave()?.revision, '2');
  const asked = server(() => json(200, { ...read, providers: [entry({ name: '甲', enabled: false })], revision: '3' }));
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[1]);
  await flush();
  assert.deepEqual(asked, [GET]);
  assert.equal(switches(container)[0]?.getAttribute('aria-checked'), 'false');
  assert.deepEqual(notices(), [zh['settings.models.check_change']]);
  assert.ok(pendingSave() === null);
});

test('a page left while a save is not known stops reading; brought back, it settles the save', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  const read = settings([entry({})], { revision: '6' });
  const asked = server(
    () => json(200, read),
    () => json(502, {}),
    () => json(503, { error: { code: 'unavailable' } }),
    () => json(200, read),
    () => json(200, { ...read, revision: '7' }),
  );
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET]);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => mock.timers.tick(60_000));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET], 'nothing read while away');
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, GET, PUT]);
  assert.ok(pendingSave() === null);
  assert.ok(container.querySelector('table') !== null);
});

// Deleting entries, and switching all retired entries off at once (ADR-042 point 3).

const buttons = (container: Element, key: 'settings.models.delete' | 'settings.models.retired_off_all') =>
  [...container.querySelectorAll<HTMLButtonElement>('button')].filter((each) => each.textContent === zh[key]);
const rowOf = (button: HTMLButtonElement | undefined) => button?.closest('tr')?.querySelector('td')?.textContent;

test('deleting asks nothing, clears the slots naming the entry and says so; a connector entry has no delete', async () => {
  const a = entry({ name: '甲' });
  const h = entry({ name: '本机', location: 'host', role: 'embedding', model_name: 'bge-m3' });
  const c = entry({ name: '内网', location: 'connector', connector_id: '00000000-0000-4000-8000-0000000000aa' });
  const read = settings([a, h, c], {
    routing: { ...ROUTING, generation_public: a.id, generation_private: c.id, embedding: h.id },
  });
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () =>
      json(200, {
        ...read,
        providers: [h, c],
        routing: { ...ROUTING, generation_private: c.id, embedding: h.id },
        revision: '2',
      }),
    ),
  );
  const container = await open();
  assert.deepEqual(buttons(container, 'settings.models.delete').map(rowOf), ['甲', '本机']);
  await click(buttons(container, 'settings.models.delete')[0]);
  const expected = sent(read);
  expected.providers = expected.providers.slice(1);
  expected.routing = { ...ROUTING, generation_private: c.id, embedding: h.id };
  assert.deepEqual(saved(sends[0]), { ifMatch: '"1"', body: expected });
  assert.deepEqual(
    rows(container).map((row) => row[0]),
    ['本机', '内网'],
  );
  assert.deepEqual(notices(), [zh['settings.models.deleted']]);
});

test('deleting a retired entry switches the other retired entries off in the same save, and says both', async () => {
  const other = entry({ name: '别的' });
  const one = entry({ name: '一', location: 'host', role: 'embedding', retired: true });
  const two = entry({ name: '二', location: 'host', role: 'rerank', retired: true });
  const old = entry({ name: '旧', location: 'host', role: 'embedding', retired: true, enabled: false });
  const read = settings([other, one, two, old], { routing: { ...ROUTING, embedding: one.id, rerank: two.id } });
  const sends: (RequestInit | undefined)[] = [];
  const after = [other, { ...two, enabled: false }, old];
  server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, providers: after, routing: { ...ROUTING, rerank: two.id }, revision: '2' })),
  );
  const container = await open();
  await click(buttons(container, 'settings.models.delete')[1]);
  const expected = sent(read);
  expected.providers = expected.providers
    .filter((_, at) => at !== 1)
    .map((each, at) => (at === 1 ? { ...each, enabled: false } : each));
  expected.routing = { ...ROUTING, rerank: two.id }; // the slot naming the deleted one is cleared; the other stays
  assert.deepEqual(saved(sends[0]).body, expected);
  assert.deepEqual(notices(), [zh['settings.models.deleted'], zh['settings.models.retired_off']]);
});

test('deleting the only retired entry still on says only that it is deleted', async () => {
  const other = entry({ name: '别的' });
  const one = entry({ name: '一', location: 'host', role: 'embedding', retired: true });
  const sends: (RequestInit | undefined)[] = [];
  const read = settings([other, one]);
  server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, providers: [other], revision: '2' })),
  );
  const container = await open();
  await click(buttons(container, 'settings.models.delete')[1]);
  assert.deepEqual(saved(sends[0]).body.providers, [sent(read).providers[0]]);
  assert.deepEqual(notices(), [zh['settings.models.deleted']]);
});

test('with a retired entry still on, deleting another entry is held back by name and sends nothing', async () => {
  const asked = server(() =>
    json(200, settings([entry({ name: '别的' }), entry({ name: '撤下的', location: 'host', retired: true })])),
  );
  const container = await open();
  await click(buttons(container, 'settings.models.delete')[0]);
  assert.deepEqual(asked, [GET]);
  assert.deepEqual(notices(), [zh['settings.models.retired_first'].replace('{name}', '撤下的')]);
});

test('the button under the retired notes switches every retired entry off in one save, then is gone', async () => {
  const other = entry({ name: '别的' });
  const one = entry({ name: '一', location: 'host', role: 'embedding', retired: true });
  const two = entry({ name: '二', location: 'host', role: 'rerank', retired: true });
  const old = entry({ name: '旧', location: 'host', role: 'embedding', retired: true, enabled: false });
  const read = settings([other, one, two, old], { routing: { ...ROUTING, embedding: one.id } });
  const sends: (RequestInit | undefined)[] = [];
  const after = [other, { ...one, enabled: false }, { ...two, enabled: false }, old];
  server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, providers: after, revision: '2' })),
  );
  const container = await open();
  assert.equal(buttons(container, 'settings.models.retired_off_all').length, 1);
  await click(buttons(container, 'settings.models.retired_off_all')[0]);
  const expected = sent(read);
  expected.providers = expected.providers.map((each, at) => (at === 0 ? each : { ...each, enabled: false }));
  assert.deepEqual(saved(sends[0]), { ifMatch: '"1"', body: expected });
  assert.deepEqual(notices(), [zh['settings.models.retired_off']]);
  assert.deepEqual(buttons(container, 'settings.models.retired_off_all'), []);
  assert.deepEqual(notes(container), []);
});

test('deleting an entry the embedding profile uses is refused with the reason; the entry stays', async () => {
  const asked = server(
    () => json(200, settings([entry({ name: '甲', location: 'host', role: 'embedding' })])),
    () => json(409, { error: { code: 'provider_in_use' } }),
  );
  const container = await open();
  await click(buttons(container, 'settings.models.delete')[0]);
  assert.deepEqual(asked, [GET, PUT]);
  assert.equal(rows(container)[0]?.[0], '甲');
  assert.deepEqual(notices(), [zh['settings.models.in_use']]);
});

test('while a save is on its way the delete buttons and the retired button wait too', async () => {
  let answer: (response: Response) => void = () => {};
  const read = settings([entry({ name: '甲' }), entry({ name: '一', location: 'host', retired: true })]);
  server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  const container = await open();
  await click(buttons(container, 'settings.models.retired_off_all')[0]);
  const all = [
    ...buttons(container, 'settings.models.delete'),
    ...buttons(container, 'settings.models.retired_off_all'),
  ];
  assert.equal(all.length, 3);
  assert.ok(all.every((each) => each.disabled));
  const [kept, one] = read.providers;
  await act(async () => answer(json(200, { ...read, providers: [kept, { ...one, enabled: false }], revision: '2' })));
  const after = buttons(container, 'settings.models.delete');
  assert.equal(after.length, 2);
  assert.ok(after.every((each) => !each.disabled));
  assert.deepEqual(buttons(container, 'settings.models.retired_off_all'), []);
});

test('a page brought back before the next reading was due reads once: the reading due before it left is dropped', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  const read = settings([entry({})], { revision: '6' });
  const asked = server(
    () => json(200, read),
    () => json(502, {}),
    () => json(503, { error: { code: 'unavailable' } }), // the next reading is due in 3 s
    noAnswer, // the reading once it is back: still on its way when those 3 s are up
  );
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, GET]);
  await act(async () => mock.timers.tick(3000));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, GET], 'not read a second time');
});

test('a resend refused with 412 while the page is away reads nothing until it comes back', async () => {
  let resent: (response: Response) => void = () => {};
  const read = settings([entry({})], { revision: '6' });
  const asked = server(
    () => json(200, read),
    () => json(502, {}),
    () => json(200, read),
    () => new Promise<Response>((resolve) => (resent = resolve)),
    () => json(200, settings([entry({ enabled: false })], { revision: '7' })),
  );
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT]);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => resent(json(412, { error: { code: 'precondition_failed' } })));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT], 'nothing read while away');
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT, GET]);
  assert.equal(switches(container)[0]?.getAttribute('aria-checked'), 'false');
  assert.deepEqual(notices(), [zh['settings.models.check_change']]);
});

test('after a 412, a reading that fails says the change was not saved and the server cannot be reached', async () => {
  const asked = server(
    () => json(200, settings([entry({ name: '甲' })])),
    () => json(412, { error: { code: 'precondition_failed' } }),
    () => json(503, { error: { code: 'unavailable' } }),
  );
  const container = await open();
  await click(switches(container)[0]);
  assert.deepEqual(asked, [GET, PUT, GET]);
  assert.ok(container.querySelector('table') === null);
  assert.deepEqual(notices(), [zh['settings.not_saved'], zh['auth.unavailable']]);
});

test('a yes other than 200 is outside the contract: the save is not known, and so is a resend answered so', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  const read = settings([entry({ name: '甲' })], { revision: '3' });
  const accepted = () => json(202, settings([entry({ name: '甲', enabled: false })], { revision: '4' }));
  const asked = server(
    () => json(200, read),
    accepted,
    () => json(200, read),
    accepted,
  );
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT]);
  assert.deepEqual(notes(container), [zh['settings.models.save_unknown']]);
  assert.equal(pendingSave()?.revision, '3');
  assert.deepEqual(notices(), []);
});

for (const [user, workspace, revision] of [
  ['u2', 'w2', '1'],
  ['u2', 'w1', '9'],
  ['u1', 'w2', '1'],
] as const) {
  test(`a save kept for u1 in w1 is dropped, unsent, once another tab signed in as ${user} in ${workspace} (revision ${revision} there)`, async () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    const asked = server(
      () => json(200, settings([entry({ name: '甲' })])),
      () => json(502, {}),
      () => json(503, { error: { code: 'unavailable' } }), // read again later
      () => json(200, settings([entry({ name: '乙的' })], { revision })), // read as u2's, by u2's page
    );
    const container = await open();
    await click(switches(container)[0]);
    await flush();
    assert.deepEqual(asked, [GET, PUT, GET]);
    await act(async () =>
      dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })),
    );
    whoami = { ...ME, id: user, workspace_id: workspace, csrf_token: 't2' }; // a session of its own, so a token of its own
    await act(async () =>
      dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })),
    );
    await flush();
    assert.deepEqual(asked, [GET, PUT, GET, GET], 'not judged by their settings, nor sent to them');
    assert.equal(rows(container)[0]?.[0], '乙的');
    assert.deepEqual(notices(), []);
    assert.ok(pendingSave() === null);
  });
}

test('settings read while the same user signed in again elsewhere are not judged by: read again, sent in that session', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  const read = settings([entry({ name: '甲' })], { revision: '4' });
  const tokens: (string | undefined)[] = []; // the CSRF token of each save sent
  const sends: (RequestInit | undefined)[] = [];
  // The server checks the token against the session cookie before anything else (backend/app/auth.py).
  const checked = (answer: () => Response) => (init?: RequestInit) => {
    const token = (init?.headers as Record<string, string> | undefined)?.['X-CSRF-Token'];
    tokens.push(token);
    sends.push(init);
    return token === whoami.csrf_token ? answer() : json(403, { error: { code: 'csrf_failed' } });
  };
  const asked = server(
    () => json(200, read),
    checked(() => json(502, {})),
    () => {
      whoami = { ...ME, csrf_token: 't2' }; // another session of u1 in w1, in a browser without Web Locks
      return json(200, read);
    },
    () => json(200, read), // read again: the same session before and after, the same revision
    checked(() => json(200, { ...read, revision: '5' })), // sent again with this page's token: refused
    () => json(200, read), // judged again by the section opened for the session taken
    checked(() => json(200, { ...read, revision: '5' })),
  );
  const answers = globalThis.fetch;
  let asking = 0;
  let answer: (response: Response) => void = () => {};
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.endsWith('/auth/me') && (asking += 1) === 6 // asked again for the token refused: held here
      ? new Promise<Response>((resolve) => (answer = resolve))
      : answers(url, init)) as typeof fetch;
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET]);
  assert.deepEqual(notices(), [], 'not judged by what that reading gave');
  assert.equal(pendingSave()?.revision, '4', 'kept');
  await act(async () => mock.timers.tick(3000));
  await flush();
  assert.deepEqual([asking, tokens], [6, ['t', 't']]);
  assert.equal(pendingSave()?.revision, '4', 'still kept: refused for its token, not judged');
  await act(async () => answer(json(200, whoami)));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, GET, PUT, GET, PUT]);
  assert.deepEqual(tokens, ['t', 't', 't2'], 'sent again in the session taken');
  assert.deepEqual(saved(sends[2]), saved(sends[0]), 'as it was: the same body and If-Match');
  assert.ok(pendingSave() === null);
  assert.ok(rows(container).length === 1);
});

test('a save whose check finds another account after the settings drops it then; the first account back reads only', async () => {
  const read = settings([entry({ name: '甲' })], { revision: '4' });
  let phase = 0;
  const asked = server(
    () => json(200, read),
    () => json(502, {}),
    () => {
      phase = 1; // u2 signs in elsewhere while the settings are read
      return json(200, settings([entry({ name: '乙的' })], { revision: '4' }));
    },
    () => json(200, read), // read for u1, signed in again
  );
  const answers = globalThis.fetch;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (url.endsWith('/auth/me') && phase === 1) {
      phase = 2;
      whoami = { ...ME, csrf_token: 't3' }; // and u1 signs in again after that
      return json(200, { ...ME, id: 'u2', workspace_id: 'w2', csrf_token: 't2' });
    }
    return answers(url, init);
  }) as typeof fetch;
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  assert.equal(phase, 2);
  assert.ok(pendingSave() === null, 'dropped when u2 was found');
  assert.deepEqual(asked, [GET, PUT, GET, GET], 'u1 back: their settings read, nothing sent again');
  assert.equal(rows(container)[0]?.[0], '甲');
  assert.deepEqual(notices(), []);
});

test('a save dropped for another account: who is signed in is asked until the server answers, then theirs are shown', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  const asked = server(
    () => json(200, settings([entry({ name: '甲' })])),
    () => json(502, {}),
    () => json(503, { error: { code: 'unavailable' } }), // read again later
    () => json(200, settings([entry({ name: '乙的' })], { revision: '1' })), // read by the page opened for u2
  );
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  whoami = { ...ME, id: 'u2', workspace_id: 'w2', csrf_token: 't2' };
  const server2 = globalThis.fetch;
  let asking = 0; // currentUser, since the page is back: the save's check, then the page taking the session
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.endsWith('/auth/me') && [2, 3].includes((asking += 1))
      ? json(503, { error: { code: 'unavailable' } })
      : server2(url, init)) as typeof fetch;
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.equal(asking, 2);
  assert.deepEqual(asked, [GET, PUT, GET]);
  assert.ok(container.querySelector('table') === null);
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
  await act(async () => mock.timers.tick(3000));
  await flush();
  assert.equal(asking, 3);
  assert.deepEqual(asked, [GET, PUT, GET]);
  assert.deepEqual(notices(), [zh['auth.unavailable']], 'said once, not at each try');
  await act(async () => mock.timers.tick(6000));
  await flush();
  assert.equal(asking, 4);
  assert.deepEqual(asked, [GET, PUT, GET, GET]);
  assert.equal(rows(container)[0]?.[0], '乙的');
  assert.ok(pendingSave() === null);
});

test('a page left while it takes the session of another account takes it when back, not reading the settings first', async () => {
  const asked = server(
    () => json(200, settings([entry({ name: '甲' })])),
    () => json(502, {}),
    () => json(503, { error: { code: 'unavailable' } }), // read again later
    () => json(200, settings([entry({ name: '乙的' })], { revision: '1' })), // read by the page opened for u2
  );
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  whoami = { ...ME, id: 'u2', workspace_id: 'w2', csrf_token: 't2' };
  const server2 = globalThis.fetch;
  let asking = 0; // currentUser, since the page is back
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.endsWith('/auth/me') && (asking += 1) === 2
      ? json(503, { error: { code: 'unavailable' } })
      : server2(url, init)) as typeof fetch;
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual([asking, asked], [2, [GET, PUT, GET]]);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual([asking, asked], [3, [GET, PUT, GET, GET]], 'who is signed in first, then their settings');
  assert.equal(rows(container)[0]?.[0], '乙的');
});

/** The page left, another account signed in meanwhile, and the page back: a save kept for u1 is dropped. */
async function droppedForAnother(failing: Record<number, Answer> = {}) {
  const asked = server(
    () => json(200, settings([entry({ name: '甲' })])),
    () => json(502, {}),
    () => json(503, { error: { code: 'unavailable' } }), // read again later
    () => json(200, settings([entry({ name: '乙的' })], { revision: '1' })), // read by the page opened for u2
  );
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  whoami = { ...ME, id: 'u2', workspace_id: 'w2', csrf_token: 't2' };
  const answers = globalThis.fetch;
  const asking = { count: 0 }; // currentUser, since the page is back: the save's check, then the page taking the session
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (!url.endsWith('/auth/me')) return answers(url, init);
    const answer = failing[(asking.count += 1)];
    return answer ? answer(init) : answers(url, init);
  }) as typeof fetch;
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  return { asked, container, asking };
}

test('a section opened again while the page takes the session of another account asks who is signed in first', async () => {
  const { asked, container, asking } = await droppedForAnother({ 2: () => json(503, {}) });
  assert.deepEqual([asking.count, asked], [2, [GET, PUT, GET]]);
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[0]); // preferences
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[1]); // the models section again
  await flush();
  assert.deepEqual([asking.count, asked], [3, [GET, PUT, GET, GET]], 'who is signed in first, then their settings');
  assert.equal(rows(container)[0]?.[0], '乙的');
});

test('a page left while it asks who is signed in gives that up; back, it asks again at once, one asking at a time', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  let given = false;
  const unavailable = () => json(503, { error: { code: 'unavailable' } });
  const { asked, container, asking } = await droppedForAnother({
    2: (init) =>
      new Promise<Response>((_answer, fail) =>
        init?.signal?.addEventListener('abort', () => {
          given = true;
          fail(new DOMException('given up', 'AbortError'));
        }),
      ),
    3: unavailable,
    4: unavailable,
  });
  assert.deepEqual([asking.count, given], [2, false]);
  await act(async () => {
    dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true }));
    dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true }));
  });
  await flush();
  assert.equal(given, true, 'given up when the page was left, so the sign-ins are not held back');
  assert.equal(asking.count, 3, 'asked again once it was back, by one asking');
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
  await act(async () => mock.timers.tick(3000));
  await flush();
  assert.equal(asking.count, 4);
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
  await act(async () => mock.timers.tick(6000));
  await flush();
  assert.equal(asking.count, 5);
  assert.deepEqual(asked, [GET, PUT, GET, GET]);
  assert.equal(rows(container)[0]?.[0], '乙的');
});

test('a save on its way when the section is opened again for a new session is judged by the new opening', async () => {
  let answer: (response: Response) => void = () => {};
  const read = settings([entry({ name: '甲' })], { revision: '5' });
  const off = settings([entry({ name: '甲', enabled: false })], { revision: '6' });
  const sends: (RequestInit | undefined)[] = [];
  const asked = server(
    () => json(200, read),
    () => json(403, { error: { code: 'csrf_failed' } }), // the cookie is another session's: the page asks who is in
    (init) => {
      sends.push(init); // the next click's save, on its way
      return new Promise<Response>((resolve) => (answer = resolve));
    },
    () => json(200, read), // read by the new opening: the same revision, so sent again
    keep(sends, () => json(200, off)),
  );
  const answers = globalThis.fetch;
  let hold = false;
  let who: (response: Response) => void = () => {};
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    hold && url.endsWith('/auth/me')
      ? new Promise<Response>((resolve) => (who = resolve))
      : answers(url, init)) as typeof fetch;
  const container = await open();
  hold = true;
  await click(switches(container)[0]);
  await flush();
  assert.deepEqual(notices(), [zh['settings.not_saved']]);
  await click(switches(container)[0]);
  assert.deepEqual(asked, [GET, PUT, PUT]);
  hold = false;
  whoami = { ...ME, csrf_token: 't2' }; // the same user and workspace, in a new session
  await act(async () => who(json(200, whoami)));
  await flush();
  assert.deepEqual(asked, [GET, PUT, PUT, GET, PUT], 'judged by the new opening: read, then sent again');
  assert.deepEqual(saved(sends[1]), saved(sends[0]));
  assert.equal(switches(container)[0]?.getAttribute('aria-checked'), 'false');
  await act(async () => answer(json(200, off)));
  await flush();
  assert.deepEqual(asked, [GET, PUT, PUT, GET, PUT], 'its own answer, late, changes nothing');
});

test("a save's 401 answered after the page was left and brought back ends no session", async () => {
  let answer: (response: Response) => void = () => {};
  const read = settings([entry({ name: '甲' })], { revision: '2' });
  const asked = server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
    () => json(200, read), // read when back: the same revision, so sent again
    () => json(200, settings([entry({ name: '甲', enabled: false })], { revision: '3' })),
  );
  const container = await open();
  await click(switches(container)[0]);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT]);
  await act(async () => answer(json(401, { error: { code: 'not_authenticated' } })));
  await flush();
  assert.equal(dom.window.location.pathname, '/settings/models');
  assert.equal(switches(container)[0]?.getAttribute('aria-checked'), 'false');
});

test('a page left while asking who is signed in for a save gives that up: no settings read then, and the turn is free', async () => {
  const read = settings([entry({ name: '甲' })], { revision: '2' });
  const asked = server(
    () => json(200, read),
    () => json(502, {}),
    () => json(200, read), // read when back: the same revision, so sent again
    () => json(200, settings([entry({ name: '甲', enabled: false })], { revision: '3' })),
  );
  const answers = globalThis.fetch;
  let hold = false;
  let who: (response: Response) => void = () => {};
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    hold && url.endsWith('/auth/me')
      ? new Promise<Response>((resolve, fail) => {
          who = resolve;
          init?.signal?.addEventListener('abort', () => fail(new DOMException('given up', 'AbortError')));
        })
      : answers(url, init)) as typeof fetch;
  const container = await open();
  hold = true;
  await click(switches(container)[0]);
  await flush();
  assert.deepEqual(asked, [GET, PUT]);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => who(json(200, ME)));
  await flush();
  assert.deepEqual(asked, [GET, PUT], 'the settings are not read for a page left');
  hold = false;
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT], 'judged at once when back: the turn was not kept');
  assert.equal(switches(container)[0]?.getAttribute('aria-checked'), 'false');
});

test('a save on its way when the page is left is judged as not known when it is back; its late answer changes nothing', async () => {
  let answer: (response: Response) => void = () => {};
  const a = entry({ name: '甲' });
  const sends: (RequestInit | undefined)[] = [];
  const asked = server(
    () => json(200, settings([a], { revision: '7' })),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (answer = resolve));
    },
    () => json(200, settings([{ ...a, enabled: false }], { revision: '9' })), // saved, and saved elsewhere since
    keep(sends, () => json(200, settings([a], { revision: '10' }))),
  );
  const container = await open();
  await click(switches(container)[0]);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET]);
  assert.deepEqual(notices(), [zh['settings.models.check_change']]);
  await act(async () => answer(json(200, settings([{ ...a, enabled: false }], { revision: '8' }))));
  await flush();
  assert.equal(switches(container)[0]?.getAttribute('aria-checked'), 'false');
  await click(switches(container)[0]);
  assert.equal(saved(sends[1]).ifMatch, '"9"', 'the revision read when back, not the late answer');
  assert.deepEqual(notices(), [zh['settings.models.check_change']], 'nothing said of the late answer');
});

test("a notice naming a workspace's model goes when the session ends, and at once when the page is left", async () => {
  const name = '撤下的那个';
  const read = settings([entry({ name: '别的' }), entry({ name, location: 'host', retired: true })]);
  server(() => json(200, read));
  const first = await open();
  await click(switches(first)[0]);
  assert.ok(notices().some((notice) => notice?.includes(name)));
  await click(first.querySelectorAll<HTMLElement>('.subnav a')[0]); // preferences: nothing else there acts on pagehide
  assert.ok(
    notices().some((notice) => notice?.includes(name)),
    'still shown in the session it was given in',
  );
  await act(async () => {
    dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true }));
    assert.ok(!notices().some((notice) => notice?.includes(name)), 'gone before the page is kept as it is');
  });
  for (const root of mounted.splice(0)) await act(async () => root.unmount());
  document.body.replaceChildren();

  server(() => json(200, read));
  const second = await open();
  await click(switches(second)[0]);
  assert.ok(notices().some((notice) => notice?.includes(name)));
  globalThis.fetch = (async () => json(401, { error: { code: 'not_authenticated' } })) as typeof fetch;
  await click(second.querySelectorAll<HTMLElement>('.subnav a')[2]); // the tokens section's reading: the session ended
  await flush();
  assert.equal(dom.window.location.pathname, '/login');
  assert.ok(!notices().some((notice) => notice?.includes(name)));
});

test('a resend still on its way when the page is left is not settled by its late yes; it is judged when back', async () => {
  let answer: (response: Response) => void = () => {};
  const read = settings([entry({ name: '甲' })], { revision: '1' });
  const asked = server(
    () => json(200, read),
    () => json(502, {}),
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
    () => json(200, settings([entry({ name: '甲', enabled: false })], { revision: '2' })),
  );
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT]);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => answer(json(200, settings([entry({ name: '甲', enabled: false })], { revision: '2' }))));
  assert.equal(pendingSave()?.revision, '1', 'still to be judged');
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT, GET]);
  assert.deepEqual(notices(), [zh['settings.models.check_change']]);
  assert.ok(pendingSave() === null);
});

test('a resend refused after the page was left says nothing then; it is judged when back', async () => {
  let answer: (response: Response) => void = () => {};
  const read = settings([entry({ name: '甲' })], { revision: '1' });
  const asked = server(
    () => json(200, read),
    () => json(502, {}),
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
    () => json(200, read),
    () => json(422, { error: { code: 'body.providers' } }),
  );
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT]);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => answer(json(422, { error: { code: 'body.providers' } })));
  assert.deepEqual(notices(), [], 'nothing said while away');
  assert.equal(pendingSave()?.revision, '1', 'still to be judged');
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT, GET, PUT]);
  assert.equal(rows(container)[0]?.[0], '甲');
  assert.deepEqual(notices(), [zh['settings.not_saved']]);
  assert.ok(pendingSave() === null);
});

test('a first save refused after the page was left says nothing then; it is judged when back', async () => {
  let answer: (response: Response) => void = () => {};
  const read = settings([entry({ name: '甲' })], { revision: '4' });
  const asked = server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
    () => json(200, read),
    () => json(422, { error: { code: 'body.providers' } }),
  );
  const container = await open();
  await click(switches(container)[0]);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => answer(json(422, { error: { code: 'body.providers' } })));
  assert.deepEqual(notices(), [], 'nothing said while away');
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT]);
  assert.equal(rows(container)[0]?.[0], '甲');
  assert.deepEqual(notices(), [zh['settings.not_saved']]);
});

test('a reading answered with a yes other than 200 shows nothing and says the server cannot be reached', async () => {
  server(() => json(202, settings([entry({ name: '甲' })])));
  const container = await open();
  assert.ok(container.querySelector('table') === null);
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
});

// The routing panel (ADR-042 point 6).
const routingPanel = (container: Element) => container.querySelectorAll('.panel')[1];
const aiSwitch = (container: Element) => routingPanel(container)?.querySelector<HTMLButtonElement>('[role="switch"]');
const slots = (container: Element) => [...container.querySelectorAll<HTMLSelectElement>('select')];
const choose = (select: HTMLSelectElement | undefined, value: string) =>
  act(async () => {
    if (!select) return;
    select.value = value;
    select.dispatchEvent(new dom.window.Event('change', { bubbles: true }));
  });
const option = (where: 'remote' | 'host' | 'connector', name: string) =>
  zh['settings.models.option'].replace('{where}', zh[`settings.models.${where}`]).replace('{name}', name);

test('the routing panel: AI generation, the two generation slots with the entries each may name, and secrets', async () => {
  const cloud = entry({ name: '云端' });
  const off = entry({ name: '停用的', enabled: false });
  const host = entry({ name: '本机', location: 'host' });
  const near = entry({ name: '内网', location: 'connector' });
  const old = entry({ name: '撤下的', location: 'host', model_name: 'old', retired: true, enabled: false });
  const embed = entry({ name: '嵌入', location: 'host', role: 'embedding', model_name: 'bge-m3' });
  const idle = entry({ name: '闲置', location: 'host', model_name: 'idle', enabled: false }); // off only
  const gone = entry({ name: '撤下且启用', location: 'host', model_name: 'gone', retired: true }); // retired only
  const read = settings([cloud, off, host, near, old, embed, idle, gone], {
    enabled: false,
    routing: { ...ROUTING, generation_public: off.id, generation_private: old.id, embedding: embed.id },
  });
  server(() => json(200, read));
  const container = await open();
  const panel = routingPanel(container);
  assert.equal(panel?.querySelector('.panel__head')?.textContent, zh['settings.models.routing']);
  const rows = [...(panel?.querySelectorAll('.setrow') ?? [])];
  assert.deepEqual(
    rows.map((row) => row.querySelector('div')?.textContent),
    [
      zh['settings.models.ai'] + zh['settings.models.ai_note'],
      zh['settings.models.public'] + zh['settings.models.public_note'],
      zh['settings.models.private'] + zh['settings.models.private_note'],
      zh['settings.models.secret'],
      zh['settings.models.budget'] +
        zh['settings.models.spent'].replace('{spent}', 'US$0.00').replace('{budget}', zh['settings.models.unset']),
    ],
  );
  assert.equal(aiSwitch(container)?.getAttribute('aria-checked'), 'false');
  assert.equal(aiSwitch(container)?.getAttribute('aria-label'), zh['settings.models.ai']);
  const [publicSlot, privateSlot] = slots(container);
  for (const [select, name] of [
    [publicSlot, 'settings.models.public'],
    [privateSlot, 'settings.models.private'],
  ] as const) {
    assert.equal(container.querySelector(`label[for="${select?.id}"]`)?.textContent, zh[name]);
  }
  const listed = (select: HTMLSelectElement | undefined) =>
    [...(select?.options ?? [])].map((each) => [each.value, each.textContent]);
  // Switched on, not retired, generation; the entry named now whatever its state; the private slot, not remote.
  assert.deepEqual(listed(publicSlot), [
    ['', zh['settings.models.none']],
    [cloud.id, option('remote', '云端')],
    [off.id, option('remote', '停用的')],
    [host.id, option('host', '本机')],
    [near.id, option('connector', '内网')],
  ]);
  assert.equal(publicSlot?.value, off.id);
  assert.deepEqual(listed(privateSlot), [
    ['', zh['settings.models.none']],
    [host.id, option('host', '本机')],
    [near.id, option('connector', '内网')],
    [old.id, option('host', '撤下的')],
  ]);
  assert.equal(privateSlot?.value, old.id);
  assert.equal(rows[3]?.querySelector('.muted')?.textContent, zh['settings.models.secret_none']);
});

test('the AI generation switch is one whole save with enabled turned, on and off; the answer is shown, saying nothing', async () => {
  const read = settings([entry({ name: '甲' })], { enabled: false, revision: '3' });
  const on = { ...read, enabled: true, revision: '4' };
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(200, on)),
    keep(sends, () => json(200, { ...on, enabled: false, revision: '5' })),
  );
  const container = await open();
  await click(aiSwitch(container) ?? undefined);
  assert.deepEqual(saved(sends[0]), { ifMatch: '"3"', body: { ...sent(read), enabled: true } });
  assert.equal(aiSwitch(container)?.getAttribute('aria-checked'), 'true');
  await click(aiSwitch(container) ?? undefined);
  assert.deepEqual(saved(sends[1]), { ifMatch: '"4"', body: { ...sent(on), enabled: false } });
  assert.equal(aiSwitch(container)?.getAttribute('aria-checked'), 'false');
  assert.deepEqual(notices(), []);
});

test("choosing a slot's entry is one whole save of that slot, said as routing updated; none sends null", async () => {
  const a = entry({ name: '甲' });
  const b = entry({ name: '乙', location: 'host' });
  const c = entry({ name: '丙', location: 'connector' });
  const embed = entry({ name: '嵌入', location: 'host', role: 'embedding', model_name: 'bge-m3' });
  const rank = entry({ name: '重排', location: 'host', role: 'rerank', model_name: 'bge-reranker' });
  const read = settings([a, b, c, embed, rank], {
    routing: { generation_public: a.id, generation_private: b.id, embedding: embed.id, rerank: rank.id },
  });
  const moved = { ...read, routing: { ...read.routing, generation_public: b.id }, revision: '2' };
  const near = { ...moved, routing: { ...moved.routing, generation_private: c.id }, revision: '3' };
  const none = { ...near, routing: { ...near.routing, generation_private: null }, revision: '4' };
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(200, moved)),
    keep(sends, () => json(200, near)),
    keep(sends, () => json(200, none)),
  );
  const container = await open();
  await choose(slots(container)[0], b.id);
  // Only that slot changes: the embedding and rerank slots, not set here, go back as read.
  assert.deepEqual(saved(sends[0]), { ifMatch: '"1"', body: { ...sent(read), routing: moved.routing } });
  assert.equal(slots(container)[0]?.value, b.id);
  assert.deepEqual(notices(), [zh['settings.models.routed']]);
  await choose(slots(container)[1], c.id);
  assert.deepEqual(saved(sends[1]), { ifMatch: '"2"', body: { ...sent(moved), routing: near.routing } });
  assert.equal(slots(container)[1]?.value, c.id);
  await choose(slots(container)[1], '');
  assert.deepEqual(saved(sends[2]), { ifMatch: '"3"', body: { ...sent(near), routing: none.routing } });
  assert.equal(slots(container)[1]?.value, '');
});

test('while a save is on its way the AI switch and the slots wait too', async () => {
  let answer: (response: Response) => void = () => {};
  const read = settings([entry({ name: '甲' })]);
  server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  const container = await open();
  await click(switches(container)[0]);
  assert.equal(slots(container).length, 2);
  assert.ok([aiSwitch(container), ...slots(container)].every((each) => each?.disabled));
  await act(async () => answer(json(200, { ...read, revision: '2' })));
  assert.ok([aiSwitch(container), ...slots(container)].every((each) => each && !each.disabled));
});

test('a retired entry still on holds the AI switch and the slots back, by name, and sends nothing', async () => {
  const a = entry({ name: '甲' });
  const asked = server(() => json(200, settings([a, entry({ name: '撤下的', location: 'host', retired: true })])));
  const container = await open();
  await click(aiSwitch(container) ?? undefined);
  await choose(slots(container)[0], a.id);
  assert.deepEqual(asked, [GET]);
  const said = zh['settings.models.retired_first'].replace('{name}', '撤下的');
  assert.deepEqual(notices(), [said, said]);
  assert.equal(aiSwitch(container)?.getAttribute('aria-checked'), 'true');
  assert.equal(slots(container)[0]?.value, '', 'the slot shows what is saved');
});

test('a slot naming a retired entry lists it while it does; moved off it, the entry is no longer an option', async () => {
  const a = entry({ name: '甲', location: 'host' });
  const old = entry({ name: '旧', location: 'host', model_name: 'old', retired: true, enabled: false });
  const read = settings([a, old], { routing: { ...ROUTING, generation_private: old.id } });
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, routing: { ...read.routing, generation_private: a.id }, revision: '2' })),
  );
  const container = await open();
  const names = () => [...(slots(container)[1]?.options ?? [])].map((each) => each.textContent);
  assert.deepEqual(names(), [zh['settings.models.none'], option('host', '甲'), option('host', '旧')]);
  await choose(slots(container)[1], a.id);
  assert.deepEqual(saved(sends[0]).body.routing, { ...ROUTING, generation_private: a.id });
  assert.deepEqual(names(), [zh['settings.models.none'], option('host', '甲')]);
});

// The daily budget (ADR-042 point 6, ADR-030 point 1).
const budgetRow = (container: Element) => [...(routingPanel(container)?.querySelectorAll('.setrow') ?? [])][4];
const lines = (container: Element) =>
  [...(budgetRow(container)?.querySelectorAll('small') ?? [])].map((each) => each.textContent);
/** The next UTC midnight in local time, hours and minutes (the prototype's U.hm). */
const resumes = (now: number) => {
  const at = new Date(now);
  at.setUTCHours(24, 0, 0, 0);
  return `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`;
};
const changeButton = (container: Element) =>
  [...(budgetRow(container)?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find(
    (each) => each.textContent === zh['settings.models.change'],
  );
const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]');
const type = (value: string) =>
  act(async () => {
    const input = dialog()?.querySelector('input');
    if (!input) return;
    const set = Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, 'value')?.set;
    set?.call(input, value);
    input.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
  });
const saveButton = () =>
  [...(dialog()?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find(
    (each) => each.textContent === zh['common.save'],
  );
/**
 * Enter in the amount, as a browser takes it: unless a handler takes the key, the form is submitted through its default
 * button, the first submit button it owns (HTML's implicit submission). jsdom leaves that part out, so it is done here.
 */
const enter = () =>
  act(async () => {
    const input = dialog()?.querySelector('input');
    const pressed = input?.dispatchEvent(
      new dom.window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }),
    );
    const owned = [...(input?.form?.elements ?? [])];
    const button = owned.find((each) => each instanceof dom.window.HTMLButtonElement && each.type === 'submit');
    assert.equal(button, saveButton(), "Save is the default button of the amount's form");
    if (pressed) saveButton()?.click();
  });
const SUBMITS = [
  ['Enter', enter],
  ['Save', () => click(saveButton())],
] as const;

for (const [budget, spent, unknown, unbounded, expected] of [
  [null, 0, false, false, ['US$0.00 / ' + zh['settings.models.unset']]],
  [10, 1.5, false, false, ['US$1.50 / US$10.00']],
  [10, 1.5, true, false, ['US$1.50 / US$10.00', zh['settings.models.spent_unknown']]],
  [10, 1.5, false, true, ['US$1.50 / US$10.00', zh['settings.models.unbounded']]],
  [null, 1.5, false, true, ['US$1.50 / ' + zh['settings.models.unset'], zh['settings.models.unbounded_hint']]],
  [10, 10, false, false, ['US$10.00 / US$10.00', zh['settings.models.used_up']]],
  [
    0,
    0,
    true,
    true,
    [
      'US$0.00 / US$0.00',
      zh['settings.models.spent_unknown'],
      zh['settings.models.unbounded'],
      zh['settings.models.used_up'],
    ],
  ],
] as const) {
  test(`the budget row for budget ${budget}, spent ${spent}${unknown ? ', some unknown' : ''}${unbounded ? ', some unbounded' : ''}`, async () => {
    server(() =>
      json(
        200,
        settings([], {
          daily_budget: budget,
          daily_spent: spent,
          daily_spent_unknown: unknown,
          daily_spent_unbounded: unbounded,
        }),
      ),
    );
    const container = await open();
    const time = resumes(Date.now());
    assert.equal(budgetRow(container)?.querySelector('div')?.firstChild?.textContent, zh['settings.models.budget']);
    assert.deepEqual(
      lines(container),
      expected.map((line) => line.replace('{time}', time)),
    );
    assert.equal(changeButton(container)?.disabled, false);
  });
}

test('the budget dialog: the budget as it is, in US dollars, with its note; cancel sends nothing', async () => {
  const asked = server(() => json(200, settings([], { daily_budget: 0.29 })));
  const container = await open();
  await click(changeButton(container));
  const named = dialog()?.getAttribute('aria-labelledby');
  assert.equal(named && document.getElementById(named)?.textContent, zh['settings.models.budget']);
  const input = dialog()?.querySelector('input');
  assert.equal(dialog()?.querySelector(`label[for="${input?.id}"]`)?.textContent, zh['settings.models.dollars']);
  assert.equal(input?.value, '0.29');
  assert.equal(dialog()?.querySelector('.field__help')?.textContent, zh['settings.models.budget_note']);
  const cancel = [...(dialog()?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find(
    (each) => each.textContent === zh['common.cancel'],
  );
  await click(cancel);
  assert.ok(dialog() === null);
  assert.deepEqual(asked, [GET]);
});

for (const [entered, literal, shown] of [
  ['0.29', '0.29', 'US$0.29'],
  ['  12.5 ', '12.5', 'US$12.50'],
  ['0', '0', 'US$0.00'],
  ['1000000', '1000000', 'US$1,000,000.00'],
  ['1000000.00', '1000000', 'US$1,000,000.00'],
  ['', 'null', zh['settings.models.unset']],
] as const) {
  for (const [how, submit] of SUBMITS)
    test(`the budget ${JSON.stringify(entered)} by ${how} is one whole save that sends ${literal}`, async () => {
      const read = settings([entry({ name: '甲' })], { daily_budget: 3, revision: '7' });
      const after = { ...read, daily_budget: literal === 'null' ? null : Number(literal), revision: '8' };
      const sends: (RequestInit | undefined)[] = [];
      const asked = server(
        () => json(200, read),
        keep(sends, () => json(200, after)),
      );
      const container = await open();
      await click(changeButton(container));
      await type(entered);
      await submit();
      assert.ok(dialog() === null);
      assert.deepEqual(asked, [GET, PUT], 'sent once');
      assert.equal(saved(sends[0]).ifMatch, '"7"');
      assert.deepEqual(saved(sends[0]).body, { ...sent(read), daily_budget: after.daily_budget });
      assert.match(String(sends[0]?.body), new RegExp(`"daily_budget":${literal.replace('.', '\\.')}[,}]`));
      assert.equal(lines(container)[0], `US$0.00 / ${shown}`);
      assert.deepEqual(notices(), []);
    });
}

for (const entered of ['0.295', '1000000.01', '1000001', '-1', '1e3', '1,000', '.5', '5.', 'abc']) {
  for (const [how, submit] of SUBMITS)
    test(`the budget ${JSON.stringify(entered)} by ${how} is not an amount: the dialog says so and keeps the budget`, async () => {
      const asked = server(() => json(200, settings([], { daily_budget: 3 })));
      const container = await open();
      await click(changeButton(container));
      await type(entered);
      await submit();
      assert.ok(dialog() !== null);
      assert.equal(dialog()?.querySelector('.field__error')?.textContent, zh['settings.models.bad_budget']);
      assert.equal(dialog()?.querySelector('input')?.getAttribute('aria-invalid'), 'true');
      assert.deepEqual(asked, [GET]);
      assert.equal(lines(container)[0], 'US$0.00 / US$3.00');
    });
}

test('while a save is on its way the budget cannot be changed', async () => {
  let answer: (response: Response) => void = () => {};
  const read = settings([entry({ name: '甲' })]);
  server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  const container = await open();
  await click(switches(container)[0]);
  assert.equal(changeButton(container)?.disabled, true);
  await act(async () => answer(json(200, { ...read, revision: '2' })));
  assert.equal(changeButton(container)?.disabled, false);
});

test('a retired entry still on holds the budget back, by name, before the dialog opens', async () => {
  const asked = server(() => json(200, settings([entry({ name: '撤下的', location: 'host', retired: true })])));
  const container = await open();
  await click(changeButton(container));
  assert.ok(dialog() === null);
  assert.deepEqual(asked, [GET]);
  assert.deepEqual(notices(), [zh['settings.models.retired_first'].replace('{name}', '撤下的')]);
  assert.equal(lines(container)[0], 'US$0.00 / ' + zh['settings.models.unset']);
});

test('the budget dialog goes when the page is left, and is not open when it is back', async () => {
  const read = settings([]);
  server(
    () => json(200, read),
    () => json(200, read),
  );
  const container = await open();
  await click(changeButton(container));
  assert.ok(dialog() !== null);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  assert.ok(dialog() === null);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.ok(budgetRow(container) !== undefined);
  assert.ok(dialog() === null);
});

test("the budget dialog's save gives focus back to Change once the save ends", async () => {
  let answer: (response: Response) => void = () => {};
  const read = settings([], { daily_budget: 3 });
  server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  const container = await open();
  changeButton(container)?.focus();
  await click(changeButton(container));
  await type('5');
  await enter();
  assert.ok(dialog() === null);
  assert.equal(changeButton(container)?.disabled, true);
  assert.equal(document.activeElement, document.body, 'Change waits, so the dialog closing could not give it focus');
  await act(async () => answer(json(200, { ...read, daily_budget: 5, revision: '2' })));
  assert.equal(document.activeElement, changeButton(container));
});

test('a control that lost focus while its save was on its way has it back when the save ends, unless put elsewhere', async () => {
  const answers: ((response: Response) => void)[] = [];
  const later = () => new Promise<Response>((resolve) => answers.push(resolve));
  const read = settings([entry({ name: '甲' })]);
  server(() => json(200, read), later, later);
  const container = await open();
  const ai = aiSwitch(container) ?? undefined;
  ai?.focus();
  await click(ai);
  ai?.blur(); // a browser moves focus off a control it disables; jsdom does not
  await act(async () => answers[0]?.(json(200, { ...read, enabled: false, revision: '2' })));
  assert.equal(document.activeElement, ai);
  await click(ai);
  ai?.blur();
  const elsewhere = container.querySelector<HTMLElement>('.subnav a');
  elsewhere?.focus();
  await act(async () => answers[1]?.(json(200, { ...read, revision: '3' })));
  assert.equal(document.activeElement, elsewhere);
});

const MIDNIGHT = Date.parse('2026-12-06T00:00:00Z');

test('a new UTC day reads the spend again; until then the row says nothing of the last one; a failure is said once', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  let answer: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([], { daily_budget: 10, daily_spent: 10 })),
    () => json(503, { error: { code: 'unavailable' } }),
    () => json(503, { error: { code: 'unavailable' } }),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  const container = await open();
  const time = resumes(Date.now());
  assert.deepEqual(lines(container), ['US$10.00 / US$10.00', zh['settings.models.used_up'].replace('{time}', time)]);
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, GET]);
  assert.deepEqual(lines(container), []);
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, GET, GET], 'tried again when the time is worked out next');
  assert.deepEqual(notices(), [zh['auth.unavailable']], 'failed again: not said again');
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, GET, GET, GET]);
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, GET, GET, GET], 'not asked again while the reading is on its way');
  await act(async () => answer(json(200, settings([], { daily_budget: 10, daily_spent: 0 }))));
  await flush();
  assert.deepEqual(lines(container), ['US$0.00 / US$10.00']);
  assert.deepEqual(notices(), [zh['auth.unavailable']], 'said once');
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, GET, GET, GET], 'read once for the day');
});

test("a save sent on the new day shows that day's spend; a reading asked before it is not shown", async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  const answers: ((response: Response) => void)[] = [];
  const later = () => new Promise<Response>((resolve) => answers.push(resolve));
  const read = settings([entry({ name: '甲' })], { daily_budget: 10, daily_spent: 10 });
  const asked = server(() => json(200, read), later, later);
  const container = await open();
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, GET]);
  await click(aiSwitch(container) ?? undefined);
  await act(async () => answers[0]?.(json(200, { ...read, daily_spent: 0 })));
  await flush();
  assert.deepEqual(lines(container), [], 'asked before the save: not shown');
  assert.deepEqual(asked, [GET, GET, PUT], 'nothing read while the save is on its way');
  await act(async () => answers[1]?.(json(200, { ...read, enabled: false, daily_spent: 0.5, revision: '2' })));
  await flush();
  assert.equal(aiSwitch(container)?.getAttribute('aria-checked'), 'false');
  assert.deepEqual(lines(container), ['US$0.50 / US$10.00']);
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, GET, PUT], "sent on the new day: its answer is that day's");
});

test('a save sent before midnight and answered after it: the new day is read', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  const answers: ((response: Response) => void)[] = [];
  const later = () => new Promise<Response>((resolve) => answers.push(resolve));
  const read = settings([entry({ name: '甲' })], { daily_budget: 10, daily_spent: 10 });
  const asked = server(() => json(200, read), later, later);
  const container = await open();
  await click(aiSwitch(container) ?? undefined);
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, PUT], 'nothing read while the save is on its way');
  await act(async () => answers[0]?.(json(200, { ...read, enabled: false, revision: '2' })));
  await flush();
  assert.equal(aiSwitch(container)?.getAttribute('aria-checked'), 'false');
  assert.deepEqual(lines(container), []);
  assert.deepEqual(asked, [GET, PUT, GET]);
  await act(async () => answers[1]?.(json(200, { ...read, enabled: false, daily_spent: 0.5, revision: '2' })));
  await flush();
  assert.deepEqual(lines(container), ['US$0.50 / US$10.00']);
});

test('a page left before the new day was read reads it once when back', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  const asked = server(
    () => json(200, settings([], { daily_budget: 10, daily_spent: 10 })),
    noAnswer,
    () => json(200, settings([], { daily_budget: 10, daily_spent: 1 })),
  );
  const container = await open();
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, GET]);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(asked, [GET, GET, GET]);
  assert.deepEqual(lines(container), ['US$1.00 / US$10.00']);
});

const DAY = 86_400_000;

test('a reading still on its way when another day begins is not shown; that day is read', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  const answers: ((response: Response) => void)[] = [];
  const later = () => new Promise<Response>((resolve) => answers.push(resolve));
  const asked = server(
    () => json(200, settings([], { daily_budget: 10, daily_spent: 10 })),
    () => json(503, { error: { code: 'unavailable' } }),
    later,
    later,
  );
  const container = await open();
  await act(async () => mock.timers.tick(15_000)); // a new day: its reading fails
  await flush();
  assert.deepEqual(asked, [GET, GET]);
  mock.timers.setTime(MIDNIGHT + DAY - 20_000);
  await act(async () => mock.timers.tick(15_000)); // five seconds before that day ends: tried again
  await flush();
  assert.deepEqual(asked, [GET, GET, GET]);
  await act(async () => mock.timers.tick(15_000)); // the day after begins before it answers
  await flush();
  assert.deepEqual(asked, [GET, GET, GET, GET], 'the day after is read');
  await act(async () => answers[0]?.(json(200, settings([], { daily_budget: 10, daily_spent: 10 }))));
  await flush();
  assert.deepEqual(lines(container), [], "the day before's spend is not shown");
  await act(async () => answers[1]?.(json(200, settings([], { daily_budget: 10, daily_spent: 0 }))));
  await flush();
  assert.deepEqual(lines(container), ['US$0.00 / US$10.00']);
});

test("a budget save refused with 412 after midnight: the reading that follows is the new day's, and read once", async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  let refuse: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([], { daily_budget: 10, daily_spent: 10, revision: '1' })),
    () => new Promise<Response>((resolve) => (refuse = resolve)),
    () => json(200, settings([], { daily_budget: 5, daily_spent: 0, revision: '2' })),
  );
  const container = await open();
  await click(changeButton(container));
  await type('20');
  await enter();
  await act(async () => mock.timers.tick(15_000)); // a new day while the save is on its way
  await flush();
  assert.deepEqual(asked, [GET, PUT]);
  await act(async () => refuse(json(412, { error: { code: 'precondition_failed' } })));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET]);
  assert.deepEqual(lines(container), ['US$0.00 / US$5.00'], 'read on the new day: shown');
  assert.deepEqual(notices(), [zh['settings.models.changed_elsewhere']]);
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET], 'not read again');
});

test('a budget save refused with 412 just before midnight: a reading answered on the new day is read again', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  let answer: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([], { daily_budget: 10, daily_spent: 10, revision: '1' })),
    () => json(412, { error: { code: 'precondition_failed' } }),
    () => new Promise<Response>((resolve) => (answer = resolve)),
    () => json(200, settings([], { daily_budget: 5, daily_spent: 0, revision: '2' })),
  );
  const container = await open();
  await click(changeButton(container));
  await type('20');
  await enter();
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET], 'read again on the day before');
  await act(async () => mock.timers.tick(15_000)); // a new day before that reading answers
  await act(async () => answer(json(200, settings([], { daily_budget: 5, daily_spent: 9, revision: '2' }))));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, GET], 'the new day is read');
  assert.deepEqual(lines(container), ['US$0.00 / US$5.00']);
});

for (const order of ['answered after the page works the time out', 'answered before'] as const)
  test(`a reading asked just after midnight is of the new day, whenever the page works the time out (${order})`, async () => {
    mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
    let answer: (response: Response) => void = () => {};
    const asked = server(
      () => json(200, settings([], { daily_budget: 10, daily_spent: 10, revision: '1' })),
      () => json(412, { error: { code: 'precondition_failed' } }),
      () => new Promise<Response>((resolve) => (answer = resolve)),
    );
    const container = await open();
    await click(changeButton(container));
    await type('20');
    mock.timers.setTime(MIDNIGHT + 1_000); // the new day has begun; `now` has not been worked out since
    await enter();
    await flush();
    assert.deepEqual(asked, [GET, PUT, GET]);
    const later = () => act(async () => mock.timers.tick(15_000));
    if (order === 'answered after the page works the time out') await later();
    await act(async () => answer(json(200, settings([], { daily_budget: 5, daily_spent: 0, revision: '2' }))));
    await flush();
    assert.deepEqual(lines(container), ['US$0.00 / US$5.00']);
    if (order === 'answered before') await later();
    await flush();
    assert.deepEqual(asked, [GET, PUT, GET], 'asked on the new day: not asked again');
    assert.deepEqual(lines(container), ['US$0.00 / US$5.00']);
  });

test('the page takes the day from the clock as it shows: the first showing after midnight reads the new day', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  let answer: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([], { daily_budget: 10, daily_spent: 10 })),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  const container = await open();
  mock.timers.setTime(MIDNIGHT + 1_000);
  await click(changeButton(container)); // shown again, before `now` is worked out
  await flush();
  assert.deepEqual(asked, [GET, GET]);
  assert.deepEqual(lines(container), []);
  await act(async () => answer(json(200, settings([], { daily_budget: 10, daily_spent: 0 }))));
  await flush();
  assert.deepEqual(lines(container), ['US$0.00 / US$10.00']);
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, GET]);
});

test("settings asked for while the device's clock ran ahead past midnight are read again once it is set back", async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT + 60_000 }); // two minutes ahead of the server
  const asked = server(
    () => json(200, settings([], { daily_budget: 10, daily_spent: 10 })), // the server's day before
    () => json(200, settings([], { daily_budget: 10, daily_spent: 10 })),
    () => json(200, settings([], { daily_budget: 10, daily_spent: 0 })),
  );
  const container = await open();
  const time = () => act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
  mock.timers.setTime(MIDNIGHT - 60_000); // the clock set right
  await time();
  await flush();
  assert.deepEqual(asked, [GET, GET], 'asked for on what is now another day: read again');
  mock.timers.setTime(MIDNIGHT + 5_000); // the real new day
  await time();
  await flush();
  assert.deepEqual(asked, [GET, GET, GET]);
  assert.deepEqual(lines(container), ['US$0.00 / US$10.00']);
});

test('a reading asked for a day the clock has since gone back from is not waited for', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  const answers: ((response: Response) => void)[] = [];
  const later = () => new Promise<Response>((resolve) => answers.push(resolve));
  const asked = server(() => json(200, settings([], { daily_budget: 10, daily_spent: 10 })), later, later);
  const container = await open();
  const time = () => act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
  mock.timers.setTime(MIDNIGHT + DAY + 1_000); // the clock runs a day ahead
  await time();
  await flush();
  assert.deepEqual(asked, [GET, GET]);
  mock.timers.setTime(MIDNIGHT + 1_000); // and is set right
  await time();
  await flush();
  assert.deepEqual(asked, [GET, GET, GET], 'this day is read now');
  await act(async () => answers[1]?.(json(200, settings([], { daily_budget: 10, daily_spent: 0 }))));
  await flush();
  assert.deepEqual(lines(container), ['US$0.00 / US$10.00']);
});

for (const outcome of ['answered', 'failed'] as const)
  for (const order of ['shown again first', 'answered first'] as const)
    test(`a reading asked for a day the clock has since gone back from, ${outcome} (${order}), leaves the day shown`, async () => {
      mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
      let answer: (response: Response) => void = () => {};
      const asked = server(
        () => json(200, settings([], { daily_budget: 10, daily_spent: 1 })),
        () => new Promise<Response>((resolve) => (answer = resolve)),
      );
      const container = await open();
      const time = () => act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
      mock.timers.setTime(MIDNIGHT + 1_000); // the clock runs past midnight
      await time();
      await flush();
      assert.deepEqual(asked, [GET, GET]);
      mock.timers.setTime(MIDNIGHT - 5_000); // and is set back to the day shown
      if (order === 'shown again first') {
        await time();
        await flush();
        assert.deepEqual(lines(container), ['US$1.00 / US$10.00']);
      }
      await act(async () =>
        answer(
          outcome === 'answered'
            ? json(200, settings([], { daily_budget: 10, daily_spent: 0 }))
            : json(503, { error: { code: 'unavailable' } }),
        ),
      );
      await flush();
      await time();
      await flush();
      assert.deepEqual(lines(container), ['US$1.00 / US$10.00'], 'the day shown stays');
      assert.deepEqual(notices(), []);
      assert.deepEqual(asked, [GET, GET], 'nothing more read');
    });

test('a reading asked while the clock ran ahead is not waited for once it is set back and the real day begins', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  const answers: ((response: Response) => void)[] = [];
  const later = () => new Promise<Response>((resolve) => answers.push(resolve));
  const asked = server(() => json(200, settings([], { daily_budget: 10, daily_spent: 10 })), later, later);
  const container = await open();
  const time = () => act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
  mock.timers.setTime(MIDNIGHT + 1_000); // a few seconds ahead of the server: asked before the server's midnight
  await time();
  await flush();
  assert.deepEqual(asked, [GET, GET]);
  mock.timers.setTime(MIDNIGHT - 2_000); // set right
  await time();
  await flush();
  mock.timers.setTime(MIDNIGHT + 20_000); // the real new day
  await time();
  await flush();
  assert.deepEqual(asked, [GET, GET, GET], 'read for the real new day, not waited for the one asked before');
  await act(async () => answers[0]?.(json(200, settings([], { daily_budget: 10, daily_spent: 10 }))));
  await flush();
  assert.deepEqual(lines(container), [], "the day before's spend is not shown");
  await act(async () => answers[1]?.(json(200, settings([], { daily_budget: 10, daily_spent: 0 }))));
  await flush();
  assert.deepEqual(lines(container), ['US$0.00 / US$10.00']);
});

for (const outcome of ['answered', 'failed'] as const)
  test(`a reading dropped as the clock was set back, ${outcome} on the real new day before the page shows, changes nothing`, async () => {
    mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
    const answers: ((response: Response) => void)[] = [];
    const later = () => new Promise<Response>((resolve) => answers.push(resolve));
    const asked = server(() => json(200, settings([], { daily_budget: 10, daily_spent: 1 })), later, later);
    const container = await open();
    const time = () => act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
    mock.timers.setTime(MIDNIGHT + 1_000); // the clock runs ahead past midnight
    await time();
    await flush();
    mock.timers.setTime(MIDNIGHT - 5_000); // set back: the reading is dropped
    await time();
    await flush();
    mock.timers.setTime(MIDNIGHT + 20_000); // the real new day, not yet shown
    await act(async () =>
      answers[0]?.(
        outcome === 'answered'
          ? json(200, settings([], { daily_budget: 10, daily_spent: 10 }))
          : json(503, { error: { code: 'unavailable' } }),
      ),
    );
    await flush();
    assert.deepEqual(notices(), []);
    await time();
    await flush();
    assert.deepEqual(asked, [GET, GET, GET], 'the real new day is read');
    assert.deepEqual(lines(container), []);
    await act(async () => answers[1]?.(json(200, settings([], { daily_budget: 10, daily_spent: 0 }))));
    await flush();
    assert.deepEqual(lines(container), ['US$0.00 / US$10.00']);
  });

test('a 401 to a reading dropped as the clock was set back still ends the session', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  let answer: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([], { daily_budget: 10, daily_spent: 1 })),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  await open();
  const time = () => act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
  mock.timers.setTime(MIDNIGHT + 1_000);
  await time();
  await flush();
  assert.deepEqual(asked, [GET, GET]);
  mock.timers.setTime(MIDNIGHT - 5_000);
  await time();
  await flush();
  await act(async () => answer(json(401, { error: { code: 'not_authenticated' } })));
  await flush();
  assert.equal(dom.window.location.pathname, '/login');
});

test('a dropped reading answered with 401 after the new day was asked: the newer reading ends the session', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  const answers: ((response: Response) => void)[] = [];
  const later = () => new Promise<Response>((resolve) => answers.push(resolve));
  const asked = server(() => json(200, settings([], { daily_budget: 10, daily_spent: 1 })), later, later);
  await open();
  const time = () => act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
  mock.timers.setTime(MIDNIGHT + 1_000);
  await time();
  await flush();
  mock.timers.setTime(MIDNIGHT - 5_000);
  await time();
  await flush();
  mock.timers.setTime(MIDNIGHT + 20_000);
  await time();
  await flush();
  assert.deepEqual(asked, [GET, GET, GET]);
  await act(async () => answers[0]?.(json(401, { error: { code: 'not_authenticated' } })));
  await flush();
  // Taken over by the newer reading, sent in the same session after it: that one answers for the session. (Had another
  // tab signed in again meanwhile, this older answer must not end the new session.)
  assert.equal(dom.window.location.pathname, '/settings/models');
  await act(async () => answers[1]?.(json(401, { error: { code: 'not_authenticated' } })));
  await flush();
  assert.equal(dom.window.location.pathname, '/login');
});

test('the reading after a 412 is kept when the clock is set back before it answers, and shown', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  const answers: ((response: Response) => void)[] = [];
  const later = () => new Promise<Response>((resolve) => answers.push(resolve));
  const asked = server(
    () => json(200, settings([], { daily_budget: 10, daily_spent: 1, revision: '1' })),
    () => json(412, { error: { code: 'precondition_failed' } }),
    later,
    later,
  );
  const container = await open();
  await click(changeButton(container));
  await type('20');
  mock.timers.setTime(MIDNIGHT + 1_000); // the clock runs past midnight
  await enter();
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET]);
  mock.timers.setTime(MIDNIGHT - 5_000); // and is set back to the day shown before the 412
  await act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
  await flush();
  await act(async () => answers[0]?.(json(200, settings([], { daily_budget: 5, daily_spent: 1, revision: '2' }))));
  await flush();
  assert.deepEqual(notices(), [zh['settings.models.changed_elsewhere']], 'the settings read after the 412 are shown');
  assert.deepEqual(asked, [GET, PUT, GET, GET], 'asked for on another day than this: this day is read');
  await act(async () => answers[1]?.(json(200, settings([], { daily_budget: 5, daily_spent: 1, revision: '2' }))));
  await flush();
  assert.deepEqual(lines(container), ['US$1.00 / US$5.00']);
});

test('the time cloud models start again is the next midnight from the clock now, across a change of summer time', async () => {
  const zone = process.env.TZ;
  process.env.TZ = 'America/Los_Angeles'; // summer time begins on 8 March 2026: 00:00 UTC is 16:00, then 17:00
  try {
    mock.timers.enable({ apis: ['setInterval', 'Date'], now: Date.parse('2026-03-07T23:59:50Z') });
    const zero = () => json(200, settings([], { daily_budget: 0, daily_spent: 0 }));
    server(zero, zero);
    const container = await open();
    const used = (time: string) => zh['settings.models.used_up'].replace('{time}', time);
    assert.deepEqual(lines(container), ['US$0.00 / US$0.00', used('16:00')]);
    mock.timers.setTime(Date.parse('2026-03-08T00:00:01Z'));
    await click(changeButton(container)); // shown again before `now` is worked out
    await flush();
    assert.deepEqual(lines(container), ['US$0.00 / US$0.00', used('17:00')]);
  } finally {
    if (zone === undefined) delete process.env.TZ;
    else process.env.TZ = zone;
  }
});

test('a save not known across midnight, judged by a reading of the new day, shows its spend and reads no more', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  let answer: (response: Response) => void = () => {};
  const read = settings([entry({ name: '甲' })], { daily_budget: 10, daily_spent: 10, revision: '1' });
  const asked = server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
    () => json(200, { ...read, daily_spent: 0.5, revision: '2' }),
  );
  const container = await open();
  await click(aiSwitch(container) ?? undefined);
  await act(async () => mock.timers.tick(15_000)); // the new day while the save is on its way
  await act(async () => answer(json(502, {})));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET]);
  assert.deepEqual(notices(), [zh['settings.models.check_change']]);
  assert.deepEqual(lines(container), ['US$0.50 / US$10.00']);
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET], 'read on the new day: not read again');
});

for (const what of ['reading', 'resend'] as const)
  test(`a save not known, whose ${what} goes before midnight and answers after it: the new day is read`, async () => {
    mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
    const answers: ((response: Response) => void)[] = [];
    const later = () => new Promise<Response>((resolve) => answers.push(resolve));
    const read = settings([entry({ name: '甲' })], { daily_budget: 10, daily_spent: 10, revision: '1' });
    const off = { ...read, enabled: false, revision: '2' };
    const asked = server(
      () => json(200, read),
      () => json(502, {}),
      what === 'reading' ? later : () => json(200, read), // the reading that judges the save
      later, // the resend, or the new day's reading
      later,
    );
    const container = await open();
    await click(aiSwitch(container) ?? undefined);
    await flush();
    const before = what === 'reading' ? [GET, PUT, GET] : [GET, PUT, GET, PUT];
    assert.deepEqual(asked, before);
    await act(async () => mock.timers.tick(15_000)); // the new day
    await act(async () => answers[0]?.(json(200, off)));
    await flush();
    assert.equal(aiSwitch(container)?.getAttribute('aria-checked'), 'false');
    assert.deepEqual(lines(container), [], "the day before's spend is not shown");
    assert.deepEqual(asked, [...before, GET], 'the new day is read');
    await act(async () => answers[1]?.(json(200, { ...off, daily_spent: 0.5 })));
    await flush();
    assert.deepEqual(lines(container), ['US$0.50 / US$10.00']);
  });

test('a failure of a later day is said again once a reading of the day before came in', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  const asked = server(
    () => json(200, settings([], { daily_budget: 10, daily_spent: 10 })),
    () => json(503, { error: { code: 'unavailable' } }),
    () => json(200, settings([], { daily_budget: 10, daily_spent: 1 })),
    () => json(503, { error: { code: 'unavailable' } }),
  );
  const container = await open();
  await act(async () => mock.timers.tick(15_000));
  await flush();
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(lines(container), ['US$1.00 / US$10.00']);
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
  mock.timers.setTime(MIDNIGHT + DAY - 10_000);
  await act(async () => mock.timers.tick(15_000)); // the day after
  await flush();
  assert.deepEqual(asked, [GET, GET, GET, GET]);
  assert.deepEqual(notices(), [zh['auth.unavailable'], zh['auth.unavailable']]);
});

for (const shown of ['pageshow first', 'the time first'] as const) {
  test(`a page left before midnight and back after it reads the new day once (${shown})`, async () => {
    mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
    const asked = server(
      () => json(200, settings([], { daily_budget: 10, daily_spent: 10 })),
      () => json(200, settings([], { daily_budget: 10, daily_spent: 1 })),
    );
    const container = await open();
    await act(async () =>
      dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })),
    );
    mock.timers.setTime(MIDNIGHT + 60_000);
    const time = () => act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
    if (shown === 'the time first') await time();
    await act(async () =>
      dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })),
    );
    if (shown === 'pageshow first') await time();
    await flush();
    assert.deepEqual(asked, [GET, GET]);
    assert.deepEqual(lines(container), ['US$1.00 / US$10.00']);
    await act(async () => mock.timers.tick(15_000));
    await flush();
    assert.deepEqual(asked, [GET, GET], 'read once');
    assert.deepEqual(lines(container), ['US$1.00 / US$10.00']);
  });
}

test("a new day's reading that fails is said again after the page was left and brought back", async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  const asked = server(
    () => json(200, settings([], { daily_budget: 10, daily_spent: 10 })),
    () => json(503, { error: { code: 'unavailable' } }),
    () => json(200, settings([], { daily_budget: 10, daily_spent: 1 })),
    () => json(503, { error: { code: 'unavailable' } }),
  );
  const container = await open();
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(lines(container), ['US$1.00 / US$10.00']);
  mock.timers.setTime(MIDNIGHT + DAY - 10_000);
  await act(async () => mock.timers.tick(15_000)); // the day after
  await flush();
  assert.deepEqual(asked, [GET, GET, GET, GET]);
  assert.deepEqual(lines(container), []);
  assert.deepEqual(notices(), [zh['auth.unavailable'], zh['auth.unavailable']], 'said for this showing of the page');
});

for (const [name, submit] of SUBMITS)
  for (const revision of ['2', '1'])
    test(`a budget entered as the new day's reading came in, by ${name}: ${revision === '2' ? 'changed elsewhere, not saved' : 'unchanged, saved'}`, async () => {
      mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
      const read = settings([], { daily_budget: 10, daily_spent: 10, revision: '1' });
      const again = { ...read, daily_budget: revision === '2' ? 3 : 10, daily_spent: 0, revision };
      const sends: (RequestInit | undefined)[] = [];
      const asked = server(
        () => json(200, read),
        () => json(200, again),
        keep(sends, () => json(200, { ...again, daily_budget: 20, revision: '3' })),
      );
      const container = await open();
      changeButton(container)?.focus();
      await click(changeButton(container));
      await type('20');
      await act(async () => mock.timers.tick(15_000)); // read again while the dialog is open
      await flush();
      await submit();
      await flush();
      assert.ok(dialog() === null);
      if (revision === '2') {
        assert.deepEqual(asked, [GET, GET], 'not sent');
        assert.deepEqual(notices(), [zh['settings.models.changed_elsewhere']]);
        assert.deepEqual(lines(container), ['US$0.00 / US$3.00']);
        assert.equal(document.activeElement, changeButton(container));
      } else {
        assert.deepEqual(asked, [GET, GET, PUT]);
        assert.equal(saved(sends[0]).ifMatch, '"1"');
        assert.equal(saved(sends[0]).body.daily_budget, 20);
        assert.deepEqual(notices(), []);
        assert.deepEqual(lines(container), ['US$0.00 / US$20.00']);
      }
    });

test('a save kept for u1 is dropped as u2 signs in, though the home page opens; u1 signed in again only reads', async () => {
  const one = entry({ name: '一', location: 'host', role: 'embedding', retired: true });
  const read = settings([one], { revision: '3' });
  const asked = server(
    () => json(200, read),
    () => json(502, {}),
    () => json(200, read),
    () => json(401, { error: { code: 'not_authenticated' } }),
    () => json(200, { ...ME, id: 'u2', csrf_token: 't2' }), // signing in as u2 on this page
  );
  const container = await open();
  await click(switches(container)[0]);
  assert.equal(dom.window.location.pathname, '/login');
  assert.equal(pendingSave()?.revision, '3', 'kept');
  const [name, secret] = [...container.querySelectorAll('input')];
  const set = Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, 'value')?.set;
  await act(async () => {
    for (const [input, value] of [
      [name, 'other'],
      [secret, 'p'],
    ] as const) {
      set?.call(input, value);
      input?.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
    }
  });
  await click(container.querySelector<HTMLButtonElement>('button[type="submit"]') ?? undefined);
  await flush();
  assert.equal(dom.window.location.pathname, '/');
  assert.ok(container.querySelector('h1.shell-title'), 'the home page');
  assert.deepEqual(asked.slice(4), ['POST /api/v1/auth/login']); // the home page's preferences: server() answers them
  assert.ok(pendingSave() === null, 'dropped as u2 signed in');
  // u1 signs in again later and opens the models section: their settings are read, nothing is sent.
  for (const root of mounted.splice(0)) await act(async () => root.unmount());
  document.body.replaceChildren();
  const again = server(() => json(200, read));
  await open();
  await flush();
  assert.deepEqual(again, [GET]);
});

test('a 401 to the asking whose body is still coming as the page is left ends no session; back, it asks again', async () => {
  const { asked, container, asking } = await droppedForAnother({
    2: (init) =>
      new Response(
        new ReadableStream({
          start: (stream) =>
            init?.signal?.addEventListener('abort', () => stream.error(new DOMException('given up', 'AbortError'))),
        }),
        { status: 401, headers: { 'content-type': 'application/json' } },
      ),
  });
  assert.equal(asking.count, 2);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await flush();
  assert.equal(dom.window.location.pathname, '/settings/models', 'no session ended');
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual([asking.count, asked], [3, [GET, PUT, GET, GET]]);
  assert.equal(rows(container)[0]?.[0], '乙的');
});

test('closing the section gives its asking up at once: a sign-out from another section does not wait for it', async () => {
  let given = false;
  const { asked, container, asking } = await droppedForAnother({
    2: (init) =>
      new Promise<Response>((_answer, fail) =>
        init?.signal?.addEventListener('abort', () => {
          given = true;
          fail(new DOMException('given up', 'AbortError'));
        }),
      ),
  });
  assert.deepEqual([asking.count, given], [2, false]);
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[0]); // preferences
  await flush();
  assert.equal(given, true, 'given up as the section closed');
  const signOut = [...container.querySelectorAll<HTMLButtonElement>('button')].find(
    (each) => each.textContent === zh['settings.account.sign_out'],
  );
  globalThis.fetch = (async () => new Response(null, { status: 204 })) as typeof fetch;
  await click(signOut);
  await flush();
  assert.equal(dom.window.location.pathname, '/login', 'signed out without waiting');
  assert.deepEqual(asked, [GET, PUT, GET]);
});

test('a section closed while the yes to its save is still coming keeps the save as not known, and says nothing', async () => {
  const one = entry({ name: '甲' });
  const asked = server(() => json(200, settings([one], { revision: '2' })), hangingBody);
  const container = await open();
  await click(switches(container)[0]);
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[0]); // preferences
  await flush();
  assert.deepEqual(asked, [GET, PUT]);
  assert.equal(pendingSave()?.revision, '2', 'kept as not known, for the next opening to judge');
  assert.deepEqual(notices(), []);
});

test('a yes other than 200 to asking who is signed in is no session: it is asked again later', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  const { asked, container, asking } = await droppedForAnother({ 2: () => json(202, {}) });
  assert.equal(asking.count, 2);
  assert.equal(dom.window.location.pathname, '/settings/models');
  assert.ok(container.querySelector('table') === null);
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
  await act(async () => mock.timers.tick(3000));
  await flush();
  assert.deepEqual([asking.count, asked], [3, [GET, PUT, GET, GET]]);
  assert.equal(rows(container)[0]?.[0], '乙的');
});

test("a click on the page of a session just replaced sends nothing: its body never goes with the new one's token", async () => {
  const read = settings([entry({ name: '甲' })]);
  const sent: (string | undefined)[] = []; // the CSRF token of each save sent
  const asked = server(
    () => json(200, read),
    (init) => {
      sent.push((init?.headers as Record<string, string> | undefined)?.['X-CSRF-Token']);
      return json(403, { error: { code: 'csrf_failed' } }); // the cookie is another session's: who is in is asked
    },
    (init) => {
      if (init?.method === 'PUT') sent.push((init.headers as Record<string, string> | undefined)?.['X-CSRF-Token']);
      return json(200, read); // the settings of u2, read by the page opened for them; or the save it must not send
    },
  );
  const answers = globalThis.fetch;
  let answer: (response: Response) => void = () => {};
  let asking = 0;
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.endsWith('/auth/me') && (asking += 1) === 2
      ? new Promise<Response>((resolve) => (answer = resolve))
      : answers(url, init)) as typeof fetch;
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  assert.deepEqual([asking, sent], [2, ['t']]);
  const old = switches(container)[0];
  // The answer comes outside React's turn: the session (its token too) is taken, and the click on the page of the
  // last one comes before React has replaced it.
  answer(json(200, { ...ME, id: 'u2', workspace_id: 'w2', csrf_token: 't2' }));
  for (let turn = 0; turn < 50; turn += 1) await Promise.resolve();
  assert.ok(old?.isConnected, 'the page of the last session is still there');
  old?.click();
  await flush();
  assert.deepEqual(sent, ['t'], 'nothing sent with the token of u2');
  assert.deepEqual(asked, [GET, PUT, GET]);
});

test('a resend refused for its token while the session asked again is the same one waits as before: not sent at once', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  const read = settings([entry({ name: '甲' })], { revision: '4' });
  const refusedToken = () => json(403, { error: { code: 'csrf_failed' } });
  const asked = server(
    () => json(200, read),
    () => json(502, {}), // not known
    () => json(200, read), // the same revision: sent again
    refusedToken, // refused for its token, though who is signed in gives the same session and token
    () => json(200, read), // read again when the wait is over
    refusedToken,
  );
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT], 'neither read nor sent again at once');
  assert.equal(pendingSave()?.revision, '4');
  await act(async () => mock.timers.tick(3000));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT, GET, PUT]);
  await act(async () => mock.timers.tick(3000));
  await flush();
  assert.equal(asked.length, 6, 'then twice as long');
  assert.equal(pendingSave()?.revision, '4');
  assert.ok(container.querySelector('.note--warn') !== null);
});

/** A save not known, sent again with the same revision and refused for its token: the section then waits 3000 ms. */
function refusedForToken() {
  const read = settings([entry({ name: '甲' })], { revision: '4' });
  const refusedToken = () => json(403, { error: { code: 'csrf_failed' } });
  return [
    () => json(502, {}), // not known
    () => json(200, read), // the same revision: sent again
    refusedToken, // refused for its token, though who is signed in gives the same session and token
    () => json(200, read), // read again when the wait is over
    refusedToken,
  ];
}

test('a resend refused for its token waits out what is left of the wait when the section is left and opened again', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'], now: Date.UTC(2026, 11, 5) });
  const read = settings([entry({ name: '甲' })], { revision: '4' });
  const asked = server(
    () => json(200, read),
    ...refusedForToken(),
    () => json(200, read),
  );
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT]);
  await act(async () => mock.timers.tick(1000));
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[0]); // preferences
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[1]); // the models section again
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT], 'neither read nor sent again on the way back');
  await act(async () => mock.timers.tick(1999));
  await flush();
  assert.equal(asked.length, 4, 'not before the 3000 ms are over');
  await act(async () => mock.timers.tick(1));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT, GET, PUT], 'tried once when they are');
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[0]);
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[1]);
  await act(async () => mock.timers.tick(5999));
  await flush();
  assert.equal(asked.length, 6, 'then twice as long, the section left and opened again or not');
  assert.equal(pendingSave()?.revision, '4');
});

test('a resend refused for its token is not sent again at once when the section opened again mounts twice (StrictMode)', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'], now: Date.UTC(2026, 11, 5) });
  const read = settings([entry({ name: '甲' })], { revision: '4' });
  // StrictMode mounts the first opening twice: its first reading is given up, and the second one is shown.
  const asked = server(
    () => json(200, read),
    () => json(200, read),
    ...refusedForToken(),
  );
  const container = await open('/settings/models', true);
  await flush();
  assert.equal(asked.filter((each) => each === GET).length, 2);
  asked.length = 0;
  await click(switches(container)[0]);
  await flush();
  await flush();
  assert.deepEqual(asked, [PUT, GET, PUT], 'the opening for the same session, mounted twice, sends nothing at once');
  await act(async () => mock.timers.tick(2999));
  await flush();
  assert.equal(asked.length, 3, 'not before the wait is over');
  await act(async () => mock.timers.tick(1));
  await flush();
  assert.deepEqual(asked, [PUT, GET, PUT, GET, PUT], 'then tried once');
});

test('once the try after the wait has started, the section opened again judges the save at once, as any opening', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'], now: Date.UTC(2026, 11, 5) });
  const read = settings([entry({ name: '甲' })], { revision: '4' });
  const asked = server(
    () => json(200, read),
    ...refusedForToken().slice(0, 4), // not known, sent again, refused for its token, read when the wait is over
    () => json(502, {}), // the try after the wait: still not known
    () => json(200, read), // read at once by the section opened again
    () => json(200, { ...read, revision: '5' }), // sent again: made
  );
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  await flush();
  await act(async () => mock.timers.tick(3000));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT, GET, PUT]);
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[0]);
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[1]);
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT, GET, PUT, GET, PUT], 'the wait for the refused token is over');
  assert.equal(pendingSave(), null);
});

test('a resend refused for its token waits no longer than the next wait when the clock was set back', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'], now: Date.UTC(2026, 11, 5) });
  const read = settings([entry({ name: '甲' })], { revision: '4' });
  const asked = server(() => json(200, read), ...refusedForToken());
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT]);
  mock.timers.setTime(Date.UTC(2026, 11, 4)); // a day back
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[0]);
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[1]);
  await act(async () => mock.timers.tick(5000));
  await flush();
  assert.equal(asked.length, 4);
  // Left and opened again: what is left of the 6000 ms set then, not the whole of it again.
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[0]);
  await click(container.querySelectorAll<HTMLElement>('.subnav a')[1]);
  await act(async () => mock.timers.tick(999));
  await flush();
  assert.equal(asked.length, 4);
  await act(async () => mock.timers.tick(1));
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET, PUT, GET, PUT], 'tried after the wait that follows, not a day later');
});

// Adding and editing (ADR-042 point 4).
const barButton = (container: Element, key: 'settings.models.add_remote' | 'settings.models.add_host') =>
  [...(container.querySelector('.panel__bar')?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find(
    (each) => each.textContent === zh[key],
  );
const editButton = (container: Element, row: number) =>
  [...(container.querySelectorAll('tbody tr')[row]?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find(
    (each) => each.textContent === zh['settings.models.edit'],
  );
const dialogButton = (key: 'common.cancel' | 'common.save' | 'settings.models.add') =>
  [...(dialog()?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find((each) => each.textContent === zh[key]);
/** The dialog's fields, each by its label: its control, its help and its error. */
const fields = () =>
  [...(dialog()?.querySelectorAll('.field') ?? [])].map((field) => ({
    label: field.querySelector('label')?.textContent,
    control: field.querySelector<HTMLInputElement | HTMLSelectElement>('input, select'),
    help: field.querySelector('.field__help')?.textContent ?? null,
    error: field.querySelector('.field__error')?.textContent ?? null,
  }));
const fieldOf = (label: string) => fields().find((each) => each.label === label);
const fill = (label: string, value: string) =>
  act(async () => {
    const input = fieldOf(label)?.control;
    if (!(input instanceof dom.window.HTMLInputElement)) throw new Error(`no field ${label}`);
    Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, 'value')?.set?.call(input, value);
    input.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
  });
const keyBox = () => dialog()?.querySelector<HTMLInputElement>('.checks input[type="checkbox"]') ?? null;
const errors = () => fields().flatMap((each) => (each.error === null ? [] : [[each.label, each.error]]));
const NAME = zh['settings.models.name'];
const URL_ = zh['settings.models.endpoint'];
const MODEL = zh['settings.models.model_name'];
const KEY = zh['settings.models.api_key'];
const INPUT = zh['settings.models.input_price'];
const OUTPUT = zh['settings.models.output_price'];
const HOST: HostModel = {
  base_url: 'http://127.0.0.1:8081/v1',
  provider_type: 'ollama',
  role: 'generation',
  model_name: 'qwen',
};

test('the add buttons sit in the bar of the models panel; adding a host model only while one has no entry', async () => {
  const taken = entry({ name: '甲', location: 'host', ...HOST, role: 'generation' });
  const other: HostModel = { ...HOST, role: 'embedding', provider_type: 'local_tei', model_name: 'bge-m3' };
  server(
    () => json(200, { ...settings([taken]), host_models: [HOST, other] }),
    () => json(200, { ...settings([taken, entry({ location: 'host', ...other })]), host_models: [HOST, other] }),
    () => json(200, { ...settings([entry({ ...HOST, api_key_configured: false })]), host_models: [HOST] }),
  );
  let container = await open();
  assert.equal(container.querySelector('.panel__bar h2')?.textContent, zh['settings.section.models']);
  assert.deepEqual(
    [...(container.querySelector('.panel__bar')?.querySelectorAll('button') ?? [])].map((each) => each.textContent),
    [zh['settings.models.add_remote'], zh['settings.models.add_host']],
  );
  for (const root of mounted.splice(0)) await act(async () => root.unmount());
  container = await open();
  assert.deepEqual(
    [...(container.querySelector('.panel__bar')?.querySelectorAll('button') ?? [])].map((each) => each.textContent),
    [zh['settings.models.add_remote']],
    'every model the instance runs has its entry',
  );
  for (const root of mounted.splice(0)) await act(async () => root.unmount());
  container = await open();
  assert.deepEqual(
    [...(container.querySelector('.panel__bar')?.querySelectorAll('button') ?? [])].map((each) => each.textContent),
    [zh['settings.models.add_remote'], zh['settings.models.add_host']],
    'a cloud entry with the same four fields is not the host entry of that model',
  );
});

test('adding a cloud model: the dialog, its fields and notes, in the prototype order; cancel sends nothing', async () => {
  const asked = server(() => json(200, settings([entry({ name: '甲' })])));
  const container = await open();
  await click(barButton(container, 'settings.models.add_remote'));
  const named = dialog()?.getAttribute('aria-labelledby');
  assert.equal(named && document.getElementById(named)?.textContent, zh['settings.models.add_remote']);
  assert.deepEqual(
    fields().map(({ label, control, help }) => [label, control?.value, control?.type, help]),
    [
      [NAME, '', 'text', null],
      [URL_, 'https://', 'text', null],
      [MODEL, '', 'text', null],
      [KEY, '', 'password', zh['settings.models.key_new']],
      [INPUT, '', 'text', null],
      [OUTPUT, '', 'text', zh['settings.models.price_note']],
    ],
  );
  assert.ok(keyBox() === null, 'no key stored, none to delete');
  assert.ok(dialogButton('settings.models.add') !== undefined);
  await click(dialogButton('common.cancel'));
  assert.ok(dialog() === null);
  assert.deepEqual(asked, [GET]);
});

test('a cloud model added is one whole save: the entry as ADR-042 point 4 writes it, after the others', async () => {
  const read = settings([entry({ name: '甲' })], { revision: '4' });
  const sends: (RequestInit | undefined)[] = [];
  const added = entry({ name: '新的', model_name: 'm1', input_price: 0.0001, output_price: 10000 });
  const asked = server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, providers: [...read.providers, added], revision: '5' })),
  );
  const container = await open();
  await click(barButton(container, 'settings.models.add_remote'));
  await fill(NAME, '  新的 ');
  await fill(URL_, ' https://api.new.example/v1 ');
  await fill(MODEL, ' m1 ');
  await fill(KEY, ' sk-new\n');
  await fill(INPUT, '0.0001');
  await fill(OUTPUT, ' 10000 ');
  await click(dialogButton('settings.models.add'));
  assert.ok(dialog() === null);
  assert.deepEqual(asked, [GET, PUT]);
  const { ifMatch, body } = saved(sends[0]);
  assert.equal(ifMatch, '"4"');
  assert.deepEqual(body, {
    ...sent(read),
    providers: [
      ...sent(read).providers,
      {
        name: '新的',
        base_url: 'https://api.new.example/v1',
        model_name: 'm1',
        input_price: 0.0001,
        output_price: 10000,
        api_key: 'sk-new',
        location: 'remote',
        role: 'generation',
        provider_type: 'openai_compatible',
        connector_id: null,
        enabled: true,
      },
    ],
  });
  assert.match(String(sends[0]?.body), /"input_price":0\.0001,"output_price":10000,/, 'no exponent');
  assert.deepEqual(
    rows(container).map((each) => each[0]),
    ['甲', '新的'],
  );
  assert.deepEqual(notices(), []);
});

test('a cloud model added with spaces for its key and no prices: no key is sent, the prices are not known', async () => {
  const read = settings([]);
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, revision: '2' })),
  );
  const container = await open();
  await click(barButton(container, 'settings.models.add_remote'));
  await fill(NAME, '乙');
  await fill(MODEL, 'm2');
  await fill(KEY, '   ');
  await click(dialogButton('settings.models.add'));
  assert.deepEqual(saved(sends[0]).body.providers, [
    {
      name: '乙',
      base_url: 'https://',
      model_name: 'm2',
      input_price: null,
      output_price: null,
      location: 'remote',
      role: 'generation',
      provider_type: 'openai_compatible',
      connector_id: null,
      enabled: true,
    },
  ]);
});

for (const [what, entered, said] of [
  ['no name', { [NAME]: ' ', [URL_]: 'http://in.example' }, [[NAME, zh['settings.models.need_name']]]],
  ['no model', { [MODEL]: '  ' }, [[MODEL, zh['settings.models.need_name']]]],
  ['an http address', { [URL_]: 'http://in.example/v1' }, [[URL_, zh['settings.models.need_https']]]],
  [
    'an address with HTTPS in capitals',
    { [URL_]: 'HTTPS://in.example/v1' },
    [[URL_, zh['settings.models.need_https']]],
  ],
  ...['10000.0001', '10001', '0.12345', '-1', '1e3', '1,000', '.5', '5.', 'abc'].map(
    (price) => [`the input price ${price}`, { [INPUT]: price }, [[INPUT, zh['settings.models.bad_price']]]] as const,
  ),
  ['the output price 1e-4', { [OUTPUT]: '1e-4' }, [[OUTPUT, zh['settings.models.bad_price']]]],
] as const) {
  test(`a cloud model with ${what} is not added: the dialog says so at its field`, async () => {
    const asked = server(() => json(200, settings([])));
    const container = await open();
    await click(barButton(container, 'settings.models.add_remote'));
    const good: Record<string, string> = { [NAME]: '丙', [URL_]: 'https://api.example.com/v1', [MODEL]: 'm3' };
    for (const [label, value] of Object.entries({ ...good, ...entered })) await fill(label, value);
    await click(dialogButton('settings.models.add'));
    assert.deepEqual(errors(), said);
    const wrong = fieldOf(said[0][0])?.control;
    assert.equal(wrong?.getAttribute('aria-invalid'), 'true');
    assert.ok(wrong?.getAttribute('aria-describedby')?.includes(`${wrong.id}-error`));
    assert.deepEqual(asked, [GET], 'nothing sent');
  });
}

test('editing a cloud model: only remote entries have Edit; the dialog shows the entry, a key to keep or delete', async () => {
  const read = settings([
    entry({ name: '云', input_price: 2.5, output_price: 10.1234 }),
    entry({ name: '本', location: 'host' }),
    entry({ name: '连', location: 'connector' }),
  ]);
  const asked = server(() => json(200, read));
  const container = await open();
  assert.deepEqual(
    [0, 1, 2].map((row) => editButton(container, row) !== undefined),
    [true, false, false],
  );
  await click(editButton(container, 0));
  const named = dialog()?.getAttribute('aria-labelledby');
  assert.equal(named && document.getElementById(named)?.textContent, zh['settings.models.edit_remote']);
  assert.deepEqual(
    fields().map(({ label, control, help }) => [label, control?.value, help]),
    [
      [NAME, '云', null],
      [URL_, 'https://api.example.com/v1', null],
      [MODEL, 'gpt-x', null],
      [KEY, '', zh['settings.models.key_kept']],
      [INPUT, '2.5', null],
      [OUTPUT, '10.1234', zh['settings.models.price_note']],
    ],
  );
  assert.equal(keyBox()?.closest('label')?.textContent, zh['settings.models.key_delete']);
  assert.equal(keyBox()?.checked, false);
  assert.ok(dialogButton('common.save') !== undefined);
  await click(dialogButton('common.cancel'));
  assert.deepEqual(asked, [GET]);
});

for (const [what, change, key] of [
  ['the name only: the stored key is kept', {}, undefined],
  ['a new key', { [KEY]: ' sk-2 ' }, 'sk-2'],
  ['the stored key deleted, a key typed too', { [KEY]: 'sk-3', drop: 'yes' }, ''],
  ['the stored key deleted, none typed', { drop: 'yes' }, ''],
  ['a key pasted 4096 characters long, a space before it', { [KEY]: ` ${'k'.repeat(4096)}` }, 'k'.repeat(4096)],
] as const) {
  test(`an edit with ${what}`, async () => {
    const one = entry({ name: '云' });
    const two = entry({ name: '二' });
    const read = settings([one, two], { revision: '9' });
    const sends: (RequestInit | undefined)[] = [];
    const asked = server(
      () => json(200, read),
      keep(sends, () => json(200, { ...read, providers: [{ ...one, name: '云端' }, two], revision: '10' })),
    );
    const container = await open();
    await click(editButton(container, 0));
    await fill(NAME, ' 云端 ');
    for (const [label, value] of Object.entries(change)) if (label !== 'drop') await fill(label, value);
    if ('drop' in change) await click(keyBox() ?? undefined);
    await click(dialogButton('common.save'));
    assert.deepEqual(asked, [GET, PUT]);
    const { ifMatch, body } = saved(sends[0]);
    assert.equal(ifMatch, '"9"');
    const [first, second] = sent(read).providers;
    assert.deepEqual(body, {
      ...sent(read),
      providers: [{ ...first, name: '云端', ...(key === undefined ? {} : { api_key: key }) }, second],
    });
    assert.deepEqual(rows(container)[0]?.[0], '云端');
    assert.deepEqual(notices(), []);
  });
}

for (const [what, stored, base_url, change, allowed] of [
  ['an http address left as it was, no key', false, 'http://in.example/v1', {}, true],
  ['an http address left as it was, a key typed', false, 'http://in.example/v1', { [KEY]: 'sk' }, false],
  ['an http address left as it was, a key stored', true, 'http://in.example/v1', {}, false],
  ['an http address left as it was, the stored key deleted', true, 'http://in.example/v1', { drop: 'yes' }, true],
  ['an address changed to http', false, 'https://api.example.com/v1', { [URL_]: 'http://api.example.com/v1' }, false],
  ['a fake entry without an address', false, '', {}, true],
  ['an https address changed, a key stored', true, 'https://a.example/v1', { [URL_]: ' https://b.example/v1 ' }, true],
  [
    'an http address left as it was, a key stored, a new one typed and the stored one deleted',
    true,
    'http://in.example/v1',
    { [KEY]: 'sk-new', drop: 'yes' },
    true,
  ],
] as const) {
  test(`an edit with ${what} is ${allowed ? 'saved' : 'refused: the address must start with https://'}`, async () => {
    const one = entry({
      name: '云',
      base_url,
      api_key_configured: stored,
      ...(base_url === '' ? { provider_type: 'fake' } : {}),
    });
    const read = settings([one]);
    const sends: (RequestInit | undefined)[] = [];
    const asked = server(
      () => json(200, read),
      keep(sends, () => json(200, { ...read, revision: '2' })),
    );
    const container = await open();
    await click(editButton(container, 0));
    await fill(NAME, '新名');
    for (const [label, value] of Object.entries(change)) if (label !== 'drop') await fill(label, value);
    if ('drop' in change) await click(keyBox() ?? undefined);
    await click(dialogButton('common.save'));
    if (!allowed) {
      assert.deepEqual(errors(), [[URL_, zh['settings.models.need_https']]]);
      assert.deepEqual(asked, [GET]);
      return;
    }
    assert.deepEqual(asked, [GET, PUT]);
    const address = URL_ in change ? String(change[URL_ as keyof typeof change]).trim() : base_url;
    assert.equal(saved(sends[0]).body.providers[0]?.base_url, address);
    // No key typed: none is sent, so the server keeps the stored one, or drops it for a changed address (ADR-036
    // point 2); deleted: an empty one.
    assert.deepEqual(saved(sends[0]).body.providers[0]?.api_key, 'drop' in change ? '' : undefined);
  });
}

test('an edit refused because an embedding profile uses the entry says so and keeps the settings', async () => {
  const one = entry({ name: '云' });
  const read = settings([one]);
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(409, { error: { code: 'provider_in_use' } })),
  );
  const container = await open();
  await click(editButton(container, 0));
  await fill(MODEL, 'other');
  await click(dialogButton('common.save'));
  const [edited] = saved(sends[0]).body.providers;
  assert.deepEqual([edited?.id, edited?.model_name], [one.id, 'other'], 'the model name was sent changed');
  assert.deepEqual(notices(), [zh['settings.models.in_use']]);
  assert.deepEqual(
    rows(container)[0]?.[3],
    `gpt-x${zh['settings.models.price'].replace('{input}', 'US$0.15').replace('{output}', 'US$0.60')}`,
  );
});

test('adding a host model: the ones without an entry, each told apart; the name left empty is the model name', async () => {
  const taken = entry({ name: '甲', location: 'host', ...HOST });
  const second: HostModel = { ...HOST, base_url: 'http://10.0.0.2:11434/v1' };
  const third: HostModel = { ...HOST, role: 'rerank', provider_type: 'local_tei', model_name: 'bge-reranker' };
  const read = { ...settings([taken], { revision: '3' }), host_models: [HOST, second, third] };
  const sends: (RequestInit | undefined)[] = [];
  const asked = server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, revision: '4' })),
  );
  const container = await open();
  await click(barButton(container, 'settings.models.add_host'));
  const named = dialog()?.getAttribute('aria-labelledby');
  assert.equal(named && document.getElementById(named)?.textContent, zh['settings.models.add_host']);
  const select = fieldOf(zh['settings.models.host_model'])?.control;
  const option = (model: HostModel, role: string) =>
    zh['settings.models.host_option']
      .replace('{role}', role)
      .replace('{model}', model.model_name)
      .replace('{adapter}', model.provider_type)
      .replace('{address}', model.base_url);
  assert.deepEqual(
    [...(select instanceof dom.window.HTMLSelectElement ? select.options : [])].map((each) => each.textContent),
    [option(second, zh['settings.models.role.generation']), option(third, zh['settings.models.role.rerank'])],
  );
  assert.equal(fieldOf(NAME)?.control?.getAttribute('placeholder'), zh['settings.models.name_default']);
  await act(async () => {
    if (!(select instanceof dom.window.HTMLSelectElement)) return;
    select.value = '1';
    select.dispatchEvent(new dom.window.Event('change', { bubbles: true }));
  });
  await click(dialogButton('settings.models.add'));
  assert.deepEqual(asked, [GET, PUT]);
  assert.equal(saved(sends[0]).ifMatch, '"3"');
  assert.deepEqual(saved(sends[0]).body, {
    ...sent(read),
    providers: [
      ...sent(read).providers,
      {
        ...third,
        name: 'bge-reranker',
        location: 'host',
        connector_id: null,
        enabled: true,
        input_price: null,
        output_price: null,
      },
    ],
  });
});

test('a host model added with a name takes that name, without the spaces around it', async () => {
  const read = { ...settings([]), host_models: [HOST] };
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, revision: '2' })),
  );
  const container = await open();
  await click(barButton(container, 'settings.models.add_host'));
  await fill(NAME, '  本地  ');
  await click(dialogButton('settings.models.add'));
  assert.equal(saved(sends[0]).body.providers[0]?.name, '本地');
});

test('with 20 entries the add buttons wait, saying why', async () => {
  const many = Array.from({ length: 20 }, (_, at) => entry({ name: `m${at}` }));
  server(() => json(200, { ...settings(many), host_models: [HOST] }));
  const container = await open();
  for (const key of ['settings.models.add_remote', 'settings.models.add_host'] as const) {
    assert.equal(barButton(container, key)?.disabled, true);
    assert.equal(barButton(container, key)?.title, zh['settings.models.full']);
  }
  assert.ok(notes(container).includes(zh['settings.models.full']));
});

test('19 entries: a cloud model can be added, and then the add buttons wait', async () => {
  const many = Array.from({ length: 19 }, (_, at) => entry({ name: `m${at}` }));
  const read = { ...settings(many), host_models: [HOST] };
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, providers: [...many, entry({ name: 'm19' })], revision: '2' })),
  );
  const container = await open();
  assert.equal(barButton(container, 'settings.models.add_remote')?.disabled, false);
  assert.equal(barButton(container, 'settings.models.add_remote')?.title, '');
  await click(barButton(container, 'settings.models.add_remote'));
  await fill(NAME, 'm19');
  await fill(URL_, 'https://api.example.com/v1');
  await fill(MODEL, 'gpt-x');
  await click(dialogButton('settings.models.add'));
  assert.equal(saved(sends[0]).body.providers.length, 20);
  assert.equal(saved(sends[0]).body.providers[19]?.base_url, 'https://api.example.com/v1');
  assert.equal(barButton(container, 'settings.models.add_remote')?.disabled, true);
  assert.equal(barButton(container, 'settings.models.add_host')?.disabled, true);
});

for (const [what, press] of [
  ['adding a cloud model', (container: Element) => barButton(container, 'settings.models.add_remote')],
  ['adding a host model', (container: Element) => barButton(container, 'settings.models.add_host')],
  ['editing', (container: Element) => editButton(container, 1)],
] as const) {
  test(`with a retired entry still on, ${what} says to switch it off first and opens nothing`, async () => {
    const late = entry({ name: '旧', location: 'host', retired: true });
    const asked = server(() => json(200, { ...settings([late, entry({ name: '云' })]), host_models: [HOST] }));
    const container = await open();
    await click(press(container));
    assert.ok(dialog() === null);
    assert.deepEqual(notices(), [zh['settings.models.retired_first'].replace('{name}', '旧')]);
    assert.deepEqual(asked, [GET]);
  });
}

test('while a save is on its way the add and edit buttons wait; focus goes back to the one that opened the dialog', async () => {
  let answer: (response: Response) => void = () => {};
  const read = { ...settings([entry({ name: '云' })]), host_models: [HOST] };
  server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  const container = await open();
  editButton(container, 0)?.focus();
  await click(editButton(container, 0));
  await fill(NAME, '云端');
  await click(dialogButton('common.save'));
  assert.deepEqual(
    [
      barButton(container, 'settings.models.add_remote'),
      barButton(container, 'settings.models.add_host'),
      editButton(container, 0),
    ].map((each) => each?.disabled),
    [true, true, true],
  );
  await act(async () => answer(json(200, { ...read, revision: '2' })));
  assert.equal(document.activeElement, editButton(container, 0));
  assert.equal(barButton(container, 'settings.models.add_remote')?.disabled, false);
});

test('a dialog adding or editing goes when the page is left, and is not open when it is back', async () => {
  const read = settings([entry({ name: '云' })]);
  server(
    () => json(200, read),
    () => json(200, read),
  );
  const container = await open();
  await click(editButton(container, 0));
  assert.ok(dialog() !== null);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  assert.ok(dialog() === null);
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(rows(container)[0]?.[0], '云');
  assert.ok(dialog() === null);
});

test('a host model is taken only by a host entry with all four of its fields: another adapter leaves it free', async () => {
  const near = entry({ name: '近', location: 'host', ...HOST, provider_type: 'local_tei' });
  server(() => json(200, { ...settings([near]), host_models: [HOST] }));
  const container = await open();
  assert.ok(barButton(container, 'settings.models.add_host') !== undefined);
  await click(barButton(container, 'settings.models.add_host'));
  const select = fieldOf(zh['settings.models.host_model'])?.control;
  assert.equal(select instanceof dom.window.HTMLSelectElement ? select.options.length : 0, 1);
});

test('an address left as it was goes back exactly as stored, spaces and all', async () => {
  const one = entry({ name: '云', base_url: 'https://api.example.com/v1 ' });
  const read = settings([one]);
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, revision: '2' })),
  );
  const container = await open();
  await click(editButton(container, 0));
  await fill(NAME, '新名');
  await click(dialogButton('common.save'));
  assert.equal(saved(sends[0]).body.providers[0]?.base_url, 'https://api.example.com/v1 ');
});

// ADR-042 point 8: a dialog confirmed after the settings were read anew goes the way of a 412. Here the new day's
// reading brings what another tab saved meanwhile, or (the last) a model the instance no longer runs.
const ONE_APART: [string, HostModel][] = [
  ['its role', { ...HOST, role: 'embedding' }],
  ['its model', { ...HOST, model_name: 'qwen-coder' }],
];
for (const [what, other] of ONE_APART) {
  test(`a host model apart from a taken one in ${what} alone is still free, and is the one added`, async () => {
    const taken = entry({ name: '甲', location: 'host', ...HOST });
    const read = { ...settings([taken]), host_models: [HOST, other] };
    const sends: (RequestInit | undefined)[] = [];
    server(
      () => json(200, read),
      keep(sends, () => json(200, { ...read, revision: '2' })),
    );
    const container = await open();
    await click(barButton(container, 'settings.models.add_host'));
    const select = fieldOf(zh['settings.models.host_model'])?.control;
    assert.equal(select instanceof dom.window.HTMLSelectElement ? select.options.length : 0, 1);
    await click(dialogButton('settings.models.add'));
    const added = saved(sends[0]).body.providers[1];
    assert.deepEqual(
      [added?.role, added?.model_name, added?.provider_type, added?.base_url],
      [other.role, other.model_name, other.provider_type, other.base_url],
    );
  });
}

const chooseSecond = async () => {
  const select = fieldOf(zh['settings.models.host_model'])?.control;
  await act(async () => {
    if (!(select instanceof dom.window.HTMLSelectElement)) return;
    select.value = '1';
    select.dispatchEvent(new dom.window.Event('change', { bubbles: true }));
  });
};
const SECOND: HostModel = { ...HOST, base_url: 'http://10.0.0.2:11434/v1' };
type Stale = {
  what: string;
  data: () => { read: Read; now: Read };
  opener: (container: Element) => HTMLElement | undefined;
  enter: () => Promise<void>;
  shown: (container: Element) => void;
  focus: 'opener' | 'table'; // where focus is once the dialog is gone
};
const STALE: Stale[] = [
  {
    what: 'the budget',
    data: () => {
      const read = settings([], { daily_budget: 3 });
      return { read, now: { ...read, daily_budget: 7, revision: '2' } };
    },
    opener: changeButton,
    enter: () => type('5'),
    shown: (container) => assert.equal(lines(container)[0], 'US$0.00 / US$7.00'),
    focus: 'opener',
  },
  {
    what: 'a cloud model added',
    data: () => {
      const read = settings([entry({ name: '甲' })]);
      return { read, now: { ...read, providers: [...read.providers, entry({ name: '乙' })], revision: '2' } };
    },
    opener: (container) => barButton(container, 'settings.models.add_remote'),
    enter: async () => {
      await fill(NAME, '丙');
      await fill(MODEL, 'm');
    },
    shown: (container) =>
      assert.deepEqual(
        rows(container).map((each) => each[0]),
        ['甲', '乙'],
      ),
    focus: 'opener',
  },
  {
    what: 'an edit, its entry given another address and key elsewhere',
    data: () => {
      const one = entry({ name: '云', base_url: 'https://a.example/v1' });
      const read = settings([one]);
      const moved = { ...one, base_url: 'https://b.example/v1', version: 'b'.repeat(64) };
      return { read, now: { ...read, providers: [moved], revision: '2' } };
    },
    opener: (container) => editButton(container, 0),
    enter: () => fill(NAME, '新名'),
    shown: (container) => assert.equal(rows(container)[0]?.[0], '云'),
    focus: 'opener',
  },
  {
    what: 'an edit of an entry deleted elsewhere',
    data: () => {
      const read = settings([entry({ name: '云' })]);
      return { read, now: { ...read, providers: [], revision: '2' } };
    },
    opener: (container) => editButton(container, 0),
    enter: () => fill(NAME, '新名'),
    shown: (container) => assert.deepEqual(rows(container), [[zh['settings.models.empty']]]),
    focus: 'table', // its Edit button went with it
  },
  {
    what: 'a host model added elsewhere too',
    data: () => {
      const read = { ...settings([]), host_models: [HOST, SECOND] };
      const added = entry({ name: '甲', location: 'host', ...SECOND });
      return { read, now: { ...read, providers: [added], revision: '2' } };
    },
    opener: (container) => barButton(container, 'settings.models.add_host'),
    enter: chooseSecond,
    shown: (container) =>
      assert.deepEqual(
        rows(container).map((each) => each[0]),
        ['甲'],
      ),
    focus: 'opener',
  },
  {
    what: 'a host model the instance no longer runs, the settings the same',
    data: () => {
      const read = { ...settings([entry({ name: '甲', location: 'host', ...HOST })]), host_models: [HOST, SECOND] };
      return { read, now: { ...read, host_models: [HOST] } }; // the same revision
    },
    opener: (container) => barButton(container, 'settings.models.add_host'),
    enter: async () => {},
    shown: (container) => assert.ok(barButton(container, 'settings.models.add_host') === undefined),
    focus: 'table', // no model left to add: its button went
  },
];
for (const { what, data, opener, enter, shown, focus } of STALE) {
  test(`${what}, confirmed after the settings were read anew, is not saved: the newer ones show, with the word`, async () => {
    mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
    const { read, now } = data();
    const asked = server(
      () => json(200, read),
      () => json(200, now), // the new day's reading
    );
    const container = await open();
    opener(container)?.focus();
    await click(opener(container));
    await enter();
    await act(async () => mock.timers.tick(15_000));
    await flush();
    assert.deepEqual(asked, [GET, GET]);
    const confirm = dialogButton('settings.models.add') ?? dialogButton('common.save') ?? saveButton();
    await click(confirm);
    await flush();
    assert.ok(dialog() === null);
    assert.deepEqual(asked, [GET, GET], 'nothing sent');
    assert.deepEqual(notices(), [zh['settings.models.changed_elsewhere']]);
    shown(container);
    assert.equal(
      document.activeElement,
      focus === 'opener' ? opener(container) : container.querySelector('.table-wrap'),
    );
  });
}

test('the host dialog keeps the options it opened with while the settings are read anew', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  const second: HostModel = { ...HOST, base_url: 'http://10.0.0.2:11434/v1' };
  const read = { ...settings([]), host_models: [HOST, second] };
  server(
    () => json(200, read),
    () => json(200, { ...read, providers: [entry({ location: 'host', ...HOST })], revision: '2' }),
  );
  const container = await open();
  await click(barButton(container, 'settings.models.add_host'));
  const options = () => {
    const select = fieldOf(zh['settings.models.host_model'])?.control;
    return [...(select instanceof dom.window.HTMLSelectElement ? select.options : [])].map((each) => each.textContent);
  };
  const before = options();
  assert.equal(before.length, 2);
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(options(), before);
});

test('a retired host entry, its address shown as a model the instance runs, leaves that model to be added', async () => {
  const old = entry({ name: '旧', location: 'host', ...HOST, enabled: false, retired: true });
  server(() => json(200, { ...settings([old]), host_models: [HOST] }));
  const container = await open();
  await click(barButton(container, 'settings.models.add_host'));
  const select = fieldOf(zh['settings.models.host_model'])?.control;
  assert.equal(select instanceof dom.window.HTMLSelectElement ? select.options.length : 0, 1);
});

for (const [length, sent] of [
  [100, 100],
  [101, 100],
  [200, 100],
] as const) {
  test(`a host model whose name is ${length} characters, added without a name, is named by its first ${sent}`, async () => {
    const long: HostModel = { ...HOST, model_name: '模'.repeat(length - 1) + '𝕏' };
    const read = { ...settings([]), host_models: [long] };
    const sends: (RequestInit | undefined)[] = [];
    server(
      () => json(200, read),
      keep(sends, () => json(200, { ...read, revision: '2' })),
    );
    const container = await open();
    await click(barButton(container, 'settings.models.add_host'));
    await click(dialogButton('settings.models.add'));
    const name = String(saved(sends[0]).body.providers[0]?.name);
    assert.equal([...name].length, sent);
    assert.equal(name, [...long.model_name].slice(0, 100).join(''));
    assert.equal(saved(sends[0]).body.providers[0]?.model_name, long.model_name, 'the model name is as listed');
  });
}

test('once the last model the instance runs is added, its button is gone: focus goes to the table', async () => {
  const read = { ...settings([]), host_models: [HOST] };
  let answer: (response: Response) => void = () => {};
  server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  const container = await open();
  barButton(container, 'settings.models.add_host')?.focus();
  await click(barButton(container, 'settings.models.add_host'));
  await click(dialogButton('settings.models.add'));
  await act(async () =>
    answer(json(200, { ...read, providers: [entry({ name: 'qwen', location: 'host', ...HOST })], revision: '2' })),
  );
  assert.ok(barButton(container, 'settings.models.add_host') === undefined);
  assert.equal(document.activeElement, container.querySelector('.table-wrap'));
});

test('once the 20th entry is added, the add button waits: focus goes to the table', async () => {
  const many = Array.from({ length: 19 }, (_, at) => entry({ name: `m${at}` }));
  const read = settings(many);
  let answer: (response: Response) => void = () => {};
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (answer = resolve));
    },
  );
  const container = await open();
  barButton(container, 'settings.models.add_remote')?.focus();
  await click(barButton(container, 'settings.models.add_remote'));
  await fill(NAME, 'm19');
  await fill(URL_, 'https://api.example.com/v1');
  await fill(MODEL, 'gpt-x');
  await click(dialogButton('settings.models.add'));
  assert.equal(saved(sends[0]).body.providers[19]?.base_url, 'https://api.example.com/v1');
  await act(async () => answer(json(200, { ...read, providers: [...many, entry({ name: 'm19' })], revision: '2' })));
  assert.equal(barButton(container, 'settings.models.add_remote')?.disabled, true);
  assert.equal(document.activeElement, container.querySelector('.table-wrap'));
});

for (const [label, entered] of [
  [NAME, 'a'.repeat(99) + '𝕏'],
  [MODEL, 'b'.repeat(199) + '𝕏'],
] as const) {
  test(`a ${label === NAME ? 'name' : 'model name'} as long as allowed, counted in characters, is kept whole`, async () => {
    const read = settings([]);
    const sends: (RequestInit | undefined)[] = [];
    server(
      () => json(200, read),
      keep(sends, () => json(200, { ...read, revision: '2' })),
    );
    const container = await open();
    await click(barButton(container, 'settings.models.add_remote'));
    await fill(NAME, '名');
    await fill(MODEL, 'm');
    await fill(label, entered);
    assert.equal(fieldOf(label)?.control?.value, entered);
    await fill(label, `${entered}c`);
    assert.equal(fieldOf(label)?.control?.value, entered, 'one more is not let in');
    await click(dialogButton('settings.models.add'));
    const added = saved(sends[0]).body.providers[0];
    assert.equal(label === NAME ? added?.name : added?.model_name, entered);
  });
}

test('a host model named as long as allowed, counted in characters, keeps the whole name', async () => {
  const read = { ...settings([]), host_models: [HOST] };
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, revision: '2' })),
  );
  const container = await open();
  await click(barButton(container, 'settings.models.add_host'));
  const name = '本'.repeat(99) + '𝕏';
  await fill(NAME, `${name}多`);
  await click(dialogButton('settings.models.add'));
  assert.equal(saved(sends[0]).body.providers[0]?.name, name);
});

test('an edit of the second cloud model changes that one only; the first goes back as read, without a key', async () => {
  const first = entry({ name: '一', base_url: 'https://one.example/v1', input_price: 1, output_price: 2 });
  const second = entry({ name: '二', base_url: 'https://two.example/v1', input_price: 3, output_price: 4 });
  const read = settings([first, second], { revision: '6' });
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, revision: '7' })),
  );
  const container = await open();
  await click(editButton(container, 1));
  assert.equal(fieldOf(NAME)?.control?.value, '二');
  await fill(URL_, 'https://three.example/v1');
  await fill(KEY, 'sk-two');
  await fill(INPUT, '5.5');
  await fill(OUTPUT, '6');
  await click(dialogButton('common.save'));
  const [one, two] = sent(read).providers;
  assert.deepEqual(saved(sends[0]).body.providers, [
    one,
    { ...two, base_url: 'https://three.example/v1', input_price: 5.5, output_price: 6, api_key: 'sk-two' },
  ]);
  assert.ok(!('api_key' in (saved(sends[0]).body.providers[0] ?? {})));
});

for (const how of ['Cancel', 'Escape'] as const) {
  test(`an edit dialog closed by ${how} after its entry was deleted elsewhere gives focus to the table`, async () => {
    mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
    const read = settings([entry({ name: '云' })]);
    const asked = server(
      () => json(200, read),
      () => json(200, { ...read, providers: [], revision: '2' }), // the new day's reading
    );
    const container = await open();
    editButton(container, 0)?.focus();
    await click(editButton(container, 0));
    await act(async () => mock.timers.tick(15_000));
    await flush();
    if (how === 'Cancel') await click(dialogButton('common.cancel'));
    else
      await act(async () =>
        fieldOf(NAME)?.control?.dispatchEvent(
          new dom.window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }),
        ),
      );
    await flush();
    assert.ok(dialog() === null);
    assert.deepEqual(asked, [GET, GET]);
    assert.equal(document.activeElement, container.querySelector('.table-wrap'));
  });
}

for (const moved of [false, true]) {
  test(`after an edit refused with 412, focus goes to the entry's Edit drawn anew${moved ? ', unless put elsewhere meanwhile' : ''}`, async () => {
    const one = entry({ name: '云' });
    const read = settings([one]);
    let answer: (response: Response) => void = () => {};
    server(
      () => json(200, read),
      () => json(412, { error: { code: 'precondition_failed' } }),
      () => new Promise<Response>((resolve) => (answer = resolve)), // the reading after the 412
    );
    const container = await open();
    editButton(container, 0)?.focus();
    await click(editButton(container, 0));
    await fill(NAME, '新名');
    await click(dialogButton('common.save'));
    await flush();
    assert.ok(editButton(container, 0) === undefined, 'nothing shows until the settings are read again');
    const elsewhere = container.querySelectorAll<HTMLElement>('.subnav a')[0];
    if (moved) elsewhere?.focus();
    await act(async () => answer(json(200, { ...read, providers: [{ ...one, name: '别处' }], revision: '2' })));
    await flush();
    assert.deepEqual(notices(), [zh['settings.models.changed_elsewhere']]);
    assert.equal(document.activeElement, moved ? elsewhere : editButton(container, 0));
  });
}

for (const [input, output, sent] of [
  ['0', '', [0, null]],
  ['', '0.0000', [null, 0]],
] as const) {
  test(`a price of 0 is a price known, not none: ${JSON.stringify(input)} and ${JSON.stringify(output)} send ${JSON.stringify(sent)}`, async () => {
    const read = settings([]);
    const sends: (RequestInit | undefined)[] = [];
    server(
      () => json(200, read),
      keep(sends, () => json(200, { ...read, revision: '2' })),
    );
    const container = await open();
    await click(barButton(container, 'settings.models.add_remote'));
    await fill(NAME, '零');
    await fill(URL_, 'https://api.example.com/v1');
    await fill(MODEL, 'm');
    await fill(INPUT, input);
    await fill(OUTPUT, output);
    await click(dialogButton('settings.models.add'));
    const added = saved(sends[0]).body.providers[0];
    assert.deepEqual([added?.input_price, added?.output_price], sent);
  });
}

for (const [label, whole] of [
  [URL_, `https://api.example.com/${'p'.repeat(2000 - 'https://api.example.com/'.length)}`],
  [MODEL, 'm'.repeat(200)],
  [NAME, 'n'.repeat(100)],
] as const) {
  test(`a ${label === URL_ ? 'address' : label === MODEL ? 'model name' : 'name'} as long as allowed, pasted with a space before it, is kept whole`, async () => {
    const read = settings([]);
    const sends: (RequestInit | undefined)[] = [];
    server(
      () => json(200, read),
      keep(sends, () => json(200, { ...read, revision: '2' })),
    );
    const container = await open();
    await click(barButton(container, 'settings.models.add_remote'));
    await fill(NAME, '名');
    await fill(MODEL, 'm');
    await fill(label, ` ${whole}`);
    await click(dialogButton('settings.models.add'));
    const added = saved(sends[0]).body.providers[0];
    assert.equal(label === URL_ ? added?.base_url : label === MODEL ? added?.model_name : added?.name, whole);
  });
}

test('a host model named as long as allowed, pasted with a space before it, keeps the whole name', async () => {
  const read = { ...settings([]), host_models: [HOST] };
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, revision: '2' })),
  );
  const container = await open();
  await click(barButton(container, 'settings.models.add_host'));
  await fill(NAME, ` ${'h'.repeat(100)}`);
  await click(dialogButton('settings.models.add'));
  assert.equal(saved(sends[0]).body.providers[0]?.name, 'h'.repeat(100));
});

test('a host model listed with spaces, added without a name, is named by it as listed', async () => {
  const spaced: HostModel = { ...HOST, model_name: ' qwen ' };
  const read = { ...settings([]), host_models: [spaced] };
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(200, { ...read, revision: '2' })),
  );
  const container = await open();
  await click(barButton(container, 'settings.models.add_host'));
  await click(dialogButton('settings.models.add'));
  const added = saved(sends[0]).body.providers[0];
  assert.deepEqual([added?.name, added?.model_name], [' qwen ', ' qwen ']);
});

test('a cloud model with every field wrong is told one field at a time, in the prototype order', async () => {
  const asked = server(() => json(200, settings([])));
  const container = await open();
  await click(barButton(container, 'settings.models.add_remote'));
  await fill(URL_, 'http://in.example/v1');
  await fill(INPUT, '-1');
  await fill(OUTPUT, 'abc');
  const steps = [
    [NAME, '名', 'settings.models.need_name'],
    [MODEL, 'm', 'settings.models.need_name'],
    [URL_, 'https://in.example/v1', 'settings.models.need_https'],
    [INPUT, '1', 'settings.models.bad_price'],
    [OUTPUT, '2', 'settings.models.bad_price'],
  ] as const;
  for (const [label, right, key] of steps) {
    dialogButton('settings.models.add')?.focus();
    await click(dialogButton('settings.models.add'));
    assert.deepEqual(errors(), [[label, zh[key]]]);
    assert.equal(document.activeElement, fieldOf(label)?.control, `focus on ${label}, its error read with it`);
    await fill(label, right);
  }
  assert.deepEqual(asked, [GET], 'nothing sent while a field is wrong');
});

// ADR-042 point 5: testing an entry (slice 5d-1).
const TEST = 'POST /api/v1/settings/ai/test';
const MAX = zh['settings.models.probe.max_cost'];
const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const testButton = (container: Element, row: number) =>
  [...(container.querySelectorAll('tbody tr')[row]?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find(
    (each) => each.textContent === zh['settings.models.test'],
  );
const confirmButton = () =>
  [...(dialog()?.querySelectorAll<HTMLButtonElement>('.dialog__actions button') ?? [])].find(
    (each) => each.textContent === zh['settings.models.test'],
  );
/** A testAIProvider request as it was sent: its Idempotency-Key and its body. */
const probed = (init: RequestInit | undefined) => ({
  key: (init?.headers as Record<string, string> | undefined)?.['Idempotency-Key'],
  body: JSON.parse(String(init?.body)) as Record<string, unknown>,
});
const failure = (status: number, code: string, fields: string[] = []) =>
  json(status, {
    error: { code, message: code, retryable: false, trace_id: 't', details: fields.length ? { fields } : {} },
  });
const RECEIPT = {
  job_id: '00000000-0000-4000-8000-0000000000ab',
  status_url: '/api/v1/jobs/00000000-0000-4000-8000-0000000000ab',
};
const offline: Answer = () => Promise.reject(new TypeError('network'));
const dialogNote = () => dialog()?.querySelector('.note')?.textContent ?? null;
const locked = () => {
  const control = fieldOf(MAX)?.control;
  return control instanceof dom.window.HTMLInputElement ? control.readOnly : undefined;
};

test('each entry but a connector one has Test, waiting with the first reason it cannot be tested', async () => {
  const cases: [Partial<Provider>, keyof typeof zh | null][] = [
    [{ name: '可测' }, null],
    [{ name: '撤下', location: 'host', retired: true, enabled: false }, 'settings.models.probe.retired'],
    [{ name: '停用', enabled: false, input_price: null }, 'settings.models.probe.need_on'],
    [{ name: '缺价', output_price: null }, 'settings.models.probe.need_price'],
    [{ name: '缺入价', input_price: null }, 'settings.models.probe.need_price'],
    [{ name: '嵌入', location: 'host', role: 'embedding' }, null],
  ];
  server(() => json(200, settings(cases.map(([fields]) => entry(fields)))));
  const container = await open();
  assert.deepEqual(
    cases.map((_, row) => [testButton(container, row)?.disabled, testButton(container, row)?.title]),
    cases.map(([, why]) => [why !== null, why === null ? '' : zh[why]]),
  );
});

test('with AI generation off, a generating entry waits for it (after retired and off), an embedding one does not', async () => {
  server(() =>
    json(
      200,
      settings(
        [
          entry({ name: '生成', input_price: null }),
          entry({ name: '停用', enabled: false }),
          entry({ name: '嵌入', location: 'host', role: 'embedding' }),
          entry({ name: '内网', location: 'connector' }),
        ],
        { enabled: false },
      ),
    ),
  );
  const container = await open();
  assert.deepEqual(
    [0, 1, 2].map((row) => testButton(container, row)?.title),
    [zh['settings.models.probe.need_ai'], zh['settings.models.probe.need_on'], ''],
  );
  assert.equal(testButton(container, 3), undefined, 'a connector entry is not tested');
});

test('a host model is tested at once with nothing to spend, its version and a new key; pressed again meanwhile, nothing more goes', async () => {
  const host = entry({ name: '本机', location: 'host', version: 'b'.repeat(64) });
  const sends: (RequestInit | undefined)[] = [];
  let answer: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([host])),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (answer = resolve));
    },
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(testButton(container, 0));
  assert.equal(dialog(), null);
  await act(async () => answer(json(202, RECEIPT)));
  assert.deepEqual(asked, [GET, TEST]);
  const { key, body } = probed(sends[0]);
  assert.match(String(key), UUID_V4);
  assert.deepEqual(body, { allow_billable: true, max_cost: 0, provider_id: host.id, provider_version: 'b'.repeat(64) });
  assert.deepEqual(notices(), [zh['settings.models.probe.testing'].replace('{name}', '本机')]);
});

test('a cloud model is tested once confirmed: its model, address and prices are shown, and 0.01 is what it may spend', async () => {
  const cloud = entry({
    name: '云',
    model_name: 'gpt-y',
    base_url: 'https://api.example.org/v2',
    version: 'c'.repeat(64),
  });
  const sends: (RequestInit | undefined)[] = [];
  const asked = server(
    () => json(200, settings([cloud])),
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  testButton(container, 0)?.focus();
  await click(testButton(container, 0));
  assert.equal(dialog()?.querySelector('h2')?.textContent, zh['settings.models.probe.title'].replace('{name}', '云'));
  assert.deepEqual(
    [...(dialog()?.querySelectorAll('.kv dt, .kv dd') ?? [])].map((each) => each.textContent),
    [
      zh['settings.models.model_name'],
      'gpt-y',
      zh['settings.models.probe.endpoint'],
      'https://api.example.org/v2',
      zh['settings.models.probe.prices'],
      zh['settings.models.price'].replace('{input}', 'US$0.15').replace('{output}', 'US$0.60'),
    ],
  );
  assert.equal(fieldOf(MAX)?.control?.value, '0.01');
  assert.equal(fieldOf(MAX)?.help, zh['settings.models.probe.note']);
  assert.deepEqual(asked, [GET], 'nothing is sent before it is confirmed');
  await click(confirmButton());
  assert.deepEqual(asked, [GET, TEST]);
  const { key, body } = probed(sends[0]);
  assert.match(String(key), UUID_V4);
  assert.deepEqual(body, {
    allow_billable: true,
    max_cost: 0.01,
    provider_id: cloud.id,
    provider_version: 'c'.repeat(64),
  });
  assert.ok(String(sends[0]?.body).includes('"max_cost":0.01,'), 'a decimal literal, no exponent');
  assert.equal(dialog(), null);
  assert.deepEqual(notices(), [zh['settings.models.probe.testing'].replace('{name}', '云')]);
  assert.equal(document.activeElement, testButton(container, 0));
});

test('cancelled, nothing is sent', async () => {
  const asked = server(() => json(200, settings([entry({ name: '云' })])));
  const container = await open();
  await click(testButton(container, 0));
  await click(
    [...(dialog()?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find(
      (each) => each.textContent === zh['common.cancel'],
    ),
  );
  assert.equal(dialog(), null);
  assert.deepEqual(asked, [GET]);
});

test('an amount from 0 to 1 with at most two decimals is sent as entered; any other is refused at its field', async () => {
  for (const wrong of ['1.01', '0.001', 'abc', '-1', '', '1e-2']) {
    const asked = server(() => json(200, settings([entry({ name: '云' })])));
    const container = await open();
    await click(testButton(container, 0));
    await fill(MAX, wrong);
    confirmButton()?.focus();
    await click(confirmButton());
    assert.deepEqual(errors(), [[MAX, zh['settings.models.probe.bad_max']]], wrong);
    assert.equal(document.activeElement, fieldOf(MAX)?.control, wrong);
    assert.deepEqual(asked, [GET], wrong);
    for (const root of mounted.splice(0)) await act(async () => root.unmount());
    document.body.replaceChildren();
  }
  for (const [right, maxCost] of [
    ['1', 1],
    ['0', 0],
    [' 0.5 ', 0.5],
    ['0.10', 0.1],
  ] as const) {
    const sends: (RequestInit | undefined)[] = [];
    server(
      () => json(200, settings([entry({ name: '云' })])),
      keep(sends, () => json(202, RECEIPT)),
    );
    const container = await open();
    await click(testButton(container, 0));
    await fill(MAX, right);
    await click(confirmButton());
    assert.equal(probed(sends[0]).body.max_cost, maxCost, right);
    assert.ok(String(sends[0]?.body).includes(`"max_cost":${String(maxCost)},`), right);
    for (const root of mounted.splice(0)) await act(async () => root.unmount());
    document.body.replaceChildren();
  }
});

test('confirmed, the amount is locked, and pressing Test again while the answer is awaited sends nothing more', async () => {
  let answer: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([entry({ name: '云' })])),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await fill(MAX, '0.2');
  await click(confirmButton());
  assert.equal(locked(), true);
  await click(confirmButton());
  assert.deepEqual(asked, [GET, TEST]);
  await act(async () => answer(json(202, RECEIPT)));
  assert.equal(dialog(), null);
});

test('too small an amount ends that confirmation: said at the field, unlocked, and raised it goes with a new key', async () => {
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([entry({ name: '云' })])),
    keep(sends, () => failure(422, 'invalid_request', ['body.max_cost'])),
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  assert.deepEqual(errors(), [[MAX, zh['settings.models.probe.short']]]);
  assert.equal(document.activeElement, fieldOf(MAX)?.control);
  assert.equal(locked(), false);
  await fill(MAX, '0.5');
  await click(confirmButton());
  const [first, second] = sends.map(probed);
  assert.deepEqual([first?.body.max_cost, second?.body.max_cost], [0.01, 0.5]);
  assert.notEqual(first?.key, second?.key);
  assert.equal(dialog(), null);
});

for (const [what, unknown] of [
  ['no answer', offline],
  ['a 503', () => failure(503, 'unavailable')],
  ['a gateway 502', () => json(502, {})],
  ['a yes outside the contract (200)', () => json(200, RECEIPT)],
] as const) {
  test(`${what}: the dialog stays, the amount locked, and Test sends the same request with the same key again`, async () => {
    const sends: (RequestInit | undefined)[] = [];
    server(
      () => json(200, settings([entry({ name: '云' })])),
      (init) => {
        sends.push(init);
        return unknown(init);
      },
      keep(sends, () => json(202, RECEIPT)),
    );
    const container = await open();
    await click(testButton(container, 0));
    await fill(MAX, '0.3');
    await click(confirmButton());
    assert.equal(dialogNote(), zh['settings.models.probe.unknown']);
    assert.equal(locked(), true);
    await fill(MAX, '0.9'); // a locked field takes nothing (a browser would not let it be typed in)
    assert.equal(fieldOf(MAX)?.control?.value, '0.3');
    await click(confirmButton());
    const [first, again] = sends.map(probed);
    assert.deepEqual(again, first);
    assert.equal(String(sends[1]?.body), String(sends[0]?.body), 'the same body, byte for byte');
    assert.equal(first?.body.max_cost, 0.3);
    assert.equal(dialog(), null);
    assert.deepEqual(notices(), [zh['settings.models.probe.testing'].replace('{name}', '云')]);
  });
}

for (const [what, answer, read, shown] of [
  [
    'deleted (404)',
    () => failure(404, 'not_found'),
    () => json(200, settings([])),
    (container: Element) => assert.deepEqual(rows(container), [[zh['settings.models.empty']]]),
  ],
  [
    'not testable now (422 body.provider_id)',
    () => failure(422, 'invalid_request', ['body.provider_id']),
    (before: Provider) => json(200, settings([{ ...before, enabled: false, version: 'f'.repeat(64) }])), // the same entry
    (container: Element) =>
      assert.deepEqual(
        [testButton(container, 0)?.disabled, testButton(container, 0)?.title],
        [true, zh['settings.models.probe.need_on']],
      ),
  ],
] as const) {
  test(`an entry ${what}: the settings are read again and it cannot be tested now`, async () => {
    const before = entry({ name: '云' });
    const asked = server(
      () => json(200, settings([before])),
      answer,
      () => read(before),
    );
    const container = await open();
    await click(testButton(container, 0));
    await click(confirmButton());
    assert.equal(dialog(), null);
    assert.deepEqual(asked, [GET, TEST, GET]);
    shown(container); // the table as read again
    assert.deepEqual(notices(), [zh['settings.models.probe.refused']]);
  });
}

test('changed since it was shown (409): read again, the dialog opens again with the entry as it is now, said why', async () => {
  const before = entry({ name: '云', model_name: 'gpt-x', version: 'd'.repeat(64) });
  const after = { ...before, model_name: 'gpt-z', version: 'e'.repeat(64) };
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([before])),
    keep(sends, () => failure(409, 'provider_changed')),
    () => json(200, settings([after], { revision: '2' })),
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  assert.equal(dialogNote(), zh['settings.models.probe.changed']);
  assert.equal(dialog()?.querySelectorAll('.kv dd')[0]?.textContent, 'gpt-z');
  assert.equal(locked(), false);
  await click(confirmButton());
  const [first, second] = sends.map(probed);
  assert.deepEqual([first?.body.provider_version, second?.body.provider_version], ['d'.repeat(64), 'e'.repeat(64)]);
  assert.notEqual(first?.key, second?.key);
  assert.equal(rows(container)[0]?.[3]?.startsWith('gpt-z'), true);
});

test('changed (409) into one that cannot be tested: read again, said, and no dialog', async () => {
  const before = entry({ name: '云' });
  server(
    () => json(200, settings([before])),
    () => failure(409, 'provider_changed'),
    () => json(200, settings([{ ...before, enabled: false, version: 'f'.repeat(64) }], { revision: '2' })),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  assert.equal(dialog(), null);
  assert.deepEqual(notices(), [zh['settings.models.probe.changed']]);
  assert.equal(testButton(container, 0)?.title, zh['settings.models.probe.need_on']);
});

for (const [what, answer] of [
  ['429', () => failure(429, 'rate_limited')],
  ['403', () => failure(403, 'forbidden')],
  ['409 other than provider_changed', () => failure(409, 'idempotency_conflict')],
  ['422 whose body never came whole', () => new Response('{"error":{"code":"validation', { status: 422 })],
] as const) {
  test(`a ${what} was not handled: the dialog closes, saying it was not sent`, async () => {
    const asked = server(() => json(200, settings([entry({ name: '云' })])), answer);
    const container = await open();
    await click(testButton(container, 0));
    await click(confirmButton());
    assert.equal(dialog(), null);
    assert.deepEqual(asked, [GET, TEST]);
    assert.deepEqual(notices(), [zh['settings.models.probe.not_sent']]);
  });
}

for (const [what, answers, said, reads] of [
  ['no answer', [offline], 'settings.models.probe.lost', false],
  ['a 404', [() => failure(404, 'not_found'), () => json(200, settings([]))], 'settings.models.probe.refused', true],
  [
    'a 409',
    [() => failure(409, 'provider_changed'), () => json(200, settings([entry({ name: '本机', location: 'host' })]))],
    'settings.models.probe.changed',
    true,
  ],
  ['a 429', [() => failure(429, 'rate_limited')], 'settings.models.probe.not_sent', false],
] as const) {
  test(`a host model's test with ${what} says so, and sends nothing again`, async () => {
    const asked = server(() => json(200, settings([entry({ name: '本机', location: 'host' })])), ...answers);
    const container = await open();
    await click(testButton(container, 0));
    assert.deepEqual(asked, reads ? [GET, TEST, GET] : [GET, TEST]);
    assert.deepEqual(notices(), [zh[said]]);
    assert.equal(dialog(), null);
  });
}

test("a host model's test refused for its amount was made a cloud model elsewhere: read again, it is confirmed anew", async () => {
  const host = entry({ name: '本机', location: 'host' });
  const remote = entry({ id: host.id, name: '本机', version: 'f'.repeat(64) }); // the same id, priced, enabled
  const sends: (RequestInit | undefined)[] = [];
  const asked = server(
    () => json(200, settings([host])),
    keep(sends, () => failure(422, 'invalid_request', ['body.max_cost'])), // judged before the version
    () => json(200, settings([remote])),
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  assert.deepEqual(asked, [GET, TEST, GET]);
  assert.deepEqual(notices(), [zh['settings.models.probe.changed']]);
  assert.equal(probed(sends[0]).body.max_cost, 0);
  await click(testButton(container, 0));
  assert.ok(dialog() !== null, 'a cloud model now: its dialog opens');
  assert.equal(fieldOf(MAX)?.control?.value, '0.01');
  assert.equal(locked(), false);
  assert.deepEqual(asked, [GET, TEST, GET], 'nothing sent before it is confirmed');
  await click(confirmButton());
  const again = probed(sends[1]);
  assert.deepEqual(again.body, {
    allow_billable: true,
    max_cost: 0.01,
    provider_id: host.id,
    provider_version: remote.version,
  });
  assert.notEqual(again.key, probed(sends[0]).key);
});

test('the test dialog goes when the page is left, and an answer that comes then is not acted on', async () => {
  let answer: (response: Response) => void = () => {};
  const read = settings([entry({ name: '云' })]);
  server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
    () => json(200, read),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  assert.equal(dialog(), null);
  await act(async () => answer(json(202, RECEIPT)));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(notices(), []);
  assert.equal(dialog(), null);
  assert.equal(rows(container)[0]?.[0], '云');
});

test('a 202 whose receipt never came whole was queued all the same', async () => {
  server(
    () => json(200, settings([entry({ name: '云' })])),
    () => new Response('{"job_id":', { status: 202, headers: { 'content-type': 'application/json' } }),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  assert.equal(dialog(), null);
  assert.deepEqual(notices(), [zh['settings.models.probe.testing'].replace('{name}', '云')]);
});

test('a session gone when a test is asked for shows the sign-in page, and nothing else is said', async () => {
  server(
    () => json(200, settings([entry({ name: '云' })])),
    () => failure(401, 'not_authenticated'),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  assert.equal(dom.window.location.pathname, '/login');
  assert.equal(container.querySelector('[role="alert"]')?.textContent, zh['auth.session_ended']);
  assert.deepEqual(notices(), []);
});

test('cancelled while its answer is awaited, the test says nothing when the answer comes', async () => {
  let answer: (response: Response) => void = () => {};
  server(
    () => json(200, settings([entry({ name: '云' })])),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  await click(
    [...(dialog()?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find(
      (each) => each.textContent === zh['common.cancel'],
    ),
  );
  assert.equal(dialog(), null);
  await act(async () => answer(json(202, RECEIPT)));
  assert.deepEqual(notices(), []);
  assert.equal(dialog(), null);
});

test("a host model's answer that comes once the page was left is not acted on", async () => {
  let answer: (response: Response) => void = () => {};
  const read = settings([entry({ name: '本机', location: 'host' })]);
  server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
    () => json(200, read),
  );
  const container = await open();
  await click(testButton(container, 0));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => answer(json(202, RECEIPT)));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  assert.deepEqual(notices(), []);
  assert.equal(rows(container)[0]?.[0], '本机');
});

test('while a save is on its way an entry cannot be tested', async () => {
  let answer: (response: Response) => void = () => {};
  const read = settings([entry({ name: '甲' })]);
  server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  const container = await open();
  await click(switches(container)[0]);
  assert.equal(testButton(container, 0)?.disabled, true);
  await act(async () => answer(json(200, { ...read, revision: '2' })));
  assert.equal(testButton(container, 0)?.disabled, false);
});

for (const [what, answer] of [
  ['a 429', () => failure(429, 'rate_limited')],
  ['a 403', () => failure(403, 'forbidden')],
  ['a 409 other than provider_changed', () => failure(409, 'idempotency_conflict')],
  [
    'a 422 whose body never came whole',
    () => new Response('{"error":{"code":"validation_error","details":{"fie', { status: 422 }),
  ],
] as const) {
  test(`sent again after no answer, ${what} says no more: the dialog stays, and the same request goes once more`, async () => {
    const sends: (RequestInit | undefined)[] = [];
    server(
      () => json(200, settings([entry({ name: '云' })])),
      keep(sends, () => json(503, {})),
      keep(sends, answer),
      keep(sends, () => json(202, RECEIPT)),
    );
    const container = await open();
    await click(testButton(container, 0));
    await click(confirmButton());
    await click(confirmButton());
    assert.ok(dialog() !== null, 'still open');
    assert.equal(dialogNote(), zh['settings.models.probe.unknown']);
    assert.equal(locked(), true);
    await click(confirmButton());
    const [first, second, third] = sends.map(probed);
    assert.deepEqual([second, third], [first, first]);
    assert.equal(dialog(), null);
  });
}

test('a test with no whole answer in 30 seconds is given up: not known, locked, and Test sends it again as it was', async () => {
  mock.timers.enable({ apis: ['setTimeout'] });
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([entry({ name: '云' })])),
    (init) => {
      sends.push(init);
      return noAnswer(init);
    },
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await fill(MAX, '0.4');
  await click(confirmButton());
  await act(async () => mock.timers.tick(29_999));
  await click(confirmButton());
  assert.equal(sends.length, 1, 'its answer is still awaited: nothing more is sent');
  assert.equal(sends[0]?.signal?.aborted, false);
  await act(async () => mock.timers.tick(1));
  mock.timers.reset();
  await flush();
  assert.equal(sends[0]?.signal?.aborted, true, 'given up');
  assert.equal(dialogNote(), zh['settings.models.probe.unknown']);
  assert.equal(locked(), true);
  await click(confirmButton());
  const [first, again] = sends.map(probed);
  assert.deepEqual(again, first);
  assert.equal(String(sends[1]?.body), String(sends[0]?.body), 'the same body, byte for byte');
  assert.equal(first?.body.max_cost, 0.4);
  assert.equal(dialog(), null);
  assert.deepEqual(notices(), [zh['settings.models.probe.testing'].replace('{name}', '云')]);
});

test('changed (409): while the settings are read again the dialog waits and sends nothing; closed then, it is not opened again', async () => {
  let reading: (response: Response) => void = () => {};
  const before = entry({ name: '云' });
  const asked = server(
    () => json(200, settings([before])),
    () => failure(409, 'provider_changed'),
    () => new Promise<Response>((resolve) => (reading = resolve)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  assert.ok(dialog() !== null, 'the dialog waits for the reading');
  await click(confirmButton());
  assert.deepEqual(asked, [GET, TEST, GET], 'nothing more is sent meanwhile');
  await click(
    [...(dialog()?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find(
      (each) => each.textContent === zh['common.cancel'],
    ),
  );
  await act(async () => reading(json(200, settings([{ ...before, version: 'f'.repeat(64) }], { revision: '2' }))));
  assert.equal(dialog(), null);
  assert.deepEqual(notices(), []);
});

test('changed (409) yet read with the version it had: the dialog starts over all the same, with a new key', async () => {
  const before = entry({ name: '云' });
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([before])),
    keep(sends, () => failure(409, 'provider_changed')),
    () => json(200, settings([before], { revision: '3' })),
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  assert.equal(dialogNote(), zh['settings.models.probe.changed']);
  assert.equal(locked(), false);
  await click(confirmButton());
  const [first, second] = sends.map(probed);
  assert.notEqual(first?.key, second?.key);
  assert.equal(dialog(), null);
});

test('after no answer, too small an amount ends that confirmation: the new one is a first request again', async () => {
  const sends: (RequestInit | undefined)[] = [];
  const asked = server(
    () => json(200, settings([entry({ name: '云' })])),
    keep(sends, () => json(503, {})),
    keep(sends, () => failure(422, 'invalid_request', ['body.max_cost'])),
    keep(sends, () => failure(429, 'rate_limited')),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  await click(confirmButton());
  assert.deepEqual(errors(), [[MAX, zh['settings.models.probe.short']]]);
  await fill(MAX, '0.5');
  await click(confirmButton());
  assert.equal(dialog(), null, 'a 429 to a first request is a sure answer');
  assert.deepEqual(notices(), [zh['settings.models.probe.not_sent']]);
  assert.deepEqual(asked, [GET, TEST, TEST, TEST]);
  assert.notEqual(probed(sends[2]).key, probed(sends[0]).key);
});

test('a test dialog cancelled while the settings are read again (409), and opened again, is not reset when they come', async () => {
  const before = entry({ name: '云', version: 'd'.repeat(64) });
  let reading: (response: Response) => void = () => {};
  let answer: (response: Response) => void = () => {};
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([before])),
    () => failure(409, 'provider_changed'),
    () => new Promise<Response>((resolve) => (reading = resolve)),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (answer = resolve));
    },
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  await click(
    [...(dialog()?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find(
      (each) => each.textContent === zh['common.cancel'],
    ),
  );
  await click(testButton(container, 0));
  await fill(MAX, '0.5');
  await click(confirmButton());
  await act(async () => reading(json(200, settings([{ ...before, version: 'e'.repeat(64) }], { revision: '2' }))));
  assert.equal(fieldOf(MAX)?.control?.value, '0.5', 'the dialog opened again is kept as it is');
  assert.equal(locked(), true);
  assert.equal(dialogNote(), null);
  await act(async () => answer(json(202, RECEIPT)));
  assert.equal(dialog(), null);
  assert.equal(probed(sends[0]).body.max_cost, 0.5);
  assert.deepEqual(notices(), [zh['settings.models.probe.testing'].replace('{name}', '云')]);
});

test('a 409 reading taken over by another (a new UTC day) still ends the wait: the dialog starts over', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  const cloud = entry({ name: '云', model_name: 'gpt-x' });
  let first: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([cloud])),
    () => failure(409, 'provider_changed'),
    () => new Promise<Response>((resolve) => (first = resolve)),
    () => json(200, settings([{ ...cloud, model_name: 'gpt-z', version: 'e'.repeat(64) }], { revision: '2' })),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, TEST, GET, GET]);
  assert.equal(dialogNote(), zh['settings.models.probe.changed']);
  assert.equal(dialog()?.querySelectorAll('.kv dd')[0]?.textContent, 'gpt-z');
  assert.equal(locked(), false);
  await act(async () => first(json(200, settings([cloud]))));
  assert.equal(dialog()?.querySelectorAll('.kv dd')[0]?.textContent, 'gpt-z', 'the reading taken over says nothing');
});

test("a host test refused while a save's outcome is being found out does not take that over: the save is settled", async () => {
  const host = entry({ name: '本机', location: 'host' });
  const read = settings([host, entry({ name: '甲' })]);
  let hostAnswer: (response: Response) => void = () => {};
  let reading: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, read),
    () => new Promise<Response>((resolve) => (hostAnswer = resolve)),
    offline,
    () => new Promise<Response>((resolve) => (reading = resolve)),
    () => json(200, { ...read, revision: '2' }),
    () => json(200, { ...read, providers: read.providers.slice(1), revision: '2' }),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(switches(container)[1]);
  assert.deepEqual(notes(container), [zh['settings.models.save_unknown']]);
  await act(async () => hostAnswer(failure(404, 'not_found')));
  await act(async () => reading(json(200, read)));
  await flush();
  assert.deepEqual(asked, [GET, TEST, PUT, GET, PUT, GET], 'the reading the test wanted, once the save is settled');
  assert.deepEqual(
    rows(container).map((row) => row[0]),
    ['甲'],
    'the settings show again, read after the test was refused',
  );
  assert.ok(notices().includes(zh['settings.models.probe.refused']));
});

test('a test dialog closed gives up what it sent: its late 401 ends no session', async () => {
  let answer: (response: Response) => void = () => {};
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([entry({ name: '云' })])),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (answer = resolve)); // as if it came just as it was given up
    },
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  await click(
    [...(dialog()?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find(
      (each) => each.textContent === zh['common.cancel'],
    ),
  );
  assert.equal(sends[0]?.signal?.aborted, true, 'given up');
  await act(async () => answer(failure(401, 'not_authenticated')));
  await flush();
  assert.equal(dom.window.location.pathname, '/settings/models');
  assert.equal(rows(container)[0]?.[0], '云');
  assert.deepEqual(notices(), []);
});

test("a host test pressed on the page of a session just replaced sends nothing: the entry is not the new one's", async () => {
  const read = settings([entry({ name: '甲' }), entry({ name: '本机', location: 'host' })]);
  const asked = server(
    () => json(200, read),
    () => json(403, { error: { code: 'csrf_failed' } }), // the cookie is another session's: who is in is asked
    () => json(200, read),
  );
  const answers = globalThis.fetch;
  let answer: (response: Response) => void = () => {};
  let asking = 0;
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.endsWith('/auth/me') && (asking += 1) === 2
      ? new Promise<Response>((resolve) => (answer = resolve))
      : answers(url, init)) as typeof fetch;
  const container = await open();
  await click(switches(container)[0]);
  await flush();
  const old = testButton(container, 1);
  answer(json(200, { ...ME, id: 'u2', workspace_id: 'w2', csrf_token: 't2' }));
  for (let turn = 0; turn < 50; turn += 1) await Promise.resolve();
  assert.ok(old?.isConnected, 'the page of the last session is still there');
  old?.click();
  await flush();
  assert.deepEqual(asked, [GET, PUT, GET], 'no test sent');
});

test('changed (409) and the settings then not read: the dialog goes, the reading saying why', async () => {
  server(
    () => json(200, settings([entry({ name: '云' })])),
    () => failure(409, 'provider_changed'),
    () => json(503, {}),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  assert.equal(dialog(), null);
  assert.deepEqual(notices(), [zh['auth.unavailable'], zh['settings.models.probe.changed']]);
  assert.equal(document.activeElement, testButton(container, 0));
});

const cancelButton = () =>
  [...(dialog()?.querySelectorAll<HTMLButtonElement>('button') ?? [])].find(
    (each) => each.textContent === zh['common.cancel'],
  );
const priced = (input: string, output: string) =>
  zh['settings.models.price'].replace('{input}', input).replace('{output}', output);

test('a host test refused while a save is on its way: the settings are read once that save is refused', async () => {
  const host = entry({ name: '本机', location: 'host' });
  const other = entry({ name: '甲' });
  let hostAnswer: (response: Response) => void = () => {};
  let putAnswer: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([host, other])),
    () => new Promise<Response>((resolve) => (hostAnswer = resolve)),
    () => new Promise<Response>((resolve) => (putAnswer = resolve)),
    () => json(200, settings([{ ...host, retired: true }, other], { revision: '2' })),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(switches(container)[1]);
  await act(async () => hostAnswer(failure(422, 'invalid_request', ['body.provider_id'])));
  assert.deepEqual(asked, [GET, TEST, PUT], 'not read while the save is on its way');
  await act(async () => putAnswer(failure(422, 'invalid_request')));
  await flush();
  assert.deepEqual(asked, [GET, TEST, PUT, GET]);
  assert.equal(testButton(container, 0)?.title, zh['settings.models.probe.retired']);
  assert.ok(notices().includes(zh['settings.models.probe.refused']));
  assert.ok(notices().includes(zh['settings.not_saved']));
});

test('a host test refused while a 412 is read again does not take that reading over: both are said', async () => {
  const host = entry({ name: '本机', location: 'host' });
  const other = entry({ name: '甲' });
  let hostAnswer: (response: Response) => void = () => {};
  let reading: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([host, other])),
    () => new Promise<Response>((resolve) => (hostAnswer = resolve)),
    () => json(412, { error: { code: 'precondition_failed' } }),
    () => new Promise<Response>((resolve) => (reading = resolve)),
    () => json(200, settings([other], { revision: '3' })),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(switches(container)[1]);
  await flush();
  await act(async () => hostAnswer(failure(404, 'not_found')));
  assert.deepEqual(asked, [GET, TEST, PUT, GET], "the 412's reading is not taken over");
  await act(async () => reading(json(200, settings([host, other], { revision: '2' }))));
  await flush();
  assert.deepEqual(asked, [GET, TEST, PUT, GET, GET], 'then the one the test wanted');
  assert.deepEqual(
    rows(container).map((row) => row[0]),
    ['甲'],
  );
  assert.ok(notices().includes(zh['settings.models.changed_elsewhere']));
  assert.ok(notices().includes(zh['settings.models.probe.refused']));
});

test('a test dialog closed gives up what it sent: its late 403 for the token asks no one who is signed in', async () => {
  let answer: (response: Response) => void = () => {};
  server(
    () => json(200, settings([entry({ name: '云' })])),
    () => new Promise<Response>((resolve) => (answer = resolve)), // as if it came just as it was given up
  );
  const answers = globalThis.fetch;
  let asking = 0;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (url.endsWith('/auth/me')) asking += 1;
    return answers(url, init);
  }) as typeof fetch;
  const container = await open();
  const before = asking;
  await click(testButton(container, 0));
  await click(confirmButton());
  await click(cancelButton());
  await click(testButton(container, 0)); // opened again with the request kept (5d-2b), its answer not come
  assert.equal(locked(), true);
  await act(async () => answer(json(403, { error: { code: 'csrf_failed' } })));
  await flush();
  assert.equal(asking, before, 'no one asked who is signed in');
  assert.ok(dialog() !== null, 'the dialog opened since is kept');
  assert.equal(locked(), true);
});

test('a cloud model is tested as its dialog showed it, though the settings were read anew meanwhile', async () => {
  const host = entry({ name: '本机', location: 'host' });
  const cloud = entry({ name: '云', version: 'c'.repeat(64) });
  let hostAnswer: (response: Response) => void = () => {};
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([host, cloud])),
    () => new Promise<Response>((resolve) => (hostAnswer = resolve)),
    () =>
      json(
        200,
        settings([host, { ...cloud, input_price: 9, output_price: 9, version: 'e'.repeat(64) }], { revision: '2' }),
      ),
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(testButton(container, 1));
  await act(async () => hostAnswer(failure(404, 'not_found')));
  await flush();
  assert.equal(rows(container)[1]?.[3], `gpt-x${priced('US$9.00', 'US$9.00')}`, 'the table shows the new prices');
  assert.equal(
    dialog()?.querySelectorAll('.kv dd')[2]?.textContent,
    priced('US$0.15', 'US$0.60'),
    'the dialog its own',
  );
  await click(confirmButton());
  assert.equal(probed(sends[0]).body.provider_version, 'c'.repeat(64));
});

test("a host test's reading that fails is said once, and not asked again and again", async () => {
  const asked = server(
    () => json(200, settings([entry({ name: '本机', location: 'host' })])),
    () => failure(404, 'not_found'),
    () => json(503, {}),
  );
  const container = await open();
  await click(testButton(container, 0));
  await flush();
  assert.deepEqual(asked, [GET, TEST, GET]);
  assert.deepEqual(notices(), [zh['settings.models.probe.refused'], zh['auth.unavailable']]);
  assert.equal(rows(container)[0]?.[0], '本机', 'the settings shown before stay');
});

test('a test redirected is not followed: no answer of its own, the dialog stays and sends the same request again', async () => {
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([entry({ name: '云' })])),
    (init) => {
      sends.push(init);
      // fetch with redirect 'error' fails on a redirect, whatever the page it leads to
      return init?.redirect === 'error' ? Promise.reject(new TypeError('redirected')) : failure(404, 'not_found');
    },
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  assert.equal(dialogNote(), zh['settings.models.probe.unknown']);
  await click(confirmButton());
  assert.equal(probed(sends[1]).key, probed(sends[0]).key);
  assert.equal(dialog(), null);
});

test("changed (409) a day before and a new day's reading taking over fails without a word (said before): the dialog goes, saying so", async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  let first: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([entry({ name: '云' })])),
    () => json(503, {}),
    () => failure(409, 'provider_changed'),
    () => new Promise<Response>((resolve) => (first = resolve)),
    () => json(503, {}),
  );
  const container = await open();
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(notices(), [zh['auth.unavailable']], 'the new day not read: said once');
  mock.timers.setTime(MIDNIGHT + DAY - 10_000); // ten seconds before that day ends
  await click(testButton(container, 0));
  await click(confirmButton());
  await act(async () => mock.timers.tick(15_000)); // the day after begins before the 409's reading answers
  await flush();
  assert.deepEqual(asked, [GET, GET, TEST, GET, GET]);
  assert.equal(dialog(), null);
  assert.deepEqual(notices(), [zh['auth.unavailable'], zh['settings.models.probe.changed']]);
  await act(async () => first(json(200, settings([]))));
});

// 5d-2a: a queued test's job is followed (ADR-042 point 5).
const JOB = `GET ${RECEIPT.status_url}`;
const job = (state: string, error_code: string | null = null, status = 200, id: string = RECEIPT.job_id) =>
  json(status, {
    id,
    state,
    stage: 'ai_probe',
    attempt: 1,
    max_attempts: 3,
    error_code,
    updated_at: '2026-12-06T00:00:00Z',
  });
const tick = async (ms: number) => {
  await act(async () => mock.timers.tick(ms));
  await flush();
};
const testing = (name: string) => zh['settings.models.probe.testing'].replace('{name}', name);
const said = (key: keyof typeof zh, name: string) => zh[key].replace('{name}', name);

test('a queued test is read each second for ten seconds, then every five, until it ends; said, then read again', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  const running = Array.from({ length: 11 }, () => () => job('running'));
  const asked = server(
    () => json(200, settings([entry({ name: '云' })])),
    () => json(202, RECEIPT),
    ...running,
    () => job('succeeded'),
    () => json(200, settings([entry({ name: '云', healthy: true, last_checked_at: '2026-12-06T00:00:20Z' })])),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  assert.deepEqual(notices(), [testing('云')]);
  const jobs = () => asked.filter((each) => each === JOB).length;
  await tick(999);
  assert.equal(jobs(), 0, 'nothing before a second');
  for (let second = 1; second <= 10; second += 1) {
    await tick(second === 1 ? 1 : 1000);
    assert.equal(jobs(), second, `read at ${second} s`);
  }
  await tick(4999);
  assert.equal(jobs(), 10, 'then every five seconds');
  await tick(1);
  assert.equal(jobs(), 11);
  await tick(5000);
  assert.equal(jobs(), 12);
  assert.deepEqual(asked.slice(-2), [JOB, GET], 'ended: the settings are read again');
  assert.deepEqual(notices(), [said('settings.models.probe.ok', '云')], 'said as it ended (the first went after 6 s)');
  assert.equal(document.querySelectorAll('.toast--danger').length, 0);
  await tick(60_000);
  assert.equal(jobs(), 12, 'not read once ended');
});

for (const [state, code, key] of [
  ['failed', 'max_cost_exhausted', 'settings.models.probe.max_cost_exhausted'],
  ['failed', 'budget_exhausted', 'settings.models.probe.budget_exhausted'],
  ['failed', 'spend_unknown', 'settings.models.probe.spend_unknown'],
  ['failed', 'provider_changed', 'settings.models.probe.provider_changed'],
  ['failed', 'workspace_ai_disabled', 'settings.models.probe.blocked'],
  ['failed', 'entry_disabled', 'settings.models.probe.blocked'],
  ['failed', 'instance_remote_disabled', 'settings.models.probe.blocked'],
  ['failed', 'workspace_remote_disabled', 'settings.models.probe.blocked'],
  ['failed', 'host_model_not_configured', 'settings.models.probe.blocked'],
  ['failed', 'provider_http_4xx', 'settings.models.probe.down'],
  ['failed', 'toString', 'settings.models.probe.down'],
  ['failed', null, 'settings.models.probe.down'],
  ['cancelled', null, null],
] as const) {
  test(`a test whose job ended ${state} with ${code}: ${key ?? 'nothing'} is said, and the settings are read again`, async () => {
    mock.timers.enable({ apis: ['setTimeout', 'Date'] });
    const asked = server(
      () => json(200, settings([entry({ name: '云' })])),
      () => json(202, RECEIPT),
      () => job(state, code),
      () => json(200, settings([entry({ name: '云' })])),
    );
    const container = await open();
    await click(testButton(container, 0));
    await click(confirmButton());
    await tick(1000);
    assert.deepEqual(asked, [GET, TEST, JOB, GET]);
    assert.deepEqual(notices(), key === null ? [testing('云')] : [testing('云'), said(key, '云')]);
    assert.equal(
      document.querySelectorAll('.toast--danger').length,
      key === null ? 0 : 1,
      'a failure is said as one (the prototype’s danger)',
    );
  });
}

test('a model the instance runs is followed too; its success is not said as a failure', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  const asked = server(
    () => json(200, settings([entry({ name: '本机', location: 'host' })])),
    () => json(202, RECEIPT),
    () => job('queued'),
    () => job('succeeded'),
    () => json(200, settings([entry({ name: '本机', location: 'host', healthy: true })])),
  );
  const container = await open();
  await click(testButton(container, 0));
  await tick(1000);
  await tick(1000);
  assert.deepEqual(asked, [GET, TEST, JOB, JOB, GET]);
  assert.deepEqual(notices(), [testing('本机'), said('settings.models.probe.ok', '本机')]);
  assert.equal(document.querySelectorAll('.toast--danger').length, 0);
});

for (const [what, answer] of [
  ['no answer', offline],
  ['a 503', () => failure(503, 'unavailable')],
  ['a 429', () => failure(429, 'rate_limited')],
  ['a body that is not a job', () => json(200, { state: 'succeeded' })],
  ['a state outside the contract', () => job('finished')],
  ['a yes outside the contract (203)', () => job('succeeded', null, 203)],
  ['the end of another job', () => job('succeeded', null, 200, '00000000-0000-4000-8000-0000000000ef')],
  ['an end that names no job', () => json(200, { state: 'succeeded', error_code: null })],
  ['an end without its error_code', () => json(200, { id: RECEIPT.job_id, state: 'succeeded' })],
  ['an end whose error_code is a number', () => json(200, { id: RECEIPT.job_id, state: 'failed', error_code: 7 })],
] as const) {
  test(`a job read answered with ${what} is read again at the next turn`, async () => {
    mock.timers.enable({ apis: ['setTimeout', 'Date'] });
    const asked = server(
      () => json(200, settings([entry({ name: '云' })])),
      () => json(202, RECEIPT),
      answer,
      () => job('failed', 'budget_exhausted'),
      () => json(200, settings([entry({ name: '云' })])),
    );
    const container = await open();
    await click(testButton(container, 0));
    await click(confirmButton());
    await tick(1000);
    assert.deepEqual(asked, [GET, TEST, JOB]);
    assert.deepEqual(notices(), [testing('云')]);
    await tick(1000);
    assert.deepEqual(asked, [GET, TEST, JOB, JOB, GET]);
    assert.deepEqual(notices(), [testing('云'), said('settings.models.probe.budget_exhausted', '云')]);
  });
}

test('a job read with no whole answer in 30 seconds is given up, and read again', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  const reads: (RequestInit | undefined)[] = [];
  const asked = server(
    () => json(200, settings([entry({ name: '云' })])),
    () => json(202, RECEIPT),
    (init) => {
      reads.push(init);
      return noAnswer(init);
    },
    () => job('succeeded'),
    () => json(200, settings([entry({ name: '云' })])),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  await tick(1000);
  await tick(29_999);
  assert.equal(reads[0]?.signal?.aborted, false);
  await tick(1);
  assert.equal(reads[0]?.signal?.aborted, true, 'given up at 30 s');
  assert.deepEqual(notices(), [], 'nothing said of a read given up');
  await tick(5000); // forty-one seconds after it was queued: every five now
  assert.deepEqual(asked, [GET, TEST, JOB, JOB, GET]);
  assert.deepEqual(notices(), [said('settings.models.probe.ok', '云')]);
});

for (const status of [403, 404, 422]) {
  // The browser's session may be another account's now (signed in from another tab): the settings would be its.
  test(`a job that cannot be read (${status}) is no longer read: nothing is said, nor are the settings read`, async () => {
    mock.timers.enable({ apis: ['setTimeout', 'Date'] });
    const asked = server(
      () => json(200, settings([entry({ name: '云' })])),
      () => json(202, RECEIPT),
      () => failure(status, 'nope'),
      () => json(200, settings([entry({ name: '云' })])),
    );
    const container = await open();
    await click(testButton(container, 0));
    await click(confirmButton());
    await tick(1000);
    assert.deepEqual(asked, [GET, TEST, JOB]);
    assert.deepEqual(notices(), [testing('云')]);
    assert.equal(rows(container)[0]?.[0], '云', 'the settings shown stay');
    await tick(60_000);
    assert.deepEqual(asked, [GET, TEST, JOB], 'nothing more read');
  });
}

test('a session gone while a test is followed shows the sign-in page; nothing more is read or said', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  const asked = server(
    () => json(200, settings([entry({ name: '云' })])),
    () => json(202, RECEIPT),
    () => failure(401, 'not_authenticated'),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  await tick(1000);
  assert.equal(dom.window.location.pathname, '/login');
  assert.equal(container.querySelector('[role="alert"]')?.textContent, zh['auth.session_ended']);
  assert.deepEqual(notices(), [], 'nothing said of the test (the sign-in page says the session ended)');
  await tick(60_000);
  assert.deepEqual(asked, [GET, TEST, JOB]);
});

for (const state of ['running', 'succeeded']) {
  test(`a page left stops following a test (read ${state} as it is left): nothing more is read or said, even back`, async () => {
    mock.timers.enable({ apis: ['setTimeout', 'Date'] });
    let reading: (response: Response) => void = () => {};
    const asked = server(
      () => json(200, settings([entry({ name: '云' })])),
      () => json(202, RECEIPT),
      () => new Promise<Response>((resolve) => (reading = resolve)), // read as the page is left
      () => json(200, settings([entry({ name: '云', healthy: true })])), // read when the page is back
    );
    const container = await open();
    await click(testButton(container, 0));
    await click(confirmButton());
    await tick(1000);
    await act(async () =>
      dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })),
    );
    await act(async () => reading(job(state)));
    await tick(1000);
    assert.deepEqual(notices(), [], 'what came as the page was left is not said (leaving cleared the others)');
    await tick(60_000);
    assert.deepEqual(asked, [GET, TEST, JOB], 'nor is the job read again');
    await act(async () =>
      dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })),
    );
    await flush();
    assert.deepEqual(notices(), []);
    await tick(60_000);
    assert.deepEqual(asked, [GET, TEST, JOB, GET], 'back: the settings are read, the job is not');
    assert.equal(rows(container)[0]?.[0], '云');
  });
}

test('a test dialog cancelled while its answer is awaited is not followed when the 202 comes', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  let answer: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([entry({ name: '云' })])),
    () => new Promise<Response>((resolve) => (answer = resolve)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  await click(cancelButton());
  await act(async () => answer(json(202, RECEIPT)));
  await tick(60_000);
  assert.deepEqual(asked, [GET, TEST]);
  assert.deepEqual(notices(), []);
});

test('a section closed stops following a test: nothing more is read or said', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  const asked = server(
    () => json(200, settings([entry({ name: '云' })])),
    () => json(202, RECEIPT),
    () => job('running'),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  await tick(1000);
  const later: string[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    later.push(`${init?.method} ${url}`);
    return json(200, { items: [] }); // the tokens section's own readings
  }) as typeof fetch;
  await act(async () => (container.querySelectorAll('.subnav a')[2] as HTMLElement).click());
  assert.equal(dom.window.location.pathname, '/settings/tokens');
  await tick(1000);
  assert.deepEqual(notices(), [testing('云')]);
  await tick(60_000);
  assert.deepEqual(asked, [GET, TEST, JOB]);
  assert.ok(!later.includes(JOB), 'not read once the section closed');
});

for (const [what, receipt] of [
  ['names no job', { job_id: RECEIPT.job_id }],
  ['names another place', { ...RECEIPT, status_url: `https://elsewhere.example${RECEIPT.status_url}` }],
  ['names no job of this API', { ...RECEIPT, status_url: '/api/v1/ingestions/00000000-0000-4000-8000-0000000000ab' }],
  ['writes the path in other case', { ...RECEIPT, status_url: RECEIPT.status_url.toUpperCase() }],
  ['writes the jobs in other case', { ...RECEIPT, status_url: RECEIPT.status_url.replace('jobs', 'JOBS') }],
] as const) {
  test(`a receipt that ${what} is not followed: the status shows the outcome when the settings are read`, async () => {
    mock.timers.enable({ apis: ['setTimeout', 'Date'] });
    const asked = server(
      () => json(200, settings([entry({ name: '云' })])),
      () => json(202, receipt),
    );
    const container = await open();
    await click(testButton(container, 0));
    await click(confirmButton());
    assert.deepEqual(notices(), [testing('云')]);
    await tick(60_000);
    assert.deepEqual(asked, [GET, TEST]);
  });
}

test('two tests followed at once are each said; the second to end waits for the reading on its way, then reads', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  const other = {
    job_id: '00000000-0000-4000-8000-0000000000cd',
    status_url: '/api/v1/jobs/00000000-0000-4000-8000-0000000000cd',
  };
  const one = entry({ name: '本一', location: 'host' });
  const two = entry({ name: '本二', location: 'host', model_name: 'm2' });
  let second: (response: Response) => void = () => {};
  let reading: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([one, two])),
    () => json(202, RECEIPT),
    () => json(202, other),
    () => job('succeeded'),
    () => new Promise<Response>((resolve) => (second = resolve)), // the second job's end, held
    () => new Promise<Response>((resolve) => (reading = resolve)), // the reading for the first, held
    () =>
      json(
        200,
        settings([
          { ...one, healthy: true },
          { ...two, healthy: false },
        ]),
      ), // the reading for the second
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(testButton(container, 1));
  await tick(1000);
  assert.deepEqual(asked, [GET, TEST, TEST, JOB, `GET ${other.status_url}`, GET]);
  await act(async () => second(job('failed', 'provider_http_4xx', 200, other.job_id)));
  await flush();
  assert.deepEqual(asked.length, 6, 'a reading is on its way: the second waits for it, sending nothing');
  assert.deepEqual(notices(), [
    testing('本一'),
    testing('本二'),
    said('settings.models.probe.ok', '本一'),
    said('settings.models.probe.down', '本二'),
  ]);
  // Sent before the second job ended, that reading may not show its end: the settings are read once more after it.
  await act(async () => reading(json(200, settings([{ ...one, healthy: true }, two]))));
  await flush();
  assert.deepEqual(asked, [GET, TEST, TEST, JOB, `GET ${other.status_url}`, GET, GET]);
  assert.deepEqual(
    rows(container).map((row) => row[4]),
    [zh['settings.models.ok'], zh['settings.models.down']],
  );
});

test('a test that ends while a save is on its way reads the settings once that save has ended', async () => {
  mock.timers.enable({ apis: ['setTimeout', 'Date'] });
  const host = entry({ name: '本机', location: 'host' });
  let saving: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([host])),
    () => json(202, RECEIPT),
    () => new Promise<Response>((resolve) => (saving = resolve)), // the save, held
    () => job('succeeded'),
    () => json(200, settings([{ ...host, name: '本机新', enabled: false, healthy: true }])), // once the save has ended
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(switches(container)[0]);
  await tick(1000);
  assert.deepEqual(asked, [GET, TEST, PUT, JOB], 'the save on its way: nothing read yet');
  assert.deepEqual(notices().at(-1), said('settings.models.probe.ok', '本机'));
  await act(async () => saving(json(200, settings([{ ...host, enabled: false }]))));
  await flush();
  assert.deepEqual(asked, [GET, TEST, PUT, JOB, GET]);
  assert.equal(rows(container)[0]?.[0], '本机新', 'what was read is shown');
});

for (const [letters, id] of [
  ['small letters, as the database writes it', RECEIPT.job_id],
  ['capitals', RECEIPT.job_id.toUpperCase()],
] as const) {
  test(`a receipt naming its job's UUID in capitals is followed: its end read in ${letters} is that job's`, async () => {
    mock.timers.enable({ apis: ['setTimeout', 'Date'] });
    const upper = `/api/v1/jobs/${RECEIPT.job_id.toUpperCase()}`;
    const asked = server(
      () => json(200, settings([entry({ name: '云' })])),
      () => json(202, { ...RECEIPT, status_url: upper }),
      () => job('succeeded', null, 200, id),
      () => json(200, settings([entry({ name: '云' })])),
    );
    const container = await open();
    await click(testButton(container, 0));
    await click(confirmButton());
    await tick(1000);
    assert.deepEqual(asked, [GET, TEST, `GET ${upper}`, GET]);
    assert.deepEqual(notices(), [testing('云'), said('settings.models.probe.ok', '云')]);
  });
}

// 5d-2b: a test whose outcome is not known is kept by the page (ADR-042 point 5).
/** Closes the pages open and opens the models section anew: the same page's memory, as for a section opened again. */
const reopen = async () => {
  for (const root of mounted.splice(0)) await act(async () => root.unmount());
  document.body.replaceChildren();
  return open();
};

test('a cloud test not known, closed, is kept: tested again, its dialog opens locked and sends it again as it was', async () => {
  const cloud = entry({ name: '云' });
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([cloud])),
    keep(sends, () => json(503, {})),
    keep(sends, () => json(202, RECEIPT)),
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await fill(MAX, '0.3');
  await click(confirmButton());
  await click(cancelButton());
  assert.equal(dialog(), null);
  await click(testButton(container, 0));
  assert.equal(dialogNote(), zh['settings.models.probe.unknown'], 'said why it is locked');
  assert.equal(locked(), true);
  assert.equal(fieldOf(MAX)?.control?.value, '0.3');
  await click(confirmButton());
  assert.deepEqual(probed(sends[1]), probed(sends[0]));
  assert.equal(String(sends[1]?.body), String(sends[0]?.body), 'the same body, byte for byte');
  assert.equal(dialog(), null);
  // Queued: no longer kept, so the next test is a new confirmation with a new key.
  await click(testButton(container, 0));
  assert.equal(locked(), false);
  assert.equal(fieldOf(MAX)?.control?.value, '0.01');
  assert.equal(dialogNote(), null);
  await click(confirmButton());
  assert.notEqual(probed(sends[2]).key, probed(sends[0]).key);
});

for (const how of ['cancelled', 'left'] as const) {
  test(`a cloud test given up as its dialog is ${how} while it is on its way is kept: it may have been queued`, async () => {
    const cloud = entry({ name: '云' });
    const read = settings([cloud]);
    const sends: (RequestInit | undefined)[] = [];
    server(
      () => json(200, read),
      (init) => {
        sends.push(init);
        return noAnswer(init);
      },
      ...(how === 'left' ? [() => json(200, read)] : []),
      keep(sends, () => json(202, RECEIPT)),
    );
    const container = await open();
    await click(testButton(container, 0));
    await click(confirmButton());
    if (how === 'cancelled') await click(cancelButton());
    else {
      await act(async () =>
        dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })),
      );
      await act(async () =>
        dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })),
      );
      await flush();
    }
    assert.equal(sends[0]?.signal?.aborted, true, 'given up');
    await click(testButton(container, 0));
    assert.equal(locked(), true);
    await click(confirmButton());
    assert.deepEqual(probed(sends[1]), probed(sends[0]));
  });
}

test('a host test not known is kept: tested again, it is sent again as it was; queued, the next one is new', async () => {
  const host = entry({ name: '本机', location: 'host' });
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([host])),
    (init) => {
      sends.push(init);
      return offline();
    },
    keep(sends, () => failure(429, 'rate_limited')), // sent again: still not known
    keep(sends, () => json(202, RECEIPT)),
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  assert.deepEqual(notices(), [zh['settings.models.probe.lost']]);
  await click(testButton(container, 0));
  assert.deepEqual(notices(), [zh['settings.models.probe.lost'], zh['settings.models.probe.lost']]);
  await click(testButton(container, 0));
  const [first, second, third] = sends.map(probed);
  assert.deepEqual([second, third], [first, first]);
  await click(testButton(container, 0));
  assert.equal(sends.length, 4);
  assert.match(String(probed(sends[3]).key), UUID_V4);
  assert.notEqual(probed(sends[3]).key, first?.key);
  assert.deepEqual(notices().slice(-2), [testing('本机'), testing('本机')]);
});

test('a test kept whose entry changed version is no longer kept: the next one is a new confirmation', async () => {
  const cloud = entry({ name: '云' });
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([cloud])),
    keep(sends, () => json(503, {})),
    () => json(200, settings([{ ...cloud, version: 'e'.repeat(64) }])), // read when the section opens again
    keep(sends, () => json(202, RECEIPT)),
  );
  const first = await open();
  await click(testButton(first, 0));
  await click(confirmButton());
  await click(cancelButton());
  const container = await reopen();
  await click(testButton(container, 0));
  assert.equal(locked(), false);
  assert.equal(dialogNote(), null);
  await click(confirmButton());
  const [was, now] = sends.map(probed);
  assert.notEqual(now?.key, was?.key);
  assert.equal(now?.body.provider_version, 'e'.repeat(64));
});

for (const [what, answer, kept] of [
  [
    'not testable now (422 body.provider_id): it may still be queued',
    () => failure(422, 'x', ['body.provider_id']),
    true,
  ],
  ['deleted (404): it never will be', () => failure(404, 'not_found'), false],
] as const) {
  test(`a test kept, sent again and refused as ${what}; kept: ${kept}`, async () => {
    const cloud = entry({ name: '云' });
    const sends: (RequestInit | undefined)[] = [];
    server(
      () => json(200, settings([cloud])),
      keep(sends, () => json(503, {})),
      keep(sends, answer),
      () => json(200, settings([cloud])), // read again for the refusal
      keep(sends, () => json(202, RECEIPT)),
    );
    const container = await open();
    await click(testButton(container, 0));
    await click(confirmButton());
    await click(confirmButton());
    assert.equal(dialog(), null);
    assert.deepEqual(notices(), [zh['settings.models.probe.refused']]);
    await click(testButton(container, 0));
    assert.equal(locked(), kept);
    await click(confirmButton());
    assert.equal(probed(sends[2]).key === probed(sends[0]).key, kept);
  });
}

test('a test kept, sent again and too small (422 body.max_cost), is no longer kept: closed and opened, it is new', async () => {
  const cloud = entry({ name: '云' });
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([cloud])),
    keep(sends, () => json(503, {})),
    keep(sends, () => failure(422, 'x', ['body.max_cost'])),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  await click(confirmButton());
  assert.equal(locked(), false, 'that confirmation is over');
  await click(cancelButton());
  await click(testButton(container, 0));
  assert.equal(locked(), false);
  assert.equal(fieldOf(MAX)?.control?.value, '0.01');
  assert.equal(dialogNote(), null);
});

test('a test kept, sent again and changed (409), is no longer kept: the dialog starts over, new', async () => {
  const before = entry({ name: '云' });
  const after = { ...before }; // read with the version it had (changed and back): not kept all the same
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([before])),
    keep(sends, () => json(503, {})),
    keep(sends, () => failure(409, 'provider_changed')),
    () => json(200, settings([after])),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  await click(confirmButton());
  assert.equal(dialogNote(), zh['settings.models.probe.changed']);
  assert.equal(locked(), false);
  await click(cancelButton());
  await click(testButton(container, 0));
  assert.equal(locked(), false, 'not kept for the version it had either');
});

test('a test kept is the same user’s in the same workspace: signed in again as them, it is sent again as it was', async () => {
  const cloud = entry({ name: '云' });
  const read = settings([cloud]);
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(503, {})),
    () => json(200, read), // a new session of the same user and workspace: a new page
    keep(sends, () => json(202, RECEIPT)),
  );
  const first = await open();
  await click(testButton(first, 0));
  await click(confirmButton());
  whoami = { ...ME, csrf_token: 't2' };
  const container = await reopen();
  await click(testButton(container, 0));
  assert.equal(locked(), true);
  await click(confirmButton());
  assert.deepEqual(probed(sends[1]), probed(sends[0]));
});

for (const [user, workspace] of [
  ['u2', 'w1'],
  ['u1', 'w2'],
] as const) {
  test(`a test kept for u1 in w1 is dropped once ${user} in ${workspace} signs in: u1 back, it is a new one`, async () => {
    const cloud = entry({ name: '云' });
    const read = settings([cloud]);
    const sends: (RequestInit | undefined)[] = [];
    server(
      () => json(200, read),
      keep(sends, () => json(503, {})),
      () => json(200, read), // read by the other account
      () => json(200, read), // read by u1, back
      keep(sends, () => json(202, RECEIPT)),
    );
    const first = await open();
    await click(testButton(first, 0));
    await click(confirmButton());
    whoami = { ...ME, id: user, workspace_id: workspace, csrf_token: 't2' };
    await reopen();
    whoami = { ...ME, csrf_token: 't3' };
    const container = await reopen();
    await click(testButton(container, 0));
    assert.equal(locked(), false);
    await click(confirmButton());
    assert.notEqual(probed(sends[1]).key, probed(sends[0]).key);
  });
}

test("a test's answer that comes once another account signed in is not kept for whoever sent it", () => {
  const cloud = entry({ name: '云' });
  const sent = (key: string, maxCost: number, which = cloud) =>
    sendProbe({ user: 'u1', workspace: 'w1', entry: which.id, version: which.version, key, maxCost });
  keepOnlyFor('u2', 'w1'); // another account's session started meanwhile
  sent('k', 0.01);
  keepOnlyFor('u1', 'w1');
  assert.equal(keptProbe('u1', 'w1', cloud), null);
  sent('k', 0.01);
  assert.equal(keptProbe('u1', 'w1', cloud)?.key, 'k', 'theirs once their session is the page’s');
  assert.equal(keptProbe('u1', 'w2', cloud), null, 'in their workspace only');
  assert.equal(keptProbe('u2', 'w1', cloud), null, 'for them only');
  const latest = sent('k2', 0.5);
  assert.equal(keptProbe('u1', 'w1', cloud)?.key, 'k2', 'one kept for an entry: the latest');
  answerProbe('k2', latest, 'queued', 'queued', RECEIPT);
  assert.equal(keptProbe('u1', 'w1', cloud), null, 'the one before it is not left behind');
  const other = entry({ name: '云二' });
  sent('a', 0.3);
  sent('b', 0.7, other);
  answerProbe('b2', sent('b2', 0.8, other), 'queued', 'queued', RECEIPT);
  assert.deepEqual(
    [keptProbe('u1', 'w1', cloud)?.key, keptProbe('u1', 'w1', cloud)?.maxCost, keptProbe('u1', 'w1', other)],
    ['a', 0.3, null],
    'each entry keeps its own',
  );
});

test("a sending of a test is judged with what the request's other sendings came to, in whatever order", () => {
  const cloud = entry({ name: '云' });
  const sent = (key: string) =>
    sendProbe({ user: 'u1', workspace: 'w1', entry: cloud.id, version: cloud.version, key, maxCost: 0.3 });
  const kept = () => keptProbe('u1', 'w1', cloud)?.key ?? null;
  keepOnlyFor('u1', 'w1');
  const [first, second] = [sent('k'), sent('k')];
  assert.equal(answerProbe('k', first, 'not_sent', 'no'), 'maybe', 'the other may have been queued');
  assert.equal(kept(), 'k');
  assert.equal(answerProbe('k', second, 'not_sent', 'no'), null, 'neither was handled');
  assert.equal(kept(), null, 'and so it is not kept');
  const [queued, resent] = [sent('q'), sent('q')];
  assert.deepEqual(answerProbe('q', queued, 'queued', 'queued', RECEIPT), { queued: RECEIPT });
  assert.equal(kept(), null, 'queued: no longer kept, though another sending is on its way');
  assert.deepEqual(answerProbe('q', resent, 'not_sent', 'no'), { queued: RECEIPT }, 'queued by the other');
  const [short, again] = [sent('s'), sent('s')];
  assert.deepEqual(answerProbe('s', again, 'unknown', 'maybe'), 'maybe');
  assert.deepEqual(answerProbe('s', short, 'short', 'never'), { never: 'short' });
  assert.equal(kept(), null, 'none of them will be queued');
  const after = sent('s'); // sent once that answer came: it says nothing of this one
  assert.equal(kept(), 's');
  assert.equal(answerProbe('s', after, 'unknown', 'maybe'), null);
  assert.equal(kept(), 's', 'not known: kept');
  const [broken, whole, limited] = [sent('r'), sent('r'), sent('r')];
  assert.deepEqual(answerProbe('r', broken, 'queued', 'queued'), { queued: undefined }, 'its receipt not come whole');
  assert.deepEqual(answerProbe('r', whole, 'queued', 'queued', RECEIPT), { queued: RECEIPT });
  assert.deepEqual(answerProbe('r', limited, 'changed', 'never'), { queued: RECEIPT }, 'queued, by the whole receipt');
  const [one, two] = [sent('g'), sent('g')];
  answerProbe('g', two, 'gone', 'never');
  answerProbe('g', one, 'changed', 'never'); // an earlier sending's answer, come late
  const since = sent('g');
  assert.deepEqual(answerProbe('g', since, 'unknown', 'maybe'), { never: 'gone' }, 'deleted: every sending, since too');
  assert.equal(kept(), null);
  assert.equal(answerProbe('x', 99, 'unknown', 'maybe'), null, 'a request not recorded says nothing');
});

test("a first sending's late 429 does not drop the same request sent again since, still not known", async () => {
  const cloud = entry({ name: '云' });
  const sends: (RequestInit | undefined)[] = [];
  let late: (response: Response) => void = () => {};
  server(
    () => json(200, settings([cloud])),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (late = resolve)); // the first sending, answered last
    },
    keep(sends, () => json(503, {})), // sent again: not known
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await fill(MAX, '0.6');
  await click(confirmButton());
  await click(cancelButton());
  await click(testButton(container, 0));
  await click(confirmButton());
  await click(cancelButton());
  await act(async () => late(failure(429, 'rate_limited'))); // says only the first was not handled
  await flush();
  await click(testButton(container, 0));
  assert.equal(locked(), true, 'still kept');
  assert.equal(fieldOf(MAX)?.control?.value, '0.6');
  await click(confirmButton());
  assert.deepEqual(probed(sends[2]), probed(sends[0]));
});

for (const [what, answer] of [
  ['a 429', () => failure(429, 'rate_limited')],
  ['a 403', () => failure(403, 'forbidden')],
] as const) {
  test(`a test kept, its dialog opened again, sent again and answered ${what}: still not known, the dialog stays`, async () => {
    const cloud = entry({ name: '云' });
    const sends: (RequestInit | undefined)[] = [];
    server(
      () => json(200, settings([cloud])),
      keep(sends, () => json(503, {})),
      keep(sends, answer),
    );
    const container = await open();
    await click(testButton(container, 0));
    await click(confirmButton());
    await click(cancelButton());
    await click(testButton(container, 0));
    await click(confirmButton());
    assert.ok(dialog() !== null, 'still open');
    assert.equal(dialogNote(), zh['settings.models.probe.unknown']);
    assert.equal(locked(), true);
    assert.deepEqual(notices(), []);
    assert.deepEqual(probed(sends[1]), probed(sends[0]));
  });
}

test('a test is kept as it is sent: reopened before the answer of the one given up comes, it is sent again as it was', async () => {
  const cloud = entry({ name: '云' });
  const sends: (RequestInit | undefined)[] = [];
  let late: (response: Response) => void = () => {};
  server(
    () => json(200, settings([cloud])),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (late = resolve)); // its answer comes only once the dialog is opened again
    },
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await fill(MAX, '0.2');
  await click(confirmButton());
  await click(cancelButton());
  await click(testButton(container, 0));
  assert.equal(locked(), true, 'locked before any answer came');
  assert.equal(fieldOf(MAX)?.control?.value, '0.2');
  await click(confirmButton());
  assert.deepEqual(probed(sends[1]), probed(sends[0]));
  await act(async () => late(json(503, {})));
  assert.deepEqual(notices(), [testing('云')], 'the answer of the one given up says nothing');
});

test("a host test's late answer does not replace the cloud test the entry was made since: that one stays kept", async () => {
  const host = entry({ name: '甲', location: 'host' });
  const remote = entry({ id: host.id, name: '甲', version: 'e'.repeat(64) }); // made a cloud model elsewhere
  const sends: (RequestInit | undefined)[] = [];
  let late: (response: Response) => void = () => {};
  server(
    () => json(200, settings([host])),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (late = resolve)); // the host test, answered last
    },
    () => json(200, settings([remote])), // read when the page is back
    keep(sends, () => json(503, {})), // the cloud test: not known
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await flush();
  await click(testButton(container, 0));
  await fill(MAX, '0.4');
  await click(confirmButton());
  assert.equal(dialogNote(), zh['settings.models.probe.unknown']);
  await click(cancelButton());
  await act(async () => late(json(503, {}))); // the host test's answer: not known either
  await click(testButton(container, 0));
  assert.equal(locked(), true, 'the cloud test is still the one kept');
  assert.equal(fieldOf(MAX)?.control?.value, '0.4');
  await click(confirmButton());
  assert.deepEqual(probed(sends[2]), probed(sends[1]));
  assert.equal(probed(sends[1]).body.provider_version, 'e'.repeat(64));
});

test('a first test refused as not testable now (422 body.provider_id) is not kept: the next one is new', async () => {
  const cloud = entry({ name: '云' });
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([cloud])),
    keep(sends, () => failure(422, 'x', ['body.provider_id'])),
    () => json(200, settings([cloud])), // read again for the refusal: testable again, the same version
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  assert.equal(dialog(), null);
  await click(testButton(container, 0));
  assert.equal(locked(), false);
  await click(confirmButton());
  assert.notEqual(probed(sends[1]).key, probed(sends[0]).key);
});

test('a test kept, sent again and answered 401 as the session ends, is kept: signed in again as them, sent as it was', async () => {
  const cloud = entry({ name: '云' });
  const read = settings([cloud]);
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, read),
    keep(sends, () => json(503, {})),
    keep(sends, () => failure(401, 'not_authenticated')),
  );
  const first = await open();
  await click(testButton(first, 0));
  await click(confirmButton());
  await click(confirmButton());
  assert.equal(dom.window.location.pathname, '/login');
  // Signed in again: a new page whose session is the same user in the same workspace.
  server(
    () => json(200, read),
    keep(sends, () => json(202, RECEIPT)),
  );
  whoami = { ...ME, csrf_token: 't2' };
  const container = await reopen();
  await click(testButton(container, 0));
  assert.equal(locked(), true);
  await click(confirmButton());
  assert.deepEqual(probed(sends[2]), probed(sends[0]));
});

test('a test kept for a version is dropped once another is read: the old version back, the test is new', async () => {
  const v1 = entry({ name: '云' });
  const v2 = { ...v1, version: 'e'.repeat(64) };
  const sends: (RequestInit | undefined)[] = [];
  server(
    () => json(200, settings([v1])),
    keep(sends, () => json(503, {})),
    () => json(200, settings([v2])), // changed elsewhere
    () => json(200, settings([v1])), // and changed back: the same version as before
    keep(sends, () => json(202, RECEIPT)),
  );
  const first = await open();
  await click(testButton(first, 0));
  await click(confirmButton());
  await click(cancelButton());
  const changed = await reopen();
  await click(testButton(changed, 0));
  assert.equal(locked(), false, 'not kept for this version');
  await click(cancelButton()); // nothing sent for it
  const back = await reopen();
  await click(testButton(back, 0));
  assert.equal(locked(), false, 'dropped, not kept for the old version either');
  await click(confirmButton());
  assert.notEqual(probed(sends[1]).key, probed(sends[0]).key);
});

test('a kept test opened again whose first sending is then refused for its amount: sent again, it ends that confirmation', async () => {
  const cloud = entry({ name: '云' });
  const sends: (RequestInit | undefined)[] = [];
  let late: (response: Response) => void = () => {};
  server(
    () => json(200, settings([cloud])),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (late = resolve)); // the first sending, answered after the reopening
    },
    keep(sends, () => failure(422, 'x', ['body.max_cost'])), // the same request, judged the same
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await click(confirmButton());
  await click(cancelButton());
  await click(testButton(container, 0));
  await act(async () => late(failure(422, 'x', ['body.max_cost'])));
  await flush();
  // The dialog still holds that request: sent again, it is judged as the first was (a 202 would give the first's job
  // back, where a new key could queue a second test).
  await click(confirmButton());
  assert.deepEqual(probed(sends[1]), probed(sends[0]));
  assert.equal(locked(), false, 'that confirmation is over');
  assert.equal(fieldOf(MAX)?.error, zh['settings.models.probe.short']);
  await fill(MAX, '0.5');
  await click(confirmButton());
  assert.notEqual(probed(sends[2]).key, probed(sends[0]).key);
  assert.equal(probed(sends[2]).body.max_cost, 0.5);
});

test('a kept test opened again whose first sending is then refused for its amount, sent and rate limited, is not sent', async () => {
  const cloud = entry({ name: '云' });
  const sends: (RequestInit | undefined)[] = [];
  let late: (response: Response) => void = () => {};
  server(
    () => json(200, settings([cloud])),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (late = resolve)); // the first sending, answered after the reopening
    },
    keep(sends, () => failure(429, 'rate_limited')), // not handled; sent after the first was refused: neither is queued
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await fill(MAX, '0.3');
  await click(confirmButton());
  await click(cancelButton());
  await click(testButton(container, 0));
  await act(async () => late(failure(422, 'x', ['body.max_cost'])));
  await flush();
  await click(confirmButton());
  assert.ok(dialog() === null, 'judged by its own answer: not sent');
  assert.deepEqual(notices(), [zh['settings.models.probe.not_sent']]);
  await click(testButton(container, 0));
  assert.equal(locked(), false, 'nothing kept: the amount can be raised');
  await fill(MAX, '0.5');
  await click(confirmButton());
  assert.notEqual(probed(sends[2]).key, probed(sends[0]).key);
  assert.equal(probed(sends[2]).body.max_cost, 0.5);
});

test('a kept test opened again whose first sending is then told it changed is kept once sent again: still not known', async () => {
  const cloud = entry({ name: '云' });
  const sends: (RequestInit | undefined)[] = [];
  let late: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([cloud])),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (late = resolve)); // the first sending, answered after the reopening
    },
    (init) => {
      sends.push(init);
      return new Promise<Response>(() => {}); // sent again once that answer came: the entry may be that version again
    },
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await fill(MAX, '0.3');
  await click(confirmButton());
  await click(cancelButton());
  await click(testButton(container, 0));
  await act(async () => late(failure(409, 'provider_changed')));
  await flush();
  await click(confirmButton());
  await click(cancelButton());
  await click(testButton(container, 0));
  assert.equal(locked(), true, 'the one sent since is kept');
  assert.equal(fieldOf(MAX)?.control?.value, '0.3');
  await click(confirmButton());
  assert.deepEqual(asked, [GET, TEST, TEST, TEST], 'not read again for the first sending');
  assert.deepEqual(probed(sends[2]), probed(sends[0]));
});

for (const [what, before, then] of [
  ['before it is sent again, then rate limited', true, () => failure(429, 'rate_limited')],
  ['while it is sent again, then rate limited', false, () => failure(429, 'rate_limited')],
  ['while it is sent again, then told it changed (409)', false, () => failure(409, 'provider_changed')],
  ['while it is sent again, then too small (422)', false, () => failure(422, 'x', ['body.max_cost'])],
] as const) {
  test(`a kept test opened again whose first sending is queued ${what}, is that job: followed`, async () => {
    mock.timers.enable({ apis: ['setTimeout', 'Date'] });
    const cloud = entry({ name: '云' });
    const sends: (RequestInit | undefined)[] = [];
    let late: (response: Response) => void = () => {};
    let resent: (response: Response) => void = () => {};
    const asked = server(
      () => json(200, settings([cloud])),
      (init) => {
        sends.push(init);
        return new Promise<Response>((resolve) => (late = resolve)); // the first sending, answered after the reopening
      },
      (init) => {
        sends.push(init);
        return new Promise<Response>((resolve) => (resent = resolve));
      },
      () => job('succeeded'),
      () => json(200, settings([entry({ name: '云', healthy: true })])),
    );
    const container = await open();
    await click(testButton(container, 0));
    await fill(MAX, '0.3');
    await click(confirmButton());
    await click(cancelButton());
    await click(testButton(container, 0));
    if (before) await act(async () => late(json(202, RECEIPT)));
    await click(confirmButton());
    assert.deepEqual(probed(sends[1]), probed(sends[0]), 'sent again as it was');
    if (!before) await act(async () => late(json(202, RECEIPT)));
    await act(async () => resent(then()));
    await flush();
    assert.ok(dialog() === null, 'queued by the first sending: no longer awaited');
    assert.deepEqual(notices(), [testing('云')]);
    await tick(1000);
    assert.deepEqual(asked, [GET, TEST, TEST, JOB, GET], 'its job is followed, once');
    assert.deepEqual(notices(), [testing('云'), said('settings.models.probe.ok', '云')]);
    await click(testButton(container, 0));
    assert.equal(locked(), false, 'not kept: the next test is a new one');
  });
}

test('a kept test opened again whose two sendings are both rate limited is not kept: the next test is new', async () => {
  const cloud = entry({ name: '云' });
  const sends: (RequestInit | undefined)[] = [];
  let late: (response: Response) => void = () => {};
  let resent: (response: Response) => void = () => {};
  server(
    () => json(200, settings([cloud])),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (late = resolve)); // the first sending, answered after the reopening
    },
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (resent = resolve));
    },
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await fill(MAX, '0.3');
  await click(confirmButton());
  await click(cancelButton());
  await click(testButton(container, 0));
  await click(confirmButton());
  await act(async () => late(failure(429, 'rate_limited')));
  await act(async () => resent(failure(429, 'rate_limited')));
  await flush();
  assert.ok(dialog() === null, 'neither sending was handled: not sent');
  assert.deepEqual(notices(), [zh['settings.models.probe.not_sent']]);
  await click(testButton(container, 0));
  assert.equal(locked(), false, 'nothing kept: the amount can be raised');
  await fill(MAX, '0.5');
  await click(confirmButton());
  assert.notEqual(probed(sends[2]).key, probed(sends[0]).key);
  assert.equal(probed(sends[2]).body.max_cost, 0.5);
});

test('a kept test opened again whose first sending is then told it changed, sent and too small, is told so itself', async () => {
  const cloud = entry({ name: '云' });
  const sends: (RequestInit | undefined)[] = [];
  let late: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([cloud])),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (late = resolve)); // the first sending, answered after the reopening
    },
    keep(sends, () => failure(422, 'x', ['body.max_cost'])), // the latest answer, of this sending: too small
    keep(sends, () => json(202, RECEIPT)),
  );
  const container = await open();
  await click(testButton(container, 0));
  await fill(MAX, '0.3');
  await click(confirmButton());
  await click(cancelButton());
  await click(testButton(container, 0));
  await act(async () => late(failure(409, 'provider_changed')));
  await flush();
  await click(confirmButton());
  assert.deepEqual(asked, [GET, TEST, TEST], 'not read again for the first sending');
  assert.equal(locked(), false, 'that confirmation is over');
  assert.equal(fieldOf(MAX)?.error, zh['settings.models.probe.short']);
  await fill(MAX, '0.5');
  await click(confirmButton());
  assert.notEqual(probed(sends[2]).key, probed(sends[0]).key);
  assert.equal(probed(sends[2]).body.max_cost, 0.5);
});

const broken = () => new Response('{"job_id":', { status: 202, headers: { 'content-type': 'application/json' } });
const unfollowable = () => json(202, { job_id: RECEIPT.job_id }); // whole, but with no status_url to read
for (const [what, answered] of [
  ['a receipt that never came whole', [broken, () => json(202, RECEIPT), () => failure(429, 'rate_limited')]],
  ['a receipt with no status_url', [unfollowable, () => json(202, RECEIPT), () => failure(429, 'rate_limited')]],
  ['the whole receipt of another', [() => json(202, RECEIPT), unfollowable]],
] as const) {
  test(`a kept test sent again is followed by the receipt that can be read, given ${what}`, async () => {
    mock.timers.enable({ apis: ['setTimeout', 'Date'] });
    const cloud = entry({ name: '云' });
    const answers: ((response: Response) => void)[] = [];
    const asked = server(
      () => json(200, settings([cloud])),
      ...answered.map(() => () => new Promise<Response>((resolve) => answers.push(resolve))),
      () => job('succeeded'),
      () => json(200, settings([entry({ name: '云', healthy: true })])),
    );
    const container = await open();
    await click(testButton(container, 0));
    await click(confirmButton());
    for (let again = 1; again < answered.length; again += 1) {
      await click(cancelButton());
      await click(testButton(container, 0));
      await click(confirmButton());
    }
    for (const [at, answer] of answered.entries()) await act(async () => answers[at]?.(answer()));
    await flush();
    assert.ok(dialog() === null);
    await tick(1000);
    const tests = answered.map(() => TEST);
    assert.deepEqual(asked, [GET, ...tests, JOB, GET], 'followed once, by the receipt that can be read');
    assert.deepEqual(notices(), [testing('云'), said('settings.models.probe.ok', '云')]);
  });
}

test('a kept test opened again whose first sending is then told the entry is gone (404) is gone when sent again', async () => {
  const cloud = entry({ name: '云' });
  const sends: (RequestInit | undefined)[] = [];
  let late: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([cloud])),
    (init) => {
      sends.push(init);
      return new Promise<Response>((resolve) => (late = resolve)); // the first sending, answered after the reopening
    },
    keep(sends, () => failure(503, 'unavailable')), // sent once that answer came: the id is never used again
    () => json(200, settings([])),
  );
  const container = await open();
  await click(testButton(container, 0));
  await fill(MAX, '0.3');
  await click(confirmButton());
  await click(cancelButton());
  await click(testButton(container, 0));
  await act(async () => late(failure(404, 'not_found')));
  await flush();
  await click(confirmButton());
  assert.ok(dialog() === null, 'the entry is gone: nothing is awaited');
  assert.deepEqual(asked, [GET, TEST, TEST, GET], 'read again');
  assert.deepEqual(rows(container), [[zh['settings.models.empty']]]);
  assert.deepEqual(notices(), [zh['settings.models.probe.refused']]);
  assert.equal(keptProbe(ME.id, ME.workspace_id, cloud), null, 'nor kept');
});

test("changed (409), its reading taken over by a new day's that is then dropped as the clock is set back: read again for the dialog", async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  let first: (response: Response) => void = () => {};
  let second: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([entry({ name: '云' })], { daily_budget: 10, daily_spent: 1 })),
    () => failure(409, 'provider_changed'),
    () => new Promise<Response>((resolve) => (first = resolve)),
    () => new Promise<Response>((resolve) => (second = resolve)),
    () => json(200, settings([], { daily_budget: 10, daily_spent: 2 })),
  );
  const container = await open();
  const time = () => act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
  await click(testButton(container, 0));
  await click(confirmButton());
  await flush();
  assert.deepEqual(asked, [GET, TEST, GET]);
  mock.timers.setTime(MIDNIGHT + 1_000); // the clock runs past midnight before the 409's reading answers
  await time();
  await flush();
  assert.deepEqual(asked, [GET, TEST, GET, GET], 'the new day is read, taking over');
  assert.notEqual(dialog(), null, 'the dialog waits');
  mock.timers.setTime(MIDNIGHT - 5_000); // and is set back to the day shown: that reading is dropped
  await time();
  await flush();
  assert.deepEqual(asked, [GET, TEST, GET, GET, GET], 'read again for the dialog');
  assert.equal(dialog(), null, 'the model is gone: the dialog goes');
  assert.deepEqual(notices(), [zh['settings.models.probe.changed']]);
  assert.deepEqual(lines(container), ['US$2.00 / US$10.00']);
  await act(async () => second(json(200, settings([entry({ name: '云' })], { daily_budget: 10, daily_spent: 0 }))));
  await act(async () => first(json(200, settings([entry({ name: '云' })], { daily_budget: 10, daily_spent: 1 }))));
  await flush();
  assert.deepEqual(lines(container), ['US$2.00 / US$10.00'], 'the dropped and the taken over change nothing');
  assert.deepEqual(asked, [GET, TEST, GET, GET, GET]);
});

for (const outcome of ['answered', 'failed'] as const) {
  const late = () =>
    outcome === 'answered'
      ? json(200, settings([entry({ name: '本机', location: 'host' })], { daily_budget: 10, daily_spent: 0 }))
      : json(503, {});

  test(`a reading dropped as the clock is set back, ${outcome}, still ends: the reading a test wanted then is asked`, async () => {
    mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
    let answer: (response: Response) => void = () => {};
    const asked = server(
      () => json(200, settings([entry({ name: '本机', location: 'host' })], { daily_budget: 10, daily_spent: 1 })),
      () => new Promise<Response>((resolve) => (answer = resolve)),
      () => failure(404, 'not_found'),
      () => json(200, settings([], { daily_budget: 10, daily_spent: 2 })),
    );
    const container = await open();
    const time = () => act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
    mock.timers.setTime(MIDNIGHT + 1_000); // the clock runs past midnight: the new day is read
    await time();
    await flush();
    assert.deepEqual(asked, [GET, GET]);
    mock.timers.setTime(MIDNIGHT - 5_000); // and is set back to the day shown: that reading is dropped
    await time();
    await flush();
    await click(testButton(container, 0)); // refused: the settings are wanted again
    await flush();
    assert.deepEqual(asked, [GET, GET, TEST], 'the dropped reading, still on its way, is waited for');
    await act(async () => answer(late()));
    await flush();
    assert.deepEqual(asked, [GET, GET, TEST, GET], 'then the one the test wanted');
    assert.deepEqual(lines(container), ['US$2.00 / US$10.00']);
    assert.deepEqual(notices(), [zh['settings.models.probe.refused']]);
  });

  test(`the reading a test wanted, taken over by a new day's dropped as the clock is set back (${outcome}), is asked again`, async () => {
    mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
    const answers: ((response: Response) => void)[] = [];
    const later = () => new Promise<Response>((resolve) => answers.push(resolve));
    const asked = server(
      () => json(200, settings([entry({ name: '本机', location: 'host' })], { daily_budget: 10, daily_spent: 1 })),
      () => failure(404, 'not_found'),
      later,
      later,
      () => json(200, settings([], { daily_budget: 10, daily_spent: 2 })),
    );
    const container = await open();
    const time = () => act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
    await click(testButton(container, 0)); // refused: the settings are read again
    await flush();
    assert.deepEqual(asked, [GET, TEST, GET]);
    mock.timers.setTime(MIDNIGHT + 1_000); // the clock runs past midnight: the new day's reading takes over
    await time();
    await flush();
    assert.deepEqual(asked, [GET, TEST, GET, GET]);
    mock.timers.setTime(MIDNIGHT - 5_000); // and is set back to the day shown: that reading is dropped
    await time();
    await flush();
    await act(async () => answers[0]?.(json(200, settings([], { daily_budget: 10, daily_spent: 1 }))));
    await flush();
    assert.deepEqual(asked, [GET, TEST, GET, GET], 'the dropped reading, still on its way, is waited for');
    await act(async () => answers[1]?.(late()));
    await flush();
    assert.deepEqual(asked, [GET, TEST, GET, GET, GET], 'neither gave what the test wanted: asked again');
    assert.deepEqual(lines(container), ['US$2.00 / US$10.00']);
    assert.deepEqual(notices(), [zh['settings.models.probe.refused']]);
  });
}

test("changed (409), its reading taken over by a new day's that answers once the clock is set back, before the page looks: read again for the dialog", async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  let first: (response: Response) => void = () => {};
  let second: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([entry({ name: '云' })], { daily_budget: 10, daily_spent: 1 })),
    () => failure(409, 'provider_changed'),
    () => new Promise<Response>((resolve) => (first = resolve)),
    () => new Promise<Response>((resolve) => (second = resolve)),
    () => json(200, settings([], { daily_budget: 10, daily_spent: 2 })),
  );
  const container = await open();
  const time = () => act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
  await click(testButton(container, 0));
  await click(confirmButton());
  await flush();
  mock.timers.setTime(MIDNIGHT + 1_000); // the clock runs past midnight before the 409's reading answers
  await time();
  await flush();
  assert.deepEqual(asked, [GET, TEST, GET, GET], 'the new day is read, taking over');
  mock.timers.setTime(MIDNIGHT - 5_000); // set back to the day shown; the page has not looked since
  await act(async () => second(json(200, settings([entry({ name: '云' })], { daily_budget: 10, daily_spent: 0 }))));
  await flush();
  assert.deepEqual(asked, [GET, TEST, GET, GET], 'an answer no longer wanted gives the dialog nothing');
  assert.notEqual(dialog(), null, 'it waits, as a test does, for the reading still on its way');
  await time(); // the page looks: the new day's reading has ended, nothing is dropped or read for it
  await flush();
  assert.deepEqual(asked, [GET, TEST, GET, GET]);
  assert.notEqual(dialog(), null);
  await act(async () => first(json(200, settings([entry({ name: '云' })], { daily_budget: 10, daily_spent: 1 }))));
  await flush();
  assert.deepEqual(asked, [GET, TEST, GET, GET, GET], 'that one taken over: read again for the dialog');
  assert.equal(dialog(), null, 'the model is gone: the dialog goes');
  assert.deepEqual(notices(), [zh['settings.models.probe.changed']]);
  assert.deepEqual(lines(container), ['US$2.00 / US$10.00']);
  await time();
  await flush();
  assert.deepEqual(asked, [GET, TEST, GET, GET, GET]);
  assert.deepEqual(lines(container), ['US$2.00 / US$10.00']);
});

for (const outcome of ['answered', 'failed'] as const)
  test(`the reading a test wanted, taken over by a new day's that is ${outcome} once the clock is set back, before the page looks, is asked again`, async () => {
    mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
    const answers: ((response: Response) => void)[] = [];
    const later = () => new Promise<Response>((resolve) => answers.push(resolve));
    const host = entry({ name: '本机', location: 'host' });
    const asked = server(
      () => json(200, settings([host], { daily_budget: 10, daily_spent: 1 })),
      () => failure(404, 'not_found'),
      later,
      later,
      () => json(200, settings([], { daily_budget: 10, daily_spent: 2 })),
    );
    const container = await open();
    const time = () => act(async () => document.dispatchEvent(new dom.window.Event('visibilitychange')));
    await click(testButton(container, 0)); // refused: the settings are read again
    await flush();
    mock.timers.setTime(MIDNIGHT + 1_000); // the clock runs past midnight: the new day's reading takes over
    await time();
    await flush();
    assert.deepEqual(asked, [GET, TEST, GET, GET]);
    mock.timers.setTime(MIDNIGHT - 5_000); // set back to the day shown; the page has not looked since
    await act(async () => answers[0]?.(json(200, settings([host], { daily_budget: 10, daily_spent: 1 }))));
    await act(async () =>
      answers[1]?.(
        outcome === 'answered' ? json(200, settings([host], { daily_budget: 10, daily_spent: 0 })) : json(503, {}),
      ),
    );
    await flush();
    assert.deepEqual(asked, [GET, TEST, GET, GET, GET], 'neither gave what the test wanted: asked again');
    assert.deepEqual(rows(container).length, 1, 'the placeholder row: the model deleted is gone');
    assert.notEqual(rows(container)[0]?.[0], '本机');
    assert.deepEqual(lines(container), ['US$2.00 / US$10.00']);
    assert.deepEqual(notices(), [zh['settings.models.probe.refused']], 'the new day not wanted: nothing said');
  });

test("changed (409) on the new day: its reading is not taken over by the new day's, and decides the dialog", async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: MIDNIGHT - 10_000 });
  let first: (response: Response) => void = () => {};
  const asked = server(
    () => json(200, settings([entry({ name: '云' })])),
    () => json(503, {}),
    () => failure(409, 'provider_changed'),
    () => new Promise<Response>((resolve) => (first = resolve)),
  );
  const container = await open();
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(notices(), [zh['auth.unavailable']], 'the new day not read: said once');
  await click(testButton(container, 0));
  await click(confirmButton());
  await act(async () => mock.timers.tick(15_000));
  await flush();
  assert.deepEqual(asked, [GET, GET, TEST, GET], "the 409's reading is of this day: waited for");
  assert.notEqual(dialog(), null, 'the dialog waits for it');
  await act(async () => first(json(200, settings([], { daily_budget: 10, daily_spent: 1 }))));
  await flush();
  assert.equal(dialog(), null);
  assert.deepEqual(notices(), [zh['auth.unavailable'], zh['settings.models.probe.changed']]);
  assert.deepEqual(lines(container), ['US$1.00 / US$10.00'], 'the day it read is shown');
});
