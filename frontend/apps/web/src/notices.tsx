import { createContext, type ReactNode, useCallback, useContext, useMemo, useRef, useState } from 'react';
import { Toast, Toasts } from './ui/Toast.tsx';

// How long a notice stays: long enough to read two lines (docs/14 §3: say what happened, then get out of the way).
const SHOWN_FOR_MS = 6000;

interface Notice {
  id: number;
  text: string;
  tone: 'plain' | 'warn' | 'danger';
}
type Notify = (text: string, tone?: Notice['tone']) => void;

const NoticesContext = createContext<Notify | null>(null);

/** Toasts above the status bar for what just happened (a password changed, a preference not saved). */
export function NoticesProvider({ children }: { children: ReactNode }) {
  const [notices, setNotices] = useState<Notice[]>([]);
  const next = useRef(0);
  const notify = useCallback<Notify>((text, tone = 'plain') => {
    const id = (next.current += 1);
    setNotices((shown) => [...shown, { id, text, tone }]);
    setTimeout(() => setNotices((shown) => shown.filter((notice) => notice.id !== id)), SHOWN_FOR_MS);
  }, []);
  const value = useMemo(() => notify, [notify]);
  return (
    <NoticesContext.Provider value={value}>
      {children}
      <Toasts>
        {notices.map(({ id, text, tone }) => (
          <Toast key={id} tone={tone}>
            {text}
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
