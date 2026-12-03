// The command bar's saves (T001, docs/31 §5, ADR-037). Enter in save mode sends createIngestion with an Idempotency-Key
// of its own and the bar is free at once: each save is a receipt under it, its items followed by getIngestion until
// the ingestion ends. A save that got no 202 keeps its whole input:
// - not sent (the browser is offline) or refused (the server will not take this payload: 400, 413, 422): it was not
//   saved, and the input goes back into the bar, before anything typed since;
// - anything else (a server error, a connection lost after sending, no answer in time, then a retry that got none
//   either): unknown. The receipt keeps the input and retries it with the same key and payload, which replays the first
//   receipt if that try was written. Only in the session that sent it (another is another page) and within a day of
//   the first try, well inside the 30 days the idempotency record is kept (docs/07 §2).
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiFailure } from './api.ts';
import { useApi } from './session.tsx';

/** The contract's IngestionItem (getIngestion), every field. */
export interface IngestionItem {
  id: string;
  status: 'queued' | 'processing' | 'succeeded' | 'duplicate' | 'needs_action' | 'failed' | 'cancelled';
  resource_id: string | null;
  warnings: string[];
  resource_type: 'project' | 'article' | 'website' | 'document' | 'note' | 'image' | 'secret' | null;
  resource_subtype: 'memo' | 'snippet' | 'bookmark' | 'video' | null;
  title: string | null;
}

/** The contract's IngestionStatus. */
export interface IngestionStatus {
  id: string;
  status: 'accepted' | 'processing' | 'completed' | 'partial' | 'failed' | 'cancelled';
  items: IngestionItem[];
  total: number;
}

/** What a save sends: the contract's IngestionRequest, as the command bar fills it. */
export interface Sent {
  input_text: string;
  source_kind: 'manual';
  client: 'web';
  command?: string;
  hints?: Record<string, unknown>;
  options?: Record<string, unknown>;
}

export type Phase = 'sending' | 'saved' | 'offline' | 'refused' | 'unknown';

export interface Receipt {
  id: number; // the page's own number for it
  sent: Sent; // the whole input, sent as it is on every try
  key: string; // the Idempotency-Key, the same on every try
  first: number; // when it was first tried (Date.now())
  phase: Phase;
  unsure: boolean; // a try of it has had an unknown outcome: only a 202 or a refusal settles it now
  status: IngestionStatus | null; // getIngestion's latest answer, once saved
}

export const RECEIPTS_KEPT = 12; // the receipts the page shows, the latest first (as the prototype's)
export const RETRY_FOR_MS = 24 * 60 * 60 * 1000;
const REFUSED = new Set([400, 413, 422]); // the same payload is refused again: it was not, and will not be, written
const ENDED = new Set(['completed', 'partial', 'failed', 'cancelled']);
// getIngestion: at once, then each second for ten seconds, then every three, for ten minutes at most.
export const POLL_FIRST_MS = 1000;
export const POLL_LATER_MS = 3000;
export const POLL_FOR_MS = 10 * 60 * 1000;

const firstLine = (text: string) =>
  text
    .split(/\r\n|[\n\r]/)
    .find((line) => line.trim() !== '')
    ?.trim() ?? '';
export { firstLine };

/** A new Idempotency-Key: 32 hex digits, random, within the contract's length. */
function newKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

export interface Receipts {
  receipts: Receipt[];
  save: (sent: Sent) => void;
  retry: (id: number) => void;
  retryable: (receipt: Receipt) => boolean;
  clear: () => void;
}

/**
 * The receipts of this page. `putBack` gets an input that was not saved, to put back into the bar (before what is
 * there now, if anything).
 */
export function useReceipts(putBack: (text: string) => void): Receipts {
  const call = useApi();
  const [receipts, setReceipts] = useState<Receipt[]>([]);
  const next = useRef(0);
  const live = useRef(true); // the page is still here: answers after it went change nothing
  const timers = useRef(new Map<number, ReturnType<typeof setTimeout>>());
  const putBackRef = useRef(putBack);
  putBackRef.current = putBack;

  useEffect(() => {
    live.current = true;
    const pending = timers.current;
    return () => {
      live.current = false;
      for (const timer of pending.values()) clearTimeout(timer);
      pending.clear();
    };
  }, []);

  const update = useCallback((id: number, change: (r: Receipt) => Partial<Receipt>) => {
    if (!live.current) return;
    setReceipts((all) => all.map((r) => (r.id === id ? { ...r, ...change(r) } : r)));
  }, []);

  const follow = useCallback(
    (id: number, ingestion: string, since: number, wait: number) => {
      const timer = setTimeout(() => {
        timers.current.delete(id);
        if (!live.current) return;
        call<IngestionStatus>('GET', `/ingestions/${ingestion}`).then(
          (status) => {
            update(id, () => ({ status }));
            if (!ENDED.has(status.status)) again();
          },
          again, // no answer this time: the receipt shows what it last knew, and asks again
        );
      }, wait);
      timers.current.set(id, timer);
      const again = () => {
        const elapsed = Date.now() - since;
        if (live.current && elapsed < POLL_FOR_MS) {
          follow(id, ingestion, since, elapsed < 10 * POLL_FIRST_MS ? POLL_FIRST_MS : POLL_LATER_MS);
        }
      };
    },
    [call, update],
  );

  const send = useCallback(
    (receipt: Receipt) => {
      const { id, sent, key, unsure } = receipt;
      update(id, () => ({ phase: 'sending' }));
      if (!unsure && typeof navigator !== 'undefined' && navigator.onLine === false) {
        update(id, () => ({ phase: 'offline' }));
        putBackRef.current(sent.input_text);
        return;
      }
      call<{ ingestion_id: string }>('POST', '/ingestions', sent, { 'Idempotency-Key': key }).then(
        (answer) => {
          update(id, () => ({ phase: 'saved', unsure: false }));
          follow(id, answer.ingestion_id, Date.now(), 0);
        },
        (failure: unknown) => {
          if (!live.current) return;
          const status = failure instanceof ApiFailure ? failure.status : -1;
          const offline = status === 0 && !unsure && navigator.onLine === false; // not sent: nothing was written
          if (offline || REFUSED.has(status)) {
            update(id, () => ({ phase: offline ? 'offline' : 'refused', unsure: false }));
            putBackRef.current(sent.input_text);
          } else {
            update(id, () => ({ phase: 'unknown', unsure: true }));
          }
        },
      );
    },
    [call, update, follow],
  );

  const save = useCallback(
    (sent: Sent) => {
      next.current += 1;
      const receipt: Receipt = {
        id: next.current,
        sent,
        key: newKey(),
        first: Date.now(),
        phase: 'sending',
        unsure: false,
        status: null,
      };
      setReceipts((all) => [receipt, ...all].slice(0, RECEIPTS_KEPT));
      send(receipt);
    },
    [send],
  );

  const retryable = useCallback(
    (receipt: Receipt) => receipt.phase === 'unknown' && Date.now() - receipt.first < RETRY_FOR_MS,
    [],
  );
  const retry = useCallback(
    (id: number) => {
      const receipt = receipts.find((r) => r.id === id);
      if (receipt && retryable(receipt)) send(receipt);
    },
    [receipts, retryable, send],
  );
  const clear = useCallback(() => {
    for (const timer of timers.current.values()) clearTimeout(timer);
    timers.current.clear();
    setReceipts([]);
  }, []);

  return { receipts, save, retry, retryable, clear };
}
