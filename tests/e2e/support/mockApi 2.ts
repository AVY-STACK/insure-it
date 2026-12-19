import { expect, type Page, type Route } from 'playwright/test';

export interface Call {
  key: string;
  body: unknown;
}
type Reply = { status?: number; json?: unknown; headers?: Record<string, string> };

/** Answers /api/v1 in the browser. A call without an answer fails the test; nothing is guessed. */
export async function mockApi(page: Page, replies: Record<string, Reply> = {}): Promise<Call[]> {
  const calls: Call[] = [];
  const all: Record<string, Reply> = {
    'POST /auth/refresh': problem(401, 'session_ended'),
    'GET /auth/password/rules': { json: { rules: ['At least 12 characters and at most 128.'] } },
    ...replies,
  };
  await page.route('**/api/v1/**', async (route: Route) => {
    const request = route.request();
    const key = `${request.method()} ${new URL(request.url()).pathname.replace('/api/v1', '')}`;
    calls.push({ key, body: request.postDataJSON() as unknown });
    const reply = all[key];
    expect(reply, `no mock for ${key}`).toBeDefined();
    await route.fulfill({ status: 200, ...reply });
  });
  return calls;
}

export function problem(status: number, code: string, headers: Record<string, string> = {}): Reply {
  return {
    status,
    headers: { 'content-type': 'application/problem+json', ...headers },
    json: { title: code, status, code },
  };
}
