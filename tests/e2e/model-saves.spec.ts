// T029 in a real browser against the real API (ADR-042 point 7, its end-to-end acceptance, items 4 to 7): a save of
// the model settings whose answer never came is not known to be made. The page shows no settings, only a note, reads
// them again, and judges by the revision read: unchanged, it sends the save again as it was (its If-Match lets one of
// the two in); changed, it shows what is saved now with a word to look, and sends nothing more. A save the server
// refuses for the instance's missing master key is said and not sent again. A save is judged only by the settings of
// the user and workspace it was made in: signed in as another account meanwhile, it is dropped unsent, even where both
// workspaces never saved (both revision "1", so its If-Match would let it in). tests/e2e/backend.py gives the accounts
// their fake entries; the instance has no master key there (no secret_key).
//
// No answer is made here by aborting the request ('timedout'): what the page does when its own time runs out is the
// same (a request with no whole answer is not known, timing.ts), and the test needs no 30 seconds for it. The first
// save is kept from the server; a test that wants it saved late sends it as it was, in the same session, from here.
// Where the page is to show what is saved, that is made to differ both from what the page asked for and from what it
// had read before (another tab switched a second entry, or saved the one added switched off), so a page that showed
// its own change, or the settings it had, would not pass.
import { type APIResponse, expect, type Page, type Request, type Response, type Route, test } from '@playwright/test';
import { account, type Name } from './accounts.ts';
import { copy } from './copy.ts';

const zh = copy('zh-CN');
const CLOUD = '替身云'; // the remote fake entry (tests/e2e/backend.py, FAKE_REMOTE)
const OWN = '乙的云'; // the entry of the workspace never saved that has one (OWN_ENTRY)
const SECOND = '另一个云'; // model_saves' second remote fake entry (SECOND_ENTRY), switched by another tab
const HOST_MODEL = 'fake-h'; // the instance's fake host model (FAKE_HOST): added, its entry is named after it
const SETTINGS = '/api/v1/settings/ai';
const ME = '/api/v1/auth/me';
// A 429 as the API gives it (app/errors.py `rate_limited`), for an answer the test makes up.
const RATE_LIMITED = JSON.stringify({
  error: { code: 'rate_limited', message: '尝试次数过多，请稍后再试。', retryable: true, trace_id: 'e2e', details: {} },
});
// What the page does on an answer it does within QUIET_MS; the page's clock is then run on by LATER_MS, firing whatever
// it set to do later (longer than any wait it backs off by: at most 30 seconds, Models.tsx RETRY_MOST_MS). Nothing
// more sent by then is nothing more sent.
const QUIET_MS = 1_000;
const LATER_MS = 60_000;
const WAIT_MS = 30_000; // the page's own limit for an answer (timing.ts): with none by then, it is not known
// The page's first wait before it reads a save not known again (Models.tsx RETRY_MS, 3 seconds), by its own clock.
const WAITED_MS = 3_000;
test.use({ locale: 'zh-CN' });

async function signIn(page: Page, name: Name = 'model_saves') {
  const { username, password } = account(name);
  await page.clock.install(); // time goes on as it does, and the test can run it on (`later`)
  await page.goto('/login');
  await page.getByLabel(zh('auth.username')).fill(username);
  await page.getByLabel(zh('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: zh('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto('/settings/models');
  await expect(page.getByRole('button', { name: zh('settings.models.add_remote') })).toBeVisible(); // read
}

/**
 * Another tab signs in as `name` (as one left on the sign-in page would): the browser's session is that account's
 * now, and the page under test is not told.
 */
async function signInElsewhere(page: Page, name: Name): Promise<string> {
  const { username, password } = account(name);
  const answer = await page.context().request.post('/api/v1/auth/login', {
    headers: { Origin: new URL(page.url()).origin },
    data: { username, password },
  });
  expect(answer.status()).toBe(200);
  return ((await answer.json()) as { csrf_token: string }).csrf_token; // that session's, for its writes
}

/** The settings of the browser's session, as the server keeps them: their revision and their entries' names. */
async function stored(page: Page) {
  const answer = await page.context().request.get(SETTINGS);
  expect(answer.status()).toBe(200);
  const settings = (await answer.json()) as { revision: string; providers: { name: string }[] };
  return { revision: settings.revision, names: settings.providers.map((each) => each.name) };
}

/** Adds the instance's fake host model from the page: one save. */
async function addHost(page: Page) {
  await page.getByRole('button', { name: zh('settings.models.add_host') }).click();
  const dialog = page.getByRole('dialog', { name: zh('settings.models.add_host') });
  await expect(dialog.getByLabel(zh('settings.models.host_model'))).toContainText(HOST_MODEL);
  await dialog.getByRole('button', { name: zh('settings.models.add') }).click();
}

/** Lets the page act on what it has, and run whatever it set to do later. */
async function later(page: Page) {
  await page.waitForTimeout(QUIET_MS);
  await page.clock.runFor(LATER_MS);
}

// An entry's switch is labelled with its name alone; its row, by the switch (a row's text runs its cells together).
const entrySwitch = (page: Page, name: string) => page.getByRole('switch', { name, exact: true });
const row = (page: Page, name: string) =>
  page.getByRole('row').filter({ has: page.getByRole('switch', { name, exact: true }) });
const unknownNote = (page: Page) => page.getByText(zh('settings.models.save_unknown'));

interface Fetch {
  at: number; // by the page's clock
  method: string;
  path: string;
  status?: number; // its answer's, once it came; none when the page made the request
}

/**
 * The page's requests and their answers, as the page itself makes and gets them, by its own clock (`fetched`): no
 * time the test takes to look is in between.
 */
async function logFetches(page: Page) {
  await page.addInitScript(() => {
    const log: Fetch[] = [];
    (window as unknown as { fetches: Fetch[] }).fetches = log;
    const send = window.fetch.bind(window);
    window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
      const method = init?.method ?? (input instanceof Request ? input.method : 'GET');
      const path = new URL(url, location.href).pathname;
      log.push({ at: Date.now(), method, path });
      const answer = await send(input, init);
      log.push({ at: Date.now(), method, path, status: answer.status });
      return answer;
    };
  });
}
const fetched = (page: Page) => page.evaluate(() => (window as unknown as { fetches: Fetch[] }).fetches);

/** The entry `name` switched on or off from the page, and saved (if it is not already). */
async function switchTo(page: Page, name: string, on: boolean) {
  if ((await entrySwitch(page, name).getAttribute('aria-checked')) === String(on)) return;
  const saved = page.waitForResponse(
    (answer) => answer.request().method() === 'PUT' && new URL(answer.url()).pathname === SETTINGS,
  );
  await entrySwitch(page, name).click();
  expect((await saved).status()).toBe(200);
  await expect(entrySwitch(page, name)).toHaveAttribute('aria-checked', String(on));
}

/**
 * The page's saves (PUT) and its readings of the settings (GET, by their answers), in the order the browser saw them:
 * a reading that came before a save was answered before the page sent it.
 */
function timeline(page: Page) {
  const seen: (Request | Response)[] = [];
  page.on('request', (request) => {
    if (request.method() === 'PUT' && new URL(request.url()).pathname === SETTINGS) seen.push(request);
  });
  page.on('response', (answer) => {
    if (answer.request().method() === 'GET' && new URL(answer.url()).pathname === SETTINGS) seen.push(answer);
  });
  const saves = () => seen.filter((each): each is Request => !('status' in each));
  return {
    saves,
    /** Each save's If-Match and body: a save sent again is the same. */
    sent: () => saves().map((each) => ({ ifMatch: each.headers()['if-match'], body: each.postDataJSON() as unknown })),
    /**
     * The revisions the readings that came whole (200) between the nth save (from 0) and the next one gave, or after it
     * if it is the last.
     */
    readAfter: async (n: number) => {
      const from = seen.indexOf(saves()[n] as Request);
      const next = saves()[n + 1];
      const to = next === undefined ? seen.length : seen.indexOf(next);
      const readings = (seen.slice(from + 1, to) as Response[]).filter((each) => each.status() === 200);
      return Promise.all(readings.map(async (each) => `"${((await each.json()) as { revision: string }).revision}"`));
    },
  };
}

/**
 * Sends a request the page sent, as it was, in the browser's session: it arrives late. `csrf`, the token of a session
 * signed in since, makes it that session's; with `ifMatch` and `body` it is another change made on top of a revision,
 * as from another tab.
 */
async function deliver(page: Page, request: Request, other: { csrf?: string; ifMatch?: string; body?: unknown } = {}) {
  const headers = await request.allHeaders();
  return page.request.fetch(request.url(), {
    method: request.method(),
    headers: {
      'Content-Type': 'application/json',
      'If-Match': other.ifMatch ?? headers['if-match'] ?? '',
      'X-CSRF-Token': other.csrf ?? headers['x-csrf-token'] ?? '',
      Origin: new URL(page.url()).origin,
    },
    data: other.body === undefined ? (request.postData() ?? '') : JSON.stringify(other.body),
  });
}

/** The revision a save that was made (200) gave, as an If-Match names it. */
async function madeAt(answer: APIResponse) {
  expect(answer.status()).toBe(200);
  return `"${((await answer.json()) as { revision: string }).revision}"`;
}

/** The body of a save the page sent, with the entry `name` switched the other way: not what the page asked for. */
function switched(request: Request, name: string) {
  const body = request.postDataJSON() as { providers: { name: string; enabled: boolean }[] };
  expect(body.providers.map((each) => each.name)).toContain(name);
  return {
    ...body,
    providers: body.providers.map((each) => (each.name === name ? { ...each, enabled: !each.enabled } : each)),
  };
}

/** Holds the page's readings of the settings from `shut()` on, each until `open()`; then each goes on as it was. */
async function readGate(page: Page) {
  let shut = false;
  let open = () => {};
  const opened = new Promise<void>((resolve) => (open = resolve));
  const held: Request[] = [];
  await page.route(`**${SETTINGS}`, async (route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    if (shut) {
      held.push(route.request());
      await opened;
    }
    return route.continue();
  });
  return {
    held,
    shut: () => (shut = true),
    open: () => {
      shut = false;
      open();
    },
  };
}

/**
 * The page's first save gets no answer and is kept from the server; `after` decides what becomes of each later one.
 * `first` gives that first save once it is sent.
 */
async function firstUnanswered(page: Page, after: (route: Route, first: Request) => Promise<void>) {
  let first: Request | undefined;
  let caught: (request: Request) => void = () => {};
  const sent = new Promise<Request>((resolve) => (caught = resolve));
  await page.route(`**${SETTINGS}`, async (route) => {
    if (route.request().method() !== 'PUT') return route.fallback();
    if (first !== undefined) return after(route, first);
    first = route.request();
    caught(first);
    return route.abort('timedout');
  });
  return { first: sent };
}

// The first arrives alone (what is saved is then what the page asked for: the word comes all the same, ADR-042 point
// 7), or another tab changes more after it (what is saved is then neither what the page asked for nor what it read).
for (const more of [false, true]) {
  test(`no answer, the settings read unchanged, then the first save arrives${more ? ' and another tab changes more' : ' alone'}: the one sent again gets 412, and what is saved is shown with a word to look`, async ({
    page,
  }) => {
    await signIn(page);
    const seen = timeline(page);
    const was = await entrySwitch(page, CLOUD).getAttribute('aria-checked');
    const second = await entrySwitch(page, SECOND).getAttribute('aria-checked');
    const late: number[] = []; // what the first got when it arrived, and the change made after it
    await firstUnanswered(page, async (route, first) => {
      const arrived = await deliver(page, first);
      late.push(arrived.status());
      if (more) {
        const other = await deliver(page, first, { ifMatch: await madeAt(arrived), body: switched(first, SECOND) });
        late.push(other.status());
      }
      await route.continue();
    });
    await entrySwitch(page, CLOUD).click();
    await expect(page.getByRole('status')).toContainText(zh('settings.models.check_change'));
    await expect(entrySwitch(page, CLOUD)).toHaveAttribute('aria-checked', String(was === 'false')); // the first's
    await expect(entrySwitch(page, SECOND)).toHaveAttribute('aria-checked', String(more ? second === 'false' : second));
    expect(late).toEqual(more ? [200, 200] : [200]);
    const [sent] = seen.sent();
    expect(seen.sent()).toEqual([sent, sent]);
    expect((await seen.saves()[1]?.response())?.status()).toBe(412);
    expect((await seen.readAfter(0)).at(-1)).toBe(sent?.ifMatch); // read unchanged before it was sent again
    const after = await seen.readAfter(1);
    expect(after.length).toBeGreaterThan(0);
    expect(after).not.toContain(sent?.ifMatch); // read again after the 412: saved since
    await expect(unknownNote(page)).toHaveCount(0);
    await later(page);
    expect(seen.saves()).toHaveLength(2); // never replayed
    expect(late).toEqual(more ? [200, 200] : [200]);
  });
}

test('no answer within the time the page waits, and the first never arrives: given up, read unchanged, sent again, saved', async ({
  page,
}) => {
  await signIn(page);
  const seen = timeline(page);
  const was = await entrySwitch(page, CLOUD).getAttribute('aria-checked');
  // The first gets no answer at all (nor an error) until the test is done: only the page's own limit ends it.
  let release = () => {};
  const kept = new Promise<void>((resolve) => (release = resolve));
  let saves = 0;
  await page.route(`**${SETTINGS}`, async (route) => {
    if (route.request().method() !== 'PUT') return route.fallback();
    saves += 1;
    if (saves > 1) return route.continue();
    await kept;
    return route.abort('timedout');
  });
  await entrySwitch(page, CLOUD).click();
  await expect.poll(() => seen.saves().length).toBe(1);
  await page.clock.runFor(WAIT_MS + QUIET_MS);
  // The page gave it up by itself: it read the settings and sent it again, the first still unanswered.
  await expect(entrySwitch(page, CLOUD)).toHaveAttribute('aria-checked', String(was === 'false'));
  const [sent] = seen.sent();
  expect(seen.sent()).toEqual([sent, sent]);
  expect((await seen.readAfter(0)).at(-1)).toBe(sent?.ifMatch);
  expect((await seen.saves()[1]?.response())?.status()).toBe(200);
  release();
  await expect(page.getByRole('status')).not.toContainText(zh('settings.models.check_change'));
  await expect(unknownNote(page)).toHaveCount(0);
  await later(page);
  expect(seen.saves()).toHaveLength(2);
  await page.reload(); // what the server keeps
  await expect(entrySwitch(page, CLOUD)).toHaveAttribute('aria-checked', String(was === 'false'));
});

test('no answer, and the one sent again gets 429 while the first waits: still not known; read again later, judged by what is saved', async ({
  page,
}) => {
  await logFetches(page);
  await signIn(page);
  const seen = timeline(page);
  const was = await entrySwitch(page, CLOUD).getAttribute('aria-checked');
  const second = await entrySwitch(page, SECOND).getAttribute('aria-checked');
  const gate = await readGate(page);
  const { first } = await firstUnanswered(page, async (route) => {
    gate.shut(); // the page's readings of the settings from the 429 on wait for the test
    await route.fulfill({
      status: 429,
      contentType: 'application/json',
      headers: { 'Retry-After': '1' },
      body: RATE_LIMITED,
    });
  });
  await entrySwitch(page, CLOUD).click();
  await expect.poll(() => seen.saves().length).toBe(2);
  expect((await seen.saves()[1]?.response())?.status()).toBe(429);
  // Read again later (the page's own wait); while that reading waits, it is still not known, and nothing is shown.
  await expect.poll(() => gate.held.length, { timeout: 10_000 }).toBeGreaterThan(0);
  // Not read again at once: the page waited first, by its clock.
  const fetches = await fetched(page);
  const answer = fetches.findIndex((each) => each.method === 'PUT' && each.status === 429);
  const next = fetches.slice(answer + 1).find((each) => each.status === undefined); // the next request it made
  expect(answer).toBeGreaterThanOrEqual(0);
  expect(next?.path).toBe(ME); // a reading asks who is signed in first
  expect((next?.at ?? 0) - (fetches[answer]?.at ?? Infinity)).toBeGreaterThanOrEqual(WAITED_MS);
  expect(await unknownNote(page).isVisible()).toBe(true);
  expect(await entrySwitch(page, CLOUD).count()).toBe(0);
  // Only now is the first saved: it was waiting (for the settings row's lock, say). Then another tab changes more.
  const arrived = await deliver(page, await first);
  const more = await deliver(page, await first, {
    ifMatch: await madeAt(arrived),
    body: switched(await first, SECOND),
  });
  const saved = await madeAt(more);
  gate.open();
  await expect(page.getByRole('status')).toContainText(zh('settings.models.check_change'));
  // What is saved: the first's change, and the other tab's (neither what the page asked for nor what it had read).
  await expect(entrySwitch(page, CLOUD)).toHaveAttribute('aria-checked', String(was === 'false'));
  await expect(entrySwitch(page, SECOND)).toHaveAttribute('aria-checked', String(second === 'false'));
  const reading = await gate.held[0]?.response(); // the one asked for after the 429 gave what is saved
  expect(reading?.status()).toBe(200);
  expect(`"${((await reading?.json()) as { revision: string }).revision}"`).toBe(saved);
  const [sent] = seen.sent();
  expect(seen.sent()).toEqual([sent, sent]);
  await expect(page.getByRole('status')).not.toContainText(zh('settings.not_saved'));
  await later(page);
  expect(seen.saves()).toHaveLength(2); // not a third time
});

test('with no master key on the instance, a cloud model added with a key is sent once, refused, said; the settings stay', async ({
  page,
}) => {
  await signIn(page);
  // One entry on and one off first (saved from the page): settings put back to any one state would show otherwise.
  await switchTo(page, CLOUD, true);
  await switchTo(page, SECOND, false);
  const seen = timeline(page);
  const name = '带密钥的云';
  await page.getByRole('button', { name: zh('settings.models.add_remote') }).click();
  const dialog = page.getByRole('dialog', { name: zh('settings.models.add_remote') });
  await dialog.getByLabel(zh('settings.models.name')).fill(name);
  await dialog.getByLabel(zh('settings.models.endpoint')).fill('https://models.example.test/v1');
  await dialog.getByLabel(zh('settings.models.model_name')).fill('m-e2e');
  await dialog.getByLabel(zh('settings.models.api_key')).fill('e2e-placeholder-not-a-key'); // never stored or sent on
  await dialog.getByLabel(zh('settings.models.input_price')).fill('1');
  await dialog.getByLabel(zh('settings.models.output_price')).fill('2');
  await dialog.getByRole('button', { name: zh('settings.models.add') }).click();
  await expect(page.getByRole('status')).toContainText(zh('settings.models.key_unavailable'));
  // Sent once: a page that took the 503 for no answer would have read the settings and sent it again by now (the
  // notice comes only after the second 503 then).
  expect(seen.saves()).toHaveLength(1);
  const answer = await seen.saves()[0]?.response();
  expect(answer?.status()).toBe(503);
  expect(((await answer?.json()) as { error: { code: string } }).error.code).toBe('encryption_unavailable');
  // The settings as they were: both entries, each switched as before, and not the one refused.
  await expect(entrySwitch(page, CLOUD)).toHaveAttribute('aria-checked', 'true');
  await expect(entrySwitch(page, SECOND)).toHaveAttribute('aria-checked', 'false');
  await expect(row(page, name)).toHaveCount(0);
  await expect(unknownNote(page)).toHaveCount(0);
  await later(page);
  expect(seen.saves()).toHaveLength(1); // not sent again later either
});

/** The page's first save is held, unanswered, until `release()`; then it gets no answer, kept from the server. */
async function holdFirst(page: Page) {
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  let saves = 0;
  await page.route(`**${SETTINGS}`, async (route) => {
    if (route.request().method() !== 'PUT') return route.fallback();
    saves += 1;
    if (saves > 1) return route.continue(); // a save sent again goes to the server, which judges it
    await held;
    return route.abort('timedout');
  });
  return release;
}

test('two workspaces never saved: a save with no answer in one is dropped unsent once another account signed in to the other, whose settings are shown; not sent once the first is back either', async ({
  page,
}) => {
  await signIn(page, 'unsaved');
  // Both never saved: the same revision, so a save meant for one would be let in to the other.
  expect(await stored(page), 'the workspace has never saved its settings').toEqual({ revision: '1', names: [] });
  const seen = timeline(page);
  const release = await holdFirst(page);
  await addHost(page);
  await expect.poll(() => seen.saves().length).toBe(1);
  await signInElsewhere(page, 'unsaved_other');
  expect(await stored(page), 'the other has never saved either').toEqual({ revision: '1', names: [OWN] });
  release();
  await expect(row(page, OWN)).toBeVisible(); // the other workspace's settings, as the session is its account's now
  await expect(row(page, HOST_MODEL)).toHaveCount(0);
  await expect(unknownNote(page)).toHaveCount(0);
  await later(page);
  expect(seen.saves()).toHaveLength(1); // not sent again
  expect(await stored(page)).toEqual({ revision: '1', names: [OWN] }); // the other workspace's settings as they were
  // The first account signs in again (from another tab). The page learns it from its next write, refused for the
  // token of the session it had: it takes the first account's session and reads its settings. The save dropped is not
  // kept for it, even with its user and workspace the session's again (its If-Match, "1", would still let it in).
  await signInElsewhere(page, 'unsaved');
  const reread = page.waitForResponse(
    (answer) =>
      answer.request().method() === 'GET' && new URL(answer.url()).pathname === SETTINGS && answer.status() === 200,
  );
  const own = await entrySwitch(page, OWN).getAttribute('aria-checked');
  await entrySwitch(page, OWN).click();
  await expect.poll(() => seen.saves().length).toBe(2);
  // The write refused is that click, the other workspace's entry switched (and nothing of the save dropped).
  expect(seen.sent()[1]).toEqual({
    ifMatch: '"1"',
    body: expect.objectContaining({ providers: [expect.objectContaining({ name: OWN, enabled: own === 'false' })] }),
  });
  const refused = await seen.saves()[1]?.response();
  expect(refused?.status()).toBe(403);
  expect(((await refused?.json()) as { error: { code: string } }).error.code).toBe('csrf_failed');
  expect(((await (await reread).json()) as { providers: unknown[] }).providers).toEqual([]); // its own, read anew
  await expect(row(page, OWN)).toHaveCount(0);
  await expect(page.getByRole('button', { name: zh('settings.models.add_remote') })).toBeVisible();
  await later(page);
  expect(seen.saves()).toHaveLength(2); // the dropped save not sent, nor the refused one again
  await expect(row(page, HOST_MODEL)).toHaveCount(0);
  expect(await stored(page)).toEqual({ revision: '1', names: [] });
});

test('a save with no answer, the same account signed in again meanwhile: the revision is read first, unchanged, and it is sent again as it was and made', async ({
  page,
}) => {
  await signIn(page, 'unsaved_again');
  expect(await stored(page), 'the workspace has never saved its settings').toEqual({ revision: '1', names: [] });
  const seen = timeline(page);
  const gate = await readGate(page);
  const release = await holdFirst(page);
  await addHost(page);
  await expect.poll(() => seen.saves().length).toBe(1);
  await signInElsewhere(page, 'unsaved_again'); // a new session of the same user, in the same workspace
  gate.shut();
  release();
  // It reads the settings before it sends anything again.
  await expect.poll(() => gate.held.length).toBeGreaterThan(0);
  await page.waitForTimeout(QUIET_MS);
  expect(seen.saves()).toHaveLength(1);
  gate.open();
  await expect(row(page, HOST_MODEL)).toBeVisible({ timeout: 15_000 });
  await expect(unknownNote(page)).toHaveCount(0);
  const [sent] = seen.sent();
  expect(sent?.ifMatch).toBe('"1"');
  expect(seen.sent()).toEqual(seen.sent().map(() => sent)); // each sent as it was
  // Each sent again after a reading that came whole and gave the revision it names (a 403 for the old session's
  // token, if any, is followed by another reading).
  for (let n = 1; n < seen.saves().length; n += 1) expect((await seen.readAfter(n - 1)).at(-1)).toBe(sent?.ifMatch);
  expect((await seen.saves().at(-1)?.response())?.status()).toBe(200);
  const made = seen.saves().length;
  await later(page);
  expect(seen.saves()).toHaveLength(made); // made: nothing more sent
  const now = await stored(page);
  expect(now.names).toEqual([HOST_MODEL]);
  expect(now.revision).not.toBe('1');
});

test('a save with no answer, the same account signed in again, and another change saved from there meanwhile: the revision read is new, so what is saved is shown with a word to look, not sent again', async ({
  page,
}) => {
  await signIn(page, 'unsaved_moved');
  expect(await stored(page), 'the workspace has never saved its settings').toEqual({ revision: '1', names: [] });
  const seen = timeline(page);
  const gate = await readGate(page);
  const release = await holdFirst(page);
  await addHost(page);
  await expect.poll(() => seen.saves().length).toBe(1);
  const csrf = await signInElsewhere(page, 'unsaved_moved');
  gate.shut();
  release();
  await expect.poll(() => gate.held.length).toBeGreaterThan(0);
  // While the page reads, the new session (another tab) saves the model added but switched off: a new revision.
  const first = seen.saves()[0] as Request;
  expect(first.postDataJSON()).toMatchObject({ providers: [{ name: HOST_MODEL, enabled: true }] }); // the page's
  const elsewhere = await deliver(page, first, { csrf, body: switched(first, HOST_MODEL) });
  const saved = await madeAt(elsewhere);
  gate.open();
  await expect(page.getByRole('status')).toContainText(zh('settings.models.check_change'));
  await expect(entrySwitch(page, HOST_MODEL)).toHaveAttribute('aria-checked', 'false'); // what is saved
  await expect(unknownNote(page)).toHaveCount(0);
  await later(page);
  expect(seen.saves()).toHaveLength(1); // never sent again
  expect(await stored(page)).toEqual({ revision: saved.slice(1, -1), names: [HOST_MODEL] });
  await expect(entrySwitch(page, HOST_MODEL)).toHaveAttribute('aria-checked', 'false');
});
