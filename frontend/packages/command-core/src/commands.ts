// The slash commands (docs/31 §2, decision D05): contracts/commands.json is their only source, read here as the
// build reads it, so no list of commands is written by hand. The rules are those of docs/31 §2.1, the same as the
// API's (backend/app/commands.py); contracts/vectors/command_match.json checks both.
import { REGISTRY } from './registry.generated.ts';

/** A command as the registry has it, its fields and values as the contract file gives them (generated, literal). */
export type Command = (typeof REGISTRY.commands)[number];
export type CommandId = Command['id'];
export type CommandMode = Command['mode'];
export type CommandDirection = Command['direction'];

export const COMMANDS: readonly Command[] = REGISTRY.commands;
export const TRIGGER = REGISTRY.trigger;

/** What the command does with nothing after it, where it opens a view (docs/31 §2.3); commands without one have none. */
export const emptyActionOf = (command: Command): string | undefined =>
  'empty_action' in command ? command.empty_action : undefined;

/** What a command word is compared with: its Chinese name and its aliases. */
export const keysOf = (command: Command): readonly string[] => [command.name_zh, ...command.aliases];

// The characters a command word may hold: ASCII, the full-width forms of ASCII and the CJK unified ideographs of the
// Basic Multilingual Plane. NFKC maps these the same in every Unicode version, so command-core and the API (whose
// runtimes carry different versions) agree; a word with anything else calls up no command on either side.
const inRepertoire = (word: string) =>
  [...word].every((character) => {
    const code = character.codePointAt(0) ?? 0;
    return code <= 0x7f || (code >= 0xff01 && code <= 0xff5e) || (code >= 0x4e00 && code <= 0x9fff);
  });

/** A command word as it is compared (NFKC-normalised, lower-cased), or null when it holds other characters. */
const normalise = (word: string) => (inRepertoire(word) ? word.normalize('NFKC').toLowerCase() : null);

/**
 * The commands a command word calls up, in menu order: those with a key equal to the word first, then the others whose
 * key starts with it, in the registry's order. `/` alone (an empty word) lists them all.
 */
export function matchCommands(word: string): Command[] {
  const w = normalise(word);
  if (w === null) return [];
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
  return w === null ? undefined : COMMANDS.find((command) => keysOf(command).includes(w));
}

// What separates the command word from the rest, and what is trimmed from the rest: one set, the same as the API's
// (backend/app/commands.py). The registry's pattern says \s, which JavaScript and Python read differently (U+FEFF is
// space to JavaScript only, U+0085 to Python only), so both read it as this set: the union.
const SPACE = String.fromCodePoint(
  ...[0x09, 0x0a, 0x0b, 0x0c, 0x0d], // tab, line feed, vertical tab, form feed, carriage return
  ...[0x1c, 0x1d, 0x1e, 0x1f], // the four information separators: space to Python
  0x20,
  0x85, // next line: space to Python
  0xa0,
  0x1680,
  ...Array.from({ length: 11 }, (_, i) => 0x2000 + i),
  0x2028,
  0x2029,
  0x202f,
  0x205f,
  0x3000,
  0xfeff, // byte order mark: space to JavaScript
);

/** The registry's pattern with \s and \S read as SPACE and everything else; [\s\S] is any character either way. */
function spacesAsOneSet(pattern: string): string {
  const anything = '[\\s\\S]';
  return pattern
    .split(anything)
    .map((part) => part.replaceAll('\\S', `[^${SPACE}]`).replaceAll('\\s', `[${SPACE}]`))
    .join(anything);
}

const PATTERN = new RegExp(spacesAsOneSet(REGISTRY.parse.pattern));
const SPACES = new Set(SPACE);

/** The text without SPACE at either end: one scan in from each end (a pattern for the end can take quadratic time). */
function trim(text: string): string {
  let start = 0;
  let end = text.length;
  while (start < end && SPACES.has(text.charAt(start))) start += 1;
  while (end > start && SPACES.has(text.charAt(end - 1))) end -= 1;
  return text.slice(start, end);
}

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
  return { command: first.id, unknown: false, rest: trim(rest) };
}
