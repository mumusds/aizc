// T037 on the home page: the mode label before Enter (D06), Tab between modes, live search that waits for the text to
// rest and never sends what looks sensitive (D13), Enter by mode, the keys that reach the bar, and the text kept across
// a language switch. The end-to-end tests check the same against the real API (tests/e2e/search.spec.ts).
import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { afterEach, type TestContext, test } from 'node:test';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { catalogs } from './i18n.ts';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';
import { PREFERENCES_REQUIRED, SEARCH_QUERY_MAX } from './App.tsx';
import enums from '../../../../contracts/enums.json' with { type: 'json' };
import { readFileSync } from 'node:fs';

const { document } = dom.window;
// The waits the tests hold the page to, from the contract and the task, not from the page's own constants.
const LIVE_SEARCH_DEBOUNCE_MS = enums.limits.live_search_debounce_ms; // R037: 250 ms
const PREFERENCES_WAIT_MS = 5000; // the bar waits 5 s for the preferences, then takes the defaults
const original = globalThis.fetch;
const zh = catalogs['zh-CN'];
const en = catalogs.en;
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const HIT = {
  resource_id: '00000000-0000-4000-8000-000000000001',
  resource_type: 'note',
  resource_subtype: 'memo',
  title: '向量数据库的笔记',
  original_url: null,
  snippet: '关于 pgvector',
  content_version_id: null,
  block_ids: [],
  rank_score: 1,
  match_reasons: ['title'],
  is_encrypted: false,
};
// A user's preferences as GET /settings/preferences answers them: every field the contract requires.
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
let mounted: (() => Promise<void>) | null = null;
/** Unmounts the page a test mounted (after each test, and in a test that mounts another after it). */
async function unmount() {
  await mounted?.();
  mounted = null;
}
afterEach(async () => {
  await unmount();
  globalThis.fetch = original;
});

interface Asked {
  method: string;
  path: string;
  body: unknown;
}

/** The home page signed in, with these preferences; every search is answered with HIT. */
interface Hold {
  preferences?: Promise<void>; // the preferences are answered once this settles
  preferencesFail?: boolean; // the preferences are answered 503
  preferencesBody?: unknown; // the preferences are answered 200 with this body, as it is
  search?: (body: { query: string }) => Promise<void>; // each search is answered once its promise settles
}

async function home(t: TestContext, preferences: Record<string, unknown> = {}, hold: Hold = {}) {
  t.mock.timers.enable({ apis: ['setTimeout'] }); // time moves only when the test says
  const searches: Asked[] = [];
  const asked: Asked[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const path = url.replace('/api/v1', '');
    const body: unknown = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined; // an upload's is a form
    const request = { method: init?.method ?? 'GET', path, body };
    asked.push(request);
    if (path === '/auth/me') return json(200, { username: 'lin', csrf_token: 't', locale: 'zh-CN' });
    if (path === '/settings/preferences' && request.method === 'GET') {
      await hold.preferences;
      if (hold.preferencesFail) return json(503, { error: { code: 'unavailable' } });
      if ('preferencesBody' in hold) return json(200, hold.preferencesBody);
      return json(200, { ...SAVED, ...preferences }); // the whole of Preferences, as the API answers
    }
    if (path === '/settings/preferences') return json(200, { ...preferences, ...(body as object) });
    if (path === '/ingestions') return json(503, { error: { code: 'unavailable' } }); // a save is asked, not kept
    if (path === '/assets') return json(503, { error: { code: 'unavailable' } }); // so is an upload
    if (path.startsWith('/resources?')) return json(200, { items: [], next_cursor: null }); // the links page's list
    if (path === '/search') {
      searches.push(request);
      const query = (body as { query: string }).query;
      await hold.search?.({ query });
      const tries = searches.filter((s) => (s.body as { query: string }).query === query).length;
      if (query === '服务出错' || (query === '一次出错' && tries === 1)) {
        return json(500, { error: { code: 'internal_error' } });
      }
      const secret = query === 'VPN'; // a secret is found by its label alone, and shows no snippet
      const hit = { ...HIT, title: `${HIT.title}：${query}`, ...(secret && { is_encrypted: true, snippet: '' }) };
      const rows = (n: number) =>
        Array.from({ length: n }, (_, i) => ({
          ...hit,
          resource_id: `${HIT.resource_id.slice(0, -1)}${i + 1}`,
          title: `${i + 1}`,
        }));
      // 三条: three to move through; 两条: two; 变少: three, then one when asked again; 无结果: none.
      const count = query.startsWith('三条') ? 3 : query === '两条' ? 2 : query === '变少' ? (tries === 1 ? 3 : 1) : -1;
      const results = query === '无结果' ? [] : count > 0 ? rows(count) : [hit];
      return json(200, { query, results, answer: null, degraded_reasons: [], next_cursor: null });
    }
    throw new Error(`unexpected ${url}`);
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
  assert.ok(field, `the command bar is on the home page: ${container.innerHTML.slice(0, 300)}`);
  const type = (value: string) =>
    act(async () => {
      Object.getOwnPropertyDescriptor(dom.window.HTMLTextAreaElement.prototype, 'value')?.set?.call(field, value);
      field.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
    });
  const press = async (key: string, init: KeyboardEventInit = {}, target: EventTarget = field) => {
    let passed = true;
    await act(async () => {
      passed = target.dispatchEvent(
        new dom.window.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init }),
      );
    });
    return passed; // false: the page took the key
  };
  const wait = async (ms: number) => {
    await act(async () => t.mock.timers.tick(ms));
    await settle();
  };
  const label = () => container.querySelector('.mode-label')?.textContent;
  const hint = () => container.querySelector('.cmd__hint')?.textContent ?? null;
  const titles = () => [...container.querySelectorAll('.row__title')].map((title) => title.textContent);
  const alert = () => container.querySelector('[role="alert"]');
  return { container, field, type, press, wait, label, hint, titles, alert, searches, asked };
}

const settle = () =>
  act(async () => {
    for (let i = 0; i < 20; i += 1) await Promise.resolve();
  });

test('the mode label says what Enter will do before it is pressed, by the user’s preferences', async (t) => {
  const page = await home(t);
  assert.equal(page.label(), zh['command.mode.search']); // nothing typed
  for (const [text, mode] of [
    ['向量数据库', 'search'],
    ['ai 编程 https://github.com/xxx/xxx', 'save'],
    ['pgvector 怎么建索引？', 'ask'],
    ['root Abc@123', 'secret'],
    ['name@example.com', 'secret'], // a weak signal, encrypted by default
    ['/备忘 周三前过一遍文案', 'memo'],
  ] as const) {
    await page.type(text);
    assert.equal(page.label(), zh[`command.mode.${mode}`], text);
  }
  await page.type('root Abc@123');
  assert.equal(page.hint(), zh['command.hint.secret']);
});

test('with weak signals only prompted, an email is searched or kept as a memo, and the bar asks about encrypting', async (t) => {
  const page = await home(t, { auto_encrypt_weak: 'prompt', short_text_enter: 'memo' });
  await page.type('name@example.com');
  assert.equal(page.label(), zh['command.mode.memo']);
  assert.equal(page.hint(), zh['command.hint.weak']);
  assert.equal(await page.press('Enter'), false);
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS);
  assert.equal(page.searches.length, 0, 'a memo sends no search (saving it is T043’s)');
  assert.equal(page.field.value, 'name@example.com');
});

test('Tab moves between the detected mode and search, only between save, memo and search', async (t) => {
  const page = await home(t);
  await page.type('向量数据库');
  assert.equal(await page.press('Tab'), false);
  assert.equal(page.label(), zh['command.mode.save']);
  await page.type('向量数据库 索引'); // the choice holds while the text stays switchable
  assert.equal(page.label(), zh['command.mode.save']);
  assert.equal(await page.press('Tab'), false);
  assert.equal(page.label(), zh['command.mode.search']);
  assert.equal(await page.press('Tab'), false);
  assert.equal(page.label(), zh['command.mode.save']);
  await page.type('root Abc@123');
  assert.equal(await page.press('Tab'), true, 'secret mode leaves Tab to the browser');
  assert.equal(page.label(), zh['command.mode.secret']);
  await page.type('向量'); // leaving a switchable text dropped the choice of save
  assert.equal(page.label(), zh['command.mode.search']);
  assert.equal(await page.press('Tab', { shiftKey: true }), true);
});

test('Tab back to the detected mode leaves no choice standing for the next text', async (t) => {
  const page = await home(t);
  await page.type('向量');
  await page.press('Tab');
  await page.press('Tab');
  assert.equal(page.label(), zh['command.mode.search']);
  await page.type('ai 编程 https://github.com/xxx/xxx');
  assert.equal(page.label(), zh['command.mode.save'], 'the link is saved, as detected');
});

test('a file added after Tab chose search makes the mode save, and nothing is searched', async (t) => {
  for (const short_text_enter of ['search', 'memo']) {
    const page = await home(t, { short_text_enter });
    await page.type('ai 编程 https://github.com/xxx/xxx');
    await page.press('Tab');
    assert.equal(page.label(), zh['command.mode.search']);
    await act(async () => page.field.dispatchEvent(carrying('paste', [new dom.window.File(['x'], 'a.txt')])));
    assert.equal(page.label(), zh['command.mode.save'], short_text_enter);
    await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
    assert.equal(page.searches.length, 0, short_text_enter);
    await unmount();
  }
});

test('Tab with short text kept as memos moves between memo and search', async (t) => {
  const page = await home(t, { short_text_enter: 'memo' });
  assert.equal(page.label(), zh['command.mode.search'], 'an empty bar shows search, whatever short text does');
  await page.type('周三前过一遍文案');
  assert.equal(page.label(), zh['command.mode.memo']);
  await page.press('Tab');
  assert.equal(page.label(), zh['command.mode.search']);
  await page.press('Tab');
  assert.equal(page.label(), zh['command.mode.memo']);
});

test('live search asks once, with the final text, after it has rested 250 ms', async (t) => {
  assert.equal(LIVE_SEARCH_DEBOUNCE_MS, 250);
  const page = await home(t);
  await page.type('向');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS - 1);
  await page.type('向量');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS - 1);
  await page.type(' 向量数据库 ');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS - 1);
  assert.equal(page.searches.length, 0, 'not before the text has rested');
  await page.wait(1);
  assert.deepEqual(page.searches, [
    { method: 'POST', path: '/search', body: { query: '向量数据库', mode: 'keyword', scope: 'all' } },
  ]);
  assert.deepEqual(page.titles(), [`${HIT.title}：向量数据库`]);
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 4);
  assert.equal(page.searches.length, 1);
});

test('what live search may not send is never sent, however long the text rests', async (t) => {
  const page = await home(t);
  for (const text of [
    'root Abc@123', // sensitive
    'name@example.com', // a weak signal
    'password: x', // a credential being typed
    '笔记（password: x',
    '令牌 x',
    '/搜 向量', // a command: Enter runs it
    '/加密 向量',
    '向量数据库是什么？', // ask
  ]) {
    await page.type(text);
    await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
    assert.equal(page.searches.length, 0, text);
  }
  await page.type('向量');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS - 1);
  await page.type('向量 password: x'); // a pending search is dropped when the text turns sensitive
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 0);
});

test('Enter searches at once in search mode, exactly once, and sends nothing in secret mode', async (t) => {
  const page = await home(t);
  await page.type('向量数据库');
  await page.press('Enter');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2); // the live search Enter overtook is not sent too
  assert.deepEqual(
    page.searches.map((s) => s.body),
    [{ query: '向量数据库', mode: 'keyword', scope: 'all' }],
  );
  assert.deepEqual(page.titles(), [`${HIT.title}：向量数据库`]);
  await page.type('/搜 github');
  await page.press('Enter');
  assert.deepEqual(page.searches[1]?.body, { query: 'github', mode: 'keyword', scope: 'all' }); // what follows /搜
  for (const text of ['name@example.com', '/加密 公司 VPN', 'root Abc@123']) {
    const before = page.asked.length;
    await page.type(text);
    await page.press('Enter');
    await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
    assert.deepEqual(page.asked.slice(before), [], `${text}: no request of any kind`);
    assert.equal(page.field.value, text, 'the text stays in the bar');
  }
});

test('with weak signals prompted and short text searched, Enter on an email searches it once', async (t) => {
  const page = await home(t, { auto_encrypt_weak: 'prompt' });
  await page.type('name@example.com');
  assert.equal(page.label(), zh['command.mode.search']);
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 0);
  await page.press('Enter');
  assert.deepEqual(
    page.searches.map((s) => s.body),
    [{ query: 'name@example.com', mode: 'keyword', scope: 'all' }],
  );
});

test('/ anywhere outside a field, and Ctrl+K or ⌘+K anywhere, go to the command bar', async (t) => {
  const page = await home(t);
  page.field.blur();
  assert.equal(await page.press('/', {}, document.body), false);
  assert.equal(document.activeElement, page.field);
  assert.equal(page.field.value, '/');
  assert.ok(page.container.querySelector('[role="listbox"]'), 'the command menu opens');
  page.field.blur();
  for (const modifier of [{ ctrlKey: true }, { metaKey: true }]) {
    assert.equal(await page.press('k', modifier, document.body), false);
    assert.equal(document.activeElement, page.field);
    page.field.blur();
  }
  const other = page.container.appendChild(document.createElement('input'));
  other.focus();
  assert.equal(await page.press('/', {}, other), true, 'typing / in another field types it');
  assert.equal(document.activeElement, other);
});

test('text typed but not submitted stays in the bar when the language changes', async (t) => {
  const page = await home(t);
  await page.type('还没提交的文字');
  const english = [...page.container.querySelectorAll('button')].find((b) => b.textContent === 'English');
  assert.ok(english, 'the language switcher');
  await act(async () => english.click());
  await page.wait(0);
  assert.equal(page.label(), en['command.mode.search']);
  assert.equal(page.field.value, '还没提交的文字');
});

test('nothing is sent before the preferences are known', async (t) => {
  let answer: (() => void) | undefined;
  const preferences = new Promise<void>((resolve) => {
    answer = () => resolve();
  });
  const page = await home(t, {}, { preferences });
  await page.type('向量数据库');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  await page.press('Enter');
  assert.equal(page.searches.length, 0);
  await act(async () => answer?.());
  await settle();
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS);
  assert.deepEqual(
    page.searches.map((s) => s.body),
    [{ query: '向量数据库', mode: 'keyword', scope: 'all' }],
  );
});

test('an older search’s answer that comes late is dropped: the results are the latest search’s', async (t) => {
  const answers = new Map<string, () => void>();
  const search = ({ query }: { query: string }) =>
    new Promise<void>((resolve) => {
      answers.set(query, resolve);
    });
  const page = await home(t, {}, { search });
  await page.type('向量');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS);
  await page.type('向量数据库');
  await page.press('Enter');
  await act(async () => answers.get('向量数据库')?.());
  await settle();
  assert.deepEqual(page.titles(), [`${HIT.title}：向量数据库`]);
  await act(async () => answers.get('向量')?.());
  await settle();
  assert.deepEqual(page.titles(), [`${HIT.title}：向量数据库`], 'the late answer to 向量 changes nothing');
});

test('while a dialog is open, / and Ctrl+K are the dialog’s', async (t) => {
  const page = await home(t);
  page.field.blur();
  page.container.setAttribute('inert', ''); // what an open dialog does to the rest of the page (ui/modal.ts)
  assert.equal(await page.press('/', {}, document.body), true);
  assert.equal(await page.press('k', { ctrlKey: true }, document.body), true);
  assert.notEqual(document.activeElement, page.field);
  assert.equal(page.field.value, '');
  page.container.removeAttribute('inert');
});

test('a failed search leaves no results from before, and a secret shows the secret note, not a snippet', async (t) => {
  const page = await home(t);
  await page.type('VPN');
  await page.press('Enter');
  assert.deepEqual(page.titles(), [`${HIT.title}：VPN`]);
  assert.equal(page.container.querySelector('.row__sub')?.textContent, zh['search.secret_note']);
  await page.type('服务出错');
  await page.press('Enter');
  assert.deepEqual(page.titles(), []);
  assert.equal(page.alert()?.firstChild?.textContent, zh['auth.unavailable'], 'the failure is said, not silent');
  assert.equal(page.alert()?.querySelector('button')?.textContent, zh['error.retry']);
});

test('Retry sends the failed search again, and its answer takes the failure’s place', async (t) => {
  const page = await home(t);
  await page.type('一次出错');
  await page.press('Enter');
  assert.ok(page.alert());
  await act(async () => page.alert()?.querySelector('button')?.click());
  await settle();
  assert.deepEqual(
    page.searches.map((s) => s.body),
    [1, 2].map(() => ({ query: '一次出错', mode: 'keyword', scope: 'all' })),
  );
  assert.equal(page.alert(), null);
  assert.deepEqual(page.titles(), [`${HIT.title}：一次出错`]);
  await page.type('服务出错');
  await page.press('Enter');
  assert.ok(page.alert());
  await page.type('');
  await page.type('服务出错');
  assert.equal(page.alert(), null, 'cleared, the text is searched afresh: the old failure is gone');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS);
  assert.ok(page.alert(), 'and the new one says so');
  await page.type('向量');
  assert.equal(page.alert(), null, 'a failure shows only under the text it answers');
  await page.type('/网址 服务出错');
  assert.equal(page.alert(), null, 'and only for the scope it was in');
});

test('Retry searches again what a command searched, as it was sent', async (t) => {
  const page = await home(t);
  await page.type('/搜 一次出错');
  await page.press('Enter');
  await act(async () => page.alert()?.querySelector('button')?.click());
  await settle();
  assert.deepEqual(
    page.searches.map((s) => s.body),
    [1, 2].map(() => ({ query: '一次出错', mode: 'keyword', scope: 'all' })),
  );
  assert.equal(page.alert(), null);
});

test('/网址 and Enter open the links page, which looks there for what follows it; /网址 alone opens it (ADR-081)', async (t) => {
  let page = await home(t);
  await page.type('/网址 C# & .NET');
  await page.press('Enter');
  const at = () => `${dom.window.location.pathname}${dom.window.location.search}`;
  assert.equal(at(), '/links?q=C%23%20%26%20.NET'); // the word whole, not cut at # or &
  await settle();
  assert.equal(page.container.querySelector('h1')?.textContent, zh['links.title']);
  assert.deepEqual(
    page.searches.map((s) => s.body),
    [{ query: 'C# & .NET', mode: 'keyword', scope: 'urls', limit: 100 }],
    'the links page searches, once; the home page does not',
  );
  await unmount();
  page = await home(t);
  await page.type('/网址');
  await page.press('Enter');
  assert.equal(at(), '/links');
  await settle();
  assert.deepEqual(page.searches, [], 'nothing to look for: the links are listed');
  assert.deepEqual(
    page.asked.filter((each) => each.path.startsWith('/resources')).map((each) => each.path),
    ['/resources?limit=100&type=website'],
  );
});

test('an older search’s failure that comes late changes nothing: the results are the latest search’s', async (t) => {
  const answers = new Map<string, () => void>();
  const search = ({ query }: { query: string }) =>
    new Promise<void>((resolve) => {
      answers.set(query, resolve);
    });
  const page = await home(t, {}, { search });
  await page.type('服务出错');
  await page.press('Enter');
  await page.type('向量');
  await page.press('Enter');
  await act(async () => answers.get('向量')?.());
  await settle();
  await act(async () => answers.get('服务出错')?.());
  await settle();
  assert.deepEqual(page.titles(), [`${HIT.title}：向量`]);
  await page.type('服务出错');
  assert.equal(page.alert(), null, 'the late failure was dropped, not kept for its text');
});

test('preferences that cannot be read leave the most careful defaults, and Enter does what the label says', async (t) => {
  const page = await home(t, { short_text_enter: 'memo' }, { preferencesFail: true });
  await page.type('name@example.com');
  assert.equal(page.label(), zh['command.mode.secret'], 'weak signals encrypted');
  await page.type('向量数据库');
  assert.equal(page.label(), zh['command.mode.search']);
  await page.press('Enter');
  assert.deepEqual(
    page.searches.map((s) => s.body),
    [{ query: '向量数据库', mode: 'keyword', scope: 'all' }],
  );
});

test('preferences that do not come in time leave the defaults, and a later answer is not taken', async (t) => {
  let answer: (() => void) | undefined;
  const preferences = new Promise<void>((resolve) => {
    answer = () => resolve();
  });
  const page = await home(t, { short_text_enter: 'memo', auto_encrypt_weak: 'prompt' }, { preferences });
  await page.type('向量数据库');
  await page.wait(PREFERENCES_WAIT_MS - 1);
  await page.press('Enter');
  assert.equal(page.searches.length, 0, 'still waiting for them: Enter sends nothing yet');
  await page.wait(1); // the defaults now: the Enter pressed while waiting searches
  assert.deepEqual(
    page.searches.map((s) => s.body),
    [{ query: '向量数据库', mode: 'keyword', scope: 'all' }],
    'the defaults: short text is searched, the Enter pressed while waiting at once',
  );
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 1, 'Enter overtook the live search');
  await act(async () => answer?.());
  await settle();
  assert.equal(page.label(), zh['command.mode.search'], 'the late memo preference is not taken');
  await page.type('name@example.com');
  assert.equal(page.label(), zh['command.mode.secret'], 'nor the late prompt for weak signals');
});

test('/ opens the command menu again after it was closed by leaving the field', async (t) => {
  const page = await home(t);
  page.field.blur();
  await page.press('/', {}, document.body);
  assert.equal(page.container.querySelectorAll('[role="option"]').length, 15);
  await act(async () => page.field.blur());
  assert.equal(page.container.querySelectorAll('[role="option"]').length, 0, 'closed by leaving the field');
  await page.press('/', {}, document.body);
  assert.equal(page.container.querySelectorAll('[role="option"]').length, 15, 'open again');
});

test('a command word being typed is not searched as it rests: the menu shows, and Enter decides', async (t) => {
  const page = await home(t);
  page.field.blur();
  await page.press('/', {}, document.body);
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 0);
  assert.equal(page.container.querySelectorAll('[role="option"]').length, 15, 'the menu is still all there');
  await page.type('/搜');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 0);
  await page.type('/搜 向量');
  await page.press('Enter');
  assert.deepEqual(
    page.searches.map((s) => s.body),
    [{ query: '向量', mode: 'keyword', scope: 'all' }],
  );
});

test('while an input method composes, Ctrl+K and / are the input method’s', async (t) => {
  const page = await home(t);
  const other = page.container.appendChild(document.createElement('div'));
  other.tabIndex = 0;
  other.focus();
  assert.equal(await page.press('k', { ctrlKey: true, isComposing: true }, other), true);
  assert.equal(await page.press('k', { ctrlKey: true, keyCode: 229 }, other), true);
  await act(async () => other.dispatchEvent(new dom.window.CompositionEvent('compositionstart', { bubbles: true })));
  assert.equal(await page.press('k', { ctrlKey: true }, other), true);
  assert.equal(await page.press('/', {}, other), true);
  assert.equal(document.activeElement, other);
  await act(async () => other.dispatchEvent(new dom.window.CompositionEvent('compositionend', { bubbles: true })));
  assert.equal(await page.press('k', { ctrlKey: true }, other), false, 'after composing, the bar’s again');
});

test('Tab with the command menu open and nothing in it is the browser’s, and the mode stays', async (t) => {
  const page = await home(t);
  await page.type('/zzz');
  assert.ok(page.container.querySelector('[role="listbox"]'));
  const before = page.label();
  assert.equal(await page.press('Tab'), true);
  assert.equal(page.label(), before);
});

test('results show under the text they answer, not under other text waiting for its own', async (t) => {
  const answers = new Map<string, () => void>();
  const search = ({ query }: { query: string }) =>
    new Promise<void>((resolve) => {
      answers.set(query, resolve);
    });
  const page = await home(t, {}, { search });
  await page.type('向量');
  await page.press('Enter');
  await act(async () => answers.get('向量')?.());
  await settle();
  assert.deepEqual(page.titles(), [`${HIT.title}：向量`]);
  await page.type('数据库');
  assert.deepEqual(page.titles(), [], 'the answer to 向量 is not shown under 数据库');
  await page.press('Enter');
  assert.deepEqual(page.titles(), [], 'nor while 数据库 is searched');
  await act(async () => answers.get('数据库')?.());
  await settle();
  assert.deepEqual(page.titles(), [`${HIT.title}：数据库`]);
});

/** A paste or drop of these files, as the browser hands it over. */
function carrying(type: 'paste' | 'drop' | 'dragover', files: File[]) {
  const event = new dom.window.Event(type, { bubbles: true, cancelable: true });
  const data = { files, types: ['Files'], getData: () => '' };
  Object.defineProperty(event, type === 'paste' ? 'clipboardData' : 'dataTransfer', { value: data });
  return event;
}

test('a pasted or dropped file waits under the field and makes the mode save; removing it goes back', async (t) => {
  const page = await home(t);
  const image = new dom.window.File(['png'], 'screen.png', { type: 'image/png' });
  await act(async () => page.field.dispatchEvent(carrying('paste', [image])));
  assert.equal(page.label(), zh['command.mode.save'], 'has_files: save (D06)');
  assert.deepEqual(
    [...page.container.querySelectorAll('.cmd__files .tag')].map((tag) => tag.firstElementChild?.textContent),
    ['screen.png'],
  );
  const remove = page.container.querySelector<HTMLButtonElement>('.tag__x');
  assert.equal(remove?.getAttribute('aria-label'), zh['command.attachment.remove']);
  await act(async () => remove?.click());
  assert.equal(page.label(), zh['command.mode.search']);
  const bar = page.container.querySelector('.cmd');
  const notes = new File(['# 笔记'], 'notes.md', { type: 'text/markdown' }); // a Blob the page's FormData takes
  assert.equal(bar?.dispatchEvent(carrying('dragover', [notes])), false, 'the bar takes files dragged over it');
  await act(async () => bar?.dispatchEvent(carrying('drop', [notes])));
  assert.equal(page.label(), zh['command.mode.save']);
  await page.press('Enter');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 0, 'saving is T001’s: nothing is searched');
  assert.equal(page.hint(), zh['command.upload.failed'], 'its file was asked to be uploaded (T033)');
});

test('a file added while a live search waits stops it: the text is now for saving', async (t) => {
  const page = await home(t);
  await page.type('向量数据库');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS - 1);
  await act(async () => page.field.dispatchEvent(carrying('paste', [new dom.window.File(['x'], 'a.txt')])));
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 0);
});

test('a search longer than the API takes is not sent, and the bar says why', async (t) => {
  const page = await home(t);
  assert.equal(SEARCH_QUERY_MAX, openapiQueryMax());
  await page.type(`/搜 ${'字'.repeat(SEARCH_QUERY_MAX + 1)}`);
  assert.equal(page.hint(), zh['search.too_long'].replace('{limit}', SEARCH_QUERY_MAX.toLocaleString('zh-CN')));
  await page.press('Enter');
  assert.equal(page.searches.length, 0);
  await page.type(`/搜 ${'字'.repeat(SEARCH_QUERY_MAX)}`);
  assert.equal(page.hint(), null);
  await page.press('Enter');
  assert.equal(page.searches.length, 1);
});

function openapiQueryMax(): number {
  const openapi = JSON.parse(readFileSync(new URL('../../../../contracts/openapi.json', import.meta.url), 'utf8')) as {
    components: { schemas: { SearchRequest: { properties: { query: { maxLength: number } } } } };
  };
  return openapi.components.schemas.SearchRequest.properties.query.maxLength;
}

test('Up and Down move through the results, and the field says which one it is on', async (t) => {
  const page = await home(t);
  await page.type('三条');
  await page.press('Enter');
  const list = page.container.querySelector('[role="listbox"]');
  assert.equal(list?.getAttribute('aria-label'), zh['command.mode.search']);
  assert.equal(page.field.getAttribute('aria-controls'), list?.id);
  const on = () => {
    const chosen = [...page.container.querySelectorAll('[role="option"]')].filter(
      (row) => row.getAttribute('aria-selected') === 'true',
    );
    assert.ok(chosen.length <= 1);
    assert.equal(page.field.getAttribute('aria-activedescendant') ?? null, chosen[0]?.id ?? null);
    return chosen[0]?.querySelector('.row__title')?.textContent ?? null;
  };
  assert.equal(on(), null);
  assert.equal(await page.press('ArrowUp'), false, 'the page took the key');
  assert.equal(on(), '3', 'Up from none: the last');
  assert.equal(await page.press('ArrowDown'), false);
  assert.equal(on(), '1', 'Down from the last: the first');
  await page.press('ArrowDown');
  assert.equal(on(), '2');
  await page.press('ArrowUp');
  assert.equal(on(), '1');
  await page.press('ArrowUp');
  assert.equal(on(), '3');
  await page.type('三条结果');
  await page.press('Enter');
  assert.deepEqual(page.titles(), ['1', '2', '3']);
  assert.equal(on(), null, 'other text starts again from none');
});

test('the first Escape closes the results and keeps the text; the second clears it', async (t) => {
  const page = await home(t);
  await page.type('向量');
  await page.press('Enter');
  assert.equal(page.titles().length, 1);
  assert.equal(await page.press('Escape'), false);
  assert.deepEqual(page.titles(), []);
  assert.equal(page.field.value, '向量');
  assert.equal(page.field.getAttribute('aria-controls'), null);
  assert.equal(await page.press('ArrowDown'), true, 'no list: the key is the field’s');
  assert.equal(await page.press('Escape'), false);
  assert.equal(page.field.value, '');
  await page.type('服务出错');
  await page.press('Enter');
  assert.ok(page.alert());
  assert.equal(await page.press('ArrowDown'), true, 'a failure has nothing to move through');
  await page.press('Escape');
  assert.equal(page.alert(), null, 'Escape closes the failure too');
  assert.equal(page.field.value, '服务出错');
  await page.type('数据库');
  await page.press('Enter');
  assert.deepEqual(page.titles(), [`${HIT.title}：数据库`], 'new text shows its results again');
});

test('with no results there is nothing to move through: Up and Down are the field’s, and Escape still closes', async (t) => {
  const page = await home(t);
  await page.type('无结果');
  await page.press('Enter');
  const empty = () => [...page.container.querySelectorAll('p')].some((p) => p.textContent === zh['search.empty']);
  assert.equal(empty(), true);
  assert.equal(await page.press('ArrowDown'), true);
  assert.equal(await page.press('ArrowUp'), true);
  assert.equal(page.field.getAttribute('aria-activedescendant'), null);
  assert.equal(await page.press('Escape'), false);
  assert.equal(empty(), false);
  assert.equal(page.field.value, '无结果');
});

test('Escape closes this answer only: the same text searched again shows its new answer, or its failure', async (t) => {
  const page = await home(t);
  await page.type('向量');
  await page.press('Enter');
  await page.press('Escape');
  assert.deepEqual(page.titles(), []);
  await page.press('Enter');
  assert.deepEqual(page.titles(), [`${HIT.title}：向量`], 'searched again: shown');
  await page.press('Escape');
  await page.type('');
  await page.type('向量');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS);
  assert.deepEqual(page.titles(), [`${HIT.title}：向量`], 'cleared and typed again: shown');
  await page.type('服务出错');
  await page.press('Enter');
  await page.press('Escape');
  assert.equal(page.alert(), null);
  await page.press('Enter');
  assert.ok(page.alert()?.querySelector('button'), 'failed again: said again, with Retry');
});

test('Up from none stands on the last of two results, and Down on the first', async (t) => {
  const page = await home(t);
  await page.type('两条');
  await page.press('Enter');
  const on = () => page.container.querySelector('[role="option"][aria-selected="true"] .row__title')?.textContent;
  await page.press('ArrowUp');
  assert.equal(on(), '2');
  await page.press('ArrowDown');
  assert.equal(on(), '1');
  await page.press('Escape');
  await page.press('Enter');
  await page.press('ArrowDown');
  assert.equal(on(), '1', 'Down from none: the first');
});

test('a result chosen with the arrows is opened by Enter; each row links to its reader; a secret is not opened here', async (t) => {
  const page = await home(t);
  await page.type('两条');
  await page.press('Enter');
  const asked = () => page.asked.filter((each) => each.path === '/search').length;
  const links = [...page.container.querySelectorAll<HTMLAnchorElement>('[role="option"] a.row__link')];
  // Reached from the field by the arrows, not by Tab (ADR-077).
  assert.deepEqual(
    links.map((link) => [link.getAttribute('href'), link.tabIndex]),
    [1, 2].map((n) => [`/item/${HIT.resource_id.slice(0, -1)}${n}`, -1]),
  );
  // None chosen: Enter searches again, as it did, and the page stays.
  const first = asked();
  await page.press('Enter');
  assert.equal(dom.window.location.pathname, '/');
  assert.equal(asked(), first + 1, 'searched again');
  const searches = asked();
  await page.press('ArrowDown');
  await page.press('ArrowDown');
  await page.press('Enter');
  assert.equal(dom.window.location.pathname, `/item/${HIT.resource_id.slice(0, -1)}2`);
  assert.equal(asked(), searches, 'opened, not searched');
  await unmount();
  // A secret is the vault's (T044): no link, and Enter with it chosen searches as before.
  const again = await home(t);
  await again.type('VPN');
  await again.press('Enter');
  assert.equal(again.container.querySelector('[role="option"] a.row__link')?.outerHTML ?? null, null);
  const before = again.asked.filter((each) => each.path === '/search').length;
  await again.press('ArrowDown');
  await again.press('Enter');
  assert.equal(dom.window.location.pathname, '/');
  assert.equal(again.asked.filter((each) => each.path === '/search').length, before + 1);
});

test('with a result chosen, Tab to save closes the results and Enter saves, as the label says (ADR-077)', async (t) => {
  const page = await home(t);
  await page.type('两条');
  await page.press('Enter');
  await page.press('ArrowDown');
  assert.equal(page.container.querySelector('[aria-selected="true"] .row__title')?.textContent, '1');
  await page.press('Tab');
  assert.equal(page.label(), zh['command.mode.save']);
  assert.equal(page.container.querySelectorAll('[role="option"]').length, 0, 'no results in save mode');
  await page.press('Enter');
  assert.equal(dom.window.location.pathname, '/');
  assert.deepEqual(
    page.asked
      .filter((each) => each.path === '/ingestions')
      .map((each) => (each.body as { input_text: string }).input_text),
    ['两条'],
  );
});

test('a new answer to the same text starts from none: the field never points at a row that is gone', async (t) => {
  const page = await home(t);
  await page.type('变少');
  await page.press('Enter');
  await page.press('ArrowUp');
  assert.equal(page.container.querySelector('[aria-selected="true"] .row__title')?.textContent, '3');
  await page.press('Escape'); // closed: Enter searches again (with a row chosen it opens it, ADR-077)
  await page.press('Enter');
  assert.deepEqual(page.titles(), ['1']);
  assert.equal(page.field.getAttribute('aria-activedescendant'), null);
  assert.equal(page.container.querySelector('[aria-selected="true"]'), null);
});

test('Enter on a slash word no command matches searches the text and closes the menu: the keys are the results’', async (t) => {
  const page = await home(t);
  await page.type('/zzz');
  assert.ok(page.container.querySelector('.menu__list'), 'the menu is open, with nothing in it');
  await page.press('Enter');
  assert.deepEqual(
    page.searches.map((s) => s.body),
    [{ query: '/zzz', mode: 'keyword', scope: 'all' }],
  );
  assert.equal(page.container.querySelector('.menu__list'), null, 'the menu closed');
  const list = page.container.querySelector('ul.list[role="listbox"]');
  assert.ok(list);
  assert.equal(page.field.getAttribute('aria-controls'), list.id);
  assert.equal(await page.press('ArrowDown'), false);
  assert.equal(page.field.getAttribute('aria-activedescendant'), list.querySelector('[role="option"]')?.id);
  await page.press('Escape');
  assert.deepEqual(page.titles(), []);
  assert.equal(page.field.value, '/zzz');
  await page.press('Escape');
  assert.equal(page.field.value, '');
});

test('preferences answered in another shape than the contract’s leave the defaults: an email is not searched', async (t) => {
  const withoutLocale = Object.fromEntries(Object.entries(SAVED).filter(([field]) => field !== 'locale'));
  for (const body of [
    { ...SAVED, auto_encrypt_weak: null },
    null,
    [],
    { short_text_enter: 'memo' },
    { ...SAVED, auto_encrypt_weak: 'prompt', short_text_enter: 'later' }, // one field right is not enough
    { ...withoutLocale, auto_encrypt_weak: 'prompt' }, // both right, but not the whole of Preferences
    { ...SAVED, auto_encrypt_weak: 'prompt', theme: 'dark' }, // both right, and a field Preferences does not have
    { ...withoutLocale, auto_encrypt_weak: 'prompt', theme: 'dark' }, // as many fields, one of them not its own
  ]) {
    const page = await home(t, {}, { preferencesBody: body });
    await page.type('name@example.com');
    assert.equal(page.label(), zh['command.mode.secret'], JSON.stringify(body));
    await page.press('Enter');
    assert.equal(page.searches.length, 0, JSON.stringify(body));
    await page.type('周三前过一遍文案');
    await page.press('Enter');
    assert.deepEqual(
      page.searches.map((s) => s.body),
      [{ query: '周三前过一遍文案', mode: 'keyword', scope: 'all' }],
      JSON.stringify(body),
    );
    await unmount();
  }
});

test('text an input method is composing is not searched however long it rests; the composed text is, once', async (t) => {
  const page = await home(t);
  const compose = (type: 'compositionstart' | 'compositionend') =>
    act(async () => page.field.dispatchEvent(new dom.window.CompositionEvent(type, { bubbles: true })));
  await compose('compositionstart');
  await page.type('xiang');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  await page.type('xiangliang');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 0);
  await page.type('向量');
  await compose('compositionend');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS - 1);
  assert.equal(page.searches.length, 0, 'it rests from the end of the composition');
  await page.wait(1);
  assert.deepEqual(
    page.searches.map((s) => s.body),
    [{ query: '向量', mode: 'keyword', scope: 'all' }],
  );
});

test('the result Up and Down stand on is scrolled into sight', async (t) => {
  const scrolled: string[] = [];
  const prototype = dom.window.HTMLElement.prototype as unknown as {
    scrollIntoView: ((options?: unknown) => void) | undefined;
  };
  const original = prototype.scrollIntoView;
  prototype.scrollIntoView = function (this: HTMLElement, options?: unknown) {
    scrolled.push(`${this.querySelector('.row__title')?.textContent ?? ''} ${JSON.stringify(options)}`);
  };
  try {
    const page = await home(t);
    page.field.focus();
    await page.type('三条');
    await page.press('Enter');
    await page.press('ArrowUp');
    await page.press('ArrowDown');
    assert.deepEqual(scrolled, ['3 {"block":"nearest"}', '1 {"block":"nearest"}']);
    assert.ok(document.activeElement === page.field, 'the focus stays in the field'); // (no jsdom node in a diff)
  } finally {
    prototype.scrollIntoView = original;
  }
});

test('the fields the bar requires of the preferences are those the contract requires', () => {
  const openapi = JSON.parse(readFileSync(new URL('../../../../contracts/openapi.json', import.meta.url), 'utf8')) as {
    components: {
      schemas: {
        Preferences: { required: string[]; properties: Record<string, unknown>; additionalProperties: boolean };
      };
    };
  };
  const { required, properties, additionalProperties } = openapi.components.schemas.Preferences;
  assert.deepEqual([...PREFERENCES_REQUIRED].sort(), [...required].sort());
  assert.deepEqual(Object.keys(properties).sort(), [...required].sort(), 'every field it has is required');
  assert.equal(additionalProperties, false);
  assert.deepEqual(Object.keys(SAVED).sort(), [...PREFERENCES_REQUIRED].sort());
});

test('a cleared bar drops Tab’s choice: the next short text is a memo again, and is not searched', async (t) => {
  const page = await home(t, { short_text_enter: 'memo' });
  await page.type('周三前过一遍文案');
  await page.press('Tab');
  assert.equal(page.label(), zh['command.mode.search']);
  await page.press('Enter');
  assert.equal(page.searches.length, 1);
  await page.press('Escape'); // the results close
  await page.press('Escape'); // the text clears
  assert.equal(page.field.value, '');
  await page.type('周四开会');
  assert.equal(page.label(), zh['command.mode.memo']);
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 1);
});

test('removing the last file from an empty bar drops Tab’s choice too: the next short text is a memo', async (t) => {
  const page = await home(t, { short_text_enter: 'memo' });
  await act(async () => page.field.dispatchEvent(carrying('paste', [new dom.window.File(['x'], 'a.txt')])));
  await page.type('周三前过一遍文案');
  await page.press('Tab');
  assert.equal(page.label(), zh['command.mode.search']);
  await page.type('');
  await act(async () => page.container.querySelector<HTMLButtonElement>('.tag__x')?.click());
  await page.type('周四开会');
  assert.equal(page.label(), zh['command.mode.memo']);
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 0);
});

/** Preferences held back until the test lets them come. */
function heldBack() {
  let answer: () => void = () => undefined;
  const preferences = new Promise<void>((resolve) => {
    answer = resolve;
  });
  const come = async () => {
    await act(async () => answer());
    await settle();
  };
  return { preferences, come };
}

test('Enter pressed before the preferences come searches once they have, if the text and the action are the same', async (t) => {
  const held = heldBack();
  const page = await home(t, {}, { preferences: held.preferences });
  await page.type('/搜 github');
  assert.equal(page.label(), zh['command.mode.search']);
  await page.press('Enter');
  assert.equal(page.searches.length, 0, 'not yet');
  await held.come();
  assert.deepEqual(
    page.searches.map((s) => s.body),
    [{ query: 'github', mode: 'keyword', scope: 'all' }],
  );
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 1, 'once');
  await page.type('/搜 gitlab');
  await page.type('/搜 github');
  assert.equal(page.searches.length, 1, 'once only: the same text again is not that Enter again');
});

test('Enter pressed before the preferences come is dropped if the text changed, or the preferences make it a memo', async (t) => {
  const changed = heldBack();
  let page = await home(t, {}, { preferences: changed.preferences });
  await page.type('/搜 github');
  await page.press('Enter');
  await page.type('/搜 gitlab');
  await changed.come();
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 0, 'the text Enter was pressed on is gone');
  await unmount();

  const memo = heldBack();
  page = await home(t, { short_text_enter: 'memo' }, { preferences: memo.preferences });
  await page.type('周三前过一遍文案');
  await page.press('Enter');
  await memo.come();
  assert.equal(page.label(), zh['command.mode.memo']);
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 0, 'Enter keeps a memo now: nothing is searched');
  await unmount();

  const prompted = heldBack();
  page = await home(t, { auto_encrypt_weak: 'prompt' }, { preferences: prompted.preferences });
  await page.type('name@example.com');
  assert.equal(page.label(), zh['command.mode.secret'], 'by the defaults, an email is encrypted');
  await page.press('Enter');
  await prompted.come();
  assert.equal(page.label(), zh['command.mode.search'], 'only prompted now');
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 0, 'Enter was pressed to encrypt it: it is not searched');
});

test('Tab pressed before the preferences come leaves only the modes they allow: memo and search', async (t) => {
  const held = heldBack();
  const page = await home(t, { short_text_enter: 'memo' }, { preferences: held.preferences });
  await page.type('周三前过一遍文案');
  await page.press('Tab');
  assert.equal(page.label(), zh['command.mode.save'], 'by the defaults, short text is searched: Tab goes to save');
  await held.come();
  assert.equal(page.label(), zh['command.mode.memo'], 'save is no choice for a memo: the memo it is detected as');
  await page.press('Tab');
  assert.equal(page.label(), zh['command.mode.search']);
  await page.press('Tab');
  assert.equal(page.label(), zh['command.mode.memo']);
});

test('an Enter kept for the preferences waits for a composition too, and then searches once', async (t) => {
  const held = heldBack();
  const page = await home(t, {}, { preferences: held.preferences });
  const compose = (type: 'compositionstart' | 'compositionend') =>
    act(async () => page.field.dispatchEvent(new dom.window.CompositionEvent(type, { bubbles: true })));
  await page.type('向量');
  await page.press('Enter');
  await compose('compositionstart');
  await held.come();
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 0, 'composing: nothing yet');
  await page.type('向量'); // the composition given up: the text as it was
  await compose('compositionend');
  assert.deepEqual(
    page.searches.map((s) => s.body),
    [{ query: '向量', mode: 'keyword', scope: 'all' }],
  );
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 1, 'the Enter overtook the live search the composition’s end started');
});

test('clearing the text with files still attached drops Tab’s choice: save, with the files kept', async (t) => {
  const page = await home(t);
  await act(async () => page.field.dispatchEvent(carrying('paste', [new dom.window.File(['x'], 'a.txt')])));
  await page.type('说明文字');
  await page.press('Tab');
  assert.equal(page.label(), zh['command.mode.search']);
  await page.type('');
  assert.equal(page.label(), zh['command.mode.save']);
  assert.equal(page.container.querySelectorAll('.cmd__files .tag').length, 1);
  await page.wait(LIVE_SEARCH_DEBOUNCE_MS * 2);
  assert.equal(page.searches.length, 0);
});
