import { createContext, type ReactNode, useCallback, useContext, useMemo, useRef, useState } from 'react';
import { useText } from './I18nProvider.tsx';
import type { MessageKey } from './i18n.ts';
import { Toast, Toasts } from './ui/Toast.tsx';

// How long a notice stays: long enough to read two lines (docs/14 §3: say what happened, then get out of the way).
const SHOWN_FOR_MS = 6000;

// A notice keeps its message key and the values of its placeholders, not its words: it is shown in the page's
// language, which may change while it shows.
type Values = Record<string, string | number>;
interface Notice {
  id: number;
  key: MessageKey;
  tone: 'plain' | 'warn' | 'danger';
  values?: Values;
}
type Notify = (key: MessageKey, tone?: Notice['tone'], values?: Values) => void;

const NoticesContext = createContext<Notify | null>(null);

/** Toasts above the status bar for what just happened (a password changed, a preference not saved). */
export function NoticesProvider({ children }: { children: ReactNode }) {
  const text = useText();
  const [notices, setNotices] = useState<Notice[]>([]);
  const next = useRef(0);
  const notify = useCallback<Notify>((key, tone = 'plain', values) => {
    const id = (next.current += 1);
    setNotices((shown) => [...shown, { id, key, tone, ...(values ? { values } : {}) }]);
    setTimeout(() => setNotices((shown) => shown.filter((notice) => notice.id !== id)), SHOWN_FOR_MS);
  }, []);
  const value = useMemo(() => notify, [notify]);
  return (
    <NoticesContext.Provider value={value}>
      {children}
      <Toasts>
        {notices.map(({ id, key, tone, values }) => (
          <Toast key={id} tone={tone}>
            {text(key, values)}
          </Toast>
        ))}
      </Toasts>
    </NoticesContext.Provider>
  );
}

export function useNotify(): Notify {
  const notify = useContext(NoticesContext);
  if (!notify) throw new Error('useNotify needs a NoticesProvider');
  return notify;
}
