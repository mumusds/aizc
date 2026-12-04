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
  assert.equal(result.fatalErrorCount, 0, `the sample does not parse: ${code}`); // zero refusals must mean something
  return result.messages.filter((message) => message.ruleId === 'no-restricted-syntax').length;
}

const wrap = (jsx: string) =>
  `declare const text: (key: string) => string;\nexport const F = ({ x }: { x: string }) => ${jsx};\n`;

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
  const named = "export const brand = '知藏';\n"; // Chinese anywhere: the shown-text rules have no say here
  assert.equal(await refusals(named, 'frontend/apps/web/src/Fixture.ts'), 1);
  const escaped = 'export const label = `\\u4fdd\\u5b58`;\n'; // 保存, spelled in escapes
  assert.equal(await refusals(escaped, 'frontend/apps/web/src/Fixture.ts'), 1);
  const template = 'export const t = (n: number) => `已存入 ${n} 条`;\n'; // two Chinese parts, one refusal each
  assert.equal(await refusals(template, 'frontend/apps/web/src/Fixture.ts'), 2);
  const shown = "declare const text: (key: string) => string; document.title = text('app.full_name');\n";
  assert.equal(await refusals(shown, 'frontend/apps/web/src/Fixture.ts'), 0);
  const bracketed = "declare const text: (key: string) => string; document['title'] = text('app.full_name');\n";
  assert.equal(await refusals(bracketed, 'frontend/apps/web/src/Fixture.ts'), 0);
});

test('copy in a branch that decides what is shown is refused, each branch', async () => {
  const cases: [string, number][] = [
    ["<button aria-label={x ? 'Close' : 'Open'} />", 2],
    ["<p>{x ? 'Open' : 'Closed'}</p>", 2],
    ["<p>{x && 'None'}</p>", 1],
    ["<p>{x ? (x === 'a' ? 'A' : 'B') : 'C'}</p>", 3],
  ];
  for (const [jsx, count] of cases) assert.equal(await refusals(wrap(jsx)), count, jsx);
});

test("a native control's own visible text is refused; a data value is not", async () => {
  const cases: [string, number][] = [
    ['<input type="submit" value="Save" />', 1],
    ['<input value="Reset" type="reset" />', 1],
    ["<input type=\"button\" value={x ? 'On' : 'Off'} />", 2],
    ['<select><optgroup label="Settings"><option label="English" value="en" /></optgroup></select>', 2],
    ['<input type={\'submit\'} value="Save" />', 1],
    ['<input type={\'hidden\'} value="en" />', 0],
    ["<input type={x ? 'submit' : 'button'} value=\"Save\" />", 1],
    ["<input type={x ? 'hidden' : 'text'} value=\"en\" />", 0],
    ['<button children="Save" />', 1],
    ['<div role="slider" aria-valuetext="Half" />', 1],
    ['<input type="SUBMIT" value="Save" />', 1], // HTML reads the type without regard to case
    ["<input type={x === 'submit' ? 'hidden' : 'checkbox'} value=\"en\" />", 0], // only the outcomes count
    ['<FormattedMessage id="draft.save" defaultMessage="Save draft" />', 1],
    ['<FormattedMessage id="app.full_name" />', 0],
    ['<input type={`submit`} value="Save" />', 1], // a template without placeholders is as fixed as a string
    ["<input type={(x && 'submit') ? 'hidden' : 'text'} value=\"en\" />", 0], // in the condition, not an outcome
    ["<input type={x ? 'text' : x === 'a' ? 'reset' : 'hidden'} value=\"Undo\" />", 1], // nested outcome
    ['<input type="hidden" value="en" />', 0],
    ['<select><option value="en">{x}</option></select>', 0],
  ];
  for (const [jsx, count] of cases) assert.equal(await refusals(wrap(jsx)), count, jsx);
});

test('copy assigned or passed where it is shown, outside JSX, is refused', async () => {
  const cases: [string, number][] = [
    ["document.title = 'Settings';\n", 1],
    ['declare const el: HTMLElement; el.textContent = `${1} saved`;\n', 1],
    ["declare const el: HTMLElement; declare const x: boolean; el.ariaLabel = x ? 'On' : 'Off';\n", 2],
    ["alert('Saved');\n", 1],
    ['declare const n: number; window.confirm(`Delete ${n}?`);\n', 1],
    [
      "declare const intl: { formatMessage: (d: object) => string }; intl.formatMessage({ id: 'x', defaultMessage: 'Save draft' });\n",
      1,
    ],
    [
      "declare const intl: { formatMessage: (d: object) => string }; intl.formatMessage({ id: 'x', 'defaultMessage': 'Save draft' });\n",
      1,
    ],
    [
      "declare const intl: { formatMessage: (d: object) => string }; declare const text: (k: string) => string; intl.formatMessage({ id: 'x', 'defaultMessage': text('app.full_name') });\n",
      0,
    ],
    ["declare const intl: { formatMessage: (d: object) => string }; intl.formatMessage({ id: 'app.full_name' });\n", 0],
    ["declare const failed: boolean; alert(failed ? 'Save failed' : 'Saved');\n", 2],
    ["document['title'] = 'Settings';\n", 1],
    ["window['confirm']('Delete?');\n", 1],
  ];
  for (const [code, count] of cases) {
    assert.equal(await refusals(code, 'frontend/apps/web/src/Fixture.ts'), count, code);
  }
});

test('logs may be written in Chinese; the same words shown on the page may not', async () => {
  assert.equal(await refusals("console.info('语言切换完成');\n", 'frontend/apps/web/src/Fixture.ts'), 0);
  assert.equal(await refusals('console.warn(`切换失败 ${1}`);\n', 'frontend/apps/web/src/Fixture.ts'), 0);
  assert.equal(await refusals("document.title = '语言切换完成';\n", 'frontend/apps/web/src/Fixture.ts'), 2);
  assert.equal(await refusals("console.info({ message: '切换完成' });\n", 'frontend/apps/web/src/Fixture.ts'), 0);
  assert.equal(await refusals("window.console.warn('切换失败');\n", 'frontend/apps/web/src/Fixture.ts'), 0);
  assert.equal(await refusals("globalThis.console.warn('切换失败');\n", 'frontend/apps/web/src/Fixture.ts'), 0);
  const pane = "const panes = { console: document.body }; panes.console.append('就绪');\n"; // not a log: shown
  assert.equal(await refusals(pane, 'frontend/apps/web/src/Fixture.ts'), 1);
  const either = "declare const ok: boolean; console.warn(ok ? '成功' : '失败');\n";
  assert.equal(await refusals(either, 'frontend/apps/web/src/Fixture.ts'), 0);
  const both = "declare const el: HTMLElement; console.info((el.textContent = '完成'));\n"; // logged, and shown
  assert.equal(await refusals(both, 'frontend/apps/web/src/Fixture.ts'), 1);
});

test('copy from the catalogs, and plain markup, pass', async () => {
  for (const jsx of [
    '<p>{x}</p>',
    '<p> </p>',
    '<p className="note" data-testid="draft">{x}</p>',
    '<img alt={x} />',
    '<img alt="" />', // a decorative image
    "<div className={x ? 'open' : 'shut'} />", // not copy
    "<button>{text(x ? 'vault.unlock' : 'vault.lock_now')}</button>", // catalog keys, inside the call
  ]) {
    assert.equal(await refusals(wrap(jsx)), 0, jsx);
  }
});

test('styles live in CSS with the tokens: no style attribute, no style written from code, no hex colour', async () => {
  const cases: [string, number][] = [
    ["export const S = () => <p style={{ color: 'red' }} />;\n", 1],
    ['declare const el: HTMLElement; el.style.color = `var(--text)`;\n', 1],
    ["declare const el: HTMLElement; el.style = 'gap: 3px';\n", 1],
    ["declare const el: HTMLElement; el.style.setProperty('--gap', '3px');\n", 1],
    ["export const accent = '#1f3a6e';\n", 1],
    ['export const accent = `#FFF`;\n', 1],
    ['export const S = () => <p className="note" data-state={\'on\'} />;\n', 0],
    ["export const route = '#/login';\n", 0], // a route, not a colour
    ['declare const el: HTMLElement; export const shown = el.style.display;\n', 0], // reading is not styling
  ];
  for (const [code, count] of cases) {
    assert.equal(await refusals(code, 'frontend/apps/web/src/Fixture.tsx'), count, code);
  }
});

test('tests may hold literal copy (docs/37 §1)', async () => {
  assert.equal(await refusals(wrap('<p>存入 Save</p>'), 'frontend/apps/web/src/Fixture.test.tsx'), 0);
});

test('generated contract data is exempt from the copy rules only as the one file checked against the contract', async () => {
  const data = "export const REGISTRY = { name_zh: '开源' } as const;\n";
  assert.equal(await refusals(data, 'frontend/packages/command-core/src/registry.generated.ts'), 0);
  assert.equal(
    await refusals(data, 'frontend/packages/command-core/src/labels.generated.ts'),
    1,
    'another generated file',
  );
  assert.equal(await refusals(data, 'frontend/apps/web/src/registry.generated.ts'), 1, 'the same name elsewhere');
});
