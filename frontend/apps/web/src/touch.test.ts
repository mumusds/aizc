// docs/14 §6: a touch target is at least 44px. The language buttons get that height on touch screens.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const css = readFileSync(new URL('./shell.css', import.meta.url), 'utf8');
const tokens = readFileSync(new URL('../../../../design/tokens.css', import.meta.url), 'utf8');

test('on touch screens each language button is at least 44px high', () => {
  // any-pointer, not pointer: a touch screen whose primary pointer is a mouse still gets the size
  const rule = /@media \(any-pointer: coarse\) \{\s*\.language-switcher button \{\s*min-height: var\((--[\w-]+)\);/;
  const coarse = rule.exec(css);
  assert.ok(coarse, 'no min-height for the language buttons on touch screens');
  const token = coarse[1] ?? '';
  const value = new RegExp(`${token}:\\s*(\\d+)px`).exec(tokens);
  assert.ok(value, `${token} is not a px token`);
  assert.ok(Number(value[1]) >= 44, `${token} is ${value[1]}px`);
});
