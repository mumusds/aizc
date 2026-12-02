// The page shown follows the address: /login, / (home), /settings. Moving between pages changes the address without
// loading the page again; the browser's back and forward buttons work.
import { useSyncExternalStore } from 'react';

const MOVED = 'tv:navigate';
const subscribe = (changed: () => void) => {
  window.addEventListener('popstate', changed);
  window.addEventListener(MOVED, changed);
  return () => {
    window.removeEventListener('popstate', changed);
    window.removeEventListener(MOVED, changed);
  };
};

export function navigate(path: string, { replace = false } = {}) {
  if (window.location.pathname === path) return;
  if (replace) window.history.replaceState(null, '', path);
  else window.history.pushState(null, '', path);
  window.dispatchEvent(new Event(MOVED));
}

export const usePath = () => useSyncExternalStore(subscribe, () => window.location.pathname);
