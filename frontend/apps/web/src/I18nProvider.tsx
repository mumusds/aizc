import { createContext, type ReactNode, useContext, useEffect, useMemo, useState } from 'react';
import { IntlProvider, useIntl } from 'react-intl';
import { catalogs, type Locale, type MessageKey } from './i18n.ts';

interface LocaleState {
  locale: Locale;
  setLocale: (locale: Locale) => void;
}

const LocaleContext = createContext<LocaleState | null>(null);

/**
 * The interface language, switchable in place (docs/37 §1): switching re-renders the tree with the other catalog and
 * the other formatting rules, but keeps every component mounted, so typed text and other state stay, and the page is
 * not reloaded. The document's lang and title follow.
 */
export function I18nProvider({ initial, children }: { initial: Locale; children: ReactNode }) {
  const [locale, setLocale] = useState(initial);
  const state = useMemo(() => ({ locale, setLocale }), [locale]);
  useEffect(() => {
    document.documentElement.lang = locale;
    document.title = catalogs[locale]['app.full_name'];
  }, [locale]);
  return (
    <LocaleContext.Provider value={state}>
      <IntlProvider locale={locale} messages={catalogs[locale]} defaultLocale="zh-CN">
        {children}
      </IntlProvider>
    </LocaleContext.Provider>
  );
}

export function useLocale(): LocaleState {
  const state = useContext(LocaleContext);
  if (!state) throw new Error('useLocale needs an I18nProvider');
  return state;
}

/**
 * A catalog message by key, with its placeholders filled (`{count}`): the only way copy reaches the page. A number is
 * formatted for the current language first; the catalogs' plain placeholders would otherwise show it bare (12345).
 */
export function useText(): (key: MessageKey, values?: Record<string, string | number>) => string {
  const intl = useIntl();
  return (key, values) => {
    const shown = values
      ? Object.fromEntries(
          Object.entries(values).map(([name, value]) => [
            name,
            typeof value === 'number' ? intl.formatNumber(value) : value,
          ]),
        )
      : undefined;
    return intl.formatMessage({ id: key }, shown);
  };
}
