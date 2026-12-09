// A content version's blocks as the reader shows them (T008, ADR-074; docs/10 §7): the AST only, through a fixed set of
// components, never HTML of its own. Marks nest as their ranges do; one that crosses another's boundary is left out (its
// text kept), as the Markdown export does (ADR-072).
import { createContext, type ReactNode, useContext, useState } from 'react';
import { type Painted, pieces } from './annotations.ts';
import { useText } from './I18nProvider.tsx';
import { Button } from './ui/Button.tsx';
import { Dialog } from './ui/Dialog.tsx';

export interface Mark {
  type: string;
  start: number;
  end: number;
  href?: unknown;
  notation?: unknown;
}

export interface Block {
  id: string;
  type: string;
  text: string;
  attrs: Record<string, unknown>;
  children: Block[];
}

const SCHEMES = /^(https?:|mailto:)/i; // the links followed (the export's too); any other is its text alone
export const ASSET = (artifact: string) => `/api/v1/assets/${encodeURIComponent(artifact)}`;

/**
 * The user's retry of the images not fetched (ADR-071, ADR-075): under way, or ended (an image still missing then says
 * so).
 */
export interface ImagesRetry {
  busy: boolean;
  tried: boolean;
  retry: () => void;
}
/** Where the text is an item's, the reader gives the retry; elsewhere there is none, and no button. */
export const Retry = createContext<ImagesRetry | null>(null);

/**
 * The highlights the reader paints (T027, ADR-079 points 2, 4): by block id, the stretches of its text, what a click on
 * one opens, and what is shown under a block (the toolbar of a selection in it). Elsewhere (search snippets, the
 * answer's citations) there are none.
 */
export interface Highlighting {
  byBlock: ReadonlyMap<string, readonly Painted[]>;
  open: (id: string) => void;
  under?: { block: string; shown: ReactNode } | null;
}
export const Highlights = createContext<Highlighting | null>(null);
type Paint = { list: readonly Painted[]; open: (id: string) => void } | null;

/** Whether an image can be fetched again (ADR-071): missing, with its address (the images job's own test). */
export const retryable = (block: Block) =>
  block.type === 'image' && block.attrs.image_state === 'missing' && typeof block.attrs.src === 'string';

const marksOf = (value: unknown, length: number): Mark[] =>
  (Array.isArray(value) ? value : [])
    .filter(
      (mark): mark is Mark =>
        typeof mark === 'object' &&
        mark !== null &&
        Number.isInteger(mark.start) &&
        Number.isInteger(mark.end) &&
        mark.start >= 0 &&
        mark.start < mark.end &&
        mark.end <= length,
    )
    .sort((a, b) => a.start - b.start || b.end - a.end);

/** Text with its line breaks kept. */
function lines(text: string, key: string): ReactNode[] {
  return text.split('\n').flatMap((line, n) => (n === 0 ? [line] : [<br key={`${key}-${n}`} />, line]));
}

/**
 * text[from, to) with its line breaks kept, a highlight's pieces in `<mark>`: a highlight that crosses a mark's edge is
 * painted in pieces, one on each side, all of it the same annotation's.
 */
function leaves(text: string, from: number, to: number, paint: Paint): ReactNode[] {
  if (paint === null) return lines(text.slice(from, to), `t${from}`);
  return pieces(from, to, paint.list).flatMap(([start, end, over]) => {
    const shown = lines(text.slice(start, end), `t${start}`);
    if (over === null) return shown;
    return (
      <mark
        key={`h${start}`}
        className={`hl hl--${over.color}${over.noted ? ' hl--noted' : ''}`}
        data-annotation={over.id}
        onClick={() => {
          if (document.getSelection()?.isCollapsed !== false) paint.open(over.id); // a drag over it selects, no more
        }}
      >
        {shown}
      </mark>
    );
  });
}

/** text[lo, hi) with the marks within it, each nested in the one before it that holds it. */
function marked(text: string, lo: number, hi: number, marks: Mark[], linked: boolean, paint: Paint): ReactNode[] {
  const out: ReactNode[] = [];
  let pos = lo;
  let rest = marks;
  while (rest.length > 0) {
    const [mark, ...others] = rest as [Mark, ...Mark[]];
    const inside = others.filter((other) => other.start < mark.end && other.end <= mark.end);
    rest = others.filter((other) => other.start >= mark.end);
    out.push(...leaves(text, pos, mark.start, paint));
    out.push(span(mark, text, inside, linked, paint));
    pos = mark.end;
  }
  out.push(...leaves(text, pos, hi, paint));
  return out;
}

function span(mark: Mark, text: string, inner: Mark[], linked: boolean, paint: Paint): ReactNode {
  const key = `m${mark.start}-${mark.end}-${mark.type}`;
  if (mark.type === 'code') return <code key={key}>{leaves(text, mark.start, mark.end, paint)}</code>;
  const href = mark.type === 'link' && !linked && typeof mark.href === 'string' && SCHEMES.test(mark.href);
  const shown = marked(text, mark.start, mark.end, inner, linked || href, paint);
  if (href)
    return (
      <a key={key} href={mark.href as string} target="_blank" rel="noopener noreferrer">
        {shown}
      </a>
    );
  if (mark.type === 'del') return <del key={key}>{shown}</del>;
  if (mark.type === 'sup') return <sup key={key}>{shown}</sup>;
  if (mark.type === 'sub') return <sub key={key}>{shown}</sub>;
  if (mark.type === 'math')
    return (
      <span key={key} className="math">
        {shown}
      </span>
    );
  return <span key={key}>{shown}</span>;
}

export function Inline({ text, marks, paint = null }: { text: string; marks?: unknown; paint?: Paint }) {
  return <>{marked(text, 0, text.length, marksOf(marks, text.length), false, paint)}</>;
}

/** The highlights of a block, from the reader's (none elsewhere). */
const paintOf = (highlights: Highlighting | null, id: string): Paint => {
  const list = highlights?.byBlock.get(id);
  return highlights && list ? { list, open: highlights.open } : null;
};

/** Each block, in order: a list's items, a heading's anchor (`h-` and its id) for the contents. */
export function Blocks({ blocks }: { blocks: Block[] }) {
  return (
    <>
      {blocks
        .filter((block) => block.attrs.excluded !== true)
        .map((block) => (
          <One key={block.id} block={block} />
        ))}
    </>
  );
}

function One({ block }: { block: Block }) {
  const text = useText();
  const shown = <Shown block={block} />;
  if (block.attrs.folded !== true) return shown;
  return (
    <details className="folded">
      <summary>{text('reader.folded')}</summary>
      {shown}
    </details>
  );
}

/** What is shown under a block (the toolbar of a selection in it), if anything. */
const underOf = (highlights: Highlighting | null, id: string) =>
  highlights?.under?.block === id ? <div className="under">{highlights.under.shown}</div> : null;

function Shown({ block }: { block: Block }) {
  const under = underOf(useContext(Highlights), block.id);
  return (
    <>
      <Drawn block={block} />
      {under}
    </>
  );
}

/**
 * A block as the reader draws it. The element that holds an anchored block's text, and nothing else, is marked with
 * its id (data-block): where a selection is (selected.ts).
 */
function Drawn({ block }: { block: Block }) {
  const { type, attrs } = block;
  const highlights = useContext(Highlights);
  const paint = paintOf(highlights, block.id);
  const inline = <Inline text={block.text} marks={attrs.marks} paint={paint} />;
  const children = block.children.length > 0 && <Blocks blocks={block.children} />;
  switch (type) {
    case 'heading': {
      const level = Math.min(Math.max(Number(attrs.level) || 1, 1), 5) + 1; // the title is the page's h1
      const Tag = `h${level}` as 'h2';
      return (
        <Tag id={`h-${block.id}`} data-block={block.id}>
          {inline}
        </Tag>
      );
    }
    case 'list': {
      const items = block.children.filter((item) => item.attrs.excluded !== true);
      const each = items.map((item) => (
        <li key={item.id}>
          {item.type === 'list_item' ? (
            <>
              <span data-block={item.id}>
                <Inline text={item.text} marks={item.attrs.marks} paint={paintOf(highlights, item.id)} />
              </span>
              {underOf(highlights, item.id)}
              <Blocks blocks={item.children} />
            </>
          ) : (
            <One block={item} />
          )}
        </li>
      ));
      const start = Number.isInteger(attrs.start) ? (attrs.start as number) : undefined;
      return attrs.ordered === true ? <ol start={start}>{each}</ol> : <ul>{each}</ul>;
    }
    case 'quote':
      return (
        <blockquote>
          {block.text.trim() !== '' && <p>{inline}</p>}
          {children}
        </blockquote>
      );
    case 'code':
      return (
        <Code
          code={typeof attrs.raw_code === 'string' ? attrs.raw_code : block.text}
          language={attrs.language}
          paint={paint}
          id={block.id}
        />
      );
    case 'math': {
      const shown = leaves(block.text, 0, block.text.length, paint);
      return attrs.notation === 'tex' ? (
        <pre className="math math--block" data-block={block.id}>
          {shown}
        </pre>
      ) : (
        <p className="math math--block" data-block={block.id}>
          {shown}
        </p>
      );
    }
    case 'table':
      return <Table attrs={attrs} text={block.text} />;
    case 'image':
      return <Figure attrs={attrs} fetchable={retryable(block)} />;
    case 'divider':
      return <hr />;
    case 'footnote':
      return (
        <div className="prose__footnote">
          <p data-block={block.id}>{inline}</p>
          {children}
        </div>
      );
    default: // a paragraph, a list item out of its list
      return (
        <>
          {block.text.trim() !== '' && <p data-block={block.id}>{inline}</p>}
          {children}
        </>
      );
  }
}

/** docs/36 §5: monospaced, indentation kept, scrolled across rather than wrapped, copied as written. */
function Code({ code, language, paint, id }: { code: string; language: unknown; paint: Paint; id: string }) {
  const text = useText();
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
    } catch {
      setCopied(false); // not copied (no permission): the button stays as it was
    }
  };
  return (
    <div className="code">
      <div className="code__head">
        <span className="mono">
          {typeof language === 'string' && language !== '' ? language : text('reader.code.unknown')}
        </span>
        <Button small variant="ghost" onClick={() => void copy()} onBlur={() => setCopied(false)}>
          {text(copied ? 'reader.copied' : 'reader.copy')}
        </Button>
      </div>
      <pre tabIndex={0}>
        <code data-block={id}>{paint === null ? code : leaves(code, 0, code.length, paint)}</code>
      </pre>
    </div>
  );
}

interface Cell {
  text?: unknown;
  header?: unknown;
  colspan?: unknown;
  rowspan?: unknown;
  marks?: unknown;
}

/** docs/14 §5: a table too wide scrolls across in its own box, never the page. */
function Table({ attrs, text }: { attrs: Record<string, unknown>; text: string }) {
  const say = useText();
  const rows = Array.isArray(attrs.cells) ? (attrs.cells as unknown[]) : [];
  if (rows.length === 0 || !rows.every(Array.isArray)) return <p>{lines(text, 'table')}</p>;
  const span = (value: unknown) => (Number.isInteger(value) && (value as number) > 1 ? (value as number) : undefined);
  const caption = typeof attrs.caption === 'string' && attrs.caption !== '' ? attrs.caption : null;
  return (
    // A box that scrolls is reached by the keyboard too, named by the table's caption (docs/14 §5, §9).
    <div className="table-wrap" tabIndex={0} role="region" aria-label={caption ?? say('reader.table')}>
      <table>
        {caption !== null && <caption>{caption}</caption>}
        <tbody>
          {(rows as Cell[][]).map((row, r) => (
            // rows and cells have no ids of their own: their places are the table's
            <tr key={r}>
              {row.map((cell, c) => {
                const content = typeof cell.text === 'string' ? cell.text : '';
                const Tag = cell.header === true ? 'th' : 'td';
                return (
                  <Tag key={c} colSpan={span(cell.colspan)} rowSpan={span(cell.rowspan)}>
                    <Inline text={content} marks={cell.marks} />
                  </Tag>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * An archived image from its original (getAsset), opened large in a dialog; one not archived is a placeholder, never
 * loaded from elsewhere, with the retry where it has its address (docs/14 §5, ADR-075).
 */
function Figure({ attrs, fetchable }: { attrs: Record<string, unknown>; fetchable: boolean }) {
  const text = useText();
  const retry = useContext(Retry);
  const [large, setLarge] = useState(false);
  if (attrs.image_state === 'excluded') return null;
  const alt = typeof attrs.alt === 'string' ? attrs.alt : '';
  const caption = typeof attrs.caption === 'string' && attrs.caption !== '' ? attrs.caption : null;
  const name = alt || caption || text('reader.image');
  const archived = attrs.image_state === 'archived' && typeof attrs.artifact_id === 'string';
  const src = archived ? ASSET(attrs.artifact_id as string) : '';
  return (
    <figure className="figure">
      {archived ? (
        <button
          type="button"
          className="figure__open"
          aria-label={text('reader.image_open', { name })}
          onClick={() => setLarge(true)}
        >
          <img src={src} alt={alt} loading="lazy" />
        </button>
      ) : (
        <div className="figure__missing">
          <span>{text('reader.image_missing')}</span>
          {alt !== '' && <small>{alt}</small>}
          {fetchable && retry && (
            <>
              {retry.tried && <small role="status">{text('reader.image_still_missing')}</small>}
              <Button small disabled={retry.busy} onClick={retry.retry}>
                {text(retry.busy ? 'reader.image_retrying' : 'error.retry')}
              </Button>
            </>
          )}
        </div>
      )}
      {caption && <figcaption>{caption}</figcaption>}
      {large && (
        <Dialog wide title={name} onClose={() => setLarge(false)}>
          <img className="figure__large" src={src} alt={alt} />
          {caption && <p className="figure__caption">{caption}</p>}
        </Dialog>
      )}
    </figure>
  );
}
