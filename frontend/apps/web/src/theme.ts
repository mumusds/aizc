// The theme follows the system unless chosen (docs/39 §2): <html data-theme="dark|light"> forces one
// (design/tokens.css). A choice is the appearance's (T023, ADR-080): kept on this device, and the server's once signed in.
import { choose } from './appearance.ts';

/** Switches to the other theme from the one showing now, and keeps it on this device (ADR-080 point 5). */
export function switchTheme() {
  const root = document.documentElement;
  const showing =
    root.dataset.theme ?? (window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  choose({ theme: showing === 'dark' ? 'light' : 'dark' });
}
