// Writes registry.generated.ts from contracts/commands.json: the registry as a constant whose types keep their literal
// values (a command's id, mode and direction, which fields it has), as a JSON import cannot. Run it when the contract
// changes: node --import tsx frontend/packages/command-core/src/generate.ts. commands.test.ts fails while it is stale.
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { format, resolveConfig } from 'prettier';

export const REGISTRY_JSON = new URL('../../../../contracts/commands.json', import.meta.url);
export const GENERATED = new URL('./registry.generated.ts', import.meta.url);

/** What registry.generated.ts must hold, formatted as the repository formats TypeScript. */
export async function generated(): Promise<string> {
  const registry: unknown = JSON.parse(readFileSync(REGISTRY_JSON, 'utf8'));
  const source = [
    '// Generated from contracts/commands.json by generate.ts. Do not edit: run that script when the contract changes.',
    `export const REGISTRY = ${JSON.stringify(registry, null, 2)} as const;`,
    '',
  ].join('\n');
  const options = await resolveConfig(fileURLToPath(GENERATED));
  return format(source, { ...options, parser: 'typescript' });
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  void generated().then((text) => writeFileSync(GENERATED, text));
}
