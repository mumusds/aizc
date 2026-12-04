// T015 in a real browser against the real API and worker: Settings > Access tokens makes a token whose secret is shown
// once; a program holding a token with ingest:write saves generated Markdown (202) and follows it until the worker has
// made its article, while one with a read scope alone is refused (403); revoked here, the token is refused (401).
// Another signed-in device is listed and signed out from here, and that device's session ends.
import { randomUUID } from 'node:crypto';
import { type APIRequestContext, expect, type Locator, type Page, test } from '@playwright/test';
import { account, type Name } from './accounts.ts';
import { copy } from './copy.ts';

const zh = copy('zh-CN');
const WORKER_MS = 20_000; // the worker takes a job within a cycle; generous for three engines on one machine
// The section shows each token's secret once, and a program sends it with each request: a trace (the page's DOM, each
// request's headers) or a screenshot taken then would carry an API key, which no screenshot or log may (docs/18 §6).
// This file keeps neither; its log and junit name no secret either (each check of one says only whether it held).
test.use({ locale: 'zh-CN', trace: 'off', screenshot: 'off' });

// However a test here ends (an assertion that failed, a wait that ran out the test's time while a secret was shown),
// its page is left blank before Playwright looks at it: after a failure it snapshots the page for error-context.md when
// the page's context closes, which comes after this hook.
test.afterEach(async ({ page }) => {
  await page.goto('about:blank');
});

// Not hidden by visibility, nor transparent (an ancestor's opacity counts too), which Playwright's own visibility does
// not look at; each option under both its names, as the three engines took them up at different times.
const SEEN: CheckVisibilityOptions = {
  opacityProperty: true,
  checkOpacity: true,
  visibilityProperty: true,
  checkVisibilityCSS: true,
};

/**
 * Each of `elements`, in order: whether one sees it and its text. Seen is what Playwright counts as visible (a box with
 * an area, a shrunk one not; not hidden by visibility) and also not transparent (SEEN).
 */
function looks(elements: Locator): Promise<{ seen: boolean; text: string }[]> {
  return elements.evaluateAll(
    (all, options) =>
      all.map((element) => {
        const box = element.getBoundingClientRect();
        return {
          seen: box.width > 0 && box.height > 0 && element.checkVisibility(options),
          text: (element as HTMLElement).innerText.trim(),
        };
      }),
    SEEN,
  );
}

/** The text of each of `elements` that one sees (looks), in order. */
async function seen(elements: Locator): Promise<string[]> {
  return (await looks(elements)).filter((one) => one.seen).map((one) => one.text);
}

/**
 * Whether `secret` is anywhere on the page: in its markup, in its text (one secret split across elements included, as
 * the text runs on from one to the next) or in a field's value. A yes or a no, never the secret itself.
 */
async function shows(page: Page, secret: string): Promise<boolean> {
  const texts = await page.evaluate(() => [
    document.documentElement.textContent ?? '',
    document.body.innerText,
    ...[...document.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>('input, textarea')].map(
      (field) => field.value,
    ),
  ]);
  return [await page.content(), ...texts].some((text) => text.includes(secret));
}

/**
 * Runs `steps`; should one fail, what Playwright keeps of the failure holds no secret. An assertion's error carries the
 * page as it was when it failed (its matcher result's snapshot, written to error-context.md), and its message may name
 * what it found (a request's call log names its headers, a token's among them): the failure goes on as its message and
 * stack alone, each of `secrets` taken out. One that comes after the test ran out of time (its context closing ends a
 * wait still under way) goes the same way; the page itself is left blank by the hook above.
 */
async function keepingNoSecret(secrets: string[], steps: () => Promise<void>) {
  try {
    await steps();
  } catch (failure) {
    const redact = (told: string) =>
      secrets.reduce((out, secret) => (secret === '' ? out : out.split(secret).join('[secret]')), told);
    const caught = failure instanceof Error ? failure : new Error(String(failure));
    const failed = new Error(redact(caught.message));
    failed.stack = redact(caught.stack ?? caught.message);
    throw failed;
  }
}

async function signIn(page: Page, name: Name) {
  const { username, password } = account(name);
  await page.goto('/login');
  await page.getByLabel(zh('auth.username')).fill(username);
  await page.getByLabel(zh('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: zh('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
}

async function openTokens(page: Page) {
  await page.goto('/settings/tokens');
  await expect(page.getByRole('heading', { name: zh('settings.section.tokens') })).toBeVisible();
}

/**
 * Makes a token in the section with `name` and exactly `scopes` (the form starts with some checked, as the prototype),
 * and gives its secret as the dialog shows it once; closed, the secret is on the page no more.
 */
async function makeToken(page: Page, name: string, scopes: string[], secrets: string[]): Promise<string> {
  await page.getByRole('button', { name: zh('settings.tokens.create') }).click();
  const form = page.getByRole('dialog', { name: zh('settings.tokens.dialog_title') });
  await form.getByLabel(zh('settings.tokens.name')).fill(name);
  for (const box of await form.getByRole('checkbox').all()) {
    const scope = (await box.locator('xpath=..').innerText()).trim();
    await box.setChecked(scopes.includes(scope));
  }
  await form.getByRole('button', { name: zh('settings.tokens.submit') }).click();
  const made = page.getByRole('dialog', { name: zh('settings.tokens.created') });
  await expect(made.getByText(zh('settings.tokens.shown_once'))).toBeVisible();
  // Read in the page and checked by count and whether each is seen alone: no locator's account of the element (a
  // strict-mode error lists what it found) can carry the secret into the log.
  const found = await looks(page.locator('[role="dialog"] code.token'));
  expect(
    found.map((code) => code.seen),
    'one secret, shown',
  ).toEqual([true]);
  const secret = found[0]?.text ?? '';
  secrets.push(secret); // taken out of what a failure from here on keeps
  expect(secret.length > 0, 'a secret is shown').toBe(true);
  await made.getByRole('button', { name: zh('settings.tokens.saved') }).click();
  await expect(made).toBeHidden();
  expect(await page.locator('code.token').count(), 'no secret element left').toBe(0);
  expect(await shows(page, secret), 'the secret is on the page no more').toBe(false);
  return secret;
}

/** Saves generated Markdown the way a program does, with the token as its only credential. */
function saveArticle(request: APIRequestContext, secret: string, title: string) {
  return request.post('/api/v1/ingestions', {
    headers: { Authorization: `Bearer ${secret}`, 'Idempotency-Key': randomUUID() },
    data: {
      source_kind: 'ai_generated',
      client: 'cli',
      generated_content: { title, markdown: `# ${title}\n\nWritten by a program.`, producer: 'e2e' },
    },
  });
}

test('a token made here saves a program’s Markdown while it has ingest:write, and is refused once revoked', async ({
  page,
  request,
}) => {
  await signIn(page, 'tokens');
  await openTokens(page);
  const secrets: string[] = [];
  await keepingNoSecret(secrets, async () => {
    const writer = await makeToken(page, 'e2e writer', ['ingest:write', 'jobs:read'], secrets);
    const reader = await makeToken(page, 'e2e reader', ['resource:read'], secrets);
    // Listed by the server, not only by the page that made them: the section read again shows both, scope by scope.
    await page.reload();
    await expect(page.getByRole('heading', { name: zh('settings.section.tokens') })).toBeVisible();
    const rows = page.locator('table tbody tr');
    const writerRow = rows.filter({ hasText: 'e2e writer' });
    // Each row's scopes as one sees them (SEEN): exactly these.
    await expect.poll(() => seen(writerRow.locator('.scope'))).toEqual(['ingest:write', 'jobs:read']);
    await expect.poll(() => seen(rows.filter({ hasText: 'e2e reader' }).locator('.scope'))).toEqual(['resource:read']);
    expect(await page.locator('code.token').count(), 'no secret element').toBe(0);
    expect(await shows(page, writer), 'listed again, the writer’s secret is not shown again').toBe(false);
    expect(await shows(page, reader), 'listed again, the reader’s secret is not shown again').toBe(false);

    // The writer's save is taken (202) and followed with the same token until its article is made.
    const title = `e2e article ${randomUUID()}`;
    const saved = await saveArticle(request, writer, title);
    expect(saved.status()).toBe(202);
    const { ingestion_id: ingestion } = (await saved.json()) as { ingestion_id: string };
    const read = () =>
      request.get(`/api/v1/ingestions/${ingestion}`, { headers: { Authorization: `Bearer ${writer}` } });
    await expect
      .poll(async () => ((await (await read()).json()) as { status: string }).status, { timeout: WORKER_MS })
      .toBe('completed');
    // Made: the item names the article it became (a resource_id), not only the type the request implies.
    const done = (await (await read()).json()) as {
      items: { status: string; resource_type: string; resource_id: string | null }[];
    };
    expect(done.items.map((item) => [item.status, item.resource_type])).toEqual([['succeeded', 'article']]);
    expect(done.items[0]?.resource_id ?? '').toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/);

    // A token without ingest:write is refused, and nothing is saved with it.
    const refused = await saveArticle(request, reader, `e2e refused ${randomUUID()}`);
    expect(refused.status()).toBe(403);

    // Revoked here, after it is confirmed: the row says so, and the token is refused from then on.
    await writerRow.getByRole('button', { name: zh('settings.tokens.revoke') }).click();
    const confirm = page.getByRole('dialog', { name: zh('settings.tokens.revoke_title') });
    await confirm.getByRole('button', { name: zh('settings.tokens.revoke') }).click();
    await expect(confirm).toBeHidden();
    await expect(writerRow.getByText(zh('settings.tokens.revoked'))).toBeVisible();
    await expect(writerRow.getByRole('button', { name: zh('settings.tokens.revoke') })).toHaveCount(0);
    await page.reload(); // the server says so too
    await expect(writerRow.getByText(zh('settings.tokens.revoked'))).toBeVisible();
    await expect(writerRow.getByRole('button', { name: zh('settings.tokens.revoke') })).toHaveCount(0);
    await expect(
      rows.filter({ hasText: 'e2e reader' }).getByRole('button', { name: zh('settings.tokens.revoke') }),
    ).toBeVisible();
    expect((await saveArticle(request, writer, `e2e revoked ${randomUUID()}`)).status()).toBe(401);
    expect((await read()).status()).toBe(401);
  });
});

test('another signed-in device is listed and signed out from here, and its session ends', async ({ page, browser }) => {
  const other = await browser.newContext({ locale: 'zh-CN' });
  try {
    const away = await other.newPage();
    await signIn(away, 'devices');
    await signIn(page, 'devices');
    await openTokens(page);
    const devices = page
      .locator('section.panel')
      .filter({ has: page.getByRole('heading', { name: zh('settings.devices.title') }) })
      .locator('tbody tr');
    await expect(devices).toHaveCount(2);
    const here = devices.filter({ hasText: zh('settings.devices.current') });
    await expect(here).toHaveCount(1);
    await expect(here.getByRole('button', { name: zh('settings.devices.sign_out') })).toHaveCount(0);
    const there = devices.filter({ hasNotText: zh('settings.devices.current') });
    await there.getByRole('button', { name: zh('settings.devices.sign_out') }).click();
    await expect(page.getByRole('status')).toContainText(zh('settings.devices.signed_out'));
    await expect(devices).toHaveCount(1);
    await expect(devices.filter({ hasText: zh('settings.devices.current') })).toHaveCount(1);
    await page.reload(); // the server lists this device alone too
    await expect(devices.filter({ hasText: zh('settings.devices.current') })).toHaveCount(1);
    await expect(devices).toHaveCount(1);

    // The other device's session is over: the server no longer knows it, and its page goes back to signing in.
    expect((await away.request.get('/api/v1/auth/me')).status()).toBe(401);
    await away.reload();
    await expect(away).toHaveURL(/\/login$/);
    // This one is still signed in.
    expect((await page.request.get('/api/v1/auth/me')).status()).toBe(200);
  } finally {
    await other.close();
  }
});
