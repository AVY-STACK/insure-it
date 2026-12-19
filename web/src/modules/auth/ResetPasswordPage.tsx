import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { PageHeading } from '@/components/PageHeading';
import { ApiError } from '@/lib/api/problem';
import { AuthLayout } from './AuthLayout';
import { authApi } from './authApi';
import { getChallenge, setChallenge } from './challenge';
import { takeFragmentToken } from './fragmentToken';
import { NewPasswordForm } from './NewPasswordForm';
import { signInMessage } from './signInErrors';

const EXPIRED = 'This reset link has expired or has been used.';

/**
 * Two ways in: a reset link (token in the URL fragment) or a 90-day rotation after sign-in
 * (step-one token held in memory). Either way the token travels in a POST body.
 */
export function ResetPasswordPage() {
  const navigate = useNavigate();
  // useState initialiser runs once, so the fragment is read and scrubbed exactly once.
  const [source] = useState(() => {
    const fragment = takeFragmentToken();
    if (fragment) return { token: fragment, rotation: false };
    const challenge = getChallenge();
    if (challenge?.kind === 'password_change') return { token: challenge.token, rotation: true };
    return null;
  });
  const [error, setError] = useState<string | null>(null);

  const submit = async (password: string) => {
    if (!source) return;
    setError(null);
    try {
      await authApi.resetPassword(source.token, password);
      setChallenge(null);
      void navigate('/sign-in', {
        replace: true,
        state: { notice: 'Password changed. Sign in with your new password.' },
      });
    } catch (e) {
      setError(
        e instanceof ApiError && e.status !== 0 && e.status < 500 && e.status !== 429
          ? (e.detail ?? EXPIRED)
          : signInMessage(e),
      );
    }
  };

  return (
    <AuthLayout>
      <PageHeading>{source?.rotation ? 'Set a new password' : 'Reset your password'}</PageHeading>
      {!source ? (
        <>
          <p role="alert" className="text-body" data-testid="reset-expired">
            {EXPIRED}
          </p>
          <Link
            to="/forgot-password"
            className="min-h-touch py-2 text-brand underline hover:text-brand-hover"
          >
            Send a new link
          </Link>
        </>
      ) : (
        <>
          {source.rotation && (
            <p className="text-body text-text-muted">
              Your password is more than 90 days old. Set a new one to continue.
            </p>
          )}
          <NewPasswordForm
            submitLabel="Set password"
            busyLabel="Saving"
            onSubmit={submit}
            error={error}
          />
        </>
      )}
    </AuthLayout>
  );
}
