// design/ holds the baselines (docs/39 §6), part of the contract: they change only through the contract process. A
// run must neither write them nor delete them.
import type { FullConfig } from '@playwright/test';
import { existsSync, lstatSync, readlinkSync } from 'node:fs';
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
 * Where a path really is, as the file system would reach it: from the root, component by component, every link that
 * exists followed where it stands (a link's own target read from the real directory it is in, its `..` taken after
 * the links before them), a link whose target does not exist yet followed too (writing through it creates the
 * target); past the first component that does not exist, nothing can be a link, so the rest is added as written.
 */
export function realLocation(target: string, depth = 0): string {
  if (depth > 40) throw new Error(`too many links under ${target}`);
  // Joined as text, not resolved: resolving would fold `link/..` before the link is followed.
  const whole = path.isAbsolute(target) ? target : `${process.cwd()}${path.sep}${target}`;
  const parts = whole.split(path.sep).filter(Boolean);
  let real = path.parse(whole).root;
  for (const [at, part] of parts.entries()) {
    if (part === '.') continue;
    if (part === '..') {
      real = path.dirname(real);
      continue;
    }
    const next = path.join(real, part);
    if (isLink(next)) {
      const rest = parts.slice(at + 1);
      const pointed = readlinkSync(next);
      const from = path.isAbsolute(pointed) ? pointed : `${real}${path.sep}${pointed}`;
      return realLocation([from, ...rest].join(path.sep), depth + 1);
    }
    if (!existsSync(next)) return path.resolve(next, ...parts.slice(at + 1)); // no links past here: plain folding
    real = next;
  }
  return real;
}

/** Whether a directory or file the run writes is design/, inside it, or holds it, by where they really are. */
export function overlapsDesign(target: string, design = DESIGN_DIR): boolean {
  const [where, baselines] = [realLocation(target), realLocation(design)];
  const inside = (dir: string, of: string) => {
    const relative = path.relative(of, dir);
    const up = relative === '..' || relative.startsWith('..' + path.sep); // not a name like ..junit.xml
    return relative === '' || (!up && !path.isAbsolute(relative));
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
    // Playwright folds the value it is given (path.resolve) before it empties that folder: check the same folder.
    if (value !== undefined && overlapsDesign(path.resolve(value), design))
      return `the output directory ${path.resolve(value)} overlaps ${design}; Playwright would empty it before the run`;
  }
  return null;
}

/** The junit file and the results directory a run writes, refused when either overlaps design/: the message, or null. */
export function writesInDesign(files: readonly string[], design = DESIGN_DIR): string | null {
  const bad = files.find((file) => overlapsDesign(file, design));
  return bad ? `${path.resolve(bad)} overlaps ${design}; a run writes there` : null;
}
