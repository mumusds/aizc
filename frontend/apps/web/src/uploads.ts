// The command bar's files (T033, ADR-083 point 5): checked here against the limits first (nothing sent when one is
// passed; the same contents counted once, as the server counts asset_ids), then uploaded one at a time (uploadAsset),
// each answered before the next is sent.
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
 * over it is not uploaded but refused alone, in the preview (tooBig; ADR-083 point 5, R2-06); and each content once,
 * as the server counts asset_ids (the same bytes are one file, its id named once for each: R5-03). Their sizes answer
 * when they come to no more; past it, the files that share a size are read and hashed (contents).
 */
export async function overFiles(files: readonly File[]): Promise<Over | null> {
  if (files.length > FILES_MAX) return 'too_many';
  const counted = files.filter((file) => !tooBig(file));
  if (counted.reduce((sum, file) => sum + file.size, 0) <= FILES_MAX_BYTES) return null;
  const bySize = new Map<number, File[]>();
  for (const file of counted) bySize.set(file.size, [...(bySize.get(file.size) ?? []), file]);
  let together = 0;
  for (const [size, same] of bySize) together += size * (same.length === 1 ? 1 : await contents(same));
  return together > FILES_MAX_BYTES ? 'too_much' : null;
}

/** How many different contents the files hold, told apart by their SHA-256 (WebCrypto), read one at a time. */
async function contents(files: readonly File[]): Promise<number> {
  const found = new Set<string>();
  for (const file of files) {
    const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', await file.arrayBuffer()));
    found.add(Array.from(digest, (byte) => byte.toString(16).padStart(2, '0')).join(''));
  }
  return found.size;
}

/** A file the server would refuse for its size (413): not sent, refused as that file's. */
export function tooBig(file: File): boolean {
  return file.size > FILE_MAX_BYTES;
}

/**
 * What one upload came to: the file stored (its asset's id); not taken, for its size (413) or for anything else the
 * server says of the file itself (415 its kind, 409 a file quarantined, 422 an empty one: the same again whenever it
 * is sent); or no answer that says (offline, a server error, a refused session, no answer in time).
 */
export type Uploaded =
  { kind: 'stored'; id: string } | { kind: 'unsupported'; why: 'type' | 'size' } | { kind: 'failed' };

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
    return NOT_TAKEN.has(status) ? { kind: 'unsupported', why: 'type' } : { kind: 'failed' };
  } finally {
    clearTimeout(timer);
    signal.removeEventListener('abort', giveUp);
  }
}
