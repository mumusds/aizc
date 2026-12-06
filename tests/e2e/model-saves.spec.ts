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
import { expect, type Page, type Request, type Response, type Route, test } from '@playwright/test';
import { account, type Name } from './accounts.ts';
import { copy } from './copy.ts';

const zh = copy('zh-CN');
const CLOUD = '替身云'; // the remote fake entry (tests/e2e/backend.py, FAKE_REMOTE)
const OWN = '乙的云'; // the entry of the workspace never saved that has one (OWN_ENTRY)
const HOST_MODEL = 'fake-h'; // the instance's fake host model (FAKE_HOST): added, its entry is named after it
const SETTINGS = '/api/v1/settings/ai';
// A 429 as the API gives it (app/errors.py `rate_limited`), for an answer the test makes up.
const RATE_LIMITED = JSON.stringify({
  error: { code: 'rate_limited', message: '尝试次数过多，请稍后再试。', retryable: true, trace_id: 'e2e', details: {} },
});
// What the page does on an answer it does within QUIET_MS; the page's clock is then run on by LATER_MS, firing whatever
// it set to do later (longer than any wait it backs off by: at most 30 seconds, Models.tsx RETRY_MOST_MS). Nothing
// more sent by then is nothing more sent.
const QUIET_MS = 1_000;
const LATER_MS = 60_000;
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
async function signInElsewhere(page: Page, name: Name) {
  const { username, password } = account(name);
  const answer = await page.context().request.post('/api/v1/auth/login', {
    headers: { Origin: new URL(page.url()).origin },
    data: { username, password },
  });
  expect(answer.status()).toBe(200);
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
    /** The revisions the readings between the nth save (from 0) and the next one gave, or after it if it is the last. */
    readAfter: async (n: number) => {
      const from = seen.indexOf(saves()[n] as Request);
      const next = saves()[n + 1];
      const to = next === undefined ? seen.length : seen.indexOf(next);
      const readings = seen.slice(from + 1, to) as Response[];
      return Promise.all(readings.map(async (each) => `"${((await each.json()) as { revision: string }).revision}"`));
    },
  };
}

/** Sends a request the page sent, as it was, in the same session: it arrives late. */
async function deliver(page: Page, request: Request) {
  const headers = await request.allHeaders();
  return page.request.fetch(request.url(), {
    method: request.method(),
    headers: {
      'Content-Type': 'application/json',
      'If-Match': headers['if-match'] ?? '',
      'X-CSRF-Token': headers['x-csrf-token'] ?? '',
      Origin: new URL(page.url()).origin,
    },
    data: request.postData() ?? '',
  });
}

/** The page's first save gets no answer and is kept from the server; `after` decides what becomes of each later one. */
async function firstUnanswered(page: Page, after: (route: Route, first: Request) => Promise<void>) {
  let first: Request | undefined;
  await page.route(`**${SETTINGS}`, async (route) => {
    if (route.request().method() !== 'PUT') return route.fallback();
    if (first !== undefined) return after(route, first);
    first = route.request();
    return route.abort('timedout');
  });
}

test('no answer, the settings read unchanged, then the first save arrives: the one sent again gets 412, and what is saved is shown with a word to look', async ({
  page,
}) => {
  await signIn(page);
  const seen = timeline(page);
  const was = await entrySwitch(page, CLOUD).getAttribute('aria-checked');
  const late: number[] = []; // what the first got when it arrived
  await firstUnanswered(page, async (route, first) => {
    late.push((await deliver(page, first)).status());
    await route.continue();
  });
  await entrySwitch(page, CLOUD).click();
  await expect(page.getByRole('status')).toContainText(zh('settings.models.check_change'));
  await expect(entrySwitch(page, CLOUD)).toHaveAttribute('aria-checked', String(was === 'false')); // the first's
  expect(late).toEqual([200]);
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
  expect(late).toEqual([200]);
});

test('no answer, and the first never arrives: the one sent again, read unchanged, is saved', async ({ page }) => {
  await signIn(page);
  const seen = timeline(page);
  const was = await entrySwitch(page, CLOUD).getAttribute('aria-checked');
  await firstUnanswered(page, (route) => route.continue());
  await entrySwitch(page, CLOUD).click();
  await expect(entrySwitch(page, CLOUD)).toHaveAttribute('aria-checked', String(was === 'false'));
  const [sent] = seen.sent();
  expect(seen.sent()).toEqual([sent, sent]);
  expect((await seen.readAfter(0)).at(-1)).toBe(sent?.ifMatch);
  expect((await seen.saves()[1]?.response())?.status()).toBe(200);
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
  await signIn(page);
  const seen = timeline(page);
  const was = await entrySwitch(page, CLOUD).getAttribute('aria-checked');
  const late: number[] = [];
  await firstUnanswered(page, async (route, first) => {
    // The first, which was waiting (for the settings row's lock, say), is saved; the one sent again is turned away.
    late.push((await deliver(page, first)).status());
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
  await expect(unknownNote(page)).toBeVisible(); // a 429 says nothing of the first
  await expect(entrySwitch(page, CLOUD)).toHaveCount(0);
  // Read again later: saved since, so shown with a word to look, and not sent a third time.
  await expect(page.getByRole('status')).toContainText(zh('settings.models.check_change'), { timeout: 10_000 });
  await expect(entrySwitch(page, CLOUD)).toHaveAttribute('aria-checked', String(was === 'false'));
  expect(late).toEqual([200]);
  const [sent] = seen.sent();
  expect(seen.sent()).toEqual([sent, sent]);
  expect(await seen.readAfter(1)).not.toContain(sent?.ifMatch);
  await expect(page.getByRole('status')).not.toContainText(zh('settings.not_saved'));
  await later(page);
  expect(seen.saves()).toHaveLength(2); // not a third time
});

test('with no master key on the instance, a cloud model added with a key is sent once, refused, said; the settings stay', async ({
  page,
}) => {
  await signIn(page);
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
  await expect(row(page, CLOUD)).toBeVisible(); // the settings as they were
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

test('two workspaces never saved: a save with no answer in one is dropped unsent once another account signed in to the other, whose settings are shown', async ({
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
});

test('a save with no answer, the same account signed in again meanwhile: judged by the revision read, as before; unchanged, it is sent again and made', async ({
  page,
}) => {
  await signIn(page, 'unsaved');
  expect(await stored(page), 'the workspace has never saved its settings').toEqual({ revision: '1', names: [] });
  const seen = timeline(page);
  const release = await holdFirst(page);
  await addHost(page);
  await expect.poll(() => seen.saves().length).toBe(1);
  await signInElsewhere(page, 'unsaved'); // a new session of the same user, in the same workspace
  release();
  await expect(row(page, HOST_MODEL)).toBeVisible({ timeout: 15_000 });
  await expect(unknownNote(page)).toHaveCount(0);
  const [sent] = seen.sent();
  expect(sent?.ifMatch).toBe('"1"');
  expect(seen.sent()).toEqual(seen.sent().map(() => sent)); // each sent as it was
  expect((await seen.saves().at(-1)?.response())?.status()).toBe(200);
  const made = seen.saves().length;
  await later(page);
  expect(seen.saves()).toHaveLength(made); // made: nothing more sent
  const now = await stored(page);
  expect(now.names).toEqual([HOST_MODEL]);
  expect(now.revision).not.toBe('1');
});
