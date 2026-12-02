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
  | { state: 'in'; user: User; since: number }; // since: the session's number (a new one is a new page: key it)

interface SessionApi {
  session: Session;
  /** Asks the server again who is signed in (after it could not be reached). */
  check: () => void;
  signIn: (username: string, password: string) => Promise<void>;
  /** Signs this device out; false when the session changed while it was on its way (then nothing is done). */
  signOut: () => Promise<boolean>;
  /**
   * Call when a request came back 401 while signed in: the session is gone, so the sign-in page comes back. Given the
   * session the request was sent in (`current()` then), only that one ends: a late answer to a request of an earlier
   * session (signed out and in again meanwhile) ends nothing. True when it did end the session.
   */
  ended: (from?: number) => boolean;
  /** Which session this is: a number that changes whenever one starts or ends. */
  current: () => number;
  /** Asks the server who is signed in after a write was refused for its CSRF token, if the session is still `from`. */
  recheck: (from: number) => Promise<void>;
  /** This session's saving of the interface language (LanguageSwitcher): one at a time, the latest choice last. */
  localeSaves: () => LocaleSaves;
}

/**
 * The interface language as the user's preference (users.locale): the saves waiting their turn, what the server has,
 * and the number of the latest choice (each choice takes the next).
 */
export interface LocaleSaves {
  queue: Promise<void>;
  confirmed: Locale;
  latest: number;
}

const SessionContext = createContext<SessionApi | null>(null);

/**
 * Sign-ins and sign-outs go one at a time across this site's tabs (the Web Locks API): a sign-out's answer clears the
 * session cookie, so no sign-in, in this tab or another, may be answered before it. Where the browser has no Web
 * Locks, one at a time in this page.
 */
let inPage: Promise<unknown> = Promise.resolve();
function oneAtATime<T>(work: () => Promise<T>): Promise<T> {
  if (typeof navigator !== 'undefined' && 'locks' in navigator)
    return navigator.locks.request('techvault-session', work);
  const next = inPage.then(work, work);
  inPage = next.catch(() => undefined);
  return next;
}

/**
 * How long each request of a sign-in or sign-out may hold the others back. Then it is given up: it fails as
 * unreachable, or as incomplete when the answer's status had come (api.ts).
 */
export const AUTH_TURN_MS = 20_000;

/** A request of a sign-in or sign-out, given up after AUTH_TURN_MS so that one that hangs does not hold every tab back. */
async function inTurn<T>(method: 'GET' | 'POST', path: string, body?: unknown): Promise<T> {
  const giveUp = new AbortController();
  const timer = setTimeout(() => giveUp.abort(), AUTH_TURN_MS);
  try {
    return await api<T>(method, path, body, giveUp.signal);
  } finally {
    clearTimeout(timer);
  }
}

/** The server said yes (a 2xx status, its cookies applied), but the answer's body never came whole. */
const answeredYes = (failure: unknown) =>
  failure instanceof ApiFailure && failure.status >= 200 && failure.status < 300;

/** A 401 that ended the session the request was sent in (useApi): not a late answer to an earlier session. */
export class SessionEnded extends ApiFailure {}

/** A write refused because its CSRF token is not the session cookie's (403 csrf_failed, docs/07 §9.1). */
const refusedToken = (failure: unknown) =>
  failure instanceof ApiFailure && failure.status === 403 && failure.code === 'csrf_failed';

/**
 * Who is signed in, from the session cookie (currentUser on start). Signing in takes the user's interface language
 * (users.locale, docs/37 §1); the CSRF token goes with every write.
 */
export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session>({ state: 'checking' });
  const { setLocale } = useLocale();
  const epoch = useRef(0);
  const saves = useRef<LocaleSaves>({ queue: Promise.resolve(), confirmed: 'zh-CN', latest: 0 });
  const current = useCallback(() => epoch.current, []);
  const localeSaves = useCallback(() => saves.current, []);
  const start = useCallback(
    (user: User) => {
      epoch.current += 1;
      saves.current = { queue: Promise.resolve(), confirmed: user.locale, latest: 0 };
      rememberCsrfToken(user.csrf_token);
      setLocale(user.locale);
      setSession({ state: 'in', user, since: epoch.current });
    },
    [setLocale],
  );
  // A write refused for its CSRF token (csrf_failed): the cookie is another session's (signed out and in again in
  // another tab), so this page asks the server who is signed in and takes that session, its token included. The write
  // itself is not sent again: the user does it again, seeing whose account it is.
  const recheck = useCallback(
    async (from: number) => {
      try {
        const user = await api<User>('GET', '/auth/me');
        if (epoch.current === from) start(user);
      } catch (failure) {
        if (epoch.current !== from || !(failure instanceof ApiFailure && failure.status === 401)) return;
        epoch.current += 1;
        rememberCsrfToken('');
        setSession({ state: 'out', ended: true });
      }
    },
    [start],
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
      signIn: async (username, password) => {
        // After any sign-out still on its way, in any tab (its answer clears the cookie this sets), and in one turn
        // with taking the session: no other tab signs in or out between the answer and the page taking it, so the
        // answer is the browser's session.
        await oneAtATime(async () => {
          let user: User;
          try {
            user = await inTurn<User>('POST', '/auth/login', { username, password });
          } catch (failure) {
            if (!answeredYes(failure)) throw failure;
            // Signed in (the cookie is set) but the answer's body never came: the server says who is signed in.
            try {
              user = await inTurn<User>('GET', '/auth/me');
            } catch (asking) {
              if (asking instanceof ApiFailure && asking.status === 401) throw asking; // not signed in after all
              // It cannot say: nothing is decided, and the page offers to ask again (Unreachable).
              setSession({ state: 'unreachable' });
              return;
            }
          }
          start(user);
        });
      },
      signOut: async () => {
        const from = epoch.current;
        let sent = false;
        try {
          await oneAtATime(async () => {
            // Its turn may come after the session changed (another account came in meanwhile): that one's is not
            // this sign-out's to end, so nothing is sent.
            if (epoch.current !== from) return;
            sent = true;
            await inTurn('POST', '/auth/logout');
          });
        } catch (failure) {
          if (epoch.current !== from) return false;
          if (refusedToken(failure)) void recheck(from);
          // Already gone (401), or signed out though the answer's body never came (the cookie is cleared): signed out.
          if (!(failure instanceof ApiFailure && failure.status === 401) && !answeredYes(failure)) throw failure;
        }
        // The session changed while this waited or was on its way: this sign-out is not that one's.
        if (!sent || epoch.current !== from) return false;
        epoch.current += 1;
        rememberCsrfToken('');
        setSession({ state: 'out', ended: false });
        return true;
      },
      ended: (from) => {
        if (from !== undefined && from !== epoch.current) return false;
        epoch.current += 1;
        rememberCsrfToken('');
        setSession({ state: 'out', ended: true });
        return true;
      },
      current,
      recheck,
      localeSaves,
    }),
    [session, start, current, recheck, localeSaves],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionApi {
  const value = useContext(SessionContext);
  if (!value) throw new Error('useSession needs a SessionProvider');
  return value;
}

/**
 * The API as a signed-in page calls it: a 401 means the server ended the session, so the sign-in page comes back; a
 * write refused for its CSRF token means the cookie is another session's, so the page asks who is signed in.
 */
/** A signed-in page's request: method, path and body (no signal: these requests are not given up). */
export type Call = <T>(method: 'GET' | 'POST' | 'PUT', path: string, body?: unknown) => Promise<T>;

export function useApi(): Call {
  const { ended, current, recheck } = useSession();
  return useCallback(
    async <T,>(method: 'GET' | 'POST' | 'PUT', path: string, body?: unknown): Promise<T> => {
      const from = current(); // the session the request goes in: a 401 ends that one only
      try {
        return await api<T>(method, path, body);
      } catch (failure) {
        if (failure instanceof ApiFailure && failure.status === 401 && ended(from)) {
          throw new SessionEnded(failure.status, failure.code);
        }
        if (refusedToken(failure)) void recheck(from);
        throw failure;
      }
    },
    [ended, current, recheck],
  );
}
