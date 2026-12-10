// T039's links page (ADR-081 point 5) at /links: the saved links from listResources grouped by site, the largest
// first; a chip for each of the largest sites; the switch for the links of everything else saved; /网址's word looked
// for with searchKnowledge (scope urls); what it says when there is nothing, or the read failed.
import { dom } from './dom.testing.ts';
import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { catalogs } from './i18n.ts';
import { siteOf } from './Links.tsx';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';

const { document } = dom.window;
const original = globalThis.fetch;
const zh = catalogs['zh-CN'];
const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });

let n = 0;
const id = () => `00000000-0000-4000-8000-${String((n += 1)).padStart(12, '0')}`;
/** A resource as listResources gives it: a bookmark of `url` unless told otherwise. */
const resource = (url: string | null, fields: Record<string, unknown> = {}) => ({
  id: id(),
  type: 'website',
  subtype: 'bookmark',
  title: url ?? '无链接',
  original_url: url,
  description: null,
  summary: null,
  user_note: '',
  user_tags: [],
  ai_tags: [],
  ...fields,
});
/** A searchKnowledge hit on `url`: a bookmark's unless told otherwise. */
const hit = (url: string | null, fields: Record<string, unknown> = {}) => ({
  resource_id: id(),
  resource_type: 'website',
  resource_subtype: 'bookmark',
  title: url ?? '无链接',
  original_url: url,
  snippet: `摘录 ${url ?? ''}`,
  content_version_id: null,
  block_ids: [],
  rank_score: 1,
  match_reasons: ['original_url'],
  is_encrypted: false,
  ...fields,
});

interface Asked {
  method: string;
  path: string;
  body: unknown;
}
type Answer<T> = T | Response | Promise<T | Response>;
interface Server {
  /** listResources' answer to the query asked (its page's items and next cursor), or a Response; now or later. */
  list?: (query: URLSearchParams) => Answer<{ items: unknown[]; next_cursor: string | null }>;
  /** searchKnowledge's answer to the body asked. */
  search?: (body: Record<string, unknown>) => Answer<{ results: unknown[]; next_cursor: string | null }>;
}

let mounted: (() => Promise<void>) | null = null;
afterEach(async () => {
  await mounted?.();
  mounted = null;
  globalThis.fetch = original;
});

async function settle() {
  for (let i = 0; i < 5; i++) await act(async () => new Promise((done) => setTimeout(done, 0)));
}

/** The links page at `path`, signed in, its reads answered by `server`. */
async function links(path: string, server: Server) {
  const asked: Asked[] = [];
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    const at = url.replace('/api/v1', '');
    const method = init?.method ?? 'GET';
    const body: unknown = init?.body ? JSON.parse(String(init.body)) : undefined;
    if (at === '/auth/me') return json(200, { username: 'lin', csrf_token: 't', locale: 'zh-CN' });
    if (at === '/settings/preferences') return json(200, {});
    asked.push({ method, path: at, body });
    if (method === 'GET' && at.startsWith('/resources?') && server.list) {
      const answer = await server.list(new URLSearchParams(at.slice('/resources?'.length)));
      return answer instanceof Response ? answer : json(200, answer);
    }
    if (method === 'POST' && at === '/search' && server.search) {
      const answer = await server.search(body as Record<string, unknown>);
      return answer instanceof Response
        ? answer
        : json(200, { query: '', answer: null, degraded_reasons: [], ...answer });
    }
    throw new Error(`unexpected ${method} ${url}`);
  }) as typeof fetch;
  dom.window.history.replaceState(null, '', path);
  const container = document.body.appendChild(document.createElement('div'));
  const root = createRoot(container);
  await act(async () =>
    root.render(
      <Providers locale="zh-CN">
        <Root />
      </Providers>,
    ),
  );
  await settle();
  mounted = async () => {
    await act(async () => root.unmount());
    container.remove();
  };
  const click = async (element: Element | null | undefined) => {
    await act(async () => {
      assert.ok(element, 'nothing to click');
      (element as HTMLElement).click();
    });
    await settle();
  };
  const groups = () =>
    [...container.querySelectorAll('section.links__site')].map((section) => [
      section.getAttribute('aria-label'),
      section.querySelector('h2 .num')?.textContent,
      [...section.querySelectorAll('.row__title')].map((title) => title.textContent),
    ]);
  const chips = () =>
    [...container.querySelectorAll<HTMLButtonElement>('.filters button.chip')].map((chip) => [
      chip.textContent,
      chip.getAttribute('aria-pressed'),
    ]);
  const chip = (label: string) =>
    [...container.querySelectorAll('.filters button.chip')].find((each) => each.firstChild?.textContent === label);
  const lists = () => asked.filter((each) => each.path.startsWith('/resources')).map((each) => each.path);
  const at = () => `${dom.window.location.pathname}${dom.window.location.search}`;
  return { container, asked, click, groups, chips, chip, lists, at };
}

/** One page of `items`, the last. */
const page = (items: unknown[]) => () => ({ items, next_cursor: null });

/**
 * Asserts nothing is found. Not assert.equal(found, null): when that fails it prints the element, and with it the whole
 * jsdom document, which takes gigabytes; this prints the start of its markup.
 */
const none = (found: Element | null | undefined, what: string) =>
  assert.ok(found === null || found === undefined, `${what}: ${found?.outerHTML.slice(0, 200) ?? ''}`);

test('a site is its host, lower case, without www. or the root’s dot; a link without one is itself', () => {
  assert.equal(siteOf('https://WWW.Example.COM./a?b#c'), 'example.com');
  assert.equal(siteOf('http://docs.www.example.com:8080/'), 'docs.www.example.com');
  assert.equal(siteOf('https://www./'), 'www', 'a host that is www alone is kept');
  assert.equal(siteOf('https://www../'), 'https://www../', 'nothing left of the host');
  assert.equal(siteOf('not a link'), 'not a link');
  assert.equal(siteOf('git://Example.COM/x'), 'example.com', 'a host the parser leaves as written');
});

test('the websites are listed by site, the most links first and then by name, each site’s in the order read', async () => {
  const items = [
    resource('https://c.net/1', { title: 'c1' }),
    resource('https://www.B.org/1', { title: 'b1' }),
    resource('https://a.com/1', { title: 'a1' }),
    resource('https://c.net/2', { title: 'c2' }),
    resource('https://b.org/2', { title: 'b2' }),
    resource(null),
  ];
  const view = await links('/links', { list: page(items) });
  assert.deepEqual(view.lists(), ['/resources?limit=100&type=website']);
  assert.equal(view.container.querySelector('h1')?.textContent, zh['links.title']);
  assert.equal(view.container.querySelector('.page__desc')?.textContent, zh['links.intro']);
  assert.deepEqual(view.groups(), [
    ['b.org', '2', ['b1', 'b2']],
    ['c.net', '2', ['c1', 'c2']],
    ['a.com', '1', ['a1']],
  ]); // a website saved without a link is not one of them
  assert.deepEqual(view.chips(), [
    [`${zh['links.all_domains']} 5`, 'true'],
    ['b.org 2', 'false'],
    ['c.net 2', 'false'],
    ['a.com 1', 'false'],
  ]);
  assert.equal(view.container.querySelector('main')?.getAttribute('aria-busy'), null);
  none(view.container.querySelector('[role="alert"]'), 'no failure');
  none(view.container.querySelector('.empty'), 'not empty');
});

test('a listed row shows its mark, title, description (else the summary, else the note), tags, site and kind', async () => {
  const described = resource('https://a.com/1', {
    title: '甲',
    description: '页面的简介',
    summary: '模型的摘要',
    user_note: '备注',
    user_tags: ['工具'],
    ai_tags: ['数据库', '向量'],
  });
  const summed = resource('https://a.com/2', { title: '乙', summary: '模型的摘要', user_note: '备注' });
  const noted = resource('https://a.com/3', { title: '丙', description: '', summary: '', user_note: '备注' });
  const bare = resource('https://a.com/4', { title: '丁', type: 'project', subtype: null });
  const unmarked = resource('https://a.com/5', { title: '戊', type: 'unknown_type', subtype: null });
  const view = await links('/links?all=1', { list: page([described, summed, noted, bare, unmarked]) });
  const rows = [...view.container.querySelectorAll('section.links__site li.row')];
  assert.deepEqual(
    rows.map((row) => [
      row.querySelector('.row__title')?.textContent,
      row.querySelector('.row__sub')?.textContent ?? null,
      row.querySelector('a.row__link')?.getAttribute('href'),
      row.querySelector('.row__meta')?.textContent ?? null,
      row.querySelector('.row__foot .src')?.textContent,
    ]),
    [
      ['甲', '页面的简介', `/item/${described.id}`, zh['type.website.bookmark'], 'a.com'],
      ['乙', '模型的摘要', `/item/${summed.id}`, zh['type.website.bookmark'], 'a.com'],
      ['丙', '备注', `/item/${noted.id}`, zh['type.website.bookmark'], 'a.com'],
      ['丁', null, `/item/${bare.id}`, zh['type.project'], 'a.com'],
      ['戊', null, `/item/${unmarked.id}`, null, 'a.com'],
    ],
  );
  const first = rows[0];
  assert.ok(first);
  assert.deepEqual(
    [...first.querySelectorAll('.row__foot .tag')].map((tag) => [tag.firstChild?.textContent, tag.className]),
    [
      ['工具', 'tag'],
      ['数据库', 'tag tag--ai'],
      ['向量', 'tag tag--ai'],
    ],
  );
  assert.ok(first.querySelector('.mark'), 'a type with a mark has it');
  none(rows[4]?.querySelector('.mark'), 'a type without one has none');
  await view.click(first.querySelector('a.row__link'));
  assert.equal(view.at(), `/item/${described.id}`, 'a row opens its reader');
});

test('the links are read page after page, each with the cursor before it, at most twenty pages of a hundred', async () => {
  const cursors: (string | null)[] = [];
  const view = await links('/links', {
    list: (query) => {
      cursors.push(query.get('cursor'));
      assert.equal(query.get('limit'), '100');
      const at = cursors.length;
      return { items: [resource(`https://s${at}.example/`)], next_cursor: `c${at}` }; // never the last
    },
  });
  assert.equal(cursors.length, 20);
  assert.deepEqual(cursors, [null, ...Array.from({ length: 19 }, (_, i) => `c${i + 1}`)]);
  assert.equal(view.groups().length, 20);
  const ended = await (async () => {
    await mounted?.();
    mounted = null;
    const asked: (string | null)[] = [];
    await links('/links', {
      list: (query) => {
        asked.push(query.get('cursor'));
        return asked.length === 1
          ? { items: [resource('https://a.com/')], next_cursor: 'next' }
          : { items: [resource('https://b.com/')], next_cursor: null };
      },
    });
    return asked;
  })();
  assert.deepEqual(ended, [null, 'next'], 'and no further than the last');
});

test('a word is looked for page after page too, each with the cursor before it, at most twenty pages', async () => {
  const cursors: unknown[] = [];
  const view = await links('/links?q=site', {
    search: (body) => {
      cursors.push(body.cursor);
      return { results: [hit(`https://s${cursors.length}.example/`)], next_cursor: `c${cursors.length}` };
    },
  });
  assert.deepEqual(cursors, [undefined, ...Array.from({ length: 19 }, (_, i) => `c${i + 1}`)]);
  assert.equal(view.groups().length, 20);
});

test('the switch lists the links of everything saved, and turned off again the websites only', async () => {
  const items = [
    resource('https://a.com/1', { title: '书签' }),
    resource('https://a.com/2', { title: '文章', type: 'article', subtype: null }),
    resource(null, { title: '备忘', type: 'note', subtype: 'memo' }),
  ];
  const view = await links('/links', {
    list: (query) => ({ items: query.has('type') ? [items[0]] : items, next_cursor: null }),
  });
  const toggle = view.container.querySelector('[role="switch"]');
  assert.ok(toggle);
  assert.deepEqual(
    [toggle.getAttribute('aria-checked'), toggle.getAttribute('aria-label')],
    ['false', zh['links.include_all']],
  );
  await view.click(toggle);
  assert.equal(view.at(), '/links?all=1');
  assert.equal(view.container.querySelector('[role="switch"]')?.getAttribute('aria-checked'), 'true');
  assert.deepEqual(view.lists(), ['/resources?limit=100&type=website', '/resources?limit=100']);
  assert.deepEqual(view.groups(), [['a.com', '2', ['书签', '文章']]], 'what has no link is not listed');
  await view.click(view.container.querySelector('[role="switch"]'));
  assert.equal(view.at(), '/links');
  assert.deepEqual(view.groups(), [['a.com', '1', ['书签']]]);
});

test('the chips are all sites and the eight largest; one pressed shows its site alone, read no further', async () => {
  const items = Array.from({ length: 10 }, (_, i) =>
    Array.from({ length: 10 - i }, (_, j) => resource(`https://s${i}.example/${j}`, { title: `s${i}-${j}` })),
  ).flat();
  const view = await links('/links', { list: page(items) });
  assert.deepEqual(view.chips(), [
    [`${zh['links.all_domains']} 55`, 'true'],
    ...Array.from({ length: 8 }, (_, i) => [`s${i}.example ${10 - i}`, 'false']),
  ]);
  assert.equal(view.groups().length, 10, 'every site is listed, with a chip or not');
  await view.click(view.chip('s3.example'));
  assert.equal(view.at(), '/links?domain=s3.example');
  assert.deepEqual(
    view.groups().map(([site, count]) => [site, count]),
    [['s3.example', '7']],
  );
  assert.equal(view.chip('s3.example')?.getAttribute('aria-pressed'), 'true');
  assert.equal(view.chip(zh['links.all_domains'])?.getAttribute('aria-pressed'), 'false');
  assert.equal(view.lists().length, 1, 'the links already read are shown again, not read again');
  await view.click(view.chip(zh['links.all_domains']));
  assert.equal(view.at(), '/links');
  assert.equal(view.groups().length, 10);
});

test('a site the address chose that has no links shows that there are none', async () => {
  const view = await links('/links?domain=gone.example', { list: page([resource('https://a.com/')]) });
  assert.deepEqual(view.groups(), []);
  assert.ok(view.container.querySelector('.empty'));
  assert.deepEqual(
    view.chips().map(([, pressed]) => pressed),
    ['false', 'false'],
  );
});

test('a word is looked for among the saved links: the websites’ hits, or with the switch any with a link', async () => {
  const bodies: Record<string, unknown>[] = [];
  const hits = [
    hit('https://github.com/a', { title: '仓库' }),
    hit('https://blog.example/b', { title: '文章', resource_type: 'article', resource_subtype: null }),
    hit(null, { title: '无链接' }),
  ];
  const search = (body: Record<string, unknown>) => {
    bodies.push(body);
    return body.cursor === undefined
      ? { results: [hits[0]], next_cursor: 'more' }
      : { results: hits.slice(1), next_cursor: null };
  };
  const view = await links(`/links?q=${encodeURIComponent('git hub')}`, { search });
  assert.deepEqual(bodies, [
    { query: 'git hub', mode: 'keyword', scope: 'urls', limit: 100 },
    { query: 'git hub', mode: 'keyword', scope: 'urls', limit: 100, cursor: 'more' },
  ]);
  assert.deepEqual(view.lists(), [], 'nothing listed');
  assert.equal(
    view.container.querySelector('.page__desc')?.textContent,
    zh['links.found'].replace('{query}', 'git hub').replace('{count}', '1'),
  );
  assert.deepEqual(view.groups(), [['github.com', '1', ['仓库']]]);
  const row = view.container.querySelector('section.links__site li.row');
  assert.ok(row);
  assert.deepEqual(
    [
      row.querySelector('.row__sub')?.textContent,
      [...row.querySelectorAll('.row__foot > *')].map((each) => each.className),
      row.querySelector('.row__meta')?.textContent,
    ],
    ['摘录 https://github.com/a', ['src'], zh['type.website.bookmark']],
  ); // the excerpt, and no tags: a hit has none
  await view.click(view.container.querySelector('[role="switch"]'));
  assert.equal(view.at(), '/links?q=git+hub&all=1'); // the word as the address writes it
  assert.deepEqual(view.groups(), [
    ['blog.example', '1', ['文章']],
    ['github.com', '1', ['仓库']],
  ]);
});

test('with nothing to show the page says so, and how links come', async () => {
  const view = await links('/links', { list: page([]) });
  const empty = view.container.querySelector('.empty');
  assert.ok(empty);
  assert.equal(empty.querySelector('b')?.textContent, zh['links.empty']);
  assert.match(empty.textContent ?? '', new RegExp(zh['links.empty_hint'].replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
  assert.deepEqual(view.chips(), [[`${zh['links.all_domains']} 0`, 'true']]);
  assert.deepEqual(view.groups(), []);
});

test('a read that fails says so and Retry reads again; until then the page is busy and shows nothing', async () => {
  let tries = 0;
  let release: () => void = () => undefined;
  const held = new Promise<void>((done) => {
    release = done;
  });
  const list = () => {
    tries += 1;
    return tries === 1
      ? json(500, { error: { code: 'internal_error' } })
      : { items: [resource('https://a.com/', { title: '甲' })], next_cursor: null };
  };
  const view = await links('/links', { list });
  const alert = view.container.querySelector('[role="alert"]');
  assert.ok(alert);
  assert.equal(alert.querySelector('p')?.textContent, zh['links.failed']);
  none(view.container.querySelector('.filters'), 'no chips for links not read');
  none(view.container.querySelector('.empty'), 'not said to be empty either');
  const slow = await (async () => {
    globalThis.fetch = ((wrapped) =>
      (async (url: string, init?: RequestInit) => {
        if (String(url).includes('/resources?')) await held;
        return wrapped(url, init);
      }) as typeof fetch)(globalThis.fetch);
    await view.click(alert.querySelector('button'));
    return view.container.querySelector('main')?.getAttribute('aria-busy');
  })();
  assert.equal(slow, 'true', 'read again: busy');
  none(view.container.querySelector('[role="alert"]'), 'the failure is gone');
  release();
  await settle();
  assert.equal(tries, 2);
  assert.deepEqual(view.groups(), [['a.com', '1', ['甲']]]);
  assert.equal(view.container.querySelector('main')?.getAttribute('aria-busy'), null);
});

for (const late of ['answers', 'fails'] as const) {
  test(`a read the page has moved on from changes nothing when it ${late} late`, async () => {
    let release: () => void = () => undefined;
    const held = new Promise<void>((done) => {
      release = done;
    });
    const view = await links('/links', {
      list: async (query) => {
        if (!query.has('type'))
          return { items: [resource('https://new.example/', { title: '新' })], next_cursor: null };
        await held;
        return late === 'fails'
          ? json(500, { error: { code: 'internal_error' } })
          : { items: [resource('https://old.example/', { title: '旧' })], next_cursor: null };
      },
    });
    assert.equal(view.container.querySelector('main')?.getAttribute('aria-busy'), 'true');
    await view.click(view.container.querySelector('[role="switch"]'));
    assert.deepEqual(view.groups(), [['new.example', '1', ['新']]]);
    release();
    await settle();
    assert.deepEqual(view.groups(), [['new.example', '1', ['新']]], 'the earlier read is given up');
    none(view.container.querySelector('[role="alert"]'), 'its failure too');
  });
}
