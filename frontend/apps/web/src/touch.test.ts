// docs/14 §6: a touch target is at least 44px. The language buttons get that height on touch screens.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const css = readFileSync(new URL('./shell.css', import.meta.url), 'utf8');
const tokens = readFileSync(new URL('../../../../design/tokens.css', import.meta.url), 'utf8');

test('on touch screens each button of a segmented choice (the language, the appearance) is at least 44px high', () => {
  // any-pointer, not pointer: a touch screen whose primary pointer is a mouse still gets the size
  const rule =
    /@media \(any-pointer: coarse\) \{\s*\.language-switcher button,\s*\.seg button \{\s*min-height: var\((--[\w-]+)\);/;
  const coarse = rule.exec(css);
  assert.ok(coarse, 'no min-height for the segmented buttons on touch screens');
  const token = coarse[1] ?? '';
  const value = new RegExp(`${token}:\\s*(\\d+)px`).exec(tokens);
  assert.ok(value, `${token} is not a px token`);
  assert.ok(Number(value[1]) >= 44, `${token} is ${value[1]}px`);
});

test('on touch screens buttons and inputs are at least 44px high, and a button at least 44px wide', () => {
  const ui = readFileSync(new URL('./ui/ui.css', import.meta.url), 'utf8');
  const size = (name: string) => Number(new RegExp(`--${name}:\\s*(\\d+)px`).exec(tokens)?.[1] ?? 0);
  const coarse =
    /@media \(any-pointer: coarse\) \{\s*\.btn,\s*\.input \{\s*min-height: var\(--([\w-]+)\);\s*\}\s*\.btn \{\s*min-width: var\(--([\w-]+)\);/.exec(
      ui,
    );
  assert.ok(coarse, 'no touch-screen size for buttons and inputs');
  assert.ok(size(coarse[1] ?? '') >= 44 && size(coarse[2] ?? '') >= 44, `${coarse[1]}, ${coarse[2]}`);
});

test('on touch screens the status bar is a touch target high, so a button in it is not cut', () => {
  const ui = readFileSync(new URL('./ui/ui.css', import.meta.url), 'utf8');
  const bar = /@media \(any-pointer: coarse\) \{\s*:root \{\s*--statusbar-h: var\(--([\w-]+)\);/.exec(ui);
  assert.ok(bar, 'the status bar keeps its mouse height on touch screens');
  const value = new RegExp(`--${bar[1]}:\\s*(\\d+)px`).exec(tokens);
  assert.ok(Number(value?.[1]) >= 44, `--${bar[1]} is ${value?.[1]}px`);
  assert.match(ui, /\.statusbar \{[^}]*height: var\(--statusbar-h\);/, 'the bar takes its height from --statusbar-h');
  assert.match(ui, /body:has\(\.statusbar\) \{\s*padding-bottom: var\(--statusbar-h\);/, 'the page keeps room for it');
  const inBar =
    /@media \(any-pointer: coarse\) \{\s*\.statusbar__item button \{\s*min-width: var\(--([\w-]+)\);\s*min-height: var\(--([\w-]+)\);/.exec(
      ui,
    );
  assert.ok(inBar, 'a button in the bar is not a touch target of its own');
  for (const name of [inBar[1], inBar[2]]) {
    assert.ok(Number(new RegExp(`--${name}:\\s*(\\d+)px`).exec(tokens)?.[1]) >= 44, `--${name}`);
  }
});

test('on touch screens the links between pages are touch targets: the home link to Settings, the Settings sections', () => {
  const pages = readFileSync(new URL('./pages.css', import.meta.url), 'utf8');
  const size = (name: string) => Number(new RegExp(`--${name}:\\s*(\\d+)px`).exec(tokens)?.[1] ?? 0);
  const links =
    /@media \(any-pointer: coarse\) \{[^@]*?\.nav-link,\s*\.subnav a \{\s*display: inline-flex;\s*align-items: center;\s*min-width: var\(--([\w-]+)\);\s*min-height: var\(--([\w-]+)\);/.exec(
      pages,
    );
  assert.ok(links, 'no touch-screen size for the links between pages');
  assert.ok(size(links[1] ?? '') >= 44 && size(links[2] ?? '') >= 44, `${links[1]}, ${links[2]}`);
});

test('on touch screens each command in the command menu is a touch target high', () => {
  const ui = readFileSync(new URL('./ui/ui.css', import.meta.url), 'utf8');
  const rule = /@media \(any-pointer: coarse\) \{\s*\.menu__item \{\s*min-height: var\(--([\w-]+)\);/.exec(ui);
  assert.ok(rule, 'no touch-screen height for the menu rows');
  const value = new RegExp(`--${rule[1]}:\\s*(\\d+)px`).exec(tokens);
  assert.ok(Number(value?.[1]) >= 44, `--${rule[1]} is ${value?.[1]}px`);
});

test('on touch screens each scope in the token dialog is a touch target high: its whole row is the checkbox', () => {
  const pages = readFileSync(new URL('./pages.css', import.meta.url), 'utf8');
  const rule = /@media \(any-pointer: coarse\) \{[^@]*?\.checks label \{\s*min-height: var\(--([\w-]+)\);/.exec(pages);
  assert.ok(rule, 'no touch-screen height for the scope rows');
  const value = new RegExp(`--${rule[1]}:\\s*(\\d+)px`).exec(tokens);
  assert.ok(Number(value?.[1]) >= 44, `--${rule[1]} is ${value?.[1]}px`);
});

test('on touch screens a switch takes touches a touch target wide and high, centred on its track', () => {
  const ui = readFileSync(new URL('./ui/ui.css', import.meta.url), 'utf8');
  const size = (name: string) => Number(new RegExp(`--${name}:\\s*(\\d+)px`).exec(tokens)?.[1] ?? 0);
  const track = /\.switch \{[^}]*position: relative;[^}]*width: (\d+)px;\s*height: (\d+)px;/.exec(ui);
  assert.ok(track, 'the switch is not a positioned track of a fixed size');
  const area =
    /@media \(any-pointer: coarse\) \{\s*\.switch::before \{\s*content: '';\s*position: absolute;\s*top: calc\(\((\d+)px - var\(--([\w-]+)\)\) \/ 2\);\s*left: calc\(\((\d+)px - var\(--([\w-]+)\)\) \/ 2\);\s*width: var\(--([\w-]+)\);\s*height: var\(--([\w-]+)\);/.exec(
      ui,
    );
  assert.ok(area, 'no touch area for the switch');
  const [, high, top, wide, left, width, height] = area;
  assert.deepEqual([wide, high], [track[1], track[2]], 'centred on the track as it is drawn');
  for (const name of [top, left, width, height]) assert.ok(size(name ?? '') >= 44, `--${name}`);
  assert.deepEqual(new Set([top, left, width, height]), new Set([width]), 'one size, both ways');
});

test("on touch screens a table row is as high as a switch's touch area, so two rows' areas do not overlap", () => {
  const ui = readFileSync(new URL('./ui/ui.css', import.meta.url), 'utf8');
  const pages = readFileSync(new URL('./pages.css', import.meta.url), 'utf8');
  const size = (name: string) => Number(new RegExp(`--${name}:\\s*(\\d+)px`).exec(tokens)?.[1] ?? 0);
  const area = /@media \(any-pointer: coarse\) \{\s*\.switch::before \{[^}]*height: var\(--([\w-]+)\);/.exec(ui);
  assert.ok(area, 'no touch area for the switch');
  const row = /@media \(any-pointer: coarse\) \{\s*\.table td \{\s*height: var\(--([\w-]+)\);/.exec(pages);
  assert.ok(row, 'no touch-screen height for table rows');
  assert.ok(size(row[1] ?? '') >= size(area[1] ?? ''), `--${row[1]} is lower than --${area[1]}`);
  assert.ok(size(row[1] ?? '') >= 44, `--${row[1]}`);
});

test('on touch screens a filter chip (a site on the links page) is a touch target high', () => {
  const pages = readFileSync(new URL('./pages.css', import.meta.url), 'utf8');
  const chip = /@media \(any-pointer: coarse\) \{\s*\.chip \{\s*height: auto;\s*min-height: var\(--([\w-]+)\);/.exec(
    pages,
  );
  assert.ok(chip, 'a chip keeps its mouse height on touch screens');
  assert.ok(Number(new RegExp(`--${chip[1]}:\\s*(\\d+)px`).exec(tokens)?.[1]) >= 44, `--${chip[1]}`);
});
