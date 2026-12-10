import { type FormEvent, useId, useState } from 'react';
import { type Annotation, type Color, COLORS } from './annotations.ts';
import { useText } from './I18nProvider.tsx';
import type { MessageKey } from './i18n.ts';
import { Button } from './ui/Button.tsx';
import { Dialog } from './ui/Dialog.tsx';

export const COLOR_NAMES: Record<Color, MessageKey> = {
  yellow: 'reader.color.yellow',
  green: 'reader.color.green',
  blue: 'reader.color.blue',
  pink: 'reader.color.pink',
  none: 'reader.color.none',
};

interface Props {
  notes: readonly Annotation[];
  version: string; // the version shown: its notes are listed
  painted: ReadonlySet<string>; // the notes found in the text, which can be gone to
  onGo: (id: string) => void;
  onEdit: (id: string) => void;
  onDelete: (note: Annotation) => void;
  placing: string | null; // the note waiting to be placed where the selection is
  onPlace: (id: string) => void;
  onViewVersion: (version: string) => void; // a waiting note's own version, read only
}

/** A note's colour, as its highlight is painted. */
const Swatch = ({ color }: { color: Color }) => <span className={`swatch-dot hl hl--${color}`} aria-hidden="true" />;

/** Delete a note (the prototype's ×): at once, as in the prototype. */
function Remove({ onClick }: { onClick: () => void }) {
  const text = useText();
  return (
    <button type="button" className="tag__x" aria-label={text('reader.annotation.delete')} onClick={onClick}>
      <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M6 6l12 12M18 6L6 18" />
      </svg>
    </button>
  );
}

/**
 * The side column's notes (T027, ADR-079 points 3, 5, 6; the prototype's “批注”): those anchored on the current
 * version, in the order they were made, each with its colour, its quote (which goes to it in the text shown), its note,
 * Edit and Delete; then those waiting to be placed again, each with Place again, the version it was on (read only) and
 * Delete.
 */
export function Notes({ notes, version, painted, onGo, onEdit, onDelete, placing, onPlace, onViewVersion }: Props) {
  const text = useText();
  // A note waiting to be placed again (needs_action) stays on the version it was on (ADR-078): never this one.
  const here = notes.filter((note) => note.anchor.version_id === version);
  const waiting = notes.filter((note) => note.anchor_state === 'needs_action');
  return (
    <section>
      <h3>{text('reader.annotations')}</h3>
      {here.length === 0 && <p className="aside__hint">{text('reader.annotations.empty')}</p>}
      {here.map((note) => (
        <div className="mini" key={note.id}>
          <Swatch color={note.anchor.color} />
          <div className="mini__body">
            <button
              type="button"
              className="mini__quote"
              disabled={!painted.has(note.id)}
              onClick={() => onGo(note.id)}
            >
              <q>{note.anchor.quote}</q>
            </button>
            {note.anchor.note !== '' && <small>{note.anchor.note}</small>}
          </div>
          <Button small variant="ghost" onClick={() => onEdit(note.id)}>
            {text('reader.annotation.edit')}
          </Button>
          <Remove onClick={() => onDelete(note)} />
        </div>
      ))}
      {waiting.length > 0 && (
        <section className="aside__waiting">
          <h4 className="aside__sub">{text('reader.annotation.needs_action')}</h4>
          <p className="aside__hint">
            {text(placing === null ? 'reader.annotation.needs_action_help' : 'reader.annotation.place_help')}
          </p>
          {waiting.map((note) => (
            <div className="mini" key={note.id}>
              <Swatch color={note.anchor.color} />
              <div className="mini__body">
                <q>{note.anchor.quote}</q>
                {note.anchor.note !== '' && <small>{note.anchor.note}</small>}
              </div>
              <Button small variant="ghost" aria-pressed={note.id === placing} onClick={() => onPlace(note.id)}>
                {text('reader.annotation.place')}
              </Button>
              <Button small variant="ghost" onClick={() => onViewVersion(note.anchor.version_id)}>
                {text('reader.annotation.view_version')}
              </Button>
              <Remove onClick={() => onDelete(note)} />
            </div>
          ))}
        </section>
      )}
    </section>
  );
}

interface DialogProps {
  title: string;
  quote: string;
  note: string;
  color: Color;
  required: boolean; // a note added must say something (the prototype's “写点什么”); one edited may be emptied
  busy: boolean;
  failed: boolean;
  onSave: (note: string, color: Color) => void;
  onClose: () => void;
}

/** A note's text and colour (ADR-079 points 3, 4): Cancel and Save; a failure says so and keeps what was written. */
export function NoteDialog({ title, quote, note, color, required, busy, failed, onSave, onClose }: DialogProps) {
  const text = useText();
  const id = useId();
  const [written, setWritten] = useState(note);
  const [chosen, setChosen] = useState(color);
  const [empty, setEmpty] = useState(false);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (required && written.trim() === '') {
      setEmpty(true);
      return;
    }
    onSave(required ? written.trim() : written, chosen);
  };
  return (
    <Dialog
      title={title}
      onClose={onClose}
      actions={
        <>
          <Button onClick={onClose} disabled={busy}>
            {text('common.cancel')}
          </Button>
          <Button type="submit" form={id} variant="primary" disabled={busy}>
            {text('common.save')}
          </Button>
        </>
      }
    >
      <form id={id} className="stack" onSubmit={submit} noValidate>
        <p className="muted">
          <q>{quote}</q>
        </p>
        <div className="field">
          <label htmlFor={`${id}-note`}>{text('reader.annotation.note')}</label>
          <textarea
            id={`${id}-note`}
            className="input"
            rows={3}
            value={written}
            readOnly={busy}
            aria-invalid={empty ? true : undefined}
            aria-describedby={empty ? `${id}-empty` : undefined}
            onChange={(event) => {
              setWritten(event.target.value);
              setEmpty(false);
            }}
          />
          {empty && (
            <p id={`${id}-empty`} className="field__error">
              {text('reader.annotation.required')}
            </p>
          )}
        </div>
        <fieldset className="colors" disabled={busy}>
          <legend>{text('reader.annotation.color')}</legend>
          {COLORS.map((each) => (
            <label key={each} className="colors__one">
              <input
                type="radio"
                name={`${id}-color`}
                value={each}
                checked={chosen === each}
                onChange={() => setChosen(each)}
              />
              <span className={`swatch-dot hl hl--${each}`} aria-hidden="true" />
              {text(COLOR_NAMES[each])}
            </label>
          ))}
        </fieldset>
        <p className="form__error" role="alert">
          {failed ? text('reader.annotation.failed') : ''}
        </p>
      </form>
    </Dialog>
  );
}
