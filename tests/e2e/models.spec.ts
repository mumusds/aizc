// T029 in a real browser against the real API and worker (ADR-042 point 5, ADR-036 point 6): testing a cloud model
// shows what it may spend and sends the amount confirmed; cancelled, nothing is sent. Confirmed, its probe is queued on
// the real queue (T019), done by the worker with the fake model (ADR-036 point 10: nothing leaves, nothing is charged),
// followed by its receipt's status_url until it ends, said, and shown on the entry. A model the instance runs, added
// from the page, is tested at once with nothing to spend. A request whose answer did not say whether it was queued is
// sent again with its key, as it was (ADR-042's acceptance, items 3 and 8): the server gives back the job that key
// queued, so one confirmation is one job. tests/e2e/backend.py gives the account its fake entry.
import { expect, type Page, type Request, type Response, test } from '@playwright/test';
import { account } from './accounts.ts';
import { copy } from './copy.ts';
import { holdWorker } from './worker.ts';

const zh = copy('zh-CN');
const say = (key: string, name: string) => zh(key).replace('{name}', name);
const CLOUD = '替身云'; // the remote fake entry, its model and prices (tests/e2e/backend.py, FAKE_REMOTE)
const CLOUD_MODEL = 'fake-m';
const HOST_MODEL = 'fake-h'; // the instance's fake host model (FAKE_HOST): added, its entry is named after it
const TEST_PATH = '/api/v1/settings/ai/test';
const JOB = /^\/api\/v1\/jobs\/[0-9a-f-]{36}$/;
const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const WORKER_MS = 20_000; // the worker takes a job within a cycle; generous for three engines on one machine
// The page acts on an answer within this: nothing more sent by then is nothing sent unasked, and a press then is taken.
const QUIET_MS = 1_000;
// The page's clock is then run on by this, firing whatever it set to do later: longer than any wait it backs off by
// (the model settings' saves wait at most 30 seconds before reading again, Models.tsx RETRY_MOST_MS).
const LATER_MS = 60_000;
// A 503 as the API gives it (app/errors.py `unavailable`), for an answer the test makes up.
const UNAVAILABLE = JSON.stringify({
  error: { code: 'unavailable', message: '服务暂不可用。', retryable: true, trace_id: 'e2e', details: {} },
});
type Receipt = { job_id: string; status_url: string };
test.use({ locale: 'zh-CN' });

async function signIn(page: Page) {
  const { username, password } = account('models');
  await page.goto('/login');
  await page.getByLabel(zh('auth.username')).fill(username);
  await page.getByLabel(zh('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: zh('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto('/settings/models');
  await expect(row(page, CLOUD)).toBeVisible();
}

// An entry's row, by its switch (labelled with the entry's name alone: a row's text runs its cells together).
const row = (page: Page, name: string) =>
  page.getByRole('row').filter({ has: page.getByRole('switch', { name, exact: true }) });
const testButton = (page: Page, name: string) =>
  row(page, name).getByRole('button', { name: zh('settings.models.test') });
const probeDialog = (page: Page, name: string) =>
  page.getByRole('dialog', { name: say('settings.models.probe.title', name) });
const maxCost = (page: Page, name: string) => probeDialog(page, name).getByLabel(zh('settings.models.probe.max_cost'));
const confirm = (page: Page, name: string) =>
  probeDialog(page, name).getByRole('button', { name: zh('settings.models.test') });
const entrySwitch = (page: Page, name: string) => page.getByRole('switch', { name, exact: true });
/**
 * The dialog shows `amount`, and it cannot be changed: read once, as it is now (a web-first assertion would wait for
 * it, and miss a field unlocked for a while).
 */
async function lockedAt(page: Page, name: string, amount: string) {
  expect(await maxCost(page, name).inputValue()).toBe(amount);
  expect(await maxCost(page, name).isEditable()).toBe(false);
}

/**
 * Watches the dialog's amount field from now on, in the page: the function returned says whether, once locked (its
 * readonly attribute set), it was ever unlocked, for however short a time. Each change of the attribute is recorded
 * with what it was before; what it was after is the next change's before, or (the last one) what it is now. Only
 * there-then-gone counts: the attribute written again while it stays is no unlock. Points in time could miss an
 * unlock; the user could change the amount meanwhile.
 */
async function watchUnlock(page: Page, name: string) {
  const mark = `unlocked-${name}`;
  await maxCost(page, name).evaluate((field, mark) => {
    const marks = window as unknown as Record<string, boolean>;
    marks[mark] = false;
    new MutationObserver((changes) => {
      changes.forEach((change, at) => {
        const after = at + 1 < changes.length ? changes[at + 1]?.oldValue : field.getAttribute('readonly');
        if (change.oldValue !== null && after === null) marks[mark] = true;
      });
    }).observe(field, { attributes: true, attributeFilter: ['readonly'], attributeOldValue: true });
  }, mark);
  return () => page.evaluate((mark) => (window as unknown as Record<string, boolean>)[mark], mark);
}

/** Switches the entry on or off from the page, and waits for the server to have saved it. */
async function switchEntry(page: Page, name: string, on: boolean) {
  const saved = page.waitForResponse(
    (answer) => answer.request().method() === 'PUT' && new URL(answer.url()).pathname === '/api/v1/settings/ai',
  );
  await entrySwitch(page, name).click();
  expect((await saved).status()).toBe(200);
  await expect(entrySwitch(page, name)).toHaveAttribute('aria-checked', String(on));
}

/** The requests the page sends from now on whose method is `method` and whose path `path` matches, in order. */
function watch(page: Page, method: string, path: string | RegExp): Request[] {
  const seen: Request[] = [];
  page.on('request', (request) => {
    const { pathname } = new URL(request.url());
    if (request.method() === method && (typeof path === 'string' ? pathname === path : path.test(pathname)))
      seen.push(request);
  });
  return seen;
}

/** What the page reads of jobs from now on: each answer's path, and each job's id and state as read, in order. */
function jobReads(page: Page) {
  const seen: Response[] = [];
  page.on('response', (answer) => {
    if (answer.request().method() === 'GET' && JOB.test(new URL(answer.url()).pathname)) seen.push(answer);
  });
  return {
    paths: () => seen.map((each) => new URL(each.url()).pathname),
    states: () =>
      Promise.all(
        seen.map(async (each) => {
          const job = (await each.json()) as { id: string; state: string };
          return `${job.id} ${job.state}`;
        }),
      ),
  };
}

/** Each request's Idempotency-Key and body: one confirmation's sendings are all the same. */
const asSent = (requests: Request[]) =>
  requests.map((each) => ({ key: each.headers()['idempotency-key'], body: each.postDataJSON() as unknown }));

test('testing a cloud model shows what it may spend; cancelled, nothing is sent', async ({ page }) => {
  await signIn(page);
  const sent = watch(page, 'POST', TEST_PATH);
  await testButton(page, CLOUD).click();
  const dialog = probeDialog(page, CLOUD);
  await expect(dialog).toContainText(CLOUD_MODEL);
  await expect(maxCost(page, CLOUD)).toHaveValue('0.01');
  await dialog.getByRole('button', { name: zh('common.cancel') }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.reload(); // whatever the page had still on its way is sent or given up by now
  await expect(row(page, CLOUD)).toBeVisible();
  expect(sent).toHaveLength(0);
});

test('confirmed, the amount shown is sent; its job is followed to its end, said, and shown on the entry', async ({
  page,
}) => {
  await signIn(page);
  const sent = watch(page, 'POST', TEST_PATH);
  const read = jobReads(page);
  await testButton(page, CLOUD).click();
  await maxCost(page, CLOUD).fill('0.05');
  await expect(maxCost(page, CLOUD)).toHaveValue('0.05');
  const shown = await maxCost(page, CLOUD).inputValue(); // what the user sees as they confirm
  // The worker is held back: the page reads the job queued first, and keeps reading until it has ended.
  const go = await holdWorker();
  let receipt: Receipt;
  try {
    await confirm(page, CLOUD).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.getByRole('status')).toContainText(say('settings.models.probe.testing', CLOUD));
    expect(sent).toHaveLength(1);
    const [request] = sent;
    expect(request?.postDataJSON()).toEqual({
      allow_billable: true,
      max_cost: Number(shown),
      provider_id: expect.stringMatching(/^[0-9a-f-]{36}$/),
      provider_version: expect.stringMatching(/^[0-9a-f]{64}$/),
    });
    expect(request?.headers()['idempotency-key']).toMatch(UUID_V4);
    const answer = await request?.response();
    expect(answer?.status()).toBe(202);
    receipt = (await answer?.json()) as Receipt;
    await expect.poll(read.states).toContain(`${receipt.job_id} queued`);
    await expect(page.getByRole('status')).not.toContainText(say('settings.models.probe.ok', CLOUD));
  } finally {
    go();
  }
  await expect(page.getByRole('status')).toContainText(say('settings.models.probe.ok', CLOUD), {
    timeout: WORKER_MS,
  });
  expect((await read.states()).at(-1)).toBe(`${receipt.job_id} succeeded`);
  expect(read.paths()).toEqual(read.paths().map(() => receipt.status_url));
  await expect(row(page, CLOUD)).toContainText(zh('settings.models.ok'));
  expect(sent).toHaveLength(1); // following the job and reading the settings again sent no other test
});

test('a model the instance runs, added from the page, is tested at once with nothing to spend', async ({ page }) => {
  await signIn(page);
  const addHost = page.getByRole('button', { name: zh('settings.models.add_host') });
  // Shown while a host model is left to add: each G4 run starts on a new database (tests/e2e/backend.py).
  await expect(addHost, 'the fake host model is not added yet').toBeVisible();
  await addHost.click();
  const dialog = page.getByRole('dialog', { name: zh('settings.models.add_host') });
  await expect(dialog.getByLabel(zh('settings.models.host_model'))).toContainText(HOST_MODEL);
  await dialog.getByRole('button', { name: zh('settings.models.add') }).click();
  await expect(row(page, HOST_MODEL)).toContainText(zh('settings.models.untested'));
  const sent = watch(page, 'POST', TEST_PATH);
  await testButton(page, HOST_MODEL).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('status')).toContainText(say('settings.models.probe.testing', HOST_MODEL));
  expect(sent.map((each) => (each.postDataJSON() as { max_cost: number }).max_cost)).toEqual([0]);
  await expect(page.getByRole('status')).toContainText(say('settings.models.probe.ok', HOST_MODEL), {
    timeout: WORKER_MS,
  });
  await expect(row(page, HOST_MODEL)).toContainText(zh('settings.models.ok'));
});

test('its answer lost once queued, sent again with the same key: a 503, then the first receipt; one job', async ({
  page,
}) => {
  await page.clock.install(); // time goes on as it does, and the test can run it on (`unasked`)
  await signIn(page);
  const sent = watch(page, 'POST', TEST_PATH);
  const ASKED = '0.02'; // not the default: the amount confirmed stays, shown and sent, through each answer
  // The amount confirmed stays shown and locked, as long as the dialog is open.
  const locked = () => lockedAt(page, CLOUD, ASKED);
  // Nothing more is sent unless the user presses: not once the answer is in, nor when the page's timers have run;
  // and the amount is locked all along (looked at as soon as the answer is in, and again after).
  const unasked = async (count: number) => {
    await page.waitForTimeout(QUIET_MS);
    await locked();
    await page.clock.runFor(LATER_MS);
    expect(sent).toHaveLength(count);
    await locked();
  };
  const read = jobReads(page);
  const queued: string[] = []; // the job of each receipt the server gave, whether the page got it or not
  let calls = 0;
  await page.route(`**${TEST_PATH}`, async (route) => {
    calls += 1;
    if (calls === 2) return route.fulfill({ status: 503, contentType: 'application/json', body: UNAVAILABLE });
    const response = await route.fetch();
    expect(response.status()).toBe(202);
    queued.push(((await response.json()) as Receipt).job_id);
    // The first is queued, and its answer never reaches the page; the third is the server's own answer.
    return calls === 1 ? route.abort('failed') : route.fulfill({ response });
  });
  await testButton(page, CLOUD).click();
  await maxCost(page, CLOUD).fill(ASKED);
  await expect(maxCost(page, CLOUD)).toHaveValue(ASKED);
  const unlocked = await watchUnlock(page, CLOUD);
  await confirm(page, CLOUD).click();
  const note = probeDialog(page, CLOUD).getByRole('alert');
  await expect(note).toHaveText(zh('settings.models.probe.unknown'));
  await locked(); // as the answer is said
  // Each time it is the user who sends it again: the dialog waits for the press, and sends nothing by itself.
  await unasked(1);
  await confirm(page, CLOUD).click();
  await expect.poll(() => sent.length).toBe(2);
  expect((await sent[1]?.response())?.status()).toBe(503);
  await unasked(2);
  await expect(note).toHaveText(zh('settings.models.probe.unknown'));
  expect(await unlocked(), 'the amount was locked from the first press on').toBe(false);
  await confirm(page, CLOUD).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('status')).toContainText(say('settings.models.probe.ok', CLOUD), {
    timeout: WORKER_MS,
  });
  const [first] = asSent(sent);
  expect(first?.key).toMatch(UUID_V4);
  expect(first?.body).toMatchObject({ max_cost: Number(ASKED) });
  expect(asSent(sent)).toEqual([first, first, first]);
  expect(queued).toEqual([queued[0], queued[0]]); // the key's job given back: no other was queued
  expect(read.paths()).toEqual(read.paths().map(() => `/api/v1/jobs/${queued[0]}`));
  expect((await read.states()).at(-1)).toBe(`${queued[0]} succeeded`);
  expect(sent).toHaveLength(3);
});

test('refused while off, the first arrives once switched on: tested again, it is sent as it was; one job', async ({
  page,
  context,
}) => {
  await signIn(page);
  const sent = watch(page, 'POST', TEST_PATH);
  const ASKED = '0.03'; // not the default: the page must keep what was confirmed
  // The first sending is kept from the server, the page told nothing came back: it arrives once the entry is on again.
  let caught: (request: Request) => void = () => {};
  const held = new Promise<Request>((resolve) => (caught = resolve));
  let calls = 0;
  await page.route(`**${TEST_PATH}`, async (route) => {
    calls += 1;
    if (calls > 1) return route.continue();
    caught(route.request());
    return route.abort('failed');
  });
  await testButton(page, CLOUD).click();
  await maxCost(page, CLOUD).fill(ASKED);
  await expect(maxCost(page, CLOUD)).toHaveValue(ASKED);
  const unlocked = await watchUnlock(page, CLOUD);
  await confirm(page, CLOUD).click();
  await expect(probeDialog(page, CLOUD).getByRole('alert')).toHaveText(zh('settings.models.probe.unknown'));
  // Switched off from another tab of the same session; sent again, the request is refused (422 body.provider_id).
  const other = await context.newPage();
  await other.goto('/settings/models');
  await switchEntry(other, CLOUD, false);
  await lockedAt(page, CLOUD, ASKED); // what is sent again, as the user sees it
  expect(await unlocked(), 'the amount was locked from the first press on').toBe(false);
  await confirm(page, CLOUD).click();
  await expect(page.getByRole('status')).toContainText(zh('settings.models.probe.refused'));
  expect((await sent[1]?.response())?.status()).toBe(422);
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(entrySwitch(page, CLOUD)).toHaveAttribute('aria-checked', 'false'); // the settings read again
  // Switched on again; only then does the first arrive, and it is queued.
  await switchEntry(other, CLOUD, true);
  const first = await held;
  const headers = await first.allHeaders();
  const late = await page.request.post(TEST_PATH, {
    headers: {
      'Content-Type': 'application/json',
      'Idempotency-Key': headers['idempotency-key'] ?? '',
      'X-CSRF-Token': headers['x-csrf-token'] ?? '',
      Origin: new URL(page.url()).origin,
    },
    data: first.postData() ?? '',
  });
  expect(late.status()).toBe(202);
  const job = ((await late.json()) as Receipt).job_id;
  // The page reads the settings again as it comes back to the section (no reload: what it keeps stays).
  await page.getByRole('link', { name: zh('settings.section.tokens'), exact: true }).click();
  await page.getByRole('link', { name: zh('settings.section.models'), exact: true }).click();
  await expect(entrySwitch(page, CLOUD)).toHaveAttribute('aria-checked', 'true');
  // Tested again: the request kept opens with its amount locked, and is sent as it was.
  await testButton(page, CLOUD).click();
  await expect(probeDialog(page, CLOUD).getByRole('alert')).toHaveText(zh('settings.models.probe.unknown'));
  await lockedAt(page, CLOUD, ASKED);
  await confirm(page, CLOUD).click();
  await expect(page.getByRole('status')).toContainText(say('settings.models.probe.ok', CLOUD), {
    timeout: WORKER_MS,
  });
  expect(sent).toHaveLength(3);
  const [sending] = asSent(sent);
  expect(asSent(sent)).toEqual([sending, sending, sending]);
  expect(sending?.body).toMatchObject({ max_cost: Number(ASKED) }); // the amount confirmed, each time
  const answer = await sent[2]?.response();
  expect(answer?.status()).toBe(202);
  expect(((await answer?.json()) as Receipt).job_id).toBe(job); // the key's job given back: no other was queued
});
