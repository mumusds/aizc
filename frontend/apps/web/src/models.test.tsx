import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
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
function server(...answers: (() => Response)[]) {
  const asked: string[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (url.endsWith('/auth/me')) return json(200, ME);
    asked.push(`${init?.method} ${url}`);
    const answer = answers.shift();
    if (!answer) throw new Error(`unexpected ${url}`);
    return answer();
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
