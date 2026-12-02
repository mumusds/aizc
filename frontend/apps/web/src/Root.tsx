import { useEffect } from 'react';
import { App } from './App.tsx';
import { navigate, usePath } from './router.ts';
import { Settings } from './Settings.tsx';
import { useSession } from './session.tsx';
import { SignIn } from './SignIn.tsx';
import { Unreachable } from './Unreachable.tsx';

/**
 * Signed out, every address shows the sign-in page at /login; signed in, /login moves on to the home page, /settings
 * is the settings page, and anything else is home.
 */
export function Root() {
  const { session, check } = useSession();
  const path = usePath();
  useEffect(() => {
    if (session.state === 'out' && path !== '/login') navigate('/login', { replace: true });
    if (session.state === 'in' && path === '/login') navigate('/', { replace: true });
  }, [session.state, path]);
  if (session.state === 'checking') return null;
  if (session.state === 'unreachable') return <Unreachable onRetry={check} />;
  if (session.state === 'out') return <SignIn />;
  return path === '/settings' ? <Settings /> : <App />;
}
