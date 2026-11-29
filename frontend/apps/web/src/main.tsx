import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '../../../../design/tokens.css';
import './shell.css';
import { App } from './App.tsx';
import { pickLocale, translate } from './i18n.ts';

// No saved preference exists until sign-in and settings are built, so the browser language decides.
const locale = pickLocale(null, navigator.languages.length ? navigator.languages : [navigator.language]);
document.documentElement.lang = locale;
document.title = translate(locale, 'app.full_name');

const root = document.getElementById('root');
if (!root) throw new Error('index.html has no #root element');
createRoot(root).render(
  <StrictMode>
    <App locale={locale} />
  </StrictMode>,
);
