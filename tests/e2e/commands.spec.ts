// T038: the command menu in a real browser, on the home page's command bar. The registry's keys call up their
// commands; Enter, Tab and Space choose; keys while an input method composes (compositionstart to compositionend) do
// nothing. A real input method is checked by a person in T099.
import { expect, type Page, test } from '@playwright/test';
import { account } from './accounts.ts';
import { copy } from './copy.ts';

const zh = copy('zh-CN');
test.use({ locale: 'zh-CN' });

async function home(page: Page) {
  const { username, password } = account('commands');
  await page.goto('/login');
  await page.getByLabel(zh('auth.username')).fill(username);
  await page.getByLabel(zh('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: zh('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
  return page.getByRole('textbox', { name: zh('command.label') });
}

test('each kind of key calls up its command; Up, Down and Enter choose from the list', async ({ page }) => {
  const field = await home(page);
  await field.fill('/');
  const options = page.getByRole('option');
  await expect(options).toHaveCount(15);
  for (const word of ['开源', 'ky', 'kaiyuan', 'repo', 'g']) {
    await field.fill(`/${word}`);
    await expect(options.first()).toContainText('开源');
    await expect(options.first()).toHaveAttribute('aria-selected', 'true');
  }
  await field.fill('/w');
  await expect(options).toHaveCount(3);
  await field.press('ArrowDown');
  await expect(options.nth(1)).toHaveAttribute('aria-selected', 'true');
  await field.press('Enter');
  await expect(field).toHaveValue('/网页 ');
  await expect(options).toHaveCount(0);
  await field.fill('/jm');
  await field.press('Tab');
  await expect(field).toHaveValue('/加密 ');
  await expect(page.locator('.mode-label')).toHaveText(zh('command.mode.secret')); // the chosen command's mode
});

test('while an input method composes, Enter, Tab, Space and the arrows choose nothing', async ({ page }) => {
  const field = await home(page);
  await field.fill('/w'); // three commands, so a move would show
  const options = page.getByRole('option');
  await expect(options).toHaveCount(3);
  await expect(options.first()).toHaveAttribute('aria-selected', 'true');
  // Between compositionstart and compositionend the browser marks each key as composing (isComposing).
  await field.evaluate((element) => element.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true })));
  for (const key of ['ArrowDown', 'ArrowUp', 'Enter', 'Tab', ' ', 'Escape']) {
    // Nothing takes the key: the browser's own handling goes ahead (dispatchEvent is true), whatever the page shows.
    const untouched = await field.evaluate(
      (element, pressed) =>
        element.dispatchEvent(
          new KeyboardEvent('keydown', { key: pressed, bubbles: true, cancelable: true, isComposing: true }),
        ),
      key,
    );
    expect(untouched, key).toBe(true);
    await expect(options.first(), key).toHaveAttribute('aria-selected', 'true');
    await expect(options, key).toHaveCount(3);
    await expect(field, key).toHaveValue('/w');
  }
  await field.evaluate((element) => {
    element.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true, data: '' }));
  });
  await field.press('ArrowDown'); // composition over: the keys work again
  await expect(options.nth(1)).toHaveAttribute('aria-selected', 'true');
  await field.press('Enter');
  await expect(field).toHaveValue('/网页 ');
});

test('the highlight stays in sight: Up from the first command shows the last, inside the list', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 768 });
  const field = await home(page);
  await field.fill('/');
  await field.press('ArrowUp');
  const last = page.getByRole('option').last();
  await expect(last).toHaveAttribute('aria-selected', 'true');
  const list = await page.getByRole('listbox').boundingBox();
  const shown = await last.boundingBox();
  expect(list && shown).toBeTruthy();
  if (list && shown) {
    expect(shown.y).toBeGreaterThanOrEqual(list.y - 1);
    expect(shown.y + shown.height).toBeLessThanOrEqual(list.y + list.height + 1);
  }
});

test('at 360px the line that says no command answers uses the whole width of the list', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 760 });
  const field = await home(page);
  await field.fill('/zzz');
  const none = page.locator('.menu__item--none');
  await expect(none).toHaveText(zh('command.menu.none'));
  // The words themselves, not their row: squeezed into the 64px name column they would wrap within it.
  const words = await none.evaluate((row) => {
    const range = document.createRange();
    range.selectNodeContents(row);
    return range.getBoundingClientRect().width;
  });
  expect(words).toBeGreaterThan(64 * 2);
});

test('a mouse click on an option chooses it once, and the field keeps the focus', async ({ page }) => {
  const field = await home(page);
  await field.fill('/w');
  await page.getByRole('option').nth(1).click();
  await expect(field).toHaveValue('/网页 ');
  await expect(field).toBeFocused();
  await expect(page.getByRole('option')).toHaveCount(0);
});
