// T001 on the home page: Enter in save mode sends createIngestion with an Idempotency-Key and frees the bar at once;
// the receipt says 已存入 only after the server answered 202, then follows the items (getIngestion) until the save
// ends; a save that got no 202 keeps its input as ADR-037 says. The end-to-end tests check the same against the real
// API and worker (tests/e2e/ingest.spec.ts).
import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { afterEach, type TestContext, test } from 'node:test';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { catalogs } from './i18n.ts';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';
import {
  ATTEMPTS_MAX,
  CHECK_AGAIN_MS,
  firstLine,
  forgetReceipts,
  type IngestionItem,
  type IngestionStatus,
  keptReceipts,
  POLL_FAST_FOR_MS,
  POLL_FIRST_MS,
  POLL_FOR_MS,
  POLL_LATER_MS,
  POLL_SLOW_MS,
  READ_WAIT_MS,
  readNoMore,
  RECEIPTS_KEPT,
  receiptsKept,
  SAVE_WAIT_MS,
} from './ingest.ts';
import { readFileSync } from 'node:fs';
import { rulesOf } from './css.testing.ts';
import { navigate } from './router.ts';
import { AUTH_TURN_MS } from './session.tsx';

const { document } = dom.window;
const original = globalThis.fetch;
const FETCH = Object.getOwnPropertyDescriptor(globalThis, 'fetch'); // put back as each case ends
const zh = catalogs['zh-CN'];
const en = catalogs.en;
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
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
const ID = '11111111-1111-4111-8111-111111111111';
const OTHER = '44444444-4444-4444-8444-444444444444'; // a second save's ingestion
const resource = (n: number) => `55555555-5555-4555-8555-${String(n).padStart(12, '0')}`;
const save = (n: number) => `66666666-6666-4666-8666-${String(n).padStart(12, '0')}`; // a further save's ingestion
const SAVE = /^66666666-6666-4666-8666-\d{12}$/; // the whole of such an ingestion's id
const RECEIPT = {
  ingestion_id: ID,
  job_id: '22222222-2222-4222-8222-222222222222',
  status: 'accepted',
  status_url: `/api/v1/ingestions/${ID}`,
};
const DAY_MS = 24 * 60 * 60 * 1000;
const JOB = RECEIPT.job_id;
const FETCH_JOB = '77777777-7777-4777-8777-777777777777'; // an article's fetch job, queued again (refreshResource)
/** The contract's Job (getJob), every field. */
interface Job {
  id: string;
  state: 'queued' | 'running' | 'retry_wait' | 'succeeded' | 'failed' | 'cancelled' | 'blocked';
  stage: string;
  attempt: number;
  max_attempts: number;
  error_code: string | null;
  updated_at: string;
}
const job = (over: Partial<Job> = {}): Job => ({
  id: JOB,
  state: 'failed',
  stage: 'ingest',
  attempt: 3,
  max_attempts: 3,
  error_code: 'handler_error',
  updated_at: '2026-12-03T00:00:00Z',
  ...over,
});

let mounted: (() => Promise<void>) | null = null;
afterEach(async () => {
  forgetReceipts(); // the page's memory is the module's: each case starts without the last one's, its timers too
  await mounted?.();
  mounted = null;
  // the requests held past RUNAWAY given up now, as the browser's fetch is when aborted: no turn of the next case (a
  // sign-in waits for this page's session turns) waits on them
  const ended = loops.splice(0);
  for (const loop of ended) for (const giveUp of [...loop.stalled]) giveUp();
  // the browser's own back (home put its guard in front of the case's fetches, R3-F01)
  if (FETCH) Object.defineProperty(globalThis, 'fetch', FETCH);
  else globalThis.fetch = original;
  Reflect.deleteProperty(dom.window.navigator, 'onLine'); // back to the browser's own (online)
  // a case that moved the clock no more after its runaway fails as it ends, after its cleanups (this hook runs before
  // the case's own t.after hooks, which run whatever it throws): a hook's failure, no pass, nor a kill (ADR-086 G2)
  assert.equal(
    ended.some((loop) => loop.runaway),
    false,
    `over ${RUNAWAY} requests in one millisecond, the case over`,
  );
});

const item = (over: Partial<IngestionItem> = {}): IngestionItem => ({
  id: '33333333-3333-4333-8333-333333333333',
  status: 'queued',
  resource_id: null,
  warnings: [],
  resource_type: 'project',
  resource_subtype: null,
  title: 'https://github.com/xxx/xxx',
  tags: null,
  ...over,
});
const status = (state: IngestionStatus['status'], items: IngestionItem[]): IngestionStatus => ({
  id: ID,
  status: state,
  items,
  total: items.length,
});

interface Sent {
  key: string | null;
  body: Record<string, unknown>;
}
/** A status read the page made: of a save (its ingestion) or of a job (its id). */
interface Read {
  kind: 'save' | 'job';
  of: string;
  path: string; // the request's whole path, past /api/v1 (a GET each)
  signal: AbortSignal | null | undefined;
}

/**
 * The home page signed in. Each POST /ingestions is answered by `post` (202 with RECEIPT by default); each GET of the
 * ingestion by the next of `statuses` (the last one again when they run out).
 */
// The page keeps receipts per user and workspace for as long as it is open (ingest.ts): each test signs in as a user of
// its own, so no test meets another's receipts.
let users_ = 0;
// More requests than this in one millisecond: the page asks again at once without end (ADR-086 G2, home: runaway)
const RUNAWAY = 1000;
/**
 * Each page of the case (home): the requests asked in the latest millisecond any was (the test's clock), whether they
 * passed RUNAWAY, and how to give up each request held since. Small, so the module keeps none of a page's scope.
 */
type Loop = { at: number; n: number; runaway: boolean; stalled: Set<() => void> };
const loops: Loop[] = [];
/** A request a case's own fetch passes on (home): which fetch below it answers it. */
const BELOW = Symbol('below');
type Passed = RequestInit & { [BELOW]?: number };
const LIN = { id: 'u-0', workspace_id: 'w-1', username: 'lin', csrf_token: 't' };
const lin = () => ({ ...LIN, id: `u-${(users_ += 1)}` });

async function home(
  t: TestContext,
  {
    locale = 'zh-CN',
    post,
    statuses = [],
    held,
    jobHeld,
    users = [lin()],
    preferences,
    me,
    meWait,
    jobs = [],
    retried,
    refreshed,
    answer,
    seen,
  }: {
    locale?: 'zh-CN' | 'en';
    post?: (sent: Sent, n: number) => Promise<Response> | Response;
    statuses?: (IngestionStatus | 'fail' | 'gone')[];
    held?: (n: number) => Promise<void> | undefined; // the n-th status read is answered once this settles
    jobHeld?: (n: number) => Promise<void> | undefined; // the n-th read of the save's job is answered once this settles
    users?: (typeof LIN)[]; // who is signed in first, then who signs in on each sign-in page after
    preferences?: Promise<void>; // the preferences are answered once this settles
    me?: () => typeof LIN; // who GET /auth/me says is signed in, once the page is up (another tab may change it)
    meWait?: () => Promise<void>; // GET /auth/me answers once this settles, once the page is up
    // each GET of the save's job, the next of these (the last again when they run out); 'hang' never answers
    jobs?: (Job | 'fail' | 'gone' | 'hang')[];
    // each POST of its retry, and its path (202 with its JobReceipt by default)
    retried?: (n: number, path: string) => Promise<Response> | Response;
    // each refreshResource (202 with a JobReceipt by default); 'hang' never answers
    refreshed?: (n: number) => Promise<Response> | Response | 'hang';
    // each status read, answered as this settles, in place of `statuses`, `held`, `jobs` and `jobHeld`; with it, a read
    // or retry of any save's job is answered (its job id is the post's), not only of JOB's
    answer?: (read: Read) => Promise<IngestionStatus | Job | 'fail' | 'gone'>;
    // each request from the page's first (the session's, as it starts), its method and its url as the page asked it
    // (the /api/v1 prefix included; a URL's or a Request's whole), before all else: before it is held past RUNAWAY,
    // and before it is routed (an unknown one included) (fix unit round 2 R2-F03)
    seen?: (method: string, url: string) => void;
  } = {},
) {
  t.mock.timers.enable({ apis: ['setTimeout', 'Date'], now: Date.UTC(2026, 11, 3) });
  let started = false;
  let checksOut = 0; // GET /auth/me requests the page has not had answered nor given up
  let checks = 0; // GET /auth/me requests once the page is up
  let requests = 0; // every request once the page is up
  const loop: Loop = { at: Number.NaN, n: 0, runaway: false, stalled: new Set() };
  loops.push(loop); // checked, and what it holds given up, as the case ends (afterEach)
  let hangReads = false; // status reads that never answer (until given up)
  const posts: Sent[] = [];
  const gets: string[] = [];
  const jobGets: string[] = [];
  // The status reads (getIngestion: 'save n'; getJob: 'job n') and the session checks once the page is up ('check n'),
  // in the order they begin, are answered ('… answered'), not answered (a check: 'check n not answered') and are given
  // up ('… given up': the page aborted it first; a held read given up is still answered later, as before, and the page
  // must take no answer of it).
  const events: string[] = [];
  const out = new Set<string>(); // status reads begun, neither answered nor given up
  const checking = new Set<string>(); // session checks begun, neither answered, not answered nor given up
  let mostOut = 0; // the most status reads out at once
  const begin = (name: string, signal: AbortSignal | null | undefined, read = true) => {
    events.push(name);
    (read ? out : checking).add(name);
    mostOut = Math.max(mostOut, out.size);
    signal?.addEventListener('abort', () => {
      if ((read ? out : checking).delete(name)) events.push(`${name} given up`);
    });
  };
  const answered = (name: string, how = 'answered') => {
    if (out.delete(name) || checking.delete(name)) events.push(`${name} ${how}`);
  };
  // with `answer`, a read given up fails at once, as the browser's fetch does (its answer, if it comes, is taken by none)
  const given = (init: RequestInit | undefined) =>
    new Promise<never>((_, reject) =>
      init?.signal?.addEventListener('abort', () => reject(new DOMException('given up', 'AbortError'))),
    );
  let retries = 0;
  const refreshes: { resource: string; body: unknown }[] = [];
  const searches: unknown[] = []; // POST /search, the live search's included
  const tokens: (string | null)[] = []; // the CSRF token each save carried: whose session sent it
  const preferenceTokens: (string | null)[] = []; // the CSRF token each preferences write carried (the settings page)
  const stub = (async (input: string | URL | Request, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const method = init?.method ?? (input instanceof Request ? input.method : 'GET');
    if (started) requests += 1;
    const path = url.replace('/api/v1', ''); // routed once seen (R2-F03)
    if (path === '/auth/me') {
      if (started) {
        const given = new Promise<never>((_, reject) =>
          init?.signal?.addEventListener('abort', () => reject(new DOMException('given up', 'AbortError'))),
        );
        checksOut += 1;
        checks += 1;
        const name = `check ${checks}`;
        begin(name, init?.signal, false);
        try {
          // given up before it began (the page left while it waited its turn): never answered, nor waited for (C04)
          if (init?.signal?.aborted) {
            if (checking.delete(name)) events.push(`${name} given up`);
            throw new DOMException('given up', 'AbortError');
          }
          await Promise.race([meWait?.(), given]);
        } catch (failure) {
          answered(name, 'not answered'); // one given up is so recorded (begin)
          throw failure;
        } finally {
          checksOut -= 1;
        }
        answered(name);
      }
      return json(200, { ...(me && started ? me() : users[0]), locale });
    }
    if (path === '/auth/login') {
      users.shift();
      return json(200, { ...users[0], locale });
    }
    if (path === '/settings/preferences') {
      if (method !== 'GET') preferenceTokens.push(new Headers(init?.headers).get('X-CSRF-Token'));
      await preferences;
      return json(200, { ...SAVED, locale });
    }
    if (path === '/ingestions' && method === 'POST') {
      const headers = new Headers(init?.headers);
      const sent = {
        key: headers.get('Idempotency-Key'),
        body: JSON.parse(String(init?.body)) as Record<string, unknown>,
      };
      posts.push(sent);
      tokens.push(headers.get('X-CSRF-Token'));
      const answer = post
        ? post(sent, posts.length)
        : json(202, { ...RECEIPT, status_url: `/api/v1/ingestions/${ID}` });
      return new Promise<Response>((resolve, reject) => {
        init?.signal?.addEventListener('abort', () => reject(new DOMException('given up', 'AbortError')));
        Promise.resolve(answer).then(resolve, reject);
      });
    }
    const asked = path.slice('/ingestions/'.length); // a status read (getIngestion) is of a save the tests make
    if (method === 'GET' && path.startsWith('/ingestions/') && (asked === ID || asked === OTHER || SAVE.test(asked))) {
      gets.push(path);
      const n = gets.length;
      begin(`save ${n}`, init?.signal);
      if (hangReads) {
        return new Promise<Response>((_, reject) =>
          init?.signal?.addEventListener('abort', () => reject(new DOMException('given up', 'AbortError'))),
        );
      }
      if (answer) {
        const next = await Promise.race([answer({ kind: 'save', of: asked, path, signal: init?.signal }), given(init)]);
        answered(`save ${n}`);
        if (next === 'gone') return json(404, { error: { code: 'not_found' } });
        return next === 'fail' ? json(503, { error: { code: 'unavailable' } }) : json(200, next);
      }
      await held?.(n);
      answered(`save ${n}`);
      const next = statuses[Math.min(n, statuses.length) - 1];
      if (next === 'gone') return json(404, { error: { code: 'not_found' } }); // none for the browser's session
      if (next === undefined || next === 'fail') return json(503, { error: { code: 'unavailable' } });
      if (next.id !== asked) throw new Error(`read ${asked}, the answer next is ${next.id}'s`); // as the test lines up
      return json(200, next);
    }
    const ofJob = /^\/jobs\/([0-9a-f-]{36})(\/retry)?$/.exec(path)?.[1];
    if (answer && ofJob && method === 'GET') {
      jobGets.push(path);
      const n = jobGets.length;
      begin(`job ${n}`, init?.signal);
      const next = await Promise.race([answer({ kind: 'job', of: ofJob, path, signal: init?.signal }), given(init)]);
      answered(`job ${n}`);
      if (next === 'gone') return json(404, { error: { code: 'not_found' } });
      return next === 'fail' ? json(503, { error: { code: 'unavailable' } }) : json(200, next);
    }
    if (path === `/jobs/${JOB}` && method === 'GET') {
      jobGets.push(path);
      const n = jobGets.length;
      begin(`job ${n}`, init?.signal);
      await jobHeld?.(n);
      const next = jobs[Math.min(n, jobs.length) - 1];
      if (next !== 'hang') answered(`job ${n}`);
      if (next === 'gone') return json(404, { error: { code: 'not_found' } }); // its row cleared (docs/16)
      if (next === 'hang') {
        return new Promise<Response>((_, reject) =>
          init?.signal?.addEventListener('abort', () => reject(new DOMException('given up', 'AbortError'))),
        );
      }
      if (next === undefined || next === 'fail') return json(503, { error: { code: 'unavailable' } });
      return json(200, next);
    }
    if ((path === `/jobs/${JOB}/retry` || (answer && ofJob && path.endsWith('/retry'))) && method === 'POST') {
      retries += 1;
      const answer = retried ? retried(retries, path) : json(202, { job_id: JOB, status_url: `/api/v1/jobs/${JOB}` });
      return new Promise<Response>((resolve, reject) => {
        init?.signal?.addEventListener('abort', () => reject(new DOMException('given up', 'AbortError')));
        Promise.resolve(answer).then(resolve, reject);
      });
    }
    const refreshing = /^\/resources\/([^/]+)\/refresh$/.exec(path);
    if (refreshing && method === 'POST') {
      refreshes.push({ resource: refreshing[1] ?? '', body: JSON.parse(String(init?.body)) as unknown });
      const answer = refreshed
        ? refreshed(refreshes.length)
        : json(202, { job_id: FETCH_JOB, status_url: `/api/v1/jobs/${FETCH_JOB}` });
      return new Promise<Response>((resolve, reject) => {
        init?.signal?.addEventListener('abort', () => reject(new DOMException('given up', 'AbortError')));
        if (answer !== 'hang') Promise.resolve(answer).then(resolve, reject);
      });
    }
    if (path === '/search' && method === 'POST') {
      searches.push(JSON.parse(String(init?.body)) as unknown);
      return json(200, { results: [] });
    }
    throw new Error(`unexpected ${method} ${url}`);
  }) as typeof fetch;
  // Every request the page makes passes this first, whatever fetch a case puts in front of the stub (fix unit round 3
  // R3-F01): a case's `globalThis.fetch = …` goes between this and the stub; its call of the fetch it replaced (this,
  // as read) goes on to the one below it, and putting that back (`globalThis.fetch = …` with it) takes the case's away.
  const layers: (typeof fetch)[] = [stub];
  const below = (input: string | URL | Request, init: Passed | undefined, at: number) =>
    (layers[at] ?? stub)(input, at > 0 ? { ...init, [BELOW]: at - 1 } : init);
  const guard = (async (input: string | URL | Request, init?: Passed) => {
    const passed = init?.[BELOW];
    if (passed !== undefined) return below(input, init, passed); // passed on by a case's fetch: seen, counted already
    // the request as the page asked it, whatever it asked with (a URL or a Request too), seen before all else (R2-F03)
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const method = init?.method ?? (input instanceof Request ? input.method : 'GET');
    seen?.(method, url);
    // counted from the page's first request, the session's as it opens included (fix unit round 2 R2-F02)
    [loop.at, loop.n] = Date.now() === loop.at ? [loop.at, loop.n + 1] : [Date.now(), 1];
    // asked again at once without end (each read made again as it fails), the case would never go on and the process
    // would run out of memory: past RUNAWAY none is answered, from then on, and the case fails as its clock next moves
    // (wait, later), by an assertion. One held is given up as the page aborts it (a session turn's limit too; the
    // signal it was asked with, a Request's own included, R3-F02) and as the case ends; one asked with a signal aborted
    // already is held till then, so none is asked again at once.
    if (loop.runaway || loop.n > RUNAWAY) {
      loop.runaway = true;
      const signal = init?.signal ?? (input instanceof Request ? input.signal : undefined);
      return new Promise<Response>((_, reject) => {
        const giveUp = () => {
          if (loop.stalled.delete(giveUp)) reject(new DOMException('given up', 'AbortError'));
        };
        loop.stalled.add(giveUp);
        signal?.addEventListener('abort', giveUp);
      });
    }
    return below(input, init, layers.length - 1);
  }) as typeof fetch;
  Object.defineProperty(globalThis, 'fetch', {
    configurable: true,
    enumerable: true,
    get: () => guard,
    set: (next: typeof fetch) => {
      if (next !== guard) layers.push(next);
      else if (layers.length > 1) layers.pop();
    },
  });
  dom.window.history.replaceState(null, '', '/');
  const container = document.body.appendChild(document.createElement('div'));
  const root = createRoot(container);
  await act(async () =>
    root.render(
      <Providers locale={locale}>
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
  started = true;
  const type = (value: string) =>
    act(async () => {
      const now = container.querySelector('textarea') ?? field; // the bar on the page now (it is new after a sign-in)
      Object.getOwnPropertyDescriptor(dom.window.HTMLTextAreaElement.prototype, 'value')?.set?.call(now, value);
      now.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
    });
  const enter = async () => {
    await act(async () => {
      const now = container.querySelector('textarea') ?? field;
      now.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    });
    await settle();
  };
  // checked each time the clock moves (wait, later)
  const noRunaway = () =>
    assert.equal(loop.runaway, false, `over ${RUNAWAY} requests in one millisecond: asked again at once without end`);
  const wait = async (ms: number) => {
    await act(async () => t.mock.timers.tick(ms));
    await settle();
    noRunaway();
  };
  /** The clock moved on, no timer run. */
  const later = async (ms: number) => {
    await act(async () => t.mock.timers.setTime(Date.now() + ms));
    noRunaway();
  };
  const section = () => container.querySelector('section.receipts');
  /** Each receipt row as it reads: its mark's name, title, detail and state (or its button). */
  const rows = () =>
    [...(section()?.querySelectorAll('.row') ?? [])].map((row) => ({
      mark: row.querySelector('.mark')?.getAttribute('aria-label') ?? null,
      title: row.querySelector('.row__title')?.textContent ?? '',
      sub: row.querySelector('.row__sub')?.textContent ?? null,
      meta: row.querySelector('.row__meta')?.textContent ?? null,
    }));
  const hint = () => container.querySelector('.cmd__hint')?.textContent ?? null;
  const label = () => container.querySelector('.mode-label')?.textContent;
  const hang = (on: boolean) => {
    hangReads = on;
  };
  /** Signs in on the sign-in page the page is on (as the next of `users`). */
  const signIn = async () => {
    const [user, secret] = [...container.querySelectorAll('input')];
    assert.ok(user && secret, 'the sign-in page');
    const set = (input: HTMLInputElement, value: string) => {
      Object.getOwnPropertyDescriptor(dom.window.HTMLInputElement.prototype, 'value')?.set?.call(input, value);
      input.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
    };
    await act(async () => {
      set(user, 'someone');
      set(secret, 'password');
    });
    await act(async () => container.querySelector<HTMLButtonElement>('button[type="submit"]')?.click());
    await settle();
  };
  const bar = () => container.querySelector('textarea');
  const button = (name: string) =>
    [...(section()?.querySelectorAll('button') ?? [])].find((b) => b.textContent === name) ?? null;
  return {
    container,
    field,
    type,
    enter,
    wait,
    later,
    section,
    rows,
    hint,
    label,
    hang,
    button,
    signIn,
    bar,
    posts,
    gets,
    jobGets,
    retries: () => retries,
    refreshes,
    searches,
    tokens,
    preferenceTokens,
    checksOut: () => checksOut,
    checks: () => checks,
    events,
    mostOut: () => mostOut,
    requests: () => requests,
  };
}

const settle = () =>
  act(async () => {
    for (let i = 0; i < 20; i += 1) await Promise.resolve();
  });

function offline() {
  Object.defineProperty(dom.window.navigator, 'onLine', { configurable: true, get: () => false });
}

test('Enter in save mode sends the text with a key of its own, frees the bar, and says 已存入 only after the 202', async (t) => {
  let answer: (response: Response) => void = () => {};
  const page = await home(t, {
    post: () => new Promise<Response>((resolve) => (answer = resolve)),
    statuses: [status('accepted', [item()]), status('completed', [item({ status: 'succeeded' })])],
  });
  await page.type('ai 编程 https://github.com/xxx/xxx');
  await page.enter();
  assert.equal(page.field.value, '', 'the bar is free at once');
  assert.equal(page.posts.length, 1);
  assert.deepEqual(page.posts[0]?.body, {
    input_text: 'ai 编程 https://github.com/xxx/xxx',
    source_kind: 'manual',
    client: 'web',
  });
  assert.match(page.posts[0]?.key ?? '', /^[0-9a-f]{32}$/);
  assert.deepEqual(page.rows(), [
    { mark: null, title: 'ai 编程 https://github.com/xxx/xxx', sub: null, meta: zh['receipt.sending'] },
  ]);
  assert.ok(!page.container.textContent?.includes(zh['receipt.saved_processing']), 'nothing says saved yet');

  await act(async () => answer(json(202, { ...RECEIPT, status_url: `/api/v1/ingestions/${ID}` })));
  await settle();
  await page.wait(0); // getIngestion at once
  assert.deepEqual(page.rows(), [
    {
      mark: zh['type.project'],
      title: 'https://github.com/xxx/xxx',
      sub: zh['receipt.saved_processing'],
      meta: zh['state.processing.queued'],
    },
  ]);
  await page.wait(1000);
  assert.deepEqual(page.rows()[0]?.meta, zh['receipt.done']);
  assert.equal(page.gets.length, 2);
  await page.wait(60_000);
  assert.equal(page.gets.length, 2, 'a save that ended is not asked about again');
  assert.equal(page.section()?.getAttribute('aria-label'), zh['receipt.title']);
});

test('each item is a row with its type, title and state, a text a snippet, a failed item said so', async (t) => {
  const items = [
    item({ id: 'a', status: 'succeeded', resource_type: 'website', resource_subtype: 'video', title: 'https://v/1' }),
    item({ id: 'b', status: 'processing', resource_type: 'note', resource_subtype: 'snippet', title: '第一行' }),
    item({ id: 'c', status: 'failed', resource_type: 'article', title: 'https://e.org/a', warnings: ['ITEM_FAILED'] }),
    item({ id: 'd', status: 'cancelled', resource_type: 'website', resource_subtype: 'bookmark', title: 'https://e/' }),
  ];
  const page = await home(t, { statuses: [status('partial', items)] });
  await page.type('https://v/1 第一行 https://e.org/a https://e/');
  await page.enter();
  await page.wait(0);
  assert.deepEqual(page.rows(), [
    {
      mark: zh['type.website.video'],
      title: 'https://v/1',
      sub: zh['receipt.saved_processing'],
      meta: zh['receipt.done'],
    },
    {
      mark: zh['type.note.snippet'],
      title: '第一行',
      sub: zh['receipt.saved_snippet'],
      meta: zh['state.processing.processing'],
    },
    {
      mark: zh['type.article'],
      title: 'https://e.org/a',
      sub: zh['receipt.failed'],
      meta: zh['state.processing.failed'] + zh['receipt.restore'], // failed for its own data: the bar (ADR-040)
    },
    { mark: zh['type.website.bookmark'], title: 'https://e/', sub: null, meta: zh['receipt.cancelled'] },
  ]);
  assert.ok(page.container.querySelector('.pill--danger'), 'a failure is told in the danger tone too');
});

/** Each row's tags (its foot), as the page shows them: each one's name and whose it says it is; null for no foot. */
const feet = (page: Awaited<ReturnType<typeof home>>) =>
  [...(page.section()?.querySelectorAll('.row') ?? [])].map((row) => {
    const foot = row.querySelector('.row__foot');
    return (
      foot &&
      [...foot.querySelectorAll('.tag')].map((tag) => ({
        name: tag.querySelector('.tag__name')?.textContent,
        by: tag.classList.contains('tag--ai') ? 'ai' : tag.getAttribute('title'),
      }))
    );
  });
const tagged = (name: string) => ({ name: zh['receipt.tag'].replace('{name}', name), by: zh['tag.by_user'] });

test("a stored item shows its tags as the user's, each written #name; one not stored yet shows none (ADR-044)", async (t) => {
  const items = [
    item({ id: 'a', status: 'succeeded', resource_id: resource(1), tags: ['ai', 'Rust'] }),
    item({ id: 'b', status: 'duplicate', resource_id: resource(2), tags: ['ai', '旧的'] }),
    item({ id: 'c', status: 'needs_action', resource_id: resource(3), tags: ['ai'] }), // has one, not stored
    item({ id: 'd', status: 'failed', warnings: ['ITEM_FAILED'] }),
    item({ id: 'e', status: 'succeeded', resource_id: resource(4), tags: [] }),
    item({ id: 'f', status: 'succeeded', resource_id: resource(5), tags: null }),
  ];
  const page = await home(t, { statuses: [status('partial', items)] });
  await page.type('#ai 编程笔记 https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  assert.deepEqual(feet(page), [
    [tagged('ai'), tagged('Rust')],
    [tagged('ai'), tagged('旧的')],
    null,
    null,
    null,
    null,
  ]);
});

test("a resource's tags read with a later save show on its rows in every receipt (ADR-044)", async (t) => {
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    statuses: [
      status('completed', [item({ status: 'succeeded', resource_id: resource(1), tags: ['ai'] })]),
      {
        ...status('completed', [
          item({ id: 'b', status: 'duplicate', resource_id: resource(1), tags: ['ai', 'rust'] }),
        ]),
        id: OTHER,
      },
    ],
  });
  await page.type('#ai 编程笔记 https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  assert.deepEqual(feet(page), [[tagged('ai')]]); // ended: read no more
  await page.type('#rust https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  assert.deepEqual(feet(page), [
    [tagged('ai'), tagged('rust')],
    [tagged('ai'), tagged('rust')],
  ]); // the later first
});

test('a read begun before the one that gave a resource its tags, answered after it, takes them back on no row', async (t) => {
  let release = () => {};
  const first = new Promise<void>((resolve) => (release = resolve));
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : undefined), // the first save's read, begun before the second's, answers last
    statuses: [
      status('completed', [item({ status: 'succeeded', resource_id: resource(1), tags: ['ai'] })]),
      {
        ...status('completed', [
          item({ id: 'b', status: 'duplicate', resource_id: resource(1), tags: ['ai', 'rust'] }),
        ]),
        id: OTHER,
      },
    ],
  });
  await page.type('#ai 编程笔记 https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  await page.type('#rust https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  assert.deepEqual(feet(page), [[tagged('ai'), tagged('rust')], null]); // the first save's row: not read yet
  release();
  await page.wait(0);
  assert.deepEqual(feet(page), [
    [tagged('ai'), tagged('rust')],
    [tagged('ai'), tagged('rust')],
  ]);
  await page.wait(60_000);
  assert.equal(page.gets.length, 2, 'the two overlapped, the same title: neither is read again');
});

test("a resource's title read with a later read shows on its rows in every receipt (ADR-059)", async (t) => {
  const link = 'https://e.org/a';
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    statuses: [
      status('processing', [
        item({ status: 'processing', resource_id: resource(1), resource_type: 'article', title: link }),
      ]),
      {
        ...status('completed', [
          item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title: link }),
        ]),
        id: OTHER,
      },
      status('completed', [
        item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
      ]),
    ],
  });
  await page.type(link);
  await page.enter();
  await page.wait(0);
  await page.type(link);
  await page.enter();
  await page.wait(0);
  assert.deepEqual(
    page.rows().map((row) => row.title),
    [link, link],
  ); // the second save merged and ended: read no more
  await page.wait(POLL_FIRST_MS); // the first save is read again: its page was read, the article titled by it
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题'],
  );
  await page.wait(60_000);
  assert.deepEqual(
    page.gets,
    [`/ingestions/${ID}`, `/ingestions/${OTHER}`, `/ingestions/${ID}`],
    'none overlapped: none read again',
  );
});

for (const [name, title] of [
  ['titled by its page', '短页'],
  ['its title still the link', 'https://e.org/a'],
] as const) {
  test(`a resource kept as a link shows its type on its rows in every receipt, ${name} (ADR-060, R1-F04)`, async (t) => {
    const link = 'https://e.org/a';
    const page = await home(t, {
      post: (_, n) => {
        const ingestion = n === 1 ? ID : OTHER;
        return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
      },
      statuses: [
        status('processing', [
          item({ status: 'processing', resource_id: resource(1), resource_type: 'article', title: link }),
        ]),
        {
          ...status('completed', [
            item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title: link }),
          ]),
          id: OTHER,
        },
        status('completed', [
          item({
            status: 'succeeded',
            resource_id: resource(1),
            resource_type: 'website',
            resource_subtype: 'bookmark',
            title,
          }),
        ]),
      ],
    });
    await page.type(link);
    await page.enter();
    await page.wait(0);
    await page.type(link);
    await page.enter();
    await page.wait(0);
    // the second save merged and ended: read no more
    assert.deepEqual(
      page.rows().map((row) => row.mark),
      [zh['type.article'], zh['type.article']],
    );
    await page.wait(POLL_FIRST_MS); // the first save is read again: the page kept as a link
    assert.deepEqual(
      page.rows().map((row) => row.mark),
      [zh['type.website.bookmark'], zh['type.website.bookmark']],
      "the first save's row and the merged save's show a website's bookmark",
    );
    assert.deepEqual(
      page.rows().map((row) => row.title),
      [title, title],
    );
  });
}

for (const [name, type, subtype, mark] of [
  ['two types', 'article', null, 'type.article'],
  ['two subtypes', 'website', 'video', 'type.website.video'],
] as const) {
  test(`reads that overlapped and gave a resource ${name} show the later-begun one's till one begun after both (ADR-060, R1-F04)`, async (t) => {
    let release = () => {};
    const first = new Promise<void>((resolve) => (release = resolve));
    const third = new Promise<void>(() => {}); // the read once more, never answered here
    const link = 'https://e.org/a';
    const page = await home(t, {
      post: (_, n) => {
        const ingestion = n === 1 ? ID : OTHER;
        return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
      },
      // the first save's read, begun before the second's, answers last: the page kept as a link, its title the same
      held: (n) => (n === 1 ? first : n === 3 ? third : undefined),
      statuses: [
        status('completed', [
          item({
            status: 'succeeded',
            resource_id: resource(1),
            resource_type: 'website',
            resource_subtype: 'bookmark',
            title: link,
          }),
        ]),
        {
          ...status('completed', [
            item({
              id: 'b',
              status: 'duplicate',
              resource_id: resource(1),
              resource_type: type,
              resource_subtype: subtype,
              title: link,
            }),
          ]),
          id: OTHER,
        },
      ],
    });
    await page.type(link);
    await page.enter();
    await page.wait(0);
    await page.type(link);
    await page.enter();
    await page.wait(0);
    release();
    await page.wait(0);
    await page.wait(0);
    // the two overlapped and differ in the type or subtype alone: the later-begun one's shows while the latest save is
    // read once more
    assert.deepEqual(
      page.rows().map((row) => row.mark),
      [zh[mark], zh[mark]],
    );
    assert.deepEqual(page.gets, [`/ingestions/${ID}`, `/ingestions/${OTHER}`, `/ingestions/${OTHER}`]);
  });
}

test('a read begun before the one that gave a resource its title, answered after it, takes it back on no row', async (t) => {
  let release = () => {};
  const first = new Promise<void>((resolve) => (release = resolve));
  const third = new Promise<void>(() => {}); // the read once more, never answered here
  const link = 'https://e.org/a';
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    // the first save's read, begun before the second's, answers last
    held: (n) => (n === 1 ? first : n === 3 ? third : undefined),
    statuses: [
      status('completed', [
        item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: link }),
      ]),
      {
        ...status('completed', [
          item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
        ]),
        id: OTHER,
      },
    ],
  });
  await page.type(link);
  await page.enter();
  await page.wait(0);
  await page.type(link);
  await page.enter();
  await page.wait(0);
  release();
  await page.wait(0);
  await page.wait(0);
  // the two overlapped and differ: the later-begun one's shows while the latest save is read once more (R2-F01)
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题'],
  );
  assert.deepEqual(page.gets, [`/ingestions/${ID}`, `/ingestions/${OTHER}`, `/ingestions/${OTHER}`]);
});

for (const order of ['the later-begun first', 'the earlier-begun first']) {
  test(`reads that overlapped and gave a resource two titles are settled by one begun after both: ${order}`, async (t) => {
    // R2-F01: the first save's read, begun first, reads the database once the page is read; the second save's, begun
    // while it was under way, read it before: answered in either order, neither is the newer by when it began
    const later = order === 'the later-begun first';
    let releaseFirst = () => {};
    let releaseSecond = () => {};
    const first = new Promise<void>((resolve) => (releaseFirst = resolve));
    const second = new Promise<void>((resolve) => (releaseSecond = resolve));
    const link = 'https://e.org/a';
    const page = await home(t, {
      post: (_, n) => {
        const ingestion = n === 1 ? ID : OTHER;
        return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
      },
      held: (n) => (n === 1 ? first : n === 2 ? second : undefined),
      statuses: [
        status('completed', [
          item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
        ]),
        {
          ...status('completed', [
            item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title: link }),
          ]),
          id: OTHER,
        },
        // read once more, after both: the latest save that shows the resource
        {
          ...status('completed', [
            item({
              id: 'b',
              status: 'duplicate',
              resource_id: resource(1),
              resource_type: 'article',
              title: '页的标题',
            }),
          ]),
          id: OTHER,
        },
      ],
    });
    await page.type(link);
    await page.enter();
    await page.wait(0);
    await page.type(link);
    await page.enter();
    await page.wait(0);
    (later ? releaseSecond : releaseFirst)();
    await page.wait(0);
    (later ? releaseFirst : releaseSecond)();
    await page.wait(0);
    await page.wait(0);
    assert.deepEqual(
      page.rows().map((row) => row.title),
      ['页的标题', '页的标题'],
    );
    await page.wait(60_000);
    assert.deepEqual(
      page.gets,
      [`/ingestions/${ID}`, `/ingestions/${OTHER}`, `/ingestions/${OTHER}`],
      'read once more, once',
    );
  });
}

test('two titles left to settle while a save that shows the resource is still followed: its next read settles them', async (t) => {
  // R3-F01: the first save, still under way (another item), is read again a second on: nothing is read once more
  let releaseFirst = () => {};
  let releaseSecond = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const second = new Promise<void>((resolve) => (releaseSecond = resolve));
  const link = 'https://e.org/a';
  const titled = item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' });
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : n === 2 ? second : undefined),
    statuses: [
      status('processing', [titled, item({ id: 'x', status: 'processing', title: 'https://e.org/x' })]),
      {
        ...status('completed', [
          item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title: link }),
        ]),
        id: OTHER,
      },
      status('completed', [titled, item({ id: 'x', status: 'succeeded', title: 'https://e.org/x' })]),
    ],
  });
  await page.type(`${link} https://e.org/x`);
  await page.enter();
  await page.wait(0);
  await page.type(link);
  await page.enter();
  await page.wait(0);
  releaseSecond();
  await page.wait(0);
  releaseFirst();
  await page.wait(0);
  await page.wait(0);
  assert.deepEqual(
    page.gets,
    [`/ingestions/${ID}`, `/ingestions/${OTHER}`],
    'the first save is read again in a second',
  );
  await page.wait(POLL_FIRST_MS);
  await page.wait(60_000);
  assert.deepEqual(page.gets, [`/ingestions/${ID}`, `/ingestions/${OTHER}`, `/ingestions/${ID}`]);
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题', 'https://e.org/x'],
  );
});

test('two titles left to settle while the latest save that shows the resource has its job read: its save is read once that read ends', async (t) => {
  // fix round 4 R4-F02 and R4-F03: a title waits for a read of a save, not of a job. The second save, failed, has its
  // job read when the titles are found to differ: its save read once more is asked at once, made as the job read ends
  // (here with no answer, its job asked again in three seconds)
  let releaseFirst = () => {};
  let releaseSecond = () => {};
  let answerJob = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const second = new Promise<void>((resolve) => (releaseSecond = resolve));
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const link = 'https://e.org/a';
  const failedB = item({
    id: 'b',
    status: 'failed',
    resource_id: resource(1),
    resource_type: 'article',
    title: link,
    warnings: ['handler_error'],
  });
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : n === 2 ? second : undefined),
    statuses: [
      status('completed', [
        item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
      ]),
      { ...status('failed', [failedB]), id: OTHER },
      { ...status('failed', [{ ...failedB, title: '页的标题' }]), id: OTHER },
    ],
    jobs: ['fail', job()],
    jobHeld: (n) => (n === 1 ? jobOut : undefined),
  });
  await page.type(link);
  await page.enter();
  await page.wait(0);
  await page.type(link);
  await page.enter();
  await page.wait(0);
  await act(async () => releaseSecond()); // the second save: failed, its job read, held
  await settle();
  assert.equal(page.jobGets.length, 1);
  await act(async () => releaseFirst()); // the first, begun first: the page's title; the two differ
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'not beside the job read');
  await act(async () => answerJob()); // no answer: its job asked again in three seconds
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets, [`/ingestions/${ID}`, `/ingestions/${OTHER}`, `/ingestions/${OTHER}`]);
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题'],
  );
});

test('two titles left to settle while the latest save that shows the resource has its job asked again: its save is read at once', async (t) => {
  // fix round 5 (R4-F02's rule): a read of its job asked for settles no title either; the second save's job read got
  // no answer before the titles are found to differ, asked again in three seconds: its save is read now, not after
  let releaseFirst = () => {};
  let releaseSecond = () => {};
  let answerJob = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const second = new Promise<void>((resolve) => (releaseSecond = resolve));
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const link = 'https://e.org/a';
  const failedB = item({
    id: 'b',
    status: 'failed',
    resource_id: resource(1),
    resource_type: 'article',
    title: link,
    warnings: ['handler_error'],
  });
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : n === 2 ? second : undefined),
    statuses: [
      status('completed', [
        item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
      ]),
      { ...status('failed', [failedB]), id: OTHER },
      { ...status('failed', [{ ...failedB, title: '页的标题' }]), id: OTHER },
    ],
    jobs: ['fail', job()],
    jobHeld: (n) => (n === 1 ? jobOut : undefined),
  });
  await page.type(link);
  await page.enter();
  await page.wait(0);
  await page.type(link);
  await page.enter();
  await page.wait(0);
  await act(async () => releaseSecond()); // the second save: failed, its job read, held
  await settle();
  await act(async () => answerJob()); // no answer: its job asked again in three seconds
  await settle();
  await act(async () => releaseFirst()); // the first, begun first: the page's title; the two differ
  await settle();
  await page.wait(0);
  // its save read at once (failed, the page's title), then its job, not known yet, at once too
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 2], 'its save read at once');
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题'],
  );
});

test('a save’s job read 404 twice, neither check answered, a second apart: the read held made after the first, its job read at once, again three seconds after the second', async (t) => {
  // fix round 4 R4-F03 (of two reads of its job asked for, the one due sooner is kept), as ADR-085 has it: a save read
  // asked for while its job is read (two titles to settle) waits for that read's 404 to be checked. Not answered: the
  // read is made (failed), and its job read at once (sooner than the three seconds the check asked: that one is
  // dropped for it), 404 too, checked; not answered a second later: its job read three seconds after that, not after
  // the first
  let releaseFirst = () => {};
  let releaseSecond = () => {};
  let answerJob = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const second = new Promise<void>((resolve) => (releaseSecond = resolve));
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const unanswered: (() => void)[] = [];
  let hold = false;
  const link = 'https://e.org/a';
  const failedB = item({
    id: 'b',
    status: 'failed',
    resource_id: resource(1),
    resource_type: 'article',
    title: link,
    warnings: ['handler_error'],
  });
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : n === 2 ? second : undefined),
    statuses: [
      status('completed', [
        item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
      ]),
      { ...status('failed', [failedB]), id: OTHER },
      { ...status('failed', [{ ...failedB, title: '页的标题' }]), id: OTHER },
    ],
    jobs: ['gone', 'gone', job()],
    jobHeld: (n) => (n === 1 ? jobOut : undefined),
    meWait: () =>
      hold
        ? new Promise<void>((_, reject) => unanswered.push(() => reject(new Error('no answer'))))
        : Promise.resolve(),
  });
  const noAnswer = async () => {
    await act(async () => unanswered.shift()?.());
    await settle();
  };
  await page.type(link);
  await page.enter();
  await page.wait(0);
  await page.type(link);
  await page.enter();
  await page.wait(0);
  await act(async () => releaseSecond()); // the second save: failed, its job read, held
  await settle();
  await act(async () => releaseFirst()); // the first: the page's title; the second's save read asked for
  await settle();
  hold = true;
  await act(async () => answerJob()); // 404: its check out, held
  await settle();
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [2, 1], 'its save not read while its job’s 404 is checked');
  await noAnswer(); // the first check: the read held, failed; its job read at once, 404, its check out
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 2]);
  await page.wait(POLL_FIRST_MS);
  await noAnswer(); // the second, a second later: asked again in three seconds from then
  await page.wait(POLL_LATER_MS - 1);
  assert.equal(page.jobGets.length, 2, 'not three seconds after the first check, nor before its own three seconds');
  await page.wait(1);
  assert.equal(page.jobGets.length, 3, 'three seconds after the second check');
});

test('two titles left to settle when a 401 ends the session: the read once more is made when the same user is back', async (t) => {
  // R3-F01: the first save's read, begun first, answers last with the page's title; the read once more meets a 401
  const me = lin();
  let releaseFirst = () => {};
  let releaseSecond = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const second = new Promise<void>((resolve) => (releaseSecond = resolve));
  const link = 'https://e.org/a';
  const page = await home(t, {
    users: [me, me],
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : n === 2 ? second : undefined),
    statuses: [
      status('completed', [
        item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
      ]),
      {
        ...status('completed', [
          item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title: link }),
        ]),
        id: OTHER,
      },
      {
        ...status('completed', [
          item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
        ]),
        id: OTHER,
      },
    ],
  });
  await page.type(link);
  await page.enter();
  await page.wait(0);
  await page.type(link);
  await page.enter();
  await page.wait(0);
  releaseSecond();
  await page.wait(0);
  const original = globalThis.fetch;
  let ended = false;
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.includes('/ingestions/') && !ended
      ? ((ended = true), json(401, { error: { code: 'not_authenticated' } }))
      : original(url, init)) as typeof fetch;
  releaseFirst();
  await page.wait(0);
  await page.wait(0);
  assert.ok(ended, 'read once more, and answered 401');
  assert.equal(page.bar() === null, true, 'signed out');
  await page.signIn();
  await page.wait(0);
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题'],
  );
  assert.deepEqual(page.gets, [`/ingestions/${ID}`, `/ingestions/${OTHER}`, `/ingestions/${OTHER}`]);
});

test('two titles left to settle when the receipt read once more is pushed out: one still showing the resource is read', async (t) => {
  // R3-F01: the first save did not make all its items, so it stays however far back; the second, read once more, is
  // pushed out by the saves after it before its read answers
  let releaseFirst = () => {};
  let releaseSecond = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const second = new Promise<void>((resolve) => (releaseSecond = resolve));
  const never = new Promise<void>(() => {});
  const ingestion = (n: number) => (n === 1 ? ID : n === 2 ? OTHER : save(n));
  const others = Array.from({ length: RECEIPTS_KEPT }, (_, i) => i + 3); // enough to push the second save out
  const link = 'https://e.org/a';
  // each save's page has a title of its own, not its link: a row shows it only once its own read answered
  const saved = (n: number) => ({
    ...status('completed', [item({ status: 'succeeded', resource_id: resource(n), title: `页 ${n}` })]),
    id: save(n),
  });
  const failed = item({
    id: 'x',
    status: 'failed',
    resource_id: null,
    title: 'https://e.org/x',
    warnings: ['ITEM_FAILED'],
  });
  const page = await home(t, {
    post: (_, n) =>
      json(202, { ...RECEIPT, ingestion_id: ingestion(n), status_url: `/api/v1/ingestions/${ingestion(n)}` }),
    held: (n) => (n === 1 ? first : n === 2 ? second : n === 3 ? never : undefined),
    statuses: [
      status('partial', [
        item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
        failed,
      ]),
      {
        ...status('completed', [
          item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title: link }),
        ]),
        id: OTHER,
      },
      'fail', // the second save's read once more: never answered
      ...others.slice(0, -1).map(saved),
      // the first save read once more, as the twelfth save after the second pushes it out, before that save's read
      status('partial', [
        item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
        failed,
      ]),
      ...others.slice(-1).map(saved),
    ],
  });
  await page.type(`${link} https://e.org/x`);
  await page.enter();
  await page.wait(0);
  await page.type(link);
  await page.enter();
  await page.wait(0);
  releaseSecond();
  await page.wait(0);
  releaseFirst();
  await page.wait(0);
  const titles = () => page.rows().map((row) => row.title);
  assert.deepEqual(titles(), [link, link, 'https://e.org/x'], "the later-begun read's title, till settled");
  for (const n of others) {
    await page.type(`https://e.org/${n}`);
    await page.enter();
    await page.wait(0);
  }
  await page.wait(0);
  // the second save, read once more, is pushed out with the twelfth save after it; the first, then, is read once more
  // (its row of the resource is past the twelve shown by then: the title is settled for when it shows)
  const read = (ingestion: string) => `/ingestions/${ingestion}`;
  assert.deepEqual(page.gets, [
    read(ID),
    read(OTHER),
    read(OTHER),
    ...others.slice(0, -1).map((n) => read(save(n))),
    read(ID),
    read(save(others.at(-1) ?? 0)),
  ]);
  assert.deepEqual(titles().slice(-1), ['https://e.org/x'], 'its failed item still waits');
  // closing check C03: each read was given the answer lined up for it: the last save shows its own page, not the
  // first save's answer (were the first save's read once more answered last, the last save's read would get it)
  assert.equal(titles()[0], `页 ${others.at(-1)}`);
  // fix unit R1-F04: the read once more gave the first save's row of the resource the page's title (that row not shown)
  const kept = keptReceipts().at(-1);
  assert.equal(kept?.status?.items[0]?.resource_id, resource(1), 'the first save, kept');
  assert.equal(kept?.status?.items[0]?.title, '页的标题');
  // R4-F02: the read once more was answered and settled the title: nothing is read again, each step of the hour on
  const asked = page.gets.length;
  for (const step of [POLL_FIRST_MS, POLL_LATER_MS, POLL_SLOW_MS, POLL_FOR_MS]) {
    await page.wait(step);
    assert.equal(page.gets.length, asked, `after ${step} ms more`);
  }
});

test('a title pending while the save that shows it has its next read due past its hour: the other save is read', async (t) => {
  // R4-F01: the first save, under way (another item), is read in its last half minute: its next read would come past
  // its hour, so it settles nothing; the second, ended, is read once more at once
  let releaseFirst = () => {};
  let releaseSecond = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const second = new Promise<void>((resolve) => (releaseSecond = resolve));
  const link = 'https://e.org/a';
  const other = (status: 'processing' | 'succeeded') => item({ id: 'x', status, title: 'https://e.org/x' });
  const article = (title: string) =>
    item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title });
  const duplicate = (title: string) => ({
    ...status('completed', [
      item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title }),
    ]),
    id: OTHER,
  });
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 2 ? first : n === 3 ? second : undefined),
    statuses: [
      status('processing', [article(link), other('processing')]),
      status('processing', [article('页的标题'), other('processing')]),
      duplicate(link),
      duplicate('页的标题'),
    ],
  });
  await page.type(`${link} https://e.org/x`);
  await page.enter();
  await page.wait(0); // read once; the next a second on
  await page.later(POLL_FOR_MS - 20_000);
  await page.wait(POLL_FIRST_MS); // its next read, 19 seconds before its hour ends, held
  await page.type(link);
  await page.enter();
  await page.wait(0);
  releaseSecond();
  await page.wait(0);
  releaseFirst(); // still under way: read again in half a minute, past its hour
  await page.wait(0);
  await page.wait(0);
  assert.deepEqual(page.gets, [
    `/ingestions/${ID}`,
    `/ingestions/${ID}`,
    `/ingestions/${OTHER}`,
    `/ingestions/${OTHER}`,
  ]);
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题', 'https://e.org/x'],
  );
  await page.wait(POLL_SLOW_MS);
  assert.equal(page.gets.length, 4, 'nothing more: the first save is past its hour');
});

test('a title pending while the save that shows it has its next read due in its hour, that comes past it: the other save is read', async (t) => {
  // R4-F01: the first save, under way, has its next read due in its hour, so it settles the title; the computer
  // sleeps past that hour; when the read comes due it is past the hour and asks nothing: the second save is read
  let releaseFirst = () => {};
  let releaseSecond = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const second = new Promise<void>((resolve) => (releaseSecond = resolve));
  const link = 'https://e.org/a';
  const other = item({ id: 'x', status: 'processing', title: 'https://e.org/x' });
  const article = (title: string) =>
    item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title });
  const duplicate = (title: string) => ({
    ...status('completed', [
      item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title }),
    ]),
    id: OTHER,
  });
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 2 ? first : n === 3 ? second : undefined),
    statuses: [
      status('processing', [article(link), other]),
      status('processing', [article('页的标题'), other]),
      duplicate(link),
      duplicate('页的标题'),
    ],
  });
  await page.type(`${link} https://e.org/x`);
  await page.enter();
  await page.wait(0); // read once; the next a second on
  await page.later(POLL_FOR_MS - 60_000);
  await page.wait(POLL_FIRST_MS); // its next read, 59 seconds before its hour ends, held
  await page.type(link);
  await page.enter();
  await page.wait(0);
  releaseSecond();
  await page.wait(0);
  releaseFirst(); // still under way: read again in half a minute, in its hour
  await page.wait(0);
  await page.wait(0);
  assert.equal(page.gets.length, 3, "the title waits for the first save's next read");
  await page.later(60_000); // the computer sleeps past the first save's hour
  await page.wait(0); // the read due comes past it: nothing is asked of the first save; the second is read
  await page.wait(0);
  await page.wait(0);
  assert.deepEqual(page.gets, [
    `/ingestions/${ID}`,
    `/ingestions/${ID}`,
    `/ingestions/${OTHER}`,
    `/ingestions/${OTHER}`,
  ]);
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题', 'https://e.org/x'],
  );
  await page.wait(POLL_SLOW_MS);
  assert.equal(page.gets.length, 4, 'nothing more: the first save is past its hour');
});

test('a title pending while the save that shows it is being read as its hour ends: that read given up, the other save is read', async (t) => {
  // R4-F01: the first save, under way, is read five seconds before its hour ends; the read has no answer and is given
  // up as the hour ends: it is not asked again, and the second save is read for the title
  let releaseFirst = () => {};
  let releaseSecond = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const second = new Promise<void>((resolve) => (releaseSecond = resolve));
  const link = 'https://e.org/a';
  const other = item({ id: 'x', status: 'processing', title: 'https://e.org/x' });
  const article = (title: string) =>
    item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title });
  const duplicate = (title: string) => ({
    ...status('completed', [
      item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title }),
    ]),
    id: OTHER,
  });
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 2 ? first : n === 3 ? second : undefined),
    statuses: [
      status('processing', [article(link), other]),
      status('processing', [article('页的标题'), other]),
      duplicate(link),
      'fail', // the first save's read five seconds before its hour ends: never answered (hang)
      duplicate('页的标题'),
    ],
  });
  await page.type(`${link} https://e.org/x`);
  await page.enter();
  await page.wait(0); // read once; the next a second on
  await page.later(POLL_FOR_MS - 36_000);
  await page.wait(POLL_FIRST_MS); // its next read, 35 seconds before its hour ends, held
  await page.type(link);
  await page.enter();
  await page.wait(0);
  releaseSecond();
  await page.wait(0);
  releaseFirst(); // still under way: read again in half a minute, five seconds before its hour ends
  await page.wait(0);
  await page.wait(0);
  page.hang(true);
  await page.wait(POLL_SLOW_MS);
  page.hang(false); // that read still never answers
  assert.equal(page.gets.length, 4, 'the title waits for the read under way');
  await page.wait(5000); // the hour ends: the read is given up
  await page.wait(0);
  await page.wait(0);
  assert.deepEqual(page.gets, [
    `/ingestions/${ID}`,
    `/ingestions/${ID}`,
    `/ingestions/${OTHER}`,
    `/ingestions/${ID}`,
    `/ingestions/${OTHER}`,
  ]);
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题', 'https://e.org/x'],
  );
  await page.wait(POLL_SLOW_MS);
  assert.equal(page.gets.length, 5, 'nothing more: the first save is past its hour');
});

test('a title pending, a read failed before its hour ends and its next due past it: the other save, in its hour, is read', async (t) => {
  // closing check C01: the two saves' hours end half a second apart; the first save, under way, is read 4.5 seconds
  // before its hour ends and fails: its next read would come past its hour, so the second save is read once more
  let releaseFirst = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const link = 'https://e.org/a';
  const other = item({ id: 'x', status: 'processing', title: 'https://e.org/x' });
  const article = (title: string) =>
    item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title });
  const duplicate = (title: string) => ({
    ...status('completed', [
      item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title }),
    ]),
    id: OTHER,
  });
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : undefined),
    statuses: [
      status('processing', [article('页的标题'), other]),
      duplicate(link),
      'fail',
      'fail',
      duplicate('页的标题'),
    ],
  });
  await page.type(`${link} https://e.org/x`);
  await page.enter();
  await page.wait(0); // the first save's read, held
  await page.wait(500);
  await page.type(link); // the second save, half a second on: its hour ends half a second after the first's
  await page.enter();
  await page.wait(0);
  releaseFirst(); // overlapped, two titles: pending; the first save under way, read again in a second
  await page.wait(0);
  await page.wait(0);
  assert.equal(page.gets.length, 2, `${page.gets}`);
  await page.later(POLL_FOR_MS - 35_000);
  await page.wait(0); // the first save read 34.5 s before its hour ends: 503, the next in 30 s (in its hour)
  await page.wait(0);
  assert.equal(page.gets.length, 3, `${page.gets}`);
  await page.wait(POLL_SLOW_MS); // read 4.5 s before its hour ends: 503, the next past it; the second has 5 s left
  await page.wait(0);
  await page.wait(0);
  assert.deepEqual(
    page.gets,
    [ID, OTHER, ID, ID, OTHER].map((x) => `/ingestions/${x}`),
  );
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题', 'https://e.org/x'],
  );
  await page.wait(POLL_SLOW_MS);
  assert.equal(page.gets.length, 5, 'nothing more: both saves are past their hours');
});

test('a title pending, the latest save read last failed and its next due past its hour: not read sooner, the other is', async (t) => {
  // closing check C01: as above, the save under way the later one; it is the latest to show the resource, but waits
  // for its own next read (past its hour): the earlier save, still in its hour, is read once more instead (reading
  // the later one again at once would ask it again and again while the server fails)
  let releaseFirst = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const link = 'https://e.org/a';
  const article = status('completed', [
    item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
  ]);
  const underWay = {
    ...status('processing', [
      item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title: link }),
      item({ id: 'x', status: 'processing', title: 'https://e.org/x' }),
    ]),
    id: OTHER,
  };
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : undefined),
    statuses: [article, underWay, 'fail', 'fail', article],
  });
  await page.type(link);
  await page.enter();
  await page.wait(0); // the first save's read, held
  await page.wait(500);
  await page.type(`${link} https://e.org/x`); // the second, half a second on: its hour ends half a second later
  await page.enter();
  await page.wait(0); // under way: read again in a second
  releaseFirst(); // overlapped, two titles: pending
  await page.wait(0);
  await page.wait(0);
  assert.equal(page.gets.length, 2, `${page.gets}`);
  await page.later(POLL_FOR_MS - 35_000);
  await page.wait(0); // the second save read 34.5 s before its hour ends: 503, the next in 30 s (in its hour)
  await page.wait(0);
  assert.equal(page.gets.length, 3, `${page.gets}`);
  await page.wait(POLL_SLOW_MS); // read 4.5 s before its hour ends: 503, the next past it; the first has 4 s left
  await page.wait(0);
  await page.wait(0);
  assert.deepEqual(
    page.gets,
    [ID, OTHER, OTHER, OTHER, ID].map((x) => `/ingestions/${x}`),
  );
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', 'https://e.org/x', '页的标题'],
  );
  await page.wait(POLL_SLOW_MS);
  assert.equal(page.gets.length, 5, 'nothing more: both saves are past their hours');
});

test('a title pending, its save read once more answered 404: while the session is checked, and after, it is not read', async (t) => {
  // closing check C02: the second save, read once more, has no record for the browser's session; while the session
  // is checked it counts as being read (a third save meanwhile does not have it read again); once the session is the
  // same, it is read no more, and the first save is read once more
  let releaseFirst = () => {};
  let releaseSecond = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const second = new Promise<void>((resolve) => (releaseSecond = resolve));
  let hold = false;
  let checked = () => {};
  const link = 'https://e.org/a';
  const ingestion = (n: number) => (n === 1 ? ID : n === 2 ? OTHER : save(n));
  const article = (title: string) =>
    status('completed', [item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title })]);
  const page = await home(t, {
    post: (_, n) =>
      json(202, { ...RECEIPT, ingestion_id: ingestion(n), status_url: `/api/v1/ingestions/${ingestion(n)}` }),
    held: (n) => (n === 1 ? first : n === 2 ? second : undefined),
    meWait: () => (hold ? ((hold = false), new Promise<void>((resolve) => (checked = resolve))) : Promise.resolve()),
    statuses: [
      article('页的标题'),
      {
        ...status('completed', [
          item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title: link }),
        ]),
        id: OTHER,
      },
      'gone',
      {
        ...status('completed', [
          item({ id: 'c', status: 'succeeded', resource_id: resource(3), title: 'https://e.org/c' }),
        ]),
        id: save(3),
      },
      article('页的标题'),
      'gone',
    ],
  });
  await page.type(link);
  await page.enter();
  await page.wait(0);
  await page.type(link);
  await page.enter();
  await page.wait(0);
  hold = true; // the session check after the 404 is held
  releaseSecond();
  await page.wait(0);
  releaseFirst();
  for (let i = 0; i < 4; i += 1) await page.wait(0);
  const read = (ingestion: string) => `/ingestions/${ingestion}`;
  assert.deepEqual(page.gets, [read(ID), read(OTHER), read(OTHER)], 'the second save read once more: 404');
  await page.type('https://e.org/c'); // a third save while the session is checked
  await page.enter();
  for (let i = 0; i < 4; i += 1) await page.wait(0);
  assert.deepEqual(page.gets, [read(ID), read(OTHER), read(OTHER), read(save(3))], 'the second save not read');
  await page.wait(POLL_FIRST_MS);
  assert.equal(page.gets.length, 4, 'nor a second on');
  await act(async () => checked()); // the same session
  for (let i = 0; i < 4; i += 1) await page.wait(0);
  assert.deepEqual(page.gets, [read(ID), read(OTHER), read(OTHER), read(save(3)), read(ID)]);
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['https://e.org/c', '页的标题', '页的标题'],
  );
  for (const step of [POLL_FIRST_MS, POLL_LATER_MS, POLL_FOR_MS]) {
    await page.wait(step);
    assert.equal(page.gets.length, 5, `nothing more after ${step} ms more`);
  }
});

test('a save read 404 whose session check gets no answer is read again in its hour, not while the check is out', async (t) => {
  // the closing check's C02 touched this path: no answer to the check (given up after five seconds), the save is
  // read again as one whose read failed
  let checks = 0;
  const page = await home(t, {
    statuses: ['gone', status('completed', [item({ status: 'succeeded' })])],
    meWait: () => ((checks += 1) === 1 ? new Promise<void>(() => {}) : Promise.resolve()),
  });
  await page.type('https://e.org/a');
  await page.enter();
  await page.wait(0); // read: 404, the session checked, no answer
  assert.equal(page.gets.length, 1);
  await page.wait(POLL_FIRST_MS);
  assert.equal(page.gets.length, 1, 'not read while the session is checked');
  await page.wait(5000); // the check given up: read again in a second
  await page.wait(POLL_FIRST_MS);
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  await page.wait(POLL_FOR_MS);
  assert.equal(page.gets.length, 2, 'ended: read no more');
});

/** A save under way: an article whose page was not to be had (it can be fetched again), another item still going. */
const underWay = () =>
  status('processing', [stuck('b'), item({ id: 'c', status: 'processing', title: 'https://e.org/c' })]);

for (const answered of [true, false]) {
  test(`a save read 404, a refresh asked before answering while the session is checked: not read then; the check ${answered ? 'the same: nor after' : 'not answered: read at once once given up'}`, async (t) => {
    // fix unit R1-F02: the refresh's answer asks for a read at once; the save is not read till the check says it is
    // read on, and the session being the same (its record gone), not at all. R3-F06: no answer, the read the refresh's
    // answer asked for is made at once (not a read failed's later one)
    let answer: (response: Response) => void = () => {};
    let checked = () => {};
    let checks = 0;
    const page = await home(t, {
      statuses: [underWay(), 'gone', status('completed', [article('b'), item({ id: 'c', status: 'succeeded' })])],
      refreshed: () => new Promise<Response>((resolve) => (answer = resolve)),
      // the first check is the refresh's own; the second, the 404's, is held
      meWait: () =>
        (checks += 1) === 2
          ? new Promise<void>((resolve) => (checked = answered ? resolve : () => {}))
          : Promise.resolve(),
    });
    await page.type(`${ARTICLE} https://e.org/c`);
    await page.enter();
    await page.wait(0); // read: under way
    await act(async () => page.button(AGAIN)?.click()); // fetched again: its session checked, asked; no answer yet
    await settle();
    assert.equal(page.refreshes.length, 1);
    await page.wait(POLL_FIRST_MS); // read again: 404, the session checked (held)
    assert.equal(page.gets.length, 2);
    await act(async () => answer(json(202, { job_id: FETCH_JOB, status_url: `/api/v1/jobs/${FETCH_JOB}` })));
    await settle();
    for (const step of [0, POLL_FIRST_MS]) {
      await page.wait(step);
      assert.equal(page.gets.length, 2, `not read while the session is checked (${step} ms on)`);
    }
    if (!answered) {
      await page.wait(CHECK_AGAIN_MS - POLL_FIRST_MS); // the check given up
      await page.wait(0);
      assert.equal(page.gets.length, 3, 'the read the refresh asked for, at once');
      await page.wait(POLL_FOR_MS);
      assert.equal(page.gets.length, 3, 'ended: read no more');
      return;
    }
    await act(async () => checked()); // the same session: its record is gone
    for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS, POLL_FOR_MS]) {
      await page.wait(step);
      assert.equal(page.gets.length, 2, `read no more (${step} ms on)`);
    }
  });
}

for (const answered of [true, false]) {
  test(`a save read 404 with a read due (a refresh answered while it was read), the session check ${answered ? 'the same' : 'not answered'}: ${answered ? 'not read' : 'read at once once given up'}`, async (t) => {
    // fix unit R1-F02: the read due waits with the check; the session the same, it is dropped; no answer, it is made at
    // once (not a read failed's later one)
    let release = () => {};
    const out = new Promise<void>((resolve) => (release = resolve));
    let checked = () => {};
    let checks = 0;
    const page = await home(t, {
      statuses: [underWay(), 'gone', status('completed', [article('b'), item({ id: 'c', status: 'succeeded' })])],
      held: (n) => (n === 2 ? out : undefined),
      meWait: () =>
        (checks += 1) === 2
          ? new Promise<void>((resolve) => (checked = answered ? resolve : () => {}))
          : Promise.resolve(),
    });
    await page.type(`${ARTICLE} https://e.org/c`);
    await page.enter();
    await page.wait(0);
    await page.wait(POLL_FIRST_MS); // read again, its answer held
    assert.equal(page.gets.length, 2);
    await act(async () => page.button(AGAIN)?.click()); // fetched again: 202, a read due at once
    await settle();
    assert.equal(page.refreshes.length, 1);
    await act(async () => release()); // the read out answers 404 before the read due is made: the session checked
    await settle();
    for (const step of [0, POLL_FIRST_MS]) {
      await page.wait(step);
      assert.equal(page.gets.length, 2, `not read while the session is checked (${step} ms on)`);
    }
    if (answered) {
      await act(async () => checked()); // the same session
      for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS, POLL_FOR_MS]) {
        await page.wait(step);
        assert.equal(page.gets.length, 2, `read no more (${step} ms on)`);
      }
      return;
    }
    await page.wait(CHECK_AGAIN_MS - POLL_FIRST_MS); // the check given up
    await page.wait(0);
    assert.equal(page.gets.length, 3, 'the read due, at once');
    await page.wait(POLL_FOR_MS);
    assert.equal(page.gets.length, 3, 'ended: read no more');
  });
}

test('a title pending, its save read once more answered 404 off the home page: the other save is read; it is read again only back home', async (t) => {
  // fix unit R1-F03: off the home page there is no session to check; the save is not read till the home page shows
  // and has checked it, other saves' failed reads meanwhile do not have it read again, and the title is read through
  // the other save. Back home (R2-F04's follow-up): the read that met the 404 is made again, 404 again, the session
  // checked the same: read no more
  let releaseFirst = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const link = 'https://e.org/a';
  const ingestion = (n: number) => (n === 1 ? ID : n === 2 ? OTHER : save(n));
  const titled = status('completed', [
    item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
  ]);
  const third = (done: boolean) => ({
    ...status(done ? 'completed' : 'processing', [
      item({ id: 'c', status: done ? 'succeeded' : 'processing', title: 'https://e.org/c' }),
    ]),
    id: save(3),
  });
  const page = await home(t, {
    post: (_, n) =>
      json(202, { ...RECEIPT, ingestion_id: ingestion(n), status_url: `/api/v1/ingestions/${ingestion(n)}` }),
    held: (n) => (n === 1 ? first : undefined),
    statuses: [
      titled,
      {
        ...status('completed', [
          item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title: link }),
        ]),
        id: OTHER,
      },
      third(false),
      'gone', // the second save read once more, off the home page
      titled, // the first, read once more instead
      'fail',
      'fail',
      'fail', // the third save, under way, read each second: 503
      'gone', // back home: the second save read again, 404 again
      third(true),
    ],
  });
  await page.type(link);
  await page.enter();
  await page.wait(0); // the first save's read, held
  await page.type(link);
  await page.enter();
  await page.wait(0);
  await page.type('https://e.org/c');
  await page.enter();
  await page.wait(0); // the third save: under way, read again in a second
  await act(async () => navigate('/settings'));
  await settle();
  releaseFirst(); // overlapped, two titles: pending; the second save read once more
  await settle();
  await page.wait(0); // 404, off the home page
  await page.wait(0);
  const read = (x: string) => `/ingestions/${x}`;
  assert.deepEqual(page.gets, [read(ID), read(OTHER), read(save(3)), read(OTHER), read(ID)]);
  for (let i = 0; i < 3; i += 1) await page.wait(POLL_FIRST_MS);
  assert.deepEqual(page.gets.slice(5), [read(save(3)), read(save(3)), read(save(3))], 'the third save alone');
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  // back home, checked: the second save read again, 404; the third, under way, read at once (ADR-053 point 6)
  assert.deepEqual(page.gets.slice(8), [read(OTHER), read(save(3))]);
  await page.wait(POLL_FIRST_MS);
  assert.deepEqual(page.gets.slice(8), [read(OTHER), read(save(3))], 'the third done: nothing more');
  for (const step of [POLL_LATER_MS, POLL_FOR_MS]) {
    await page.wait(step);
    assert.equal(page.gets.length, 10, `the same session: read no more (${step} ms on)`);
  }
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['https://e.org/c', '页的标题', '页的标题'],
  );
});

test('a save under way read 404 off the home page: not read there; back home, the session checked, read again', async (t) => {
  // fix unit R1-F03: off the home page there is no session to check; the home page's own check has it read on
  const page = await home(t, {
    statuses: [
      status('processing', [item({ status: 'processing' })]),
      'gone',
      status('completed', [item({ status: 'succeeded' })]),
    ],
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0); // read: under way
  await act(async () => navigate('/settings'));
  await settle();
  await page.wait(POLL_FIRST_MS); // read again: 404, off the home page
  for (const step of [POLL_FIRST_MS, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.equal(page.gets.length, 2, `not read off the home page (${step} ms on)`);
  }
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'read again once checked');
  assert.equal(page.rows()[0]?.meta, zh['receipt.done']);
});

for (const asked of [1, 2]) {
  test(`a save read 404 off the home page for a refresh's read${asked === 2 ? ', another answered meanwhile' : ''}: back home over an hour on, read at once and followed`, async (t) => {
    // fix unit R1-F02, R1-F03, R2-F03 and its follow-up: the read that met the 404 (and one asked meanwhile) is made
    // once the home page has checked the session, an hour on too (followed an hour from then); the save ended, so
    // nothing else would read it
    const answers: ((response: Response) => void)[] = [];
    const queued = () => json(202, { job_id: FETCH_JOB, status_url: `/api/v1/jobs/${FETCH_JOB}` });
    const page = await home(t, {
      statuses: [
        status('partial', [stuck('a'), stuck('b')]),
        'gone',
        status('processing', [article('a', { status: 'processing' }), article('b', { status: 'processing' })]),
        status('completed', [article('a'), article('b')]),
      ],
      refreshed: () => new Promise<Response>((resolve) => answers.push(resolve)),
    });
    await page.type('https://e.org/a https://e.org/b 两篇');
    await page.enter();
    await page.wait(0); // read: ended, both articles stuck
    for (let i = 0; i < asked; i += 1) {
      await act(async () => page.button(AGAIN)?.click()); // fetched again: asked, no answer yet
      await settle();
    }
    assert.equal(page.refreshes.length, asked);
    await act(async () => navigate('/settings'));
    await settle();
    await act(async () => answers[0]?.(queued())); // answered: read at once, 404 off the home page
    await settle();
    await page.wait(0);
    assert.equal(page.gets.length, 2);
    if (asked === 2) {
      await act(async () => answers[1]?.(queued())); // the second answered: a read asked, not made off the home page
      await settle();
    }
    for (const step of [0, POLL_FIRST_MS, POLL_FOR_MS]) {
      await page.wait(step);
      assert.equal(page.gets.length, 2, `not read off the home page (${step} ms on)`);
    }
    await act(async () => navigate('/'));
    await settle();
    await page.wait(0);
    assert.equal(page.gets.length, 3, 'read once checked, though its hour was over');
    await page.wait(POLL_FIRST_MS); // under way: followed
    assert.equal(page.gets.length, 4);
    assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
  });
}

test("a save read 404 off the home page for a refresh's read, back home with its hour ending: the read made again once its hour is over is made, an hour more", async (t) => {
  // fix unit R3-F04: the home page checks the session a millisecond before the save's hour ends; the read that met the
  // 404 is made once its turn comes, past the hour by then, and followed an hour from then
  let answer: (response: Response) => void = () => {};
  let homeChecked = () => {};
  let hold = false;
  const page = await home(t, {
    statuses: [
      status('partial', [stuck('a'), stuck('b')]),
      'gone',
      status('processing', [article('a', { status: 'processing' }), stuck('b')]),
      status('partial', [article('a'), stuck('b')]),
    ],
    refreshed: () => new Promise<Response>((resolve) => (answer = resolve)),
    meWait: () =>
      hold ? ((hold = false), new Promise<void>((resolve) => (homeChecked = resolve))) : Promise.resolve(),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // read: ended, both articles stuck
  await act(async () => page.button(AGAIN)?.click()); // fetched again: asked, no answer yet
  await settle();
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answer(json(202, { job_id: FETCH_JOB, status_url: `/api/v1/jobs/${FETCH_JOB}` })));
  await settle(); // answered: followed an hour from now, read at once
  await page.wait(0); // 404, off the home page
  assert.equal(page.gets.length, 2);
  hold = true;
  await act(async () => navigate('/')); // the home page's own check, held
  await settle();
  await page.later(POLL_FOR_MS - 1);
  await act(async () => homeChecked()); // checked a millisecond before the hour ends: the read made again is due
  await settle();
  await page.later(2); // its turn comes past the hour
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'read, its hour over by then');
  await page.wait(POLL_FIRST_MS); // under way: followed, an hour from then
  assert.equal(page.gets.length, 4);
  assert.deepEqual(metas(page), [zh['receipt.done'], NEEDS + KEEP + AGAIN]);
});

test('a save under way read 404 off the home page, back home past its hour: the read made again after the page slept is followed an hour from then', async (t) => {
  // fix unit closing C01: the hour more is counted from when the read that met the 404 is made again, not from when the
  // home page asked for it
  const page = await home(t, {
    statuses: [
      status('processing', [item({ status: 'processing' })]),
      'gone',
      status('processing', [item({ status: 'processing' })]),
      status('completed', [item({ status: 'succeeded' })]),
    ],
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0); // read: under way
  await act(async () => navigate('/settings'));
  await settle();
  await page.wait(POLL_FIRST_MS); // read again: 404, off the home page
  assert.equal(page.gets.length, 2);
  await page.later(POLL_FOR_MS); // its hour over
  await act(async () => navigate('/')); // checked: the read that met the 404 is due
  await settle();
  await page.later(POLL_FOR_MS - 1_000); // the computer sleeps before its turn comes
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'made again');
  await page.wait(POLL_FIRST_MS); // under way: followed each second, an hour from that read
  assert.equal(page.gets.length, 4);
  assert.equal(page.rows()[0]?.meta, zh['receipt.done']);
});

test('a save read 404, the session the same: not read again, back home or for a refresh answered after', async (t) => {
  // fix unit R2-F04: a save gone for the session is read no more: not for a refresh's answer that comes after the
  // check, nor when the home page shows again and resumes the saves under way
  let answer: (response: Response) => void = () => {};
  const page = await home(t, {
    statuses: [underWay(), 'gone'],
    refreshed: () => new Promise<Response>((resolve) => (answer = resolve)),
  });
  await page.type(`${ARTICLE} https://e.org/c`);
  await page.enter();
  await page.wait(0); // read: under way
  await act(async () => page.button(AGAIN)?.click()); // fetched again: asked, no answer yet
  await settle();
  await page.wait(POLL_FIRST_MS); // read again: 404; the session checked, the same
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  await act(async () => answer(json(202, { job_id: FETCH_JOB, status_url: `/api/v1/jobs/${FETCH_JOB}` })));
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'not for the refresh answered after');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS]) {
    await page.wait(step);
    assert.equal(page.gets.length, 2, `nor back home (${step} ms on)`);
  }
});

test('a save read 404 for a refresh, the session the same: its links can be kept, not fetched again; a refresh answered after changes neither', async (t) => {
  // fix unit R3-F05: the fetches asked again cannot be read now, their answers late too: each link can be kept as it is
  // (ADR-053), and nothing is fetched again on the receipt
  const answers: ((response: Response) => void)[] = [];
  const queued = () => json(202, { job_id: FETCH_JOB, status_url: `/api/v1/jobs/${FETCH_JOB}` });
  const page = await home(t, {
    statuses: [status('partial', [stuck('a'), stuck('b')]), 'gone'],
    refreshed: () => new Promise<Response>((resolve) => answers.push(resolve)),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // read: ended, both articles stuck
  for (let i = 0; i < 2; i += 1) {
    await act(async () => page.button(AGAIN)?.click()); // each fetched again: asked, no answer yet
    await settle();
  }
  assert.deepEqual(metas(page), [NEEDS, NEEDS], 'asked: neither kept nor asked again meanwhile');
  await act(async () => answers[0]?.(queued())); // the first answered: read at once, 404; the session the same
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  assert.deepEqual(metas(page), [NEEDS + KEEP, NEEDS + KEEP], 'its links can be kept; not fetched again');
  await act(async () => answers[1]?.(queued())); // the second answered after
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  assert.deepEqual(metas(page), [NEEDS + KEEP, NEEDS + KEEP], 'an answer after changes neither');
  await act(async () => page.button(KEEP)?.click());
  await settle();
  assert.deepEqual(metas(page), [zh['receipt.done'], NEEDS + KEEP], 'the first kept as its link');
});

test('a save read 404 while its session is checked, a refresh asked meanwhile: not sent once the check finds the session the same', async (t) => {
  // fix unit closing C02: the refresh's own check waits its turn behind the 404's; the 404's answers first, the session
  // the same: the save is gone for it, and the refresh still to be sent is not sent
  let checked = () => {};
  let hold = false;
  const page = await home(t, {
    statuses: [underWay(), 'gone'],
    meWait: () => (hold ? ((hold = false), new Promise<void>((resolve) => (checked = resolve))) : Promise.resolve()),
  });
  await page.type(`${ARTICLE} https://e.org/c`);
  await page.enter();
  await page.wait(0); // read: under way
  hold = true;
  await page.wait(POLL_FIRST_MS); // read again: 404; its session check held
  assert.equal(page.gets.length, 2);
  await act(async () => page.button(AGAIN)?.click()); // fetched again: its own check waits its turn
  await settle();
  assert.equal(page.refreshes.length, 0, 'not sent before its check');
  await act(async () => checked()); // the 404's check: the same session; then the refresh's own, answered at once
  await settle();
  await page.wait(0);
  assert.equal(page.refreshes.length, 0, 'not sent: the save is gone for the session');
  for (const step of [POLL_FIRST_MS, POLL_LATER_MS]) {
    await page.wait(step);
    assert.equal(page.gets.length, 2, `not read again (${step} ms on)`);
  }
  assert.ok(page.button(KEEP), 'its link can be kept');
  assert.equal(page.button(AGAIN) === null, true, 'not fetched again');
});

test('a retried save read 404 as the home page shows again, its own check first: what comes next is the 404 check’s', async (t) => {
  // fix unit R2-F01: back on the home page, its own check answers after the save's 404 came; the home page does not
  // read the retried save's job and save afresh meanwhile, and the 404's check (the same session) has neither read
  let release = () => {};
  const out = new Promise<void>((resolve) => (release = resolve));
  let homeChecked = () => {};
  let checks = 0;
  const page = await home(t, {
    statuses: [status('failed', failed()), 'gone'],
    jobs: [job()],
    held: (n) => (n === 2 ? out : undefined),
    // the retry's own check first; then the home page's, once back, held
    meWait: () => ((checks += 1) === 2 ? new Promise<void>((resolve) => (homeChecked = resolve)) : Promise.resolve()),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job
  await act(async () => page.button(zh['error.retry'])?.click()); // queued (202): the save read at once
  await settle();
  await page.wait(0); // its read, held
  assert.deepEqual([page.gets.length, page.jobGets.length], [2, 1]);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // the home page's own check, held
  await settle();
  await act(async () => release()); // the read: 404; its check waits its turn
  await settle();
  await act(async () => homeChecked()); // the home page's check answered: then the 404's, the same session
  await settle();
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS, POLL_FOR_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [2, 1], `nothing read again (${step} ms on)`);
  }
  // R3-F01: its save gone for the session, its recheck is not made again when the home page shows again
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [2, 1], `nor back home again (${step} ms on)`);
  }
});

for (const gone of [false, true]) {
  for (const slept of [POLL_FOR_MS, POLL_FOR_MS - 1_000]) {
    test(`a retried save read 404 off the home page over an hour: back home its job is read afresh${gone ? ' (no longer there)' : ''}, then its save ${slept === POLL_FOR_MS ? 'an hour' : 'a second short of an hour'} later, followed from then`, async (t) => {
      // fix unit closing C01, fix round 1 F01: after a retry the read that met the 404 is its save's read after its
      // job's (the job's 404 checked too); made when its turn comes, its hour over by then or not, it is followed an hour
      // from then, not from when the home page showed again
      const page = await home(t, {
        statuses: [
          status('failed', failed()),
          'gone',
          status(
            'processing',
            made().map((x) => ({ ...x, status: 'processing' as const })),
          ),
          status('completed', made()),
        ],
        jobs: [job(), gone ? 'gone' : job({ state: 'running' })],
      });
      await page.type(LINKS);
      await page.enter();
      await page.wait(0); // the save (failed), then its job
      await act(async () => page.button(zh['error.retry'])?.click()); // queued (202): the save read at once
      await settle();
      await act(async () => navigate('/settings'));
      await settle();
      await page.wait(0); // its read: 404, off the home page
      assert.deepEqual([page.gets.length, page.jobGets.length], [2, 1]);
      await page.later(POLL_FOR_MS); // its hour over, off the home page
      await act(async () => navigate('/')); // checked: its job read afresh first
      await settle();
      assert.deepEqual([page.gets.length, page.jobGets.length], [2, 2]);
      await page.later(slept); // the computer sleeps before the save's turn comes
      await page.wait(0);
      assert.equal(page.gets.length, 3, 'the read that met the 404 made again');
      await page.wait(POLL_FIRST_MS); // under way: followed each second, an hour from that read
      assert.equal(page.gets.length, 4);
      assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
    });
  }
}

test('a retried save read 404 off the home page, its job read afresh still out once its hour is over: back home again, read afresh', async (t) => {
  // fix round 1 F02: a retried save whose 404 was not checked is not held through its recheck; back home again while
  // the job's read afresh is out past the hour, the job and the save are read afresh (that read given up)
  const page = await home(t, {
    statuses: [status('failed', failed()), 'gone', status('completed', made())],
    jobs: [job(), 'fail', 'hang', job({ state: 'running' })],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job
  await act(async () => page.button(zh['error.retry'])?.click()); // queued (202): the save read at once
  await settle();
  await act(async () => navigate('/settings'));
  await settle();
  await page.wait(0); // its read: 404, off the home page
  await act(async () => navigate('/')); // checked: its job read afresh, no answer (asked again)
  await settle();
  assert.deepEqual([page.gets.length, page.jobGets.length], [2, 2]);
  await page.later(POLL_FOR_MS - 5_000); // the computer sleeps: the job asked again five seconds before the hour ends
  await page.wait(0);
  assert.equal(page.jobGets.length, 3, 'asked again: no answer yet');
  await page.later(6_000); // its hour over, the read still out
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  assert.deepEqual([page.gets.length, page.jobGets.length], [2, 4], 'back home again: its job read afresh');
  await page.later(POLL_FOR_MS); // the computer sleeps before the save's turn comes: still the read made again
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'then its save');
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
});

test('a retried save read 404 off the home page, back home twice while its job is read: nothing of it read while its job’s 404 is checked, nor while its save’s is', async (t) => {
  // fix round 1 F03, as ADR-085 has it: the job read afresh answers 404 while the home page checks the session again,
  // its check after that one; the home page, the session the same, reads nothing of it while that check is out (no
  // second job read afresh). The check finds the job gone: its save read after it meets a 404 again, checked; nothing
  // is read while it is, and, gone for the session, not after
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const checks: (() => void)[] = [];
  let hold = false;
  const page = await home(t, {
    statuses: [status('failed', failed()), 'gone', 'gone'],
    jobs: [job(), 'gone', 'gone'],
    jobHeld: (n) => (n === 2 ? jobOut : undefined),
    meWait: () => (hold ? new Promise<void>((resolve) => checks.push(resolve)) : Promise.resolve()),
  });
  const answer = async () => {
    await act(async () => checks.shift()?.());
    await settle();
  };
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job
  await act(async () => page.button(zh['error.retry'])?.click()); // queued (202): the save read at once
  await settle();
  await act(async () => navigate('/settings'));
  await settle();
  await page.wait(0); // its read: 404, off the home page
  await act(async () => navigate('/')); // checked: its job read afresh, its answer held
  await settle();
  assert.deepEqual([page.gets.length, page.jobGets.length], [2, 2]);
  await act(async () => navigate('/settings'));
  await settle();
  hold = true;
  await act(async () => navigate('/')); // the home page's check, held
  await settle();
  await act(async () => answerJob()); // the job read: 404; its check waits its turn
  await settle();
  await answer(); // the home page's: the job's 404 still checked, nothing of it read
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [2, 2], 'nothing read while its job’s 404 is checked');
  await answer(); // the job's check: the same session, the job gone; its save read after it
  await page.wait(0);
  assert.equal(keptReceipts()[0]?.jobState?.state, 'gone');
  assert.equal(page.gets.length, 3, 'the save read again: 404, its check out');
  for (const step of [0, POLL_FIRST_MS, POLL_FIRST_MS]) {
    await page.wait(step);
    assert.deepEqual(
      [page.gets.length, page.jobGets.length],
      [3, 2],
      `nothing read while its 404 is checked (${step} ms on)`,
    );
  }
  await answer(); // the save's 404 check: the same session, the save gone for it
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [3, 2], `read no more (${step} ms on)`);
  }
});

/**
 * Up to a retried save read 404 off the home page and back home twice while its job is read (F03's case): its job read
 * afresh the first time back meets a 404 whose check waits for the home page's; the home page, the second time back,
 * reads nothing of it while that check is out (ADR-085), which is out now. `answer` answers the check out (`fail`: no
 * answer).
 */
async function twiceBackOut(
  t: TestContext,
  statuses: (IngestionStatus | 'fail' | 'gone')[],
  held: (n: number) => Promise<void> | undefined = () => undefined,
  jobs: (Job | 'fail' | 'gone' | 'hang')[] = [job(), 'gone', 'gone'],
  jobHeld: (n: number) => Promise<void> | undefined = () => undefined,
) {
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const checks: { resolve: () => void; reject: (error: Error) => void }[] = [];
  let hold = false;
  const page = await home(t, {
    statuses,
    held,
    jobs,
    jobHeld: (n) => (n === 2 ? jobOut : jobHeld(n)),
    meWait: () => (hold ? new Promise<void>((resolve, reject) => checks.push({ resolve, reject })) : Promise.resolve()),
  });
  const answer = async (fail = false) => {
    const check = checks.shift();
    await act(async () => (fail ? check?.reject(new Error('no answer')) : check?.resolve()));
    await settle();
  };
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job
  await act(async () => page.button(zh['error.retry'])?.click()); // queued (202): the save read at once
  await settle();
  await act(async () => navigate('/settings'));
  await settle();
  await page.wait(0); // its read: 404, off the home page
  await act(async () => navigate('/')); // checked: its job read afresh, its answer held
  await settle();
  await act(async () => navigate('/settings'));
  await settle();
  hold = true;
  await act(async () => navigate('/')); // the home page's check, held
  await settle();
  await act(async () => answerJob()); // the job read: 404; its check waits its turn
  await settle();
  await answer(); // the home page's: the job's 404 still checked, nothing of it read
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [2, 2], 'nothing read while its job’s 404 is checked');
  return { page, answer };
}

/** twiceBackOut, the job's check answered: the same session, the job gone; its save read after it, due. */
async function twiceBack(
  t: TestContext,
  statuses: (IngestionStatus | 'fail' | 'gone')[],
  held: (n: number) => Promise<void> | undefined = () => undefined,
  jobs: (Job | 'fail' | 'gone' | 'hang')[] = [job(), 'gone', 'gone'],
  jobHeld: (n: number) => Promise<void> | undefined = () => undefined,
) {
  const back = await twiceBackOut(t, statuses, held, jobs, jobHeld);
  await back.answer();
  return back;
}

test('a retried save’s job 404 checked twice, the first not answered, the second finding the job gone: no job read after, its save read and done', async (t) => {
  // fix round 4 R4-F02, as ADR-085 has it: one check at a time. The first is not answered: its job asked again three
  // seconds on, 404 again, checked; that one finds the job gone: its save read after it, no job read left to make
  const { page, answer } = await twiceBackOut(t, [status('failed', failed()), 'gone', status('completed', made())]);
  await answer(true); // the job's check: no answer; its job asked again three seconds on
  await page.wait(POLL_LATER_MS - 1);
  assert.deepEqual([page.gets.length, page.jobGets.length], [2, 2], 'not before three seconds');
  await page.wait(1); // its job read again: 404, its check out
  assert.equal(page.jobGets.length, 3);
  await answer(); // the same session: the job gone, its save read after it
  await page.wait(0);
  assert.equal(page.gets.length, 3);
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [3, 3], `read no more (${step} ms on)`);
  }
});

test('a retried save’s job 404 checked as the home page shows again, then found gone: no job read afresh meanwhile, nor after', async (t) => {
  // fix unit round 5 R5-F01, as ADR-085 has it: while its job's 404 is checked the home page reads no job afresh (the
  // one it would have read, 503, is never asked); the check finds the job gone: its save read after it, no job read
  // after
  const { page, answer } = await twiceBackOut(
    t,
    [status('failed', failed()), 'gone', status('completed', made())],
    undefined,
    [job(), 'gone', 'fail'],
  );
  await answer(); // the job's check: the same session, the job gone; its save read after it
  await page.wait(0);
  assert.equal(page.gets.length, 3);
  assert.equal(keptReceipts()[0]?.jobState?.state, 'gone');
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
  for (const step of [0, POLL_LATER_MS, POLL_LATER_MS, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [3, 2], `read no more (${step} ms on)`);
  }
  assert.equal(page.mostOut(), 1, 'one status read out at a time');
});

for (const goneFirst of [false, true]) {
  test(`a save’s job read 404, a read of its save asked meanwhile, ${goneFirst ? 'the check finding the job gone: the read held made, its job not read again' : 'the check not answered: the read held made, its job read again (404), that check finding the job gone: its job not asked again'}`, async (t) => {
    // fix unit round 5 R5-F01, as ADR-085 has it: one check at a time. A read of its save asked while its job is read
    // (two titles to settle) waits for its 404's check. The job gone: the read is made, the job not read again. Not
    // answered: the read is made (failed), its job read at once (404), checked; that one finds the job gone, which
    // drops the job read asked again three seconds after the first: none is made
    let releaseFirst = () => {};
    let releaseSecond = () => {};
    let answerJob = () => {};
    const first = new Promise<void>((resolve) => (releaseFirst = resolve));
    const second = new Promise<void>((resolve) => (releaseSecond = resolve));
    const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
    const pending: { resolve: () => void; reject: (error: Error) => void }[] = [];
    let hold = false;
    const link = 'https://e.org/a';
    const failedB = item({
      id: 'b',
      status: 'failed',
      resource_id: resource(1),
      resource_type: 'article',
      title: link,
      warnings: ['handler_error'],
    });
    const page = await home(t, {
      post: (_, n) => {
        const ingestion = n === 1 ? ID : OTHER;
        return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
      },
      held: (n) => (n === 1 ? first : n === 2 ? second : undefined),
      statuses: [
        status('completed', [
          item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
        ]),
        { ...status('failed', [failedB]), id: OTHER },
        { ...status('failed', [{ ...failedB, title: '页的标题' }]), id: OTHER },
      ],
      jobs: ['gone', 'gone', job()],
      jobHeld: (n) => (n === 1 ? jobOut : undefined),
      meWait: () =>
        hold ? new Promise<void>((resolve, reject) => pending.push({ resolve, reject })) : Promise.resolve(),
    });
    const respond = async (gone: boolean) => {
      const check = pending.shift();
      await act(async () => (gone ? check?.resolve() : check?.reject(new Error('no answer'))));
      await settle();
    };
    await page.type(link);
    await page.enter();
    await page.wait(0);
    await page.type(link);
    await page.enter();
    await page.wait(0);
    await act(async () => releaseSecond()); // the second save: failed, its job read, held
    await settle();
    await act(async () => releaseFirst()); // the first: the page's title; the second's save read asked for
    await settle();
    hold = true;
    await act(async () => answerJob()); // 404: its check out, held
    await settle();
    await page.wait(0);
    assert.deepEqual(
      [page.gets.length, page.jobGets.length],
      [2, 1],
      'its save not read while its job’s 404 is checked',
    );
    await respond(goneFirst); // the job gone, or no answer (its job asked again three seconds on)
    await page.wait(0); // the read held: failed; not answered, its job read at once: 404, checked
    assert.deepEqual([page.gets.length, page.jobGets.length], [3, goneFirst ? 1 : 2]);
    assert.equal(pending.length, goneFirst ? 0 : 1);
    if (!goneFirst) await respond(true); // that check: the job gone
    assert.equal(keptReceipts().find((r) => r.ingestion === OTHER)?.jobState?.state, 'gone');
    for (const step of [0, POLL_LATER_MS, POLL_LATER_MS, POLL_SLOW_MS]) {
      await page.wait(step);
      assert.deepEqual(
        [page.gets.length, page.jobGets.length],
        [3, goneFirst ? 1 : 2],
        `its job not read again (${step} ms on)`,
      );
    }
  });
}

test('a save’s job read under way when its retry answers 404 (the job gone): that read given up, its answer not taken', async (t) => {
  // fix unit round 5 R5-F01, as ADR-085 leaves it: a check of a job's 404 holds every read, so the job is found gone
  // with no read of it under way; its retry's 404 still may come while one is. The second save failed, its job read:
  // failed, its retry asked, its answer held. A title to settle reads its save meanwhile: in progress (its job queued
  // again elsewhere), then failed again: its job read, its answer held. The retry's 404: the job gone, that read given
  // up (one read at a time), and its answer, late, not taken
  let releaseFirst = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  let answerJob2 = () => {};
  const job2 = new Promise<void>((resolve) => (answerJob2 = resolve));
  let answerRetry: (response: Response) => void = () => {};
  const link = 'https://e.org/a';
  const failedB = item({
    id: 'b',
    status: 'failed',
    resource_id: resource(1),
    resource_type: 'article',
    title: link,
    warnings: ['handler_error'],
  });
  const titled = { ...failedB, title: '页的标题' };
  const done = {
    ...status('completed', [
      item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
    ]),
    id: ID,
  };
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : undefined),
    statuses: [
      done,
      { ...status('failed', [failedB]), id: OTHER },
      { ...status('processing', [{ ...titled, status: 'queued', warnings: [] }]), id: OTHER },
      { ...status('failed', [titled]), id: OTHER },
    ],
    jobs: [job({ attempt: 1 }), job({ attempt: 2 })],
    jobHeld: (n) => (n === 2 ? job2 : undefined),
    retried: () => new Promise<Response>((resolve) => (answerRetry = resolve)),
  });
  await page.type(link);
  await page.enter();
  await page.wait(0); // the first save's read, held
  await page.type(link);
  await page.enter();
  await page.wait(0); // the second: failed; its job read: failed, the retry offered
  await act(async () => page.button(zh['error.retry'])?.click()); // the session checked; the retry out, held
  await settle();
  await act(async () => releaseFirst()); // the first save's read, late: the page's title; the two differ
  await settle();
  await page.wait(0); // read through the second save: in progress again
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read, its answer held
  assert.deepEqual([page.gets.length, page.jobGets.length], [4, 2]);
  await act(async () => answerRetry(json(404, { error: { code: 'not_found' } }))); // the job gone
  await settle();
  assert.ok(page.events.includes('job 2 given up'), 'its job read under way given up');
  const other = () => keptReceipts().find((r) => r.ingestion === OTHER);
  assert.equal(other()?.jobState?.state, 'gone');
  await act(async () => answerJob2()); // that read's answer, late: failed with attempts left
  await settle();
  await page.wait(0);
  assert.equal(other()?.jobState?.state, 'gone', 'its answer not taken');
  assert.equal(page.button(zh['error.retry']) === null, true, 'no retry of a job no longer there');
  for (const step of [0, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [4, 2], `read no more (${step} ms on)`);
  }
  // one read of the second save at a time: none begun from its job read to that read given up (the first save's read
  // was held out all along, which the double's count of reads out at once takes in)
  const from = page.events.indexOf('job 2');
  assert.deepEqual(page.events.slice(from, page.events.indexOf('job 2 given up') + 1), ['job 2', 'job 2 given up']);
});

test('a retried save’s job 404 checked while the home page shows again twice: neither reads anything of it; the check finds the job gone: its save read after it, done', async (t) => {
  // closing check after choice A, C01, as ADR-085 has it: the job read afresh when the home page showed meets a 404,
  // its check after the home page's next check; that one, and the one after it, read nothing of the retried save while
  // the 404 is checked (no job read afresh, no 503 asked again). The check finds the job gone: its save read after it
  // (failed), the recheck ended; the home page's check after that reads nothing more
  let answerJob2 = () => {};
  const job2 = new Promise<void>((resolve) => (answerJob2 = resolve));
  const checks: (() => void)[] = [];
  let hold = false;
  const page = await home(t, {
    statuses: [status('failed', failed()), 'gone', status('failed', failed())],
    jobs: [job(), 'gone', 'fail', job()],
    jobHeld: (n) => (n === 2 ? job2 : undefined),
    meWait: () => (hold ? new Promise<void>((resolve) => checks.push(resolve)) : Promise.resolve()),
  });
  const answer = async () => {
    await act(async () => checks.shift()?.());
    await settle();
  };
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job
  await act(async () => page.button(zh['error.retry'])?.click()); // queued (202): the save read at once
  await settle();
  await act(async () => navigate('/settings'));
  await settle();
  await page.wait(0); // its read: 404, off the home page
  await act(async () => navigate('/')); // checked: its job read afresh, its answer held
  await settle();
  await act(async () => navigate('/settings'));
  await settle();
  hold = true;
  await act(async () => navigate('/')); // the home page's check, held
  await settle();
  await act(async () => answerJob2()); // the job read: 404; its check waits its turn
  await settle();
  await answer(); // the home page's: the job's 404 still checked, nothing of it read
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // the home page's check again, after the job's
  await settle();
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [2, 2], 'nothing read while its job’s 404 is checked');
  await answer(); // the job's check: the same session, the job gone; its save read after it
  await page.wait(0);
  assert.equal(keptReceipts()[0]?.jobState?.state, 'gone');
  assert.equal(page.gets.length, 3);
  assert.equal(keptReceipts()[0]?.recheck, null, 'its save read after its job’s: the recheck ended');
  await answer(); // the home page's: nothing more to read
  for (const step of [0, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [3, 2], `read no more (${step} ms on)`);
  }
  assert.equal(page.button(zh['error.retry']) === null, true, 'no retry of a job no longer there');
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], FAILED]);
  assert.equal(page.mostOut(), 1, 'one status read out at a time');
});

test('ADR-085, closing check C02 and C03: a failed save’s job read 404 checked as the home page shows again: nothing of it read; no answer: its job read three seconds on, then no more; its retry 404: no more either', async (t) => {
  // closing check after choice A, C02, rewritten for ADR-085 (it was the test of a job read afresh by the home page while
  // the 404 was checked, whose check then asked nothing: no job read afresh is made now). The home page's check comes
  // first, then its job's 404's: the home page reads nothing of it (point 4). Not answered:
  // its job asked again three seconds on (failed, the retry offered). Watched three seconds more before the retry: no
  // job read is left to make. The retry meets a 404: the job gone, read no more
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const checks: { resolve: () => void; reject: (error: Error) => void }[] = [];
  let hold = false;
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: ['gone', job({ attempt: 1 })],
    jobHeld: (n) => (n === 1 ? jobOut : undefined),
    retried: () => json(404, { error: { code: 'not_found' } }),
    meWait: () => (hold ? new Promise<void>((resolve, reject) => checks.push({ resolve, reject })) : Promise.resolve()),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // failed; its job read, held
  await act(async () => navigate('/settings'));
  await settle();
  hold = true;
  await act(async () => navigate('/')); // the home page's check, held
  await settle();
  await act(async () => answerJob()); // its job read: 404; its check after the home page's
  await settle();
  await act(async () => checks.shift()?.resolve()); // the home page's: its job's 404 still checked, nothing read
  await settle();
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [1, 1], 'nothing of it read while its 404 is checked');
  await act(async () => checks.shift()?.reject(new Error('no answer'))); // its job asked again three seconds on
  await settle();
  assert.ok(page.events.includes(`check ${page.checks()} not answered`), 'the check recorded not answered');
  await page.wait(POLL_LATER_MS - 1);
  assert.equal(page.jobGets.length, 1);
  await page.wait(1);
  assert.equal(page.jobGets.length, 2, 'its job read three seconds on: failed, the retry offered');
  assert.ok(page.button(zh['error.retry']));
  for (const step of [POLL_LATER_MS, POLL_LATER_MS]) {
    await page.wait(step);
    assert.equal(page.jobGets.length, 2, `no job read left to make (${step} ms more)`);
  }
  hold = false;
  await act(async () => page.button(zh['error.retry'])?.click()); // the session checked; the retry: 404
  await settle();
  assert.equal(keptReceipts()[0]?.jobState?.state, 'gone');
  for (const step of [0, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.equal(page.jobGets.length, 2, `its job read no more (${step} ms on)`);
  }
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], FAILED]);
});

test('a failed save’s job read 404, its check out when a title is to be settled: the title waits for the check; the job found gone, its save then read in progress again: its job unknown, read once it fails again', async (t) => {
  // closing check after choice A (C01, C02), as ADR-085 has it: a title to settle waits for the check of its job's
  // 404, as for its save's (the check counts as a read under way); no read of the save is made meanwhile. The check
  // finds the job gone; the title is then read through the save: in progress again (its job queued again elsewhere),
  // what was read of its job is no longer so; failed again, its job is read, and the retry is offered
  let releaseFirst = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  let answerJob1 = () => {};
  const job1 = new Promise<void>((resolve) => (answerJob1 = resolve));
  const checks: (() => void)[] = [];
  let hold = false;
  const link = 'https://e.org/a';
  const failedB = item({
    id: 'b',
    status: 'failed',
    resource_id: resource(1),
    resource_type: 'article',
    title: link,
    warnings: ['handler_error'],
  });
  const titled = { ...failedB, title: '页的标题' };
  const done = {
    ...status('completed', [
      item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
    ]),
    id: ID,
  };
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : undefined),
    statuses: [
      done,
      { ...status('failed', [failedB]), id: OTHER },
      { ...status('processing', [{ ...titled, status: 'queued', warnings: [] }]), id: OTHER },
      { ...status('failed', [titled]), id: OTHER },
    ],
    jobs: ['gone', job()],
    jobHeld: (n) => (n === 1 ? job1 : undefined),
    meWait: () => (hold ? new Promise<void>((resolve) => checks.push(resolve)) : Promise.resolve()),
  });
  await page.type(link);
  await page.enter();
  await page.wait(0); // the first save's read, held
  await page.type(link);
  await page.enter();
  await page.wait(0); // the second: failed, then its job, its answer held
  hold = true;
  await act(async () => answerJob1()); // its job read: 404; its check out, held
  await settle();
  assert.equal(checks.length, 1, 'its check out, held');
  await act(async () => releaseFirst()); // the first save's read, late: the page's title; the two differ
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(2), [], 'the title waits: no save read while its job’s 404 is checked');
  const other = () => keptReceipts().find((r) => r.ingestion === OTHER);
  await act(async () => checks.shift()?.()); // the 404's check: the same session, the job gone
  await settle();
  assert.equal(other()?.jobState?.state, 'gone');
  await page.wait(0); // the title read through the second save: in progress again
  assert.deepEqual(page.gets.slice(2), [`/ingestions/${OTHER}`]);
  assert.equal(other()?.jobState, null, 'in progress again: what was read of its job no longer so');
  await page.wait(POLL_FIRST_MS); // its save read again: failed; its job read: failed, the retry offered
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [4, 2]);
  assert.equal(other()?.jobState?.state, 'failed');
  assert.ok(page.button(zh['error.retry']), 'the retry offered');
});

test('a retried save rechecked while two titles differ: the title is read through another save, and its own read after its job’s is made past its hour', async (t) => {
  // fix unit round 5 R5-F02: back home after its 404 off the home page, its job read fails and is asked again; another
  // save's late answer leaves the resource's titles to settle. That save is read for it, not this one, whose recheck
  // reads its job first; then its own save's read after its job's is the read made again: made past its hour too
  let releaseFirst = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const link = 'https://e.org/a';
  const failedB = item({
    id: 'b',
    status: 'failed',
    resource_id: resource(1),
    resource_type: 'article',
    title: link,
    warnings: ['handler_error'],
  });
  const done = (id: string) => ({
    ...status('completed', [
      item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
    ]),
    id,
  });
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : undefined),
    statuses: [done(ID), { ...status('failed', [failedB]), id: OTHER }, 'gone', done(ID), done(OTHER)],
    jobs: [job(), 'fail', job({ state: 'running' })],
  });
  await page.type(link);
  await page.enter();
  await page.wait(0); // the first save's read, held
  await page.type(link);
  await page.enter();
  await page.wait(0); // the second: failed, then its job (its retry there)
  await act(async () => page.button(zh['error.retry'])?.click()); // queued (202): its save read at once
  await settle();
  await act(async () => navigate('/settings'));
  await settle();
  await page.wait(0); // its read: 404, off the home page
  await act(async () => navigate('/')); // checked: its job read afresh: no answer, asked again in three seconds
  await settle();
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 2]);
  await act(async () => releaseFirst()); // the first save's read, late: the page's title; the two differ
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(3), [`/ingestions/${ID}`], 'read through the first save, not the rechecked one');
  await page.wait(POLL_LATER_MS); // its job read again (running): its save's read after it, due
  assert.equal(page.jobGets.length, 3);
  await page.later(POLL_FOR_MS); // the computer sleeps before that read's turn
  await page.wait(0);
  assert.deepEqual(page.gets.slice(3), [`/ingestions/${ID}`, `/ingestions/${OTHER}`], 'the read made again');
  assert.equal(keptReceipts().find((r) => r.ingestion === OTHER)?.recheck, null, 'the recheck ended');
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题'],
  );
});

test('a retried save whose job was found gone, its save read 404 after it: nothing read while that 404 is checked, the home page shown again included; gone for the session, read no more', async (t) => {
  // fix round 2 R2-F01, rewritten for ADR-085 (it was a second job's check, given up, asking a job read over the save's
  // 404 check: one check at a time now, none overlaps it). The save read after the job's check found the job gone meets
  // a 404: while it is checked no job read is made, nor any read of it when the home page shows again (its own check
  // waits its turn, then reads nothing: the save is gone for the session by then)
  const { page, answer } = await twiceBack(t, [status('failed', failed()), 'gone', 'gone']);
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'its save read after its job’s: 404, its check out');
  await page.wait(POLL_LATER_MS);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // the home page's check, after the save's 404's
  await settle();
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 2], 'nothing read while its save’s 404 is checked');
  await answer(); // the save's 404 check: the same session, the save gone for it
  await answer(); // the home page's: nothing of it to read
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [3, 2], `read no more (${step} ms on)`);
  }
  assert.equal(page.checksOut(), 0);
});

test('a retried save’s read made again out when a refresh answered asks another: once its save is read done, that read, due past its hour, is not made', async (t) => {
  // fix round 2 R2-F02, rewritten for ADR-085 (it was a second job's check, answered, asking the read while the first
  // was out: one check at a time now, a refresh's answer asks it). The recheck's read of its save, the read made again
  // (fresh), is out when the refresh asks for one; the save read done, that read, due after the computer slept past its
  // hour, is not made (only the recheck's was the read made again)
  let release = () => {};
  const out = new Promise<void>((resolve) => (release = resolve));
  const { page, answer } = await twiceBack(
    t,
    [status('failed', failedAndStuck()), 'gone', status('completed', made())],
    (n) => (n === 3 ? out : undefined),
  );
  await page.wait(0); // its save read after its job's: out
  assert.equal(page.gets.length, 3);
  await act(async () => page.button(AGAIN)?.click()); // b fetched again: the session checked, held
  await settle();
  await answer(); // the same session: 202, a read of its save asked, after the one out
  assert.equal(page.refreshes.length, 1);
  await act(async () => release()); // the read made again: done
  await settle();
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
  await page.later(POLL_FOR_MS + 1_000); // the computer sleeps before the refresh's read's turn comes
  for (const step of [0, POLL_FIRST_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.equal(page.gets.length, 3, `read no more (${step} ms on)`);
  }
});

test('a retried save whose next read is due as the home page shows again: back home, its job read afresh and asked again is made, not dropped', async (t) => {
  // fix round 3 R3-F01, as ADR-085 has it (one check at a time: no second check of its job now): one timer and one read
  // for a receipt at a time. Its save read after its job's check found the job gone fails, and fails again; its next
  // read due, the home page shows again: its job read afresh (503), asked again. The save read due before is not made
  // beside it (the timer that replaced its own did not leave it set), and the job read asked again is made, not dropped
  // for a read under way; the save read after it ends the recheck, and its remedy is there
  let land4 = () => {};
  const out4 = new Promise<void>((resolve) => (land4 = resolve));
  let land5 = () => {};
  const out5 = new Promise<void>((resolve) => (land5 = resolve));
  const { page, answer } = await twiceBack(
    t,
    [status('failed', failed()), 'gone', 'fail', 'fail', status('failed', failed())],
    (n) => (n === 4 ? out4 : n === 5 ? out5 : undefined),
    [job(), 'gone', 'fail', job()],
  );
  await page.wait(0); // its save read after its job's: 503, read again in a second
  assert.equal(page.gets.length, 3);
  await page.wait(POLL_FIRST_MS); // read again, its answer held
  assert.equal(page.gets.length, 4);
  await page.wait(3_500);
  await act(async () => land4()); // 503: read again in a second
  await settle();
  await page.wait(500); // its next read due in half a second
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // the home page's check, held
  await settle();
  await answer(); // the home page's: the session the same; its job read afresh: 503, asked again in three seconds
  assert.deepEqual([page.gets.length, page.jobGets.length], [4, 3]);
  await page.wait(500);
  assert.equal(page.gets.length, 4, 'no save read left from before back home');
  await page.wait(POLL_LATER_MS - 500);
  assert.equal(page.jobGets.length, 4, 'its job asked again: read (failed for good)');
  await page.wait(0); // its save read after it, its answer held
  assert.equal(page.gets.length, 5);
  await act(async () => land5()); // failed
  await settle();
  assert.equal(keptReceipts()[0]?.recheck, null, 'its save read after its job’s: the recheck ended');
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED]);
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [5, 4], `read no more (${step} ms on)`);
  }
});

test('a retried save read 404 off the home page again after its job was found gone: no job read till back home, then its job and its save afresh', async (t) => {
  // fix round 3 R3-F02, as ADR-085 has it (one check at a time: no second check of its job now): the save read after
  // its job's check found the job gone meets a 404 off the home page, and no job is read while the 404 waits for the
  // home page. Back home, the session checked: its job, then its save, read afresh, and followed to its end
  const { page, answer } = await twiceBack(
    t,
    [status('failed', failed()), 'gone', 'gone', status('completed', made())],
    undefined,
    [job(), 'gone', job({ state: 'running' })],
  );
  await act(async () => navigate('/settings'));
  await settle();
  await page.wait(0); // its save read after its job's: 404, off the home page
  assert.equal(page.gets.length, 3);
  for (const step of [POLL_LATER_MS, CHECK_AGAIN_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual(
      [page.gets.length, page.jobGets.length],
      [3, 2],
      'nothing read while its 404 waits for the home page',
    );
  }
  await act(async () => navigate('/')); // the home page's check, held
  await settle();
  await answer(); // the home page's: the session the same; its job read afresh (running), then its save
  assert.equal(page.jobGets.length, 3);
  await page.wait(0);
  assert.equal(page.gets.length, 4, 'its save read afresh');
  assert.equal(keptReceipts()[0]?.recheck, null);
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
});

test('a retried save read 404 off the home page, the session ended while its job is read afresh: back as the same user, its save’s read after its job’s is still the one made again', async (t) => {
  // owner decision B: the home page replaces a follower of an earlier session; what it keeps is its 404 not checked and
  // its read made again after a retry (followed an hour from when it is made)
  const me = lin();
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const page = await home(t, {
    users: [me, me],
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(202, RECEIPT),
    statuses: [
      status('failed', failed()),
      'gone',
      status(
        'processing',
        made().map((x) => ({ ...x, status: 'processing' as const })),
      ),
    ],
    jobs: [job(), 'hang', job({ state: 'running' })],
    jobHeld: (n) => (n === 3 ? jobOut : undefined),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job
  await act(async () => page.button(zh['error.retry'])?.click()); // queued (202): the save read at once
  await settle();
  await act(async () => navigate('/settings'));
  await settle();
  await page.wait(0); // its read: 404, off the home page
  await act(async () => navigate('/')); // checked: its job read afresh, no answer
  await settle();
  assert.deepEqual([page.gets.length, page.jobGets.length], [2, 2]);
  await page.type('https://e.org/ends');
  await page.enter(); // the session ends meanwhile
  await page.signIn(); // the same user again: its job read afresh again, its answer held
  assert.equal(page.jobGets.length, 3);
  await page.later(POLL_FOR_MS - 1_000); // the computer sleeps while its job is read
  await act(async () => answerJob()); // running: its save read after it
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'the read made again');
  await page.wait(POLL_FIRST_MS);
  await page.wait(POLL_FIRST_MS);
  assert.equal(page.gets.length, 5, 'followed an hour from that read, each second');
});

test('a failed save’s job asked again while its save read 404 off the home page: not read till back home, the read made again first, then its job', async (t) => {
  // owner decision B: a 404 not checked holds every read of its receipt, its job's asked for before it included; back
  // home the read that met it is made again first (not checked till then), its job's after it
  const x = item({ id: 'x', status: 'failed', warnings: ['handler_error'], title: 'https://e.org/x' });
  const page = await home(t, {
    statuses: [status('failed', [x, stuck('b')]), 'gone', status('failed', [x, stuck('b')])],
    jobs: ['fail', job()],
  });
  await page.type('https://e.org/x https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // the save (failed), then its job: no answer, asked again in three seconds
  assert.equal(page.jobGets.length, 1);
  await act(async () => page.button(AGAIN)?.click()); // its page fetched again: the save read at once
  await settle();
  assert.equal(page.refreshes.length, 1);
  await act(async () => navigate('/settings'));
  await settle();
  await page.wait(0); // its read: 404, off the home page
  assert.equal(page.gets.length, 2);
  await page.wait(POLL_LATER_MS);
  assert.equal(page.jobGets.length, 1, 'its job not read while the 404 waits for the home page');
  await act(async () => navigate('/')); // checked: the read that met the 404 made again
  await settle();
  assert.equal(page.jobGets.length, 1, 'nor before the read made again');
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 2], 'the read made again, then its job');
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], NEEDS + KEEP + AGAIN]);
});

test('a retried save read 404 off the home page: the read made again, not answered, is followed an hour from then and no longer', async (t) => {
  // fix round 2 R2-F04: only the read made again is made past the hour and begins an hour; the reads after it, while
  // the save is not answered, keep that hour
  const page = await home(t, {
    statuses: [status('failed', failed()), 'gone', 'fail'],
    jobs: [job(), job({ state: 'running' })],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job
  await act(async () => page.button(zh['error.retry'])?.click()); // queued (202): the save read at once
  await settle();
  await act(async () => navigate('/settings'));
  await settle();
  await page.wait(0); // its read: 404, off the home page
  await page.later(POLL_FOR_MS); // its hour over, off the home page
  await act(async () => navigate('/')); // checked: its job read afresh first
  await settle();
  await page.later(POLL_FOR_MS); // the computer sleeps before the save's turn comes
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'the read made again: no answer');
  // fix round 3 R3-F03: its hour begins once, with the read made again; the reads that fail after it renew nothing
  const redone = Date.now();
  assert.equal(keptReceipts()[0]?.deadline, redone + POLL_FOR_MS, 'followed an hour from the read made again');
  await page.wait(POLL_FIRST_MS);
  assert.equal(page.gets.length, 4, 'read again, a second on');
  assert.equal(keptReceipts()[0]?.deadline, redone + POLL_FOR_MS, 'a read that failed renews nothing');
  await page.later(POLL_FOR_MS - POLL_FIRST_MS); // the computer sleeps to the end of that hour, not a moment past
  for (const step of [0, POLL_FIRST_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.equal(page.gets.length, 4, `not past that hour (${step} ms on)`);
  }
});

for (const away of [false, true]) {
  test(`a retry refused (409) whose ${away ? 'save is read again back home past its hour, the page asleep before' : 'job is read again as its hour ends'}: the save read after it keeps its hour`, async (t) => {
    // fix round 2 R2-F03: a recheck with no 404 is followed the hour from the retry's answer, or from when the home
    // page showed again past it, its save's read after the job's included (not an hour from that read)
    const page = await home(t, {
      statuses: [
        status('failed', failed()),
        status(
          'processing',
          made().map((x) => ({ ...x, status: 'processing' as const })),
        ),
      ],
      jobs: [job(), away ? 'hang' : 'fail', job({ state: 'running' })],
      retried: () => json(409, { error: { code: 'invalid_state' } }),
    });
    await page.type(LINKS);
    await page.enter();
    await page.wait(0); // the save (failed), then its job
    await act(async () => page.button(zh['error.retry'])?.click()); // 409: the job read again, no answer
    await settle();
    assert.equal(page.jobGets.length, 2);
    if (away) {
      await act(async () => navigate('/settings'));
      await settle();
      await page.later(POLL_FOR_MS); // its hour over, off the home page
      await act(async () => navigate('/')); // its job read afresh: running
      await settle();
      await page.later(POLL_FOR_MS - 5_000); // the computer sleeps before the save's turn comes
    } else {
      await page.later(POLL_FOR_MS - 5_000); // the computer sleeps: the job asked again five seconds before the hour ends
      await page.wait(0);
    }
    assert.equal(page.jobGets.length, 3, 'the job read: running');
    await page.wait(0);
    assert.equal(page.gets.length, 2, 'the save read after it: under way');
    for (const step of [POLL_FIRST_MS, POLL_SLOW_MS, POLL_LATER_MS]) {
      await page.wait(step);
      assert.equal(page.gets.length, 2, `not past its hour (${step} ms on)`);
    }
  });
}

test('a save read 404 whose session check meets a 401, a refresh answered meanwhile: read once the same user is back', async (t) => {
  // fix unit R2-F02: the session ends while the 404 is checked; the read that met it (a read asked meanwhile too) is
  // made once the same user is back and the home page has checked the session
  const me = lin();
  const answers: ((response: Response) => void)[] = [];
  const queued = () => json(202, { job_id: FETCH_JOB, status_url: `/api/v1/jobs/${FETCH_JOB}` });
  const page = await home(t, {
    users: [me, me],
    statuses: [status('partial', [stuck('a'), stuck('b')]), 'gone', status('completed', [article('a'), article('b')])],
    refreshed: () => new Promise<Response>((resolve) => answers.push(resolve)),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // read: ended, both articles stuck
  for (let i = 0; i < 2; i += 1) {
    await act(async () => page.button(AGAIN)?.click()); // each fetched again: asked, no answer yet
    await settle();
  }
  const original = globalThis.fetch;
  let end = () => {};
  const ends = new Promise<void>((resolve) => (end = resolve));
  let ending = true;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (ending && url.endsWith('/auth/me')) {
      ending = false;
      await ends;
      return json(401, { error: { code: 'not_authenticated' } });
    }
    return original(url, init);
  }) as typeof fetch;
  await act(async () => answers[0]?.(queued())); // the first answered: read at once, 404; its check held
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  await act(async () => answers[1]?.(queued())); // the second answered meanwhile: a read asked
  await settle();
  await act(async () => end()); // the check meets a 401: the session ends
  await settle();
  await page.wait(0);
  assert.equal(page.bar() === null, true, 'signed out');
  assert.equal(page.gets.length, 2);
  await page.signIn();
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'read once the same user is back');
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
});

/** A further save, answered 401: the session ends (as a 401 to any request does). */
const outOnSecond = (_: Sent, n: number) =>
  n === 2
    ? json(401, { error: { code: 'not_authenticated' } })
    : json(202, { ...RECEIPT, status_url: `/api/v1/ingestions/${ID}` });

test('a save read 404 whose session check gets no answer after another request ended the session: read once the same user is back', async (t) => {
  // fix unit R3-F02: the check is given up after the session ended (another request's 401); the read that met the 404
  // waits for the same user, as it would after the check's own 401, not read again in the session that ended
  const me = lin();
  let checks = 0;
  const page = await home(t, {
    users: [me, me],
    post: outOnSecond,
    statuses: [status('partial', [stuck('a'), stuck('b')]), 'gone', status('completed', [article('a'), article('b')])],
    // the refresh's own check; the 404's, never answered
    meWait: () => ((checks += 1) === 2 ? new Promise<void>(() => {}) : Promise.resolve()),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // read: ended, both articles stuck
  await act(async () => page.button(AGAIN)?.click()); // fetched again: 202, read at once
  await settle();
  await page.wait(0); // 404: the session checked, no answer
  assert.equal(page.gets.length, 2);
  await page.type('https://e.org/c');
  await page.enter(); // 401: the session ends
  await page.wait(0);
  assert.equal(page.bar() === null, true, 'signed out');
  await page.wait(CHECK_AGAIN_MS); // the check given up
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS]) {
    await page.wait(step);
    assert.equal(page.gets.length, 2, `not read while signed out (${step} ms on)`);
  }
  await page.signIn();
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'read once the same user is back');
  assert.deepEqual(metas(page).slice(-2), [zh['receipt.done'], zh['receipt.done']]);
});

test('a save read 404 in a session that ended, answered while the home page checks the next: read once checked', async (t) => {
  // fix unit R3-F03: the read was made before the session ended (another request's 401) and meets its 404 once the
  // same user is back, while the home page's own check is out; the home page stops that read of the earlier session,
  // and the read is made again in this one
  const me = lin();
  let release = () => {};
  const out = new Promise<void>((resolve) => (release = resolve));
  let homeChecked = () => {};
  let hold = false;
  const page = await home(t, {
    users: [me, me],
    post: outOnSecond,
    statuses: [status('partial', [stuck('a'), stuck('b')]), 'gone', status('completed', [article('a'), article('b')])],
    held: (n) => (n === 2 ? out : undefined),
    meWait: () =>
      hold ? ((hold = false), new Promise<void>((resolve) => (homeChecked = resolve))) : Promise.resolve(),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // read: ended, both articles stuck
  await act(async () => page.button(AGAIN)?.click()); // fetched again: 202, read at once
  await settle();
  await page.wait(0); // its read, held
  assert.equal(page.gets.length, 2);
  await page.type('https://e.org/c');
  await page.enter(); // 401: the session ends
  await page.wait(0);
  assert.equal(page.bar() === null, true, 'signed out');
  hold = true;
  await page.signIn(); // the home page's own check, held
  await page.wait(0);
  await act(async () => release()); // the read of the earlier session: 404; its check waits its turn
  await settle();
  assert.equal(page.gets.length, 2);
  await act(async () => homeChecked()); // checked: the read that met the 404 made again
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'read once the home page has checked the session');
  await page.wait(POLL_FIRST_MS);
  assert.equal(page.gets.length, 3, 'ended: read no more');
  assert.deepEqual(metas(page).slice(-2), [zh['receipt.done'], zh['receipt.done']]);
});

test('a save read 404 whose session check finds the same user in another session, the page not caught up: back home, read again', async (t) => {
  // owner decision B: a check that ends without saying the session is this one leaves the 404 for the home page, which
  // checks the session and has the read that met it made again (here the page cannot take the other session yet)
  const me = lin();
  let asked = 0;
  const page = await home(t, {
    users: [me],
    statuses: [
      status('processing', [item({ status: 'processing' })]),
      'gone',
      status('completed', [item({ status: 'succeeded' })]),
    ],
    // the 404's check: another session's token; the page's own catching up: no answer; then the page's session again
    me: () => (asked === 1 ? { ...me, csrf_token: 'another' } : me),
    meWait: () => ((asked += 1) === 2 ? Promise.reject(new Error('no answer')) : Promise.resolve()),
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  await page.wait(POLL_FIRST_MS); // its read: 404, the session checked
  assert.deepEqual([page.gets.length, asked], [2, 2]);
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS]) {
    await page.wait(step);
    assert.equal(page.gets.length, 2, `not read till the home page checks (${step} ms on)`);
  }
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // the session checked: this page's
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'the read that met the 404 made again');
  assert.deepEqual(metas(page), [zh['receipt.done']]);
});

test("a save read 404 off the home page for a refresh's read, back home: the session ends before the read is made again, made once the same user is back", async (t) => {
  // fix unit R3-F04: the receipt waits for its read till the read is made; the session ending first (another request's
  // 401) leaves it waiting for the same user
  const me = lin();
  let answer: (response: Response) => void = () => {};
  const page = await home(t, {
    users: [me, me],
    post: outOnSecond,
    statuses: [status('partial', [stuck('a'), stuck('b')]), 'gone', status('completed', [article('a'), article('b')])],
    refreshed: () => new Promise<Response>((resolve) => (answer = resolve)),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // read: ended, both articles stuck
  await act(async () => page.button(AGAIN)?.click()); // fetched again: asked, no answer yet
  await settle();
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answer(json(202, { job_id: FETCH_JOB, status_url: `/api/v1/jobs/${FETCH_JOB}` })));
  await settle();
  await page.wait(0); // read at once: 404, off the home page
  assert.equal(page.gets.length, 2);
  await act(async () => navigate('/')); // checked: the read made again is due
  await settle();
  await page.type('https://e.org/c');
  await page.enter(); // 401 before the read's turn: the session ends
  assert.equal(page.bar() === null, true, 'signed out');
  for (const step of [0, POLL_FIRST_MS]) {
    await page.wait(step);
    assert.equal(page.gets.length, 2, `not read while signed out (${step} ms on)`);
  }
  await page.signIn();
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'read once the same user is back');
  assert.deepEqual(metas(page).slice(-2), [zh['receipt.done'], zh['receipt.done']]);
});

test('a title pending, both saves that show it read once more failed, each next due past its hour: read when the same user is back in it', async (t) => {
  // fix unit R1-F01: with none to read now but some in their hour, the title is not given up; the same user signing
  // in again within the hour has one read once more (the earlier session's timers dropped)
  const me = lin();
  let releaseFirst = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const link = 'https://e.org/a';
  const duplicate = (title: string) => ({
    ...status('completed', [
      item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title }),
    ]),
    id: OTHER,
  });
  const page = await home(t, {
    users: [me, me],
    post: (_, n) =>
      n === 3
        ? json(401, { error: { code: 'not_authenticated' } }) // a third save meets a 401: the session ends
        : json(202, {
            ...RECEIPT,
            ingestion_id: n === 1 ? ID : OTHER,
            status_url: `/api/v1/ingestions/${n === 1 ? ID : OTHER}`,
          }),
    held: (n) => (n === 1 ? first : undefined),
    statuses: [
      status('completed', [
        item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
      ]),
      duplicate(link),
      'fail', // the second save read once more, 25 s before its hour ends: 503, its next in 30 s (past it)
      'fail', // then the first: the same
      duplicate('页的标题'),
    ],
  });
  await page.type(link);
  await page.enter();
  await page.wait(0); // the first save's read, held
  await page.type(link);
  await page.enter();
  await page.wait(0);
  await page.later(POLL_FOR_MS - 25_000);
  releaseFirst(); // overlapped, two titles: pending
  await settle();
  await page.wait(0);
  await page.wait(0);
  const read = (x: string) => `/ingestions/${x}`;
  assert.deepEqual(page.gets, [read(ID), read(OTHER), read(OTHER), read(ID)]);
  await page.wait(10_000); // 15 s left: nothing due in the hours
  assert.equal(page.gets.length, 4);
  await page.type('https://e.org/c');
  await page.enter();
  await page.wait(0);
  assert.equal(page.bar() === null, true, 'signed out');
  await page.signIn();
  await page.wait(0);
  await page.wait(0);
  assert.deepEqual(page.gets, [read(ID), read(OTHER), read(OTHER), read(ID), read(OTHER)]);
  assert.deepEqual(
    page
      .rows()
      .map((row) => row.title)
      .slice(-2),
    ['页的标题', '页的标题'],
  );
});

test('a title pending: a newer save whose row of the resource has no title is not read for it', async (t) => {
  // R4-F01: the third save shows the resource with no title (read so): it is not the save read to settle the title,
  // which no read of it would settle; the second is
  let releaseFirst = () => {};
  let releaseSecond = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const second = new Promise<void>((resolve) => (releaseSecond = resolve));
  const link = 'https://e.org/a';
  const ingestion = (n: number) => (n === 1 ? ID : n === 2 ? OTHER : save(n));
  const duplicate = (title: string | null, n: number) => ({
    ...status('completed', [
      item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title }),
    ]),
    id: ingestion(n),
  });
  const page = await home(t, {
    post: (_, n) =>
      json(202, { ...RECEIPT, ingestion_id: ingestion(n), status_url: `/api/v1/ingestions/${ingestion(n)}` }),
    held: (n) => (n === 1 ? first : n === 2 ? second : undefined),
    statuses: [
      status('completed', [
        item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
      ]),
      duplicate(link, 2),
      duplicate(null, 3),
      duplicate('页的标题', 2),
    ],
  });
  for (let n = 0; n < 3; n += 1) {
    await page.type(link);
    await page.enter();
    await page.wait(0);
  }
  releaseSecond();
  await page.wait(0);
  releaseFirst();
  for (let i = 0; i < 4; i += 1) await page.wait(0);
  assert.deepEqual(page.gets, [
    `/ingestions/${ID}`,
    `/ingestions/${OTHER}`,
    `/ingestions/${save(3)}`,
    `/ingestions/${OTHER}`,
  ]);
  assert.deepEqual(
    page
      .rows()
      .map((row) => row.title)
      .slice(1),
    ['页的标题', '页的标题'],
  );
  await page.wait(POLL_FOR_MS);
  assert.equal(page.gets.length, 4);
});

test('a title pending whose latest save is no longer there (404, the same session): another save that shows it is read', async (t) => {
  // R4-F05: the second save, read once more, has no record for the browser's session now; the session is checked
  // and is the same: that save is read no more, and the first is read once more
  let releaseFirst = () => {};
  let releaseSecond = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const second = new Promise<void>((resolve) => (releaseSecond = resolve));
  const link = 'https://e.org/a';
  const article = (title: string) =>
    status('completed', [item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title })]);
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : n === 2 ? second : undefined),
    statuses: [
      article('页的标题'),
      {
        ...status('completed', [
          item({ id: 'b', status: 'duplicate', resource_id: resource(1), resource_type: 'article', title: link }),
        ]),
        id: OTHER,
      },
      'gone',
      article('页的标题'),
    ],
  });
  await page.type(link);
  await page.enter();
  await page.wait(0);
  await page.type(link);
  await page.enter();
  await page.wait(0);
  releaseSecond();
  await page.wait(0);
  releaseFirst();
  for (let i = 0; i < 4; i += 1) await page.wait(0);
  assert.deepEqual(page.gets, [
    `/ingestions/${ID}`,
    `/ingestions/${OTHER}`,
    `/ingestions/${OTHER}`,
    `/ingestions/${ID}`,
  ]);
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题'],
  );
  await page.wait(POLL_FOR_MS);
  assert.equal(page.gets.length, 4);
});

test("a resource's latest tags outlive the receipt that read them: a late read of an earlier one takes none back", async (t) => {
  let release = () => {};
  const first = new Promise<void>((resolve) => (release = resolve));
  const ingestion = (n: number) => (n === 1 ? ID : n === 2 ? OTHER : save(n));
  const others = Array.from({ length: RECEIPTS_KEPT - 1 }, (_, i) => i + 3); // the saves after both, one row each
  const page = await home(t, {
    post: (_, n) =>
      json(202, { ...RECEIPT, ingestion_id: ingestion(n), status_url: `/api/v1/ingestions/${ingestion(n)}` }),
    held: (n) => (n === 2 ? first : undefined), // the second save's first read, begun before the first save's second
    statuses: [
      status('processing', [item({ status: 'processing', resource_id: resource(1), tags: ['ai'] })]),
      { ...status('completed', [item({ status: 'duplicate', resource_id: resource(1), tags: ['ai'] })]), id: OTHER },
      status('completed', [item({ status: 'succeeded', resource_id: resource(1), tags: ['ai', 'rust'] })]),
      ...others.map((n) => ({
        ...status('completed', [item({ status: 'succeeded', resource_id: resource(n), title: `https://e.org/${n}` })]),
        id: save(n),
      })),
    ],
  });
  await page.type('#ai 编程笔记 https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  await page.type('#ai https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  await page.wait(POLL_FIRST_MS); // the first save is read again: its resource's tags as they are now
  for (const n of others) {
    await page.type(`https://e.org/${n}`);
    await page.enter();
    await page.wait(0);
  }
  const titles = () => page.rows().map((row) => row.title);
  assert.deepEqual(titles(), [...others.reverse().map((n) => `https://e.org/${n}`), '#ai https://github.com/xxx/xxx']);
  release(); // the second save's read, the one that gave its row no tags yet, answers last
  await page.wait(0);
  assert.deepEqual(titles().at(-1), 'https://github.com/xxx/xxx', 'the second save, read');
  assert.deepEqual(feet(page).at(-1), [tagged('ai'), tagged('rust')]);
});

test('offline, nothing is sent: the receipt says not saved and the input is back in the bar', async (t) => {
  const page = await home(t);
  offline();
  await page.type('https://e.org/a 断网时');
  await page.enter();
  assert.equal(page.posts.length, 0);
  assert.deepEqual(page.rows(), [
    { mark: null, title: 'https://e.org/a 断网时', sub: zh['receipt.offline'], meta: zh['receipt.not_saved'] },
  ]);
  assert.equal(page.field.value, 'https://e.org/a 断网时');
});

test('a refused save goes back only into an empty bar; with a draft there, its receipt puts it back later', async (t) => {
  let answer: (response: Response) => void = () => {};
  const page = await home(t, { post: () => new Promise<Response>((resolve) => (answer = resolve)) });
  await page.type('第一条\nhttps://e.org/a');
  await page.enter();
  await page.type('/加密 接着写的'); // a draft whose command must stay at the start of the bar
  await act(async () => answer(json(413, { error: { code: 'payload_too_large' } })));
  await settle();
  assert.equal(page.field.value, '/加密 接着写的', 'the draft is left as it is');
  assert.deepEqual(page.rows(), [
    { mark: null, title: '第一条', sub: zh['receipt.error'], meta: zh['receipt.not_saved'] + zh['receipt.restore'] },
  ]);
  assert.equal(page.button(zh['error.retry']) === null, true, 'a refused payload is not sent again as it was');
  const restore = page.button(zh['receipt.restore']);
  assert.ok(restore?.disabled, 'not while the bar holds a draft');
  await page.type('');
  assert.equal(restore.disabled, false);
  await act(async () => restore.click());
  await settle();
  assert.equal(page.field.value, '第一条\nhttps://e.org/a');
  assert.equal(page.button(zh['receipt.restore']) === null, true, 'once back in the bar');
});

test('a first try refused for its session waits in the page for the same user and workspace', async (t) => {
  const me = lin();
  const WANG = { ...lin(), username: 'wang' };
  let refuse = true;
  const page = await home(t, {
    post: () => (refuse ? json(401, { error: { code: 'not_authenticated' } }) : json(202, RECEIPT)),
    users: [me, me, WANG],
  });
  await page.type('https://e.org/a 会话过期');
  await page.enter();
  assert.equal(page.bar() === null, true, 'the sign-in page');
  await page.signIn(); // the same user, in the same workspace
  assert.equal(page.bar()?.value, 'https://e.org/a 会话过期', 'back in the empty bar');
  assert.deepEqual(
    page.rows().map((r) => r.sub),
    [zh['receipt.error']],
  );
  assert.equal(page.posts.length, 1, 'nothing sent again by itself');

  const field = page.bar();
  assert.ok(field);
  await act(async () => {
    field.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
  });
  await settle(); // refused again: signed out once more, and someone else signs in
  assert.equal(page.bar() === null, true);
  refuse = false;
  await page.signIn(); // wang
  assert.equal(page.bar()?.value, '', 'not another user’s input');
  assert.equal(page.section() === null, true, 'nor its receipts');
  assert.equal(page.posts.length, 2);
});

test('two first tries refused for their session both wait; a retry refused so waits as unknown, never retried', async (t) => {
  const answers: ((response: Response) => void)[] = [];
  const page = await home(t, {
    post: (sent) =>
      sent.body.input_text === 'https://e.org/c'
        ? json(503, { error: { code: 'unavailable' } })
        : new Promise<Response>((resolve) => answers.push(resolve)),
    users: [lin()].flatMap((u) => [u, u, u]),
  });
  await page.type('https://e.org/c'); // unknown first, then its retry meets the ended session
  await page.enter();
  await page.type('https://e.org/a');
  await page.enter();
  await page.type('https://e.org/b');
  await page.enter();
  assert.equal(answers.length, 2);
  await act(async () => {
    for (const answer of answers) answer(json(401, { error: { code: 'not_authenticated' } }));
  });
  await settle();
  await page.signIn();
  assert.deepEqual(
    page.rows().map((r) => [r.title, r.sub]),
    [
      ['https://e.org/b', zh['receipt.error']],
      ['https://e.org/a', zh['receipt.error']],
      ['https://e.org/c', zh['receipt.unknown']],
    ],
  );
  assert.equal(page.bar()?.value, 'https://e.org/b', 'the latest, into the empty bar');
  assert.equal(page.button(zh['error.retry']) === null, true, 'from an earlier session: not retried');
  assert.equal(page.container.querySelectorAll('.receipts button.linkish:not([disabled])').length, 1, 'only Clear');
});

test('a retry that meets an ended session stays unknown: back after signing in, its draft to put back, not retried', async (t) => {
  const me = lin();
  const page = await home(t, {
    post: (_, n) =>
      n === 1 ? json(500, { error: { code: 'internal_error' } }) : json(401, { error: { code: 'not_authenticated' } }),
    users: [me, me],
  });
  await page.type('https://e.org/a');
  await page.enter();
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.equal(page.posts.length, 2);
  assert.equal(page.bar() === null, true, 'the sign-in page');
  await page.signIn();
  assert.deepEqual(
    page.rows().map((r) => r.sub),
    [zh['receipt.unknown']],
  );
  assert.equal(page.bar()?.value, '', 'an unknown draft is not put back by itself: Enter would save it again');
  assert.equal(page.button(zh['error.retry']) === null, true);
  assert.ok(page.button(zh['receipt.restore']));
});

test('an unknown outcome keeps the input in the receipt and retries it with the same key and body', async (t) => {
  const page = await home(t, {
    post: (_, n) => (n === 1 ? json(500, { error: { code: 'internal_error' } }) : json(202, RECEIPT)),
    statuses: [status('completed', [item({ status: 'succeeded' })])],
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.type('下一条');
  assert.deepEqual(page.rows(), [
    { mark: null, title: 'https://github.com/xxx/xxx', sub: zh['receipt.unknown'], meta: zh['error.retry'] },
  ]);
  assert.equal(page.field.value, '下一条', 'the bar is left to what is being written');
  const retry = page.button(zh['error.retry']);
  assert.ok(retry);
  await act(async () => retry.click());
  await settle();
  await page.wait(0);
  assert.equal(page.posts.length, 2);
  assert.equal(page.posts[1]?.key, page.posts[0]?.key);
  assert.deepEqual(page.posts[1]?.body, page.posts[0]?.body);
  assert.equal(page.rows()[0]?.meta, zh['receipt.done']);
});

test('after an unknown outcome, a retry that cannot be sent stays unknown, and no retry is offered after a day', async (t) => {
  const page = await home(t, { post: () => json(502, { error: { code: 'bad_gateway' } }) });
  await page.type('https://e.org/a');
  await page.enter();
  offline();
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.deepEqual(
    page.rows().map((r) => r.sub),
    [zh['receipt.unknown']],
    'offline now says nothing of the first try',
  );
  assert.equal(page.field.value, '', 'an unknown save is not put back: Enter would save it again with another key');
  await page.later(DAY_MS); // a day on, nothing else run in it
  await page.type('任何一次重绘');
  assert.equal(page.button(zh['error.retry']) === null, true);
  assert.deepEqual(
    page.rows().map((r) => r.sub),
    [zh['receipt.unknown']],
  );
});

test('a request that failed once sent is unknown, even with the browser offline now: retried with its key', async (t) => {
  const page = await home(t, {
    post: (_, n) => {
      if (n > 1) return json(202, RECEIPT);
      offline(); // the connection went while it was being sent: it may have been written
      throw new TypeError('Failed to fetch');
    },
    statuses: [status('completed', [item({ status: 'succeeded' })])],
  });
  await page.type('https://e.org/a 刚断网');
  await page.enter();
  assert.deepEqual(
    page.rows().map((r) => [r.sub, r.meta]),
    [[zh['receipt.unknown'], zh['error.retry']]],
  );
  assert.equal(page.field.value, '', 'not put back: Enter would save it again under another key');
  Reflect.deleteProperty(dom.window.navigator, 'onLine');
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.equal(page.posts.length, 2);
  assert.equal(page.posts[1]?.key, page.posts[0]?.key);
  assert.equal(page.rows()[0]?.meta, zh['receipt.done']);
});

test('a first try refused for its rate is not saved; a retry after an unknown outcome refused so stays unknown', async (t) => {
  const page = await home(t, {
    post: (sent) =>
      sent.body.input_text === 'https://e.org/limited'
        ? json(429, { error: { code: 'rate_limited' } })
        : sent.key === page.posts[0]?.key && page.posts.length > 1
          ? json(429, { error: { code: 'rate_limited' } })
          : json(503, { error: { code: 'unavailable' } }),
  });
  await page.type('https://e.org/unknown');
  await page.enter();
  assert.deepEqual(
    page.rows().map((r) => r.sub),
    [zh['receipt.unknown']],
  );
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.equal(page.posts.length, 2);
  assert.deepEqual(
    page.rows().map((r) => r.sub),
    [zh['receipt.unknown']],
    'a 429 now says nothing of the first try',
  );
  await page.type('https://e.org/limited');
  await page.enter();
  assert.deepEqual(
    page.rows().map((r) => [r.sub, r.meta]),
    [
      [zh['receipt.error'], zh['receipt.not_saved']],
      [zh['receipt.unknown'], zh['error.retry']],
    ],
  );
  assert.equal(page.field.value, 'https://e.org/limited', 'refused before anything was written: back in the bar');
});

test('a strong secret is never sent, whatever save command asks for it', async (t) => {
  const page = await home(t);
  const key = '-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASC\n-----END PRIVATE KEY-----';
  const text = `/笔记 部署笔记\n${'第二行\n'.repeat(6)}${key}`;
  await page.type(text);
  assert.equal(page.hint(), zh['command.hint.secret']);
  await page.enter();
  assert.equal(page.posts.length, 0);
  assert.equal(page.field.value, text);
});

test('a draft comes back as it was typed: its command and the mode Tab chose', async (t) => {
  const page = await home(t, { post: () => json(422, { error: { code: 'invalid_request' } }) });
  await page.type('/待看 https://example.org/a');
  await page.enter();
  assert.equal(page.field.value, '/待看 https://example.org/a', 'the command too: Enter would save it to Later again');
  await page.type('');
  await page.type('向量');
  await act(async () => {
    page.field.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true }));
  });
  assert.equal(page.label(), zh['command.mode.save'], 'Tab chose save for short text');
  await page.enter();
  assert.equal(page.posts.length, 2);
  assert.equal(page.field.value, '向量');
  assert.equal(page.label(), zh['command.mode.save'], 'and the choice is back with it');
});

test('a 202 whose body is no whole receipt is unknown, not saved: retried, nothing followed', async (t) => {
  const page = await home(t, { post: () => json(202, { ingestion_id: ID, status: 'accepted', status_url: '/x' }) });
  await page.type('https://e.org/a');
  await page.enter();
  await page.wait(0);
  assert.deepEqual(
    page.rows().map((r) => [r.sub, r.meta]),
    [[zh['receipt.unknown'], zh['error.retry']]],
  );
  assert.equal(page.gets.length, 0);
});

test('a save with no answer in time is unknown, and its retry sends the same key', async (t) => {
  const page = await home(t, {
    post: (_, n) => (n === 1 ? new Promise<Response>(() => {}) : json(202, RECEIPT)),
    statuses: [status('completed', [item({ status: 'succeeded' })])],
  });
  await page.type('https://e.org/slow');
  await page.enter();
  assert.equal(page.rows()[0]?.meta, zh['receipt.sending']);
  await page.wait(30_000);
  assert.deepEqual(
    page.rows().map((r) => r.sub),
    [zh['receipt.unknown']],
  );
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.equal(page.posts[1]?.key, page.posts[0]?.key);
  assert.equal(page.rows()[0]?.meta, zh['receipt.done']);
});

test('a retry asks who is signed in first: as someone else (another tab), nothing is sent and the drafts go at once', async (t) => {
  let asked = 0;
  let caughtUp: () => void = () => {};
  const page = await home(t, {
    post: () => json(500, { error: { code: 'internal_error' } }),
    me: () => ({ ...lin(), username: 'wang' }),
    meWait: () => (asked++ === 0 ? Promise.resolve() : new Promise<void>((resolve) => (caughtUp = resolve))),
  });
  await page.type('https://e.org/a 旧账号的文字');
  await page.enter();
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.equal(page.posts.length, 1, 'not sent as another user');
  assert.equal(page.section() === null, true, 'gone before the page has caught up with who is signed in');
  assert.ok(!page.container.textContent?.includes('旧账号的文字'));
  await act(async () => caughtUp());
  await settle();
  assert.equal(page.bar()?.value ?? '', '');
});

test('before the preferences come, a save whatever they say is saved at once; one that depends on them waits', async (t) => {
  let answer: () => void = () => {};
  const page = await home(t, { preferences: new Promise<void>((resolve) => (answer = resolve)) });
  await page.type('https://e.org/early');
  await page.enter();
  assert.equal(page.posts.length, 1, 'a link is a save whatever the preferences');
  assert.equal(page.field.value, '', 'and the bar is free for the next one at once');
  const long = `${'一段很长的会议记录，'.repeat(15)}联系 name@example.com`; // save, or encrypted by default
  await page.type(long);
  await page.enter();
  assert.equal(page.posts.length, 1, 'waits: weak signals are encrypted unless the preferences say prompt');
  await act(async () => answer());
  await settle();
  assert.equal(page.posts.length, 1, 'encrypted by the defaults (the vault is T045): not sent');
  assert.equal(page.field.value, long);
});

test('polling stops when the receipts are cleared, even with a read on its way, and after its hour', async (t) => {
  let late: (response: Response) => void = () => {};
  const page = await home(t, { statuses: [status('processing', [item({ status: 'processing' })])] });
  await page.type('https://e.org/a');
  await page.enter();
  await page.wait(0);
  const original = globalThis.fetch;
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.includes('/ingestions/')
      ? new Promise<Response>((resolve) => (late = resolve))
      : original(url, init)) as typeof fetch;
  await page.wait(1000); // a read on its way
  await act(async () => page.button(zh['receipt.clear'])?.click());
  await settle();
  await act(async () => late(json(200, status('processing', [item({ status: 'processing' })]))));
  await settle();
  globalThis.fetch = original;
  const asked = page.gets.length;
  await page.wait(60_000);
  assert.equal(page.gets.length, asked, 'a late answer starts nothing again');

  await page.type('https://e.org/b');
  await page.enter();
  await page.wait(0);
  for (let i = 0; i < 200; i += 1) await page.wait(POLL_LATER_MS); // ten minutes, a read every three seconds
  for (let i = 0; i < 100; i += 1) await page.wait(POLL_SLOW_MS); // then every thirty, to the end of its hour
  const at = page.gets.length;
  await page.wait(60_000);
  assert.equal(page.gets.length, at, 'an hour on, no more reads');
});

test('the rows are the latest twelve, however many items one save had', async (t) => {
  const items = Array.from({ length: 13 }, (_, i) =>
    item({ id: `i${i}`, title: `https://e.org/${i}`, status: 'succeeded' }),
  );
  const page = await home(t, { statuses: [status('completed', items)] });
  await page.type(items.map((i) => i.title).join(' '));
  await page.enter();
  await page.wait(0);
  assert.equal(page.rows().length, 12);
});

test('an unknown save that can no longer be retried offers its draft back, once its day is over', async (t) => {
  const page = await home(t, { post: () => json(503, { error: { code: 'unavailable' } }) });
  await page.type('第一行\n第二行 https://e.org/a');
  await page.enter();
  assert.ok(page.button(zh['error.retry']));
  await page.wait(24 * 60 * 60 * 1000 + 1);
  assert.equal(page.button(zh['error.retry']) === null, true, 'no retry after a day, nothing else having happened');
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.field.value, '第一行\n第二行 https://e.org/a', 'the whole draft, every line');
});

test('a bar holding only attachments is no empty bar: a refused draft waits in its receipt', async (t) => {
  let answer: (response: Response) => void = () => {};
  const page = await home(t, { post: () => new Promise<Response>((resolve) => (answer = resolve)) });
  await page.type('https://e.org/a');
  await page.enter();
  const file = new dom.window.File(['x'], 'a.png', { type: 'image/png' });
  await act(async () => {
    const event = new dom.window.Event('paste', { bubbles: true, cancelable: true });
    Object.assign(event, { clipboardData: { files: [file], items: [], types: ['Files'], getData: () => '' } });
    page.field.dispatchEvent(event);
  });
  await act(async () => answer(json(422, { error: { code: 'invalid_request' } })));
  await settle();
  assert.equal(page.field.value, '');
  assert.ok(page.button(zh['receipt.restore'])?.disabled, 'not beside the attachments');
});

test('below 760px a receipt keeps its state and actions, under its text', () => {
  const css = readFileSync(new URL('./pages.css', import.meta.url), 'utf8');
  const rule = rulesOf(css, 'pages.css').find(
    ({ selector, context }) => selector === '.receipts .row__meta' && context === '@media (max-width: 760px)',
  );
  assert.ok(rule);
  const value = (property: string) => rule.declarations.find((d) => d.property === property)?.value;
  assert.equal(value('display'), 'flex');
  assert.equal(value('grid-column'), '2');
});

test('the receipts are still there after another page and back, and their items followed again', async (t) => {
  const page = await home(t, {
    statuses: [
      status('processing', [item({ status: 'processing' })]),
      status('completed', [item({ status: 'succeeded' })]),
    ],
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  assert.equal(page.rows()[0]?.meta, zh['state.processing.processing']);
  await act(async () => navigate('/settings'));
  await settle();
  assert.equal(page.section() === null, true, 'not on the settings page');
  await page.wait(1000); // followed by the page, whichever page shows
  assert.equal(page.gets.length, 2);
  await act(async () => navigate('/'));
  await settle();
  assert.equal(page.rows()[0]?.meta, zh['receipt.done']);
});

test('a retry checks again, as the answer of who is signed in comes, that its day is not over', async (t) => {
  let answer: () => void = () => {};
  const page = await home(t, {
    post: () => json(500, { error: { code: 'internal_error' } }),
    meWait: () => new Promise<void>((resolve) => (answer = resolve)),
  });
  await page.type('https://e.org/a');
  await page.enter();
  await act(async () => page.button(zh['error.retry'])?.click());
  await page.later(24 * 60 * 60 * 1000); // the day runs out while the server is asked
  await act(async () => answer());
  await settle();
  assert.equal(page.posts.length, 1, 'not sent past its day');
});

test('a 200 with a receipt in it is no 202: unknown, not saved, nothing followed', async (t) => {
  const page = await home(t, { post: () => json(200, RECEIPT) });
  await page.type('https://e.org/a');
  await page.enter();
  await page.wait(0);
  assert.deepEqual(
    page.rows().map((r) => r.sub),
    [zh['receipt.unknown']],
  );
  assert.equal(page.gets.length, 0);
});

test('the rows are at most twelve, a receipt not settled shown before settled ones however far back', async (t) => {
  const items = Array.from({ length: 12 }, (_, i) =>
    item({ id: `i${i}`, title: `https://e.org/${i}`, status: 'succeeded' }),
  );
  const page = await home(t, {
    post: (_, n) => (n === 1 ? json(503, { error: { code: 'unavailable' } }) : json(202, RECEIPT)),
    statuses: [status('completed', items)],
  });
  await page.type('https://e.org/unknown');
  await page.enter();
  await page.type(items.map((i) => i.title).join(' '));
  await page.enter();
  await page.wait(0);
  assert.equal(page.rows().length, 12);
  assert.equal(page.rows()[11]?.title, 'https://e.org/unknown', 'the unknown one kept in view, the oldest settled out');
  for (let n = 0; n < 12; n += 1) {
    await page.type(`https://e.org/more/${n}`);
    await page.enter();
  }
  await page.wait(0);
  assert.equal(page.rows().length, 12);
  assert.equal(page.rows().at(-1)?.title, 'https://e.org/unknown');
  assert.ok(page.button(zh['error.retry']), 'still retried from its receipt');
});

test('a save answered while another page shows is followed all the same', async (t) => {
  let answer: (response: Response) => void = () => {};
  const page = await home(t, {
    post: () => new Promise<Response>((resolve) => (answer = resolve)),
    statuses: [status('completed', [item({ status: 'succeeded' })])],
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answer(json(202, RECEIPT)));
  await settle();
  await page.wait(0);
  await act(async () => navigate('/'));
  await settle();
  assert.equal(page.rows()[0]?.meta, zh['receipt.done']);
});

test('a status read that never answers is given up, and the next one asked', async (t) => {
  const page = await home(t, { statuses: [status('completed', [item({ status: 'succeeded' })])] });
  page.hang(true);
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  assert.equal(page.gets.length, 1);
  page.hang(false);
  await page.wait(10_000); // given up, ten seconds in: the next read three seconds on
  await page.wait(3000);
  assert.equal(page.gets.length, 2);
  assert.equal(page.rows()[0]?.meta, zh['receipt.done']);
});

test('a draft put back stays in the bar through another page and back, every line of it', async (t) => {
  const page = await home(t, { post: () => json(413, { error: { code: 'payload_too_large' } }) });
  await page.type('第一行\n第二行\nhttps://e.org/a');
  await page.enter();
  assert.equal(page.field.value, '第一行\n第二行\nhttps://e.org/a');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  assert.equal(page.bar()?.value, '第一行\n第二行\nhttps://e.org/a');
});

test('an Enter with attachments before the preferences came is not done once they are removed', async (t) => {
  let answer: () => void = () => {};
  const page = await home(t, { preferences: new Promise<void>((resolve) => (answer = resolve)) });
  await page.type('https://e.org/with-file');
  const file = new dom.window.File(['x'], 'a.png', { type: 'image/png' });
  await act(async () => {
    const event = new dom.window.Event('paste', { bubbles: true, cancelable: true });
    Object.assign(event, { clipboardData: { files: [file], items: [], types: ['Files'], getData: () => '' } });
    page.field.dispatchEvent(event);
  });
  await page.enter();
  const remove = page.container.querySelector<HTMLButtonElement>('.cmd__files button');
  assert.ok(remove);
  await act(async () => remove.click());
  await act(async () => answer());
  await settle();
  assert.equal(page.posts.length, 0, 'the one Enter was while the bar said attachments cannot be saved');
});

test('after a 401, a short text put back keeps the save mode Tab chose for it', async (t) => {
  const me = lin();
  const page = await home(t, { post: () => json(401, { error: { code: 'not_authenticated' } }), users: [me, me] });
  await page.type('向量');
  await act(async () => {
    page.field.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true }));
  });
  await page.enter();
  await page.signIn();
  assert.equal(page.bar()?.value, '向量');
  assert.equal(page.label(), zh['command.mode.save']);
});

test('an answer of who is signed in that comes after the page moved on is ignored', async (t) => {
  let late: () => void = () => {};
  let asked = 0;
  const me = lin();
  const page = await home(t, {
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(500, { error: { code: 'internal_error' } }),
    users: [me, me],
    meWait: () => (asked++ === 0 ? new Promise<void>((resolve) => (late = resolve)) : Promise.resolve()),
    me: () => ({ ...lin(), username: 'wang' }), // what the late answer says: someone else
  });
  await page.type('https://e.org/a');
  await page.enter();
  await act(async () => page.button(zh['error.retry'])?.click()); // its answer is held
  await settle();
  await page.type('https://e.org/ends');
  await page.enter(); // this session ends meanwhile
  await page.signIn(); // the same user again
  const rows = page.rows().length;
  await act(async () => late());
  await settle();
  assert.equal(page.rows().length, rows, 'the receipts of the session now are not touched by an old answer');
  assert.equal(page.posts.length, 2);
});

test('once another account is found, the bar goes too, even if the page cannot catch up', async (t) => {
  let asked = 0;
  const page = await home(t, {
    post: () => json(500, { error: { code: 'internal_error' } }),
    me: () => ({ ...lin(), username: 'wang' }),
    meWait: () => (asked++ === 0 ? Promise.resolve() : Promise.reject(new TypeError('offline'))),
  });
  await page.type('https://e.org/a');
  await page.enter();
  await page.type('写给自己的私人文字');
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.equal(page.field.value, '', 'not left for the other account to see');
  assert.equal(page.section() === null, true);
});

test('the same user signed in again in another tab is another session: nothing resent, the draft can come back', async (t) => {
  const me = lin();
  const page = await home(t, {
    post: () => json(500, { error: { code: 'internal_error' } }),
    users: [me],
    me: () => ({ ...me, csrf_token: 'another-session' }),
  });
  await page.type('https://e.org/a');
  await page.enter();
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.equal(page.posts.length, 1, 'not sent in a session that is not this page’s');
  assert.equal(page.button(zh['error.retry']) === null, true);
  assert.ok(page.button(zh['receipt.restore']));
});

test('following stops when the session ends, and starts again when the same user signs in', async (t) => {
  const me = lin();
  let ended = false;
  const page = await home(t, {
    users: [me, me],
    statuses: [status('processing', [item({ status: 'processing' })])],
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  const original = globalThis.fetch;
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.includes('/ingestions/') && !ended
      ? ((ended = true), json(401, { error: { code: 'not_authenticated' } }))
      : original(url, init)) as typeof fetch;
  await page.wait(1000);
  assert.equal(page.bar() === null, true, 'signed out');
  const asked = page.gets.length;
  await page.wait(30_000);
  assert.equal(page.gets.length, asked, 'no reads while no one is signed in');
  await page.signIn();
  await page.wait(0);
  assert.ok(page.gets.length > asked, 'followed again');
});

test('nothing typed is kept across pages: text and attachments are gone together, nothing half left to send', async (t) => {
  const page = await home(t);
  await page.type('https://e.org/with-file');
  const file = new dom.window.File(['x'], 'a.png', { type: 'image/png' });
  await act(async () => {
    const event = new dom.window.Event('paste', { bubbles: true, cancelable: true });
    Object.assign(event, { clipboardData: { files: [file], items: [], types: ['Files'], getData: () => '' } });
    page.field.dispatchEvent(event);
  });
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  assert.equal(page.bar()?.value, '');
  assert.equal(page.container.querySelectorAll('.cmd__files button').length, 0);
});

test('each unknown save offers its draft back once its own day is over', async (t) => {
  const page = await home(t, { post: () => json(503, { error: { code: 'unavailable' } }) });
  await page.type('https://e.org/first');
  await page.enter();
  await page.wait(60 * 60 * 1000);
  await page.type('https://e.org/second');
  await page.enter();
  const restores = () =>
    [...(page.section()?.querySelectorAll('button') ?? [])].filter((b) => b.textContent === zh['receipt.restore'])
      .length;
  await page.wait(23 * 60 * 60 * 1000 + 1);
  assert.equal(restores(), 1, 'the first one');
  await page.wait(60 * 60 * 1000);
  assert.equal(restores(), 2, 'then the second, an hour later, nothing else having happened');
});

test('an unknown draft put back gives its place to an older one that waits', async (t) => {
  const page = await home(t, { post: () => json(503, { error: { code: 'unavailable' } }) });
  for (let n = 0; n < 13; n += 1) {
    await page.type(`https://e.org/${n}`);
    await page.enter();
  }
  await page.wait(24 * 60 * 60 * 1000 + 1); // no longer retried: each offers its draft back
  assert.equal(page.rows().length, 12);
  assert.ok(!page.rows().some((r) => r.title === 'https://e.org/0'), 'the oldest out of view');
  await act(async () => page.button(zh['receipt.restore'])?.click()); // the latest goes back into the bar
  await settle();
  assert.equal(page.field.value, 'https://e.org/12');
  assert.equal(page.rows().length, 12);
  assert.ok(
    page.rows().some((r) => r.title === 'https://e.org/0'),
    'in view now',
  );
});

test('a status read of an earlier session that answers late does not stop the following', async (t) => {
  const me = lin();
  const held: ((response: Response) => void)[] = [];
  const page = await home(t, {
    users: [me, me],
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(202, RECEIPT),
    statuses: [status('processing', [item({ status: 'processing' })])],
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  const original = globalThis.fetch;
  const signals: (AbortSignal | null | undefined)[] = [];
  const givenUp: boolean[] = []; // as each read begins, whether every read before it was given up (aborted)
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (!url.includes(`/ingestions/${ID}`)) return original(url, init);
    givenUp.push(signals.every((signal) => signal?.aborted === true));
    signals.push(init?.signal);
    return new Promise<Response>((resolve) => held.push(resolve));
  }) as typeof fetch;
  await page.wait(1000); // a read on its way, held
  await page.type('https://e.org/ends');
  await page.enter(); // the session ends meanwhile
  await page.signIn(); // the same user again: following starts again, its read held too
  await page.wait(0);
  assert.equal(held.length, 2);
  // fix unit round 5 R5-F04: the earlier session's read is given up before the next one's begins: one read at a time
  assert.deepEqual(givenUp, [true, true]);
  await act(async () => held[0]?.(json(401, { error: { code: 'not_authenticated' } }))); // the old one answers now
  await settle();
  await act(async () => held[1]?.(json(200, status('completed', [item({ status: 'succeeded' })]))));
  await settle();
  globalThis.fetch = original;
  assert.equal(page.rows().find((r) => r.title === 'https://github.com/xxx/xxx')?.meta, zh['receipt.done']);
});

test('a status read of an earlier session answered after the next session’s read: what it read is not shown', async (t) => {
  // owner decision B: a read's answer acts only while its receipt's follower is the one that made it; the home page
  // replaced it in the next session
  const me = lin();
  const held: ((response: Response) => void)[] = [];
  const page = await home(t, {
    users: [me, me],
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(202, RECEIPT),
    statuses: [status('processing', [item({ status: 'processing' })])],
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  const original = globalThis.fetch;
  const signals: (AbortSignal | null | undefined)[] = [];
  const givenUp: boolean[] = []; // as each read begins, whether every read before it was given up (aborted)
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (!url.includes(`/ingestions/${ID}`)) return original(url, init);
    givenUp.push(signals.every((signal) => signal?.aborted === true));
    signals.push(init?.signal);
    return new Promise<Response>((resolve) => held.push(resolve));
  }) as typeof fetch;
  await page.wait(1000); // a read on its way, held
  await page.type('https://e.org/ends');
  await page.enter(); // the session ends meanwhile
  await page.signIn(); // the same user again: following starts again, its read held too
  await page.wait(0);
  assert.equal(held.length, 2);
  // fix unit round 5 R5-F04: the earlier session's read is given up before the next one's begins: one read at a time
  assert.deepEqual(givenUp, [true, true]);
  await act(async () => held[1]?.(json(200, status('completed', [item({ status: 'succeeded' })]))));
  await settle();
  await act(async () => held[0]?.(json(200, status('processing', [item({ status: 'processing' })])))); // late
  await settle();
  assert.equal(page.rows().find((r) => r.title === 'https://github.com/xxx/xxx')?.meta, zh['receipt.done']);
  const gets = page.gets.length;
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS]) {
    await page.wait(step);
    assert.deepEqual([held.length, page.gets.length], [2, gets], `read no more (${step} ms on)`); // fix round 4 R4-F04
  }
  globalThis.fetch = original;
});

test('a job read 404 of a session that ended, answered while the home page checks the next: no check, its job read afresh decides', async (t) => {
  // fix round 4 R4-F03: a 404 for a session that has ended says nothing of the next one; the home page reads the job
  // afresh, and what that read says stands (the late 404 does not make the job gone after it)
  const me = lin();
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  let homeChecked = () => {};
  let holdChecks = false;
  const page = await home(t, {
    users: [me, me],
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(202, RECEIPT),
    statuses: [status('failed', failed())],
    jobs: ['gone', job()],
    jobHeld: (n) => (n === 1 ? jobOut : undefined),
    meWait: () => (holdChecks ? new Promise<void>((resolve) => (homeChecked = resolve)) : Promise.resolve()),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job: held
  assert.equal(page.jobGets.length, 1);
  await page.type('https://e.org/ends');
  await page.enter(); // the session ends meanwhile
  holdChecks = true;
  await page.signIn(); // the same user again: the home page's check, held
  const asked = page.checks(); // the home page's
  await act(async () => answerJob()); // the earlier session's job read: 404
  await settle();
  // fix unit round 5 R5-F03: no check of the session for it, not even one whose answer would be let go
  assert.equal(page.checks(), asked, 'no session check for a 404 of a session that ended');
  holdChecks = false;
  await act(async () => homeChecked()); // checked: its job read afresh (failed for good)
  await settle();
  await page.wait(0);
  assert.equal(page.jobGets.length, 2);
  assert.equal(page.checks(), asked);
  assert.equal(keptReceipts().find((r) => r.ingestion === ID)?.jobState?.state, 'failed', 'not made gone after it');
  assert.equal(metas(page)[1], FAILED + zh['receipt.restore'], 'failed for good, its input offered back');
});

test('a job read of an earlier session answered after the next session’s began: what it read is not shown', async (t) => {
  // fix round 5 (owner decision B, a read's answer acts only for its own follower): the home page replaced the
  // follower that made it; the late answer, its job queued again then, is not shown, the next session's read decides
  const me = lin();
  let answerFirst = () => {};
  let answerSecond = () => {};
  const firstOut = new Promise<void>((resolve) => (answerFirst = resolve));
  const secondOut = new Promise<void>((resolve) => (answerSecond = resolve));
  const page = await home(t, {
    users: [me, me],
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(202, RECEIPT),
    statuses: [status('failed', failed())],
    jobs: [job({ state: 'queued' }), job()],
    jobHeld: (n) => (n === 1 ? firstOut : n === 2 ? secondOut : undefined),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job: held
  await page.type('https://e.org/ends');
  await page.enter(); // the session ends meanwhile
  await page.signIn(); // the same user again: its job read afresh, held too
  await page.wait(0);
  assert.equal(page.jobGets.length, 2);
  // fix unit round 5 R5-F04: the earlier session's job read is given up before the next one's begins
  assert.deepEqual(
    page.events.filter((e) => e.startsWith('job ')),
    ['job 1', 'job 1 given up', 'job 2'],
  );
  assert.equal(page.mostOut(), 1, 'one status read out at a time');
  const before = metas(page);
  await act(async () => answerFirst()); // late: queued again, as the earlier session read it
  await settle();
  await page.wait(0);
  assert.equal(keptReceipts().find((r) => r.ingestion === ID)?.jobState, null, 'not shown');
  assert.deepEqual(metas(page), before);
  await act(async () => answerSecond()); // failed for good
  await settle();
  await page.wait(0);
  assert.equal(keptReceipts().find((r) => r.ingestion === ID)?.jobState?.state, 'failed');
  assert.deepEqual([page.gets.length, page.jobGets.length], [1, 2]);
});

test('a read of an ended session answered before the home page checks the next, a title to settle with a save of the next: that save’s job read goes on', async (t) => {
  // fix round 5 (R4-F03, the session rule of want): what a read of an ended session asks for is not asked, a title it
  // was to settle through another save included; the next session's save, followed in it, keeps its job read
  const me = lin();
  let releaseFirst = () => {};
  let answerJob = () => {};
  let homeChecked = () => {};
  let holdChecks = false;
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const link = 'https://e.org/a';
  const failedB = item({
    id: 'b',
    status: 'failed',
    resource_id: resource(1),
    resource_type: 'article',
    title: link,
    warnings: ['handler_error'],
  });
  const page = await home(t, {
    users: [me, me],
    post: (sent, n) => {
      if (sent.body.input_text === 'https://e.org/ends') return json(401, { error: { code: 'not_authenticated' } });
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : undefined),
    statuses: [
      status('completed', [
        item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
      ]),
      { ...status('failed', [failedB]), id: OTHER },
      { ...status('failed', [{ ...failedB, title: '页的标题' }]), id: OTHER },
    ],
    jobs: [job()],
    jobHeld: (n) => (n === 1 ? jobOut : undefined),
    meWait: () => (holdChecks ? new Promise<void>((resolve) => (homeChecked = resolve)) : Promise.resolve()),
  });
  await page.type(link);
  await page.enter();
  await page.wait(0); // its read, held
  await page.type('https://e.org/ends');
  await page.enter(); // the session ends meanwhile
  holdChecks = true;
  await page.signIn(); // the same user again: the home page's check, held
  await page.type(link);
  await page.enter(); // saved in this session: followed at once
  await page.wait(0); // its read: failed, its job read, held
  assert.deepEqual([page.gets.length, page.jobGets.length], [2, 1]);
  await act(async () => releaseFirst()); // the ended session's read: the page's title; the two differ
  await settle();
  await page.wait(0);
  holdChecks = false;
  await act(async () => homeChecked()); // checked
  await settle();
  await page.wait(0);
  assert.equal(page.jobGets.length, 1, 'its job read not made again');
  await act(async () => answerJob()); // failed for good: its save read for the title
  await settle();
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 1]);
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', 'https://e.org/ends', '页的标题'],
  );
});

test('a retried save read 404 as its session ends: back as the same user, its job read, then its save’s read is the one made again, an hour from then', async (t) => {
  // fix round 5 (a follower replaced keeps its 404 as not checked): the 404's check ended with the session; the
  // home page of the next reads its job afresh (no answer, asked again in three seconds), then its save: the read
  // that met the 404 made again, its hour counted from then
  const me = lin();
  let land = () => {};
  const page = await home(t, {
    users: [me, me],
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(202, RECEIPT),
    statuses: [status('failed', failed()), 'gone', status('completed', made())],
    held: (n) => (n === 2 ? new Promise<void>((resolve) => (land = resolve)) : undefined),
    jobs: [job(), 'fail', job({ state: 'succeeded' })],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job
  await act(async () => page.button(zh['error.retry'])?.click()); // queued (202): the save read at once
  await settle();
  await page.wait(0); // its read, held
  assert.equal(page.gets.length, 2);
  await page.type('https://e.org/ends');
  await page.enter(); // the session ends meanwhile
  await act(async () => land()); // 404: its check ends with the session
  await settle();
  await page.signIn(); // the same user again: its job read afresh, no answer
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [2, 2]);
  await page.wait(POLL_LATER_MS); // its job read again: its save after it
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 3]);
  assert.equal(keptReceipts().find((r) => r.ingestion === ID)?.deadline, Date.now() + POLL_FOR_MS, 'from then');
});

test('the same user in a new session: the draft can come back at once, even if the page cannot catch up yet', async (t) => {
  let asked = 0;
  const me = lin();
  const page = await home(t, {
    post: () => json(500, { error: { code: 'internal_error' } }),
    users: [me],
    me: () => ({ ...me, csrf_token: 'another-session' }),
    meWait: () => (asked++ === 0 ? Promise.resolve() : Promise.reject(new TypeError('offline'))),
  });
  await page.type('https://e.org/a');
  await page.enter();
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.equal(page.posts.length, 1);
  assert.equal(page.button(zh['error.retry']) === null, true);
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.field.value, 'https://e.org/a');
});

test('another account found while another page shows: nothing of the first comes back on the way back', async (t) => {
  let asked = 0;
  let answer: () => void = () => {};
  const page = await home(t, {
    post: () => json(500, { error: { code: 'internal_error' } }),
    me: () => ({ ...lin(), username: 'wang' }),
    meWait: () =>
      asked++ === 0 ? new Promise<void>((resolve) => (answer = resolve)) : Promise.reject(new TypeError('offline')),
  });
  await page.type('https://e.org/a');
  await page.enter();
  await page.type('写给自己的私人文字');
  await act(async () => page.button(zh['error.retry'])?.click()); // who is signed in: the answer is held
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answer()); // someone else; the page cannot catch up (offline)
  await settle();
  await act(async () => navigate('/'));
  await settle();
  assert.equal(page.bar()?.value, '', 'not shown again on the way back');
  assert.equal(page.section() === null, true);
});

test('once the session ends, no status read is sent, whichever request ended it', async (t) => {
  const page = await home(t, {
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(202, RECEIPT),
    statuses: [status('processing', [item({ status: 'processing' })])],
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  await page.type('https://e.org/ends');
  await page.enter(); // this ends the session, not a status read
  assert.equal(page.bar() === null, true, 'signed out');
  const asked = page.gets.length;
  await page.wait(10_000);
  assert.equal(page.gets.length, asked);
});

test('a first try answered 401 after the same user signed in again goes back into the empty bar', async (t) => {
  const me = lin();
  let late: (response: Response) => void = () => {};
  const page = await home(t, {
    users: [me, me],
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : new Promise<Response>((resolve) => (late = resolve)),
  });
  await page.type('https://e.org/late');
  await page.enter(); // still on its way
  await page.type('https://e.org/ends');
  await page.enter(); // the session ends
  await page.signIn();
  assert.equal(page.bar()?.value, 'https://e.org/ends', 'the one refused first is back');
  await page.type('');
  await act(async () => late(json(401, { error: { code: 'not_authenticated' } })));
  await settle();
  assert.equal(page.bar()?.value, 'https://e.org/late');
});

test('a draft put back and then replaced in the emptied bar by another is offered again: only one saved anew is not', async (t) => {
  const answers: ((response: Response) => void)[] = [];
  const page = await home(t, {
    post: (_, n) => (n <= 2 ? new Promise<Response>((resolve) => answers.push(resolve)) : json(202, RECEIPT)),
  });
  const first = 'https://e.org/a\n第二行：回执行只显示第一行';
  await page.type(first);
  await page.enter();
  await page.type('https://e.org/b');
  await page.enter();
  await act(async () => answers[0]?.(json(413, { error: { code: 'payload_too_large' } })));
  await settle();
  assert.equal(page.bar()?.value, first, 'the first back in the empty bar');
  await page.type(''); // emptied by hand
  await act(async () => answers[1]?.(json(413, { error: { code: 'payload_too_large' } })));
  await settle();
  assert.equal(page.bar()?.value, 'https://e.org/b', 'the second takes the emptied bar');
  await page.enter(); // the second saved anew
  assert.equal(page.posts.length, 3);
  assert.equal(page.button(zh['receipt.restore'])?.disabled, false, 'the first offered again by its receipt');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  assert.equal(page.bar()?.value, first, 'all of the first back in the empty bar, not the second saved anew');
});

test('a draft put back, then emptied or edited, and something else saved is offered again by its receipt', async (t) => {
  const page = await home(t, {
    post: (_, n) => (n === 1 ? json(413, { error: { code: 'payload_too_large' } }) : json(202, RECEIPT)),
  });
  await page.type('https://e.org/a');
  await page.enter();
  assert.equal(page.bar()?.value, 'https://e.org/a', 'refused, back in the empty bar');
  await page.type('https://e.org/a 改过了');
  await page.enter(); // saved: not the draft as it was put back
  assert.equal(page.posts.length, 2);
  assert.equal(page.button(zh['receipt.restore'])?.disabled, false, 'the draft offered again by its receipt');
});

test('a draft put back and emptied, then another taking the bar as its session ends: both come back', async (t) => {
  const me = lin();
  let late: (response: Response) => void = () => {};
  const page = await home(t, {
    users: [me, me],
    post: (_, n) =>
      n === 1
        ? new Promise<Response>((resolve) => (late = resolve))
        : json(413, { error: { code: 'payload_too_large' } }),
  });
  await page.type('https://e.org/b');
  await page.enter(); // on its way
  await page.type('https://e.org/a');
  await page.enter();
  assert.equal(page.bar()?.value, 'https://e.org/a', 'refused, back in the empty bar');
  await page.type(''); // emptied by hand
  await act(async () => late(json(401, { error: { code: 'not_authenticated' } })));
  await settle(); // the session ends
  await page.signIn(); // the same user again
  assert.equal(page.bar()?.value, 'https://e.org/a', 'the one emptied by hand, back in the empty bar');
  assert.ok(page.button(zh['receipt.restore']), 'the one refused for its session, offered by its receipt');
});

test('a refusal that comes after another account signed in puts nothing of the first into its bar', async (t) => {
  const me = lin();
  const WANG = { ...lin(), username: 'wang' };
  let late: (response: Response) => void = () => {};
  const page = await home(t, {
    users: [me, WANG],
    post: (_, n) =>
      n === 1
        ? new Promise<Response>((resolve) => (late = resolve))
        : json(401, { error: { code: 'not_authenticated' } }),
  });
  await page.type('https://e.org/a 甲的私人草稿');
  await page.enter(); // on its way
  await page.type('https://e.org/b');
  await page.enter(); // the session ends
  await page.signIn(); // wang
  await act(async () => late(json(413, { error: { code: 'payload_too_large' } })));
  await settle();
  assert.equal(page.bar()?.value, '', 'not another account’s draft');
  assert.ok(!page.container.textContent?.includes('甲的私人草稿'));
});

test('a refusal that comes after its receipt was cleared puts nothing back', async (t) => {
  let late: (response: Response) => void = () => {};
  const page = await home(t, { post: () => new Promise<Response>((resolve) => (late = resolve)) });
  await page.type('https://e.org/a');
  await page.enter(); // on its way
  await act(async () => page.button(zh['receipt.clear'])?.click());
  await settle();
  await act(async () => late(json(413, { error: { code: 'payload_too_large' } })));
  await settle();
  assert.equal(page.bar()?.value, '', 'cleared by the user: not back');
});

test('a refusal that comes after the same user signed in again still goes back into the empty bar', async (t) => {
  const me = lin();
  let late: (response: Response) => void = () => {};
  const page = await home(t, {
    users: [me, me],
    post: (_, n) =>
      n === 1
        ? new Promise<Response>((resolve) => (late = resolve))
        : json(401, { error: { code: 'not_authenticated' } }),
  });
  await page.type('https://e.org/a');
  await page.enter(); // on its way
  await page.type('https://e.org/b');
  await page.enter(); // the session ends
  await page.signIn(); // the same user, in the same workspace
  assert.equal(page.bar()?.value, 'https://e.org/b', 'the one refused for its session is back');
  await page.type('');
  await act(async () => late(json(413, { error: { code: 'payload_too_large' } })));
  await settle();
  assert.equal(page.bar()?.value, 'https://e.org/a');
});

test('a draft of spaces and line breaks is a draft: a refused input does not overwrite it', async (t) => {
  let answer: (response: Response) => void = () => {};
  const page = await home(t, { post: () => new Promise<Response>((resolve) => (answer = resolve)) });
  await page.type('https://e.org/a');
  await page.enter();
  await page.type('    \n');
  await act(async () => answer(json(413, { error: { code: 'payload_too_large' } })));
  await settle();
  assert.equal(page.field.value, '    \n');
  assert.ok(page.button(zh['receipt.restore'])?.disabled);
});

test('back on the home page after another tab signed in as someone else, nothing of the first account shows', async (t) => {
  let other = false;
  let hold = false;
  let answer: () => void = () => {};
  const me = lin();
  const page = await home(t, {
    users: [me],
    post: () => json(503, { error: { code: 'unavailable' } }),
    me: () => (other ? { ...lin(), username: 'wang' } : me),
    // only the check on the way back is held (the page's own catching up after it is not)
    meWait: () => (hold ? ((hold = false), new Promise<void>((resolve) => (answer = resolve))) : Promise.resolve()),
  });
  await page.type('https://e.org/甲的收藏');
  await page.enter();
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  assert.ok(page.container.textContent?.includes('甲的收藏'), 'still this session: shown once the server says so');
  await act(async () => navigate('/settings'));
  await settle();
  other = true; // another tab signs in as wang: this page is not told
  hold = true;
  await act(async () => navigate('/'));
  await settle();
  assert.ok(!page.container.textContent?.includes('甲的'), 'not while the server is asked');
  await act(async () => answer());
  await settle();
  assert.ok(!page.container.textContent?.includes('甲的'), 'nor once it has said who is signed in');
});

test('the same user signed in again before the next read: the following goes on at once in the new session', async (t) => {
  const me = lin();
  const page = await home(t, {
    users: [me, me],
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(202, RECEIPT),
    statuses: [
      status('processing', [item({ status: 'processing' })]),
      status('completed', [item({ status: 'succeeded' })]),
    ],
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0); // read once; the next one is a second away
  await page.type('https://e.org/ends');
  await page.enter();
  await page.signIn();
  await page.wait(0);
  assert.equal(page.rows().find((r) => r.title === 'https://github.com/xxx/xxx')?.meta, zh['receipt.done']);
});

test('a 202 that comes after the session ended is followed only once the same user is back', async (t) => {
  const me = lin();
  let late: (response: Response) => void = () => {};
  const page = await home(t, {
    users: [me, me],
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : new Promise<Response>((resolve) => (late = resolve)),
    statuses: [status('completed', [item({ status: 'succeeded' })])],
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter(); // on its way
  await page.type('https://e.org/ends');
  await page.enter(); // the session ends
  await act(async () => late(json(202, RECEIPT)));
  await settle();
  await page.wait(5000);
  assert.equal(page.gets.length, 0, 'nothing read on the sign-in page');
  await page.signIn();
  await page.wait(0);
  assert.equal(page.gets.length, 1);
});

test('the title of a row is the first line that is not blank, read only that far', () => {
  assert.equal(firstLine('\n  \r\n  第一行 \r\n第二行'), '第一行');
  assert.equal(firstLine(' \n\t'), '');
  const long = `第一行\n${'x'.repeat(2 * 1024 * 1024)}`;
  const started = performance.now();
  for (let i = 0; i < 12; i += 1) firstLine(long);
  assert.ok(performance.now() - started < 16, 'twelve drafts of 2 MiB within a frame');
});

test('back on the page offline, a new save shows at once and its input comes back, the earlier ones once checked', async (t) => {
  let down = false;
  const page = await home(t, {
    post: () => json(503, { error: { code: 'unavailable' } }),
    meWait: () => (down ? Promise.reject(new TypeError('offline')) : Promise.resolve()),
  });
  await page.type('https://e.org/earlier');
  await page.enter();
  await act(async () => navigate('/settings'));
  await settle();
  down = true;
  offline();
  await act(async () => navigate('/'));
  await settle();
  assert.equal(page.section() === null, true, 'the earlier receipt waits for the check');
  await page.type('https://e.org/now');
  await page.enter();
  assert.deepEqual(
    page.rows().map((r) => [r.title, r.sub]),
    [['https://e.org/now', zh['receipt.offline']]],
  );
  assert.equal(page.bar()?.value, 'https://e.org/now');
  down = false;
  Reflect.deleteProperty(dom.window.navigator, 'onLine');
  await page.wait(5000); // asked again
  assert.deepEqual(
    page.rows().map((r) => r.title),
    ['https://e.org/now', 'https://e.org/earlier'],
  );
});

test('a 202 that comes once the same user is back and checked is followed at once', async (t) => {
  const me = lin();
  let late: (response: Response) => void = () => {};
  const page = await home(t, {
    users: [me, me],
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : new Promise<Response>((resolve) => (late = resolve)),
    statuses: [status('completed', [item({ status: 'succeeded' })])],
  });
  await page.type('https://github.com/xxx/xxx');
  await page.enter(); // on its way
  await page.type('https://e.org/ends');
  await page.enter(); // the session ends
  await page.signIn(); // the same user, checked
  await act(async () => late(json(202, RECEIPT)));
  await settle();
  await page.wait(0);
  assert.equal(page.rows().find((r) => r.title === 'https://github.com/xxx/xxx')?.meta, zh['receipt.done']);
});

test('a long blank first line is passed over once, not over and over', () => {
  const text = `${' '.repeat(200_000)}\nhttps://e.org/a`;
  const started = performance.now();
  assert.equal(firstLine(text), 'https://e.org/a');
  assert.ok(performance.now() - started < 16);
});

test('an earlier save refused while the page is checked does not fill the bar: it may be another account’s', async (t) => {
  let other = false;
  let hold = false;
  let checked: () => void = () => {};
  let refuse: (response: Response) => void = () => {};
  const me = lin();
  const page = await home(t, {
    users: [me],
    post: () => new Promise<Response>((resolve) => (refuse = resolve)),
    me: () => (other ? { ...lin(), username: 'wang' } : me),
    meWait: () => (hold ? ((hold = false), new Promise<void>((resolve) => (checked = resolve))) : Promise.resolve()),
  });
  await page.type('甲的私人文字 https://e.org/a');
  await page.enter(); // on its way
  await act(async () => navigate('/settings'));
  await settle();
  other = true;
  hold = true;
  await act(async () => navigate('/'));
  await settle();
  await act(async () => refuse(json(413, { error: { code: 'payload_too_large' } })));
  await settle();
  assert.equal(page.bar()?.value, '', 'not before the server says whose session it is');
  await act(async () => checked());
  await settle();
  assert.ok(!page.container.textContent?.includes('甲的'));
});

test('a check of whose session it is that never answers is given up after five seconds and asked again', async (t) => {
  let asked = 0;
  const page = await home(t, {
    post: () => json(503, { error: { code: 'unavailable' } }),
    meWait: () => (asked++ === 0 ? new Promise<void>(() => {}) : Promise.resolve()),
  });
  await page.type('https://e.org/earlier');
  await page.enter();
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  assert.equal(page.section() === null, true, 'waiting for the answer');
  await page.wait(5000); // given up
  await page.wait(0); // and asked again at once
  assert.ok(page.container.textContent?.includes('https://e.org/earlier'), 'asked again, and answered');
});

test('a draft put back and then saved again is not offered again after another page', async (t) => {
  const page = await home(t, { statuses: [status('completed', [item({ status: 'succeeded' })])] });
  offline();
  await page.type('https://e.org/a');
  await page.enter();
  assert.equal(page.field.value, 'https://e.org/a');
  Reflect.deleteProperty(dom.window.navigator, 'onLine');
  await page.enter(); // saved now, with a key of its own
  assert.equal(page.posts.length, 1);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  assert.equal(page.bar()?.value, '', 'not put back again: Enter would save it a second time');
});

test('a new session’s own save is followed at once, while the earlier receipts still wait for the check', async (t) => {
  const me = lin();
  let hold = false;
  const page = await home(t, {
    users: [me, me],
    post: (_, n) => (n === 1 ? json(401, { error: { code: 'not_authenticated' } }) : json(202, RECEIPT)),
    meWait: () => (hold ? new Promise<void>(() => {}) : Promise.resolve()),
    statuses: [status('completed', [item({ status: 'succeeded' })])],
  });
  await page.type('https://e.org/earlier');
  await page.enter(); // the session ends: the sign-in page
  assert.equal(page.bar() === null, true);
  hold = true; // the check of the earlier receipt gets no answer
  await page.signIn(); // the same user, a new session
  assert.equal(page.section() === null, true, 'the earlier receipt waits for the check');
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  assert.equal(page.gets.length, 1, 'this session’s own save is read at once');
});

test('a draft put back and then edited is offered again after another page: nothing of it is lost', async (t) => {
  const page = await home(t);
  offline();
  await page.type('https://e.org/a');
  await page.enter();
  assert.equal(page.field.value, 'https://e.org/a', 'put back');
  await page.type('https://e.org/a 改了一半');
  Reflect.deleteProperty(dom.window.navigator, 'onLine');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  assert.equal(page.bar()?.value, 'https://e.org/a', 'the draft as it was not saved, back in the empty bar');
  assert.equal(page.posts.length, 0);
});

test('leaving the page while the check is out gives the check up', async (t) => {
  let hold = false;
  const page = await home(t, {
    post: () => json(503, { error: { code: 'unavailable' } }),
    meWait: () => (hold ? new Promise<void>(() => {}) : Promise.resolve()),
  });
  await page.type('https://e.org/earlier');
  await page.enter();
  await act(async () => navigate('/settings'));
  await settle();
  hold = true;
  await act(async () => navigate('/'));
  await settle();
  assert.equal(page.checksOut(), 1, 'asked');
  await act(async () => navigate('/settings'));
  await settle();
  assert.equal(page.checksOut(), 0, 'not left open');
});

test('with attachments Enter sends nothing and the bar says why, keeping the text', async (t) => {
  const page = await home(t);
  await page.type('附件说明');
  const file = new dom.window.File(['x'], 'a.png', { type: 'image/png' });
  await act(async () => {
    const event = new dom.window.Event('paste', { bubbles: true, cancelable: true });
    Object.assign(event, { clipboardData: { files: [file], items: [], types: ['Files'], getData: () => '' } });
    page.field.dispatchEvent(event);
  });
  await settle();
  assert.equal(page.hint(), zh['command.hint.files']);
  await page.enter();
  assert.equal(page.posts.length, 0);
  assert.equal(page.field.value, '附件说明');
});

test('a save command sends what follows it with the command and its hints and options from the registry', async (t) => {
  const page = await home(t, { statuses: [status('accepted', [item()])] });
  await page.type('/开源 https://github.com/xxx/xxx');
  await page.enter();
  assert.deepEqual(page.posts[0]?.body, {
    input_text: 'https://github.com/xxx/xxx',
    source_kind: 'manual',
    client: 'web',
    command: 'open_source',
    hints: { type_hint: 'project' },
    options: { discovery_policy: 'save' },
  });
});

test('getIngestion that fails is asked again; Clear empties the receipts and asks no more', async (t) => {
  const page = await home(t, { statuses: ['fail', status('processing', [item({ status: 'processing' })])] });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  assert.equal(page.rows()[0]?.meta, zh['state.processing.queued'], 'saved, the items not read yet');
  await page.wait(1000);
  assert.equal(page.rows()[0]?.meta, zh['state.processing.processing']);
  const clear = page.button(zh['receipt.clear']);
  assert.ok(clear);
  await act(async () => clear.click());
  await settle();
  assert.equal(page.section() === null, true);
  const asked = page.gets.length;
  await page.wait(60_000);
  assert.equal(page.gets.length, asked);
});

test('in English the receipt is in English', async (t) => {
  const page = await home(t, { locale: 'en', statuses: [status('completed', [item({ status: 'succeeded' })])] });
  await page.type('https://github.com/xxx/xxx');
  await page.enter();
  await page.wait(0);
  assert.deepEqual(page.rows(), [
    {
      mark: en['type.project'],
      title: 'https://github.com/xxx/xxx',
      sub: en['receipt.saved_processing'],
      meta: en['receipt.done'],
    },
  ]);
  assert.equal(page.section()?.querySelector('.section-title span')?.textContent, en['receipt.title']);
});

// ---------------------------------------------------------------- the remedies of a failed save (T035, ADR-040)

const LINKS = 'https://github.com/xxx/xxx https://e.org/b';
/** Both items of a save of LINKS, failed: with their job (its code), or for their own data (ITEM_FAILED). */
const failed = (code = 'handler_error') => [
  item({ id: 'a', status: 'failed', warnings: [code] }),
  item({ id: 'b', status: 'failed', resource_type: 'website', title: 'https://e.org/b', warnings: [code] }),
];
const made = () => [
  item({ id: 'a', status: 'succeeded' }),
  item({ id: 'b', status: 'succeeded', resource_type: 'website', title: 'https://e.org/b' }),
];
const SPENT = 12; // ADR-040: a job runs at most twelve times, its user's retries included
const metas = (page: Awaited<ReturnType<typeof home>>) => page.rows().map((row) => row.meta);
const FAILED = zh['state.processing.failed'];

test('a save whose job failed for good has one retry, on its first failed item; retried, it is followed to its end', async (t) => {
  const page = await home(t, {
    statuses: [
      status('failed', failed()),
      status('processing', [item({ status: 'queued' })]),
      status('completed', made()),
    ],
    jobs: [job()],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED]);
  assert.equal(page.jobGets.length, 1);
  assert.equal(page.button(zh['receipt.restore']) === null, true, 'one remedy at a time: the retry');
  assert.ok(!page.container.textContent?.includes(zh['error.fetch.keep_link']), 'no keep-the-link-only in M1');
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.equal(page.retries(), 1);
  assert.equal(page.button(zh['error.retry']) === null, true, 'asked once: it goes');
  assert.equal(page.button(zh['receipt.restore']) === null, true, 'nor is the bar offered meanwhile');
  await page.wait(0); // read again at once
  assert.deepEqual(metas(page), [zh['state.processing.queued']]);
  await page.wait(1000);
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
  assert.equal(page.retries(), 1);
});

test('a job whose attempts are spent has no retry: the save can be put back into the bar, when it is empty', async (t) => {
  const page = await home(t, { statuses: [status('failed', failed())], jobs: [job({ attempt: SPENT })] });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], FAILED]);
  assert.equal(page.button(zh['error.retry']) === null, true);
  await page.type('next');
  assert.ok(page.button(zh['receipt.restore'])?.disabled, 'the bar holds another draft');
  await page.type('');
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.bar()?.value, LINKS, 'what was typed is back in the bar, to be changed and saved anew');
  assert.equal(page.button(zh['receipt.restore']) === null, true, 'put back: the button goes');
  assert.equal(page.retries(), 0);
});

test('a failed save put back comes with the mode Tab chose; its button is back once the text is gone from the bar', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed()), status('completed', made())], // the second save is made
    jobs: [job({ attempt: SPENT })],
  });
  await page.type('向量');
  await act(async () => {
    page.field.dispatchEvent(new dom.window.KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true }));
  });
  assert.equal(page.label(), zh['command.mode.save']);
  await page.enter();
  await page.wait(0);
  assert.equal(page.field.value, '', 'saved: the bar is free');
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.field.value, '向量');
  assert.equal(page.label(), zh['command.mode.save'], 'the mode it was saved in');
  assert.equal(page.button(zh['receipt.restore']) === null, true);
  await page.type('');
  assert.equal(
    page.button(zh['receipt.restore']) === null,
    true,
    'emptied, nothing saved: not yet (ADR-037 as T001 does it)',
  );
  await page.type('https://e.org/else');
  await page.enter();
  await page.wait(0);
  assert.equal(page.posts.length, 2, 'something else saved from the bar');
  assert.ok(page.button(zh['receipt.restore']), 'the draft is offered again: nothing of it is lost');
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.field.value, '向量');
  assert.equal(page.label(), zh['command.mode.save']);
});

test('a retry is offered a day from the first try: then the save can be put back instead', async (t) => {
  const page = await home(t, { statuses: [status('failed', failed())], jobs: [job()] });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  assert.ok(page.button(zh['error.retry']));
  await page.later(DAY_MS - 1000);
  assert.ok(page.button(zh['error.retry']), 'still in its day');
  await page.wait(2000); // the page redraws when the day is over, nothing else asked of it
  // a boolean: failing, the message would otherwise format a whole jsdom element (out of memory, ADR-086)
  assert.equal(page.button(zh['error.retry']) === null, true, 'no retry once its day is over');
  assert.ok(page.button(zh['receipt.restore']));
});

test('a save whose items all failed for their own data can be put back while its job cannot be read', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed('ITEM_FAILED'))],
    jobs: ['fail'],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  assert.equal(page.jobGets.length, 1, 'read, not answered');
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], FAILED], 'no job of its makes them: put back');
});

test('a save whose items all failed for their own data has no retry (its job is done): it can be put back', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed('ITEM_FAILED'))],
    jobs: [job({ state: 'succeeded', attempt: 1, error_code: null })],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], FAILED]);
});

test('a retry whose answer is lost reads the job again: queued after all, the save is followed to its end', async (t) => {
  const page = await home(t, {
    statuses: [
      status('failed', failed()),
      status('processing', [item({ status: 'queued' })]),
      status('completed', made()),
    ],
    jobs: [job(), job({ state: 'queued', attempt: 3, error_code: null })],
    retried: () => new Promise<Response>(() => {}), // no answer
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.equal(page.retries(), 1);
  assert.equal(page.button(zh['error.retry']) === null, true, 'while the retry is asked, no retry');
  assert.equal(page.button(zh['receipt.restore']) === null, true, 'nor the bar: the job may be queued again');
  await page.wait(SAVE_WAIT_MS); // given up
  await page.wait(0);
  assert.equal(page.jobGets.length, 2, 'the job read again, and the save after it');
  assert.deepEqual(metas(page), [zh['state.processing.queued']], 'the job was queued after all');
  await page.wait(1000);
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
});

test('a failed save whose job is queued again (a retry from another page) has no remedy: it is followed to its end', async (t) => {
  const page = await home(t, {
    statuses: [
      status('failed', failed()),
      status('processing', [item({ status: 'queued' })]),
      status('completed', made()),
    ],
    jobs: [job({ state: 'queued', error_code: null })],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job (queued)
  assert.equal(page.jobGets.length, 1);
  assert.deepEqual(metas(page), [FAILED, FAILED], 'neither a retry nor the bar while the job runs again');
  await page.wait(POLL_LATER_MS);
  assert.deepEqual(metas(page), [zh['state.processing.queued']], 'read again: processing');
  await page.wait(1000);
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
  assert.equal(page.retries(), 0);
});

test('a retry refused (409) or failed reads the job again: what it says now decides the remedy', async (t) => {
  for (const [answer, now, remedy] of [
    [json(409, { error: { code: 'invalid_state' } }), job({ attempt: SPENT }), zh['receipt.restore']],
    [json(503, { error: { code: 'unavailable' } }), job(), zh['error.retry']],
  ] as const) {
    forgetReceipts();
    const page = await home(t, {
      statuses: [status('failed', failed())],
      jobs: [job(), now],
      retried: () => answer.clone(),
    });
    await page.type(LINKS);
    await page.enter();
    await page.wait(0);
    await act(async () => page.button(zh['error.retry'])?.click());
    await settle();
    await page.wait(0);
    assert.equal(page.jobGets.length, 2);
    assert.deepEqual(metas(page), [FAILED + remedy, FAILED]);
    await mounted?.();
    mounted = null;
  }
});

test('a job not read (no answer) is asked again while the save is followed', async (t) => {
  const page = await home(t, { statuses: [status('failed', failed())], jobs: ['fail', job()] });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  assert.deepEqual(metas(page), [FAILED, FAILED], 'no remedy before the job is known');
  await page.wait(3000);
  assert.equal(page.jobGets.length, 2);
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED]);
});

test('a failed save whose job read fails as its hour ends is not asked again past it: back home, its job read at once', async (t) => {
  // owner decision B: a job is asked again only while the read can be made in its hour; one that cannot waits for the
  // home page, which reads it at once (nothing left asked past its hour holds that read back)
  const page = await home(t, { statuses: [status('failed', failed())], jobs: ['fail', 'fail', job()] });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job: no answer, asked again in three seconds
  await page.later(POLL_FOR_MS - 2_000); // the computer sleeps: two seconds of its hour left
  await page.wait(0); // asked again: no answer, and three seconds on is past its hour
  assert.equal(page.jobGets.length, 2);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // its hour not over yet: its job read at once
  await settle();
  assert.equal(page.jobGets.length, 3);
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED]);
});

test('a save still in progress after its hour is read again, an hour more, when the home page shows again', async (t) => {
  const page = await home(t, { statuses: [status('processing', [item({ status: 'processing' })])] });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await page.wait(POLL_FOR_MS);
  const stopped = page.gets.length;
  await page.wait(60_000);
  assert.equal(page.gets.length, stopped, 'followed an hour, then not');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, stopped + 1, 'read again when the home page shows');
  await page.wait(1000);
  assert.equal(page.gets.length, stopped + 2, 'and followed');
  await page.wait(POLL_FOR_MS);
  const again = page.gets.length;
  await page.wait(60_000);
  assert.equal(page.gets.length, again, 'an hour more');
});

test('a retry asked once the browser is signed in as another account sends nothing, and the receipts go', async (t) => {
  const page = await home(t, { statuses: [status('failed', failed())], jobs: [job()], me: () => lin() });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.equal(page.retries(), 0);
  assert.equal(page.section() === null, true);
});

test('in a long list the items a save did not make are shown before those it made, within the twelve rows', async (t) => {
  const links = Array.from({ length: 14 }, (_, n) => `https://e.org/${n}`);
  const items = links.map((link, n) =>
    item({
      id: `i${n}`,
      title: link,
      resource_type: 'website',
      ...(n < 12 ? { status: 'succeeded' } : { status: 'failed', warnings: ['ITEM_FAILED'] }),
    }),
  );
  const page = await home(t, { statuses: [status('partial', items)] });
  await page.type(links.join('\n'));
  await page.enter();
  await page.wait(0);
  const titles = page.rows().map((row) => row.title);
  assert.equal(titles.length, 12);
  assert.deepEqual(titles.slice(-2), ['https://e.org/12', 'https://e.org/13'], 'the two not made are there');
  assert.deepEqual(titles.slice(0, 10), links.slice(0, 10), 'the rest in order, as many as there is room for');
  assert.deepEqual(page.rows()[10]?.meta, FAILED + zh['receipt.restore']);
});

test('signed in again as the same user, a failed save of the earlier session has no retry: it can be put back', async (t) => {
  const me = lin();
  const page = await home(t, { users: [me, me], statuses: [status('failed', failed())], jobs: [job()] });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  const original = globalThis.fetch;
  let ended = false;
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.endsWith('/auth/me') && !ended
      ? ((ended = true), json(401, { error: { code: 'not_authenticated' } }))
      : original(url, init)) as typeof fetch;
  await act(async () => page.button(zh['error.retry'])?.click()); // the session has ended meanwhile
  await settle();
  assert.equal(page.bar() === null, true, 'signed out');
  await page.signIn();
  await page.wait(0);
  assert.equal(page.retries(), 0);
  assert.equal(
    page.button(zh['error.retry']) === null,
    true,
    'saved in an earlier session: not retried in this one (ADR-037)',
  );
  assert.ok(page.button(zh['receipt.restore']), 'its draft can come back');
});

test('a failed save put back once the browser is found to be another account’s: nothing comes back, the receipts go', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job({ attempt: SPENT })],
    me: () => lin(),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.bar()?.value ?? '', '', 'the other account’s bar holds nothing of it');
  assert.equal(page.section() === null, true);
});

test('a failed save put back in another session of the same user comes back once the page has caught up', async (t) => {
  const me = lin();
  const page = await home(t, {
    users: [me],
    statuses: [status('failed', failed())],
    jobs: [job({ attempt: SPENT })],
    me: () => ({ ...me, csrf_token: 'another-session' }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  await page.wait(0);
  assert.equal(page.bar()?.value ?? '', '', 'the page catches up first: the home page is new');
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.bar()?.value, LINKS);
});

test('a retry answered after the session ended reads nothing until the same user is back, then follows it', async (t) => {
  const me = lin();
  let answer: (response: Response) => void = () => {};
  const page = await home(t, {
    users: [me, me],
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(202, RECEIPT),
    statuses: [
      status('failed', failed()),
      status('processing', [item({ status: 'queued' })]),
      status('completed', made()),
    ],
    jobs: [job(), job({ state: 'queued', error_code: null })],
    retried: () =>
      new Promise<Response>((resolve) => {
        answer = resolve;
      }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.equal(page.retries(), 1);
  await page.type('https://e.org/ends');
  await page.enter(); // this ends the session
  assert.equal(page.bar() === null, true, 'signed out');
  await act(async () => answer(json(202, { job_id: JOB, status_url: `/api/v1/jobs/${JOB}` })));
  await settle();
  const asked = page.gets.length;
  await page.wait(10_000);
  assert.equal(page.gets.length, asked, 'nothing read while no one is signed in');
  await page.signIn();
  await page.wait(0);
  await page.wait(POLL_LATER_MS); // the job read, queued: the save read again
  await page.wait(POLL_LATER_MS);
  assert.deepEqual(metas(page).slice(-2), [zh['receipt.done'], zh['receipt.done']], 'followed once the user is back');
});

test('a failed save’s rows wait for the user only until its draft is back: then an older one waiting shows', async (t) => {
  const links = Array.from({ length: 12 }, (_, n) => `https://e.org/${n}`);
  const page = await home(t, {
    post: (_, n) => (n === 1 ? json(500, { error: { code: 'internal_error' } }) : json(202, RECEIPT)),
    statuses: [
      status(
        'failed',
        links.map((link, n) => item({ id: `i${n}`, title: link, status: 'failed', warnings: ['ITEM_FAILED'] })),
      ),
    ],
    jobs: [job({ state: 'succeeded', attempt: 1, error_code: null })],
  });
  await page.type('https://e.org/unsure');
  await page.enter(); // unknown: its retry waits for the user
  await page.type(links.join('\n'));
  await page.enter();
  await page.wait(0);
  assert.ok(!page.rows().some((row) => row.title === 'https://e.org/unsure'), 'twelve rows wait before it');
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.bar()?.value, links.join('\n'));
  assert.ok(
    page.rows().some((row) => row.title === 'https://e.org/unsure'),
    'put back: the older one shows',
  );
  assert.equal(page.rows().length, 12);
});

test('a failed save whose draft waits is kept however many saves come after it', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed()), status('completed', [item({ status: 'succeeded' })])],
    jobs: [job({ attempt: SPENT })],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  for (let n = 0; n < 12; n += 1) {
    await page.type(`https://e.org/${n}`);
    await page.enter();
    await page.wait(0);
  }
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.bar()?.value, LINKS, 'its draft is still there to put back');
});

test('a retry whose check of the session gets no answer is given up after five seconds: the retry is back', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job()],
    meWait: () => new Promise<void>(() => {}),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.equal(page.button(zh['error.retry']) === null, true);
  await page.wait(5000);
  assert.ok(page.button(zh['error.retry']), 'not asked: it can be asked again');
  assert.equal(page.retries(), 0);
});

test('a retry asked as its day ends is not sent once the check of the session answers after it', async (t) => {
  let answered: () => void = () => {};
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job()],
    meWait: () =>
      new Promise<void>((resolve) => {
        answered = resolve;
      }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await page.later(DAY_MS - 1000);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.later(2000);
  await act(async () => answered());
  await settle();
  assert.equal(page.retries(), 0, 'its day is over');
  await page.wait(0);
  assert.ok(page.button(zh['receipt.restore']));
});

test('a failed save whose job is done since it was read is read again before any remedy', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed()), status('completed', made())],
    jobs: [job({ state: 'succeeded', attempt: 4, error_code: null })], // retried elsewhere, and made
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  assert.deepEqual(metas(page), [FAILED, FAILED], 'no remedy: what was read is older than the job');
  await page.wait(POLL_LATER_MS);
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
});

test('a failed save whose job is no longer there can be put back, and its job is not asked again', async (t) => {
  const page = await home(t, { statuses: [status('failed', failed())], jobs: ['gone'] });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], FAILED]);
  await page.wait(60_000);
  assert.equal(page.jobGets.length, 1);
});

test('a failed save whose job was queued again as its hour ended is followed when the home page shows', async (t) => {
  const page = await home(t, {
    statuses: [
      status('processing', [item({ status: 'processing' })]),
      status('failed', failed()),
      status('processing', [item({ status: 'queued' })]),
      status('completed', made()),
    ],
    jobs: [job({ state: 'queued', error_code: null })],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await page.later(POLL_FOR_MS - 2000);
  await page.wait(1000); // failed, and its job queued again
  assert.equal(page.jobGets.length, 1);
  await page.wait(60_000);
  assert.equal(page.gets.length, 2, 'its hour is over');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'read again when the home page shows');
  await page.wait(1000);
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
});

test('a job that has made eleven attempts still has its retry, one more', async (t) => {
  const page = await home(t, { statuses: [status('failed', failed())], jobs: [job({ attempt: SPENT - 1 })] });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED]);
});

test('a put-back asked as the page is left puts nothing into a bar no longer there: its receipt still offers it', async (t) => {
  let answered: () => void = () => {};
  let hold = true;
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job({ attempt: SPENT })],
    meWait: () =>
      hold
        ? new Promise<void>((resolve) => {
            answered = resolve;
          })
        : Promise.resolve(),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  await act(async () => navigate('/settings'));
  await settle();
  hold = false;
  await act(async () => answered()); // still this session: but the home page is gone
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  assert.equal(page.bar()?.value, '');
  assert.ok(page.button(zh['receipt.restore']), 'its draft is not lost');
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.bar()?.value, LINKS);
});

test('a failed save retried after twelve more saves is kept while it runs again: failed again, its retry is there', async (t) => {
  const done = status('completed', [item({ status: 'succeeded' })]);
  const page = await home(t, {
    statuses: [
      status('failed', failed()),
      ...Array.from({ length: 12 }, () => done),
      status('processing', [item({ status: 'queued' })]), // the retried save
      done, // one more save
      status('failed', failed()), // the retried save fails again
    ],
    jobs: [job(), job({ attempt: 6 })],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  for (let n = 0; n < 12; n += 1) {
    await page.type(`https://e.org/${n}`);
    await page.enter();
    await page.wait(0);
  }
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0); // processing
  await page.type('https://e.org/more');
  await page.enter();
  await page.wait(0);
  await page.wait(1000); // the retried save read again: failed, and its job
  assert.equal(page.jobGets.length, 2);
  assert.ok(page.button(zh['error.retry']), 'still there to retry');
});

test('a retry refused for the session (403) reads nothing: the page catches up, the draft can come back', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job()],
    retried: () => json(403, { error: { code: 'csrf_failed' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  const asked = page.gets.length;
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(10_000);
  assert.equal(page.retries(), 1);
  assert.equal(page.gets.length, asked, 'not done: the save is not read');
  assert.equal(page.jobGets.length, 1);
  assert.equal(
    page.button(zh['error.retry']) === null,
    true,
    'the browser is another session now: not retried (ADR-037)',
  );
  assert.ok(page.button(zh['receipt.restore']));
});

test('a retry refused (403) whose error body never came whole has the session checked all the same', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job()],
    retried: () => new Response('<html>', { status: 403, headers: { 'Content-Type': 'text/html' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  const asked = page.gets.length;
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(10_000);
  assert.equal(page.retries(), 1);
  assert.equal(page.gets.length, asked, 'not done: the save is not read');
  assert.ok(page.button(zh['error.retry']) === null, 'the session checked again: not retried in it (ADR-037)');
  assert.ok(page.button(zh['receipt.restore']));
});

test('a retry refused for its CSRF token (403 csrf_failed) has the session checked once', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job()],
    retried: () => json(403, { error: { code: 'csrf_failed' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  const asked = page.checks();
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(10_000);
  assert.equal(page.retries(), 1);
  // before the retry is sent (inThisSession); after its 403, once, not once more for the retry (recheck); then the home
  // page's own check of the session it has now
  assert.equal(page.checks() - asked, 3);
  assert.ok(page.button(zh['receipt.restore']));
});

test('a retry queued (202) whose answer’s body did not come whole is followed at once, its job not read', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed()), status('completed', made())],
    jobs: [job(), 'fail'],
    retried: () => new Response('{"job_id": ', { status: 202, headers: { 'Content-Type': 'application/json' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  // still the answer retryJob has: not left retrying, its save to be read (ADR-086 T10, fix unit round 2 R2-F01)
  assert.deepEqual(
    [keptReceipts()[0]?.retrying, keptReceipts()[0]?.recheck],
    [false, 'save'],
    'answered 202: not left retrying',
  );
  await page.wait(0);
  assert.equal(page.retries(), 1);
  assert.deepEqual([page.jobGets.length, page.gets.length], [1, 2], 'the save read at once');
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
});

test('a retry answered 200 is not the answer retryJob has (202): the job is read, then the save', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed()), 'fail'], // the save cannot be read after it
    jobs: [job(), job({ attempt: 6 })],
    retried: () => json(200, { job_id: JOB, status_url: `/api/v1/jobs/${JOB}` }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.equal(page.retries(), 1);
  assert.deepEqual([page.jobGets.length, page.gets.length], [2, 2], 'the job, then the save (not answered)');
  assert.deepEqual(metas(page), [FAILED, FAILED], 'no remedy until the save is read');
});

test('a retry answered once the same user is signed in again and checked is followed at once', async (t) => {
  const me = lin();
  let answer: (response: Response) => void = () => {};
  const page = await home(t, {
    users: [me, me],
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(202, RECEIPT),
    statuses: [
      status('failed', failed()),
      status('processing', [item({ status: 'queued' })]),
      status('completed', made()),
    ],
    jobs: [job()],
    retried: () =>
      new Promise<Response>((resolve) => {
        answer = resolve;
      }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.type('https://e.org/ends');
  await page.enter(); // this ends the session
  await page.signIn();
  await page.wait(0); // the same user, checked
  await act(async () => answer(json(202, { job_id: JOB, status_url: `/api/v1/jobs/${JOB}` })));
  await settle();
  await page.wait(0);
  await page.wait(1000);
  assert.deepEqual(metas(page).slice(-2), [zh['receipt.done'], zh['receipt.done']]);
});

test('a failed save whose job could not be read in its hour is read again, an hour more, on the way back', async (t) => {
  const page = await home(t, {
    statuses: [
      status('failed', failed()),
      status('processing', [item({ status: 'queued' })]),
      status('completed', made()),
    ],
    jobs: ['fail', job({ state: 'queued', error_code: null })],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await page.later(POLL_FOR_MS); // the page held asleep past its hour
  await page.wait(POLL_LATER_MS);
  await page.wait(60_000);
  assert.equal(page.jobGets.length, 1, 'nothing read past the hour');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  assert.equal(page.jobGets.length, 2, 'read when the home page shows: queued again');
  await page.wait(POLL_LATER_MS);
  await page.wait(1000);
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
});

test('a retry answered 404 (its job no longer there) leaves putting the draft back, the job not read again', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job()],
    retried: () => json(404, { error: { code: 'not_found' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], FAILED]);
  await page.wait(60_000);
  assert.equal(page.jobGets.length, 1);
});

test('a put-back waits while another tab signs in or out, then checks the account: another’s gets nothing', async (t) => {
  const me = lin();
  let who = me;
  const page = await home(t, {
    users: [me],
    statuses: [status('failed', failed())],
    jobs: [job({ attempt: SPENT })],
    me: () => who,
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  let release: () => void = () => {};
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const names: string[] = [];
  Object.defineProperty(dom.window.navigator, 'locks', {
    configurable: true,
    value: {
      request: async (name: string, work: () => Promise<unknown>) => {
        names.push(name);
        await held; // another tab's sign-in holds the turn
        return work();
      },
    },
  });
  try {
    await act(async () => page.button(zh['receipt.restore'])?.click());
    await settle();
    assert.equal(page.checksOut(), 0, 'not asked while another tab signs in');
    who = lin(); // that tab signed in as someone else
    await act(async () => release());
    await settle();
    assert.ok(names.length > 0 && names.every((name) => name === 'techvault-session'), 'the sign-ins’ turn');
    assert.equal(page.bar()?.value ?? '', '', 'nothing of the first account comes back');
    assert.equal(page.section() === null, true);
  } finally {
    Reflect.deleteProperty(dom.window.navigator, 'locks');
  }
});

test('a retry refused (409) reads the job, and the save after it, even when the job failed again', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job(), job({ attempt: 6 })],
    retried: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.equal(page.jobGets.length, 2);
  assert.equal(page.gets.length, 2, 'the save read again too: its items as the job left them');
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED]);
  await page.wait(60_000);
  assert.deepEqual([page.jobGets.length, page.gets.length], [2, 2], 'each read once');
});

test('back on the home page past its hour, a read still to come goes on: an hour more', async (t) => {
  const processing = status('processing', [item({ status: 'processing' })]);
  const page = await home(t, {
    statuses: [processing, processing, status('completed', [item({ status: 'succeeded' })])],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await page.later(POLL_FOR_MS - 1500);
  await page.wait(0); // the read due: the next one thirty seconds on, after the hour
  assert.equal(page.gets.length, 2);
  await page.later(POLL_SLOW_MS - 1000); // past the hour, that read still to come
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  await page.wait(1000);
  assert.equal(page.gets.length, 3, 'it goes on');
  assert.deepEqual(metas(page), [zh['receipt.done']]);
});

test('a save completed after its job was queued again is not read again on the way back', async (t) => {
  const page = await home(t, {
    statuses: [
      status('failed', failed()),
      status('processing', [item({ status: 'queued' })]),
      status('completed', made()),
    ],
    jobs: [job({ state: 'queued', error_code: null })],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await page.wait(POLL_LATER_MS);
  await page.wait(1000);
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
  const asked = page.gets.length;
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  await page.wait(5000);
  assert.equal(page.gets.length, asked, 'done: nothing to follow');
});

test('a job read 404 once another tab signed in as someone else is no cleared job: the first account’s receipts go', async (t) => {
  const me = lin();
  let who = me;
  const page = await home(t, {
    users: [me],
    statuses: [status('failed', failed())],
    jobs: [job(), 'gone'], // the second read with the other account's cookie: not that workspace's job
    me: () => who,
    retried: () => new Promise<Response>(() => {}), // no answer
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  assert.equal(page.retries(), 1);
  who = lin(); // another tab signs in as someone else while the retry is out
  await page.wait(SAVE_WAIT_MS); // given up: the job read again
  await page.wait(0);
  assert.equal(page.jobGets.length, 2);
  assert.equal(page.section() === null, true, 'no remedy offered on another account’s answer: the receipts go');
  assert.equal(page.bar()?.value ?? '', '');
});

test('after a 409, a job read that fails is asked again, and the save is still read after it', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job(), 'fail', job({ attempt: 6 })],
    retried: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.deepEqual([page.jobGets.length, page.gets.length], [2, 1], 'the job read, not answered');
  await page.wait(POLL_LATER_MS);
  await page.wait(0);
  assert.deepEqual([page.jobGets.length, page.gets.length], [3, 2], 'the job, then the save');
});

test('after a 409, no remedy is offered while the save read after the job has not answered', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job(), job({ attempt: 6 })],
    retried: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  page.hang(true);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.deepEqual([page.jobGets.length, page.gets.length], [2, 2], 'the job read, the save read not answered');
  assert.deepEqual(metas(page), [FAILED, FAILED], 'the job alone decides nothing');
  assert.ok(page.button(zh['receipt.restore']) === null);
  page.hang(false);
  await page.wait(READ_WAIT_MS); // given up: the save read again three seconds on
  await page.wait(POLL_LATER_MS);
  assert.equal(page.gets.length, 3);
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED], 'the job and then the save read: a retry');
});

test('after a 409, the job and the save still to read past the hour are read on the way back', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job(), 'fail', job({ attempt: 6 })],
    retried: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.deepEqual([page.jobGets.length, page.gets.length], [2, 1], 'the job read, not answered');
  await page.later(POLL_FOR_MS);
  await page.wait(POLL_LATER_MS);
  assert.deepEqual([page.jobGets.length, page.gets.length], [2, 1], 'past the hour: not asked again here');
  assert.deepEqual(metas(page), [FAILED, FAILED], 'nor a remedy offered');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  await page.wait(0);
  assert.deepEqual([page.jobGets.length, page.gets.length], [3, 2], 'the job, then the save');
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED]);
});

test('after a 409, the job read but the save not answered past the hour: both read on the way back', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job(), job({ attempt: 6 })],
    retried: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  page.hang(true);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.deepEqual([page.jobGets.length, page.gets.length], [2, 2], 'the job read, the save read not answered');
  await page.later(POLL_FOR_MS);
  await page.wait(READ_WAIT_MS);
  await page.wait(POLL_LATER_MS);
  assert.deepEqual([page.jobGets.length, page.gets.length], [2, 2], 'past the hour: not asked again here');
  assert.deepEqual(metas(page), [FAILED, FAILED], 'nor a remedy offered on the job alone');
  page.hang(false);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  await page.wait(0);
  assert.deepEqual([page.jobGets.length, page.gets.length], [3, 3], 'the job, then the save');
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED]);
});

test('after a 409, back on the home page the job is read before the save, even one read as queued again', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job(), job({ state: 'queued', error_code: null }), 'fail', job({ attempt: SPENT })],
    retried: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  page.hang(true);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.deepEqual([page.jobGets.length, page.gets.length], [2, 2], 'the job queued, the save read not answered');
  await page.later(POLL_FOR_MS);
  await page.wait(READ_WAIT_MS);
  await page.wait(POLL_LATER_MS);
  assert.deepEqual([page.jobGets.length, page.gets.length], [2, 2]);
  page.hang(false);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  await page.wait(0);
  assert.deepEqual(
    [page.jobGets.length, page.gets.length],
    [3, 2],
    'the job first: its read not answered, the save waits',
  );
  assert.deepEqual(metas(page), [FAILED, FAILED], 'no remedy meanwhile');
  await page.wait(POLL_LATER_MS);
  await page.wait(0);
  assert.deepEqual([page.jobGets.length, page.gets.length], [4, 3], 'the job, then the save');
  assert.ok(page.button(zh['error.retry']) === null, 'its attempts spent meanwhile');
  assert.ok(page.button(zh['receipt.restore']));
});

test('after a 409, a save read still to come when the home page shows again waits for the job read afresh', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed()), 'fail', status('failed', failed())],
    jobs: [job(), job({ attempt: 6 }), job({ attempt: SPENT })],
    retried: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.deepEqual(
    [page.jobGets.length, page.gets.length],
    [2, 2],
    'the job read, the save read failed: read again soon',
  );
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  await page.wait(0);
  assert.deepEqual([page.jobGets.length, page.gets.length], [3, 3], 'the job read afresh, then the save');
  assert.ok(page.button(zh['error.retry']) === null, 'not on the attempts read before');
  assert.ok(page.button(zh['receipt.restore']));
  await page.wait(POLL_LATER_MS);
  assert.equal(page.gets.length, 3, 'the read that was to come is not made');
});

test('after a 409, a save read that was to come is not made while the job read afresh has not answered', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed()), 'fail', status('failed', failed())],
    jobs: [job(), job({ attempt: 6 }), 'hang', job({ attempt: SPENT })],
    retried: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.deepEqual(
    [page.jobGets.length, page.gets.length],
    [2, 2],
    'the job read, the save read failed: read again soon',
  );
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  assert.equal(page.jobGets.length, 3, 'the job read afresh, not answered');
  await page.wait(1000);
  assert.equal(page.gets.length, 2, 'the save read that was to come is not made');
  await page.wait(READ_WAIT_MS); // given up: the job asked again three seconds on, then the save
  await page.wait(POLL_LATER_MS);
  await page.wait(0);
  assert.deepEqual([page.jobGets.length, page.gets.length], [4, 3]);
  assert.ok(page.button(zh['error.retry']) === null, 'its attempts spent meanwhile');
  assert.ok(page.button(zh['receipt.restore']));
});

test('a retry queued (202), its save not read in its hour: back home, a job no longer there has the save read first', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed()), status('failed', failed()), status('completed', made())],
    jobs: [job(), 'gone'],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  page.hang(true);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.equal(page.retries(), 1);
  assert.deepEqual([page.jobGets.length, page.gets.length], [1, 2], 'queued: the save read, not answered');
  assert.deepEqual(metas(page), [FAILED, FAILED], 'no remedy on what was read before the retry');
  await page.later(POLL_FOR_MS);
  await page.wait(READ_WAIT_MS);
  await page.wait(POLL_LATER_MS);
  assert.equal(page.gets.length, 2);
  page.hang(false);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  await page.wait(0);
  await page.wait(0);
  assert.deepEqual([page.jobGets.length, page.gets.length], [2, 3], 'the job no longer there, then the save');
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']], 'made by the retry: nothing to put back');
});

test('after a 409, a job no longer there leaves the draft to put back, and the save is read after it', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job(), 'gone'],
    retried: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'the save read after the job');
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], FAILED]);
});

test('a save queued again elsewhere between its job read and its read: what was read of the job is not kept', async (t) => {
  const page = await home(t, {
    statuses: [
      status('failed', failed()),
      status('processing', [item({ status: 'queued' })]), // another page queued it again meanwhile
      status('failed', failed('ITEM_FAILED')), // that run made nothing: its items' own data
    ],
    jobs: [job(), job({ attempt: 4 }), job({ state: 'succeeded', attempt: 5, error_code: null })],
    retried: () => new Promise<Response>(() => {}), // no answer
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(SAVE_WAIT_MS); // given up: the job (failed), then the save (processing)
  await page.wait(0);
  await page.wait(1000); // failed again: its job read again (done)
  await page.wait(0);
  assert.equal(page.jobGets.length, 3);
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], FAILED], 'its job is done: no retry');
});

test('a retry answered 202 once another tab signed in as someone else reads the save once: then the receipts go', async (t) => {
  const me = lin();
  let who = me;
  let answer: (response: Response) => void = () => {};
  const page = await home(t, {
    users: [me],
    statuses: [status('failed', failed()), 'gone'], // read with the other account's cookie: not that workspace's
    jobs: [job()],
    me: () => who,
    retried: () =>
      new Promise<Response>((resolve) => {
        answer = resolve;
      }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  who = lin(); // another tab signs in as someone else while the retry is out
  await act(async () => answer(json(202, { job_id: JOB, status_url: `/api/v1/jobs/${JOB}` })));
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  assert.equal(page.section() === null, true, 'the first account’s receipts go');
  await page.wait(10_000);
  assert.equal(page.gets.length, 2, 'not read over and over');
});

test('after a 409, a job read failed but a save read with only its items’ own failures: the job is read again', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed()), status('failed', failed('ITEM_FAILED'))], // run again elsewhere, and done
    jobs: [job(), job({ attempt: 6 }), job({ state: 'succeeded', attempt: 7, error_code: null })],
    retried: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  await page.wait(0);
  assert.equal(page.jobGets.length, 3, 'the save does not say what the job said: the job read again');
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], FAILED], 'its job is done: the draft, not a retry');
});

test('a job read 404 whose session check gets no answer is read again in its hour', async (t) => {
  let checks = 0;
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: ['gone'],
    meWait: () => ((checks += 1) === 1 ? new Promise<void>(() => {}) : Promise.resolve()),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  assert.deepEqual(metas(page), [FAILED, FAILED], 'not known yet');
  await page.wait(5000); // the check given up
  await page.wait(POLL_LATER_MS);
  await page.wait(0);
  assert.equal(page.jobGets.length, 2);
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], FAILED]);
});

test('a failed job read with a save whose items all failed for their own data has no retry, the job not read yet', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed()), status('failed', failed('ITEM_FAILED'))],
    jobs: [job(), job({ attempt: 6 }), 'fail'], // the job read again gets no answer
    retried: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  await page.wait(0);
  assert.equal(page.jobGets.length, 3);
  assert.equal(
    page.button(zh['error.retry']) === null,
    true,
    'what was read of the job does not fit the save: no retry',
  );
});

// ---------------------------------------------------------------- an item whose page was not to be had (T006, ADR-053)

/** An article of a save, made: `b`'s resource is resource(2). */
const article = (id: 'a' | 'b', over: Partial<IngestionItem> = {}) =>
  item({
    id,
    status: 'succeeded',
    resource_id: resource(id === 'a' ? 1 : 2),
    resource_type: 'article',
    title: `https://e.org/${id}`,
    ...over,
  });
/** One whose page was not to be had: made, its link saved, its fetch blocked (ADR-050). */
const stuck = (id: 'a' | 'b') => article(id, { status: 'needs_action', warnings: ['FETCH_BLOCKED'] });
const ARTICLE = 'https://e.org/b 一篇';
const NEEDS = zh['state.processing.needs_action'];
const KEEP = zh['error.fetch.keep_link'];
const AGAIN = zh['error.retry'];
const subs = (page: Awaited<ReturnType<typeof home>>) => page.rows().map((row) => row.sub);

test('an item whose page was not to be had says so, and offers its link kept or its page fetched again', async (t) => {
  const page = await home(t, { statuses: [status('partial', [article('a'), stuck('b')])] });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0);
  assert.deepEqual(subs(page), [zh['receipt.saved_processing'], zh['receipt.fetch_blocked']]);
  assert.deepEqual(metas(page), [zh['receipt.done'], NEEDS + KEEP + AGAIN]);
  assert.equal(page.button(zh['receipt.restore']) === null, true, 'its link is saved: no draft to put back');
  await page.wait(60_000);
  assert.equal(page.gets.length, 1, 'ended: read no more');
  assert.equal(page.refreshes.length, 0);
});

test('in English, the item says its link is saved and its page cannot be read for now', async (t) => {
  const page = await home(t, { locale: 'en', statuses: [status('partial', [stuck('b')])] });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  assert.deepEqual(subs(page), [en['receipt.fetch_blocked']]);
  assert.deepEqual(metas(page), [
    en['state.processing.needs_action'] + en['error.fetch.keep_link'] + en['error.retry'],
  ]);
});

test('fetched again in the session that saved it: the save is read at once and followed to its end', async (t) => {
  const page = await home(t, {
    statuses: [
      status('partial', [article('a'), stuck('b')]),
      status('processing', [article('a'), article('b', { status: 'processing' })]),
      status('completed', [article('a'), article('b')]),
    ],
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0);
  const checks = page.checks();
  await act(async () => page.button(AGAIN)?.click());
  await settle();
  assert.equal(page.checks(), checks + 1, 'whose session it is, asked first');
  assert.deepEqual(page.refreshes, [{ resource: resource(2), body: { target: 'content' } }]);
  assert.equal(page.button(AGAIN) === null, true, 'asked: no retry until the save is read after the answer');
  assert.equal(page.button(KEEP) === null, true, 'nor its link kept meanwhile');
  await page.wait(0); // read again at once
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['state.processing.processing']]);
  await page.wait(1000);
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
  assert.equal(page.refreshes.length, 1);
});

test('a failed save’s job read 404 off the home page: not asked again there; back home its job is read afresh', async (t) => {
  // fix unit round 5 (owner's choice A): off the home page a job's 404 is not checked, nor its job asked again; the home
  // page reads a failed save's job not known yet when it shows again
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: ['gone', job()],
    jobHeld: (n) => (n === 1 ? jobOut : undefined),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job: held
  await act(async () => navigate('/settings'));
  await settle();
  const checks = page.checks();
  await act(async () => answerJob()); // 404, off the home page
  await settle();
  for (const step of [0, POLL_LATER_MS, POLL_LATER_MS]) {
    await page.wait(step);
    assert.equal(page.jobGets.length, 1, `not asked again off the home page (${step} ms on)`);
  }
  assert.equal(page.checks(), checks, 'no check of the session for it');
  await act(async () => navigate('/')); // back home: its job, not known yet, read afresh (failed for good)
  await settle();
  await page.wait(0);
  assert.equal(page.jobGets.length, 2);
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED]);
});

test('a retry queued while a read of the save asked for its page’s fetch is out: that read, begun before, does not end the recheck', async (t) => {
  // fix unit round 5 (owner's choice A, a read's reason): only a read of the save begun once the recheck is at its save
  // ends it (ADR-040: no remedy till the save is read after the retry); one begun before the retry's answer is not that
  const x = item({ id: 'x', status: 'failed', warnings: ['handler_error'], title: 'https://e.org/x' });
  let land = () => {};
  const out = new Promise<void>((resolve) => (land = resolve));
  const page = await home(t, {
    statuses: [
      status('failed', [x, stuck('b')]),
      status('failed', [x, stuck('b')]),
      status('processing', [{ ...x, status: 'processing', warnings: [] }, article('b', { status: 'processing' })]),
    ],
    jobs: [job()],
    held: (n) => (n === 2 ? out : undefined),
  });
  const again = () => [...(page.section()?.querySelectorAll('button') ?? [])].filter((b) => b.textContent === AGAIN);
  await page.type('https://e.org/x https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // the save (failed), then its job: its retry on x, the fetch again on b
  assert.equal(again().length, 2);
  await act(async () => again()[1]?.click()); // b's page fetched again: the save read at once, held
  await settle();
  await page.wait(0);
  assert.deepEqual([page.refreshes.length, page.gets.length], [1, 2]);
  await act(async () => again()[0]?.click()); // its job's retry: queued (202), its save read after the one out
  await settle();
  assert.equal(page.retries(), 1);
  assert.equal(keptReceipts()[0]?.recheck, 'save');
  await act(async () => land()); // the read begun before: failed, as before the retry
  await settle();
  assert.equal(keptReceipts()[0]?.recheck, 'save', 'not ended by a read begun before the retry');
  assert.equal(page.gets.length, 2);
  await page.wait(0); // the recheck's read
  assert.equal(page.gets.length, 3);
  assert.equal(keptReceipts()[0]?.recheck, null, 'ended by its own read');
  assert.equal(page.mostOut(), 1, 'one status read out at a time');
});

test('a retried save fetched again while its job is read afresh: that read takes nothing of the recheck, whose own read is made past its hour', async (t) => {
  // fix unit round 5 R5-F02: only the recheck's read of its save, after its job's, is the read made again; a read its
  // page's fetch asked for meanwhile follows it in its hour, and leaves that mark to the recheck's read
  const x = item({ id: 'x', status: 'failed', warnings: ['handler_error'], title: 'https://e.org/x' });
  const page = await home(t, {
    statuses: [
      status('failed', [x, stuck('b')]),
      'gone',
      status('failed', [x, stuck('b')]),
      status('processing', [{ ...x, status: 'processing', warnings: [] }, article('b', { status: 'processing' })]),
    ],
    jobs: [job(), 'fail', job({ state: 'running' })],
  });
  await page.type('https://e.org/x https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // the save (failed), then its job (its retry there)
  await act(async () => page.button(zh['error.retry'])?.click()); // its job's retry, the first such button: 202
  await settle();
  assert.deepEqual([page.retries(), page.refreshes.length], [1, 0]);
  await act(async () => navigate('/settings'));
  await settle();
  await page.wait(0); // its read: 404, off the home page
  await act(async () => navigate('/')); // checked: its job read afresh: no answer, asked again in three seconds
  await settle();
  assert.deepEqual([page.gets.length, page.jobGets.length], [2, 2]);
  await act(async () => page.button(AGAIN)?.click()); // its page fetched again (no retry of its job while rechecked)
  await settle();
  assert.deepEqual([page.retries(), page.refreshes.length], [1, 1]);
  await page.wait(0); // read at once: failed; its job read at once (running): the recheck's read after it, due
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 3]);
  await page.later(POLL_FOR_MS); // the computer sleeps before that read's turn
  await page.wait(0);
  assert.equal(page.gets.length, 4, 'the read made again, past its hour');
  assert.equal(keptReceipts()[0]?.recheck, null, 'the recheck ended');
  assert.equal(page.mostOut(), 1, 'one status read out at a time');
});

for (const [refused, code] of [
  [409, 'invalid_state'],
  [404, 'not_found'],
] as const) {
  test(`fetched again and refused (${refused}): the save is read again, and the item has no retry on this receipt`, async (t) => {
    const page = await home(t, {
      statuses: [status('partial', [stuck('b')])],
      refreshed: () => json(refused, { error: { code } }),
    });
    await page.type(ARTICLE);
    await page.enter();
    await page.wait(0);
    await act(async () => page.button(AGAIN)?.click());
    await settle();
    await page.wait(0);
    assert.equal(page.gets.length, 2, 'read again');
    assert.deepEqual(metas(page), [NEEDS + KEEP], 'nothing more to fetch: its link can still be kept');
    await page.wait(60_000);
    assert.equal(page.refreshes.length, 1);
  });
}

test('fetched again with no good answer (a server error, or none in time): the retry is back once the save is read', async (t) => {
  const page = await home(t, {
    statuses: [status('partial', [stuck('b')])],
    refreshed: (n) => (n === 1 ? json(503, { error: { code: 'unavailable' } }) : 'hang'),
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(AGAIN)?.click());
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  assert.deepEqual(metas(page), [NEEDS + KEEP + AGAIN]);
  await act(async () => page.button(AGAIN)?.click());
  await settle();
  await page.wait(SAVE_WAIT_MS - 1);
  assert.deepEqual([page.gets.length, metas(page)], [2, [NEEDS]], 'no answer yet: waiting');
  await page.wait(1); // given up
  await page.wait(0);
  assert.equal(page.gets.length, 3);
  assert.deepEqual(metas(page), [NEEDS + KEEP + AGAIN]);
  assert.equal(page.refreshes.length, 2);
});

test('fetched again and answered 403: nothing is read, and the browser is another session now, as for a retry', async (t) => {
  const page = await home(t, {
    statuses: [status('partial', [stuck('b')])],
    refreshed: () => json(403, { error: { code: 'csrf_failed' } }),
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  const checks = page.checks();
  await act(async () => page.button(AGAIN)?.click());
  await settle();
  await page.wait(10_000);
  assert.equal(page.refreshes.length, 1);
  assert.equal(page.gets.length, 2, 'not done: the save read again once the page has caught up (ADR-053 point 2)');
  // before it is sent (inThisSession); after its 403, once (recheck); then the home page's own check of its session
  assert.equal(page.checks() - checks, 3);
  assert.deepEqual(metas(page), [NEEDS + KEEP], 'saved in another session now: not fetched again (ADR-037)');
});

test('fetched again and refused (403) with a body that never came whole: whose session it is is asked all the same', async (t) => {
  const page = await home(t, {
    statuses: [status('partial', [stuck('b')])],
    refreshed: () => new Response('<html>', { status: 403, headers: { 'Content-Type': 'text/html' } }),
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  const checks = page.checks();
  await act(async () => page.button(AGAIN)?.click());
  await settle();
  await page.wait(10_000);
  assert.equal(page.refreshes.length, 1);
  assert.equal(page.gets.length, 2, 'not done: the save read again once the page has caught up (ADR-053 point 2)');
  // before it is sent (inThisSession); after its 403 (recheck: useApi asks nothing for this body); then the home
  // page's own check of its session
  assert.equal(page.checks() - checks, 3);
  assert.deepEqual(metas(page), [NEEDS + KEEP], 'the session checked again: not fetched again in it (ADR-037)');
});

test('a read begun before the answer, landing after it, does not give the retry back', async (t) => {
  let land = () => {};
  const going = [article('a', { status: 'processing' }), stuck('b')];
  const page = await home(t, {
    statuses: [
      status('processing', going),
      status('processing', going),
      status('processing', [article('a', { status: 'processing' }), article('b', { status: 'processing' })]),
    ],
    held: (n) =>
      n === 2
        ? new Promise<void>((resolve) => {
            land = resolve;
          })
        : undefined,
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0);
  await page.wait(POLL_FIRST_MS); // the next read begins, its answer held
  assert.equal(page.gets.length, 2);
  await act(async () => page.button(AGAIN)?.click());
  await settle();
  assert.equal(page.refreshes.length, 1);
  await act(async () => land());
  await settle();
  assert.equal(page.button(AGAIN) === null, true, 'read before the answer: not what the item is now');
  await page.wait(POLL_FIRST_MS);
  assert.equal(page.gets.length, 3);
  assert.deepEqual(metas(page), [zh['state.processing.processing'], zh['state.processing.processing']]);
});

/**
 * Counts the timers ingest.ts's pump has set that have neither run nor been cleared (each receipt's one timer):
 * setTimeout and clearTimeout as the test's clock has them, wrapped till `restore`.
 */
function pumpTimers() {
  const set = globalThis.setTimeout;
  const clear = globalThis.clearTimeout;
  const live = new Set<unknown>();
  const wrapped = (run: (...args: unknown[]) => void, ms?: number, ...args: unknown[]) => {
    const handle: unknown = set(
      (...given: unknown[]) => {
        live.delete(handle);
        run(...given);
      },
      ms,
      ...args,
    );
    if (new Error().stack?.split('\n')[2]?.includes('at pump ')) live.add(handle); // set by pump itself
    return handle;
  };
  globalThis.setTimeout = wrapped as unknown as typeof setTimeout;
  globalThis.clearTimeout = ((handle?: Parameters<typeof clearTimeout>[0]) => {
    live.delete(handle);
    clear(handle);
  }) as typeof clearTimeout;
  return {
    live: () => live.size,
    restore: () => {
      globalThis.setTimeout = set;
      globalThis.clearTimeout = clear;
    },
  };
}

test('a receipt has one timer at a time, whatever asks it to read', async (t) => {
  // fix round 4 R4-F03 (owner decision B): the timer a later read asks for replaces the one set before, none left
  let land = () => {};
  const going = [article('a', { status: 'processing' }), stuck('b')];
  const page = await home(t, {
    statuses: [status('processing', going), status('processing', going), 'fail', status('processing', going)],
    held: (n) => (n === 2 ? new Promise<void>((resolve) => (land = resolve)) : undefined),
  });
  const timers = pumpTimers();
  t.after(timers.restore);
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  assert.equal(timers.live(), 1, 'its first read');
  await page.wait(0); // answered: its next read in a second
  assert.equal(timers.live(), 1);
  await page.wait(POLL_FIRST_MS); // read again, its answer held
  assert.equal(timers.live(), 0, 'none while its read is out');
  await act(async () => page.button(AGAIN)?.click()); // fetched again: the read it asks for waits for that one
  await settle();
  assert.equal(timers.live(), 0);
  await act(async () => land()); // answered: the read asked for at once, its next in a second asked too
  await settle();
  assert.equal(timers.live(), 1, 'one, for the earlier');
  await page.wait(0); // read: 503, read again in a second
  assert.equal(timers.live(), 1);
  await page.wait(POLL_FIRST_MS);
  assert.equal(page.gets.length, 4);
  assert.equal(timers.live(), 1);
});

for (const ends of ['answered', 'failed', 'given up'] as const) {
  test(`fetched again while a read of the save is out (${ends}): no read beside it; the one asked made once it ends`, async (t) => {
    // owner decision B (one read under way for a receipt at a time): the read the answer asks for waits for the read
    // under way, however that one ends, and is made at once then
    let land = () => {};
    const going = [article('a', { status: 'processing' }), stuck('b')];
    const page = await home(t, {
      statuses: [
        status('processing', going),
        ends === 'failed' ? 'fail' : status('processing', going),
        status('processing', [article('a', { status: 'processing' }), article('b', { status: 'processing' })]),
      ],
      held: (n) => (n === 2 && ends !== 'given up' ? new Promise<void>((resolve) => (land = resolve)) : undefined),
    });
    await page.type('https://e.org/a https://e.org/b 两篇');
    await page.enter();
    await page.wait(0);
    page.hang(ends === 'given up');
    await page.wait(POLL_FIRST_MS); // the next read begins, its answer held
    assert.equal(page.gets.length, 2);
    await act(async () => page.button(AGAIN)?.click());
    await settle();
    assert.equal(page.refreshes.length, 1);
    await page.wait(0);
    assert.equal(page.gets.length, 2, 'no read beside the one under way');
    page.hang(false);
    if (ends === 'given up') await page.wait(READ_WAIT_MS - 1);
    assert.equal(page.gets.length, 2, 'nor while it is out');
    if (ends === 'given up') await page.wait(1);
    else {
      await act(async () => land());
      await settle();
    }
    assert.equal(page.gets.length, 2);
    await page.wait(0);
    assert.equal(page.gets.length, 3, 'the read asked made at once, that one ended');
    assert.deepEqual(metas(page), [zh['state.processing.processing'], zh['state.processing.processing']]);
  });
}

test('fetched again late in its hour: the save is followed an hour from the answer, each second at first', async (t) => {
  const page = await home(t, {
    statuses: [status('partial', [stuck('b')]), status('processing', [article('b', { status: 'processing' })])],
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  await page.later(POLL_FOR_MS - 1000); // a second of its hour left
  await act(async () => page.button(AGAIN)?.click());
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  for (let n = 0; n < 10; n += 1) await page.wait(POLL_FIRST_MS);
  assert.equal(page.gets.length, 12, 'each second, its hour begun again');
});

test('fetched again while a read is out, the session ending before that read answers: back as the same user, the save is read', async (t) => {
  // fix round 4 R4-F01: the read the answer asks for waits for the read under way; the session ends meanwhile, and
  // that read (begun before the answer) says the save ended. The read owed is made once the same user is back
  const me = lin();
  let land = () => {};
  const page = await home(t, {
    users: [me, me],
    post: (sent) =>
      sent.body.input_text === 'https://e.org/ends'
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(202, RECEIPT),
    statuses: [
      status('processing', [article('a', { status: 'processing' }), stuck('b')]),
      status('partial', [article('a'), stuck('b')]),
      status('processing', [article('a'), article('b', { status: 'processing' })]),
    ],
    held: (n) => (n === 2 ? new Promise<void>((resolve) => (land = resolve)) : undefined),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0);
  await page.wait(POLL_FIRST_MS); // the next read begins, its answer held
  await act(async () => page.button(AGAIN)?.click()); // fetched again: the read it asks for waits for that one
  await settle();
  await page.wait(0);
  assert.deepEqual([page.refreshes.length, page.gets.length], [1, 2]);
  await page.type('https://e.org/ends');
  await page.enter(); // the session ends meanwhile
  await act(async () => land()); // the read begun before the answer: the save ended (partial)
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'nothing read while no one is signed in');
  await page.signIn(); // the same user again
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'the read owed made');
  assert.equal(page.button(AGAIN) === null, true, 'its page being fetched again');
  await page.wait(POLL_FIRST_MS);
  assert.equal(page.gets.length, 4, 'followed');
});

test('signed in again as the same user, an item of the earlier session is not fetched again; its link can be kept', async (t) => {
  const me = lin();
  const page = await home(t, { users: [me, me], statuses: [status('partial', [stuck('b')])] });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  const original = globalThis.fetch;
  let ended = false;
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.endsWith('/auth/me') && !ended
      ? ((ended = true), json(401, { error: { code: 'not_authenticated' } }))
      : original(url, init)) as typeof fetch;
  await act(async () => page.button(AGAIN)?.click()); // the session has ended meanwhile
  await settle();
  assert.equal(page.bar() === null, true, 'signed out');
  await page.signIn();
  await page.wait(0);
  assert.equal(page.refreshes.length, 0);
  assert.deepEqual(metas(page), [NEEDS + KEEP], 'saved in an earlier session: not fetched again in this one');
});

test('its link kept: nothing is sent, and the item shows saved and done, read again or not', async (t) => {
  const page = await home(t, {
    statuses: [status('partial', [stuck('a'), stuck('b')])],
    refreshed: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0);
  const [keepA] = [...(page.section()?.querySelectorAll('button') ?? [])].filter((b) => b.textContent === KEEP);
  const before = page.requests();
  await act(async () => keepA?.click());
  await settle();
  await page.wait(0);
  assert.equal(page.requests(), before, 'nothing sent, nor asked');
  assert.deepEqual(subs(page), [zh['receipt.saved'], zh['receipt.fetch_blocked']]);
  assert.deepEqual(metas(page), [zh['receipt.done'], NEEDS + KEEP + AGAIN]);
  await act(async () => page.button(AGAIN)?.click()); // the other item, fetched again: the save is read again
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  assert.deepEqual(metas(page), [zh['receipt.done'], NEEDS + KEEP], 'still kept as its link');
  assert.deepEqual(
    page.refreshes.map((r) => r.resource),
    [resource(2)],
  );
});

test('a save whose only items not made are pages not to be had does not wait: the twelve after it push it out', async (t) => {
  const page = await home(t, {
    statuses: [status('partial', [stuck('b')]), status('completed', [item({ status: 'succeeded' })])],
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  for (let n = 0; n < RECEIPTS_KEPT; n += 1) {
    await page.type(`https://e.org/${n}`);
    await page.enter();
    await page.wait(0);
  }
  assert.equal(page.rows().length, RECEIPTS_KEPT);
  assert.equal(page.button(KEEP) === null, true, 'pushed out');
  assert.equal(receiptsKept(), RECEIPTS_KEPT, 'and not kept out of sight either');
});

test('a save with a failed item too: its draft back on the failed one, the blocked one with its own remedies', async (t) => {
  const own = item({ id: 'x', status: 'failed', warnings: ['ITEM_FAILED'], title: 'https://e.org/x' });
  const page = await home(t, { statuses: [status('partial', [own, stuck('b')])] });
  await page.type('https://e.org/x https://e.org/b 两篇');
  await page.enter();
  await page.wait(0);
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], NEEDS + KEEP + AGAIN]);
});

// ADR-053's times, written out rather than taken from the implementation
const SECOND = 1000;
const MINUTE = 60 * SECOND;
const HOUR = 60 * MINUTE;

test('a save is followed an hour: each second for ten seconds, every three for ten minutes, then every thirty', async (t) => {
  const page = await home(t, { statuses: [status('processing', [item({ status: 'processing' })])] });
  await page.type(ARTICLE);
  await page.enter();
  const saved = Date.now();
  await page.wait(0);
  for (let n = 0; n < 10; n += 1) await page.wait(SECOND);
  assert.equal(page.gets.length, 11, 'each second for ten seconds');
  await page.wait(3 * SECOND);
  assert.equal(page.gets.length, 12, 'then every three');
  await page.later(saved + 10 * MINUTE - 5 * SECOND - Date.now()); // five seconds short of ten minutes: the read due
  await page.wait(0);
  assert.equal(page.gets.length, 13);
  await page.wait(3 * SECOND);
  assert.equal(page.gets.length, 14, 'every three till ten minutes');
  await page.later(saved + 10 * MINUTE + SECOND - Date.now()); // past ten minutes: the read due, the next thirty on
  await page.wait(0);
  assert.equal(page.gets.length, 15);
  await page.wait(30 * SECOND - 1);
  assert.equal(page.gets.length, 15);
  await page.wait(1);
  assert.equal(page.gets.length, 16, 'every thirty');
  await page.later(saved + HOUR - MINUTE - Date.now()); // a minute of its hour left: the read due now
  await page.wait(0);
  assert.equal(page.gets.length, 17, 'still followed in its last minute');
  await page.later(saved + HOUR + SECOND - Date.now()); // its hour over
  await page.wait(30 * SECOND);
  assert.equal(page.gets.length, 17, 'its hour over: read no more');
});

test('fetched again, the save read after the answer met an ended session: the same user back, it is followed', async (t) => {
  const me = lin();
  const page = await home(t, {
    users: [me, me],
    statuses: [
      status('partial', [stuck('b')]),
      status('processing', [article('b', { status: 'processing' })]),
      status('completed', [article('b')]),
    ],
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  const original = globalThis.fetch;
  let ended = false;
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.includes('/ingestions/') && !ended
      ? ((ended = true), json(401, { error: { code: 'not_authenticated' } }))
      : original(url, init)) as typeof fetch;
  await act(async () => page.button(AGAIN)?.click());
  await settle();
  assert.equal(page.refreshes.length, 1);
  await page.wait(0); // the save read after the answer: the session has ended
  assert.equal(page.bar() === null, true, 'signed out');
  await page.signIn();
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'read once the same user is back, though last read as partial');
  assert.deepEqual(metas(page), [zh['state.processing.processing']]);
  await page.wait(POLL_FIRST_MS);
  assert.deepEqual(metas(page), [zh['receipt.done']]);
});

test('fetched again, its save not read in its hour: back on the home page, it is read and followed', async (t) => {
  const page = await home(t, {
    statuses: [status('partial', [stuck('b')]), status('completed', [article('b')])],
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(AGAIN)?.click());
  await settle();
  assert.equal(page.refreshes.length, 1);
  await page.later(POLL_FOR_MS); // the page held asleep before the save was read after the answer
  await page.wait(0);
  assert.equal(page.gets.length, 1, 'past its hour: not read');
  assert.deepEqual(metas(page), [NEEDS], 'asked and not read since: no remedy meanwhile');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'read when the home page shows');
  assert.deepEqual(metas(page), [zh['receipt.done']]);
});

test('its link kept, the item shows saved and done whatever later reads say of it (fetched again elsewhere)', async (t) => {
  const page = await home(t, {
    statuses: [
      status('partial', [stuck('a'), stuck('b')]),
      status('processing', [article('a', { status: 'processing' }), article('b', { status: 'processing' })]),
      status('completed', [article('a'), article('b')]),
    ],
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0);
  const [keepA] = [...(page.section()?.querySelectorAll('button') ?? [])].filter((b) => b.textContent === KEEP);
  await act(async () => keepA?.click());
  await settle();
  await act(async () => page.button(AGAIN)?.click()); // the other item, fetched again: the save is read again
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  assert.equal(subs(page)[0], zh['receipt.saved'], 'shown processing by the server: still kept as its link');
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['state.processing.processing']]);
  await page.wait(POLL_FIRST_MS);
  assert.equal(page.gets.length, 3);
  assert.deepEqual(subs(page), [zh['receipt.saved'], zh['receipt.saved_processing']]);
  assert.deepEqual(metas(page), [zh['receipt.done'], zh['receipt.done']]);
});

test('back on the home page within its hour, a save in progress is followed an hour from then, each second at first', async (t) => {
  const page = await home(t, { statuses: [status('processing', [item({ status: 'processing' })])] });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  await page.later(HOUR - MINUTE); // a minute of its hour left
  await page.wait(0); // the read due: the next thirty seconds on
  const before = page.gets.length;
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, before + 1, 'read at once');
  for (let n = 0; n < 10; n += 1) await page.wait(SECOND);
  assert.equal(page.gets.length, before + 11, 'each second, its hour begun again');
  await page.later(HOUR - 2 * MINUTE); // past the hour it had, within the new one
  await page.wait(0);
  assert.equal(page.gets.length, before + 12, 'still followed');
});

test('fetched again and answered 401: once the same user is back, the save is read again', async (t) => {
  const me = lin();
  const page = await home(t, {
    users: [me, me],
    statuses: [status('partial', [stuck('b')]), status('completed', [article('b')])],
    refreshed: () => json(401, { error: { code: 'not_authenticated' } }),
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(AGAIN)?.click());
  await settle();
  assert.equal(page.refreshes.length, 1);
  assert.equal(page.bar() === null, true, 'signed out');
  await page.signIn();
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'read again once the same user is back (fetched elsewhere meanwhile)');
  assert.deepEqual(metas(page), [zh['receipt.done']]);
});

test('fetched again while the session is checked, a new save does not push its receipt out: the fetch is asked', async (t) => {
  let release = () => {};
  let holding = false;
  const page = await home(t, {
    statuses: [status('partial', [stuck('b')]), status('completed', [item({ status: 'succeeded' })])],
    meWait: () =>
      holding
        ? new Promise<void>((resolve) => {
            release = resolve;
          })
        : Promise.resolve(),
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  for (let n = 1; n < RECEIPTS_KEPT; n += 1) {
    await page.type(`https://e.org/${n}`);
    await page.enter();
    await page.wait(0);
  }
  assert.ok(page.button(AGAIN), 'the twelfth receipt, still in view');
  holding = true;
  await act(async () => page.button(AGAIN)?.click()); // whose session it is, asked: not answered yet
  await settle();
  await page.type('https://e.org/last');
  await page.enter();
  await page.wait(0);
  holding = false;
  await act(async () => release());
  await settle();
  assert.equal(page.refreshes.length, 1, 'the fetch asked for is asked');
  assert.equal(receiptsKept(), RECEIPTS_KEPT + 1, 'its receipt kept while it is asked');
  await page.wait(0);
  assert.equal(receiptsKept(), RECEIPTS_KEPT, 'read since: its receipt goes, the latest twelve left');
});

test('a save of more items than rows: its item whose page was not to be had is among the twelve, with its remedies', async (t) => {
  const stored = Array.from({ length: RECEIPTS_KEPT }, (_, n) =>
    item({ id: `i${n}`, title: `https://e.org/${n}`, status: 'succeeded' }),
  );
  const page = await home(t, { statuses: [status('partial', [...stored, stuck('b')])] });
  await page.type([...stored.map((i) => i.title), 'https://e.org/b'].join(' '));
  await page.enter();
  await page.wait(0);
  assert.equal(page.rows().length, RECEIPTS_KEPT);
  assert.equal(page.rows().at(-1)?.meta, NEEDS + KEEP + AGAIN, 'shown, in its place after the items made');
  assert.equal(page.rows().at(-2)?.title, 'https://e.org/10', 'the last item made gives it its place');
});

test('a receipt kept while in progress goes once it is read with only pages not to be had, past the latest twelve', async (t) => {
  const page = await home(t, {
    post: (_, n) =>
      json(202, n === 1 ? RECEIPT : { ...RECEIPT, ingestion_id: save(n), status_url: `/api/v1/ingestions/${save(n)}` }),
    statuses: [
      status('processing', [article('b', { status: 'processing' })]),
      ...Array.from({ length: RECEIPTS_KEPT }, (_, n) => ({
        ...status('completed', [item({ status: 'succeeded' })]),
        id: save(n + 2),
      })),
      status('partial', [stuck('b')]),
    ],
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  for (let n = 0; n < RECEIPTS_KEPT; n += 1) {
    await page.type(`https://e.org/${n}`);
    await page.enter();
    await page.wait(0);
  }
  assert.equal(receiptsKept(), RECEIPTS_KEPT + 1, 'in progress: kept');
  await page.wait(SECOND);
  assert.equal(page.gets.length, RECEIPTS_KEPT + 2);
  assert.equal(receiptsKept(), RECEIPTS_KEPT, 'read with only pages not to be had: it goes');
});

test('fetched again and refused (403), the check of the session unanswered: the page still in it reads the save', async (t) => {
  const page = await home(t, {
    statuses: [status('partial', [stuck('b')])],
    refreshed: () => new Response('<html>', { status: 403, headers: { 'Content-Type': 'text/html' } }),
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  const original = globalThis.fetch;
  let asked = 0;
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.endsWith('/auth/me') && (asked += 1) === 2
      ? json(503, { error: { code: 'unavailable' } })
      : original(url, init)) as typeof fetch;
  await act(async () => page.button(AGAIN)?.click()); // asked before it is sent, then after its 403: no answer
  await settle();
  await page.wait(0);
  assert.equal(page.refreshes.length, 1);
  assert.equal(asked, 2);
  assert.equal(page.gets.length, 2, 'still this session: the save read at once');
  assert.deepEqual(metas(page), [NEEDS + KEEP + AGAIN], 'read since: its remedies back');
});

test('a draft put back from a receipt past the latest twelve is offered again after another page, other saves read', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed()), status('processing', [item({ status: 'processing' })])],
    jobs: [job({ attempt: SPENT })],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  for (let n = 0; n < RECEIPTS_KEPT; n += 1) {
    await page.type(`https://e.org/${n}`);
    await page.enter();
    await page.wait(0);
  }
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.bar()?.value, LINKS);
  await page.wait(SECOND); // the later saves read again, still in progress
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.bar()?.value, LINKS, 'its receipt offers its draft again (ADR-037)');
});

test('fetched again, its answer (401) coming once the same user is back: the save is read then', async (t) => {
  const me = lin();
  let answer: (response: Response) => void = () => {};
  const page = await home(t, {
    users: [me, me],
    post: (_, n) => (n === 2 ? json(401, { error: { code: 'not_authenticated' } }) : json(202, RECEIPT)),
    statuses: [status('partial', [stuck('b')]), status('completed', [article('b')])],
    refreshed: () =>
      new Promise<Response>((resolve) => {
        answer = resolve;
      }),
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(AGAIN)?.click());
  await settle();
  assert.equal(page.refreshes.length, 1, 'asked, not answered yet');
  await page.type('https://e.org/other');
  await page.enter(); // its answer ends the session
  assert.equal(page.bar() === null, true, 'signed out');
  await page.signIn();
  await page.wait(0);
  assert.equal(page.gets.length, 1, 'the fetch not answered: not read yet');
  await act(async () => answer(json(401, { error: { code: 'not_authenticated' } })));
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'answered once the same user is back: read then');
  assert.equal(metas(page).at(-1), zh['receipt.done']);
});

test('fetched again past its hour and refused (403), the check of the session unanswered: the save is read at once', async (t) => {
  const page = await home(t, {
    statuses: [status('partial', [stuck('b')])],
    refreshed: () => new Response('<html>', { status: 403, headers: { 'Content-Type': 'text/html' } }),
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  await page.later(HOUR + MINUTE); // its hour over
  const original = globalThis.fetch;
  let asked = 0;
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.endsWith('/auth/me') && (asked += 1) === 2
      ? json(503, { error: { code: 'unavailable' } })
      : original(url, init)) as typeof fetch;
  await act(async () => page.button(AGAIN)?.click());
  await settle();
  await page.wait(0);
  assert.equal(page.refreshes.length, 1);
  assert.equal(page.gets.length, 2, 'read at once, an hour from the answer');
  assert.deepEqual(metas(page), [NEEDS + KEEP + AGAIN]);
});

test('a receipt with a failed item, its blocked one fetched again and its draft put back past the twelve: a read keeps it', async (t) => {
  let answer: (response: Response) => void = () => {};
  const own = item({ id: 'x', status: 'failed', warnings: ['ITEM_FAILED'], title: 'https://e.org/x' });
  const mixed = status('partial', [own, stuck('b')]);
  const page = await home(t, {
    post: (_, n) =>
      json(202, n === 1 ? RECEIPT : { ...RECEIPT, ingestion_id: save(n), status_url: `/api/v1/ingestions/${save(n)}` }),
    statuses: [
      mixed,
      ...Array.from({ length: RECEIPTS_KEPT }, (_, n) => ({
        ...status('completed', [item({ status: 'succeeded' })]),
        id: save(n + 2),
      })),
      mixed,
    ],
    refreshed: () =>
      new Promise<Response>((resolve) => {
        answer = resolve;
      }),
  });
  const draft = 'https://e.org/x https://e.org/b 两篇';
  await page.type(draft);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(AGAIN)?.click()); // asked, not answered yet: its receipt waits
  await settle();
  for (let n = 0; n < RECEIPTS_KEPT; n += 1) {
    await page.type(`https://e.org/${n}`);
    await page.enter();
    await page.wait(0);
  }
  assert.equal(receiptsKept(), RECEIPTS_KEPT + 1, 'the fetch asked: kept');
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.bar()?.value, draft);
  await act(async () => answer(json(202, { job_id: FETCH_JOB, status_url: `/api/v1/jobs/${FETCH_JOB}` })));
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, RECEIPTS_KEPT + 2, 'read after the answer');
  assert.equal(receiptsKept(), RECEIPTS_KEPT + 1, 'its draft in the bar: kept');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.bar()?.value, draft, 'its receipt offers its draft again (ADR-037)');
});

test('fetched again and refused for its token (403 csrf_failed), that check unanswered: the save read, no second check', async (t) => {
  const page = await home(t, {
    statuses: [status('partial', [stuck('b')])],
    refreshed: () => json(403, { error: { code: 'csrf_failed' } }),
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  const original = globalThis.fetch;
  let asked = 0;
  globalThis.fetch = (async (url: string, init?: RequestInit) =>
    url.endsWith('/auth/me') && (asked += 1) > 1
      ? json(503, { error: { code: 'unavailable' } })
      : original(url, init)) as typeof fetch;
  await act(async () => page.button(AGAIN)?.click()); // asked before it is sent, then once for its token: no answer
  await settle();
  await page.wait(0);
  assert.equal(page.refreshes.length, 1);
  assert.equal(asked, 2, 'whose session it is, asked once after the 403');
  assert.equal(page.gets.length, 2, 'still this session: the save read at once');
  assert.deepEqual(metas(page), [NEEDS + KEEP + AGAIN], 'read since: its remedies back');
});

test('fetched again and refused (403), another item still read meanwhile: its remedies wait for the check, then a read', async (t) => {
  const items = [stuck('a'), article('b', { status: 'processing' })];
  const page = await home(t, {
    statuses: [status('processing', items)],
    refreshed: () => new Response('<html>', { status: 403, headers: { 'Content-Type': 'text/html' } }),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0);
  const original = globalThis.fetch;
  let asked = 0;
  let release = () => {};
  t.after(() => release()); // the check let go whatever the test found: the turns after it are not held
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (url.endsWith('/auth/me') && (asked += 1) === 2) {
      await new Promise<void>((resolve) => {
        release = resolve;
      });
      return json(503, { error: { code: 'unavailable' } });
    }
    return original(url, init);
  }) as typeof fetch;
  await act(async () => page.button(AGAIN)?.click()); // asked before it is sent, then after its 403: not answered yet
  await settle();
  assert.equal(page.refreshes.length, 1);
  await page.wait(SECOND); // the save, still in progress, read on its way
  assert.equal(page.gets.length, 2);
  assert.equal(metas(page)[0], NEEDS, 'whose session it is, still asked: no remedies yet');
  await act(async () => release());
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 3, 'read once the check is over');
  assert.equal(metas(page)[0], NEEDS + KEEP + AGAIN, 'read since: its remedies back');
});

test('fetched again on the twelfth receipt, pushed out while the session is checked, the check unanswered: it goes', async (t) => {
  let holding = false;
  const page = await home(t, {
    statuses: [status('partial', [stuck('b')]), status('completed', [item({ status: 'succeeded' })])],
    meWait: () => (holding ? new Promise<void>(() => {}) : Promise.resolve()),
  });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  for (let n = 1; n < RECEIPTS_KEPT; n += 1) {
    await page.type(`https://e.org/${n}`);
    await page.enter();
    await page.wait(0);
  }
  holding = true;
  await act(async () => page.button(AGAIN)?.click()); // whose session it is, asked: never answered
  await settle();
  await page.type('https://e.org/last');
  await page.enter();
  await page.wait(0);
  assert.equal(receiptsKept(), RECEIPTS_KEPT + 1, 'its receipt kept while it is asked');
  await page.wait(CHECK_AGAIN_MS); // the check given up: nothing sent
  holding = false;
  assert.equal(page.refreshes.length, 0, 'not asked');
  assert.equal(receiptsKept(), RECEIPTS_KEPT, 'waiting no more: it goes, the latest twelve left');
});

test('fetched again elsewhere while the session is checked: nothing sent, the item followed, its retry back if blocked again', async (t) => {
  let release = () => {};
  let holding = false;
  const page = await home(t, {
    statuses: [
      status('processing', [stuck('a'), article('b', { status: 'processing' })]),
      status('processing', [article('a', { status: 'processing' }), article('b', { status: 'processing' })]),
      status('partial', [stuck('a'), article('b')]),
    ],
    meWait: () =>
      holding
        ? new Promise<void>((resolve) => {
            release = resolve;
          })
        : Promise.resolve(),
  });
  t.after(() => release()); // the check let go whatever the test found: the turns after it are not held
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0);
  holding = true;
  await act(async () => page.button(AGAIN)?.click()); // whose session it is, asked: not answered yet
  await settle();
  await page.wait(SECOND); // read meanwhile: its page being fetched again (a retry elsewhere)
  assert.equal(page.gets.length, 2);
  holding = false;
  await act(async () => release());
  await settle();
  await page.wait(0);
  assert.equal(page.refreshes.length, 0, 'not asked: its fetch already under way');
  await page.wait(SECOND); // followed: blocked again
  assert.equal(page.gets.length, 3);
  assert.equal(metas(page)[0], NEEDS + KEEP + AGAIN, 'its retry back');
});

test('a failed save whose job cannot be read: asked every three seconds, every thirty past ten minutes, not past its hour', async (t) => {
  const page = await home(t, { statuses: [status('failed', failed())], jobs: ['fail'] });
  await page.type(LINKS);
  await page.enter();
  const saved = Date.now();
  await page.wait(0);
  assert.equal(page.jobGets.length, 1);
  await page.wait(3 * SECOND);
  assert.equal(page.jobGets.length, 2, 'every three');
  await page.later(saved + 10 * MINUTE - 5 * SECOND - Date.now()); // five seconds short of ten minutes: the read due
  await page.wait(0);
  assert.equal(page.jobGets.length, 3);
  await page.wait(3 * SECOND);
  assert.equal(page.jobGets.length, 4, 'every three till ten minutes');
  await page.later(saved + 10 * MINUTE + SECOND - Date.now()); // past ten minutes: the read due, the next thirty on
  await page.wait(0);
  assert.equal(page.jobGets.length, 5);
  await page.wait(30 * SECOND - 1);
  assert.equal(page.jobGets.length, 5);
  await page.wait(1);
  assert.equal(page.jobGets.length, 6, 'every thirty');
  await page.later(saved + HOUR + SECOND - Date.now()); // its hour over
  await page.wait(30 * SECOND);
  assert.equal(page.jobGets.length, 6, 'its hour over: read no more');
});

test('back from the browser’s back-forward cache past its hour: the session checked, the save read at once, an hour on', async (t) => {
  const page = await home(t, { statuses: [status('processing', [article('b', { status: 'processing' })])] });
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  assert.equal(page.gets.length, 1);
  await page.later(HOUR + MINUTE); // the page kept asleep, no timer run
  await page.wait(SECOND); // its read due long ago: past its hour, not read
  assert.equal(page.gets.length, 1);
  const checks = page.checks();
  const shown = (persisted: boolean) =>
    act(async () => {
      dom.window.dispatchEvent(new dom.window.PageTransitionEvent('pageshow', { persisted }));
    });
  await shown(false); // a page loaded anew: the home page's own check does that
  await settle();
  assert.equal(page.checks(), checks);
  await shown(true);
  await settle();
  await page.wait(0);
  assert.equal(page.checks(), checks + 1, 'whose session it is, asked again');
  assert.equal(page.gets.length, 2, 'read at once');
  await page.wait(SECOND);
  assert.equal(page.gets.length, 3, 'each second at first, an hour from now');
});

test('read twice while the session is checked, its fetch begun and then blocked again: that click spent, a later one asks', async (t) => {
  let release = () => {};
  let holding = false;
  const page = await home(t, {
    statuses: [
      status('processing', [stuck('a'), article('b', { status: 'processing' })]),
      status('processing', [article('a', { status: 'processing' }), article('b', { status: 'processing' })]),
      status('processing', [stuck('a'), article('b', { status: 'processing' })]),
    ],
    meWait: () =>
      holding
        ? new Promise<void>((resolve) => {
            release = resolve;
          })
        : Promise.resolve(),
  });
  t.after(() => release()); // the check let go whatever the test found: the turns after it are not held
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0);
  holding = true;
  await act(async () => page.button(AGAIN)?.click()); // whose session it is, asked: not answered yet
  await settle();
  await page.wait(SECOND); // its page being fetched again (a retry elsewhere)
  await page.wait(SECOND); // and blocked again, the check still asked
  assert.equal(page.gets.length, 3);
  assert.equal(metas(page)[0], NEEDS + KEEP + AGAIN, 'the user decides again');
  await act(async () => page.button(AGAIN)?.click()); // asked again by hand: its check after the first one's
  await settle();
  holding = false;
  await act(async () => release());
  await settle();
  await page.wait(0);
  assert.equal(page.refreshes.length, 1, 'the earlier click spent: only the later one asks');
});

test('into the back-forward cache: receipts and bar out of sight; back under another workspace, none of it shows', async (t) => {
  const first = lin();
  let other = false;
  let release = () => {};
  let holding = false;
  const page = await home(t, {
    users: [first],
    statuses: [status('processing', [article('b', { status: 'processing' })])],
    me: () => (other ? { ...first, id: 'u-other', workspace_id: 'w-other' } : first),
    meWait: () =>
      holding
        ? new Promise<void>((resolve) => {
            release = resolve;
          })
        : Promise.resolve(),
  });
  t.after(() => release());
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  await page.type('还没存的话');
  assert.equal(page.rows().length, 1);
  const moved = (type: 'pagehide' | 'pageshow') =>
    act(async () => {
      dom.window.dispatchEvent(new dom.window.PageTransitionEvent(type, { persisted: true }));
    });
  await moved('pagehide');
  assert.deepEqual([page.rows().length, page.bar()?.value], [0, ''], 'out of sight as the page goes');
  const reads = page.gets.length;
  other = true;
  holding = true;
  await moved('pageshow');
  await settle();
  await page.wait(SECOND);
  assert.deepEqual(
    [page.rows().length, page.bar()?.value],
    [0, ''],
    'whose session it is, not answered: nothing shown',
  );
  assert.equal(page.gets.length, reads, 'nor read');
  holding = false;
  await act(async () => release());
  await settle();
  await settle();
  assert.deepEqual([page.rows().length, page.bar()?.value ?? ''], [0, ''], 'another workspace: none of it is theirs');
});

test('into the back-forward cache and back under the same session: the receipts show once checked, the draft offered again', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job({ attempt: SPENT })],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.bar()?.value, LINKS);
  const moved = (type: 'pagehide' | 'pageshow') =>
    act(async () => {
      dom.window.dispatchEvent(new dom.window.PageTransitionEvent(type, { persisted: true }));
    });
  await moved('pagehide');
  assert.deepEqual([page.rows().length, page.bar()?.value], [0, '']);
  await moved('pageshow');
  await settle();
  assert.equal(page.rows().length, 2, 'checked: shown again');
  await act(async () => page.button(zh['receipt.restore'])?.click());
  await settle();
  assert.equal(page.bar()?.value, LINKS, 'its receipt offers its draft again');
});

test('a save answered while the page is in the back-forward cache: its draft back in the bar once the session is checked', async (t) => {
  let answer: (response: Response) => void = () => {};
  const page = await home(t, {
    post: () =>
      new Promise<Response>((resolve) => {
        answer = resolve;
      }),
  });
  await page.type(ARTICLE);
  await page.enter();
  const moved = (type: 'pagehide' | 'pageshow') =>
    act(async () => {
      dom.window.dispatchEvent(new dom.window.PageTransitionEvent(type, { persisted: true }));
    });
  await moved('pagehide');
  await act(async () => answer(json(422, { error: { code: 'invalid_request' } }))); // refused: its draft waits
  await settle();
  assert.equal(page.bar()?.value, '', 'out of sight: not put back');
  await moved('pageshow');
  await settle();
  assert.equal(page.bar()?.value, ARTICLE, 'checked: back in the bar');
});

/** The page put into the browser's back-forward cache (pagehide), or back from it (pageshow). */
const cached = (type: 'pagehide' | 'pageshow') =>
  act(async () => {
    dom.window.dispatchEvent(new dom.window.PageTransitionEvent(type, { persisted: true }));
  });

/** How a request a check of the harness asked stands: held, answered, or the name of what it failed with (R3-F04). */
const standing = <T,>(asked: Promise<T>) => {
  let now = 'held';
  asked.then(
    () => {
      now = 'answered';
    },
    (failure: unknown) => {
      now = (failure as { name?: string } | null)?.name ?? String(failure);
    },
  );
  return () => now;
};

// The harness's own checks (ADR-086 G2; fix unit round 1 R1-F02, R1-F03; round 2 R2-F02 to R2-F04; round 3 R3-F01 to
// R3-F04), each named `ADR-086 G2 harness`: the first two run in this order.
test('ADR-086 G2 harness (fix unit round 1 R1-F02, R1-F03): past RUNAWAY requests in one millisecond none is answered, from then on, a session check included; the clock then moved, by later or by wait, fails by an assertion', async (t) => {
  const page = await home(t, { post: () => json(422, { error: { code: 'invalid_request' } }) });
  const loop = loops.at(-1);
  assert.ok(loop, 'the page’s');
  await page.type(ARTICLE);
  await page.enter(); // refused: a receipt kept, so the page coming back checks its session
  await cached('pagehide');
  const ask = () => fetch('/api/v1/search', { method: 'POST', body: '{}' });
  await Promise.all(Array.from({ length: RUNAWAY - (loop.at === Date.now() ? loop.n : 0) }, ask));
  assert.deepEqual([loop.n, loop.runaway], [RUNAWAY, false], 'RUNAWAY asked in one millisecond: each answered');
  const checks = page.checks();
  await cached('pageshow'); // whose session it is, asked in a session turn: past RUNAWAY, held
  await settle();
  assert.deepEqual([loop.runaway, page.checks()], [true, checks], 'none answered');
  assert.ok(loop.stalled.size > 0, 'the check held');
  await assert.rejects(page.later(1), { code: 'ERR_ASSERTION' }, 'the clock moved by later: an assertion fails');
  let next = 'held';
  void ask().then(
    () => {
      next = 'answered';
    },
    () => {
      next = 'given up';
    },
  );
  await settle();
  assert.equal(next, 'held', 'a millisecond on, still none answered');
  await assert.rejects(page.wait(0), { code: 'ERR_ASSERTION' }, 'the clock moved by wait: an assertion fails');
  // so this check of the harness passes as it ends; what it holds is given up then (afterEach), as the next case shows
  loop.runaway = false;
});

test('ADR-086 G2 harness (fix unit round 1 R1-F02): the case after one whose runaway held a session check starts as ever, and its own session checks are answered', async (t) => {
  const page = await home(t, { post: () => json(422, { error: { code: 'invalid_request' } }) });
  await page.type(ARTICLE);
  await page.enter();
  const checks = page.checks();
  await cached('pagehide');
  await cached('pageshow');
  await settle();
  assert.equal(page.checks(), checks + 1, 'asked as the page came back');
  assert.ok(page.events.includes(`check ${checks + 1} answered`), 'answered: no session turn of the case before held');
});

test('ADR-086 G2 harness (fix unit round 2 R2-F02): the requests are counted from the page’s first, the session’s as it opens included: RUNAWAY in one millisecond with them, the next is held', async (t) => {
  let asked = 0;
  await home(t, {
    seen: () => {
      asked += 1;
    },
  });
  const loop = loops.at(-1);
  assert.ok(loop, 'the page’s');
  assert.ok(asked > 0, 'the page asked as it opened');
  const ask = () => fetch('/api/v1/search', { method: 'POST', body: '{}' });
  await Promise.all(Array.from({ length: RUNAWAY - asked }, ask)); // the clock not moved since the page opened
  assert.equal(loop.runaway, false, 'RUNAWAY in one millisecond, the page’s own included: each answered');
  let next = 'held';
  void ask().then(
    () => {
      next = 'answered';
    },
    () => {
      next = 'given up';
    },
  );
  await settle();
  assert.deepEqual([next, loop.runaway], ['held', true], 'the next one held');
  // so this check of the harness passes as it ends; what it holds is given up then (afterEach)
  loop.runaway = false;
});

test('ADR-086 G2 harness (fix unit round 2 R2-F03): each request is seen as the page asked it before all else: a URL’s or a Request’s whole, its method too; past RUNAWAY, still seen', async (t) => {
  const asked: string[] = [];
  await home(t, { seen: (method, url) => asked.push(`${method} ${url}`) });
  const loop = loops.at(-1);
  assert.ok(loop, 'the page’s');
  const unexpected = (what: string) => ({ message: `unexpected ${what}` });
  await assert.rejects(
    fetch(new URL('http://localhost/api/v1/search')),
    unexpected('GET http://localhost/api/v1/search'),
  );
  const request = new Request('http://localhost/api/v1/search', { method: 'POST', body: '{}' });
  await assert.rejects(fetch(request), unexpected('POST http://localhost/api/v1/search'));
  assert.deepEqual(asked.slice(-2), ['GET http://localhost/api/v1/search', 'POST http://localhost/api/v1/search']);
  const ask = () => fetch('/api/v1/search', { method: 'POST', body: '{}' });
  await Promise.all(Array.from({ length: RUNAWAY - (loop.at === Date.now() ? loop.n : 0) }, ask));
  const giving = new AbortController();
  const nowhere = standing(fetch('/api/v1/nowhere', { signal: giving.signal })); // past RUNAWAY
  await settle();
  assert.deepEqual([loop.runaway, asked.at(-1), nowhere()], [true, 'GET /api/v1/nowhere', 'held'], 'held, and seen');
  giving.abort();
  await settle();
  assert.equal(nowhere(), 'AbortError', 'given up as its signal aborts (fix unit round 3 R3-F04)');
  loop.runaway = false;
});

test('ADR-086 G2 harness (fix unit round 3 R3-F03): as the checklist has it, counted from the page’s first, the 1000th request in one millisecond is answered and the 1001st held', async (t) => {
  let asked = 0;
  await home(t, {
    seen: () => {
      asked += 1;
    },
  });
  const loop = loops.at(-1);
  assert.ok(loop, 'the page’s');
  const ask = () => standing(fetch('/api/v1/search', { method: 'POST', body: '{}' }));
  const LIMIT = 1000; // ADR-086 G2, not the harness's RUNAWAY: a change of it is seen here
  const opened = asked; // the page's own as it opened, in the same millisecond
  // with the page's own, LIMIT; none awaited, so one held too soon does not keep the case waiting
  const upTo = Array.from({ length: LIMIT - opened }, ask);
  for (let turn = 0; turn < 3; turn += 1) await settle();
  assert.deepEqual(
    [upTo.filter((one) => one() === 'answered').length, loop.runaway],
    [LIMIT - opened, false],
    'the 1000th answered',
  );
  const next = ask();
  await settle();
  assert.deepEqual([next(), loop.runaway], ['held', true], 'the 1001st held');
  loop.runaway = false;
});

test('ADR-086 G2 harness (fix unit round 3 R3-F01): a case’s own fetch in front of the stub: each request still counted, once though passed on below, and held past RUNAWAY though answered in front; put back, the stub answers again', async (t) => {
  await home(t);
  const loop = loops.at(-1);
  assert.ok(loop, 'the page’s');
  const below = globalThis.fetch;
  const front = (async (url: string, init?: RequestInit) =>
    url.endsWith('/search') ? json(503, { error: { code: 'unavailable' } }) : below(url, init)) as typeof fetch;
  globalThis.fetch = front;
  const search = () => fetch('/api/v1/search', { method: 'POST', body: '{}' });
  const ask = () => standing(search());
  const n = loop.n;
  const inFront = ask();
  const passedOn = standing(fetch('/api/v1/auth/me'));
  await settle();
  assert.deepEqual([inFront(), passedOn(), loop.n], ['answered', 'answered', n + 2], 'each counted once');
  globalThis.fetch = below;
  assert.equal((await search()).status, 200, 'put back: the stub answers');
  globalThis.fetch = front;
  assert.equal((await search()).status, 503, 'in front again');
  const upTo = Array.from({ length: RUNAWAY - loop.n }, ask);
  await settle();
  assert.deepEqual(
    [upTo.filter((one) => one() === 'answered').length, loop.runaway],
    [upTo.length, false],
    'answered in front, counted',
  );
  const next = ask();
  await settle();
  assert.deepEqual([next(), loop.runaway], ['held', true], 'the next one held, though answered in front');
  loop.runaway = false;
});

test('ADR-086 G2 harness (fix unit round 3 R3-F02): a Request held past RUNAWAY fails as given up once its own signal aborts, before the case ends', async (t) => {
  await home(t);
  const loop = loops.at(-1);
  assert.ok(loop, 'the page’s');
  const ask = () => standing(fetch('/api/v1/search', { method: 'POST', body: '{}' }));
  Array.from({ length: RUNAWAY - loop.n }, ask);
  await settle();
  const giving = new AbortController();
  const request = new Request('http://localhost/api/v1/search', { method: 'POST', body: '{}', signal: giving.signal });
  const held = standing(fetch(request));
  await settle();
  assert.deepEqual([held(), loop.runaway], ['held', true], 'held');
  giving.abort();
  await settle();
  assert.equal(held(), 'AbortError', 'given up as its own signal aborts');
  loop.runaway = false;
});

test('ADR-086 G2 harness (closing check C01; C01/C02 unit round 1 F01-F03): a case’s own fetch that holds each request unanswered: each counted, from the page’s first, before it reaches that fetch; past RUNAWAY none reaches it, a millisecond on neither', async (t) => {
  let opened = 0; // the page's own requests as it opened, seen apart from the harness's count (F01)
  const page = await home(t, {
    seen: () => {
      opened += 1;
    },
  });
  const loop = loops.at(-1);
  assert.ok(loop, 'the page’s');
  // the clock not moved since the page opened: its own are this millisecond's, the count's start, taken before the
  // case's fetch is put in front (F01)
  const n = opened;
  assert.ok(n > 0, 'the page asked as it opened');
  assert.equal(loop.n, n, 'the page’s own counted');
  const counts: number[] = []; // the count as each request reached the case's fetch (F02)
  const front = ((_input: string | URL | Request, init?: RequestInit) => {
    counts.push(loop.n);
    return new Promise<Response>((_, reject) =>
      init?.signal?.addEventListener('abort', () => reject(new DOMException('given up', 'AbortError'))),
    );
  }) as typeof fetch;
  globalThis.fetch = front;
  const giving = new AbortController();
  t.after(() => giving.abort()); // what the case's fetch holds given up, whatever fails
  const ask = () => standing(fetch('/api/v1/search', { method: 'POST', body: '{}', signal: giving.signal }));
  const first = ask();
  assert.deepEqual(
    [loop.n, counts],
    [n + 1, [n + 1]],
    'counted as it was asked, before it reached the case’s fetch, before any answer',
  );
  const upTo = Array.from({ length: RUNAWAY - n - 1 }, ask);
  assert.deepEqual(
    [loop.n, loop.runaway, counts],
    [RUNAWAY, false, Array.from({ length: RUNAWAY - n }, (_, i) => n + 1 + i)],
    'RUNAWAY, each counted before it reached the case’s fetch, unanswered',
  );
  const next = ask();
  await settle();
  assert.deepEqual(
    [first(), upTo.filter((one) => one() === 'held').length, next(), loop.runaway, counts.length],
    ['held', upTo.length, 'held', true, RUNAWAY - n],
    'the next one held, never reaching the case’s fetch',
  );
  await assert.rejects(page.later(1), { code: 'ERR_ASSERTION' }, 'the clock moved: an assertion fails');
  const onwards = ask(); // a millisecond on (F03)
  await settle();
  assert.deepEqual(
    [onwards(), loop.runaway, counts.length],
    ['held', true, RUNAWAY - n],
    'a millisecond on, still held, never reaching the case’s fetch',
  );
  giving.abort();
  await settle();
  assert.deepEqual(
    [first(), next(), onwards()],
    ['AbortError', 'AbortError', 'AbortError'],
    'each given up as its signal aborts',
  );
  loop.runaway = false;
});

test('ADR-086 G2 harness (closing check C02): a Request asked with an init that has no signal, held past RUNAWAY, fails as given up once the Request’s own signal aborts', async (t) => {
  await home(t);
  const loop = loops.at(-1);
  assert.ok(loop, 'the page’s');
  const ask = () => standing(fetch('/api/v1/search', { method: 'POST', body: '{}' }));
  Array.from({ length: RUNAWAY - (loop.at === Date.now() ? loop.n : 0) }, ask);
  await settle();
  const giving = new AbortController();
  const request = new Request('http://localhost/api/v1/search', { method: 'POST', body: '{}', signal: giving.signal });
  const held = standing(fetch(request, { credentials: 'same-origin' })); // an init, no signal in it
  await settle();
  assert.deepEqual([held(), loop.runaway], ['held', true], 'held');
  giving.abort();
  await settle();
  assert.equal(held(), 'AbortError', 'given up as the Request’s own signal aborts');
  loop.runaway = false;
});

/** GET /auth/me held while `holding()`: each such check answers once its release (in order) is called. */
function heldChecks() {
  const releases: (() => void)[] = [];
  const state = { holding: false };
  const meWait = () =>
    state.holding
      ? new Promise<void>((resolve) => {
          releases.push(resolve);
        })
      : Promise.resolve();
  return { releases, state, meWait, all: () => releases.forEach((release) => release()) };
}

test('into the back-forward cache twice, the first check answered after the page went again: nothing shows till the latest is (R8-01)', async (t) => {
  const held = heldChecks();
  const page = await home(t, { post: () => json(422, { error: { code: 'invalid_request' } }), meWait: held.meWait });
  t.after(held.all); // the checks let go whatever the test found: the turns after them are not held
  await page.type(ARTICLE);
  await page.enter(); // refused: its draft back in the bar
  assert.deepEqual([page.rows().length, page.bar()?.value], [1, ARTICLE]);
  const checks = page.checks();
  held.state.holding = true;
  await cached('pagehide');
  await cached('pageshow'); // whose session it is, asked: not answered
  await settle();
  assert.equal(page.checks(), checks + 1);
  await cached('pagehide'); // into the cache again, that check still on its way: given up
  await page.wait(0);
  assert.equal(page.checks(), checks + 1, 'in the cache: not asked again');
  await cached('pageshow');
  await settle();
  assert.equal(page.checks(), checks + 2, 'asked again as the page came back, the earlier check not in its way');
  await act(async () => held.releases[0]?.()); // the first check answered only now: of before the page went again
  await settle();
  assert.deepEqual([page.rows().length, page.bar()?.value], [0, ''], 'the latest check not answered: nothing shown');
  held.state.holding = false;
  await act(async () => held.releases[1]?.());
  await settle();
  assert.deepEqual([page.rows().length, page.bar()?.value], [1, ARTICLE], 'the latest check answered: shown again');
});

test('a fetch asked again, answered while the page is back from the back-forward cache: nothing read till the session is checked (R8-02)', async (t) => {
  const held = heldChecks();
  let answer: (response: Response) => void = () => {};
  const page = await home(t, {
    statuses: [status('processing', [stuck('a'), article('b', { status: 'processing' })])],
    refreshed: () =>
      new Promise<Response>((resolve) => {
        answer = resolve;
      }),
    meWait: held.meWait,
  });
  t.after(held.all);
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(AGAIN)?.click()); // the session checked, its fetch asked again: not answered yet
  await settle();
  assert.equal(page.refreshes.length, 1);
  await cached('pagehide');
  held.state.holding = true;
  await cached('pageshow'); // whose session it is, asked: not answered
  await settle();
  const reads = page.gets.length;
  await act(async () => answer(json(202, { job_id: FETCH_JOB, status_url: `/api/v1/jobs/${FETCH_JOB}` })));
  await settle();
  await page.wait(SECOND);
  assert.equal(page.gets.length, reads, 'the session not checked: its save not read');
  held.state.holding = false;
  await act(async () => held.releases[0]?.());
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, reads + 1, 'checked: read at once');
});

test('a retry of a save refused (409) while the page is back from the back-forward cache: its job not read till the session is checked (R8-02)', async (t) => {
  const held = heldChecks();
  let answer: (response: Response) => void = () => {};
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: [job(), job({ attempt: 6 })],
    retried: () =>
      new Promise<Response>((resolve) => {
        answer = resolve;
      }),
    meWait: held.meWait,
  });
  t.after(held.all);
  await page.type(LINKS);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['error.retry'])?.click()); // the session checked, the retry sent: not answered
  await settle();
  await cached('pagehide');
  held.state.holding = true;
  await cached('pageshow');
  await settle();
  const reads = page.jobGets.length;
  await act(async () => answer(json(409, { error: { code: 'invalid_state' } })));
  await settle();
  await page.wait(SECOND);
  assert.equal(page.jobGets.length, reads, 'the session not checked: its job not read');
  held.state.holding = false;
  await act(async () => held.releases[0]?.());
  await settle();
  await page.wait(0);
  assert.equal(page.jobGets.length, reads + 1, 'checked: its job read');
});

test('back from the back-forward cache, the receipts cleared, under another account: its session checked, Enter waits, nothing sent (R8-03)', async (t) => {
  const first = lin();
  let other = false;
  const held = heldChecks();
  const page = await home(t, {
    users: [first],
    me: () => (other ? { ...first, id: 'u-other', workspace_id: 'w-other', csrf_token: 'elsewhere' } : first),
    meWait: held.meWait,
  });
  t.after(held.all);
  await page.type(ARTICLE);
  await page.enter();
  await page.wait(0);
  await act(async () => page.button(zh['receipt.clear'])?.click());
  await settle();
  assert.equal(page.rows().length, 0, 'cleared');
  const [posts, checks] = [page.posts.length, page.checks()];
  await cached('pagehide');
  other = true; // another account signed in in another tab meanwhile
  held.state.holding = true;
  await cached('pageshow');
  await settle();
  assert.equal(page.checks(), checks + 1, 'whose session it is, asked as the page came back');
  await page.type('回来以后写的');
  await page.enter();
  await page.wait(SECOND); // past the live search's wait
  assert.equal(page.bar()?.value, '回来以后写的', 'Enter waits for the check: the text stays in the bar');
  assert.deepEqual([page.posts.length, page.searches.length], [posts, 0], 'nothing sent before it, searched neither');
  held.state.holding = false;
  await act(async () => held.releases[0]?.());
  await settle();
  await settle();
  await page.wait(SECOND);
  assert.deepEqual([page.posts.length, page.searches.length], [posts, 0], "another account's browser: nothing sent");
  assert.equal(page.field.isConnected, false, "the other account's home page");
  assert.deepEqual([page.rows().length, page.bar()?.value ?? ''], [0, '']);
});

test('back from the back-forward cache with no receipts, the same session: Enter waits for the check, then saves (R8-03)', async (t) => {
  const held = heldChecks();
  const page = await home(t, { meWait: held.meWait });
  t.after(held.all);
  const checks = page.checks();
  await cached('pagehide');
  held.state.holding = true;
  await cached('pageshow');
  await settle();
  assert.equal(page.checks(), checks + 1, 'whose session it is, asked as the page came back');
  await page.type(ARTICLE);
  await page.enter();
  assert.deepEqual([page.posts.length, page.bar()?.value], [0, ARTICLE], 'Enter waits for the check');
  held.state.holding = false;
  await act(async () => held.releases[0]?.());
  await settle();
  assert.deepEqual([page.posts.length, page.bar()?.value, page.rows().length], [1, '', 1], 'checked: saved');
});

test('back from the back-forward cache, the home page left before its check was answered: checked again as it shows, Enter waits (R8-03)', async (t) => {
  const held = heldChecks();
  const page = await home(t, { meWait: held.meWait });
  t.after(held.all);
  await cached('pagehide');
  held.state.holding = true;
  await cached('pageshow'); // whose session it is, asked: not answered
  await settle();
  const checks = page.checks();
  await act(async () => navigate('/settings')); // the home page left: its check given up
  await settle();
  await act(async () => navigate('/'));
  await settle();
  assert.ok(page.checks() > checks, 'asked again as the home page shows');
  await page.type(ARTICLE);
  await page.enter();
  assert.deepEqual([page.posts.length, page.bar()?.value], [0, ARTICLE], 'Enter waits for the check');
  held.state.holding = false;
  for (const release of held.releases) await act(async () => release());
  await settle();
  assert.deepEqual([page.posts.length, page.bar()?.value, page.rows().length], [1, '', 1], 'checked: saved');
});

test('back from the back-forward cache, the same session: text typed before the check is searched once, after it (C-01)', async (t) => {
  const held = heldChecks();
  const page = await home(t, { meWait: held.meWait });
  t.after(held.all);
  await cached('pagehide');
  held.state.holding = true;
  await cached('pageshow');
  await settle();
  await page.type('向量数据库');
  await page.wait(SECOND); // past the live search's wait
  assert.equal(page.searches.length, 0, 'the session not checked: not searched');
  await page.enter();
  assert.equal(page.searches.length, 0, 'Enter waits for the check');
  held.state.holding = false;
  await act(async () => held.releases[0]?.());
  await settle();
  await page.wait(SECOND);
  assert.equal(page.searches.length, 1, 'checked: searched once');
});

test('back from the back-forward cache, the same session: text typed alone before the check is searched once it is answered (C-01)', async (t) => {
  const held = heldChecks();
  const page = await home(t, { meWait: held.meWait });
  t.after(held.all);
  await cached('pagehide');
  held.state.holding = true;
  await cached('pageshow');
  await settle();
  await page.type('向量数据库');
  await page.wait(SECOND); // past the live search's wait
  assert.equal(page.searches.length, 0, 'the session not checked: not searched');
  held.state.holding = false;
  await act(async () => held.releases[0]?.());
  await settle();
  await page.wait(SECOND); // the live search's wait
  assert.deepEqual(
    page.searches.map((sent) => (sent as { query?: unknown }).query),
    ['向量数据库'],
    'checked: the text searched, once',
  );
});

test('a check given up as the page goes into the cache again, its 401 come before its body: no sign-in page, asked again (C-02)', async (t) => {
  const page = await home(t, { post: () => json(422, { error: { code: 'invalid_request' } }) });
  await page.type(ARTICLE);
  await page.enter(); // refused: its draft back in the bar
  const harness = globalThis.fetch;
  let cut = true; // GET /auth/me answers 401 at once, its body coming till the request is given up
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (!cut || !url.endsWith('/auth/me')) return harness(url, init);
    const body = new ReadableStream({
      start(controller) {
        init?.signal?.addEventListener('abort', () => controller.error(new DOMException('given up', 'AbortError')));
      },
    });
    return new Response(body, { status: 401, headers: { 'Content-Type': 'application/json' } });
  }) as typeof fetch;
  await cached('pagehide');
  await cached('pageshow'); // asked: a 401's head, its body not come
  await settle();
  await cached('pagehide'); // into the cache again: that check given up
  await settle();
  assert.ok(page.bar(), 'no sign-in page: the 401 is of a check given up');
  cut = false;
  await cached('pageshow');
  await settle();
  assert.deepEqual([page.rows().length, page.bar()?.value], [1, ARTICLE], 'asked again, the same session: shown');
});

for (const [whose, other] of [
  ['another account', { id: 'u-other', workspace_id: 'w-other', csrf_token: 'elsewhere' }],
  ['the same user in another session', { csrf_token: 'signed-in-again' }],
] as const) {
  test(`back under ${whose}, the second ask of who is signed in not answered: asked again till it is, nothing sent (C-03)`, async (t) => {
    const first = lin();
    let changed = false;
    let asked = 0; // GET /auth/me once the page is up: the second is not answered
    const page = await home(t, {
      users: [first],
      me: () => (changed ? { ...first, ...other } : first),
      meWait: () => ((asked += 1) === 2 ? Promise.reject(new TypeError('offline')) : Promise.resolve()),
    });
    await cached('pagehide');
    changed = true;
    await cached('pageshow'); // another session: who is signed in asked again, not answered
    await settle();
    assert.equal(asked, 2);
    await page.type(ARTICLE);
    await page.enter();
    assert.deepEqual([page.posts.length, page.bar()?.value], [0, ARTICLE], 'Enter waits');
    await page.wait(CHECK_AGAIN_MS); // checked again: asked again, answered
    await settle();
    assert.ok(asked >= 4, 'who is signed in asked again, and answered');
    assert.equal(page.field.isConnected, false, 'the earlier home page gone');
    assert.equal(page.bar()?.value, '', "that session's home page, its bar empty (no sign-in page)");
    assert.equal(page.posts.length, 0, 'nothing sent');
    await page.type(ARTICLE);
    await page.enter();
    assert.deepEqual(page.tokens, [other.csrf_token], "the next save is that session's");
  });
}

for (const [whose, other] of [
  ['another account', { id: 'u-other', workspace_id: 'w-other', csrf_token: 'elsewhere' }],
  ['the same user in another session', { csrf_token: 'signed-in-again' }],
] as const) {
  test(`back under ${whose}, the second ask a 401 whose body is still coming as the page goes into the cache again: no sign-in page, the next check decides (RC1-01)`, async (t) => {
    const first = lin();
    let changed = false;
    const page = await home(t, { users: [first], me: () => (changed ? { ...first, ...other } : first) });
    const harness = globalThis.fetch;
    let asked = 0; // GET /auth/me from here on: the second answers a 401's head at once, its body coming till given up
    globalThis.fetch = (async (url: string, init?: RequestInit) => {
      if (!url.endsWith('/auth/me') || (asked += 1) !== 2) return harness(url, init);
      const body = new ReadableStream({
        start(controller) {
          init?.signal?.addEventListener('abort', () => controller.error(new DOMException('given up', 'AbortError')));
        },
      });
      return new Response(body, { status: 401, headers: { 'Content-Type': 'application/json' } });
    }) as typeof fetch;
    await cached('pagehide');
    changed = true;
    await cached('pageshow'); // another session: who is signed in asked again, a 401's head, its body not come
    await settle();
    assert.equal(asked, 2);
    await cached('pagehide'); // into the cache again: that ask given up with the check
    await page.wait(AUTH_TURN_MS); // past the limit of the turn it is asked in
    assert.equal(page.field.isConnected, true, 'no sign-in page: the 401 is of an ask given up');
    await cached('pageshow'); // checked anew: that session's, taken
    await settle();
    await settle();
    assert.equal(page.field.isConnected, false, 'the earlier home page gone');
    assert.equal(page.bar()?.value, '', "that session's home page");
    await page.type(ARTICLE);
    await page.enter();
    assert.deepEqual(page.tokens, [other.csrf_token], "the next save is that session's");
  });
}

for (const [whose, other] of [
  ['another account', { id: 'u-other', workspace_id: 'w-other', username: 'other', csrf_token: 'elsewhere' }],
  ['the same user in another session', { csrf_token: 'signed-in-again' }],
] as const) {
  test(`back under ${whose}, the settings opened while the page catches up: the session is that one there too (RC2-01)`, async (t) => {
    const first = lin();
    const now = { ...first, ...other };
    let changed = false;
    const held = heldChecks();
    const page = await home(t, { users: [first], me: () => (changed ? now : first), meWait: held.meWait });
    await cached('pagehide');
    changed = true;
    held.state.holding = true;
    await cached('pageshow');
    await settle();
    held.releases[0]?.(); // the check: another session than the page's
    await settle();
    assert.equal(held.releases.length, 2, 'who is signed in asked again (the page catching up), not answered yet');
    await act(async () => navigate('/settings')); // the home page goes, the session the whole app's
    await settle();
    held.state.holding = false;
    held.releases[1]?.();
    await settle();
    const account = [...page.container.querySelectorAll('section.panel')]
      .find((panel) => panel.querySelector('.panel__head')?.textContent === zh['settings.account'])
      ?.querySelector('.setrow div')?.childNodes[0]?.textContent;
    assert.equal(account, now.username, "the settings are that session's");
    await act(async () =>
      page.container.querySelector<HTMLButtonElement>('.language-switcher button[lang="en"]')?.click(),
    );
    await settle();
    assert.deepEqual(page.preferenceTokens, [now.csrf_token], "a write there is that session's");
    await act(async () => navigate('/'));
    await settle();
    await page.type(ARTICLE);
    await page.enter();
    assert.deepEqual(page.tokens, [now.csrf_token], "the next save is that session's");
  });
}

for (const [whose, other] of [
  ['another account', { id: 'u-other', workspace_id: 'w-other', username: 'other', csrf_token: 'elsewhere' }],
  ['the same user in another session', { csrf_token: 'signed-in-again' }],
] as const) {
  test(`back under ${whose}, the settings opened as the second ask gets a 401 whose body is still coming, then into the cache: no sign-in page (RC3-01)`, async (t) => {
    const first = lin();
    const now = { ...first, ...other };
    let changed = false;
    const page = await home(t, { users: [first], me: () => (changed ? now : first) });
    const harness = globalThis.fetch;
    let asked = 0; // GET /auth/me from here on: the second answers a 401's head at once, its body coming till given up
    globalThis.fetch = (async (url: string, init?: RequestInit) => {
      if (!url.endsWith('/auth/me') || (asked += 1) !== 2) return harness(url, init);
      const body = new ReadableStream({
        start(controller) {
          init?.signal?.addEventListener('abort', () => controller.error(new DOMException('given up', 'AbortError')));
        },
      });
      return new Response(body, { status: 401, headers: { 'Content-Type': 'application/json' } });
    }) as typeof fetch;
    await cached('pagehide');
    changed = true;
    await cached('pageshow'); // another session: who is signed in asked again, a 401's head, its body not come
    await settle();
    assert.equal(asked, 2);
    await act(async () => navigate('/settings')); // the home page goes; the ask goes on
    await settle();
    await cached('pagehide'); // the settings page into the cache: that ask given up
    await page.wait(AUTH_TURN_MS); // past the limit of the turn it is asked in
    const onSettings = () =>
      [...page.container.querySelectorAll('.panel__head')].some((head) => head.textContent === zh['settings.account']);
    assert.ok(onSettings(), 'no sign-in page: the 401 is of an ask given up');
    await cached('pageshow');
    await act(async () => navigate('/')); // the home page checks again: that session's, taken
    await settle();
    await settle();
    assert.equal(page.bar()?.value, '', "that session's home page");
    await page.type(ARTICLE);
    await page.enter();
    assert.deepEqual(page.tokens, [now.csrf_token], "the next save is that session's");
  });
}

for (const [whose, other] of [
  ['the same session', {}],
  ['the same user in another session', { csrf_token: 'signed-in-again' }],
] as const) {
  test(`back to the home page under ${whose} again and again, from the cache and from another page: no check leaves a listener of its own behind (RC4-01)`, async (t) => {
    const listening = new Set<unknown>(); // what listens for pagehide on the window, taken off or not
    const { addEventListener: add, removeEventListener: remove } = dom.window;
    dom.window.addEventListener = ((type: string, listener: unknown, options?: unknown) => {
      if (type === 'pagehide') listening.add(listener);
      return Reflect.apply(add, dom.window, [type, listener, options]);
    }) as typeof add;
    dom.window.removeEventListener = ((type: string, listener: unknown, options?: unknown) => {
      if (type === 'pagehide') listening.delete(listener);
      return Reflect.apply(remove, dom.window, [type, listener, options]);
    }) as typeof remove;
    t.after(() => {
      Reflect.deleteProperty(dom.window, 'addEventListener');
      Reflect.deleteProperty(dom.window, 'removeEventListener');
    });
    const first = lin();
    const now = { ...first, ...other };
    let changed = false;
    const page = await home(t, { users: [first], me: () => (changed ? now : first) });
    await page.type(ARTICLE);
    await page.enter(); // a receipt: the home page checks its session as it comes back from another page too
    await settle();
    const before = listening.size;
    changed = true;
    for (let n = 1; n <= 3; n += 1) {
      const checks = page.checks();
      await cached('pagehide');
      await cached('pageshow');
      await settle();
      await settle();
      assert.ok(page.checks() > checks, `back from the cache ${n} times: checked`);
      assert.equal(listening.size, before, `back from the cache ${n} times: none left`);
    }
    await act(async () => navigate('/settings'));
    await settle();
    const checks = page.checks();
    await act(async () => navigate('/'));
    await settle();
    await settle();
    assert.ok(page.checks() > checks, 'back from another page: checked');
    assert.equal(listening.size, before, 'back from another page: none left');
  });
}

test('Enter pressed while the check after the cache waits, the page back in the cache before it is answered: that Enter goes (C-04)', async (t) => {
  const held = heldChecks();
  const page = await home(t, { meWait: held.meWait });
  t.after(held.all);
  held.state.holding = true;
  await cached('pagehide');
  await cached('pageshow');
  await settle();
  await page.type(ARTICLE);
  await page.enter(); // waits for the check
  await cached('pagehide'); // the bar emptied, the check given up
  await cached('pageshow');
  await settle();
  await page.type(ARTICLE); // the same text again, no Enter
  held.state.holding = false;
  await act(async () => held.releases.at(-1)?.());
  await settle();
  assert.deepEqual([page.posts.length, page.bar()?.value], [0, ARTICLE], 'checked: nothing sent, the text in the bar');
});

// ------------------------------------- a 404 of a save's job, checked as one of its save is (ADR-085: the fix unit)

/** A failed save of two articles: `a` failed with its job, `b` whose page was not to be had (its fetch asked again). */
const failedAndStuck = () => [article('a', { status: 'failed', warnings: ['handler_error'] }), stuck('b')];
/** The buttons of the receipts named so, in the order they show. */
const buttonsNamed = (page: Awaited<ReturnType<typeof home>>, name: string) =>
  [...(page.section()?.querySelectorAll('button') ?? [])].filter((b) => b.textContent === name);
const path = (ingestion: string) => `/ingestions/${ingestion}`;

for (const outcome of ['the same', 'not answered', 'given up'] as const) {
  test(`ADR-085: a save’s job read 404 holds every read of that receipt while the session is checked, not another’s; the check ${outcome}: ${outcome === 'the same' ? 'its job gone, the read held made at once' : 'the read held made at once, its job asked again three seconds on'}`, async (t) => {
    // point 1: the second save failed, its job read; a refresh answered meanwhile asks a read of its save. Its job read
    // 404: while the session is checked, that save is not read (the first save is, on to its end). Point 2: the same
    // session, its job is gone and the read held is made at once (failed again: its job, gone, not read); not answered,
    // or no answer within CHECK_AGAIN_MS, the read held is made at once (in progress) and its job asked again three
    // seconds on
    let answerJob = () => {};
    const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
    const checks: { resolve: () => void; reject: (error: Error) => void }[] = [];
    let hold = false;
    const inProgress = status('processing', [item({ status: 'processing' })]);
    const after =
      outcome === 'the same'
        ? status('failed', [article('a', { status: 'failed', warnings: ['handler_error'] }), article('b')])
        : status('processing', [article('a', { status: 'queued' }), article('b', { status: 'queued' })]);
    const page = await home(t, {
      post: (_, n) => {
        const ingestion = n === 1 ? ID : OTHER;
        return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
      },
      statuses: [
        inProgress,
        { ...status('failed', failedAndStuck()), id: OTHER },
        inProgress,
        status('completed', [item({ status: 'succeeded' })]),
        { ...after, id: OTHER },
      ],
      jobs: ['gone', job({ state: 'running', attempt: 1 })],
      jobHeld: (n) => (n === 1 ? jobOut : undefined),
      meWait: () =>
        hold ? new Promise<void>((resolve, reject) => checks.push({ resolve, reject })) : Promise.resolve(),
    });
    await page.type(ARTICLE);
    await page.enter();
    await page.wait(0); // the first save: in progress, read on each second
    await page.type('https://e.org/a https://e.org/b 两篇');
    await page.enter();
    await page.wait(0); // the second: failed, its job read, its answer held
    assert.equal(page.jobGets.length, 1);
    await act(async () => page.button(AGAIN)?.click()); // b fetched again (the session checked at once): 202
    await settle();
    assert.equal(page.refreshes.length, 1, 'its fetch asked again: a read of its save asked, its job read still out');
    hold = true;
    await act(async () => answerJob()); // its job read: 404; its check out, held
    await settle();
    await page.wait(0);
    assert.equal(checks.length, 1, 'its job’s 404 checked');
    assert.deepEqual(page.gets, [path(ID), path(OTHER)], 'not read while its job’s 404 is checked');
    await page.wait(POLL_FIRST_MS); // the first save read on: in progress
    await page.wait(POLL_FIRST_MS); // done
    await page.wait(CHECK_AGAIN_MS - 2 * POLL_FIRST_MS - 1); // the check still out, a millisecond before it is given up
    assert.deepEqual(page.gets, [path(ID), path(OTHER), path(ID), path(ID)], 'the first save read on, not the second');
    assert.equal(page.jobGets.length, 1, 'nor its job');
    const other = () => keptReceipts().find((r) => r.ingestion === OTHER);
    if (outcome === 'the same') await act(async () => checks.shift()?.resolve());
    else if (outcome === 'not answered') await act(async () => checks.shift()?.reject(new Error('no answer')));
    else await page.wait(1);
    await settle();
    assert.ok(page.events.includes(`check ${page.checks()} ${outcome === 'the same' ? 'answered' : outcome}`));
    await page.wait(0);
    assert.deepEqual(page.gets.slice(4), [path(OTHER)], 'the read held, at once');
    if (outcome === 'the same') {
      assert.equal(other()?.jobState?.state, 'gone');
      for (const step of [POLL_LATER_MS, POLL_SLOW_MS]) await page.wait(step);
      assert.deepEqual([page.gets.length, page.jobGets.length], [5, 1], 'failed, its job gone: read no more');
      assert.deepEqual(metas(page).slice(0, 2), [FAILED + zh['receipt.restore'], zh['receipt.done']]);
    } else {
      assert.equal(other()?.jobState, null);
      await page.wait(POLL_LATER_MS - 1);
      assert.equal(page.jobGets.length, 1, 'its job not asked again before three seconds');
      await page.wait(1);
      assert.equal(page.jobGets.length, 2, 'its job asked again three seconds on');
      assert.equal(other()?.jobState?.state, 'running');
    }
    assert.equal(page.checksOut(), 0);
  });
}

test('ADR-085: a save’s job read 404 whose session check meets a 401: nothing of it read; back as the same user, its job read afresh', async (t) => {
  // point 2 (the check that does not count) and point 4: the session ends while its job's 404 is checked; signed out,
  // nothing is read; once the same user is back and the home page has checked the session, its job is read afresh
  const me = lin();
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const page = await home(t, {
    users: [me, me],
    statuses: [status('failed', failed())],
    jobs: ['gone', job({ attempt: 1 })],
    jobHeld: (n) => (n === 1 ? jobOut : undefined),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // failed; its job read, held
  const original = globalThis.fetch;
  let end = () => {};
  const ends = new Promise<void>((resolve) => (end = resolve));
  let ending = true;
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    if (ending && url.endsWith('/auth/me')) {
      ending = false;
      await ends;
      return json(401, { error: { code: 'not_authenticated' } });
    }
    return original(url, init);
  }) as typeof fetch;
  await act(async () => answerJob()); // 404: its check held
  await settle();
  await act(async () => end()); // the check meets a 401: the session ends
  await settle();
  await page.wait(0);
  assert.equal(page.bar() === null, true, 'signed out');
  for (const step of [POLL_LATER_MS, POLL_LATER_MS]) await page.wait(step);
  assert.deepEqual([page.gets.length, page.jobGets.length], [1, 1], 'nothing read signed out');
  await page.signIn();
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [1, 2], 'back: its job read afresh');
  // failed with attempts left: no retry in another session than the one that saved it (ADR-040), its draft back
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], FAILED]);
});

for (const answered of [true, false]) {
  test(`ADR-085, closing check C01: a retried save’s job read 404 with a read of its save asked (a refresh answered); the check ${answered ? 'the same' : 'not answered'}: its recheck goes on to its end`, async (t) => {
    // its retry answered 409: its job read again first (recheck), its answer held; b fetched again meanwhile asks a
    // read of its save. The job read 404: while the session is checked, the save is not read. The same session: its
    // job gone, the recheck's read of its save made at once ends it. Not answered: the read held is made (it does not
    // end the recheck, begun before its job's read), its job is read (failed), then its save: the recheck ends there
    let answerJob = () => {};
    const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
    const checks: { resolve: () => void; reject: (error: Error) => void }[] = [];
    let hold = false;
    const fetched = [article('a', { status: 'failed', warnings: ['handler_error'] }), article('b')];
    const page = await home(t, {
      statuses: [status('failed', failedAndStuck()), status('failed', fetched)],
      jobs: [job({ attempt: 1 }), 'gone', job({ attempt: 2 })],
      jobHeld: (n) => (n === 2 ? jobOut : undefined),
      retried: () => json(409, { error: { code: 'invalid_state' } }),
      meWait: () =>
        hold ? new Promise<void>((resolve, reject) => checks.push({ resolve, reject })) : Promise.resolve(),
    });
    await page.type('https://e.org/a https://e.org/b 两篇');
    await page.enter();
    await page.wait(0); // failed: its job read, failed with attempts left; a retried, b fetched again offered
    const [retry, refresh] = buttonsNamed(page, AGAIN);
    assert.ok(retry && refresh, 'the retry on a, a fetch again on b');
    await act(async () => retry.click()); // 409: rechecked, its job read again first, its answer held
    await settle();
    await page.wait(0);
    assert.equal(page.jobGets.length, 2);
    assert.equal(keptReceipts()[0]?.recheck, 'job');
    await act(async () => buttonsNamed(page, AGAIN)[0]?.click()); // b fetched again: 202, a read of its save asked
    await settle();
    assert.equal(page.refreshes.length, 1);
    hold = true;
    await act(async () => answerJob()); // the job read: 404; its check out
    await settle();
    for (const step of [0, POLL_FIRST_MS, POLL_FIRST_MS, CHECK_AGAIN_MS - 2 * POLL_FIRST_MS - 1]) {
      await page.wait(step);
      assert.equal(page.gets.length, 1, `its save not read while its job’s 404 is checked (${step} ms more)`);
    }
    assert.equal(keptReceipts()[0]?.recheck, 'job');
    if (answered) {
      await act(async () => checks.shift()?.resolve()); // the same session: its job gone; its save read: the recheck ends
      await settle();
      await page.wait(0);
      assert.deepEqual([page.gets.length, page.jobGets.length], [2, 2]);
      assert.equal(keptReceipts()[0]?.recheck, null, 'its recheck at its end');
      assert.equal(keptReceipts()[0]?.jobState?.state, 'gone');
      assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], zh['receipt.done']]);
    } else {
      await act(async () => checks.shift()?.reject(new Error('no answer'))); // the read held, then its job, its save
      await settle();
      await page.wait(0);
      await page.wait(0);
      await page.wait(0);
      assert.deepEqual([page.gets.length, page.jobGets.length], [3, 3], 'the read held, its job, then its save');
      assert.equal(keptReceipts()[0]?.recheck, null, 'its recheck at its end');
      assert.equal(keptReceipts()[0]?.jobState?.attempt, 2);
      assert.deepEqual(metas(page), [FAILED + zh['error.retry'], zh['receipt.done']]);
    }
    for (const step of [POLL_LATER_MS, POLL_SLOW_MS]) await page.wait(step);
    assert.equal(page.jobGets.length, answered ? 2 : 3, 'nothing more read');
    assert.equal(page.mostOut(), 1, 'one status read out at a time');
  });
}

test('ADR-085: a save’s job read 404 checked while its retry is out: the retry queued voids the check, which then makes nothing of its job', async (t) => {
  // point 3: the second save failed, its job read failed: its retry asked, its answer held. A title to settle reads its
  // save meanwhile: in progress (its job queued again elsewhere), then failed again, its job read: 404, its check out.
  // The retry answers 202: newer than that 404, the check is void; its save is read (the recheck's) and followed. The
  // check answered the same session after that makes nothing of its job
  let releaseFirst = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  let answerRetry: (response: Response) => void = () => {};
  const checks: (() => void)[] = [];
  let hold = false;
  const link = 'https://e.org/a';
  const failedB = item({
    id: 'b',
    status: 'failed',
    resource_id: resource(1),
    resource_type: 'article',
    title: link,
    warnings: ['handler_error'],
  });
  const titled = { ...failedB, title: '页的标题' };
  const done = {
    ...status('completed', [
      item({ status: 'succeeded', resource_id: resource(1), resource_type: 'article', title: '页的标题' }),
    ]),
    id: ID,
  };
  const inProgress = { ...status('processing', [{ ...titled, status: 'queued', warnings: [] }]), id: OTHER };
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = n === 1 ? ID : OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? first : undefined),
    statuses: [
      done,
      { ...status('failed', [failedB]), id: OTHER },
      inProgress,
      { ...status('failed', [titled]), id: OTHER },
      inProgress,
    ],
    jobs: [job({ attempt: 1 }), 'gone'],
    retried: () => new Promise<Response>((resolve) => (answerRetry = resolve)),
    meWait: () => (hold ? new Promise<void>((resolve) => checks.push(resolve)) : Promise.resolve()),
  });
  await page.type(link);
  await page.enter();
  await page.wait(0); // the first save's read, held
  await page.type(link);
  await page.enter();
  await page.wait(0); // the second: failed; its job read: failed, the retry offered
  await act(async () => page.button(zh['error.retry'])?.click()); // the session checked at once; the retry out, held
  await settle();
  assert.equal(page.retries(), 1);
  await act(async () => releaseFirst()); // the first save's read, late: the page's title; the two differ
  await settle();
  await page.wait(0); // read through the second save: in progress again
  const other = () => keptReceipts().find((r) => r.ingestion === OTHER);
  assert.equal(other()?.status?.status, 'processing');
  hold = true;
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read: 404, its check out
  assert.deepEqual([page.gets.length, page.jobGets.length, checks.length], [4, 2, 1]);
  await act(async () => answerRetry(json(202, { job_id: JOB, status_url: `/api/v1/jobs/${JOB}` })));
  await settle();
  await page.wait(0); // the retry queued: the check void, its save read (the recheck's): in progress
  assert.equal(page.gets.length, 5);
  assert.equal(other()?.recheck, null, 'its recheck at its end');
  await act(async () => checks.shift()?.()); // the check answered, the same session: void
  await settle();
  assert.equal(other()?.jobState, null, 'its job not made gone');
  await page.wait(POLL_FIRST_MS);
  assert.equal(page.gets.length, 6, 'its save followed on');
  assert.equal(page.jobGets.length, 2);
  assert.equal(page.button(zh['receipt.restore']) === null, true);
});

test('ADR-085, closing check C04: a session check given up before it began is recorded given up, not answered', async (t) => {
  // the double: the home page's check waits its turn behind a job's 404's check; the page is left meanwhile (the check
  // given up before its request began). Its request, once its turn comes, is recorded given up, never answered
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const checks: (() => void)[] = [];
  let hold = false;
  const page = await home(t, {
    statuses: [status('failed', failed())],
    jobs: ['gone', job({ attempt: 1 })],
    jobHeld: (n) => (n === 1 ? jobOut : undefined),
    meWait: () => (hold ? new Promise<void>((resolve) => checks.push(resolve)) : Promise.resolve()),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // failed; its job read, held
  hold = true;
  await act(async () => answerJob()); // 404: its check out, held (the turn taken)
  await settle();
  const before = page.checks();
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // the home page's check waits its turn
  await settle();
  await act(async () => navigate('/settings')); // left: that check given up before it began
  await settle();
  hold = false;
  await act(async () => checks.shift()?.()); // the job's 404's check: the same session, the job gone
  await settle();
  await page.wait(0);
  assert.equal(page.checks() - before, 1, 'the home page’s check, its request made once its turn came');
  assert.ok(page.events.includes(`check ${page.checks()} given up`), `recorded given up: ${page.events.join(', ')}`);
  assert.ok(!page.events.includes(`check ${page.checks()} answered`), 'not answered');
  assert.equal(page.checksOut(), 0);
  assert.equal(keptReceipts()[0]?.jobState?.state, 'gone');
});

test('ADR-085: a save’s job read 404 off the home page holds every read of it there; back home, the session checked, what it held is made and its job read afresh', async (t) => {
  // point 1 (the home page not showing: held all the same) and point 4: a refresh answered asks a read of its save while
  // its job is read; that read meets a 404 off the home page. Nothing of it is read there; back home, the session
  // checked, the hold is let go: the read held made at once (failed), its job, not known, read then (ADR-040)
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const page = await home(t, {
    statuses: [
      status('failed', failedAndStuck()),
      status('failed', [article('a', { status: 'failed', warnings: ['handler_error'] }), article('b')]),
    ],
    jobs: ['gone', job({ attempt: 1 })],
    jobHeld: (n) => (n === 1 ? jobOut : undefined),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // failed; its job read, its answer held
  await act(async () => page.button(AGAIN)?.click()); // b fetched again: 202, a read of its save asked
  await settle();
  assert.equal(page.refreshes.length, 1);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answerJob()); // 404, off the home page: held till it shows
  await settle();
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual(
      [page.gets.length, page.jobGets.length],
      [1, 1],
      `nothing of it read off the home page (${step} ms on)`,
    );
  }
  await act(async () => navigate('/')); // the session checked: the same
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets, [path(ID), path(ID)], 'the read held, made once back home');
  assert.equal(page.jobGets.length, 2, 'its job, not known, read afresh');
  assert.ok(page.button(zh['error.retry']), 'its job failed with attempts left: retried from here');
  assert.equal(page.checksOut(), 0);
});

test('ADR-085: a save’s job read 404 whose session check finds the same user in another session, the page not caught up: nothing of it read; back home, its save and its job read afresh', async (t) => {
  // point 2 (a check that does not count) and point 4: the check ends without saying the session is this one; the
  // page cannot take the other session yet (its own check not answered). Nothing of the receipt is read, its job not
  // asked again. Back home, the session checked: the page's session is another by then, the follower of the earlier
  // one replaced (what it held not that session's to read); its save (a refresh owed) and its job read afresh. Its
  // retry is offered only in the session that saved it (ADR-040): it can be put back
  const me = lin();
  let asked = 0;
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const page = await home(t, {
    users: [me],
    statuses: [
      status('failed', failedAndStuck()),
      status('failed', [article('a', { status: 'failed', warnings: ['handler_error'] }), article('b')]),
    ],
    jobs: ['gone', job({ attempt: 1 })],
    jobHeld: (n) => (n === 1 ? jobOut : undefined),
    // the refresh's check: this session; the 404's: another session's token; the page's own catching up: no answer;
    // then the page's session again
    me: () => (asked === 2 ? { ...me, csrf_token: 'another' } : me),
    meWait: () => ((asked += 1) === 3 ? Promise.reject(new Error('no answer')) : Promise.resolve()),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // failed; its job read, its answer held
  await act(async () => page.button(AGAIN)?.click()); // b fetched again (checked: this session): 202
  await settle();
  assert.equal(page.refreshes.length, 1);
  await act(async () => answerJob()); // 404: checked, another session of the same user; the page not caught up
  await settle();
  assert.equal(asked, 3);
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual(
      [page.gets.length, page.jobGets.length],
      [1, 1],
      `nothing read till the home page checks (${step} ms on)`,
    );
  }
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // the session checked: this page's
  await settle();
  await page.wait(0);
  assert.equal(asked, 4);
  assert.deepEqual(page.gets, [path(ID), path(ID)], 'its save read afresh once back home');
  assert.equal(page.jobGets.length, 2, 'its job, not known, read afresh');
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], zh['receipt.done']]);
  assert.equal(page.button(zh['error.retry']) === null, true);
});

// ------------------------------------------------------- ADR-085's fix unit, review round 1 (R1-F01 to R1-F06)

const THIRD_SAVE = '66666666-6666-4666-8666-000000000003'; // a save between two others
const PAGE_LINK = 'https://e.org/a';
const titledItem = (state: IngestionItem['status'], title: string) =>
  item({ status: state, resource_id: resource(1), resource_type: 'article', title });
const failedOf = (title: string) => ({
  ...titledItem('failed', title),
  id: 'b',
  warnings: ['handler_error'],
});
const failedTitled = { ...status('failed', [failedOf('页的标题')]), id: OTHER };
const otherInProgress = {
  ...status('processing', [{ ...failedOf('页的标题'), status: 'queued' as const, warnings: [] }]),
  id: OTHER,
};

/**
 * Saves of one page, the last failed, its job read failed: its retry asked, its answer held. The first's read, held
 * till then, gives the page's title; the two differ, and the last is read for it (in progress), as in the test of
 * ADR-085 point 3. `third`: a save between them, its read held till `releaseThird`. The session checks are held
 * while `flags.hold` (`checks`); while `flags.another`, the server says another session of the same user, and the
 * page's own check to catch up gets no answer. `jobHeld`: as home's. `refuse`: the save of that number (one more after
 * these) meets a 401; the same user signs in again after. `after`: the ingestion of a save made after those (the
 * last one's by default).
 */
async function retryOut(
  t: TestContext,
  {
    later,
    jobs,
    third,
    jobHeld,
    refuse,
    after = OTHER,
  }: {
    later: (IngestionStatus | 'fail' | 'gone')[];
    jobs: (Job | 'fail' | 'gone' | 'hang')[];
    third?: IngestionStatus;
    jobHeld?: (n: number) => Promise<void> | undefined;
    refuse?: number;
    after?: string;
  },
) {
  let releaseFirst = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  let releaseThird = () => {};
  const thirdOut = new Promise<void>((resolve) => (releaseThird = resolve));
  let answerRetry: (response: Response) => void = () => {};
  const checks: { resolve: () => void; reject: (error: Error) => void }[] = [];
  const flags = { hold: false, another: false };
  const user = lin();
  const saves = third ? [ID, THIRD_SAVE, OTHER] : [ID, OTHER];
  const page = await home(t, {
    users: [user, user],
    me: () => (flags.another ? { ...user, csrf_token: 'another' } : user),
    post: (_, n) => {
      if (n === refuse) return json(401, { error: { code: 'not_authenticated' } });
      const ingestion = saves[n - 1] ?? after;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    ...(jobHeld ? { jobHeld } : {}),
    held: (n) => (n === 1 ? first : third && n === 2 ? thirdOut : undefined),
    statuses: [
      { ...status('completed', [titledItem('succeeded', '页的标题')]), id: ID },
      ...(third ? [third] : []),
      { ...status('failed', [failedOf(PAGE_LINK)]), id: OTHER },
      otherInProgress,
      ...later,
    ],
    jobs,
    retried: () => new Promise<Response>((resolve) => (answerRetry = resolve)),
    meWait: () =>
      flags.another
        ? Promise.reject(new Error('no answer'))
        : flags.hold
          ? new Promise<void>((resolve, reject) => checks.push({ resolve, reject }))
          : Promise.resolve(),
  });
  for (let n = 0; n < saves.length; n += 1) {
    await page.type(PAGE_LINK);
    await page.enter();
    await page.wait(0); // the first's read held, and the one between's; the last failed, its job read failed
  }
  await act(async () => page.button(zh['error.retry'])?.click()); // the session checked at once; the retry out, held
  await settle();
  assert.equal(page.retries(), 1);
  await act(async () => releaseFirst()); // the first save's read, late: the page's title; the two differ
  await settle();
  await page.wait(0); // read through the last save: in progress
  const other = () => keptReceipts().find((r) => r.ingestion === OTHER);
  assert.equal(other()?.status?.status, 'processing');
  return { page, answerRetry: (r: Response) => answerRetry(r), checks, flags, releaseThird, other };
}

for (const ending of ['its retry answers 404', 'its check finds another session'] as const) {
  test(`R1-F01: a title pending while a save’s job 404 is checked, the check then ended (${ending}): the title is read once more`, async (t) => {
    // ADR-085 point 1 (the check counts as a read under way: a title waits for it) and point 3: a check out that ends
    // otherwise than by its own answer (its retry's 404: the job gone), or one that does not count (another session,
    // the page not caught up: the receipt held till the home page shows), leaves the title to be read once more, at
    // once: through that save once the job is gone, else through another
    const byRetry = ending === 'its retry answers 404';
    const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
    const { page, answerRetry, checks, flags, releaseThird, other } = await retryOut(t, {
      third,
      later: [
        failedTitled,
        byRetry ? failedTitled : { ...status('completed', [titledItem('succeeded', '页的标题')]), id: THIRD_SAVE },
      ],
      jobs: [job({ attempt: 1 }), 'gone'],
    });
    flags.hold = true;
    await page.wait(POLL_FIRST_MS); // read again: failed; its job read: 404, its check out
    assert.deepEqual([page.gets.length, page.jobGets.length, checks.length], [5, 2, 1]);
    await act(async () => releaseThird()); // the save between, late: the link for a title, the title pending again
    await settle();
    await page.wait(0);
    assert.equal(page.gets.length, 5, 'the title waits for the check, as for a read under way');
    if (byRetry) {
      await act(async () => answerRetry(json(404, { error: { code: 'not_found' } }))); // the job gone: the check void
    } else {
      flags.another = true;
      await act(async () => checks.shift()?.resolve()); // another session; the page cannot catch up
    }
    await settle();
    await page.wait(0);
    assert.deepEqual(page.gets.slice(5), [path(byRetry ? OTHER : THIRD_SAVE)], 'the title read once more');
    if (byRetry) {
      assert.equal(other()?.jobState?.state, 'gone');
      await act(async () => checks.shift()?.resolve()); // the check's answer, void: nothing
      await settle();
    }
    for (const step of [0, POLL_LATER_MS, POLL_SLOW_MS]) {
      await page.wait(step);
      assert.deepEqual([page.gets.length, page.jobGets.length], [6, 2], `read no more (${step} ms on)`);
    }
    assert.deepEqual(
      page.rows().map((row) => row.title),
      ['页的标题', '页的标题', '页的标题'],
    );
  });
}

for (const where of ['off the home page', 'its check finding another session'] as const) {
  test(`R1-F02: a save’s job read 404 held till the home page shows (${where}), its retry queued then: still held; back home, its job and its save read afresh`, async (t) => {
    // ADR-085 points 1, 3 and 4: a retry's answer voids only a check out. A 404 that waits for the home page (met off
    // it, or its check did not count) holds the receipt till then: what the retry's answer asks is kept, not read;
    // back home the recheck reads its job, then its save
    const off = where === 'off the home page';
    const { page, answerRetry, checks, flags, other } = await retryOut(t, {
      later: [failedTitled, otherInProgress],
      jobs: [job({ attempt: 1 }), 'gone', job({ state: 'queued', attempt: 2 })],
    });
    if (off) {
      await act(async () => navigate('/settings'));
      await settle();
    } else flags.hold = true;
    await page.wait(POLL_FIRST_MS); // read again: failed; its job read: 404
    if (!off) {
      flags.another = true;
      await act(async () => checks.shift()?.resolve()); // another session; the page cannot catch up
      await settle();
      flags.another = false;
      flags.hold = false;
    }
    assert.deepEqual([page.gets.length, page.jobGets.length], [4, 2]);
    await act(async () => answerRetry(json(202, { job_id: JOB, status_url: `/api/v1/jobs/${JOB}` }))); // queued
    await settle();
    assert.equal(other()?.recheck, 'save');
    for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS, POLL_SLOW_MS]) {
      await page.wait(step);
      assert.deepEqual([page.gets.length, page.jobGets.length], [4, 2], `nothing read till back home (${step} ms on)`);
    }
    if (!off) {
      await act(async () => navigate('/settings'));
      await settle();
    }
    await act(async () => navigate('/')); // the session checked: the same user's
    await settle();
    await page.wait(0);
    assert.deepEqual([page.gets.length, page.jobGets.length], [5, 3], 'its job read afresh (queued), then its save');
    assert.equal(other()?.recheck, null, 'the recheck at its end');
    assert.equal(other()?.status?.status, 'processing');
  });
}

test('R1-F03: a retried save’s job read 404 off the home page with a read of its save held (a refresh answered): back home, that read is made though the recheck’s job read fails', async (t) => {
  // ADR-085 point 4: the hold let go in the same session, what it held is made: the recheck reads its job first (503:
  // asked again in three seconds); the read held is not dropped for the recheck, and is made then. Failed, with its job
  // not known: its job read at once, then the recheck's read of its save ends the recheck
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const fetched = [article('a', { status: 'failed', warnings: ['handler_error'] }), article('b')];
  const page = await home(t, {
    statuses: [status('failed', failedAndStuck()), status('failed', fetched)],
    jobs: [job({ attempt: 1 }), 'gone', 'fail', job({ attempt: 2 })],
    jobHeld: (n) => (n === 2 ? jobOut : undefined),
    retried: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // failed: its job read, failed with attempts left
  await act(async () => buttonsNamed(page, AGAIN)[0]?.click()); // 409: rechecked, its job read again, held
  await settle();
  await page.wait(0);
  assert.equal(keptReceipts()[0]?.recheck, 'job');
  await act(async () => buttonsNamed(page, AGAIN)[0]?.click()); // b fetched again: 202, a read of its save asked
  await settle();
  assert.equal(page.refreshes.length, 1);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answerJob()); // 404 off the home page: held till it shows
  await settle();
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [1, 2], `nothing read off the home page (${step} ms on)`);
  }
  await act(async () => navigate('/')); // the same session: the recheck's job read afresh: 503
  await settle();
  assert.equal(page.jobGets.length, 3);
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'the read held, made after its job’s read failed, not three seconds on');
  await page.wait(0);
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 4], 'failed: its job read at once, then its save');
  assert.equal(keptReceipts()[0]?.recheck, null, 'the recheck at its end');
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], zh['receipt.done']]);
  for (const step of [POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [3, 4], `nothing more read (${step} ms on)`);
  }
});

for (const answered of [true, false]) {
  test(`R1-F05, closing check C01 as it was met: a retried save’s job read 404 with a read of its save held; the check ${answered ? 'the same' : 'not answered'}; its save in progress, then partial with its items’ own failures: the recheck still ends`, async (t) => {
    // the closing check's C01 sequence. Not answered: the read held (in progress: what was read of its job no longer
    // so) and the next (partial, its items' own failures: no job read asked by it) leave the recheck to its job asked
    // again three seconds on; then its save ends the recheck, and it can be put back. The same session: its job gone,
    // the recheck's read of its save (in progress) ends it; partial next
    let answerJob = () => {};
    const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
    const checks: { resolve: () => void; reject: (error: Error) => void }[] = [];
    let hold = false;
    const inProgress = status('processing', [article('a', { status: 'queued' }), article('b', { status: 'queued' })]);
    const partial = status('partial', [article('a', { status: 'failed', warnings: ['ITEM_FAILED'] }), article('b')]);
    const page = await home(t, {
      statuses: [status('failed', failedAndStuck()), inProgress, partial],
      jobs: [job({ attempt: 1 }), 'gone', job({ attempt: 2 })],
      jobHeld: (n) => (n === 2 ? jobOut : undefined),
      retried: () => json(409, { error: { code: 'invalid_state' } }),
      meWait: () =>
        hold ? new Promise<void>((resolve, reject) => checks.push({ resolve, reject })) : Promise.resolve(),
    });
    await page.type('https://e.org/a https://e.org/b 两篇');
    await page.enter();
    await page.wait(0);
    await act(async () => buttonsNamed(page, AGAIN)[0]?.click()); // 409: rechecked, its job read again, held
    await settle();
    await page.wait(0);
    await act(async () => buttonsNamed(page, AGAIN)[0]?.click()); // b fetched again: 202, a read of its save asked
    await settle();
    hold = true;
    await act(async () => answerJob()); // the job read: 404; its check out
    await settle();
    await page.wait(0);
    assert.deepEqual([page.gets.length, page.jobGets.length, checks.length], [1, 2, 1]);
    if (answered) {
      await act(async () => checks.shift()?.resolve()); // its job gone; the recheck's read of its save: in progress
      await settle();
      await page.wait(0);
      assert.equal(page.gets.length, 2);
      assert.equal(keptReceipts()[0]?.recheck, null, 'the recheck at its end');
      await page.wait(POLL_FIRST_MS); // partial
      assert.deepEqual([page.gets.length, page.jobGets.length], [3, 2]);
    } else {
      await act(async () => checks.shift()?.reject(new Error('no answer'))); // the read held at once; its job in 3 s
      await settle();
      assert.ok(page.events.includes(`check ${page.checks()} not answered`));
      await page.wait(0);
      assert.equal(page.gets.length, 2, 'the read held: in progress');
      await page.wait(POLL_FIRST_MS); // partial: no job read asked by it
      assert.deepEqual([page.gets.length, page.jobGets.length], [3, 2]);
      assert.equal(keptReceipts()[0]?.recheck, 'job');
      await page.wait(POLL_LATER_MS - POLL_FIRST_MS - 1);
      assert.equal(page.jobGets.length, 2, 'its job not before three seconds');
      await page.wait(1); // its job asked again: failed; then its save: the recheck ends
      await page.wait(0);
      assert.deepEqual([page.gets.length, page.jobGets.length], [4, 3]);
      assert.equal(keptReceipts()[0]?.recheck, null, 'the recheck at its end');
    }
    assert.ok(page.button(zh['receipt.restore']), 'its items failed for their own data: it can be put back');
    for (const step of [POLL_LATER_MS, POLL_SLOW_MS]) {
      await page.wait(step);
      assert.deepEqual(
        [page.gets.length, page.jobGets.length],
        answered ? [3, 2] : [4, 3],
        `nothing more read (${step} ms on)`,
      );
    }
  });
}

test('R1-F06: a save’s job read 404 checked while its retry is out, the check not answered (its job asked again in three seconds), then the retry 404: the job read asked again is dropped', async (t) => {
  // ADR-085 points 2 and 3: no answer, its job is asked again three seconds on; its retry's 404 says the job is gone
  // (jobGone): that read is dropped, and no job read is made after
  const { page, answerRetry, checks, flags, other } = await retryOut(t, {
    later: [failedTitled],
    jobs: [job({ attempt: 1 }), 'gone'],
  });
  flags.hold = true;
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read: 404, its check out
  assert.deepEqual([page.gets.length, page.jobGets.length, checks.length], [4, 2, 1]);
  await act(async () => checks.shift()?.reject(new Error('no answer'))); // its job asked again three seconds on
  await settle();
  assert.ok(page.events.includes(`check ${page.checks()} not answered`));
  await page.wait(POLL_LATER_MS - 1);
  assert.equal(page.jobGets.length, 2);
  await act(async () => answerRetry(json(404, { error: { code: 'not_found' } }))); // the job gone
  await settle();
  assert.equal(other()?.jobState?.state, 'gone');
  for (const step of [1, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [4, 2], `its job read no more (${step} ms on)`);
  }
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], zh['receipt.done']]);
});

// ------------------------------------------------- the round 1 fixes' mutants that survived (r1fix/mutants.log)

test('R1-F01: a title pending while a save’s job 404 is checked, its retry answered 409 then: the check void, the title read at once through another save; the recheck reads its job, then its save', async (t) => {
  // ADR-085 point 3: a retry's answer voids a check out, and a title it was to settle is looked at again then. The
  // recheck reads its job first (a read of its job settles no title), so another save showing the title is read now
  const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
  const { page, answerRetry, checks, flags, releaseThird, other } = await retryOut(t, {
    third,
    later: [
      failedTitled,
      { ...status('completed', [titledItem('succeeded', '页的标题')]), id: THIRD_SAVE },
      failedTitled,
    ],
    jobs: [job({ attempt: 1 }), 'gone', job({ attempt: 2 })],
  });
  flags.hold = true;
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read: 404, its check out
  assert.deepEqual([page.gets.length, page.jobGets.length, checks.length], [5, 2, 1]);
  await act(async () => releaseThird()); // the save between, late: the link for a title, the title pending again
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 5, 'the title waits for the check, as for a read under way');
  await act(async () => answerRetry(json(409, { error: { code: 'invalid_state' } }))); // to be read again: the check void
  await settle();
  assert.deepEqual(
    [page.gets.length, page.jobGets.length],
    [5, 3],
    'the recheck’s read of its job, made at once, answered: its save to be read',
  );
  await page.wait(0);
  assert.deepEqual(
    page.gets.slice(5),
    [path(THIRD_SAVE), path(OTHER)],
    'the title read at once through the save between (asked as the check went void), then the recheck’s read of its save',
  );
  assert.equal(other()?.recheck, null, 'the recheck at its end');
  await act(async () => checks.shift()?.resolve()); // the check's answer, void: nothing
  await settle();
  for (const step of [0, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [7, 3], `read no more (${step} ms on)`);
  }
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题', '页的标题'],
  );
});

test('R1-F02: a save’s job read 404 off the home page while its retry is out, a read of its save asked then (a refresh answered), then its retry 404: the read still held there; back home, made', async (t) => {
  // ADR-085 points 1 and 3: a 404 of its job met off the home page holds every read of that receipt till it shows; its
  // retry's 404 says the job is gone (jobGone) but lifts no hold waiting for the home page. Back home, the session
  // checked, the read held is made; its job, gone, is not read
  const cStuck = item({
    id: 'c',
    status: 'needs_action',
    warnings: ['FETCH_BLOCKED'],
    resource_id: resource(3),
    resource_type: 'article',
    title: 'https://e.org/c',
  });
  const failed = status('failed', [
    article('a', { status: 'failed', warnings: ['handler_error'] }),
    stuck('b'),
    cStuck,
  ]);
  const inProgress = status('processing', [
    article('a', { status: 'queued' }),
    article('b', { status: 'queued' }),
    cStuck,
  ]);
  const queued = () => json(202, { job_id: FETCH_JOB, status_url: `/api/v1/jobs/${FETCH_JOB}` });
  let answerRetry: (response: Response) => void = () => {};
  const answers: ((response: Response) => void)[] = [];
  const page = await home(t, {
    statuses: [failed, inProgress, failed, failed],
    jobs: [job({ attempt: 1 }), 'gone'],
    retried: () => new Promise<Response>((resolve) => (answerRetry = resolve)),
    refreshed: () => new Promise<Response>((resolve) => answers.push(resolve)),
  });
  await page.type('https://e.org/a https://e.org/b https://e.org/c 三篇');
  await page.enter();
  await page.wait(0); // failed: its job read, failed with attempts left
  assert.deepEqual([page.gets.length, page.jobGets.length], [1, 1]);
  await act(async () => buttonsNamed(page, AGAIN)[0]?.click()); // its retry asked, its answer held
  await settle();
  assert.equal(page.retries(), 1);
  for (let n = 0; n < 2; n += 1) {
    await act(async () => buttonsNamed(page, AGAIN)[0]?.click()); // b, then c, fetched again: answers held
    await settle();
  }
  assert.equal(page.refreshes.length, 2);
  await act(async () => answers[0]?.(queued())); // b's answered: its save read at once, in progress
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  await act(async () => navigate('/settings'));
  await settle();
  await page.wait(POLL_FIRST_MS); // read again off the home page: failed; its job read: 404, held till the home page
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 2]);
  await act(async () => answers[1]?.(queued())); // c's answered: a read of its save asked, held
  await settle();
  await act(async () => answerRetry(json(404, { error: { code: 'not_found' } }))); // the job gone
  await settle();
  const saved = () => keptReceipts()[0];
  assert.equal(saved()?.jobState?.state, 'gone');
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [3, 2], `nothing read off the home page (${step} ms on)`);
  }
  await act(async () => navigate('/')); // the session checked: the same user's
  await settle();
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [4, 2], 'the read held made; its job, gone, not read');
  for (const step of [POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [4, 2], `read no more (${step} ms on)`);
  }
});

// ------------------------------------------------------- ADR-085's fix unit, review round 2 (R2-F01 to R2-F04)

for (const answer of ['202', '409', '404'] as const) {
  test(`R2-F01: a title pending while a save’s job 404 is checked, the session ended by another save’s 401, its retry answered ${answer} then: nothing read signed out; back as the same user, read on`, async (t) => {
    // ADR-085 point 3: a retry's answer (or its 404) that comes in a session not checked asks nothing in it, a title
    // included; the home page reads on once the same user is back (point 4): the recheck reads its job, then its save,
    // the title read through the save between; the job gone (404), the title read through that save
    const gone = answer === '404';
    const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
    const titled = { ...status('completed', [titledItem('succeeded', '页的标题')]), id: THIRD_SAVE };
    const { page, answerRetry, checks, flags, releaseThird, other } = await retryOut(t, {
      third,
      refuse: 4,
      later: gone ? [failedTitled, failedTitled] : [failedTitled, titled, failedTitled],
      jobs: [job({ attempt: 1 }), 'gone', job({ attempt: 2 })],
    });
    flags.hold = true;
    await page.wait(POLL_FIRST_MS); // read again: failed; its job read: 404, its check out
    assert.deepEqual([page.gets.length, page.jobGets.length, checks.length], [5, 2, 1]);
    await act(async () => releaseThird()); // the save between, late: the title pending again, waiting for the check
    await settle();
    await page.wait(0);
    assert.equal(page.gets.length, 5);
    await page.type('https://e.org/c');
    await page.enter();
    await page.wait(0); // a fourth save meets a 401: the session ends
    assert.equal(page.bar() === null, true, 'signed out');
    const answers = {
      '202': json(202, { job_id: JOB, status_url: `/api/v1/jobs/${JOB}` }),
      '409': json(409, { error: { code: 'invalid_state' } }),
      '404': json(404, { error: { code: 'not_found' } }),
    };
    await act(async () => answerRetry(answers[answer]));
    await settle();
    for (const step of [0, POLL_LATER_MS, POLL_SLOW_MS]) {
      await page.wait(step);
      assert.deepEqual([page.gets.length, page.jobGets.length], [5, 2], `nothing read signed out (${step} ms on)`);
    }
    flags.hold = false;
    await page.signIn(); // the same user: the home page checks the session and reads on
    await page.wait(0);
    if (gone) {
      assert.deepEqual([page.gets.slice(5), page.jobGets.length], [[path(OTHER)], 2], 'the title read through it');
      assert.equal(other()?.jobState?.state, 'gone');
    } else {
      assert.deepEqual(
        [page.gets.slice(5), page.jobGets.length],
        [[path(THIRD_SAVE), path(OTHER)], 3],
        'its job read, then its save; the title read through the save between',
      );
      assert.equal(other()?.recheck, null, 'the recheck at its end');
    }
    for (const step of [POLL_LATER_MS, POLL_SLOW_MS]) {
      await page.wait(step);
      assert.deepEqual([page.gets.length, page.jobGets.length], gone ? [6, 2] : [7, 3], `read no more (${step} ms on)`);
    }
    assert.deepEqual(
      page
        .rows()
        .slice(1)
        .map((row) => row.title),
      ['页的标题', '页的标题', '页的标题'],
    );
  });
}

test('R2-F02: a retried save’s job read 404 off the home page with a read of its save held (a refresh answered); back home its job read still out, the home page shows again: that read is still made though the recheck’s job read fails', async (t) => {
  // ADR-085 point 4: a read a refresh's answer still owes is kept by the recheck each time the home page shows again,
  // not only the time its job's hold is let go: after the job's read, and before it when that one fails (503)
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const fetched = [article('a', { status: 'failed', warnings: ['handler_error'] }), article('b')];
  const page = await home(t, {
    statuses: [status('failed', failedAndStuck()), status('failed', fetched)],
    jobs: [job({ attempt: 1 }), 'gone', 'hang', 'fail', job({ attempt: 2 })],
    jobHeld: (n) => (n === 2 ? jobOut : undefined),
    retried: () => json(409, { error: { code: 'invalid_state' } }),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // failed: its job read, failed with attempts left
  await act(async () => buttonsNamed(page, AGAIN)[0]?.click()); // 409: rechecked, its job read again, held
  await settle();
  await page.wait(0);
  await act(async () => buttonsNamed(page, AGAIN)[0]?.click()); // b fetched again: 202, a read of its save asked
  await settle();
  assert.equal(page.refreshes.length, 1);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answerJob()); // 404 off the home page: held till it shows
  await settle();
  await act(async () => navigate('/')); // the same session: the recheck's job read afresh, no answer yet
  await settle();
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [1, 3], 'its job read first, its answer still out');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // again: the recheck reads its job afresh (503)
  await settle();
  assert.equal(page.jobGets.length, 4);
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'the read owed, made after its job’s read failed, not three seconds on');
  await page.wait(POLL_LATER_MS);
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 5], 'its job read three seconds on, then its save');
  assert.equal(keptReceipts()[0]?.recheck, null, 'the recheck at its end');
  for (const step of [POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [3, 5], `nothing more read (${step} ms on)`);
  }
});

test('R2-F03: a save’s job read 404 off the home page with a read of its save held (a refresh answered); back home, the hold let go: its job read though that read keeps failing (503)', async (t) => {
  // ADR-085 point 4: the hold let go in the same session, a failed save's job, not known, is read (first), whatever
  // comes of the read held: its retry offered again though its save cannot be read
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const page = await home(t, {
    statuses: [status('failed', failedAndStuck()), 'fail'],
    jobs: ['gone', job({ attempt: 1 })],
    jobHeld: (n) => (n === 1 ? jobOut : undefined),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // failed; its job read, its answer held
  await act(async () => page.button(AGAIN)?.click()); // b fetched again: 202, a read of its save asked
  await settle();
  assert.equal(page.refreshes.length, 1);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answerJob()); // 404, off the home page: held till it shows
  await settle();
  await act(async () => navigate('/')); // the session checked: the same
  await settle();
  await page.wait(0);
  assert.equal(page.jobGets.length, 2, 'its job, not known, read');
  assert.ok(
    page.events.indexOf('job 2') < page.events.indexOf('save 2'),
    'its job first, then the read held (ADR-085 point 4)',
  );
  assert.equal(page.gets.length, 2, 'the read held, made (503)');
  assert.ok(page.button(zh['error.retry']), 'its job failed with attempts left: retried from here');
  for (const step of [POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.equal(page.jobGets.length, 2, `its job read no more (${step} ms on)`);
  }
  assert.ok(page.gets.length > 2, 'its save read again in its hour');
});

test('R2-F04: a title left to settle while a save’s job is read, then that read 404 off the home page and the title settled through another save: back home, the read asked of it for the title is not made', async (t) => {
  // ADR-059 point 2 (a title read once more, once) and ADR-085 point 1: a read asked of a save only for a title waits
  // behind its job's read, then its 404's hold; once another save's read has settled the title, it is not made
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
  const { page, answerRetry, releaseThird, other } = await retryOut(t, {
    third,
    later: [failedTitled, { ...status('completed', [titledItem('succeeded', '页的标题')]), id: THIRD_SAVE }],
    jobs: [job({ attempt: 1 }), 'gone'],
    jobHeld: (n) => (n === 2 ? jobOut : undefined),
  });
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read, its answer held
  assert.deepEqual([page.gets.length, page.jobGets.length], [5, 2]);
  await act(async () => releaseThird()); // the save between, late: the title pending again
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 5, 'the title waits for the read asked of the last save, behind its job’s');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answerJob()); // 404 off the home page: held; the title read through the save between
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(5), [path(THIRD_SAVE)]);
  await act(async () => answerRetry(json(404, { error: { code: 'not_found' } }))); // the job gone; still held
  await settle();
  assert.equal(other()?.jobState?.state, 'gone');
  await act(async () => navigate('/')); // the session checked: the hold let go
  await settle();
  for (const step of [0, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [6, 2], `nothing more read (${step} ms on)`);
  }
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题', '页的标题'],
  );
});

test('R2-F04, round 2 follow-up: a read asked of a save for a title, then by its item’s refresh answered, behind its job’s read; that read 404 off the home page and the title settled through another save: back home, the read is made, the refresh owing it', async (t) => {
  // ADR-085 point 1: a read asked only for a title is not made once another save's read has settled it; asked for
  // something else as well (a refresh's answer, later than the title's ask), it is made, and the refresh ends with it
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
  // a page to fetch again (another resource's)
  const blockedToo = { ...status('failed', [failedOf('页的标题'), { ...stuck('b'), id: 'a' }]), id: OTHER };
  const { page, answerRetry, releaseThird, other } = await retryOut(t, {
    third,
    later: [blockedToo, { ...status('completed', [titledItem('succeeded', '页的标题')]), id: THIRD_SAVE }, blockedToo],
    jobs: [job({ attempt: 1 }), 'gone'],
    jobHeld: (n) => (n === 2 ? jobOut : undefined),
  });
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read, its answer held
  assert.deepEqual([page.gets.length, page.jobGets.length], [5, 2]);
  await act(async () => releaseThird()); // the save between, late: the title pending again
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 5, 'the title waits for the read asked of the last save, behind its job’s');
  await act(async () => buttonsNamed(page, AGAIN)[0]?.click()); // its item fetched again: 202, that read asked too
  await settle();
  await page.wait(0);
  assert.deepEqual([page.refreshes.length, page.retries(), page.gets.length], [1, 1, 5], 'still behind its job’s');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answerJob()); // 404 off the home page: held; the title read through the save between
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(5), [path(THIRD_SAVE)]);
  await act(async () => answerRetry(json(404, { error: { code: 'not_found' } }))); // the job gone; still held
  await settle();
  assert.equal(other()?.jobState?.state, 'gone');
  await act(async () => navigate('/')); // the session checked: the hold let go
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(6), [path(OTHER)], 'the read the refresh owes, made though the title is settled');
  assert.deepEqual(other()?.refreshing, [], 'the refresh ended by a read begun after its answer');
  for (const step of [POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [7, 2], `nothing more read (${step} ms on)`);
  }
});

test('ADR-085 point 4, round 2 follow-up: a title left to settle while a save’s job is read, its retry answered 409 meanwhile; that read 404 off the home page, the read through another save failing: back home, the read asked of it for the title is made after the recheck’s job read fails', async (t) => {
  // what the job's hold held in the session is still made for the recheck (ADR-085 point 4), a read asked for a
  // title included: after the recheck's job read, before it if that one fails (503: asked again three seconds on),
  // the title still pending (the read through the save between failed: that one read again a second on)
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
  const { page, answerRetry, releaseThird, other } = await retryOut(t, {
    third,
    later: [failedTitled, 'fail', failedTitled],
    jobs: [job({ attempt: 1 }), 'gone', 'fail'],
    jobHeld: (n) => (n === 2 ? jobOut : undefined),
  });
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read, its answer held
  assert.deepEqual([page.gets.length, page.jobGets.length], [5, 2]);
  await act(async () => releaseThird()); // the save between, late: the title pending again
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 5, 'the title waits for the read asked of the last save, behind its job’s');
  await act(async () => answerRetry(json(409, { error: { code: 'invalid_state' } }))); // rechecked: its job read out
  await settle();
  assert.equal(other()?.recheck, 'job');
  assert.deepEqual([page.gets.length, page.jobGets.length], [5, 2]);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answerJob()); // 404 off the home page: held; the title read through the save between: 503
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(5), [path(THIRD_SAVE)]);
  await act(async () => navigate('/')); // the same session: the recheck's job read afresh: 503
  await settle();
  assert.equal(page.jobGets.length, 3);
  await page.wait(0);
  assert.deepEqual(page.gets.slice(6), [path(OTHER)], 'the read held for the title, made after its job’s read failed');
  assert.equal(other()?.recheck, 'job', 'the recheck goes on: its job read again later');
});

// ------------------------------------------------------- ADR-085's fix unit, review round 3 (R3-F01 to R3-F05)

test('R3-F01: a save’s job read 404 with a read of its save asked (a refresh answered), its check out when another save meets a 401; back as the same user, the hold let go: its job read, then the read the refresh owes, though that job read fails', async (t) => {
  // ADR-085 point 4: a read a refresh's answer still owes is asked again in the new session (the session's change
  // dropped what was asked), after the job's read the hold's end asks: made though that read fails (503)
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const checks: { resolve: () => void; reject: (error: Error) => void }[] = [];
  let hold = false;
  const user = lin();
  const fetched = [article('a', { status: 'failed', warnings: ['handler_error'] }), article('b')];
  const page = await home(t, {
    users: [user, user],
    post: (_, n) =>
      n === 2
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(202, { ...RECEIPT, status_url: `/api/v1/ingestions/${ID}` }),
    statuses: [status('failed', failedAndStuck()), status('failed', fetched)],
    jobs: ['gone', 'fail', job({ attempt: 1 })],
    jobHeld: (n) => (n === 1 ? jobOut : undefined),
    meWait: () => (hold ? new Promise<void>((resolve, reject) => checks.push({ resolve, reject })) : Promise.resolve()),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // failed; its job read, its answer held
  await act(async () => page.button(AGAIN)?.click()); // b fetched again: 202, a read of its save asked
  await settle();
  assert.equal(page.refreshes.length, 1);
  hold = true;
  await act(async () => answerJob()); // 404: its check out, held
  await settle();
  assert.equal(checks.length, 1);
  await page.type('https://e.org/c');
  await page.enter();
  await page.wait(0); // a second save meets a 401: the session ends
  assert.equal(page.bar() === null, true, 'signed out');
  for (const step of [0, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step); // its check given up meanwhile
    assert.deepEqual([page.gets.length, page.jobGets.length], [1, 1], `nothing read signed out (${step} ms on)`);
  }
  hold = false;
  await page.signIn(); // the same user: the home page's check, the same; the hold let go
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'the read the refresh owes, made');
  assert.ok(page.events.indexOf('job 2') < page.events.indexOf('save 2'), 'after its job’s read (503)');
  const saved = () => keptReceipts().find((r) => r.ingestion === ID);
  assert.deepEqual(saved()?.refreshing, [], 'the refresh ended by that read');
  assert.equal(page.jobGets.length, 3, 'failed, its job not known: read at once (ADR-040)');
  assert.equal(saved()?.jobState?.state, 'failed', 'its job known');
  for (const step of [POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [2, 3], `nothing more read (${step} ms on)`);
  }
});

test('R3-F02: a title pending while a save’s job 404 is checked, the session ended by another save’s 401, its retry answered 404 then; back as the same user, a save made before the home page’s check is answered: nothing of the earlier saves read till it is', async (t) => {
  // ADR-085 point 3: what an earlier session saved is read only once the home page's check says the receipts are
  // this session's; a save made meanwhile is read at once, and a title to settle waits for the check
  const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
  const fifth = save(5);
  const other = item({
    status: 'succeeded',
    resource_id: resource(3),
    resource_type: 'article',
    title: 'https://e.org/c',
  });
  const { page, answerRetry, checks, flags, releaseThird } = await retryOut(t, {
    third,
    refuse: 4,
    after: fifth,
    later: [failedTitled, { ...status('completed', [other]), id: fifth }, failedTitled],
    jobs: [job({ attempt: 1 }), 'gone'],
  });
  flags.hold = true;
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read: 404, its check out
  assert.deepEqual([page.gets.length, page.jobGets.length, checks.length], [5, 2, 1]);
  await act(async () => releaseThird()); // the save between, late: the title pending again, waiting for the check
  await settle();
  await page.wait(0);
  await page.type('https://e.org/c');
  await page.enter();
  await page.wait(0); // a fourth save meets a 401: the session ends
  assert.equal(page.bar() === null, true, 'signed out');
  await act(async () => answerRetry(json(404, { error: { code: 'not_found' } }))); // the job gone; nothing asked
  await settle();
  for (const step of [0, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step); // its check given up meanwhile
    assert.equal(page.gets.length, 5, `nothing read signed out (${step} ms on)`);
  }
  await page.signIn(); // the same user: the home page's check, held
  assert.equal(checks.length, 2);
  await page.type('https://e.org/c');
  await page.enter(); // a fifth save, of this session: read at once; the title still waits for the check
  for (const step of [0, POLL_FIRST_MS]) {
    await page.wait(step);
    assert.deepEqual(page.gets.slice(5), [path(fifth)], `only this session’s save read (${step} ms on)`);
  }
  await act(async () => checks.at(-1)?.resolve()); // the home page's check: the same session
  await settle();
  await page.wait(0);
  assert.deepEqual(
    page.gets.slice(5),
    [path(fifth), path(OTHER)],
    'then the title read through the save whose job is gone',
  );
});

test('R3-F03: a title left to settle while a save’s job is read, its retry answered 409 meanwhile; that read 404 off the home page; back home, the recheck’s job read still out when the home page shows again: the read asked for the title still made after the next job read fails', async (t) => {
  // ADR-085 point 4: what the job's hold held in the session is kept by the recheck each time the home page shows
  // again till it is made, not only the time the hold is let go
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
  const { page, answerRetry, releaseThird, other } = await retryOut(t, {
    third,
    later: [failedTitled, 'fail', failedTitled],
    jobs: [job({ attempt: 1 }), 'gone', 'hang', 'fail'],
    jobHeld: (n) => (n === 2 ? jobOut : undefined),
  });
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read, its answer held
  assert.deepEqual([page.gets.length, page.jobGets.length], [5, 2]);
  await act(async () => releaseThird()); // the save between, late: the title pending again
  await settle();
  await page.wait(0);
  await act(async () => answerRetry(json(409, { error: { code: 'invalid_state' } }))); // rechecked: its job read out
  await settle();
  assert.equal(other()?.recheck, 'job');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answerJob()); // 404 off the home page: held; the title read through the save between: 503
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(5), [path(THIRD_SAVE)]);
  await act(async () => navigate('/')); // the same session: the recheck's job read afresh, no answer
  await settle();
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [6, 3]);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // again: the recheck reads its job afresh (503)
  await settle();
  assert.equal(page.jobGets.length, 4);
  await page.wait(0);
  assert.deepEqual(page.gets.slice(6), [path(OTHER)], 'the read held for the title, made after its job’s read failed');
});

test('R3-F04: a read asked only for a title that fails (503) is asked again for the title only: once another save’s read settles the title, it is not made', async (t) => {
  // ADR-085 point 1: the read through the save between fails off the home page; back home the title is settled
  // through the retried save (as the round 2 follow-up), whose job is read then and its save after it, the recheck's
  // end; the read the failed one asked a second on is not made, and that save is read no more
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
  const { page, answerRetry, releaseThird, other } = await retryOut(t, {
    third,
    later: [failedTitled, 'fail', failedTitled, failedTitled],
    jobs: [job({ attempt: 1 }), 'gone', 'fail', job({ attempt: 2 })],
    jobHeld: (n) => (n === 2 ? jobOut : undefined),
  });
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read, its answer held
  await act(async () => releaseThird()); // the save between, late: the title pending again
  await settle();
  await page.wait(0);
  await act(async () => answerRetry(json(409, { error: { code: 'invalid_state' } }))); // rechecked: its job read out
  await settle();
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answerJob()); // 404 off the home page: held; the title read through the save between: 503
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(5), [path(THIRD_SAVE)]);
  await act(async () => navigate('/')); // the recheck's job read afresh: 503; the read held for the title made
  await settle();
  await page.wait(0); // failed, its job not known: read at once (attempt 2); the recheck's read of its save next
  assert.deepEqual([page.gets.slice(6), page.jobGets.length], [[path(OTHER)], 4]);
  await page.wait(0);
  assert.deepEqual(page.gets.slice(7), [path(OTHER)]);
  assert.equal(other()?.recheck, null, 'the recheck at its end');
  await page.wait(POLL_FIRST_MS);
  assert.equal(page.gets.length, 8, 'the save between not read again for the title settled');
  for (const step of [POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [8, 4], `nothing more read (${step} ms on)`);
  }
});

test('R3-F05: a retry’s 404 while its job read is out, a read of its save asked meanwhile (a title to settle): that job read given up, then that read made at once', async (t) => {
  // fix unit round 5 R5-F01's rewrite kept: the job found gone gives up the read of it under way, and the next read
  // asked is made at once (one read at a time); the job read's answer, late, is not taken
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
  const { page, answerRetry, releaseThird, other } = await retryOut(t, {
    third,
    later: [failedTitled, failedTitled],
    jobs: [job({ attempt: 1 }), job({ attempt: 1 })],
    jobHeld: (n) => (n === 2 ? jobOut : undefined),
  });
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read, its answer held
  assert.deepEqual([page.gets.length, page.jobGets.length], [5, 2]);
  await act(async () => releaseThird()); // the title pending again: a read of the last save asked, behind its job's
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 5);
  await act(async () => answerRetry(json(404, { error: { code: 'not_found' } }))); // the job gone
  await settle();
  await page.wait(0);
  assert.equal(other()?.jobState?.state, 'gone');
  const from = page.events.indexOf('job 2');
  assert.deepEqual(
    page.events.slice(from).filter((e) => e === 'job 2' || e === 'job 2 given up' || /^save \d+$/.test(e)),
    ['job 2', 'job 2 given up', 'save 6'],
    'its job read given up, then the read asked made',
  );
  assert.deepEqual(page.gets.slice(5), [path(OTHER)]);
  await act(async () => answerJob()); // that job read's answer, late: not taken
  await settle();
  await page.wait(0);
  assert.equal(other()?.jobState?.state, 'gone', 'its answer not taken');
  for (const step of [0, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [6, 2], `read no more (${step} ms on)`);
  }
});

test('R3-F01 follow-up: a refresh answered, the read it owes under way when the home page shows again: not asked once more, made once', async (t) => {
  // ADR-085 point 4: a refresh's answer owes one read begun after it; one under way is that read, the home page showing
  // again asks none after it
  let answerSave = () => {};
  const saveOut = new Promise<void>((resolve) => (answerSave = resolve));
  const fetched = [article('a', { status: 'failed', warnings: ['handler_error'] }), article('b')];
  const page = await home(t, {
    statuses: [status('failed', failedAndStuck()), status('failed', fetched)],
    jobs: [job({ attempt: ATTEMPTS_MAX })], // its attempts spent: no retry
    held: (n) => (n === 2 ? saveOut : undefined),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // failed; its job read: failed, no attempts left
  assert.deepEqual([page.gets.length, page.jobGets.length], [1, 1]);
  await act(async () => page.button(AGAIN)?.click()); // b fetched again: 202, a read of its save asked
  await settle();
  await page.wait(0); // that read made, its answer held
  assert.deepEqual([page.refreshes.length, page.gets.length], [1, 2]);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // the same session: the read owed still under way
  await settle();
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'not asked once more while it is under way');
  await act(async () => answerSave());
  await settle();
  const saved = () => keptReceipts().find((r) => r.ingestion === ID);
  assert.deepEqual(saved()?.refreshing, [], 'the refresh ended by that read');
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [2, 1], `nothing more read (${step} ms on)`);
  }
});

test('R3-F02 follow-up: back as the same user, a title pending between two saves made before the home page’s check is answered: read once more through the later of them at once', async (t) => {
  // ADR-085 point 3: what this session saved is read in it before the home page's check, a read for a title included;
  // only an earlier session's receipts wait for the check
  let releaseFirst = () => {};
  const firstOut = new Promise<void>((resolve) => (releaseFirst = resolve));
  const checks: { resolve: () => void; reject: (error: Error) => void }[] = [];
  let hold = false;
  const user = lin();
  const ingestions = [ID, OTHER];
  const page = await home(t, {
    users: [user, user],
    post: (_, n) => {
      if (n === 1) return json(401, { error: { code: 'not_authenticated' } });
      const ingestion = ingestions[n - 2] ?? OTHER;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? firstOut : undefined),
    statuses: [
      { ...status('completed', [titledItem('succeeded', '页的标题')]), id: ID },
      { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: OTHER },
      { ...status('completed', [titledItem('succeeded', '页的标题')]), id: OTHER },
    ],
    meWait: () => (hold ? new Promise<void>((resolve, reject) => checks.push({ resolve, reject })) : Promise.resolve()),
  });
  await page.type('https://e.org/c');
  await page.enter();
  await page.wait(0); // a save meets a 401: the session ends
  assert.equal(page.bar() === null, true, 'signed out');
  hold = true;
  await page.signIn(); // the same user: the home page's check, held
  assert.equal(checks.length, 1);
  for (let n = 0; n < ingestions.length; n += 1) {
    await page.type(PAGE_LINK);
    await page.enter();
    await page.wait(0); // the first's read held; the second's answered: the link as its title
  }
  assert.deepEqual(page.gets, [path(ID), path(OTHER)]);
  await act(async () => releaseFirst()); // the first's read, late: the page's title; the two differ
  await settle();
  await page.wait(0);
  assert.deepEqual(
    page.gets,
    [path(ID), path(OTHER), path(OTHER)],
    'read once more through the later save, the check still out',
  );
  assert.deepEqual(
    page.rows().map((row) => row.title),
    ['页的标题', '页的标题'],
  );
  await act(async () => checks.at(-1)?.resolve()); // the home page's check: the same session
  await settle();
  for (const step of [0, POLL_FIRST_MS, POLL_LATER_MS]) {
    await page.wait(step);
    assert.equal(page.gets.length, 3, `nothing more read (${step} ms on)`);
  }
});

test('R3-F01 follow-up: a retried save’s job read 404 with a read of its save asked (a refresh answered), its check out when another save meets a 401; back as the same user, the recheck reads its job, then the read the refresh owes, though that job read fails', async (t) => {
  // ADR-085 point 4: the recheck keeps a read a refresh's answer still owes though the session's change dropped what
  // was asked: after its job's read, and before it when that one fails (503)
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const checks: { resolve: () => void; reject: (error: Error) => void }[] = [];
  let hold = false;
  const user = lin();
  const fetched = [article('a', { status: 'failed', warnings: ['handler_error'] }), article('b')];
  const page = await home(t, {
    users: [user, user],
    post: (_, n) =>
      n === 2
        ? json(401, { error: { code: 'not_authenticated' } })
        : json(202, { ...RECEIPT, status_url: `/api/v1/ingestions/${ID}` }),
    statuses: [status('failed', failedAndStuck()), status('failed', fetched)],
    jobs: [job({ attempt: 1 }), 'gone', 'fail', job({ attempt: 2 })],
    jobHeld: (n) => (n === 2 ? jobOut : undefined),
    retried: () => json(409, { error: { code: 'invalid_state' } }),
    meWait: () => (hold ? new Promise<void>((resolve, reject) => checks.push({ resolve, reject })) : Promise.resolve()),
  });
  await page.type('https://e.org/a https://e.org/b 两篇');
  await page.enter();
  await page.wait(0); // failed: its job read, failed with attempts left
  await act(async () => buttonsNamed(page, AGAIN)[0]?.click()); // 409: rechecked, its job read again, held
  await settle();
  await page.wait(0);
  await act(async () => buttonsNamed(page, AGAIN)[0]?.click()); // b fetched again: 202, a read of its save asked
  await settle();
  assert.equal(page.refreshes.length, 1);
  hold = true;
  await act(async () => answerJob()); // 404: its check out, held
  await settle();
  assert.equal(checks.length, 1);
  await page.type('https://e.org/c');
  await page.enter();
  await page.wait(0); // a second save meets a 401: the session ends
  assert.equal(page.bar() === null, true, 'signed out');
  for (const step of [0, POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step); // its check given up meanwhile
    assert.deepEqual([page.gets.length, page.jobGets.length], [1, 2], `nothing read signed out (${step} ms on)`);
  }
  hold = false;
  await page.signIn(); // the same user: the home page's check, the same; the recheck reads its job afresh (503)
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'the read the refresh owes, made after its job’s read failed');
  assert.ok(page.events.indexOf('job 3') < page.events.indexOf('save 2'));
  const saved = () => keptReceipts().find((r) => r.ingestion === ID);
  assert.deepEqual(saved()?.refreshing, [], 'the refresh ended by that read');
  assert.equal(page.jobGets.length, 4, 'failed, its job not known: read at once (ADR-040)');
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 4], 'then the recheck’s read of its save');
  assert.equal(saved()?.recheck, null, 'the recheck at its end');
  for (const step of [POLL_LATER_MS, POLL_SLOW_MS]) {
    await page.wait(step);
    assert.deepEqual([page.gets.length, page.jobGets.length], [3, 4], `nothing more read (${step} ms on)`);
  }
});

// ------------------------------------------- ADR-085's fix unit, closing check (C01, C02): fail on c872993a

test('closing C02: the title settled before the home page shows again, the recheck’s read of its save asked once its job is read, the home page showing again before that read is made: the recheck begun again reads its job first, and its save only after that job read', async (t) => {
  // ADR-085 point 4 keeps the read a job's hold held till it is made; the read the recheck asks once its job is read is
  // not such a read: begun again, the recheck reads its job afresh, and its save after it (not after that read fails)
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  let answerNext = () => {};
  const nextOut = new Promise<void>((resolve) => (answerNext = resolve));
  const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
  const { page, answerRetry, releaseThird, other, flags, checks } = await retryOut(t, {
    third,
    later: [failedTitled, third, failedTitled],
    jobs: [job({ attempt: 1 }), 'gone', job({ attempt: 2 }), 'fail', job({ attempt: 2 })],
    jobHeld: (n) => (n === 2 ? jobOut : n === 3 ? nextOut : undefined),
  });
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read, its answer held
  assert.deepEqual([page.gets.length, page.jobGets.length], [5, 2]);
  await act(async () => releaseThird()); // the save between, late: the title pending again
  await settle();
  await page.wait(0);
  await act(async () => answerRetry(json(409, { error: { code: 'invalid_state' } }))); // rechecked: its job read out
  await settle();
  assert.equal(other()?.recheck, 'job');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answerJob()); // 404 off the home page: held; the title read through the save between: settled
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(5), [path(THIRD_SAVE)]);
  await act(async () => navigate('/')); // the same session: the recheck's job read afresh, its answer held
  await settle();
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [6, 3]);
  await act(async () => navigate('/settings'));
  await settle();
  flags.hold = true;
  await act(async () => navigate('/')); // the home page's check held
  await settle();
  await act(async () => answerNext()); // its job read: the recheck's read of its save asked, at once (a timer)
  await settle();
  assert.equal(other()?.recheck, 'save');
  assert.equal(checks.length, 1);
  await act(async () => checks[0]?.resolve()); // answered before that timer runs: the recheck begun again
  await settle();
  assert.deepEqual([page.gets.length, page.jobGets.length, other()?.recheck], [6, 4, 'job']); // its job: 503
  await page.wait(0);
  assert.equal(page.gets.length, 6, 'no read of its save before its job is read');
  await page.wait(POLL_LATER_MS); // its job asked again, read
  assert.equal(page.jobGets.length, 5);
  await page.wait(0);
  assert.deepEqual(page.gets.slice(6), [path(OTHER)], 'its save read after its job, the recheck’s end');
  assert.equal(other()?.recheck, null);
});

test('closing C01: a failed save’s job 404 met two seconds before its hour ends, its check not answered; its read asked only for a title fails, and another save settles the title: back home past its hour, its job, not known, is read (ADR-040), and it is not read for the title', async (t) => {
  // a read asked only for a title, its backoff due past the hour, does not stand in for its job's read: the home page
  // showing again reads a failed save's job not known (ADR-040), and the title read is not made once settled
  let releaseFirst = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  let noAnswer = false;
  const ingestions = [ID, OTHER, save(3)];
  const going = {
    ...status('processing', [
      titledItem('processing', '页的标题'),
      item({ id: 'x', status: 'processing', title: 'https://e.org/x' }),
    ]),
    id: ID,
  };
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = ingestions[n - 1] ?? ID;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 3 ? first : undefined),
    statuses: [
      going,
      { ...status('processing', [item({ id: 'b', status: 'processing', title: PAGE_LINK })]), id: OTHER },
      going, // the first save's read two seconds before its hour ends, held: it overlaps the next
      { ...status('failed', [failedOf(PAGE_LINK)]), id: OTHER }, // its job read 404, the check not answered
      'fail', // the read asked for the title: 503
      { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: save(3) }, // a later save: settled
      going,
    ],
    jobs: ['gone', job({ attempt: 1 })],
    meWait: () => (noAnswer ? Promise.reject(new Error('no answer')) : Promise.resolve()),
  });
  await page.type(`${PAGE_LINK} https://e.org/x`);
  await page.enter();
  await page.wait(0);
  await page.type(PAGE_LINK);
  await page.enter();
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  await page.later(POLL_FOR_MS - 2500);
  noAnswer = true;
  await page.wait(POLL_FIRST_MS); // both read: the first's held; the second failed, its job read: 404, not answered
  await page.wait(0);
  noAnswer = false;
  assert.deepEqual([page.gets.length, page.jobGets.length, page.checks()], [4, 1, 1]);
  await act(async () => releaseFirst()); // late: the two titles differ, pending; read for it through the failed save
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(4), [path(OTHER)], 'read for the title: 503, asked again for it in half a minute');
  await page.type(PAGE_LINK);
  await page.enter();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(5), [path(save(3))], 'a later save’s read settles the title');
  await page.wait(3000); // both saves past their hour
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  assert.equal(page.jobGets.length, 2, 'its job, not known, read as the home page shows again (ADR-040)');
  await page.wait(POLL_SLOW_MS);
  assert.equal(page.gets.filter((p) => p === path(OTHER)).length, 3, 'not read for the title settled');
  assert.equal(page.jobGets.length, 2);
  assert.ok(page.button(zh['error.retry']), 'its retry offered again');
});

// ----------------------------------------- ADR-086: the following, its events interleaved at random (fixed seeds)

/** mulberry32: numbers in [0, 1), the same ones for the same seed. */
function generator(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let x = Math.imul(a ^ (a >>> 15), a | 1);
    x ^= x + Math.imul(x ^ (x >>> 7), x | 61);
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}
const jobOf = (n: number) => `88888888-8888-4888-8888-${String(n).padStart(12, '0')}`;
const ENDS: readonly string[] = ['completed', 'partial', 'failed', 'cancelled'];
const TITLES = ['页的标题', PAGE_LINK] as const;

/**
 * One run of the home page's receipts, its events drawn from `seed`: saves of one page's link (their rows share a
 * resource, its title read two ways), status reads answered in any order (in progress, done, failed, 503, 404), the
 * session check answered or not, retries answered 202, 409 or 404, the clock moved on with timers run or not (a page
 * asleep, or to just before a receipt's hour ends), the home page left and shown again. Only what holds whatever came
 * before (ADR-086 acceptance, plan one): after each event no receipt has two reads out (ADR-059 point 2); at the end,
 * each time the home page shows, each past its hour is followed an hour more; each retry offered is asked once, each
 * click of the clicked receipt's own job, its answer taken and the read it asks made; back home, each retried one
 * rechecked to its end, and none to be read stalls (ADR-040). When a read comes (a backoff,
 * a job queued again, the end of an hour) is for the deterministic cases below. What breaks any of these, with the
 * events that led to it.
 */
async function interleaved(t: TestContext, seed: number, steps = 40): Promise<string[]> {
  const next = generator(seed);
  const pick = <T,>(xs: readonly T[]): T => xs[Math.floor(next() * xs.length)] as T;
  const broken: string[] = [];
  const log: string[] = [];
  const pending: (Read & { answer: (a: IngestionStatus | Job | 'fail' | 'gone') => void; seq: number })[] = [];
  const saves = new Map<string, number>(); // each save's ingestion and job: which save it is
  const retries: { path: string; status: 202 | 409 | 404 }[] = []; // each retry asked: its path, its answer
  const begun: { kind: 'save' | 'job'; n: number }[] = []; // each read begun, in order (its place: its seq)
  let me: 'same' | 'none' = 'same';
  let away = false;
  const titled = (state: IngestionItem['status']) => titledItem(state, pick(TITLES));
  const page = await home(t, {
    post: (_, n) => {
      saves.set(save(n), n);
      saves.set(jobOf(n), n);
      return json(202, {
        ingestion_id: save(n),
        job_id: jobOf(n),
        status: 'accepted',
        status_url: `/api/v1/ingestions/${save(n)}`,
      });
    },
    answer: (read) =>
      new Promise((answer) => {
        const n = saves.get(read.of);
        if (pending.some((p) => saves.get(p.of) === n && !p.signal?.aborted))
          broken.push(`save ${n}: a read begun while another is out (${log.join(' ')})`);
        // a job's read is of the receipt's job, a save's of its save, the path whole: nothing after it (plan one,
        // round 2 R2-F03; round 3 R3-F02: not its retry's path)
        const whole = read.kind === 'job' ? `/jobs/${jobOf(n ?? 0)}` : `/ingestions/${save(n ?? 0)}`;
        if (read.path !== whole)
          broken.push(`save ${n}: a read of its ${read.kind} asked as ${read.path} (${log.join(' ')})`);
        pending.push({ ...read, answer, seq: begun.length });
        begun.push({ kind: read.kind, n: n ?? 0 });
      }),
    meWait: () => (me === 'same' ? Promise.resolve() : Promise.reject(new Error('no answer'))),
    // each request, from the page's first, is one of those these cases have it make, its url as asked whole, under
    // /api/v1 once: the session's, the settings page's, a save, and the four of a save made, which name a save made
    // (closing C01; final diff review F01: the url as asked, an id of no save made not taken for save 0's; fix unit
    // round 1 R1-F01: none other, a path not split from its id nor the first request let by)
    seen: (method, url) => {
      const n = saves.get(/^\/api\/v1\/(?:ingestions|jobs)\/([^/]+)/.exec(url)?.[1] ?? '');
      const known = [
        'GET /api/v1/auth/me',
        'GET /api/v1/settings/preferences',
        'POST /api/v1/ingestions',
        ...(n === undefined
          ? []
          : [
              `GET /api/v1/ingestions/${save(n)}`,
              `GET /api/v1/jobs/${jobOf(n)}`,
              `POST /api/v1/jobs/${jobOf(n)}/retry`,
            ]),
      ];
      if (!known.includes(`${method} ${url}`)) broken.push(`a request ${method} ${url} (${log.join(' ')})`);
    },
    retried: (_, path) => {
      const status = pick([202, 202, 409, 404] as const);
      retries.push({ path, status });
      if (status === 202) return json(202, {});
      return status === 409
        ? json(409, { error: { code: 'invalid_state' } })
        : json(404, { error: { code: 'not_found' } });
    },
  });
  const answerSave = (of: string): IngestionStatus | 'fail' | 'gone' =>
    pick([
      () => ({
        ...status('processing', [titled('processing'), item({ id: 'x', status: 'processing', title: 'x' })]),
        id: of,
      }),
      () => ({ ...status('processing', [titled('processing')]), id: of }),
      () => ({ ...status('completed', [titled('succeeded')]), id: of }),
      () => ({ ...status('failed', [failedOf(pick(TITLES))]), id: of }),
      () => ({ ...status('failed', [failedOf(pick(TITLES))]), id: of }),
      () => 'fail' as const,
      () => 'fail' as const,
      () => 'gone' as const,
    ])();
  // each job's answers carry its receipt's number (1 to 3: a failed one's retry still offered) as their attempt, so a
  // receipt that took another's answer is seen (plan one, round 3 R3-F01)
  const answerJob = (of: string): Job | 'fail' | 'gone' => {
    const attempt = saves.get(of) ?? 0;
    return pick<() => Job | 'fail' | 'gone'>([
      () => job({ id: of, attempt }),
      () => job({ id: of, attempt }),
      () => job({ id: of, state: 'running', attempt, error_code: null }),
      () => job({ id: of, state: 'succeeded', attempt, error_code: null }),
      () => 'fail',
      () => 'gone',
    ])();
  };
  /** Each receipt keeps its own answers: its status its save's, its job's state its job's (by its attempt; a job gone
   * has none). A read is told by its path alone; the answer's receipt is what shows which one asked (R3-F01). */
  const owned = () => {
    for (const r of keptReceipts()) {
      const n = saves.get(r.ingestion ?? '');
      if (n === undefined) continue;
      if (r.status && r.status.id !== r.ingestion)
        broken.push(`save ${n}: keeps the status of ${r.status.id} (${log.join(' ')})`);
      if (r.jobState && r.jobState.state !== 'gone' && r.jobState.attempt !== n)
        broken.push(`save ${n}: keeps a job state of attempt ${r.jobState.attempt}, another's (${log.join(' ')})`);
    }
  };
  const answerOne = async (k: number, how: (read: Read) => IngestionStatus | Job | 'fail' | 'gone') => {
    const [read] = pending.splice(k, 1);
    if (!read) return;
    const given = read.signal?.aborted ?? false;
    const a = how(read);
    await act(async () => read.answer(a));
    await settle();
    owned();
    // an answer to a read still out is kept by its receipt, as it came (closing C02): a job's state and attempt, a
    // save's status (a receipt gone meanwhile keeps nothing)
    const n = saves.get(read.of);
    const r = keptReceipts().find((x) => x.ingestion === save(n ?? 0));
    if (given || !r || typeof a !== 'object') return;
    if ('state' in a && (r.jobState?.state !== a.state || r.jobState.attempt !== a.attempt))
      broken.push(`save ${n}: its job answered ${a.state}, not kept (${log.join(' ')})`);
    if ('status' in a && r.status?.status !== a.status)
      broken.push(`save ${n}: its save answered ${a.status}, not kept (${log.join(' ')})`);
  };
  const go = async (to: string) => {
    await act(async () => navigate(to));
    await settle();
    away = to !== '/';
  };
  const events = [
    'save',
    'answer',
    'answer',
    'answer',
    'tick',
    'tick',
    'asleep',
    'edge',
    'leave',
    'home',
    'me',
    'retry',
  ];
  const t0 = Date.now();
  const trace = (what: string) => {
    if (!process.env.RECEIPTS_TRACE) return;
    const states = keptReceipts().map(
      (r) =>
        `#${saves.get(r.ingestion ?? '')} ${r.status?.status ?? '-'} job=${r.jobState?.state ?? '-'} left=${r.deadline - Date.now()} re=${r.recheck ?? '-'}`,
    );
    console.log(
      `TRACE ${Date.now() - t0} ${what} | ${states.join(' ; ')} | events: ${page.events.slice(-6).join(', ')}`,
    );
  };
  for (let step = 0; step < steps; step += 1) {
    const event = pick(events);
    log.push(event);
    trace(
      `> ${event} me=${me} away=${away} pending=${pending.map((p) => `${p.kind}${saves.get(p.of)}${p.signal?.aborted ? 'x' : ''}`).join(',')}`,
    );
    if (event === 'save' && !away && saves.size < 6) {
      await page.type(PAGE_LINK);
      await page.enter();
    } else if (event === 'answer' && pending.length > 0) {
      await answerOne(Math.floor(next() * pending.length), (read) => {
        const answer = read.kind === 'save' ? answerSave(read.of) : answerJob(read.of);
        trace(
          `  answer ${read.kind}${saves.get(read.of)} -> ${typeof answer === 'string' ? answer : 'state' in answer ? answer.state : answer.status}`,
        );
        return answer;
      });
    } else if (event === 'tick')
      await page.wait(pick([0, POLL_FIRST_MS, POLL_LATER_MS, CHECK_AGAIN_MS, READ_WAIT_MS, POLL_SLOW_MS]));
    else if (event === 'asleep') await page.later(pick([POLL_SLOW_MS, POLL_FAST_FOR_MS]));
    else if (event === 'edge') {
      const r = pick(keptReceipts());
      const left = r ? r.deadline - Date.now() : 0;
      if (left > POLL_LATER_MS) await page.later(left - pick([POLL_LATER_MS, 2000, 500]));
    } else if (event === 'leave' && !away) await go('/settings');
    else if (event === 'home' && away) await go('/');
    else if (event === 'me') me = me === 'same' ? 'none' : 'same';
    else if (event === 'retry' && !away) {
      const button = page.button(zh['error.retry']);
      if (button) {
        await act(async () => button.click());
        await settle();
      }
    }
  }
  const AGAIN_STATES = ['queued', 'retry_wait', 'running'];
  /** Each receipt to be read as the home page shows, by its state now: its job, its save, or both. */
  const owed = (at: number) =>
    keptReceipts()
      .filter((r) => r.phase === 'saved' && r.ingestion !== null && !readNoMore(r.id) && !r.retrying)
      .map((r) => {
        const state = r.status?.status ?? null;
        const job = r.jobState?.state ?? null;
        const queued = state === 'failed' && job !== null && AGAIN_STATES.includes(job);
        const stale =
          state === 'failed' &&
          job !== null &&
          job !== 'failed' &&
          job !== 'gone' &&
          !queued &&
          (r.status?.items.some((i) => i.status === 'failed' && !i.warnings.includes('ITEM_FAILED')) ?? false);
        const recheck = r.recheck !== null;
        return {
          n: saves.get(r.ingestion ?? '') ?? 0,
          recheck,
          job: (state === 'failed' && r.jobState === null) || recheck,
          save: state === null || !ENDS.includes(state) || queued || stale || recheck,
          deadline: r.deadline <= at ? at + POLL_FOR_MS : r.deadline, // an hour more from now, past its hour
          past: r.deadline <= at,
        };
      })
      .filter((o) => o.job || o.save);
  /** As the home page shows at `at`: each owed past its hour followed an hour more (its deadline moved on). */
  const longer = (what: ReturnType<typeof owed>, at: number, when: string) => {
    for (const o of what) {
      const r = keptReceipts().find((x) => x.ingestion === save(o.n));
      if (o.past && r?.deadline !== at + HOUR)
        broken.push(`save ${o.n}: past its hour, not followed exactly an hour more ${when} (${log.join(' ')})`);
    }
  };
  // the home page shown again in the same session, its check answered (one not answered keeps the receipts out of
  // sight till the page asks again): each owed past its hour followed an hour more as it shows, as known before it
  // shows (plan one, round 1 R1-F03)
  me = 'same';
  await go('/settings');
  const shownAt = Date.now();
  const before = owed(shownAt);
  await go('/');
  await page.wait(0);
  longer(before, shownAt, 'as the home page shows to retry');
  // Each receipt offering a retry (ADR-040: a failed save, its job failed for the job's sake with attempts left, within
  // a day of its first try; plan one, round 1 R1-F05) has it shown, the latest save's first: one of those shown
  // clicked at a time, at random, asks exactly one retry, of the job of the receipt clicked (R1-F01); each is retried
  // once. Each answer taken with no other showing of the home page (R1-F02): none left retrying nor offering a retry
  // again; queued (202), its save read; a 409, its job (a read of it out already, made before, ended first); a 404, its
  // job gone (ADR-085)
  const offering = () =>
    keptReceipts().filter(
      (r) =>
        r.phase === 'saved' &&
        r.status?.status === 'failed' &&
        r.jobState?.state === 'failed' &&
        r.jobState.attempt < ATTEMPTS_MAX &&
        r.status.items.some((i) => i.status === 'failed' && !i.warnings.includes('ITEM_FAILED')) &&
        Date.now() - r.first < DAY_MS &&
        !r.retrying &&
        r.recheck === null,
    );
  const retryButtons = () =>
    [...(page.section()?.querySelectorAll('button') ?? [])].filter((b) => b.textContent === zh['error.retry']);
  const offers = offering().map((r) => saves.get(r.ingestion ?? '') ?? 0);
  const clicked: { n: number; status: number; from: number; out: boolean }[] = [];
  const retriedFrom = retries.length;
  for (let k = 0; ; k += 1) {
    const now = offering();
    const buttons = retryButtons();
    if (buttons.length !== now.length) {
      broken.push(`${buttons.length} retries shown for ${now.length} to offer (${log.join(' ')})`);
      break;
    }
    if (buttons.length === 0) break;
    if (k === offers.length) {
      broken.push(`a retry offered again once each was retried (${log.join(' ')})`);
      break;
    }
    const at = Math.floor(next() * buttons.length);
    const n = saves.get(now[at]?.ingestion ?? '') ?? 0;
    const asked = retries.length;
    const from = begun.length;
    const out = pending.some((p) => saves.get(p.of) === n && !p.signal?.aborted);
    await act(async () => buttons[at]?.click());
    // its session checked, then its retry answered (no clock moved)
    for (let tries = 0; tries < 10 && keptReceipts().some((r) => r.retrying); tries += 1) await settle();
    await page.wait(0); // what its answer set off at once, no clock moved (a second request of it included: R2-F01)
    const sent = retries.slice(asked);
    if (sent.length !== 1 || sent[0]?.path !== `/jobs/${jobOf(n)}/retry`)
      broken.push(
        `save ${n}'s retry clicked, asked: ${sent.map((x) => x.path).join(', ') || 'none'} (${log.join(' ')})`,
      );
    clicked.push({ n, status: sent[0]?.status ?? 0, from, out });
  }
  const sorted = (ns: number[]) => [...ns].sort((a, b) => a - b).join(',');
  if (sorted(clicked.map((x) => x.n)) !== sorted(offers))
    broken.push(`retries of saves ${sorted(clicked.map((x) => x.n))}, offered by ${sorted(offers)} (${log.join(' ')})`);
  for (const r of keptReceipts())
    if (r.retrying) broken.push(`save ${saves.get(r.ingestion ?? '')}: its retry left unanswered (${log.join(' ')})`);
  await page.wait(0); // a save's read due at once made on its timer, no clock moved
  for (const { n, status, from, out } of clicked) {
    const r = keptReceipts().find((x) => x.ingestion === save(n));
    const taken =
      status === 404
        ? r?.jobState?.state === 'gone' && r.recheck === null
        : r?.recheck === (status === 202 ? 'save' : 'job');
    if (!taken) broken.push(`save ${n}: its retry answered ${status}, not taken (${log.join(' ')})`);
    const kind = status === 202 ? 'save' : 'job';
    // the read its answer asks made, and still out: not given up before it is answered (plan one, round 3 R3-F03)
    const made = begun.slice(from).some((b) => b.n === n && b.kind === kind);
    const live = pending.some((p) => saves.get(p.of) === n && p.kind === kind && p.seq >= from && !p.signal?.aborted);
    if (taken && status !== 404 && !out && !readNoMore(r?.id ?? 0) && !(made && live))
      broken.push(
        `save ${n}: its retry answered ${status}, its ${kind} ${made ? 'read given up' : 'not read'} (${log.join(' ')})`,
      );
  }
  // Back home, every read the page made answered at once: a save's as its receipt shows it; a job's as queued again (a
  // read of its save then owed, ADR-040), a rechecked one's as failed (its recheck's own read of its save then owed);
  // the clock moved on half a second at a time for half a minute
  const reads: { kind: 'save' | 'job'; n: number; seq: number }[] = []; // the reads answered, in the order made
  const same = (of: string) =>
    keptReceipts().find((r) => r.ingestion === of)?.status ?? {
      ...status('processing', [titled('processing')]),
      id: of,
    };
  const drain = async () => {
    while (pending.length > 0) {
      const first = pending[0];
      const n = saves.get(first?.of ?? '') ?? 0;
      if (first && !first.signal?.aborted) reads.push({ kind: first.kind, n, seq: first.seq });
      const rechecked = (keptReceipts().find((r) => r.ingestion === save(n))?.recheck ?? null) !== null;
      await answerOne(0, (r) =>
        r.kind === 'save'
          ? same(r.of)
          : rechecked
            ? job({ id: r.of, attempt: n })
            : job({ id: r.of, state: 'running', attempt: n, error_code: null }),
      );
    }
  };
  const run = async () => {
    for (let gone = 0; gone < POLL_SLOW_MS; gone += 500) {
      await drain();
      await page.wait(500);
    }
    await drain();
  };
  /** Half a minute after the home page showed at `at`: each retried one has had its job read, then its save, its
   * recheck ended; each with more than a minute of its hour left has been read: its job, if failed and not known; its
   * save, if under way, or failed while its job runs again or is done since. */
  const check = (what: ReturnType<typeof owed>, at: number, when: string, since: number) => {
    // a recheck's reads are those begun after the home page showed (from `since`); others may have been out since before
    const first = (kind: 'save' | 'job', n: number, since = 0) =>
      reads.findIndex((x) => x.kind === kind && x.n === n && x.seq >= since);
    for (const o of what) {
      const r = keptReceipts().find((x) => x.ingestion === save(o.n));
      const [job, saved] = [first('job', o.n), first('save', o.n)];
      if (o.recheck) {
        const [again, after] = [first('job', o.n, since), first('save', o.n, since)];
        if (again < 0 || after < again)
          broken.push(`save ${o.n}: retried, its job not read afresh before its save ${when} (${log.join(' ')})`);
        else if (r?.recheck !== null) broken.push(`save ${o.n}: its recheck not ended ${when} (${log.join(' ')})`);
        continue;
      }
      if (o.deadline - at <= 2 * POLL_SLOW_MS) continue; // its last minute: its reads may lapse (deterministic cases)
      if (o.job && job < 0) broken.push(`save ${o.n}: its job not known, not read ${when} (${log.join(' ')})`);
      if (o.save && saved < 0) broken.push(`save ${o.n}: under way, its save not read ${when} (${log.join(' ')})`);
    }
  };
  await go('/settings');
  const back = Date.now();
  const expected = owed(back);
  const since = begun.length; // the reads begun from here on
  trace('drain: back home');
  await go('/');
  await page.wait(0);
  longer(expected, back, 'as the home page shows');
  await run();
  check(expected, back, 'back home', since);
  // then the page away past every receipt's hour and back home: each followed an hour more, and read (ADR-040)
  reads.length = 0;
  await go('/settings');
  await page.later(Math.max(0, ...keptReceipts().map((r) => r.deadline - Date.now())) + 1);
  const end = Date.now();
  const later = owed(end);
  const sinceEnd = begun.length;
  await go('/');
  await page.wait(0);
  longer(later, end, 'past every hour');
  await run();
  check(later, end, 'past every hour', sinceEnd);
  // no retry asked but those clicked, each once, in the order clicked (R2-F01)
  const paths = retries.slice(retriedFrom).map((x) => x.path);
  const wanted = clicked.map((x) => `/jobs/${jobOf(x.n)}/retry`);
  if (paths.join(' ') !== wanted.join(' '))
    broken.push(`retries asked ${paths.join(', ')}, clicked ${wanted.join(', ')} (${log.join(' ')})`);
  return broken;
}

const range = process.env.RECEIPTS_SEEDS?.split(':').map(Number) ?? [1, 30];
for (let seed = range[0] ?? 1; seed <= (range[1] ?? 30); seed += 1) {
  test(`ADR-086: the following’s events interleaved at random (seed ${seed}): one read at a time, none stalled`, async (t) => {
    assert.deepEqual(await interleaved(t, seed, Number(process.env.RECEIPTS_STEPS ?? 40)), []);
  });
}
// review round 3: the seeds its findings were shown with, whatever the range (R3-F01: 311 at 80 steps, and 2577; R3-F04:
// 119; R3-F05: 197; R3-F02's 12 and R3-F03's 10 are in the default range); the closing check's C04: 1067, and 779, each
// with two receipts offering a retry at the end (779's second one rechecking already); plan one's round 1 R1-F05: 244
// and 316 at 1000 steps, their first saves more than a day old at the end (no retry offered: ADR-040)
for (const [seed, steps] of [
  [311, 80],
  [2577, 40],
  [119, 40],
  [197, 40],
  [1067, 40],
  [779, 40],
  [244, 1000],
  [316, 1000],
] as const) {
  test(`ADR-086, the reviews’ seeds: the following’s events interleaved at random (seed ${seed}, ${steps} steps)`, async (t) => {
    assert.deepEqual(await interleaved(t, seed, steps), []);
  });
}

// ----------------------------------- ADR-086, plan one: when each read comes, one deterministic case per timing rule
// The interleaved cases above check only what holds whatever came before. When a read comes, or does not (a backoff
// pending or past its hour, a job queued again, the end of an hour) and the exceptions to it, each have a case here, as
// review round 3 and the closing check found them (R3-F01 to R3-F05, C01 to C05), and plan one's review round 1 (its
// R1-F02, R1-F04, R1-F06, R1-F07); review-6.md maps each rule, case and mutant. A save's job backoff is as ADR-053
// point 6 has it: three seconds, thirty past the first ten minutes.

/** The home page left and shown again, no clock moved: the session checked, the following resumed (ADR-053 point 6). */
const backHome = async () => {
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/'));
  await settle();
};

/** The home page, each save's status and job reads out till the test answers them (`reply`); save n has job n. */
async function byHand(t: TestContext, over: Parameters<typeof home>[1] = {}) {
  const out: (Read & { answer: (a: IngestionStatus | Job | 'fail' | 'gone') => void })[] = [];
  const page = await home(t, {
    post: (_, n) =>
      json(202, {
        ingestion_id: save(n),
        job_id: jobOf(n),
        status: 'accepted',
        status_url: `/api/v1/ingestions/${save(n)}`,
      }),
    answer: (read) => new Promise((answer) => out.push({ ...read, answer })),
    ...over,
  });
  const reply = async (of: string, a: IngestionStatus | Job | 'fail' | 'gone') => {
    const k = out.findIndex((p) => p.of === of && !p.signal?.aborted);
    assert.ok(k >= 0, `a read of ${of} out`);
    const [read] = out.splice(k, 1);
    await act(async () => read?.answer(a));
    await settle();
  };
  return { page, reply };
}
const queuedAgain = job({ state: 'queued', error_code: null });
/**
 * The clock moved on to `to`, each timer run when due: half a second at most each time, and once at the last
 * millisecond before each of `ends` (a receipt's hour, a read's due time), so a read made even a millisecond early is
 * made then, not given up as the clock jumps past the end (plan one, round 1 R1-F04).
 */
const walk = async (page: Awaited<ReturnType<typeof home>>, to: number, ends: number[] = []) => {
  await page.wait(0);
  while (Date.now() < to) {
    const stops = ends.map((end) => end - 1).filter((stop) => stop > Date.now());
    await page.wait(Math.min(to, Date.now() + 500, ...stops) - Date.now());
  }
};

test('ADR-086 timing (round 3 R3-F01): a failed save whose job read failed a second before the home page shows again is not read at once: its job read as its backoff ends, three seconds on', async (t) => {
  const page = await home(t, { statuses: [status('failed', failed())], jobs: ['fail', job()] });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job: no answer (503), asked again three seconds on
  const failedAt = Date.now();
  assert.equal(page.jobGets.length, 1);
  await page.wait(SECOND);
  await backHome();
  await page.wait(0);
  assert.equal(page.jobGets.length, 1, 'its backoff pending: not read as the home page shows');
  await page.wait(failedAt + 3 * SECOND - Date.now() - 1);
  assert.equal(page.jobGets.length, 1, 'nor before it ends');
  await page.wait(1);
  assert.equal(page.jobGets.length, 2, 'read as it ends');
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED]);
});

for (const [givenUp, backoff] of [
  [10 * MINUTE - 1, 3 * SECOND],
  [10 * MINUTE, 30 * SECOND],
] as const) {
  test(`ADR-086 timing (plan one round 3 R3-F05): a failed save’s job read 404, its session check not answered and given up ${givenUp === 10 * MINUTE ? 'ten minutes' : 'a millisecond short of ten minutes'} into its hour: its job read again ${backoff / SECOND} seconds on (ADR-053 point 6), not sooner as the home page shows again meanwhile`, async (t) => {
    let checks = 0;
    const page = await home(t, {
      statuses: [status('failed', failed())],
      jobs: ['fail', 'gone', job()],
      meWait: () => ((checks += 1) === 1 ? new Promise<void>(() => {}) : Promise.resolve()), // the 404's: none
    });
    await page.type(LINKS);
    await page.enter();
    const saved = Date.now();
    await page.wait(0); // the save failed, its job read: no answer (503), asked again three seconds on
    assert.equal(page.jobGets.length, 1);
    await page.later(saved + givenUp - 5 * SECOND - Date.now()); // nothing run: that read due long since
    await page.wait(0); // read now: 404, the session checked (ADR-085), no answer
    assert.equal(page.jobGets.length, 2);
    await page.wait(5 * SECOND - 1); // the check given up after five seconds (ADR-085 point 2), not sooner (closing C04)
    assert.equal(page.events.includes('check 1 given up'), false, 'its check still out');
    await page.wait(1);
    assert.equal(page.events.includes('check 1 given up'), true, 'given up at five seconds');
    const at = Date.now();
    assert.equal(at, saved + givenUp);
    await page.wait(SECOND);
    await backHome();
    await page.wait(0);
    assert.equal(page.jobGets.length, 2, 'its backoff pending: not read as the home page shows');
    await page.wait(at + backoff - Date.now() - 1);
    assert.equal(page.jobGets.length, 2, 'nor before it ends');
    await page.wait(1);
    assert.equal(page.jobGets.length, 3, 'read as it ends');
  });
}

test('ADR-086 timing (round 3 R3-F05, closing C05): a failed save whose job read is out while the page sleeps, given up as the home page shows with its backoff past its hour, is not read in it; back home past it, read at once', async (t) => {
  const page = await home(t, { statuses: [status('failed', failed())], jobs: ['hang', job()] });
  await page.type(LINKS);
  await page.enter();
  const saved = Date.now();
  await page.wait(0); // the save (failed), then its job: out
  await act(async () => navigate('/settings'));
  await settle();
  await page.later(saved + HOUR - 20 * SECOND - Date.now()); // asleep, no timer run: twenty seconds left
  await act(async () => navigate('/')); // in its hour: that read out is the one the home page makes
  await settle();
  assert.equal(page.jobGets.length, 1);
  await page.wait(0); // given up (its time ran out as the page slept); its backoff thirty seconds, past its hour
  assert.equal(keptReceipts()[0]?.deadline, saved + HOUR, 'in its hour from the save: not followed longer');
  await walk(page, saved + HOUR - 1);
  assert.equal(page.jobGets.length, 1, 'not read in its hour, to its last millisecond');
  await walk(page, Date.now() + 20 * SECOND + 30 * SECOND);
  assert.equal(page.jobGets.length, 1, 'nor past it (ADR-053 point 6)');
  assert.deepEqual(metas(page), [FAILED, FAILED], 'no remedy before its job is known');
  await backHome(); // past its hour: an hour more, its job read at once (ADR-040)
  assert.equal(page.jobGets.length, 2);
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED]);
});

test('ADR-086 timing (round 3 R3-F03): a failed save whose job is read as queued again has its save read three seconds on, not before', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed()), status('processing', [item({ status: 'queued' })])],
    jobs: [queuedAgain],
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job: queued again
  assert.deepEqual([page.gets.length, page.jobGets.length], [1, 1]);
  await page.wait(3 * SECOND - 1);
  assert.equal(page.gets.length, 1, 'not before three seconds on');
  await page.wait(1);
  assert.equal(page.gets.length, 2, 'read three seconds on');
});

test('ADR-086 timing (closing C01): a failed save whose job read is out as the home page shows again has nothing more asked; that read answers queued again, its save read three seconds on, not before', async (t) => {
  let answerJob = () => {};
  const out = new Promise<void>((resolve) => (answerJob = resolve));
  const page = await home(t, {
    statuses: [status('failed', failed()), status('processing', [item({ status: 'queued' })])],
    jobs: [queuedAgain],
    jobHeld: (n) => (n === 1 ? out : undefined),
  });
  await page.type(LINKS);
  await page.enter();
  await page.wait(0); // the save (failed), then its job: out
  await backHome(); // its job not known, a read of it out: that read is the one the home page makes (ADR-086 point 4)
  await page.wait(SECOND);
  assert.deepEqual([page.gets.length, page.jobGets.length], [1, 1], 'nothing more asked while it is out');
  await act(async () => answerJob()); // queued again
  await settle();
  await page.wait(3 * SECOND - 1);
  assert.equal(page.gets.length, 1, 'its save not read before three seconds on');
  await page.wait(1);
  assert.equal(page.gets.length, 2, 'read three seconds on');
});

test('ADR-086 timing (closing C02): a failed save whose job is read as queued again two seconds before its hour ends has its save read due past it: not read then, nor sooner; back home, an hour more, read at once', async (t) => {
  const page = await home(t, {
    statuses: [status('failed', failed()), status('processing', [item({ status: 'queued' })])],
    jobs: ['fail', queuedAgain],
  });
  await page.type(LINKS);
  await page.enter();
  const saved = Date.now();
  await page.wait(0); // the save (failed), its job: no answer (503), asked again three seconds on
  await page.later(saved + HOUR - 2 * SECOND - Date.now()); // asleep, no timer run: two seconds left
  await page.wait(0); // its job read: queued again; its save's read due three seconds on, past its hour
  assert.deepEqual([page.gets.length, page.jobGets.length], [1, 2]);
  assert.equal(keptReceipts()[0]?.deadline, saved + HOUR, 'its hour from the save');
  await walk(page, saved + HOUR - 1);
  assert.equal(page.gets.length, 1, 'none made sooner, to its hour’s last millisecond');
  await walk(page, Date.now() + 3 * SECOND + SECOND);
  assert.equal(page.gets.length, 1, 'its read due past its hour lapses (ADR-053)');
  await backHome();
  await page.wait(0);
  assert.equal(page.gets.length, 2, 'back home: followed an hour more, read at once');
});

test('ADR-086 timing (round 3 R3-F04): a save’s read due less than half a second before its hour ends is made; its next, past it, is not', async (t) => {
  const page = await home(t, { statuses: [status('processing', [item({ status: 'processing' })])] });
  await page.type(LINKS);
  await page.enter();
  const saved = Date.now();
  await page.wait(0);
  await page.later(saved + HOUR - 30 * SECOND - 400 - Date.now()); // asleep: its read due long ago
  await page.wait(0); // read now; past ten minutes its next thirty seconds on, 0.4 s before its hour ends
  const before = page.gets.length;
  await page.wait(30 * SECOND - 1);
  assert.equal(page.gets.length, before);
  await page.wait(1);
  assert.equal(page.gets.length, before + 1, 'made 0.4 s before its hour ends');
  assert.equal(keptReceipts()[0]?.deadline, saved + HOUR, 'its hour from the save');
  await walk(page, saved + HOUR - 1);
  assert.equal(page.gets.length, before + 1, 'its next past its hour: not made at its last millisecond');
  await walk(page, Date.now() + 30 * SECOND);
  assert.equal(page.gets.length, before + 1, 'nor past it');
});

test('ADR-086 point 4 (a save under way): a failed save whose job runs again, its read made only for a title out as the home page shows again, has its save read at once once that read fails, the title settled by then', async (t) => {
  // the read for the title stands in for no read of its save (ADR-086 point 4): the home page asks one, made once the
  // read for the title ends; that read failing is asked again only for the title, settled by then by a later save
  const { page, reply } = await byHand(t);
  const of = (n: number, state: IngestionStatus['status'], items: IngestionItem[]) => ({
    ...status(state, items),
    id: save(n),
  });
  for (let n = 1; n <= 2; n += 1) {
    await page.type(PAGE_LINK);
    await page.enter();
    await page.wait(0);
  }
  await reply(save(2), of(2, 'failed', [failedOf(PAGE_LINK)])); // its job read at once
  await reply(jobOf(2), job({ id: jobOf(2), state: 'running', attempt: 2, error_code: null })); // its save in 3 s
  await page.wait(3 * SECOND);
  await reply(save(2), of(2, 'failed', [failedOf(PAGE_LINK)])); // its job read at once again
  // the first save's read, begun before both, answers with another title: pending, read for through the second
  await reply(save(1), of(1, 'completed', [titledItem('succeeded', '页的标题')]));
  await reply(jobOf(2), 'fail'); // its job asked again three seconds on; the read for the title made first
  await page.wait(0);
  assert.deepEqual(page.gets.slice(-1), [path(save(2))]);
  const jobs = page.jobGets.length;
  await backHome(); // failed while its job runs again: followed an hour more, its save to be read (ADR-040)
  await page.type(PAGE_LINK);
  await page.enter();
  await page.wait(0);
  await reply(save(3), of(3, 'completed', [titledItem('succeeded', PAGE_LINK)])); // begun after the two: settled
  const before = page.gets.length;
  await reply(save(2), 'fail'); // the read for the title fails
  await page.wait(0);
  assert.deepEqual(page.gets.slice(before), [path(save(2))], 'its save read at once, not after its job’s backoff');
  assert.equal(page.jobGets.length, jobs);
});

for (const second of [202, 409] as const) {
  test(`ADR-086 (closing C04, plan one round 1 R1-F02): two failed saves each offer a retry; the one retried first rechecking, the other’s is still offered, and asks its own job; each answer (202, then ${second}) has its read made at once, the home page not shown again`, async (t) => {
    const paths: string[] = [];
    const { page, reply } = await byHand(t, {
      // the first answered as the server answers (its JobReceipt, of the job asked); a second 202 with a body not come
      // whole, still the answer retryJob has (fix unit round 1 R1-F04)
      retried: (_, path) => {
        paths.push(path);
        const job = /^\/jobs\/([^/]+)\/retry$/.exec(path)?.[1] ?? '';
        return paths.length === 1
          ? json(202, { job_id: job, status_url: `/api/v1/jobs/${job}` })
          : second === 202
            ? json(202, {})
            : json(409, { error: { code: 'invalid_state' } });
      },
    });
    for (let n = 1; n <= 2; n += 1) {
      await page.type(LINKS);
      await page.enter();
      await page.wait(0);
      await reply(save(n), { ...status('failed', failed()), id: save(n) });
      await reply(jobOf(n), job({ id: jobOf(n), attempt: 1 }));
    }
    const [gets, jobGets] = [page.gets.length, page.jobGets.length];
    const retry = () => page.button(zh['error.retry']);
    await act(async () => retry()?.click()); // the latest save's, shown first: queued, its recheck to read its save
    await settle();
    assert.equal(keptReceipts()[0]?.recheck, 'save');
    assert.equal(keptReceipts()[0]?.retrying, false, 'answered 202: not left retrying (structure round 3 R3-F02)');
    const other = retry();
    assert.ok(other, 'the first save’s retry still offered');
    await act(async () => other.click());
    await settle();
    if (second === 202) assert.equal(keptReceipts()[1]?.retrying, false, 'the second answered 202: nor that one');
    assert.deepEqual(paths, [`/jobs/${jobOf(2)}/retry`, `/jobs/${jobOf(1)}/retry`], 'each asks its own job');
    assert.equal(retry() === null, true, 'none offered again while rechecked');
    await page.wait(0); // no clock moved, the home page not shown again
    assert.deepEqual(
      paths,
      [`/jobs/${jobOf(2)}/retry`, `/jobs/${jobOf(1)}/retry`],
      'none asked again (round 2 R2-F01)',
    );
    if (second === 202) {
      assert.deepEqual(page.gets.slice(gets), [path(save(2)), path(save(1))], 'each queued: its save read at once');
      assert.equal(page.jobGets.length, jobGets);
    } else {
      assert.deepEqual(page.gets.slice(gets), [path(save(2))], 'the first queued: its save read at once');
      assert.deepEqual(page.jobGets.slice(jobGets), [`/jobs/${jobOf(1)}`], 'the second’s 409: its job read at once');
    }
    // those reads still out, answered: both rechecks end on this showing of the home page (plan one, round 3 R3-F03)
    const going = (n: number) => ({ ...status('processing', [item({ status: 'queued' })]), id: save(n) });
    await reply(save(2), going(2));
    if (second === 409) {
      await reply(jobOf(1), job({ id: jobOf(1), state: 'queued', attempt: 2, error_code: null }));
      await page.wait(0); // rechecked: its save read at once
    }
    await reply(save(1), going(1));
    assert.deepEqual(
      keptReceipts().map((r) => r.recheck),
      [null, null],
      'both rechecks ended, the home page not shown again',
    );
  });
}

test('ADR-086 timing (plan one round 1 R1-F07): a failed save whose job is read as queued again, a read for a title owed already while that read was out, has that read made at once, not put off three seconds', async (t) => {
  // ADR-086 points 1 and 3: the three seconds after a job queued again bound only the read that answer asks; a sooner
  // one owed before it keeps its time (of a kind of read, the earliest owed stays)
  const { page, reply } = await byHand(t);
  const of = (n: number, state: IngestionStatus['status'], items: IngestionItem[]) => ({
    ...status(state, items),
    id: save(n),
  });
  for (let n = 1; n <= 2; n += 1) {
    await page.type(PAGE_LINK);
    await page.enter();
    await page.wait(0);
  }
  await reply(save(2), of(2, 'failed', [failedOf(PAGE_LINK)])); // its job read at once
  // the first save's read, begun before, answers with another title: pending, to be read for through the second (the
  // latest in its hour), whose job read is out
  await reply(save(1), of(1, 'completed', [titledItem('succeeded', '页的标题')]));
  const before = page.gets.length;
  await page.wait(0);
  assert.deepEqual([page.gets.length, page.jobGets.length], [before, 1], 'its job read out: nothing more read of it');
  await reply(jobOf(2), job({ id: jobOf(2), state: 'running', attempt: 2, error_code: null })); // queued again
  await page.wait(0);
  assert.deepEqual(page.gets.slice(before), [path(save(2))], 'the read for the title owed before: made at once');
});

for (const answer of [202, 409] as const) {
  test(`ADR-086 (plan one round 2 R2-F02): a failed save retried while its read made only for a title is out, the retry answered ${answer}: once that read ends (503), its ${answer === 202 ? 'save' : 'job'} is read at once, the home page not shown again`, async (t) => {
    const { page, reply } = await byHand(t, {
      retried: () => (answer === 202 ? json(202, {}) : json(409, { error: { code: 'invalid_state' } })),
    });
    const of = (n: number, state: IngestionStatus['status'], items: IngestionItem[]) => ({
      ...status(state, items),
      id: save(n),
    });
    for (let n = 1; n <= 2; n += 1) {
      await page.type(PAGE_LINK);
      await page.enter();
      await page.wait(0);
    }
    await reply(save(2), of(2, 'failed', [failedOf(PAGE_LINK)])); // its job read at once
    await reply(jobOf(2), job({ id: jobOf(2), attempt: 1 })); // failed with attempts left: its retry offered
    await reply(save(1), of(1, 'completed', [titledItem('succeeded', '页的标题')])); // another title: pending
    await page.wait(0); // read for the title through the second, the latest
    assert.deepEqual(page.gets.slice(-1), [path(save(2))]);
    const [gets, jobGets] = [page.gets.length, page.jobGets.length];
    await act(async () => page.button(zh['error.retry'])?.click());
    await settle();
    await page.wait(0);
    assert.equal(keptReceipts()[0]?.recheck, answer === 202 ? 'save' : 'job');
    assert.deepEqual([page.gets.length, page.jobGets.length], [gets, jobGets], 'its read for the title out: none more');
    await reply(save(2), 'fail'); // that read ends
    await page.wait(0);
    if (answer === 202) {
      assert.deepEqual(page.gets.slice(gets), [path(save(2))], 'queued: its save read at once');
      assert.equal(page.jobGets.length, jobGets);
    } else {
      assert.deepEqual(page.jobGets.slice(jobGets), [`/jobs/${jobOf(2)}`], 'a 409: its job read at once');
      assert.equal(page.gets.length, gets);
    }
  });
}

test('ADR-086 (plan one round 3 R3-F04): a failed save retried (202) while its read made only for a title is out, that read answered failed (sent before the retry): its job, not known now, is read first (point 3), then its save at once; its recheck ends, the home page not shown again', async (t) => {
  const { page, reply } = await byHand(t, { retried: () => json(202, {}) });
  const of = (n: number, state: IngestionStatus['status'], items: IngestionItem[]) => ({
    ...status(state, items),
    id: save(n),
  });
  for (let n = 1; n <= 2; n += 1) {
    await page.type(PAGE_LINK);
    await page.enter();
    await page.wait(0);
  }
  await reply(save(2), of(2, 'failed', [failedOf(PAGE_LINK)])); // its job read at once
  await reply(jobOf(2), job({ id: jobOf(2), attempt: 1 })); // failed with attempts left: its retry offered
  await reply(save(1), of(1, 'completed', [titledItem('succeeded', '页的标题')])); // another title: pending
  await page.wait(0); // read for the title through the second, the latest
  assert.deepEqual(page.gets.slice(-1), [path(save(2))]);
  const [gets, jobGets] = [page.gets.length, page.jobGets.length];
  await act(async () => page.button(zh['error.retry'])?.click());
  await settle();
  await page.wait(0);
  assert.equal(keptReceipts()[0]?.recheck, 'save');
  assert.deepEqual([page.gets.length, page.jobGets.length], [gets, jobGets], 'its read for the title out: none more');
  await reply(save(2), of(2, 'failed', [failedOf(PAGE_LINK)])); // that read ends: failed, as when it was sent
  await page.wait(0);
  assert.deepEqual(page.jobGets.slice(jobGets), [`/jobs/${jobOf(2)}`], 'its job, not known now, read first');
  assert.equal(page.gets.length, gets, 'its save not yet: one read at a time');
  assert.equal(keptReceipts()[0]?.recheck, 'save', 'the answer of a read sent before the retry ends no recheck');
  await reply(jobOf(2), job({ id: jobOf(2), state: 'queued', attempt: 2, error_code: null }));
  await page.wait(0);
  assert.deepEqual(page.gets.slice(gets), [path(save(2))], 'its job read, rechecked: its save read at once');
  assert.equal(keptReceipts()[0]?.recheck, 'save', 'nor its job’s: its own save read ends it');
  await reply(save(2), of(2, 'processing', [titledItem('processing', '页的标题')]));
  assert.equal(keptReceipts()[0]?.recheck, null, 'its recheck ended, the home page not shown again');
});

test('ADR-040 (plan one round 2 R2-F06): a failed save’s job retry is offered to the last millisecond of a day from its first try, and not after it: then its draft can be put back', async (t) => {
  const page = await home(t, { statuses: [status('failed', failed())], jobs: [job()] });
  await page.type(LINKS);
  await page.enter();
  const first = Date.now();
  await page.wait(0);
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED]);
  await page.later(first + DAY_MS - SECOND - Date.now()); // a second of its day left, nothing run
  await page.wait(SECOND - 1);
  await backHome(); // shown again at its day's last millisecond, the session checked: drawn afresh (round 3 R3-F06)
  await page.wait(0);
  assert.equal(Date.now(), first + DAY_MS - 1);
  assert.deepEqual(metas(page), [FAILED + zh['error.retry'], FAILED], 'its day’s last millisecond: still offered');
  await page.wait(2); // its day over (the page redraws then)
  assert.deepEqual(metas(page), [FAILED + zh['receipt.restore'], FAILED], 'its day over: no retry, its draft put back');
});

test('ADR-040 (plan one round 3 R3-F06): a failed save’s job retry clicked at the last millisecond of a day from its first try asks its retry once', async (t) => {
  const page = await home(t, { statuses: [status('failed', failed())], jobs: [job()] });
  await page.type(LINKS);
  await page.enter();
  const first = Date.now();
  await page.wait(0);
  await page.later(first + DAY_MS - 1 - Date.now()); // its day's last millisecond, nothing run
  const button = page.button(zh['error.retry']);
  assert.equal(button === null, false, 'offered');
  await act(async () => button?.click());
  await settle();
  assert.equal(Date.now(), first + DAY_MS - 1);
  assert.equal(page.retries(), 1, 'asked once, in its day');
  await page.wait(0); // what its answer set off at once, no clock moved (closing C05)
  assert.equal(Date.now(), first + DAY_MS - 1);
  assert.equal(page.retries(), 1, 'none asked again');
});

test('ADR-086 point 1: a read owed only for a title that another read settles first is owed no more; the title pending again later is read once more through the latest receipt', async (t) => {
  // the save between's title read fails (503) and is asked again a second on; a later save settles the title first, so
  // that read is not owed when its second comes. Two later reads that overlap leave the title pending again: none of the
  // receipts that show it is read now or due to be, and the latest is read once more (ADR-059 point 2)
  let releaseThird = () => {};
  const thirdOut = new Promise<void>((resolve) => (releaseThird = resolve));
  let releaseFirst = () => {};
  const firstOut = new Promise<void>((resolve) => (releaseFirst = resolve));
  const ingestions = [ID, OTHER, save(3), save(4), save(5)];
  const done = (of: string, title: string) => ({ ...status('completed', [titledItem('succeeded', title)]), id: of });
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = ingestions[n - 1] ?? ID;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 3 ? thirdOut : n === 7 ? firstOut : undefined),
    statuses: [
      { ...status('processing', [item({ id: 'x', status: 'processing', title: 'https://e.org/x' })]), id: ID },
      { ...status('processing', [item({ id: 'y', status: 'processing', title: 'https://e.org/y' })]), id: OTHER },
      done(save(3), PAGE_LINK), // held: begun before the next, answered after it
      done(save(4), '页的标题'),
      'fail', // the title read through the latest: 503, asked again a second on
      done(save(5), '页的标题'), // a later save, begun after both: settled
      done(ID, '页的标题'), // held: begun before the next, answered after it
      done(OTHER, PAGE_LINK),
      done(save(5), PAGE_LINK),
    ],
  });
  for (const link of ['https://e.org/x', 'https://e.org/y', PAGE_LINK, PAGE_LINK]) {
    await page.type(link);
    await page.enter();
    await page.wait(0);
  }
  await act(async () => releaseThird()); // the two titles differ: pending; read through the latest, 503
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(4), [path(save(4))]);
  await page.type(PAGE_LINK);
  await page.enter();
  await page.wait(0); // a later save's read settles the title
  assert.deepEqual(page.gets.slice(5), [path(save(5))]);
  await page.wait(POLL_FIRST_MS); // the first two read again, the first's held; the title read not owed: not made
  assert.deepEqual(page.gets.slice(6), [path(ID), path(OTHER)]);
  await act(async () => releaseFirst()); // their titles differ: pending again
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(8), [path(save(5))], 'read once more through the latest receipt that shows it');
  await page.wait(POLL_SLOW_MS);
  assert.equal(page.gets.length, 9, 'once');
});

test('ADR-086 point 2: a read held by a job 404 asked again sooner (the recheck’s, once its job is read) stays held: the home page showing again before it is made, it is made after the next job read fails', async (t) => {
  // its next read in a second is owed when its retry's 409 has its job read: 404 off the home page, held; back home the
  // hold is let go (that read marked held) and its job read; its answer asks the recheck's read of its save at once,
  // sooner: the same read, still held. Before it is made the home page shows again: the recheck begun again keeps it,
  // and makes it once its job's read fails (ADR-085 point 4)
  let answerNext = () => {};
  const nextOut = new Promise<void>((resolve) => (answerNext = resolve));
  const { page, answerRetry, other, flags, checks } = await retryOut(t, {
    later: [otherInProgress],
    jobs: [job({ attempt: 1 }), 'gone', job({ attempt: 2 }), 'fail', job({ attempt: 2 })],
    jobHeld: (n) => (n === 3 ? nextOut : undefined),
  });
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 1]); // its next read in a second
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answerRetry(json(409, { error: { code: 'invalid_state' } }))); // its job read: 404, held
  await settle();
  assert.deepEqual([page.jobGets.length, other()?.recheck], [2, 'job']);
  await act(async () => navigate('/')); // the hold let go: its job read, the answer held
  await settle();
  assert.deepEqual([page.gets.length, page.jobGets.length], [3, 3]);
  await act(async () => answerNext()); // read: the recheck's read of its save asked at once (a timer)
  await settle();
  assert.equal(other()?.recheck, 'save');
  await act(async () => navigate('/settings'));
  await settle();
  flags.hold = true;
  await act(async () => navigate('/')); // the home page's check held
  await settle();
  await act(async () => checks[0]?.resolve()); // answered before that timer runs: the recheck begun again
  await settle();
  assert.deepEqual([page.gets.length, page.jobGets.length, other()?.recheck], [3, 4, 'job']); // its job: 503
  await page.wait(0);
  assert.deepEqual(page.gets.slice(3), [path(OTHER)], 'the read held, made after its job read failed');
});

test('round 1 R1-F01: a title left to settle while a save’s job 404 is held off the home page, the hold let go before its retry answers 409: the read asked for the title, marked held then, still made after the recheck’s job read fails', async (t) => {
  // as R3-F03, but the retry answered only after the home page showed again and let the hold go (its job read out): the
  // recheck the answer begins keeps that read when the home page shows again (ADR-086 point 2: marked as the hold is
  // let go, whatever comes after)
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
  const { page, answerRetry, releaseThird, other } = await retryOut(t, {
    third,
    later: [failedTitled, 'fail', failedTitled],
    jobs: [job({ attempt: 1 }), 'gone', 'hang', 'fail'],
    jobHeld: (n) => (n === 2 ? jobOut : undefined),
  });
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read, its answer held
  assert.deepEqual([page.gets.length, page.jobGets.length], [5, 2]);
  await act(async () => releaseThird()); // the save between, late: the title pending again
  await settle();
  await page.wait(0);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => answerJob()); // 404 off the home page: held; the title read through the save between: 503
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(5), [path(THIRD_SAVE)]);
  await act(async () => navigate('/')); // the hold let go: its job read, no answer
  await settle();
  assert.deepEqual([page.gets.length, page.jobGets.length, other()?.recheck], [6, 3, null]);
  await act(async () => answerRetry(json(409, { error: { code: 'invalid_state' } }))); // rechecked
  await settle();
  assert.equal(other()?.recheck, 'job');
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // the recheck reads its job afresh (503)
  await settle();
  assert.equal(page.jobGets.length, 4);
  await page.wait(0);
  assert.deepEqual(page.gets.slice(6), [path(OTHER)], 'the read held for the title, made after its job’s read failed');
});

test('round 1 R1-F02: a read owed only for a title that another read settles is owed no more at once: the title pending again before that read’s turn, the latest save is read for it, not that one', async (t) => {
  // the third save's read for the title fails (503) and is asked again a second on; a fourth save's read settles the
  // title, and the first save's read, begun before every other, answers late with the other title: pending again before
  // that second has passed. The read the third save was owed no longer counts: the latest save is read at once, and the
  // third is not read for the title (ADR-086 point 1, ADR-059 point 2)
  let releaseFirst = () => {};
  const firstOut = new Promise<void>((resolve) => (releaseFirst = resolve));
  let releaseSecond = () => {};
  const secondOut = new Promise<void>((resolve) => (releaseSecond = resolve));
  const ingestions = [ID, OTHER, save(3), save(4)];
  const done = (of: string, title: string) => ({ ...status('completed', [titledItem('succeeded', title)]), id: of });
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = ingestions[n - 1] ?? ID;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 1 ? firstOut : n === 2 ? secondOut : undefined),
    statuses: [
      done(ID, PAGE_LINK), // held: begun before every other, answered last
      done(OTHER, PAGE_LINK), // held: begun before the next, answered after it
      done(save(3), '页的标题'),
      'fail', // the title read through the latest: 503, asked again a second on
      done(save(4), '页的标题'), // a later save, begun after both: settled
      done(save(4), '页的标题'),
    ],
  });
  for (let n = 0; n < 3; n += 1) {
    await page.type(PAGE_LINK);
    await page.enter();
    await page.wait(0);
  }
  await act(async () => releaseSecond()); // the two titles differ: pending; read through the latest, 503
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(3), [path(save(3))]);
  await page.type(PAGE_LINK);
  await page.enter();
  await page.wait(0); // a later save's read settles the title
  assert.deepEqual(page.gets.slice(4), [path(save(4))]);
  await act(async () => releaseFirst()); // the first's titles differ: pending again, the third's second not passed
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(5), [path(save(4))], 'read at once through the latest receipt that shows it');
  await page.wait(POLL_SLOW_MS);
  assert.equal(page.gets.length, 6, 'the third not read for the title');
});

test('round 1 follow-up: a failed save’s read made only for a title, still out when the home page shows again past its hour, stands in for no read of its job: given up, the title settled by a later save, its job, not known, is read in its hour more', async (t) => {
  // as closing C01, the read for the title no answer: the home page shows again past the hour (the hour more begun,
  // ADR-040) with it out. Its job, not known, is asked (ADR-086 point 4: a read made only for a title stands in for
  // none) and read once that read is given up; the title, settled by a later save meanwhile, is not read for
  let releaseFirst = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  let noAnswer = false;
  const ingestions = [ID, OTHER, save(3)];
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = ingestions[n - 1] ?? ID;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 3 ? first : undefined),
    statuses: [
      { ...status('processing', [titledItem('processing', '页的标题')]), id: ID },
      { ...status('processing', [item({ id: 'b', status: 'processing', title: PAGE_LINK })]), id: OTHER },
      // the first save's read two seconds before its hour ends, held: it overlaps the next, and ends it
      { ...status('completed', [titledItem('succeeded', '页的标题')]), id: ID },
      { ...status('failed', [failedOf(PAGE_LINK)]), id: OTHER }, // its job read 404, the check not answered
      'fail', // the read for the title: no answer (hang), given up
      { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: save(3) }, // a later save: settled
    ],
    jobs: ['gone', job({ attempt: 1 })],
    meWait: () => (noAnswer ? Promise.reject(new Error('no answer')) : Promise.resolve()),
  });
  await page.type(PAGE_LINK);
  await page.enter();
  await page.wait(0);
  await page.type(PAGE_LINK);
  await page.enter();
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  await page.later(POLL_FOR_MS - 2500);
  noAnswer = true;
  await page.wait(POLL_FIRST_MS); // both read: the first's held; the second failed, its job read: 404, not answered
  await page.wait(0);
  noAnswer = false;
  assert.deepEqual([page.gets.length, page.jobGets.length, page.checks()], [4, 1, 1]);
  await act(async () => releaseFirst()); // late: the two titles differ, pending; read for it through the failed save
  await settle();
  page.hang(true);
  await page.wait(0);
  page.hang(false);
  assert.deepEqual(page.gets.slice(4), [path(OTHER)], 'read for the title, no answer');
  await act(async () => navigate('/settings'));
  await settle();
  await page.later(3000); // both saves past their hour, that read still out
  await act(async () => navigate('/'));
  await settle();
  assert.equal(page.jobGets.length, 1, 'not while that read is out');
  await page.wait(0); // that read given up (its time ran out with the hour)
  assert.equal(page.jobGets.length, 2, 'its job, not known, read in its hour more (ADR-040)');
  await page.type(PAGE_LINK);
  await page.enter();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(5), [path(save(3))], 'a later save’s read settles the title');
  await page.wait(POLL_SLOW_MS);
  assert.equal(page.gets.filter((p) => p === path(OTHER)).length, 3, 'not read for the title settled');
  assert.ok(page.button(zh['error.retry']), 'its retry offered again');
});

for (const ending of ['voided by its retry’s 409', 'not answered'] as const) {
  test(`round 1 R1-F01: a title left to settle while a save’s job 404 is checked on the home page, the check ${ending}, the retry’s recheck begun before the read asked for the title is made: that read, marked held, still made after the recheck’s job read fails`, async (t) => {
    // ADR-086 point 2: the reads a job's 404 held are marked as the hold is let go, whichever way (its check not
    // answered, or voided by its retry's answer), not only as the home page shows again; the recheck begun from its
    // job's read when the home page shows again keeps them
    const voided = ending === 'voided by its retry’s 409';
    let answerJob = () => {};
    const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
    const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
    const { page, answerRetry, checks, flags, releaseThird, other } = await retryOut(t, {
      third,
      later: [failedTitled, failedTitled],
      jobs: [job({ attempt: 1 }), 'gone', 'hang', 'fail'],
      jobHeld: (n) => (n === 2 ? jobOut : undefined),
    });
    await page.wait(POLL_FIRST_MS); // read again: failed; its job read, its answer held
    assert.deepEqual([page.gets.length, page.jobGets.length], [5, 2]);
    await act(async () => releaseThird()); // the save between, late: the title pending again, asked of the last save
    await settle();
    await page.wait(0);
    assert.equal(page.gets.length, 5, 'the title waits for its job read');
    flags.hold = true;
    await act(async () => answerJob()); // 404: its session check out, held
    await settle();
    flags.hold = false;
    assert.equal(checks.length, 1);
    if (!voided) {
      await act(async () => checks.shift()?.reject(new Error('no answer'))); // the hold let go
      await settle();
    }
    await act(async () => answerRetry(json(409, { error: { code: 'invalid_state' } }))); // rechecked: its job read out
    await settle();
    if (voided) {
      await act(async () => checks.shift()?.resolve()); // the check's answer, void: nothing
      await settle();
    }
    assert.deepEqual([page.gets.length, page.jobGets.length, other()?.recheck], [5, 3, 'job']);
    await act(async () => navigate('/settings'));
    await settle();
    await act(async () => navigate('/')); // the recheck reads its job afresh (503)
    await settle();
    assert.equal(page.jobGets.length, 4);
    await page.wait(0);
    assert.deepEqual(
      page.gets.slice(5),
      [path(OTHER)],
      'the read held for the title, made after its job’s read failed',
    );
  });
}

test('round 1: a failed save’s read owed only for a title, the title still pending when the home page shows again past its hour, stands in for no read of its job: read at once; the title settled after by a later save, it is not read for it', async (t) => {
  // as closing C01, the title settled only after the home page showed again (ADR-086 point 4: a read asked only for a
  // title stands in for none, whether or not it is still owed)
  let releaseFirst = () => {};
  const first = new Promise<void>((resolve) => (releaseFirst = resolve));
  let noAnswer = false;
  const ingestions = [ID, OTHER, save(3)];
  const page = await home(t, {
    post: (_, n) => {
      const ingestion = ingestions[n - 1] ?? ID;
      return json(202, { ...RECEIPT, ingestion_id: ingestion, status_url: `/api/v1/ingestions/${ingestion}` });
    },
    held: (n) => (n === 3 ? first : undefined),
    statuses: [
      { ...status('processing', [titledItem('processing', '页的标题')]), id: ID },
      { ...status('processing', [item({ id: 'b', status: 'processing', title: PAGE_LINK })]), id: OTHER },
      // the first save's read two seconds before its hour ends, held: it overlaps the next, and ends it
      { ...status('completed', [titledItem('succeeded', '页的标题')]), id: ID },
      { ...status('failed', [failedOf(PAGE_LINK)]), id: OTHER }, // its job read 404, the check not answered
      'fail', // the read for the title: 503, asked again for it in half a minute
      { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: save(3) }, // a later save: settled
    ],
    jobs: ['gone', job({ attempt: 1 })],
    meWait: () => (noAnswer ? Promise.reject(new Error('no answer')) : Promise.resolve()),
  });
  await page.type(PAGE_LINK);
  await page.enter();
  await page.wait(0);
  await page.type(PAGE_LINK);
  await page.enter();
  await page.wait(0);
  assert.equal(page.gets.length, 2);
  await page.later(POLL_FOR_MS - 2500);
  noAnswer = true;
  await page.wait(POLL_FIRST_MS); // both read: the first's held; the second failed, its job read: 404, not answered
  await page.wait(0);
  noAnswer = false;
  assert.deepEqual([page.gets.length, page.jobGets.length, page.checks()], [4, 1, 1]);
  await act(async () => releaseFirst()); // late: the two titles differ, pending; read for it through the failed save
  await settle();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(4), [path(OTHER)], 'read for the title: 503');
  await act(async () => navigate('/settings'));
  await settle();
  await page.later(3000); // both saves past their hour, the title still pending
  await act(async () => navigate('/'));
  await settle();
  await page.wait(0);
  assert.equal(page.jobGets.length, 2, 'its job, not known, read as the home page shows again (ADR-040)');
  await page.type(PAGE_LINK);
  await page.enter();
  await page.wait(0);
  assert.deepEqual(page.gets.slice(5), [path(save(3))], 'a later save’s read settles the title');
  await page.wait(POLL_SLOW_MS);
  assert.equal(page.gets.filter((p) => p === path(OTHER)).length, 3, 'not read for the title settled');
  assert.ok(page.button(zh['error.retry']), 'its retry offered again');
});

test('round 1 R1-F01: a title left to settle while a save’s job is read, its retry answered 409 meanwhile; the recheck’s job read 404, the session the same (the job gone): the read asked for the title, marked held, still made after the next recheck’s job read fails', async (t) => {
  // ADR-086 point 2: a job gone (its 404's check says the session is the same) lets the hold go too; the read asked for
  // the title before the recheck began, held by that check, is marked then, and the recheck begun again as the home
  // page shows again (before the recheck's read of its save is made) keeps it
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
  const { page, answerRetry, checks, flags, releaseThird, other } = await retryOut(t, {
    third,
    later: [failedTitled, failedTitled],
    jobs: [job({ attempt: 1 }), 'gone', 'fail'],
    jobHeld: (n) => (n === 2 ? jobOut : undefined),
  });
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read, its answer held
  assert.deepEqual([page.gets.length, page.jobGets.length], [5, 2]);
  await act(async () => releaseThird()); // the save between, late: the title pending again, asked of the last save
  await settle();
  await page.wait(0);
  await act(async () => answerRetry(json(409, { error: { code: 'invalid_state' } }))); // rechecked: that job read on
  await settle();
  assert.deepEqual([page.gets.length, page.jobGets.length, other()?.recheck], [5, 2, 'job']);
  flags.hold = true;
  await act(async () => answerJob()); // 404: its session check out, held
  await settle();
  flags.hold = false;
  await act(async () => checks.shift()?.resolve()); // the same session: the job gone; its save to read at once
  await settle();
  assert.deepEqual([other()?.jobState?.state, other()?.recheck, page.gets.length], ['gone', 'save', 5]);
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // before that read: the recheck reads its job afresh (503)
  await settle();
  assert.deepEqual([page.jobGets.length, other()?.recheck], [3, 'job']);
  await page.wait(0);
  assert.deepEqual(page.gets.slice(5), [path(OTHER)], 'the read held for the title, made after its job’s read failed');
});

// ------------------------------------------------- ADR-086's structural unit, review round 2 (R2-F01, R2-F05)

for (const order of ['the late read first', 'the home page first'] as const) {
  test(`round 2 R2-F01: a title given up while a read asked only for it is still owed (${order}), pending again then: back home in its hour more, that read is not made`, async (t) => {
    // ADR-086 point 1: a pending title is given up once no receipt that shows it is in its hour; a read asked only for
    // it is owed no more from then, though the title is pending again later. Two saves of a page give its title two
    // ways fifteen seconds before their hour ends, the page asleep from then (no timer run); a third save's read is
    // out. The second's job read fails (asked again only after its backoff, thirty seconds this late in its hour:
    // ADR-053 point 6, so not in it); the reads for the title fail (503) and are asked again past the hour. The first's
    // read failing past it gives the title up; the third save's read, begun before, answers late with a third title
    // (pending again), before or after the home page shows again. Back home, the second save's hour more begun (its job
    // not known, ADR-040), its job is read, and it is not read for the title: the third save, read on its steps,
    // settles it
    const out: (Read & { answer: (a: IngestionStatus | Job | 'fail' | 'gone') => void })[] = [];
    const page = await home(t, {
      post: (_, n) =>
        json(202, {
          ingestion_id: save(n),
          job_id: jobOf(n),
          status: 'accepted',
          status_url: `/api/v1/ingestions/${save(n)}`,
        }),
      answer: (read) => new Promise((answer) => out.push({ ...read, answer })),
    });
    const reply = async (of: string, a: IngestionStatus | Job | 'fail' | 'gone') => {
      const k = out.findIndex((p) => p.of === of && !p.signal?.aborted);
      assert.ok(k >= 0, `a read of ${of} out`);
      const [read] = out.splice(k, 1);
      await act(async () => read?.answer(a));
      await settle();
    };
    const go = async (to: string) => {
      await act(async () => navigate(to));
      await settle();
    };
    const of = (n: number, state: IngestionStatus['status'], items: IngestionItem[]) => ({
      ...status(state, items),
      id: save(n),
    });
    for (let n = 1; n <= 2; n += 1) {
      await page.type(PAGE_LINK);
      await page.enter();
      await page.wait(0);
      await reply(save(n), of(n, 'processing', [titledItem('processing', '页的标题')]));
    }
    await page.later(POLL_FOR_MS - 15_000); // the page asleep: fifteen seconds of their hour left
    await page.type(PAGE_LINK);
    await page.enter();
    await page.wait(0); // the first two read on their steps; the third save's read, out till past their hour
    assert.deepEqual(page.gets.slice(2), [path(save(1)), path(save(2)), path(save(3))]);
    await reply(save(2), of(2, 'failed', [failedOf('页的标题')])); // its job read at once
    await reply(save(1), of(1, 'completed', [titledItem('succeeded', PAGE_LINK)])); // the two titles differ: pending
    assert.equal(page.jobGets.length, 1);
    await reply(jobOf(2), 'fail'); // its backoff past the hour: not asked again in it; the read for the title
    await page.wait(0);
    await reply(save(2), 'fail'); // asked again half a minute on, past the hour; read through the first instead
    await page.wait(0);
    assert.deepEqual(page.gets.slice(5), [path(save(2)), path(save(1))]);
    await page.later(17_000); // past their hour, no timer run
    await reply(save(1), 'fail'); // past its hour: not asked again; none that shows the title in its hour: given up
    const late = () => reply(save(3), of(3, 'processing', [titledItem('processing', '另一个页的标题')]));
    const before = page.gets.length;
    if (order === 'the late read first') await late(); // begun before the titles were given: pending again
    await go('/settings');
    await go('/'); // its hour more (its job not known): its job read
    if (order === 'the home page first') await late();
    assert.equal(page.jobGets.length, 2);
    await reply(jobOf(2), job({ id: jobOf(2), attempt: 1 }));
    for (let s = 0; s < POLL_SLOW_MS; s += 1000) await page.wait(1000);
    assert.ok(page.gets.length > before, 'the third save read on');
    assert.deepEqual(
      page.gets.slice(before).filter((p) => p === path(save(2))),
      [],
      'not read for the title given up',
    );
  });
}

for (const order of ['the late read first', 'its job read failing first'] as const) {
  test(`round 2 R2-F01, rebuilt (plan one round 1 R1-F06): a title given up while the second save’s job read is out across their hour (${order}), pending again then: back home in its hour more, it is not read for the title`, async (t) => {
    // ADR-086 point 1, as round 2 had it before ADR-053 point 6 came from main: a title given up while a read of the
    // second save's job is out is owed no more by it, whether that read fails before or after the title is pending
    // again. Its job's backoff is thirty seconds this late in its hour, past it; the home page shown again three
    // seconds on reads its job at once (its backoff dropped, closing C05): that read is out as their hour ends
    const { page, reply } = await byHand(t);
    const go = async (to: string) => {
      await act(async () => navigate(to));
      await settle();
    };
    const of = (n: number, state: IngestionStatus['status'], items: IngestionItem[]) => ({
      ...status(state, items),
      id: save(n),
    });
    for (let n = 1; n <= 2; n += 1) {
      await page.type(PAGE_LINK);
      await page.enter();
      await page.wait(0);
      await reply(save(n), of(n, 'processing', [titledItem('processing', '页的标题')]));
    }
    await page.later(HOUR - 7000); // the page asleep: seven seconds of their hour left
    await page.type(PAGE_LINK);
    await page.enter();
    await page.wait(0); // the first two read on their steps; the third save's read, out till past their hour
    assert.deepEqual(page.gets.slice(2), [path(save(1)), path(save(2)), path(save(3))]);
    await reply(save(2), of(2, 'failed', [failedOf('页的标题')])); // its job read at once
    await reply(save(1), of(1, 'completed', [titledItem('succeeded', PAGE_LINK)])); // the two titles differ: pending
    assert.equal(page.jobGets.length, 1);
    await reply(jobOf(2), 'fail'); // its backoff past the hour: not asked again in it; the read for the title
    await page.wait(0);
    await reply(save(2), 'fail'); // asked again half a minute on, past the hour; read through the first instead
    await page.wait(0);
    assert.deepEqual(page.gets.slice(5), [path(save(2)), path(save(1))]);
    await page.wait(3 * SECOND);
    assert.equal(page.jobGets.length, 1, 'nothing due in their hour');
    await go('/settings');
    await go('/'); // four seconds left, its job not known, no read of it owed: read at once
    assert.equal(page.jobGets.length, 2, 'its job read, out as their hour ends');
    await page.later(5000); // past their hour, no timer run
    await reply(save(1), 'fail'); // past its hour: not asked again; none that shows the title in its hour: given up
    const late = () => reply(save(3), of(3, 'processing', [titledItem('processing', '另一个页的标题')]));
    const jobFails = () => reply(jobOf(2), 'fail'); // past its hour: not asked again
    if (order === 'the late read first') {
      await late(); // begun before the titles were given: pending again, the third read on its steps
      await jobFails();
    } else {
      await jobFails();
      await late();
    }
    const before = page.gets.length;
    await go('/settings');
    await go('/'); // its hour more (its job not known): its job read
    assert.equal(page.jobGets.length, 3);
    await reply(jobOf(2), job({ id: jobOf(2), attempt: 1 }));
    for (let s = 0; s < 30 * SECOND; s += 1000) await page.wait(1000);
    assert.ok(page.gets.length > before, 'the third save read on');
    assert.deepEqual(
      page.gets.slice(before).filter((p) => p === path(save(2))),
      [],
      'not read for the title given up',
    );
  });
}

test('round 2 R2-F05: a title left to settle while a save’s job is read, that read 404 and the session the same (the job gone) before its retry answers 409: the read asked for the title, marked held, still made after the recheck’s job read fails', async (t) => {
  // ADR-086 point 2: the job gone lets the hold go whether or not a recheck has begun; the read asked for the title
  // while its job's 404 was checked is marked then, and a recheck begun after (its retry's 409, before that read's
  // turn) keeps it through the home page showing again: made after the recheck's job read fails
  let answerJob = () => {};
  const jobOut = new Promise<void>((resolve) => (answerJob = resolve));
  const third = { ...status('completed', [titledItem('succeeded', PAGE_LINK)]), id: THIRD_SAVE };
  const { page, answerRetry, checks, flags, releaseThird, other } = await retryOut(t, {
    third,
    later: [failedTitled, failedTitled],
    jobs: [job({ attempt: 1 }), 'gone', 'fail'],
    jobHeld: (n) => (n === 2 ? jobOut : undefined),
  });
  await page.wait(POLL_FIRST_MS); // read again: failed; its job read, its answer held
  assert.deepEqual([page.gets.length, page.jobGets.length], [5, 2]);
  await act(async () => releaseThird()); // the save between, late: the title pending again, asked of the last save
  await settle();
  await page.wait(0);
  flags.hold = true;
  await act(async () => answerJob()); // 404: its session check out, held
  await settle();
  flags.hold = false;
  await act(async () => checks.shift()?.resolve()); // the same session: the job gone, no recheck begun
  await settle();
  assert.deepEqual([other()?.jobState?.state, other()?.recheck, page.gets.length], ['gone', null, 5]);
  await act(async () => answerRetry(json(409, { error: { code: 'invalid_state' } }))); // before that read's turn
  await settle();
  assert.deepEqual([page.jobGets.length, other()?.recheck, page.gets.length], [3, 'job', 5]); // its job read: 503
  await act(async () => navigate('/settings'));
  await settle();
  await act(async () => navigate('/')); // before that read: the recheck reads its job afresh (503)
  await settle();
  assert.deepEqual([page.jobGets.length, other()?.recheck], [4, 'job']);
  await page.wait(0);
  assert.deepEqual(page.gets.slice(5), [path(OTHER)], 'the read held for the title, made after its job’s read failed');
});
