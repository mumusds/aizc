import { type FormEvent, useState } from 'react';
import { ApiFailure } from './api.ts';
import { useLocale, useText } from './I18nProvider.tsx';
import { LOCALES, type MessageKey, ownName } from './i18n.ts';
import { useSession } from './session.tsx';
import { switchTheme } from './theme.ts';
import { Button } from './ui/Button.tsx';
import { Field } from './ui/Field.tsx';

/** What a failed sign-in says. An unknown account and a wrong password say the same (auth.failed). */
function why(failure: unknown): MessageKey {
  if (failure instanceof ApiFailure && failure.code === 'invalid_credentials') return 'auth.failed';
  if (failure instanceof ApiFailure && failure.status === 429) return 'auth.too_many';
  return 'auth.unavailable';
}

/**
 * The sign-in page (w19-auth, its sign-in part; registering with an invite is T055): the product's name and what it
 * does on one side, the form on the other, and below it how to get a forgotten password reset, the other language
 * and the other theme.
 */
export function SignIn() {
  const text = useText();
  const { locale, setLocale } = useLocale();
  const { session, signIn } = useSession();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [problem, setProblem] = useState<MessageKey | null>(
    session.state === 'out' && session.ended ? 'auth.session_ended' : null,
  );
  const [busy, setBusy] = useState(false);
  const other = LOCALES.find((option) => option !== locale) ?? locale;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    // The username goes as typed: the API takes any non-empty name, spaces included (LoginRequest).
    if (!username || !password) {
      setProblem('auth.fill');
      return;
    }
    setBusy(true);
    try {
      await signIn(username, password);
    } catch (failure) {
      setProblem(why(failure));
      setBusy(false);
    }
  };

  return (
    <div className="auth">
      <aside className="auth__side">
        <div className="wordmark">
          <span className="wordmark__name">{text('app.name')}</span>
          <span className="wordmark__sub">{text('app.subtitle')}</span>
        </div>
        <div>
          <p className="auth__tagline">{text('auth.tagline')}</p>
          <p className="auth__pitch">
            {text('auth.pitch.box')}
            <br />
            {text('auth.pitch.private')}
            <br />
            {text('auth.pitch.encrypted')}
          </p>
        </div>
        <p className="auth__invite">{text('auth.invite_only')}</p>
      </aside>
      <main className="auth__form">
        <div className="auth__card">
          <h1 className="tabs">
            <span className="is-on">{text('auth.login')}</span>
          </h1>
          <form className="stack" onSubmit={submit} noValidate>
            <Field
              label={text('auth.username')}
              name="username"
              autoComplete="username"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
            />
            <Field
              label={text('auth.password')}
              name="password"
              type="password"
              autoComplete="current-password"
              help={text('auth.password_note')}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
            <p className="form__error" role="alert">
              {problem && text(problem)}
            </p>
            <Button type="submit" variant="primary" block className="btn--tall" disabled={busy}>
              {text('auth.login')}
            </Button>
          </form>
          <div className="auth__foot">
            <span>{text('auth.forgot')}</span>
            <span className="auth__switches">
              <button type="button" className="linkish" lang={other} onClick={() => setLocale(other)}>
                {ownName(other)}
              </button>
              <button type="button" className="linkish" onClick={switchTheme}>
                {text('auth.theme')}
              </button>
            </span>
          </div>
        </div>
      </main>
    </div>
  );
}
