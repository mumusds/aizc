import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { api, ApiFailure, rememberCsrfToken } from './api.ts';
import { useLocale } from './I18nProvider.tsx';
import type { Locale } from './i18n.ts';

/** The signed-in user, as currentUser and login return it (contracts/openapi.yaml, User); the fields used here. */
export interface User {
  username: string;
  csrf_token: string;
  locale: Locale;
}

export type Session =
  | { state: 'checking' }
  | { state: 'unreachable' } // the server could not say who is signed in: nothing is decided until it can
  | { state: 'out'; ended: boolean } // ended: the server ended the session, rather than the user signing out
  | { state: 'in'; user: User };

interface SessionApi {
  session: Session;
  /** Asks the server again who is signed in (after it could not be reached). */
  check: () => void;
  signIn: (username: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  /**
   * Call when a request came back 401 while signed in: the session is gone, so the sign-in page comes back. Given the
   * session the request was sent in (`current()` then), only that one ends: a late answer to a request of an earlier
   * session (signed out and in again meanwhile) ends nothing.
   */
  ended: (from?: number) => void;
  /** Which session this is: a number that changes whenever one starts or ends. */
  current: () => number;
  /** This session's saving of the interface language (LanguageSwitcher): one at a time, the latest choice last. */
  localeSaves: () => LocaleSaves;
}

/** The interface language as the user's preference (users.locale): what the server has, what the user chose last. */
export interface LocaleSaves {
  queue: Promise<void>;
  confirmed: Locale;
  wanted: Locale;
}

const SessionContext = createContext<SessionApi | null>(null);

/**
 * Who is signed in, from the session cookie (currentUser on start). Signing in takes the user's interface language
 * (users.locale, docs/37 §1); the CSRF token goes with every write.
 */
export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session>({ state: 'checking' });
  const { setLocale } = useLocale();
  const epoch = useRef(0);
  const saves = useRef<LocaleSaves>({ queue: Promise.resolve(), confirmed: 'zh-CN', wanted: 'zh-CN' });
  const current = useCallback(() => epoch.current, []);
  const localeSaves = useCallback(() => saves.current, []);
  const start = useCallback(
    (user: User) => {
      epoch.current += 1;
      saves.current = { queue: Promise.resolve(), confirmed: user.locale, wanted: user.locale };
      rememberCsrfToken(user.csrf_token);
      setLocale(user.locale);
      setSession({ state: 'in', user });
    },
    [setLocale],
  );
  const [asked, setAsked] = useState(0);
  useEffect(() => {
    let current = true;
    api<User>('GET', '/auth/me').then(
      (user) => current && start(user),
      (failure: unknown) => {
        if (!current) return;
        // Only the server saying "not signed in" signs out; a server that cannot answer decides nothing.
        if (failure instanceof ApiFailure && failure.status === 401) setSession({ state: 'out', ended: false });
        else setSession({ state: 'unreachable' });
      },
    );
    return () => {
      current = false;
    };
  }, [start, asked]);
  const value = useMemo<SessionApi>(
    () => ({
      session,
      check: () => {
        setSession({ state: 'checking' });
        setAsked((n) => n + 1);
      },
      signIn: async (username, password) => start(await api<User>('POST', '/auth/login', { username, password })),
      signOut: async () => {
        try {
          await api('POST', '/auth/logout');
        } catch (failure) {
          if (!(failure instanceof ApiFailure && failure.status === 401)) throw failure; // already gone: signed out
        }
        epoch.current += 1;
        rememberCsrfToken('');
        setSession({ state: 'out', ended: false });
      },
      ended: (from) => {
        if (from !== undefined && from !== epoch.current) return;
        epoch.current += 1;
        rememberCsrfToken('');
        setSession({ state: 'out', ended: true });
      },
      current,
      localeSaves,
    }),
    [session, start, current, localeSaves],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionApi {
  const value = useContext(SessionContext);
  if (!value) throw new Error('useSession needs a SessionProvider');
  return value;
}

/** The API as a signed-in page calls it: a 401 means the server ended the session, so the sign-in page comes back. */
export function useApi(): typeof api {
  const { ended, current } = useSession();
  return useCallback(
    async <T,>(method: 'GET' | 'POST' | 'PUT', path: string, body?: unknown): Promise<T> => {
      const from = current(); // the session the request goes in: a 401 ends that one only
      try {
        return await api<T>(method, path, body);
      } catch (failure) {
        if (failure instanceof ApiFailure && failure.status === 401) ended(from);
        throw failure;
      }
    },
    [ended, current],
  ) as typeof api;
}
