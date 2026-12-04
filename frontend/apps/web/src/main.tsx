import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '../../../../design/tokens.css';
import './ui/ui.css';
import './shell.css';
import { App } from './App.tsx';
import { I18nProvider } from './I18nProvider.tsx';
import { pickLocale } from './i18n.ts';

// No saved preference exists until sign-in is built (T061), so the browser language decides at first.
const locale = pickLocale(null, navigator.languages.length ? navigator.languages : [navigator.language]);

const root = document.getElementById('root');
if (!root) throw new Error('index.html has no #root element');
createRoot(root).render(
  <StrictMode>
    <I18nProvider initial={locale}>
      <App />
    </I18nProvider>
  </StrictMode>,
);
