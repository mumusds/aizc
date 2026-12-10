import { useCallback, useEffect, useRef, useState } from 'react';
import { type Annotation, anchoredTexts, type Color, type Painted, painted } from './annotations.ts';
import { ApiFailure } from './api.ts';
import { useText } from './I18nProvider.tsx';
import type { MessageKey } from './i18n.ts';
import { NoteDialog, Notes } from './Notes.tsx';
import { useNotify } from './notices.tsx';
import { followed, jobOf } from './probes.ts';
import { type Block, Blocks, Highlights, Inline, Retry } from './Prose.tsx';
import { navigate } from './router.ts';
import { type Selected, selected } from './selected.ts';
import { SessionEnded, useApi } from './session.tsx';
import { Toolbar } from './Toolbar.tsx';
import { type VersionInfo, Versions, useWhen } from './Versions.tsx';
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
  original_asset_id: string | null; // its original file while it is available (ADR-083 point 4)
  processing_state: string;
  summary: string | null;
  current_version_id: string | null;
  is_encrypted: boolean;
  revision: number;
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

/** A write refused because the note changed or went meanwhile (412, 404): what the page holds is old. */
const stale = (failure: unknown) => failure instanceof ApiFailure && (failure.status === 412 || failure.status === 404);
/** A new anchor that no longer fits (409: the version shown is not the current one; 422: the text is not there). */
const misplaced = (failure: unknown) =>
  failure instanceof ApiFailure && (failure.status === 409 || failure.status === 422);
/** A note's change or removal is sent with the revision read (If-Match): one changed meanwhile is refused (412). */
const ifMatch = (note: Annotation) => ({ 'If-Match': `"${note.revision}"` });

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
  const notify = useNotify();
  const [editing, setEditing] = useState<string | null>(null); // the note whose dialog is open
  const [saving, setSaving] = useState<'idle' | 'busy' | 'failed'>('idle'); // the open dialog's save
  const [adding, setAdding] = useState<Selected | null>(null); // the selection a note is being written for
  // An old version shown, read only: its id, when it was made, its text.
  const [viewing, setViewing] = useState<{ id: string; at: string; content: Content } | null>(null);
  const [versions, setVersions] = useState<VersionInfo[] | null>(null);
  const when = useWhen();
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
      ? headings((viewing?.content ?? loaded.content).blocks)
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

  // ADR-079 point 4: a selection within one anchored block of the clean text, not all white space, brings the toolbar.
  // It goes with the selection, or on Esc (which also stops placing a note again); while it has the focus (a keyboard
  // user tabbed to it from the selection), it stays.
  const [chosen, setChosen] = useState<Selected | null>(null);
  const latest = useRef<Selected | null>(null); // the selection now, for a request that ends after another was made
  useEffect(() => {
    latest.current = chosen;
  }, [chosen]);
  const [placing, setPlacing] = useState<string | null>(null); // the note to place again (ADR-079 point 5)
  const selectable = loaded.state === 'ready' && view === 'clean' && viewing === null ? loaded.content : null;
  useEffect(() => {
    if (selectable === null) return;
    const texts = anchoredTexts(selectable.blocks);
    const follow = () => {
      const now = selected(document.getSelection(), texts);
      if (now === null && document.activeElement?.closest('[role="toolbar"]')) return;
      setChosen(now);
    };
    document.addEventListener('selectionchange', follow);
    return () => {
      document.removeEventListener('selectionchange', follow);
      setChosen(null);
    };
  }, [selectable]);
  useEffect(() => {
    const press = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || document.querySelector('[aria-modal="true"]')) return;
      setChosen(null);
      setPlacing(null);
    };
    document.addEventListener('keydown', press);
    return () => document.removeEventListener('keydown', press);
  }, []);

  // ADR-079 point 6: the item's versions, read again when its current version changes.
  const listing = loaded.state === 'ready' && loaded.content ? loaded.resource.current_version_id : null;
  useEffect(() => {
    if (listing === null) return;
    const stop = new AbortController();
    call<{ items: VersionInfo[] }>('GET', `/resources/${id}/versions`, undefined, { signal: stop.signal }).then(
      (list) => setVersions(list.items),
      () => {
        if (!stop.signal.aborted) setVersions(null); // the section has its heading only
      },
    );
    return () => stop.abort();
  }, [call, id, listing]);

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
  // its original file to download, an id as getResource gives one (an answer without it has none)
  const download = typeof resource.original_asset_id === 'string' ? resource.original_asset_id : null;
  const version = resource.current_version_id ?? '';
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
  // ADR-079 point 3: a note's changes and its removal, with the revision read. A 412 or a 404 means it changed or went
  // meanwhile: the notes are read again and nothing is overwritten.
  const setNotes = (change: (list: Annotation[]) => Annotation[]) =>
    setLoaded((now) => (now.state === 'ready' ? { ...now, notes: change(now.notes) } : now));
  const readNotes = async () => {
    const over = left.current;
    if (!over) return;
    try {
      const path = `/resources/${id}/annotations`;
      const list = await call<{ items: Annotation[] }>('GET', path, undefined, { signal: over.signal });
      setNotes(() => list.items);
    } catch {
      // the page shows what it had: the next change is checked again by its revision
    }
  };
  const changedMeanwhile = () => {
    notify('reader.annotation.changed', 'warn');
    void readNotes();
  };
  // The item read again (its current version, text and notes): a new anchor did not fit what the page showed.
  const reread = async () => {
    const over = left.current;
    if (!over) return;
    try {
      const fresh = await item(over.signal);
      if (over.signal.aborted) return;
      setLoaded(fresh);
      // An old version shown that is now the current one (made current elsewhere) is no longer old.
      setViewing((now) => (now?.id === fresh.resource.current_version_id ? null : now));
    } catch {
      // the page shows what it had
    }
  };
  // What a selection was used for is done: the toolbar goes with it, and the selection, unless another one was made
  // while the request was under way (that one stays, with its toolbar).
  const done = (used: Selected) => {
    if (latest.current !== null && latest.current !== used) return;
    setChosen(null);
    document.getSelection()?.removeAllRanges();
  };
  // ADR-079 point 4: a new highlight on the selection, in the version shown. True once made, false when refused, null
  // when the page or the session went meanwhile.
  const create = async (selection: Selected, color: Color, written: string) => {
    const over = left.current;
    if (!over) return null;
    try {
      const made = await call<Annotation>(
        'POST',
        `/resources/${id}/annotations`,
        { version_id: version, ...selection, note: written, color },
        { signal: over.signal, status: 201 },
      );
      setNotes((list) => [...list, made]);
      done(selection);
      return true;
    } catch (failure) {
      if (failure instanceof SessionEnded || over.signal.aborted) return null;
      if (misplaced(failure)) void reread();
      return false;
    }
  };
  const highlight = async (selection: Selected, color: Color) => {
    if ((await create(selection, color, '')) === false) notify('reader.annotation.failed', 'danger');
  };
  const addNote = async (selection: Selected, written: string, color: Color) => {
    setSaving('busy');
    const made = await create(selection, color, written);
    if (made === null) return;
    setSaving(made ? 'idle' : 'failed');
    if (made) setAdding(null);
  };
  // ADR-079 point 5: the note waiting is placed on the selection, its note and colour as they were.
  const place = async (selection: Selected) => {
    const note = notes.find((each) => each.id === placing);
    const over = left.current;
    if (!note || !over) return;
    try {
      const anchor = { ...selection, version_id: version, note: note.anchor.note, color: note.anchor.color };
      const options = { headers: ifMatch(note), signal: over.signal };
      const saved = await call<Annotation>('PATCH', `/annotations/${note.id}`, anchor, options);
      setNotes((list) => list.map((each) => (each.id === saved.id ? saved : each)));
      setPlacing(null);
      done(selection);
    } catch (failure) {
      if (failure instanceof SessionEnded || over.signal.aborted) return;
      if (stale(failure)) changedMeanwhile();
      else {
        if (misplaced(failure)) void reread();
        notify('reader.annotation.failed', 'danger');
      }
    }
  };
  // ADR-079 point 6: an old version's text, read only (with the list, when it lacks that version: the notice says
  // when the version was made); made current under the resource's revision.
  const viewVersion = async (to: string) => {
    const over = left.current;
    if (!over) return;
    try {
      const options = { signal: over.signal };
      const path = `/resources/${id}/content?version_id=${encodeURIComponent(to)}`;
      const [old, list] = await Promise.all([
        call<Content>('GET', path, undefined, options),
        versions?.some((each) => each.id === to)
          ? versions
          : call<{ items: VersionInfo[] }>('GET', `/resources/${id}/versions`, undefined, options).then(
              (read) => read.items,
            ),
      ]);
      const info = list.find((each) => each.id === to);
      if (info === undefined) throw new Error('not listed');
      if (list !== versions) setVersions(list);
      setViewing({ id: to, at: info.created_at, content: old });
    } catch (failure) {
      if (failure instanceof SessionEnded || over.signal.aborted) return;
      notify('reader.failed', 'danger');
    }
  };
  const restore = async (to: string) => {
    const over = left.current;
    if (!over) return;
    try {
      const options = { headers: { 'If-Match': `"${resource.revision}"` }, signal: over.signal };
      await call('POST', `/resources/${id}/versions/${encodeURIComponent(to)}/activate`, undefined, options);
      setViewing(null);
      await reread();
      notify('reader.version.restored');
    } catch (failure) {
      if (failure instanceof SessionEnded || over.signal.aborted) return;
      if (failure instanceof ApiFailure && failure.status === 412) {
        void reread();
        notify('reader.version.changed', 'warn');
      } else notify('reader.version.failed', 'danger');
    }
  };
  const save = async (note: Annotation, written: string, color: Color) => {
    const over = left.current;
    if (!over) return;
    setSaving('busy');
    try {
      const changed = { ...note.anchor, note: written, color };
      const options = { headers: ifMatch(note), signal: over.signal };
      const saved = await call<Annotation>('PATCH', `/annotations/${note.id}`, changed, options);
      setNotes((list) => list.map((each) => (each.id === saved.id ? saved : each)));
      setEditing(null);
      setSaving('idle');
    } catch (failure) {
      if (failure instanceof SessionEnded || over.signal.aborted) return;
      if (stale(failure)) {
        setEditing(null);
        setSaving('idle');
        changedMeanwhile();
      } else setSaving('failed');
    }
  };
  const remove = async (note: Annotation) => {
    const over = left.current;
    if (!over) return;
    try {
      const gone = { headers: ifMatch(note), signal: over.signal };
      await call('DELETE', `/annotations/${note.id}`, undefined, gone);
      setNotes((list) => list.filter((each) => each.id !== note.id));
    } catch (failure) {
      if (failure instanceof SessionEnded || over.signal.aborted) return;
      if (stale(failure)) changedMeanwhile();
      else notify('reader.annotation.failed', 'danger');
    }
  };
  // ADR-079 point 2: the notes on the version shown, painted where their quotes are (the clean text only: the side
  // column's quotes go to them).
  const shown = viewing ?? (content ? { id: version, content } : null); // the version whose text is shown
  const paint =
    view === 'clean' && shown ? painted(shown.content.blocks, notes, shown.id) : new Map<string, Painted[]>();
  const shownNotes = new Set([...paint.values()].flat().map((each) => each.id));
  const go = (note: string) =>
    document.querySelector(`mark[data-annotation="${note}"]`)?.scrollIntoView({
      behavior: reducedMotion() ? 'auto' : 'smooth',
      block: 'center',
    });
  const open = notes.find((each) => each.id === editing);
  // The toolbar under the block the selection is in, while no dialog is open.
  const toolbar =
    chosen === null || open !== undefined || adding !== null
      ? null
      : {
          block: chosen.block_id,
          shown: (
            <Toolbar
              placing={placing !== null}
              onColor={(color) => void highlight(chosen, color)}
              onNote={() => setAdding(chosen)}
              onPlace={() => void place(chosen)}
            />
          ),
        };
  const toc = view === 'clean' && shown ? headings(shown.content.blocks) : [];
  const mark = markFor(resource.type, resource.subtype);
  return (
    <main className={classes('reader', content && 'reader--aside')}>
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
        {viewing && view === 'clean' && (
          <div className="version-bar">
            <span>{text('reader.version.old', { time: when(viewing.at) })}</span>
            <Button small variant="primary" onClick={() => void restore(viewing.id)}>
              {text('reader.version.restore')}
            </Button>
            <Button small onClick={() => setViewing(null)}>
              {text('reader.version.back')}
            </Button>
          </div>
        )}
        <div className="prose">
          {view === 'summary' ? (
            <p>{resource.summary ?? text('reader.summary.none')}</p>
          ) : view === 'original' ? (
            resource.original_url === null && download === null ? (
              <p className="muted">{text('reader.original.none')}</p>
            ) : (
              <>
                {resource.original_url !== null && (
                  <p>
                    <a href={resource.original_url} target="_blank" rel="noopener noreferrer">
                      {text('reader.original.open')}
                    </a>
                  </p>
                )}
                {download !== null && (
                  <p>
                    {/* getAsset answers a file that is no image as an attachment (ADR-051) */}
                    <a href={`/api/v1/assets/${download}`} download>
                      {text('reader.download_original')}
                    </a>
                  </p>
                )}
              </>
            )
          ) : shown ? (
            <Retry.Provider
              value={
                // a document's images are never fetched (ADR-083 point 3): no retry for them
                viewing || resource.type === 'document'
                  ? null
                  : { busy: images === 'busy', tried: images === 'tried', retry: () => void retryImages() }
              }
            >
              <Highlights.Provider value={{ byBlock: paint, open: setEditing, under: toolbar }}>
                <Blocks blocks={shown.content.blocks} />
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
      {content && (
        <aside className="aside">
          <Notes
            notes={notes}
            version={version}
            painted={shownNotes}
            onGo={go}
            onEdit={setEditing}
            onDelete={(note) => void remove(note)}
            placing={placing}
            onPlace={(note) => setPlacing((now) => (now === note ? null : note))}
            onViewVersion={(to) => void viewVersion(to)}
          />
          <Versions versions={versions} shown={shown?.id ?? version} onView={(to) => void viewVersion(to)} />
        </aside>
      )}
      {open && (
        <NoteDialog
          key={open.id}
          title={text('reader.annotation.edit_title')}
          quote={open.anchor.quote}
          note={open.anchor.note}
          color={open.anchor.color}
          required={false}
          busy={saving === 'busy'}
          failed={saving === 'failed'}
          onSave={(written, color) => void save(open, written, color)}
          onClose={() => {
            setEditing(null);
            setSaving('idle');
          }}
        />
      )}
      {adding && (
        <NoteDialog
          title={text('reader.annotation.add_title')}
          quote={adding.quote}
          note=""
          color="yellow"
          required
          busy={saving === 'busy'}
          failed={saving === 'failed'}
          onSave={(written, color) => void addNote(adding, written, color)}
          onClose={() => {
            setAdding(null);
            setSaving('idle');
          }}
        />
      )}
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
