import type { MouseEvent } from 'react';
import type { Color } from './annotations.ts';
import { useText } from './I18nProvider.tsx';
import { COLOR_NAMES } from './Notes.tsx';
import { Button } from './ui/Button.tsx';

const PAINTED: readonly Color[] = ['yellow', 'green', 'blue', 'pink'];

interface Props {
  placing: boolean; // a note waits to be placed again: it can go here
  onColor: (color: Color) => void;
  onNote: () => void;
  onPlace: () => void;
}

/** A press on a button leaves the selection as it is (the browser would move it to the button). */
const keep = (event: MouseEvent) => event.preventDefault();

/**
 * The toolbar of a selection in the text (T027, ADR-079 points 4, 5): a highlight in each colour, a note, and, for a
 * note waiting to be placed again, “Place here”.
 */
export function Toolbar({ placing, onColor, onNote, onPlace }: Props) {
  const text = useText();
  return (
    <div className="toolbar" role="toolbar" aria-label={text('reader.highlight.toolbar')}>
      {PAINTED.map((color) => (
        <button
          key={color}
          type="button"
          className="toolbar__color"
          aria-label={text('reader.highlight.with', { color: text(COLOR_NAMES[color]) })}
          onMouseDown={keep}
          onClick={() => onColor(color)}
        >
          <span className={`swatch-dot hl hl--${color}`} aria-hidden="true" />
        </button>
      ))}
      <Button small onMouseDown={keep} onClick={onNote}>
        {text('reader.annotation.add')}
      </Button>
      {placing && (
        <Button small variant="primary" onMouseDown={keep} onClick={onPlace}>
          {text('reader.annotation.place_here')}
        </Button>
      )}
    </div>
  );
}
