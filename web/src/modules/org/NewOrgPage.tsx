import { useEffect, useState } from 'react';
import { useForm, useWatch } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { z } from 'zod';
import { Banner } from '@/components/Banner';
import { Button } from '@/components/Button';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { ConsentBox } from '@/components/ConsentBox';
import { TextField } from '@/components/Field';
import { PageHeader } from '@/components/PageHeader';
import { useToast } from '@/components/Toast';
import { UnsavedChangesDialog, useUnsavedChangesGuard } from '@/components/unsaved';
import { apiRequest } from '@/lib/api/client';
import { describeError } from '@/lib/api/messages';
import { ApiError } from '@/lib/api/problem';
import { focusFirstInvalid } from '@/lib/forms';
import { useConsent } from '@/lib/useConsent';
import { normaliseAlias } from '@/modules/auth/schemas';

type Kind = 'company' | 'group';

const schema = z.object({
  name: z.string().trim().min(1, 'Enter a name.').max(200),
  alias: z
    .string()
    .min(1, 'Enter an alias.')
    .regex(/^[A-Z0-9]{1,10}$/, 'Use letters and digits only, up to 10.'),
  erp_type: z.string().trim().max(60),
  domains: z.string(),
  admin_name: z.string().trim().min(1, "Enter the admin's name.").max(200),
  admin_email: z
    .string()
    .trim()
    .min(1, "Enter the admin's email.")
    .pipe(z.email('Enter a valid email address.')),
  admin_phone: z.string().trim(),
});
type Values = z.infer<typeof schema>;

const COPY = {
  company: {
    title: 'Add company',
    list: '/group/companies',
    api: '/companies',
    adminLegend: 'First Company Admin',
    done: 'Company created. Request a subscription so people can sign in.',
  },
  group: {
    title: 'Add group',
    list: '/platform/groups',
    api: '/groups',
    adminLegend: 'First Group Admin',
    done: 'Group created. The first Group Admin has been invited.',
  },
} as const;

/** Create a company (Group Admin) or a group (Platform). The alias is permanent, so it is confirmed first. */
export function NewOrgPage({ kind }: { kind: Kind }) {
  const copy = COPY[kind];
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const toast = useToast();
  const consent = useConsent();
  const [confirming, setConfirming] = useState<Values | null>(null);
  const [error, setError] = useState<string | null>(null);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: '',
      alias: '',
      erp_type: '',
      domains: '',
      admin_name: '',
      admin_email: '',
      admin_phone: '',
    },
    shouldFocusError: false,
  });
  const { errors, isDirty } = form.formState;
  const { blocker, leaveNow } = useUnsavedChangesGuard(isDirty);
  const adminValues = useWatch({
    control: form.control,
    name: ['admin_name', 'admin_email', 'admin_phone'],
  });
  const adminKey = adminValues.join('|');
  const resetConsent = consent.reset;
  useEffect(() => {
    resetConsent();
  }, [adminKey, resetConsent]);

  const create = useMutation({
    mutationFn: (v: Values) => {
      const admin = {
        name: v.admin_name,
        email: v.admin_email.toLowerCase(),
        phone: v.admin_phone || undefined,
      };
      const body =
        kind === 'company'
          ? {
              name: v.name,
              alias: v.alias,
              erp_type: v.erp_type || undefined,
              allowed_domains: v.domains
                .split(',')
                .map((d) => d.trim().toLowerCase())
                .filter(Boolean),
              admin,
              consent: consent.payload,
            }
          : { name: v.name, alias: v.alias, admin, consent: consent.payload };
      return apiRequest(copy.api, { method: 'POST', body });
    },
    onSuccess: async () => {
      leaveNow();
      toast.success(copy.done);
      await queryClient.invalidateQueries({
        queryKey: [kind === 'company' ? 'companies' : 'groups'],
      });
      void navigate(copy.list);
    },
    onError: (e) => {
      setConfirming(null);
      if (e instanceof ApiError && e.status === 409) {
        form.setError('alias', { message: `Alias ${form.getValues('alias')} is already taken.` });
        form.setFocus('alias');
      } else {
        setError(describeError(e));
      }
    },
  });

  const blocked = consent.blockReason !== null;
  const onValid = (v: Values) => {
    setError(null);
    if (kind === 'company' && v.domains.split(',').every((d) => d.trim() === '')) {
      form.setError('domains', { message: 'Add at least one allowed email domain.' });
      form.setFocus('domains');
      return;
    }
    setConfirming(v);
  };
  const aliasReg = form.register('alias');

  return (
    <div className="max-w-180">
      <PageHeader title={copy.title} />
      <form
        noValidate
        className="flex flex-col gap-5"
        data-testid="org-form"
        onSubmit={(e) => {
          void form.handleSubmit(onValid, (errs) => {
            focusFirstInvalid(
              errs,
              ['name', 'alias', 'erp_type', 'domains', 'admin_name', 'admin_email', 'admin_phone'],
              form.setFocus,
            );
          })(e);
        }}
      >
        <TextField
          label="Name"
          error={errors.name?.message}
          data-testid="org-name"
          {...form.register('name')}
        />
        <TextField
          label="Alias"
          hint="Letters and digits, up to 10. This cannot be changed later."
          autoCapitalize="characters"
          autoComplete="off"
          spellCheck={false}
          maxLength={10}
          error={errors.alias?.message}
          data-testid="org-alias"
          {...aliasReg}
          onChange={(e) => {
            e.target.value = normaliseAlias(e.target.value);
            void aliasReg.onChange(e);
          }}
        />
        {kind === 'company' && (
          <>
            <TextField
              label="ERP type"
              optional
              error={errors.erp_type?.message}
              {...form.register('erp_type')}
            />
            <TextField
              label="Allowed email domains"
              hint="Separate several with commas. People can only be added with these domains."
              autoComplete="off"
              error={errors.domains?.message}
              data-testid="org-domains"
              {...form.register('domains')}
            />
          </>
        )}
        <fieldset className="flex flex-col gap-4 rounded-card border border-border p-4">
          <legend className="px-1 text-small font-medium">{copy.adminLegend}</legend>
          <TextField
            label="Name"
            autoComplete="off"
            error={errors.admin_name?.message}
            data-testid="admin-name"
            {...form.register('admin_name')}
          />
          <TextField
            label="Email"
            type="email"
            autoComplete="off"
            error={errors.admin_email?.message}
            data-testid="admin-email"
            {...form.register('admin_email')}
          />
          <TextField
            label="Phone"
            type="tel"
            optional
            autoComplete="off"
            error={errors.admin_phone?.message}
            {...form.register('admin_phone')}
          />
        </fieldset>
        <ConsentBox consent={consent} />
        {error && (
          <Banner tone="danger" role="alert" data-testid="form-error">
            {error}
          </Banner>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <Button
            type="submit"
            disabled={blocked}
            aria-describedby={blocked ? 'create-reason' : undefined}
            data-testid="org-create"
          >
            {copy.title}
          </Button>
          <Link
            to={copy.list}
            className="inline-flex min-h-touch items-center px-2 text-brand underline"
          >
            Cancel
          </Link>
          {blocked && (
            <p id="create-reason" className="text-small text-text-muted">
              {consent.blockReason}
            </p>
          )}
        </div>
      </form>
      <ConfirmDialog
        open={confirming !== null}
        title={`Create ${confirming?.name ?? ''} with alias ${confirming?.alias ?? ''}?`}
        confirmLabel={copy.title}
        busyLabel="Creating"
        busy={create.isPending}
        onCancel={() => {
          setConfirming(null);
        }}
        onConfirm={() => {
          if (confirming) create.mutate(confirming);
        }}
        data-testid="org-confirm"
      >
        The alias cannot be changed.
      </ConfirmDialog>
      <UnsavedChangesDialog blocker={blocker} />
    </div>
  );
}
