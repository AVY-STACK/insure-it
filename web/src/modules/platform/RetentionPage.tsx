import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Banner } from '@/components/Banner';
import { Button } from '@/components/Button';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { DataTable } from '@/components/DataTable';
import { SelectField, TextField } from '@/components/Field';
import { PageHeader } from '@/components/PageHeader';
import { StatusChip } from '@/components/StatusChip';
import { useClientTable } from '@/components/table-state';
import type { Column } from '@/components/table-state';
import { useToast } from '@/components/Toast';
import { apiRequest } from '@/lib/api/client';
import { describeError } from '@/lib/api/messages';
import type { RetentionRuleOut } from '@/lib/api/models';

const LABELS: Record<RetentionRuleOut['record_type'], string> = {
  users: 'Users',
  claim_contacts: 'Claim contacts',
  policies: 'Policies',
  incidents: 'Incidents',
  claims: 'Claims',
  documents: 'Documents',
  email_messages: 'Email messages',
  consent_records: 'Consent records',
};
const ACTIONS = { anonymise: 'anonymised', delete: 'deleted' } as const;

export function RetentionPage() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const rules = useQuery({
    queryKey: ['retention'],
    queryFn: () =>
      apiRequest<{ items: RetentionRuleOut[]; unset_count: number }>('/retention-rules'),
  });
  const [editing, setEditing] = useState<RetentionRuleOut | null>(null);
  const [years, setYears] = useState('');
  const [action, setAction] = useState<'anonymise' | 'delete'>('anonymise');
  const [step, setStep] = useState<'form' | 'confirm'>('form');
  const [yearsError, setYearsError] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);

  const close = () => {
    setEditing(null);
    setStep('form');
    setYearsError(undefined);
    setError(null);
  };
  const save = useMutation({
    mutationFn: () =>
      apiRequest(`/retention-rules/${editing?.record_type ?? ''}`, {
        method: 'PUT',
        body: { years: Number(years), end_action: action },
      }),
    onSuccess: async () => {
      toast.success('Retention rule saved');
      close();
      await queryClient.invalidateQueries({ queryKey: ['retention'] });
      await queryClient.invalidateQueries({ queryKey: ['platform-overview'] });
    },
    onError: (e) => {
      setStep('form');
      setError(describeError(e));
    },
  });

  const columns: Column<RetentionRuleOut>[] = [
    { id: 'type', header: 'Record type', cell: (r) => LABELS[r.record_type] },
    {
      id: 'years',
      header: 'Years',
      align: 'right',
      cell: (r) => r.years ?? <StatusChip tone="warning">Not set</StatusChip>,
    },
    {
      id: 'end',
      header: 'At the end',
      cell: (r) =>
        r.end_action ? (r.end_action === 'anonymise' ? 'Anonymise' : 'Delete') : 'Not set',
    },
    {
      id: 'actions',
      header: 'Actions',
      cell: (r) => (
        <Button
          variant="quiet"
          aria-label={`${r.years === null ? 'Set' : 'Change'} rule for ${LABELS[r.record_type]}`}
          data-testid={`set-rule-${r.record_type}`}
          onClick={() => {
            setYears(r.years === null ? '' : String(r.years));
            setAction(r.end_action ?? 'anonymise');
            setEditing(r);
          }}
        >
          {r.years === null ? 'Set rule' : 'Change rule'}
        </Button>
      ),
    },
  ];
  // Unset rows first, as the design asks.
  const rows = [...(rules.data?.items ?? [])].sort(
    (a, b) => Number(a.years !== null) - Number(b.years !== null),
  );
  const table = useClientTable({ rows, columns, pageSize: 25 });
  const unset = rules.data?.unset_count ?? 0;

  const proceed = () => {
    const n = Number(years);
    if (!Number.isInteger(n) || n < 1) {
      setYearsError('Enter a whole number of years, 1 or more.');
      return;
    }
    setYearsError(undefined);
    setStep('confirm');
  };

  return (
    <>
      <PageHeader title="Retention rules" />
      {unset > 0 && (
        <div className="mb-4">
          <Banner tone="warning" data-testid="retention-warning">
            Retention periods are not set for {unset} record {unset === 1 ? 'type' : 'types'}.
            Nothing is removed for record types that are not set.
          </Banner>
        </div>
      )}
      <DataTable
        noun="rules"
        nounSingular="rule"
        testId="retention-table"
        columns={columns}
        rows={table.pageRows}
        rowKey={(r) => r.record_type}
        state={table.state}
        onStateChange={table.setState}
        total={table.total}
        hasPrev={table.hasPrev}
        hasNext={table.hasNext}
        loading={rules.isFetching}
        error={rules.error}
        onRetry={() => void rules.refetch()}
        empty={{ title: 'No record types', description: 'Nothing to set.' }}
      />
      <ConfirmDialog
        open={editing !== null && step === 'form'}
        title={`Retention for ${editing ? LABELS[editing.record_type] : ''}`}
        confirmLabel="Continue"
        busyLabel="Saving"
        error={error}
        onCancel={close}
        onConfirm={proceed}
        data-testid="retention-dialog"
      >
        <div className="flex flex-col gap-4">
          <TextField
            label="Years"
            inputMode="numeric"
            value={years}
            onChange={(e) => {
              setYears(e.target.value);
            }}
            error={yearsError}
            data-testid="rule-years"
          />
          <SelectField
            label="At the end"
            value={action}
            onChange={(e) => {
              setAction(e.target.value as 'anonymise' | 'delete');
            }}
            options={[
              { value: 'anonymise', label: 'Anonymise' },
              { value: 'delete', label: 'Delete' },
            ]}
            data-testid="rule-action"
          />
        </div>
      </ConfirmDialog>
      <ConfirmDialog
        open={editing !== null && step === 'confirm'}
        title="Apply this rule?"
        confirmLabel="Apply rule"
        busyLabel="Saving"
        destructive
        busy={save.isPending}
        error={error}
        onCancel={() => {
          setStep('form');
        }}
        onConfirm={() => {
          save.mutate();
        }}
        data-testid="retention-confirm"
      >
        From the next daily run, {editing ? LABELS[editing.record_type].toLowerCase() : ''} records
        older than {years} years will be {ACTIONS[action]}. This cannot be undone.
      </ConfirmDialog>
    </>
  );
}
