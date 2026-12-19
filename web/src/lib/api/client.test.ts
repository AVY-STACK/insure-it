import { beforeEach, describe, expect, it, vi } from 'vitest';
import { json, mockApi, storageDump } from '@/test/utils';
import { apiRequest, refreshSession, resetClientForTests, setActiveCompanyId } from './client';
import { ApiError } from './problem';
import { onSessionEnded, tokenStore } from './tokenStore';

beforeEach(() => {
  resetClientForTests();
});

describe('api client', () => {
  it('sends the in-memory token and never writes it to storage', async () => {
    const { calls } = mockApi({ 'GET /me': () => ({ ok: true }) });
    tokenStore.set('tok-1');
    await apiRequest('/me');
    expect(calls[0]?.headers.get('authorization')).toBe('Bearer tok-1');
    expect(storageDump(window.localStorage)).not.toContain('tok-1');
    expect(storageDump(window.sessionStorage)).not.toContain('tok-1');
  });

  it('adds an idempotency key to mutations only', async () => {
    const { calls } = mockApi({
      'GET /things': () => ({}),
      'POST /things': () => ({}),
      'PATCH /things': () => ({}),
    });
    await apiRequest('/things');
    await apiRequest('/things', { method: 'POST', body: { a: 1 } });
    await apiRequest('/things', { method: 'PATCH', body: { a: 1 } });
    expect(calls[0]?.headers.get('idempotency-key')).toBeNull();
    const first = calls[1]?.headers.get('idempotency-key');
    const second = calls[2]?.headers.get('idempotency-key');
    expect(first).toMatch(/^[0-9a-f-]{36}$/);
    expect(second).not.toBe(first);
  });

  it('refreshes once on 401 and retries with the same idempotency key', async () => {
    let attempts = 0;
    const { calls } = mockApi({
      'POST /things': () => (++attempts === 1 ? json({ title: 'Expired' }, 401) : { done: true }),
      'POST /auth/refresh': () => ({ access_token: 'fresh' }),
    });
    tokenStore.set('stale');
    await expect(apiRequest('/things', { method: 'POST', body: {} })).resolves.toEqual({
      done: true,
    });
    const posts = calls.filter((c) => c.path === '/things');
    expect(posts[1]?.headers.get('authorization')).toBe('Bearer fresh');
    expect(posts[1]?.headers.get('idempotency-key')).toBe(posts[0]?.headers.get('idempotency-key'));
  });

  it('runs a single refresh when many calls fail at once', async () => {
    const { calls } = mockApi({
      'GET /a': (c) =>
        c.headers.get('authorization') === 'Bearer fresh' ? { ok: 1 } : json({}, 401),
      'GET /b': (c) =>
        c.headers.get('authorization') === 'Bearer fresh' ? { ok: 2 } : json({}, 401),
      'GET /c': (c) =>
        c.headers.get('authorization') === 'Bearer fresh' ? { ok: 3 } : json({}, 401),
      'POST /auth/refresh': () => ({ access_token: 'fresh' }),
    });
    tokenStore.set('stale');
    await Promise.all([apiRequest('/a'), apiRequest('/b'), apiRequest('/c')]);
    expect(calls.filter((c) => c.path === '/auth/refresh')).toHaveLength(1);
  });

  it('ends the session when the refresh fails', async () => {
    mockApi({
      'GET /me': () => json({ title: 'Unauthorised' }, 401),
      'POST /auth/refresh': () => json({}, 401),
    });
    let ended = 0;
    const off = onSessionEnded(() => ended++);
    tokenStore.set('stale');
    await expect(apiRequest('/me')).rejects.toBeInstanceOf(ApiError);
    off();
    expect(ended).toBe(1);
    expect(tokenStore.get()).toBeNull();
  });

  it('does not try to refresh for calls made before sign-in', async () => {
    const { calls } = mockApi({ 'POST /auth/sign-in': () => json({ title: 'No' }, 401) });
    await expect(
      apiRequest('/auth/sign-in', { method: 'POST', body: {}, auth: false }),
    ).rejects.toMatchObject({
      status: 401,
    });
    expect(calls).toHaveLength(1);
  });

  it('maps an RFC 7807 body to ApiError', async () => {
    mockApi({
      'POST /policies': () =>
        json(
          {
            type: 'https://example.test/problems/validation',
            title: 'Validation failed',
            status: 422,
            detail: 'Fix the highlighted fields.',
            code: 'validation_error',
            errors: [{ loc: ['body', 'policy_no'], type: 'value_error' }],
          },
          422,
          { 'x-request-id': 'req-9' },
        ),
    });
    const error = await apiRequest('/policies', { method: 'POST', body: {} }).catch(
      (e: unknown) => e,
    );
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 422,
      title: 'Validation failed',
      code: 'validation_error',
      requestId: 'req-9',
      fieldErrors: [{ loc: ['body', 'policy_no'], type: 'value_error' }],
    });
  });

  it('reads Retry-After from a 429 and survives a non-JSON error body', async () => {
    mockApi({
      'GET /x': () => new Response('<html>', { status: 429, headers: { 'retry-after': '90' } }),
    });
    await expect(apiRequest('/x')).rejects.toMatchObject({ status: 429, retryAfterSeconds: 90 });
  });

  it('maps a network failure to status 0', async () => {
    const { fetchMock } = mockApi({});
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'));
    await expect(apiRequest('/x')).rejects.toMatchObject({ status: 0, isNetwork: true });
  });

  it('returns undefined for 204 and sends the chosen company header', async () => {
    const { calls } = mockApi({ 'DELETE /x': () => new Response(null, { status: 204 }) });
    setActiveCompanyId('c-9');
    await expect(apiRequest('/x', { method: 'DELETE' })).resolves.toBeUndefined();
    expect(calls[0]?.headers.get('x-company-id')).toBe('c-9');
  });

  it('serialises refreshes across tabs with a Web Lock when available', async () => {
    mockApi({ 'POST /auth/refresh': () => ({ access_token: 't' }) });
    const requested: string[] = [];
    Object.defineProperty(navigator, 'locks', {
      configurable: true,
      value: {
        request: (name: string, cb: () => Promise<string | null>) => {
          requested.push(name);
          return cb();
        },
      },
    });
    await refreshSession();
    Reflect.deleteProperty(navigator, 'locks');
    expect(requested).toEqual(['insureit-refresh']);
  });
});

describe('API base URL', () => {
  it('is same-origin by default and honours VITE_API_BASE_URL without a trailing slash', async () => {
    vi.resetModules();
    expect((await import('./endpoints')).API_BASE).toBe('/api/v1');
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/');
    vi.resetModules();
    expect((await import('./endpoints')).API_BASE).toBe('https://api.example.test/api/v1');
    vi.unstubAllEnvs();
  });
});
