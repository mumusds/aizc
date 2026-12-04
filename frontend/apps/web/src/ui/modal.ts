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
// Closed dialogs' shades, and where focus went (or would have gone) when each closed. Focus noted inside a dialog that
// has closed since belongs where that dialog's went: a dialog closed below another, or one replaced by another in one
// update (the new one renders, and notes the focus, while the old one is still on the page). It is looked up when a
// dialog closes, so either order works.
const closedBack = new WeakMap<Element, HTMLElement | null>();

/** Where focus can go back to: `back` itself, or, while it sits in a closed dialog, where that dialog's focus went. */
function resolve(back: HTMLElement | null): HTMLElement | null {
  let target = back;
  // Each step goes to a focus noted before the dialog it was in opened, so the steps end; the bound only guards.
  for (let step = 0; target && step < 64; step += 1) {
    let shade: Element | null = target;
    while (shade && !closedBack.has(shade)) shade = shade.parentElement;
    if (!shade) return target;
    target = closedBack.get(shade) ?? null;
  }
  return target;
}

/** True while `shade` is the top dialog: the live one, which takes the keys. */
export const isTop = (shade: Element) => open[open.length - 1]?.shade === shade;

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
  closedBack.delete(shade); // open again (React's StrictMode opens, closes and opens each dialog as it first mounts)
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
  const back = resolve(closed?.back ?? null);
  closedBack.set(shade, back);
  if (madeInert.delete(shade)) shade.removeAttribute('inert');
  if (open.length > 0) {
    settle();
  } else {
    watcher?.disconnect();
    watcher = null;
    for (const element of madeInert) element.removeAttribute('inert');
    madeInert.clear();
  }
  return index === open.length ? back : null;
}
