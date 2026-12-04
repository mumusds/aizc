// T038: the command menu in the command bar (docs/31 §2.1): generated from the registry, called up by each kind of
// key, chosen by Enter, Tab or Space, run at once by Enter on an exact key, and deaf to keys while an input method
// composes.
import { dom } from '../dom.testing.ts';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { act, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { COMMANDS } from '../../../../packages/command-core/src/commands.ts';
import { I18nProvider } from '../I18nProvider.tsx';
import { catalogs, type Locale } from '../i18n.ts';
import { CommandBar } from './CommandBar.tsx';
import { CommandMenu } from './CommandMenu.tsx';
import { plain, rules } from '../css.testing.ts';

const { document } = dom.window;

/** A bar on a page, as a page holds it: what is typed, and what is submitted. */
async function bar(locale: Locale = 'zh-CN') {
  const submitted: string[] = [];
  const changes: string[] = []; // every text the bar hands back, in order
  let typed = '';
  function Page() {
    const [value, setValue] = useState('');
    typed = value;
    const change = (next: string) => {
      changes.push(next);
      setValue(next);
    };
    return <CommandBar mode="search" value={value} onChange={change} onSubmit={(text) => submitted.push(text)} />;
  }
  const container = document.body.appendChild(document.createElement('div'));
  const root = createRoot(container);
  await act(async () => root.render(<I18nProvider initial={locale}>{<Page />}</I18nProvider>));
  const field = container.querySelector('textarea');
  assert.ok(field);
  const type = (value: string) =>
    act(async () => {
      Object.getOwnPropertyDescriptor(dom.window.HTMLTextAreaElement.prototype, 'value')?.set?.call(field, value);
      field.dispatchEvent(new dom.window.Event('input', { bubbles: true }));
    });
  const press = async (key: string, init: KeyboardEventInit = {}) => {
    let handled = true;
    await act(async () => {
      handled = field.dispatchEvent(
        new dom.window.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init }),
      );
    });
    return handled; // false: the bar took the key (the browser's own handling was stopped)
  };
  const options = () => [...container.querySelectorAll('[role="option"]')];
  const names = () => options().map((option) => option.querySelector('.menu__name')?.textContent);
  const selected = () => options().find((option) => option.getAttribute('aria-selected') === 'true');
  return { container, root, field, type, press, options, names, selected, submitted, changes, typed: () => typed };
}

test('/ alone lists every command in the registry order; the field points at the list and the active option', async () => {
  const page = await bar();
  await page.type('/');
  assert.deepEqual(
    page.names(),
    COMMANDS.map(({ name_zh }) => name_zh),
  );
  const list = page.container.querySelector('[role="listbox"]');
  assert.equal(page.field.getAttribute('aria-controls'), list?.id);
  assert.equal(page.field.getAttribute('aria-activedescendant'), page.selected()?.id);
  assert.equal(page.selected(), page.options()[0]);
  const foot = page.container.querySelector('.menu__foot')?.textContent ?? '';
  for (const key of ['key.up', 'key.down', 'key.enter', 'key.tab', 'key.escape', 'command.menu.close'] as const) {
    assert.ok(foot.includes(catalogs['zh-CN'][key]), key);
  }
  await act(async () => page.root.unmount());
});

test('the Chinese name, pinyin initials, full pinyin, English name and one letter each call up the command', async () => {
  const page = await bar();
  for (const word of ['开源', 'ky', 'kaiyuan', 'repo', 'g', 'GitHub', 'ｋｙ']) {
    await page.type(`/${word}`);
    assert.equal(page.names()[0], '开源', word);
  }
  await page.type('/w');
  assert.deepEqual(page.names(), ['问', '网页', '网址'], 'an exact key first, then the registry order');
  assert.ok(page.options()[0]?.querySelector('mark'), 'the part the word matches is marked');
  await act(async () => page.root.unmount());
});

test('Up and Down move and wrap; Enter, Tab and Space choose the active command and write it for its content', async () => {
  const page = await bar();
  await page.type('/w');
  assert.equal(await page.press('ArrowDown'), false);
  assert.equal(page.selected()?.querySelector('.menu__name')?.textContent, '网页');
  await page.press('ArrowUp');
  await page.press('ArrowUp');
  assert.equal(page.selected()?.querySelector('.menu__name')?.textContent, '网址', 'Up from the first is the last');
  for (const key of ['Enter', 'Tab', ' ']) {
    await page.type('/wangz');
    assert.equal(await page.press(key), false, key);
    assert.equal(page.typed(), '/网址 ', key); // only 网址 (wangzhi) has a key starting so; not exact, so chosen
    assert.equal(page.options().length, 0, 'the menu closes once a command is chosen');
  }
  assert.deepEqual(page.submitted, []);
  await act(async () => page.root.unmount());
});

test('Enter on a word that is exactly a key runs that command with nothing after it', async () => {
  const page = await bar();
  await page.type('/ky');
  await page.press('Enter');
  assert.deepEqual(page.submitted, ['/开源']);
  await page.type('/排行');
  await page.press('Enter');
  assert.deepEqual(page.submitted, ['/开源', '/排行']);
  await page.type('/ky');
  await page.press('Tab'); // Tab only chooses
  assert.equal(page.typed(), '/开源 ');
  assert.equal(page.submitted.length, 2);
  await act(async () => page.root.unmount());
});

test('while an input method composes, no key moves, chooses or closes anything', async () => {
  const page = await bar();
  await page.type('/w');
  for (const key of ['ArrowDown', 'Enter', 'Tab', ' ', 'Escape']) {
    for (const composing of [{ isComposing: true }, { keyCode: 229 }]) {
      assert.equal(await page.press(key, composing), true, `${key} ${JSON.stringify(composing)}`);
    }
  }
  assert.equal(page.typed(), '/w');
  assert.equal(page.selected()?.querySelector('.menu__name')?.textContent, '问');
  assert.deepEqual(page.submitted, []);
  await act(async () => page.root.unmount());
});

test('Escape closes the menu and keeps the text; Escape again clears it; typing opens it again', async () => {
  const page = await bar();
  await page.type('/w');
  assert.equal(await page.press('Escape'), false);
  assert.equal(page.options().length, 0);
  assert.equal(page.typed(), '/w');
  await page.type('/wa');
  assert.ok(page.options().length > 0, 'typing opens it again');
  await page.press('Escape');
  await page.press('Escape');
  assert.equal(page.typed(), '');
  await act(async () => page.root.unmount());
});

test('a word no command answers to says so, and Enter takes the text as it is', async () => {
  const page = await bar();
  await page.type('/zzz');
  assert.equal(page.options().length, 0);
  assert.equal(page.container.querySelector('.menu__item--none')?.textContent, catalogs['zh-CN']['command.menu.none']);
  await page.press('Enter');
  assert.deepEqual(page.submitted, ['/zzz']);
  await act(async () => page.root.unmount());
});

test('in English a command is written by its English name; a press on an option chooses it', async () => {
  const page = await bar('en');
  await page.type('/k');
  assert.equal(page.names()[0], 'repo');
  await page.press('Enter');
  assert.equal(page.typed(), '/repo ');
  await page.type('/s');
  const option = page.options().find((item) => item.querySelector('.menu__name')?.textContent === 'search');
  await act(async () => {
    option?.dispatchEvent(new dom.window.MouseEvent('mousedown', { bubbles: true, cancelable: true }));
  });
  assert.equal(page.typed(), '/search ');
  await act(async () => page.root.unmount());
});

test("every command's English name is one of its keys, so writing it chooses that command", () => {
  for (const command of COMMANDS)
    assert.ok((command.aliases as readonly string[]).includes(command.name_en), command.id);
});

test('leaving the field closes the menu; typing again opens it', async () => {
  const page = await bar();
  await page.type('/k');
  assert.ok(page.options().length > 0);
  await act(async () => {
    page.field.dispatchEvent(new dom.window.FocusEvent('blur'));
    page.field.dispatchEvent(new dom.window.FocusEvent('focusout', { bubbles: true }));
  });
  assert.equal(page.options().length, 0);
  assert.equal(page.typed(), '/k', 'the text stays');
  await page.type('/ky');
  assert.ok(page.options().length > 0);
  await act(async () => page.root.unmount());
});

test('after Escape twice, / opens the whole menu again', async () => {
  const page = await bar();
  await page.type('/');
  await page.press('Escape');
  await page.press('Escape');
  assert.equal(page.typed(), '');
  await page.type('/');
  assert.equal(page.options().length, COMMANDS.length);
  await act(async () => page.root.unmount());
});

test('any change of the text starts again at the first command: back to /w, Enter runs ask', async () => {
  const page = await bar();
  await page.type('/w');
  await page.press('ArrowDown');
  assert.equal(page.selected()?.querySelector('.menu__name')?.textContent, '网页');
  await page.type('/wy');
  await page.type('/w');
  assert.equal(page.selected(), page.options()[0]);
  await page.press('Enter');
  assert.deepEqual(page.submitted, ['/问']); // w is exactly a key of ask
  await act(async () => page.root.unmount());
});

test('the active option is scrolled into sight as Up and Down move it', async () => {
  const scrolled: string[] = [];
  const prototype = dom.window.HTMLElement.prototype as unknown as {
    scrollIntoView: ((options?: unknown) => void) | undefined;
  };
  const original = prototype.scrollIntoView;
  prototype.scrollIntoView = function (this: HTMLElement) {
    scrolled.push(this.textContent ?? '');
  };
  try {
    const page = await bar();
    await page.type('/');
    await page.press('ArrowUp'); // from the first to the last, at the far end of the list
    const last = page.options().at(-1);
    assert.equal(page.selected(), last);
    assert.equal(scrolled.at(-1), last?.textContent);
    await act(async () => page.root.unmount());
  } finally {
    prototype.scrollIntoView = original;
  }
});

test('with no option to mark, a word too long for any key is not folded through', async () => {
  const long = `9j/${'Ab0/'.repeat(524_287)}`;
  const container = document.body.appendChild(document.createElement('div'));
  const root = createRoot(container);
  const started = performance.now();
  await act(async () =>
    root.render(
      <I18nProvider initial="zh-CN">
        <CommandMenu id="m" word={long} commands={[]} active={0} onPick={() => undefined} />
      </I18nProvider>,
    ),
  );
  const took = performance.now() - started;
  assert.ok(container.querySelector('.menu__item--none'));
  assert.ok(took < 60, `${took.toFixed(1)} ms`); // folding it would take over 100
  await act(async () => root.unmount());
});

test('only the main button chooses: a right or middle press leaves the word as typed', async () => {
  const page = await bar();
  await page.type('/w');
  const web = page.options()[1];
  for (const button of [1, 2]) {
    await act(async () => {
      web?.dispatchEvent(new dom.window.MouseEvent('mousedown', { bubbles: true, cancelable: true, button }));
    });
    assert.equal(page.typed(), '/w', `button ${button}`);
  }
  await act(async () => {
    web?.dispatchEvent(new dom.window.MouseEvent('mousedown', { bubbles: true, cancelable: true, button: 0 }));
  });
  assert.equal(page.typed(), '/网页 ');
  await act(async () => page.root.unmount());
});

test('narrow, the line that says no command answers takes the whole row; forced colours ring the active row', () => {
  const narrow = rules.filter(({ context }) => context === '@media (max-width: 760px)');
  const menuColumns = narrow.filter(
    ({ selector, declarations }) =>
      selector.includes('menu__item') && declarations.some(({ property }) => property === 'grid-template-columns'),
  );
  assert.deepEqual(
    menuColumns.map(({ selector }) => selector),
    ['.menu__item:not(.menu__item--none)'],
  );
  const forced = rules.find(
    ({ context, selector }) =>
      context === '@media (forced-colors: active)' && selector === ".menu__item[aria-selected='true']",
  );
  assert.deepEqual(plain(forced?.declarations), [
    { property: 'outline', value: '2px solid var(--focus)' },
    { property: 'outline-offset', value: '-2px' },
  ]);
});

test('Escape held down closes the menu once and keeps the text; a second press clears it', async () => {
  const page = await bar();
  await page.type('/ky');
  await page.press('Escape');
  for (let i = 0; i < 3; i += 1) assert.equal(await page.press('Escape', { repeat: true }), false);
  assert.equal(page.options().length, 0);
  assert.equal(page.typed(), '/ky', 'repeats of the held key keep the text');
  await page.press('Escape');
  assert.equal(page.typed(), '');
  await act(async () => page.root.unmount());
});

test('Enter held down chooses once: its repeats neither submit nor choose again', async () => {
  const page = await bar();
  await page.type('/ka');
  await page.press('Enter');
  assert.equal(await page.press('Enter', { repeat: true }), false);
  assert.equal(page.typed(), '/开源 ');
  assert.deepEqual(page.submitted, [], 'ka is not a whole key: Enter only chose');
  await page.press('Enter');
  assert.deepEqual(page.submitted, ['/开源 '], 'a second press submits');
  await act(async () => page.root.unmount());
});

test('a press on the menu while an input method composes chooses nothing; after it, the press chooses', async () => {
  const page = await bar();
  await page.type('/w');
  const web = () => page.options()[1];
  const pressWeb = () =>
    act(async () => {
      web()?.dispatchEvent(new dom.window.MouseEvent('mousedown', { bubbles: true, cancelable: true, button: 0 }));
    });
  await act(async () => {
    page.field.dispatchEvent(new dom.window.CompositionEvent('compositionstart', { bubbles: true }));
  });
  await pressWeb();
  assert.equal(page.typed(), '/w');
  assert.equal(page.selected(), page.options()[0]);
  await act(async () => {
    page.field.dispatchEvent(new dom.window.CompositionEvent('compositionend', { bubbles: true, data: '' }));
  });
  await pressWeb();
  assert.equal(page.typed(), '/网页 ');
  await act(async () => page.root.unmount());
});

test('between compositionstart and compositionend, an Enter or Tab that does not say it composes still does nothing', async () => {
  const page = await bar();
  await page.type('/w');
  await act(async () => {
    page.field.dispatchEvent(new dom.window.CompositionEvent('compositionstart', { bubbles: true }));
  });
  assert.equal(await page.press('Enter'), true);
  assert.equal(await page.press('Tab'), true);
  assert.equal(page.typed(), '/w');
  assert.deepEqual(page.submitted, []);
  await act(async () => {
    page.field.dispatchEvent(new dom.window.CompositionEvent('compositionend', { bubbles: true, data: '' }));
  });
  await page.press('Tab');
  assert.equal(page.typed(), '/问 ');
  await act(async () => page.root.unmount());
});

test("Enter held on the main button: its repeats are stopped, the first press is the browser's", async () => {
  const page = await bar();
  await page.type('/ka');
  const go = page.container.querySelector<HTMLButtonElement>('.cmd__go');
  assert.ok(go);
  const keydown = (repeat: boolean) =>
    go.dispatchEvent(
      new dom.window.KeyboardEvent('keydown', { key: 'Enter', repeat, bubbles: true, cancelable: true }),
    );
  assert.equal(keydown(false), true, 'the first press activates the button as the browser does');
  assert.equal(keydown(true), false, 'a repeat is stopped');
  await act(async () => page.root.unmount());
});

test('an option activated by a click alone (as assistive technology does) is chosen, but not while composing', async () => {
  const page = await bar();
  await page.type('/w');
  await act(async () => {
    page.field.dispatchEvent(new dom.window.CompositionEvent('compositionstart', { bubbles: true }));
  });
  await act(async () => (page.options()[1] as HTMLElement | undefined)?.click());
  assert.equal(page.typed(), '/w', 'not while composing');
  await act(async () => {
    page.field.dispatchEvent(new dom.window.CompositionEvent('compositionend', { bubbles: true, data: '' }));
  });
  await act(async () => (page.options()[1] as HTMLElement | undefined)?.click());
  assert.equal(page.typed(), '/网页 ');
  await act(async () => page.root.unmount());
});

test('a whole mouse click on an option chooses it once: the press chooses, the click after it adds nothing', async () => {
  const page = await bar();
  await page.type('/w');
  page.changes.length = 0;
  const web = page.options()[1];
  await act(async () => {
    for (const type of ['mousedown', 'mouseup', 'click']) {
      web?.dispatchEvent(new dom.window.MouseEvent(type, { bubbles: true, cancelable: true, button: 0 }));
    }
  });
  assert.deepEqual(page.changes, ['/网页 ']);
  await act(async () => page.root.unmount());
});

test('a press begun while composing chooses nothing, even if composing ends before the release', async () => {
  const page = await bar();
  await page.type('/w');
  const web = () => page.options()[1];
  const mouse = (type: string) =>
    act(async () => {
      web()?.dispatchEvent(new dom.window.MouseEvent(type, { bubbles: true, cancelable: true, button: 0 }));
    });
  const composition = (type: string) =>
    act(async () => {
      page.field.dispatchEvent(new dom.window.CompositionEvent(type, { bubbles: true, data: '' }));
    });
  await composition('compositionstart');
  await mouse('mousedown');
  await composition('compositionend');
  await act(async () => {
    page
      .options()[1]
      ?.dispatchEvent(new dom.window.MouseEvent('mouseup', { bubbles: true, cancelable: true, button: 1 }));
  });
  await tick(); // a middle button released meanwhile does not end the press
  await act(async () => {
    // A release and the click it makes, in one task.
    const web = page.options()[1];
    web?.dispatchEvent(new dom.window.MouseEvent('mouseup', { bubbles: true, cancelable: true, button: 0 }));
    web?.dispatchEvent(new dom.window.MouseEvent('click', { bubbles: true, cancelable: true, button: 0 }));
  });
  assert.equal(page.typed(), '/w');
  assert.equal(page.selected(), page.options()[0]);
  await act(async () => page.root.unmount());
});

test('the main button submits nothing while an input method composes; after it, once', async () => {
  const page = await bar();
  await page.type('/ka');
  const go = page.container.querySelector<HTMLButtonElement>('.cmd__go');
  await act(async () => {
    page.field.dispatchEvent(new dom.window.CompositionEvent('compositionstart', { bubbles: true }));
  });
  await act(async () => go?.click());
  assert.deepEqual(page.submitted, []);
  await act(async () => {
    page.field.dispatchEvent(new dom.window.CompositionEvent('compositionend', { bubbles: true, data: '' }));
  });
  await act(async () => go?.click());
  assert.deepEqual(page.submitted, ['/ka']);
  await act(async () => page.root.unmount());
});

const tick = () => act(() => new Promise((done) => setTimeout(done, 0)));

test('a press on the main button begun while composing submits nothing on release; a later click submits once', async () => {
  const page = await bar();
  await page.type('/ka');
  const go = page.container.querySelector<HTMLButtonElement>('.cmd__go');
  const mouse = (type: string) =>
    act(async () => {
      go?.dispatchEvent(new dom.window.MouseEvent(type, { bubbles: true, cancelable: true, button: 0 }));
    });
  const composition = (type: string) =>
    act(async () => {
      page.field.dispatchEvent(new dom.window.CompositionEvent(type, { bubbles: true, data: '' }));
    });
  // A release and the click it makes come in one task: dispatched together, with no turn of the event loop between.
  const release = (button = 0) =>
    act(async () => {
      go?.dispatchEvent(new dom.window.MouseEvent('mouseup', { bubbles: true, cancelable: true, button }));
      if (button === 0)
        go?.dispatchEvent(new dom.window.MouseEvent('click', { bubbles: true, cancelable: true, button }));
    });
  await composition('compositionstart');
  await mouse('mousedown');
  await composition('compositionend');
  await release(1); // a middle button released meanwhile does not end the main button's press
  await tick();
  await release();
  assert.deepEqual(page.submitted, []);
  await tick();
  await act(async () => go?.click()); // a click alone (assistive technology): that press's note is gone
  assert.deepEqual(page.submitted, ['/ka']);
  await mouse('mousedown');
  await release();
  assert.deepEqual(page.submitted, ['/ka', '/ka']);
  await act(async () => page.root.unmount());
});

test('a press on an option released outside it leaves no note: the next click alone chooses at once', async () => {
  const page = await bar();
  await page.type('/w');
  await act(async () => {
    page.field.dispatchEvent(new dom.window.CompositionEvent('compositionstart', { bubbles: true }));
    page
      .options()[1]
      ?.dispatchEvent(new dom.window.MouseEvent('mousedown', { bubbles: true, cancelable: true, button: 0 }));
    document.body.dispatchEvent(new dom.window.MouseEvent('mouseup', { bubbles: true, cancelable: true, button: 0 }));
  });
  await tick();
  await act(async () => {
    page.field.dispatchEvent(new dom.window.CompositionEvent('compositionend', { bubbles: true, data: '' }));
  });
  await act(async () => (page.options()[1] as HTMLElement | undefined)?.click());
  assert.equal(page.typed(), '/网页 ');
  await act(async () => page.root.unmount());
});
