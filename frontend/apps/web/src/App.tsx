import { useText } from './I18nProvider.tsx';
import { LanguageSwitcher } from './LanguageSwitcher.tsx';
import { navigate } from './router.ts';

export function App() {
  const text = useText();
  return (
    <main className="shell">
      <h1 className="shell-title">{text('app.full_name')}</h1>
      <p className="shell-tagline">{text('app.tagline')}</p>
      <LanguageSwitcher />
      <p>
        <a
          href="/settings"
          className="nav-link"
          onClick={(event) => {
            event.preventDefault();
            navigate('/settings');
          }}
        >
          {text('nav.settings')}
        </a>
      </p>
    </main>
  );
}
