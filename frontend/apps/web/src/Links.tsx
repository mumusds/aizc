// T039's links page (/links, the prototype's w14-links; ADR-081 point 5): the saved links grouped by site, a chip for
// each of the largest sites, a switch for the links of everything else saved, and /网址's word looked for among them.
import { useEffect, useState } from 'react';
import { useText } from './I18nProvider.tsx';
import { itemPath, navigate, useQuery } from './router.ts';
import { useApi } from './session.tsx';
import { Button } from './ui/Button.tsx';
import { classes } from './ui/classes.ts';
import { Row, RowList } from './ui/RowList.tsx';
import { Switch } from './ui/Switch.tsx';
import { Tag } from './ui/Tag.tsx';
import { markFor, TypeMark } from './ui/TypeMark.tsx';

export const LINKS = '/links';
const PAGE = 100; // listResources' and searchKnowledge's largest page
const PAGES = 20; // at most 2000 links are listed; more are found with /网址 and a word (ADR-081: its cost)
const CHIPS = 8; // the largest sites with a chip of their own

/** A link as a row shows it, from a resource (listed) or a search hit (found). */
export interface Link {
  id: string;
  type: string;
  subtype: string | null;
  title: string;
  sub: string; // listed: the page's description, else the model's summary, else the note; found: the hit's excerpt
  userTags: string[];
  aiTags: string[];
  site: string;
}

/** The fields of the contract's Resource a listed row reads. */
interface Resource {
  id: string;
  type: string;
  subtype: string | null;
  title: string;
  original_url: string | null;
  description: string | null;
  summary: string | null;
  user_note: string;
  user_tags: string[];
  ai_tags: string[];
}

/** The fields of the contract's SearchHit a found row reads. */
interface Hit {
  resource_id: string;
  resource_type: string;
  resource_subtype: string | null;
  title: string;
  original_url: string | null;
  snippet: string;
}

/** A link's site: its host, lower case, without the root's dot or a leading www.; the link itself when it has none. */
export function siteOf(link: string): string {
  let host: string;
  try {
    host = new URL(link).hostname.toLowerCase().replace(/\.$/, '');
  } catch {
    return link;
  }
  return host.replace(/^www\./, '') || link;
}

type Call = ReturnType<typeof useApi>;
type Listed = { items: Resource[]; next_cursor: string | null }; // a listResources page
type Found = { results: Hit[]; next_cursor: string | null }; // a searchKnowledge page

/** listResources page after page (at most PAGES): the websites, or with `all` every resource that has a link. */
async function listed(call: Call, all: boolean, signal: AbortSignal): Promise<Link[]> {
  const links: Link[] = [];
  let cursor: string | null = null;
  for (let page = 0; page < PAGES; page++) {
    const query = new URLSearchParams({ limit: String(PAGE) });
    if (!all) query.set('type', 'website');
    if (cursor !== null) query.set('cursor', cursor);
    const body: Listed = await call<Listed>('GET', `/resources?${query.toString()}`, undefined, { signal });
    for (const item of body.items) {
      if (item.original_url === null) continue;
      const sub = [item.description, item.summary, item.user_note].find((text) => text !== null && text !== '');
      links.push({
        id: item.id,
        type: item.type,
        subtype: item.subtype,
        title: item.title,
        sub: sub ?? '',
        userTags: item.user_tags,
        aiTags: item.ai_tags,
        site: siteOf(item.original_url),
      });
    }
    cursor = body.next_cursor;
    if (cursor === null) break;
  }
  return links;
}

/** searchKnowledge among the saved links (scope urls, keywords), page after page: the websites', or with `all` any. */
async function found(call: Call, query: string, all: boolean, signal: AbortSignal): Promise<Link[]> {
  const links: Link[] = [];
  let cursor: string | null = null;
  for (let page = 0; page < PAGES; page++) {
    const asked: Record<string, unknown> = { query, mode: 'keyword', scope: 'urls', limit: PAGE };
    if (cursor !== null) asked.cursor = cursor;
    const body: Found = await call<Found>('POST', '/search', asked, { signal });
    for (const hit of body.results) {
      if (hit.original_url === null || (!all && hit.resource_type !== 'website')) continue;
      links.push({
        id: hit.resource_id,
        type: hit.resource_type,
        subtype: hit.resource_subtype,
        title: hit.title,
        sub: hit.snippet,
        userTags: [],
        aiTags: [],
        site: siteOf(hit.original_url),
      });
    }
    cursor = body.next_cursor;
    if (cursor === null) break;
  }
  return links;
}

type Read = { state: 'loading' } | { state: 'failed' } | { state: 'ready'; links: Link[] };

/** The links the page shows, read again when the word, the switch or a retry changes; a 401 ends the session. */
function useLinks(query: string, all: boolean, attempt: number): Read {
  const call = useApi();
  const [read, setRead] = useState<Read>({ state: 'loading' });
  useEffect(() => {
    const stop = new AbortController();
    setRead({ state: 'loading' });
    (query === '' ? listed(call, all, stop.signal) : found(call, query, all, stop.signal)).then(
      (links) => {
        if (!stop.signal.aborted) setRead({ state: 'ready', links });
      },
      () => {
        if (!stop.signal.aborted) setRead({ state: 'failed' });
      },
    );
    return () => stop.abort();
  }, [call, query, all, attempt]);
  return read;
}

/** The sites and how many links each has: the most first, then by name. */
export function sitesOf(links: Link[]): [string, number][] {
  const counts = new Map<string, number>();
  for (const link of links) counts.set(link.site, (counts.get(link.site) ?? 0) + 1);
  return [...counts].sort(([a, m], [b, n]) => n - m || (a < b ? -1 : a > b ? 1 : 0));
}

/**
 * The links page: its address says what it shows (q: the word looked for, domain: the one site shown, all=1: the
 * links of everything saved), and each choice made on it is a new address.
 */
export function Links() {
  const text = useText();
  const params = new URLSearchParams(useQuery());
  const query = params.get('q') ?? '';
  const chosen = params.get('domain') ?? '';
  const all = params.get('all') === '1';
  const [attempt, setAttempt] = useState(0);
  const read = useLinks(query, all, attempt);
  const go = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value === '') next.delete(key);
    else next.set(key, value);
    const written = next.toString();
    navigate(written === '' ? LINKS : `${LINKS}?${written}`);
  };
  const links = read.state === 'ready' ? read.links : [];
  const sites = sitesOf(links);
  const shown = sites.filter(([site]) => chosen === '' || site === chosen);
  const chip = (value: string, label: string, count: number) => (
    <button
      key={value === '' ? ' all' : value}
      type="button"
      className={classes('chip', value === chosen && 'is-on')}
      aria-pressed={value === chosen}
      onClick={() => go('domain', value)}
    >
      {label} <span className="num">{count}</span>
    </button>
  );
  return (
    <main className="page page--links" aria-busy={read.state === 'loading' || undefined}>
      <div className="page__head">
        <div>
          <h1 className="page__title">{text('links.title')}</h1>
          <p className="page__desc">
            {query === '' ? text('links.intro') : text('links.found', { query, count: links.length })}
          </p>
        </div>
        <span className="inline">
          <span className="muted" aria-hidden="true">
            {text('links.include_all')}
          </span>
          <Switch on={all} label={text('links.include_all')} onChange={() => go('all', all ? '' : '1')} />
        </span>
      </div>
      {read.state === 'failed' && (
        <div role="alert">
          <p className="muted">{text('links.failed')}</p>
          <Button small onClick={() => setAttempt((n) => n + 1)}>
            {text('error.retry')}
          </Button>
        </div>
      )}
      {read.state === 'ready' && (
        <>
          <div className="filters">
            {chip('', text('links.all_domains'), links.length)}
            {sites.slice(0, CHIPS).map(([site, count]) => chip(site, site, count))}
          </div>
          {shown.length === 0 ? (
            <div className="empty">
              <b>{text('links.empty')}</b>
              {text('links.empty_hint')}
            </div>
          ) : (
            shown.map(([site, count]) => (
              <section key={site} className="links__site" aria-label={site}>
                <h2 className="day">
                  <span className="mono">{site}</span> <span className="faint num">{count}</span>
                </h2>
                <RowList>
                  {links
                    .filter((link) => link.site === site)
                    .map((link) => (
                      <LinkRow key={link.id} link={link} />
                    ))}
                </RowList>
              </section>
            ))
          )}
        </>
      )}
    </main>
  );
}

/** A link's row: its mark, title, description (or excerpt), its tags and site, its kind on the right; it opens the
 * item's reader. */
function LinkRow({ link }: { link: Link }) {
  const text = useText();
  const mark = markFor(link.type, link.subtype);
  return (
    <Row
      mark={mark && <TypeMark type={mark} />}
      title={link.title}
      sub={link.sub}
      foot={
        <>
          {link.userTags.map((tag) => (
            <Tag key={`u:${tag}`} by="user">
              {tag}
            </Tag>
          ))}
          {link.aiTags.map((tag) => (
            <Tag key={`a:${tag}`} by="ai">
              {tag}
            </Tag>
          ))}
          <span className="src">{link.site}</span>
        </>
      }
      meta={mark && <span>{text(`type.${mark}`)}</span>}
      href={itemPath(link.id)}
    />
  );
}
