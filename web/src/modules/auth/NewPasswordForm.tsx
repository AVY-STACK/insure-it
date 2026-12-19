import { useQuery } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { Button } from '@/components/Button';
import { PasswordField } from '@/components/Field';
import { focusFirstInvalid } from '@/lib/forms';
import { authApi } from './authApi';
import { newPasswordSchema } from './schemas';
import type { NewPasswordValues } from './schemas';

/** New password and confirmation, with the rules exactly as the API lists them. */
export function NewPasswordForm({
  submitLabel,
  busyLabel,
  onSubmit,
  error,
}: {
  submitLabel: string;
  busyLabel: string;
  onSubmit: (password: string) => Promise<void>;
  error: string | null;
}) {
  const form = useForm<NewPasswordValues>({
    resolver: zodResolver(newPasswordSchema),
    defaultValues: { password: '', confirm: '' },
    shouldFocusError: false,
  });
  const rules = useQuery({
    queryKey: ['password-rules'],
    queryFn: authApi.passwordRules,
    staleTime: Infinity,
  });
  const { errors, isSubmitting } = form.formState;

  return (
    <form
      noValidate
      className="flex flex-col gap-4"
      data-testid="new-password-form"
      onSubmit={(e) => {
        void form.handleSubmit(
          async (v) => {
            await onSubmit(v.password);
            form.reset({ password: '', confirm: '' });
          },
          (errors) => {
            focusFirstInvalid(errors, ['password', 'confirm'], form.setFocus);
          },
        )(e);
      }}
    >
      <PasswordField
        label="New password"
        autoComplete="new-password"
        aria-describedby="password-rules"
        data-testid="new-password"
        error={errors.password?.message}
        {...form.register('password')}
      />
      {rules.data && rules.data.rules.length > 0 && (
        <ul
          id="password-rules"
          className="list-disc pl-5 text-small text-text-muted"
          data-testid="password-rules"
        >
          {rules.data.rules.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      )}
      <PasswordField
        label="Confirm password"
        autoComplete="new-password"
        data-testid="confirm-password"
        error={errors.confirm?.message}
        {...form.register('confirm')}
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
      <Button type="submit" fullWidth busy={isSubmitting} data-testid="new-password-submit">
        {isSubmitting ? busyLabel : submitLabel}
      </Button>
    </form>
  );
}
