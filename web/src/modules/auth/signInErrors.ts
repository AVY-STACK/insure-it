import { ApiError, formatWait } from '@/lib/api/problem';

const NETWORK = 'Could not reach Insure-IT. Check your connection and try again.';

/** Problem `code` values the API is assumed to return once password and code both pass. */
const BLOCKED: Record<string, string> = {
  company_paused: 'Access for your company is paused. Contact your Group Admin.',
  subscription_inactive: "Your company's subscription is not active. Contact your Group Admin.",
  group_inactive: 'Your group is not active. Contact AVY support.',
};

/**
 * Never says which detail was wrong. Only the cases the person can act on get their own words.
 */
export function signInMessage(
  error: unknown,
  fallback = 'Sign-in details are not correct.',
): string {
  if (!(error instanceof ApiError)) return fallback;
  if (error.isNetwork) return NETWORK;
  if (error.status === 429)
    return `Too many attempts. Try again in ${formatWait(error.retryAfterSeconds)}.`;
  const blocked = error.code ? BLOCKED[error.code] : undefined;
  if (blocked) return blocked;
  if (error.status >= 500) return 'Something went wrong on our side. Try again in a moment.';
  return fallback;
}
