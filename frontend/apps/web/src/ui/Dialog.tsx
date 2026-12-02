import { type KeyboardEvent, type MouseEvent, type ReactNode, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useText } from '../I18nProvider.tsx';
import { Button } from './Button.tsx';
import { classes, composing } from './classes.ts';
import { closeModal, isTop, openModal } from './modal.ts';

const FOCUSABLE = 'a[href], button, input:not([type="hidden"]), select, textarea, [tabindex]:not([tabindex="-1"])';

/**
 * The controls Tab reaches inside `box`: not disabled (a disabled fieldset disables what it holds), not taken out of
 * the Tab order (a negative tabindex), not hidden by an attribute or by CSS (display, visibility: checkVisibility,
 * where the browser has it), not inside something inert. In the order Tab visits them: a positive tabindex first,
 * smallest first (ties in document order), then the rest in document order.
 */
const reachable = (box: HTMLElement) => {
  const items = [...box.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(
    (item) =>
      !item.matches(':disabled') &&
      item.tabIndex >= 0 &&
      !item.closest('[hidden], [inert]') &&
      (typeof item.checkVisibility !== 'function' ||
        item.checkVisibility({ checkVisibilityCSS: true, visibilityProperty: true })),
  );
  return [
    ...items.filter((item) => item.tabIndex > 0).sort((a, b) => a.tabIndex - b.tabIndex),
    ...items.filter((item) => item.tabIndex === 0),
  ];
};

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
    if (!shade) return;
    // Everything else on the page is inert while the dialog is open (modal.ts), what appears later too.
    openModal(shade, before);
    if (!box.current?.contains(document.activeElement)) {
      // The first control that really takes focus: of the body, then of the dialog, then the dialog itself.
      const body = box.current?.querySelector<HTMLElement>('.dialog__body');
      const candidates = [...(body ? reachable(body) : []), ...(box.current ? reachable(box.current) : [])];
      for (const candidate of [...candidates, box.current]) {
        candidate?.focus();
        if (document.activeElement === candidate) break;
      }
    }
    return () => {
      // Focus goes back only from the top dialog (one closing below another leaves focus where the user is), to where
      // it was when this dialog opened, or, if that was inside a dialog already closed, to where that one's was.
      closeModal(shade)?.focus();
    };
  }, [before]);
  useEffect(() => {
    // Focus can fall out of the dialog to the page's <body>, when the control that had it goes (a "remove" button that
    // removes its own item). The keys then go to <body>, past the dialog's handler; the top dialog still takes them:
    // Escape closes it, Tab brings focus back in at the start (Shift+Tab at the end).
    const stray = (event: globalThis.KeyboardEvent) => {
      const shade = box.current?.parentElement;
      if (!box.current || !shade || !isTop(shade) || composing({ nativeEvent: event, keyCode: event.keyCode })) return;
      if (event.target instanceof Node && box.current.contains(event.target)) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
      } else if (event.key === 'Tab') {
        event.preventDefault();
        const items = reachable(box.current);
        (event.shiftKey ? items[items.length - 1] : items[0])?.focus();
        if (!box.current.contains(document.activeElement)) box.current.focus();
      }
    };
    document.addEventListener('keydown', stray);
    return () => document.removeEventListener('keydown', stray);
  }, [onClose]);
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    // A dialog opened from this one is rendered elsewhere in the page, but its keys still bubble up here through
    // React: only keys from this dialog's own elements are this dialog's to handle.
    if (!(event.target instanceof Node) || !box.current?.contains(event.target)) return;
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
