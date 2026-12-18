import { StrictMode } from 'react';
import { render } from '@testing-library/react';
import { QueryClientProvider } from '@tanstack/react-query';
import { RouterProvider } from 'react-router-dom';
import { vi } from 'vitest';
import { ThemeProvider } from '@/app/ThemeProvider';
import { createQueryClient } from '@/app/queryClient';
import { createTestRouter } from '@/app/router';
import { ToastProvider } from '@/components/Toast';
import { resetClientForTests } from '@/lib/api/client';
import type { CurrentUser } from '@/lib/api/models';
import { AuthProvider } from '@/modules/auth/AuthProvider';
import { setChallenge } from '@/modules/auth/challenge';
import { forgetFragmentToken } from '@/modules/auth/fragmentToken';

export interface Call {
  method: string;
  path: string;
  headers: Headers;
  body: unknown;
}

type Handler = (call: Call) => unknown;

export function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: {
      'content-type': status >= 400 ? 'application/problem+json' : 'application/json',
      ...headers,
    },
  });
}

/** Routes fetch by "METHOD /path". Unlisted calls fail the test loudly. */
export function mockApi(handlers: Record<string, Handler>) {
  const calls: Call[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const raw = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const url = new URL(raw, 'http://localhost');
    const call: Call = {
      method: init?.method ?? 'GET',
      path: url.pathname.replace(/^\/api\/v1/, ''),
      headers: new Headers(init?.headers),
      body: typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined,
    };
    calls.push(call);
    const handler = handlers[`${call.method} ${call.path}`];
    if (!handler) throw new Error(`Unmocked API call: ${call.method} ${call.path}`);
    const result = await handler(call);
    return result instanceof Response ? result : json(result);
  });
  vi.stubGlobal('fetch', fetchMock);
  return { calls, fetchMock };
}

export const companyUser: CurrentUser = {
  id: 'u1',
  name: 'Asha Rao',
  tier: 'company',
  is_admin: false,
  permissions: ['policies.view', 'incidents.report'],
  group: { id: 'g1', name: 'Group A', alias: 'GRPA' },
  company: { id: 'c1', name: 'Company A', alias: 'COMPA' },
  theme_preference: 'system',
  email_notifications: true,
  support_session: null,
};

export function renderApp(path: string) {
  resetClientForTests();
  setChallenge(null);
  forgetFragmentToken();
  const queryClient = createQueryClient();
  const router = createTestRouter(path);
  const view = render(
    <StrictMode>
      <ThemeProvider>
        <QueryClientProvider client={queryClient}>
          <ToastProvider>
            <AuthProvider>
              <RouterProvider router={router} />
            </AuthProvider>
          </ToastProvider>
        </QueryClientProvider>
      </ThemeProvider>
    </StrictMode>,
  );
  return { ...view, router, queryClient };
}

/** Everything a Storage object holds, as one string, for "the token is not in here" checks. */
export function storageDump(store: Storage): string {
  const out: string[] = [];
  for (let i = 0; i < store.length; i++) {
    const key = store.key(i);
    if (key !== null) out.push(`${key}=${store.getItem(key) ?? ''}`);
  }
  return out.join('\n');
}

export function nth<T>(items: T[], index: number): T {
  const item = items[index];
  if (item === undefined) throw new Error(`No item at ${String(index)}`);
  return item;
}
