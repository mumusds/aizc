// The theme follows the system unless chosen (docs/39 §2): <html data-theme="dark|light"> forces one
// (design/tokens.css). Choosing it is kept for this page only; the appearance preference is T023's.

/** Switches to the other theme from the one showing now. */
export function switchTheme() {
  const root = document.documentElement;
  const showing =
    root.dataset.theme ?? (window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  root.dataset.theme = showing === 'dark' ? 'light' : 'dark';
}
