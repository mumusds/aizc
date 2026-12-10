// T033's files in a real browser against the real API and worker (ADR-083's end-to-end acceptance): a Markdown file,
// a DOCX, a PDF and a PNG dropped on the command bar and saved with Enter. Each is uploaded once the one before was
// answered; the PNG is not taken, so the save is previewed first, the PNG listed as not supported and not sent; saved,
// the other three are notes, converted by the worker (each in a child process of its own), read in the reader, and
// their originals downloaded byte for byte under their own names.
import { randomUUID } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { expect, type Locator, type Page, type Response, test } from '@playwright/test';
import { account } from './accounts.ts';
import { copy } from './copy.ts';
import { type Dropped, docx, pdf, PNG } from './files.ts';

const CONVERT_MS = 60_000; // three files, each converted in a child process of its own, for three engines on one machine
const ASSETS = '/api/v1/assets';
const SAVES = '/api/v1/ingestions';
const PREVIEW = '/api/v1/ingestions/preview';

const text = copy('zh-CN');
const say = (key: string, count: number) => text(key).replace('{count}', String(count));
test.use({ locale: 'zh-CN' });

async function signedIn(page: Page) {
  const { username, password } = account('uploads');
  await page.goto('/login');
  await page.getByLabel(text('auth.username')).fill(username);
  await page.getByLabel(text('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: text('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
}

/** Drops `files` on `target` as a person drags them from their desktop: a drag over it, then the drop. */
async function drop(page: Page, target: Locator, files: Dropped[]) {
  const dataTransfer = await page.evaluateHandle(
    (each) => {
      const data = new DataTransfer();
      for (const { name, type, base64 } of each) {
        const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
        data.items.add(new File([bytes], name, { type }));
      }
      return data;
    },
    files.map(({ name, type, bytes }) => ({ name, type, base64: bytes.toString('base64') })),
  );
  await target.dispatchEvent('dragover', { dataTransfer });
  await target.dispatchEvent('drop', { dataTransfer });
}

const posted = (path: string) => (response: Response) =>
  new URL(response.url()).pathname === path && response.request().method() === 'POST';

test('an MD, a DOCX and a PDF dropped on the bar are saved as notes, read and downloaded; a PNG is not supported', async ({
  page,
}) => {
  test.setTimeout(CONVERT_MS + 60_000);
  await signedIn(page);
  const run = randomUUID().slice(0, 8); // this run's own bytes: a file saved before would merge into its document
  const said = {
    md: `第一项：确认上传的文件能读 ${run}。`,
    docx: `设计说明的第一段，上传以后能读 ${run}。`,
    pdf: `The first line of the paper and its second line ${run}`, // two lines of one paragraph, joined by a space
  };
  const md: Dropped = {
    name: `会议纪要-${run}.md`,
    type: 'text/markdown',
    bytes: Buffer.from(`## 议程\n\n${said.md}\n\n- 另一项\n`, 'utf8'),
  };
  const word: Dropped = {
    name: `设计说明-${run}.docx`,
    type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    bytes: docx('设计说明', [said.docx]),
  };
  const paper: Dropped = {
    name: `paper-${run}.pdf`,
    type: 'application/pdf',
    bytes: pdf(['The first line of the paper', `and its second line ${run}`], ['The second page has its own text.']),
  };
  const image: Dropped = { name: `截图-${run}.png`, type: 'image/png', bytes: PNG };
  const notes = [
    { file: md, says: said.md },
    { file: word, says: said.docx },
    { file: paper, says: said.pdf },
  ];
  const titleOf = (file: Dropped) => file.name.replace(/\.[^.]+$/, ''); // a file's document: its name, no extension
  const titles = notes.map(({ file }) => titleOf(file));
  const dropped = [...notes.map(({ file }) => file), image];
  const field = page.getByRole('textbox', { name: text('command.label') });

  // Dropped on the bar: each waits under the field, in the order dropped.
  await drop(page, field, dropped);
  await expect(page.locator('.cmd__files .tag__name')).toHaveText(dropped.map(({ name }) => name));

  // Enter: uploaded one at a time, the PNG refused for its kind (415), then the save previewed with the three taken.
  const asked: string[] = [];
  const answers: Response[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === ASSETS) asked.push('asked');
  });
  page.on('response', (response) => {
    if (!posted(ASSETS)(response)) return;
    asked.push(`answered ${response.status()}`);
    answers.push(response);
  });
  const previewed = page.waitForResponse(posted(PREVIEW));
  await field.press('Enter');
  const preview = await previewed;
  expect(preview.status()).toBe(200);
  const one = (status: number) => ['asked', `answered ${status}`];
  expect(asked).toEqual([...one(201), ...one(201), ...one(201), ...one(415)]);
  const ids = await Promise.all(
    answers.slice(0, 3).map(async (answer) => ((await answer.json()) as { id: string }).id),
  );
  const previewAsked = preview.request().postDataJSON() as Record<string, unknown>;
  expect(previewAsked.asset_ids).toEqual(ids);
  expect(previewAsked).not.toHaveProperty('input_text'); // files alone: no text sent

  // The preview: three new notes, none saved before or repeated, and the PNG not supported, for its kind.
  const dialog = page.getByRole('dialog', { name: text('batch.preview.title') });
  await expect(dialog.locator('.batch__counts dt')).toHaveText(
    ['batch.preview.new', 'batch.preview.existing', 'batch.preview.repeated', 'batch.preview.unsupported'].map(text),
  );
  await expect(dialog.locator('.batch__counts dd')).toHaveText(['3', '0', '0', '1']);
  const rows = dialog.locator('.row');
  await expect(rows.locator('.row__title')).toHaveText([...titles, image.name]);
  await expect(rows.getByRole('img', { name: text('type.document') })).toHaveCount(3);
  await expect(rows.nth(3).locator('.row__sub')).toHaveText(text('batch.unsupported.type'));
  await expect(rows.nth(3)).toContainText(text('batch.preview.unsupported'));

  // Saved: only the three taken, in the bar's order; a row each on the receipt, a note titled by its file's name.
  const accepted = page.waitForResponse(posted(SAVES));
  await dialog.getByRole('button', { name: say('batch.preview.confirm', 3) }).click();
  const saved = await accepted;
  expect(saved.status()).toBe(202);
  const sent = saved.request().postDataJSON() as Record<string, unknown>;
  expect(sent.asset_ids).toEqual(ids);
  expect(sent).not.toHaveProperty('input_text');
  expect(asked).toHaveLength(8); // nothing uploaded again
  await expect(dialog).toHaveCount(0);
  await expect(page.locator('.cmd__files')).toHaveCount(0);
  const receipt = page.locator('section.receipts .row');
  await expect(receipt.locator('.row__title')).toHaveText(titles);
  await expect(receipt.getByRole('img', { name: text('type.document') })).toHaveCount(3);
  // converted: each done, the PDF's layout to be checked against its original (ADR-083 points 3 and 5)
  await expect(receipt.locator('.pill')).toHaveText(
    titles.map(() => text('receipt.done')),
    { timeout: CONVERT_MS },
  );
  await expect(receipt.nth(2).locator('.row__sub')).toHaveText(text('receipt.file.review'));

  // Each opened from its row: its text read; its original downloaded, the bytes dropped, under the name dropped.
  for (const [at, { file, says }] of notes.entries()) {
    if (at > 0) await page.goBack();
    await receipt.nth(at).getByRole('link').click();
    await expect(page).toHaveURL(/\/item\/[^/]+$/);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(titleOf(file));
    await expect(page.locator('.prose')).toContainText(says);
    await page.getByRole('button', { name: text('reader.view.original') }).click();
    const link = page.getByRole('link', { name: text('reader.download_original') });
    await expect(link).toHaveAttribute('href', `${ASSETS}/${String(ids[at])}`);
    const downloading = page.waitForEvent('download');
    await link.click();
    const download = await downloading;
    expect(download.suggestedFilename()).toBe(file.name);
    expect((await readFile(await download.path())).equals(file.bytes)).toBe(true);
  }
});
