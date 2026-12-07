import { type FormEvent, useEffect, useId, useState } from 'react';
import { useText } from './I18nProvider.tsx';
import type { MessageKey } from './i18n.ts';
import type { HostModel, Provider } from './modelSaves.ts';
import { Button } from './ui/Button.tsx';
import { Dialog } from './ui/Dialog.tsx';
import { Field } from './ui/Field.tsx';

// ADR-042 point 4, ADR-036 point 3: a price is US dollars per million tokens, from 0 to 10,000 with at most four
// decimals, or none (not known). Such a literal reads the same as a double and as a decimal, and JSON writes the
// number back without an exponent (the smallest, 0.0001, included).
const PRICE = /^\d+(\.\d{1,4})?$/;
const PRICE_MOST = 10_000;
// AIProviderWrite's lengths (contracts/openapi.yaml), in code points (an emoji is one, not two as for maxlength): what
// is longer is not let in, rather than refused on saving.
const NAME_MOST = 100;
const MODEL_MOST = 200;
const URL_MOST = 2000;
const KEY_MOST = 4096;
// The spaces before a value are left out as it is entered (they would go when it is saved), so they take none of its
// characters: a value pasted with a space before it, as long as allowed, is kept whole.
const fit = (value: string, most: number) => [...value.trimStart()].slice(0, most).join('');

/** The price the field holds: null when it is left empty (not known), undefined when it is not a price allowed. */
export function price(entered: string): number | null | undefined {
  const value = entered.trim();
  if (value === '') return null;
  return PRICE.test(value) && Number(value) <= PRICE_MOST ? Number(value) : undefined;
}

/**
 * What the cloud model dialog gives: the fields of the entry, and its key: left out to keep the one stored (or none,
 * for a new entry), an empty string to delete it, any other string to replace it.
 */
export interface Remote {
  name: string;
  base_url: string;
  model_name: string;
  input_price: number | null;
  output_price: number | null;
  api_key?: string;
}

type Problem = 'name' | 'model' | 'url' | 'input' | 'output';
const SAYS: Record<Problem, MessageKey> = {
  name: 'settings.models.need_name',
  model: 'settings.models.need_name',
  url: 'settings.models.need_https',
  input: 'settings.models.bad_price',
  output: 'settings.models.bad_price',
};

/**
 * Adding a cloud model, or editing one (`entry`), as the prototype's remoteDialog: the checks run in its order and the
 * first that fails is said at its field. An address left as it was is not checked again (a fake entry has none, an http
 * entry without a key may change only its name or prices); a new or changed one must start with https://, and so must
 * the address of an entry that keeps or gets a key (ADR-036 point 1).
 */
export function RemoteDialog({
  entry,
  onSave,
  onClose,
}: {
  entry: Provider | null;
  onSave: (remote: Remote) => void;
  onClose: () => void;
}) {
  const text = useText();
  const form = useId();
  const [name, setName] = useState(entry?.name ?? '');
  const [url, setUrl] = useState(entry?.base_url ?? 'https://');
  const [model, setModel] = useState(entry?.model_name ?? '');
  // A key is shown never again: the field starts empty, and empty keeps the one stored.
  const [key, setKey] = useState('');
  const [drop, setDrop] = useState(false);
  const [input, setInput] = useState(entry?.input_price == null ? '' : String(entry.input_price));
  const [output, setOutput] = useState(entry?.output_price == null ? '' : String(entry.output_price));
  const [problem, setProblem] = useState<Problem | null>(null);
  // Each refused submit: its field, once marked, takes the focus. The dialog's body scrolls to it, and the error that
  // describes it is read out with it (from the button, neither would be seen or heard).
  const [refusals, setRefusals] = useState(0);
  useEffect(() => {
    if (refusals > 0) document.getElementById(form)?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
  }, [refusals, form]);
  const stored = entry?.api_key_configured === true;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    // A key pasted with spaces or a line end around it is the key; only spaces are no key (the stored one is kept).
    const typed = drop ? '' : key.trim();
    const keyed = typed !== '' || (stored && !drop);
    // An address left as it was goes back as it was; a new one, without the spaces pasted around it.
    const kept = entry !== null && url === entry.base_url;
    const address = kept ? url : url.trim();
    const inputPrice = price(input);
    const outputPrice = price(output);
    const found: Problem | null =
      name.trim() === ''
        ? 'name'
        : model.trim() === ''
          ? 'model'
          : (!kept || keyed) && !address.startsWith('https://')
            ? 'url'
            : inputPrice === undefined
              ? 'input'
              : outputPrice === undefined
                ? 'output'
                : null;
    if (found !== null || inputPrice === undefined || outputPrice === undefined) {
      setProblem(found);
      setRefusals((count) => count + 1);
      return;
    }
    onClose();
    onSave({
      name: name.trim(),
      base_url: address,
      model_name: model.trim(),
      input_price: inputPrice,
      output_price: outputPrice,
      ...(drop ? { api_key: '' } : typed !== '' ? { api_key: typed } : {}),
    });
  };
  const error = (field: Problem) => problem === field && text(SAYS[field]);
  return (
    <Dialog
      title={text(entry ? 'settings.models.edit_remote' : 'settings.models.add_remote')}
      onClose={onClose}
      actions={
        <>
          <Button onClick={onClose}>{text('common.cancel')}</Button>
          <Button type="submit" form={form} variant="primary">
            {text(entry ? 'common.save' : 'settings.models.add')}
          </Button>
        </>
      }
    >
      <form id={form} className="stack" onSubmit={submit} noValidate>
        <Field
          label={text('settings.models.name')}
          value={name}
          autoComplete="off"
          error={error('name')}
          onChange={(event) => setName(fit(event.target.value, NAME_MOST))}
        />
        <Field
          label={text('settings.models.endpoint')}
          mono
          value={url}
          autoComplete="off"
          spellCheck={false}
          error={error('url')}
          onChange={(event) => setUrl(fit(event.target.value, URL_MOST))}
        />
        <Field
          label={text('settings.models.model_name')}
          mono
          value={model}
          autoComplete="off"
          spellCheck={false}
          error={error('model')}
          onChange={(event) => setModel(fit(event.target.value, MODEL_MOST))}
        />
        <Field
          label={text('settings.models.api_key')}
          type="password"
          value={key}
          autoComplete="off"
          help={text(stored ? 'settings.models.key_kept' : 'settings.models.key_new')}
          onChange={(event) => setKey(fit(event.target.value, KEY_MOST))}
        />
        {stored && (
          <div className="checks">
            <label>
              <input type="checkbox" checked={drop} onChange={(event) => setDrop(event.target.checked)} />
              {text('settings.models.key_delete')}
            </label>
          </div>
        )}
        <Field
          label={text('settings.models.input_price')}
          mono
          inputMode="decimal"
          autoComplete="off"
          value={input}
          error={error('input')}
          onChange={(event) => setInput(event.target.value)}
        />
        <Field
          label={text('settings.models.output_price')}
          mono
          inputMode="decimal"
          autoComplete="off"
          value={output}
          help={text('settings.models.price_note')}
          error={error('output')}
          onChange={(event) => setOutput(event.target.value)}
        />
      </form>
    </Dialog>
  );
}

const ROLE: Record<HostModel['role'], MessageKey> = {
  generation: 'settings.models.role.generation',
  embedding: 'settings.models.role.embedding',
  rerank: 'settings.models.role.rerank',
};

/**
 * Adding a model the instance runs (the prototype's prov.host): one of those no entry had yet when the dialog opened
 * (the options stay those, so the one chosen stays the one added), each option its role, model, adapter and address,
 * so two of the same name tell apart. The name may be left empty: the model's is taken.
 */
export function HostDialog({
  left,
  onSave,
  onClose,
}: {
  left: HostModel[];
  onSave: (model: HostModel, name: string) => void;
  onClose: () => void;
}) {
  const text = useText();
  const form = useId();
  const choice = useId();
  const [models] = useState(left);
  const [index, setIndex] = useState(0);
  const [name, setName] = useState('');
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const model = models[index];
    onClose();
    // A model's name may be longer than an entry's (200 characters to 100): the name taken from it is cut to fit, and
    // is otherwise the model's as listed (the prototype's h.model), spaces and all.
    if (model) onSave(model, name.trim() || [...model.model_name].slice(0, NAME_MOST).join(''));
  };
  return (
    <Dialog
      title={text('settings.models.add_host')}
      onClose={onClose}
      actions={
        <>
          <Button onClick={onClose}>{text('common.cancel')}</Button>
          <Button type="submit" form={form} variant="primary">
            {text('settings.models.add')}
          </Button>
        </>
      }
    >
      <form id={form} className="stack" onSubmit={submit} noValidate>
        <div className="field">
          <label htmlFor={choice}>{text('settings.models.host_model')}</label>
          <select
            id={choice}
            className="input"
            value={index}
            onChange={(event) => setIndex(Number(event.target.value))}
          >
            {models.map((each, at) => (
              <option key={at} value={at}>
                {text('settings.models.host_option', {
                  role: text(ROLE[each.role]),
                  model: each.model_name,
                  adapter: each.provider_type,
                  address: each.base_url,
                })}
              </option>
            ))}
          </select>
        </div>
        <Field
          label={text('settings.models.name')}
          value={name}
          autoComplete="off"
          placeholder={text('settings.models.name_default')}
          onChange={(event) => setName(fit(event.target.value, NAME_MOST))}
        />
      </form>
    </Dialog>
  );
}
