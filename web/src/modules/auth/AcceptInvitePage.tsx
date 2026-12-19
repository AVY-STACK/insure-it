import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { LoadingState } from '@/components/states';
import { PageHeading } from '@/components/PageHeading';
import { ApiError } from '@/lib/api/problem';
import { AuthLayout } from './AuthLayout';
import { authApi } from './authApi';
import { setChallenge } from './challenge';
import { takeFragmentToken } from './fragmentToken';
import { NewPasswordForm } from './NewPasswordForm';
import { signInMessage } from './signInErrors';

interface Info {
  email: string;
  scopeName: string;
}

const DEAD = 'This invite has expired or has been used. Ask your admin for a new one.';

export function AcceptInvitePage() {
  const navigate = useNavigate();
  const [token] = useState(takeFragmentToken);
  const [info, setInfo] = useState<Info | null>(null);
  const [state, setState] = useState<'loading' | 'ready' | 'dead'>(token ? 'loading' : 'dead');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    authApi
      .inviteInfo(token)
      .then((res) => {
        if (cancelled) return;
        setInfo({ email: res.email, scopeName: res.scope_name });
        setState('ready');
      })
      .catch((e: unknown) => {
        if (cancelled) return;
        if (e instanceof ApiError && (e.isNetwork || e.status >= 500)) {
          setError(signInMessage(e));
          setState('ready');
        } else {
          setState('dead');
        }
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const submit = async (password: string) => {
    if (!token) return;
    setError(null);
    try {
      const res = await authApi.acceptInvite(token, password);
      setChallenge({ token: res.challenge_token, kind: 'mfa_setup' });
      void navigate('/mfa-setup', { replace: true });
    } catch (e) {
      if (
        e instanceof ApiError &&
        e.status !== 0 &&
        e.status < 500 &&
        e.status !== 429 &&
        e.status !== 422
      ) {
        setState('dead');
      } else {
        setError(
          e instanceof ApiError && e.status === 422
            ? (e.detail ?? signInMessage(e))
            : signInMessage(e),
        );
      }
    }
  };

  return (
    <AuthLayout>
      <PageHeading>Welcome to Insure-IT</PageHeading>
      {state === 'loading' && <LoadingState />}
      {state === 'dead' && (
        <p role="alert" className="text-body" data-testid="invite-dead">
          {DEAD}
        </p>
      )}
      {state === 'ready' && (
        <>
          {info && (
            <div className="flex flex-col gap-1 text-body" data-testid="invite-info">
              <p>You have been invited to join {info.scopeName}.</p>
              <p className="text-text-muted">
                Your email: <span className="text-text">{info.email}</span>
              </p>
            </div>
          )}
          <NewPasswordForm
            submitLabel="Create account"
            busyLabel="Creating account"
            onSubmit={submit}
            error={error}
          />
        </>
      )}
    </AuthLayout>
  );
}
