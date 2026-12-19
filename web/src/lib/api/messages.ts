import { ApiError, formatWait } from './problem';

/**
 * Words for the problem codes the API returns (docs/openapi.json and the service code). Anything
 * not listed falls back to the status, so no raw server text reaches a person unreviewed except
 * the API's own plain-language `detail` on a 4xx.
 */
const BY_CODE: Record<string, string> = {
  consent_required: 'Tick the consent box to save.',
  notice_not_published:
    'Personal details cannot be saved yet. AVY has not published the consent notice.',
  notice_invalid: 'The consent notice was updated. Read it and tick again.',
  generic_domain: 'That is a public email service. Use your company domain.',
  no_allowed_domains: 'Add an allowed email domain before you add users.',
  domain_not_allowed: 'Use an email address from the allowed domains.',
  email_taken: 'This email already has an account here.',
  last_admin: 'This is the only active admin. Add another before you remove this one.',
  role_exists: 'A role with this name already exists.',
  role_in_use: 'People still have this role. Give them another role first.',
  fresh_totp_required:
    'Enter a current code from your authenticator app to change an email address.',
  locked_after_signin: 'Name, email and phone are locked after first sign-in.',
  anonymised: 'This person has been anonymised and cannot be changed.',
  draft_exists: 'There is already a draft for this purpose. Edit it or publish it.',
  notice_published: 'A published notice cannot change. Create a new version.',
  no_consent: 'There is no active consent for this purpose.',
  invalid_state: 'That is not possible in the current state. Reload and try again.',
  invalid_dates: 'The end date must be after the start date.',
  conflict: 'That already exists, or was already done.',
  validation_error: 'Check the highlighted fields and try again.',
};

export function describeError(
  error: unknown,
  fallback = 'Could not save. Your changes are still here. Try again.',
): string {
  if (!(error instanceof ApiError)) return fallback;
  if (error.isNetwork) return 'Could not reach Insure-IT. Check your connection and try again.';
  if (error.status === 429)
    return `Too many attempts. Try again in ${formatWait(error.retryAfterSeconds)}.`;
  const byCode = error.code ? BY_CODE[error.code] : undefined;
  if (byCode) return byCode;
  if (error.status === 403) return 'You do not have access to do this.';
  if (error.status === 404)
    return 'We could not find this. It may have been removed, or you may not have access.';
  if (error.status >= 500) return fallback;
  return error.detail ?? fallback;
}
