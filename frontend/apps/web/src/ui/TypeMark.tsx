import { useText } from '../I18nProvider.tsx';
import { classes } from './classes.ts';

/** The resource types and subtypes that have a mark (contracts/i18n mark.*), with the colour each one takes. */
const HUES = {
  project: 'project',
  article: 'article',
  'website.bookmark': 'website',
  'website.video': 'website',
  document: 'document',
  'note.memo': 'note',
  'note.snippet': 'note',
  image: 'image',
  secret: 'secret',
} as const;
export type MarkedType = keyof typeof HUES;
export const MARKED_TYPES = Object.keys(HUES) as MarkedType[];

/** A resource's mark: its subtype's when that has one, else its type's; none for a type without a mark (or none). */
export function markFor(type: string | null, subtype: string | null): MarkedType | null {
  const marked = (name: string): name is MarkedType => (MARKED_TYPES as readonly string[]).includes(name);
  const sub = type && subtype ? `${type}.${subtype}` : '';
  return marked(sub) ? sub : type && marked(type) ? type : null;
}

/**
 * docs/39 §5 type mark: one character in the type's colour (源, 页 …; a letter in English). The colour never says it
 * alone (docs/39 §8), and neither does the character: the mark is an image named by the type's full name.
 */
export function TypeMark({ type, small = false }: { type: MarkedType; small?: boolean }) {
  const text = useText();
  return (
    <span
      className={classes('mark', `mark--${HUES[type]}`, small && 'mark--sm')}
      role="img"
      aria-label={text(`type.${type}`)}
    >
      <span aria-hidden="true">{text(`mark.${type}`)}</span>
    </span>
  );
}
