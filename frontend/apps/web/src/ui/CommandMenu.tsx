import { useRef } from 'react';
import { type Command, normalise } from '../../../../packages/command-core/src/commands.ts';
import { useLocale, useText } from '../I18nProvider.tsx';

interface Props {
  id: string; // the list's id: the command bar's field points at it (aria-controls) and at the active option
  word: string; // the command word typed so far, as typed: the part of each key it matches is marked
  commands: readonly Command[]; // what the word calls up, in order (command-core's matchCommands)
  active: number;
  onPick: (command: Command) => void;
}

/** The option's id for the field's aria-activedescendant. */
export const optionId = (menu: string, index: number) => `${menu}-${index}`;

/** A command's name in the interface language: what picking it writes after the `/`. */
export const nameOf = (command: Command, locale: string) => (locale === 'en' ? command.name_en : command.name_zh);

/**
 * docs/31 §2 command menu (w02-command-menu): the commands the word calls up, each with its name, the keys it answers
 * to (the part the word matches marked), what it does and whether it saves or finds; the active one highlighted. With
 * none, one line says Enter takes the text as it is. The footer names the keys. The list comes from the registry
 * (contracts/commands.json), nothing is written here.
 */
export function CommandMenu({ id, word, commands, active, onPick }: Props) {
  const text = useText();
  const { locale } = useLocale();
  // As the word is compared with the keys, to mark the part each key shares; with no options, nothing to mark (and a
  // word too long for any key is not folded through).
  const typed = commands.length > 0 ? normalise(word) : '';
  // The option the main-button press now going on went to: its click is that press's, already handled (or declined,
  // while an input method composed), so only a click with no press before it chooses. The press ends with the next
  // release anywhere; the click a release makes comes in the same task, so the note is cleared just after it.
  const pressed = useRef<string | null>(null);
  const notePress = (id: string) => {
    pressed.current = id;
    window.addEventListener(
      'mouseup',
      () =>
        setTimeout(() => {
          pressed.current = null;
        }, 0),
      { once: true },
    );
  };
  return (
    <div className="menu">
      <ul className="menu__list" id={id} role="listbox" aria-label={text('command.label')}>
        {commands.map((command, index) => {
          // In English the Chinese name is one of the keys shown; in Chinese it is the name itself.
          const keys = [...(locale === 'en' ? [command.name_zh] : []), ...command.aliases];
          return (
            <li
              key={command.id}
              id={optionId(id, index)}
              className="menu__item"
              role="option"
              aria-selected={index === active}
              // A press of the main button, not a click: the field keeps the focus. Another button (a context menu, a
              // middle press) chooses nothing.
              onMouseDown={(event) => {
                if (event.button !== 0) return;
                event.preventDefault();
                notePress(command.id);
                onPick(command);
              }}
              // Activated without a press (assistive technology sends a click alone): the same choice. A click that
              // ends a press is that press's, and chooses nothing more.
              onClick={() => {
                if (pressed.current === command.id) return;
                onPick(command);
              }}
            >
              <span className="menu__name">{nameOf(command, locale)}</span>
              <span className="menu__alias">
                {keys.map((key) => (
                  <span key={key} className="menu__key">
                    {typed && key.startsWith(typed) ? (
                      <>
                        <mark>{key.slice(0, typed.length)}</mark>
                        {key.slice(typed.length)}
                      </>
                    ) : (
                      key
                    )}
                  </span>
                ))}
              </span>
              <span className="menu__desc">{locale === 'en' ? command.description_en : command.description_zh}</span>
              <span className="menu__dir">{text(`command.direction.${command.direction}`)}</span>
            </li>
          );
        })}
        {commands.length === 0 && <li className="menu__item menu__item--none">{text('command.menu.none')}</li>}
      </ul>
      <div className="menu__foot">
        <span>
          <kbd className="kbd">{text('key.up')}</kbd> <kbd className="kbd">{text('key.down')}</kbd>{' '}
          {text('command.menu.move')}
        </span>
        <span>
          <kbd className="kbd">{text('key.enter')}</kbd> <kbd className="kbd">{text('key.tab')}</kbd>{' '}
          {text('command.menu.select')}
        </span>
        <span>
          <kbd className="kbd">{text('key.escape')}</kbd> {text('command.menu.close')}
        </span>
      </div>
    </div>
  );
}
