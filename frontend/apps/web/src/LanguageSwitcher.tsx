import { useLocale } from './I18nProvider.tsx';
import { LOCALES, ownName } from './i18n.ts';

/** Each language named in itself, as the prototype's 中文 / English control; pressing one switches in place. */
export function LanguageSwitcher() {
  const { locale, setLocale } = useLocale();
  return (
    <div className="language-switcher">
      {LOCALES.map((option) => (
        <button
          key={option}
          type="button"
          lang={option}
          aria-pressed={option === locale}
          onClick={() => setLocale(option)}
        >
          {ownName(option)}
        </button>
      ))}
    </div>
  );
}
