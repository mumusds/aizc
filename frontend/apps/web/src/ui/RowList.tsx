import type { ReactNode } from 'react';
import { follow } from '../router.ts';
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
  href?: string | undefined; // given, the title and summary open this page of the app (an item's reader)
}

/**
 * A row: its mark (or its empty place), then title, summary and foot, then meta on the right; `false` is nothing. With
 * `href`, its title and summary are a link to that page; an option's link is left out of the Tab order, the option
 * being reached from its field by the arrow keys (ADR-077).
 */
export function Row({ mark, title, sub, foot, meta, id, selected, href }: RowProps) {
  const head = (
    <>
      <div className="row__title">{title}</div>
      {shows(sub) && <p className="row__sub">{sub}</p>}
    </>
  );
  return (
    <li
      className={classes('row', selected && 'row--active')}
      id={id}
      role={selected === undefined ? undefined : 'option'}
      aria-selected={selected}
    >
      {shows(mark) ? mark : <span />}
      <div className="row__body">
        {href === undefined ? (
          head
        ) : (
          <a
            className="row__link"
            href={href}
            tabIndex={selected === undefined ? undefined : -1}
            onClick={(event) => follow(event, href)}
          >
            {head}
          </a>
        )}
        {shows(foot) && <div className="row__foot">{foot}</div>}
      </div>
      {shows(meta) && <div className="row__meta">{meta}</div>}
    </li>
  );
}
