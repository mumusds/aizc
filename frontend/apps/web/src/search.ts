// The command bar's keyword searches (docs/31 §4, T037): POST /search in keyword mode, the minimal search of M1. One
// search is current at a time: a newer one, or clearing, drops the answer of any older one, and live search waits for
// the text to rest (live_search_debounce_ms) before it asks.
import { useCallback, useEffect, useRef, useState } from 'react';
import enums from '../../../../contracts/enums.json' with { type: 'json' };
import { useApi } from './session.tsx';

export const LIVE_SEARCH_DEBOUNCE_MS = enums.limits.live_search_debounce_ms;

/** The fields of the contract's SearchHit the results show. */
export interface Hit {
  resource_id: string;
  resource_type: 'project' | 'article' | 'website' | 'document' | 'note' | 'image' | 'secret';
  resource_subtype: 'memo' | 'snippet' | 'bookmark' | 'video' | null;
  title: string;
  snippet: string;
  is_encrypted: boolean;
}

export type Scope = 'all' | 'urls';

export interface Found {
  query: string;
  scope: Scope;
  results: Hit[];
}

export interface KeywordSearch {
  found: Found | null; // the answer of the current search; null before one comes, or after clearing
  failed: { query: string; scope: Scope } | null; // the current search, when it got no answer
  run: (query: string, scope: Scope) => void; // now (Enter)
  later: (query: string) => void; // once the text has rested (live search)
  clear: () => void; // nothing pending, nothing shown
}

export function useKeywordSearch(): KeywordSearch {
  const call = useApi();
  const [found, setFound] = useState<Found | null>(null);
  const [failed, setFailed] = useState<{ query: string; scope: Scope } | null>(null);
  const turn = useRef(0); // the current search; an answer from an older turn is dropped
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const drop = useCallback(() => {
    clearTimeout(timer.current);
    turn.current += 1;
  }, []);
  const run = useCallback(
    (query: string, scope: Scope) => {
      drop();
      const mine = turn.current;
      call<{ results: Hit[] }>('POST', '/search', { query, mode: 'keyword', scope }).then(
        (body) => {
          if (turn.current !== mine) return;
          setFound({ query, scope, results: body.results });
          setFailed(null);
        },
        () => {
          // A failure shows no stale results, and says so; the session handles a 401.
          if (turn.current !== mine) return;
          setFound(null);
          setFailed({ query, scope });
        },
      );
    },
    [call, drop],
  );
  const later = useCallback(
    (query: string) => {
      drop();
      timer.current = setTimeout(() => run(query, 'all'), LIVE_SEARCH_DEBOUNCE_MS);
    },
    [drop, run],
  );
  const clear = useCallback(() => {
    drop();
    setFound(null);
    setFailed(null);
  }, [drop]);
  useEffect(() => drop, [drop]); // leaving the page: no request after it, no answer taken
  return { found, failed, run, later, clear };
}
