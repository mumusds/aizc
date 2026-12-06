// T029 in a real browser against the real API and worker (ADR-042 point 5, ADR-036 point 6): testing a cloud model
// shows what it may spend and sends the amount confirmed; cancelled, nothing is sent. Confirmed, its probe is queued on
// the real queue (T019), done by the worker with the fake model (ADR-036 point 10: nothing leaves, nothing is charged),
// followed by its receipt's status_url until it ends, said, and shown on the entry. A model the instance runs, added
// from the page, is tested at once with nothing to spend. tests/e2e/backend.py gives the account its fake entry.
import { expect, type Page, type Request, test } from '@playwright/test';
import { account } from './accounts.ts';
import { copy } from './copy.ts';

const zh = copy('zh-CN');
const say = (key: string, name: string) => zh(key).replace('{name}', name);
const CLOUD = '替身云'; // the remote fake entry, its model and prices (tests/e2e/backend.py, FAKE_REMOTE)
const CLOUD_MODEL = 'fake-m';
const HOST_MODEL = 'fake-h'; // the instance's fake host model (FAKE_HOST): added, its entry is named after it
const TEST_PATH = '/api/v1/settings/ai/test';
const JOB = /^\/api\/v1\/jobs\/[0-9a-f-]{36}$/;
const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const WORKER_MS = 20_000; // the worker takes a job within a cycle; generous for three engines on one machine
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

const row = (page: Page, name: string) => page.getByRole('row').filter({ hasText: name });
const testButton = (page: Page, name: string) =>
  row(page, name).getByRole('button', { name: zh('settings.models.test') });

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

test('testing a cloud model shows what it may spend; cancelled, nothing is sent', async ({ page }) => {
  await signIn(page);
  const sent = watch(page, 'POST', TEST_PATH);
  await testButton(page, CLOUD).click();
  const dialog = page.getByRole('dialog', { name: say('settings.models.probe.title', CLOUD) });
  await expect(dialog).toContainText(CLOUD_MODEL);
  await expect(dialog.getByLabel(zh('settings.models.probe.max_cost'))).toHaveValue('0.01');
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
  const read = watch(page, 'GET', JOB);
  await testButton(page, CLOUD).click();
  const dialog = page.getByRole('dialog', { name: say('settings.models.probe.title', CLOUD) });
  await dialog.getByLabel(zh('settings.models.probe.max_cost')).fill('0.05');
  await dialog.getByRole('button', { name: zh('settings.models.test') }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('status')).toContainText(say('settings.models.probe.testing', CLOUD));
  expect(sent).toHaveLength(1);
  const [request] = sent;
  expect(request?.postDataJSON()).toEqual({
    allow_billable: true,
    max_cost: 0.05, // as the dialog showed it when it was confirmed
    provider_id: expect.stringMatching(/^[0-9a-f-]{36}$/),
    provider_version: expect.stringMatching(/^[0-9a-f]{64}$/),
  });
  expect(request?.headers()['idempotency-key']).toMatch(UUID_V4);
  const answer = await request?.response();
  expect(answer?.status()).toBe(202);
  const receipt = (await answer?.json()) as { job_id: string; status_url: string };
  await expect(page.getByRole('status')).toContainText(say('settings.models.probe.ok', CLOUD), {
    timeout: WORKER_MS,
  });
  expect(read.length).toBeGreaterThan(0);
  expect(read.map((each) => new URL(each.url()).pathname)).toEqual(read.map(() => receipt.status_url));
  await expect(row(page, CLOUD)).toContainText(zh('settings.models.ok'));
});

test('a model the instance runs, added from the page, is tested at once with nothing to spend', async ({ page }) => {
  await signIn(page);
  await page.getByRole('button', { name: zh('settings.models.add_host') }).click();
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
