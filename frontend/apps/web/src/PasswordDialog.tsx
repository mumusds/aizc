import { type FormEvent, useState } from 'react';
import { ApiFailure } from './api.ts';
import { useText } from './I18nProvider.tsx';
import type { MessageKey } from './i18n.ts';
import { useNotify } from './notices.tsx';
import { useApi } from './session.tsx';
import { Button } from './ui/Button.tsx';
import { Dialog } from './ui/Dialog.tsx';
import { Field } from './ui/Field.tsx';

const SHORTEST = 12; // the API's PasswordChange.new_password minLength, in characters (code points, as JSON Schema counts)

type Problem = { field: 'current' | 'new' | 'again' | 'form'; key: MessageKey };

/** What a refused change says: the current password was wrong, too many tries, or the server could not do it. */
function why(failure: unknown): Problem {
  if (failure instanceof ApiFailure && failure.code === 'current_password_invalid')
    return { field: 'current', key: 'settings.password.wrong_current' };
  if (failure instanceof ApiFailure && failure.status === 429) return { field: 'form', key: 'auth.too_many' };
  return { field: 'form', key: 'auth.unavailable' };
}

/**
 * Change the sign-in password (changePassword), as the prototype's dialog: the current password, the new one twice.
 * The other devices are signed out by the server; this one stays signed in. The vault's master password is another.
 */
export function PasswordDialog({ onClose }: { onClose: () => void }) {
  const text = useText();
  const call = useApi();
  const notify = useNotify();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [again, setAgain] = useState('');
  const [problem, setProblem] = useState<Problem | null>(null);
  const [busy, setBusy] = useState(false);
  const shown = (field: Problem['field']) => problem?.field === field && text(problem.key);
  // Once the change is sent, the dialog stays until the answer comes (closing would hide whether the password
  // changed), and the fields cannot be edited meanwhile.
  const close = () => {
    if (!busy) onClose();
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!current) return setProblem({ field: 'current', key: 'settings.password.fill_current' });
    if ([...next].length < SHORTEST) return setProblem({ field: 'new', key: 'settings.password.too_short' });
    if (next !== again) return setProblem({ field: 'again', key: 'settings.password.mismatch' });
    setBusy(true);
    try {
      await call('POST', '/auth/password', { current_password: current, new_password: next });
    } catch (failure) {
      setBusy(false);
      if (failure instanceof ApiFailure && failure.status === 401) return; // signed out: the sign-in page says so
      return setProblem(why(failure));
    }
    notify('settings.password.changed');
    onClose();
  };

  return (
    <Dialog
      title={text('settings.password.title')}
      onClose={close}
      actions={
        <>
          <Button onClick={close} disabled={busy}>
            {text('common.cancel')}
          </Button>
          <Button type="submit" form="password-change" variant="primary" disabled={busy}>
            {text('settings.password.submit')}
          </Button>
        </>
      }
    >
      <form id="password-change" className="stack" onSubmit={submit} noValidate>
        <Field
          label={text('settings.password.current')}
          type="password"
          autoComplete="current-password"
          value={current}
          readOnly={busy}
          error={shown('current')}
          onChange={(event) => setCurrent(event.target.value)}
        />
        <Field
          label={text('settings.password.new')}
          type="password"
          autoComplete="new-password"
          value={next}
          readOnly={busy}
          error={shown('new')}
          onChange={(event) => setNext(event.target.value)}
        />
        <Field
          label={text('settings.password.again')}
          type="password"
          autoComplete="new-password"
          value={again}
          readOnly={busy}
          error={shown('again')}
          onChange={(event) => setAgain(event.target.value)}
        />
        <p className="form__error" role="alert">
          {shown('form')}
        </p>
      </form>
    </Dialog>
  );
}
