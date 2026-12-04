import type { ReactNode } from 'react';
import { I18nProvider } from './I18nProvider.tsx';
import type { Locale } from './i18n.ts';
import { NoticesProvider } from './notices.tsx';
import { SessionProvider } from './session.tsx';

/** What every page runs inside: the interface language, the session (which sets the language), and notices. */
export function Providers({ locale, children }: { locale: Locale; children: ReactNode }) {
  return (
    <I18nProvider initial={locale}>
      <SessionProvider>
        <NoticesProvider>{children}</NoticesProvider>
      </SessionProvider>
    </I18nProvider>
  );
}
