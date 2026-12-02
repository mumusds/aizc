// The proof docs/37 asks for: the project's own lint configuration refuses copy written into the source.
import assert from 'node:assert/strict';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { ESLint } from 'eslint';

const ROOT = fileURLToPath(new URL('../../../../', import.meta.url));
const eslint = new ESLint({ cwd: ROOT });

async function refusals(code: string, file = 'frontend/apps/web/src/Fixture.tsx'): Promise<number> {
  const [result] = await eslint.lintText(code, { filePath: join(ROOT, file) });
  assert.ok(result);
  return result.messages.filter((message) => message.ruleId === 'no-restricted-syntax').length;
}

const wrap = (jsx: string) => `export const F = ({ x }: { x: string }) => ${jsx};\n`;

test('copy written into JSX is refused, English or Chinese, as text, literal or attribute', async () => {
  for (const jsx of [
    '<p>Save</p>',
    '<p>存入</p>',
    "<p>{'Saved'}</p>",
    '<p>{`Saved ${x}`}</p>',
    '<img alt="logo" />',
    '<input placeholder="Search" />',
    '<b title="tip" />',
    '<i aria-label="close" />',
    "<i aria-label={'close'} />",
  ]) {
    assert.equal(await refusals(wrap(jsx)), 1, jsx);
  }
});

test('Chinese anywhere in the source is refused, not only in JSX', async () => {
  assert.equal(await refusals("document.title = '知藏';\n", 'frontend/apps/web/src/Fixture.ts'), 1);
  const template = 'export const t = (n: number) => `已存入 ${n} 条`;\n'; // two Chinese parts, one refusal each
  assert.equal(await refusals(template, 'frontend/apps/web/src/Fixture.ts'), 2);
});

test('copy from the catalogs, and plain markup, pass', async () => {
  for (const jsx of ['<p>{x}</p>', '<p> </p>', '<p className="note" data-testid="draft">{x}</p>', '<img alt={x} />']) {
    assert.equal(await refusals(wrap(jsx)), 0, jsx);
  }
});

test('tests may hold literal copy (docs/37 §1)', async () => {
  assert.equal(await refusals(wrap('<p>存入 Save</p>'), 'frontend/apps/web/src/Fixture.test.tsx'), 0);
});
