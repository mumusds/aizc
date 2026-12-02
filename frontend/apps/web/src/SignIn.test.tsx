import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { I18nProvider } from './I18nProvider.tsx';
import { catalogs } from './i18n.ts';
import { Root } from './Root.tsx';
import { SessionProvider, useSession } from './session.tsx';

const { document } = dom.window;
const original = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = original;
});
const zh = catalogs['zh-CN'];
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

/** Serves currentUser with `me`, and login with each of `logins` in turn. */
function server(me: Response, ...logins: (() => Response)[]) {
  globalThis.fetch = (async (url: string) => {
    if (url.endsWith('/auth/me')) return me.clone();
    const next = logins.shift();
    if (!next) throw new Error(`unexpected ${url}`);
    return next();
  }) as typeof fetch;
}

async function open() {
  dom.window.history.replaceState(null, '', '/settings');
  const container = document.body.appendChild(document.createElement('div'));
  await act(async () =>
    createRoot(container).render(
      <I18nProvider initial="zh-CN">
        <SessionProvider>
          <Root />
        </SessionProvider>
      </I18nProvider>,
    ),
  );
  return container;
}

async function submit(container: HTMLElement, username: string, password: string) {
  const [user, secret] = [...container.querySelectorAll('input')];
  assert.ok(user && secret);
  const set = (input: HTMLInputElement, value: string) => {
    Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, 'value')?.set?.call(input, value);
    input.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
  };
  await act(async () => {
    set(user, username);
    set(secret, password);
  });
  await act(async () => container.querySelector<HTMLButtonElement>('button[type="submit"]')?.click());
}

test('signed out, the page moves to /login; each failure says what it can, and success goes home', async () => {
  server(
    json(401, { error: { code: 'not_authenticated' } }),
    () => json(401, { error: { code: 'invalid_credentials' } }),
    () => json(429, { error: { code: 'rate_limited' } }),
    () => json(500, { error: { code: 'internal' } }),
    () => {
      throw new TypeError('offline');
    },
    () => json(200, { username: 'u', csrf_token: 't', locale: 'en' }),
  );
  const container = await open();
  assert.equal(dom.window.location.pathname, '/login');
  const alert = () => container.querySelector('[role="alert"]')?.textContent;
  await submit(container, ' ', 'x');
  assert.equal(alert(), zh['auth.fill']);
  for (const expected of ['auth.failed', 'auth.too_many', 'auth.unavailable', 'auth.unavailable'] as const) {
    await submit(container, 'u', 'p');
    assert.equal(alert(), zh[expected]);
  }
  await submit(container, 'u', 'p');
  assert.equal(dom.window.location.pathname, '/');
  assert.equal(container.querySelector('h1')?.textContent, catalogs.en['app.full_name'], "the user's own language");
});

test('the sign-in page offers the other language in its own name, and the other theme', async () => {
  server(json(401, { error: { code: 'not_authenticated' } }));
  const container = await open();
  const english = container.querySelector<HTMLButtonElement>('.auth__switches button[lang="en"]');
  assert.equal(english?.textContent, 'English');
  await act(async () => english?.click());
  assert.equal(container.querySelector('h1')?.textContent, catalogs.en['auth.login']);
  const root = document.documentElement;
  delete root.dataset.theme;
  const theme = [...container.querySelectorAll<HTMLButtonElement>('.auth__switches button')].at(-1);
  await act(async () => theme?.click());
  const first = root.dataset.theme;
  await act(async () => theme?.click());
  assert.notEqual(root.dataset.theme, first);
  assert.ok(first === 'dark' || first === 'light');
});

test('when the server ends the session, the sign-in page says so', async () => {
  server(json(200, { username: 'u', csrf_token: 't', locale: 'zh-CN' }));
  let end: (() => void) | undefined;
  function Probe() {
    end = useSession().ended;
    return null;
  }
  dom.window.history.replaceState(null, '', '/');
  const container = document.body.appendChild(document.createElement('div'));
  await act(async () =>
    createRoot(container).render(
      <I18nProvider initial="zh-CN">
        <SessionProvider>
          <Probe />
          <Root />
        </SessionProvider>
      </I18nProvider>,
    ),
  );
  assert.equal(container.querySelector('h1')?.textContent, zh['app.full_name']);
  await act(async () => end?.());
  assert.equal(dom.window.location.pathname, '/login');
  assert.equal(container.querySelector('[role="alert"]')?.textContent, zh['auth.session_ended']);
});
