// The preview of a save of more than batch_preview_threshold items (T003, ADR-082 point 2): how many are new, already
// saved, repeated, then each item in the save's order. Saving sends what was previewed; cancelling sends nothing and
// leaves the bar as it was.
import { counted, type PreviewItem } from './batch.ts';
import { useText } from './I18nProvider.tsx';
import { Button } from './ui/Button.tsx';
import { Dialog } from './ui/Dialog.tsx';
import { Pill, type PillTone } from './ui/Pill.tsx';
import { Row, RowList } from './ui/RowList.tsx';
import { markFor, TypeMark } from './ui/TypeMark.tsx';

const ORDER = ['new', 'existing', 'repeated'] as const;
const TONE: Record<PreviewItem['status'], PillTone> = { new: 'ok', existing: 'info', repeated: 'plain' };

export function BatchPreview({
  items,
  onSave,
  onCancel,
}: {
  items: PreviewItem[];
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
          <Button variant="primary" onClick={onSave}>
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
      </RowList>
    </Dialog>
  );
}
