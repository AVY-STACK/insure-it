import { useEffect, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import QRCode from 'qrcode';
import { Navigate } from 'react-router-dom';
import { HOME_BY_TIER } from '@/app/routes';
import { ProfessorSure } from '@/components/brand';
import { Button } from '@/components/Button';
import { TextField } from '@/components/Field';
import { LoadingState } from '@/components/states';
import { PageHeading } from '@/components/PageHeading';
import { ApiError } from '@/lib/api/problem';
import { AuthLayout } from './AuthLayout';
import { useAuth } from './AuthProvider';
import { authApi } from './authApi';
import { useChallenge } from './challenge';
import { codeSchema } from './schemas';
import { signInMessage } from './signInErrors';

interface Setup {
  secret: string;
  otpauthUri: string;
  qr: string;
}

async function copy(text: string): Promise<void> {
  await navigator.clipboard.writeText(text);
}

export function MfaSetupPage() {
  const challenge = useChallenge();
  const { completeSignIn, status, user } = useAuth();
  const [setup, setSetup] = useState<Setup | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [codes, setCodes] = useState<{ accessToken: string; recovery: string[] } | null>(null);
  const [saved, setSaved] = useState(false);
  const [finished, setFinished] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const form = useForm({ resolver: zodResolver(codeSchema), defaultValues: { code: '' } });

  const token = challenge?.kind === 'mfa_setup' ? challenge.token : null;

  useEffect(() => {
    if (!token) return;
    const run = { cancelled: false };
    void (async () => {
      try {
        const res = await authApi.startMfaSetup(token);
        const qr = await QRCode.toDataURL(res.otpauth_uri, { margin: 1, width: 192 });
        if (!run.cancelled) setSetup({ secret: res.secret, otpauthUri: res.otpauth_uri, qr });
      } catch (e) {
        if (!run.cancelled)
          setLoadError(signInMessage(e, 'Could not start set-up. Sign in again.'));
      }
    })();
    return () => {
      run.cancelled = true;
    };
  }, [token]);

  if (status === 'authenticated' && user) return <Navigate to={HOME_BY_TIER[user.tier]} replace />;
  if (!token && !codes) return <Navigate to="/sign-in" replace />;

  const onVerify = form.handleSubmit(async ({ code }) => {
    if (!token) return;
    setError(null);
    try {
      const res = await authApi.confirmMfaSetup(token, code);
      setCodes({ accessToken: res.access_token, recovery: res.recovery_codes });
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 429
          ? signInMessage(e)
          : "That code is not correct. Check that your phone's time is set automatically, then try again.",
      );
    }
  });

  const copyText = (what: string, text: string) => {
    void copy(text).then(() => {
      setCopied(what);
    });
  };

  const keyBlock = setup && (
    <details className="rounded-control border border-border p-3">
      <summary className="min-h-touch cursor-pointer py-2 text-small font-medium">
        Cannot scan it?
      </summary>
      <p className="break-all font-mono text-small" data-testid="mfa-secret">
        {setup.secret}
      </p>
      <Button
        variant="quiet"
        onClick={() => {
          copyText('key', setup.secret);
        }}
        data-testid="copy-key"
      >
        {copied === 'key' ? 'Key copied' : 'Copy key'}
      </Button>
    </details>
  );

  if (codes && finished) {
    return (
      <AuthLayout>
        <div className="flex flex-col items-center gap-3 text-center">
          <ProfessorSure className="h-[120px]" />
          <PageHeading>You are all set.</PageHeading>
          <Button
            fullWidth
            data-testid="mfa-done"
            onClick={() => {
              void completeSignIn(codes.accessToken);
            }}
          >
            Go to dashboard
          </Button>
        </div>
      </AuthLayout>
    );
  }

  if (codes) {
    const text = codes.recovery.join('\n');
    return (
      <AuthLayout>
        <PageHeading>Save your recovery codes</PageHeading>
        <p className="text-body text-text-muted">
          Use one if you lose your phone. Each works once, and we will not show them again.
        </p>
        <ul
          className="grid grid-cols-2 gap-2 rounded-control border border-border p-3 font-mono text-small"
          data-testid="recovery-codes"
        >
          {codes.recovery.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            onClick={() => {
              copyText('codes', text);
            }}
            data-testid="copy-codes"
          >
            {copied === 'codes' ? 'Codes copied' : 'Copy codes'}
          </Button>
          <a
            href={`data:text/plain;charset=utf-8,${encodeURIComponent(text)}`}
            download="insure-it-recovery-codes.txt"
            data-testid="download-codes"
            className="inline-flex min-h-touch items-center rounded-control border border-control-border px-4 font-medium text-brand"
          >
            Download codes
          </a>
        </div>
        <label className="flex min-h-touch items-center gap-3 text-body">
          <input
            type="checkbox"
            className="h-5 w-5"
            checked={saved}
            onChange={(e) => {
              setSaved(e.target.checked);
            }}
            data-testid="codes-saved"
          />
          I have saved my recovery codes
        </label>
        <Button
          fullWidth
          disabled={!saved}
          aria-describedby="finish-reason"
          onClick={() => {
            setFinished(true);
          }}
          data-testid="mfa-finish"
        >
          Finish
        </Button>
        {!saved && (
          <p id="finish-reason" className="text-small text-text-muted">
            Tick the box to finish.
          </p>
        )}
      </AuthLayout>
    );
  }

  return (
    <AuthLayout>
      <PageHeading>Set up two-step sign-in</PageHeading>
      <p className="text-body text-text-muted">
        Every Insure-IT account needs this. Scan the QR code with an authenticator app.
      </p>
      {loadError ? (
        <p role="alert" className="rounded-control bg-danger-bg p-3 text-small text-text">
          {loadError}
        </p>
      ) : !setup ? (
        <LoadingState />
      ) : (
        <div className="flex flex-col gap-4">
          {/* On a phone the key comes first: the phone cannot scan its own screen. */}
          <div className="order-2 flex justify-center md:order-1">
            <img
              src={setup.qr}
              alt="QR code for your authenticator app"
              width="192"
              height="192"
              className="rounded-control bg-white p-1"
            />
          </div>
          <div className="order-1 md:order-2">{keyBlock}</div>
        </div>
      )}
      <form
        onSubmit={(e) => void onVerify(e)}
        noValidate
        className="flex flex-col gap-4"
        data-testid="mfa-setup-form"
      >
        <TextField
          label="6-digit code"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          data-testid="totp-input"
          error={form.formState.errors.code?.message}
          {...form.register('code')}
        />
        {error && (
          <p
            role="alert"
            data-testid="form-error"
            className="rounded-control bg-danger-bg p-3 text-small text-text"
          >
            {error}
          </p>
        )}
        <Button type="submit" fullWidth busy={form.formState.isSubmitting} data-testid="mfa-verify">
          {form.formState.isSubmitting ? 'Checking code' : 'Verify'}
        </Button>
      </form>
    </AuthLayout>
  );
}
