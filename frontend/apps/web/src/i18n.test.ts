import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createIntl } from 'react-intl';
import en from '../../../../contracts/i18n/en.json' with { type: 'json' };
import zhCN from '../../../../contracts/i18n/zh-CN.json' with { type: 'json' };
import { catalogs, LOCALES, ownName, pickLocale } from './i18n.ts';

test('a saved preference wins over the browser language', () => {
  assert.equal(pickLocale('en', ['zh-CN']), 'en');
  assert.equal(pickLocale('zh-CN', ['en-US']), 'zh-CN');
});

test('without a preference, Chinese browsers get Chinese and every other language gets English', () => {
  for (const lang of ['zh', 'zh-CN', 'zh-TW', 'ZH-hk']) assert.equal(pickLocale(null, [lang]), 'zh-CN', lang);
  for (const lang of ['en-US', 'fr-FR', 'ja', 'de', 'zha', 'zh_x']) assert.equal(pickLocale(null, [lang]), 'en', lang);
  assert.equal(pickLocale(null, []), 'en');
});

test('only the browser primary language counts', () => {
  assert.equal(pickLocale(null, ['en-US', 'zh-CN']), 'en');
});

test('the catalogs are the contract files', () => {
  assert.equal(catalogs['zh-CN'], zhCN);
  assert.equal(catalogs.en, en);
});

test('every message of both catalogs formats with the library, its placeholders filled', () => {
  for (const locale of LOCALES) {
    const intl = createIntl({ locale, messages: catalogs[locale], onError: (error) => assert.fail(String(error)) });
    for (const [key, message] of Object.entries(catalogs[locale])) {
      const names = [...message.matchAll(/\{(\w+)\}/g)].map((match) => match[1] ?? '');
      const values = Object.fromEntries(names.map((name) => [name, `<${name}>`]));
      const shown = intl.formatMessage({ id: key }, values);
      for (const name of names) assert.ok(shown.includes(`<${name}>`), `${locale} ${key} lost {${name}}`);
      assert.ok(!/\{\w+\}/.test(shown), `${locale} ${key} kept a placeholder`);
    }
  }
});

test('each language is named in itself', () => {
  assert.equal(ownName('zh-CN'), '中文');
  assert.equal(ownName('en'), 'English');
});
