import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { act } from 'react';
import { createRoot, type Root as ReactRoot } from 'react-dom/client';
import { SCOPES } from './AccessTokens.tsx';
import { catalogs, type Locale } from './i18n.ts';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';

// Settings → Access tokens (T015, w18-settings) against a stubbed API: what each operation is asked, and what the
// page shows of each answer. The end-to-end run against the real server is slice 3's.
const { document } = dom.window;
const original = globalThis.fetch;
const mounted: ReactRoot[] = [];
afterEach(async () => {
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
const LISTED = [
  { ...TOKEN, expires_at: at(30 * DAY), revoked: false },
  {
    id: '00000000-0000-4000-8000-000000000002',
    name: '旧扩展',
    scopes: ['ingest:write'],
    expires_at: at(9 * DAY),
    revoked: true,
  },
  {
    id: '00000000-0000-4000-8000-000000000003',
    name: 'cli',
    scopes: ['resource:read'],
    expires_at: at(-DAY),
    revoked: false,
  },
];
/** The signed-in devices as listSessions gives them, their times from now (whole units, ten minutes to spare). */
const devices = () => [
  {
    id: '00000000-0000-4000-8000-00000000000a',
    current: true,
    client: 'Firefox · Linux',
    created_at: at(-DAY),
    last_seen_at: at(-(30 * 60_000 + 10_000)),
    expires_at: at(DAY),
  },
  {
    id: '00000000-0000-4000-8000-00000000000b',
    current: false,
    client: 'Safari · iOS',
    created_at: at(-DAY),
    last_seen_at: at(-(3 * 3_600_000 + 600_000)),
    expires_at: at(DAY),
  },
];

type Answer = (body: unknown) => Response;
/** Answers currentUser, then each request by its method and path; `asked` records each with its body. */
function server(routes: Record<string, Answer | Answer[]>, locale: Locale = 'zh-CN') {
  const asked: { call: string; body: unknown }[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (url.endsWith('/auth/me')) return json(200, { username: 'lin', csrf_token: 't', locale });
    const call = `${init?.method ?? 'GET'} ${url}`;
    const body = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined;
    asked.push({ call, body });
    const route = routes[call];
    const answer = Array.isArray(route) ? route.shift() : route;
    if (!answer) throw new Error(`unexpected ${call}`);
    return answer(body);
  }) as typeof fetch;
  return asked;
}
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
const rows = (panel: number) =>
  [...document.querySelectorAll('.panel')][panel]?.querySelectorAll('tbody tr') ??
  ([] as unknown as NodeListOf<Element>);
const cells = (row: Element) => [...row.querySelectorAll('td')].map((cell) => cell.textContent);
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

test('the section lists the tokens, revoked and expired ones too, and the signed-in devices', async () => {
  const asked = server(listing());
  const container = await open();
  assert.deepEqual(asked.map((each) => each.call).sort(), ['GET /api/v1/auth/sessions', 'GET /api/v1/tokens']);
  const current = container.querySelector('.subnav [aria-current="page"]');
  assert.equal(current?.textContent, zh['settings.section.tokens']);
  const date = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium' });
  assert.deepEqual([...rows(0)].map(cells), [
    ['mcp', 'ingest:writesearch:read', date.format(Date.parse(LISTED[0].expires_at)), zh['settings.tokens.revoke']],
    ['旧扩展', 'ingest:write', date.format(Date.parse(LISTED[1].expires_at)), zh['settings.tokens.revoked']],
    ['cli', 'resource:read', date.format(Date.parse(LISTED[2].expires_at)), zh['settings.tokens.expired']],
  ]);
  const words = new Intl.RelativeTimeFormat('zh-CN', { numeric: 'auto' });
  assert.deepEqual([...rows(1)].map(cells), [
    [`Firefox · Linux${zh['settings.devices.current']}`, words.format(-30, 'minute'), ''],
    ['Safari · iOS', words.format(-3, 'hour'), zh['settings.devices.sign_out']],
  ]);
  assert.equal(container.querySelector('.panel__foot')?.textContent, zh['settings.tokens.note']);
});

test('no token yet says so; a list that cannot be read is a notice', async () => {
  server({ 'GET /api/v1/tokens': () => json(200, { items: [] }), 'GET /api/v1/auth/sessions': () => json(500, {}) });
  await open();
  assert.deepEqual([...rows(0)].map(cells), [[zh['settings.tokens.none']]]);
  assert.deepEqual([...rows(1)].map(cells), []);
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
});

test('dates and times follow the interface language', async () => {
  server(listing(), 'en');
  await open('/settings/tokens', 'en');
  const date = new Intl.DateTimeFormat('en', { dateStyle: 'medium' });
  assert.equal(cells(rows(0)[0])[2], date.format(Date.parse(LISTED[0].expires_at)));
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
    [...SCOPES],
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
    [...rows(0)].map((row) => cells(row)[0]),
    ['agent'],
  );
  await click(button(zh['settings.tokens.saved']));
  assert.ok(dialog() === null, 'closed once saved'); // not assert.equal: a failing one prints the whole DOM
  assert.ok(!document.body.textContent?.includes('zct_secret'), 'shown once: gone once closed');
});

test('copying the secret closes it; where the clipboard is refused, a notice says so and the secret stays', async () => {
  const made = { ...TOKEN, expires_at: at(90 * DAY), revoked: false };
  server({
    ...listing([]),
    'POST /api/v1/tokens': [
      () => json(201, { token: 'zct_one', info: made }),
      () => json(201, { token: 'zct_two', info: { ...made, id: '00000000-0000-4000-8000-000000000009' } }),
    ],
  });
  await open();
  const make = async () => {
    await click(button(zh['settings.tokens.create']));
    await type(dialog()?.querySelector('input:not([type="checkbox"])') as HTMLInputElement, 'mcp');
    await submit();
  };
  const copied: string[] = [];
  Object.defineProperty(dom.window.navigator, 'clipboard', {
    configurable: true,
    value: { writeText: async (value: string) => void copied.push(value) },
  });
  await make();
  await click(button(zh['settings.tokens.copy']));
  assert.deepEqual(copied, ['zct_one']);
  assert.ok(dialog() === null, 'closed once copied');
  Object.defineProperty(dom.window.navigator, 'clipboard', {
    configurable: true,
    value: { writeText: () => Promise.reject(new Error('NotAllowedError')) },
  });
  await make();
  await click(button(zh['settings.tokens.copy']));
  assert.equal(dialog()?.querySelector('.token')?.textContent, 'zct_two');
  assert.deepEqual(notices(), [zh['common.clipboard_blocked']]);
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
  assert.deepEqual([...rows(0)].map(cells), [[zh['settings.tokens.none']]]);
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

test('a revocation that fails leaves the token as it was and says so', async () => {
  server({ ...listing(), [`DELETE /api/v1/tokens/${TOKEN.id}`]: () => json(503, { error: { code: 'unavailable' } }) });
  await open();
  await click(button(zh['settings.tokens.revoke']));
  await click(dialog()?.querySelector('.btn--danger'));
  assert.equal(cells(rows(0)[0])[3], zh['settings.tokens.revoke']);
  assert.deepEqual(notices(), [zh['auth.unavailable']]);
});

test('another device is signed out from here; this one has no such button', async () => {
  const other = devices()[1].id;
  const asked = server({ ...listing(), [`DELETE /api/v1/auth/sessions/${other}`]: () => json(200, { ok: true }) });
  await open();
  assert.ok(rows(1)[0].querySelector('button') === null, 'no sign-out button for this device');
  await click(button(zh['settings.devices.sign_out']));
  assert.deepEqual(
    asked.filter((each) => each.call.startsWith('DELETE')).map((each) => each.call),
    [`DELETE /api/v1/auth/sessions/${other}`],
  );
  assert.deepEqual(
    [...rows(1)].map((row) => cells(row)[0]),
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
      [zh['settings.section.tokens'], '/settings/tokens'],
    ],
  );
  await click(links[1]);
  assert.equal(dom.window.location.pathname, '/settings/tokens');
  assert.equal(container.querySelector('.subnav [aria-current="page"]')?.textContent, zh['settings.section.tokens']);
  assert.equal(rows(0).length, 3);
});
