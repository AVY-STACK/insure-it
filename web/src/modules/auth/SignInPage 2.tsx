import { useState } from 'react';
import { FormProvider, useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { Button } from '@/components/Button';
import { PasswordField, TextField } from '@/components/Field';
import { PageHeading } from '@/components/PageHeading';
import { useAuth } from './AuthProvider';
import { AuthLayout } from './AuthLayout';
import { authApi } from './authApi';
import { setChallenge, useChallenge } from './challenge';
import { IdentityFields } from './IdentityFields';
import { codeSchema, recoverySchema, signInSchema } from './schemas';
import type { SignInValues } from './schemas';
import { signInMessage } from './signInErrors';
import { HOME_BY_TIER } from '@/app/routes';
import { focusFirstInvalid } from '@/lib/forms';

function FormError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p
      role="alert"
      data-testid="form-error"
      className="rounded-control bg-danger-bg p-3 text-small text-text"
    >
      {message}
    </p>
  );
}

function CredentialsStep({ notice }: { notice: string | null }) {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<SignInValues>({
    resolver: zodResolver(signInSchema),
    defaultValues: { tier: 'company', alias: '', email: '', password: '' },
    shouldFocusError: false,
  });
  const { register, handleSubmit, setValue, setFocus, formState } = form;

  const onSubmit = handleSubmit(
    async (values) => {
      setError(null);
      try {
        const result = await authApi.signIn({
          tier: values.tier,
          alias: values.tier === 'platform' ? undefined : values.alias,
          email: values.email,
          password: values.password,
        });
        setValue('password', '');
        setChallenge({ token: result.challenge_token, kind: result.next });
        if (result.next === 'mfa_setup') void navigate('/mfa-setup', { replace: true });
        if (result.next === 'password_change') void navigate('/reset-password', { replace: true });
      } catch (e) {
        setValue('password', '');
        setError(signInMessage(e));
      }
    },
    (errors) => {
      focusFirstInvalid(errors, ['tier', 'alias', 'email', 'password'], setFocus);
    },
  );

  return (
    <>
      <PageHeading>Sign in to Insure-IT</PageHeading>
      {notice && (
        <p role="status" className="rounded-control bg-info-bg p-3 text-small text-text">
          {notice}
        </p>
      )}
      <FormProvider {...form}>
        <form
          onSubmit={(e) => void onSubmit(e)}
          noValidate
          className="flex flex-col gap-4"
          data-testid="sign-in-form"
        >
          <IdentityFields
            onTierChange={() => {
              setValue('password', '');
            }}
          />
          <PasswordField
            label="Password"
            autoComplete="current-password"
            data-testid="password-input"
            error={formState.errors.password?.message}
            {...register('password')}
          />
          <FormError message={error} />
          <Button
            type="submit"
            busy={formState.isSubmitting}
            fullWidth
            data-testid="sign-in-submit"
          >
            {formState.isSubmitting ? 'Signing in' : 'Sign in'}
          </Button>
        </form>
      </FormProvider>
      <Link
        to="/forgot-password"
        className="min-h-touch self-start py-2 text-brand underline hover:text-brand-hover"
        data-testid="forgot-link"
      >
        Forgot password?
      </Link>
    </>
  );
}

function CodeStep({ token, onBack }: { token: string; onBack: () => void }) {
  const { completeSignIn } = useAuth();
  const [recovery, setRecovery] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const totpForm = useForm({ resolver: zodResolver(codeSchema), defaultValues: { code: '' } });
  const recoveryForm = useForm({
    resolver: zodResolver(recoverySchema),
    defaultValues: { recovery: '' },
  });

  const onCode = totpForm.handleSubmit(async ({ code }) => {
    setError(null);
    try {
      const { access_token } = await authApi.verifyCode(token, code);
      await completeSignIn(access_token);
    } catch (e) {
      setError(signInMessage(e, 'That code is not correct. Try the newest code in your app.'));
    }
  });
  const onRecovery = recoveryForm.handleSubmit(async ({ recovery: value }) => {
    setError(null);
    try {
      const { access_token } = await authApi.verifyRecoveryCode(token, value.trim());
      await completeSignIn(access_token);
    } catch (e) {
      setError(signInMessage(e, 'That recovery code is not correct or has been used.'));
    }
  });

  const linkClass = 'min-h-touch self-start py-2 text-brand underline hover:text-brand-hover';

  if (recovery) {
    return (
      <>
        <PageHeading>Enter a recovery code</PageHeading>
        <form
          onSubmit={(e) => void onRecovery(e)}
          noValidate
          className="flex flex-col gap-4"
          data-testid="recovery-form"
        >
          <TextField
            label="Recovery code"
            hint="Each code works once."
            autoComplete="off"
            spellCheck={false}
            data-testid="recovery-input"
            error={recoveryForm.formState.errors.recovery?.message}
            {...recoveryForm.register('recovery')}
          />
          <FormError message={error} />
          <Button
            type="submit"
            busy={recoveryForm.formState.isSubmitting}
            fullWidth
            data-testid="recovery-submit"
          >
            {recoveryForm.formState.isSubmitting ? 'Checking code' : 'Verify'}
          </Button>
        </form>
        <button
          type="button"
          className={linkClass}
          data-testid="use-authenticator"
          onClick={() => {
            setError(null);
            setRecovery(false);
          }}
        >
          Use your authenticator app
        </button>
      </>
    );
  }

  return (
    <>
      <PageHeading>Enter your code</PageHeading>
      <p className="text-body text-text-muted">
        Open your authenticator app and enter the 6-digit code.
      </p>
      <form
        onSubmit={(e) => void onCode(e)}
        noValidate
        className="flex flex-col gap-4"
        data-testid="totp-form"
      >
        <TextField
          label="6-digit code"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          pattern="[0-9]*"
          data-testid="totp-input"
          error={totpForm.formState.errors.code?.message}
          {...totpForm.register('code')}
        />
        <FormError message={error} />
        <Button
          type="submit"
          busy={totpForm.formState.isSubmitting}
          fullWidth
          data-testid="totp-submit"
        >
          {totpForm.formState.isSubmitting ? 'Checking code' : 'Verify'}
        </Button>
      </form>
      <button
        type="button"
        className={linkClass}
        data-testid="use-recovery"
        onClick={() => {
          setError(null);
          setRecovery(true);
        }}
      >
        Use a recovery code
      </button>
      <button type="button" className={linkClass} data-testid="back-to-sign-in" onClick={onBack}>
        Back to sign in
      </button>
    </>
  );
}

export function SignInPage() {
  const { status, user, sessionEnded } = useAuth();
  const challenge = useChallenge();
  const location = useLocation();
  const state = location.state as { notice?: string } | null;

  if (status === 'authenticated' && user) return <Navigate to={HOME_BY_TIER[user.tier]} replace />;

  return (
    <AuthLayout>
      {challenge?.kind === 'totp' ? (
        <CodeStep
          token={challenge.token}
          onBack={() => {
            setChallenge(null);
          }}
        />
      ) : (
        <CredentialsStep
          notice={sessionEnded ? 'Your session has ended. Sign in again.' : (state?.notice ?? null)}
        />
      )}
    </AuthLayout>
  );
}
