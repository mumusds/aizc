// design/screenshots holds the baselines (docs/39 §6), part of the contract: they change only through the contract
// process. `--update-snapshots` on the command line overrides the config's updateSnapshots: 'none', and a comparison
// would then write a page over its baseline, so such a run stops here, before any test.
import type { FullConfig } from '@playwright/test';

export default function noBaselineWrites(config: FullConfig) {
  if (config.updateSnapshots !== 'none') {
    throw new Error(
      `this run may write design/screenshots (updateSnapshots: ${config.updateSnapshots}); baselines change only through the contract process`,
    );
  }
}
