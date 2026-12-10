// The API on the same origin (docs/07): the session cookie goes with every request, and a write carries the CSRF
// token the session gave (X-CSRF-Token, docs/07 §9.1).

/**
 * A request the API refused (its Error code, the request fields its details name, and the limit they name, ADR-082),
 * or one that never reached it (code "unreachable", status 0).
 */
export class ApiFailure extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: readonly string[];
  readonly limit: string | null;
  constructor(status: number, code: string, fields: readonly string[] = [], limit: string | null = null) {
    super(code);
    this.status = status;
    this.code = code;
    this.fields = fields;
    this.limit = limit;
  }
}

let csrfToken = '';
export const rememberCsrfToken = (token: string) => {
  csrfToken = token;
};

/**
 * `signal` gives the request up (the answer's body included): it then fails as unreachable, or, when the answer's
 * status had come and was a yes, as `incomplete` with that status (its cookies have taken effect). `extra` adds headers
 * of the operation's own (createIngestion's Idempotency-Key). `expect`, given, is the one success status the operation
 * answers (createIngestion's 202): any other 2xx fails as `unexpected_status`. A body is sent as JSON, or, a FormData,
 * as multipart/form-data (uploadAsset), its boundary the browser's.
 */
export async function api<T>(
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE',
  path: string,
  body?: unknown,
  signal?: AbortSignal,
  extra: Record<string, string> = {},
  expect?: number,
): Promise<T> {
  const headers: Record<string, string> = { ...extra };
  const form = body instanceof FormData;
  if (body !== undefined && !form) headers['Content-Type'] = 'application/json';
  if (method !== 'GET') headers['X-CSRF-Token'] = csrfToken;
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      credentials: 'same-origin',
      // The API answers for itself (the contract lists no redirect): one is not followed, so a write's body never goes
      // elsewhere and the status read is the operation's own. It fails as no answer.
      redirect: 'error',
      headers,
      ...(body === undefined ? {} : { body: form ? body : JSON.stringify(body) }),
      ...(signal ? { signal } : {}),
    });
  } catch {
    throw new ApiFailure(0, 'unreachable');
  }
  if (response.ok) {
    if (expect !== undefined && response.status !== expect) throw new ApiFailure(response.status, 'unexpected_status');
    try {
      return (await response.json()) as T;
    } catch {
      // The answer was yes (its status, and any cookie it set, have taken effect) but its body never came whole.
      throw new ApiFailure(response.status, 'incomplete');
    }
  }
  const failure = (await response.json().catch(() => null)) as {
    error?: { code?: string; details?: { fields?: unknown; limit?: unknown } };
  } | null;
  const fields = failure?.error?.details?.fields;
  const limit = failure?.error?.details?.limit;
  throw new ApiFailure(
    response.status,
    failure?.error?.code ?? 'unknown',
    Array.isArray(fields) ? fields.filter((each): each is string => typeof each === 'string') : [],
    typeof limit === 'string' ? limit : null,
  );
}
