// The open dialogs of the document, bottom to top. Only the top one is live: every other child of <body>, the dialogs
// below it included, is inert, and so is anything added while a dialog is open. When the last one closes, every
// element that was not inert before the first one opened is live again.

const open: Element[] = []; // the dialogs' outermost elements (their shades), in the order they opened
let wasInert = new Set<Element>();
let watcher: MutationObserver | null = null;

function settle() {
  const top = open[open.length - 1];
  for (const child of document.body.children) {
    if (child === top) child.removeAttribute('inert');
    else if (!wasInert.has(child)) child.setAttribute('inert', '');
  }
}

/** A dialog opens on top of the others. */
export function openModal(shade: Element) {
  if (open.length === 0) {
    wasInert = new Set([...document.body.children].filter((child) => child.hasAttribute('inert')));
    watcher = new MutationObserver(settle);
    watcher.observe(document.body, { childList: true });
  }
  open.push(shade);
  settle();
}

/** A dialog closes, wherever it is in the stack; true when it was the top one (focus then goes back where it was). */
export function closeModal(shade: Element): boolean {
  const wasTop = open[open.length - 1] === shade;
  open.splice(open.indexOf(shade), 1);
  if (open.length > 0) {
    settle();
    return wasTop;
  }
  watcher?.disconnect();
  watcher = null;
  for (const child of document.body.children) if (!wasInert.has(child)) child.removeAttribute('inert');
  return wasTop;
}
