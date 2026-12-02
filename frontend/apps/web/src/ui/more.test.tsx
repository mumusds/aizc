import { dom } from '../dom.testing.ts';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { act, type ReactNode, useState } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { I18nProvider } from '../I18nProvider.tsx';
import { catalogs, type Locale } from '../i18n.ts';
import { CommandBar } from './CommandBar.tsx';
import { Dialog } from './Dialog.tsx';
import { Row, RowList } from './RowList.tsx';
import { Toast, Toasts } from './Toast.tsx';
import { rules } from '../css.testing.ts';

const { document } = dom.window;

async function mount(node: ReactNode, locale: Locale = 'zh-CN'): Promise<{ container: HTMLElement; root: Root }> {
  const container = document.body.appendChild(document.createElement('div'));
  const root = createRoot(container);
  await act(async () => root.render(<I18nProvider initial={locale}>{node}</I18nProvider>));
  return { container, root };
}

/** Presses a key on an element; true when nothing stopped the browser's own handling of it (preventDefault). */
async function press(target: Element, init: KeyboardEventInit): Promise<boolean> {
  let handled = true;
  await act(async () => {
    handled = target.dispatchEvent(
      new dom.window.KeyboardEvent('keydown', { bubbles: true, cancelable: true, ...init }),
    );
  });
  return handled;
}

test('the command bar: its mode in words and colour, named, its action in words, and its key', async () => {
  for (const locale of ['zh-CN', 'en'] as const) {
    const { container } = await mount(
      <CommandBar mode="save" value="" onChange={() => undefined} onSubmit={() => undefined} />,
      locale,
    );
    const bar = container.querySelector('.cmd');
    const field = container.querySelector('textarea');
    assert.equal(bar?.getAttribute('data-mode'), 'save');
    assert.equal(container.querySelector('.mode-label')?.textContent, catalogs[locale]['command.mode.save']);
    assert.equal(field?.getAttribute('aria-label'), catalogs[locale]['command.label']);
    assert.equal(field?.getAttribute('placeholder'), catalogs[locale]['command.placeholder']);
    assert.equal(field?.getAttribute('aria-describedby'), null);
    const go = container.querySelector('button.cmd__go');
    assert.equal(go?.getAttribute('type'), 'button');
    assert.equal(go?.textContent, catalogs[locale]['command.action.save'] + catalogs[locale]['key.enter']);
  }
});

test('Enter submits, Shift+Enter does not, and while an input method composes nothing does', async () => {
  let submitted = 0;
  function Bar() {
    const [value, setValue] = useState('');
    return <CommandBar mode="search" value={value} onChange={setValue} onSubmit={() => (submitted += 1)} />;
  }
  const { container } = await mount(<Bar />);
  const field = container.querySelector('textarea');
  assert.ok(field);
  await press(field, { key: 'Enter', isComposing: true });
  await press(field, { key: 'Enter', keyCode: 229 });
  await press(field, { key: 'Enter', shiftKey: true });
  await press(field, { key: 'a' });
  assert.equal(submitted, 0);
  await press(field, { key: 'Enter' });
  assert.equal(submitted, 1);
  await act(async () => container.querySelector<HTMLButtonElement>('.cmd__go')?.click());
  assert.equal(submitted, 2);
});

test('a hint describes the field; on a narrow screen the bar gives the short placeholder', async () => {
  const { container } = await mount(
    <CommandBar mode="secret" value="" hint="H" onChange={() => undefined} onSubmit={() => undefined} />,
  );
  const field = container.querySelector('textarea');
  assert.equal(document.getElementById(field?.getAttribute('aria-describedby') ?? '')?.textContent, 'H');
  const { container: none } = await mount(
    <CommandBar mode="secret" value="" hint={false} onChange={() => undefined} onSubmit={() => undefined} />,
  );
  assert.equal(none.querySelector('.cmd__hint'), null);

  const listeners: (() => void)[] = [];
  let narrow = true;
  const original = dom.window.matchMedia;
  dom.window.matchMedia = ((query: string) => ({
    get matches() {
      return query === '(max-width: 760px)' && narrow;
    },
    addEventListener: (_: string, listener: () => void) => listeners.push(listener),
    removeEventListener: () => undefined,
  })) as unknown as typeof dom.window.matchMedia;
  try {
    const { container: small } = await mount(
      <CommandBar mode="search" value="" onChange={() => undefined} onSubmit={() => undefined} />,
    );
    const placeholder = () => small.querySelector('textarea')?.getAttribute('placeholder');
    assert.equal(placeholder(), catalogs['zh-CN']['command.placeholder.short']);
    narrow = false;
    await act(async () => listeners.forEach((listener) => listener()));
    assert.equal(placeholder(), catalogs['zh-CN']['command.placeholder']);
  } finally {
    dom.window.matchMedia = original;
  }
});

test('a dialog is modal and named by its title; focus moves in, wraps, and goes back; Escape and the close button close it', async () => {
  const opener = document.body.appendChild(document.createElement('button'));
  opener.focus();
  let closed = 0;
  function Host() {
    const [open, setOpen] = useState(true);
    return open ? (
      <Dialog
        title="T"
        onClose={() => {
          closed += 1;
          setOpen(false);
        }}
        actions={<button type="button">A</button>}
      >
        <input data-testid="first" />
      </Dialog>
    ) : null;
  }
  await mount(<Host />);
  const dialog = document.querySelector('[role="dialog"]');
  assert.ok(dialog);
  assert.equal(dialog.getAttribute('aria-modal'), 'true');
  assert.equal(document.getElementById(dialog.getAttribute('aria-labelledby') ?? '')?.textContent, 'T');
  const first = document.querySelector('[data-testid="first"]');
  assert.equal(document.activeElement, first, 'focus starts on the first control of the body');
  const close = dialog.querySelector<HTMLButtonElement>('.dialog__head button');
  assert.equal(close?.getAttribute('aria-label'), catalogs['zh-CN']['common.close']);
  assert.equal(close?.getAttribute('type'), 'button');
  const last = dialog.querySelector<HTMLButtonElement>('.dialog__actions button');
  last?.focus();
  assert.equal(await press(last as Element, { key: 'Tab' }), false, 'the browser does not move focus on as well');
  assert.equal(document.activeElement, close, 'Tab on the last control wraps to the first');
  assert.equal(await press(close as Element, { key: 'Tab', shiftKey: true }), false);
  assert.equal(document.activeElement, last, 'Shift+Tab on the first wraps to the last');
  await press(last as Element, { key: 'Escape', isComposing: true });
  assert.equal(closed, 0, 'not while composing');
  await press(last as Element, { key: 'Escape' });
  assert.equal(closed, 1);
  assert.equal(document.querySelector('[role="dialog"]'), null);
  assert.equal(document.activeElement, opener, 'focus goes back to where it was');
});

test('a dialog closes on its close button and on a click on the shade, not on a click inside; without actions one OK closes it', async () => {
  for (const locale of ['zh-CN', 'en'] as const) {
    let closed = 0;
    const { root } = await mount(
      <Dialog title="T" onClose={() => (closed += 1)}>
        <p>B</p>
      </Dialog>,
      locale,
    );
    const shade = document.querySelector('.shade');
    const dialog = document.querySelector('.dialog');
    assert.ok(shade && dialog);
    await act(async () => dialog.dispatchEvent(new dom.window.MouseEvent('mousedown', { bubbles: true })));
    assert.equal(closed, 0);
    await act(async () => shade.dispatchEvent(new dom.window.MouseEvent('mousedown', { bubbles: true })));
    assert.equal(closed, 1);
    const ok = dialog.querySelector<HTMLButtonElement>('.dialog__actions button');
    assert.equal(ok?.textContent, catalogs[locale]['common.ok']);
    assert.equal(ok?.className, 'btn btn--primary');
    await act(async () => ok?.click());
    assert.equal(closed, 2);
    await act(async () => dialog.querySelector<HTMLButtonElement>('.dialog__head button')?.click());
    assert.equal(closed, 3);
    await act(async () => root.unmount());
  }
});

test('toasts are read out as they come; a toast has its tone and at most one action', async () => {
  let undone = 0;
  const { container } = await mount(
    <Toasts>
      <Toast>a</Toast>
      <Toast tone="warn" action={{ label: 'U', onClick: () => (undone += 1) }}>
        b
      </Toast>
      <Toast tone="danger">c</Toast>
    </Toasts>,
  );
  const region = container.querySelector('.toasts');
  assert.equal(region?.getAttribute('role'), 'status');
  assert.deepEqual(
    [...(region?.children ?? [])].map((toast) => [toast.className, toast.textContent]),
    [
      ['toast', 'a'],
      ['toast toast--warn', 'bU'],
      ['toast toast--danger', 'c'],
    ],
  );
  const action = region?.querySelector('button');
  assert.equal(action?.getAttribute('type'), 'button');
  await act(async () => action?.click());
  assert.equal(undone, 1);
});

test('rows: a list of items, each with its mark, title, summary, foot and meta when given', async () => {
  const { container } = await mount(
    <RowList flush>
      <Row mark={<i data-testid="m" />} title="T" sub="S" foot="F" meta="M" />
      <Row title="only" />
    </RowList>,
  );
  const list = container.querySelector('ul');
  assert.equal(list?.className, 'list list--flush');
  const [full, bare] = [...(list?.children ?? [])];
  assert.equal(full?.tagName, 'LI');
  assert.deepEqual(
    [...(full?.children ?? [])].map((part) => part.getAttribute('data-testid') ?? part.className),
    ['m', 'row__body', 'row__meta'],
  );
  assert.equal(full?.querySelector('.row__title')?.textContent, 'T');
  assert.equal(full?.querySelector('.row__sub')?.textContent, 'S');
  assert.equal(full?.querySelector('.row__foot')?.textContent, 'F');
  assert.equal(full?.querySelector('.row__meta')?.textContent, 'M');
  assert.deepEqual(
    [...(bare?.children ?? [])].map((part) => part.className || part.tagName),
    ['SPAN', 'row__body'],
    'the mark column keeps its place; nothing empty is drawn',
  );
  assert.equal(bare?.querySelector('.row__sub, .row__foot, .row__meta'), null);
});

test('the narrow layout and the toast button: rows fold their meta, a toast button keeps the toast colours hovered', () => {
  const narrow = rules.filter(({ context }) => context === '@media (max-width: 760px)');
  assert.deepEqual(narrow.find(({ selector }) => selector === '.row__meta')?.declarations, [
    { property: 'display', value: 'none' },
  ]);
  assert.deepEqual(narrow.find(({ selector }) => selector === '.row')?.declarations, [
    { property: 'grid-template-columns', value: 'auto minmax(0, 1fr)' },
  ]);
  const toastButton = rules.find(({ selector }) => selector === '.toast .btn, .toast .btn:hover');
  assert.deepEqual(toastButton?.declarations, [
    { property: 'border-color', value: 'currentColor' },
    { property: 'background', value: 'transparent' },
    { property: 'color', value: 'inherit' },
  ]);
});
