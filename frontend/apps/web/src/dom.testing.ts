// A DOM for component tests: import this before anything that imports react-dom, which looks for one when it loads.
import { JSDOM, VirtualConsole } from 'jsdom';

/** What jsdom could not do (a reload or another navigation among them), in the order it was asked. */
export const unsupported: string[] = [];
const virtualConsole = new VirtualConsole();
virtualConsole.on('jsdomError', (error) => unsupported.push(error.message));

export const dom = new JSDOM('<!doctype html><html><head><title></title></head><body></body></html>', {
  url: 'https://testserver/',
  pretendToBeVisual: true,
  virtualConsole,
});
const globals: Record<string, unknown> = {
  window: dom.window,
  document: dom.window.document,
  navigator: dom.window.navigator,
  Element: dom.window.Element,
  HTMLElement: dom.window.HTMLElement,
  Node: dom.window.Node,
  Event: dom.window.Event,
  MouseEvent: dom.window.MouseEvent,
  MutationObserver: dom.window.MutationObserver,
  getComputedStyle: dom.window.getComputedStyle.bind(dom.window),
  requestAnimationFrame: dom.window.requestAnimationFrame.bind(dom.window),
  cancelAnimationFrame: dom.window.cancelAnimationFrame.bind(dom.window),
  IS_REACT_ACT_ENVIRONMENT: true,
};
for (const [name, value] of Object.entries(globals)) {
  Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
}

/**
 * Whether a request is the read of the appearance a session starts with (Root, ADR-080). The tests of pages that do not
 * read the preferences themselves answer it with nothing saved, and leave it out of the requests they count.
 */
export const appearanceRead = (url: string, init?: RequestInit) =>
  url.endsWith('/settings/preferences') && (init?.method ?? 'GET') === 'GET';
