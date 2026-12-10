import { appearanceRead, dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { afterEach, mock, test } from 'node:test';
import { act } from 'react';
import { createRoot, type Root as ReactRoot } from 'react-dom/client';
import { catalogs, type Locale } from './i18n.ts';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';
import { navigate } from './router.ts';

// Settings → Access tokens (T015, w18-settings) against a stubbed API: what each operation is asked, and what the
// page shows of each answer. The end-to-end run against the real server is slice 3's. (Not tokens.test.tsx: beside
// tokens.test.ts, the type check would read only one of the two.)
const { document } = dom.window;
const original = globalThis.fetch;
const mounted: ReactRoot[] = [];
afterEach(async () => {
  mock.timers.reset();
  globalThis.fetch = original;
  Reflect.deleteProperty(dom.window.navigator, 'clipboard');
  await act(async () => {
    for (const root of mounted.splice(0)) root.unmount();
  });
  document.body.replaceChildren();
});
const zh = catalogs['zh-CN'];
const en = catalogs.en;
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const DAY = 86_400_000;
const at = (offset: number) => new Date(Date.now() + offset).toISOString();
const TOKEN = { id: '00000000-0000-4000-8000-000000000001', name: 'mcp', scopes: ['ingest:write', 'search:read'] };
const ACTIVE = { ...TOKEN, expires_at: at(30 * DAY), revoked: false };
const REVOKED = {
  id: '00000000-0000-4000-8000-000000000002',
  name: '旧扩展',
  scopes: ['ingest:write'],
  expires_at: at(9 * DAY),
  revoked: true,
};
const EXPIRED = {
  id: '00000000-0000-4000-8000-000000000003',
  name: 'cli',
  scopes: ['resource:read'],
  expires_at: at(-DAY),
  revoked: false,
};
const LISTED = [ACTIVE, REVOKED, EXPIRED];
const THIS_ONE = '00000000-0000-4000-8000-00000000000a';
const OTHER = '00000000-0000-4000-8000-00000000000b';
/** The signed-in devices as listSessions gives them, their times from now (whole units, ten minutes to spare). */
const devices = () => [
  {
    id: THIS_ONE,
    current: true,
    client: 'Firefox · Linux',
    created_at: at(-DAY),
    last_seen_at: at(-(30 * 60_000 + 10_000)),
    expires_at: at(DAY),
  },
  {
    id: OTHER,
    current: false,
    client: 'Safari · iOS',
    created_at: at(-DAY),
    last_seen_at: at(-(3 * 3_600_000 + 600_000)),
    expires_at: at(DAY),
  },
];
/** TokenRequest's scopes, in the contract's order (contracts/openapi.json, generated from openapi.yaml). */
const CONTRACT_SCOPES = (
  JSON.parse(readFileSync(new URL('../../../../contracts/openapi.json', import.meta.url), 'utf8')) as {
    components: { schemas: { TokenRequest: { properties: { scopes: { items: { enum: string[] } } } } } };
  }
).components.schemas.TokenRequest.properties.scopes.items.enum;

type Answer = (body: unknown, init?: RequestInit) => Response | Promise<Response>;
/**
 * Answers currentUser and the appearance's read (nothing saved), then each request by its method and path; `asked`
 * records each with its body.
 */
function server(routes: Record<string, Answer | Answer[]>, locale: Locale = 'zh-CN') {
  const asked: { call: string; body: unknown }[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (url.endsWith('/auth/me')) return json(200, { username: 'lin', csrf_token: 't', locale });
    if (appearanceRead(url, init)) return json(200, {});
    const call = `${init?.method ?? 'GET'} ${url}`;
    const body = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined;
    asked.push({ call, body });
    const route = routes[call];
    const answer = Array.isArray(route) ? route.shift() : route;
    if (!answer) throw new Error(`unexpected ${call}`);
    return answer(body, init);
  }) as typeof fetch;
  return asked;
}
type Token = (typeof LISTED)[number];
const listing = (tokens = LISTED, signedIn = devices()) => ({
  'GET /api/v1/tokens': () => json(200, { items: tokens }),
  'GET /api/v1/auth/sessions': () => json(200, { items: signedIn }),
});

async function open(path = '/settings/tokens', locale: Locale = 'zh-CN') {
  dom.window.history.replaceState(null, '', path);
  const container = document.body.appendChild(document.createElement('div'));
  const root = createRoot(container);
  mounted.push(root);
  await act(async () =>
    root.render(
      <Providers locale={locale}>
        <Root />
      </Providers>,
    ),
  );
  return container;
}
const click = (element: Element | null | undefined) =>
  act(async () => {
    assert.ok(element, 'nothing to click');
    (element as HTMLElement).click();
  });
const button = (name: string) =>
  [...document.querySelectorAll('button')].find((each) => each.textContent === name && !each.closest('[inert]'));
const dialog = () => document.querySelector('[role="dialog"]');
const notices = () => [...document.querySelectorAll('.toast')].map((each) => each.textContent);
const rows = (panel: number): Element[] => [
  ...([...document.querySelectorAll('.panel')][panel]?.querySelectorAll('tbody tr') ?? []),
];
/** The texts of a row's cells; the row must be there. */
const cells = (row: Element | undefined) => {
  assert.ok(row, 'no such row');
  return [...row.querySelectorAll('td')].map((cell) => cell.textContent);
};
const type = (input: HTMLInputElement, value: string) =>
  act(async () => {
    const set = Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, 'value')?.set;
    set?.call(input, value);
    input.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
  });
const check = (scope: string, on: boolean) =>
  act(async () => {
    const box = [...document.querySelectorAll<HTMLInputElement>('.checks input')].find(
      (each) => each.parentElement?.textContent === scope,
    );
    assert.ok(box, scope);
    if (box.checked !== on) box.click();
  });
const submit = () => click(dialog()?.querySelector('button[type="submit"]'));
const settle = () => act(() => new Promise((done) => setTimeout(done, 0)));
const make = async (name: string) => {
  await click(button(zh['settings.tokens.create']));
  await type(dialog()?.querySelector('input:not([type="checkbox"])') as HTMLInputElement, name);
  await submit();
};
/** A yes whose body breaks on the way: what was asked was done (a token made: its secret never came). */
const brokenBody = (status: number) => () =>
  new Response(new ReadableStream({ start: (stream) => stream.error(new TypeError('the connection broke')) }), {
    status,
    headers: { 'content-type': 'application/json' },
  });
/** No answer until the request is given up; then it fails as fetch fails then. */
const noAnswer: Answer = (_body, init) =>
  new Promise((_answer, fail) =>
    init?.signal?.addEventListener('abort', () => fail(new DOMException('given up', 'AbortError'))),
  );
/** A yes whose body never ends until the request is given up. */
const hangingBody =
  (status: number): Answer =>
  (_body, init) =>
    new Response(
      new ReadableStream({
        start: (stream) =>
          init?.signal?.addEventListener('abort', () => stream.error(new DOMException('given up', 'AbortError'))),
      }),
      { status, headers: { 'content-type': 'application/json' } },
    );
const REVOKE_TEXT = zh['settings.tokens.revoke'];

test('the section lists the tokens, revoked and expired ones too, and the signed-in devices', async () => {
  const asked = server(listing());
  const container = await open();
  assert.deepEqual(asked.map((each) => each.call).sort(), ['GET /api/v1/auth/sessions', 'GET /api/v1/tokens']);
  const current = container.querySelector('.subnav [aria-current="page"]');
  assert.equal(current?.textContent, zh['settings.section.tokens']);
  const date = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium' });
  assert.deepEqual(rows(0).map(cells), [
    ['mcp', 'ingest:writesearch:read', date.format(Date.parse(ACTIVE.expires_at)), zh['settings.tokens.revoke']],
    ['旧扩展', 'ingest:write', date.format(Date.parse(REVOKED.expires_at)), zh['settings.tokens.revoked']],
    // expired by this device's clock, which may run ahead of the server's: it can still be revoked
    ['cli', 'resource:read', date.format(Date.parse(EXPIRED.expires_at)), zh['settings.tokens.expired'] + REVOKE_TEXT],
  ]);
  assert.equal(rows(0)[2]?.querySelector('button')?.disabled, false, 'an expired token can still be revoked');
  const words = new Intl.RelativeTimeFormat('zh-CN', { numeric: 'auto' });
  assert.deepEqual(rows(1).map(cells), [
    [`Firefox · Linux${zh['settings.devices.current']}`, words.format(-30, 'minute'), ''],
    ['Safari · iOS', words.format(-3, 'hour'), zh['settings.devices.sign_out']],
  ]);
  assert.equal(container.querySelector('.panel__foot')?.textContent, zh['settings.tokens.note']);
});

test('no token yet says so; a list that cannot be read is a notice', async () => {
  server({ 'GET /api/v1/tokens': () => json(200, { items: [] }), 'GET /api/v1/auth/sessions': () => json(500, {}) });
  await open();
  assert.deepEqual(rows(0).map(cells), [[zh['settings.tokens.none']]]);
  assert.deepEqual(rows(1).map(cells), []);
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
});

test('dates and times follow the interface language', async () => {
  server(listing(), 'en');
  await open('/settings/tokens', 'en');
  const date = new Intl.DateTimeFormat('en', { dateStyle: 'medium' });
  assert.equal(cells(rows(0)[0])[2], date.format(Date.parse(ACTIVE.expires_at)));
  assert.equal(cells(rows(1)[1])[1], new Intl.RelativeTimeFormat('en', { numeric: 'auto' }).format(-3, 'hour'));
  assert.equal(document.querySelector('.panel__bar h2')?.textContent, en['settings.section.tokens']);
});

test('a token is made with a name, its scopes and how long it is valid, and its secret is shown once', async () => {
  const made = {
    ...TOKEN,
    name: 'agent',
    scopes: ['resource:read', 'jobs:read'],
    expires_at: at(30 * DAY),
    revoked: false,
  };
  const asked = server({
    ...listing([]),
    'POST /api/v1/tokens': () => json(201, { token: 'zct_secret', info: made }),
  });
  await open();
  await click(button(zh['settings.tokens.create']));
  assert.equal(dialog()?.querySelector('h2')?.textContent, zh['settings.tokens.dialog_title']);
  const checked = [...document.querySelectorAll<HTMLInputElement>('.checks input')].filter((each) => each.checked);
  assert.deepEqual(
    checked.map((each) => each.parentElement?.textContent),
    ['ingest:write', 'resource:read', 'search:read'],
  );
  assert.deepEqual(
    [...document.querySelectorAll('.checks label')].map((each) => each.textContent),
    CONTRACT_SCOPES,
    "each of the contract's scopes, in its order",
  );
  await submit(); // no name
  assert.equal(dialog()?.querySelector('.field__error')?.textContent, zh['settings.tokens.need_name']);
  await type(dialog()?.querySelector('input:not([type="checkbox"])') as HTMLInputElement, '  agent  ');
  for (const scope of ['ingest:write', 'resource:read', 'search:read']) await check(scope, false);
  await submit(); // no scope
  assert.equal(dialog()?.querySelector('.field__error')?.textContent, zh['settings.tokens.need_scope']);
  assert.equal(asked.filter((each) => each.call.startsWith('POST')).length, 0, 'nothing sent before both are there');
  await check('jobs:read', true);
  await check('resource:read', true);
  await act(async () => {
    const select = dialog()?.querySelector('select') as HTMLSelectElement;
    select.value = '30';
    select.dispatchEvent(new dom.window.Event('change', { bubbles: true }));
  });
  const before = Date.now();
  await submit();
  const sent = asked.find((each) => each.call === 'POST /api/v1/tokens')?.body as Record<string, unknown>;
  assert.equal(sent.name, 'agent');
  assert.deepEqual(sent.scopes, ['resource:read', 'jobs:read']); // in the contract's order
  const expires = Date.parse(String(sent.expires_at));
  assert.ok(expires >= before + 30 * DAY && expires <= Date.now() + 30 * DAY, String(sent.expires_at));
  assert.equal(dialog()?.querySelector('h2')?.textContent, zh['settings.tokens.created']);
  assert.equal(dialog()?.querySelector('.token')?.textContent, 'zct_secret');
  assert.equal(dialog()?.querySelector('.muted')?.textContent, zh['settings.tokens.shown_once']);
  assert.deepEqual(
    rows(0).map((row) => cells(row)[0]),
    ['agent'],
  );
  await click(button(zh['settings.tokens.saved']));
  assert.ok(dialog() === null, 'closed once saved'); // not assert.equal: a failing one prints the whole DOM
  assert.ok(!document.body.textContent?.includes('zct_secret'), 'shown once: gone once closed');
});

test('copying the secret closes it; where the clipboard is refused, the dialog says so and the secret stays', async () => {
  const made = { ...TOKEN, expires_at: at(90 * DAY), revoked: false };
  server({
    ...listing([]),
    'POST /api/v1/tokens': [
      () => json(201, { token: 'zct_one', info: made }),
      () => json(201, { token: 'zct_two', info: { ...made, id: '00000000-0000-4000-8000-000000000009' } }),
    ],
  });
  await open();
  const copied: string[] = [];
  Object.defineProperty(dom.window.navigator, 'clipboard', {
    configurable: true,
    value: { writeText: async (value: string) => void copied.push(value) },
  });
  await make('mcp');
  await click(button(zh['settings.tokens.copy']));
  assert.deepEqual(copied, ['zct_one']);
  assert.ok(dialog() === null, 'closed once copied');
  Object.defineProperty(dom.window.navigator, 'clipboard', {
    configurable: true,
    value: { writeText: () => Promise.reject(new Error('NotAllowedError')) },
  });
  await make('mcp');
  assert.equal(dialog()?.querySelector('[role="alert"]')?.textContent, '', 'nothing to say before copying');
  await click(button(zh['settings.tokens.copy']));
  assert.equal(dialog()?.querySelector('.token')?.textContent, 'zct_two');
  // In the dialog: while it is open the rest of the page, the notices with it, is inert.
  assert.equal(dialog()?.querySelector('[role="alert"]')?.textContent, zh['common.clipboard_blocked']);
  assert.deepEqual(notices(), []);
});

test("a copy that ends after its secret was closed leaves the next token's secret open", async () => {
  const made = { ...TOKEN, expires_at: at(90 * DAY), revoked: false };
  server({
    ...listing([]),
    'POST /api/v1/tokens': [
      () => json(201, { token: 'zct_one', info: made }),
      () => json(201, { token: 'zct_two', info: { ...made, id: '00000000-0000-4000-8000-000000000009' } }),
    ],
  });
  await open();
  let copiedLate = () => {};
  Object.defineProperty(dom.window.navigator, 'clipboard', {
    configurable: true,
    value: {
      writeText: () =>
        new Promise<void>((done) => {
          copiedLate = done;
        }),
    },
  });
  await make('mcp');
  await click(button(zh['settings.tokens.copy'])); // still copying
  await click(button(zh['settings.tokens.saved']));
  await make('mcp');
  copiedLate();
  await settle();
  assert.equal(dialog()?.querySelector('.token')?.textContent, 'zct_two');
});

test('a creation given up after its wait keeps the form when no answer came, and closes it when a yes came', async (t) => {
  const asked = server({
    ...listing([]),
    'GET /api/v1/tokens': [
      () => json(200, { items: [] }),
      () => json(200, { items: [] }),
      () => json(200, { items: [ACTIVE] }),
    ],
    'POST /api/v1/tokens': [noAnswer, hangingBody(201)],
  });
  await open();
  await click(button(zh['settings.tokens.create']));
  await type(dialog()?.querySelector('input:not([type="checkbox"])') as HTMLInputElement, 'mcp');
  t.mock.timers.enable({ apis: ['setTimeout'] });
  await submit();
  await act(async () => t.mock.timers.tick(29_999));
  assert.equal(button(zh['settings.tokens.submit'])?.disabled, true, 'still waiting');
  await act(async () => t.mock.timers.tick(1));
  t.mock.timers.reset();
  await settle();
  assert.equal(dialog()?.querySelector('.form__error')?.textContent, zh['auth.unavailable']);
  assert.equal(button(zh['settings.tokens.submit'])?.disabled, false, 'it can be sent again');
  t.mock.timers.enable({ apis: ['setTimeout'] });
  await submit();
  await act(async () => t.mock.timers.tick(30_000));
  t.mock.timers.reset();
  await settle();
  assert.ok(dialog() === null, 'a yes came: closed, not asked for twice');
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
  assert.equal(asked.filter((each) => each.call === 'GET /api/v1/tokens').length, 3, 'read again after each');
  assert.deepEqual(
    rows(0).map((row) => cells(row)[0]),
    ['mcp'],
  );
});

test('a token that cannot be made says so in the dialog, which stays with what was filled in', async () => {
  server({ ...listing([]), 'POST /api/v1/tokens': () => json(500, { error: { code: 'internal' } }) });
  await open();
  await click(button(zh['settings.tokens.create']));
  await type(dialog()?.querySelector('input:not([type="checkbox"])') as HTMLInputElement, 'mcp');
  await submit();
  assert.equal(dialog()?.querySelector('.form__error')?.textContent, zh['auth.unavailable']);
  assert.equal((dialog()?.querySelector('input:not([type="checkbox"])') as HTMLInputElement).value, 'mcp');
  assert.equal(button(zh['settings.tokens.submit'])?.disabled, false, 'it can be sent again');
  assert.deepEqual(rows(0).map(cells), [[zh['settings.tokens.none']]]);
});

test('a token made whose secret never came closes the form and is listed again, to be revoked', async () => {
  const lost = { ...TOKEN, name: 'lost', expires_at: at(90 * DAY), revoked: false };
  const asked = server({
    'GET /api/v1/tokens': [() => json(200, { items: [] }), () => json(200, { items: [lost] })],
    'GET /api/v1/auth/sessions': () => json(200, { items: devices() }),
    'POST /api/v1/tokens': brokenBody(201),
  });
  await open();
  await make('lost');
  await settle();
  assert.ok(dialog() === null, 'the form is closed: the same token is not asked for twice');
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
  assert.deepEqual(
    asked.map((each) => each.call).filter((call) => call.includes('/tokens')),
    ['GET /api/v1/tokens', 'POST /api/v1/tokens', 'GET /api/v1/tokens'],
  );
  assert.deepEqual(rows(0).map(cells), [
    ['lost', 'ingest:writesearch:read', cells(rows(0)[0])[2], zh['settings.tokens.revoke']],
  ]);
});

test('a creation that got no answer at all keeps the form, and the listing is read again in case it was made', async () => {
  const maybe = { ...TOKEN, name: 'maybe', expires_at: at(90 * DAY), revoked: false };
  const asked = server({
    'GET /api/v1/tokens': [() => json(200, { items: [] }), () => json(200, { items: [maybe] })],
    'GET /api/v1/auth/sessions': () => json(200, { items: devices() }),
    'POST /api/v1/tokens': () => {
      throw new TypeError('the network is down');
    },
  });
  await open();
  await make('maybe');
  await settle();
  assert.equal(dialog()?.querySelector('.form__error')?.textContent, zh['auth.unavailable']);
  assert.equal(button(zh['settings.tokens.submit'])?.disabled, false, 'it can be sent again');
  assert.equal(asked.filter((each) => each.call === 'GET /api/v1/tokens').length, 2);
  await click(button(zh['common.cancel']));
  assert.deepEqual(
    rows(0).map((row) => cells(row)[0]),
    ['maybe'],
  );
});

test('a listing that comes after a token was made keeps that token, once, and it can be revoked', async () => {
  let release = () => {};
  const late = new Promise<void>((done) => {
    release = done;
  });
  const made = {
    ...TOKEN,
    id: '00000000-0000-4000-8000-000000000009',
    name: 'agent',
    expires_at: at(90 * DAY),
    revoked: false,
  };
  server({
    // read before the token was made, answered after
    'GET /api/v1/tokens': async () => {
      await late;
      return json(200, { items: [ACTIVE] });
    },
    'GET /api/v1/auth/sessions': () => json(200, { items: devices() }),
    'POST /api/v1/tokens': () => json(201, { token: 'zct_new', info: made }),
    [`DELETE /api/v1/tokens/${made.id}`]: () => json(200, { ok: true }),
  });
  await open();
  assert.equal(rows(0).length, 0, 'the listing has not come');
  await make('agent');
  await click(button(zh['settings.tokens.saved']));
  release();
  await settle();
  assert.deepEqual(
    rows(0).map((row) => cells(row)[0]),
    ['mcp', 'agent'],
  );
  await click(rows(0)[1]?.querySelector('button'));
  await click(dialog()?.querySelector('.btn--danger'));
  assert.equal(cells(rows(0)[1])[3], zh['settings.tokens.revoked']);
});

test('a token a listing already shows when its creation is answered is listed once', async () => {
  const made = { ...ACTIVE, id: '00000000-0000-4000-8000-00000000000d', name: 'agent', expires_at: at(90 * DAY) };
  let listed = () => {};
  let answered = () => {};
  server({
    // read after the token was made, answered before its creation was
    'GET /api/v1/tokens': () =>
      new Promise<Response>((done) => {
        listed = () => done(json(200, { items: [ACTIVE, made] }));
      }),
    'GET /api/v1/auth/sessions': () => json(200, { items: devices() }),
    'POST /api/v1/tokens': () =>
      new Promise<Response>((done) => {
        answered = () => done(json(201, { token: 'zct_new', info: made }));
      }),
  });
  await open();
  await make('agent');
  listed();
  await settle();
  answered();
  await settle();
  await click(button(zh['settings.tokens.saved']));
  assert.deepEqual(
    rows(0).map((row) => cells(row)[0]),
    ['mcp', 'agent'],
  );
});

test('a token a listing already shows revoked when its creation is answered stays revoked', async () => {
  const made = { ...ACTIVE, id: '00000000-0000-4000-8000-00000000000e', name: 'agent', expires_at: at(90 * DAY) };
  let listed = () => {};
  let answered = () => {};
  server({
    // read after the token was made and revoked from another session, answered before its creation was
    'GET /api/v1/tokens': () =>
      new Promise<Response>((done) => {
        listed = () => done(json(200, { items: [ACTIVE, { ...made, revoked: true }] }));
      }),
    'GET /api/v1/auth/sessions': () => json(200, { items: devices() }),
    'POST /api/v1/tokens': () =>
      new Promise<Response>((done) => {
        answered = () => done(json(201, { token: 'zct_new', info: made }));
      }),
  });
  await open();
  await make('agent');
  listed();
  await settle();
  answered();
  await settle();
  await click(button(zh['settings.tokens.saved']));
  assert.deepEqual(
    rows(0).map((row) => cells(row)[0]),
    ['mcp', 'agent'],
  );
  assert.equal(cells(rows(0)[1])[3], zh['settings.tokens.revoked']);
});

test('expiry and how long ago are worked out again while the section is open, and at once when it is shown again', async () => {
  mock.timers.enable({ apis: ['setInterval', 'Date'], now: Date.now() });
  const soon = { ...ACTIVE, expires_at: at(10_000) };
  server(listing([soon]));
  await open();
  const words = new Intl.RelativeTimeFormat('zh-CN', { numeric: 'auto' });
  assert.equal(cells(rows(0)[0])[3], zh['settings.tokens.revoke']);
  assert.equal(cells(rows(1)[1])[1], words.format(-3, 'hour'));
  await act(async () => mock.timers.tick(15_000));
  assert.equal(cells(rows(0)[0])[3], zh['settings.tokens.expired'] + REVOKE_TEXT, 'expired while the section was open');
  await act(async () => {
    mock.timers.setTime(Date.now() + 3_600_000); // an hour away, no tick meanwhile
    document.dispatchEvent(new dom.window.Event('visibilitychange'));
  });
  assert.equal(cells(rows(1)[1])[1], words.format(-4, 'hour'), 'worked out again once shown');
});

test('a token is revoked only once confirmed, and then shows as revoked', async () => {
  const asked = server({ ...listing(), [`DELETE /api/v1/tokens/${TOKEN.id}`]: () => json(200, { ok: true }) });
  await open();
  await click(button(zh['settings.tokens.revoke']));
  assert.equal(dialog()?.querySelector('h2')?.textContent, zh['settings.tokens.revoke_title']);
  assert.ok(dialog()?.textContent?.includes(zh['settings.tokens.revoke_note']));
  await click(button(zh['common.cancel']));
  assert.equal(asked.filter((each) => each.call.startsWith('DELETE')).length, 0);
  await click(button(zh['settings.tokens.revoke']));
  await click(dialog()?.querySelector('.btn--danger'));
  assert.deepEqual(
    asked.filter((each) => each.call.startsWith('DELETE')).map((each) => each.call),
    [`DELETE /api/v1/tokens/${TOKEN.id}`],
  );
  assert.equal(cells(rows(0)[0])[3], zh['settings.tokens.revoked']);
});

test('a revocation or sign-out whose yes lost its body is done', async () => {
  const asked = server({
    ...listing([ACTIVE]),
    [`DELETE /api/v1/tokens/${TOKEN.id}`]: brokenBody(200),
    [`DELETE /api/v1/auth/sessions/${OTHER}`]: brokenBody(200),
  });
  await open();
  await click(button(zh['settings.tokens.revoke']));
  await click(dialog()?.querySelector('.btn--danger'));
  assert.equal(cells(rows(0)[0])[3], zh['settings.tokens.revoked']);
  await click(button(zh['settings.devices.sign_out']));
  assert.deepEqual(
    rows(1).map((row) => cells(row)[0]),
    [`Firefox · Linux${zh['settings.devices.current']}`],
  );
  assert.deepEqual(notices(), [zh['settings.devices.signed_out']]);
  assert.equal(asked.filter((each) => each.call.startsWith('GET')).length, 2, 'nothing read again after a yes');
});

test('a revocation or sign-out answered 404 has the list read again', async () => {
  const asked = server({
    'GET /api/v1/tokens': [
      () => json(200, { items: [ACTIVE] }),
      () => json(200, { items: [{ ...ACTIVE, revoked: true }] }),
    ],
    'GET /api/v1/auth/sessions': [
      () => json(200, { items: devices() }),
      () => json(200, { items: devices().slice(0, 1) }),
    ],
    [`DELETE /api/v1/tokens/${TOKEN.id}`]: () => json(404, { error: { code: 'not_found' } }),
    [`DELETE /api/v1/auth/sessions/${OTHER}`]: () => json(404, { error: { code: 'not_found' } }),
  });
  await open();
  await click(button(zh['settings.tokens.revoke']));
  await click(dialog()?.querySelector('.btn--danger'));
  await settle();
  assert.equal(cells(rows(0)[0])[3], zh['settings.tokens.revoked'], 'as the server lists it now');
  await click(button(zh['settings.devices.sign_out']));
  await settle();
  assert.deepEqual(
    rows(1).map((row) => cells(row)[0]),
    [`Firefox · Linux${zh['settings.devices.current']}`],
  );
  assert.equal(asked.filter((each) => each.call.startsWith('GET')).length, 4);
});

test('a revocation or sign-out with no whole answer within its wait: a yes is done, none has the list read again', async (t) => {
  const asked = server({
    ...listing([ACTIVE]),
    'GET /api/v1/auth/sessions': [() => json(200, { items: devices() }), () => json(200, { items: devices() })],
    [`DELETE /api/v1/tokens/${TOKEN.id}`]: hangingBody(200),
    [`DELETE /api/v1/auth/sessions/${OTHER}`]: noAnswer,
  });
  await open();
  t.mock.timers.enable({ apis: ['setTimeout'] });
  await click(button(zh['settings.tokens.revoke']));
  await click(dialog()?.querySelector('.btn--danger'));
  await act(async () => t.mock.timers.tick(30_000));
  t.mock.timers.reset();
  await settle();
  assert.equal(cells(rows(0)[0])[3], zh['settings.tokens.revoked'], 'its yes had come');
  t.mock.timers.enable({ apis: ['setTimeout'] });
  await click(button(zh['settings.devices.sign_out']));
  assert.equal(button(zh['settings.devices.sign_out'])?.disabled, true, 'on its way');
  await act(async () => t.mock.timers.tick(30_000));
  t.mock.timers.reset();
  await settle();
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
  assert.equal(asked.filter((each) => each.call === 'GET /api/v1/auth/sessions').length, 2, 'read again');
  assert.equal(button(zh['settings.devices.sign_out'])?.disabled, false, 'it can be asked again');
});

test('a listing with no answer within its wait is given up and says so', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  server({ ...listing([]), 'GET /api/v1/auth/sessions': noAnswer });
  await open();
  await act(async () => t.mock.timers.tick(30_000));
  t.mock.timers.reset();
  await settle();
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
});

test('a device listing that comes after another device was signed out does not bring that one back', async () => {
  const third = { ...devices()[1], id: '00000000-0000-4000-8000-00000000000c', client: 'Chrome · Windows' };
  let late = () => {};
  server({
    ...listing([]),
    'GET /api/v1/auth/sessions': [
      () => json(200, { items: [...devices(), third] }),
      // read again after the 404 below, answered once the other device is signed out: it was read before that
      () =>
        new Promise<Response>((done) => {
          late = () => done(json(200, { items: devices() }));
        }),
    ],
    [`DELETE /api/v1/auth/sessions/${third.id}`]: () => json(404, { error: { code: 'not_found' } }),
    [`DELETE /api/v1/auth/sessions/${OTHER}`]: () => json(200, { ok: true }),
  });
  await open();
  await click(rows(1)[2]?.querySelector('button')); // already gone: 404, read again
  await click(rows(1)[1]?.querySelector('button'));
  late();
  await settle();
  assert.deepEqual(
    rows(1).map((row) => cells(row)[0]),
    [`Firefox · Linux${zh['settings.devices.current']}`],
  );
});

test('a token made after its section closed is not shown, there or later: it is listed, to be revoked', async () => {
  let answer = () => {};
  let made = false;
  const info = { ...TOKEN, name: 'away', expires_at: at(90 * DAY), revoked: false };
  server({
    'GET /api/v1/tokens': () => json(200, { items: made ? [info] : [] }),
    'GET /api/v1/auth/sessions': () => json(200, { items: devices() }),
    'POST /api/v1/tokens': () =>
      new Promise<Response>((done) => {
        answer = () => {
          made = true;
          done(json(201, { token: 'zct_away', info }));
        };
      }),
  });
  await open();
  await make('away');
  await act(async () => navigate('/settings')); // back, while it is on its way
  answer();
  await settle();
  await act(async () => navigate('/settings/tokens'));
  await settle();
  assert.ok(dialog() === null, 'not shown: this page cannot tell it is still the account that asked');
  assert.ok(!document.body.textContent?.includes('zct_away'));
  assert.deepEqual(
    rows(0).map((row) => cells(row)[0]),
    ['away'],
  );
});

test('answers that come after their section closed and another opened have the open one read its lists again', async () => {
  const answers: (() => void)[] = [];
  let made = false;
  let revoked = false;
  let signedOut = false;
  const info = {
    ...TOKEN,
    id: '00000000-0000-4000-8000-000000000009',
    name: 'back',
    expires_at: at(90 * DAY),
    revoked: false,
  };
  const later = (then: () => Response) => () =>
    new Promise<Response>((done) => {
      answers.push(() => done(then()));
    });
  server({
    'GET /api/v1/tokens': () => json(200, { items: [{ ...ACTIVE, revoked }, ...(made ? [info] : [])] }), // each as things stand then
    'GET /api/v1/auth/sessions': () => json(200, { items: signedOut ? devices().slice(0, 1) : devices() }),
    'POST /api/v1/tokens': later(() => {
      made = true;
      return json(201, { token: 'zct_back', info });
    }),
    [`DELETE /api/v1/tokens/${TOKEN.id}`]: later(() => {
      revoked = true;
      return json(200, { ok: true });
    }),
    [`DELETE /api/v1/auth/sessions/${OTHER}`]: later(() => {
      signedOut = true;
      return json(200, { ok: true });
    }),
  });
  await open();
  await click(button(zh['settings.tokens.revoke']));
  await click(dialog()?.querySelector('.btn--danger'));
  await click(button(zh['settings.devices.sign_out']));
  await make('back');
  await act(async () => navigate('/settings'));
  await act(async () => navigate('/settings/tokens'));
  await settle();
  assert.deepEqual(rows(0).map(cells), [['mcp', 'ingest:writesearch:read', cells(rows(0)[0])[2], REVOKE_TEXT]]);
  for (const answer of answers.splice(0)) answer();
  await settle();
  assert.ok(dialog() === null, 'the secret is not shown outside the section that asked');
  assert.deepEqual(rows(0).map(cells), [
    ['mcp', 'ingest:writesearch:read', cells(rows(0)[0])[2], zh['settings.tokens.revoked']],
    ['back', 'ingest:writesearch:read', cells(rows(0)[1])[2], REVOKE_TEXT],
  ]);
  assert.deepEqual(
    rows(1).map((row) => cells(row)[0]),
    [`Firefox · Linux${zh['settings.devices.current']}`],
  );
});

test('leaving the page closes the secret, and answers to what was sent before are not shown when it comes back', async () => {
  let answer = () => {};
  const made: Token[] = [];
  const first = { ...ACTIVE, name: 'first' };
  const info = {
    ...TOKEN,
    id: '00000000-0000-4000-8000-000000000009',
    name: 'later',
    expires_at: at(90 * DAY),
    revoked: false,
  };
  const asked = server({
    'GET /api/v1/tokens': () => json(200, { items: made }),
    'GET /api/v1/auth/sessions': () => json(200, { items: devices() }),
    'POST /api/v1/tokens': [
      () => {
        made.push(first);
        return json(201, { token: 'zct_first', info: first });
      },
      () =>
        new Promise<Response>((done) => {
          answer = () => {
            made.push(info);
            done(json(201, { token: 'zct_later', info }));
          };
        }),
    ],
  });
  await open();
  await make('first');
  assert.equal(dialog()?.querySelector('.token')?.textContent, 'zct_first');
  await act(async () => {
    dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true }));
    // at once, before pagehide is over: the back-forward cache keeps the page as it is then
    assert.ok(dialog() === null, 'gone as the page is left');
    assert.ok(!document.body.textContent?.includes('zct_first'));
  });
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await settle();
  assert.equal(asked.filter((each) => each.call === 'GET /api/v1/tokens').length, 2, 'read again once back');
  await make('later');
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  answer(); // comes while the page is away
  await settle();
  assert.ok(dialog() === null, 'not shown: the account may have changed meanwhile');
  assert.ok(!document.body.textContent?.includes('zct_later'));
  assert.deepEqual(
    rows(0).map((row) => cells(row)[0]),
    ['first', 'later'],
  );
});

test('back from the back-forward cache, the token list is the listing read then: rows it lacks are gone', async () => {
  const theirs = { ...ACTIVE, id: '00000000-0000-4000-8000-00000000000f', name: 'another account' };
  server({
    'GET /api/v1/tokens': [() => json(200, { items: [ACTIVE] }), () => json(200, { items: [theirs] })],
    'GET /api/v1/auth/sessions': () => json(200, { items: devices() }),
  });
  await open();
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pagehide', { persisted: true })));
  await act(async () => dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted: true })));
  await settle();
  assert.deepEqual(
    rows(0).map((row) => cells(row)[0]),
    ['another account'],
  );
});

test('a listing asked before a revocation and answered after it keeps the token revoked', async () => {
  let release = () => {};
  const asked = server({
    ...listing([ACTIVE]),
    'GET /api/v1/tokens': [
      () => json(200, { items: [ACTIVE] }),
      () =>
        new Promise<Response>((done) => {
          release = () => done(json(200, { items: [ACTIVE] })); // read before the revocation
        }),
    ],
    'POST /api/v1/tokens': () => {
      throw new TypeError('the network is down'); // no answer: the listing is read again
    },
    [`DELETE /api/v1/tokens/${TOKEN.id}`]: () => json(200, { ok: true }),
  });
  await open();
  await make('maybe');
  await click(button(zh['common.cancel']));
  assert.equal(asked.filter((each) => each.call === 'GET /api/v1/tokens').length, 2, 'read again, not answered yet');
  await click(button(zh['settings.tokens.revoke']));
  await click(dialog()?.querySelector('.btn--danger'));
  release();
  await settle();
  assert.equal(cells(rows(0)[0])[3], zh['settings.tokens.revoked']);
});

test('a device listing asked before another is not taken when it comes after it', async () => {
  const answers: (() => void)[] = [];
  let signedOut = false;
  const later = (then: () => Response) => () =>
    new Promise<Response>((done) => {
      answers.push(() => done(then()));
    });
  server({
    ...listing([]),
    'GET /api/v1/auth/sessions': [
      () => json(200, { items: devices() }),
      later(() => json(200, { items: devices() })), // the next section's first listing: before the sign-out
      () => json(200, { items: devices().slice(0, 1) }),
    ],
    [`DELETE /api/v1/auth/sessions/${OTHER}`]: later(() => {
      signedOut = true;
      return json(200, { ok: true });
    }),
  });
  await open();
  await click(button(zh['settings.devices.sign_out']));
  await act(async () => navigate('/settings'));
  await act(async () => navigate('/settings/tokens'));
  const [out, listed] = answers.splice(0);
  out?.(); // the sign-out ends: the open section reads its devices again, and that comes at once
  await settle();
  assert.ok(signedOut);
  listed?.(); // then the first listing, from before
  await settle();
  assert.deepEqual(
    rows(1).map((row) => cells(row)[0]),
    [`Firefox · Linux${zh['settings.devices.current']}`],
  );
});

test('two rows are signed out each in its own time: each button waits for its own answer', async () => {
  const third = { ...devices()[1], id: '00000000-0000-4000-8000-00000000000c', client: 'Chrome · Windows' };
  const answers = new Map<string, () => void>();
  const later = (id: string) => () =>
    new Promise<Response>((done) => {
      answers.set(id, () => done(json(200, { ok: true })));
    });
  server({
    ...listing([]),
    'GET /api/v1/auth/sessions': () => json(200, { items: [...devices(), third] }),
    [`DELETE /api/v1/auth/sessions/${OTHER}`]: later(OTHER),
    [`DELETE /api/v1/auth/sessions/${third.id}`]: later(third.id),
  });
  await open();
  const signOutOf = (client: string) =>
    rows(1)
      .find((row) => cells(row)[0] === client)
      ?.querySelector('button');
  await click(signOutOf('Safari · iOS'));
  await click(signOutOf('Chrome · Windows'));
  assert.equal(signOutOf('Safari · iOS')?.disabled, true, 'still on its way');
  answers.get(third.id)?.();
  await settle();
  assert.ok(signOutOf('Chrome · Windows') === undefined, 'signed out: its row is gone'); // not assert.equal on an element
  assert.equal(signOutOf('Safari · iOS')?.disabled, true, 'the other answer does not free it');
  answers.get(OTHER)?.();
  await settle();
  assert.deepEqual(
    rows(1).map((row) => cells(row)[0]),
    [`Firefox · Linux${zh['settings.devices.current']}`],
  );
});

test('a name is up to 100 characters as the contract counts them: an emoji is one', async () => {
  const asked = server({
    ...listing([]),
    'POST /api/v1/tokens': () => json(201, { token: 'zct_name', info: { ...ACTIVE, name: 'x' } }),
  });
  await open();
  await click(button(zh['settings.tokens.create']));
  const input = () => dialog()?.querySelector('input:not([type="checkbox"])') as HTMLInputElement;
  await type(input(), 'a'.repeat(101));
  assert.equal(input().value, 'a'.repeat(100), 'cut at 100');
  const compass = '\u{1F9ED}'.repeat(51); // 51 characters, 102 UTF-16 units
  await type(input(), compass);
  assert.equal(input().value, compass, 'kept whole');
  await submit();
  assert.equal((asked.find((each) => each.call === 'POST /api/v1/tokens')?.body as { name: string }).name, compass);
});

test('a revocation that fails leaves the token as it was and says so', async () => {
  server({ ...listing(), [`DELETE /api/v1/tokens/${TOKEN.id}`]: () => json(503, { error: { code: 'unavailable' } }) });
  await open();
  await click(button(zh['settings.tokens.revoke']));
  await click(dialog()?.querySelector('.btn--danger'));
  assert.equal(cells(rows(0)[0])[3], zh['settings.tokens.revoke']);
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
});

test('another device is signed out from here; this one has no such button', async () => {
  const asked = server({ ...listing(), [`DELETE /api/v1/auth/sessions/${OTHER}`]: () => json(200, { ok: true }) });
  await open();
  assert.ok(rows(1)[0]?.querySelector('button') === null, 'no sign-out button for this device');
  await click(button(zh['settings.devices.sign_out']));
  assert.deepEqual(
    asked.filter((each) => each.call.startsWith('DELETE')).map((each) => each.call),
    [`DELETE /api/v1/auth/sessions/${OTHER}`],
  );
  assert.deepEqual(
    rows(1).map((row) => cells(row)[0]),
    [`Firefox · Linux${zh['settings.devices.current']}`],
  );
  assert.deepEqual(notices(), [zh['settings.devices.signed_out']]);
});

test('the settings sections are reached from each other by their addresses', async () => {
  server(listing());
  const container = await open('/settings');
  const links = [...container.querySelectorAll('.subnav a')];
  assert.deepEqual(
    links.map((link) => [link.textContent, link.getAttribute('href')]),
    [
      [zh['settings.section.prefs'], '/settings'],
      [zh['settings.section.models'], '/settings/models'],
      [zh['settings.section.tokens'], '/settings/tokens'],
    ],
  );
  await click(links[2]);
  assert.equal(dom.window.location.pathname, '/settings/tokens');
  assert.equal(container.querySelector('.subnav [aria-current="page"]')?.textContent, zh['settings.section.tokens']);
  assert.equal(rows(0).length, 3);
});
