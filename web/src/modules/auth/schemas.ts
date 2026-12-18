import { z } from 'zod';

export const ALIAS_MAX = 10;

/** Uppercase, letters and digits only, at most 10: applied as the person types. */
export function normaliseAlias(raw: string): string {
  return raw
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, '')
    .slice(0, ALIAS_MAX);
}

export const tierOptions = [
  { value: 'company', label: 'Company' },
  { value: 'group', label: 'Group' },
  { value: 'platform', label: 'Platform' },
] as const;

function requireAliasUnlessPlatform(
  value: { tier: string; alias: string },
  ctx: z.RefinementCtx,
): void {
  if (value.tier !== 'platform' && value.alias.length === 0) {
    ctx.addIssue({ code: 'custom', path: ['alias'], message: `Enter your ${value.tier} alias.` });
  }
}

const identity = {
  tier: z.enum(['company', 'group', 'platform']),
  alias: z.string(),
  email: z
    .string()
    .trim()
    .min(1, 'Enter your email.')
    .pipe(z.email('Enter a valid email address.')),
};

export const signInSchema = z
  .object({ ...identity, password: z.string().min(1, 'Enter your password.') })
  .superRefine(requireAliasUnlessPlatform);
export type SignInValues = z.infer<typeof signInSchema>;

export const forgotSchema = z.object(identity).superRefine(requireAliasUnlessPlatform);
export type ForgotValues = z.infer<typeof forgotSchema>;

export const codeSchema = z.object({
  code: z.string().regex(/^\d{6}$/, 'Enter the 6-digit code.'),
});

export const recoverySchema = z.object({
  recovery: z.string().trim().min(1, 'Enter a recovery code.'),
});

/** Rules themselves are the server's (Q-2). The browser only checks that both boxes match. */
export const newPasswordSchema = z
  .object({
    password: z.string().min(1, 'Enter a new password.'),
    confirm: z.string().min(1, 'Confirm your password.'),
  })
  .refine((v) => v.password === v.confirm, {
    path: ['confirm'],
    error: 'The passwords do not match.',
  });
export type NewPasswordValues = z.infer<typeof newPasswordSchema>;
