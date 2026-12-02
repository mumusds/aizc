import { dom } from '../dom.testing.ts';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { act, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { I18nProvider } from '../I18nProvider.tsx';
import { catalogs, LOCALES, type Locale } from '../i18n.ts';
import { Button } from './Button.tsx';
import { Field } from './Field.tsx';
import { type InputMode, ModeLabel } from './ModeLabel.tsx';
import { StatusBar } from './StatusBar.tsx';
import { Tag } from './Tag.tsx';
import { MARKED_TYPES, TypeMark } from './TypeMark.tsx';
import { plain as withoutPlaces, rules } from '../css.testing.ts';

const enums = JSON.parse(readFileSync(new URL('../../../../../contracts/enums.json', import.meta.url), 'utf8')) as {
  input_modes: InputMode[];
};

async function render(node: ReactNode, locale: Locale = 'zh-CN'): Promise<HTMLElement> {
  const container = dom.window.document.body.appendChild(dom.window.document.createElement('div'));
  await act(async () => createRoot(container).render(<I18nProvider initial={locale}>{node}</I18nProvider>));
  return container;
}

test('a button is a plain button unless told otherwise, and says how it looks in its classes', async () => {
  const shown = await render(
    <>
      <Button>a</Button>
      <Button variant="primary" type="submit" block>
        b
      </Button>
      <Button variant="ghost" small className="extra">
        c
      </Button>
    </>,
  );
  const [plain, primary, ghost] = [...shown.querySelectorAll('button')];
  assert.equal(plain?.type, 'button');
  assert.equal(plain?.className, 'btn');
  assert.equal(primary?.type, 'submit');
  assert.equal(primary?.className, 'btn btn--primary btn--block');
  assert.equal(ghost?.className, 'btn btn--ghost btn--sm extra');
});

test("a field's label names its input, and its help and error describe it", async () => {
  const shown = await render(
    <>
      <Field label="L1" name="user" />
      <Field label="L2" help="H" error="E" type="password" mono />
    </>,
  );
  const [bare, full] = [...shown.querySelectorAll('input')];
  assert.ok(bare && full);
  for (const input of [bare, full]) {
    assert.equal(shown.querySelector(`label[for="${input.id}"]`)?.parentElement, input.parentElement);
  }
  assert.equal(bare.getAttribute('aria-describedby'), null);
  assert.equal(bare.getAttribute('aria-invalid'), null);
  assert.equal(bare.name, 'user');
  const described = (full.getAttribute('aria-describedby') ?? '')
    .split(' ')
    .map((id) => shown.ownerDocument.getElementById(id)?.textContent);
  assert.deepEqual(described, ['H', 'E']);
  assert.equal(full.getAttribute('aria-invalid'), 'true');
  assert.equal(full.type, 'password');
  assert.equal(full.className, 'input input--mono');
});

test('each type mark shows its character in its type colour, and is named by its type, in either language', async () => {
  const css = readFileSync(new URL('./ui.css', import.meta.url), 'utf8');
  const keys = Object.keys(catalogs['zh-CN']).filter((key) => key.startsWith('mark.'));
  assert.deepEqual(
    MARKED_TYPES.map((type) => `mark.${type}`),
    keys,
    'every mark in the catalogs, and only those',
  );
  for (const locale of LOCALES) {
    const shown = await render(
      <>
        {MARKED_TYPES.map((type) => (
          <TypeMark key={type} type={type} />
        ))}
      </>,
      locale,
    );
    const marks = [...shown.querySelectorAll('.mark')];
    MARKED_TYPES.forEach((type, at) => {
      const mark = marks[at];
      assert.equal(mark?.getAttribute('role'), 'img');
      assert.equal(mark?.getAttribute('aria-label'), catalogs[locale][`type.${type}`]);
      assert.equal(mark?.textContent, catalogs[locale][`mark.${type}`]);
      assert.equal(mark?.firstElementChild?.getAttribute('aria-hidden'), 'true');
      const hue = type.split('.')[0] ?? ''; // a subtype takes its type's colour (website.video: website)
      assert.equal(mark?.className, `mark mark--${hue}`);
      assert.match(
        css,
        new RegExp(`\\.mark--${hue} \\{\\s*--c: var\\(--type-${hue}\\);\\s*--cs: var\\(--type-${hue}-soft\\);`),
      );
    });
  }
  const small = await render(<TypeMark type="note.snippet" small />);
  assert.equal(small.querySelector('.mark')?.className, 'mark mark--note mark--sm');
});

test('the mode label says every input mode in words, in its colour, and is read out when it changes', async () => {
  const css = readFileSync(new URL('./ui.css', import.meta.url), 'utf8');
  for (const mode of enums.input_modes) {
    assert.match(
      css,
      new RegExp(
        `\\[data-mode='${mode}'\\] \\{\\s*--mode: var\\(--mode-${mode}\\);\\s*--mode-soft: var\\(--mode-${mode}-soft\\);`,
      ),
    );
    for (const locale of LOCALES) {
      const label = (await render(<ModeLabel mode={mode} />, locale)).querySelector('.mode-label');
      assert.equal(label?.textContent, catalogs[locale][`command.mode.${mode}`]);
      assert.equal(label?.getAttribute('data-mode'), mode);
      assert.equal(label?.getAttribute('aria-live'), 'polite');
    }
  }
});

test('a tag shows who added it, by its border, on hover and to a screen reader, and whether it is chosen', async () => {
  for (const locale of LOCALES) {
    const shown = await render(
      <>
        <Tag by="user">a</Tag>
        <Tag by="ai">b</Tag>
        <Tag by="user" on>
          c
        </Tag>
      </>,
      locale,
    );
    const tags = [...shown.querySelectorAll(':scope > .tag')];
    const [user, ai] = [catalogs[locale]['tag.by_user'], catalogs[locale]['tag.by_ai']];
    assert.deepEqual(
      tags.map((tag) => [tag.className, tag.getAttribute('title'), tag.querySelector('.sr-only')?.textContent]),
      [
        ['tag', user, user],
        ['tag tag--ai', ai, ai],
        ['tag tag--on', user, user],
      ],
    );
    assert.equal(tags[1]?.firstChild?.textContent, 'b', 'the tag itself comes first');
  }
});

test("the status bar shows each segment's words, its dot only repeating them", async () => {
  const shown = await render(
    <StatusBar
      segments={[
        { id: 'sync', label: 'S', tone: 'ok' },
        { id: 'space', label: '', grow: true },
        { id: 'vault', label: 'V', tone: 'idle' },
        { id: 'plain', label: 'P', secondary: true },
      ]}
    />,
  );
  const bar = shown.querySelector('footer.statusbar');
  assert.ok(bar);
  const items = [...bar.children];
  assert.deepEqual(
    items.map((item) => [item.className, item.textContent]),
    [
      ['statusbar__item', 'S'],
      ['statusbar__item statusbar__item--grow', ''],
      ['statusbar__item', 'V'],
      ['statusbar__item statusbar__item--secondary', 'P'],
    ],
  );
  assert.equal(items[0]?.querySelector('i')?.className, 'dot dot--ok');
  assert.equal(items[2]?.querySelector('i')?.className, 'dot');
  assert.equal(items[3]?.querySelector('i'), null);
  for (const dot of bar.querySelectorAll('i')) assert.equal(dot.getAttribute('aria-hidden'), 'true');
  // Below 760px the secondary segments fold away, as in the prototype; what still does not fit is cut, not pushed out.
  const narrow = rules.filter(({ context }) => context === '@media (max-width: 760px)');
  assert.deepEqual(
    withoutPlaces(narrow.find(({ selector }) => selector === '.statusbar__item--secondary')?.declarations),
    [{ property: 'display', value: 'none' }],
  );
  assert.ok(
    rules.some(
      ({ selector, declarations }) =>
        selector === '.statusbar' && declarations.some((d) => d.property === 'overflow' && d.value === 'hidden'),
    ),
  );
  // A button in a segment reads as part of the bar (the prototype's language and theme buttons): no box of its own,
  // the bar's text and colour, the full text colour under the pointer.
  const plain = rules.find(({ selector, context }) => selector === '.statusbar__item button' && context === '');
  const has = (property: string, value: string) =>
    plain?.declarations.some((d) => d.property === property && d.value === value) ?? false;
  for (const [property, value] of [
    ['border', '0'],
    ['background', 'none'],
    ['padding', '0'],
    ['color', 'inherit'],
    ['font', 'inherit'],
  ] as const) {
    assert.ok(has(property, value), `.statusbar__item button { ${property}: ${value} }`);
  }
  assert.ok(
    rules.some(
      ({ selector, declarations }) =>
        selector === '.statusbar__item button:hover' &&
        declarations.some((d) => d.property === 'color' && d.value === 'var(--text)'),
    ),
  );
});

test('a field shows an error only when there is one: false, empty or none leaves it valid', async () => {
  const container = dom.window.document.body.appendChild(dom.window.document.createElement('div'));
  const root = createRoot(container);
  const show = (error: ReactNode) =>
    act(async () =>
      root.render(
        <I18nProvider initial="zh-CN">
          <Field label="L" error={error} />
        </I18nProvider>,
      ),
    );
  const state = () => {
    const input = container.querySelector('input');
    return [
      input?.getAttribute('aria-invalid'),
      input?.getAttribute('aria-describedby'),
      container.querySelectorAll('p').length,
    ];
  };
  for (const none of [false, '', null, undefined, true]) {
    await show(none);
    assert.deepEqual(state(), [null, null, 0], String(none));
  }
  await show('E');
  const [invalid, describedBy, shown] = state();
  assert.equal(invalid, 'true');
  assert.equal(container.ownerDocument.getElementById(String(describedBy))?.textContent, 'E');
  assert.equal(shown, 1);
  await show(false);
  assert.deepEqual(state(), [null, null, 0]);
});
