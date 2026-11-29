import en from '../../../../contracts/i18n/en.json' with { type: 'json' };
import zhCN from '../../../../contracts/i18n/zh-CN.json' with { type: 'json' };

export type Locale = 'zh-CN' | 'en';
export type MessageKey = keyof typeof zhCN;

// Typing both catalogs with the zh-CN keys makes a key missing from en.json a compile error.
const catalogs: Record<Locale, Record<MessageKey, string>> = { 'zh-CN': zhCN, en };

/** docs/37 §1: the user's preference wins; otherwise the browser language, and anything that is not Chinese is English. */
export function pickLocale(preference: Locale | null, browserLanguages: readonly string[]): Locale {
  if (preference) return preference;
  return browserLanguages[0]?.toLowerCase().startsWith('zh') ? 'zh-CN' : 'en';
}

export function translate(locale: Locale, key: MessageKey): string {
  return catalogs[locale][key];
}
