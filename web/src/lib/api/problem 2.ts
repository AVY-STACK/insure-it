/** RFC 7807 problem details mapped to one error class the UI can rely on. */
/** A validation failure as the API reports it: where, and the rule broken. No echoed values. */
export interface FieldProblem {
  loc: (string | number)[];
  type: string;
}

export interface ProblemBody {
  type?: string;
  title?: string;
  status?: number;
  detail?: string;
  instance?: string;
  code?: string;
  errors?: FieldProblem[];
  request_id?: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly type: string;
  readonly title: string;
  readonly detail: string | undefined;
  readonly code: string | undefined;
  readonly fieldErrors: FieldProblem[];
  readonly requestId: string | undefined;
  readonly retryAfterSeconds: number | undefined;

  constructor(
    status: number,
    body: ProblemBody = {},
    extra: { requestId?: string; retryAfterSeconds?: number } = {},
  ) {
    super(body.title ?? defaultTitle(status));
    this.name = 'ApiError';
    this.status = status;
    this.type = body.type ?? 'about:blank';
    this.title = body.title ?? defaultTitle(status);
    this.detail = body.detail;
    this.code = body.code;
    this.fieldErrors = body.errors ?? [];
    this.requestId = body.request_id ?? extra.requestId;
    this.retryAfterSeconds = extra.retryAfterSeconds;
  }

  get isNetwork(): boolean {
    return this.status === 0;
  }
}

function defaultTitle(status: number): string {
  if (status === 0) return 'Network error';
  if (status === 401) return 'Unauthorised';
  if (status === 403) return 'Forbidden';
  if (status === 404) return 'Not found';
  if (status === 429) return 'Too many requests';
  if (status >= 500) return 'Server error';
  return 'Request failed';
}

function isProblemBody(value: unknown): value is ProblemBody {
  return typeof value === 'object' && value !== null;
}

export async function problemFromResponse(res: Response): Promise<ApiError> {
  let body: ProblemBody = {};
  const type = res.headers.get('content-type') ?? '';
  if (type.includes('json')) {
    try {
      const parsed: unknown = await res.json();
      if (isProblemBody(parsed)) body = parsed;
    } catch {
      /* body was not JSON after all */
    }
  }
  const retryAfter = Number(res.headers.get('retry-after'));
  return new ApiError(
    res.status,
    { status: res.status, ...body },
    {
      requestId: res.headers.get('x-request-id') ?? undefined,
      retryAfterSeconds: Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter : undefined,
    },
  );
}

/** "Too many attempts. Try again in {time}." */
export function formatWait(seconds: number | undefined): string {
  if (seconds === undefined) return 'a moment';
  if (seconds < 60) return `${String(seconds)} seconds`;
  const minutes = Math.ceil(seconds / 60);
  return `${String(minutes)} ${minutes === 1 ? 'minute' : 'minutes'}`;
}
