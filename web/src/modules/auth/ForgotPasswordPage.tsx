import { useState } from 'react';
import { FormProvider, useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Link } from 'react-router-dom';
import { Button } from '@/components/Button';
import { PageHeading } from '@/components/PageHeading';
import { focusFirstInvalid } from '@/lib/forms';
import { AuthLayout } from './AuthLayout';
import { authApi } from './authApi';
import { IdentityFields } from './IdentityFields';
import { forgotSchema } from './schemas';
import type { ForgotValues } from './schemas';
import { signInMessage } from './signInErrors';

export function ForgotPasswordPage() {
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const form = useForm<ForgotValues>({
    resolver: zodResolver(forgotSchema),
    defaultValues: { tier: 'company', alias: '', email: '' },
    shouldFocusError: false,
  });

  const onSubmit = form.handleSubmit(
    async (values) => {
      setError(null);
      try {
        await authApi.forgotPassword({
          tier: values.tier,
          alias: values.tier === 'platform' ? undefined : values.alias,
          email: values.email,
        });
        setSent(true);
      } catch (e) {
        // Only rate limits and network faults are shown: anything else would reveal account state.
        setError(signInMessage(e, 'Something went wrong. Try again in a moment.'));
      }
    },
    (errors) => {
      focusFirstInvalid(errors, ['tier', 'alias', 'email'], form.setFocus);
    },
  );

  return (
    <AuthLayout>
      <PageHeading>Reset your password</PageHeading>
      {sent ? (
        <p role="status" className="text-body" data-testid="forgot-sent">
          If those details match an account, we have sent a reset link to the email address.
        </p>
      ) : (
        <FormProvider {...form}>
          <form
            onSubmit={(e) => void onSubmit(e)}
            noValidate
            className="flex flex-col gap-4"
            data-testid="forgot-form"
          >
            <IdentityFields />
            {error && (
              <p
                role="alert"
                data-testid="form-error"
                className="rounded-control bg-danger-bg p-3 text-small text-text"
              >
                {error}
              </p>
            )}
            <Button
              type="submit"
              fullWidth
              busy={form.formState.isSubmitting}
              data-testid="forgot-submit"
            >
              {form.formState.isSubmitting ? 'Sending' : 'Send reset link'}
            </Button>
          </form>
        </FormProvider>
      )}
      <Link
        to="/sign-in"
        className="min-h-touch self-start py-2 text-brand underline hover:text-brand-hover"
      >
        Back to sign in
      </Link>
    </AuthLayout>
  );
}
