import { ApiFailure } from './api.ts';
import { useLocale, useText } from './I18nProvider.tsx';
import { type Locale, LOCALES, ownName } from './i18n.ts';
import { useNotify } from './notices.tsx';
import { useApi, useSession } from './session.tsx';

/**
 * Each language named in itself, as the prototype's 中文 / English control; pressing one switches in place. Signed in,
 * the choice is the user's preference (users.locale, setPreferences): if it cannot be saved, the language goes back
 * and a notice says so.
 */
export function LanguageSwitcher() {
  const { locale, setLocale } = useLocale();
  const { session } = useSession();
  const call = useApi();
  const notify = useNotify();
  const text = useText();
  const choose = async (option: Locale) => {
    if (option === locale) return;
    const before = locale;
    setLocale(option);
    if (session.state !== 'in') return;
    try {
      await call('PUT', '/settings/preferences', { locale: option });
    } catch (failure) {
      setLocale(before);
      if (!(failure instanceof ApiFailure && failure.status === 401)) notify(text('settings.not_saved'), 'warn');
    }
  };
  return (
    <div className="language-switcher">
      {LOCALES.map((option) => (
        <button
          key={option}
          type="button"
          lang={option}
          aria-pressed={option === locale}
          onClick={() => void choose(option)}
        >
          {ownName(option)}
        </button>
      ))}
    </div>
  );
}
