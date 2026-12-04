import { type FormEvent, useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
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
const NAME_MAX = 100; // TokenRequest.name's maxLength, in code points (an emoji is one, not two as for maxlength)
const TICK_MS = 15_000; // how often "expired" and "how long ago" are worked out again while the section is open
const WAIT_MS = 30_000; // a request with no whole answer by then, its body included, is given up (as ingest's saves)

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

/**
 * Asks with a limit: a request with no whole answer within WAIT_MS, its body included, is given up. It then fails as
 * unreachable, or as incomplete when a yes had come (api.ts). `closed`, given, gives it up too (the section closed).
 */
async function waited<T>(ask: (signal: AbortSignal) => Promise<T>, closed?: AbortSignal): Promise<T> {
  const wait = new AbortController();
  const timer = setTimeout(() => wait.abort(), WAIT_MS);
  try {
    return await ask(closed ? AbortSignal.any([closed, wait.signal]) : wait.signal);
  } finally {
    clearTimeout(timer);
  }
}

/**
 * The section open now, to read a list again for an answer that came after the section that asked had closed (the page
 * moved away while it was on its way): the listing the open one read may be from before it.
 */
let openSection: { tokens: () => void; devices: () => void } | null = null;

/** The server said yes (a 2xx status), but the answer's body never came whole: what was asked has been done. */
const answeredYes = (failure: unknown) =>
  failure instanceof ApiFailure && failure.status >= 200 && failure.status < 300;

/**
 * A listing as listTokens gives it, with what this page did while it was on its way (`recent`): tokens made since
 * (kept, after the listing's) and revocations (a revoked token stays revoked), which it may not show yet. Anything
 * else the page had is the listing's to say: an older row it lacks is gone.
 */
function merged(items: Token[], list: Token[] | null, recent: (id: string) => boolean): Token[] {
  const seen = new Map((list ?? []).map((each) => [each.id, each]));
  const listed = items.map((each) =>
    recent(each.id) && seen.get(each.id)?.revoked ? { ...each, revoked: true } : each,
  );
  const ids = new Set(items.map((each) => each.id));
  return [...listed, ...(list ?? []).filter((each) => !ids.has(each.id) && recent(each.id))];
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
  const [busy, setBusy] = useState<ReadonlySet<string>>(new Set()); // rows whose revocation or sign-out is on its way
  const start = (row: string) => setBusy((rows) => new Set(rows).add(row));
  const end = (row: string) =>
    setBusy((rows) => {
      const left = new Set(rows);
      left.delete(row);
      return left;
    });
  const now = useNow();

  // A failure the sign-in page does not already answer: the server could not be reached or could not do it.
  const failed = (failure: unknown) => {
    if (!(failure instanceof SessionEnded)) notify('auth.unavailable', 'warn');
  };

  const shown = useRef(new AbortController()); // one per opening of the section, aborted when it closes
  const alive = useRef(false); // the section is open: an answer may still change what it shows
  // Bumped when the page is hidden (left, maybe kept in the back-forward cache): an answer to a request sent before
  // is not shown, only has its list read again; the account may have changed by the time the page comes back.
  const opening = useRef(0);
  const gone = useRef(new Set<string>()); // devices signed out from here: an older listing does not bring them back
  const asked = useRef({ tokens: 0, devices: 0 }); // the latest listing asked for: an earlier one answered later is old
  // Token id → the latest token listing asked for when this page made or revoked it: a listing asked for before then
  // may not show it yet.
  const touched = useRef(new Map<string, number>());
  const touch = (id: string) => touched.current.set(id, asked.current.tokens);
  const read = <T,>(list: 'tokens' | 'devices', path: string, keep: (items: T[], mine: number) => void) => {
    const closed = shown.current.signal;
    const mine = ++asked.current[list];
    return waited((signal) => call<{ items: T[] }>('GET', path, undefined, { signal }), closed).then(
      (answer) => {
        if (mine === asked.current[list]) keep(answer.items, mine);
      },
      (failure: unknown) => {
        if (!closed.aborted) failed(failure);
      },
    );
  };
  const readTokens = () =>
    read<Token>('tokens', '/tokens', (items, mine) =>
      setTokens((list) => merged(items, list, (id) => (touched.current.get(id) ?? -1) >= mine)),
    );
  const readDevices = () =>
    read<Device>('devices', '/auth/sessions', (items) =>
      setDevices(items.filter((each) => !gone.current.has(each.id))),
    );

  useEffect(() => {
    const opened = new AbortController();
    shown.current = opened;
    alive.current = true;
    const here = { tokens: () => void readTokens(), devices: () => void readDevices() };
    openSection = here;
    void readTokens();
    void readDevices();
    const hidden = () => {
      opening.current += 1;
      flushSync(() => setSecret(null)); // now: a page kept in the back-forward cache is kept as it is
    };
    const back = (event: PageTransitionEvent) => {
      if (!event.persisted) return;
      void readTokens();
      void readDevices();
    };
    window.addEventListener('pagehide', hidden);
    window.addEventListener('pageshow', back);
    return () => {
      opened.abort();
      alive.current = false;
      if (openSection === here) openSection = null;
      window.removeEventListener('pagehide', hidden);
      window.removeEventListener('pageshow', back);
    };
  }, []); // read when the section opens

  /**
   * After an answer to a request sent at `started` (opening.current then): `show` it here while the section is open and
   * the page was not hidden since, or else the section open now, if any, reads `list` again.
   */
  const answered = (list: 'tokens' | 'devices', started: number, show: () => void) => {
    if (alive.current && started === opening.current) show();
    else openSection?.[list]();
  };

  // A yes whose body never came is a yes. A 404 (already gone) or no answer leaves the list in doubt: it is read again.
  const done = (path: string) =>
    waited((signal) => call('DELETE', path, undefined, { signal })).catch((failure: unknown) => {
      if (!answeredYes(failure)) throw failure;
    });
  const doubtful = (failure: unknown) =>
    failure instanceof ApiFailure && (failure.status === 404 || failure.status === 0);

  const revoke = async (token: Token) => {
    const started = opening.current;
    setRevoking(null);
    start(`token ${token.id}`);
    try {
      await done(`/tokens/${token.id}`);
      answered('tokens', started, () => {
        touch(token.id);
        setTokens((list) => list?.map((each) => (each.id === token.id ? { ...each, revoked: true } : each)) ?? list);
      });
    } catch (failure) {
      failed(failure);
      if (doubtful(failure)) answered('tokens', started, () => void readTokens());
    } finally {
      end(`token ${token.id}`);
    }
  };

  const signOut = async (device: Device) => {
    const started = opening.current;
    start(`device ${device.id}`);
    try {
      await done(`/auth/sessions/${device.id}`);
      answered('devices', started, () => {
        gone.current.add(device.id);
        setDevices((list) => list?.filter((each) => each.id !== device.id) ?? list);
      });
      notify('settings.devices.signed_out');
    } catch (failure) {
      failed(failure);
      if (doubtful(failure)) answered('devices', started, () => void readDevices());
    } finally {
      end(`device ${device.id}`);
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
        <Button small variant="danger" disabled={busy.has(`token ${token.id}`)} onClick={() => setRevoking(token)}>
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
                      <Button small disabled={busy.has(`device ${device.id}`)} onClick={() => void signOut(device)}>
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
          // The secret is shown only by the section that asked. Once that closed, this page cannot tell, without
          // asking the server, whether it is still the account that asked (another tab may have changed it): the
          // token is listed, to be revoked.
          opening={() => opening.current}
          onCreated={(made, token, started) =>
            answered('tokens', started, () => {
              touch(made.id);
              // a listing answered first may already show it, revoked from elsewhere: revocation is not undone
              setTokens((list) => [
                ...(list ?? []).filter((each) => each.id !== made.id),
                list?.find((each) => each.id === made.id)?.revoked ? { ...made, revoked: true } : made,
              ]);
              setSecret(token);
            })
          }
          onUnsure={(started) => answered('tokens', started, () => void readTokens())}
        />
      )}
      {secret !== null && (
        // Closes this secret only: a copy that ends after it was closed must not close the next one.
        <ShownOnce
          key={secret}
          secret={secret}
          onClose={(closed) => setSecret((shown) => (shown === closed ? null : shown))}
        />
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
 * createToken, as the prototype's dialog: a name, the scopes (three checked at first), how long it is valid. A yes
 * whose body never came, or no answer at all (within WAIT_MS), may have made a token: `onUnsure` has the listing read
 * again. After a yes the form closes, so the same token is not asked for twice.
 */
function CreateToken({
  opening,
  onClose,
  onCreated,
  onUnsure,
}: {
  opening: () => number;
  onClose: () => void;
  onCreated: (made: Token, token: string, started: number) => void;
  onUnsure: (started: number) => void;
}) {
  const text = useText();
  const call = useApi();
  const notify = useNotify();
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
    const started = opening();
    try {
      const made = await waited((signal) =>
        call<{ token: string; info: Token }>(
          'POST',
          '/tokens',
          {
            name: name.trim(),
            scopes: SCOPES.filter((scope) => scopes.has(scope)),
            expires_at: new Date(Date.now() + days * DAY_MS).toISOString(),
          },
          { status: 201, signal },
        ),
      );
      onClose(); // this form is done (not `close`, which waits for the answer)
      onCreated(made.info, made.token, started);
    } catch (failure) {
      setBusy(false);
      if (failure instanceof ApiFailure && failure.status === 401) return; // signed out: the sign-in page says so
      if (answeredYes(failure)) {
        onClose();
        notify('auth.unavailable', 'warn');
        return onUnsure(started);
      }
      if (failure instanceof ApiFailure && failure.status === 0) onUnsure(started);
      setProblem('form');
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
          readOnly={busy}
          error={problem === 'name' && text('settings.tokens.need_name')}
          onChange={(event) => setName([...event.target.value].slice(0, NAME_MAX).join(''))}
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
function ShownOnce({ secret, onClose }: { secret: string; onClose: (secret: string) => void }) {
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
    onClose(secret);
  };
  return (
    <Dialog
      title={text('settings.tokens.created')}
      wide
      onClose={() => onClose(secret)}
      actions={
        <>
          <Button onClick={() => void copy()}>{text('settings.tokens.copy')}</Button>
          <Button variant="primary" onClick={() => onClose(secret)}>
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
