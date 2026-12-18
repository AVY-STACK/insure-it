import { apiRequest } from '@/lib/api/client';
import { endpoints } from '@/lib/api/endpoints';
import type { Tier } from '@/lib/api/models';

export interface SignInInput {
  tier: Tier;
  /** Absent for Platform. */
  alias?: string;
  email: string;
  password: string;
}

export type SignInResult =
  | { next: 'totp'; challenge_token: string }
  | { next: 'mfa_setup'; challenge_token: string }
  | { next: 'password_change'; challenge_token: string };

export const authApi = {
  signIn: (body: SignInInput) =>
    apiRequest<SignInResult>(endpoints.auth.signIn, { method: 'POST', body, auth: false }),

  verifyCode: (challengeToken: string, code: string) =>
    apiRequest<{ access_token: string }>(endpoints.auth.mfaVerify, {
      method: 'POST',
      body: { challenge_token: challengeToken, code },
      auth: false,
    }),

  verifyRecoveryCode: (challengeToken: string, recoveryCode: string) =>
    apiRequest<{ access_token: string }>(endpoints.auth.mfaVerify, {
      method: 'POST',
      body: { challenge_token: challengeToken, recovery_code: recoveryCode },
      auth: false,
    }),

  startMfaSetup: (challengeToken: string) =>
    apiRequest<{ secret: string; otpauth_uri: string }>(endpoints.auth.mfaSetupStart, {
      method: 'POST',
      body: { challenge_token: challengeToken },
      auth: false,
    }),

  confirmMfaSetup: (challengeToken: string, code: string) =>
    apiRequest<{ access_token: string; recovery_codes: string[] }>(endpoints.auth.mfaSetupConfirm, {
      method: 'POST',
      body: { challenge_token: challengeToken, code },
      auth: false,
    }),

  /** Always 202, whatever the details, so nothing reveals whether an account exists. */
  forgotPassword: (body: { tier: Tier; alias?: string; email: string }) =>
    apiRequest(endpoints.auth.passwordForgot, { method: 'POST', body, auth: false }),

  /** The token comes from the URL fragment and travels in the body only. */
  resetPassword: (token: string, password: string) =>
    apiRequest(endpoints.auth.passwordReset, {
      method: 'POST',
      body: { token, password },
      auth: false,
    }),

  /** The server owns the password rules (spec 4.1 does not list them): show what it returns. */
  passwordRules: () =>
    apiRequest<{ rules: string[] }>(endpoints.auth.passwordRules, { auth: false }),

  inviteInfo: (token: string) =>
    apiRequest<{ email: string; scope_name: string }>(endpoints.auth.inviteInfo, {
      method: 'POST',
      body: { token },
      auth: false,
    }),

  acceptInvite: (token: string, password: string) =>
    apiRequest<{ challenge_token: string }>(endpoints.auth.inviteAccept, {
      method: 'POST',
      body: { token, password },
      auth: false,
    }),

  signOut: () => apiRequest(endpoints.auth.signOut, { method: 'POST', body: {} }),
};
