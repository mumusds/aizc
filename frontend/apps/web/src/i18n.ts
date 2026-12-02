import en from '../../../../contracts/i18n/en.json' with { type: 'json' };
import zhCN from '../../../../contracts/i18n/zh-CN.json' with { type: 'json' };

export type Locale = 'zh-CN' | 'en';
export type MessageKey = keyof typeof zhCN;
export const LOCALES: readonly Locale[] = ['zh-CN', 'en'];

// Typing both catalogs with the zh-CN keys makes a key missing from en.json a compile error.
export const catalogs: Record<Locale, Record<MessageKey, string>> = { 'zh-CN': zhCN, en };

/** docs/37 §1: the user's preference wins; otherwise the browser language, and anything that is not Chinese is English. */
export function pickLocale(preference: Locale | null, browserLanguages: readonly string[]): Locale {
  if (preference) return preference;
  return browserLanguages[0]?.split('-')[0]?.toLowerCase() === 'zh' ? 'zh-CN' : 'en'; // zh, zh-CN; not zha
}

/** A language's name in that language (中文, English), from the platform's CLDR data rather than the catalogs. */
export function ownName(locale: Locale): string {
  const language = locale === 'zh-CN' ? 'zh' : 'en';
  return new Intl.DisplayNames([language], { type: 'language' }).of(language) ?? language;
}
