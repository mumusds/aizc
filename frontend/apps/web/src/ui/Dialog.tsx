import { type KeyboardEvent, type MouseEvent, type ReactNode, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useText } from '../I18nProvider.tsx';
import { Button } from './Button.tsx';
import { classes, composing } from './classes.ts';

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * The controls Tab reaches inside `box`, in order: not disabled (a disabled fieldset disables what it holds), not
 * hidden by an attribute or by CSS (checkVisibility, where the browser has it), not inside something inert.
 */
const reachable = (box: HTMLElement) =>
  [...box.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(
    (item) =>
      !item.matches(':disabled') &&
      !item.closest('[hidden], [inert]') &&
      (typeof item.checkVisibility !== 'function' || item.checkVisibility()),
  );

interface Props {
  title: ReactNode;
  children: ReactNode;
  onClose: () => void;
  actions?: ReactNode; // the buttons; the one that acts says what it does (docs/14 §3). Without them, one OK closes it
  wide?: boolean;
}

/**
 * docs/39 §5 dialog: modal and named by its title, as the prototype's dialog() with its close button. While it is open
 * the rest of the page is inert (nothing outside, a toast's undo included, can be clicked or focused). Focus moves to
 * the first control of its body, stays inside (Tab and Shift+Tab wrap), and goes back to where it was when it closes.
 * Escape (not while an input method composes), the close button and a full click on the shade close it.
 */
export function Dialog({ title, children, onClose, actions, wide = false }: Props) {
  const text = useText();
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  const pressedOnShade = useRef(false);
  const releasedOnShade = useRef(false);
  // Where focus was when the dialog opened: read as it first renders, before a control inside takes it (autoFocus).
  const [before] = useState(() => (document.activeElement instanceof HTMLElement ? document.activeElement : null));
  useEffect(() => {
    const shade = box.current?.parentElement;
    // Everything else on the page is inert while the dialog is open, what appears later too (a toast with an undo).
    const made: Element[] = [];
    const quiet = (element: Element) => {
      if (element === shade || element.hasAttribute('inert')) return;
      element.setAttribute('inert', '');
      made.push(element);
    };
    [...document.body.children].forEach(quiet);
    // A dialog opened from this one comes after it and is not quieted: it makes this one inert in turn.
    const watcher = new MutationObserver((changes) =>
      changes.forEach((change) =>
        change.addedNodes.forEach((node) => node instanceof Element && !node.matches('.shade') && quiet(node)),
      ),
    );
    watcher.observe(document.body, { childList: true });
    const body = box.current?.querySelector<HTMLElement>('.dialog__body');
    if (!box.current?.contains(document.activeElement)) {
      const start = (body && reachable(body)[0]) ?? (box.current && reachable(box.current)[0]) ?? box.current;
      start?.focus();
    }
    return () => {
      watcher.disconnect();
      for (const element of made) element.removeAttribute('inert');
      before?.focus();
    };
  }, [before]);
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (composing(event)) return;
    if (event.key === 'Escape') {
      event.stopPropagation();
      onClose();
      return;
    }
    if (event.key !== 'Tab' || !box.current) return;
    const items = reachable(box.current);
    const first = items[0];
    const last = items[items.length - 1];
    if (!first || !last) {
      event.preventDefault();
    } else if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };
  // Only a primary press and release both on the shade itself close it: not a right button, not a drag in either
  // direction (a click after a drag goes to the shade, the common ancestor, so where the release was is kept apart).
  const onShade = (event: MouseEvent<HTMLDivElement>) => event.button === 0 && event.target === event.currentTarget;
  return createPortal(
    <div
      className="shade"
      onMouseDown={(event) => {
        pressedOnShade.current = onShade(event);
      }}
      onMouseUp={(event) => {
        releasedOnShade.current = onShade(event);
      }}
      onClick={(event) => {
        if (pressedOnShade.current && releasedOnShade.current && onShade(event)) onClose();
        pressedOnShade.current = false;
        releasedOnShade.current = false;
      }}
    >
      <div
        ref={box}
        className={classes('dialog', wide && 'dialog--wide')}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        onKeyDown={onKeyDown}
      >
        <div className="dialog__head">
          <h2 id={titleId} className="dialog__title">
            {title}
          </h2>
          <Button variant="ghost" small aria-label={text('common.close')} onClick={onClose}>
            <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </Button>
        </div>
        <div className="dialog__body">{children}</div>
        <div className="dialog__actions">
          {actions ?? (
            <Button variant="primary" onClick={onClose}>
              {text('common.ok')}
            </Button>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
