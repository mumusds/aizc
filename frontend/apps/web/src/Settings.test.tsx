import { appearanceRead, dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { catalogs } from './i18n.ts';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';
import { LanguageSwitcher } from './LanguageSwitcher.tsx';
import { AUTH_TURN_MS, useApi, useSession } from './session.tsx';

// The failures the end-to-end tests cannot bring about: the server refusing or unreachable at each step.
const { document } = dom.window;
const original = globalThis.fetch;
// Requests a test left unanswered, and answers whose body it left unfinished, fail when it ends: sign-ins and
// sign-outs go one at a time for the whole page (session.tsx), so one left waiting would hold the next test's back.
const unanswered: (() => void)[] = [];
afterEach(() => {
  globalThis.fetch = original;
  for (const fail of unanswered.splice(0)) fail();
});
const zh = catalogs['zh-CN'];
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const ME = { username: 'lin', csrf_token: 't', locale: 'zh-CN' };

/** Answers currentUser and the appearance's read (nothing saved), then each other request with the next of `answers`. */
function server(...answers: (() => Response)[]) {
  const asked: string[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (url.endsWith('/auth/me')) return json(200, ME);
    if (appearanceRead(url, init)) return json(200, {});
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

/** A request the test answers when it chooses: what was asked, and how to answer it. */
interface Asked {
  method: string;
  url: string;
  body: unknown;
  token: string | undefined;
  answer: (response: Response) => void;
  /** Answers yes (status 200, headers sent) with a body that does not end: giving the request up errors it, and
   * so does calling what it returns (the connection breaks). */
  stall: () => () => void;
}
/** What `me()` gives for a currentUser that waits in `asked` like any other request. */
const WAIT = Symbol('wait');

/**
 * Answers currentUser at once (with `me()` at the time), and the appearance's read (nothing saved); every other request
 * waits in `asked` for the test.
 */
function waitingServer(me: () => unknown = () => ME) {
  const asked: Asked[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (init?.signal?.aborted) throw new DOMException('given up', 'AbortError'); // given up before it was sent
    if (appearanceRead(url, init)) return json(200, {});
    const who = url.endsWith('/auth/me') ? me() : undefined;
    if (who !== undefined && who !== WAIT) return json(200, who);
    return new Promise<Response>((answer, fail) => {
      // A request given up fails as fetch fails then.
      init?.signal?.addEventListener('abort', () => fail(new DOMException('given up', 'AbortError')));
      unanswered.push(() => fail(new TypeError('the test is over')));
      const stall = () => {
        let breakIt = () => {};
        const body = new ReadableStream({
          start(stream) {
            init?.signal?.addEventListener('abort', () => stream.error(new DOMException('given up', 'AbortError')));
            unanswered.push(() => stream.error(new TypeError('the test is over')));
            breakIt = () => stream.error(new TypeError('the connection broke'));
          },
        });
        answer(new Response(body, { status: 200, headers: { 'content-type': 'application/json' } }));
        return () => breakIt();
      };
      asked.push({
        method: init?.method ?? 'GET',
        url,
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
        token: (init?.headers as Record<string, string> | undefined)?.['X-CSRF-Token'],
        answer,
        stall,
      });
    });
  }) as typeof fetch;
  return asked;
}
const settle = () => act(() => new Promise((done) => setTimeout(done, 0)));

test('languages chosen in a row are saved one at a time, in order; the page ends as the server has it', async () => {
  const asked = waitingServer();
  const container = await openSettings();
  const en = container.querySelector('.language-switcher button[lang="en"]');
  const zhButton = container.querySelector('.language-switcher button[lang="zh-CN"]');
  await click(en);
  await click(zhButton);
  await click(en);
  assert.equal(asked.length, 1, 'one at a time: the later choices wait');
  assert.deepEqual(asked[0]?.body, { locale: 'en' });
  asked[0]?.answer(json(200, {}));
  await settle();
  // zh-CN was overtaken by en again before its turn: only the latest is sent.
  assert.equal(asked.length, 2);
  assert.deepEqual(asked[1]?.body, { locale: 'en' });
  asked[1]?.answer(json(500, { error: { code: 'internal' } }));
  await settle();
  // The last save failed: the page goes back to what the server has (the first en), and says so.
  assert.equal(container.querySelector('h1')?.textContent, catalogs.en['nav.settings']);
  assert.ok(notices().includes(catalogs.en['settings.not_saved']));
});

test('a save overtaken by a later choice changes nothing when it fails: the later one is saved', async () => {
  const asked = waitingServer();
  const container = await openSettings();
  await click(container.querySelector('.language-switcher button[lang="en"]'));
  await click(container.querySelector('.language-switcher button[lang="zh-CN"]'));
  // This page's own notices: other tests' pages stay in the document with theirs.
  const shown = () => [...container.querySelectorAll('.toast')].map((toast) => toast.textContent);
  asked[0]?.answer(json(500, { error: { code: 'internal' } }));
  await settle();
  assert.deepEqual(shown(), [], 'nothing to say: Chinese is still wanted');
  assert.deepEqual(asked[1]?.body, { locale: 'zh-CN' });
  asked[1]?.answer(json(200, {}));
  await settle();
  assert.equal(container.querySelector('h1')?.textContent, zh['nav.settings']);
  assert.deepEqual(shown(), []);
});

test('a 401 answering a request of an earlier session does not end the one signed in since', async () => {
  const asked = waitingServer();
  let probe: { call: ReturnType<typeof useApi>; session: ReturnType<typeof useSession> } | undefined;
  function Probe() {
    probe = { call: useApi(), session: useSession() };
    return null;
  }
  const container = document.body.appendChild(document.createElement('div'));
  await act(async () =>
    createRoot(container).render(
      <Providers locale="zh-CN">
        <Probe />
      </Providers>,
    ),
  );
  let late: Promise<unknown> | undefined;
  await act(async () => {
    late = probe?.call('PUT', '/settings/preferences', { locale: 'en' }).catch((failure: unknown) => failure);
  });
  let out: Promise<boolean> | undefined;
  await act(async () => {
    out = probe?.session.signOut();
  });
  asked[1]?.answer(json(200, { ok: true }));
  await act(async () => out);
  let back: Promise<void> | undefined;
  await act(async () => {
    back = probe?.session.signIn('lin', 'p');
  });
  asked[2]?.answer(json(200, { ...ME, csrf_token: 'second' }));
  await act(async () => back);
  asked[0]?.answer(json(401, { error: { code: 'not_authenticated' } }));
  await act(async () => void (await late));
  assert.equal(probe?.session.session.state, 'in', 'the new session goes on');
  await act(async () => void probe?.call('POST', '/auth/logout').catch(() => undefined));
  assert.equal(asked[3]?.token, 'second', "writes still carry the new session's token");
});

test('while a password change is on its way the dialog stays and its fields hold; the answer then closes it', async () => {
  const asked = waitingServer();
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
  await click(button(dialog, zh['settings.password.submit']));
  assert.equal(asked.length, 1);
  await act(async () => {
    dialog.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  });
  const cancel = button(dialog, zh['common.cancel']);
  assert.equal(cancel?.disabled, true);
  await click(cancel);
  await click(dialog.querySelector(`button[aria-label="${zh['common.close']}"]`));
  assert.ok(dialog.isConnected, 'Escape, Cancel and the close button wait for the answer');
  assert.ok([current, fresh, again].every((input) => input?.readOnly));
  asked[0]?.answer(json(200, { ok: true }));
  await settle();
  assert.equal(document.querySelector('[role="dialog"]'), null);
  assert.ok(notices().includes(zh['settings.password.changed']));
});

test('a new password is counted in characters, as the API counts them: 11 emoji are too short, 12 are enough', async () => {
  const asked = waitingServer();
  const container = await openSettings();
  await click(button(container, zh['settings.account.change_password']));
  const dialog = document.querySelector('[role="dialog"]');
  assert.ok(dialog);
  const [current, fresh, again] = [...dialog.querySelectorAll('input')];
  const set = (input: HTMLInputElement | undefined, value: string) => {
    Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, 'value')?.set?.call(input, value);
    input?.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
  };
  const eleven = '😀'.repeat(11); // 22 UTF-16 units
  await act(async () => {
    set(current, 'old one');
    set(fresh, eleven);
    set(again, eleven);
  });
  await click(button(dialog, zh['settings.password.submit']));
  assert.equal(asked.length, 0, 'not sent');
  assert.equal(fresh?.getAttribute('aria-invalid'), 'true');
  const twelve = '😀'.repeat(12);
  await act(async () => {
    set(fresh, twelve);
    set(again, twelve);
  });
  await click(button(dialog, zh['settings.password.submit']));
  assert.deepEqual(asked[0]?.body, { current_password: 'old one', new_password: twelve });
  asked[0]?.answer(json(200, { ok: true }));
  await settle();
});

/** The session and the API as a page has them, with the language switcher beside: for the orders a page cannot force. */
async function probePage() {
  const probe: { call?: ReturnType<typeof useApi>; session?: ReturnType<typeof useSession> } = {};
  function Probe() {
    probe.call = useApi();
    probe.session = useSession();
    return <LanguageSwitcher />;
  }
  const container = document.body.appendChild(document.createElement('div'));
  await act(async () =>
    createRoot(container).render(
      <Providers locale="zh-CN">
        <Probe />
      </Providers>,
    ),
  );
  return { probe, container };
}

test("a language chosen in one session and still waiting is not sent in the next one's name", async () => {
  const asked = waitingServer();
  const { probe, container } = await probePage();
  await click(container.querySelector('.language-switcher button[lang="en"]'));
  await click(container.querySelector('.language-switcher button[lang="zh-CN"]')); // waits behind the first
  let out: Promise<boolean> | undefined;
  await act(async () => {
    out = probe.session?.signOut();
  });
  asked[1]?.answer(json(200, { ok: true }));
  await act(async () => out);
  let back: Promise<void> | undefined;
  await act(async () => {
    back = probe.session?.signIn('other', 'p');
  });
  asked[2]?.answer(json(200, { username: 'other', csrf_token: 'b', locale: 'en' }));
  await act(async () => back);
  asked[0]?.answer(json(200, {})); // the first session's save comes back: the choice behind it is not sent
  await settle();
  assert.deepEqual(
    asked.map(({ method, url }) => `${method} ${url}`),
    ['PUT /api/v1/settings/preferences', 'POST /api/v1/auth/logout', 'POST /api/v1/auth/login'],
  );
});

test('English, Chinese, English: when the first save fails, the last choice is still the one saved', async () => {
  const asked = waitingServer();
  const container = await openSettings();
  const shown = () => [...container.querySelectorAll('.toast')].map((toast) => toast.textContent);
  await click(container.querySelector('.language-switcher button[lang="en"]'));
  await click(container.querySelector('.language-switcher button[lang="zh-CN"]'));
  await click(container.querySelector('.language-switcher button[lang="en"]'));
  asked[0]?.answer(json(500, { error: { code: 'internal' } }));
  await settle();
  assert.deepEqual(asked[1]?.body, { locale: 'en' }, 'the last choice is sent; the overtaken one is not');
  asked[1]?.answer(json(200, {}));
  await settle();
  assert.equal(asked.length, 2);
  assert.equal(container.querySelector('h1')?.textContent, catalogs.en['nav.settings']);
  assert.deepEqual(shown(), []);
});

for (const [late, says] of [
  [401, 'already gone'],
  [200, 'done'],
] as const) {
  test(`a sign-in waits for the sign-out still on its way (answered ${says}), and then stands`, async () => {
    const asked = waitingServer();
    const { probe } = await probePage();
    // Each act() closes at once; the requests stay on their way until the test answers them.
    let out: Promise<boolean> | undefined;
    await act(async () => {
      out = probe.session?.signOut();
    });
    await act(async () => {
      void probe.call?.('PUT', '/settings/preferences', { locale: 'en' }).catch(() => undefined);
    });
    asked[1]?.answer(json(401, { error: { code: 'not_authenticated' } })); // the session ends meanwhile
    await settle();
    assert.equal(probe.session?.session.state, 'out');
    let back: Promise<void> | undefined;
    await act(async () => {
      back = probe.session?.signIn('lin', 'p');
    });
    await settle();
    // The sign-out's answer clears the session cookie: the sign-in goes only after it, so it cannot clear the new one.
    assert.equal(asked.length, 2, 'the sign-in waits');
    asked[0]?.answer(late === 401 ? json(401, { error: { code: 'not_authenticated' } }) : json(200, { ok: true }));
    let result: boolean | undefined;
    await act(async () => {
      result = await out;
    });
    assert.equal(result, false, 'the session it was for had already ended');
    await settle();
    assert.equal(asked[2]?.url, '/api/v1/auth/login');
    asked[2]?.answer(json(200, { ...ME, csrf_token: 'second' }));
    await act(async () => back);
    assert.equal(probe.session?.session.state, 'in');
    await act(async () => {
      void probe.call?.('POST', '/auth/logout').catch(() => undefined);
    });
    assert.equal(asked[3]?.token, 'second');
  });
}

test('a write refused for its CSRF token (another tab signed in again) asks who is signed in and takes that session', async () => {
  let me: unknown = ME;
  const asked = waitingServer(() => me);
  const { probe } = await probePage();
  me = { username: 'other', csrf_token: 'fresh', locale: 'zh-CN' }; // the cookie is now another session's
  let sent: Promise<unknown> | undefined;
  await act(async () => {
    sent = probe.call?.('PUT', '/settings/preferences', { locale: 'en' }).then(
      () => 'sent',
      (failure: unknown) => failure,
    );
  });
  asked[0]?.answer(json(403, { error: { code: 'csrf_failed' } }));
  let refused: unknown;
  await act(async () => {
    refused = await sent;
  });
  await settle();
  assert.notEqual(refused, 'sent', 'the write itself fails: the user does it again, seeing whose account it is');
  const session = probe.session?.session;
  assert.equal(session?.state === 'in' && session.user.username, 'other');
  await act(async () => {
    void probe.call?.('POST', '/auth/logout').catch(() => undefined);
  });
  assert.equal(asked[1]?.token, 'fresh');
});

test('when a CSRF refusal brings in another account, the open password form of the last one is gone', async () => {
  let me: unknown = ME;
  const asked = waitingServer(() => me);
  const container = await openSettings();
  await click(button(container, zh['settings.account.change_password']));
  const dialog = document.querySelector('[role="dialog"]');
  assert.ok(dialog);
  const inputs = [...dialog.querySelectorAll('input')];
  await act(async () => {
    for (const input of inputs) {
      Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, 'value')?.set?.call(
        input,
        'a password, long enough',
      );
      input.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
    }
  });
  me = { username: 'other', csrf_token: 'fresh', locale: 'zh-CN' }; // another tab signed in as someone else
  await click(button(dialog, zh['settings.password.submit']));
  asked[0]?.answer(json(403, { error: { code: 'csrf_failed' } }));
  await settle();
  assert.equal(dialog.isConnected, false, "the last account's form is gone");
  assert.ok(container.textContent?.includes('other'));
  await click(button(container, zh['settings.account.change_password']));
  const fresh = document.querySelector('[role="dialog"]');
  assert.ok(fresh);
  assert.deepEqual(
    [...fresh.querySelectorAll('input')].map((input) => input.value),
    ['', '', ''],
  );
});

test("a late 401 to an earlier session's save leaves the language of the session brought in since", async () => {
  let me: unknown = ME;
  const asked = waitingServer(() => me);
  const { probe, container } = await probePage();
  const pressed = () => container.querySelector('.language-switcher button[aria-pressed="true"]')?.getAttribute('lang');
  await click(container.querySelector('.language-switcher button[lang="en"]')); // A's save, on its way
  me = { username: 'other', csrf_token: 'fresh', locale: 'en' };
  let sent: Promise<unknown> | undefined;
  await act(async () => {
    sent = probe.call?.('POST', '/auth/logout').catch((failure: unknown) => failure);
  });
  asked[1]?.answer(json(403, { error: { code: 'csrf_failed' } })); // B comes in, in English
  await act(async () => sent);
  await settle();
  const session = probe.session?.session;
  assert.equal(session?.state === 'in' && session.user.username, 'other');
  asked[0]?.answer(json(401, { error: { code: 'not_authenticated' } })); // A's save answers last
  await settle();
  assert.equal(pressed(), 'en', "B's language stays");
  assert.equal(probe.session?.session.state, 'in');
});

test('sign-outs and sign-ins go one at a time: a second sign-out and a sign-in wait for the first answer', async () => {
  const asked = waitingServer();
  const { probe } = await probePage();
  let first: Promise<boolean> | undefined;
  let second: Promise<boolean> | undefined;
  let back: Promise<void> | undefined;
  await act(async () => {
    first = probe.session?.signOut();
    second = probe.session?.signOut();
    back = probe.session?.signIn('lin', 'p');
  });
  await settle();
  assert.deepEqual(
    asked.map(({ url }) => url),
    ['/api/v1/auth/logout'],
    'only the first is on its way',
  );
  asked[0]?.answer(json(200, { ok: true }));
  assert.equal(await act(async () => first), true);
  // The second one's turn comes after its session ended: it is not sent.
  assert.equal(await act(async () => second), false);
  await settle();
  assert.equal(asked[1]?.url, '/api/v1/auth/login', 'the sign-in goes next');
  asked[1]?.answer(json(200, { ...ME, csrf_token: 'third' }));
  await act(async () => back);
  assert.equal(probe.session?.session.state, 'in');
  assert.equal(asked.length, 2);
});

test('a sign-out whose turn comes after another account came in is not sent', async () => {
  let me: unknown = ME;
  const asked = waitingServer(() => me);
  const { probe } = await probePage();
  // A write finds the cookie is another session's (another tab): the page asks who is signed in, in a turn of its own.
  me = WAIT;
  let write: Promise<unknown> | undefined;
  await act(async () => {
    write = probe.call?.('PUT', '/settings/preferences', { locale: 'en' }).catch((failure: unknown) => failure);
  });
  asked[0]?.answer(json(403, { error: { code: 'csrf_failed' } }));
  await act(async () => write);
  await settle();
  assert.equal(asked[1]?.url, '/api/v1/auth/me');
  // The user signs out meanwhile: the sign-out waits its turn behind the check.
  let out: Promise<boolean> | undefined;
  await act(async () => {
    out = probe.session?.signOut();
  });
  asked[1]?.answer(json(200, { username: 'other', csrf_token: 'fresh', locale: 'zh-CN' })); // B came in
  assert.equal(await act(async () => out), false);
  await settle();
  assert.equal(asked.length, 2, "no sign-out was sent in the new account's name");
  const session = probe.session?.session;
  assert.equal(session?.state === 'in' && session.user.username, 'other');
});

// Twenty seconds (docs: AUTH_TURN_MS), written out here so that a longer or missing limit fails the test.
const TURN_MS = 20_000;

test('a sign-in that hangs is given up after 20 seconds, and the sign-out behind it goes', async (t) => {
  assert.equal(AUTH_TURN_MS, TURN_MS);
  const asked = waitingServer();
  const { probe } = await probePage();
  t.mock.timers.enable({ apis: ['setTimeout'] }); // from here, time moves only when the test says
  const turns = async () => {
    for (let i = 0; i < 20; i += 1) await Promise.resolve();
  };
  let backDone = false;
  let back: Promise<unknown> | undefined;
  let out: Promise<unknown> | undefined;
  await act(async () => {
    back = probe.session
      ?.signIn('lin', 'p')
      .catch((failure: unknown) => failure)
      .finally(() => (backDone = true));
    out = probe.session?.signOut().catch((failure: unknown) => failure);
    await turns();
  });
  assert.deepEqual(
    asked.map(({ url }) => url),
    ['/api/v1/auth/login'],
  );
  t.mock.timers.tick(TURN_MS - 1);
  await act(turns);
  assert.equal(backDone, false, 'still waiting at 19.999 s');
  assert.equal(asked.length, 1);
  t.mock.timers.tick(1);
  await act(turns);
  assert.equal(backDone, true, 'given up at 20 s');
  assert.equal(asked[1]?.url, '/api/v1/auth/logout', 'the sign-out goes once the sign-in is given up');
  asked[1]?.answer(json(200, { ok: true }));
  await act(async () => {
    await back;
    await out;
  });
  t.mock.timers.reset();
});

test('a sign-out answered yes whose body never comes is still a sign-out', async (t) => {
  const asked = waitingServer();
  const { probe } = await probePage();
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const turns = async () => {
    for (let i = 0; i < 20; i += 1) await Promise.resolve();
  };
  let result: unknown;
  await act(async () => {
    void probe.session?.signOut().then(
      (done) => (result = done),
      (failure: unknown) => (result = failure),
    );
    await turns();
  });
  asked[0]?.stall(); // the server signed out and cleared the cookie; the body never ends
  await act(turns);
  t.mock.timers.tick(TURN_MS);
  await act(turns);
  t.mock.timers.reset();
  assert.equal(result, true);
  assert.equal(probe.session?.session.state, 'out');
});

/** Signs a page out (answering at once), so that it can sign in. */
async function signedOut(asked: Asked[], page: Awaited<ReturnType<typeof probePage>>) {
  let out: Promise<unknown> | undefined;
  await act(async () => {
    out = page.probe.session?.signOut();
  });
  asked.at(-1)?.answer(json(200, { ok: true }));
  await act(async () => out);
}
const turns = async () => {
  for (let i = 0; i < 20; i += 1) await Promise.resolve();
};

test('a sign-in answered yes whose body breaks off asks the server who is signed in, in the same turn', async () => {
  let me: unknown = ME;
  const asked = waitingServer(() => me);
  const page = await probePage();
  await signedOut(asked, page);
  me = { username: 'lin', csrf_token: 'after', locale: 'zh-CN' }; // the cookie the sign-in set
  let back: Promise<unknown> | undefined;
  await act(async () => {
    back = page.probe.session?.signIn('lin', 'p');
    await turns();
  });
  const breakIt = asked[1]?.stall();
  await act(async () => {
    breakIt?.(); // the connection breaks before the body is whole
    await back;
  });
  const now = page.probe.session?.session;
  assert.equal(now?.state === 'in' && now.user.csrf_token, 'after', 'signed in, as the server says');
});

test("one 20-second limit for a sign-in's whole turn: then the page cannot tell, and the next turn goes", async (t) => {
  const asked = waitingServer();
  const first = await probePage();
  const second = await probePage();
  await signedOut(asked, first);
  t.mock.timers.enable({ apis: ['setTimeout'] });
  let firstDone = false;
  await act(async () => {
    void first.probe.session
      ?.signIn('lin', 'p')
      .catch(() => undefined)
      .finally(() => (firstDone = true));
    void second.probe.session?.signOut().catch(() => undefined); // another page's turn, waiting
    await turns();
  });
  asked[1]?.stall(); // yes, with a body that never ends
  await act(turns);
  t.mock.timers.tick(TURN_MS - 1);
  await act(turns);
  assert.equal(firstDone, false, 'still its turn at 19.999 s');
  assert.equal(asked.length, 2);
  t.mock.timers.tick(1);
  await act(turns);
  t.mock.timers.reset();
  assert.equal(firstDone, true, 'given up at 20 s, the check included');
  assert.equal(first.probe.session?.session.state, 'unreachable');
  assert.equal(asked[2]?.url, '/api/v1/auth/logout', "the other page's turn goes at 20 s");
  asked[2]?.answer(json(200, { ok: true }));
  await settle();
});

test('asking again who is signed in is a turn of its own: a sign-in elsewhere waits for it, and it has the limit too', async (t) => {
  let me: unknown = ME;
  const asked = waitingServer(() => me);
  const first = await probePage();
  const second = await probePage();
  await signedOut(asked, second);
  me = WAIT;
  await act(async () => {
    first.probe.session?.check(); // the retry the unreachable page offers
    await turns();
  });
  assert.equal(asked.at(-1)?.url, '/api/v1/auth/me');
  const check = asked.length - 1;
  await act(async () => {
    void second.probe.session?.signIn('other', 'q').catch(() => undefined);
    await turns();
  });
  assert.equal(asked.length, check + 1, 'the sign-in elsewhere waits for the check');
  asked[check]?.answer(json(200, { ...ME, csrf_token: 'checked' }));
  await act(turns);
  const firstNow = first.probe.session?.session;
  assert.equal(firstNow?.state === 'in' && firstNow.user.csrf_token, 'checked');
  assert.equal(asked[check + 1]?.url, '/api/v1/auth/login', 'then it goes');
  asked[check + 1]?.answer(json(200, { username: 'other', csrf_token: 'second', locale: 'zh-CN' }));
  await act(turns);
  // A retry that hangs is given up with the turn: the page offers to ask again, rather than staying blank.
  t.mock.timers.enable({ apis: ['setTimeout'] });
  await act(async () => {
    first.probe.session?.check();
    await turns();
  });
  assert.equal(first.probe.session?.session.state, 'checking');
  t.mock.timers.tick(TURN_MS);
  await act(turns);
  t.mock.timers.reset();
  assert.equal(first.probe.session?.session.state, 'unreachable');
});
