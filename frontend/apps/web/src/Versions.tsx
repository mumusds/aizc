import { useLocale, useText } from './I18nProvider.tsx';
import { Button } from './ui/Button.tsx';
import { Pill } from './ui/Pill.tsx';

/** A version of an item's text (the contract's VersionInfo). */
export interface VersionInfo {
  id: string;
  created_at: string;
  parser_version: string;
  content_hash: string;
  is_current: boolean;
}

/** When a version was made, in the interface's language: its date and time. */
export function useWhen(): (at: string) => string {
  const { locale } = useLocale();
  const format = new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'short' });
  return (at) => format.format(new Date(at));
}

interface Props {
  versions: readonly VersionInfo[] | null; // null: not read
  shown: string; // the version whose text is shown
  onView: (id: string) => void;
}

/**
 * The side column's versions (T027, ADR-079 point 6), in the order listContentVersions gives them (newest first), each
 * with its date and time and its parser; the current one marked, the others with View (pressed: the one shown). A list
 * not read: the heading only.
 */
export function Versions({ versions, shown, onView }: Props) {
  const text = useText();
  const when = useWhen();
  return (
    <section className="aside__versions">
      <h3>{text('reader.versions')}</h3>
      {versions?.map((version) => (
        <div className="mini" key={version.id}>
          <div className="mini__body">
            <time dateTime={version.created_at}>{when(version.created_at)}</time>
            <small className="mono">{version.parser_version}</small>
          </div>
          {version.is_current ? (
            <Pill>{text('reader.version.current')}</Pill>
          ) : (
            <Button small variant="ghost" aria-pressed={version.id === shown} onClick={() => onView(version.id)}>
              {text('reader.version.view')}
            </Button>
          )}
        </div>
      ))}
    </section>
  );
}
