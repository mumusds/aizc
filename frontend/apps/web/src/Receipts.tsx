// The receipts under the command bar (docs/31 §5, w03-receipts, ADR-037): one row for each item of a save, its type
// mark, its title and its state, and once stored (saved, or merged into one already there) the user's tags it has
// (ADR-044: the #tags written in the input among them); one row for a save that has no items yet (sending, or not
// saved), titled by the first line of what was typed. The latest save first. A save that ended with items it did not
// make shows its one remedy (ADR-040) on the first of them: its job's retry, or its draft put back into the bar. An
// item whose page was not to be had says so, with its own remedies (ADR-053): its link kept as it is, or its page
// fetched again; kept, it shows saved and done. A save of more items than a save shows unpreviewed (ADR-082 point 3)
// is one row with its counts and remedies, its items' rows under it when opened, then shown whole.
import { type ReactNode, useState } from 'react';
import { PREVIEW_OVER } from './batch.ts';
import { useText } from './I18nProvider.tsx';
import type { MessageKey } from './i18n.ts';
import {
  blocked,
  type IngestionItem,
  RECEIPTS_KEPT,
  type Receipt,
  type Receipts as ReceiptsApi,
  unsettled,
} from './ingest.ts';
import { itemPath } from './router.ts';
import { Pill, type PillTone } from './ui/Pill.tsx';
import { Row, RowList } from './ui/RowList.tsx';
import { Tag } from './ui/Tag.tsx';
import { markFor, TypeMark } from './ui/TypeMark.tsx';

type Text = ReturnType<typeof useText>;

/**
 * An item's detail and state (ADR-037): saved, then queued, being processed or done; or what else became of it. One
 * whose page was not to be had says so (ADR-053), or, its link kept as it is on this receipt, shows saved and done.
 */
function stateOf(
  item: IngestionItem,
  receipt: Receipt,
  text: Text,
): { sub: string | null; pill: string; tone: PillTone } {
  const snippet = item.resource_type === 'note' && item.resource_subtype === 'snippet';
  // a file's item says what became of its text (ADR-083 point 6): the first of its warnings that has a sentence
  const warned = item.warnings.find((code): code is keyof typeof FILE_WARNINGS => code in FILE_WARNINGS);
  const saved =
    warned !== undefined
      ? text(FILE_WARNINGS[warned])
      : text(snippet ? 'receipt.saved_snippet' : 'receipt.saved_processing');
  if (blocked(item)) {
    return receipt.linkOnly.includes(item.id)
      ? { sub: text('receipt.saved'), pill: text('receipt.done'), tone: 'ok' }
      : { sub: text('receipt.fetch_blocked'), pill: text('state.processing.needs_action'), tone: 'warn' };
  }
  switch (item.status) {
    case 'queued':
      return { sub: saved, pill: text('state.processing.queued'), tone: 'plain' };
    case 'processing':
      return { sub: saved, pill: text('state.processing.processing'), tone: 'info' };
    case 'succeeded':
      return { sub: saved, pill: text('receipt.done'), tone: 'ok' };
    case 'duplicate':
      return { sub: text('receipt.exists'), pill: text('receipt.merged'), tone: 'plain' };
    case 'needs_action':
      return { sub: saved, pill: text('state.processing.needs_action'), tone: 'warn' };
    case 'failed':
      return { sub: text('receipt.failed'), pill: text('state.processing.failed'), tone: 'danger' };
    case 'cancelled':
      return { sub: null, pill: text('receipt.cancelled'), tone: 'plain' };
  }
}

// The sentence of each warning a file's item may end with (ADR-083 points 3 and 6).
const FILE_WARNINGS = {
  PARTIAL_MEDIA: 'receipt.file.partial_media',
  CONTENT_REVIEW_REQUIRED: 'receipt.file.review',
  DOC_LEGACY: 'receipt.file.doc_legacy',
  PDF_ENCRYPTED: 'receipt.file.pdf_encrypted',
  PDF_NO_TEXT: 'receipt.file.pdf_no_text',
  FILE_UNREADABLE: 'receipt.file.unreadable',
} as const satisfies Record<string, MessageKey>;

// A batch's counts (ADR-082 point 3), in this order: each item by the state its row shows (a link kept as it is shows
// saved, ADR-053; queued and processing are in progress).
const TALLY = ['saved', 'existing', 'needs_action', 'failed', 'processing', 'cancelled'] as const;
type Tally = (typeof TALLY)[number];
function tallyOf(item: IngestionItem, receipt: Receipt): Tally {
  if (blocked(item) && receipt.linkOnly.includes(item.id)) return 'saved';
  switch (item.status) {
    case 'succeeded':
      return 'saved';
    case 'duplicate':
      return 'existing';
    case 'queued':
    case 'processing':
      return 'processing';
    default:
      return item.status;
  }
}

/** Whether a saved receipt is a batch's: more items than a save shows without a preview (ADR-082 point 3). */
const isBatch = (receipt: Receipt) => receipt.phase === 'saved' && (receipt.status?.items.length ?? 0) > PREVIEW_OVER;

function rowsOf(
  receipt: Receipt,
  api: ReceiptsApi,
  text: Text,
  barEmpty: boolean,
  open: boolean,
  toggle: () => void,
): ReactNode[] {
  const title = receipt.label; // worked out once, when it was saved
  const one = (sub: string | null, meta: ReactNode) => (
    <Row key={receipt.id} title={title} sub={sub ?? false} meta={meta} />
  );
  // A draft not back in the bar: put back once the bar is empty (ADR-037).
  const restore = api.restorable(receipt) && (
    <button type="button" className="linkish" disabled={!barEmpty} onClick={() => api.restore(receipt.id)}>
      {text('receipt.restore')}
    </button>
  );
  const notSaved = (sub: string) =>
    one(
      sub,
      <>
        <Pill tone="danger">{text('receipt.not_saved')}</Pill>
        {restore}
      </>,
    );
  switch (receipt.phase) {
    case 'sending':
      return [one(null, <Pill busy>{text('receipt.sending')}</Pill>)];
    case 'offline':
      return [notSaved(text('receipt.offline'))];
    case 'refused':
      return [notSaved(text('receipt.error'))];
    case 'unknown':
      return [
        one(
          text('receipt.unknown'),
          api.retryable(receipt) ? (
            <button type="button" className="linkish" onClick={() => api.retry(receipt.id)}>
              {text('error.retry')}
            </button>
          ) : (
            restore
          ),
        ),
      ];
    case 'saved':
      if (!receipt.status || receipt.status.items.length === 0) {
        return [one(text('receipt.saved_processing'), <Pill>{text('state.processing.queued')}</Pill>)];
      }
      {
        const remedy = api.jobRetryable(receipt) ? (
          <button type="button" className="linkish" onClick={() => api.retryJob(receipt.id)}>
            {text('error.retry')}
          </button>
        ) : (
          restore
        );
        const first = receipt.status.items.find((item) => item.status === 'failed');
        const batch = isBatch(receipt);
        const rows = receipt.status.items.map((item) => {
          const mark = markFor(item.resource_type, item.resource_subtype);
          const { sub, pill, tone } = stateOf(item, receipt, text);
          // an item whose page was not to be had: its link kept as it is, or its page fetched again (ADR-053)
          const keep = api.linkKeepable(receipt, item) && (
            <button type="button" className="linkish" onClick={() => api.keepLink(receipt.id, item.id)}>
              {text('error.fetch.keep_link')}
            </button>
          );
          const again = api.refreshable(receipt, item) && (
            <button type="button" className="linkish" onClick={() => void api.refresh(receipt.id, item.id)}>
              {text('error.retry')}
            </button>
          );
          const stored = item.status === 'succeeded' || item.status === 'duplicate';
          const tags =
            stored &&
            item.tags !== null &&
            item.tags.length > 0 &&
            item.tags.map((name) => (
              <Tag key={name} by="user">
                <span className="tag__name">{text('receipt.tag', { name })}</span>
              </Tag>
            ));
          return (
            <Row
              key={`${receipt.id}-${item.id}`}
              mark={mark && <TypeMark type={mark} />}
              title={item.title ?? title}
              sub={sub ?? false}
              foot={tags}
              href={
                stored && item.resource_id !== null && item.resource_type !== 'secret'
                  ? itemPath(item.resource_id)
                  : undefined
              }
              meta={
                <>
                  <Pill tone={tone}>{pill}</Pill>
                  {!batch && item === first && remedy}
                  {keep}
                  {again}
                </>
              }
            />
          );
        });
        if (!batch) return rows;
        // ADR-082 point 3: one row for the save, its counts, its remedies; its items' rows under it when opened
        const { items } = receipt.status;
        const counts = TALLY.map((tally) => ({
          tally,
          count: items.filter((item) => tallyOf(item, receipt) === tally).length,
        })).filter(({ count }) => count > 0);
        // fetched again one after another: not offered while any of its items is being fetched again
        const again = receipt.refreshing.length === 0 ? items.filter((item) => api.refreshable(receipt, item)) : [];
        const summary = (
          <Row
            key={`${receipt.id}-batch`}
            title={text('batch.summary', { count: items.length })}
            sub={
              <span className="batch__tally">
                {counts.map(({ tally, count }) => (
                  <span key={tally}>{text(`batch.count.${tally}`, { count })}</span>
                ))}
              </span>
            }
            meta={
              <>
                {first !== undefined && remedy}
                {again.length > 1 && (
                  <button type="button" className="linkish" onClick={() => void api.refreshAll(receipt.id)}>
                    {text('batch.retry_blocked', { count: again.length })}
                  </button>
                )}
                <button type="button" className="linkish" aria-expanded={open} onClick={toggle}>
                  {open ? text('batch.collapse') : text('batch.expand', { count: items.length })}
                </button>
              </>
            }
          />
        );
        return open ? [summary, ...rows] : [summary];
      }
  }
}

/**
 * At most as many rows as the prototype keeps (twelve), the latest first: the rows that wait for the user before the
 * others, so none of them is hidden behind settled ones; one handled makes room for the next. A receipt not settled
 * (its draft or its outcome) waits; of a saved one, the items it did not make (ADR-040): before its draft is put back
 * and saved anew, they are to be seen, however long the list. Once its draft is back, they wait no more.
 */
function shownRows(all: { rows: ReactNode[]; receipt: Receipt }[]): ReactNode[] {
  const rows = all.flatMap(({ rows, receipt }) =>
    isBatch(receipt)
      ? // a batch's rows are one (ADR-082 point 3): its summary, and its items' rows when opened, shown whole
        [
          {
            rows,
            waits: unsettled(receipt) && (receipt.status?.items.some((item) => item.status === 'failed') ?? false),
          },
        ]
      : rows.map((row, at) => ({
          rows: [row],
          // a saved receipt's rows are its items, in order
          waits: unsettled(receipt) && (receipt.phase !== 'saved' || receipt.status?.items[at]?.status === 'failed'),
        })),
  );
  const waiting = rows.filter((r) => r.waits).slice(0, RECEIPTS_KEPT);
  const room = RECEIPTS_KEPT - waiting.length;
  const settled = rows.filter((r) => !r.waits).slice(0, room);
  return rows.filter((r) => waiting.includes(r) || settled.includes(r)).flatMap((r) => r.rows);
}

export function ReceiptList({ api, barEmpty }: { api: ReceiptsApi; barEmpty: boolean }) {
  const text = useText();
  const [opened, setOpened] = useState<ReadonlySet<number>>(() => new Set()); // the batches shown whole
  if (api.receipts.length === 0) return null;
  const toggle = (id: number) =>
    setOpened((now) => {
      const next = new Set(now);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  return (
    <section className="receipts" aria-label={text('receipt.title')}>
      <div className="section-title">
        <span>{text('receipt.title')}</span>
        <button type="button" className="linkish" onClick={api.clear}>
          {text('receipt.clear')}
        </button>
      </div>
      <RowList>
        {shownRows(
          api.receipts.map((receipt) => ({
            rows: rowsOf(receipt, api, text, barEmpty, opened.has(receipt.id), () => toggle(receipt.id)),
            receipt,
          })),
        )}
      </RowList>
    </section>
  );
}
