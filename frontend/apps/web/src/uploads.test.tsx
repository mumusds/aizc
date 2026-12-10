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
import { backFiles, backText, forgetReceipts, type IngestionItem, type Receipt } from './ingest.ts';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';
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
 * preview by `previewed`, each save by `saved` (202 by default).
 */
async function home(
  t: TestContext,
  {
    uploaded = (_, n) => stored(n),
    previewed = () => assert.fail('no preview'),
    saved = () => json(202, RECEIPT),
  }: {
    uploaded?: (file: Uploaded, n: number) => Answer | Promise<Answer>;
    previewed?: (body: Record<string, unknown>) => Answer | Promise<Answer>;
    saved?: () => Response;
  } = {},
) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: Date.UTC(2026, 11, 10) });
  const uploads: Uploaded[] = [];
  const previews: Record<string, unknown>[] = [];
  const saves: Record<string, unknown>[] = [];
  let open = 0; // uploads sent and not answered nor given up
  users += 1;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const path = url.replace('/api/v1', '');
    const method = init?.method ?? 'GET';
    const given = () =>
      new Promise<never>((_, reject) =>
        init?.signal?.addEventListener('abort', () => reject(new DOMException('given up', 'AbortError'))),
      );
    if (path === '/auth/me') {
      return json(200, { id: `u-${users}`, workspace_id: 'w-1', username: 'lin', csrf_token: 't', locale: 'zh-CN' });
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
      return saved();
    }
    if (path === `/ingestions/${ID}` && method === 'GET') return json(503, { error: { code: 'unavailable' } });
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
  const type = (value: string) =>
    act(async () => {
      Object.getOwnPropertyDescriptor(dom.window.HTMLTextAreaElement.prototype, 'value')?.set?.call(field, value);
      field.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
    });
  /** Files pasted into the bar. */
  const attach = async (...files: File[]) => {
    await act(async () => {
      const event = new dom.window.Event('paste', { bubbles: true, cancelable: true });
      Object.assign(event, { clipboardData: { files, items: [], types: ['Files'], getData: () => '' } });
      field.dispatchEvent(event);
    });
    await settle();
  };
  const enter = async () => {
    await act(async () => {
      field.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    });
    await settle();
  };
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
  const receipts = () =>
    [...container.querySelectorAll('section.receipts .row .row__title')].map((title) => title.textContent);
  const wait = async (ms: number) => {
    await act(async () => t.mock.timers.tick(ms));
    await settle();
  };
  return {
    field,
    type,
    attach,
    enter,
    held,
    removeFile,
    dialog,
    press,
    hint,
    receipts,
    wait,
    uploads,
    previews,
    saves,
    open: () => open,
  };
}

const progress = (n: number, total: number) =>
  zh['command.upload.progress'].replace('{n}', String(n)).replace('{total}', String(total));

test('the files are checked in the bar first: too many, one too big, too much together', () => {
  const each = (n: number, size: number) => Array.from({ length: n }, (_, i) => fileOf(`${i}.txt`, size));
  assert.equal(overFiles(each(FILES_MAX, 1)), null);
  assert.equal(overFiles(each(FILES_MAX + 1, 1)), 'too_many');
  assert.equal(overFiles([fileOf('a.txt', FILE_MAX_BYTES)]), null);
  assert.equal(overFiles([fileOf('a.txt', FILE_MAX_BYTES + 1)]), 'too_big');
  assert.equal(overFiles([...each(4, FILE_MAX_BYTES)]), null); // 100 MiB exactly
  assert.equal(overFiles([...each(4, FILE_MAX_BYTES), fileOf('one more byte', 1)]), 'too_much');
  assert.equal(overFiles([...each(FILES_MAX + 1, FILE_MAX_BYTES)]), 'too_many'); // the first limit passed, in order
});

test('files over a limit: the hint says which, nothing is sent, the text and the files stay', async (t) => {
  const page = await home(t, { uploaded: () => assert.fail('no upload') });
  await page.type('附件说明');
  const cases: [File[], string][] = [
    [
      Array.from({ length: FILES_MAX + 1 }, (_, i) => fileOf(`${i}.md`)),
      zh['command.upload.too_many'].replace('{max}', String(FILES_MAX)),
    ],
    [[fileOf('big.pdf', FILE_MAX_BYTES + 1)], zh['command.upload.too_big'].replace('{limit}', bytes(FILE_MAX_BYTES))],
    [
      Array.from({ length: 5 }, (_, i) => fileOf(`${i}.pdf`, FILE_MAX_BYTES - 1)),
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

test('files alone: no text is sent, the receipt is titled by the first file; the same bytes twice are one id', async (t) => {
  const page = await home(t, { uploaded: () => stored(1) }); // both are the same bytes: the same asset
  await page.attach(fileOf('a.txt'), fileOf('b.txt'));
  await page.enter();
  assert.equal(page.uploads.length, 2);
  assert.deepEqual(page.saves, [{ asset_ids: [asset(1)], source_kind: 'manual', client: 'web' }]);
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
