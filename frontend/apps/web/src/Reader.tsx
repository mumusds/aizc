import { useCallback, useEffect, useRef, useState } from 'react';
import { type Annotation, type Painted, painted } from './annotations.ts';
import { ApiFailure } from './api.ts';
import { useText } from './I18nProvider.tsx';
import type { MessageKey } from './i18n.ts';
import { followed, jobOf } from './probes.ts';
import { type Block, Blocks, Highlights, Inline, Retry } from './Prose.tsx';
import { navigate } from './router.ts';
import { useApi } from './session.tsx';
import { Button } from './ui/Button.tsx';
import { classes } from './ui/classes.ts';
import { markFor, TypeMark } from './ui/TypeMark.tsx';

export const ITEM = /^\/item\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i;

interface Resource {
  id: string;
  type: string;
  subtype: string | null;
  title: string;
  original_url: string | null;
  processing_state: string;
  summary: string | null;
  current_version_id: string | null;
  is_encrypted: boolean;
}

interface Content {
  title: string;
  blocks: Block[];
}

type View = 'clean' | 'original' | 'summary';
const VIEWS: readonly [View, MessageKey][] = [
  ['clean', 'reader.view.clean'],
  ['original', 'reader.view.original'],
  ['summary', 'reader.view.summary'],
];
const VIEWED = new Set(['article', 'document']); // the types with three views (the prototype's)
const STEP = 0.4; // j and k scroll by this share of the window: a few paragraphs, the last lines still in sight
const reducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true;

type Loaded =
  | { state: 'loading' }
  | { state: 'missing' } // not found: none, another workspace's, or gone meanwhile
  | { state: 'failed' }
  | Ready;
type Ready = { state: 'ready'; resource: Resource; content: Content | null; notes: Annotation[] };

/** The headings of the contents (levels 1–3), in document order, folded ones too, excluded ones not. */
function headings(blocks: Block[], into: Block[] = []): Block[] {
  for (const block of blocks) {
    if (block.attrs.excluded === true) continue;
    if (block.type === 'heading' && Number(block.attrs.level) <= 3 && block.text.trim() !== '') into.push(block);
    headings(block.children, into);
  }
  return into;
}

/**
 * The reader (w08-reader, T008, ADR-074): an item's title, its type and source, the model's summary when there is one,
 * and its text in one of three views: the clean text (its current version, through Prose), the original (its address,
 * opened elsewhere), the summary. The contents list its headings. docs/14 §5: the column is at most 720px, the text 17px
 * with a line height of 1.85, the headings serif.
 */
export function Reader({ id }: { id: string }) {
  const text = useText();
  const call = useApi();
  const [loaded, setLoaded] = useState<Loaded>({ state: 'loading' });
  const [view, setView] = useState<View>('clean');
  const [attempt, setAttempt] = useState(0);
  const [images, setImages] = useState<'idle' | 'busy' | 'tried'>('idle');
  const left = useRef<AbortController | null>(null); // aborted when the page goes: a retry under way stops there
  useEffect(() => {
    const over = new AbortController();
    left.current = over;
    return () => over.abort();
  }, []);
  // The item, its current text and the notes on it, read together: a new current version (an images retry makes one)
  // has its own id, and the notes moved to it (ADR-078) name it.
  const item = useCallback(
    async (signal: AbortSignal): Promise<Ready> => {
      const resource = await call<Resource>('GET', `/resources/${id}`, undefined, { signal });
      const [content, notes] =
        resource.current_version_id === null || resource.is_encrypted
          ? [null, []]
          : await Promise.all([
              call<Content>('GET', `/resources/${id}/content`, undefined, { signal }),
              call<{ items: Annotation[] }>('GET', `/resources/${id}/annotations`, undefined, { signal }).then(
                (list) => list.items,
              ),
            ]);
      return { state: 'ready', resource, content, notes };
    },
    [call, id],
  );
  useEffect(() => {
    const stop = new AbortController();
    setLoaded({ state: 'loading' });
    (async () => {
      try {
        const ready = await item(stop.signal);
        if (!stop.signal.aborted) setLoaded(ready);
      } catch (failure) {
        if (stop.signal.aborted) return;
        setLoaded({ state: failure instanceof ApiFailure && failure.status === 404 ? 'missing' : 'failed' });
      }
    })();
    return () => stop.abort();
  }, [item, attempt]);

  // ADR-076: the contents follow the reading. The current section is the last heading listed whose top has passed the
  // upper third of the window; at the end of a page scrolled down, the last one.
  const [current, setCurrent] = useState<string | null>(null);
  const listed =
    loaded.state === 'ready' && view === 'clean' && loaded.content
      ? headings(loaded.content.blocks)
          .map((heading) => heading.id)
          .join(' ')
      : '';
  useEffect(() => {
    const order = listed === '' ? [] : listed.split(' ');
    const follow = () => {
      const line = window.innerHeight / 3;
      const bottom =
        window.scrollY > 0 && window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 1;
      const passed = order.filter((each) => {
        const top = document.getElementById(`h-${each}`)?.getBoundingClientRect().top;
        return top !== undefined && top <= line;
      });
      setCurrent((bottom ? order.at(-1) : passed.at(-1)) ?? null);
    };
    follow();
    window.addEventListener('scroll', follow, { passive: true });
    window.addEventListener('resize', follow);
    return () => {
      window.removeEventListener('scroll', follow);
      window.removeEventListener('resize', follow);
    };
  }, [listed]);

  // docs/14 §4: j and k scroll, o opens the original. Not while an input method composes, with a modifier, in a field,
  // or while a dialog is open (its keys are its own).
  const source = loaded.state === 'ready' ? loaded.resource.original_url : null;
  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target instanceof HTMLElement ? event.target : null;
      if (target?.closest('input, textarea, select, [contenteditable]')) return;
      if (document.querySelector('[aria-modal="true"]')) return;
      if (event.key === 'j' || event.key === 'k') {
        event.preventDefault();
        const step = Math.round(window.innerHeight * STEP) * (event.key === 'j' ? 1 : -1);
        window.scrollBy({ top: step, behavior: reducedMotion() ? 'auto' : 'smooth' });
      } else if (event.key === 'o' && source !== null) {
        event.preventDefault();
        window.open(source, '_blank', 'noopener,noreferrer');
      }
    };
    document.addEventListener('keydown', press);
    return () => document.removeEventListener('keydown', press);
  }, [source]);

  const back = (
    <a
      href="/"
      onClick={(event) => {
        event.preventDefault();
        if (window.history.length > 1) window.history.back();
        else navigate('/');
      }}
    >
      {text('reader.back')}
    </a>
  );
  if (loaded.state === 'loading') return <main className="page" aria-busy="true" />;
  if (loaded.state !== 'ready')
    return (
      <main className="page">
        <nav className="reader__back">{back}</nav>
        <p className="muted">{text(loaded.state === 'missing' ? 'reader.missing' : 'reader.failed')}</p>
        {loaded.state === 'failed' && (
          <Button small onClick={() => setAttempt((n) => n + 1)}>
            {text('error.retry')}
          </Button>
        )}
      </main>
    );
  const { resource, content, notes } = loaded;
  // ADR-075: the images not fetched are fetched again (refreshResource, ADR-071), the job followed to its end (or a
  // 409: one under way already, or none left), then the item read again (its text, a new version, and the notes moved to
  // it). Those still missing can be retried again.
  const retryImages = async () => {
    const over = left.current;
    if (!over) return;
    setImages('busy');
    try {
      let receipt: unknown = null;
      try {
        receipt = await call(
          'POST',
          `/resources/${id}/refresh`,
          { target: 'content' },
          { signal: over.signal, status: 202 },
        );
      } catch (failure) {
        if (!(failure instanceof ApiFailure && failure.status === 409)) throw failure;
      }
      const job = jobOf(receipt);
      if (
        job &&
        (await followed((signal) => call('GET', job.path, undefined, { signal }), job.id, over.signal)) === null
      )
        return; // the page left
      const fresh = await item(over.signal);
      if (over.signal.aborted) return;
      setLoaded(fresh);
      setImages('tried');
    } catch {
      if (!over.signal.aborted) setImages('tried');
    }
  };
  const version = resource.current_version_id ?? '';
  // ADR-079 point 2: the notes on the version shown, painted where their quotes are.
  const paint = content ? painted(content.blocks, notes, version) : new Map<string, Painted[]>();
  const toc = view === 'clean' && content ? headings(content.blocks) : [];
  const mark = markFor(resource.type, resource.subtype);
  return (
    <main className="reader">
      <nav className="toc" aria-label={text('reader.contents')}>
        {back}
        {toc.map((heading) => (
          <a
            key={heading.id}
            href={`#h-${heading.id}`}
            className={classes(Number(heading.attrs.level) === 3 && 'l3', heading.id === current && 'is-on')}
            aria-current={heading.id === current ? 'location' : undefined}
            onClick={(event) => {
              event.preventDefault();
              document.getElementById(`h-${heading.id}`)?.scrollIntoView({
                behavior: reducedMotion() ? 'auto' : 'smooth',
                block: 'start',
              });
            }}
          >
            <Inline text={heading.text} marks={heading.attrs.marks} />
          </a>
        ))}
      </nav>
      <article>
        <h1 className="article__title">{resource.title}</h1>
        <div className="article__meta">
          {mark && <TypeMark type={mark} small />}
          {mark && <span>{text(`type.${mark}`)}</span>}
          {resource.original_url !== null && (
            <a className="src" href={resource.original_url} target="_blank" rel="noopener noreferrer">
              {hostOf(resource.original_url)}
            </a>
          )}
          {VIEWED.has(resource.type) && (
            <div className="seg" role="group" aria-label={text('reader.views')}>
              {VIEWS.map(([each, key]) => (
                <button key={each} type="button" aria-pressed={view === each} onClick={() => setView(each)}>
                  {text(key)}
                </button>
              ))}
            </div>
          )}
        </div>
        {resource.summary !== null && view !== 'summary' && resource.type !== 'note' && (
          <div className="article__summary">
            <b>{text('reader.ai_summary')}</b> {resource.summary}
          </div>
        )}
        <div className="prose">
          {view === 'summary' ? (
            <p>{resource.summary ?? text('reader.summary.none')}</p>
          ) : view === 'original' ? (
            resource.original_url === null ? (
              <p className="muted">{text('reader.original.none')}</p>
            ) : (
              <p>
                <a href={resource.original_url} target="_blank" rel="noopener noreferrer">
                  {text('reader.original.open')}
                </a>
              </p>
            )
          ) : content ? (
            <Retry.Provider
              value={{ busy: images === 'busy', tried: images === 'tried', retry: () => void retryImages() }}
            >
              <Highlights.Provider value={{ byBlock: paint }}>
                <Blocks blocks={content.blocks} />
              </Highlights.Provider>
            </Retry.Provider>
          ) : (
            <p className="muted">
              {text(
                ['queued', 'processing'].includes(resource.processing_state) ? 'reader.processing' : 'reader.no_text',
              )}
            </p>
          )}
        </div>
      </article>
    </main>
  );
}

function hostOf(url: string): string {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}
