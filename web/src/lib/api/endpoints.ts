/**
 * Every API path the SPA calls, checked against docs/openapi.json.
 *
 * Same origin by default (the Vite dev proxy, the e2e preview proxy and CloudFront all forward
 * /api). When the API lives on its own host (Compose, Terraform), set VITE_API_BASE_URL to that
 * origin at build time. No trailing slash.
 */
export const API_BASE = `${(import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '')}/api/v1`;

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
  privacy: '/me/privacy',
  privacyWithdraw: '/me/privacy/withdraw',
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
