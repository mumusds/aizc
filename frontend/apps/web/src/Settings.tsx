import { useState } from 'react';
import { AccessTokens } from './AccessTokens.tsx';
import { AppearanceRows } from './AppearanceRows.tsx';
import { useText } from './I18nProvider.tsx';
import type { MessageKey } from './i18n.ts';
import { LanguageSwitcher } from './LanguageSwitcher.tsx';
import { Models } from './Models.tsx';
import { PasswordDialog } from './PasswordDialog.tsx';
import { useNotify } from './notices.tsx';
import { navigate } from './router.ts';
import { useSession } from './session.tsx';
import { Button } from './ui/Button.tsx';

type Section = 'prefs' | 'models' | 'tokens';
/** The sections served so far, by address, in the prototype's order; the other seven come with their own tasks. */
export const SECTIONS: Partial<Record<string, Section>> = {
  '/settings': 'prefs',
  '/settings/models': 'models',
  '/settings/tokens': 'tokens',
};
const NAMES: Record<Section, MessageKey> = {
  prefs: 'settings.section.prefs',
  models: 'settings.section.models',
  tokens: 'settings.section.tokens',
};

/**
 * Settings (w18-settings). Preferences: the interface language and the appearance (T023), and the account, where the
 * sign-in password is changed and this device signs out. Models (T029): the workspace's model entries. Access tokens (T015): the tokens for the
 * extension, the CLI and MCP, and the signed-in devices.
 */
export function Settings({ section }: { section: Section }) {
  const text = useText();
  const { session, signOut } = useSession();
  const notify = useNotify();
  const [changing, setChanging] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const username = session.state === 'in' ? session.user.username : '';
  const leave = async () => {
    setLeaving(true);
    try {
      // A sign-out overtaken by another session (ended, and signed in again meanwhile) leaves that one's page as it is.
      if (await signOut()) navigate('/login', { replace: true });
      else setLeaving(false);
    } catch {
      // The server could not sign this device out: it is still signed in, says so, and the button works again.
      notify('auth.unavailable', 'warn');
      setLeaving(false);
    }
  };
  return (
    <main className="page">
      <h1 className="page__title">{text('nav.settings')}</h1>
      <div className="settings">
        <nav className="subnav">
          {Object.entries(SECTIONS).map(([path, each]) =>
            each === undefined ? null : (
              <a
                key={path}
                href={path}
                aria-current={each === section ? 'page' : undefined}
                className={each === section ? 'is-on' : undefined}
                onClick={(event) => {
                  event.preventDefault();
                  navigate(path);
                }}
              >
                {text(NAMES[each])}
              </a>
            ),
          )}
        </nav>
        {section === 'tokens' ? (
          <AccessTokens />
        ) : section === 'models' ? (
          <Models />
        ) : (
          <div className="stack">
            <section className="panel">
              <h2 className="panel__head">{text('settings.section.prefs')}</h2>
              <div className="panel__body">
                <div className="setrow">
                  <div>{text('settings.pref.language')}</div>
                  <LanguageSwitcher />
                </div>
                <AppearanceRows />
              </div>
            </section>
            <section className="panel">
              <h2 className="panel__head">{text('settings.account')}</h2>
              <div className="panel__body">
                <div className="setrow">
                  <div>
                    {username}
                    <small>{text('settings.account.note')}</small>
                  </div>
                  <div className="inline">
                    <Button small onClick={() => setChanging(true)}>
                      {text('settings.account.change_password')}
                    </Button>
                    <Button small onClick={() => void leave()} disabled={leaving}>
                      {text('settings.account.sign_out')}
                    </Button>
                  </div>
                </div>
              </div>
            </section>
          </div>
        )}
      </div>
      {changing && <PasswordDialog onClose={() => setChanging(false)} />}
    </main>
  );
}
