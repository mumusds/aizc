import type { ReactNode } from 'react';
import { classes, shows } from './classes.ts';

/** docs/39 §2 and §5: content is a list of rows separated by hairlines, not a grid of identical cards. */
export function RowList({
  flush = false,
  id,
  label,
  children,
}: {
  flush?: boolean;
  id?: string;
  label?: string; // given, the list is a listbox whose rows a field moves through (aria-activedescendant)
  children: ReactNode;
}) {
  return (
    <ul
      className={classes('list', flush && 'list--flush')}
      id={id}
      role={label ? 'listbox' : undefined}
      aria-label={label}
    >
      {children}
    </ul>
  );
}

interface RowProps {
  mark?: ReactNode; // a TypeMark, or a checkbox when rows are chosen
  title: ReactNode;
  sub?: ReactNode; // the summary, at most two lines
  foot?: ReactNode; // tags, source, state
  meta?: ReactNode; // on the right: time, counts
  id?: string;
  selected?: boolean; // given, the row is an option of a listbox, chosen or not
}

/** A row: its mark (or its empty place), then title, summary and foot, then meta on the right; `false` is nothing. */
export function Row({ mark, title, sub, foot, meta, id, selected }: RowProps) {
  return (
    <li
      className={classes('row', selected && 'row--active')}
      id={id}
      role={selected === undefined ? undefined : 'option'}
      aria-selected={selected}
    >
      {shows(mark) ? mark : <span />}
      <div className="row__body">
        <div className="row__title">{title}</div>
        {shows(sub) && <p className="row__sub">{sub}</p>}
        {shows(foot) && <div className="row__foot">{foot}</div>}
      </div>
      {shows(meta) && <div className="row__meta">{meta}</div>}
    </li>
  );
}
