import { dom, unsupported } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { act, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { useIntl } from 'react-intl';
import { App } from './App.tsx';
import { Providers } from './Providers.tsx';
import { useText } from './I18nProvider.tsx';
import { catalogs } from './i18n.ts';

const WHEN = new Date(Date.UTC(2026, 11, 2, 8, 30));

/** Stands for the rest of the app: some state, a field with text not yet submitted, and dates and numbers shown. */
function Probe() {
  const [clicks, setClicks] = useState(0);
  const intl = useIntl();
  const text = useText();
  return (
    <section>
      <input data-testid="draft" />
      <button type="button" data-testid="count" onClick={() => setClicks(clicks + 1)}>
        {clicks}
      </button>
      <span data-testid="date">{intl.formatDate(WHEN, { dateStyle: 'long', timeZone: 'UTC' })}</span>
      <span data-testid="number">{intl.formatNumber(1234567.891)}</span>
      <span data-testid="compact">{intl.formatNumber(12345, { notation: 'compact' })}</span>
      <span data-testid="ago">{intl.formatRelativeTime(-2, 'day')}</span>
      <span data-testid="message">{text('search.count', { count: 12345, ms: 42 })}</span>
    </section>
  );
}

function shown(id: string): string {
  return dom.window.document.querySelector(`[data-testid="${id}"]`)?.textContent ?? '';
}

function formatted(locale: 'zh-CN' | 'en') {
  const message = catalogs[locale]['search.count']
    .replace('{count}', new Intl.NumberFormat(locale).format(12345))
    .replace('{ms}', new Intl.NumberFormat(locale).format(42));
  return {
    message,
    date: new Intl.DateTimeFormat(locale, { dateStyle: 'long', timeZone: 'UTC' }).format(WHEN),
    number: new Intl.NumberFormat(locale).format(1234567.891),
    compact: new Intl.NumberFormat(locale, { notation: 'compact' }).format(12345),
    ago: new Intl.RelativeTimeFormat(locale).format(-2, 'day'), // numeric: always, as the library formats
  };
}

test('switching the language re-renders in place: no reload, nothing remounted, typed text and state kept', async () => {
  const { document } = dom.window;
  const container = document.body.appendChild(document.createElement('div'));
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <Providers locale="zh-CN">
        <App />
        <Probe />
      </Providers>,
    );
  });
  const heading = container.querySelector('h1');
  const draft = container.querySelector<HTMLInputElement>('[data-testid="draft"]');
  assert.ok(heading && draft);
  assert.equal(heading.textContent, catalogs['zh-CN']['app.full_name']);
  assert.equal(document.documentElement.lang, 'zh-CN');
  assert.equal(document.title, catalogs['zh-CN']['app.full_name']);
  const read = () => ({
    message: shown('message'),
    date: shown('date'),
    number: shown('number'),
    compact: shown('compact'),
    ago: shown('ago'),
  });
  const chinese = read();
  assert.deepEqual(chinese, formatted('zh-CN'));

  draft.value = 'half-typed';
  await act(async () => {
    container.querySelector<HTMLButtonElement>('[data-testid="count"]')?.click();
  });
  const address = dom.window.location.href;
  const before = unsupported.length;
  const english = container.querySelector<HTMLButtonElement>('button[lang="en"]');
  assert.ok(english);
  assert.equal(english.getAttribute('aria-pressed'), 'false');
  await act(async () => english.click());

  assert.equal(container.querySelector('h1'), heading, 'the shell was not remounted');
  assert.equal(heading.textContent, catalogs.en['app.full_name']);
  assert.equal(container.querySelector('p')?.textContent, catalogs.en['app.tagline']);
  assert.equal(document.documentElement.lang, 'en');
  assert.equal(document.title, catalogs.en['app.full_name']);
  assert.equal(container.querySelector('[data-testid="draft"]'), draft, 'the field was not remounted');
  assert.equal(draft.value, 'half-typed');
  assert.equal(shown('count'), '1');
  assert.equal(english.getAttribute('aria-pressed'), 'true');
  assert.equal(dom.window.location.href, address);
  assert.deepEqual(unsupported.slice(before), [], 'no reload or navigation was asked for');
  const now = read();
  assert.deepEqual(now, formatted('en'));
  assert.notDeepEqual(now, chinese);

  const chineseButton = container.querySelector<HTMLButtonElement>('button[lang="zh-CN"]');
  assert.ok(chineseButton);
  await act(async () => chineseButton.click()); // and back
  assert.equal(container.querySelector('h1'), heading);
  assert.equal(heading.textContent, catalogs['zh-CN']['app.full_name']);
  assert.equal(document.documentElement.lang, 'zh-CN');
  assert.equal(document.title, catalogs['zh-CN']['app.full_name']);
  assert.equal(chineseButton.getAttribute('aria-pressed'), 'true');
  assert.equal(english.getAttribute('aria-pressed'), 'false');
  assert.equal(container.querySelector('[data-testid="draft"]'), draft);
  assert.equal(draft.value, 'half-typed');
  assert.equal(shown('count'), '1');
  assert.deepEqual(read(), chinese);
  assert.deepEqual(unsupported.slice(before), []);
  await act(async () => root.unmount());
});
