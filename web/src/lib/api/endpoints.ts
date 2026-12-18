/**
 * Every API path the SPA calls. ASSUMED until the backend lands and docs/openapi.json exists:
 * check each entry against the generated schema, then delete this note.
 */
export const API_BASE = '/api/v1';

export const endpoints = {
  auth: {
    signIn: '/auth/sign-in',
    mfaVerify: '/auth/mfa/verify',
    mfaSetupStart: '/auth/mfa/setup',
    mfaSetupConfirm: '/auth/mfa/setup/confirm',
    refresh: '/auth/refresh',
    signOut: '/auth/sign-out',
    passwordForgot: '/auth/password/forgot',
    passwordReset: '/auth/password/reset',
    passwordRules: '/auth/password/rules',
    inviteInfo: '/auth/invite/info',
    inviteAccept: '/auth/invite/accept',
  },
  me: '/me',
  mePreferences: '/me/preferences',
  groupCompanies: '/group/companies',
  supportSessionLeave: '/support-sessions/current/leave',
  notifications: '/notifications',
  notificationRead: (id: string) => `/notifications/${encodeURIComponent(id)}/read`,
  notificationsReadAll: '/notifications/read-all',
} as const;

/** Header carrying the Group Admin's chosen company. The server checks it against the group. */
export const ACTIVE_COMPANY_HEADER = 'X-Company-Id';
export const IDEMPOTENCY_HEADER = 'Idempotency-Key';
