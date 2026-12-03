import { useState } from 'react';
import { COMMANDS, parseCommand } from '../../../packages/command-core/src/commands.ts';
import { useText } from './I18nProvider.tsx';
import { LanguageSwitcher } from './LanguageSwitcher.tsx';
import { navigate } from './router.ts';
import { CommandBar } from './ui/CommandBar.tsx';

export function App() {
  const text = useText();
  const [typed, setTyped] = useState('');
  // A chosen command decides the mode; recognising the mode of other text, and running what is submitted, are T037's.
  const parsed = parseCommand(typed).command;
  const chosen = COMMANDS.find(({ id }) => id === parsed);
  return (
    <main className="shell">
      <h1 className="shell-title">{text('app.full_name')}</h1>
      <p className="shell-tagline">{text('app.tagline')}</p>
      <CommandBar hero mode={chosen?.mode ?? 'search'} value={typed} onChange={setTyped} onSubmit={() => undefined} />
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
