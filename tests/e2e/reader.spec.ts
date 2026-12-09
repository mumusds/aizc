// T008 in a real browser against the real API (J12; ADR-074 to ADR-077): an article saved the way a program saves one
// (its Markdown made its content by the worker, tests/e2e/backend.py) is read at 360, 768, 1440 and 2560 pixels wide
// and at 200% zoom. The page never scrolls sideways: its code and its table scroll across in their own boxes, a long
// word breaks, the placeholder of an image not fetched stays in the column. The text is docs/14's: at most 720 pixels
// wide, 17 pixels with a line height of 1.85. It is reached from the search by the keyboard alone, and j and k scroll
// it. Its code, its table head and the text selected in it read clearly in the light theme and the dark one.
import { randomUUID } from 'node:crypto';
import { expect, type Page, test } from '@playwright/test';
import { account } from './accounts.ts';
import { copy } from './copy.ts';

const zh = copy('zh-CN');
test.use({ locale: 'zh-CN' });
const WORKER_MS = 20_000; // the worker takes a job within a cycle; generous for three engines on one machine
const WIDTHS = [360, 768, 1440, 2560];
// Zoom at 200% halves the CSS pixels across the window: a 1440 by 900 window at 200% lays the page out as a 720 by
// 450 viewport does, and that is what is read here.
const ZOOMED = { width: 720, height: 450 };
const COLUMN = 720; // docs/14 §5: the text at most 720 pixels wide
const READ = { size: 17, lineHeight: 1.85 }; // docs/14 §5, docs/39 §3
const AA = 4.5; // docs/14 §9: text against its background, WCAG AA

/** The article: headings for the contents, a code line and a table far wider than any column, a long word, an image. */
function markdown(title: string): string {
  const paragraph = '这是一段用来把页面撑高的正文，读的时候按 j 往下、按 k 往上。'.repeat(4);
  const filler = Array.from({ length: 12 }, () => paragraph).join('\n\n');
  const columns = Array.from({ length: 8 }, (_, n) => `configuration_value_${n + 1}`);
  return [
    `# ${title}`,
    '## 第一节',
    `正文里有行内代码 \`pgvector\`，还有一个很长的词：${'https://e2e.invalid/'.concat('a'.repeat(160))}`,
    ['```js', `const ${'longIdentifier'.repeat(24)} = 1;`, '```'].join('\n'), // a block's lines: one apart
    [columns, columns.map(() => '---'), columns].map((row) => `| ${row.join(' | ')} |`).join('\n'),
    '### 第一小节',
    filler,
    '![一张没取到的图](https://e2e.invalid/wide.png)',
    '## 第二节',
    filler,
  ].join('\n\n');
}

async function signIn(page: Page) {
  const { username, password } = account('reader');
  await page.goto('/login');
  await page.getByLabel(zh('auth.username')).fill(username);
  await page.getByLabel(zh('auth.password'), { exact: true }).fill(password);
  await page.getByRole('button', { name: zh('auth.login') }).click();
  await expect(page).toHaveURL(/\/$/);
}

/**
 * Saves an article as a program does (generated Markdown, ADR-039), in the page's session, and waits until the worker
 * has made its content: its title, a word to find it by, and its id.
 */
async function article(page: Page) {
  const word = `e2e${randomUUID().slice(0, 8)}`;
  const title = `阅读页 ${word}`;
  const api = page.context().request;
  const me = await api.get('/api/v1/auth/me');
  expect(me.status()).toBe(200);
  const { csrf_token: csrf } = (await me.json()) as { csrf_token: string };
  const saved = await api.post('/api/v1/ingestions', {
    headers: { Origin: new URL(page.url()).origin, 'X-CSRF-Token': csrf, 'Idempotency-Key': randomUUID() },
    data: {
      source_kind: 'ai_generated',
      client: 'web',
      generated_content: { title, markdown: markdown(title), producer: 'e2e' },
    },
  });
  expect(saved.status()).toBe(202);
  const { ingestion_id: ingestion } = (await saved.json()) as { ingestion_id: string };
  let id = '';
  await expect
    .poll(
      async () => {
        const read = (await (await api.get(`/api/v1/ingestions/${ingestion}`)).json()) as {
          status: string;
          items: { resource_id: string | null }[];
        };
        id = read.items[0]?.resource_id ?? '';
        return read.status;
      },
      { timeout: WORKER_MS },
    )
    .toBe('completed');
  await expect
    .poll(
      async () =>
        ((await (await api.get(`/api/v1/resources/${id}`)).json()) as { processing_state: string }).processing_state,
      { timeout: WORKER_MS },
    )
    .toBe('ready');
  return { title, word, id };
}

/** Where the page and the article's parts are, as laid out now. */
function layout(page: Page) {
  return page.evaluate(() => {
    const box = (selector: string) => {
      const found = document.querySelector<HTMLElement>(selector);
      if (!found) return null;
      const { left, right, width } = found.getBoundingClientRect();
      const across = getComputedStyle(found).overflowX;
      return { left, right, width, scroll: found.scrollWidth, client: found.clientWidth, across };
    };
    const text = document.querySelector('.prose p');
    const style = text ? getComputedStyle(text) : null;
    return {
      page: { scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth },
      prose: box('.prose'),
      code: box('.prose .code pre'),
      table: box('.prose .table-wrap'),
      image: box('.prose .figure__missing'),
      word: box('.prose p'),
      size: style ? parseFloat(style.fontSize) : null,
      lineHeight: style ? parseFloat(style.lineHeight) : null,
    };
  });
}

async function readAt(page: Page, id: string, title: string, viewport: { width: number; height: number }) {
  await page.setViewportSize(viewport);
  await page.goto(`/item/${id}`);
  await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible();
  const seen = await layout(page);
  const at = `${viewport.width}x${viewport.height}`;
  expect(seen.page.scroll, `${at}: the page does not scroll sideways`).toBeLessThanOrEqual(seen.page.client);
  for (const [name, part] of [
    ['code', seen.code],
    ['table', seen.table],
  ] as const) {
    expect(part, `${at}: the ${name}`).not.toBeNull();
    if (!part) continue;
    expect(part.scroll, `${at}: the ${name} is wider than its box`).toBeGreaterThan(part.client);
    expect(['auto', 'scroll'], `${at}: the ${name} scrolls across in its box`).toContain(part.across);
    expect(part.right, `${at}: the ${name}'s box is in the window`).toBeLessThanOrEqual(seen.page.client);
  }
  // A box stays in its column whatever it holds: what it holds must not run out of it either.
  for (const [name, part] of [
    ['image placeholder', seen.image],
    ['paragraph with a long word', seen.word],
  ] as const) {
    expect(part, `${at}: the ${name}`).not.toBeNull();
    if (!part) continue;
    expect(part.right, `${at}: the ${name} is in the window`).toBeLessThanOrEqual(seen.page.client);
    expect(part.scroll, `${at}: what the ${name} holds stays in it`).toBeLessThanOrEqual(part.client);
  }
  expect(seen.prose?.width ?? Infinity, `${at}: the text column`).toBeLessThanOrEqual(COLUMN);
  // And it takes the width it has: one column on a phone, the contents above the text, not beside it.
  const room = Math.min(COLUMN, viewport.width * 0.8);
  expect(seen.prose?.width ?? 0, `${at}: the text column fills the window`).toBeGreaterThanOrEqual(room);
  expect(seen.size, `${at}: the text size`).toBe(READ.size);
  expect(seen.lineHeight ?? 0, `${at}: the line height`).toBeCloseTo(READ.size * READ.lineHeight, 1);
}

test('read at 360, 768, 1440 and 2560 pixels and at 200%: nothing but code and tables scrolls across', async ({
  page,
}) => {
  await signIn(page);
  const { title, id } = await article(page);
  for (const width of WIDTHS) await readAt(page, id, title, { width, height: 900 });
  await readAt(page, id, title, ZOOMED);
});

test('from the search to the reader by the keyboard alone; j and k scroll it', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' }); // the keys scroll at once, not smoothly
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);
  const { title, word, id } = await article(page);
  await page.goto('/');
  const field = page.getByRole('textbox', { name: zh('command.label') });
  await expect(field).toBeVisible(); // the home page is there, and its keys with it
  await expect(field).not.toBeFocused();
  await page.keyboard.press('Control+k');
  await expect(field).toBeFocused();
  await page.keyboard.type(word);
  const found = page.getByRole('option').filter({ hasText: title });
  await expect(found).toHaveCount(1);
  await page.keyboard.press('ArrowDown');
  await expect(found).toHaveAttribute('aria-selected', 'true');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(new RegExp(`/item/${id}$`));
  await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible();
  const top = () => page.evaluate(() => window.scrollY);
  expect(await top()).toBe(0);
  await page.keyboard.press('j');
  await expect.poll(top).toBeGreaterThan(0);
  const down = await top();
  await page.keyboard.press('j');
  await expect.poll(top).toBeGreaterThan(down);
  await page.keyboard.press('k');
  await expect.poll(top).toBe(down);
});

/** The contrast of text against what is under it, each colour as the browser paints it. */
function contrasts(page: Page) {
  return page.evaluate(() => {
    const canvas = document.createElement('canvas');
    canvas.width = 1;
    canvas.height = 1;
    const paint = canvas.getContext('2d', { willReadFrequently: true });
    if (!paint) throw new Error('no 2d canvas');
    type Rgba = [number, number, number, number];
    /** A CSS colour as painted: red, green and blue 0–255, alpha 0–1. */
    const rgba = (colour: string): Rgba => {
      paint.clearRect(0, 0, 1, 1);
      paint.fillStyle = '#010203';
      paint.fillStyle = colour;
      if (paint.fillStyle === '#010203' && colour !== '#010203') throw new Error(`not a colour: ${colour}`);
      paint.fillRect(0, 0, 1, 1);
      const [r = 0, g = 0, b = 0, a = 0] = paint.getImageData(0, 0, 1, 1).data;
      return [r, g, b, a / 255];
    };
    const over = (top: Rgba, under: Rgba): Rgba => [
      top[0] * top[3] + under[0] * (1 - top[3]),
      top[1] * top[3] + under[1] * (1 - top[3]),
      top[2] * top[3] + under[2] * (1 - top[3]),
      1,
    ];
    /** What is painted under an element: its background over its ancestors', down to the first opaque one. */
    const under = (element: Element): Rgba => {
      const layers: Rgba[] = [];
      for (let at: Element | null = element; at; at = at.parentElement) {
        const layer = rgba(getComputedStyle(at).backgroundColor);
        layers.push(layer);
        if (layer[3] === 1) return layers.reduceRight((below, above) => over(above, below));
      }
      throw new Error('no opaque background under the text');
    };
    const luminance = ([r, g, b]: Rgba) => {
      const linear = (channel: number) => {
        const c = channel / 255;
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      };
      return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
    };
    const ratio = (element: Element) => {
      const back = under(element);
      const front = over(rgba(getComputedStyle(element).color), back);
      const [light, dark] = [luminance(front), luminance(back)].sort((a, b) => b - a) as [number, number];
      return (light + 0.05) / (dark + 0.05);
    };
    const of = (selector: string) => {
      const found = document.querySelector(selector);
      if (!found) throw new Error(`nothing is ${selector}`);
      return ratio(found);
    };
    // The selected text: the stylesheet's own rule for it, as this browser resolves its tokens, on a span in the text.
    const rules = (list: CSSRuleList): CSSRule[] =>
      [...list].flatMap((rule) => ('cssRules' in rule ? [rule, ...rules((rule as CSSGroupingRule).cssRules)] : [rule]));
    const selection = [...document.styleSheets]
      .flatMap((sheet) => rules(sheet.cssRules))
      .find(
        (rule): rule is CSSStyleRule =>
          rule instanceof CSSStyleRule && /^\.prose\s*::selection$/.test(rule.selectorText),
      );
    if (!selection) throw new Error('no .prose ::selection rule');
    const probe = document.createElement('span');
    probe.textContent = '选中';
    probe.style.color = selection.style.getPropertyValue('color');
    probe.style.background =
      selection.style.getPropertyValue('background-color') || selection.style.getPropertyValue('background');
    document.querySelector('.prose p')?.append(probe);
    const selected = ratio(probe);
    probe.remove();
    return {
      ground: luminance(under(document.body)),
      text: of('.prose p'),
      inlineCode: of('.prose p code'),
      code: of('.prose .code pre'),
      codeHead: of('.prose .code__head'),
      tableHead: of('.prose th'),
      selected,
    };
  });
}

for (const theme of ['light', 'dark'] as const) {
  test(`in the ${theme} theme the code, the table head and the selected text read clearly`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme });
    await signIn(page);
    const { title, id } = await article(page);
    await page.goto(`/item/${id}`);
    await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible();
    const { ground, ...seen } = await contrasts(page);
    // The theme asked for is the one shown: a dark page in the dark theme, a light one in the light theme.
    if (theme === 'dark') expect(ground, 'the page is dark').toBeLessThan(0.2);
    else expect(ground, 'the page is light').toBeGreaterThan(0.6);
    for (const [part, value] of Object.entries(seen)) {
      expect(value, `${theme}: ${part}`).toBeGreaterThanOrEqual(AA);
    }
  });
}
