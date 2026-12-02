import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '../../../../design/tokens.css';
import './ui/ui.css';
import './shell.css';
import './pages.css';
import { I18nProvider } from './I18nProvider.tsx';
import { pickLocale } from './i18n.ts';
import { Root } from './Root.tsx';
import { SessionProvider } from './session.tsx';

// Until the session says whose it is (users.locale, taken at sign-in), the browser language decides.
const locale = pickLocale(null, navigator.languages.length ? navigator.languages : [navigator.language]);

const root = document.getElementById('root');
if (!root) throw new Error('index.html has no #root element');
createRoot(root).render(
  <StrictMode>
    <I18nProvider initial={locale}>
      <SessionProvider>
        <Root />
      </SessionProvider>
    </I18nProvider>
  </StrictMode>,
);
