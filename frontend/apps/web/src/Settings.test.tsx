import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { catalogs } from './i18n.ts';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';

// The failures the end-to-end tests cannot bring about: the server refusing or unreachable at each step.
const { document } = dom.window;
const original = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = original;
});
const zh = catalogs['zh-CN'];
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const ME = { username: 'lin', csrf_token: 't', locale: 'zh-CN' };

/** Answers currentUser, then each other request with the next of `answers`. */
function server(...answers: (() => Response)[]) {
  const asked: string[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (url.endsWith('/auth/me')) return json(200, ME);
    asked.push(`${init?.method} ${url}`);
    const next = answers.shift();
    if (!next) throw new Error(`unexpected ${url}`);
    return next();
  }) as typeof fetch;
  return asked;
}

async function openSettings() {
  dom.window.history.replaceState(null, '', '/settings');
  const container = document.body.appendChild(document.createElement('div'));
  await act(async () =>
    createRoot(container).render(
      <Providers locale="zh-CN">
        <Root />
      </Providers>,
    ),
  );
  return container;
}
const click = (element: Element | null | undefined) =>
  act(async () => {
    (element as HTMLElement | null)?.click();
  });
const button = (container: Element, name: string) =>
  [...container.querySelectorAll('button')].find((b) => b.textContent === name);
const notices = () => [...document.querySelectorAll('.toast')].map((t) => t.textContent);

test('a language that cannot be saved goes back, and a notice says so; a session gone shows the sign-in page', async () => {
  const asked = server(
    () => json(500, { error: { code: 'internal' } }),
    () => json(401, { error: { code: 'not_authenticated' } }),
  );
  const container = await openSettings();
  await click(container.querySelector('.language-switcher button[lang="en"]'));
  assert.deepEqual(asked, ['PUT /api/v1/settings/preferences']);
  assert.equal(container.querySelector('h1')?.textContent, zh['nav.settings'], 'back to Chinese');
  assert.ok(notices().includes(zh['settings.not_saved']));
  await click(container.querySelector('.language-switcher button[lang="en"]'));
  assert.equal(dom.window.location.pathname, '/login');
  assert.equal(container.querySelector('[role="alert"]')?.textContent, zh['auth.session_ended']);
});

test('a password change the server refuses or never gets says why, in the dialog', async () => {
  server(
    () => json(429, { error: { code: 'rate_limited' } }),
    () => {
      throw new TypeError('offline');
    },
    () => json(200, { ok: true }),
  );
  const container = await openSettings();
  await click(button(container, zh['settings.account.change_password']));
  const dialog = document.querySelector('[role="dialog"]');
  assert.ok(dialog);
  const [current, fresh, again] = [...dialog.querySelectorAll('input')];
  const set = (input: HTMLInputElement | undefined, value: string) => {
    Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, 'value')?.set?.call(input, value);
    input?.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
  };
  await act(async () => {
    set(current, 'old one');
    set(fresh, 'a new password, long enough');
    set(again, 'a new password, long enough');
  });
  const submit = button(dialog, zh['settings.password.submit']);
  await click(submit);
  assert.equal(dialog.querySelector('[role="alert"]')?.textContent, zh['auth.too_many']);
  await click(submit);
  assert.equal(dialog.querySelector('[role="alert"]')?.textContent, zh['auth.unavailable']);
  await click(submit);
  assert.equal(document.querySelector('[role="dialog"]'), null);
  assert.ok(notices().includes(zh['settings.password.changed']));
});

test('when the server cannot sign this device out, it stays, says so, and can try again', async () => {
  server(
    () => json(503, { error: { code: 'unavailable' } }),
    () => json(200, { ok: true }),
  );
  const container = await openSettings();
  const out = button(container, zh['settings.account.sign_out']);
  await click(out);
  assert.equal(dom.window.location.pathname, '/settings');
  assert.ok(notices().includes(zh['auth.unavailable']));
  assert.equal(out?.disabled, false);
  await click(out);
  assert.equal(dom.window.location.pathname, '/login');
});
