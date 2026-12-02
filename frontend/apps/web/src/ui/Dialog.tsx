import { type KeyboardEvent, type MouseEvent, type ReactNode, useEffect, useId, useRef } from 'react';
import { createPortal } from 'react-dom';
import { useText } from '../I18nProvider.tsx';
import { Button } from './Button.tsx';
import { classes, composing } from './classes.ts';

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** The controls Tab reaches inside `box`, in order: hidden ones (or inside something hidden or inert) are left out. */
const reachable = (box: HTMLElement) =>
  [...box.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((item) => !item.closest('[hidden], [inert]'));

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
  useEffect(() => {
    const before = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const shade = box.current?.parentElement;
    const outside = [...document.body.children].filter((child) => child !== shade && !child.hasAttribute('inert'));
    for (const element of outside) element.setAttribute('inert', '');
    const body = box.current?.querySelector<HTMLElement>('.dialog__body');
    const start = (body && reachable(body)[0]) ?? (box.current && reachable(box.current)[0]) ?? box.current;
    start?.focus();
    return () => {
      for (const element of outside) element.removeAttribute('inert');
      before?.focus();
    };
  }, []);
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
  // Only a primary click that starts and ends on the shade itself closes: not a right button, not a drag from inside.
  const onShade = (event: MouseEvent<HTMLDivElement>) => event.button === 0 && event.target === event.currentTarget;
  return createPortal(
    <div
      className="shade"
      onMouseDown={(event) => {
        pressedOnShade.current = onShade(event);
      }}
      onClick={(event) => {
        if (pressedOnShade.current && onShade(event)) onClose();
        pressedOnShade.current = false;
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
