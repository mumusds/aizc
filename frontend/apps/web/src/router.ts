// The page shown follows the address: /login, / (home), /settings. Moving between pages changes the address without
// loading the page again; the browser's back and forward buttons work.
import { type MouseEvent, useSyncExternalStore } from 'react';

const MOVED = 'tv:navigate';
const subscribe = (changed: () => void) => {
  window.addEventListener('popstate', changed);
  window.addEventListener(MOVED, changed);
  return () => {
    window.removeEventListener('popstate', changed);
    window.removeEventListener(MOVED, changed);
  };
};

/** Moves to `path`, which may carry a query (/links?q=…); the address as it is already, and nothing happens. */
export function navigate(path: string, { replace = false } = {}) {
  if (window.location.pathname + window.location.search === path) return;
  if (replace) window.history.replaceState(null, '', path);
  else window.history.pushState(null, '', path);
  window.dispatchEvent(new Event(MOVED));
}

export const usePath = () => useSyncExternalStore(subscribe, () => window.location.pathname);
/** The address's query (?q=…), as written; "" when it has none. */
export const useQuery = () => useSyncExternalStore(subscribe, () => window.location.search);

/**
 * A link of the app's own followed in the page (navigate), unless the browser is asked to take it elsewhere: another
 * button, or a modifier (a new tab or window, a download).
 */
export function follow(event: MouseEvent<HTMLAnchorElement>, path: string) {
  if (event.defaultPrevented || event.button !== 0) return;
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  navigate(path);
}

/** An item's page, its reader (T008). */
export const itemPath = (resource: string) => `/item/${resource}`;
