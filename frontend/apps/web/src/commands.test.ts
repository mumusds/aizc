// The command registry's types as the web app uses them (generated from contracts/commands.json, command-core): a
// command's mode is a mode the command bar shows, and a field only some commands have is there to read on those.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { COMMANDS, type CommandId, exactCommand, parseCommand } from '../../../packages/command-core/src/commands.ts';
import type { InputMode } from './ui/ModeLabel.tsx';

test("each command's mode is a mode the command bar shows; the import command says it takes folders", () => {
  const modes: readonly InputMode[] = COMMANDS.map(({ mode }) => mode); // compiles only if each mode is an InputMode
  const importing = exactCommand('dr');
  assert.ok(importing && 'accepts_folder' in importing);
  const mode: InputMode = importing.mode;
  assert.equal(mode, 'import');
  assert.ok(modes.includes('secret'), 'the encrypt command is the secret mode');
  assert.equal(importing.accepts_folder, true);
});

test('a parsed command is a command id as the registry has it', () => {
  const chosen = parseCommand('/s 向量').command;
  assert.ok(chosen);
  const id: CommandId = chosen; // compiles only if the parsed command is typed as a command id
  assert.equal(id, 'search');
});
