// design/ holds the baselines (docs/39 §6), part of the contract: they change only through the contract process. A
// run must neither write them nor delete them.
import type { FullConfig } from '@playwright/test';
import { existsSync, lstatSync, readlinkSync, realpathSync } from 'node:fs';
import path from 'node:path';

export const DESIGN_DIR = path.resolve(import.meta.dirname, '../../design');

const isLink = (file: string) => {
  try {
    return lstatSync(file).isSymbolicLink();
  } catch {
    return false;
  }
};

/**
 * Where a path really is, links followed: the real path of its nearest existing ancestor, then the rest of it. A link
 * whose target does not exist yet is followed too: writing through it would create the target.
 */
export function realLocation(target: string, depth = 0): string {
  let existing = path.resolve(target);
  const rest: string[] = [];
  while (!existsSync(existing) && path.dirname(existing) !== existing) {
    if (isLink(existing) && depth < 40) {
      return realLocation(path.join(path.resolve(path.dirname(existing), readlinkSync(existing)), ...rest), depth + 1);
    }
    rest.unshift(path.basename(existing));
    existing = path.dirname(existing);
  }
  return path.join(realpathSync(existing), ...rest);
}

/** Whether a directory or file the run writes is design/, inside it, or holds it, by where they really are. */
export function overlapsDesign(target: string, design = DESIGN_DIR): boolean {
  const [where, baselines] = [realLocation(target), realLocation(design)];
  const inside = (dir: string, of: string) => {
    const relative = path.relative(of, dir);
    return relative === '' || (!relative.startsWith('..') && !path.isAbsolute(relative));
  };
  return inside(where, baselines) || inside(baselines, where);
}

/**
 * Global setup. `--update-snapshots` on the command line overrides the config's updateSnapshots: 'none', and a
 * comparison would then write a page over its baseline, so such a run stops here, before any test.
 */
export default function noBaselineWrites(config: FullConfig) {
  if (config.updateSnapshots !== 'none') {
    throw new Error(
      `this run may write design/screenshots (updateSnapshots: ${config.updateSnapshots}); baselines change only through the contract process`,
    );
  }
}

/**
 * Playwright empties the output directory before anything else runs, global setup included, so an `--output` that
 * is design/, inside it, or holds it is refused as the config loads: the message, or null when the run may go.
 */
export function outputInDesign(argv: readonly string[], design = DESIGN_DIR): string | null {
  for (const [at, arg] of argv.entries()) {
    const value = /^--output=(.+)$/.exec(arg)?.[1] ?? (arg === '--output' ? argv[at + 1] : undefined);
    if (value !== undefined && overlapsDesign(value, design))
      return `the output directory ${path.resolve(value)} overlaps ${design}; Playwright would empty it before the run`;
  }
  return null;
}

/** The junit file and the results directory a run writes, refused when either overlaps design/: the message, or null. */
export function writesInDesign(files: readonly string[], design = DESIGN_DIR): string | null {
  const bad = files.find((file) => overlapsDesign(file, design));
  return bad ? `${path.resolve(bad)} overlaps ${design}; a run writes there` : null;
}
