// The slash commands (docs/31 §2, decision D05): contracts/commands.json is their only source, read here as the
// build reads it, so no list of commands is written by hand. The rules are those of docs/31 §2.1, the same as the
// API's (backend/app/commands.py); contracts/vectors/command_match.json checks both.
import registry from '../../../../contracts/commands.json' with { type: 'json' };

/** A command as the registry has it; TypeScript checks the registry has these fields. */
export interface Command {
  id: string;
  name_zh: string;
  name_en: string;
  aliases: readonly string[];
  direction: 'save' | 'find' | 'both';
  mode: string;
  description_zh: string;
  description_en: string;
  empty_action: string | null;
  accepts_files?: readonly string[];
}

export const COMMANDS: readonly Command[] = registry.commands as readonly Command[];
export const TRIGGER: string = registry.trigger;

/** What a command word is compared with: its Chinese name and its aliases. */
export const keysOf = (command: Command): readonly string[] => [command.name_zh, ...command.aliases];

/** A command word as it is compared: NFKC-normalised and lower-cased. */
const normalise = (word: string) => word.normalize('NFKC').toLowerCase();

/**
 * The commands a command word calls up, in menu order: those with a key equal to the word first, then the others whose
 * key starts with it, in the registry's order. `/` alone (an empty word) lists them all.
 */
export function matchCommands(word: string): Command[] {
  const w = normalise(word);
  if (w === '') return [...COMMANDS];
  const exact = COMMANDS.filter((command) => keysOf(command).includes(w));
  const prefix = COMMANDS.filter(
    (command) => !exact.includes(command) && keysOf(command).some((key) => key.startsWith(w)),
  );
  return [...exact, ...prefix];
}

/** The command whose name or alias the word is exactly (docs/31 §2.1 rule 7: Enter then runs it), if any. */
export function exactCommand(word: string): Command | undefined {
  const w = normalise(word);
  return COMMANDS.find((command) => keysOf(command).includes(w));
}

const PATTERN = new RegExp(registry.parse.pattern);

export interface Parsed {
  command: string | null; // the command chosen: the first the word calls up
  unknown: boolean; // a command word that calls up none: the whole text goes on as ordinary input
  rest: string; // what follows the command word, or the whole text when no command is chosen
}

/** Submitted input: a command word that matches takes the first command it calls up, as Enter or Space would. */
export function parseCommand(text: string): Parsed {
  const found = PATTERN.exec(text);
  if (!found) return { command: null, unknown: false, rest: text };
  const word = found[1] ?? '';
  const rest = found[2] ?? '';
  if (word === '') return { command: null, unknown: false, rest };
  const [first] = matchCommands(word);
  if (!first) return { command: null, unknown: true, rest: text };
  return { command: first.id, unknown: false, rest: rest.trim() };
}
