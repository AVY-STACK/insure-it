import { useState } from 'react';
import { useForm, useWatch } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { z } from 'zod';
import { Banner } from '@/components/Banner';
import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { SelectField, TextField } from '@/components/Field';
import { PageHeader } from '@/components/PageHeader';
import { ErrorState, LoadingState } from '@/components/states';
import { useToast } from '@/components/Toast';
import { UnsavedChangesDialog, useUnsavedChangesGuard } from '@/components/unsaved';
import { apiRequest } from '@/lib/api/client';
import { useAllPages } from '@/lib/api/lists';
import { describeError } from '@/lib/api/messages';
import type { InsurerOut, PolicyOut, PolicyTypeOut } from '@/lib/api/models';

const money = z
  .string()
  .trim()
  .min(1, 'Enter an amount.')
  .regex(/^\d+(\.\d{1,2})?$/, 'Enter an amount like 1500000 or 1500000.50.');
const optDays = z.string().trim().regex(/^\d*$/, 'Enter a whole number of days.');

const schema = z
  .object({
    policy_no: z.string().trim().min(1, 'Enter the policy number.').max(100),
    policy_type_id: z.string().min(1, 'Choose a type.'),
    insurer_id: z.string().min(1, 'Choose an insurer.'),
    broker: z.string().trim(),
    period_from: z.string().min(1, 'Enter the start date.'),
    period_to: z.string().min(1, 'Enter the end date.'),
    sum_insured: money,
    premium_total: money,
    deductible: money,
    premium_frequency: z.string().min(1),
    intimation_days: optDays,
    document_days: optDays,
    survey_days: optDays,
    insurer_claims_email: z.union([z.literal(''), z.email('Enter a valid email address.')]),
  })
  .refine((v) => !v.period_from || !v.period_to || v.period_to >= v.period_from, {
    path: ['period_to'],
    error: 'The end date must be on or after the start date.',
  });
type Values = z.infer<typeof schema>;

const FREQUENCIES = ['annual', 'half_yearly', 'quarterly', 'monthly'].map((value) => ({
  value,
  label: value.replace('_', '-').replace(/^./, (c) => c.toUpperCase()),
}));
const days = (v: string) => (v === '' ? null : Number(v));

function PolicyForm({ policy }: { policy?: PolicyOut }) {
  const editing = policy !== undefined;
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const toast = useToast();
  const types = useAllPages<PolicyTypeOut>(['policy-types'], '/policy-types');
  const insurers = useAllPages<InsurerOut>(['insurers'], '/insurers');
  const [error, setError] = useState<string | null>(null);

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      policy_no: policy?.policy_no ?? '',
      policy_type_id: policy?.policy_type_id ?? '',
      insurer_id: policy?.insurer_id ?? '',
      broker: policy?.broker ?? '',
      period_from: policy?.period_from ?? '',
      period_to: policy?.period_to ?? '',
      sum_insured: policy?.sum_insured ?? '',
      premium_total: policy?.premium_total ?? '',
      deductible: policy?.deductible ?? '0',
      premium_frequency: policy?.premium_frequency ?? 'annual',
      intimation_days: policy?.intimation_days?.toString() ?? '',
      document_days: policy?.document_days?.toString() ?? '',
      survey_days: policy?.survey_days?.toString() ?? '',
      insurer_claims_email: policy?.insurer_claims_email ?? '',
    },
  });
  useWatch({ control: form.control });
  const { blocker, leaveNow } = useUnsavedChangesGuard(form.formState.isDirty);
  const { errors } = form.formState;

  const save = useMutation({
    mutationFn: (v: Values) => {
      const body = {
        ...v,
        broker: v.broker || null,
        insurer_claims_email: v.insurer_claims_email || null,
        intimation_days: days(v.intimation_days),
        document_days: days(v.document_days),
        survey_days: days(v.survey_days),
      };
      return editing
        ? apiRequest<PolicyOut>(`/policies/${policy.id}`, { method: 'PATCH', body })
        : apiRequest<PolicyOut>('/policies', { method: 'POST', body });
    },
    onSuccess: async (saved) => {
      await queryClient.invalidateQueries({ queryKey: ['policies'] });
      await queryClient.invalidateQueries({ queryKey: ['policy'] });
      toast.success(editing ? 'Policy saved' : 'Policy added');
      leaveNow();
      void navigate(`/policies/${saved.id}`);
    },
    onError: (e) => {
      setError(describeError(e, 'Could not save the policy. Try again.'));
    },
  });

  const noInsurers = insurers.isSuccess && insurers.data.length === 0;
  const choose = (rows: { id: string; name: string }[] | undefined) => [
    { value: '', label: 'Choose' },
    ...(rows ?? []).map((r) => ({ value: r.id, label: r.name })),
  ];

  return (
    <div>
      <PageHeader title={editing ? 'Edit policy' : 'Add policy'} />
      <form
        noValidate
        className="flex flex-col gap-6"
        onSubmit={(e) => {
          setError(null);
          void form.handleSubmit((v) => {
            save.mutate(v);
          })(e);
        }}
      >
        {error && <Banner tone="danger">{error}</Banner>}
        {noInsurers && (
          <Banner tone="warning">
            No insurers are available yet. Ask AVY support to add yours.
          </Banner>
        )}
        <Card title="Policy">
          <div className="grid gap-4 md:grid-cols-2">
            <TextField
              label="Policy number"
              error={errors.policy_no?.message}
              {...form.register('policy_no')}
            />
            <SelectField
              label="Type"
              options={choose(types.data)}
              error={errors.policy_type_id?.message}
              {...form.register('policy_type_id')}
            />
            <SelectField
              label="Insurer"
              options={choose(insurers.data)}
              error={errors.insurer_id?.message}
              {...form.register('insurer_id')}
            />
            <TextField label="Broker" optional {...form.register('broker')} />
            <TextField
              label="Start date"
              type="date"
              error={errors.period_from?.message}
              {...form.register('period_from')}
            />
            <TextField
              label="End date"
              type="date"
              error={errors.period_to?.message}
              {...form.register('period_to')}
            />
          </div>
        </Card>
        <Card title="Amounts">
          <div className="grid gap-4 md:grid-cols-2">
            <TextField
              label="Sum insured (INR)"
              inputMode="decimal"
              error={errors.sum_insured?.message}
              {...form.register('sum_insured')}
            />
            <TextField
              label="Premium (INR)"
              inputMode="decimal"
              error={errors.premium_total?.message}
              {...form.register('premium_total')}
            />
            <TextField
              label="Deductible (INR)"
              inputMode="decimal"
              error={errors.deductible?.message}
              {...form.register('deductible')}
            />
            <SelectField
              label="Premium paid"
              options={FREQUENCIES}
              {...form.register('premium_frequency')}
            />
          </div>
        </Card>
        <Card title="Claim time limits">
          <div className="grid gap-4 md:grid-cols-3">
            <TextField
              label="Tell the insurer within (days)"
              optional
              inputMode="numeric"
              error={errors.intimation_days?.message}
              {...form.register('intimation_days')}
            />
            <TextField
              label="Send documents within (days)"
              optional
              inputMode="numeric"
              error={errors.document_days?.message}
              {...form.register('document_days')}
            />
            <TextField
              label="Survey within (days)"
              optional
              inputMode="numeric"
              error={errors.survey_days?.message}
              {...form.register('survey_days')}
            />
            <TextField
              label="Insurer claims email"
              optional
              error={errors.insurer_claims_email?.message}
              {...form.register('insurer_claims_email')}
            />
          </div>
        </Card>
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" busy={save.isPending} data-testid="save-policy">
            {save.isPending ? 'Saving' : 'Save policy'}
          </Button>
          <Link
            to={editing ? `/policies/${policy.id}` : '/policies'}
            className="inline-flex min-h-touch items-center px-4 font-medium text-brand underline"
          >
            Cancel
          </Link>
        </div>
      </form>
      <UnsavedChangesDialog blocker={blocker} />
    </div>
  );
}

/** C4: add or edit a policy. Cover lines and the premium schedule are edited from the policy page later. */
export function PolicyFormPage() {
  const { policyId } = useParams();
  const existing = useQuery({
    queryKey: ['policy', policyId],
    queryFn: () => apiRequest<PolicyOut>(`/policies/${policyId ?? ''}`),
    enabled: policyId !== undefined,
  });
  if (policyId === undefined) return <PolicyForm />;
  if (existing.isPending) return <LoadingState label="Loading this policy" />;
  if (existing.isError) {
    return (
      <ErrorState
        message="We could not find this page. It may have been removed, or you may not have access."
        error={existing.error}
      />
    );
  }
  return <PolicyForm key={existing.data.id} policy={existing.data} />;
}
