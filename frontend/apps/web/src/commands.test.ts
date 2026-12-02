// The command registry's types as the web app uses them (generated from contracts/commands.json, command-core): a
// command's mode is a mode the command bar shows, and a field only some commands have is there to read on those.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { COMMANDS, exactCommand } from '../../../packages/command-core/src/commands.ts';
import type { InputMode } from './ui/ModeLabel.tsx';

test("each command's mode is a mode the command bar shows; the import command says it takes folders", () => {
  const modes: readonly InputMode[] = COMMANDS.map(({ mode }) => mode); // compiles only if each mode is an InputMode
  assert.equal(modes.length, COMMANDS.length);
  const importing = exactCommand('dr');
  assert.ok(importing && 'accepts_folder' in importing);
  assert.equal(importing.accepts_folder, true);
});
