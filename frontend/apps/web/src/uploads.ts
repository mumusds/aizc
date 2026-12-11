// The command bar's files (T033, ADR-083 point 5): checked here against the limits first (nothing sent when one is
// passed), then uploaded one at a time (uploadAsset), each answered before the next is sent.
import enums from '../../../../contracts/enums.json' with { type: 'json' };
import { ApiFailure } from './api.ts';
import type { Call } from './session.tsx';

export const FILES_MAX = enums.limits.files_per_batch; // files in one save
export const FILE_MAX_BYTES = enums.limits.file_max_bytes; // each
export const FILES_MAX_BYTES = enums.limits.batch_files_max_bytes; // all of them together
export const UPLOAD_WAIT_MS = 5 * 60 * 1000; // a file with no answer by then has failed (25 MiB at about 85 KB/s)

/** The limit the files pass, as the bar says it: too many of them, or too much together. */
export type Over = 'too_many' | 'too_much';

/**
 * The first limit the files pass, in this order, or null. Together counts the files within FILE_MAX_BYTES only: one
 * over it is not uploaded but refused alone, in the preview (tooBig; ADR-083 point 5, R2-06).
 */
export function overFiles(files: readonly File[]): Over | null {
  if (files.length > FILES_MAX) return 'too_many';
  const together = files.reduce((sum, file) => sum + (tooBig(file) ? 0 : file.size), 0);
  return together > FILES_MAX_BYTES ? 'too_much' : null;
}

/** A file the server would refuse for its size (413): not sent, refused as that file's. */
export function tooBig(file: File): boolean {
  return file.size > FILE_MAX_BYTES;
}

/**
 * What one upload came to: the file stored (its asset's id); not taken, for its size (413) or for anything else the
 * server says of the file itself (415 its kind, 409 a file quarantined, 422 an empty one: the same again whenever it
 * is sent); the session ended (401: the page goes to the sign-in page, R7-01); refused for its CSRF token (403
 * csrf_failed: the browser's session is another now, useApi has it checked; re-check RC-02); or no answer that says
 * (offline, a server error, any other refusal, no answer in time).
 */
export type Uploaded =
  | { kind: 'stored'; id: string }
  | { kind: 'unsupported'; why: 'type' | 'size' }
  | { kind: 'signed_out' }
  | { kind: 'refused' }
  | { kind: 'failed' };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const NOT_TAKEN = new Set([409, 415, 422]);

/** uploadAsset with the file (purpose upload), given up when `signal` is or after UPLOAD_WAIT_MS. */
export async function upload(call: Call, file: File, signal: AbortSignal): Promise<Uploaded> {
  const form = new FormData();
  form.append('file', file, file.name);
  form.append('purpose', 'upload');
  const wait = new AbortController();
  const giveUp = () => wait.abort();
  signal.addEventListener('abort', giveUp);
  const timer = setTimeout(giveUp, UPLOAD_WAIT_MS);
  try {
    const asset = await call<{ id?: unknown }>('POST', '/assets', form, { signal: wait.signal, status: 201 });
    return typeof asset.id === 'string' && UUID.test(asset.id) ? { kind: 'stored', id: asset.id } : { kind: 'failed' };
  } catch (failure) {
    const status = failure instanceof ApiFailure ? failure.status : 0;
    if (status === 413) return { kind: 'unsupported', why: 'size' };
    if (status === 401) return { kind: 'signed_out' };
    if (status === 403 && failure instanceof ApiFailure && failure.code === 'csrf_failed') return { kind: 'refused' };
    return NOT_TAKEN.has(status) ? { kind: 'unsupported', why: 'type' } : { kind: 'failed' };
  } finally {
    clearTimeout(timer);
    signal.removeEventListener('abort', giveUp);
  }
}
