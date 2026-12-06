import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import { api, ApiFailure, rememberCsrfToken } from './api.ts';

const original = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = original;
  rememberCsrfToken('');
});

function answer(status: number, body: unknown, seen: { url: string; init: RequestInit }[] = []) {
  globalThis.fetch = (async (url: string, init: RequestInit) => {
    seen.push({ url, init });
    return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
  }) as typeof fetch;
  return seen;
}

test('a write carries the session’s CSRF token and its body as JSON; a read carries neither', async () => {
  rememberCsrfToken('t0k3n');
  const seen = answer(200, { ok: true });
  await api('POST', '/auth/login', { username: 'u' });
  await api('GET', '/auth/me');
  const [write, read] = seen;
  assert.equal(write?.url, '/api/v1/auth/login');
  assert.equal(write?.init.method, 'POST');
  assert.equal(write?.init.credentials, 'same-origin');
  assert.deepEqual(write?.init.headers, { 'Content-Type': 'application/json', 'X-CSRF-Token': 't0k3n' });
  assert.equal(write?.init.body, '{"username":"u"}');
  assert.deepEqual(read?.init.headers, {});
  assert.equal(read?.init.body, undefined);
  assert.deepEqual([write?.init.redirect, read?.init.redirect], ['error', 'error'], 'a redirect is not followed');
});

test('a refusal brings the request fields its details name, strings only; none named is none', async () => {
  answer(422, { error: { code: 'invalid_request', details: { fields: ['body.max_cost', 3, null] } } });
  await assert.rejects(api('POST', '/settings/ai/test', {}), (e: unknown) => {
    assert.ok(e instanceof ApiFailure);
    assert.deepEqual(e.fields, ['body.max_cost']);
    return true;
  });
  answer(422, { error: { code: 'invalid_request', details: { fields: 'body.max_cost' } } });
  await assert.rejects(api('POST', '/settings/ai/test', {}), { fields: [] });
  answer(404, { error: { code: 'not_found', details: {} } });
  await assert.rejects(api('POST', '/settings/ai/test', {}), { fields: [] });
});

test('a refusal comes back with its status and Error code; no answer at all is "unreachable"', async () => {
  answer(401, { error: { code: 'invalid_credentials', message: 'm', retryable: false } });
  await assert.rejects(api('POST', '/auth/login', {}), (e: unknown) => {
    assert.ok(e instanceof ApiFailure);
    assert.deepEqual([e.status, e.code], [401, 'invalid_credentials']);
    return true;
  });
  globalThis.fetch = (async () => new Response('<html>', { status: 502 })) as typeof fetch;
  await assert.rejects(api('GET', '/auth/me'), { status: 502, code: 'unknown' });
  globalThis.fetch = (async () => {
    throw new TypeError('network');
  }) as typeof fetch;
  await assert.rejects(api('GET', '/auth/me'), { status: 0, code: 'unreachable' });
});
