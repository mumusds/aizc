import { useEffect } from 'react';
import { App } from './App.tsx';
import { useAppearanceSync } from './AppearanceRows.tsx';
import { LINKS, Links } from './Links.tsx';
import { keepOnlyFor } from './modelSaves.ts';
import { ITEM, Reader } from './Reader.tsx';
import { navigate, usePath } from './router.ts';
import { SECTIONS, Settings } from './Settings.tsx';
import { useSession } from './session.tsx';
import { SignIn } from './SignIn.tsx';
import { Unreachable } from './Unreachable.tsx';

/**
 * Signed out, every address shows the sign-in page at /login; signed in, /login moves on to the home page, /settings
 * and its sections (/settings/tokens) are the settings page, /item/<id> is the item's reader, /links the links page
 * (T039), and anything else is home.
 */
export function Root() {
  const { session, check } = useSession();
  const path = usePath();
  const user = session.state === 'in' ? session.user : null;
  useAppearanceSync(); // signed in: the server's appearance, once a session (ADR-080)
  useEffect(() => {
    // A save of the models section whose outcome is not known is the user's and workspace's that sent it (ADR-042
    // point 7): a session of anyone else drops it as it starts, whatever page it opens, so it is never sent if they
    // sign in again later. This runs after the last session's pages closed, which keep a save still on its way.
    if (user) keepOnlyFor(user.id, user.workspace_id);
  }, [user]);
  useEffect(() => {
    if (session.state === 'out' && path !== '/login') navigate('/login', { replace: true });
    if (session.state === 'in' && path === '/login') navigate('/', { replace: true });
  }, [session.state, path]);
  if (session.state === 'checking') return null;
  if (session.state === 'unreachable') return <Unreachable onRetry={check} />;
  if (session.state === 'out') return <SignIn />;
  // Each session is a page of its own: another session (another account, after a CSRF refusal in a tab signed in
  // again elsewhere) starts from nothing, with no dialog or form of the last one left open.
  const section = SECTIONS[path];
  if (section) return <Settings key={session.since} section={section} />;
  const item = ITEM.exec(path)?.[1];
  // An item's page is its reader (T008): each item and each session a page of its own.
  if (item) return <Reader key={`${session.since}:${item}`} id={item.toLowerCase()} />;
  if (path === LINKS) return <Links key={session.since} />;
  return <App key={session.since} />;
}
