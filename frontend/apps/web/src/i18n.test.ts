import assert from 'node:assert/strict';
import { test } from 'node:test';
import en from '../../../../contracts/i18n/en.json' with { type: 'json' };
import zhCN from '../../../../contracts/i18n/zh-CN.json' with { type: 'json' };
import { pickLocale, translate } from './i18n.ts';

test('a saved preference wins over the browser language', () => {
  assert.equal(pickLocale('en', ['zh-CN']), 'en');
  assert.equal(pickLocale('zh-CN', ['en-US']), 'zh-CN');
});

test('without a preference, Chinese browsers get Chinese and every other language gets English', () => {
  for (const lang of ['zh', 'zh-CN', 'zh-TW', 'ZH-hk']) assert.equal(pickLocale(null, [lang]), 'zh-CN', lang);
  for (const lang of ['en-US', 'fr-FR', 'ja', 'de']) assert.equal(pickLocale(null, [lang]), 'en', lang);
  assert.equal(pickLocale(null, []), 'en');
});

test('only the browser primary language counts', () => {
  assert.equal(pickLocale(null, ['en-US', 'zh-CN']), 'en');
});

test('messages come from the contract catalogs', () => {
  assert.equal(translate('zh-CN', 'app.full_name'), zhCN['app.full_name']);
  assert.equal(translate('en', 'app.full_name'), en['app.full_name']);
});
