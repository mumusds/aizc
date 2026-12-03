// The slash commands (docs/31 §2, decision D05): contracts/commands.json is their only source, read here as the
// build reads it, so no list of commands is written by hand. The rules are those of docs/31 §2.1, the same as the
// API's (backend/app/commands.py); contracts/vectors/command_match.json checks both.
import fold from '../../../../backend/app/command_fold.json' with { type: 'json' };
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

// NFKC as Unicode 15.0 has it, written out once by the API (backend/app/command_fold.json, from Python 3.12's data):
// every character whose NFKC form is made of what keys are made of, with that form. Folding by this file, not by the
// runtime's String.prototype.normalize, makes command-core and the API agree whatever Unicode their runtimes carry.
const FOLD: Readonly<Record<string, string>> = fold;

/** A command word as it is compared: folded (NFKC, Unicode 15.0), then ASCII letters lower-cased. */
export function normalise(word: string): string {
  let folded = '';
  for (const character of word) folded += FOLD[character] ?? character;
  return folded.replace(/[A-Z]/g, (letter) => letter.toLowerCase());
}

// The longest key, in characters: a word longer than it calls up nothing, so a long paste is not folded through.
const LONGEST = Math.max(...COMMANDS.flatMap((command) => keysOf(command).map((key) => [...key].length)));

/**
 * Whether the word has more characters (code points; a lone surrogate is one) than any key: folding never shortens,
 * each character folding to one or more. A character is at most two UTF-16 units, so a word of more than twice the
 * longest key's units is longer at once; a shorter one is counted, which is at most that many units.
 */
function longerThanAnyKey(word: string): boolean {
  if (word.length > 2 * LONGEST) return true;
  return [...word].length > LONGEST;
}

/**
 * The commands a command word calls up, in menu order: those with a key equal to the word first, then the others whose
 * key starts with it, in the registry's order. `/` alone (an empty word) lists them all.
 */
export function matchCommands(word: string): Command[] {
  if (longerThanAnyKey(word)) return [];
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
  if (longerThanAnyKey(word)) return undefined;
  const w = normalise(word);
  return COMMANDS.find((command) => keysOf(command).includes(w));
}

// What separates the command word from the rest, and what is trimmed from the rest: one set, the same as the API's
// (backend/app/commands.py). The registry's pattern says \s, which JavaScript and Python read differently (U+FEFF is
// space to JavaScript only, U+0085 to Python only), so both read it as this set: the union.
export const SPACE = String.fromCodePoint(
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
export function trim(text: string): string {
  let start = 0;
  let end = text.length;
  while (start < end && SPACES.has(text.charAt(start))) start += 1;
  while (end > start && SPACES.has(text.charAt(end - 1))) end -= 1;
  return text.slice(start, end);
}

export interface Parsed {
  command: CommandId | null; // the command chosen: the first the word calls up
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

/**
 * The command word being typed: the whole text is the trigger and a word with no space yet (`/`, `/ky`). While it is,
 * the command menu is open (docs/31 §2.1 rule 1); once a space follows, the command is chosen and the rest is content.
 */
const HAS_SPACE = new RegExp(`[${SPACE}]`); // one native search: a long paste is not walked character by character

export function commandWord(text: string): string | null {
  if (!text.startsWith(TRIGGER)) return null;
  const word = text.slice(TRIGGER.length);
  return HAS_SPACE.test(word) ? null : word;
}
