import { type KeyboardEvent, type ReactNode, useEffect, useId, useRef } from 'react';
import { createPortal } from 'react-dom';
import { useText } from '../I18nProvider.tsx';
import { Button } from './Button.tsx';
import { classes } from './classes.ts';

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

interface Props {
  title: ReactNode;
  children: ReactNode;
  onClose: () => void;
  actions?: ReactNode; // the buttons; the one that acts says what it does (docs/14 §3). Without them, one OK closes it
  wide?: boolean;
}

/**
 * docs/39 §5 dialog: modal and named by its title, as the prototype's dialog() with its close button. Focus moves to
 * the first control of its body when it opens, stays inside while it is open (Tab and Shift+Tab wrap), and goes back
 * to where it was when it closes. Escape, the close button and a click on the shade behind it close it.
 */
export function Dialog({ title, children, onClose, actions, wide = false }: Props) {
  const text = useText();
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const before = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const start =
      box.current?.querySelector<HTMLElement>(`.dialog__body :is(${FOCUSABLE})`) ??
      box.current?.querySelector<HTMLElement>(FOCUSABLE) ??
      box.current;
    start?.focus();
    return () => before?.focus();
  }, []);
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.nativeEvent.isComposing) return;
    if (event.key === 'Escape') {
      event.stopPropagation();
      onClose();
      return;
    }
    if (event.key !== 'Tab' || !box.current) return;
    const items = [...box.current.querySelectorAll<HTMLElement>(FOCUSABLE)];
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
  return createPortal(
    <div className="shade" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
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
