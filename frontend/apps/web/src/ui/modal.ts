// The open dialogs of the document, bottom to top. Only the top one is live: every other child of <body>, the dialogs
// below it included, is inert, and so is anything added while a dialog is open. The stack remembers which elements it
// made inert itself, and when the last dialog closes it makes exactly those live again, wherever they are by then; an
// element that is inert for reasons of its own (before or after the first dialog opened) stays as it is.

interface Layer {
  shade: Element; // the dialog's outermost element
  back: HTMLElement | null; // where focus goes when it closes from the top
}

const open: Layer[] = [];
const madeInert = new Set<Element>();
let watcher: MutationObserver | null = null;

function settle() {
  const top = open[open.length - 1]?.shade;
  for (const child of document.body.children) {
    if (child === top) {
      if (madeInert.delete(child)) child.removeAttribute('inert');
    } else if (!child.hasAttribute('inert')) {
      child.setAttribute('inert', '');
      madeInert.add(child);
    }
  }
}

/** A dialog opens on top of the others; `back` is where focus was before it. */
export function openModal(shade: Element, back: HTMLElement | null) {
  if (open.length === 0) {
    // New children of <body>, and a child made live again while a dialog is open, go inert as well.
    watcher = new MutationObserver(settle);
    watcher.observe(document.body, { childList: true, subtree: true, attributeFilter: ['inert'] });
  }
  open.push({ shade, back });
  settle();
}

/**
 * A dialog closes, wherever it is in the stack. Returns where focus goes now: where it was before this dialog opened,
 * when this one was on top; nothing when it was below another (focus stays where the user is).
 */
export function closeModal(shade: Element): HTMLElement | null {
  const index = open.findIndex((layer) => layer.shade === shade);
  if (index < 0) return null;
  const [closed] = open.splice(index, 1);
  // A dialog above that would give focus back into this one gives it to where this one would have, so the button that
  // opened the bottom dialog is still where focus ends when the rest close.
  for (const layer of open.slice(index)) {
    if (layer.back && shade.contains(layer.back)) layer.back = closed?.back ?? null;
  }
  if (madeInert.delete(shade)) shade.removeAttribute('inert');
  if (open.length > 0) {
    settle();
  } else {
    watcher?.disconnect();
    watcher = null;
    for (const element of madeInert) element.removeAttribute('inert');
    madeInert.clear();
  }
  return index === open.length ? (closed?.back ?? null) : null;
}
