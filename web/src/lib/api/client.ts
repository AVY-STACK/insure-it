import { ACTIVE_COMPANY_HEADER, API_BASE, IDEMPOTENCY_HEADER, endpoints } from './endpoints';
import { ApiError, problemFromResponse } from './problem';
import { emitSessionEnded, tokenStore } from './tokenStore';

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  query?: Record<string, string | number | undefined>;
  signal?: AbortSignal;
  /** false for sign-in, refresh and other calls made before a session exists. */
  auth?: boolean;
  idempotencyKey?: string;
  /** What the caller can take back. Downloads use it; everything else is JSON. */
  accept?: string;
}

let activeCompanyId: string | null = null;
export function setActiveCompanyId(id: string | null): void {
  activeCompanyId = id;
}

const MUTATING = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

function buildUrl(path: string, query: RequestOptions['query']): string {
  const url = `${API_BASE}${path}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined) params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

async function send(
  path: string,
  opts: RequestOptions,
  key: string | undefined,
): Promise<Response> {
  const method = opts.method ?? 'GET';
  const headers = new Headers({
    Accept: opts.accept ?? 'application/json, application/problem+json',
  });
  if (opts.body !== undefined) headers.set('Content-Type', 'application/json');
  if (key) headers.set(IDEMPOTENCY_HEADER, key);
  const token = tokenStore.get();
  if (opts.auth !== false && token) headers.set('Authorization', `Bearer ${token}`);
  if (activeCompanyId) headers.set(ACTIVE_COMPANY_HEADER, activeCompanyId);
  try {
    return await fetch(buildUrl(path, opts.query), {
      method,
      headers,
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
      credentials: 'include',
      signal: opts.signal,
    });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === 'AbortError') throw cause;
    throw new ApiError(0, { title: 'Network error' });
  }
}

let refreshInFlight: Promise<string | null> | null = null;

async function doRefresh(): Promise<string | null> {
  const res = await send(
    endpoints.auth.refresh,
    { method: 'POST', body: {}, auth: false },
    undefined,
  ).catch(() => null);
  if (!res?.ok) return null;
  const data = (await res.json().catch(() => null)) as { access_token?: unknown } | null;
  return typeof data?.access_token === 'string' ? data.access_token : null;
}

/**
 * One refresh at a time: in this tab through a shared promise, across tabs through a Web Lock.
 * The refresh token rotates on every use, so two parallel refreshes would trip reuse detection.
 */
export function refreshSession(): Promise<string | null> {
  refreshInFlight ??= (async () => {
    try {
      const run = (): Promise<string | null> => doRefresh();
      const token =
        'locks' in navigator ? await navigator.locks.request('insureit-refresh', run) : await run();
      tokenStore.set(token);
      return token;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

async function apiRaw(path: string, opts: RequestOptions = {}): Promise<Response> {
  const method = opts.method ?? 'GET';
  const key = MUTATING.has(method) ? (opts.idempotencyKey ?? crypto.randomUUID()) : undefined;
  let res = await send(path, opts, key);

  if (res.status === 401 && opts.auth !== false) {
    const token = await refreshSession();
    if (token) {
      res = await send(path, opts, key);
    } else {
      tokenStore.set(null);
      emitSessionEnded();
    }
  }

  if (!res.ok) throw await problemFromResponse(res);
  return res;
}

export async function apiRequest<T = undefined>(
  path: string,
  opts: RequestOptions = {},
): Promise<T> {
  const res = await apiRaw(path, opts);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Fetches a file with the in-memory token and hands it to the browser as a download. */
export async function apiDownload(
  path: string,
  query: RequestOptions['query'],
  fallbackName: string,
): Promise<void> {
  const res = await apiRaw(path, {
    query,
    accept: '*/*',
  });
  const blob = await res.blob();
  const named = /filename="?([^";]+)"?/.exec(res.headers.get('content-disposition') ?? '')?.[1];
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = named ?? fallbackName;
  link.click();
  URL.revokeObjectURL(url);
}

/** Only for tests. */
export function resetClientForTests(): void {
  refreshInFlight = null;
  activeCompanyId = null;
  tokenStore.set(null);
}
