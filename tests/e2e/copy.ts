// The interface copy of contracts/i18n as the end-to-end tests look it up: a key the catalog lacks fails the test at
// once, rather than looking for an empty name.
import { readFileSync } from 'node:fs';

type Locale = 'zh-CN' | 'en';
const load = (locale: Locale) =>
  JSON.parse(readFileSync(new URL(`../../contracts/i18n/${locale}.json`, import.meta.url), 'utf8')) as Record<
    string,
    string
  >;
const catalogs = { 'zh-CN': load('zh-CN'), en: load('en') };

/** The copy of one language: `copy('zh-CN')('auth.login')`. */
export const copy =
  (locale: Locale) =>
  (key: string): string => {
    const value = catalogs[locale][key];
    if (value === undefined) throw new Error(`contracts/i18n/${locale}.json has no ${key}`);
    return value;
  };
