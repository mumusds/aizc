// A batch of links (T003, ADR-082): a save that may make more than batch_preview_threshold items is previewed first
// (previewIngestion), and shown when it would; its limits said in the user's words.
import enums from '../../../../contracts/enums.json' with { type: 'json' };
import { ApiFailure, api } from './api.ts';
import type { IngestionItem, Sent } from './ingest.ts';

export const PREVIEW_OVER = enums.limits.batch_preview_threshold; // a save of more items than this is previewed
export const BATCH_MAX = enums.limits.batch_max_items;
export const BODY_MAX_BYTES = enums.limits.request_text_max_bytes; // the request body, counted in UTF-8 bytes
export const PREVIEW_WAIT_MS = 30_000; // a preview with no answer by then has failed

// Where a link may begin, as the save splits a text into links (app.links.START: http:// or https:// in any case,
// git@host:). Every link the save makes begins at one of them, so there are never fewer of them than links.
const STARTS = /[Hh][Tt][Tt][Pp][Ss]?:\/\/|\bgit@[A-Za-z0-9.-]+:/g;

/** How many places in the text a link may begin at. */
export const linkStarts = (text: string): number => text.match(STARTS)?.length ?? 0;

/** Whether the request body is over what the API takes (docs/09 §5): it is not sent. */
export const overBody = (sent: Sent): boolean => new TextEncoder().encode(JSON.stringify(sent)).length > BODY_MAX_BYTES;

/** The contract's IngestionPreviewItem. */
export interface PreviewItem {
  status: 'new' | 'existing' | 'repeated';
  resource_id: string | null;
  resource_type: IngestionItem['resource_type'];
  resource_subtype: IngestionItem['resource_subtype'];
  title: string | null;
}

/** What a preview came to: its items; or refused for too many links, or for anything else; or no answer. */
export type Previewed =
  { kind: 'items'; items: PreviewItem[] } | { kind: 'too_many' } | { kind: 'refused' } | { kind: 'failed' };

/** previewIngestion with what the save would send. */
export async function preview(sent: Sent, signal: AbortSignal): Promise<Previewed> {
  try {
    const { items } = await api<{ items: PreviewItem[] }>('POST', '/ingestions/preview', sent, signal, {}, 200);
    return { kind: 'items', items };
  } catch (failure) {
    if (!(failure instanceof ApiFailure) || failure.status === 0 || failure.status >= 500) return { kind: 'failed' };
    if (failure.limit === 'batch_max_items') return { kind: 'too_many' };
    return failure.status === 413 || failure.status === 422 ? { kind: 'refused' } : { kind: 'failed' };
  }
}

/** How many items of each status. */
export function counted(items: PreviewItem[]): Record<PreviewItem['status'], number> {
  const counts = { new: 0, existing: 0, repeated: 0 };
  for (const item of items) counts[item.status] += 1;
  return counts;
}

/** A size as the prototype writes one (design/core.js bytes): kilobytes rounded up, megabytes and gigabytes to 0.1. */
export const bytes = (n: number): string =>
  n >= 1073741824
    ? `${(n / 1073741824).toFixed(1)} GB`
    : n >= 1048576
      ? `${(n / 1048576).toFixed(1)} MB`
      : `${Math.ceil(n / 1024)} KB`;
