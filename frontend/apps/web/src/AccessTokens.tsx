import { type FormEvent, useEffect, useRef, useState } from 'react';
import { ApiFailure } from './api.ts';
import { useLocale, useText } from './I18nProvider.tsx';
import type { MessageKey } from './i18n.ts';
import { useNotify } from './notices.tsx';
import { SessionEnded, useApi } from './session.tsx';
import { Button } from './ui/Button.tsx';
import { Dialog } from './ui/Dialog.tsx';
import { Field } from './ui/Field.tsx';
import { Pill } from './ui/Pill.tsx';

/** TokenRequest's scopes (contracts/openapi.yaml), in its order, shown as written (ADR-039: not translated). */
const SCOPES = [
  'ingest:write',
  'resource:read',
  'resource:write',
  'resource:delete',
  'search:read',
  'jobs:read',
  'export:write',
  'settings:admin',
  'vault:read',
  'vault:write',
  'reminder:read',
  'reminder:write',
  'import:write',
  'usage:read',
] as const;
const FIRST_CHECKED = new Set<string>(['ingest:write', 'search:read', 'resource:read']); // as the prototype
const VALID_FOR: [number, MessageKey][] = [
  [30, 'settings.tokens.days_30'],
  [90, 'settings.tokens.days_90'],
  [365, 'settings.tokens.days_365'],
];
const DAY_MS = 86_400_000;
const NAME_MAX = 100; // TokenRequest.name's maxLength
const TICK_MS = 15_000; // how often "expired" and "how long ago" are worked out again while the section is open
const CREATE_WAIT_MS = 30_000; // a creation with no whole answer by then, its body included, is given up (unknown)

interface Token {
  id: string;
  name: string;
  scopes: string[];
  expires_at: string;
  revoked: boolean;
}
interface Device {
  id: string;
  current: boolean;
  client: string;
  last_seen_at: string;
}

/** How long ago, in the interface language, in the largest whole unit (ADR-039: no copy key of its own). */
function ago(locale: string, at: string, now: number): string {
  const seconds = Math.round((Date.parse(at) - now) / 1000);
  const words = new Intl.RelativeTimeFormat(locale, { numeric: 'auto' });
  if (Math.abs(seconds) < 60) return words.format(seconds, 'second');
  if (Math.abs(seconds) < 3600) return words.format(Math.trunc(seconds / 60), 'minute');
  if (Math.abs(seconds) < 86_400) return words.format(Math.trunc(seconds / 3600), 'hour');
  return words.format(Math.trunc(seconds / 86_400), 'day');
}

/** The server said yes (a 2xx status), but the answer's body never came whole: what was asked has been done. */
const answeredYes = (failure: unknown) =>
  failure instanceof ApiFailure && failure.status >= 200 && failure.status < 300;

/**
 * A listing as listTokens gives it, with what this page did while it was on its way: tokens made since (kept, after the
 * listing's) and revocations (a revoked token stays revoked). Neither is undone by an older listing.
 */
function merged(items: Token[], list: Token[] | null): Token[] {
  const seen = new Map((list ?? []).map((each) => [each.id, each]));
  const listed = items.map((each) => (seen.get(each.id)?.revoked ? { ...each, revoked: true } : each));
  const ids = new Set(items.map((each) => each.id));
  return [...listed, ...(list ?? []).filter((each) => !ids.has(each.id))];
}

/** The time now, worked out again every TICK_MS and as soon as the page is shown again. */
function useNow(): number {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const tick = () => setNow(Date.now());
    const timer = setInterval(tick, TICK_MS);
    const shown = () => {
      if (document.visibilityState === 'visible') tick();
    };
    document.addEventListener('visibilitychange', shown);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', shown);
    };
  }, []);
  return now;
}

/**
 * Settings → Access tokens (w18-settings, T015): the account's tokens for the browser extension, the command-line tool
 * and MCP (listTokens, createToken, revokeToken), and its signed-in devices (listSessions, revokeSession). A token's
 * secret is shown once, when it is made; a revoked or expired one stays listed, as listTokens gives it.
 */
export function AccessTokens() {
  const text = useText();
  const { locale } = useLocale();
  const call = useApi();
  const notify = useNotify();
  const [tokens, setTokens] = useState<Token[] | null>(null);
  const [devices, setDevices] = useState<Device[] | null>(null);
  const [creating, setCreating] = useState(false);
  const [secret, setSecret] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<Token | null>(null);
  const [busy, setBusy] = useState<string | null>(null); // the row whose revocation or sign-out is on its way
  const now = useNow();

  // A failure the sign-in page does not already answer: the server could not be reached or could not do it.
  const failed = (failure: unknown) => {
    if (!(failure instanceof SessionEnded)) notify('auth.unavailable', 'warn');
  };

  const shown = useRef(new AbortController()); // one per opening of the section, aborted when it closes
  const read = <T,>(path: string, keep: (items: T[]) => void) => {
    const { signal } = shown.current;
    return call<{ items: T[] }>('GET', path, undefined, { signal }).then(
      (answer) => keep(answer.items),
      (failure: unknown) => {
        if (!signal.aborted) failed(failure);
      },
    );
  };
  const readTokens = () => read<Token>('/tokens', (items) => setTokens((list) => merged(items, list)));
  const readDevices = () => read<Device>('/auth/sessions', setDevices);

  useEffect(() => {
    const opened = new AbortController();
    shown.current = opened;
    void readTokens();
    void readDevices();
    return () => opened.abort();
  }, []); // read when the section opens

  // A yes whose body never came is a yes. A 404 says the list is out of date (already gone): it is read again.
  const revoke = async (token: Token) => {
    setRevoking(null);
    setBusy(token.id);
    try {
      await call('DELETE', `/tokens/${token.id}`).catch((failure: unknown) => {
        if (!answeredYes(failure)) throw failure;
      });
      setTokens((list) => list?.map((each) => (each.id === token.id ? { ...each, revoked: true } : each)) ?? list);
    } catch (failure) {
      failed(failure);
      if (failure instanceof ApiFailure && failure.status === 404) void readTokens();
    } finally {
      setBusy(null);
    }
  };

  const signOut = async (device: Device) => {
    setBusy(device.id);
    try {
      await call('DELETE', `/auth/sessions/${device.id}`).catch((failure: unknown) => {
        if (!answeredYes(failure)) throw failure;
      });
      setDevices((list) => list?.filter((each) => each.id !== device.id) ?? list);
      notify('settings.devices.signed_out');
    } catch (failure) {
      failed(failure);
      if (failure instanceof ApiFailure && failure.status === 404) void readDevices();
    } finally {
      setBusy(null);
    }
  };

  const date = new Intl.DateTimeFormat(locale, { dateStyle: 'medium' });
  // Expired by this device's clock, which may run ahead of the server's: it can still be revoked.
  const state = (token: Token) =>
    token.revoked ? (
      <Pill>{text('settings.tokens.revoked')}</Pill>
    ) : (
      <span className="inline">
        {Date.parse(token.expires_at) <= now && <Pill tone="warn">{text('settings.tokens.expired')}</Pill>}
        <Button small variant="danger" disabled={busy === token.id} onClick={() => setRevoking(token)}>
          {text('settings.tokens.revoke')}
        </Button>
      </span>
    );

  return (
    <div className="stack">
      <section className="panel">
        <div className="panel__bar">
          <h2>{text('settings.section.tokens')}</h2>
          <Button small onClick={() => setCreating(true)}>
            {text('settings.tokens.create')}
          </Button>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>{text('settings.tokens.name')}</th>
                <th>{text('settings.tokens.scopes')}</th>
                <th>{text('settings.tokens.expires')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {tokens?.length === 0 && (
                <tr>
                  <td colSpan={4} className="muted">
                    {text('settings.tokens.none')}
                  </td>
                </tr>
              )}
              {tokens?.map((token) => (
                <tr key={token.id}>
                  <td>{token.name}</td>
                  <td>
                    <span className="inline">
                      {token.scopes.map((scope) => (
                        <span key={scope} className="tag scope">
                          {scope}
                        </span>
                      ))}
                    </span>
                  </td>
                  <td>{date.format(Date.parse(token.expires_at))}</td>
                  <td className="table__end">{state(token)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="panel__foot">{text('settings.tokens.note')}</p>
      </section>
      <section className="panel">
        <div className="panel__bar">
          <h2>{text('settings.devices.title')}</h2>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>{text('settings.devices.device')}</th>
                <th>{text('settings.devices.last_used')}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {devices?.map((device) => (
                <tr key={device.id}>
                  <td>
                    <span className="inline">
                      {device.client}
                      {device.current && <Pill tone="ok">{text('settings.devices.current')}</Pill>}
                    </span>
                  </td>
                  <td>{ago(locale, device.last_seen_at, now)}</td>
                  <td className="table__end">
                    {!device.current && (
                      <Button small disabled={busy === device.id} onClick={() => void signOut(device)}>
                        {text('settings.devices.sign_out')}
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {creating && (
        <CreateToken
          onClose={() => setCreating(false)}
          onCreated={(made, token) => {
            setCreating(false);
            setTokens((list) => [...(list ?? []).filter((each) => each.id !== made.id), made]);
            setSecret(token);
          }}
          onUnsure={(made) => {
            // A token may have been made whose secret never came: the listing shows it, to be revoked.
            if (made) {
              setCreating(false);
              notify('auth.unavailable', 'warn');
            }
            void readTokens();
          }}
        />
      )}
      {secret !== null && (
        // Closes this secret only: a copy that ends after it was closed must not close the next one.
        <ShownOnce secret={secret} onClose={() => setSecret((shown) => (shown === secret ? null : shown))} />
      )}
      {revoking && (
        <Dialog
          title={text('settings.tokens.revoke_title')}
          onClose={() => setRevoking(null)}
          actions={
            <>
              <Button onClick={() => setRevoking(null)}>{text('common.cancel')}</Button>
              <Button variant="danger" onClick={() => void revoke(revoking)}>
                {text('settings.tokens.revoke')}
              </Button>
            </>
          }
        >
          <p>{text('settings.tokens.revoke_note')}</p>
        </Dialog>
      )}
    </div>
  );
}

type Problem = 'name' | 'scope' | 'form';

/**
 * createToken, as the prototype's dialog: a name, the scopes (three checked at first), how long it is valid. An answer
 * that was a yes but whose body never came (`made`), or no answer at all (within CREATE_WAIT_MS), may have made a
 * token: `onUnsure` has the listing read again; after a yes the form closes, so the same token is not asked for twice.
 */
function CreateToken({
  onClose,
  onCreated,
  onUnsure,
}: {
  onClose: () => void;
  onCreated: (made: Token, token: string) => void;
  onUnsure: (made: boolean) => void;
}) {
  const text = useText();
  const call = useApi();
  const [name, setName] = useState('');
  const [scopes, setScopes] = useState(() => new Set(FIRST_CHECKED));
  const [days, setDays] = useState(90);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [busy, setBusy] = useState(false);
  const close = () => {
    if (!busy) onClose(); // sent: it stays until the answer says whether a token was made
  };
  const toggle = (scope: string, on: boolean) =>
    setScopes((chosen) => {
      const next = new Set(chosen);
      if (on) next.add(scope);
      else next.delete(scope);
      return next;
    });

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) return setProblem('name');
    if (scopes.size === 0) return setProblem('scope');
    setBusy(true);
    const wait = new AbortController();
    const timer = setTimeout(() => wait.abort(), CREATE_WAIT_MS);
    try {
      const made = await call<{ token: string; info: Token }>(
        'POST',
        '/tokens',
        {
          name: name.trim(),
          scopes: SCOPES.filter((scope) => scopes.has(scope)),
          expires_at: new Date(Date.now() + days * DAY_MS).toISOString(),
        },
        { status: 201, signal: wait.signal },
      );
      onCreated(made.info, made.token);
    } catch (failure) {
      setBusy(false);
      if (failure instanceof ApiFailure && failure.status === 401) return; // signed out: the sign-in page says so
      if (answeredYes(failure)) return onUnsure(true);
      if (failure instanceof ApiFailure && failure.status === 0) onUnsure(false);
      setProblem('form');
    } finally {
      clearTimeout(timer);
    }
  };

  return (
    <Dialog
      title={text('settings.tokens.dialog_title')}
      wide
      onClose={close}
      actions={
        <>
          <Button onClick={close} disabled={busy}>
            {text('common.cancel')}
          </Button>
          <Button type="submit" form="token-create" variant="primary" disabled={busy}>
            {text('settings.tokens.submit')}
          </Button>
        </>
      }
    >
      <form id="token-create" className="stack" onSubmit={submit} noValidate>
        <Field
          label={text('settings.tokens.name')}
          value={name}
          maxLength={NAME_MAX}
          readOnly={busy}
          error={problem === 'name' && text('settings.tokens.need_name')}
          onChange={(event) => setName(event.target.value)}
        />
        <fieldset
          className="field"
          disabled={busy}
          aria-describedby={problem === 'scope' ? 'token-scope-error' : undefined}
        >
          <legend>{text('settings.tokens.scopes')}</legend>
          <div className="checks">
            {SCOPES.map((scope) => (
              <label key={scope}>
                <input
                  type="checkbox"
                  checked={scopes.has(scope)}
                  onChange={(event) => toggle(scope, event.target.checked)}
                />
                <span className="scope">{scope}</span>
              </label>
            ))}
          </div>
          {problem === 'scope' && (
            <p id="token-scope-error" className="field__error">
              {text('settings.tokens.need_scope')}
            </p>
          )}
        </fieldset>
        <div className="field">
          <label htmlFor="token-days">{text('settings.tokens.valid_for')}</label>
          <select
            id="token-days"
            className="input"
            value={days}
            disabled={busy}
            onChange={(event) => setDays(Number(event.target.value))}
          >
            {VALID_FOR.map(([count, key]) => (
              <option key={count} value={count}>
                {text(key)}
              </option>
            ))}
          </select>
        </div>
        <p className="form__error" role="alert">
          {problem === 'form' && text('auth.unavailable')}
        </p>
      </form>
    </Dialog>
  );
}

/** The new token's secret, shown this once (TokenCreated.token): copied, or selected and copied by hand. */
function ShownOnce({ secret, onClose }: { secret: string; onClose: () => void }) {
  const text = useText();
  const [blocked, setBlocked] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(secret);
    } catch {
      // No clipboard here (an insecure origin, a refusal): the token stays in the dialog to be copied by hand, and the
      // dialog says so itself (outside it the page is inert while it is open).
      return setBlocked(true);
    }
    onClose();
  };
  return (
    <Dialog
      title={text('settings.tokens.created')}
      wide
      onClose={onClose}
      actions={
        <>
          <Button onClick={() => void copy()}>{text('settings.tokens.copy')}</Button>
          <Button variant="primary" onClick={onClose}>
            {text('settings.tokens.saved')}
          </Button>
        </>
      }
    >
      <p className="muted">{text('settings.tokens.shown_once')}</p>
      <code className="token">{secret}</code>
      <p className="form__error" role="alert">
        {blocked && text('common.clipboard_blocked')}
      </p>
    </Dialog>
  );
}
