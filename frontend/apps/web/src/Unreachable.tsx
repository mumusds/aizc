import { useText } from './I18nProvider.tsx';
import { Button } from './ui/Button.tsx';

/** The server could not say who is signed in: the address stays, the page says so, and asks again on request. */
export function Unreachable({ onRetry }: { onRetry: () => void }) {
  const text = useText();
  return (
    <main className="page">
      <p role="alert">{text('auth.unavailable')}</p>
      <div>
        <Button variant="primary" onClick={onRetry}>
          {text('error.retry')}
        </Button>
      </div>
    </main>
  );
}
