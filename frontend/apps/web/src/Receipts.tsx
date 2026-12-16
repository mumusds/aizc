// The receipts under the command bar (docs/31 §5, w03-receipts, ADR-037): one row for each item of a save, its type
// mark, its title and its state, and once stored (saved, or merged into one already there) the user's tags it has
// (ADR-044: the #tags written in the input among them); one row for a save that has no items yet (sending, or not
// saved), titled by the first line of what was typed. The latest save first. A save that ended with items it did not
// make shows its one remedy (ADR-040) on the first of them: its job's retry, or its draft put back into the bar. An
// item whose page was not to be had says so, with its own remedies (ADR-053): its link kept as it is, or its page
// fetched again; kept, it shows saved and done.
import type { ReactNode } from 'react';
import { useText } from './I18nProvider.tsx';
import {
  blocked,
  type IngestionItem,
  RECEIPTS_KEPT,
  type Receipt,
  type Receipts as ReceiptsApi,
  unsettled,
} from './ingest.ts';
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
  const saved = text(snippet ? 'receipt.saved_snippet' : 'receipt.saved_processing');
  // kept as its link on this receipt: so from then on, whatever later reads say of it (fetched again elsewhere)
  if (receipt.linkOnly.includes(item.id)) return { sub: text('receipt.saved'), pill: text('receipt.done'), tone: 'ok' };
  if (blocked(item)) {
    return { sub: text('receipt.fetch_blocked'), pill: text('state.processing.needs_action'), tone: 'warn' };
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

function rowsOf(receipt: Receipt, api: ReceiptsApi, text: Text, barEmpty: boolean): ReactNode[] {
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
        return receipt.status.items.map((item) => {
          const mark = markFor(item.resource_type, item.resource_subtype);
          const { sub, pill, tone } = stateOf(item, receipt, text);
          // an item whose page was not to be had: its link kept as it is, or its page fetched again (ADR-053)
          const keep = api.linkKeepable(receipt, item) && (
            <button type="button" className="linkish" onClick={() => api.keepLink(receipt.id, item.id)}>
              {text('error.fetch.keep_link')}
            </button>
          );
          const again = api.refreshable(receipt, item) && (
            <button type="button" className="linkish" onClick={() => api.refresh(receipt.id, item.id)}>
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
              meta={
                <>
                  <Pill tone={tone}>{pill}</Pill>
                  {item === first && remedy}
                  {keep}
                  {again}
                </>
              }
            />
          );
        });
      }
  }
}

/**
 * At most as many rows as the prototype keeps (twelve), the latest first: the rows that wait for the user before the
 * others, so none of them is hidden behind settled ones; one handled makes room for the next. A receipt not settled
 * (its draft or its outcome) waits; of a saved one, the items it did not make (ADR-040): before its draft is put back
 * and saved anew, they are to be seen, however long the list. Once its draft is back, they wait no more. Of a save with
 * more items than rows, those whose pages were not to be had are among its rows before those it made (ADR-053).
 */
function shownRows(all: { rows: ReactNode[]; receipt: Receipt }[]): ReactNode[] {
  const rows = all.flatMap(({ rows, receipt }, latest) =>
    rows.map((row, at) => {
      const item = receipt.phase === 'saved' ? receipt.status?.items[at] : undefined; // its rows are its items, in order
      return {
        row,
        latest,
        waits: unsettled(receipt) && (receipt.phase !== 'saved' || item?.status === 'failed'),
        // an item whose page was not to be had, its remedies on it (ADR-053)
        asks: item !== undefined && blocked(item) && !receipt.linkOnly.includes(item.id),
      };
    }),
  );
  const waiting = rows.filter((r) => r.waits).slice(0, RECEIPTS_KEPT);
  const room = RECEIPTS_KEPT - waiting.length;
  // the latest save's rows first; within a save, its items whose pages were not to be had before those it made (shown
  // in their places): a later save's rows still push them out (ADR-053 point 5)
  const settled = rows
    .filter((r) => !r.waits)
    .sort((a, b) => a.latest - b.latest || Number(b.asks) - Number(a.asks))
    .slice(0, room);
  return rows.filter((r) => waiting.includes(r) || settled.includes(r)).map(({ row }) => row);
}

export function ReceiptList({ api, barEmpty }: { api: ReceiptsApi; barEmpty: boolean }) {
  const text = useText();
  if (api.receipts.length === 0) return null;
  return (
    <section className="receipts" aria-label={text('receipt.title')}>
      <div className="section-title">
        <span>{text('receipt.title')}</span>
        <button type="button" className="linkish" onClick={api.clear}>
          {text('receipt.clear')}
        </button>
      </div>
      <RowList>
        {shownRows(api.receipts.map((receipt) => ({ rows: rowsOf(receipt, api, text, barEmpty), receipt })))}
      </RowList>
    </section>
  );
}
