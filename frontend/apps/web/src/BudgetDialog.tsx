import { type FormEvent, useId, useState } from 'react';
import { useText } from './I18nProvider.tsx';
import { Button } from './ui/Button.tsx';
import { Dialog } from './ui/Dialog.tsx';
import { Field } from './ui/Field.tsx';

// ADR-030 point 1: a daily budget is an amount of US dollars from 0 to 1,000,000 with at most two decimals, or none.
// Such a literal reads the same as a double and as a decimal, and JSON writes the number back without an exponent.
const AMOUNT = /^\d+(\.\d{1,2})?$/;
const MOST = 1_000_000;

/** The budget the field holds: null when it is left empty (no budget), undefined when it is not an amount allowed. */
export function amount(entered: string): number | null | undefined {
  const value = entered.trim();
  if (value === '') return null;
  return AMOUNT.test(value) && Number(value) <= MOST ? Number(value) : undefined;
}

/**
 * The daily budget dialog (the prototype's): Enter and Save check the amount the same way. A wrong amount says so and
 * keeps the budget as it is; a right one closes the dialog and is saved.
 */
export function BudgetDialog({
  budget,
  onSave,
  onClose,
}: {
  budget: number | null;
  onSave: (budget: number | null) => void;
  onClose: () => void;
}) {
  const text = useText();
  const form = useId();
  const [entered, setEntered] = useState(budget === null ? '' : String(budget));
  const [wrong, setWrong] = useState(false);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const value = amount(entered);
    if (value === undefined) return setWrong(true);
    onClose();
    onSave(value);
  };
  return (
    <Dialog
      title={text('settings.models.budget')}
      onClose={onClose}
      actions={
        <>
          <Button onClick={onClose}>{text('common.cancel')}</Button>
          <Button type="submit" form={form} variant="primary">
            {text('common.save')}
          </Button>
        </>
      }
    >
      <form id={form} className="stack" onSubmit={submit} noValidate>
        <Field
          label={text('settings.models.dollars')}
          mono
          inputMode="decimal"
          autoComplete="off"
          value={entered}
          help={text('settings.models.budget_note')}
          error={wrong && text('settings.models.bad_budget')}
          onChange={(event) => setEntered(event.target.value)}
        />
      </form>
    </Dialog>
  );
}
