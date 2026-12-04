import { ApiFailure } from './api.ts';
import { useLocale } from './I18nProvider.tsx';
import { type Locale, LOCALES, ownName } from './i18n.ts';
import { useNotify } from './notices.tsx';
import { SessionEnded, useApi, useSession } from './session.tsx';

/**
 * Each language named in itself, as the prototype's 中文 / English control; pressing one switches in place. Signed in,
 * the choice is the user's preference (users.locale, setPreferences), saved one at a time in the order chosen, so the
 * server ends with the latest choice; a choice overtaken by a later one is not sent. If the latest cannot be saved, the
 * language goes back to what the server has and a notice says so.
 */
export function LanguageSwitcher() {
  const { locale, setLocale } = useLocale();
  const { session, current, localeSaves } = useSession();
  const call = useApi();
  const notify = useNotify();
  const choose = (option: Locale) => {
    if (option === locale) return;
    setLocale(option);
    if (session.state !== 'in') return;
    const saves = localeSaves(); // this session's: a later session has its own
    const from = current();
    const mine = (saves.latest += 1);
    // Not this choice's to act on: a later choice was made, or the session is another (signed out, or signed in again).
    const overtaken = () => mine !== saves.latest || current() !== from;
    saves.queue = saves.queue.then(async () => {
      if (overtaken()) return; // not sent: the later choice is, in its turn
      try {
        await call('PUT', '/settings/preferences', { locale: option });
        saves.confirmed = option;
      } catch (failure) {
        // This save's own 401 ended the session it was sent in: still this choice's to undo. Any other change of
        // session (a late answer from an earlier one included), or a later choice, is not.
        const endedHere = failure instanceof SessionEnded;
        if (mine !== saves.latest || (!endedHere && current() !== from)) return;
        setLocale(saves.confirmed);
        if (!(failure instanceof ApiFailure && failure.status === 401)) notify('settings.not_saved', 'warn');
      }
    });
  };
  return (
    <div className="language-switcher">
      {LOCALES.map((option) => (
        <button
          key={option}
          type="button"
          lang={option}
          aria-pressed={option === locale}
          onClick={() => choose(option)}
        >
          {ownName(option)}
        </button>
      ))}
    </div>
  );
}
