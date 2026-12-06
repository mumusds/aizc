import { type FormEvent, useEffect, useId, useRef, useState } from 'react';
import { useText } from './I18nProvider.tsx';
import type { MessageKey } from './i18n.ts';
import type { Provider } from './modelSaves.ts';
import { amount, newKey, type Outcome } from './probes.ts';
import { Button } from './ui/Button.tsx';
import { Dialog } from './ui/Dialog.tsx';
import { Field } from './ui/Field.tsx';

/**
 * Testing a cloud model (ADR-042 point 5): its model, address and prices, and what the test may spend, 0.01 unless
 * changed. Opened for a request kept (its outcome not known, the entry's version the same), that one is confirmed
 * already: its amount locked, and Test sends it again with its key. Confirmed, the amount is locked: the key, the amount and the entry's version (as it was when the dialog
 * opened) are those of this confirmation, and pressing Test while its answer is awaited sends nothing more. An amount
 * too small for one attempt (422 body.max_cost) ends the confirmation: the amount can be raised, and is confirmed anew
 * with a new key. No answer that says whether it was queued keeps the dialog, the amount still locked: Test sends the
 * same request again, with the same key (the server gives back the job that key queued, if any); sent again, a 401,
 * 403 or 429 says no more. Any other answer is the page's (`onEnd`): the dialog sends nothing more, and is closed by it,
 * or (the entry changed) shown anew for the entry as it is now.
 */
export function ProbeDialog({
  entry,
  prices,
  said,
  kept,
  ask,
  onEnd,
  onClose,
}: {
  entry: Provider;
  prices: string;
  said: MessageKey | null; // why it was opened again, if it was
  kept: { maxCost: number; key: string } | null;
  // null: the page was left, or the dialog closed, meanwhile. `over` gives the request up once the dialog is closed.
  ask: (maxCost: number, key: string, again: boolean, over: AbortSignal) => Promise<Outcome | null>;
  onEnd: (outcome: Outcome) => void;
  onClose: () => void;
}) {
  const text = useText();
  const form = useId();
  const [entered, setEntered] = useState(kept ? String(kept.maxCost) : '0.01');
  const [locked, setLocked] = useState(kept !== null);
  const [problem, setProblem] = useState<'bad' | 'short' | null>(null);
  const [note, setNote] = useState(said);
  const sent = useRef(kept); // this confirmation's request
  const waiting = useRef(false); // its answer is awaited
  const unsure = useRef(kept !== null); // no answer said whether it was queued: it is sent again as it was
  const over = useRef(false); // an answer was handed to the page: nothing more is sent from this dialog
  // The dialog is open: closed, what it sent is given up, and an answer that comes then is not its.
  const open = useRef(new AbortController());
  useEffect(() => {
    const life = new AbortController();
    open.current = life;
    return () => life.abort();
  }, []);
  // A refused amount takes the focus, so its error is seen and read out (as in the cloud model dialog).
  const [refusals, setRefusals] = useState(0);
  useEffect(() => {
    if (refusals > 0) document.getElementById(form)?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
  }, [refusals, form]);
  const refuse = (why: 'bad' | 'short') => {
    setProblem(why);
    setRefusals((count) => count + 1);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (waiting.current || over.current) return; // the same request's answer is awaited: nothing more is sent
    if (sent.current === null) {
      const maxCost = amount(entered);
      if (maxCost === undefined) return refuse('bad');
      sent.current = { maxCost, key: newKey() };
      setEntered(entered.trim());
      setLocked(true);
    }
    const request = sent.current;
    waiting.current = true;
    setProblem(null);
    void ask(request.maxCost, request.key, unsure.current, open.current.signal).then((outcome) => {
      waiting.current = false;
      if (outcome === null) return; // the page left, or this dialog closed, meanwhile
      if (outcome === 'short') {
        // A sure answer: this confirmation is over, and its key is not used again.
        sent.current = null;
        unsure.current = false;
        setLocked(false);
        setNote(null);
        refuse('short');
      } else if (outcome === 'unknown') {
        unsure.current = true;
        setNote('settings.models.probe.unknown');
      } else {
        over.current = true;
        onEnd(outcome);
      }
    });
  };
  return (
    <Dialog
      title={text('settings.models.probe.title', { name: entry.name })}
      onClose={onClose}
      actions={
        <>
          <Button onClick={onClose}>{text('common.cancel')}</Button>
          <Button type="submit" form={form} variant="primary">
            {text('settings.models.test')}
          </Button>
        </>
      }
    >
      <form id={form} className="stack" onSubmit={submit} noValidate>
        <dl className="kv">
          <dt>{text('settings.models.model_name')}</dt>
          <dd className="scope">{entry.model_name}</dd>
          <dt>{text('settings.models.probe.endpoint')}</dt>
          <dd className="scope">{entry.base_url}</dd>
          <dt>{text('settings.models.probe.prices')}</dt>
          <dd>{prices}</dd>
        </dl>
        <Field
          label={text('settings.models.probe.max_cost')}
          mono
          inputMode="decimal"
          autoComplete="off"
          value={entered}
          readOnly={locked}
          help={text('settings.models.probe.note')}
          error={
            problem !== null &&
            text(problem === 'bad' ? 'settings.models.probe.bad_max' : 'settings.models.probe.short')
          }
          onChange={(event) => locked || setEntered(event.target.value)}
        />
        {note !== null && (
          <p className="note note--warn" role="alert">
            {text(note)}
          </p>
        )}
      </form>
    </Dialog>
  );
}
