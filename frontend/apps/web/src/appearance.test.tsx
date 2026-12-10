import { appearanceRead, dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { afterEach, test } from 'node:test';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { KEY, nearest, startAppearance } from './appearance.ts';
import { cascade, last } from './contrast.testing.ts';
import { rulesOf } from './css.testing.ts';
import { catalogs } from './i18n.ts';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';

// The appearance (T023, ADR-080): the settings rows, <html>, this device's storage and the server's preferences.
const { document } = dom.window;
const zh = catalogs['zh-CN'];
const original = globalThis.fetch;
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const ME = { username: 'lin', csrf_token: 't', locale: 'zh-CN' };
// The preferences as GET /settings/preferences answers them, but for the appearance (each test gives its own).
const SAVED = {
  locale: 'zh-CN',
  timezone: 'Asia/Shanghai',
  auto_encrypt_weak: 'encrypt',
  short_text_enter: 'search',
  live_search_guard: true,
  ai_output_locale: null,
  default_ai_policy: {},
};

let stop: (() => void) | null = null;
let mounted: (() => Promise<void>) | null = null;
afterEach(async () => {
  await mounted?.();
  mounted = null;
  stop?.();
  stop = null;
  globalThis.fetch = original;
  dom.window.localStorage.clear();
  for (const name of ['data-theme', 'data-reading', 'data-density']) document.documentElement.removeAttribute(name);
});

/** The page opens with this kept on this device (as it is, when a string): the appearance starts, as main.tsx does. */
function begin(kept?: unknown) {
  if (kept !== undefined) dom.window.localStorage.setItem(KEY, typeof kept === 'string' ? kept : JSON.stringify(kept));
  stop = startAppearance();
}

type Answer = () => Response | Promise<Response>;
/** An answer the test gives when it chooses. */
function held() {
  let give: (response: Response) => void = () => assert.fail('not asked yet');
  const answer: Answer = () =>
    new Promise<Response>((done) => {
      give = done;
    });
  return {
    answer,
    give: async (response: Response) => {
      await act(async () => give(response));
      await flush();
    },
  };
}
/** Lets what is on its way come: answers, their bodies, and what they set off. */
const flush = () =>
  act(async () => {
    for (let turn = 0; turn < 5; turn += 1) await new Promise((done) => setTimeout(done, 0));
  });

/**
 * Signed in as lin (or not: `signedIn` false); the preferences read with `read`, each save with the next of `saves`
 * (yes, once they are used up), the sign-out yes. Returns each request but currentUser, with its body.
 */
function server(read: Answer = () => json(200, { ...SAVED, appearance: {} }), saves: Answer[] = [], signedIn = true) {
  const asked: { call: string; body: unknown }[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const path = url.replace('/api/v1', '');
    if (path === '/auth/me') return signedIn ? json(200, ME) : json(401, { error: { code: 'not_authenticated' } });
    const call = `${init?.method ?? 'GET'} ${path}`;
    asked.push({ call, body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined });
    if (appearanceRead(url, init)) return read();
    if (call === 'PUT /settings/preferences') return (saves.shift() ?? (() => json(200, {})))();
    if (call === 'POST /auth/logout') return json(200, { ok: true });
    throw new Error(`unexpected ${call}`);
  }) as typeof fetch;
  return asked;
}
const saved = (asked: { call: string; body: unknown }[]) =>
  asked.filter((each) => each.call === 'PUT /settings/preferences').map((each) => each.body);

async function open(path = '/settings') {
  dom.window.history.replaceState(null, '', path);
  const container = document.body.appendChild(document.createElement('div'));
  const root = createRoot(container);
  await act(async () =>
    root.render(
      <Providers locale="zh-CN">
        <Root />
      </Providers>,
    ),
  );
  await flush();
  mounted = async () => {
    await act(async () => root.unmount());
    container.remove();
  };
  return container;
}

/** What <html> says: the theme, the reading size and the density (undefined: not set). */
const html = () => {
  const { theme, reading, density } = document.documentElement.dataset;
  return { theme, reading, density };
};
const keptHere = () => JSON.parse(dom.window.localStorage.getItem(KEY) ?? 'null');
/** The preferences' rows: each one's name and its options, the pressed one marked with a star. */
const rows = (container: Element) => [...container.querySelectorAll('.panel')][0]?.querySelectorAll('.setrow') ?? [];
const choices = (container: Element) =>
  [...rows(container)]
    .slice(1)
    .map((row) => [
      row.firstElementChild?.textContent,
      ...[...row.querySelectorAll('.seg > button')].map(
        (button) => `${button.textContent}${button.getAttribute('aria-pressed') === 'true' ? '*' : ''}`,
      ),
    ]);
const option = (container: Element, name: string) => {
  const found = [...container.querySelectorAll('.seg > button')].find((button) => button.textContent === name);
  assert.ok(found, `no option ${name}`);
  return found as HTMLButtonElement;
};
const click = async (button: HTMLButtonElement) => {
  await act(async () => button.click());
  await flush();
};
/** The notices shown, each with its tone. */
const notices = () =>
  [...document.querySelectorAll('.toast')].map((toast) => `${toast.className}: ${toast.textContent}`);
const FAILED = `toast toast--warn: ${zh['settings.appearance.failed']}`;

const WHOLE = { theme: 'dark', reader_font_size: 20, list_density: 'compact' };

test('nothing kept: the system’s theme, 17 pixels, comfortable; the rows follow the language, the default pressed', async () => {
  begin();
  assert.deepEqual(html(), { theme: undefined, reading: '17', density: undefined });
  server();
  const container = await open();
  assert.equal(rows(container)[0]?.firstElementChild?.textContent, zh['settings.pref.language']);
  assert.deepEqual(choices(container), [
    [zh['settings.appearance.theme'], '跟随系统*', '浅色', '深色'],
    [zh['settings.appearance.reading'], '小', '中*', '大'],
    [zh['settings.appearance.density'], '宽松*', '紧凑'],
  ]);
  for (const button of container.querySelectorAll('.seg > button')) {
    assert.equal(button.getAttribute('type'), 'button');
    assert.ok(['true', 'false'].includes(button.getAttribute('aria-pressed') ?? ''), 'each says whether it is pressed');
  }
  assert.deepEqual(keptHere(), null, 'nothing written before a choice or a server’s appearance');
});

test('what this device keeps is in force as the page starts, before anything is drawn or read', () => {
  begin(WHOLE);
  assert.deepEqual(html(), { theme: 'dark', reading: '20', density: 'compact' });
  stop?.();
  begin({ theme: 'light', reader_font_size: 16, list_density: 'comfortable' });
  assert.deepEqual(html(), { theme: 'light', reading: '16', density: undefined });
});

test('kept that cannot be read is as if nothing were kept; of a kept object, each field the contract’s is taken', () => {
  for (const unreadable of ['not json', '"dark"', '[1]', 'null']) {
    begin(unreadable);
    assert.deepEqual(html(), { theme: undefined, reading: '17', density: undefined }, unreadable);
    stop?.();
  }
  begin({ theme: 'sepia', reader_font_size: 16, list_density: 'tight' });
  assert.deepEqual(html(), { theme: undefined, reading: '16', density: undefined });
  stop?.();
  // Each size refused below would be read at another option than the default's (16 or 20), were it taken.
  begin({ theme: 'dark', reader_font_size: 15.5, list_density: 'compact' });
  assert.deepEqual(html(), { theme: 'dark', reading: '17', density: 'compact' }, 'a size not whole');
  stop?.();
  for (const size of [13, 25]) {
    begin({ reader_font_size: size });
    assert.equal(html().reading, '17', `${size}: out of 14 to 24`);
    stop?.();
  }
  begin({ reader_font_size: 14 });
  assert.equal(html().reading, '16', '14 is in');
  stop?.();
  begin({ reader_font_size: 24 });
  assert.equal(html().reading, '20', '24 is in');
  stop?.();
  begin({ reader_font_size: '20' });
  assert.equal(html().reading, '17', 'a size not a number');
});

test('a choice takes effect at once, is kept here, and the whole appearance is saved', async () => {
  begin();
  const save = held();
  const asked = server(undefined, [save.answer]);
  const container = await open();
  await click(option(container, '深色'));
  assert.deepEqual(html(), { theme: 'dark', reading: '17', density: undefined }, 'before the server answers');
  assert.deepEqual(keptHere(), { theme: 'dark', reader_font_size: 17, list_density: 'comfortable' });
  assert.deepEqual(saved(asked), [
    { appearance: { theme: 'dark', reader_font_size: 17, list_density: 'comfortable' } },
  ]);
  assert.equal(choices(container)[0]?.[3], '深色*');
  await save.give(json(200, {}));
  await click(option(container, '大'));
  await click(option(container, '紧凑'));
  assert.deepEqual(html(), { theme: 'dark', reading: '20', density: 'compact' });
  assert.deepEqual(keptHere(), WHOLE);
  await click(option(container, '跟随系统'));
  await click(option(container, '小'));
  await click(option(container, '宽松'));
  assert.deepEqual(html(), { theme: undefined, reading: '16', density: undefined });
  await click(option(container, '浅色'));
  await click(option(container, '中'));
  assert.deepEqual(html(), { theme: 'light', reading: '17', density: undefined });
  assert.deepEqual(saved(asked).slice(1), [
    { appearance: { theme: 'dark', reader_font_size: 20, list_density: 'comfortable' } },
    { appearance: WHOLE },
    { appearance: { theme: 'system', reader_font_size: 20, list_density: 'compact' } },
    { appearance: { theme: 'system', reader_font_size: 16, list_density: 'compact' } },
    { appearance: { theme: 'system', reader_font_size: 16, list_density: 'comfortable' } },
    { appearance: { theme: 'light', reader_font_size: 16, list_density: 'comfortable' } },
    { appearance: { theme: 'light', reader_font_size: 17, list_density: 'comfortable' } },
  ]);
  const before = asked.length;
  await click(option(container, '浅色'));
  assert.equal(asked.length, before, 'the pressed one again: nothing to save');
  assert.deepEqual(notices(), []);
});

test('saves go one at a time; one overtaken before its turn is not sent, and its failure says nothing', async () => {
  begin();
  const first = held();
  const second = held();
  const asked = server(undefined, [first.answer, second.answer]);
  const container = await open();
  await click(option(container, '深色'));
  await click(option(container, '大'));
  await click(option(container, '紧凑'));
  assert.equal(saved(asked).length, 1, 'the later choices wait');
  await first.give(json(500, { error: { code: 'internal' } }));
  assert.deepEqual(notices(), [], 'a later choice is still to be saved');
  assert.deepEqual(saved(asked), [
    { appearance: { theme: 'dark', reader_font_size: 17, list_density: 'comfortable' } },
    { appearance: WHOLE },
  ]);
  await second.give(json(200, {}));
  assert.deepEqual(notices(), []);
  assert.deepEqual(html(), { theme: 'dark', reading: '20', density: 'compact' });
});

test('the latest choice not saved says so, and stays in force on this device', async () => {
  begin();
  const asked = server(undefined, [
    () => json(500, { error: { code: 'internal' } }),
    () => {
      throw new TypeError('offline');
    },
  ]);
  const container = await open();
  await click(option(container, '深色'));
  assert.deepEqual(notices(), [FAILED]);
  await click(option(container, '紧凑'));
  assert.deepEqual(notices(), [FAILED, FAILED]);
  assert.equal(saved(asked).length, 2);
  assert.deepEqual(html(), { theme: 'dark', reading: '17', density: 'compact' });
  assert.deepEqual(keptHere(), { theme: 'dark', reader_font_size: 17, list_density: 'compact' });
});

test('a save the session is gone for shows the sign-in page, not the appearance’s notice', async () => {
  begin();
  server(undefined, [() => json(401, { error: { code: 'not_authenticated' } })]);
  const container = await open();
  await click(option(container, '深色'));
  assert.equal(dom.window.location.pathname, '/login');
  assert.deepEqual(notices(), []);
  assert.equal(html().theme, 'dark');
});

test('signed in, what the server has saved wins and is kept here; what it has not stays as this device has it', async () => {
  begin(WHOLE);
  const asked = server(() => json(200, { ...SAVED, appearance: { theme: 'light' } }));
  const container = await open();
  assert.deepEqual(html(), { theme: 'light', reading: '20', density: 'compact' });
  assert.deepEqual(keptHere(), { ...WHOLE, theme: 'light' });
  assert.deepEqual(choices(container), [
    [zh['settings.appearance.theme'], '跟随系统', '浅色*', '深色'],
    [zh['settings.appearance.reading'], '小', '中', '大*'],
    [zh['settings.appearance.density'], '宽松', '紧凑*'],
  ]);
  assert.deepEqual(saved(asked), [], 'nothing saved back');
  assert.deepEqual(
    asked.map((each) => each.call),
    ['GET /settings/preferences'],
  );
});

test('the server’s appearance is read on any page a session opens, the home page and the reader too', async () => {
  for (const path of ['/', '/item/00000000-0000-4000-8000-000000000001']) {
    begin(WHOLE);
    let reads = 0;
    globalThis.fetch = (async (url: string, init?: RequestInit) => {
      if (url.endsWith('/auth/me')) return json(200, ME);
      if (!appearanceRead(url, init)) return json(503, { error: { code: 'unavailable' } }); // the page's own
      reads += 1;
      return json(200, { ...SAVED, appearance: { list_density: 'comfortable' } });
    }) as typeof fetch;
    await open(path);
    assert.ok(reads > 0, path);
    assert.deepEqual(html(), { theme: 'dark', reading: '20', density: undefined }, path);
    await mounted?.();
    mounted = null;
    stop?.();
  }
});

test('the server’s appearance unread, or in another shape, leaves this device’s', async () => {
  const answers: Answer[] = [
    () => json(503, { error: { code: 'unavailable' } }),
    () => json(200, null),
    () => json(200, { ...SAVED }),
    () => json(200, { ...SAVED, appearance: { theme: 'sepia', reader_font_size: 30, list_density: 1 } }),
  ];
  for (const answer of answers) {
    begin(WHOLE);
    server(answer);
    await open();
    assert.deepEqual(html(), { theme: 'dark', reading: '20', density: 'compact' });
    assert.deepEqual(keptHere(), WHOLE);
    await mounted?.();
    mounted = null;
    stop?.();
  }
});

test('a choice made while the server’s appearance is on its way is not undone by it', async () => {
  begin();
  const read = held();
  const asked = server(read.answer);
  const container = await open();
  await click(option(container, '深色'));
  await read.give(json(200, { ...SAVED, appearance: { theme: 'light', list_density: 'compact' } }));
  assert.deepEqual(html(), { theme: 'dark', reading: '17', density: undefined });
  assert.deepEqual(saved(asked), [
    { appearance: { theme: 'dark', reader_font_size: 17, list_density: 'comfortable' } },
  ]);
});

test('another size the server has is read at the nearest option, and kept as it is until a size is chosen here', async () => {
  begin();
  const asked = server(() => json(200, { ...SAVED, appearance: { reader_font_size: 19 } }));
  const container = await open();
  assert.equal(html().reading, '20');
  assert.equal(choices(container)[1]?.[3], '大*');
  assert.equal(keptHere().reader_font_size, 19);
  await click(option(container, '大'));
  assert.deepEqual(saved(asked), [], 'the option pressed: nothing chosen');
  await click(option(container, '深色'));
  assert.deepEqual(saved(asked), [
    { appearance: { theme: 'dark', reader_font_size: 19, list_density: 'comfortable' } },
  ]);
  await click(option(container, '中'));
  assert.deepEqual(saved(asked)[1], {
    appearance: { theme: 'dark', reader_font_size: 17, list_density: 'comfortable' },
  });
});

test('the nearest option of each size: as near to two, the smaller', () => {
  const sizes = [14, 15, 16, 16.5, 17, 18, 18.5, 19, 20, 24];
  assert.deepEqual(
    sizes.map((size) => nearest(size)),
    [16, 16, 16, 16, 17, 17, 17, 20, 20, 20],
  );
});

test('a change another tab makes (a storage event) takes effect here; once stopped, it is not followed', async () => {
  begin();
  server();
  const container = await open();
  const change = (key: string | null, value: unknown) =>
    act(async () => {
      dom.window.localStorage.setItem(KEY, JSON.stringify(value));
      dom.window.dispatchEvent(new dom.window.StorageEvent('storage', { key }));
    });
  await change(KEY, WHOLE);
  assert.deepEqual(html(), { theme: 'dark', reading: '20', density: 'compact' });
  assert.equal(choices(container)[0]?.[3], '深色*');
  await change('other', { theme: 'light' });
  assert.equal(html().theme, 'dark', 'another key: not the appearance');
  stop?.();
  stop = null;
  await change(KEY, { theme: 'light' });
  assert.equal(html().theme, 'dark');
});

test('the sign-in page’s theme switch keeps the theme on this device, sending nothing', async () => {
  begin();
  const asked = server(undefined, [], false);
  const container = await open('/login');
  const theme = [...container.querySelectorAll<HTMLButtonElement>('.auth__switches button')].at(-1);
  assert.equal(theme?.textContent, zh['auth.theme']);
  await act(async () => theme?.click());
  assert.equal(html().theme, 'dark', 'the system light (no media query here): the other one');
  assert.deepEqual(keptHere(), { theme: 'dark', reader_font_size: 17, list_density: 'comfortable' });
  await act(async () => theme?.click());
  assert.equal(html().theme, 'light');
  assert.equal(keptHere().theme, 'light');
  assert.deepEqual(asked, []);
});

test('signing out leaves this device’s appearance in force and kept', async () => {
  begin();
  server();
  const container = await open();
  await click(option(container, '深色'));
  const out = [...container.querySelectorAll('button')].find(
    (button) => button.textContent === zh['settings.account.sign_out'],
  );
  assert.ok(out);
  await click(out);
  assert.equal(dom.window.location.pathname, '/login');
  assert.equal(html().theme, 'dark');
  assert.equal(keptHere().theme, 'dark');
});

test('the reading sizes take the type scale’s tokens; compact rows are 8 pixels high above and below, one line of summary', () => {
  const read = (file: string) => cascade(rulesOf(readFileSync(new URL(file, import.meta.url), 'utf8'), file));
  const value = (entries: ReturnType<typeof cascade>, selector: string, property: string) => {
    const entry = entries.find((each) => each.selector === selector && each.context === '');
    return entry && last(entry, property);
  };
  const reader = read('./reader.css');
  assert.deepEqual(
    ['.prose', "[data-reading='16'] .prose", "[data-reading='20'] .prose"].map((each) =>
      value(reader, each, 'font-size'),
    ),
    ['var(--fs-read)', 'var(--fs-lg)', 'var(--fs-xl)'],
  );
  assert.equal(value(reader, "[data-reading='20'] .prose", 'line-height'), undefined, 'the line height stays');
  const ui = read('./ui/ui.css');
  assert.deepEqual(
    ['padding-top', 'padding-bottom'].map((each) => value(ui, "[data-density='compact'] .row", each)),
    ['var(--s-2)', 'var(--s-2)'],
  );
  assert.equal(value(ui, '.row', 'padding'), 'var(--s-3) var(--s-4)');
  assert.equal(value(ui, "[data-density='compact'] .row__sub", '-webkit-line-clamp'), '1');
  assert.equal(value(ui, '.row__sub', '-webkit-line-clamp'), '2');
});
