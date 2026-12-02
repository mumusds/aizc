import { useState } from 'react';
import { useText } from './I18nProvider.tsx';
import { LanguageSwitcher } from './LanguageSwitcher.tsx';
import { PasswordDialog } from './PasswordDialog.tsx';
import { useNotify } from './notices.tsx';
import { navigate } from './router.ts';
import { useSession } from './session.tsx';
import { Button } from './ui/Button.tsx';

/**
 * Settings (w18-settings), its Preferences section: the interface language, and the account, where the sign-in
 * password is changed and this device signs out. The other eight sections come with their own tasks.
 */
export function Settings() {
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
          <a
            href="/settings"
            aria-current="page"
            className="is-on"
            onClick={(event) => {
              event.preventDefault();
              navigate('/settings');
            }}
          >
            {text('settings.section.prefs')}
          </a>
        </nav>
        <div className="stack">
          <section className="panel">
            <h2 className="panel__head">{text('settings.section.prefs')}</h2>
            <div className="panel__body">
              <div className="setrow">
                <div>{text('settings.pref.language')}</div>
                <LanguageSwitcher />
              </div>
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
      </div>
      {changing && <PasswordDialog onClose={() => setChanging(false)} />}
    </main>
  );
}
