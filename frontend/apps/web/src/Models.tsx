import { useEffect, useId, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { useLocale, useText } from './I18nProvider.tsx';
import type { MessageKey } from './i18n.ts';
import { useNotify } from './notices.tsx';
import { SessionEnded, useApi } from './session.tsx';
import { ago, useNow, waited } from './timing.ts';
import { Pill, type PillTone } from './ui/Pill.tsx';

type Where = 'remote' | 'host' | 'connector';
type Role = 'generation' | 'embedding' | 'rerank';

/** AIProvider (contracts/openapi.yaml), as getAISettings gives it; the fields this page uses. */
export interface Provider {
  id: string;
  name: string;
  location: Where;
  role: Role;
  provider_type: string;
  base_url: string;
  model_name: string;
  enabled: boolean;
  api_key_configured: boolean;
  healthy: boolean | null;
  last_checked_at: string | null;
  input_price: number | null;
  output_price: number | null;
  version: string;
  retired: boolean;
}

/** AISettings (contracts/openapi.yaml): the fields this page uses. */
export interface AISettings {
  enabled: boolean;
  providers: Provider[];
  revision: string;
}

const WHERE: Record<Where, MessageKey> = {
  remote: 'settings.models.remote',
  host: 'settings.models.host',
  connector: 'settings.models.connector',
};
const ROLE: Record<Role, MessageKey> = {
  generation: 'settings.models.role.generation',
  embedding: 'settings.models.role.embedding',
  rerank: 'settings.models.role.rerank',
};
const MOST = 20; // AISettingsWrite.providers' maxItems

/** ADR-042 point 3: one pill, by the first that holds of retired, switched off, then the last probe. */
function status(provider: Provider): [MessageKey, PillTone] {
  if (provider.retired) return ['settings.models.retired', 'warn'];
  if (!provider.enabled) return ['settings.models.off', 'plain'];
  if (provider.healthy === true) return ['settings.models.ok', 'ok'];
  if (provider.healthy === false) return ['settings.models.down', 'danger'];
  return ['settings.models.untested', 'plain'];
}

/**
 * Settings → Models (w18-settings, T029, ADR-042): the workspace's model entries as getAISettings gives them, with each
 * one's place, role, model, prices (cloud entries) and state. An entry the server stopped running but that is still
 * switched on is named above the table: while it is, the server refuses every save of these settings.
 */
export function Models() {
  const text = useText();
  const { locale } = useLocale();
  const call = useApi();
  const notify = useNotify();
  const now = useNow();
  const [settings, setSettings] = useState<AISettings | null>(null);
  const heading = useId();
  const asked = useRef(0); // the latest reading asked for: an earlier one answered later is old

  useEffect(() => {
    const closed = new AbortController();
    const read = () => {
      const mine = ++asked.current;
      const stale = () => mine !== asked.current || closed.signal.aborted; // taken over, or the section closed
      waited((signal) => call<AISettings>('GET', '/settings/ai', undefined, { signal, stale }), closed.signal).then(
        (answer) => {
          if (!stale()) setSettings(answer);
        },
        (failure: unknown) => {
          // The sign-in page answers a session that ended; anything else is the server not reached or not able. A
          // reading another has taken over from, or one of a section closed, says nothing.
          if (stale() || failure instanceof SessionEnded) return;
          notify('auth.unavailable', 'warn');
        },
      );
    };
    // A page left (maybe kept in the back-forward cache) shows nothing of these settings when it comes back, and no
    // answer to a reading sent before: the account or the workspace may have changed by then. Brought back, it reads
    // them again and shows only what that reading gives.
    const hidden = () => {
      asked.current += 1;
      flushSync(() => setSettings(null)); // now: a page kept in the back-forward cache is kept as it is
    };
    const back = (event: PageTransitionEvent) => {
      if (event.persisted) read();
    };
    read();
    window.addEventListener('pagehide', hidden);
    window.addEventListener('pageshow', back);
    return () => {
      closed.abort();
      window.removeEventListener('pagehide', hidden);
      window.removeEventListener('pageshow', back);
    };
  }, [call, notify]);

  // Prices in US dollars as the interface language writes them, with as many decimals as were entered (up to four).
  const dollars = new Intl.NumberFormat(locale, {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  });
  const prices = (provider: Provider) =>
    provider.input_price === null || provider.output_price === null
      ? text('settings.models.no_price')
      : text('settings.models.price', {
          input: dollars.format(provider.input_price),
          output: dollars.format(provider.output_price),
        });

  if (settings === null) return null;
  const providers = settings.providers;
  const late = providers.filter((each) => each.enabled && each.retired);
  return (
    <div className="stack">
      <section className="panel">
        <h2 className="panel__head" id={heading}>
          {text('settings.section.models')}
        </h2>
        {(late.length > 0 || providers.length >= MOST) && (
          <div className="panel__body stack">
            {late.map((each) => (
              <p key={each.id} className="note note--warn">
                {text('settings.models.retired_note', { name: each.name })}
              </p>
            ))}
            {providers.length >= MOST && <p className="note">{text('settings.models.full')}</p>}
          </div>
        )}
        {/* A narrow screen scrolls the table sideways: the keyboard can reach it, though nothing in it takes focus. */}
        <div className="table-wrap" tabIndex={0} role="region" aria-labelledby={heading}>
          <table className="table">
            <thead>
              <tr>
                <th>{text('settings.models.name')}</th>
                <th>{text('settings.models.where')}</th>
                <th>{text('settings.models.role')}</th>
                <th>{text('settings.models.model')}</th>
                <th>{text('settings.models.status')}</th>
              </tr>
            </thead>
            <tbody>
              {providers.length === 0 && (
                <tr>
                  <td colSpan={5} className="muted">
                    {text('settings.models.empty')}
                  </td>
                </tr>
              )}
              {providers.map((each) => {
                const [state, tone] = status(each);
                return (
                  <tr key={each.id}>
                    <td>
                      <span className="inline">
                        {each.name}
                        {each.provider_type === 'fake' && (
                          <span className="tag" title={text('settings.models.fake_note')}>
                            {text('settings.models.fake')}
                          </span>
                        )}
                      </span>
                    </td>
                    <td>{text(WHERE[each.location])}</td>
                    <td>{text(ROLE[each.role])}</td>
                    <td>
                      <span className="scope">{each.model_name}</span>
                      {each.location === 'remote' && <small>{prices(each)}</small>}
                    </td>
                    <td>
                      <Pill tone={tone}>{text(state)}</Pill>
                      {each.last_checked_at !== null && (
                        <small>
                          {text('settings.models.checked', { time: ago(locale, each.last_checked_at, now) })}
                        </small>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="panel__foot">{text('settings.models.host_note')}</p>
      </section>
    </div>
  );
}
