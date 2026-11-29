import { type Locale, translate } from './i18n.ts';

export function App({ locale }: { locale: Locale }) {
  return (
    <main className="shell">
      <h1 className="shell-title">{translate(locale, 'app.full_name')}</h1>
      <p className="shell-tagline">{translate(locale, 'app.tagline')}</p>
    </main>
  );
}
