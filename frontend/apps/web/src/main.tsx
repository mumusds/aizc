import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '../../../../design/tokens.css';
import './ui/ui.css';
import './shell.css';
import './pages.css';
import './reader.css';
import { pickLocale } from './i18n.ts';
import { Providers } from './Providers.tsx';
import { Root } from './Root.tsx';

// Until the session says whose it is (users.locale, taken at sign-in), the browser language decides.
const locale = pickLocale(null, navigator.languages.length ? navigator.languages : [navigator.language]);

const root = document.getElementById('root');
if (!root) throw new Error('index.html has no #root element');
createRoot(root).render(
  <StrictMode>
    <Providers locale={locale}>
      <Root />
    </Providers>
  </StrictMode>,
);
