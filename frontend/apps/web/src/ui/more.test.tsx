import { dom } from '../dom.testing.ts';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { act, type ReactNode, StrictMode, useState } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { I18nProvider } from '../I18nProvider.tsx';
import { catalogs, type Locale } from '../i18n.ts';
import { CommandBar } from './CommandBar.tsx';
import { Dialog } from './Dialog.tsx';
import { closeModal, openModal } from './modal.ts';
import { Row, RowList } from './RowList.tsx';
import { Toast, Toasts } from './Toast.tsx';
import { plain, rules } from '../css.testing.ts';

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
  // While composing, the input method keeps the key: the bar neither submits nor stops it.
  assert.equal(await press(field, { key: 'Enter', isComposing: true }), true);
  assert.equal(await press(field, { key: 'Enter', keyCode: 229 }), true);
  assert.equal(await press(field, { key: 'Enter', shiftKey: true }), true, 'Shift+Enter makes a new line');
  assert.equal(await press(field, { key: 'a' }), true);
  assert.equal(submitted, 0);
  assert.equal(await press(field, { key: 'Enter' }), false, 'Enter submits instead of making a new line');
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
    // As a browser sends them: press, release, and the click on the element holding both (the shade, for a drag).
    const click = (down: Element, up: Element, button = 0) =>
      act(async () => {
        down.dispatchEvent(new dom.window.MouseEvent('mousedown', { bubbles: true, button }));
        up.dispatchEvent(new dom.window.MouseEvent('mouseup', { bubbles: true, button }));
        (down === up ? up : shade).dispatchEvent(new dom.window.MouseEvent('click', { bubbles: true, button }));
      });
    await click(dialog, dialog);
    assert.equal(closed, 0, 'a click inside');
    await click(shade, shade, 2);
    assert.equal(closed, 0, 'the right button on the shade');
    await click(dialog, shade);
    assert.equal(closed, 0, 'a drag from inside that ends on the shade');
    await click(shade, dialog);
    assert.equal(closed, 0, 'a drag from the shade that ends inside');
    await click(shade, shade);
    assert.equal(closed, 1, 'a primary click on the shade');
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
  assert.deepEqual(plain(narrow.find(({ selector }) => selector === '.row__meta')?.declarations), [
    { property: 'display', value: 'none' },
  ]);
  assert.deepEqual(plain(narrow.find(({ selector }) => selector === '.row')?.declarations), [
    { property: 'grid-template-columns', value: 'auto minmax(0, 1fr)' },
  ]);
  // The command bar as the prototype has it at 760px: no key cap, and the home bar's field at the body size.
  assert.deepEqual(plain(narrow.find(({ selector }) => selector === '.cmd__go .kbd')?.declarations), [
    { property: 'display', value: 'none' },
  ]);
  assert.deepEqual(plain(narrow.find(({ selector }) => selector === '.cmd--hero .cmd__input')?.declarations), [
    { property: 'font-size', value: 'var(--fs-lg)' },
    { property: 'line-height', value: '24px' },
  ]);
  const toastButton = rules.find(({ selector }) => selector === '.toast .btn, .toast .btn:hover');
  assert.deepEqual(plain(toastButton?.declarations), [
    { property: 'border-color', value: 'currentColor' },
    { property: 'background', value: 'transparent' },
    { property: 'color', value: 'inherit' },
  ]);
});

test('a dialog skips hidden controls: focus starts on the first one shown, and Tab wraps at the last one shown', async () => {
  let closed = 0;
  const { root } = await mount(
    <Dialog
      title="T"
      onClose={() => (closed += 1)}
      actions={
        <>
          <button type="button">A</button>
          <button type="button" hidden>
            H
          </button>
        </>
      }
    >
      <input type="hidden" name="h" />
      <div hidden>
        <input data-testid="buried" />
      </div>
      <input data-testid="shown" />
    </Dialog>,
  );
  assert.equal(document.activeElement, document.querySelector('[data-testid="shown"]'));
  const last = [...document.querySelectorAll<HTMLButtonElement>('.dialog__actions button')].find((b) => !b.hidden);
  last?.focus();
  assert.equal(await press(last as Element, { key: 'Tab' }), false, 'the last shown control wraps');
  assert.equal(document.activeElement, document.querySelector('.dialog__head button'));
  assert.equal(closed, 0);
  await act(async () => root.unmount()); // an open dialog keeps the page inert: each test closes its own
});

test('an input method key never closes a dialog: Escape with isComposing, or with keyCode 229 alone', async () => {
  let closed = 0;
  const { root } = await mount(
    <Dialog title="T" onClose={() => (closed += 1)}>
      <input data-testid="field" />
    </Dialog>,
  );
  const field = document.querySelector('[data-testid="field"]') as Element;
  await press(field, { key: 'Escape', isComposing: true });
  await press(field, { key: 'Escape', keyCode: 229 });
  assert.equal(closed, 0);
  await press(field, { key: 'Escape' });
  assert.equal(closed, 1);
  await act(async () => root.unmount());
});

test('while a dialog is open the rest of the page is inert, a toast with an undo included, and comes back after', async () => {
  const page = document.body.appendChild(document.createElement('div'));
  const already = document.body.appendChild(document.createElement('div'));
  already.setAttribute('inert', ''); // inert before: left as it was
  const { root } = await mount(
    <Dialog title="T" onClose={() => undefined}>
      <p>B</p>
    </Dialog>,
  );
  const shade = [...document.querySelectorAll('.shade')].at(-1); // this test's: earlier tests leave theirs mounted
  const others = [...document.body.children].filter((child) => child !== shade);
  assert.ok(others.includes(page));
  for (const child of others) assert.equal(child.hasAttribute('inert'), true);
  assert.equal(shade?.hasAttribute('inert'), false);
  await act(async () => root.unmount());
  assert.equal(page.hasAttribute('inert'), false);
  assert.equal(already.hasAttribute('inert'), true);
});

test('the command bar grows with its lines; rows treat false as nothing, keeping the mark column', async () => {
  const { container } = await mount(
    <>
      <CommandBar mode="memo" value={'one\ntwo\nthree'} onChange={() => undefined} onSubmit={() => undefined} />
      <RowList>
        <Row mark={false} title="T" sub={false} foot={false} meta={false} />
      </RowList>
    </>,
  );
  assert.equal(container.querySelector('textarea')?.getAttribute('rows'), '3');
  const row = container.querySelector('.row');
  assert.deepEqual(
    [...(row?.children ?? [])].map((part) => part.className || part.tagName),
    ['SPAN', 'row__body'],
  );
  assert.equal(row?.querySelector('.row__sub, .row__foot, .row__meta'), null);
});

test("touch sizes and the toast focus ring: the bar's field is a touch target high; the ring is the toast's text colour", () => {
  const coarse = rules.filter(({ context }) => context === '@media (any-pointer: coarse)');
  for (const selector of ['.cmd__input', '.cmd--hero .cmd__input', '.cmd__go']) {
    assert.ok(
      coarse.some(
        (r) =>
          r.selector.split(',').some((part) => part.trim() === selector) &&
          r.declarations.some((d) => d.property === 'min-height' && d.value === 'var(--s-7)'),
      ),
      selector,
    );
  }

  assert.deepEqual(plain(rules.find(({ selector }) => selector === '.toast .btn:focus-visible')?.declarations), [
    { property: 'outline-color', value: 'currentColor' },
  ]);
});

test('a dialog skips controls a disabled fieldset holds and ones CSS hides, at both ends', async () => {
  const { root } = await mount(
    <Dialog title="T" onClose={() => undefined} actions={<button type="button">A</button>}>
      <fieldset disabled>
        <input data-testid="off" />
      </fieldset>
      <input data-testid="on" />
      <button type="button" data-testid="css-hidden">
        X
      </button>
    </Dialog>,
  );
  assert.equal(document.activeElement, document.querySelector('[data-testid="on"]'), 'past the disabled fieldset');
  // jsdom lays nothing out: stand in for display:none where the browser would say so.
  const hidden = document.querySelector<HTMLElement>('[data-testid="css-hidden"]');
  const actions = document.querySelector<HTMLElement>('.dialog__actions');
  assert.ok(hidden && actions);
  Object.assign(actions.querySelector('button') as HTMLElement, { checkVisibility: () => false });
  Object.assign(hidden, { checkVisibility: () => true });
  hidden.focus();
  assert.equal(
    await press(hidden, { key: 'Tab' }),
    false,
    'the last shown control wraps, the CSS-hidden one is skipped',
  );
  assert.equal(document.activeElement, document.querySelector('.dialog__head button'));
  await act(async () => root.unmount());
});

test('what appears on the page while a dialog is open is inert too, and comes back after', async () => {
  const { root } = await mount(
    <Dialog title="T" onClose={() => undefined}>
      <p>B</p>
    </Dialog>,
  );
  const late = document.body.appendChild(document.createElement('div'));
  late.appendChild(document.createElement('button'));
  await act(() => new Promise((done) => setTimeout(done, 0))); // the observer reports
  assert.equal(late.hasAttribute('inert'), true);
  await act(async () => root.unmount());
  assert.equal(late.hasAttribute('inert'), false);
});

test('focus goes back to the button that opened the dialog, even when a field inside takes it at once', async () => {
  function Opener() {
    const [open, setOpen] = useState(false);
    return (
      <>
        <button type="button" data-testid="open" onClick={() => setOpen(true)}>
          O
        </button>
        {open && (
          <Dialog title="T" onClose={() => setOpen(false)}>
            <input data-testid="auto" autoFocus />
          </Dialog>
        )}
      </>
    );
  }
  const { container } = await mount(<Opener />);
  const opener = container.querySelector<HTMLButtonElement>('[data-testid="open"]');
  opener?.focus();
  await act(async () => opener?.click());
  const field = document.querySelector('[data-testid="auto"]');
  assert.equal(document.activeElement, field);
  await press(field as Element, { key: 'Escape' });
  assert.equal(document.activeElement, opener);
});

test('the command bar grows with wrapped lines too, measured from its height', async () => {
  const original = Object.getOwnPropertyDescriptor(dom.window.HTMLElement.prototype, 'scrollHeight');
  Object.defineProperty(dom.window.HTMLTextAreaElement.prototype, 'scrollHeight', {
    configurable: true,
    get: () => 100,
  });
  try {
    const { container } = await mount(
      <CommandBar mode="memo" value="one long paragraph" onChange={() => undefined} onSubmit={() => undefined} />,
    );
    assert.equal(container.querySelector('textarea')?.getAttribute('rows'), '5', '100px of text at 20px a line');
  } finally {
    delete (dom.window.HTMLTextAreaElement.prototype as { scrollHeight?: number }).scrollHeight;
    if (original) Object.defineProperty(dom.window.HTMLElement.prototype, 'scrollHeight', original);
  }
});

test('a dialog opened from a dialog is the live one: the first goes inert behind it, and comes back when it closes', async () => {
  function Nested() {
    const [inner, setInner] = useState(false);
    return (
      <Dialog
        title="A"
        onClose={() => undefined}
        actions={
          <button type="button" onClick={() => setInner(true)}>
            open
          </button>
        }
      >
        <p>a</p>
        {inner && (
          <Dialog title="B" onClose={() => setInner(false)}>
            <input data-testid="inner" />
          </Dialog>
        )}
      </Dialog>
    );
  }
  const { root } = await mount(<Nested />);
  const [outer] = [...document.querySelectorAll('.shade')].slice(-1);
  await act(async () => document.querySelector<HTMLButtonElement>('.dialog__actions button')?.click());
  await act(() => new Promise((done) => setTimeout(done, 0)));
  const shades = [...document.querySelectorAll('.shade')];
  const inner = shades.at(-1);
  assert.notEqual(inner, outer);
  assert.equal(inner?.hasAttribute('inert'), false, 'the new dialog can be used');
  assert.equal(outer?.hasAttribute('inert'), true, 'the first one waits behind it');
  assert.equal(document.activeElement, document.querySelector('[data-testid="inner"]'));
  await press(document.activeElement as Element, { key: 'Escape' });
  assert.equal(outer?.hasAttribute('inert'), false);
  await act(async () => root.unmount());
});

test('the command bar keeps its rows as more is typed on the last line', async () => {
  function Bar() {
    const [value, setValue] = useState('one\ntwo\nthree');
    return (
      <>
        <CommandBar mode="memo" value={value} onChange={setValue} onSubmit={() => undefined} />
        <button type="button" data-testid="more" onClick={() => setValue(`${value}!`)}>
          +
        </button>
      </>
    );
  }
  const { container } = await mount(<Bar />);
  const rows = () => container.querySelector('textarea')?.getAttribute('rows');
  assert.equal(rows(), '3');
  await act(async () => container.querySelector<HTMLButtonElement>('[data-testid="more"]')?.click());
  assert.equal(container.querySelector('textarea')?.value, 'one\ntwo\nthree!');
  assert.equal(rows(), '3', 'measured again, written again');
});

test('in a dialog opened from a dialog, Tab moves freely and wraps inside the inner one', async () => {
  function Nested() {
    const [inner, setInner] = useState(false);
    return (
      <Dialog
        title="A"
        onClose={() => undefined}
        actions={
          <button type="button" onClick={() => setInner(true)}>
            open
          </button>
        }
      >
        {inner && (
          <Dialog title="B" onClose={() => setInner(false)}>
            <input data-testid="inner" />
          </Dialog>
        )}
      </Dialog>
    );
  }
  const { root } = await mount(<Nested />);
  await act(async () => document.querySelector<HTMLButtonElement>('.dialog__actions button')?.click());
  const field = document.querySelector('[data-testid="inner"]') as HTMLElement;
  assert.equal(document.activeElement, field);
  assert.equal(await press(field, { key: 'Tab' }), true, 'forward from the middle: the browser moves on');
  assert.equal(await press(field, { key: 'Tab', shiftKey: true }), true, 'and back');
  const shades = [...document.querySelectorAll('.shade')];
  const innerShade = shades.at(-1) as Element;
  const ok = [...innerShade.querySelectorAll<HTMLButtonElement>('.dialog__actions button')].at(-1) as HTMLElement;
  ok.focus();
  assert.equal(await press(ok, { key: 'Tab' }), false, 'at the inner end it wraps');
  assert.equal(document.activeElement, innerShade.querySelector('.dialog__head button'));
  await act(async () => root.unmount());
});

test('a dialog leaves out controls Tab skips, and moves on when the first one cannot take focus', async () => {
  const { root } = await mount(
    <Dialog
      title="T"
      onClose={() => undefined}
      actions={
        <>
          <button type="button">A</button>
          <button type="button" tabIndex={-1}>
            skipped
          </button>
        </>
      }
    >
      <input data-testid="first" />
      <input data-testid="second" />
    </Dialog>,
  );
  const shade = [...document.querySelectorAll('.shade')].at(-1) as Element;
  const [a] = [...shade.querySelectorAll<HTMLButtonElement>('.dialog__actions button')];
  a?.focus();
  assert.equal(await press(a as Element, { key: 'Tab' }), false, 'A is the last Tab reaches: it wraps');
  await act(async () => root.unmount());

  // The first control refuses focus (as a visibility:hidden one does): the next one gets it.
  const original = dom.window.HTMLInputElement.prototype.focus;
  dom.window.HTMLInputElement.prototype.focus = function focus(this: HTMLInputElement, ...args) {
    if (this.dataset.testid !== 'first') original.apply(this, args);
  };
  try {
    const { root: again } = await mount(
      <Dialog title="T" onClose={() => undefined}>
        <input data-testid="first" />
        <input data-testid="second" />
      </Dialog>,
    );
    assert.equal(document.activeElement, document.querySelector('.shade:last-of-type [data-testid="second"]'));
    await act(async () => again.unmount());
  } finally {
    dom.window.HTMLInputElement.prototype.focus = original;
  }
});

test('two dialogs opened one after the other: closing the lower one first keeps the page inert and focus on top', async () => {
  const page = document.body.appendChild(document.createElement('button'));
  page.focus();
  const lower = await mount(
    <Dialog title="L" onClose={() => undefined}>
      <input data-testid="lower" />
    </Dialog>,
  );
  const upper = await mount(
    <Dialog title="U" onClose={() => undefined}>
      <input data-testid="upper" />
    </Dialog>,
  );
  const top = document.querySelector('[data-testid="upper"]');
  assert.equal(document.activeElement, top);
  await act(async () => lower.root.unmount());
  assert.equal(page.hasAttribute('inert'), true, 'the page stays inert under the upper dialog');
  assert.equal(document.activeElement, top, 'focus stays on top');
  await act(async () => upper.root.unmount());
  assert.equal(page.hasAttribute('inert'), false);
  assert.equal(document.activeElement, page, 'focus ends on the button that opened the lower one');
});

test('closing gives back only the inert it set: a panel inert of its own stays so, a node moved away comes back', async () => {
  const { root } = await mount(
    <Dialog title="T" onClose={() => undefined}>
      <p>B</p>
    </Dialog>,
  );
  const panel = document.createElement('div');
  panel.setAttribute('inert', ''); // the page's own: a panel it keeps inert
  document.body.appendChild(panel);
  const moved = document.body.appendChild(document.createElement('div'));
  await act(() => new Promise((done) => setTimeout(done, 0))); // the observer reports
  assert.equal(moved.hasAttribute('inert'), true);
  const holder = document.body.appendChild(document.createElement('section'));
  holder.appendChild(moved); // no longer a child of <body> when the dialog closes
  const woken = document.body.appendChild(document.createElement('div'));
  await act(() => new Promise((done) => setTimeout(done, 0)));
  woken.removeAttribute('inert'); // made live again while the dialog is open: inert again
  await act(() => new Promise((done) => setTimeout(done, 0)));
  assert.equal(woken.hasAttribute('inert'), true);
  await act(async () => root.unmount());
  assert.equal(panel.hasAttribute('inert'), true, "the panel's own inert stays");
  assert.equal(moved.hasAttribute('inert'), false, 'the moved node is live again');
  assert.equal(holder.hasAttribute('inert'), false);
  assert.equal(woken.hasAttribute('inert'), false);
});

test('a dialog wraps Tab in the order Tab visits: a positive tabindex comes first', async () => {
  const { root } = await mount(
    <Dialog title="T" onClose={() => undefined}>
      <input data-testid="first" tabIndex={1} />
    </Dialog>,
  );
  const shade = [...document.querySelectorAll('.shade')].at(-1) as Element;
  const input = shade.querySelector<HTMLInputElement>('[data-testid="first"]');
  const [close, ok] = [...shade.querySelectorAll<HTMLButtonElement>('button')];
  assert.equal(document.activeElement, input);
  // Tab visits the input, the close button, then OK.
  ok?.focus();
  assert.equal(await press(ok as Element, { key: 'Tab' }), false);
  assert.equal(document.activeElement, input, 'Tab on OK wraps to the input');
  assert.equal(await press(input as Element, { key: 'Tab', shiftKey: true }), false);
  assert.equal(document.activeElement, ok, 'Shift+Tab on the input wraps to OK');
  close?.focus();
  assert.equal(
    await press(close as Element, { key: 'Tab', shiftKey: true }),
    true,
    'the browser moves back to the input',
  );
  assert.equal(await press(close as Element, { key: 'Tab' }), true, 'and on to OK');
  await act(async () => root.unmount());
});

test('a dialog that replaces another in one update gives focus back to the button that opened the first', async () => {
  const page = document.body.appendChild(document.createElement('button'));
  page.focus();
  let show: (which: 'a' | 'b' | null) => void = () => undefined;
  function Pair() {
    const [which, setWhich] = useState<'a' | 'b' | null>('a');
    show = setWhich;
    if (which === 'a') {
      return (
        <Dialog
          key="a"
          title="A"
          onClose={() => setWhich(null)}
          actions={<button onClick={() => setWhich('b')}>next</button>}
        >
          <p>A</p>
        </Dialog>
      );
    }
    if (which === 'b') {
      return (
        <Dialog key="b" title="B" onClose={() => setWhich(null)}>
          <input data-testid="b" />
        </Dialog>
      );
    }
    return null;
  }
  const { root } = await mount(<Pair />);
  const next = [...document.querySelectorAll('button')].find((b) => b.textContent === 'next');
  next?.focus();
  await act(async () => next?.click());
  assert.equal(document.activeElement, document.querySelector('[data-testid="b"]'), 'B takes focus');
  await act(async () => show(null));
  assert.equal(document.activeElement, page, 'back to the button that opened A');
  assert.equal(page.hasAttribute('inert'), false);
  await act(async () => root.unmount());
});

test('when the control that had focus goes, the open dialog still takes Escape and Tab from the page', async () => {
  let closed = 0;
  function Removing() {
    const [shown, setShown] = useState(true);
    return (
      <Dialog title="T" onClose={() => (closed += 1)}>
        {shown && <button onClick={() => setShown(false)}>remove</button>}
        <input data-testid="kept" />
      </Dialog>
    );
  }
  const { root } = await mount(<Removing />);
  const remove = [...document.querySelectorAll('button')].find((b) => b.textContent === 'remove');
  remove?.focus();
  await act(async () => remove?.click());
  assert.equal(remove?.isConnected, false);
  const dialog = document.querySelector('[role="dialog"]');
  const stray = document.activeElement ?? document.body;
  assert.equal(dialog?.contains(stray), false, 'focus fell out of the dialog');
  // Element comparisons go through assert.ok: a failing assert.equal would print the whole DOM.
  assert.equal(await press(stray, { key: 'Tab' }), false);
  assert.ok(document.activeElement === dialog?.querySelector('.dialog__head button'), 'Tab comes back in at the start');
  (document.activeElement as HTMLElement | null)?.blur();
  assert.equal(await press(document.activeElement ?? document.body, { key: 'Tab', shiftKey: true }), false);
  assert.ok(document.activeElement === dialog?.querySelector('.dialog__actions button'), 'Shift+Tab, at the end');
  (document.activeElement as HTMLElement | null)?.blur();
  assert.equal(await press(document.activeElement ?? document.body, { key: 'Escape', isComposing: true }), true);
  assert.equal(closed, 0, 'not while composing');
  assert.equal(await press(document.activeElement ?? document.body, { key: 'Escape' }), false);
  assert.equal(closed, 1);
  await act(async () => root.unmount());
});

test('in StrictMode too, closing a dialog opened from a dialog gives focus back to the button in the first', async () => {
  function Nested() {
    const [inner, setInner] = useState(false);
    return (
      <Dialog title="A" onClose={() => undefined} actions={<button onClick={() => setInner(true)}>open B</button>}>
        <p>A</p>
        {inner && (
          <Dialog title="B" onClose={() => setInner(false)}>
            <input data-testid="b" />
          </Dialog>
        )}
      </Dialog>
    );
  }
  // Mounted as main.tsx mounts the app: StrictMode at the root, around the providers.
  const root = createRoot(document.body.appendChild(document.createElement('div')));
  await act(async () =>
    root.render(
      <StrictMode>
        <I18nProvider initial="zh-CN">
          <Nested />
        </I18nProvider>
      </StrictMode>,
    ),
  );
  const opener = [...document.querySelectorAll('button')].find((b) => b.textContent === 'open B');
  opener?.focus();
  await act(async () => opener?.click());
  const b = document.querySelector<HTMLInputElement>('[data-testid="b"]');
  assert.ok(document.activeElement === b, 'B takes focus');
  assert.equal(await press(b as Element, { key: 'Escape' }), true);
  assert.ok(document.activeElement === opener, "back to A's button");
  await act(async () => root.unmount());
});

test('the command bar stays one row while one row holds the text, however tall its min-height', async () => {
  const proto = dom.window.HTMLTextAreaElement.prototype as unknown as Record<string, unknown>;
  // The home bar under 760px: min-height 34px, a 24px line and 4px padding. One line fits: scrollHeight is the box.
  Object.defineProperty(proto, 'scrollHeight', { configurable: true, get: () => 34 });
  Object.defineProperty(proto, 'clientHeight', { configurable: true, get: () => 34 });
  try {
    const { container } = await mount(
      <CommandBar hero mode="search" value="a" onChange={() => undefined} onSubmit={() => undefined} />,
    );
    assert.equal(container.querySelector('textarea')?.getAttribute('rows'), '1');
  } finally {
    delete proto.scrollHeight;
    delete proto.clientHeight;
  }
});

test('the stack: a dialog opened, closed and opened again (StrictMode) is not taken for a closed one', () => {
  const page = document.body.appendChild(document.createElement('button'));
  const lower = document.body.appendChild(document.createElement('div'));
  const opener = lower.appendChild(document.createElement('button'));
  const upper = document.body.appendChild(document.createElement('div'));
  try {
    openModal(lower, page);
    closeModal(lower);
    openModal(lower, page); // React's StrictMode runs each effect, its cleanup, and the effect again
    openModal(upper, opener);
    assert.ok(closeModal(upper) === opener, 'focus goes back to the button in the lower dialog, which is open');
    assert.ok(closeModal(lower) === page);
  } finally {
    page.remove();
    lower.remove();
    upper.remove();
  }
});
