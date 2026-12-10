// The preview of a save of more than batch_preview_threshold items (T003, ADR-082 point 2), or of one with files the
// server did not take (T033, ADR-083 point 5): how many are new, already saved, repeated (and not supported, when
// some are), then each item in the save's order, then each file not taken and why. Saving sends what was previewed
// (nothing when there is nothing to save); cancelling sends nothing and leaves the bar as it was.
import { bytes, counted, type PreviewItem } from './batch.ts';
import { useText } from './I18nProvider.tsx';
import { Button } from './ui/Button.tsx';
import { Dialog } from './ui/Dialog.tsx';
import { Pill, type PillTone } from './ui/Pill.tsx';
import { Row, RowList } from './ui/RowList.tsx';
import { markFor, TypeMark } from './ui/TypeMark.tsx';
import { FILE_MAX_BYTES } from './uploads.ts';

/** A file the server did not take: its name, and whether for its size or for anything else of it. */
export interface Unsupported {
  name: string;
  why: 'type' | 'size';
}

const ORDER = ['new', 'existing', 'repeated'] as const;
const TONE: Record<PreviewItem['status'], PillTone> = { new: 'ok', existing: 'info', repeated: 'plain' };

export function BatchPreview({
  items,
  unsupported = [],
  onSave,
  onCancel,
}: {
  items: PreviewItem[];
  unsupported?: Unsupported[];
  onSave: () => void;
  onCancel: () => void;
}) {
  const text = useText();
  const counts = counted(items);
  const label = (status: PreviewItem['status']) => text(`batch.preview.${status}`);
  return (
    <Dialog
      wide
      title={text('batch.preview.title')}
      onClose={onCancel}
      actions={
        <>
          <Button onClick={onCancel}>{text('common.cancel')}</Button>
          <Button variant="primary" onClick={onSave} disabled={items.length === 0}>
            {text('batch.preview.confirm', { count: items.length })}
          </Button>
        </>
      }
    >
      <p className="muted">{text('batch.preview.lead', { count: items.length })}</p>
      <dl className="batch__counts">
        {ORDER.map((status) => (
          <div key={status} className="stat">
            <dt className="stat__label">{label(status)}</dt>
            <dd className="num">{counts[status]}</dd>
          </div>
        ))}
        {unsupported.length > 0 && (
          <div className="stat">
            <dt className="stat__label">{text('batch.preview.unsupported')}</dt>
            <dd className="num">{unsupported.length}</dd>
          </div>
        )}
      </dl>
      <RowList flush>
        {items.map((item, at) => {
          const mark = markFor(item.resource_type, item.resource_subtype);
          return (
            <Row
              // the save's order is the items' only key: two can be alike in every field
              key={at}
              mark={mark && <TypeMark type={mark} />}
              title={item.title ?? ''}
              meta={<Pill tone={TONE[item.status]}>{label(item.status)}</Pill>}
            />
          );
        })}
        {unsupported.map((file, at) => (
          <Row
            // after the items, in the bar's order: two files can share a name
            key={`unsupported-${at}`}
            title={file.name}
            sub={
              file.why === 'size'
                ? text('batch.unsupported.size', { limit: bytes(FILE_MAX_BYTES) })
                : text('batch.unsupported.type')
            }
            meta={<Pill tone="warn">{text('batch.preview.unsupported')}</Pill>}
          />
        ))}
      </RowList>
    </Dialog>
  );
}
