// T033 on the home page (ADR-083 point 5): Enter in save mode with files checks them against the limits first (nothing
// sent when one is passed), then uploads them one at a time (uploadAsset), the hint saying which, the bar holding them;
// once each is answered the save goes with their ids, or, with files the server did not take or more than
// batch_preview_threshold items, is previewed. An upload with no answer that says keeps everything for another Enter.
import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { afterEach, type TestContext, test } from 'node:test';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { bytes, type PreviewItem } from './batch.ts';
import { catalogs } from './i18n.ts';
import { backFiles, backText, forgetReceipts, type IngestionItem, POLL_LATER_MS, type Receipt } from './ingest.ts';
import { Providers } from './Providers.tsx';
import { LINKS } from './Links.tsx';
import { Root } from './Root.tsx';
import { navigate } from './router.ts';
import { FILE_MAX_BYTES, FILES_MAX, FILES_MAX_BYTES, overFiles, UPLOAD_WAIT_MS } from './uploads.ts';

const { document } = dom.window;
const original = globalThis.fetch;
const zh = catalogs['zh-CN'];
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const PREFERENCES = {
  locale: 'zh-CN',
  timezone: 'Asia/Shanghai',
  auto_encrypt_weak: 'encrypt',
  short_text_enter: 'search',
  live_search_guard: true,
  ai_output_locale: null,
  appearance: {},
  default_ai_policy: {},
};
const ID = '11111111-1111-4111-8111-111111111111';
const RECEIPT = { ingestion_id: ID, job_id: ID, status: 'accepted', status_url: `/api/v1/ingestions/${ID}` };
const asset = (n: number) => `aaaaaaaa-aaaa-4aaa-8aaa-${String(n).padStart(12, '0')}`;
const stored = (n: number) => json(201, { id: asset(n), size_bytes: 1, media_type: 'text/plain', purpose: 'upload' });
const refused = (status: number, code: string) => json(status, { error: { code, details: {} } });
const fileOf = (name: string, size?: number) => {
  const file = new File([`bytes of ${name}`], name, { type: 'text/plain' });
  if (size !== undefined) Object.defineProperty(file, 'size', { value: size }); // as large, without the bytes
  return file;
};
const documentItem = (title: string): PreviewItem => ({
  status: 'new',
  resource_id: null,
  resource_type: 'document',
  resource_subtype: null,
  title,
});
const link = (n: number) => `https://e.org/${n}`;
const article = (n: number): PreviewItem => ({ ...documentItem(link(n)), resource_type: 'article' });

let users = 0;
let mounted: (() => Promise<void>) | null = null;
afterEach(async () => {
  await act(async () => forgetReceipts()); // the page's receipts are the module's: none left for the next case
  await mounted?.();
  mounted = null;
  globalThis.fetch = original;
});

const settle = () =>
  act(async () => {
    for (let i = 0; i < 20; i += 1) await Promise.resolve();
  });

type Answer = Response | 'hang';
interface Uploaded {
  name: string;
  purpose: FormDataEntryValue | null;
  fields: string[];
}

/**
 * The home page signed in. Each upload is answered by `uploaded` (its n-th; 201 with asset(n) by default), each
 * preview by `previewed`, each save by `saved` (202 by default), each read of the save by `status` (503 by default).
 * A sign-in on the sign-in page is the next of `logins` (the same user by default); `elsewhere` is who another tab
 * signed in as, once it says so (GET /auth/me answers for them).
 */
async function home(
  t: TestContext,
  {
    uploaded = (_, n) => stored(n),
    previewed = () => assert.fail('no preview'),
    saved = () => json(202, RECEIPT),
    status = () => json(503, { error: { code: 'unavailable' } }),
    logins = [],
    elsewhere = () => undefined,
  }: {
    uploaded?: (file: Uploaded, n: number) => Answer | Promise<Answer>;
    previewed?: (body: Record<string, unknown>) => Answer | Promise<Answer>;
    saved?: () => Response;
    status?: () => Response;
    logins?: string[];
    elsewhere?: () => string | undefined;
  } = {},
) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: Date.UTC(2026, 11, 10) });
  const uploads: Uploaded[] = [];
  const previews: Record<string, unknown>[] = [];
  const saves: Record<string, unknown>[] = [];
  const tokens: (string | null)[] = []; // the CSRF token each save carried: whose session sent it
  let open = 0; // uploads sent and not answered nor given up
  users += 1;
  let me = `u-${users}`; // who is signed in
  let token = 't'; // the session's CSRF token: another tab's session has its own
  const signedIn = () => ({ id: me, workspace_id: 'w-1', username: 'lin', csrf_token: token, locale: 'zh-CN' });
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const path = url.replace('/api/v1', '');
    const method = init?.method ?? 'GET';
    const given = () =>
      new Promise<never>((_, reject) =>
        init?.signal?.addEventListener('abort', () => reject(new DOMException('given up', 'AbortError'))),
      );
    if (path === '/auth/me') {
      const other = elsewhere();
      if (other !== undefined) [me, token] = [other, `t-${other}-elsewhere`];
      return json(200, signedIn());
    }
    if (path === '/auth/login' && method === 'POST') {
      me = logins.shift() ?? me;
      return json(200, signedIn());
    }
    if (path === '/settings/preferences') return json(200, PREFERENCES);
    if (path === '/assets' && method === 'POST') {
      assert.ok(init?.body instanceof FormData, 'sent as multipart/form-data');
      assert.equal(new Headers(init.headers).get('Content-Type'), null, 'its boundary the browser sets');
      const file = init.body.get('file');
      const sent = {
        name: file instanceof File ? file.name : '',
        purpose: init.body.get('purpose'),
        fields: [...init.body.keys()],
      };
      uploads.push(sent);
      open += 1;
      try {
        const answer = await Promise.race([uploaded(sent, uploads.length), given()]);
        return answer === 'hang' ? await given() : answer;
      } finally {
        open -= 1;
      }
    }
    if (path === '/ingestions/preview' && method === 'POST') {
      const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
      previews.push(body);
      const answer = await Promise.race([previewed(body), given()]);
      return answer === 'hang' ? given() : answer;
    }
    if (path === '/ingestions' && method === 'POST') {
      saves.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
      tokens.push(new Headers(init?.headers).get('X-CSRF-Token'));
      return saved();
    }
    if (path === `/ingestions/${ID}` && method === 'GET') return status();
    throw new Error(`unexpected ${method} ${url}`);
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
  assert.ok(field, 'the command bar is on the home page');
  const now = () => container.querySelector('textarea') ?? field; // the bar on the page now (a new one after a sign-in)
  const type = (value: string) =>
    act(async () => {
      Object.getOwnPropertyDescriptor(dom.window.HTMLTextAreaElement.prototype, 'value')?.set?.call(now(), value);
      now().dispatchEvent(new dom.window.Event('input', { bubbles: true }));
    });
  /** Files pasted into the bar. */
  const attach = async (...files: File[]) => {
    await act(async () => {
      const event = new dom.window.Event('paste', { bubbles: true, cancelable: true });
      Object.assign(event, { clipboardData: { files, items: [], types: ['Files'], getData: () => '' } });
      now().dispatchEvent(event);
    });
    await settle();
  };
  const enter = async () => {
    await act(async () => {
      now().dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    });
    await settle();
  };
  /** Tab pressed in the bar: false if the page took it (it chose another mode). */
  const tab = async () => {
    let passed = true;
    await act(async () => {
      passed = now().dispatchEvent(
        new dom.window.KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true }),
      );
    });
    await settle();
    return passed;
  };
  const label = () => container.querySelector('.mode-label')?.textContent;
  /** The names of the files the bar holds. */
  const held = () => [...container.querySelectorAll('.cmd__files .tag__name')].map((name) => name.textContent);
  const removeFile = async (at: number) => {
    const button = container.querySelectorAll<HTMLButtonElement>('.cmd__files button')[at];
    assert.ok(button, `the bar's file ${at}`);
    await act(async () => button.click());
    await settle();
  };
  const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]');
  const press = async (name: string) => {
    const button = [...(dialog()?.querySelectorAll('button') ?? [])].find((b) => b.textContent === name);
    assert.ok(button, `the dialog's ${name}`);
    await act(async () => button.click());
    await settle();
  };
  const hint = () => container.querySelector('.cmd__hint')?.textContent ?? null;
  /** The command bar on the page now (a new one after a sign-in), or null on the sign-in page. */
  const bar = () => container.querySelector('textarea');
  /** Signs in on the sign-in page the page is on. */
  const signIn = async () => {
    const [user, secret] = [...container.querySelectorAll('input')];
    assert.ok(user && secret, 'the sign-in page');
    const set = (input: HTMLInputElement, value: string) => {
      Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, 'value')?.set?.call(input, value);
      input.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
    };
    await act(async () => {
      set(user, 'lin');
      set(secret, 'password');
    });
    await act(async () => container.querySelector<HTMLButtonElement>('button[type="submit"]')?.click());
    await settle();
    await settle();
  };
  const receipts = () =>
    [...container.querySelectorAll('section.receipts .row .row__title')].map((title) => title.textContent);
  const wait = async (ms: number) => {
    await act(async () => t.mock.timers.tick(ms));
    await settle();
  };
  /** The receipt's button that puts its draft back into the bar, pressed. */
  const restore = async () => {
    const button = [...container.querySelectorAll<HTMLButtonElement>('section.receipts button')].find(
      (b) => b.textContent === zh['receipt.restore'],
    );
    assert.ok(button && !button.disabled, "the receipt's put-back, the bar empty");
    await act(async () => button.click());
    await settle();
    await settle();
  };
  return {
    field,
    type,
    attach,
    enter,
    tab,
    label,
    held,
    removeFile,
    dialog,
    press,
    hint,
    bar,
    signIn,
    receipts,
    wait,
    restore,
    uploads,
    previews,
    saves,
    tokens,
    open: () => open,
  };
}

const progress = (n: number, total: number) =>
  zh['command.upload.progress'].replace('{n}', String(n)).replace('{total}', String(total));

test('the files are checked in the bar first: too many, too much together (one too big is refused alone)', () => {
  const each = (n: number, size: number) => Array.from({ length: n }, (_, i) => fileOf(`${i}.txt`, size));
  assert.equal(overFiles(each(FILES_MAX, 1)), null);
  assert.equal(overFiles(each(FILES_MAX + 1, 1)), 'too_many');
  assert.equal(overFiles([fileOf('a.txt', FILE_MAX_BYTES)]), null);
  assert.equal(overFiles([fileOf('a.txt', FILE_MAX_BYTES + 1)]), null, 'refused alone, in the preview (R2-06)');
  assert.equal(overFiles([...each(4, FILE_MAX_BYTES), fileOf('big', FILE_MAX_BYTES + 1)]), null, 'not counted');
  assert.equal(overFiles([...each(4, FILE_MAX_BYTES)]), null); // 100 MiB exactly
  assert.equal(overFiles([...each(4, FILE_MAX_BYTES), fileOf('one more byte', 1)]), 'too_much');
  assert.equal(overFiles([...each(FILES_MAX + 1, FILE_MAX_BYTES)]), 'too_many'); // the first limit passed, in order
  // Each attachment counts, the same bytes too: each is sent (R6-02)
  const scan = fileOf('scan.pdf', FILE_MAX_BYTES);
  assert.equal(overFiles([scan, scan, scan, scan]), null);
  assert.equal(overFiles([scan, scan, scan, scan, scan]), 'too_much');
  assert.equal(overFiles(Array.from({ length: 5 }, () => fileOf('scan.pdf', FILE_MAX_BYTES))), 'too_much');
});

test('files over a limit: the hint says which, nothing is sent, the text and the files stay', async (t) => {
  const page = await home(t, { uploaded: () => assert.fail('no upload') });
  await page.type('附件说明');
  const cases: [File[], string][] = [
    [
      Array.from({ length: FILES_MAX + 1 }, (_, i) => fileOf(`${i}.md`)),
      zh['command.upload.too_many'].replace('{max}', String(FILES_MAX)),
    ],
    [
      Array.from({ length: 5 }, (_, i) => fileOf(`${i}.pdf`, FILE_MAX_BYTES - 1)),
      zh['command.upload.too_much'].replace('{limit}', bytes(FILES_MAX_BYTES)),
    ],
    [
      Array.from({ length: 5 }, () => fileOf('scan.pdf', FILE_MAX_BYTES)), // the same bytes, each sent (R6-02)
      zh['command.upload.too_much'].replace('{limit}', bytes(FILES_MAX_BYTES)),
    ],
  ];
  for (const [files, says] of cases) {
    await page.attach(...files);
    assert.equal(page.held().length, files.length, 'every file the bar was given is in it');
    await page.enter();
    assert.equal(page.hint(), says);
    assert.equal(page.field.value, '附件说明');
    assert.equal(page.held().length, files.length);
    for (let i = files.length - 1; i >= 0; i -= 1) await page.removeFile(i);
    assert.notEqual(page.hint(), says, 'the files changed: the hint goes');
  }
  assert.equal(bytes(FILE_MAX_BYTES), '25.0 MB');
  assert.equal(bytes(FILES_MAX_BYTES), '100.0 MB');
  assert.equal(page.uploads.length + page.saves.length, 0);
});

test('the files are uploaded one at a time, the hint saying which; then saved with their ids, the bar free', async (t) => {
  const answers: ((response: Response) => void)[] = [];
  const page = await home(t, { uploaded: () => new Promise<Response>((resolve) => answers.push(resolve)) });
  await page.type('周报 #工作');
  await page.attach(fileOf('周报.md'), fileOf('附录.pdf'));
  await page.enter();
  assert.deepEqual(page.uploads, [{ name: '周报.md', purpose: 'upload', fields: ['file', 'purpose'] }]);
  assert.equal(page.open(), 1);
  assert.equal(page.hint(), progress(1, 2));
  assert.equal(page.field.value, '周报 #工作', 'the bar holds them till they are up');
  assert.deepEqual(page.held(), ['周报.md', '附录.pdf']);
  await act(async () => answers[0]?.(stored(7)));
  await settle();
  assert.deepEqual(
    page.uploads.map((u) => u.name),
    ['周报.md', '附录.pdf'],
  );
  assert.equal(page.open(), 1, 'the second once the first was answered');
  assert.equal(page.hint(), progress(2, 2));
  assert.equal(page.saves.length, 0);
  await act(async () => answers[1]?.(stored(3)));
  await settle();
  assert.deepEqual(page.saves, [
    { input_text: '周报 #工作', asset_ids: [asset(7), asset(3)], source_kind: 'manual', client: 'web' },
  ]);
  assert.equal(page.field.value, '');
  assert.deepEqual(page.held(), []);
  assert.equal(page.hint(), null);
  assert.deepEqual(page.receipts(), ['周报 #工作']);
});

test('files alone: no text is sent, the receipt is titled by the first file; the same bytes twice are named twice', async (t) => {
  const page = await home(t, { uploaded: () => stored(1) }); // both are the same bytes: the same asset
  await page.attach(fileOf('a.txt'), fileOf('b.txt'));
  await page.enter();
  assert.equal(page.uploads.length, 2);
  // an item each, the second merged into the first's document by the server (R4-02)
  assert.deepEqual(page.saves, [{ asset_ids: [asset(1), asset(1)], source_kind: 'manual', client: 'web' }]);
  assert.deepEqual(page.receipts(), ['a.txt']);
});

test('an upload not answered: the hint says so, everything stays, Enter again uploads them again', async (t) => {
  const answers: Answer[] = [refused(503, 'unavailable'), 'hang'];
  const page = await home(t, { uploaded: (_, n) => answers[n - 1] ?? stored(n) });
  await page.type('说明');
  await page.attach(fileOf('a.md'), fileOf('b.md'));
  await page.enter();
  assert.equal(page.hint(), zh['command.upload.failed']);
  assert.equal(page.uploads.length, 1, 'the rest not sent');
  assert.equal(page.field.value, '说明');
  assert.deepEqual(page.held(), ['a.md', 'b.md']);
  await page.enter(); // no answer at all: given up after UPLOAD_WAIT_MS
  assert.equal(page.hint(), progress(1, 2));
  await page.wait(UPLOAD_WAIT_MS - 1);
  assert.equal(page.hint(), progress(1, 2));
  await page.wait(1);
  assert.equal(page.hint(), zh['command.upload.failed']);
  assert.equal(page.open(), 0);
  await page.enter();
  assert.equal(page.uploads.length, 4);
  assert.deepEqual(page.saves, [
    { input_text: '说明', asset_ids: [asset(3), asset(4)], source_kind: 'manual', client: 'web' },
  ]);
});

test('a session ended while files go up: the draft waits for the same user to sign in again (R7-01)', async (t) => {
  const answers: Answer[] = [stored(1), json(401, { error: { code: 'not_authenticated' } })];
  const page = await home(t, { uploaded: (_, n) => answers[n - 1] ?? stored(n), logins: [] });
  await page.type('两份资料 #工作');
  await page.attach(fileOf('a.md'), fileOf('b.md'));
  await page.enter();
  assert.equal(page.bar(), null, 'the sign-in page');
  assert.equal(page.uploads.length, 2);
  await page.signIn(); // the same user, in the same workspace
  assert.equal(page.bar()?.value, '两份资料 #工作', 'back in the empty bar');
  assert.deepEqual(page.held(), ['a.md', 'b.md']);
  assert.deepEqual(page.receipts(), ['两份资料 #工作'], 'its receipt says it was not saved');
  assert.deepEqual([page.saves.length, page.uploads.length], [0, 2], 'nothing sent by itself');
});

test('a session ended while files go up, another user signs in: the draft is not theirs (R7-01)', async (t) => {
  const page = await home(t, {
    uploaded: () => json(401, { error: { code: 'not_authenticated' } }),
    logins: ['someone-else'],
  });
  await page.type('私人资料');
  await page.attach(fileOf('a.md'));
  await page.enter();
  assert.equal(page.bar(), null, 'the sign-in page');
  await page.signIn();
  assert.equal(page.bar()?.value, '');
  assert.deepEqual([page.held(), page.receipts()], [[], []]);
});

/** A page whose receipt's status read is answered 401 once the second file is on its way (R8-01). */
async function endedByAnother(t: TestContext, logins: string[]) {
  const said = { ending: false };
  const page = await home(t, {
    uploaded: (_, n) => {
      if (n === 1) return stored(1);
      said.ending = true;
      return 'hang';
    },
    status: () =>
      said.ending ? json(401, { error: { code: 'not_authenticated' } }) : json(503, { error: { code: 'unavailable' } }),
    logins,
  });
  await page.type(link(1));
  await page.enter(); // saved: its receipt is followed
  await page.type('两份资料 #工作');
  await page.attach(fileOf('a.md'), fileOf('b.md'));
  await page.enter();
  assert.deepEqual([page.uploads.length, page.open()], [2, 1], 'the second file on its way');
  await page.wait(POLL_LATER_MS); // the receipt's next read: 401
  assert.equal(page.bar(), null, 'the sign-in page');
  assert.equal(page.open(), 0, 'the upload given up');
  said.ending = false;
  await page.signIn();
  return page;
}

test('a session ended by another request while files go up: the draft waits for the same user (R8-01)', async (t) => {
  const page = await endedByAnother(t, []);
  assert.equal(page.bar()?.value, '两份资料 #工作', 'back in the empty bar');
  assert.deepEqual(page.held(), ['a.md', 'b.md']);
  assert.deepEqual(page.receipts(), ['两份资料 #工作', link(1)], 'its receipt says it was not saved');
  assert.deepEqual([page.saves.length, page.uploads.length], [1, 2], 'nothing sent by itself');
});

test('a session ended by another request while files go up, another user signs in: nothing is theirs (R8-01)', async (t) => {
  const page = await endedByAnother(t, ['someone-else']);
  assert.equal(page.bar()?.value, '');
  assert.deepEqual([page.held(), page.receipts()], [[], []]);
  assert.deepEqual([page.saves.length, page.uploads.length], [1, 2]);
});

/**
 * Another tab signed in as another account while the second file goes up: the earlier receipt's next read finds no
 * such save for the browser's session (404), the page asks who is signed in and takes that session, the sign-in page
 * never shown (closing check C-01, its re-check RC-02: the path a real server takes, a read needing no CSRF token).
 */
test('the session taken over by another account while files go up: nothing of the draft is theirs (closing C-01)', async (t) => {
  const said = { taken: false };
  const page = await home(t, {
    uploaded: (_, n) => {
      if (n === 1) return stored(1);
      said.taken = true;
      return 'hang';
    },
    status: () =>
      said.taken ? json(404, { error: { code: 'not_found' } }) : json(503, { error: { code: 'unavailable' } }),
    elsewhere: () => (said.taken ? 'someone-else' : undefined),
  });
  await page.type(link(1));
  await page.enter(); // saved: its receipt is followed
  await page.type('两份资料 #工作');
  await page.attach(fileOf('a.md'), fileOf('b.md'));
  await page.enter();
  assert.deepEqual([page.uploads.length, page.open()], [2, 1], 'the second file on its way');
  await page.wait(POLL_LATER_MS); // the receipt's next read: 404, then who is signed in
  await settle();
  assert.equal(page.open(), 0, 'the upload given up');
  assert.ok(page.bar(), 'a home page, no sign-in page');
  assert.equal(
    page.field.isConnected,
    false,
    "the earlier account's home page gone, not only emptied (re-check RC2-02)",
  );
  assert.equal(page.bar()?.value, '');
  assert.deepEqual([page.held(), page.receipts()], [[], []]);
  assert.deepEqual([page.saves.length, page.uploads.length], [1, 2], 'nothing sent by itself');
  await page.type(link(2));
  await page.enter();
  assert.deepEqual(page.tokens, ['t', 't-someone-else-elsewhere'], "the next save is sent in someone-else's session");
});

/**
 * Another tab signed out and in again as the same account while the files go up: the next upload, a write, is refused
 * for its CSRF token (403 csrf_failed), the page asks who is signed in and takes that session, the sign-in page never
 * shown (closing check C-01, its re-check RC-02).
 */
test('the session taken over by the same account, an upload refused for its token: the draft comes back (closing C-01)', async (t) => {
  const said = { taken: false };
  let first = '';
  const page = await home(t, {
    uploaded: (_, n) => {
      if (n === 1) return stored(1);
      said.taken = true;
      return json(403, { error: { code: 'csrf_failed' } });
    },
    elsewhere: () => (said.taken ? first : undefined),
  });
  first = `u-${users}`;
  await page.type('两份资料 #工作');
  await page.attach(fileOf('a.md'), fileOf('b.md'));
  await page.enter();
  await settle();
  assert.ok(page.bar(), 'a home page, no sign-in page');
  assert.equal(page.bar()?.value, '两份资料 #工作', 'back in the empty bar');
  assert.deepEqual(page.held(), ['a.md', 'b.md']);
  assert.deepEqual(page.receipts(), ['两份资料 #工作'], 'its receipt says it was not saved');
  assert.deepEqual([page.saves.length, page.uploads.length], [0, 2], 'nothing sent by itself');
});

/**
 * A page whose upload is refused (403 `code`: for its token by default), a session check then unanswered (503), the bar
 * as `then` makes it; then another request ends the session, and the same user signs in again. `meanwhile`, if given,
 * is done while the upload waits for its answer.
 */
async function refusedUnchecked(
  t: TestContext,
  then: (page: Awaited<ReturnType<typeof home>>) => Promise<void>,
  code = 'csrf_failed',
  meanwhile?: (page: Awaited<ReturnType<typeof home>>) => Promise<void>,
) {
  const said = { ending: false };
  let answer = () => {};
  const page = await home(t, {
    uploaded: () =>
      meanwhile
        ? new Promise<Answer>((done) => {
            answer = () => done(json(403, { error: { code } }));
          })
        : json(403, { error: { code } }),
    status: () =>
      said.ending ? json(401, { error: { code: 'not_authenticated' } }) : json(503, { error: { code: 'unavailable' } }),
  });
  await page.type(link(1));
  await page.enter(); // saved: its receipt is followed
  const original = globalThis.fetch;
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.endsWith('/auth/me') ? json(503, { error: { code: 'unavailable' } }) : original(url, init)) as typeof fetch;
  await page.type('两份资料 #工作');
  await page.attach(fileOf('a.md'));
  await page.enter();
  if (meanwhile) {
    assert.equal(page.open(), 1, 'the file on its way');
    await meanwhile(page);
    answer();
  }
  await settle();
  globalThis.fetch = original;
  assert.equal(page.hint(), zh['command.upload.failed'], 'whose session it is, not answered: still this one');
  await then(page);
  said.ending = true;
  await page.wait(POLL_LATER_MS); // the receipt's next read: 401
  assert.equal(page.bar(), null, 'the sign-in page');
  said.ending = false;
  await page.signIn(); // the same user
  return page;
}

test('an upload refused for its token, unchecked, the session ending later: the draft the bar held comes back', async (t) => {
  const page = await refusedUnchecked(t, async () => {});
  assert.equal(page.bar()?.value, '两份资料 #工作', 'back in the empty bar');
  assert.deepEqual(page.held(), ['a.md']);
  assert.deepEqual([page.saves.length, page.uploads.length], [1, 1], 'nothing sent by itself');
});

test('an upload refused for its token, unchecked, then the bar changed: its draft is the bar no more, not kept', async (t) => {
  const page = await refusedUnchecked(t, (bar) => bar.type('另写的'));
  assert.equal(page.bar()?.value, '');
  assert.deepEqual([page.held(), page.receipts()], [[], [link(1)]]);
});

test('an upload refused for its token, unchecked, then Tab chose search: its draft is the bar no more, not kept', async (t) => {
  const page = await refusedUnchecked(t, async (bar) => {
    assert.equal(bar.label(), zh['command.mode.save']);
    assert.equal(await bar.tab(), false, 'the page took Tab');
    assert.equal(bar.label(), zh['command.mode.search'], 'its text and file as they were, its mode another');
  });
  assert.equal(page.bar()?.value, '');
  assert.deepEqual([page.held(), page.receipts()], [[], [link(1)]]);
  assert.deepEqual([page.saves.length, page.uploads.length], [1, 1], 'nothing sent by itself');
});

test('an upload refused for its token after Tab chose search while it went up: its draft not kept either', async (t) => {
  const page = await refusedUnchecked(
    t,
    async () => {},
    'csrf_failed',
    async (bar) => {
      assert.equal(await bar.tab(), false, 'the page took Tab');
      assert.equal(bar.label(), zh['command.mode.search']);
    },
  );
  assert.equal(page.bar()?.value, '');
  assert.deepEqual([page.held(), page.receipts()], [[], [link(1)]]);
  assert.deepEqual([page.saves.length, page.uploads.length], [1, 1], 'nothing sent by itself');
});

test('an upload refused for its token after Tab chose search and save again while it went up: its draft not kept either', async (t) => {
  const page = await refusedUnchecked(
    t,
    async () => {},
    'csrf_failed',
    async (bar) => {
      assert.equal(await bar.tab(), false);
      assert.equal(bar.label(), zh['command.mode.search']);
      assert.equal(await bar.tab(), false);
      assert.equal(bar.label(), zh['command.mode.save'], 'back to the mode it went up in');
    },
  );
  assert.equal(page.bar()?.value, '');
  assert.deepEqual([page.held(), page.receipts()], [[], [link(1)]]);
  assert.deepEqual([page.saves.length, page.uploads.length], [1, 1], 'nothing sent by itself');
});

test('an upload refused for anything else (403), the session ending later: as one not answered, its draft not kept', async (t) => {
  const page = await refusedUnchecked(t, async () => {}, 'forbidden');
  assert.equal(page.bar()?.value, '');
  assert.deepEqual([page.held(), page.receipts()], [[], [link(1)]]);
});

test('an upload refused (403) with the session still this one: the hint says so, everything stays, no receipt', async (t) => {
  const page = await home(t, { uploaded: () => json(403, { error: { code: 'forbidden' } }) });
  await page.type('说明');
  await page.attach(fileOf('a.md'));
  await page.enter();
  await settle();
  assert.equal(page.hint(), zh['command.upload.failed']);
  assert.equal(page.bar()?.value, '说明');
  assert.deepEqual([page.held(), page.receipts()], [['a.md'], []]);
  await act(async () => navigate(LINKS));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  assert.deepEqual(page.receipts(), [], 'the session did not change: no draft kept for later');
  assert.deepEqual([page.saves.length, page.uploads.length], [0, 1]);
});

test('the home page left while files go up, the session still on: no draft is kept for later (R8-01)', async (t) => {
  const page = await home(t, { uploaded: () => 'hang' });
  await page.type('说明');
  await page.attach(fileOf('a.md'));
  await page.enter();
  assert.equal(page.open(), 1);
  await act(async () => navigate(LINKS));
  await settle();
  assert.equal(page.open(), 0, 'given up');
  await act(async () => navigate('/'));
  await settle();
  assert.deepEqual(page.receipts(), [], 'no receipt: the session did not end');
  assert.equal(page.saves.length, 0);
});

test('a change to the bar while files go up gives the rest up; Enter again on the same files sends nothing more', async (t) => {
  const page = await home(t, { uploaded: () => 'hang' });
  await page.type('说明');
  await page.attach(fileOf('a.md'), fileOf('b.md'));
  await page.enter();
  await page.enter(); // what is on its way already
  assert.equal(page.uploads.length, 1);
  assert.equal(page.open(), 1);
  await page.type('说明，改了');
  assert.equal(page.open(), 0, 'given up');
  assert.equal(page.hint(), null);
  await page.wait(UPLOAD_WAIT_MS);
  assert.equal(page.uploads.length, 1);
  assert.equal(page.saves.length, 0);
  assert.equal(page.field.value, '说明，改了');
});

test('files the server did not take: the preview lists them and why; Save sends the rest only', async (t) => {
  const answers = [stored(1), refused(415, 'unsupported_media_type'), refused(413, 'payload_too_large')];
  const page = await home(t, {
    uploaded: (_, n) => answers[n - 1] ?? assert.fail('three files'),
    previewed: () => json(200, { items: [article(1), documentItem('notes')] }),
  });
  await page.type(link(1));
  await page.attach(fileOf('notes.md'), fileOf('photo.png'), fileOf('huge.pdf'));
  await page.enter();
  assert.deepEqual(page.previews, [
    { input_text: link(1), asset_ids: [asset(1)], source_kind: 'manual', client: 'web' },
  ]);
  const dialog = page.dialog();
  assert.ok(dialog);
  const counts = [...dialog.querySelectorAll('.stat')].map((stat) => [
    stat.querySelector('dt')?.textContent,
    stat.querySelector('dd')?.textContent,
  ]);
  assert.deepEqual(counts, [
    [zh['batch.preview.new'], '2'],
    [zh['batch.preview.existing'], '0'],
    [zh['batch.preview.repeated'], '0'],
    [zh['batch.preview.unsupported'], '2'],
  ]);
  const rows = [...dialog.querySelectorAll('.row')].map((row) => [
    row.querySelector('.row__title')?.textContent,
    row.querySelector('.row__sub')?.textContent ?? null,
    row.querySelector('.pill')?.textContent,
  ]);
  assert.deepEqual(rows, [
    [link(1), null, zh['batch.preview.new']],
    ['notes', null, zh['batch.preview.new']],
    ['photo.png', zh['batch.unsupported.type'], zh['batch.preview.unsupported']],
    [
      'huge.pdf',
      zh['batch.unsupported.size'].replace('{limit}', bytes(FILE_MAX_BYTES)),
      zh['batch.preview.unsupported'],
    ],
  ]);
  assert.equal(page.field.value, link(1), 'the bar keeps everything while the preview is open');
  assert.equal(page.held().length, 3);
  await page.press(zh['batch.preview.confirm'].replace('{count}', '2'));
  assert.deepEqual(page.saves, [{ input_text: link(1), asset_ids: [asset(1)], source_kind: 'manual', client: 'web' }]);
  assert.equal(page.field.value, '');
  assert.deepEqual(page.held(), []);
});

test('no file taken and no text: the preview lists them with nothing to save; Cancel leaves the bar', async (t) => {
  const page = await home(t, { uploaded: () => refused(415, 'unsupported_media_type') });
  await page.attach(fileOf('photo.png'));
  await page.enter();
  assert.equal(page.previews.length, 0, 'nothing to ask');
  const save = [...(page.dialog()?.querySelectorAll('button') ?? [])].find(
    (b) => b.textContent === zh['batch.preview.confirm'].replace('{count}', '0'),
  );
  assert.equal(save?.disabled, true);
  await page.press(zh['common.cancel']);
  assert.ok(page.dialog() === null, 'closed');
  assert.deepEqual(page.held(), ['photo.png']);
  assert.equal(page.saves.length, 0);
});

test('links and files of more than 20 items are previewed with the files taken', async (t) => {
  const links20 = Array.from({ length: 20 }, (_, i) => link(i));
  const page = await home(t, {
    previewed: () => json(200, { items: [...links20.map((_, i) => article(i)), documentItem('a')] }),
  });
  await page.type(links20.join(' '));
  await page.attach(fileOf('a.md'));
  await page.enter();
  assert.deepEqual(page.previews, [
    { input_text: links20.join(' '), asset_ids: [asset(1)], source_kind: 'manual', client: 'web' },
  ]);
  assert.ok(page.dialog(), 'shown: 21 items');
  await page.press(zh['batch.preview.confirm'].replace('{count}', '21'));
  assert.deepEqual(page.saves, page.previews);
});

test('a save of files refused: its draft comes back into the bar with its files', async (t) => {
  const page = await home(t, { saved: () => refused(422, 'invalid_request') });
  await page.type('说明');
  await page.attach(fileOf('a.md'));
  await page.enter();
  assert.equal(page.saves.length, 1);
  assert.equal(page.field.value, '说明');
  assert.deepEqual(page.held(), ['a.md']);
});

test('a file quarantined (409) or empty (422) is not supported either; too many requests (429) is no answer', async (t) => {
  const answers = [refused(409, 'invalid_state'), refused(422, 'invalid_request'), refused(429, 'rate_limited')];
  const page = await home(t, {
    uploaded: (_, n) => answers[n - 1] ?? assert.fail('three uploads'),
    previewed: () => json(200, { items: [{ ...documentItem('说明'), resource_type: 'note' }] }),
  });
  await page.type('说明');
  await page.attach(fileOf('a.md'), fileOf('empty.md'));
  await page.enter();
  const subs = [...(page.dialog()?.querySelectorAll('.row .row__sub') ?? [])].map((sub) => sub.textContent);
  assert.deepEqual(subs, [zh['batch.unsupported.type'], zh['batch.unsupported.type']]);
  assert.deepEqual(page.previews, [{ input_text: '说明', source_kind: 'manual', client: 'web' }], 'the text alone');
  await page.press(zh['common.cancel']);
  await page.removeFile(1);
  await page.enter();
  assert.equal(page.uploads.length, 3);
  assert.equal(page.hint(), zh['command.upload.failed']);
});

test('one file over 25 MiB is not uploaded: the preview lists it, the others are uploaded and saved', async (t) => {
  const page = await home(t, { previewed: () => json(200, { items: [documentItem('small')] }) });
  await page.attach(fileOf('huge.pdf', FILE_MAX_BYTES + 1), fileOf('small.md'));
  await page.enter();
  assert.deepEqual(
    page.uploads.map((u) => u.name),
    ['small.md'],
    'the big one is not sent',
  );
  assert.deepEqual(page.previews, [{ asset_ids: [asset(1)], source_kind: 'manual', client: 'web' }]);
  const rows = [...(page.dialog()?.querySelectorAll('.row') ?? [])].map((row) => [
    row.querySelector('.row__title')?.textContent,
    row.querySelector('.row__sub')?.textContent ?? null,
  ]);
  assert.deepEqual(rows, [
    ['small', null],
    ['huge.pdf', zh['batch.unsupported.size'].replace('{limit}', bytes(FILE_MAX_BYTES))],
  ]);
  await page.press(zh['batch.preview.confirm'].replace('{count}', '1'));
  assert.deepEqual(page.saves, [{ asset_ids: [asset(1)], source_kind: 'manual', client: 'web' }]);
});

/**
 * A save of `files` (a.md and b.md taken, any other refused) whose a.md was made and b.md failed: what putting its
 * draft back puts into the bar (ADR-082 point 3, ADR-083 point 5).
 */
async function partlyMade(t: TestContext, files: File[], previewed?: () => Response, typed = '') {
  const fileItem = (status: IngestionItem['status'], title: string) =>
    ({
      id: `${ID.slice(0, -1)}${title === 'a' ? 'a' : 'b'}`,
      status,
      resource_id: status === 'failed' ? null : 'r',
      warnings: [],
      resource_type: 'document',
      resource_subtype: null,
      title,
      link: null,
      tags: null,
    }) as IngestionItem;
  const page = await home(t, {
    uploaded: (file, n) => (file.name.endsWith('.md') ? stored(n) : refused(415, 'unsupported_media_type')),
    ...(previewed && { previewed }),
    status: () =>
      json(200, { id: ID, status: 'partial', items: [fileItem('succeeded', 'a'), fileItem('failed', 'b')], total: 2 }),
  });
  if (typed !== '') await page.type(typed);
  await page.attach(...files);
  await page.enter();
  if (previewed) await page.press(zh['batch.preview.confirm'].replace('{count}', '2'));
  assert.equal(page.saves.length, 1);
  assert.deepEqual(page.held(), [], 'the bar emptied once saved');
  await page.wait(0);
  await page.wait(1000); // the receipt read
  await page.restore();
  return page;
}

test("a partly made save's put-back holds the file of its failed item only, not the one made (R2-05)", async (t) => {
  const page = await partlyMade(t, [fileOf('a.md'), fileOf('b.md')]);
  assert.deepEqual(page.saves[0]?.asset_ids, [asset(1), asset(2)]);
  assert.deepEqual(page.held(), ['b.md']);
  assert.equal(page.field.value, '');
});

test("a partly made save's put-back keeps its command word: Enter again asks what the command asks (R6-04)", async (t) => {
  const later = { source_kind: 'manual', client: 'web', command: 'later', options: { read_later: true } };
  const page = await partlyMade(t, [fileOf('a.md'), fileOf('b.md')], undefined, '/待看 ');
  assert.deepEqual(page.saves, [{ ...later, asset_ids: [asset(1), asset(2)] }]);
  assert.equal(page.field.value, '/待看 ');
  assert.deepEqual(page.held(), ['b.md']);
  await page.enter();
  assert.deepEqual(page.saves.slice(1), [{ ...later, asset_ids: [asset(3)] }], 'the failed file alone, to Later');
});

test('a partly made save, previewed for a refused file: the put-back holds neither the refused nor the made', async (t) => {
  const page = await partlyMade(t, [fileOf('a.md'), fileOf('photo.png'), fileOf('b.md')], () =>
    json(200, { items: [documentItem('a'), documentItem('b')] }),
  );
  assert.deepEqual(page.saves[0]?.asset_ids, [asset(1), asset(3)]);
  assert.deepEqual(page.held(), ['b.md']);
  assert.equal(page.field.value, '');
});

test('a partly made save puts back its failed links and the files of its failed items only (R2-05)', () => {
  const a = fileOf('a.md');
  const b = fileOf('b.md');
  const photo = fileOf('photo.png'); // refused at upload: no item of it
  const files = [a, photo, b];
  const item = (status: IngestionItem['status'], itemLink: string | null) =>
    ({ status, link: itemLink, resource_id: status === 'failed' ? null : 'r' }) as IngestionItem;
  const receipt = (items: IngestionItem[] | null) =>
    ({
      draft: { text: `${link(1)} ${link(2)} 说明`, forced: null, files, itemFiles: [a, b] },
      status: items === null ? null : { items },
    }) as unknown as Receipt;
  const back = (items: IngestionItem[] | null) => {
    const r = receipt(items);
    return [backText(r), backFiles(r)];
  };
  assert.deepEqual(back(null), [`${link(1)} ${link(2)} 说明`, files], 'nothing known: the draft as it was');
  const none = [item('failed', link(1)), item('failed', link(2)), item('failed', null), item('failed', null)];
  assert.deepEqual(back(none), [`${link(1)} ${link(2)} 说明`, files], 'nothing made: the draft as it was');
  const all = [
    item('succeeded', link(1)),
    item('duplicate', link(2)),
    item('succeeded', null),
    item('duplicate', null),
  ];
  assert.deepEqual(back(all), [`${link(1)} ${link(2)} 说明`, files], 'nothing failed: the draft as it was');
  const fileFailed = [
    item('succeeded', link(1)),
    item('succeeded', link(2)),
    item('succeeded', null),
    item('failed', null),
  ];
  assert.deepEqual(back(fileFailed), ['', [b]], 'a file failed alone: that file, no text, no link made again');
  const both = [item('succeeded', link(1)), item('failed', link(2)), item('failed', null), item('duplicate', null)];
  assert.deepEqual(back(both), [link(2), [a]], 'a link and a file failed: both, and nothing else');
  // A draft typed with a command: its word as typed comes back first, so Enter asks what it asked (R6-04)
  const typed = (text: string, items: IngestionItem[]) => {
    const r = { ...receipt(items), draft: { ...receipt(items).draft, text } } as Receipt;
    return backText(r);
  };
  assert.equal(typed(`/待看 ${link(1)} ${link(2)} 说明`, fileFailed), '/待看 ');
  assert.equal(typed(`/待看 ${link(1)} ${link(2)} 说明`, both), `/待看 ${link(2)}`);
  assert.equal(typed(`/dk\n${link(1)} ${link(2)}`, both), `/dk ${link(2)}`, 'an alias, as typed');
  assert.equal(typed(`/没有这个 ${link(1)} ${link(2)}`, both), link(2), 'a word that chose no command is text');
  assert.equal(typed(` /待看 ${link(1)} ${link(2)}`, both), link(2), 'a command only at the start');
});

test('two attachments of the same bytes are an item each: both come back when both failed (R4-02)', () => {
  const a = fileOf('a.md');
  const copy = fileOf('copy of a.md');
  const item = (status: IngestionItem['status'], itemLink: string | null) =>
    ({ status, link: itemLink, resource_id: status === 'failed' ? null : 'r' }) as IngestionItem;
  const receipt = {
    draft: { text: `${link(1)} 说明`, forced: null, files: [a, copy], itemFiles: [a, copy] },
    status: { items: [item('succeeded', link(1)), item('failed', null), item('failed', null)] },
  } as unknown as Receipt;
  assert.deepEqual([backText(receipt), backFiles(receipt)], ['', [a, copy]]);
});

test("a draft's files come back with its text as typed; not with the failed links of a save that made items", () => {
  const files = [fileOf('a.md')];
  const made = (status: IngestionItem['status'], link: string | null) =>
    ({ status, link, resource_id: status === 'failed' ? null : 'r' }) as IngestionItem;
  const receipt = (items: IngestionItem[] | null) =>
    ({
      draft: { text: `${link(1)} ${link(2)}`, forced: null, files },
      status: items === null ? null : { items },
    }) as unknown as Receipt;
  assert.equal(backFiles(receipt(null)), files);
  assert.equal(backFiles(receipt([made('failed', link(1))])), files, 'nothing made: the draft as it was');
  assert.deepEqual(backFiles(receipt([made('succeeded', link(1)), made('failed', link(2))])), []);
  assert.equal(backText(receipt([made('succeeded', link(1)), made('failed', link(2))])), link(2));
  assert.equal(backFiles(receipt([made('succeeded', link(1)), made('failed', null)])), files, 'no failed link');
});
